#!/usr/bin/env bash
# 备案完成后，从「8080 HTTP 验收」切到「443 HTTPS 正式」
#
#   DOMAIN=yx.xxx.edu.cn EMAIL=admin@xxx.edu.cn sudo bash deploy/enable-https.sh
#
# 做四件事：
#   1. 校验域名解析是否指向本机公网 IP（解析不对，证书申请必然失败）
#   2. 备份 nginx.conf，把 server_name 从 _ 换成真实域名
#   3. 停掉 HTTP 覆盖层，改用基座 compose（80/443）
#   4. 申请证书 → 重启 → 用 HTTPS 复检
#
# 回滚：把 nginx.conf.bak 覆盖回去，再跑 HTTP 模式即可。

set -Eeuo pipefail

DOMAIN="${DOMAIN:?请设置 DOMAIN，例如 yx.xxx.edu.cn}"
EMAIL="${EMAIL:?请设置 EMAIL，用于证书到期通知}"
APP_DIR="${APP_DIR:-/opt/fresh-rag}"
BASE_URL="https://${DOMAIN}"
CYAN='\033[36m'; GREEN='\033[32m'; YELLOW='\033[33m'; RED='\033[31m'; BOLD='\033[1m'; NC='\033[0m'

step() { printf "\n${CYAN}${BOLD}== %s ==${NC}\n" "$1"; }
ok() { printf "  ${GREEN}✓${NC} %s\n" "$1"; }
warn() { printf "  ${YELLOW}!${NC} %s\n" "$1"; }
die() { printf "\n${RED}✗ %s${NC}\n" "$1"; shift || true; for c in "$@"; do printf "  排查：%s\n" "$c"; done; exit 1; }

[ "$(id -u)" -eq 0 ] || die "需要 root" "用 sudo 重跑"
[ -d "$APP_DIR" ] || die "目录不存在：$APP_DIR" "确认 APP_DIR 或先跑 bootstrap-server.sh"
cd "$APP_DIR"

step "1/6 校验域名解析"
PUBLIC_IP=$(curl -fsS --max-time 5 https://ipinfo.io/ip 2>/dev/null || true)
RESOLVED=$(getent hosts "$DOMAIN" 2>/dev/null | awk '{print $1; exit}' || true)
if [ -z "$RESOLVED" ]; then RESOLVED=$(dig +short "$DOMAIN" 2>/dev/null | tail -n1 || true); fi
ok "本机公网 IP：${PUBLIC_IP:-未知}"
ok "域名解析到：${RESOLVED:-未解析}"
if [ -n "$PUBLIC_IP" ] && [ -n "$RESOLVED" ] && [ "$PUBLIC_IP" != "$RESOLVED" ]; then
  warn "解析与公网 IP 不一致，证书申请会失败。请先把 A 记录指向 $PUBLIC_IP 并等待生效"
  printf "  继续执行会失败，已中止。\n"
  exit 1
fi

step "2/6 停用 HTTP 覆盖层"
docker compose -f docker-compose.yml -f deploy/compose.http.yml down \
  || die "停止 HTTP 栈失败" "docker compose ps"
ok "HTTP 栈已停止（数据卷保留）"

step "3/6 更新 Nginx server_name"
if grep -q "server_name ${DOMAIN};" deploy/nginx.conf; then
  ok "server_name 已是 $DOMAIN，跳过"
else
  cp deploy/nginx.conf "deploy/nginx.conf.bak.$(date +%s)"
  sed -i "s/server_name _;/server_name ${DOMAIN};/g" deploy/nginx.conf
  ok "已替换 server_name，备份为 deploy/nginx.conf.bak.*"
fi

step "4/6 申请证书并启动 HTTPS"
DOMAIN="$DOMAIN" EMAIL="$EMAIL" COMPOSE_DIR="$APP_DIR" bash deploy/init-letsencrypt.sh \
  || die "证书申请失败" \
     "确认 80 端口安全组已放行" \
     "dig +short $DOMAIN 是否等于 $PUBLIC_IP" \
     "docker compose run --rm --entrypoint 'ls /etc/letsencrypt/live' certbot"

step "5/6 构建并启动（443）"
docker compose up -d --build || die "启动失败" "docker compose logs --tail=100 web"

printf "  等待 HTTPS 就绪"
for i in $(seq 1 60); do
  if curl -fsSk --max-time 3 "${BASE_URL}/healthz" >/dev/null 2>&1; then
    printf " ${GREEN}ok${NC}\n"; break
  fi
  printf "."; sleep 2
  if [ "$i" -eq 60 ]; then die "HTTPS 健康检查超时" "docker compose ps" "docker compose logs --tail=100 web"; fi
done

step "6/6 复检"
bash deploy/post-deploy-check.sh "$BASE_URL" || warn "自检存在 FAIL，请按上文排查"

printf "\n${GREEN}${BOLD}================ 已切换 HTTPS ================${NC}\n"
printf "  管理端   %s/\n" "$BASE_URL"
printf "  学生端   %s/m/\n" "$BASE_URL"
printf "\n  还需手动补两步：\n"
printf "  1. 更新 .env 的 CORS_ORIGINS=%s，然后 docker compose up -d api\n" "$BASE_URL"
printf "  2. 配置证书续期 cron（见 docs/17 第 6 节）\n"
printf "${GREEN}=============================================${NC}\n"
