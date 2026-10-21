"""跨校隔离测试：越权读写、campus 注入、停用学校、缺失学校头。

原则：跨校访问一律 404（不泄露存在性），平台级接口对学校管理员一律 403。
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_platform_admin_requires_school_header(client, platform_headers):
    res = await client.get("/api/v1/admin/school", headers=platform_headers)
    assert res.status_code == 400
    assert res.json()["code"] == "SCHOOL_REQUIRED"

    res = await client.get("/api/v1/admin/flow/templates", headers=platform_headers)
    assert res.status_code == 400


async def test_school_admin_cannot_list_schools(client, school_admin_headers):
    res = await client.get("/api/v1/admin/schools", headers=school_admin_headers)
    assert res.status_code == 403
    res = await client.post(
        "/api/v1/admin/schools", headers=school_admin_headers, json={"name": "x", "code": "X1"}
    )
    assert res.status_code == 403


async def test_school_admin_cannot_switch_school(client, school_admin_headers, other_school):
    res = await client.get(
        "/api/v1/admin/school",
        headers={**school_admin_headers, "X-School-Id": str(other_school["id"])},
    )
    assert res.status_code == 404


async def test_department_not_visible_across_schools(
    client, admin_headers, other_admin_headers, demo_campus_id
):
    created = await client.post(
        "/api/v1/admin/school/departments",
        headers=admin_headers,
        json={"campus_id": demo_campus_id, "name": "隔离测试学院", "code": "ISO"},
    )
    assert created.status_code == 201, created.text
    dept_id = created.json()["id"]

    # B 校管理员读、改、删都应 404
    res = await client.get(f"/api/v1/admin/school/departments/{dept_id}", headers=other_admin_headers)
    assert res.status_code == 404
    res = await client.put(
        f"/api/v1/admin/school/departments/{dept_id}",
        headers=other_admin_headers,
        json={"name": "越权改名"},
    )
    assert res.status_code == 404
    res = await client.delete(f"/api/v1/admin/school/departments/{dept_id}", headers=other_admin_headers)
    assert res.status_code == 404

    # 列表里也不应出现
    res = await client.get(
        "/api/v1/admin/school/departments", headers=other_admin_headers, params={"q": "隔离测试学院"}
    )
    assert res.json()["total"] == 0

    await client.delete(f"/api/v1/admin/school/departments/{dept_id}", headers=admin_headers)


async def test_campus_injection_blocked(client, admin_headers, other_school):
    # 取得 B 校的校区 id
    res = await client.get(
        f"/api/v1/admin/schools/{other_school['id']}/campuses", headers=admin_headers
    )
    assert res.status_code == 200, res.text
    foreign_campus = res.json()[0]["id"]

    # 用 B 校校区创建 A 校院系 → 404
    res = await client.post(
        "/api/v1/admin/school/departments",
        headers=admin_headers,
        json={"campus_id": foreign_campus, "name": "注入学院", "code": "INJ"},
    )
    assert res.status_code == 404

    # 用 B 校校区查询 A 校地图 → 404
    res = await client.get(
        "/api/v1/admin/map/points", headers=admin_headers, params={"campus_id": foreign_campus}
    )
    assert res.status_code == 404


async def test_flow_template_not_visible_across_schools(
    client, admin_headers, other_admin_headers, demo_campus_id
):
    res = await client.get("/api/v1/admin/flow/templates", headers=admin_headers)
    assert res.status_code == 200
    items = res.json()["items"]
    assert items, "启明大学应存在流程模板"
    tpl_id = items[0]["id"]

    res = await client.get(f"/api/v1/admin/flow/templates/{tpl_id}", headers=other_admin_headers)
    assert res.status_code == 404
    res = await client.post(
        f"/api/v1/admin/flow/templates/{tpl_id}/publish", headers=other_admin_headers
    )
    assert res.status_code == 404


async def test_student_not_visible_across_schools(client, admin_headers, other_admin_headers):
    students = await client.get("/api/v1/admin/students", headers=admin_headers)
    assert students.status_code == 200
    assert students.json()["total"] >= 1
    sid = students.json()["items"][0]["id"]

    res = await client.get(f"/api/v1/admin/students/{sid}", headers=other_admin_headers)
    assert res.status_code == 404
    res = await client.get(f"/api/v1/admin/students/{sid}/materials", headers=other_admin_headers)
    assert res.status_code == 404

    # B 校列表为空
    res = await client.get("/api/v1/admin/students", headers=other_admin_headers)
    assert res.json()["total"] == 0


async def test_material_review_blocked_across_schools(
    client, admin_headers, other_admin_headers
):
    pending = await client.get("/api/v1/admin/students/pending/reviews", headers=admin_headers)
    assert pending.status_code == 200
    materials = pending.json()["materials"]
    if not materials:
        pytest.skip("演示数据没有待审材料")
    res = await client.post(
        f"/api/v1/admin/students/materials/{materials[0]['id']}/review",
        headers=other_admin_headers,
        json={"status": "approved", "comment": "越权"},
    )
    assert res.status_code == 404


async def test_knowledge_scoped_to_school(client, admin_headers, other_admin_headers):
    res = await client.get("/api/v1/admin/knowledge/documents", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["total"] >= 1

    res = await client.get("/api/v1/admin/knowledge/documents", headers=other_admin_headers)
    assert res.json()["total"] == 0

    # 用 A 校文档 id 在 B 校上下文查看切片 → 404
    doc_id = (await client.get("/api/v1/admin/knowledge/documents", headers=admin_headers)).json()[
        "items"
    ][0]["id"]
    res = await client.get(
        f"/api/v1/admin/knowledge/documents/{doc_id}/chunks", headers=other_admin_headers
    )
    assert res.status_code == 404


async def test_suspended_school_blocks_login_and_api(
    client, platform_headers, other_school, other_admin_headers
):
    school_id = str(other_school["id"])
    res = await client.post(
        f"/api/v1/admin/schools/{school_id}/status",
        headers=platform_headers,
        params={"status": "suspended"},
    )
    assert res.status_code == 200

    # 学校管理员无法登录
    login = await client.post(
        "/api/v1/admin/auth/login", json={"username": "ljut_admin", "password": "Ljut@12345"}
    )
    assert login.status_code == 403
    assert login.json()["code"] == "SCHOOL_SUSPENDED"

    # 已登录的令牌也不能继续写
    res = await client.get("/api/v1/admin/school", headers=other_admin_headers)
    assert res.status_code in (401, 403)

    # 平台超管可读，但只读
    res = await client.get(
        "/api/v1/admin/school", headers={**platform_headers, "X-School-Id": school_id}
    )
    assert res.status_code == 200
    res = await client.put(
        "/api/v1/admin/school",
        headers={**platform_headers, "X-School-Id": school_id},
        json={"name": "停用后改名"},
    )
    assert res.status_code == 403

    # 恢复
    res = await client.post(
        f"/api/v1/admin/schools/{school_id}/status",
        headers=platform_headers,
        params={"status": "active"},
    )
    assert res.status_code == 200


async def test_public_endpoints_isolated_by_school(client, demo_school, other_school):
    a = await client.get("/api/v1/public/school", params={"school_id": str(demo_school["id"])})
    b = await client.get("/api/v1/public/school", params={"school_id": str(other_school["id"])})
    assert a.json()["code"] == "QMU" and b.json()["code"] == "LJUT"

    # A 校公告不应出现在 B 校
    a_notices = await client.get(
        "/api/v1/public/notices", params={"school_id": str(demo_school["id"])}
    )
    b_notices = await client.get(
        "/api/v1/public/notices", params={"school_id": str(other_school["id"])}
    )
    a_ids = {n["id"] for n in a_notices.json()}
    b_ids = {n["id"] for n in b_notices.json()}
    # 平台公告（school_id 为空）会同时出现在两校，因此只要求「本校公告不互相泄漏」
    assert a_ids - b_ids, "A 校应有 B 校看不到的本校公告"


async def test_student_same_no_across_schools(client, demo_school, other_school, admin_headers):
    # 在 B 校创建与 A 校同学号的新生，应成功（唯一约束是 school_id + student_no）
    campuses = await client.get(
        f"/api/v1/admin/schools/{other_school['id']}/campuses", headers=admin_headers
    )
    campus_id = campuses.json()[0]["id"]
    res = await client.post(
        "/api/v1/admin/students",
        headers={**admin_headers, "X-School-Id": str(other_school["id"])},
        json={
            "campus_id": campus_id, "student_no": "2026010101", "name": "同名学号",
            "gender": "男", "phone": "13800000000",
        },
    )
    assert res.status_code == 201, res.text

    # 同校内重复学号应被拒绝
    res = await client.post(
        "/api/v1/admin/students",
        headers={**admin_headers, "X-School-Id": str(other_school["id"])},
        json={
            "campus_id": campus_id, "student_no": "2026010101", "name": "重复学号",
            "gender": "男", "phone": "13800000001",
        },
    )
    assert res.status_code == 422


async def test_audit_log_carries_school(client, admin_headers, platform_headers):
    res = await client.get("/api/v1/admin/system/audit-logs", headers=admin_headers)
    assert res.status_code == 200
    items = res.json()["items"]
    assert items
    assert all(i.get("school_name") for i in items[:5])
