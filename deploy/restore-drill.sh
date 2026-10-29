#!/usr/bin/env bash
# 恢复演练：把最新备份还原到临时库，验证备份可用；不触碰生产库
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-$ROOT/backups}"
DUMP="$(ls -1t "$BACKUP_DIR"/fresh-rag-*.sql.gz 2>/dev/null | head -1 || true)"
if [ -z "$DUMP" ]; then
  echo "没有找到备份文件：$BACKUP_DIR" >&2
  exit 1
fi

TMP_DB="restore_drill_$(date +%s)"
USER="${POSTGRES_USER:-fresh}"
cleanup() {
  docker compose -f "$ROOT/docker-compose.yml" exec -T postgres \
    psql -U "$USER" -d postgres -c "DROP DATABASE IF EXISTS $TMP_DB" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker compose -f "$ROOT/docker-compose.yml" exec -T postgres \
  psql -U "$USER" -d postgres -c "CREATE DATABASE $TMP_DB"
gunzip -c "$DUMP" | docker compose -f "$ROOT/docker-compose.yml" exec -T postgres \
  psql -U "$USER" -d "$TMP_DB" >/dev/null

docker compose -f "$ROOT/docker-compose.yml" exec -T postgres \
  psql -U "$USER" -d "$TMP_DB" -c "SELECT count(*) AS schools FROM schools;" \
  -c "SELECT count(*) AS students FROM students;"
echo "恢复演练通过：$DUMP"
