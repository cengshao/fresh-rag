"""批量导入：单行失败不能拖垮整批，且不能把底层异常回显给前端。"""

from __future__ import annotations

import pytest

from app.services import import_service

pytestmark = pytest.mark.asyncio


async def test_bad_row_rolls_back_alone_and_error_is_sanitized(
    client, admin_headers, monkeypatch
):
    campus = (await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)).json()[0]
    real_encrypt = import_service.encrypt_field

    def fake_encrypt(value: str) -> str:
        if value == "BAD":
            raise ValueError("boom-secret SQL INSERT students")
        return real_encrypt(value)

    monkeypatch.setattr(import_service, "encrypt_field", fake_encrypt)

    csv_body = (
        "学号,姓名,性别,身份证号\n"
        "2026900101,坏行,男,BAD\n"
        "2026900102,好行,男,110101200001011234\n"
    ).encode()

    res = await client.post(
        "/api/v1/admin/students/import",
        headers=admin_headers,
        data={"campus_id": campus["id"]},
        files={"file": ("list.csv", csv_body, "text/csv")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["created"] == 1
    assert body["failed"] == 1
    assert body["errors"][0]["student_no"] == "2026900101"
    # 不回显原始异常（否则 SQL/身份证密文会进前端与代理日志）
    assert "boom-secret" not in body["errors"][0]["message"]
    assert "SQL" not in body["errors"][0]["message"]

    # savepoint 生效：后面的行仍然成功入库
    found = await client.get(
        "/api/v1/admin/students",
        headers=admin_headers,
        params={"q": "2026900102"},
    )
    assert found.status_code == 200
    assert found.json()["total"] == 1
