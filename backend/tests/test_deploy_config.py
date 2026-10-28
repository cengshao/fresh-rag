"""部署配置防回退：代理信任链、密钥隔离与安全头不能悄悄改回去。"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_dockerfile_does_not_trust_any_forwarded_ip():
    dockerfile = _text(BACKEND / "Dockerfile")
    cmd_line = next(line for line in dockerfile.splitlines() if line.startswith("CMD"))
    assert "--forwarded-allow-ips" not in cmd_line


def test_compose_pins_internal_subnet_and_trusted_proxies():
    compose = _text(ROOT / "docker-compose.yml")
    assert "TRUSTED_PROXIES" in compose
    assert "172.30.0.0/16" in compose
    assert "subnet:" in compose


def test_dockerignore_keeps_secrets_and_runtime_data_out():
    ignore = _text(BACKEND / ".dockerignore")
    for pattern in (".env", "uploads/", "data/", "*.db"):
        assert pattern in ignore


def test_nginx_overwrites_forwarded_for():
    nginx = _text(ROOT / "deploy" / "nginx.conf")
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in nginx
    assert "$proxy_add_x_forwarded_for" not in nginx


def test_nginx_security_headers_are_included_in_locations():
    nginx = _text(ROOT / "deploy" / "nginx.conf")
    assert nginx.count("include /etc/nginx/snippets/security-headers.conf;") >= 5
    headers = _text(ROOT / "deploy" / "nginx-security-headers.conf")
    assert "X-Content-Type-Options" in headers
    assert "X-Frame-Options" in headers


def test_production_template_enables_activation_and_proxy_trust():
    env = _text(ROOT / ".env.prod.example")
    assert "STUDENT_REQUIRE_ACTIVATION=true" in env
    assert "ENFORCE_PASSWORD_CHANGE=true" in env
    assert "TRUSTED_PROXIES=" in env
    assert "FIELD_ENCRYPT_KEY=" in env
