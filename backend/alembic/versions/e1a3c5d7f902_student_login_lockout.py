"""student login lockout

Revision ID: e1a3c5d7f902
Revises: b9e2c4d6f810
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e1a3c5d7f902"
down_revision = "b9e2c4d6f810"


def _columns() -> set[str]:
    return {col["name"] for col in sa.inspect(op.get_bind()).get_columns("students")}


def upgrade() -> None:
    existing = _columns()
    if "failed_attempts" not in existing:
        op.add_column(
            "students",
            sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        )
    if "locked_until" not in existing:
        op.add_column("students", sa.Column("locked_until", sa.DateTime(timezone=True)))


def downgrade() -> None:
    existing = _columns()
    for name in ("locked_until", "failed_attempts"):
        if name in existing:
            op.drop_column("students", name)
