"""回归测试：审核通过即解锁、宿舍选床前置校验、手机号格式校验。

这些用例都用「新建的干净新生」跑，避免改动演示学生状态影响其它用例。
"""

from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.asyncio

INFO_FORM = {
    "name": "测试新生",
    "phone": "13800138000",
    "emergency_contact": "测试家长",
    "emergency_phone": "13900139000",
}


async def _new_student(client, admin_headers, demo_campus_id: str, tag: str) -> str:
    student_no = f"2099{tag}{uuid.uuid4().hex[:4].upper()}"
    res = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={
            "campus_id": demo_campus_id,
            "student_no": student_no,
            "name": "测试新生",
            "gender": "女",
        },
    )
    assert res.status_code == 201, res.text
    return student_no


async def _login(client, demo_school: dict, student_no: str) -> dict:
    res = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": str(demo_school["id"]),
            "student_no": student_no,
            "password": student_no[-6:] + "Qm",
            "consent": True,
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _flow(client, headers) -> dict:
    res = await client.get("/api/v1/student/flow", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def _item(flow: dict, code: str) -> dict:
    return next(i for i in flow["items"] if i["code"] == code)


async def test_blocked_by_uses_chinese_node_name(client, admin_headers, demo_school, demo_campus_id):
    student_no = await _new_student(client, admin_headers, demo_campus_id, "A")
    headers = await _login(client, demo_school, student_no)

    material = _item(await _flow(client, headers), "material")
    assert material["blocked_by_codes"] == ["info"]
    assert material["blocked_by"] == ["信息确认"], "锁定原因必须展示中文环节名"


async def test_all_materials_approved_auto_verifies_node(
    client, admin_headers, demo_school, demo_campus_id
):
    """管理员把必填材料全部审过，环节应自动通过，下一步即时解锁。"""
    student_no = await _new_student(client, admin_headers, demo_campus_id, "B")
    headers = await _login(client, demo_school, student_no)

    info = _item(await _flow(client, headers), "info")
    res = await client.post(
        f"/api/v1/student/flow/{info['node_id']}/submit",
        headers=headers,
        json={"form_data": INFO_FORM, "remark": ""},
    )
    assert res.status_code == 200, res.text

    material = _item(await _flow(client, headers), "material")
    for key in ("admission", "id_card", "photo"):
        res = await client.post(
            f"/api/v1/student/flow/{material['node_id']}/materials",
            headers=headers,
            data={"material_key": key, "label": key},
            files={"file": ("a.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")},
        )
        assert res.status_code == 200, res.text
    res = await client.post(
        f"/api/v1/student/flow/{material['node_id']}/submit",
        headers=headers,
        json={"form_data": {}, "remark": ""},
    )
    assert res.status_code == 200, res.text
    flow = await _flow(client, headers)
    assert _item(flow, "material")["status"] == "submitted"
    assert _item(flow, "verify")["can_submit"] is False

    student_id = (
        await client.get(
            "/api/v1/admin/students", headers=admin_headers, params={"q": student_no}
        )
    ).json()["items"][0]["id"]
    materials = (
        await client.get(
            f"/api/v1/admin/students/{student_id}/materials", headers=admin_headers
        )
    ).json()
    # 只审前两份：环节仍待核验
    for row in materials[:2]:
        res = await client.post(
            f"/api/v1/admin/students/materials/{row['id']}/review",
            headers=admin_headers,
            json={"status": "approved", "comment": ""},
        )
        assert res.status_code == 200, res.text
    flow = await _flow(client, headers)
    assert _item(flow, "material")["status"] == "submitted"
    assert _item(flow, "verify")["can_submit"] is False

    # 最后一份也通过：环节自动核验，现场核验解锁
    last = materials[2]
    res = await client.post(
        f"/api/v1/admin/students/materials/{last['id']}/review",
        headers=admin_headers,
        json={"status": "approved", "comment": ""},
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "approved", "审核接口必须真的落库变更状态"
    flow = await _flow(client, headers)
    assert _item(flow, "material")["status"] == "verified"
    assert _item(flow, "material")["can_submit"] is False
    assert _item(flow, "verify")["blocked_by"] == []
    assert _item(flow, "verify")["can_submit"] is True


async def test_verify_node_blocked_until_materials_reviewed(
    client, admin_headers, demo_school, demo_campus_id
):
    """材料还在待审核时点「环节通过」应被拒绝，避免环节已核验、材料却待审核的矛盾态。"""
    student_no = await _new_student(client, admin_headers, demo_campus_id, "D")
    headers = await _login(client, demo_school, student_no)

    info = _item(await _flow(client, headers), "info")
    res = await client.post(
        f"/api/v1/student/flow/{info['node_id']}/submit",
        headers=headers,
        json={"form_data": INFO_FORM, "remark": ""},
    )
    assert res.status_code == 200, res.text

    material = _item(await _flow(client, headers), "material")
    for key in ("admission", "id_card", "photo"):
        res = await client.post(
            f"/api/v1/student/flow/{material['node_id']}/materials",
            headers=headers,
            data={"material_key": key, "label": key},
            files={"file": ("a.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")},
        )
        assert res.status_code == 200, res.text
    res = await client.post(
        f"/api/v1/student/flow/{material['node_id']}/submit",
        headers=headers,
        json={"form_data": {}, "remark": ""},
    )
    assert res.status_code == 200, res.text

    student_id = (
        await client.get(
            "/api/v1/admin/students", headers=admin_headers, params={"q": student_no}
        )
    ).json()["items"][0]["id"]

    res = await client.post(
        f"/api/v1/admin/students/{student_id}/nodes/{material['node_id']}/review",
        headers=admin_headers,
        json={"status": "verified", "reason": ""},
    )
    assert res.status_code == 422, res.text
    assert "待审核" in res.json()["message"], res.text

    flow = await _flow(client, headers)
    assert _item(flow, "material")["status"] == "submitted"


async def test_rejected_material_sends_node_back(client, admin_headers, demo_school, demo_campus_id):
    """必填材料被驳回时环节回到「已驳回」，新生才能重新上传并再次提交。"""
    student_no = await _new_student(client, admin_headers, demo_campus_id, "C")
    headers = await _login(client, demo_school, student_no)
    info = _item(await _flow(client, headers), "info")
    await client.post(
        f"/api/v1/student/flow/{info['node_id']}/submit",
        headers=headers,
        json={"form_data": INFO_FORM, "remark": ""},
    )
    material = _item(await _flow(client, headers), "material")
    for key in ("admission", "id_card", "photo"):
        await client.post(
            f"/api/v1/student/flow/{material['node_id']}/materials",
            headers=headers,
            data={"material_key": key, "label": key},
            files={"file": ("a.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")},
        )
    await client.post(
        f"/api/v1/student/flow/{material['node_id']}/submit",
        headers=headers,
        json={"form_data": {}, "remark": ""},
    )

    student_id = (
        await client.get(
            "/api/v1/admin/students", headers=admin_headers, params={"q": student_no}
        )
    ).json()["items"][0]["id"]
    row = (
        await client.get(
            f"/api/v1/admin/students/{student_id}/materials", headers=admin_headers
        )
    ).json()[0]
    res = await client.post(
        f"/api/v1/admin/students/materials/{row['id']}/review",
        headers=admin_headers,
        json={"status": "rejected", "comment": "照片模糊，请重新拍摄"},
    )
    assert res.status_code == 200, res.text
    flow = await _flow(client, headers)
    node = _item(flow, "material")
    assert node["status"] == "rejected"
    assert "重新上传" in node["reject_reason"]
    # 直接重新提交会被必填材料拦住，必须先补传被驳回的那份
    res = await client.post(
        f"/api/v1/student/flow/{node['node_id']}/submit",
        headers=headers,
        json={"form_data": {}, "remark": ""},
    )
    assert res.status_code == 422, res.text
    assert "必填材料" in res.json()["message"]


async def test_dorm_options_locked_before_previous_step(
    client, admin_headers, demo_school, demo_campus_id
):
    student_no = await _new_student(client, admin_headers, demo_campus_id, "D")
    headers = await _login(client, demo_school, student_no)

    res = await client.get("/api/v1/student/dorm/options", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["locked"] is True
    assert body["buildings"] == []
    assert "信息确认" in body["lock_reason"]

    res = await client.post(
        f"/api/v1/student/dorm/beds/{uuid.uuid4()}/lock", headers=headers
    )
    assert res.status_code == 422, res.text
    assert "请先完成" in res.json()["message"]

    info = _item(await _flow(client, headers), "info")
    res = await client.post(
        f"/api/v1/student/flow/{info['node_id']}/submit",
        headers=headers,
        json={"form_data": INFO_FORM, "remark": ""},
    )
    assert res.status_code == 200, res.text

    body = (await client.get("/api/v1/student/dorm/options", headers=headers)).json()
    assert body["locked"] is False
    assert body["buildings"]


async def test_phone_must_be_11_digits(client, admin_headers, demo_school, demo_campus_id):
    student_no = await _new_student(client, admin_headers, demo_campus_id, "E")
    headers = await _login(client, demo_school, student_no)
    info = _item(await _flow(client, headers), "info")

    bad = dict(INFO_FORM, phone="1380013800")
    res = await client.post(
        f"/api/v1/student/flow/{info['node_id']}/submit",
        headers=headers,
        json={"form_data": bad, "remark": ""},
    )
    assert res.status_code == 422, res.text
    assert "11 位手机号" in res.json()["message"]

    # 带空格/短横线粘贴进来的号码应被规范化后通过
    ok = dict(INFO_FORM, phone="138 0013-8000")
    res = await client.post(
        f"/api/v1/student/flow/{info['node_id']}/submit",
        headers=headers,
        json={"form_data": ok, "remark": ""},
    )
    assert res.status_code == 200, res.text
    saved = _item(await _flow(client, headers), "info")["form_data"]
    assert saved["phone"] == "13800138000"
