"""运维命令行：建表、建号、建索引、跑评测。

用法示例：
    python -m app.cli init-db
    python -m app.cli create-admin --username admin --password Admin@12345
    python -m app.cli index-all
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


async def _init_db() -> None:
    from app.db.init_db import init_db

    await init_db()
    print("数据库初始化完成")


async def _create_admin(username: str, password: str) -> None:
    from app.core.security import hash_password
    from app.db.session import SessionFactory
    from app.models import Role, User

    async with SessionFactory() as db:
        exists = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if exists:
            print(f"账号 {username} 已存在")
            return
        role = (await db.execute(select(Role).where(Role.code == "super_admin"))).scalars().first()
        db.add(
            User(
                username=username,
                password_hash=hash_password(password),
                name="系统管理员",
                is_superuser=True,
                role_id=role.id if role else None,
            )
        )
        await db.commit()
        print(f"已创建超级管理员：{username}")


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
        doc = (await db.execute(select(KbDocument).where(KbDocument.id == uuid.UUID(target)))).scalar_one_or_none()
        if doc:
            print(f"{doc.title}: {doc.status}")


async def _evaluate(dataset: str, campus_id: str | None) -> None:
    from app.rag.evaluator import run_evaluation

    report = await run_evaluation(dataset_path=dataset, campus_id=campus_id)
    print(report.to_text())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fresh-rag", description="高校迎新系统运维命令")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="建表并写入演示数据")

    p_admin = sub.add_parser("create-admin", help="创建超级管理员")
    p_admin.add_argument("--username", required=True)
    p_admin.add_argument("--password", required=True)

    p_index = sub.add_parser("index", help="建立文档索引")
    p_index.add_argument("target", help="文档 ID 或 all/pending")

    p_eval = sub.add_parser("evaluate", help="运行 RAG 评测")
    p_eval.add_argument("--dataset", default="tests/rag_eval.jsonl")
    p_eval.add_argument("--campus-id", default=None)

    args = parser.parse_args(argv)
    if args.command == "init-db":
        asyncio.run(_init_db())
    elif args.command == "create-admin":
        asyncio.run(_create_admin(args.username, args.password))
    elif args.command == "index":
        asyncio.run(_index(args.target))
    elif args.command == "evaluate":
        asyncio.run(_evaluate(args.dataset, args.campus_id))
    return 0


if __name__ == "__main__":
    sys.exit(main())
