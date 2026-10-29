"""审计索引 + 学生/账号软删除

Revision ID: b9e2c4d6f810
Revises: f6b8c0d2a731
Create Date: 2026-10-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b9e2c4d6f810"
down_revision = "f6b8c0d2a731"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _indexes(table: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    if "deleted_at" not in _columns("students"):
        op.add_column("students", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    if "deleted_at" not in _columns("users"):
        op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))

    existing = _indexes("students")
    if "ix_students_school_campus_status" not in existing:
        op.create_index(
            "ix_students_school_campus_status",
            "students",
            ["school_id", "campus_id", "checkin_status"],
        )
    if "ix_students_school_checkin_at" not in existing:
        op.create_index(
            "ix_students_school_checkin_at", "students", ["school_id", "checkin_at"]
        )
    audit_indexes = _indexes("audit_logs")
    if "ix_audit_logs_school_created" not in audit_indexes:
        op.create_index(
            "ix_audit_logs_school_created", "audit_logs", ["school_id", "created_at"]
        )


def downgrade() -> None:
    op.drop_index("ix_audit_logs_school_created", table_name="audit_logs")
    op.drop_index("ix_students_school_checkin_at", table_name="students")
    op.drop_index("ix_students_school_campus_status", table_name="students")
    op.drop_column("users", "deleted_at")
    op.drop_column("students", "deleted_at")
