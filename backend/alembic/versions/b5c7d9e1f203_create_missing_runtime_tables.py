"""create missing runtime tables

Revision ID: b5c7d9e1f203
Revises: a4b6c8d0e2f4

初始迁移早于宿舍、消息、申请、接站、核验、指标等模块，
全新 PostgreSQL 库会缺表；按当前模型元数据补齐。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import app.models  # noqa: F401  注册全部模型
from app.db.base import Base

revision = "b5c7d9e1f203"
down_revision = "a4b6c8d0e2f4"

MISSING_TABLES = (
    "appointments",
    "arrival_plans",
    "checkin_scans",
    "dorm_beds",
    "dorm_rooms",
    "message_reads",
    "messages",
    "metrics_daily",
    "student_requests",
    "supply_orders",
)


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    # 按外键依赖顺序建表（dorm_rooms 必须先于 dorm_beds）
    for table in Base.metadata.sorted_tables:
        if table.name in MISSING_TABLES and table.name not in existing:
            table.create(bind)


def downgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in MISSING_TABLES and table.name in existing:
            table.drop(bind)
