#!/usr/bin/env bash
# 阿里云一键部署（无域名 / 8080 验收版）
#
#   sudo bash bootstrap-server.sh --llm-key 'sk-xxxx'
#   sudo bash bootstrap-server.sh --dry-run            # 只打印计划，不动系统
#
# 九个阶段：探测 → 依赖 → Docker → swap → 代码 → 配置 → 建库 → 启动 → 数据
# 幂等：重复执行不会覆盖已有 .env，不会重复建校。
# 失败即停，并打印该阶段的排查命令，避免留下半成品状态。

set -Eeuo pipefail

# ---------------------------------------------------------------- 参数
REPO="${REPO:-https://gitee.com/zzzz44444/fresh-rag.git}"
APP_DIR="${APP_DIR:-/opt/fresh-rag}"
BRANCH="${BRANCH:-main}"
LLM_PROVIDER="deepseek"
LLM_KEY=""
CHAT_MODEL="deepseek-chat"
DRY_RUN=false
SKIP_DATA=false

while [ $# -gt 0 ]; do
  case "$1" in
    --repo) REPO="$2"; shift 2 ;;
    --dir) APP_DIR="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --llm-key) LLM_KEY="$2"; shift 2 ;;
    --llm-provider) LLM_PROVIDER="$2"; shift 2 ;;
    --chat-model) CHAT_MODEL="$2"; shift 2 ;;
    --skip-data) SKIP_DATA=true; shift ;;
    --dry-run) DRY_RUN=true; shift ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "未知参数：$1（用 --help 查看用法）"; exit 2 ;;
  esac
done

STEP=0
LOG_FILE="/var/log/fresh-bootstrap.log"
CYAN='\033[36m'; GREEN='\033[32m'; YELLOW='\033[33m'; RED='\033[31m'; BOLD='\033[1m'; NC='\033[0m'

stage() { STEP="$1"; printf "\n${CYAN}${BOLD}[%s/9] %s${NC}\n" "$1" "$2"; }
ok()   { printf "  ${GREEN}✓${NC} %s\n" "$1"; }
warn() { printf "  ${YELLOW}!${NC} %s\n" "$1"; }
die()  { printf "\n${RED}✗ 失败于第 %s 步：%s${NC}\n" "$STEP" "$1"; shift || true; for c in "$@"; do printf "  排查：%s\n" "$c"; done; printf "\n  完整日志：%s\n" "$LOG_FILE"; exit 1; }

# 统一执行入口：dry-run 下只打印
run() {
  if $DRY_RUN; then
    printf "  ${YELLOW}[dry-run]${NC} %s\n" "$*"
    return 0
  fi
  printf "  → %s\n" "$*"
  eval "$@" >>"$LOG_FILE" 2>&1 || return 1
}

if ! $DRY_RUN; then
  mkdir -p "$(dirname "$LOG_FILE")"
  : >"$LOG_FILE"
fi

printf "${BOLD}迎新平台 · 一键部署${NC}\n"
printf "目标目录：%s    分支：%s\n" "$APP_DIR" "$BRANCH"
if $DRY_RUN; then
  printf "${YELLOW}当前为 dry-run，不会修改系统${NC}\n"
fi

# ---------------------------------------------------------------- 1 探测
stage 1 "环境探测"
[ "$(id -u)" -eq 0 ] || $DRY_RUN || die "需要 root 权限" "用 sudo bash $0 重跑"
ok "root 权限"

if [ -f /etc/os-release ]; then
  . /etc/os-release
  ID_VAL="${ID:-unknown}"
  LIKE_VAL="${ID_LIKE:-unknown}"
  FAMILY="$ID_VAL $LIKE_VAL"
  if echo "$FAMILY" | grep -qiE 'debian|ubuntu'; then
    PM="apt"
  elif echo "$FAMILY" | grep -qiE 'rhel|centos|fedora|alinux'; then
    PM="dnf"
  else
    PM="apt"
    warn "未识别的发行版（ID=$ID），按 apt 处理"
  fi
  ok "系统：${PRETTY_NAME:-$NAME}（包管理器 $PM）"
else
  die "无法识别系统" "cat /etc/os-release"
fi
[ "$(uname -m)" = "x86_64" ] || [ "$(uname -m)" = "aarch64" ] || warn "架构 $(uname -m) 未验证，可能缺 arm 镜像"
command -v curl >/dev/null 2>&1 || die "缺少 curl" "apt-get install -y curl 或 dnf install -y curl"

# ---------------------------------------------------------------- 2 依赖
stage 2 "安装基础依赖"
if [ "$PM" = "apt" ]; then
  run "apt-get update -y" || die "apt update 失败" "检查 /etc/apt/sources.list"
  run "DEBIAN_FRONTEND=noninteractive apt-get install -y git curl ca-certificates openssl tzdata" \
    || die "依赖安装失败" "apt-get install -y git curl ca-certificates openssl"
else
  run "dnf install -y git curl ca-certificates openssl tar" || die "依赖安装失败" "dnf install -y git curl"
fi
ok "git / curl / openssl 就绪"

# ---------------------------------------------------------------- 3 Docker
stage 3 "Docker 与 Compose"
if ! command -v docker >/dev/null 2>&1; then
  warn "未安装 Docker，使用官方脚本安装（约 1-2 分钟）"
  run "curl -fsSL https://get.docker.com | sh" || die "Docker 安装失败" "curl -fsSL https://get.docker.com -o /tmp/d.sh && bash /tmp/d.sh"
  run "systemctl enable --now docker" || warn "docker 服务启动失败，请手动 systemctl start docker"
else
  ok "Docker 已安装"
fi
$DRY_RUN || systemctl is-active --quiet docker || die "Docker 未运行" "systemctl start docker && systemctl status docker"

if $DRY_RUN; then
  ok "跳过 Compose 版本校验（dry-run）"
else
  CV=$(docker compose version --short 2>/dev/null || echo "0.0.0")
  MAJOR=${CV%%.*}; REST=${CV#*.}; MINOR=${REST%%.*}
  if [ "${MAJOR:-0}" -lt 2 ] || { [ "${MAJOR:-0}" -eq 2 ] && [ "${MINOR:-0}" -lt 24 ]; }; then
    die "Compose 版本 $CV 低于 2.24，不支持 ports !override" \
        "apt-get install -y docker-compose-plugin 或 dnf install -y docker-compose-plugin" \
        "docker compose version"
  fi
  ok "Compose $CV（≥2.24）"
fi

# ---------------------------------------------------------------- 4 swap
stage 4 "Swap"
MEM_MB=$(awk '/MemTotal/ {printf "%d", $2/1024}' /proc/meminfo)
SWAP_MB=$(awk '/SwapTotal/ {printf "%d", $2/1024}' /proc/meminfo)
if [ "$MEM_MB" -lt 7000 ] && [ "$SWAP_MB" -eq 0 ]; then
  warn "内存 ${MEM_MB}MB 且无 swap，创建 2G（前端构建防 OOM）"
  run "fallocate -l 2G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048" || die "创建 swapfile 失败"
  run "chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile" || die "启用 swap 失败"
  run "grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab" || warn "fstab 写入失败，重启后 swap 会失效"
  ok "swap 2G 已启用"
else
  ok "内存 ${MEM_MB}MB / swap ${SWAP_MB}MB，无需处理"
fi

# ---------------------------------------------------------------- 5 代码
stage 5 "拉取代码"
if [ -d "$APP_DIR/.git" ]; then
  ok "已存在仓库，执行 git pull"
  run "git -C '$APP_DIR' fetch --all --prune" || die "git fetch 失败" "cd $APP_DIR && git status"
  run "git -C '$APP_DIR' checkout '$BRANCH'" || die "切换分支失败"
  run "git -C '$APP_DIR' pull --ff-only origin '$BRANCH'" \
    || die "git pull 失败（本地有冲突改动）" "cd $APP_DIR && git status && git stash"
else
  run "mkdir -p '$(dirname "$APP_DIR")'" || die "创建目录失败"
  run "git clone --branch '$BRANCH' --depth 1 '$REPO' '$APP_DIR'" \
    || die "克隆失败" "检查安全组出方向与 DNS" "curl -I https://gitee.com"
  ok "代码已克隆"
fi

# ---------------------------------------------------------------- 6 配置
stage 6 "生成配置"
PUBLIC_IP=$(curl -fsS --max-time 5 https://ipinfo.io/ip 2>/dev/null || true)
if [ -z "$PUBLIC_IP" ]; then PUBLIC_IP=$(curl -fsS --max-time 5 https://api.ipify.org 2>/dev/null || true); fi
if [ -z "$PUBLIC_IP" ]; then PUBLIC_IP="<你的公网IP>"; fi

ENV_FILE="$APP_DIR/.env"
if [ -f "$ENV_FILE" ]; then
  ok ".env 已存在，保留不覆盖（如需重置请手动备份后删除）"
  ADMIN_PASS=$(grep -E '^DEFAULT_ADMIN_PASSWORD=' "$ENV_FILE" | cut -d= -f2- || true)
  DB_PASS=$(grep -E '^POSTGRES_PASSWORD=' "$ENV_FILE" | cut -d= -f2- || true)
  if [ -z "$ADMIN_PASS" ]; then ADMIN_PASS="见 $ENV_FILE"; fi
  if [ -z "$DB_PASS" ]; then DB_PASS="见 $ENV_FILE"; fi
else
  if [ -z "$LLM_KEY" ]; then
    if $DRY_RUN; then
      LLM_KEY="(dry-run)"
    else
      printf "  请输入 %s 的 API Key（回车跳过，稍后再填）：" "$LLM_PROVIDER"
      read -r LLM_KEY || true
    fi
  fi
  DB_PASS=$(openssl rand -hex 16)
  SECRET=$(openssl rand -hex 32)
  FIELD_KEY=$(openssl rand -base64 32)
  ADMIN_PASS=$(openssl rand -base64 12 | tr -d '/+=' | cut -c1-14)

  if $DRY_RUN; then
    ok "[dry-run] 将生成 .env：数据库密码/ SECRET_KEY / FIELD_ENCRYPT_KEY / 超管密码"
  else
    umask 077
    cat > "$ENV_FILE" <<EOF
# 由 bootstrap-server.sh 生成于 $(date '+%F %T')
# 该文件含密钥，切勿提交到 Git；请单独备份 FIELD_ENCRYPT_KEY（丢失将无法解密身份证）

POSTGRES_DB=fresh_rag
POSTGRES_USER=fresh
POSTGRES_PASSWORD=$DB_PASS

ENV=prod
DEBUG=false
SECRET_KEY=$SECRET
DOCS_ENABLED=false
SCHEMA_MODE=validate
STUDENT_REQUIRE_ACTIVATION=true
ENFORCE_PASSWORD_CHANGE=true
CORS_ORIGINS=http://$PUBLIC_IP:8080

LLM_PROVIDER=$LLM_PROVIDER
LLM_API_KEY=$LLM_KEY
CHAT_MODEL=$CHAT_MODEL
# DeepSeek 无 embedding 接口：向量走本地哈希；拿到通义/智谱 Key 后把下面两项填上并重建索引
EMBEDDING_PROVIDER=
EMBEDDING_API_KEY=
EMBEDDING_MODEL=
EMBEDDING_DIM=1024
SCORE_THRESHOLD=0.18

VECTOR_BACKEND=pgvector
CHUNK_SIZE=700
CHUNK_OVERLAP=80

AMAP_JS_KEY=
AMAP_SECURITY_CODE=
AMAP_WEB_KEY=

RATE_LIMIT_ENABLED=true
REDIS_REQUIRED=true
METRICS_TOKEN=
PLATFORM_ADMIN_IP_ALLOWLIST=
AUDIT_RETENTION_DAYS=180
RATE_LIMIT_PER_MINUTE=240
CHAT_RATE_LIMIT_PER_MINUTE=20
LOGIN_MAX_ATTEMPTS=10
FIELD_ENCRYPT_KEY=$FIELD_KEY

LOG_LEVEL=INFO
ALERT_WEBHOOK=

SEED_ON_STARTUP=true
DEFAULT_ADMIN_USERNAME=admin
DEFAULT_ADMIN_PASSWORD=$ADMIN_PASS
EOF
    chmod 600 "$ENV_FILE"
    ok ".env 已生成（权限 600）"
  fi
fi

# 凭据单独存一份，方便事后查看（同样 600）
if ! $DRY_RUN; then
  cat > "$APP_DIR/.deploy-credentials.txt" <<EOF
部署时间：$(date '+%F %T')
管理端：  http://$PUBLIC_IP:8080/
学生端：  http://$PUBLIC_IP:8080/m/
平台超管：admin
超管密码：$ADMIN_PASS
数据库密码：$DB_PASS
.env 路径：$ENV_FILE
EOF
  chmod 600 "$APP_DIR/.deploy-credentials.txt"
  ok "凭据已写入 $APP_DIR/.deploy-credentials.txt（600）"
fi

if [ -d "$APP_DIR" ]; then
  cd "$APP_DIR"
else
  # dry-run 且尚未克隆时目录不存在，后续命令都不会真正执行
  $DRY_RUN || die "目录不存在：$APP_DIR" "git clone $REPO $APP_DIR"
  ok "[dry-run] $APP_DIR 尚不存在，跳过目录切换"
fi

# ---------------------------------------------------------------- 7 建库
stage 7 "初始化数据库"
run "docker compose up -d postgres redis" || die "数据库启动失败" "cd $APP_DIR && docker compose logs --tail=50 postgres"

if ! $DRY_RUN; then
  printf "  等待 postgres 健康"
  for i in $(seq 1 60); do
    HEALTH=$(docker compose ps --format '{{.Service}} {{.Health}}' 2>/dev/null | awk '$1=="postgres"{print $2}' || true)
    [ "$HEALTH" = "healthy" ] && { printf " ${GREEN}ok${NC}\n"; break; }
    printf "."; sleep 2
    if [ "$i" -eq 60 ]; then die "postgres 60 次轮询仍未 healthy" "docker compose logs --tail=100 postgres"; fi
  done
fi

# 生产 SCHEMA_MODE=validate，必须走 Alembic；init-db 只用于开发库
run "docker compose run --rm -T api python -m app.cli db-upgrade" \
  || die "迁移失败" "docker compose logs --tail=80 api" "docker compose run --rm api python -m app.cli db-upgrade"

# ---------------------------------------------------------------- 8 启动
stage 8 "构建并启动服务"
# 2C4G 这类低配机器上，api 与 web 两个镜像会并行构建，
# 两个 node/python 构建进程同时抢内存必然 OOM。限制为串行构建。
if [ "$MEM_MB" -lt 6000 ]; then
  export COMPOSE_PARALLEL_LIMIT=1
  warn "内存 ${MEM_MB}MB，已限制为串行构建（会更慢，但不会 OOM）"
fi
run "docker compose -f docker-compose.yml -f deploy/compose.http.yml up -d --build" \
  || die "构建/启动失败" "docker compose logs --tail=100 api" "docker compose logs --tail=100 web"

if ! $DRY_RUN; then
  printf "  等待服务就绪"
  for i in $(seq 1 90); do
    if curl -fsS --max-time 2 "http://127.0.0.1:8080/healthz" >/dev/null 2>&1; then
      printf " ${GREEN}ok${NC}\n"; break
    fi
    printf "."; sleep 2
    if [ "$i" -eq 90 ]; then die "8080 健康检查超时" "docker compose ps" "docker compose logs --tail=100 web"; fi
  done
fi

# ---------------------------------------------------------------- 9 数据
stage 9 "导入学校数据与索引"

# 命名卷默认属主是 root，而容器内以 app(uid 10001) 运行；
# 容器已 cap_drop ALL，容器内 root 也没有 CAP_CHOWN，必须在宿主机修正。
COMPOSE_D="docker compose -f docker-compose.yml -f deploy/compose.http.yml"
for vol in $(docker volume ls -q | grep -E '^fresh-rag_(logs|uploads)$' || true); do
  mountpoint=$(docker volume inspect -f '{{.Mountpoint}}' "$vol")
  run "chown -R 10001:10001 '$mountpoint'" \
    || warn "数据卷 $vol 权限修正失败，报告与上传可能写入失败（可手动 chown）"
done
if $SKIP_DATA; then
  warn "已跳过数据导入（--skip-data）"
elif $DRY_RUN; then
  ok "[dry-run] 将执行 import-schools 与 index all"
else
  COMPOSE="docker compose -f docker-compose.yml -f deploy/compose.http.yml"
  if [ -d "$APP_DIR/datasets/schools" ]; then
    $COMPOSE exec -T api python -m app.cli import-schools \
      --dir /app/datasets/schools --report /data/logs/import.csv >>"$LOG_FILE" 2>&1 \
      || warn "学校导入有失败项，详见 import.csv"
    ok "学校数据导入完成（报告：$APP_DIR 内 /data/logs/import.csv，即卷 logs）"
    $COMPOSE exec -T api python -m app.cli index all >>"$LOG_FILE" 2>&1 || warn "索引建立有失败项"
    ok "知识库索引已建立"
  else
    warn "未找到 datasets/schools，跳过导入"
  fi
fi

if ! $DRY_RUN && [ -x "$APP_DIR/deploy/post-deploy-check.sh" ]; then
  printf "\n  部署后自检（FAIL 应为 0）：\n"
  bash "$APP_DIR/deploy/post-deploy-check.sh" "http://127.0.0.1:8080" || warn "自检存在 FAIL 项，请对照上文逐条排查"
fi

# ---------------------------------------------------------------- 汇总
printf "\n${GREEN}${BOLD}================ 部署完成 ================${NC}\n"
printf "  管理端      http://%s:8080/\n" "$PUBLIC_IP"
printf "  学生端      http://%s:8080/m/\n" "$PUBLIC_IP"
printf "  接口文档    已关闭（DOCS_ENABLED=false）\n"
printf "\n  平台超管    admin\n"
printf "  超管密码    %s\n" "${ADMIN_PASS:-见 .env}"
printf "  凭据文件    %s/.deploy-credentials.txt\n" "$APP_DIR"
printf "\n  ${YELLOW}必做三件事${NC}\n"
printf "  1. 安全组只放行你自己的 IP 访问 8080（别对 0.0.0.0/0 开放）\n"
printf "  2. 登录后立即修改超管密码\n"
printf "  3. 备份 FIELD_ENCRYPT_KEY（丢失将无法解密身份证）\n"
printf "\n  备案完成后切 HTTPS：\n"
printf "  DOMAIN=yx.xxx.edu.cn EMAIL=admin@xxx.edu.cn bash %s/deploy/enable-https.sh\n" "$APP_DIR"
printf "${GREEN}=========================================${NC}\n"
