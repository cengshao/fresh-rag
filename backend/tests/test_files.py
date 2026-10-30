"""文件访问网关测试：签名链接、本人/同校/跨校、公开目录关闭。"""

from __future__ import annotations

import base64
import time

import pytest

pytestmark = pytest.mark.asyncio

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


_seq = 0


def _next_no() -> str:
    """每次生成不重复的 10 位学号，避免测试间唯一约束冲突。"""
    global _seq
    _seq += 1
    return f"2026{_seq:06d}"


async def _new_student_with_material(
    client, admin_headers, *, content_type: str = "image/png"
) -> tuple[dict, dict]:
    """新建一名干净新生并上传一份材料，返回 (学生请求头, 材料)。"""
    student_no = _next_no()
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

    created = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={
            "campus_id": campus["id"], "student_no": student_no, "name": "文件测试生",
            "gender": "女", "phone": "13800008888",
            "department_id": depts[0]["id"], "major_id": majors[0]["id"],
        },
    )
    assert created.status_code in (200, 201), created.text

    login = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": school["id"], "student_no": student_no,
            "password": f"{student_no[-6:]}Qm", "consent": True,
        },
    )
    assert login.status_code == 200, login.text
    sh = {"Authorization": f"Bearer {login.json()['access_token']}"}

    flow = (await client.get("/api/v1/student/flow", headers=sh)).json()["items"]
    node = next(i for i in flow if i["required_materials"])
    spec = node["required_materials"][0]
    upload = await client.post(
        f"/api/v1/student/flow/{node['node_id']}/materials",
        headers=sh,
        files={"file": (f"{spec['key']}.png", PNG, content_type)},
        data={"material_key": spec["key"], "label": spec["label"]},
    )
    assert upload.status_code == 200, upload.text
    return sh, upload.json()


async def test_public_uploads_dir_is_closed(client):
    res = await client.get("/uploads/materials/anything.png")
    assert res.status_code == 404


async def test_signed_url_allows_anonymous_read(client, admin_headers):
    _, material = await _new_student_with_material(client, admin_headers)
    assert material["url"].startswith("/api/v1/files/material/")

    res = await client.get(material["url"])
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("image/")


async def test_missing_token_rejected(client, admin_headers):
    _, material = await _new_student_with_material(client, admin_headers)
    res = await client.get(f"/api/v1/files/material/{material['id']}")
    assert res.status_code == 401


async def test_tampered_signature_rejected(client, admin_headers):
    _, material = await _new_student_with_material(client, admin_headers)
    expires = int(time.time()) + 600
    res = await client.get(f"/api/v1/files/material/{material['id']}?token={expires}.deadbeefdeadbeef")
    assert res.status_code == 401


async def test_owner_can_read_with_bearer(client, admin_headers):
    sh, material = await _new_student_with_material(client, admin_headers)
    res = await client.get(f"/api/v1/files/material/{material['id']}", headers=sh)
    assert res.status_code == 200


async def test_admin_same_school_can_read(client, admin_headers):
    _, material = await _new_student_with_material(client, admin_headers)
    res = await client.get(f"/api/v1/files/material/{material['id']}", headers=admin_headers)
    assert res.status_code == 200


async def test_other_student_forbidden(client, student_headers, admin_headers):
    _, material = await _new_student_with_material(client, admin_headers)
    res = await client.get(f"/api/v1/files/material/{material['id']}", headers=student_headers)
    assert res.status_code == 401


async def test_client_content_type_is_not_trusted(client, admin_headers):
    """上传 .png 却声明 text/html 时，响应仍按扩展名返回 image/png，避免存储型 XSS。"""
    _, material = await _new_student_with_material(client, admin_headers, content_type="text/html")
    res = await client.get(material["url"])
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("image/png")
    assert res.headers["content-disposition"].startswith("inline")


async def test_student_logout_revokes_file_access(client, admin_headers):
    """学生登出后，旧 access 不能继续下载自己的材料。"""
    sh, material = await _new_student_with_material(client, admin_headers)
    assert (
        await client.get(f"/api/v1/files/material/{material['id']}", headers=sh)
    ).status_code == 200

    logout = await client.post("/api/v1/student/auth/logout", headers=sh)
    assert logout.status_code == 200, logout.text

    res = await client.get(f"/api/v1/files/material/{material['id']}", headers=sh)
    assert res.status_code == 401, res.text


async def test_logout_revokes_file_access(client, admin_headers):
    """登出后的 access token 不能继续下载材料。"""
    _, material = await _new_student_with_material(client, admin_headers)
    assert (
        await client.get(f"/api/v1/files/material/{material['id']}", headers=admin_headers)
    ).status_code == 200

    logout = await client.post("/api/v1/admin/auth/logout", headers=admin_headers)
    assert logout.status_code == 200, logout.text

    res = await client.get(f"/api/v1/files/material/{material['id']}", headers=admin_headers)
    assert res.status_code == 401, res.text


async def test_cross_school_admin_forbidden(client, admin_headers):
    """新建一所学校的管理员不能读取启明大学的材料。"""
    _, material = await _new_student_with_material(client, admin_headers)
    created = await client.post(
        "/api/v1/admin/schools",
        headers=admin_headers,
        json={
            "name": "外校测试大学", "code": "OTHR", "short_name": "外校",
            "campuses": [{"name": "主校区", "longitude": 118.8, "latitude": 32.06}],
            "init_mode": "blank",
            "admin": {"username": "other_admin", "password": "Other@12345", "name": "外校管理员"},
        },
    )
    assert created.status_code == 200, created.text

    login = await client.post(
        "/api/v1/admin/auth/login", json={"username": "other_admin", "password": "Other@12345"}
    )
    assert login.status_code == 200
    oh = {"Authorization": f"Bearer {login.json()['access_token']}"}

    res = await client.get(f"/api/v1/files/material/{material['id']}", headers=oh)
    assert res.status_code == 401
