"""支付网关抽象。

生产要接微信 V3 / 支付宝时，实现同样的三个方法即可，业务层不用动：

- ``create_prepay(order)``  生成前端调起参数（微信这里是 prepay_id + 签名）
- ``verify_notify(headers, raw)``  验签并解析回调
- ``query(out_trade_no)``  主动查单（回调丢失时的兜底）

mock 网关用 HMAC-SHA256 代替微信的 RSA 平台证书验签，只解决「怎么验、怎么幂等」，
不解决「钱怎么走」——真实商户号与对公账户属于资质问题，不是代码问题。
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class NotifyResult:
    out_trade_no: str
    transaction_id: str
    amount_fen: int
    success: bool


class PaymentGateway(Protocol):
    name: str

    def create_prepay(self, out_trade_no: str, amount_fen: int, subject: str) -> dict[str, Any]: ...

    def sign(self, out_trade_no: str, amount_fen: int, transaction_id: str) -> str: ...

    def verify_notify(
        self, headers: dict[str, str], raw_body: bytes
    ) -> NotifyResult | None: ...

    def query(self, out_trade_no: str) -> NotifyResult | None: ...

    def refund(self, out_trade_no: str, amount_fen: int, reason: str = "") -> bool: ...


class MockGateway:
    """本地/毕设演示用：点「模拟支付」触发一条签名正确的回调。

    签名方法与真实网关同构（对「单号|金额|流水号」做 HMAC），验证逻辑可以原样保留。
    """

    name = "mock"

    def __init__(self, secret: str) -> None:
        self._secret = secret.encode()

    def _digest(self, payload: str) -> str:
        return hmac.new(self._secret, payload.encode(), hashlib.sha256).hexdigest()

    def create_prepay(self, out_trade_no: str, amount_fen: int, subject: str) -> dict[str, Any]:
        return {
            "channel": self.name,
            "prepay_id": f"mock_{out_trade_no}",
            "amount_fen": amount_fen,
            "subject": subject,
            # 前端据此渲染「模拟支付」按钮；真实网关这里是跳转 URL
            "checkout_url": f"/api/v1/payment/mock/checkout?out_trade_no={out_trade_no}",
            "expires_in": settings.PAYMENT_TIMEOUT_MIN * 60,
        }

    def sign(self, out_trade_no: str, amount_fen: int, transaction_id: str) -> str:
        return self._digest(f"{out_trade_no}|{amount_fen}|{transaction_id}")

    def verify_notify(self, headers: dict[str, str], raw_body: bytes) -> NotifyResult | None:
        signature = headers.get("x-pay-signature", "")
        if not signature:
            return None
        try:
            payload = json.loads(raw_body or b"{}")
        except ValueError:
            return None
        out_trade_no = str(payload.get("out_trade_no") or "")
        transaction_id = str(payload.get("transaction_id") or "")
        amount_fen = int(payload.get("amount_fen") or 0)
        if not out_trade_no or not transaction_id:
            return None
        expected = self.sign(out_trade_no, amount_fen, transaction_id)
        # 固定时间比较，避免按字节泄露签名
        if not hmac.compare_digest(expected, signature):
            logger.warning("支付回调验签失败 out_trade_no=%s", out_trade_no)
            return None
        return NotifyResult(
            out_trade_no=out_trade_no,
            transaction_id=transaction_id,
            amount_fen=amount_fen,
            success=bool(payload.get("success", True)),
        )

    def query(self, out_trade_no: str) -> NotifyResult | None:
        # mock 没有外部状态机，主动查单交给本地状态判断
        return None

    def refund(self, out_trade_no: str, amount_fen: int, reason: str = "") -> bool:
        """mock 直接成功。真实网关这里应调退款接口并按返回码判定。"""
        logger.info("mock 退款 out_trade_no=%s amount=%s reason=%s", out_trade_no, amount_fen, reason)
        return True


_gateway: PaymentGateway | None = None


def get_gateway() -> PaymentGateway:
    global _gateway
    if _gateway is None:
        if settings.PAYMENT_PROVIDER == "mock":
            _gateway = MockGateway(settings.PAYMENT_MOCK_SECRET)
        else:
            # 真实网关尚未接入时不要静默降级成 mock —— 那等于「假装收到了钱」
            raise RuntimeError(
                f"未接入的支付渠道 {settings.PAYMENT_PROVIDER}，"
                "请先实现 PaymentGateway 或改回 PAYMENT_PROVIDER=mock"
            )
        logger.info("支付网关: %s", settings.PAYMENT_PROVIDER)
    return _gateway
