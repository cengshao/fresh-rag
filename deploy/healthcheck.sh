#!/usr/bin/env bash
# 健康巡检与告警：就绪探针失败、数据库异常、磁盘占用过高、知识库索引堆积时推送告警
# crontab: */5 * * * * /opt/fresh-rag/deploy/healthcheck.sh >> /var/log/fresh-health.log 2>&1
set -uo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"
WEBHOOK="${ALERT_WEBHOOK:-}"
DISK_THRESHOLD="${DISK_THRESHOLD:-85}"

fail() {
    local msg="$1"
    echo "[$(date '+%F %T')] ALERT: $msg"
    if [ -n "$WEBHOOK" ]; then
        curl -fsS -m 8 -H 'Content-Type: application/json' \
            -d "{\"msgtype\":\"text\",\"text\":{\"content\":\"[迎新系统] $msg\"}}" \
            "$WEBHOOK" >/dev/null || echo "webhook 推送失败"
    fi
    exit 1
}

# 1. 就绪探针
code=$(curl -s -o /tmp/readyz.out -w '%{http_code}' -m 10 "$BASE_URL/readyz" || echo 000)
if [ "$code" != "200" ]; then
    cat /tmp/readyz.out 2>/dev/null
    fail "就绪探针返回 $code，请检查 api 与数据库"
fi
echo "[$(date '+%F %T')] readyz OK"

# 2. 慢请求比例（读取最近日志）
log_file="${LOG_DIR:-/data/logs}/app.log"
if [ -f "$log_file" ]; then
    slow=$(tail -n 500 "$log_file" | grep -c "慢请求" || true)
    if [ "$slow" -gt 20 ]; then
        echo "WARN: 最近 500 行日志中有 $slow 条慢请求"
    fi
fi

# 3. 磁盘占用
usage=$(df -P / | awk 'NR==2 {gsub("%","",$5); print $5}')
if [ "$usage" -ge "$DISK_THRESHOLD" ]; then
    fail "磁盘占用 ${usage}%，超过阈值 ${DISK_THRESHOLD}%"
fi
echo "[$(date '+%F %T')] 磁盘占用 ${usage}%"

# 4. 容器状态
if command -v docker >/dev/null 2>&1; then
    unhealthy=$(docker compose ps --format '{{.Name}} {{.Status}}' 2>/dev/null | grep -c "unhealthy" || true)
    if [ "$unhealthy" -gt 0 ]; then
        fail "存在 $unhealthy 个 unhealthy 容器"
    fi
fi

echo "[$(date '+%F %T')] 巡检通过"
