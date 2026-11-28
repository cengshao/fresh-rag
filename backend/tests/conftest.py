"""测试夹具：独立 SQLite 库 + 两所学校（用于租户隔离验证）。

- 学校 A：``seed_demo_school`` 生成的「启明大学」（含演示新生、流程、地图、知识库）
- 学校 B：通过 ``provision.create_school`` 的模板模式创建，用于跨校隔离断言
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fresh_test_"))
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    f"sqlite+aiosqlite:///{(_TMP / 'test.db').as_posix()}",
)
os.environ["SEED_ON_STARTUP"] = "true"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["RATE_LIMIT_ENABLED"] = "false"
# 本地 .env 可能开了强制激活；测试固定关闭，需要时用例自己 monkeypatch
os.environ["STUDENT_REQUIRE_ACTIVATION"] = "false"
# 强制改密由专门用例 monkeypatch 打开；其余用例直接登录，避免每个用例先改密
os.environ["ENFORCE_PASSWORD_CHANGE"] = "false"
# FAQ 自动重建索引会起后台任务，跨请求生命周期跑到测试事件循环关闭之后；测试里改显式同步
os.environ["FAQ_AUTO_INDEX"] = "false"
os.environ["UPLOAD_DIR"] = str(_TMP / "uploads")
os.environ["LOG_DIR"] = str(_TMP / "logs")
os.environ["SECRET_KEY"] = "test-secret-key-for-pytest-only-0123456789abcdef"

import httpx  # noqa: E402
import pytest_asyncio  # noqa: E402

from app.main import app  # noqa: E402

DEMO_STUDENT_NO = "2026010101"
DEMO_STUDENT_PWD = "010101Qm"


@pytest_asyncio.fixture(scope="session")
async def prepared_db():
    from sqlalchemy import select

    from app.db.init_db import init_db
    from app.db.seed import seed_demo_school
    from app.db.session import session_scope
    from app.models import School, User
    from app.schemas.school import SchoolAdminIn, SchoolCampusIn, SchoolCreate
    from app.services.provision import create_school

    await init_db()
    async with session_scope() as db:
        await seed_demo_school(db)

    async with session_scope() as db:
        operator = (
            await db.execute(select(User).where(User.username == "admin"))
        ).scalar_one()
        exists = (
            await db.execute(select(School).where(School.code == "LJUT"))
        ).scalar_one_or_none()
        if exists is None:
            await create_school(
                db,
                SchoolCreate(
                    name="临江理工大学",
                    code="LJUT",
                    short_name="临理工",
                    hotline="025-9999 0000",
                    campuses=[SchoolCampusIn(name="主校区", address="江宁区临江路 8 号")],
                    init_mode="template",
                    admin=SchoolAdminIn(
                        username="ljut_admin", password="Ljut@12345", name="临理工管理员"
                    ),
                ),
                operator=operator,
            )
    yield


@pytest_asyncio.fixture
async def client(prepared_db):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=30) as c:
        yield c


@pytest_asyncio.fixture
async def platform_headers(client):
    """平台超管：不带学校头。"""
    res = await client.post(
        "/api/v1/admin/auth/login", json={"username": "admin", "password": "Admin@12345"}
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest_asyncio.fixture
async def demo_school(client, platform_headers):
    res = await client.get("/api/v1/admin/schools", headers=platform_headers)
    assert res.status_code == 200, res.text
    school = next(s for s in res.json() if s["code"] == "QMU")
    return school


@pytest_asyncio.fixture
async def other_school(client, platform_headers):
    res = await client.get("/api/v1/admin/schools", headers=platform_headers)
    school = next(s for s in res.json() if s["code"] == "LJUT")
    return school


@pytest_asyncio.fixture
async def admin_headers(platform_headers, demo_school):
    """平台超管 + 指向启明大学（学校 A）。"""
    return {**platform_headers, "X-School-Id": str(demo_school["id"])}


@pytest_asyncio.fixture
async def school_admin_headers(client, demo_school):
    """启明大学自己的学校管理员（无平台权限）。"""
    res = await client.post(
        "/api/v1/admin/auth/login", json={"username": "qmu_admin", "password": "School@12345"}
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest_asyncio.fixture
async def other_admin_headers(client):
    res = await client.post(
        "/api/v1/admin/auth/login", json={"username": "ljut_admin", "password": "Ljut@12345"}
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest_asyncio.fixture
async def demo_campus_id(client, admin_headers):
    res = await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)
    assert res.status_code == 200, res.text
    return res.json()[0]["id"]


@pytest_asyncio.fixture
async def student_headers(client, demo_school):
    res = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": str(demo_school["id"]),
            "student_no": DEMO_STUDENT_NO,
            "password": DEMO_STUDENT_PWD,
            "consent": True,
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}
