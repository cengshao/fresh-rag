"""campus map bounds

Revision ID: 9a1c7f2e4b33
Revises: 5257d8a9ea10
Create Date: 2026-10-24 13:00:00.000000

底图图片的地理配准：记录图片覆盖的西南角 / 东北角经纬度。
为空表示按点位包围盒自动投影（近似对齐）。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "9a1c7f2e4b33"
down_revision: str | None = "5257d8a9ea10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = ("map_min_lng", "map_min_lat", "map_max_lng", "map_max_lat")


def _existing_columns() -> set[str]:
    return {col["name"] for col in sa.inspect(op.get_bind()).get_columns("campuses")}


def missing_columns(existing: set[str]) -> list[str]:
    """返回尚未存在的列。抽成纯函数便于单测，也让迁移本身可重复执行。"""
    return [column for column in _COLUMNS if column not in existing]


def upgrade() -> None:
    # 启动时的 light_migrate 可能已经补过这些列，重复 add 会报 duplicate column
    for column in missing_columns(_existing_columns()):
        op.add_column("campuses", sa.Column(column, sa.Float(), nullable=True))


def downgrade() -> None:
    existing = _existing_columns()
    for column in _COLUMNS:
        if column in existing:
            op.drop_column("campuses", column)
