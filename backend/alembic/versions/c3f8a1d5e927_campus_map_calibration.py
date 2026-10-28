"""campus map calibration

Revision ID: c3f8a1d5e927
Revises: b7d4e19c2a35
Create Date: 2026-10-28 21:30:00.000000

底图校准治理：
- ``map_calibrated_image``：当前四个边界属于哪张底图；与 ``base_map_image`` 不一致
  说明换过图，需要重新校准。
- ``map_prev_bounds``：上一次校准的边界快照（含底图地址），用于一键还原。

存量数据（有底图且有完整边界）回填校准标记，避免升级后全部误报“未校准”。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c3f8a1d5e927"
down_revision: str | None = "b7d4e19c2a35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, sa.types.TypeEngine], ...] = (
    ("map_calibrated_image", sa.String(length=255)),
    ("map_prev_bounds", sa.JSON()),
)

_BOUNDS = ("map_min_lng", "map_min_lat", "map_max_lng", "map_max_lat")


def _existing_columns() -> set[str]:
    return {col["name"] for col in sa.inspect(op.get_bind()).get_columns("campuses")}


def missing_columns(existing: set[str]) -> list[str]:
    """返回尚未存在的列。抽成纯函数便于单测，也让迁移本身可重复执行。"""
    return [column for column, _type in _COLUMNS if column not in existing]


def upgrade() -> None:
    # 启动时的 light_migrate 可能已经补过这些列，重复 add 会报 duplicate column
    for column in missing_columns(_existing_columns()):
        type_ = next(t for name, t in _COLUMNS if name == column)
        nullable = column != "map_calibrated_image"
        server_default = None if nullable else sa.text("''")
        op.add_column(
            "campuses",
            sa.Column(column, type_, nullable=nullable, server_default=server_default),
        )

    # 存量回填：只处理“有底图 + 四个边界齐全 + 尚未标记”的校区。
    # 兼容只有 id 的极简测试表：缺少业务列时跳过回填。
    columns = _existing_columns()
    if not {"base_map_image", *_BOUNDS} <= columns:
        return
    condition = " AND ".join(f"{column} IS NOT NULL" for column in _BOUNDS)
    op.execute(
        sa.text(
            "UPDATE campuses SET map_calibrated_image = base_map_image "
            "WHERE base_map_image IS NOT NULL AND base_map_image <> '' "
            f"AND {condition} "
            "AND (map_calibrated_image IS NULL OR map_calibrated_image = '')"
        )
    )


def downgrade() -> None:
    existing = _existing_columns()
    for column, _type in reversed(_COLUMNS):
        if column in existing:
            op.drop_column("campuses", column)
