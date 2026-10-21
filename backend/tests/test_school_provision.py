"""建校与配置克隆测试：模板 / 克隆 / 空白三种初始化，克隆后数据独立。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_schools_list_has_stats(client, platform_headers):
    res = await client.get("/api/v1/admin/schools", headers=platform_headers)
    assert res.status_code == 200
    items = res.json()
    assert len(items) >= 2
    qmu = next(s for s in items if s["code"] == "QMU")
    assert qmu["campus_count"] >= 1
    assert qmu["student_count"] >= 1
    assert qmu["flow_status"] == "active"


async def test_platform_stats(client, platform_headers):
    res = await client.get("/api/v1/admin/schools/platform/stats", headers=platform_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["school_count"] >= 2
    assert body["student_count"] >= 1
    assert 0 <= body["checkin_rate"] <= 100


async def test_create_school_template_mode(client, platform_headers):
    payload = {
        "name": "云台师范学院",
        "code": "YTTC",
        "short_name": "云师",
        "campuses": [{"name": "主校区", "address": "连云港市海州区云台路 1 号"}],
        "init_mode": "template",
        "admin": {"username": "yttc_admin", "password": "Yttc@12345"},
    }
    res = await client.post("/api/v1/admin/schools", headers=platform_headers, json=payload)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["init_mode"] == "template"
    assert body["stats"]["departments"] == 3
    assert body["stats"]["flow_nodes"] == 6
    assert body["admin"]["username"] == "yttc_admin"

    # 新学校可被独立管理员登录
    login = await client.post(
        "/api/v1/admin/auth/login", json={"username": "yttc_admin", "password": "Yttc@12345"}
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    res = await client.get("/api/v1/admin/school", headers=headers)
    assert res.json()["code"] == "YTTC"

    # 流程为草稿态，不应生效
    res = await client.get("/api/v1/admin/flow/templates", headers=headers)
    items = res.json()["items"]
    assert items and all(t["status"] == "draft" and not t["is_active"] for t in items)


async def test_create_school_blank_mode(client, platform_headers):
    payload = {
        "name": "海州职业技术学院",
        "code": "HZVC",
        "campuses": [{"name": "本部", "address": "连云港市海州区"}],
        "init_mode": "blank",
    }
    res = await client.post("/api/v1/admin/schools", headers=platform_headers, json=payload)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["stats"] == {}
    assert body["admin"] == {}


async def test_duplicate_school_code_rejected(client, platform_headers):
    res = await client.post(
        "/api/v1/admin/schools",
        headers=platform_headers,
        json={"name": "重复代码", "code": "QMU", "init_mode": "blank"},
    )
    assert res.status_code == 409


async def test_clone_config_between_schools(client, platform_headers, demo_school, other_school):
    # LJUT 创建时已用模板初始化；先克隆 QMU 配置
    res = await client.post(
        f"/api/v1/admin/schools/{other_school['id']}/clone-config",
        headers=platform_headers,
        params={"source_school_id": str(demo_school["id"])},
    )
    assert res.status_code == 200, res.text
    stats = res.json()["stats"]
    assert stats["departments"] >= 5
    assert stats["flow_nodes"] >= 7
    assert stats["map_points"] >= 12

    # 克隆后的数据属于目标学校，源学校数量不受影响
    other_headers = {**platform_headers, "X-School-Id": str(other_school["id"])}
    src_headers = {**platform_headers, "X-School-Id": str(demo_school["id"])}
    a = await client.get("/api/v1/admin/school/departments", headers=src_headers)
    b = await client.get("/api/v1/admin/school/departments", headers=other_headers)
    assert a.json()["total"] >= 5 and b.json()["total"] >= 5

    a_ids = {i["id"] for i in a.json()["items"]}
    b_ids = {i["id"] for i in b.json()["items"]}
    assert not (a_ids & b_ids), "克隆后不应共享同一批记录"

    # 克隆的流程为草稿，避免误启用
    tpls = await client.get("/api/v1/admin/flow/templates", headers=other_headers)
    assert any(t["status"] == "draft" for t in tpls.json()["items"])


async def test_clone_skips_secret_configs(client, platform_headers, demo_school, other_school):
    # 在源学校写入一个密钥类配置
    res = await client.put(
        "/api/v1/admin/map/amap-config",
        headers={**platform_headers, "X-School-Id": str(demo_school["id"])},
        json={"js_key": "secret-js-key", "security_code": "secret-code", "web_key": ""},
    )
    assert res.status_code == 200

    res = await client.post(
        f"/api/v1/admin/schools/{other_school['id']}/clone-config",
        headers=platform_headers,
        params={"source_school_id": str(demo_school["id"])},
    )
    stats = res.json()["stats"]
    assert stats.get("configs", 0) == 0

    # 目标学校不应读到源学校的 Key
    res = await client.get(
        "/api/v1/admin/map/amap-config",
        headers={**platform_headers, "X-School-Id": str(other_school["id"])},
    )
    assert res.json()["js_key"] != "secret-js-key"


async def test_clone_from_self_rejected(client, platform_headers, demo_school):
    res = await client.post(
        f"/api/v1/admin/schools/{demo_school['id']}/clone-config",
        headers=platform_headers,
        params={"source_school_id": str(demo_school["id"])},
    )
    assert res.status_code == 422


async def test_create_school_admin_conflict(client, platform_headers, demo_school):
    res = await client.post(
        f"/api/v1/admin/schools/{demo_school['id']}/admins",
        headers=platform_headers,
        json={"username": "qmu_admin", "password": "Another@12345"},
    )
    assert res.status_code == 409


async def test_school_admins_listed(client, platform_headers, demo_school):
    res = await client.get(
        f"/api/v1/admin/schools/{demo_school['id']}/admins", headers=platform_headers
    )
    assert res.status_code == 200
    usernames = {u["username"] for u in res.json()}
    assert "qmu_admin" in usernames and "counselor01" in usernames


async def test_cannot_delete_school_with_students(client, platform_headers, demo_school):
    res = await client.delete(
        f"/api/v1/admin/schools/{demo_school['id']}", headers=platform_headers
    )
    assert res.status_code == 422
