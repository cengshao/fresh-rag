"""合规闭环测试：告知全文、版本校验、首次改密与旧令牌吊销。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

_seq = 0


def _next_no() -> str:
    global _seq
    _seq += 1
    return f"2026{900000 + _seq:06d}"


async def _create_student(client, admin_headers) -> tuple[str, str, str]:
    """返回 (school_id, student_no, 初始密码)。"""
    school = (await client.get("/api/v1/admin/school", headers=admin_headers)).json()
    campus = (await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)).json()[0]
    depts = (
        await client.get(
            "/api/v1/admin/school/departments/all", headers=admin_headers, params={"campus_id": campus["id"]}
        )
    ).json()
    majors = (
        await client.get(
            "/api/v1/admin/school/majors/all", headers=admin_headers, params={"parent_id": depts[0]["id"]}
        )
    ).json()

    student_no = _next_no()
    res = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={
            "campus_id": campus["id"], "student_no": student_no, "name": "合规测试生",
            "gender": "男", "phone": "13800007777",
            "department_id": depts[0]["id"], "major_id": majors[0]["id"],
        },
    )
    assert res.status_code in (200, 201), res.text
    return school["id"], student_no, f"{student_no[-6:]}Qm"


async def _login(client, school_id: str, student_no: str, password: str, **extra):
    payload = {"school_id": school_id, "student_no": student_no, "password": password}
    payload.update(extra)
    return await client.post("/api/v1/student/auth/login", json=payload)


async def test_consent_document_available(client):
    res = await client.get("/api/v1/public/consent")
    assert res.status_code == 200
    body = res.json()
    assert body["version"]
    assert "个人信息处理" in body["title"]
    assert len(body["content"]) > 500


async def test_login_requires_consent(client, admin_headers):
    school_id, no, pwd = await _create_student(client, admin_headers)
    res = await _login(client, school_id, no, pwd, consent=False)
    assert res.status_code == 400
    assert res.json()["code"] == "CONSENT_REQUIRED"


async def test_login_rejects_stale_consent_version(client, admin_headers):
    school_id, no, pwd = await _create_student(client, admin_headers)
    res = await _login(client, school_id, no, pwd, consent=True, consent_version="2019.01")
    assert res.status_code == 400
    assert res.json()["code"] == "CONSENT_REQUIRED"

    current = (await client.get("/api/v1/public/consent")).json()["version"]
    ok = await _login(client, school_id, no, pwd, consent=True, consent_version=current)
    assert ok.status_code == 200


async def test_first_login_requires_password_change_and_revokes_old_token(client, admin_headers):
    school_id, no, pwd = await _create_student(client, admin_headers)
    login = await _login(client, school_id, no, pwd, consent=True)
    assert login.status_code == 200
    body = login.json()
    assert body["must_change_password"] is True

    old_headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert (await client.get("/api/v1/student/auth/me", headers=old_headers)).status_code == 200

    changed = await client.post(
        "/api/v1/student/auth/change-password",
        headers=old_headers,
        json={"old_password": pwd, "new_password": "Brand@2026new"},
    )
    assert changed.status_code == 200, changed.text

    # 旧令牌立即失效
    assert (await client.get("/api/v1/student/auth/me", headers=old_headers)).status_code == 401

    # 旧密码不可再登录，新密码可登录且不再要求改密
    assert (await _login(client, school_id, no, pwd, consent=True)).status_code == 401
    relogin = await _login(client, school_id, no, "Brand@2026new", consent=True)
    assert relogin.status_code == 200
    assert relogin.json()["must_change_password"] is False

    new_headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}
    assert (await client.get("/api/v1/student/auth/me", headers=new_headers)).status_code == 200


async def test_weak_new_password_rejected(client, admin_headers):
    school_id, no, pwd = await _create_student(client, admin_headers)
    login = await _login(client, school_id, no, pwd, consent=True)
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    res = await client.post(
        "/api/v1/student/auth/change-password",
        headers=headers,
        json={"old_password": pwd, "new_password": "12345678"},
    )
    assert res.status_code == 422 or res.status_code == 401
