"""管理端—学校品牌图片上传（校徽 / 首页封面 / 校园底图）。

品牌图片是公开素材，不经过材料网关：上传后落到 ``uploads/branding/{school_id}/``，
由 ``/api/v1/public/branding/{school_id}/{filename}`` 只读返回。
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import require_perms
from app.core.exceptions import ValidationError
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import User
from app.schemas.branding import BrandingAssetOut
from app.services.audit import log_action

router = APIRouter(prefix="/school", tags=["管理端-学校配置"])

# 品牌图片只允许浏览器稳定渲染的三种格式；HEIC 交给手机端时兼容性差，直接拒绝
ALLOWED_KINDS = {"logo", "cover", "base_map"}
ALLOWED_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
MAX_BRANDING_MB = 8


def _sniff_image_suffix(blob: bytes) -> str | None:
    """按文件头判断真实类型，避免 .png 里塞 HTML 造成存储型 XSS。"""
    if blob.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(blob) >= 12 and blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return ".webp"
    return None


@router.post("/assets", response_model=BrandingAssetOut, summary="上传学校品牌图片")
async def upload_branding_asset(
    request: Request,
    kind: str = Form(..., description="logo | cover | base_map"),
    file: UploadFile = File(...),
    user: User = Depends(require_perms("school:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    if tenant.school_id is None:
        raise ValidationError("请先选择学校")

    if kind not in ALLOWED_KINDS:
        raise ValidationError(f"不支持的图片用途 {kind}，仅支持 logo/cover/base_map")

    declared = Path(file.filename or "").suffix.lower()
    if declared not in ALLOWED_SUFFIXES:
        raise ValidationError("仅支持 JPG、PNG、WebP 图片")

    head = await file.read(12)
    await file.seek(0)
    if not head:
        raise ValidationError("图片内容为空")
    suffix = _sniff_image_suffix(head)
    if suffix is None:
        raise ValidationError("图片内容不是有效的 JPG/PNG/WebP")

    target_dir = settings.upload_path / "branding" / str(tenant.school_id)
    filename = f"{uuid.uuid4().hex}{suffix}"
    stored_path = target_dir / filename
    from app.services.file_scan import FileScanError, scan_upload
    from app.services.uploads import save_upload_limited

    try:
        size, _checksum = await save_upload_limited(
            file, stored_path, MAX_BRANDING_MB * 1024 * 1024
        )
        await scan_upload(stored_path)
    except (ValueError, FileScanError) as exc:
        raise ValidationError(str(exc)) from exc

    url = f"{settings.API_V1_PREFIX}/public/branding/{tenant.school_id}/{filename}"
    await log_action(
        db,
        action="upload",
        module="school",
        target=f"branding:{kind}",
        detail={"kind": kind, "size": size, "filename": filename},
        user=user,
        request=request,
        school_id=tenant.school_id,
        school_name=tenant.school_name,
    )
    await db.commit()

    return BrandingAssetOut(
        url=url,
        kind=kind,
        file_name=(file.filename or filename)[:255],
        size=size,
        content_type=f"image/{suffix.lstrip('.').replace('jpg', 'jpeg')}",
    )
