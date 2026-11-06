"""缴费闭环：下单幂等、回调验签与幂等、金额校验、节点推进。

用 mock 网关的 HMAC 签名构造回调，走的和真实网关完全同一条代码路径。
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select, update

from app.db.session import session_scope
from app.models import FlowNode, PaymentOrder, School, Student, StudentFlowProgress
from app.services.payment import close_expired
from app.services.payment_gateway import get_gateway

pytestmark = pytest.mark.asyncio

AMOUNT = 120000  # 1200.00 元


async def _student(db) -> Student:
    school = (await db.execute(select(School).where(School.code == "QMU"))).scalar_one()
    return (
        await db.execute(
            select(Student).where(
                Student.school_id == school.id, Student.student_no == "2026010101"
            )
        )
    ).scalar_one()


@pytest.fixture
async def payable_node(prepared_db):
    """临时给缴费节点配上金额，并把该生的进度重置为未办理。"""
    async with session_scope() as db:
        student = await _student(db)
        node = (
            await db.execute(
                select(FlowNode).where(FlowNode.node_type == "payment").limit(1)
            )
        ).scalar_one()
        original_config = dict(node.config or {})
        node.config = {**original_config, "amount_fen": AMOUNT}

        progress = (
            await db.execute(
                select(StudentFlowProgress).where(
                    StudentFlowProgress.student_id == student.id,
                    StudentFlowProgress.node_id == node.id,
                )
            )
        ).scalar_one_or_none()
        original_status = progress.status if progress else None
        if progress is not None:
            progress.status = "pending"
            progress.submitted_at = None
        await db.flush()
        node_id = node.id

    yield node_id

    async with session_scope() as db:
        node = await db.get(FlowNode, node_id)
        if node is not None:
            node.config = original_config
        student = await _student(db)
        if original_status and progress is not None:
            await db.execute(
                update(StudentFlowProgress)
                .where(
                    StudentFlowProgress.student_id == student.id,
                    StudentFlowProgress.node_id == node_id,
                )
                .values(status=original_status)
            )
        await db.execute(delete(PaymentOrder).where(PaymentOrder.node_id == node_id))


def _notify_body(order: PaymentOrder, amount_fen: int | None = None) -> tuple[bytes, dict]:
    txn = f"MOCK{uuid.uuid4().hex[:16].upper()}"
    amount = order.amount_fen if amount_fen is None else amount_fen
    body = json.dumps(
        {
            "out_trade_no": order.out_trade_no,
            "amount_fen": amount,
            "transaction_id": txn,
            "success": True,
        }
    ).encode()
    sig = get_gateway().sign(order.out_trade_no, amount, txn)
    return body, {"x-pay-signature": sig}


async def test_create_order_uses_server_side_amount(client, student_headers, payable_node):
    res = await client.post(
        "/api/v1/student/payment/orders",
        json={"node_id": str(payable_node)},
        headers=student_headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["amount_fen"] == AMOUNT
    assert data["amount_yuan"] == "1200.00"
    assert data["status"] == "pending"


async def test_create_order_is_idempotent(client, student_headers, payable_node):
    first = await client.post(
        "/api/v1/student/payment/orders",
        json={"node_id": str(payable_node)},
        headers=student_headers,
    )
    second = await client.post(
        "/api/v1/student/payment/orders",
        json={"node_id": str(payable_node)},
        headers=student_headers,
    )
    assert first.json()["out_trade_no"] == second.json()["out_trade_no"], (
        "重复点击「去支付」不能产生两张单"
    )


async def test_prepay_returns_channel_params(client, student_headers, payable_node):
    order = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": str(payable_node)},
            headers=student_headers,
        )
    ).json()
    res = await client.post(
        f"/api/v1/student/payment/orders/{order['out_trade_no']}/prepay",
        headers=student_headers,
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["prepay"]["channel"] == "mock"
    assert payload["prepay"]["amount_fen"] == AMOUNT


async def test_mock_pay_marks_paid_and_completes_node(
    client, student_headers, payable_node
):
    order = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": str(payable_node)},
            headers=student_headers,
        )
    ).json()

    res = await client.post(
        f"/api/v1/student/payment/orders/{order['out_trade_no']}/mock-pay",
        headers=student_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "paid"
    assert res.json()["transaction_id"].startswith("MOCK")

    async with session_scope() as db:
        student = await _student(db)
        progress = (
            await db.execute(
                select(StudentFlowProgress).where(
                    StudentFlowProgress.student_id == student.id,
                    StudentFlowProgress.node_id == payable_node,
                )
            )
        ).scalar_one()
        assert progress.status == "completed", "支付成功后节点应自动完成"


async def test_notify_is_idempotent(client, student_headers, payable_node):
    order_json = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": str(payable_node)},
            headers=student_headers,
        )
    ).json()

    async with session_scope() as db:
        order = (
            await db.execute(
                select(PaymentOrder).where(
                    PaymentOrder.out_trade_no == order_json["out_trade_no"]
                )
            )
        ).scalar_one()
        body, headers = _notify_body(order)

    first = await client.post("/api/v1/payment/notify/mock", content=body, headers=headers)
    second = await client.post("/api/v1/payment/notify/mock", content=body, headers=headers)

    assert first.status_code == 200 and first.json()["message"] == "OK"
    assert second.status_code == 200 and second.json()["message"] == "REPEAT", (
        "重复回调必须返回成功但不重复入账，否则网关会一直重试"
    )


async def test_notify_rejects_bad_signature(client, student_headers, payable_node):
    order_json = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": str(payable_node)},
            headers=student_headers,
        )
    ).json()

    body = json.dumps(
        {
            "out_trade_no": order_json["out_trade_no"],
            "amount_fen": AMOUNT,
            "transaction_id": "FORGED",
            "success": True,
        }
    ).encode()
    res = await client.post(
        "/api/v1/payment/notify/mock",
        content=body,
        headers={"x-pay-signature": "deadbeef"},
    )
    assert res.status_code == 422, res.text

    async with session_scope() as db:
        order = (
            await db.execute(
                select(PaymentOrder).where(
                    PaymentOrder.out_trade_no == order_json["out_trade_no"]
                )
            )
        ).scalar_one()
        assert order.status == "pending", "验签失败不得改单"


async def test_notify_rejects_amount_mismatch(client, student_headers, payable_node):
    order_json = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": str(payable_node)},
            headers=student_headers,
        )
    ).json()
    async with session_scope() as db:
        order = (
            await db.execute(
                select(PaymentOrder).where(
                    PaymentOrder.out_trade_no == order_json["out_trade_no"]
                )
            )
        ).scalar_one()
        body, headers = _notify_body(order, amount_fen=1)

    res = await client.post("/api/v1/payment/notify/mock", content=body, headers=headers)
    assert res.status_code == 422, res.text


async def test_manual_submit_is_blocked_for_payable_node(
    client, student_headers, payable_node
):
    res = await client.post(
        f"/api/v1/student/flow/{payable_node}/submit",
        json={"form_data": {}, "remark": ""},
        headers=student_headers,
    )
    assert res.status_code == 422, res.text
    assert "在线缴费" in res.json()["message"]


async def test_order_is_scoped_to_owner(client, student_headers, admin_headers, payable_node):
    order = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": str(payable_node)},
            headers=student_headers,
        )
    ).json()

    # 管理端令牌查学生端缴费单：应被鉴权拦住，而不是返回别人的订单
    res = await client.get(
        f"/api/v1/student/payment/orders/{order['out_trade_no']}",
        headers=admin_headers,
    )
    assert res.status_code in (401, 403)


async def test_close_expired_orders(payable_node):
    async with session_scope() as db:
        student = await _student(db)
        stale = PaymentOrder(
            school_id=student.school_id,
            student_id=student.id,
            node_id=payable_node,
            out_trade_no=f"PAYSTALE{uuid.uuid4().hex[:10].upper()}",
            amount_fen=AMOUNT,
            channel="mock",
            status="pending",
            subject="超时关单测试",
            created_at=datetime.now(UTC) - timedelta(hours=2),
        )
        db.add(stale)
        await db.flush()

    async with session_scope() as db:
        closed = await close_expired(db)
        assert closed >= 1
        await db.flush()
        row = (
            await db.execute(
                select(PaymentOrder).where(PaymentOrder.out_trade_no == stale.out_trade_no)
            )
        ).scalar_one()
        assert row.status == "closed"


async def test_amount_in_yuan_is_converted_to_fen():
    """管理端填的是「元」，接口与存储一律用「分」。"""
    from app.services.payment import node_amount_fen

    node = FlowNode(node_type="payment", config={"amount": 1200})
    assert node_amount_fen(node) == 120000

    node.config = {"amount": "0.1"}
    assert node_amount_fen(node) == 10, "浮点换算不能出现 10.000000000000002"

    node.config = {"amount": ""}
    assert node_amount_fen(node) == 0

    node.config = {"amount": None, "amount_fen": 500}
    assert node_amount_fen(node) == 500
