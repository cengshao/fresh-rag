"""学生导入批次（用于撤销导入）

Revision ID: d4a7b2c9e615
Revises: c3f8a1d5e927
Create Date: 2026-10-28

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d4a7b2c9e615"
down_revision = "c3f8a1d5e927"
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def _has_column(table: str, column: str) -> bool:
    return column in {c["name"] for c in _inspector().get_columns(table)}


def _has_index(table: str, name: str) -> bool:
    return name in {i["name"] for i in _inspector().get_indexes(table)}


def upgrade() -> None:
    # create_all 的新库已有该列；老库由这里补，重复执行安全
    if not _has_column("students", "import_batch_id"):
        op.add_column(
            "students",
            sa.Column(
                "import_batch_id", sa.String(length=40), nullable=False, server_default=""
            ),
        )
    if not _has_index("students", "ix_students_import_batch_id"):
        op.create_index(
            "ix_students_import_batch_id", "students", ["import_batch_id"], unique=False
        )


def downgrade() -> None:
    if _has_index("students", "ix_students_import_batch_id"):
        op.drop_index("ix_students_import_batch_id", table_name="students")
    if _has_column("students", "import_batch_id"):
        op.drop_column("students", "import_batch_id")
