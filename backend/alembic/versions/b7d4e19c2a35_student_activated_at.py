"""student activated_at

Revision ID: b7d4e19c2a35
Revises: 9a1c7f2e4b33
Create Date: 2026-10-24 16:10:00.000000

学生自助激活（用学号 + 姓名 + 身份证后 6 位认领名单账号）的时间。
为空表示账号仍处于「名单已导入、未激活」状态。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b7d4e19c2a35"
down_revision: str | None = "9a1c7f2e4b33"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMN = "activated_at"


def _existing_columns() -> set[str]:
    return {col["name"] for col in sa.inspect(op.get_bind()).get_columns("students")}


def missing_column(existing: set[str]) -> bool:
    """抽成纯函数，便于单测；也让迁移可重复执行。"""
    return _COLUMN not in existing


def upgrade() -> None:
    # 启动时的 light_migrate 可能已经补过该列，重复 add 会报 duplicate column
    if missing_column(_existing_columns()):
        op.add_column(
            "students",
            sa.Column(_COLUMN, sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    if not missing_column(_existing_columns()):
        op.drop_column("students", _COLUMN)
