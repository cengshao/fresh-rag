"""密码哈希、JWT 签发校验、敏感字段加解密。"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings

_hasher = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)


def hash_password(raw: str) -> str:
    return _hasher.hash(raw)


def verify_password(raw: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, raw)
    except (VerifyMismatchError, Exception):
        return False


def password_version(password_hash: str | None) -> str:
    """密码指纹：写入 JWT 的 `pv` 声明，改密后旧令牌立即失效。"""
    return hashlib.sha256((password_hash or "").encode()).hexdigest()[:12]


_COMMON_PASSWORDS = {
    "12345678",
    "123456789",
    "password",
    "password1",
    "qwerty123",
    "admin123",
    "abc12345",
    "iloveyou",
    "welcome1",
}


def password_strength_error(raw: str) -> str | None:
    """返回错误描述，None 表示通过。"""
    if len(raw) < settings.PASSWORD_MIN_LENGTH:
        return f"密码长度不得少于 {settings.PASSWORD_MIN_LENGTH} 位"
    if raw.isdigit() or raw.isalpha():
        return "密码需同时包含字母与数字"
    if raw.lower() in _COMMON_PASSWORDS:
        return "该密码过于常见，请换一个更难猜的密码"
    return None


TokenType = Literal["access", "refresh", "checkin"]


def create_token(
    subject: str,
    token_type: TokenType,
    extra: dict[str, Any] | None = None,
    ttl_seconds: int | None = None,
) -> str:
    now = datetime.now(UTC)
    if ttl_seconds:
        expire = now + timedelta(seconds=ttl_seconds)
    elif token_type == "access":
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    elif token_type == "checkin":
        expire = now + timedelta(seconds=60)
    else:
        expire = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload: dict[str, Any] = {
        "sub": subject,
        "typ": token_type,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": uuid.uuid4().hex,
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str, expect: TokenType | None = None) -> dict[str, Any] | None:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.PyJWTError:
        return None
    if expect and payload.get("typ") != expect:
        return None
    return payload


def token_ttl_seconds(payload: dict[str, Any] | None) -> int:
    """令牌剩余有效期，用于把 jti 写进吊销表时设置同样的 TTL。"""
    if not payload:
        return settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    expire_at = payload.get("exp")
    if expire_at is None:
        return settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    try:
        return max(1, int(float(expire_at) - time.time()))
    except (TypeError, ValueError):
        return settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60


def new_salt() -> str:
    return secrets.token_hex(8)


def _aes_key() -> bytes:
    raw = settings.FIELD_ENCRYPT_KEY
    if raw:
        try:
            key = base64.b64decode(raw)
            if len(key) in (16, 24, 32):
                return key
        except Exception:
            pass
    return hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()


def encrypt_field(plain: str) -> str:
    """AES-256-GCM，输出 base64(nonce + ciphertext)。"""
    if not plain:
        return ""
    nonce = secrets.token_bytes(12)
    ct = AESGCM(_aes_key()).encrypt(nonce, plain.encode("utf-8"), None)
    return base64.b64encode(nonce + ct).decode("ascii")


def decrypt_field(cipher: str) -> str:
    if not cipher:
        return ""
    try:
        blob = base64.b64decode(cipher)
        return AESGCM(_aes_key()).decrypt(blob[:12], blob[12:], None).decode("utf-8")
    except Exception:
        return ""


def mask_id_card(value: str) -> str:
    """138****1234 形式脱敏，避免列表接口泄露。"""
    if not value:
        return ""
    if len(value) <= 8:
        return value[:2] + "*" * max(len(value) - 4, 0) + value[-2:]
    return f"{value[:4]}{'*' * (len(value) - 8)}{value[-4:]}"


def mask_phone(value: str) -> str:
    if not value or len(value) < 7:
        return value or ""
    return f"{value[:3]}****{value[-4:]}"
