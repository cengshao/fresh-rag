"""新增 fee_items 收费项目表（按专业/宿舍类型差异化定价）

Revision ID: dd44ee55ff66
Revises: cc33dd44ee55
Create Date: 2026-11-06

一个缴费节点下可以配多条收费规则：专业、宿舍类型为空表示不限；
`exempt_for_aid` 标记的项对绿色通道学生免缴。下单时按学生属性匹配后求和。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "dd44ee55ff66"
down_revision = "cc33dd44ee55"
branch_labels = None
depends_on = None

TABLE = "fee_items"


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def _index_names(table: str) -> set[str]:
    return {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    if _has_table(TABLE):
        return

    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "school_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("schools.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "campus_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("campuses.id", ondelete="CASCADE"), nullable=True,
        ),
        sa.Column(
            "node_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("flow_nodes.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("name", sa.String(80), nullable=False, server_default=""),
        sa.Column("amount_fen", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "major_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("majors.id", ondelete="CASCADE"), nullable=True,
        ),
        sa.Column("room_type", sa.String(20), nullable=False, server_default=""),
        sa.Column("exempt_for_aid", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )

    for name, columns in (
        ("ix_fee_items_school_id", ["school_id"]),
        ("ix_fee_items_campus_id", ["campus_id"]),
        ("ix_fee_items_node_id", ["node_id"]),
        ("ix_fee_items_major_id", ["major_id"]),
        ("ix_fee_items_is_active", ["is_active"]),
        ("ix_fee_items_node_active", ["node_id", "is_active"]),
        ("ix_fee_items_school_major", ["school_id", "major_id"]),
    ):
        op.create_index(name, TABLE, columns)


def downgrade() -> None:
    if not _has_table(TABLE):
        return
    for name in (
        "ix_fee_items_school_major",
        "ix_fee_items_node_active",
        "ix_fee_items_is_active",
        "ix_fee_items_major_id",
        "ix_fee_items_node_id",
        "ix_fee_items_campus_id",
        "ix_fee_items_school_id",
    ):
        if name in _index_names(TABLE):
            op.drop_index(name, table_name=TABLE)
    op.drop_table(TABLE)
