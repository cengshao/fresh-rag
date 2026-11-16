"""差异化收费、减免、退款、超时关单后到账、回调限流。

这些是「一个节点一个价」版本覆盖不到的地方：
- 按专业 / 宿舍类型匹配收费项
- 绿色通道学生免缴标记项
- 全额减免时不产生支付单、节点直接完成
- 订单已超时关闭但钱仍到账
- 退款后节点回退
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from app.api.v1 import payment as payment_api
from app.db.session import session_scope
from app.models import (
    Department,
    FeeItem,
    FlowNode,
    Major,
    PaymentOrder,
    School,
    Student,
    StudentFlowProgress,
    StudentRequest,
)
from app.services.payment_gateway import get_gateway

pytestmark = pytest.mark.asyncio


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
async def fee_ctx(prepared_db):
    """准备一个缴费节点 + 学生，并保证学生有专业（否则专业匹配无从验证）。"""
    ctx: dict = {}
    async with session_scope() as db:
        student = await _student(db)
        node = (
            await db.execute(
                select(FlowNode).where(FlowNode.node_type == "payment").limit(1)
            )
        ).scalar_one()

        original_major = student.major_id
        if student.major_id is None:
            major = (
                await db.execute(
                    select(Major)
                    .join(Department, Department.id == Major.department_id)
                    .where(Department.school_id == student.school_id)
                    .limit(1)
                )
            ).scalar_one()
            student.major_id = major.id
            await db.flush()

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

        ctx = {
            "node_id": node.id,
            "student_id": student.id,
            "school_id": student.school_id,
            "major_id": student.major_id,
            "original_major": original_major,
            "original_config": dict(node.config or {}),
            "original_status": original_status,
        }

    yield ctx

    async with session_scope() as db:
        await db.execute(delete(FeeItem).where(FeeItem.node_id == ctx["node_id"]))
        await db.execute(
            delete(PaymentOrder).where(PaymentOrder.node_id == ctx["node_id"])
        )
        await db.execute(
            delete(StudentRequest).where(
                StudentRequest.student_id == ctx["student_id"],
                StudentRequest.request_type == "green_channel",
            )
        )
        node = await db.get(FlowNode, ctx["node_id"])
        if node is not None:
            node.config = ctx["original_config"]
        student = await db.get(Student, ctx["student_id"])
        if student is not None and student.major_id != ctx["original_major"]:
            student.major_id = ctx["original_major"]
        if ctx["original_status"]:
            progress = (
                await db.execute(
                    select(StudentFlowProgress).where(
                        StudentFlowProgress.student_id == ctx["student_id"],
                        StudentFlowProgress.node_id == ctx["node_id"],
                    )
                )
            ).scalar_one_or_none()
            if progress is not None:
                progress.status = ctx["original_status"]


async def _add_fee(ctx, **kwargs) -> None:
    async with session_scope() as db:
        db.add(
            FeeItem(
                school_id=ctx["school_id"],
                node_id=ctx["node_id"],
                amount_fen=kwargs.get("amount_fen", 0),
                name=kwargs.get("name", "收费项"),
                major_id=kwargs.get("major_id"),
                room_type=kwargs.get("room_type", ""),
                exempt_for_aid=kwargs.get("exempt_for_aid", False),
            )
        )
        await db.flush()


async def test_fee_items_filter_by_major(client, student_headers, fee_ctx):
    """通用项 + 本专业项命中，他专业项不命中。"""
    await _add_fee(fee_ctx, name="住宿费", amount_fen=120000)
    await _add_fee(fee_ctx, name="本专业学费", amount_fen=500000, major_id=fee_ctx["major_id"])

    async with session_scope() as db:
        other_major = (
            await db.execute(
                select(Major.id)
                .join(Department, Department.id == Major.department_id)
                .where(
                    Department.school_id == fee_ctx["school_id"],
                    Major.id != fee_ctx["major_id"],
                )
                .limit(1)
            )
        ).scalar_one_or_none()
    if other_major is not None:
        await _add_fee(fee_ctx, name="他专业学费", amount_fen=900000, major_id=other_major)

    res = await client.get(
        "/api/v1/student/payment/quote",
        params={"node_id": str(fee_ctx["node_id"])},
        headers=student_headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["amount_fen"] == 620000, data
    assert {i["name"] for i in data["items"]} == {"住宿费", "本专业学费"}


async def test_aid_student_is_exempted_from_marked_items(client, student_headers, fee_ctx):
    await _add_fee(fee_ctx, name="住宿费", amount_fen=120000, exempt_for_aid=True)
    await _add_fee(fee_ctx, name="学费", amount_fen=500000)

    before = await client.get(
        "/api/v1/student/payment/quote",
        params={"node_id": str(fee_ctx["node_id"])},
        headers=student_headers,
    )
    assert before.json()["amount_fen"] == 620000

    async with session_scope() as db:
        db.add(
            StudentRequest(
                school_id=fee_ctx["school_id"],
                student_id=fee_ctx["student_id"],
                request_type="green_channel",
                status="approved",
            )
        )
        await db.flush()

    after = await client.get(
        "/api/v1/student/payment/quote",
        params={"node_id": str(fee_ctx["node_id"])},
        headers=student_headers,
    )
    assert after.json()["amount_fen"] == 500000, "标记免缴的项应被扣除"


async def test_full_exemption_completes_node_without_order(
    client, student_headers, fee_ctx
):
    await _add_fee(fee_ctx, name="学费", amount_fen=500000, exempt_for_aid=True)
    async with session_scope() as db:
        db.add(
            StudentRequest(
                school_id=fee_ctx["school_id"],
                student_id=fee_ctx["student_id"],
                request_type="green_channel",
                status="approved",
            )
        )
        await db.flush()

    res = await client.post(
        "/api/v1/student/payment/orders",
        json={"node_id": str(fee_ctx["node_id"])},
        headers=student_headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["exempted"] is True
    assert data["amount_fen"] == 0
    assert data["out_trade_no"] == ""

    async with session_scope() as db:
        progress = (
            await db.execute(
                select(StudentFlowProgress).where(
                    StudentFlowProgress.student_id == fee_ctx["student_id"],
                    StudentFlowProgress.node_id == fee_ctx["node_id"],
                )
            )
        ).scalar_one()
        assert progress.status == "completed", "全额减免应直接完成节点"
        orders = (
            await db.execute(
                select(PaymentOrder).where(PaymentOrder.node_id == fee_ctx["node_id"])
            )
        ).scalars().all()
        assert not orders, "减免不应产生支付单"


async def test_late_notify_on_closed_order_is_accepted(client, student_headers, fee_ctx):
    """超时关单之后钱仍然到账：必须认账，不能当成重复回调吞掉。"""
    await _add_fee(fee_ctx, name="学费", amount_fen=500000)
    order_json = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": str(fee_ctx["node_id"])},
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
        order.status = "closed"
        order.closed_at = datetime.now(UTC) - timedelta(minutes=5)
        order.created_at = datetime.now(UTC) - timedelta(hours=2)
        await db.flush()

        txn = f"MOCK{uuid.uuid4().hex[:16].upper()}"
        body = json.dumps(
            {
                "out_trade_no": order.out_trade_no,
                "amount_fen": order.amount_fen,
                "transaction_id": txn,
                "success": True,
            }
        ).encode()
        signature = get_gateway().sign(order.out_trade_no, order.amount_fen, txn)
        out_trade_no = order.out_trade_no

    res = await client.post(
        "/api/v1/payment/notify/mock",
        content=body,
        headers={"x-pay-signature": signature},
    )
    assert res.status_code == 200, res.text
    assert res.json()["message"] == "OK", "迟到回调必须真正入账，不能返回 REPEAT"

    async with session_scope() as db:
        order = (
            await db.execute(
                select(PaymentOrder).where(PaymentOrder.out_trade_no == out_trade_no)
            )
        ).scalar_one()
        assert order.status == "paid"
        assert order.transaction_id == txn
        assert order.paid_at is not None
        assert "超时关闭后到账" in order.remark


async def test_refund_reopens_node(client, student_headers, admin_headers, fee_ctx):
    await _add_fee(fee_ctx, name="学费", amount_fen=500000)
    order_json = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": str(fee_ctx["node_id"])},
            headers=student_headers,
        )
    ).json()
    paid = await client.post(
        f"/api/v1/student/payment/orders/{order_json['out_trade_no']}/mock-pay",
        headers=student_headers,
    )
    assert paid.status_code == 200

    res = await client.post(
        f"/api/v1/admin/payments/{order_json['out_trade_no']}/refund",
        json={"reason": "重复缴费"},
        headers=admin_headers,
    )
    assert res.status_code == 200, res.text

    async with session_scope() as db:
        order = (
            await db.execute(
                select(PaymentOrder).where(
                    PaymentOrder.out_trade_no == order_json["out_trade_no"]
                )
            )
        ).scalar_one()
        assert order.status == "refunded"

        progress = (
            await db.execute(
                select(StudentFlowProgress).where(
                    StudentFlowProgress.student_id == fee_ctx["student_id"],
                    StudentFlowProgress.node_id == fee_ctx["node_id"],
                )
            )
        ).scalar_one()
        assert progress.status == "pending", "退款后节点必须退回未办理"


async def test_refund_requires_paid_order(client, student_headers, admin_headers, fee_ctx):
    await _add_fee(fee_ctx, name="学费", amount_fen=500000)
    order_json = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": str(fee_ctx["node_id"])},
            headers=student_headers,
        )
    ).json()

    res = await client.post(
        f"/api/v1/admin/payments/{order_json['out_trade_no']}/refund",
        json={"reason": "未支付"},
        headers=admin_headers,
    )
    assert res.status_code == 422, res.text


async def test_notify_is_rate_limited(client, monkeypatch):
    async def _deny(key, limit):
        return False

    monkeypatch.setattr(payment_api, "allow", _deny)
    res = await client.post(
        "/api/v1/payment/notify/mock", content=b"{}", headers={"x-pay-signature": "x"}
    )
    assert res.status_code == 429, res.text


async def test_create_order_uses_fee_items_not_node_config(
    client, student_headers, fee_ctx
):
    """配了收费项后，节点上的 config.amount 不再生效。"""
    async with session_scope() as db:
        node = await db.get(FlowNode, fee_ctx["node_id"])
        node.config = {**(node.config or {}), "amount": 6600}
        await db.flush()

    await _add_fee(fee_ctx, name="学费", amount_fen=500000)
    order = (
        await client.post(
            "/api/v1/student/payment/orders",
            json={"node_id": str(fee_ctx["node_id"])},
            headers=student_headers,
        )
    ).json()
    assert order["amount_fen"] == 500000


async def test_payable_fee_blocks_manual_submit(client, student_headers, fee_ctx):
    """只配 FeeItem、节点 config.amount 为空时，也不能手动提交缴费节点。

    回归 D16：submit_node 原先只看 node_amount_fen(node)，导致
    「收费项 12000 分 + 节点 config 无金额」可被学生直接提交完成，绕过支付。
    """
    async with session_scope() as db:
        node = await db.get(FlowNode, fee_ctx["node_id"])
        node.config = {"pay_channel": "offline"}
        await db.flush()

    await _add_fee(fee_ctx, name="学费", amount_fen=12000)

    res = await client.post(
        f"/api/v1/student/flow/{fee_ctx['node_id']}/submit",
        json={"form_data": {}, "remark": ""},
        headers=student_headers,
    )
    assert res.status_code == 422, res.text
    assert "缴费" in res.json()["message"]

    async with session_scope() as db:
        progress = (
            await db.execute(
                select(StudentFlowProgress).where(
                    StudentFlowProgress.student_id == fee_ctx["student_id"],
                    StudentFlowProgress.node_id == fee_ctx["node_id"],
                )
            )
        ).scalar_one()
        assert progress.status == "pending", "被拦截后节点必须保持未办理"
