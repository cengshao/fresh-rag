"""学校品牌图片上传与公开读取。

覆盖：管理员上传、匿名读取、伪造扩展名/内容拒绝、非法文件名拒绝。
"""

from __future__ import annotations

import base64

import pytest

pytestmark = pytest.mark.asyncio

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


async def test_upload_and_read_branding_image(client, admin_headers):
    res = await client.post(
        "/api/v1/admin/school/assets",
        headers=admin_headers,
        data={"kind": "base_map"},
        files={"file": ("campus.png", PNG, "image/png")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["url"].startswith("/api/v1/public/branding/")
    assert body["kind"] == "base_map"
    assert body["size"] == len(PNG)

    read = await client.get(body["url"])
    assert read.status_code == 200
    assert read.headers["content-type"].startswith("image/png")
    assert "immutable" in read.headers["cache-control"]
    assert read.content == PNG


async def test_school_admin_can_upload_own_branding(client, school_admin_headers):
    res = await client.post(
        "/api/v1/admin/school/assets",
        headers=school_admin_headers,
        data={"kind": "logo"},
        files={"file": ("logo.png", PNG, "image/png")},
    )
    assert res.status_code == 200, res.text
    assert res.json()["kind"] == "logo"


@pytest.mark.parametrize("kind", ["favicon", "", "LOGO"])
async def test_rejects_unknown_kind(client, admin_headers, kind: str):
    res = await client.post(
        "/api/v1/admin/school/assets",
        headers=admin_headers,
        data={"kind": kind},
        files={"file": ("logo.png", PNG, "image/png")},
    )
    assert res.status_code == 422
    assert res.json()["code"] == "VALIDATION_ERROR"


async def test_rejects_non_image_extension(client, admin_headers):
    res = await client.post(
        "/api/v1/admin/school/assets",
        headers=admin_headers,
        data={"kind": "logo"},
        files={"file": ("logo.svg", b"<svg/>", "image/svg+xml")},
    )
    assert res.status_code == 422
    assert res.json()["code"] == "VALIDATION_ERROR"


async def test_rejects_html_masquerading_as_png(client, admin_headers):
    res = await client.post(
        "/api/v1/admin/school/assets",
        headers=admin_headers,
        data={"kind": "cover"},
        files={"file": ("cover.png", b"<html>not an image</html>", "image/png")},
    )
    assert res.status_code == 422
    assert res.json()["code"] == "VALIDATION_ERROR"


async def test_base_map_url_is_exposed_to_student_map(
    client, admin_headers, demo_school, demo_campus_id
):
    res = await client.post(
        "/api/v1/admin/school/assets",
        headers=admin_headers,
        data={"kind": "base_map"},
        files={"file": ("campus.webp", b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp")},
    )
    assert res.status_code == 200, res.text
    url = res.json()["url"]

    campuses = (
        await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)
    ).json()
    original = next(c for c in campuses if c["id"] == demo_campus_id)["base_map_image"]
    try:
        upd = await client.put(
            f"/api/v1/admin/school/campuses/{demo_campus_id}",
            headers=admin_headers,
            json={"base_map_image": url},
        )
        assert upd.status_code == 200, upd.text

        public = await client.get(
            "/api/v1/public/map",
            params={"school_id": demo_school["id"], "campus_id": demo_campus_id},
        )
        assert public.status_code == 200, public.text
        assert public.json()["campus"]["base_map_image"] == url
    finally:
        await client.put(
            f"/api/v1/admin/school/campuses/{demo_campus_id}",
            headers=admin_headers,
            json={"base_map_image": original},
        )


async def test_public_route_rejects_bad_filename(client, demo_school):
    res = await client.get(f"/api/v1/public/branding/{demo_school['id']}/not-a-uuid.png")
    assert res.status_code == 404


async def test_public_route_missing_file_returns_404(client, demo_school):
    filename = "a" * 32 + ".png"
    res = await client.get(f"/api/v1/public/branding/{demo_school['id']}/{filename}")
    assert res.status_code == 404
