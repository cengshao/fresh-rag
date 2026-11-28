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
import subprocess
import sys
import uuid
from pathlib import Path

from sqlalchemy import select

from app.core.logging import get_logger

logger = get_logger(__name__)


async def _init_db(reset: bool = False) -> None:
    from app.db.init_db import init_db

    await init_db(reset=reset)
    print("数据库初始化完成" + ("（已清空重建）" if reset else ""))


def _alembic(*args: str) -> None:
    from app.core.config import BASE_DIR

    subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=Path(BASE_DIR),
        check=True,
    )


async def _db_upgrade(stamp_existing: bool = False) -> int:
    """生产迁移入口：空库直接 upgrade；老库无版本记录时需显式 stamp 基线。"""
    from app.core.config import BASE_DIR
    from app.db.schema_guard import (
        BASELINE_REVISION,
        current_revision,
        has_business_tables,
    )
    from app.db.session import engine

    async with engine.begin() as conn:
        current = await current_revision(conn)
        existing = await has_business_tables(conn)

    if current is None and existing:
        if not stamp_existing:
            print(
                "检测到已有业务表但没有 Alembic 版本记录。\n"
                f"确认 schema 与初始版本一致后，执行：python -m app.cli db-upgrade --stamp-existing\n"
                f"（或先手工 alembic stamp {BASELINE_REVISION}）"
            )
            return 2
        _alembic("stamp", BASELINE_REVISION)
        print(f"已将现有库标记为基线 {BASELINE_REVISION}")

    _alembic("upgrade", "head")
    print(f"迁移完成：{BASE_DIR / 'alembic.ini'}")
    return 0


async def _db_stamp_existing() -> int:
    from app.db.schema_guard import BASELINE_REVISION, current_revision
    from app.db.session import engine

    async with engine.begin() as conn:
        current = await current_revision(conn)
    if current is not None:
        print(f"数据库已有 Alembic 版本 {current}，无需 stamp")
        return 0
    _alembic("stamp", BASELINE_REVISION)
    print(f"已标记基线 {BASELINE_REVISION}")
    return 0


async def _db_check(strict: bool = False) -> int:
    """只读比对模型定义与实库，定位「改了模型忘记写迁移」的差异。"""
    from app.db.dbcheck import audit_schema
    from app.db.session import engine

    async with engine.begin() as conn:
        audit = await audit_schema(conn)
    print(audit.summary())
    if audit.ok:
        return 0
    return 1 if strict else 0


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
    from app.models import Campus, Role, School, User

    await init_db()
    async with session_scope() as db:
        exists = (
            await db.execute(select(User).where(User.username == username))
        ).scalar_one_or_none()
        if exists:
            print(f"账号 {username} 已存在")
            return

        school_id = None
        campus_id = None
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
            # 绑定主校区，否则知识库上传等需要校区的接口会缺上下文
            campus = (
                await db.execute(
                    select(Campus)
                    .where(Campus.school_id == school.id)
                    .order_by(Campus.sort_order)
                    .limit(1)
                )
            ).scalars().first()
            campus_id = campus.id if campus else None

        role = (await db.execute(select(Role).where(Role.code == role_code))).scalars().first()
        db.add(
            User(
                username=username,
                password_hash=hash_password(password),
                name="系统管理员" if school_id is None else "学校管理员",
                is_superuser=school_id is None,
                school_id=school_id,
                campus_id=campus_id,
                role_id=role.id if role else None,
                # 与建校向导保持一致：初始密码属于一次性凭据
                must_change_password=school_id is not None,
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


async def _faq_index(target: str) -> int:
    """把后台 FAQ 重建进问答索引；target 为 school_id 或 all。"""
    from sqlalchemy import select

    from app.db.init_db import init_db
    from app.db.session import SessionFactory
    from app.models import School
    from app.services.faq_index import sync_school_faq_index

    await init_db()
    async with SessionFactory() as db:
        if target == "all":
            ids = list((await db.execute(select(School.id))).scalars().all())
        else:
            ids = [uuid.UUID(target)]

    failed = 0
    for school_id in ids:
        result = await sync_school_faq_index(school_id)
        print(json.dumps(result, ensure_ascii=False))
        if result.get("failed") or result.get("error"):
            failed += 1
    return 1 if failed else 0


async def _import_schools(
    directory: str, only: str | None, dry_run: bool, update: bool, report: str | None,
    admin_password: str | None = None,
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
        root, only=only_list, update=update, dry_run=dry_run, admin_password=admin_password,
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

    created_admins = [item for item in results if item.admin is not None]
    if created_admins:
        print("\n已创建管理员（密码仅显示一次，首次登录需改密）：")
        for item in created_admins:
            assert item.admin is not None
            suffix = "（随机生成）" if item.admin.generated else ""
            print(f"  {item.code}: {item.admin.username} / {item.admin.password} {suffix}")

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


async def _purge_schools(
    keep: str, yes: bool, purge_files: bool, no_backup: bool,
) -> int:
    """物理删除除 ``--keep`` 之外的学校（级联清空学生/材料/知识库/消息）。

    默认只预览；``--yes`` 才执行，执行前自动对 SQLite 做一致性备份。
    """
    from datetime import datetime
    from pathlib import Path

    from sqlalchemy import func, text

    from app.core.config import settings
    from app.db.session import engine, session_scope
    from app.models import KbDocument, Material, School, Student, User
    from app.services.audit import log_action
    from app.services.files import resolve_upload_path

    keep_codes = [code.strip().upper() for code in keep.split(",") if code.strip()]
    if not keep_codes:
        print("必须用 --keep 指定至少一个要保留的学校代码")
        return 2

    async with session_scope() as db:
        schools = (await db.execute(select(School).order_by(School.code))).scalars().all()
        known = {school.code for school in schools}
        missing = [code for code in keep_codes if code not in known]
        if missing:
            print(f"保留的学校代码不存在：{', '.join(missing)}")
            print(f"当前学校：{', '.join(sorted(known)) or '（空库）'}")
            return 2

        targets = [school for school in schools if school.code not in keep_codes]
        if not targets:
            print("没有需要删除的学校")
            return 0

        rows: list[tuple[School, int, int]] = []
        for school in targets:
            students = int(
                (
                    await db.execute(
                        select(func.count()).select_from(Student).where(Student.school_id == school.id)
                    )
                ).scalar_one()
            )
            documents = int(
                (
                    await db.execute(
                        select(func.count())
                        .select_from(KbDocument)
                        .where(KbDocument.school_id == school.id)
                    )
                ).scalar_one()
            )
            rows.append((school, students, documents))

        print(f"待删除 {len(rows)} 所学校（保留 {', '.join(keep_codes)}）：")
        for school, students, documents in rows:
            print(f"  {school.code:<8}{school.name[:20]:<22}学生 {students:<4} 文档 {documents}")

        if not yes:
            print("\n未加 --yes，以上仅为预览，未做任何修改。")
            return 0

        if not no_backup:
            if not settings.is_sqlite:
                print("非 SQLite 环境请先自行 pg_dump，本命令不代跑备份（确认已备份可加 --no-backup）")
                return 2
            db_file = Path(settings.resolved_database_url.split("///")[-1])
            if db_file.exists():
                target = db_file.with_name(f"backup-{datetime.now():%Y%m%d-%H%M%S}{db_file.suffix}")
                try:
                    async with engine.begin() as conn:
                        await conn.execute(text("VACUUM INTO :path"), {"path": str(target)})
                except Exception as exc:  # 备份失败必须中止
                    print(f"备份失败，已中止：{exc}")
                    return 2
                print(f"已备份数据库：{target}")

        operator = (
            await db.execute(
                select(User).where(User.is_superuser.is_(True), User.school_id.is_(None))
            )
        ).scalars().first()

        stale_files: list[Path] = []
        if purge_files:
            for school, _, _ in rows:
                student_ids = (
                    await db.execute(select(Student.id).where(Student.school_id == school.id))
                ).scalars().all()
                if student_ids:
                    paths = (
                        await db.execute(
                            select(Material.file_path).where(Material.student_id.in_(student_ids))
                        )
                    ).scalars().all()
                    stale_files.extend(p for p in (resolve_upload_path(v) for v in paths) if p)
                doc_paths = (
                    await db.execute(
                        select(KbDocument.file_path).where(KbDocument.school_id == school.id)
                    )
                ).scalars().all()
                stale_files.extend(p for p in (resolve_upload_path(v) for v in doc_paths) if p)

        removed = 0
        for school, students, documents in rows:
            await log_action(
                db, action="purge_school", module="platform", target=school.name,
                detail={"code": school.code, "students": students, "documents": documents},
                user=operator, school_name=school.name,
            )
            await db.delete(school)
            await db.commit()
            removed += 1
            print(f"  已删除 {school.code} {school.name}")

        if purge_files:
            deleted = 0
            for path in stale_files:
                try:
                    if path.exists():
                        path.unlink()
                        deleted += 1
                except OSError as exc:
                    print(f"    文件删除失败 {path}: {exc}")
            print(f"  已清理 {deleted} 个上传文件")

        print(f"\n完成：删除 {removed} 所学校，保留 {', '.join(keep_codes)}")
    return 0


async def _evaluate(dataset: str, campus_id: str | None, config_name: str = "") -> None:
    from app.db.init_db import init_db
    from app.rag.config import ABLATION_PRESETS
    from app.rag.evaluator import run_evaluation

    await init_db()
    config = ABLATION_PRESETS.get(config_name) if config_name else None
    report = await run_evaluation(dataset_path=dataset, campus_id=campus_id, config=config)
    print(report.to_text())


async def _experiment(kind: str, dataset: str, campus_id: str | None, out: str | None) -> int:
    """毕设实验入口：ablation（消融）/ matrix（越权）/ concurrency（并发）/ report（汇总）。"""
    from app.db.init_db import init_db

    await init_db()

    if kind == "ablation":
        from app.experiments.ablation import run_ablation, to_markdown

        payload = await run_ablation(dataset, campus_id)
        text = to_markdown(payload)
        print(text)
        if out:
            from pathlib import Path

            Path(out).write_text(text, encoding="utf-8")
            print(f"\n已写入 {out}")
        return 0

    if kind == "matrix":
        from app.experiments.isolation_matrix import run_matrix

        data = await run_matrix()
        print(f"隔离矩阵：{data['passed']}/{data['total']} 通过，未覆盖 {data['missing']} 项")
        for row in data["rows"][:10]:
            print(f"  [{row['result']}] {row['role']:<14} {row['method']:<6} {row['path']}")
        if out:
            from pathlib import Path

            Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0 if data["failed"] == 0 else 1

    if kind == "concurrency":
        from app.experiments.concurrency import run_concurrency

        data = await run_concurrency()
        for item in data["cases"]:
            print(f"  [{item['result']}] {item['name']}: {item['detail']}")
        if out:
            from pathlib import Path

            Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0 if all(c["result"] == "PASS" for c in data["cases"]) else 1

    print(f"未知实验类型：{kind}")
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fresh-rag", description="高校迎新多校平台运维命令")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-db", help="建表并写入基线数据（权限/角色/平台超管）")
    p_init.add_argument("--reset", action="store_true", help="清空全部业务表后重建")

    sub.add_parser("seed-demo", help="写入「启明大学」演示校（含流程、地图、知识库、新生）")

    p_upgrade = sub.add_parser("db-upgrade", help="执行 Alembic 升级（生产部署入口）")
    p_upgrade.add_argument(
        "--stamp-existing", action="store_true", help="老库无版本记录时先标记初始基线"
    )

    sub.add_parser("db-stamp-existing", help="把已有业务库标记为初始 Alembic 基线")

    p_dbcheck = sub.add_parser("db-check", help="检查模型定义与实库的 schema 差异")
    p_dbcheck.add_argument("--strict", action="store_true", help="存在差异时返回非零退出码")

    p_admin = sub.add_parser("create-platform-admin", help="创建平台超管账号")
    p_admin.add_argument("--username", required=True)
    p_admin.add_argument("--password", required=True)

    p_school_admin = sub.add_parser("create-school-admin", help="为指定学校创建管理员账号")
    p_school_admin.add_argument("--username", required=True)
    p_school_admin.add_argument("--password", required=True)
    p_school_admin.add_argument("--school-code", required=True)

    p_index = sub.add_parser("index", help="建立文档索引")
    p_index.add_argument("target", help="文档 ID 或 all/pending")

    p_faq = sub.add_parser("faq-index", help="把后台常见问题重建进问答索引")
    p_faq.add_argument("--school", default="all", help="学校 ID 或 all")

    p_eval = sub.add_parser("evaluate", help="运行 RAG 评测")
    p_eval.add_argument("--dataset", default="tests/rag_eval.jsonl")
    p_eval.add_argument("--campus-id", default=None)
    p_eval.add_argument("--config", default="", help="消融配置名，如 B4_full")

    p_exp = sub.add_parser("experiment", help="毕设实验：消融 / 越权矩阵 / 并发一致性")
    p_exp.add_argument("kind", choices=["ablation", "matrix", "concurrency", "report"])
    p_exp.add_argument("--dataset", default="tests/rag_eval_v2.jsonl")
    p_exp.add_argument("--campus-id", default=None)
    p_exp.add_argument("--out", default=None, help="结果输出路径")

    p_import = sub.add_parser("import-schools", help="批量导入学校数据包")
    p_import.add_argument("--dir", default="datasets/schools", help="数据包根目录")
    p_import.add_argument("--only", default=None, help="只导入指定学校代码，逗号分隔")
    p_import.add_argument("--dry-run", action="store_true", help="只校验不写库")
    p_import.add_argument("--update", action="store_true", help="已存在学校时覆盖基础信息")
    p_import.add_argument("--report", default=None, help="导出 CSV 报告路径")
    p_import.add_argument(
        "--admin-password", default=None,
        help="为数据包声明的管理员设置统一初始密码；留空则随机生成",
    )

    p_purge = sub.add_parser("purge-schools", help="物理删除学校（保留 --keep 指定的学校）")
    p_purge.add_argument("--keep", required=True, help="要保留的学校代码，逗号分隔，例如 QZTC")
    p_purge.add_argument("--yes", action="store_true", help="确认执行；不加则只预览")
    p_purge.add_argument("--purge-files", action="store_true", help="同时删除该校上传的材料与知识库原文")
    p_purge.add_argument("--no-backup", action="store_true", help="跳过自动备份（不推荐）")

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
    elif args.command == "faq-index":
        return asyncio.run(_faq_index(args.school))
    elif args.command == "evaluate":
        asyncio.run(_evaluate(args.dataset, args.campus_id, args.config))
    elif args.command == "experiment":
        return asyncio.run(_experiment(args.kind, args.dataset, args.campus_id, args.out))
    elif args.command == "import-schools":
        return asyncio.run(
            _import_schools(
                args.dir, args.only, args.dry_run, args.update, args.report,
                args.admin_password,
            )
        )
    elif args.command == "db-upgrade":
        return asyncio.run(_db_upgrade(args.stamp_existing))
    elif args.command == "db-stamp-existing":
        return asyncio.run(_db_stamp_existing())
    elif args.command == "db-check":
        return asyncio.run(_db_check(args.strict))
    elif args.command == "purge-schools":
        return asyncio.run(
            _purge_schools(args.keep, args.yes, args.purge_files, args.no_backup)
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
