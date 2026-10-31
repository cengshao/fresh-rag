"""针对审查问题的回归测试。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest

from app.db.session import session_scope
from app.models import Material

pytestmark = pytest.mark.asyncio


async def _login(client, username: str, password: str) -> dict:
    res = await client.post(
        "/api/v1/admin/auth/login", json={"username": username, "password": password}
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def test_active_flow_nodes_cannot_be_edited_in_place(client, admin_headers):
    """已发布/启用中的流程不能原地改节点，否则会级联清空学生进度。"""
    listed = (
        await client.get(
            "/api/v1/admin/flow/templates", headers=admin_headers, params={"size": 100}
        )
    ).json()
    active = next((tpl for tpl in listed["items"] if tpl["is_active"]), None)
    if active is None:
        pytest.skip("演示数据没有启用中的流程")

    detail = (
        await client.get(
            f"/api/v1/admin/flow/templates/{active['id']}", headers=admin_headers
        )
    ).json()
    res = await client.put(
        f"/api/v1/admin/flow/templates/{active['id']}",
        headers=admin_headers,
        json={"nodes": detail["nodes"]},
    )
    assert res.status_code == 409, res.text
    assert "复制为新版本" in res.json()["message"]


async def test_counselor_review_material_respects_department(client, admin_headers):
    """院系管理员审核本院系材料不能 500，也不能审核别院系材料。"""
    counselor = await _login(client, "counselor01", "Counselor@123")
    mine = (
        await client.get(
            "/api/v1/admin/students", headers=counselor, params={"size": 100}
        )
    ).json()
    assert mine["items"], "辅导员名下至少应有一名新生"
    own = mine["items"][0]

    all_rows = (
        await client.get(
            "/api/v1/admin/students", headers=admin_headers, params={"size": 100}
        )
    ).json()
    outsider = next(
        item for item in all_rows["items"] if item["department_name"] != own["department_name"]
    )

    async with session_scope() as db:
        own_material = Material(
            id=uuid.uuid4(),
            student_id=uuid.UUID(own["id"]),
            label="本院系材料",
            file_name="own.pdf",
            file_path="",
            status="pending",
        )
        other_material = Material(
            id=uuid.uuid4(),
            student_id=uuid.UUID(outsider["id"]),
            label="他院系材料",
            file_name="other.pdf",
            file_path="",
            status="pending",
        )
        db.add_all([own_material, other_material])

    own_res = await client.post(
        f"/api/v1/admin/students/materials/{own_material.id}/review",
        headers=counselor,
        json={"status": "approved", "comment": "通过"},
    )
    assert own_res.status_code == 200, own_res.text
    assert own_res.json()["status"] == "approved"

    other_res = await client.post(
        f"/api/v1/admin/students/materials/{other_material.id}/review",
        headers=counselor,
        json={"status": "approved", "comment": "越权"},
    )
    assert other_res.status_code == 404, other_res.text


async def test_appointment_rejects_node_from_other_school(
    client, student_headers, other_admin_headers
):
    """学生不能拿别校流程节点创建预约。"""
    listed = (
        await client.get(
            "/api/v1/admin/flow/templates", headers=other_admin_headers, params={"size": 100}
        )
    ).json()
    if not listed["items"]:
        pytest.skip("目标学校没有流程模板")
    detail = (
        await client.get(
            f"/api/v1/admin/flow/templates/{listed['items'][0]['id']}",
            headers=other_admin_headers,
        )
    ).json()
    if not detail["nodes"]:
        pytest.skip("目标学校流程没有节点")

    node_id = detail["nodes"][0]["id"]
    slot = (datetime.now() + timedelta(days=2)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    res = await client.post(
        "/api/v1/student/appointments",
        headers=student_headers,
        json={"node_id": node_id, "slot_start": slot.isoformat()},
    )
    assert res.status_code == 404, res.text


async def test_soft_deleted_student_is_excluded_from_report_and_checkin(
    client, admin_headers, demo_campus_id
):
    """软删除学生不应继续出现在报表与现场核销中。"""
    no = f"2026{uuid.uuid4().hex[:6]}"
    created = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={"campus_id": demo_campus_id, "student_no": no, "name": "已删除测试生"},
    )
    assert created.status_code in (200, 201), created.text
    total_before = (
        await client.get("/api/v1/admin/reports/overview", headers=admin_headers)
    ).json()["total"]

    deleted = await client.delete(
        f"/api/v1/admin/students/{created.json()['id']}", headers=admin_headers
    )
    assert deleted.status_code == 200, deleted.text

    total_after = (
        await client.get("/api/v1/admin/reports/overview", headers=admin_headers)
    ).json()["total"]
    assert total_after == total_before - 1

    resolved = await client.post(
        "/api/v1/admin/checkin/resolve",
        headers=admin_headers,
        json={"student_no": no},
    )
    assert resolved.status_code == 404, resolved.text
