#!/usr/bin/env bash
# 配置通义千问（DashScope）并重建全部知识库索引
# 用法：cd /opt/fresh-rag && bash deploy/configure-llm.sh
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
COMPOSE="docker compose -f docker-compose.yml -f deploy/compose.http.yml"

if [ ! -f .env ]; then
  echo "缺少 .env，请先完成部署" >&2
  exit 1
fi

read -r -s -p "DashScope API Key: " API_KEY
echo
if [ -z "$API_KEY" ]; then
  echo "API Key 不能为空" >&2
  exit 1
fi

cp .env ".env.bak.$(date +%Y%m%d%H%M%S)"

python3 - "$API_KEY" <<'PY'
import sys
from pathlib import Path

key = sys.argv[1]
updates = {
    "LLM_PROVIDER": "dashscope",
    "LLM_API_KEY": key,
    "CHAT_MODEL": "qwen-plus",
    "EMBEDDING_PROVIDER": "dashscope",
    "EMBEDDING_API_KEY": key,
    "EMBEDDING_MODEL": "text-embedding-v3",
    "EMBEDDING_DIM": "1024",
}
path = Path(".env")
lines = path.read_text(encoding="utf-8").splitlines()
seen = set()
out = []
for line in lines:
    if "=" in line and not line.lstrip().startswith("#"):
        name = line.split("=", 1)[0].strip()
        if name in updates:
            out.append(f"{name}={updates[name]}")
            seen.add(name)
            continue
    out.append(line)
for name, value in updates.items():
    if name not in seen:
        out.append(f"{name}={value}")
path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY

chmod 600 .env
echo "配置已写入 .env，重启 api/worker..."
$COMPOSE up -d api worker

for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8080/readyz >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

echo "重建知识库索引（可能需要数分钟）..."
$COMPOSE exec -T api python -m app.cli index all
echo "完成。请在 H5 问答页确认回答来自真实模型。"
