"""预约时间不能因为浏览器提交不带时区而 500。"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

pytestmark = pytest.mark.asyncio


async def test_naive_slot_start_is_accepted_or_rejected_but_not_500(
    client, student_headers
):
    flow = await client.get("/api/v1/student/flow", headers=student_headers)
    assert flow.status_code == 200, flow.text
    node = next(item for item in flow.json()["items"] if item["node_type"] == "verify")

    # 浏览器 <input type="datetime-local"> 提交的就是这种不带时区的字符串
    naive = (datetime.now() + timedelta(days=3)).replace(
        hour=9, minute=0, second=0, microsecond=0
    ).isoformat()
    res = await client.post(
        "/api/v1/student/appointments",
        headers=student_headers,
        json={"node_id": node["node_id"], "slot_start": naive},
    )
    assert res.status_code != 500, res.text
    assert res.status_code in (200, 400, 409, 422)
