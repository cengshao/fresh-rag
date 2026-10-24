"""客户端 IP 解析：只采信受信代理写入的 ``X-Forwarded-For``。

历史实现里限流与审计都直接取 XFF 第一段，任意客户端加一个随机头就能换限流桶、
伪造审计来源。统一收敛到这里：默认取 socket peer，只有直连 peer 命中
``TRUSTED_PROXIES``（IP 或 CIDR）时才解析 XFF。
"""

from __future__ import annotations

import ipaddress

from fastapi import Request

from app.core.config import settings

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def _parse(entries: list[str]) -> list[IPNetwork]:
    networks: list[IPNetwork] = []
    for entry in entries:
        text = entry.strip()
        if not text:
            continue
        try:
            networks.append(ipaddress.ip_network(text, strict=False))
        except ValueError:
            # 配置写错不应让请求失败，按「不信任」处理
            continue
    return networks


def is_trusted_proxy(peer: str, trusted: list[str] | None = None) -> bool:
    """判断直连 peer 是否为受信代理。"""
    if not peer:
        return False
    entries = settings.trusted_proxy_list if trusted is None else trusted
    try:
        address = ipaddress.ip_address(peer)
    except ValueError:
        return False
    return any(address in net for net in _parse(entries))


def resolve_client_ip(request: Request, trusted: list[str] | None = None) -> str:
    """返回可归属的客户端 IP；非受信来源一律忽略 XFF。"""
    peer = request.client.host if request.client else ""
    if not peer:
        return "unknown"
    if not is_trusted_proxy(peer, trusted):
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    if not forwarded:
        return peer
    # 代理链上取最左侧地址作为客户端；右侧是各级代理
    first = forwarded.split(",")[0].strip()
    return first or peer
