"""回收站快照表

Revision ID: f6b8c0d2a731
Revises: d4a7b2c9e615
Create Date: 2026-10-28

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f6b8c0d2a731"
down_revision = "d4a7b2c9e615"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    # create_all 的新库已建表；老库在这里补，重复执行安全
    if _has_table("recycle_bin_entries"):
        return
    op.create_table(
        "recycle_bin_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("campus_id", sa.Uuid(), nullable=True),
        sa.Column("entity", sa.String(length=40), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("item_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("deleted_by", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["campus_id"], ["campuses.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_recycle_bin_entries_school_id", "recycle_bin_entries", ["school_id"])
    op.create_index("ix_recycle_bin_entries_entity", "recycle_bin_entries", ["entity"])
    op.create_index("ix_recycle_bin_entries_item_id", "recycle_bin_entries", ["item_id"])


def downgrade() -> None:
    if not _has_table("recycle_bin_entries"):
        return
    op.drop_index("ix_recycle_bin_entries_item_id", table_name="recycle_bin_entries")
    op.drop_index("ix_recycle_bin_entries_entity", table_name="recycle_bin_entries")
    op.drop_index("ix_recycle_bin_entries_school_id", table_name="recycle_bin_entries")
    op.drop_table("recycle_bin_entries")
