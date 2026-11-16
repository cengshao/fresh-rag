"""现场核销测试：报到单签发、扫码换人、一键核验、防重复。"""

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
    form = {
        f["key"]: ("13800138000" if f.get("type") == "phone" else "测试")
        for f in node["form_fields"]
        if f.get("required")
    }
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
        "method": "qr", "token": card["token"],
    }
    first = await client.post("/api/v1/admin/checkin/confirm", headers=admin_headers, json=payload)
    assert first.status_code == 200, first.text
    assert first.json()["progress_percent"] > 0

    again = await client.post("/api/v1/admin/checkin/confirm", headers=admin_headers, json=payload)
    assert again.status_code == 422


async def test_last_verification_sets_checked_in(client, admin_headers):
    """最后一个必办环节核验通过后，checkin_status 必须变为 checked_in。"""
    sh, _, student = await _student_with_submitted_node(client, admin_headers)
    flow = (await client.get("/api/v1/student/flow", headers=sh)).json()

    # 材料环节：上传两份 → 提交 → 管理员审核材料与环节
    material_node = next(i for i in flow["items"] if i["node_type"] == "material")
    for spec in material_node["required_materials"]:
        if not spec.get("required", True):
            continue
        uploaded = await client.post(
            f"/api/v1/student/flow/{material_node['node_id']}/materials",
            headers=sh,
            files={"file": ("admission.png", PNG, "image/png")},
            data={"material_key": spec["key"], "label": spec["label"]},
        )
        assert uploaded.status_code == 200, uploaded.text
    submitted = await client.post(
        f"/api/v1/student/flow/{material_node['node_id']}/submit",
        headers=sh,
        json={"form_data": {}},
    )
    assert submitted.status_code == 200, submitted.text

    materials = (
        await client.get(f"/api/v1/admin/students/{student['id']}/materials", headers=admin_headers)
    ).json()
    for material in materials:
        if material["status"] == "pending":
            reviewed = await client.post(
                f"/api/v1/admin/students/materials/{material['id']}/review",
                headers=admin_headers,
                json={"status": "approved", "comment": ""},
            )
            assert reviewed.status_code == 200, reviewed.text
    node_reviewed = await client.post(
        f"/api/v1/admin/students/{student['id']}/nodes/{material_node['node_id']}/review",
        headers=admin_headers,
        json={"status": "verified", "reason": ""},
    )
    assert node_reviewed.status_code == 200, node_reviewed.text

    # 宿舍
    dorm_item = next(i for i in flow["items"] if i["code"] == "dorm")
    dorm_form = {f["key"]: "测试" for f in dorm_item["form_fields"] if f.get("required")}
    # 这个用例不测选床，显式声明“到校后由学校分配”，满足宿舍节点提交前置
    dorm_form["dorm_assignment"] = "offline"
    res = await client.post(
        f"/api/v1/student/flow/{dorm_item['node_id']}/submit",
        headers=sh,
        json={"form_data": dorm_form},
    )
    assert res.status_code == 200, res.text

    # 缴费：配置了金额的节点只能通过支付完成，这里走 mock 网关
    pay_item = next(i for i in flow["items"] if i["code"] == "payment")
    order = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": pay_item["node_id"]},
            headers=sh,
        )
    ).json()
    paid = await client.post(
        f"/api/v1/student/payment/orders/{order['out_trade_no']}/mock-pay",
        headers=sh,
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "paid"

    # 现场核验（扫码）
    verify = next(i for i in flow["items"] if i["node_type"] == "verify")
    card = (await client.get("/api/v1/student/checkin/qr", headers=sh)).json()
    confirmed = await client.post(
        "/api/v1/admin/checkin/confirm",
        headers=admin_headers,
        json={
            "student_id": student["id"],
            "node_id": verify["node_id"],
            "method": "qr",
            "token": card["token"],
        },
    )
    assert confirmed.status_code == 200, confirmed.text

    # 部分模板最后一个环节是线下办理（offline），需工作人员再确认一次
    for item in flow["items"]:
        if item["is_required"] and item["node_type"] == "offline":
            offline = await client.post(
                "/api/v1/admin/checkin/confirm",
                headers=admin_headers,
                json={
                    "student_id": student["id"],
                    "node_id": item["node_id"],
                    "method": "manual",
                },
            )
            assert offline.status_code == 200, offline.text

    me = (await client.get("/api/v1/student/auth/me", headers=sh)).json()
    assert me["progress_percent"] == 100
    assert me["checkin_status"] == "checked_in"


async def test_board_returns_metrics(client, admin_headers):
    res = await client.get("/api/v1/admin/checkin/board", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["metrics"]["students_total"] >= 1
    assert isinstance(body["recent"], list)
    assert "queue" in body
