"""测试夹具：使用独立的 SQLite 数据库，避免污染开发数据。"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fresh_test_"))
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["SEED_ON_STARTUP"] = "true"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["UPLOAD_DIR"] = str(_TMP / "uploads")
os.environ["LOG_DIR"] = str(_TMP / "logs")
os.environ["SECRET_KEY"] = "test-secret-key-for-pytest-only-0123456789abcdef"

import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402

from app.main import app  # noqa: E402


@pytest_asyncio.fixture(scope="session")
async def prepared_db():
    from app.db.init_db import init_db

    await init_db()
    yield


@pytest_asyncio.fixture
async def client(prepared_db):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=30) as c:
        yield c


@pytest_asyncio.fixture
async def admin_headers(client):
    res = await client.post(
        "/api/v1/admin/auth/login", json={"username": "admin", "password": "Admin@12345"}
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest_asyncio.fixture
async def student_headers(client):
    res = await client.post(
        "/api/v1/student/auth/login",
        json={"student_no": "2026010101", "password": "010101Qm", "consent": True},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.fixture
def campus_id_factory(prepared_db):
    async def _get(client, headers) -> str:
        res = await client.get("/api/v1/admin/school/campuses/all", headers=headers)
        return res.json()[0]["id"]

    return _get
