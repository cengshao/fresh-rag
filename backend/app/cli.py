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
    return 0


if __name__ == "__main__":
    sys.exit(main())
