#!/usr/bin/env bash
# 首次申请 Let's Encrypt 证书（webroot 方式），完成后自动续期由 cron 负责
# 用法：DOMAIN=fresh.example.edu.cn EMAIL=admin@example.edu.cn ./deploy/init-letsencrypt.sh
set -euo pipefail

DOMAIN="${DOMAIN:?请设置 DOMAIN，例如 fresh.example.edu.cn}"
EMAIL="${EMAIL:?请设置 EMAIL，用于证书到期通知}"
COMPOSE_DIR="${COMPOSE_DIR:-/opt/fresh-rag}"
CERT_PATH="/etc/letsencrypt/live/fresh"

cd "$COMPOSE_DIR"
mkdir -p deploy/certbot-web

echo "[1/5] 生成临时自签证书，保证 Nginx 能先启动"
docker compose run --rm --entrypoint "\
  sh -c 'apk add --no-cache openssl >/dev/null && \
  openssl req -x509 -nodes -newkey rsa:2048 -days 1 \
  -keyout /etc/letsencrypt/live/fresh/privkey.pem \
  -out /etc/letsencrypt/live/fresh/fullchain.pem \
  -subj \"/CN=localhost\"'" certbot

echo "[2/5] 启动 Nginx"
docker compose up -d web
sleep 3

echo "[3/5] 删除临时证书"
docker compose run --rm --entrypoint "\
  sh -c 'rm -rf /etc/letsencrypt/live/fresh /etc/letsencrypt/archive/fresh /etc/letsencrypt/renewal/fresh.conf'" certbot

echo "[4/5] 申请正式证书"
docker compose run --rm --entrypoint "\
  certbot certonly --webroot -w /var/www/certbot \
  -d ${DOMAIN} --email ${EMAIL} --agree-tos --no-eff-email --non-interactive" certbot

echo "[5/5] 重载 Nginx"
docker compose exec web nginx -s reload

echo "完成。请把 nginx.conf 中 server_name 改为 ${DOMAIN}，并配置定时续期："
echo "0 3 * * * cd ${COMPOSE_DIR} && docker compose run --rm --entrypoint 'certbot renew --webroot -w /var/www/certbot --quiet' certbot && docker compose exec web nginx -s reload"
