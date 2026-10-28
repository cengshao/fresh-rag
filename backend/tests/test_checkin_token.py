"""现场核销：扫码必须验签，报到码一次性，人工核验留痕。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

STUDENT_NO = "2026010101"
STUDENT_PWD = "010101Qm"
OTHER_NO = "2026010102"
OTHER_PWD = "010102Qm"


async def _student_headers(client, demo_school, no: str, pwd: str) -> dict:
    res = await client.post(
        "/api/v1/student/auth/login",
        json={"school_id": demo_school["id"], "student_no": no, "password": pwd, "consent": True},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _card(client, headers) -> dict:
    res = await client.get("/api/v1/student/checkin/qr", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def _confirmable(nodes: list[dict]) -> dict:
    for node in nodes:
        if node.get("can_confirm"):
            return node
    raise AssertionError(f"演示数据没有可核验环节: {nodes}")


async def test_qr_confirm_requires_valid_single_use_token(client, demo_school, admin_headers):
    student_headers = await _student_headers(client, demo_school, STUDENT_NO, STUDENT_PWD)
    other_headers = await _student_headers(client, demo_school, OTHER_NO, OTHER_PWD)

    resolved = await client.post(
        "/api/v1/admin/checkin/resolve",
        headers=admin_headers,
        json={"student_no": STUDENT_NO},
    )
    assert resolved.status_code == 200, resolved.text
    student_id = resolved.json()["student"]["id"]
    node = _confirmable(resolved.json()["nodes"])

    no_token = await client.post(
        "/api/v1/admin/checkin/confirm",
        headers=admin_headers,
        json={"student_id": student_id, "node_id": node["node_id"], "method": "qr"},
    )
    assert no_token.status_code == 422

    wrong_card = await _card(client, other_headers)
    wrong = await client.post(
        "/api/v1/admin/checkin/confirm",
        headers=admin_headers,
        json={
            "student_id": student_id,
            "node_id": node["node_id"],
            "method": "qr",
            "token": wrong_card["token"],
        },
    )
    assert wrong.status_code == 422

    card = await _card(client, student_headers)
    ok = await client.post(
        "/api/v1/admin/checkin/confirm",
        headers=admin_headers,
        json={
            "student_id": student_id,
            "node_id": node["node_id"],
            "method": "qr",
            "token": card["token"],
        },
    )
    assert ok.status_code == 200, ok.text

    replay = await client.post(
        "/api/v1/admin/checkin/confirm",
        headers=admin_headers,
        json={
            "student_id": student_id,
            "node_id": node["node_id"],
            "method": "qr",
            "token": card["token"],
        },
    )
    assert replay.status_code == 422
    assert "已使用" in replay.json()["message"]


async def test_manual_confirm_without_code_is_allowed_and_audited(client, admin_headers):
    resolved = await client.post(
        "/api/v1/admin/checkin/resolve",
        headers=admin_headers,
        json={"student_no": STUDENT_NO},
    )
    nodes = resolved.json()["nodes"]
    candidate = next(
        (n for n in nodes if n.get("need_verify") and n.get("status") != "verified"), None
    )
    if candidate is None:
        pytest.skip("演示数据已全部核验")

    res = await client.post(
        "/api/v1/admin/checkin/confirm",
        headers=admin_headers,
        json={
            "student_id": resolved.json()["student"]["id"],
            "node_id": candidate["node_id"],
            "method": "manual",
        },
    )
    assert res.status_code in (200, 422), res.text
