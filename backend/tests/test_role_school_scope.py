"""角色校域：同 code 可跨校共存、跨校挂角色不提权、列表不外泄。

改动前 roles.code 全局唯一且角色没有归属，只能靠「仅平台超管可写角色」收口。
"""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.db.session import session_scope
from app.models import Role, School, User
from app.schemas.school import SchoolAdminIn, SchoolCampusIn, SchoolCreate
from app.services.provision import create_school

pytestmark = pytest.mark.asyncio

CODE = "scope_probe"


async def _schools(db) -> tuple[School, School]:
    a = (await db.execute(select(School).where(School.code == "QMU"))).scalar_one()
    b = (await db.execute(select(School).where(School.code == "LJUT"))).scalar_one()
    return a, b


async def _cleanup() -> None:
    async with session_scope() as db:
        ids = (
            await db.execute(select(Role.id).where(Role.code == CODE))
        ).scalars().all()
        if ids:
            await db.execute(
                delete(User).where(User.role_id.in_(ids), User.username.like("scope_%"))
            )
            await db.execute(delete(Role).where(Role.id.in_(ids)))


async def test_same_code_allowed_across_schools(prepared_db):
    await _cleanup()
    async with session_scope() as db:
        a, b = await _schools(db)
        db.add_all([
            Role(code=CODE, name="A 校自定义角色", school_id=a.id),
            Role(code=CODE, name="B 校自定义角色", school_id=b.id),
        ])
        await db.flush()

        rows = (
            await db.execute(select(Role).where(Role.code == CODE))
        ).scalars().all()
        assert len(rows) == 2, "同 code 在不同学校下应能共存"
    await _cleanup()


async def test_same_code_rejected_within_one_school(prepared_db):
    await _cleanup()
    async with session_scope() as db:
        a, _ = await _schools(db)
        db.add(Role(code=CODE, name="第一个", school_id=a.id))
        await db.flush()

    with pytest.raises(IntegrityError):
        async with session_scope() as db:
            a, _ = await _schools(db)
            db.add(Role(code=CODE, name="重复", school_id=a.id))
            await db.flush()
    await _cleanup()


async def test_global_role_code_still_unique(prepared_db):
    """school_id 为空的内置角色仍必须全局唯一。"""
    await _cleanup()
    async with session_scope() as db:
        db.add(Role(code=CODE, name="全局角色", school_id=None))
        await db.flush()

    with pytest.raises(IntegrityError):
        async with session_scope() as db:
            db.add(Role(code=CODE, name="又一个全局角色", school_id=None))
            await db.flush()
    await _cleanup()


async def test_cross_school_role_grants_nothing(prepared_db):
    """A 校用户被挂上 B 校的角色，不应获得任何权限。"""
    await _cleanup()
    async with session_scope() as db:
        a, b = await _schools(db)
        foreign_role = Role(code=CODE, name="B 校角色", school_id=b.id)
        db.add(foreign_role)
        await db.flush()

        user = User(
            username="scope_user_a",
            password_hash="x",
            school_id=a.id,
            role_id=foreign_role.id,
        )
        db.add(user)
        await db.flush()
        await db.refresh(user)

        assert user.permission_codes == set(), "跨校角色不得授予权限"
        assert not user.is_platform_admin
    await _cleanup()


async def test_provision_still_resolves_builtin_role(prepared_db):
    """角色支持同 code 多行后，建校取内置角色不能抛 MultipleResultsFound。"""
    await _cleanup()
    async with session_scope() as db:
        a, _ = await _schools(db)
        # 造一个同 code 的校级角色，制造「多行」条件
        db.add(Role(code="school_admin", name="A 校自建管理员", school_id=a.id))
        await db.flush()

        operator = (
            await db.execute(select(User).where(User.username == "admin"))
        ).scalar_one()
        await create_school(
            db,
            SchoolCreate(
                name="校域回归测试大学",
                code="SCOPETEST",
                short_name="校域测试",
                hotline="010-0000 0000",
                campuses=[SchoolCampusIn(name="主校区", address="测试路 1 号")],
                init_mode="template",
                admin=SchoolAdminIn(
                    username="scope_admin_new", password="Sc0pe@Test123", name="测试管理员"
                ),
            ),
            operator=operator,
        )
        created = (
            await db.execute(select(School).where(School.code == "SCOPETEST"))
        ).scalar_one()
        admin = (
            await db.execute(
                select(User).where(User.username == "scope_admin_new")
            )
        ).scalar_one()
        assert admin.role_id is not None
        assert admin.role is not None and admin.role.school_id is None

        await db.execute(delete(User).where(User.username == "scope_admin_new"))
        await db.execute(delete(School).where(School.id == created.id))
    await _cleanup()


async def test_role_list_hides_other_school_roles(client, school_admin_headers, prepared_db):
    """学校管理员的角色列表只应包含全局内置与本校角色。"""
    await _cleanup()
    async with session_scope() as db:
        a, b = await _schools(db)
        db.add_all([
            Role(code=CODE, name="本校角色", school_id=a.id),
            Role(code=f"{CODE}_b", name="外校角色", school_id=b.id),
        ])
        await db.flush()

    res = await client.get("/api/v1/admin/users/roles/list", headers=school_admin_headers)
    assert res.status_code == 200, res.text
    codes = {row["code"] for row in res.json()}
    assert CODE in codes, "本校自建角色应可见"
    assert f"{CODE}_b" not in codes, "外校自建角色不应出现在列表里"

    async with session_scope() as db:
        await db.execute(delete(Role).where(Role.code.in_([CODE, f"{CODE}_b"])))
