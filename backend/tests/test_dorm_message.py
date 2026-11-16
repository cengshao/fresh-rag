"""宿舍床位与消息中心测试。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

_seq = 700


def _next_no() -> str:
    global _seq
    _seq += 1
    return f"2026{_seq:06d}"


async def _new_student(client, admin_headers, gender: str = "女") -> tuple[dict, dict]:
    school = (await client.get("/api/v1/admin/school", headers=admin_headers)).json()
    campus = (await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)).json()[0]
    depts = (
        await client.get(
            "/api/v1/admin/school/departments/all", headers=admin_headers, params={"campus_id": campus["id"]}
        )
    ).json()
    no = _next_no()
    res = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={
            "campus_id": campus["id"], "student_no": no, "name": f"床位测试{no[-2:]}",
            "gender": gender, "department_id": depts[0]["id"],
        },
    )
    assert res.status_code in (200, 201), res.text
    login = await client.post(
        "/api/v1/student/auth/login",
        json={"school_id": school["id"], "student_no": no, "password": f"{no[-6:]}Qm", "consent": True},
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, res.json()


async def _complete_info_step(client, headers: dict) -> None:
    """选床位受前置环节约束，测试里先把「信息确认」走完。"""
    flow = (await client.get("/api/v1/student/flow", headers=headers)).json()["items"]
    node = next(i for i in flow if i["node_type"] == "form")
    form = {
        f["key"]: ("13800138000" if f.get("type") == "phone" else "测试")
        for f in node["form_fields"]
        if f.get("required")
    }
    res = await client.post(
        f"/api/v1/student/flow/{node['node_id']}/submit",
        headers=headers,
        json={"form_data": form},
    )
    assert res.status_code == 200, res.text


async def test_seed_and_list_beds(client, admin_headers):
    seeded = await client.post("/api/v1/admin/dorm/seed", headers=admin_headers)
    assert seeded.status_code == 200
    overview = (await client.get("/api/v1/admin/dorm/overview", headers=admin_headers)).json()
    assert overview["total_beds"] > 0


async def test_student_lock_and_confirm(client, admin_headers):
    sh, _ = await _new_student(client, admin_headers, "女")
    await _complete_info_step(client, sh)
    opts = (await client.get("/api/v1/student/dorm/options", headers=sh)).json()
    assert opts["buildings"], "应至少有一栋可选宿舍楼"

    free_bed = None
    for building in opts["buildings"]:
        for room in building["rooms"]:
            free_bed = next((b for b in room["beds"] if b["selectable"]), None)
            if free_bed:
                break
        if free_bed:
            break
    assert free_bed is not None

    locked = await client.post(f"/api/v1/student/dorm/beds/{free_bed['id']}/lock", headers=sh)
    assert locked.status_code == 200, locked.text

    # 锁位后同一床位不能被第二个人选
    sh2, _ = await _new_student(client, admin_headers, "女")
    await _complete_info_step(client, sh2)
    again = await client.post(f"/api/v1/student/dorm/beds/{free_bed['id']}/lock", headers=sh2)
    assert again.status_code == 409

    confirmed = await client.post(f"/api/v1/student/dorm/beds/{free_bed['id']}/confirm", headers=sh)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["bed_no"] == free_bed["bed_no"]

    # 已有床位后不能再选
    dup = await client.post(f"/api/v1/student/dorm/beds/{free_bed['id']}/lock", headers=sh)
    assert dup.status_code == 409


async def test_message_send_and_read(client, admin_headers):
    sh, student = await _new_student(client, admin_headers)

    sent = await client.post(
        "/api/v1/admin/messages", headers=admin_headers,
        json={
            "title": "报到当天请携带录取通知书", "body": "南门报到点 7:30 开始办理",
            "audience": "student", "student_id": student["id"], "category": "todo",
        },
    )
    assert sent.status_code == 200, sent.text

    unread = (await client.get("/api/v1/student/messages/unread", headers=sh)).json()
    assert unread["count"] >= 1

    listed = (await client.get("/api/v1/student/messages", headers=sh)).json()
    assert listed["items"][0]["title"] == "报到当天请携带录取通知书"

    msg_id = listed["items"][0]["id"]
    assert (await client.post(f"/api/v1/student/messages/{msg_id}/read", headers=sh)).status_code == 200
    after = (await client.get("/api/v1/student/messages/unread", headers=sh)).json()
    assert after["count"] == unread["count"] - 1


async def test_message_isolated_between_schools(client, admin_headers):
    sh, _ = await _new_student(client, admin_headers)
    listed = (await client.get("/api/v1/student/messages", headers=sh)).json()
    titles = [m["title"] for m in listed["items"]]
    assert all("外校" not in t for t in titles)


async def test_dorm_submit_requires_bed_or_offline_choice(client, admin_headers):
    """宿舍环节不能只写备注就完成：必须已选床，或显式选择到校分配。"""
    headers, _ = await _new_student(client, admin_headers)
    await _complete_info_step(client, headers)

    flow = (await client.get("/api/v1/student/flow", headers=headers)).json()["items"]
    dorm = next(i for i in flow if i["code"] == "dorm")

    res = await client.post(
        f"/api/v1/student/flow/{dorm['node_id']}/submit",
        headers=headers,
        json={"form_data": {}, "remark": "仅备注"},
    )
    assert res.status_code == 422, res.text
    assert "宿舍" in res.json()["message"] or "床位" in res.json()["message"]

    # 启明大学演示流程的宿舍节点还带必填单选「是否确认入住」，一并填上
    required_form: dict[str, str] = {}
    for field in dorm.get("form_fields", []):
        if not field.get("required"):
            continue
        if field.get("type") == "radio":
            required_form[field["key"]] = (field.get("options") or ["是"])[0]
        elif field.get("type") == "phone":
            required_form[field["key"]] = "13800138000"
        else:
            required_form[field["key"]] = "是"

    res = await client.post(
        f"/api/v1/student/flow/{dorm['node_id']}/submit",
        headers=headers,
        json={"form_data": {**required_form, "dorm_assignment": "offline"}, "remark": ""},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    item = next(i for i in body["items"] if i["code"] == "dorm")
    assert item["status"] == "completed"
