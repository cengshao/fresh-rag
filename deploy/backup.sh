#!/usr/bin/env bash
# 每日备份：数据库全量 dump + 上传目录打包，保留 14 天
# crontab: 30 2 * * * /opt/fresh-rag/deploy/backup.sh >> /var/log/fresh-backup.log 2>&1
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/data/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
COMPOSE_DIR="${COMPOSE_DIR:-/opt/fresh-rag}"
STAMP="$(date +%Y%m%d-%H%M%S)"

mkdir -p "$BACKUP_DIR"
cd "$COMPOSE_DIR"

echo "[$(date '+%F %T')] 开始备份 $STAMP"

# 1. 数据库
docker compose exec -T postgres pg_dump \
    -U "${POSTGRES_USER:-fresh}" \
    -d "${POSTGRES_DB:-fresh_rag}" \
    --format=custom --no-owner --no-acl \
    > "$BACKUP_DIR/db-$STAMP.dump"

# 2. 上传文件（知识库原文与新生材料）
docker run --rm \
    -v fresh-rag_uploads:/data/uploads:ro \
    -v "$BACKUP_DIR":/backup \
    alpine:3.20 \
    tar -czf "/backup/uploads-$STAMP.tar.gz" -C /data uploads

# 3. 校验与清理
gzip -t "$BACKUP_DIR/uploads-$STAMP.tar.gz"
find "$BACKUP_DIR" -type f -mtime +"$RETENTION_DAYS" -delete

echo "[$(date '+%F %T')] 备份完成：db-$STAMP.dump / uploads-$STAMP.tar.gz"
du -sh "$BACKUP_DIR" | awk '{print "当前备份占用：" $1}'
