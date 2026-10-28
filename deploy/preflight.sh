#!/usr/bin/env bash
# 上线前自检：在目标服务器执行，一次性发现配置类问题
# 用法：cd /opt/fresh-rag && ./deploy/preflight.sh
set -uo pipefail

FAIL=0
warn() { echo "[WARN] $*"; }
fail() { echo "[FAIL] $*"; FAIL=$((FAIL+1)); }
ok()   { echo "[ OK ] $*"; }

echo "== 1. 必需文件 =="
for f in docker-compose.yml .env deploy/nginx.conf deploy/Dockerfile.web backend/Dockerfile; do
    [ -f "$f" ] && ok "$f" || fail "缺少 $f"
done

echo "== 2. 环境变量 =="
if [ -f .env ]; then
    check_var() {
        local key="$1" weak="$2"
        local val
        val=$(grep -E "^${key}=" .env | head -1 | cut -d= -f2- || true)
        if [ -z "$val" ]; then
            fail "$key 未设置"
        elif [ -n "$weak" ] && [ "$val" = "$weak" ]; then
            fail "$key 仍是默认/示例值"
        else
            ok "$key 已设置"
        fi
    }
    check_var POSTGRES_PASSWORD "请替换为强随机密码"
    check_var SECRET_KEY "请替换为64位随机字符串"
    check_var FIELD_ENCRYPT_KEY ""
    check_var DEFAULT_ADMIN_PASSWORD "请替换为强密码"
    check_var TRUSTED_PROXIES ""
    check_var STUDENT_REQUIRE_ACTIVATION "true"
    check_var ENFORCE_PASSWORD_CHANGE "true"

    SECRET_VAL=$(grep -E '^SECRET_KEY=' .env | head -1 | cut -d= -f2- || true)
    if [ "${#SECRET_VAL}" -lt 32 ]; then fail "SECRET_KEY 长度不足 32 位"; fi
    if echo "$SECRET_VAL" | grep -q '[^ -~]'; then
        fail "SECRET_KEY 含非 ASCII 字符（多半是未替换的中文占位符）"
    fi
    ENV_VAL=$(grep -E '^ENV=' .env | cut -d= -f2- || true)
    [ "$ENV_VAL" = "prod" ] && ok "ENV=prod" || fail "ENV 不是 prod（当前：$ENV_VAL）"
    DOCS=$(grep -E '^DOCS_ENABLED=' .env | cut -d= -f2- || true)
    [ "$DOCS" = "false" ] && ok "DOCS_ENABLED=false" || warn "DOCS_ENABLED 未关闭，Swagger 会暴露"
else
    fail "缺少 .env（请从 .env.prod.example 复制）"
fi

echo "== 3. Docker 与编排 =="
if ! command -v docker >/dev/null 2>&1; then
    fail "未安装 docker"
else
    ok "docker $(docker --version | awk '{print $3}' | tr -d ,)"
    if docker compose config -q >/dev/null 2>&1; then
        ok "compose 配置可解析"
    else
        fail "compose 配置无法解析：docker compose config"
    fi
fi

echo "== 4. Nginx 配置语法 =="
if docker compose run --rm --no-deps --entrypoint nginx web -t 2>/dev/null; then
    ok "nginx.conf 语法通过"
else
    warn "无法通过容器校验 nginx 配置（首次构建前执行属正常）"
fi

echo "== 5. 证书与端口 =="
if [ -f deploy/certbot-web/.keep ]; then ok "certbot webroot 目录存在"; else warn "deploy/certbot-web 未创建，首次签发前会由脚本创建"; fi
if command -v ss >/dev/null 2>&1; then
    ss -lntp | grep -q ':80 ' && warn "80 端口已被占用，请确认不是旧服务" || ok "80 端口空闲"
    ss -lntp | grep -q ':443 ' && warn "443 端口已被占用" || ok "443 端口空闲"
fi

echo "== 6. 数据库可写性与扩展 =="
if docker compose ps --status running 2>/dev/null | grep -q postgres; then
    if docker compose exec -T postgres psql -U "${POSTGRES_USER:-fresh}" -d "${POSTGRES_DB:-fresh_rag}" -c "SELECT 1" >/dev/null 2>&1; then
        ok "数据库可连接"
    else
        fail "数据库无法连接"
    fi
    if docker compose exec -T postgres psql -U "${POSTGRES_USER:-fresh}" -d "${POSTGRES_DB:-fresh_rag}" -tc "SELECT 1 FROM pg_extension WHERE extname='vector'" | grep -q 1; then
        ok "pgvector 已安装"
    else
        fail "pgvector 未安装（应使用 pgvector/pgvector 镜像）"
    fi
else
    warn "postgres 未启动，跳过数据库检查"
fi

echo
if [ "$FAIL" -eq 0 ]; then
    echo "自检通过，可以继续执行部署步骤。"
    exit 0
fi
echo "自检发现 $FAIL 个阻塞问题，请修复后重跑。"
exit 1
