"""新增 payment_orders 缴费单表

Revision ID: cc33dd44ee55
Revises: bb22cc33dd44
Create Date: 2026-11-06

与流程节点解耦：一个缴费节点可以产生多张单（超时关闭后重付、退款后重付）。
`(school_id, out_trade_no)` 唯一是回调幂等的第一道闸——第三方只认业务单号。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "cc33dd44ee55"
down_revision = "bb22cc33dd44"
branch_labels = None
depends_on = None

TABLE = "payment_orders"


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
            "student_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("students.id", ondelete="CASCADE"), nullable=False,
        ),
        # 节点删除后支付记录保留（对账需要）
        sa.Column(
            "node_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("flow_nodes.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("out_trade_no", sa.String(40), nullable=False),
        sa.Column("transaction_id", sa.String(64), nullable=False, server_default=""),
        sa.Column("amount_fen", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("channel", sa.String(16), nullable=False, server_default="mock"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("subject", sa.String(120), nullable=False, server_default=""),
        sa.Column("remark", sa.String(255), nullable=False, server_default=""),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "raw_notify", sa.JSON(), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.UniqueConstraint("school_id", "out_trade_no", name="uq_payment_out_trade_no"),
    )

    for name, columns in (
        ("ix_payment_orders_school_id", ["school_id"]),
        ("ix_payment_orders_student_id", ["student_id"]),
        ("ix_payment_orders_node_id", ["node_id"]),
        ("ix_payment_orders_status", ["status"]),
        ("ix_payment_orders_student_status", ["student_id", "status"]),
        ("ix_payment_orders_school_status", ["school_id", "status", "created_at"]),
    ):
        op.create_index(name, TABLE, columns)


def downgrade() -> None:
    if not _has_table(TABLE):
        return
    for name, _ in (
        ("ix_payment_orders_school_status", None),
        ("ix_payment_orders_student_status", None),
        ("ix_payment_orders_status", None),
        ("ix_payment_orders_node_id", None),
        ("ix_payment_orders_student_id", None),
        ("ix_payment_orders_school_id", None),
    ):
        if name in _index_names(TABLE):
            op.drop_index(name, table_name=TABLE)
    op.drop_table(TABLE)
