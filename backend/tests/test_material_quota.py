"""材料上传配额：max_count、驳回重传、非法 material_key。"""

from __future__ import annotations

import base64

import pytest

pytestmark = pytest.mark.asyncio

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)

_seq = 0


def _next_no() -> str:
    global _seq
    _seq += 1
    return f"QTA{_seq:07d}"


async def _new_student(client, admin_headers) -> tuple[dict, dict, dict]:
    student_no = _next_no()
    school = (await client.get("/api/v1/admin/school", headers=admin_headers)).json()
    campus = (
        await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)
    ).json()[0]
    depts = (
        await client.get(
            "/api/v1/admin/school/departments/all",
            headers=admin_headers,
            params={"campus_id": campus["id"]},
        )
    ).json()
    majors = (
        await client.get(
            "/api/v1/admin/school/majors/all",
            headers=admin_headers,
            params={"parent_id": depts[0]["id"]},
        )
    ).json()

    created = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={
            "campus_id": campus["id"],
            "student_no": student_no,
            "name": "配额测试生",
            "gender": "女",
            "phone": "13800007777",
            "department_id": depts[0]["id"],
            "major_id": majors[0]["id"],
        },
    )
    assert created.status_code in (200, 201), created.text

    login = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": school["id"],
            "student_no": student_no,
            "password": f"{student_no[-6:]}Qm",
            "consent": True,
        },
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    flow = (await client.get("/api/v1/student/flow", headers=headers)).json()["items"]
    node = next(i for i in flow if i["required_materials"])
    return headers, node, node["required_materials"][0]


async def _upload(client, headers, node_id: str, spec: dict, filename: str = "a.png"):
    return await client.post(
        f"/api/v1/student/flow/{node_id}/materials",
        headers=headers,
        files={"file": (filename, PNG, "image/png")},
        data={"material_key": spec["key"], "label": spec.get("label", "")},
    )


async def test_upload_rejects_material_over_max_count(client, admin_headers):
    headers, node, spec = await _new_student(client, admin_headers)
    max_count = max(1, int(spec.get("max_count") or 1))

    uploaded = []
    for _ in range(max_count):
        res = await _upload(client, headers, node["node_id"], spec)
        assert res.status_code == 200, res.text
        uploaded.append(res.json())

    over = await _upload(client, headers, node["node_id"], spec)
    assert over.status_code == 422, over.text
    assert "最多上传" in over.json()["message"]

    # 驳回一份后释放配额，允许重新上传
    rejected = await client.post(
        f"/api/v1/admin/students/materials/{uploaded[0]['id']}/review",
        headers=admin_headers,
        json={"status": "rejected", "comment": "照片不清晰"},
    )
    assert rejected.status_code == 200, rejected.text

    again = await _upload(client, headers, node["node_id"], spec)
    assert again.status_code == 200, again.text


async def test_upload_rejects_unknown_material_key(client, admin_headers):
    headers, node, _ = await _new_student(client, admin_headers)
    res = await client.post(
        f"/api/v1/student/flow/{node['node_id']}/materials",
        headers=headers,
        files={"file": ("a.png", PNG, "image/png")},
        data={"material_key": "not-configured", "label": "不存在"},
    )
    assert res.status_code == 422, res.text
    assert "未配置" in res.json()["message"]

    materials = (
        await client.get(
            f"/api/v1/student/flow/{node['node_id']}/materials", headers=headers
        )
    ).json()
    assert all(m["material_key"] != "not-configured" for m in materials)
