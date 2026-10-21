"""运维命令行：建表、建号、建索引、跑评测、写入演示校。

用法示例：
    python -m app.cli init-db                 # 建表 + 权限/角色/平台超管
    python -m app.cli init-db --reset         # 清空重建（会删除全部业务数据）
    python -m app.cli seed-demo               # 写入「启明大学」演示校
    python -m app.cli create-platform-admin --username admin --password Admin@12345
    python -m app.cli index all
    python -m app.cli evaluate --dataset tests/rag_eval.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid

from sqlalchemy import select

from app.core.logging import get_logger

logger = get_logger(__name__)


async def _init_db(reset: bool = False) -> None:
    from app.db.init_db import init_db

    await init_db(reset=reset)
    print("数据库初始化完成" + ("（已清空重建）" if reset else ""))


async def _seed_demo() -> None:
    from app.db.init_db import init_db
    from app.db.seed import seed_demo_school
    from app.db.session import session_scope

    await init_db()
    async with session_scope() as db:
        school = await seed_demo_school(db)
    if school is None:
        print("演示学校已存在，跳过")
    else:
        print(f"已创建演示学校：{school.name}（{school.code}）")


async def _create_admin(username: str, password: str, school_code: str | None) -> None:
    from app.core.security import hash_password
    from app.db.init_db import init_db
    from app.db.session import session_scope
    from app.models import Role, School, User

    await init_db()
    async with session_scope() as db:
        exists = (
            await db.execute(select(User).where(User.username == username))
        ).scalar_one_or_none()
        if exists:
            print(f"账号 {username} 已存在")
            return

        school_id = None
        role_code = "super_admin"
        if school_code:
            school = (
                await db.execute(select(School).where(School.code == school_code))
            ).scalar_one_or_none()
            if school is None:
                print(f"学校代码 {school_code} 不存在，可先执行 seed-demo")
                return
            school_id = school.id
            role_code = "school_admin"

        role = (await db.execute(select(Role).where(Role.code == role_code))).scalars().first()
        db.add(
            User(
                username=username,
                password_hash=hash_password(password),
                name="系统管理员" if school_id is None else "学校管理员",
                is_superuser=school_id is None,
                school_id=school_id,
                role_id=role.id if role else None,
            )
        )
    kind = "平台超管" if school_id is None else f"{school_code} 学校管理员"
    print(f"已创建{kind}：{username}")


async def _index(target: str) -> None:
    from app.db.init_db import init_db
    from app.db.session import SessionFactory
    from app.models import KbDocument
    from app.rag.indexer import index_document, index_pending

    await init_db()
    if target in ("all", "pending"):
        results = await index_pending(limit=200)
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    result = await index_document(uuid.UUID(target), force=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    async with SessionFactory() as db:
        doc = (
            await db.execute(select(KbDocument).where(KbDocument.id == uuid.UUID(target)))
        ).scalar_one_or_none()
        if doc:
            print(f"{doc.title}: {doc.status}")


async def _import_schools(
    directory: str, only: str | None, dry_run: bool, update: bool, report: str | None,
) -> int:
    """批量导入学校数据包，返回退出码（有失败则非 0）。"""
    from pathlib import Path

    from app.db.init_db import init_db
    from app.services.school_import import import_directory

    root = Path(directory)
    if not root.exists():
        print(f"目录不存在：{root}")
        return 2

    await init_db()
    only_list = [c.strip() for c in only.split(",") if c.strip()] if only else None
    results = await import_directory(
        root, only=only_list, update=update, dry_run=dry_run,
    )

    total_sections: dict[str, int] = {}
    print(f"\n{'学校':<24}{'状态':<10}{'失败':<6}明细")
    print("-" * 92)
    for item in results:
        detail = [
            f"{name}:+{s.created}" + (f"/~{s.updated}" if s.updated else "")
            + (f"/-{s.failed}" if s.failed else "")
            for name, s in item.sections.items() if name != "validate"
        ]
        if "validate" in item.sections:
            v = item.sections["validate"]
            detail.append(f"校验通过，{v.note or ''}")
        sections = " / ".join(d for d in detail if d)
        failed = sum(s.failed for s in item.sections.values()) + (1 if item.status == "failed" else 0)
        print(f"{item.name[:22] or item.code:<24}{item.status:<10}{failed:<6}{sections or '无'}")
        for err in item.errors[:3]:
            print(f"    ! {err}")
        for name, s in item.sections.items():
            if s.created:
                total_sections[name] = total_sections.get(name, 0) + s.created

    failed_schools = [
        r for r in results
        if r.status == "failed" or any(s.failed for s in r.sections.values())
    ]
    print("-" * 92)
    print(f"共 {len(results)} 所，成功 {len(results) - len(failed_schools)} 所，失败 {len(failed_schools)} 所"
          + ("（dry-run，未写库）" if dry_run else ""))
    if total_sections:
        print("累计新增：" + "，".join(f"{k} {v}" for k, v in total_sections.items()))

    if report:
        import csv

        with open(report, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["school_code", "school_name", "section", "created", "updated",
                             "skipped", "failed", "action", "reason"])
            for item in results:
                if not item.sections:
                    writer.writerow([item.code, item.name, "-", 0, 0, 0, 1, "failed",
                                     "；".join(item.errors)[:300]])
                for name, s in item.sections.items():
                    action = "created" if s.created else ("updated" if s.updated else
                                                          ("failed" if s.failed else "skipped"))
                    writer.writerow([item.code, item.name, name, s.created, s.updated,
                                     s.skipped, s.failed, action, s.note[:300]])
        print(f"报告已写入：{report}")

    return 0 if not failed_schools else 1


async def _evaluate(dataset: str, campus_id: str | None) -> None:
    from app.rag.evaluator import run_evaluation

    report = await run_evaluation(dataset_path=dataset, campus_id=campus_id)
    print(report.to_text())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fresh-rag", description="高校迎新多校平台运维命令")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-db", help="建表并写入基线数据（权限/角色/平台超管）")
    p_init.add_argument("--reset", action="store_true", help="清空全部业务表后重建")

    sub.add_parser("seed-demo", help="写入「启明大学」演示校（含流程、地图、知识库、新生）")

    p_admin = sub.add_parser("create-platform-admin", help="创建平台超管账号")
    p_admin.add_argument("--username", required=True)
    p_admin.add_argument("--password", required=True)

    p_school_admin = sub.add_parser("create-school-admin", help="为指定学校创建管理员账号")
    p_school_admin.add_argument("--username", required=True)
    p_school_admin.add_argument("--password", required=True)
    p_school_admin.add_argument("--school-code", required=True)

    p_index = sub.add_parser("index", help="建立文档索引")
    p_index.add_argument("target", help="文档 ID 或 all/pending")

    p_eval = sub.add_parser("evaluate", help="运行 RAG 评测")
    p_eval.add_argument("--dataset", default="tests/rag_eval.jsonl")
    p_eval.add_argument("--campus-id", default=None)

    p_import = sub.add_parser("import-schools", help="批量导入学校数据包")
    p_import.add_argument("--dir", default="datasets/schools", help="数据包根目录")
    p_import.add_argument("--only", default=None, help="只导入指定学校代码，逗号分隔")
    p_import.add_argument("--dry-run", action="store_true", help="只校验不写库")
    p_import.add_argument("--update", action="store_true", help="已存在学校时覆盖基础信息")
    p_import.add_argument("--report", default=None, help="导出 CSV 报告路径")

    args = parser.parse_args(argv)
    if args.command == "init-db":
        asyncio.run(_init_db(reset=args.reset))
    elif args.command == "seed-demo":
        asyncio.run(_seed_demo())
    elif args.command == "create-platform-admin":
        asyncio.run(_create_admin(args.username, args.password, None))
    elif args.command == "create-school-admin":
        asyncio.run(_create_admin(args.username, args.password, args.school_code))
    elif args.command == "index":
        asyncio.run(_index(args.target))
    elif args.command == "evaluate":
        asyncio.run(_evaluate(args.dataset, args.campus_id))
    elif args.command == "import-schools":
        return asyncio.run(
            _import_schools(args.dir, args.only, args.dry_run, args.update, args.report)
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
