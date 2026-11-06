"""messages 增加 (school_id, created_at) 复合索引

Revision ID: aa11bb22cc33
Revises: a7b2c3d4e5f6
Create Date: 2026-11-06

学生端消息列表与未读数都是「本校 + 受众条件」再按 created_at 倒序/计数，
此前只有 school_id 单列索引，消息量上来后排序走文件排序。

注意：`light_migrate` 只补列、不建索引，所以这条索引必须写在迁移里；
新建库靠 `create_all` 从模型 `__table_args__` 拿到，存量库必须跑 db-upgrade。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "aa11bb22cc33"
down_revision = "a7b2c3d4e5f6"
branch_labels = None
depends_on = None

INDEX_NAME = "ix_messages_school_created"


def _index_names(table: str) -> set[str]:
    return {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _has_table("messages"):
        return
    if INDEX_NAME not in _index_names("messages"):
        op.create_index(INDEX_NAME, "messages", ["school_id", "created_at"])


def downgrade() -> None:
    if _has_table("messages") and INDEX_NAME in _index_names("messages"):
        op.drop_index(INDEX_NAME, table_name="messages")
