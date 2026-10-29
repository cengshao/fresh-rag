#!/usr/bin/env bash
# CI 自举 E2E 数据：临时 SQLite + QZTC 数据包 + UI 固定账号
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DB="$ROOT/backend/data/review-e2e.db"
export DATABASE_URL="sqlite+aiosqlite:///$DB"
export SEED_ON_STARTUP="true"
export STUDENT_REQUIRE_ACTIVATION="false"
export ENFORCE_PASSWORD_CHANGE="false"
export RATE_LIMIT_ENABLED="false"

rm -f "$DB" "$DB-wal" "$DB-shm"
cd "$ROOT/backend"
python -m app.cli init-db
python -m app.cli import-schools \
  --dir "$ROOT/datasets/schools" \
  --only QZTC \
  --admin-password "Qztc@12345"
python "$ROOT/backend/scripts/prepare_ui_fixtures.py"
echo "E2E 夹具已生成：$ROOT/results/e2e-20261026/fixtures.json"
