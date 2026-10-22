#!/usr/bin/env bash
# 释放服务器前把数据带走（答辩结束后退订、或迁移到另一台机器）
#
#   cd /opt/fresh-rag && sudo bash deploy/export-data.sh
#
# 产出：backups/fresh-export-<时间戳>.tar.gz
#   ├── db.sql          数据库全量（pg_dump 自定义格式，pg_restore 可直接还原）
#   ├── uploads.tar.gz  材料照片、知识库原始文档
#   └── env.backup      .env（含密钥，务必离线保存）
#
# 校验：同目录生成 .sha256，下载到本地后可 `sha256sum -c` 校验完整性。

set -Eeuo pipefail

APP_DIR="${APP_DIR:-/opt/fresh-rag}"
COMPOSE_FILES="-f docker-compose.yml"
[ -f "$APP_DIR/deploy/compose.http.yml" ] && COMPOSE_FILES="$COMPOSE_FILES -f deploy/compose.http.yml"

cd "$APP_DIR"
STAMP=$(date '+%Y%m%d-%H%M%S')
OUT_DIR="$APP_DIR/backups"
WORK="$OUT_DIR/export-$STAMP"
mkdir -p "$WORK"

echo "== 导出数据库 =="
# 用自定义格式，保留约束与索引，pg_restore 可直接还原
docker compose $COMPOSE_FILES exec -T postgres \
  pg_dump -U fresh -d fresh_rag -Fc > "$WORK/db.dump"
DB_SIZE=$(du -h "$WORK/db.dump" | cut -f1)
echo "   db.dump  ${DB_SIZE}"

echo "== 导出上传文件 =="
# uploads 是命名卷，用临时容器打包，避免依赖宿主机挂载点
docker compose $COMPOSE_FILES run --rm --no-deps -T \
  -v fresh-rag_uploads:/data/uploads:ro \
  --entrypoint sh api -c 'tar czf - -C /data uploads' > "$WORK/uploads.tar.gz"
UP_SIZE=$(du -h "$WORK/uploads.tar.gz" | cut -f1)
echo "   uploads.tar.gz  ${UP_SIZE}"

echo "== 备份配置 =="
if [ -f .env ]; then
  cp .env "$WORK/env.backup"
  chmod 600 "$WORK/env.backup"
  echo "   env.backup（含 SECRET_KEY / FIELD_ENCRYPT_KEY，务必离线保存）"
fi

echo "== 打包 =="
TARBALL="$OUT_DIR/fresh-export-$STAMP.tar.gz"
tar czf "$TARBALL" -C "$OUT_DIR" "export-$STAMP"
pushd "$OUT_DIR" >/dev/null
sha256sum "fresh-export-$STAMP.tar.gz" > "fresh-export-$STAMP.tar.gz.sha256"
popd >/dev/null
rm -rf "$WORK"

SIZE=$(du -h "$TARBALL" | cut -f1)
cat <<EOF

================ 导出完成 ================
  文件    $TARBALL  ${SIZE}
  校验    $TARBALL.sha256

  下载到本地（在你自己电脑上执行）：
  scp root@<服务器IP>:$TARBALL .
  scp root@<服务器IP>:$TARBALL.sha256 .
  sha256sum -c fresh-export-$STAMP.tar.gz.sha256

  本地还原（可选，用于答辩演示离线备份）：
  docker compose up -d postgres
  docker compose exec -T postgres pg_restore -U fresh -d fresh_rag --clean --if-exists < db.dump

  ⚠ env.backup 含密钥：FIELD_ENCRYPT_KEY 丢失后，导出的身份证数据将永久无法解密。
=========================================
EOF
