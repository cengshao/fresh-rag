"""物资/床位/在途申请唯一约束

Revision ID: a7b2c3d4e5f6
Revises: b5c7d9e1f203
Create Date: 2026-10-31

并发写入的业务兜底：
- ``supply_orders(student_id, item_type)`` 唯一；
- ``dorm_beds.student_id`` 部分唯一（仅非空时生效）；
- ``student_requests(student_id, request_type)`` 在 pending/approved 时唯一，
  被拒绝或撤销后允许学生重新提交。

升级前先清理历史重复数据，避免建索引失败。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a7b2c3d4e5f6"
down_revision = "b5c7d9e1f203"
branch_labels = None
depends_on = None


def _index_names(table: str) -> set[str]:
    return {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}


def _dedupe_supplies() -> None:
    bind = op.get_bind()
    if "supply_orders" not in sa.inspect(bind).get_table_names():
        return
    bind.execute(
        sa.text(
            """
            DELETE FROM supply_orders
            WHERE id IN (
                SELECT id FROM (
                    SELECT id,
                           ROW_NUMBER() OVER (
                               PARTITION BY student_id, item_type
                               ORDER BY updated_at DESC, id DESC
                           ) AS rn
                    FROM supply_orders
                ) ranked
                WHERE rn > 1
            )
            """
        )
    )


def _release_duplicate_beds() -> None:
    bind = op.get_bind()
    if "dorm_beds" not in sa.inspect(bind).get_table_names():
        return
    bind.execute(
        sa.text(
            """
            UPDATE dorm_beds
            SET status = 'free', student_id = NULL, locked_by = NULL, locked_until = NULL
            WHERE student_id IS NOT NULL
              AND id NOT IN (
                  SELECT id FROM (
                      SELECT id,
                             ROW_NUMBER() OVER (
                                 PARTITION BY student_id
                                 ORDER BY updated_at DESC, id DESC
                             ) AS rn
                      FROM dorm_beds
                      WHERE student_id IS NOT NULL
                  ) ranked
                  WHERE rn = 1
              )
            """
        )
    )


def _dedupe_open_requests() -> None:
    bind = op.get_bind()
    if "student_requests" not in sa.inspect(bind).get_table_names():
        return
    bind.execute(
        sa.text(
            """
            DELETE FROM student_requests
            WHERE status IN ('pending', 'approved')
              AND id IN (
                  SELECT id FROM (
                      SELECT id,
                             ROW_NUMBER() OVER (
                                 PARTITION BY student_id, request_type
                                 ORDER BY updated_at DESC, id DESC
                             ) AS rn
                      FROM student_requests
                      WHERE status IN ('pending', 'approved')
                  ) ranked
                  WHERE rn > 1
              )
            """
        )
    )


def upgrade() -> None:
    _dedupe_supplies()
    _release_duplicate_beds()
    _dedupe_open_requests()

    if "uq_supply_order_type" not in _index_names("supply_orders"):
        op.create_index(
            "uq_supply_order_type", "supply_orders", ["student_id", "item_type"], unique=True
        )
    if "uq_dorm_bed_student" not in _index_names("dorm_beds"):
        op.create_index(
            "uq_dorm_bed_student",
            "dorm_beds",
            ["student_id"],
            unique=True,
            postgresql_where=sa.text("student_id IS NOT NULL"),
            sqlite_where=sa.text("student_id IS NOT NULL"),
        )
    if "uq_student_request_pending" not in _index_names("student_requests"):
        op.create_index(
            "uq_student_request_pending",
            "student_requests",
            ["student_id", "request_type"],
            unique=True,
            postgresql_where=sa.text("status IN ('pending', 'approved')"),
            sqlite_where=sa.text("status IN ('pending', 'approved')"),
        )


def downgrade() -> None:
    for table, name in (
        ("student_requests", "uq_student_request_pending"),
        ("dorm_beds", "uq_dorm_bed_student"),
        ("supply_orders", "uq_supply_order_type"),
    ):
        if name in _index_names(table):
            op.drop_index(name, table_name=table)
