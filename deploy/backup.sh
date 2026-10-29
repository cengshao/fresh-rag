#!/usr/bin/env bash
# 生产备份：PostgreSQL 逻辑备份 + 上传目录打包；失败时退出非零，便于 cron/告警捕获
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-$ROOT/backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

DUMP="$BACKUP_DIR/fresh-rag-$STAMP.sql.gz"
docker compose -f "$ROOT/docker-compose.yml" exec -T postgres \
  pg_dump -U "${POSTGRES_USER:-fresh}" -d "${POSTGRES_DB:-fresh_rag}" --no-owner \
  | gzip > "$DUMP"

# uploads 是命名卷：从运行中的 api 容器复制，避免猜测 compose 项目名前缀
TMP_UPLOADS="$BACKUP_DIR/uploads-$STAMP"
mkdir -p "$TMP_UPLOADS"
docker compose -f "$ROOT/docker-compose.yml" cp api:/data/uploads/. "$TMP_UPLOADS"/
tar czf "$BACKUP_DIR/uploads-$STAMP.tar.gz" -C "$TMP_UPLOADS" .
rm -rf "$TMP_UPLOADS"

sha256sum "$DUMP" "$BACKUP_DIR/uploads-$STAMP.tar.gz" > "$BACKUP_DIR/checksums-$STAMP.txt"
find "$BACKUP_DIR" -type f -mtime "+$KEEP_DAYS" -delete

echo "备份完成：$DUMP"
