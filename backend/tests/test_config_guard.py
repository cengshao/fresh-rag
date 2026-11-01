"""生产配置自检：占位符/弱口令/不安全开关必须在启动前被拦住。"""

from __future__ import annotations

from app.core.config import Settings, validate_production_settings

STRONG_KEY = "3f9c1b7a5e2d4c8f9a1b2c3d4e5f6a7b8c9d0e1f"
STRONG_PWD = "Adm1n-Str0ng-2026"
PROD_DB = "postgresql+asyncpg://fresh:fresh@db:5432/fresh_rag"


def _prod(**overrides) -> Settings:
    base = {
        "ENV": "prod",
        "DEBUG": False,
        "SECRET_KEY": STRONG_KEY,
        "DEFAULT_ADMIN_PASSWORD": STRONG_PWD,
        "DATABASE_URL": PROD_DB,
        "STUDENT_REQUIRE_ACTIVATION": True,
        "ENFORCE_PASSWORD_CHANGE": True,
        "TRUSTED_PROXIES": "172.30.0.0/16",
        "TRUSTED_HOSTS": "fresh.example.edu.cn",
        "CORS_ORIGINS": "https://fresh.example.edu.cn",
        "DOCS_ENABLED": False,
        "SCHEMA_MODE": "validate",
        "FIELD_ENCRYPT_KEY": "x" * 44,
        "RATE_LIMIT_ENABLED": True,
        "LLM_PROVIDER": "dashscope",
        "LLM_API_KEY": "test-only-key",
        "EMBEDDING_PROVIDER": "",
        "EMBEDDING_API_KEY": "",
        "REDIS_REQUIRED": True,
        "REDIS_URL": "redis://redis:6379/0",
        "FILE_SCAN_ENABLED": True,
        "METRICS_TOKEN": "m" * 24,
    }
    base.update(overrides)
    return Settings(**base)


def test_strong_production_config_has_no_blocker():
    errors, warnings = validate_production_settings(_prod())
    assert errors == []
    assert warnings == []


def test_placeholder_secret_and_password_block_startup():
    errors, _ = validate_production_settings(
        _prod(SECRET_KEY="请替换为64位随机字符串", DEFAULT_ADMIN_PASSWORD="请替换为强密码")
    )
    assert len(errors) == 2
    assert any("SECRET_KEY" in e for e in errors)
    assert any("DEFAULT_ADMIN_PASSWORD" in e for e in errors)


def test_short_secret_is_rejected():
    errors, _ = validate_production_settings(_prod(SECRET_KEY="short-key"))
    assert any("SECRET_KEY" in e for e in errors)


def test_weak_switches_are_blockers_in_production():
    errors, warnings = validate_production_settings(
        _prod(
            STUDENT_REQUIRE_ACTIVATION=False,
            ENFORCE_PASSWORD_CHANGE=False,
            TRUSTED_PROXIES="",
            FIELD_ENCRYPT_KEY="",
        )
    )
    assert any("STUDENT_REQUIRE_ACTIVATION" in e for e in errors)
    assert any("ENFORCE_PASSWORD_CHANGE" in e for e in errors)
    assert len(warnings) == 2


def test_debug_and_sqlite_are_blockers_in_production():
    errors, _ = validate_production_settings(
        _prod(DEBUG=True, DATABASE_URL="sqlite+aiosqlite:///./prod.db")
    )
    assert any("DEBUG" in e for e in errors)
    assert any("SQLite" in e for e in errors)


def test_missing_database_url_is_blocked():
    errors, _ = validate_production_settings(_prod(DATABASE_URL=""))
    assert any("DATABASE_URL" in e for e in errors)


def test_rate_limit_switch_is_blocker():
    errors, _ = validate_production_settings(_prod(RATE_LIMIT_ENABLED=False))
    assert any("RATE_LIMIT_ENABLED" in e for e in errors)


def test_mock_provider_is_warning_and_missing_key_is_blocker():
    _, warnings = validate_production_settings(_prod(LLM_PROVIDER="mock"))
    assert any("mock" in w for w in warnings)

    errors, _ = validate_production_settings(_prod(LLM_API_KEY=""))
    assert any("LLM_API_KEY" in e for e in errors)

    errors, _ = validate_production_settings(
        _prod(EMBEDDING_PROVIDER="dashscope", EMBEDDING_API_KEY="")
    )
    assert any("EMBEDDING_API_KEY" in e for e in errors)


def test_dev_environment_skips_production_checks():
    errors, warnings = validate_production_settings(
        Settings(ENV="dev", SECRET_KEY="dev-only-secret", DEFAULT_ADMIN_PASSWORD="123456")
    )
    assert errors == []
    assert warnings == []
