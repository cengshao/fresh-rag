"""名单导入：预检不写库、批次撤销只删本批新建。"""

from __future__ import annotations

import pytest

CAMPUSES_API = "/api/v1/admin/school/campuses/all"


async def _campus_id(client, headers) -> str:
    res = await client.get(CAMPUSES_API, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()[0]["id"]


async def _first_department(client, headers) -> str:
    res = await client.get("/api/v1/admin/school/departments", headers=headers)
    assert res.status_code == 200, res.text
    items = res.json()["items"]
    assert items, "演示学校应至少有一个院系"
    return items[0]["name"]


@pytest.mark.asyncio
async def test_preview_import_and_undo(client, admin_headers):
    campus_id = await _campus_id(client, admin_headers)
    dept = await _first_department(client, admin_headers)
    csv_text = (
        "学号,姓名,院系\n"
        f"2099000001,测试甲,{dept}\n"
        "2099000002,测试乙,不存在的学院\n"
    )
    files = {"file": ("students.csv", csv_text.encode("utf-8"), "text/csv")}
    form = {"campus_id": campus_id}

    preview = await client.post(
        "/api/v1/admin/students/import/preview", data=form, files=files, headers=admin_headers
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["created"] == 1
    assert body["failed"] == 1
    assert "不存在" in body["errors"][0]["message"]

    # 预检不写库
    check = await client.get(
        "/api/v1/admin/students", params={"q": "2099000001"}, headers=admin_headers
    )
    assert check.json()["total"] == 0

    files = {"file": ("students.csv", csv_text.encode("utf-8"), "text/csv")}
    imported = await client.post(
        "/api/v1/admin/students/import", data=form, files=files, headers=admin_headers
    )
    assert imported.status_code == 200, imported.text
    result = imported.json()
    assert result["created"] == 1
    assert result["batch_id"].startswith("imp_")

    batch_id = result["batch_id"]
    undo = await client.post(
        f"/api/v1/admin/students/import/{batch_id}/undo", headers=admin_headers
    )
    assert undo.status_code == 200, undo.text
    assert undo.json()["deleted"] == 1

    check = await client.get(
        "/api/v1/admin/students", params={"q": "2099000001"}, headers=admin_headers
    )
    assert check.json()["total"] == 0
