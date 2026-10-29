"""backfill drifted columns

Revision ID: a4b6c8d0e2f4
Revises: e1a3c5d7f902

这些列早期由 light_migrate 补在开发库，但缺少 Alembic 迁移，
导致全新生产库导入学校时出现 UndefinedColumn。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a4b6c8d0e2f4"
down_revision = "e1a3c5d7f902"

COLUMNS = {
    "schools": [
        sa.Column("template_key", sa.String(40), nullable=False, server_default="template"),
    ],
    "notices": [
        sa.Column("scope", sa.String(20), nullable=False, server_default="school"),
    ],
    "chat_messages": [
        sa.Column("actions", sa.JSON(), nullable=True),
        sa.Column(
            "resolved_action", sa.String(40), nullable=False, server_default=""
        ),
    ],
    "students": [
        sa.Column(
            "consent_version", sa.String(20), nullable=False, server_default=""
        ),
    ],
}


def _existing(table: str) -> set[str]:
    return {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    for table, columns in COLUMNS.items():
        existing = _existing(table)
        for column in columns:
            if column.name not in existing:
                op.add_column(table, column)


def downgrade() -> None:
    for table, columns in COLUMNS.items():
        existing = _existing(table)
        for column in columns:
            if column.name in existing:
                op.drop_column(table, column.name)
