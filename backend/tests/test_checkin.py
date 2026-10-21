"""现场核销测试：报到单签发、扫码换人、一键核验、防重复。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

_seq = 0


def _next_no() -> str:
    global _seq
    _seq += 1
    return f"2026{950000 + _seq:06d}"


async def _student_with_submitted_node(client, admin_headers) -> tuple[dict, dict, dict]:
    """新建学生 → 提交第一个表单环节，返回 (学生头, school, 学生)。"""
    school = (await client.get("/api/v1/admin/school", headers=admin_headers)).json()
    campus = (await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)).json()[0]
    depts = (
        await client.get(
            "/api/v1/admin/school/departments/all", headers=admin_headers, params={"campus_id": campus["id"]}
        )
    ).json()
    no = _next_no()
    created = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={
            "campus_id": campus["id"], "student_no": no, "name": "核销测试生", "gender": "女",
            "department_id": depts[0]["id"],
        },
    )
    assert created.status_code in (200, 201), created.text
    student = created.json()

    login = await client.post(
        "/api/v1/student/auth/login",
        json={"school_id": school["id"], "student_no": no, "password": f"{no[-6:]}Qm", "consent": True},
    )
    sh = {"Authorization": f"Bearer {login.json()['access_token']}"}

    flow = (await client.get("/api/v1/student/flow", headers=sh)).json()["items"]
    node = next(i for i in flow if i["node_type"] == "form")
    form = {f["key"]: "测试" for f in node["form_fields"] if f.get("required")}
    res = await client.post(
        f"/api/v1/student/flow/{node['node_id']}/submit", headers=sh, json={"form_data": form}
    )
    assert res.status_code == 200, res.text
    return sh, school, student


async def test_qr_card_issued_for_student(client, admin_headers):
    sh, _, _ = await _student_with_submitted_node(client, admin_headers)
    res = await client.get("/api/v1/student/checkin/qr", headers=sh)
    assert res.status_code == 200
    body = res.json()
    assert body["qr_svg"].startswith("data:image/svg+xml;base64,")
    assert body["expires_in"] == 60
    assert body["token"]
    assert len(body["nodes"]) >= 3


async def test_resolve_by_token_and_student_no(client, admin_headers):
    sh, _, student = await _student_with_submitted_node(client, admin_headers)
    card = (await client.get("/api/v1/student/checkin/qr", headers=sh)).json()

    by_token = await client.post(
        "/api/v1/admin/checkin/resolve", headers=admin_headers, json={"token": card["token"]}
    )
    assert by_token.status_code == 200, by_token.text
    assert by_token.json()["student"]["student_no"] == student["student_no"]

    by_no = await client.post(
        "/api/v1/admin/checkin/resolve", headers=admin_headers,
        json={"student_no": student["student_no"]},
    )
    assert by_no.status_code == 200
    assert by_no.json()["student"]["name"] == "核销测试生"


async def test_resolve_rejects_invalid_token(client, admin_headers):
    res = await client.post(
        "/api/v1/admin/checkin/resolve", headers=admin_headers, json={"token": "not-a-token"}
    )
    assert res.status_code == 422


async def test_confirm_node_then_repeat_rejected(client, admin_headers):
    sh, _, student = await _student_with_submitted_node(client, admin_headers)
    card = (await client.get("/api/v1/student/checkin/qr", headers=sh)).json()
    # 现场核验节点由工作人员直接确认，不要求新生先提交
    target = next((n for n in card["nodes"] if n["node_type"] == "verify"), None)
    if target is None:
        pytest.skip("当前演示流程没有现场核验环节")

    payload = {
        "student_id": student["id"], "node_id": target["node_id"],
        "method": "qr", "jti": card["jti"],
    }
    first = await client.post("/api/v1/admin/checkin/confirm", headers=admin_headers, json=payload)
    assert first.status_code == 200, first.text
    assert first.json()["progress_percent"] > 0

    again = await client.post("/api/v1/admin/checkin/confirm", headers=admin_headers, json=payload)
    assert again.status_code == 422


async def test_board_returns_metrics(client, admin_headers):
    res = await client.get("/api/v1/admin/checkin/board", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["metrics"]["students_total"] >= 1
    assert isinstance(body["recent"], list)
    assert "queue" in body
