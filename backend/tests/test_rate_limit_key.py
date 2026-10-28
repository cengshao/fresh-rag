"""限流桶 key：伪造 Authorization 不能换桶。"""

from __future__ import annotations

from starlette.requests import Request

from app.core.limiter import _client_key
from app.core.security import create_token


def _request(authorization: str = "") -> Request:
    headers = []
    if authorization:
        headers.append((b"authorization", authorization.encode()))
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/admin/auth/login",
            "query_string": b"",
            "headers": headers,
            "client": ("203.0.113.9", 54321),
        }
    )


def test_random_bearer_falls_back_to_ip():
    assert _client_key(_request("Bearer not-a-real-token")) == "ip:203.0.113.9"


def test_valid_token_gets_its_own_bucket():
    token = create_token("user-1", "access", {"scope": "admin"})
    key = _client_key(_request(f"Bearer {token}"))
    assert key.startswith("tok:")
    assert key != "ip:203.0.113.9"


def test_no_authorization_uses_ip():
    assert _client_key(_request()) == "ip:203.0.113.9"
