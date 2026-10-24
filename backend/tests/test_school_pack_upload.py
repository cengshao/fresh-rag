"""学校数据包 zip 导入接口：先校验后导入，密码只返回一次。

回归背景：数据包导入原先只能登录服务器跑 CLI，平台超管在界面上无法操作，
且导入不会创建管理员，导完还要单独建号。
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.asyncio

DATASETS = Path(__file__).resolve().parents[2] / "datasets" / "schools"


def zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buf.getvalue()


def pack_from_dataset(school: str, prefix: str = "") -> bytes:
    """把 datasets/schools/<school> 打成一个 zip，可选多套一层目录。"""
    base = DATASETS / school
    entries: dict[str, bytes] = {}
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        name = f"{prefix}{school}/{path.relative_to(base).as_posix()}"
        entries[name] = path.read_bytes()
    return zip_bytes(entries)


def upload(name: str, blob: bytes, **form: str) -> tuple[dict[str, str], dict[str, str]]:
    data = {"dry_run": "true", "update": "false", "admin_password": ""}
    data.update(form)
    return {"file": (name, blob, "application/zip")}, data


async def test_dry_run_does_not_create_school(client, platform_headers):
    files, data = upload("qztc.zip", pack_from_dataset("qztc", prefix="datasets/schools/"))
    res = await client.post(
        "/api/v1/admin/schools/import-pack", headers=platform_headers, files=files, data=data
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["dry_run"] is True
    assert body["packages"] == 1
    assert body["results"][0]["status"] in {"skipped", "failed"}
    assert "validate" in body["results"][0]["sections"]

    schools = (await client.get("/api/v1/admin/schools", headers=platform_headers)).json()
    assert all(item["code"] != "QZTC" for item in schools)


async def test_import_creates_school_and_admin(client, platform_headers):
    files, data = upload(
        "qztc.zip", pack_from_dataset("qztc"), dry_run="false", admin_password="Qztc@12345"
    )
    res = await client.post(
        "/api/v1/admin/schools/import-pack", headers=platform_headers, files=files, data=data
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["results"][0]["status"] == "created"

    admin = body["results"][0]["admin"]
    assert admin and admin["username"] == "qztc_admin"
    assert admin["password"] == "Qztc@12345"
    assert admin["generated"] is False

    # 新管理员可登录，且被要求首次改密
    login = await client.post(
        "/api/v1/admin/auth/login", json={"username": "qztc_admin", "password": "Qztc@12345"}
    )
    assert login.status_code == 200, login.text
    assert login.json().get("must_change_password") is True

    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    school = await client.get("/api/v1/admin/school", headers=headers)
    assert school.json()["code"] == "QZTC"


async def test_reimport_is_idempotent(client, platform_headers):
    """第二次导入不应重复建校，管理员段也应跳过而不是报错。"""
    files, data = upload("qztc.zip", pack_from_dataset("qztc"), dry_run="false", update="true")
    res = await client.post(
        "/api/v1/admin/schools/import-pack", headers=platform_headers, files=files, data=data
    )
    assert res.status_code == 200, res.text
    body = res.json()
    item = body["results"][0]
    assert item["status"] == "updated"
    assert item["admin"] is None
    assert item["sections"]["admin"]["skipped"] >= 1
    assert any(s["failed"] for s in item["sections"].values()) is False


async def test_random_password_when_not_provided(client, platform_headers):
    files, data = upload(
        "usc.zip", pack_from_dataset("usc"), dry_run="false", admin_password=""
    )
    res = await client.post(
        "/api/v1/admin/schools/import-pack", headers=platform_headers, files=files, data=data
    )
    assert res.status_code == 200, res.text
    admin = res.json()["results"][0]["admin"]
    if admin is not None:
        assert admin["generated"] is True
        assert len(admin["password"]) >= 8


async def test_non_zip_rejected(client, platform_headers):
    res = await client.post(
        "/api/v1/admin/schools/import-pack",
        headers=platform_headers,
        files={"file": ("pack.txt", b"hello", "text/plain")},
        data={"dry_run": "true"},
    )
    assert res.status_code in (400, 422)


async def test_broken_zip_rejected(client, platform_headers):
    files, data = upload("broken.zip", b"definitely-not-a-zip")
    res = await client.post(
        "/api/v1/admin/schools/import-pack", headers=platform_headers, files=files, data=data
    )
    assert res.status_code in (400, 422)
    assert "zip" in res.text.lower()


async def test_zip_slip_rejected(client, platform_headers):
    """条目里带 ../ 时必须整体拒绝，不能写到临时目录之外。"""
    files, data = upload("evil.zip", zip_bytes({"../evil/meta.json": b"{}"}))
    res = await client.post(
        "/api/v1/admin/schools/import-pack", headers=platform_headers, files=files, data=data
    )
    assert res.status_code in (400, 422)


async def test_empty_zip_rejected(client, platform_headers):
    files, data = upload("empty.zip", zip_bytes({}))
    res = await client.post(
        "/api/v1/admin/schools/import-pack", headers=platform_headers, files=files, data=data
    )
    assert res.status_code in (400, 422)


async def test_zip_without_pack_rejected(client, platform_headers):
    files, data = upload("junk.zip", zip_bytes({"readme.txt": b"nothing here"}))
    res = await client.post(
        "/api/v1/admin/schools/import-pack", headers=platform_headers, files=files, data=data
    )
    assert res.status_code in (400, 422)


async def test_school_admin_forbidden(client, school_admin_headers):
    """学校管理员不能导入数据包（平台级操作）。"""
    files, data = upload("qztc.zip", pack_from_dataset("qztc"))
    res = await client.post(
        "/api/v1/admin/schools/import-pack",
        headers=school_admin_headers,
        files=files,
        data=data,
    )
    assert res.status_code == 403


async def test_short_password_rejected(client, platform_headers):
    files, data = upload(
        "qztc.zip", pack_from_dataset("qztc"), dry_run="false", admin_password="123"
    )
    res = await client.post(
        "/api/v1/admin/schools/import-pack", headers=platform_headers, files=files, data=data
    )
    assert res.status_code in (400, 422)


async def test_import_is_audited(client, platform_headers):
    """导入成功后，该校审计里应能看到 import_school_pack 记录。"""
    schools = (await client.get("/api/v1/admin/schools", headers=platform_headers)).json()
    qztc = next((item for item in schools if item["code"] == "QZTC"), None)
    assert qztc is not None

    audit = await client.get(
        "/api/v1/admin/system/audit-logs",
        headers={**platform_headers, "X-School-Id": qztc["id"]},
        params={"action": "import_school_pack", "page": 1, "size": 20},
    )
    assert audit.status_code == 200, audit.text
    assert audit.json()["total"] >= 1
