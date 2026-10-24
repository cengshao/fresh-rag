#!/usr/bin/env bash
# 统一质量门禁：本地与 CI 共用同一套命令，保证「本地能过 = CI 能过」。
#
# 用法：
#   bash scripts/quality.sh          # 全量
#   bash scripts/quality.sh backend  # 只跑后端
#   bash scripts/quality.sh frontend # 只跑前端
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCOPE="${1:-all}"

run_backend() {
  echo "== 后端：ruff =="
  (cd "$ROOT/backend" && python -m ruff check app)

  echo "== 后端：mypy（核心模块门禁）=="
  (cd "$ROOT/backend" && python -m mypy app/core app/schemas --follow-imports=skip)

  echo "== 后端：pytest + 覆盖率 =="
  (cd "$ROOT/backend" && python -m pytest -q --cov=app --cov-report=term-missing:skip-covered)

  echo "== 后端：schema 一致性 =="
  # CI 上是空库，先建表再比对；本地已有库时幂等
  (cd "$ROOT/backend" && python -m app.cli init-db && python -m app.cli db-check)
}

run_frontend() {
  for app in admin-web h5-web; do
    echo "== $app：typecheck =="
    (cd "$ROOT/$app" && npm run typecheck)

    echo "== $app：eslint =="
    (cd "$ROOT/$app" && npm run lint)

    echo "== $app：vitest =="
    (cd "$ROOT/$app" && npm run test)
  done
}

case "$SCOPE" in
  backend) run_backend ;;
  frontend) run_frontend ;;
  all)
    run_backend
    run_frontend
    ;;
  *)
    echo "未知范围：$SCOPE（可选 backend / frontend / all）" >&2
    exit 2
    ;;
esac

echo "质量门禁全部通过"
