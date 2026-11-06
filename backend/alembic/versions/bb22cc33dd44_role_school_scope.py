"""roles 增加校域（school_id）与分层唯一索引

Revision ID: bb22cc33dd44
Revises: aa11bb22cc33
Create Date: 2026-11-06

`roles.code` 原本全局唯一，导致学校无法自建同 code 的角色；同时角色本身没有
归属，只能靠「仅平台超管可写角色」收口。本次：

- 新增 `roles.school_id`（可空）：NULL 表示平台内置角色，所有学校可用
- `code` 唯一性分两层：全局范围内唯一 + 校级范围内唯一（partial unique index）
- 原 `ix_roles_code` 由唯一索引改为普通索引（唯一性交给上面两条）

存量数据无需回填：所有既有角色 school_id 为 NULL，语义与改动前完全一致。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "bb22cc33dd44"
down_revision = "aa11bb22cc33"
branch_labels = None
depends_on = None

GLOBAL_UNIQUE = "uq_roles_global_code"
SCHOOL_UNIQUE = "uq_roles_school_code"
SCHOOL_INDEX = "ix_roles_school_id"
CODE_INDEX = "ix_roles_code"


def _index_names(table: str) -> set[str]:
    return {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}


def _column_names(table: str) -> set[str]:
    return {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _has_table("roles"):
        return

    if "school_id" not in _column_names("roles"):
        with op.batch_alter_table("roles") as batch:
            batch.add_column(sa.Column("school_id", sa.Uuid(as_uuid=True), nullable=True))

    # 去掉全局唯一索引，改普通索引（唯一性由下面两条 partial index 承担）
    if CODE_INDEX in _index_names("roles"):
        op.drop_index(CODE_INDEX, table_name="roles")
    op.create_index(CODE_INDEX, "roles", ["code"], unique=False)

    names = _index_names("roles")
    if GLOBAL_UNIQUE not in names:
        op.create_index(
            GLOBAL_UNIQUE,
            "roles",
            ["code"],
            unique=True,
            postgresql_where=sa.text("school_id IS NULL"),
            sqlite_where=sa.text("school_id IS NULL"),
        )
    if SCHOOL_UNIQUE not in names:
        op.create_index(
            SCHOOL_UNIQUE,
            "roles",
            ["school_id", "code"],
            unique=True,
            postgresql_where=sa.text("school_id IS NOT NULL"),
            sqlite_where=sa.text("school_id IS NOT NULL"),
        )
    if SCHOOL_INDEX not in _index_names("roles"):
        op.create_index(SCHOOL_INDEX, "roles", ["school_id"])


def downgrade() -> None:
    if not _has_table("roles"):
        return

    names = _index_names("roles")
    for name in (SCHOOL_UNIQUE, SCHOOL_INDEX, GLOBAL_UNIQUE):
        if name in names:
            op.drop_index(name, table_name="roles")

    # 恢复全局唯一的 code 索引
    if CODE_INDEX in _index_names("roles"):
        op.drop_index(CODE_INDEX, table_name="roles")
    op.create_index(CODE_INDEX, "roles", ["code"], unique=True)

    if "school_id" in _column_names("roles"):
        with op.batch_alter_table("roles") as batch:
            batch.drop_column("school_id")
