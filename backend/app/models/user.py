"""用户、角色、权限（RBAC）。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, String, Table, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin

role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column("role_id", Uuid(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", Uuid(as_uuid=True), ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)


class Permission(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "permissions"

    code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    module: Mapped[str] = mapped_column(String(40), default="system", index=True)
    description: Mapped[str] = mapped_column(String(255), default="")


class Role(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "roles"
    # code 的唯一性分两层：全局内置角色（school_id 为空）内唯一，校级自定义角色按校唯一。
    # 之前 code 全局唯一，学校连「自己加个辅导员角色」都做不了。
    __table_args__ = (
        Index(
            "uq_roles_global_code",
            "code",
            unique=True,
            postgresql_where=text("school_id IS NULL"),
            sqlite_where=text("school_id IS NULL"),
        ),
        Index(
            "uq_roles_school_code",
            "school_id",
            "code",
            unique=True,
            postgresql_where=text("school_id IS NOT NULL"),
            sqlite_where=text("school_id IS NOT NULL"),
        ),
    )

    code: Mapped[str] = mapped_column(String(50), index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(255), default="")
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    # 为空表示平台内置角色，所有学校可用；非空表示该学校自建角色
    school_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), nullable=True, index=True
    )

    permissions: Mapped[list[Permission]] = relationship(
        secondary=role_permissions, lazy="selectin", passive_deletes=True
    )


class User(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "users"

    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(64), default="")
    phone: Mapped[str] = mapped_column(String(20), default="")
    email: Mapped[str] = mapped_column(String(120), default="")
    avatar: Mapped[str] = mapped_column(String(255), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_attempts: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_ip: Mapped[str] = mapped_column(String(64), default="")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    # 平台超管为 None；学校管理员与辅导员绑定到具体学校
    school_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), nullable=True, index=True
    )
    role_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("roles.id", ondelete="SET NULL"), nullable=True
    )
    campus_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="SET NULL"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )

    role: Mapped[Role | None] = relationship(lazy="selectin")

    @property
    def is_platform_admin(self) -> bool:
        """平台超管：不隶属任何学校，可跨校管理与建校。"""
        return bool(self.is_superuser and self.school_id is None)

    @property
    def permission_codes(self) -> set[str]:
        if self.is_superuser:
            return {"*"}
        if not self.role:
            return set()
        # 校级角色只对同校用户生效：防止把 A 校自建角色挂到 B 校用户上提权
        role_school = self.role.school_id
        if role_school is not None and role_school != self.school_id:
            return set()
        return {p.code for p in self.role.permissions}
