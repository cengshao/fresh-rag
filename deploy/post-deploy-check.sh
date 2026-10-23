#!/usr/bin/env bash
# 部署后自检：在目标服务器上执行，全部 PASS 才算部署成功。
#
#   ./deploy/post-deploy-check.sh https://yx.example.edu.cn
#
# 退出码：0 全部通过；1 有 FAIL（会逐条打印原因）。
#
# 与 preflight.sh 的分工：
#   preflight  = 部署前检查配置与文件（还没起服务）
#   post-deploy = 部署后验证真实行为（服务已起、证书已签）

set -uo pipefail

BASE="${1:-http://127.0.0.1}"
BASE="${BASE%/}"
FAIL=0
WARN=0

# 部署可能用了 HTTP 覆盖层；带上它，容器与数据库参数才和实际运行一致
COMPOSE="docker compose -f docker-compose.yml"
if [ -f deploy/compose.http.yml ]; then
  COMPOSE="$COMPOSE -f deploy/compose.http.yml"
fi
if [ -f deploy/compose.lowmem.yml ]; then
  COMPOSE="$COMPOSE -f deploy/compose.lowmem.yml"
fi

pass() { printf '  \033[32mPASS\033[0m  %s\n' "$1"; }
warn() { printf '  \033[33mWARN\033[0m  %s\n' "$1"; WARN=$((WARN + 1)); }
fail() { printf '  \033[31mFAIL\033[0m  %s\n' "$1"; FAIL=$((FAIL + 1)); }

section() { printf '\n\033[36m== %s ==\033[0m\n' "$1"; }

# ---------------------------------------------------------------- 1. 容器
section "容器状态"
if command -v docker >/dev/null 2>&1; then
  for name in api worker postgres redis web; do
    state=$($COMPOSE ps --format '{{.Service}} {{.State}}' 2>/dev/null | awk -v s="$name" '$1==s{print $2}')
    if [ "$state" = "running" ]; then
      pass "$name 运行中"
    else
      fail "$name 状态异常（${state:-未找到}）"
    fi
  done
else
  warn "未安装 docker，跳过容器检查（本地开发可忽略）"
fi

# ---------------------------------------------------------------- 2. 探针
section "健康探针"
code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/healthz" || echo 000)
[ "$code" = "200" ] && pass "/healthz 200" || fail "/healthz 返回 $code"

ready=$(curl -s "$BASE/readyz" || echo '')
echo "$ready" | grep -q '"database": *true' && pass "/readyz database=true" || fail "/readyz 数据库未就绪：$ready"

# ---------------------------------------------------------------- 3. 安全
section "静态目录与鉴权"
up=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/uploads/" || echo 000)
if [ "$up" = "404" ] || [ "$up" = "403" ]; then
  pass "/uploads 已关闭（$up）"
else
  fail "/uploads 可直接访问（$up），证件照存在泄露风险"
fi

mt=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/api/v1/files/material/00000000-0000-0000-0000-000000000000" || echo 000)
if [ "$mt" = "401" ] || [ "$mt" = "404" ] || [ "$mt" = "422" ]; then
  pass "材料网关拒绝匿名访问（$mt）"
else
  fail "材料网关未鉴权（$mt）"
fi

# ---------------------------------------------------------------- 4. 数据库
section "数据库与向量"
if command -v docker >/dev/null 2>&1; then
  # 用容器内的 POSTGRES_USER / POSTGRES_DB：compose 里用户名是 fresh，
  # 硬编码 -U postgres 会报 role does not exist，进而把所有数据库检查误判为失败
  psql_q() {
    $COMPOSE exec -T postgres sh -c \
      'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "$1"' sh "$1" 2>/dev/null | tr -d '[:space:]'
  }

  Q_EXT="SELECT count(1) FROM pg_extension WHERE extname = 'vector'"
  EXT_N=$(psql_q "$Q_EXT")
  if [ "${EXT_N:-0}" -ge 1 ]; then pass "pgvector 已安装"; else fail "pgvector 未安装"; fi

  Q_DIM="SELECT atttypmod FROM pg_attribute WHERE attrelid = to_regclass('rag_vectors') AND attname = 'embedding'"
  dims=$(psql_q "$Q_DIM")
  if [ -n "$dims" ]; then
    pass "向量列维度 = $dims（需与 .env 的 EMBEDDING_DIM 一致）"
  else
    warn "rag_vectors 表不存在（尚未索引任何文档）"
  fi

  for t in schools students kb_chunks checkin_scans; do
    Q_CNT="SELECT count(1) FROM $t"
    n=$(psql_q "$Q_CNT")
    if [ -n "$n" ]; then pass "$t = ${n} 行"; else warn "$t 查询失败"; fi
  done
fi

# ---------------------------------------------------------------- 5. SSE
# 不请求真实接口（未登录必 401，判断不了缓冲）；直接检查 Nginx 配置里是否关闭缓冲，
# 这个结论与线上行为一一对应，且不受登录态干扰。
section "SSE 流式（AI 回答必须逐字返回）"
SSE_OK=0
for conf in ./deploy/nginx.conf ./deploy/nginx.http.conf; do
  if [ -f "$conf" ] && grep -q 'proxy_buffering off' "$conf"; then
    SSE_OK=1
    pass "$(basename "$conf") 已设置 proxy_buffering off"
  fi
done
if [ "$SSE_OK" -eq 0 ]; then
  fail "Nginx 配置缺少 proxy_buffering off，AI 回答会被整段缓冲"
fi
if grep -q 'proxy_read_timeout 300s' ./deploy/nginx.http.conf 2>/dev/null; then
  pass "SSE 读超时 300s（长回答不会被中断）"
else
  warn "未找到 proxy_read_timeout 300s，长回答可能中途断开"
fi

# ---------------------------------------------------------------- 6. 备份
section "备份与证书"
# backup.sh 默认写到 /data/backups；也兼容仓库内 ./backups
BK_DIR=""
for d in "${BACKUP_DIR:-/data/backups}" ./backups; do
  if [ -d "$d" ]; then BK_DIR="$d"; break; fi
done

if [ -n "$BK_DIR" ]; then
  latest=$(find "$BK_DIR" -name '*.dump' -mtime -2 2>/dev/null | head -n1)
  if [ -z "$latest" ]; then
    latest=$(find "$BK_DIR" -name '*.sql*' -mtime -2 2>/dev/null | head -n1)
  fi
  if [ -n "$latest" ]; then
    pass "48 小时内有备份：$latest"
  else
    fail "48 小时内没有新备份（目录 $BK_DIR）"
  fi
else
  warn "未找到备份目录（$BACKUP_DIR 或 ./backups）"
fi

CERT=$(ls -1 /etc/letsencrypt/live/*/fullchain.pem 2>/dev/null | head -n1 || true)
if [ -n "$CERT" ]; then
  end=$(openssl x509 -enddate -noout -in "$CERT" 2>/dev/null | cut -d= -f2)
  END_TS=$(date -d "$end" +%s)
  NOW_TS=$(date +%s)
  days=$(( (END_TS - NOW_TS) / 86400 ))
  if [ "$days" -gt 14 ]; then
    pass "证书剩余 $days 天"
  else
    fail "证书仅剩 $days 天，需检查续期"
  fi
else
  warn "未检测到证书（HTTP 部署可忽略）"
fi

# ---------------------------------------------------------------- 7. 测试
section "回归测试"
if command -v docker >/dev/null 2>&1; then
  # 生产镜像只装运行时依赖，不含 pytest；缺了就跳过，不算失败
  if ! $COMPOSE exec -T api python -c 'import pytest' >/dev/null 2>&1; then
    warn "镜像内未安装 pytest（生产镜像不含测试依赖），跳过；请在开发机执行 pytest -q"
  elif $COMPOSE exec -T api pytest -q >/tmp/pytest.out 2>&1; then
    pass "pytest 通过：$(tail -n1 /tmp/pytest.out)"
  else
    fail "pytest 失败，详见 /tmp/pytest.out"
  fi
fi

# ---------------------------------------------------------------- 汇总
printf '\n\033[36m== 汇总 ==\033[0m\n'
printf '  FAIL: %d   WARN: %d\n' "$FAIL" "$WARN"
if [ "$FAIL" -eq 0 ]; then
  printf '  \033[32m部署自检通过，可进入演练。\033[0m\n'
  exit 0
fi
printf '  \033[31m存在阻塞项，禁止开放给新生。\033[0m\n'
exit 1
