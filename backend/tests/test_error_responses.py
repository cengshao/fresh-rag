"""错误响应：中文可读、字段可定位、请求编号可追踪。"""

from __future__ import annotations

import pytest

from app.core.exceptions import humanize_validation_error


def test_humanize_common_validation_errors():
    assert humanize_validation_error({"type": "missing"}) == "此项为必填"
    assert "至少需要 2 个字符" in humanize_validation_error(
        {"type": "string_too_short", "ctx": {"min_length": 2}}
    )
    assert "数字" in humanize_validation_error({"type": "int_parsing"})
    assert humanize_validation_error({"type": "unknown_kind"}) == "填写内容不符合要求"


async def test_response_carries_request_id(client):
    res = await client.get("/healthz", headers={"X-Request-Id": "trace-demo-001"})
    assert res.status_code == 200
    assert res.headers["X-Request-Id"] == "trace-demo-001"


@pytest.mark.asyncio
async def test_validation_error_is_chinese_and_field_scoped(client, admin_headers):
    res = await client.post("/api/v1/admin/school/campuses", json={}, headers=admin_headers)
    assert res.status_code == 422, res.text
    body = res.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert "不符合要求" in body["message"]
    assert body["request_id"]
    first = body["detail"][0]
    assert first["field"] == "name"
    assert first["msg"] == "此项为必填"
