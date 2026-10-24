"""文件访问网关：签名短期链接、归属校验、安全路径解析。

上传目录不再对外静态暴露。所有敏感材料（录取通知书、身份证照片）只能通过
`/api/v1/files/material/{id}?token=...` 访问，且必须满足其一：
1. 持有服务端签发的短期签名（默认 15 分钟）；
2. 携带管理员令牌且具备 `student:read` 权限、且材料属于其学校；
3. 携带学生令牌且材料属于本人。

签名使用 HMAC-SHA256，密钥由 SECRET_KEY 派生，无需额外配置。
"""

from __future__ import annotations

import hashlib
import hmac
import time
from pathlib import Path

from app.core.config import settings

TOKEN_TTL = 900


def _key() -> bytes:
    return f"file-gateway::{settings.SECRET_KEY}".encode()


def _sign(kind: str, object_id: str, expires: int) -> str:
    message = f"{kind}:{object_id}:{expires}".encode()
    return hmac.new(_key(), message, hashlib.sha256).hexdigest()[:32]


def sign_token(kind: str, object_id: str, ttl: int = TOKEN_TTL) -> str:
    """生成 `<expires>.<signature>` 形式的访问令牌。"""
    expires = int(time.time()) + max(30, ttl)
    return f"{expires}.{_sign(kind, object_id, expires)}"


def verify_token(kind: str, object_id: str, token: str) -> bool:
    try:
        raw_exp, signature = token.split(".", 1)
        expires = int(raw_exp)
    except (ValueError, AttributeError):
        return False
    if expires < int(time.time()):
        return False
    return hmac.compare_digest(signature, _sign(kind, object_id, expires))


def signed_url(kind: str, object_id: str, ttl: int = TOKEN_TTL) -> str:
    """返回前端可直接使用的相对地址（带签名）。"""
    token = sign_token(kind, object_id, ttl)
    return f"{settings.API_V1_PREFIX}/files/{kind}/{object_id}?token={token}"


def resolve_upload_path(stored: str | None) -> Path | None:
    """把数据库中的路径解析为绝对路径，且必须落在上传目录内。

    兼容历史数据：早期版本写入过绝对路径，这里统一归一化为相对路径。
    """
    if not stored:
        return None
    base = Path(settings.upload_path).resolve()
    raw = Path(stored)
    candidate = raw if raw.is_absolute() else base / raw
    try:
        resolved = candidate.resolve()
    except OSError:
        return None
    # 用 is_relative_to 而不是 startswith：`/data/uploads-evil/x` 的前缀同样是 `/data/uploads`
    if not resolved.is_relative_to(base):
        return None
    return resolved


def to_relative_path(path: Path) -> str:
    """写入数据库时统一存相对路径，便于容器内迁移。"""
    base = Path(settings.upload_path).resolve()
    try:
        return path.resolve().relative_to(base).as_posix()
    except ValueError:
        return path.name


def guess_media_type(path: Path, fallback: str = "application/octet-stream") -> str:
    import mimetypes

    return mimetypes.guess_type(path.name)[0] or fallback
