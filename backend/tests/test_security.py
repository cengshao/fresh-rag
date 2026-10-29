"""安全工具单元测试。"""

from __future__ import annotations

from app.core.security import (
    create_token,
    decode_token,
    decrypt_field,
    encrypt_field,
    hash_password,
    mask_id_card,
    mask_phone,
    password_strength_error,
    verify_password,
)


def test_password_hash_roundtrip():
    hashed = hash_password("Admin@12345")
    assert hashed != "Admin@12345"
    assert verify_password("Admin@12345", hashed)
    assert not verify_password("wrong-password", hashed)


def test_password_strength_rules():
    assert password_strength_error("12345678") == "密码需同时包含字母与数字"
    assert password_strength_error("abcdefgh") == "密码需同时包含字母与数字"
    assert password_strength_error("abc123") == "密码长度不得少于 8 位"
    assert password_strength_error("password1") == "该密码过于常见，请换一个更难猜的密码"
    assert password_strength_error("abcd1234") is None


def test_token_type_is_enforced():
    access = create_token("user-1", "access", {"scope": "admin"})
    assert decode_token(access, expect="access") is not None
    assert decode_token(access, expect="refresh") is None
    assert decode_token("not-a-token") is None


def test_field_encryption_roundtrip():
    plain = "320102200801011234"
    cipher = encrypt_field(plain)
    assert cipher != plain
    assert decrypt_field(cipher) == plain
    assert decrypt_field("") == ""
    assert decrypt_field("broken") == ""


def test_masking_helpers():
    assert mask_id_card("320102200801011234") == "3201**********1234"
    assert mask_phone("13800001001") == "138****1001"
