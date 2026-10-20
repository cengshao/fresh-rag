"""管理端接口测试：认证、权限、配置 CRUD、流程编排。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_health(client):
    res = await client.get("/healthz")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


async def test_login_and_me(client, admin_headers):
    res = await client.get("/api/v1/admin/auth/me", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["username"] == "admin"
    assert "*" in body["permissions"]


async def test_login_wrong_password(client):
    res = await client.post(
        "/api/v1/admin/auth/login", json={"username": "admin", "password": "wrong-pass"}
    )
    assert res.status_code == 401
    assert res.json()["code"] == "UNAUTHORIZED"


async def test_requires_token(client):
    res = await client.get("/api/v1/admin/school")
    assert res.status_code == 401


async def test_counselor_cannot_write_school(client):
    login = await client.post(
        "/api/v1/admin/auth/login",
        json={"username": "counselor01", "password": "Counselor@123"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    res = await client.put("/api/v1/admin/school", headers=headers, json={"name": "越权修改"})
    assert res.status_code == 403
    assert res.json()["code"] == "FORBIDDEN"


async def test_school_read_and_update(client, admin_headers):
    res = await client.get("/api/v1/admin/school", headers=admin_headers)
    assert res.status_code == 200
    original = res.json()

    upd = await client.put(
        "/api/v1/admin/school", headers=admin_headers, json={"welcome_text": "测试欢迎语"}
    )
    assert upd.status_code == 200
    assert upd.json()["welcome_text"] == "测试欢迎语"

    await client.put(
        "/api/v1/admin/school", headers=admin_headers, json={"welcome_text": original["welcome_text"]}
    )


async def test_school_rejects_reversed_period(client, admin_headers):
    res = await client.put(
        "/api/v1/admin/school",
        headers=admin_headers,
        json={"report_start": "2026-09-10", "report_end": "2026-09-01"},
    )
    assert res.status_code == 422


async def test_department_crud(client, admin_headers):
    campuses = await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)
    campus_id = campuses.json()[0]["id"]

    created = await client.post(
        "/api/v1/admin/school/departments",
        headers=admin_headers,
        json={"campus_id": campus_id, "name": "测试学院", "code": "TEST", "sort_order": 99},
    )
    assert created.status_code == 201, created.text
    dept_id = created.json()["id"]

    listed = await client.get(
        "/api/v1/admin/school/departments", headers=admin_headers, params={"campus_id": campus_id, "q": "测试学院"}
    )
    assert listed.json()["total"] == 1

    updated = await client.put(
        f"/api/v1/admin/school/departments/{dept_id}",
        headers=admin_headers,
        json={"name": "测试学院（改）"},
    )
    assert updated.json()["name"] == "测试学院（改）"

    deleted = await client.delete(f"/api/v1/admin/school/departments/{dept_id}", headers=admin_headers)
    assert deleted.status_code == 200


async def test_flow_template_lifecycle(client, admin_headers):
    campuses = await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)
    campus_id = campuses.json()[0]["id"]

    payload = {
        "campus_id": campus_id,
        "name": "测试流程",
        "code": "test-flow",
        "nodes": [
            {"code": "a", "name": "第一步", "order_no": 1, "node_type": "form"},
            {"code": "b", "name": "第二步", "order_no": 2, "node_type": "form", "depends_on": ["a"]},
        ],
    }
    created = await client.post("/api/v1/admin/flow/templates", headers=admin_headers, json=payload)
    assert created.status_code == 201, created.text
    tpl = created.json()
    assert tpl["node_count"] == 2
    assert tpl["nodes"][1]["depends_on"] == ["a"]

    bad = await client.post(
        "/api/v1/admin/flow/templates",
        headers=admin_headers,
        json={
            "campus_id": campus_id,
            "name": "环流程",
            "code": "cycle-flow",
            "nodes": [
                {"code": "a", "name": "A", "order_no": 1, "depends_on": ["b"]},
                {"code": "b", "name": "B", "order_no": 2, "depends_on": ["a"]},
            ],
        },
    )
    assert bad.status_code == 422
    assert any("环路" in str(e["message"]) for e in bad.json()["detail"])

    published = await client.post(
        f"/api/v1/admin/flow/templates/{tpl['id']}/publish", headers=admin_headers
    )
    assert published.status_code == 200

    dup = await client.post(
        f"/api/v1/admin/flow/templates/{tpl['id']}/duplicate", headers=admin_headers
    )
    assert dup.status_code == 200
    assert dup.json()["version"] == tpl["version"] + 1

    await client.delete(f"/api/v1/admin/flow/templates/{dup.json()['id']}", headers=admin_headers)
    await client.delete(f"/api/v1/admin/flow/templates/{tpl['id']}", headers=admin_headers)


async def test_map_point_rejects_far_coordinate(client, admin_headers):
    campuses = await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)
    campus_id = campuses.json()[0]["id"]
    res = await client.post(
        "/api/v1/admin/map/points",
        headers=admin_headers,
        json={
            "campus_id": campus_id,
            "name": "远处点位",
            "category": "other",
            "longitude": 100.0,
            "latitude": 20.0,
        },
    )
    assert res.status_code == 422


async def test_knowledge_search_returns_hits(client, admin_headers):
    campuses = await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)
    campus_id = campuses.json()[0]["id"]
    res = await client.post(
        "/api/v1/admin/knowledge/search",
        headers=admin_headers,
        json={"query": "报到需要带哪些材料", "campus_id": campus_id, "rerank_top_n": 5},
    )
    assert res.status_code == 200
    assert "hits" in res.json()


async def test_audit_log_written(client, admin_headers):
    res = await client.get("/api/v1/admin/system/audit-logs", headers=admin_headers, params={"size": 5})
    assert res.status_code == 200
    assert res.json()["total"] >= 1
    assert params_ok(res.json()["items"])


def params_ok(items: list[dict]) -> bool:
    return all("action" in i and "module" in i for i in items)
