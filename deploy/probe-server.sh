#!/usr/bin/env bash
# 服务器环境探测（只读，不修改任何系统状态）
#
#   curl -fsSL https://gitee.com/zzzz44444/fresh-rag/raw/main/deploy/probe-server.sh | bash
#
# 输出六类信息，用于判断能否直接跑 bootstrap-server.sh：
#   1. 发行版与内核    2. CPU/内存/磁盘    3. Docker 与 Compose
#   4. 端口占用        5. 公网 IP          6. 既有部署

set -uo pipefail

BOLD='\033[1m'
CYAN='\033[36m'
GREEN='\033[32m'
YELLOW='\033[33m'
RED='\033[31m'
NC='\033[0m'

section() { printf "\n${CYAN}${BOLD}== %s ==${NC}\n" "$1"; }
ok() { printf "  ${GREEN}[OK]${NC}   %s\n" "$1"; }
warn() { printf "  ${YELLOW}[WARN]${NC} %s\n" "$1"; }
bad() { printf "  ${RED}[BAD]${NC}  %s\n" "$1"; }

printf "${BOLD}迎新平台 · 服务器环境探测${NC}\n"
printf "时间：%s\n" "$(date '+%F %T %Z')"

# ---------------------------------------------------------------- 1 系统
section "1. 操作系统"
if [ -f /etc/os-release ]; then
  . /etc/os-release
  ok "发行版：${PRETTY_NAME:-$NAME $VERSION}"

  ID_VAL="${ID:-unknown}"
  LIKE_VAL="${ID_LIKE:-unknown}"
  FAMILY="$ID_VAL $LIKE_VAL"
  if echo "$FAMILY" | grep -qiE 'debian|ubuntu'; then
    ok "包管理器：apt"
  elif echo "$FAMILY" | grep -qiE 'rhel|centos|fedora|alinux'; then
    ok "包管理器：dnf/yum"
  else
    warn "未识别的包管理器，bootstrap 会按 apt 尝试（ID=$ID）"
  fi
else
  bad "缺少 /etc/os-release，可能不是主流 Linux 发行版"
fi

ok "内核：$(uname -r)"
ok "架构：$(uname -m)"

if [ "$(id -u)" -eq 0 ]; then
  ok "当前用户：root"
else
  warn "当前用户非 root，部署时需加 sudo"
fi

# ---------------------------------------------------------------- 2 资源
section "2. 资源"
CPU=$(nproc 2>/dev/null || echo 0)
ok "CPU：${CPU} 核"

MEM_MB=$(awk '/MemTotal/ {printf "%d", $2/1024}' /proc/meminfo 2>/dev/null || echo 0)
MEM_G=$((MEM_MB / 1024))
if [ "$MEM_MB" -ge 7000 ]; then
  ok "内存：${MEM_G} G（满足 8G 建议）"
elif [ "$MEM_MB" -ge 3500 ]; then
  warn "内存：${MEM_G} G，可用但构建吃紧，bootstrap 会自动加 2G swap"
else
  bad "内存：${MEM_MB} MB，低于 4G，前端构建很可能 OOM"
fi

SWAP_MB=$(awk '/SwapTotal/ {printf "%d", $2/1024}' /proc/meminfo 2>/dev/null || echo 0)
if [ "$SWAP_MB" -gt 0 ]; then
  ok "Swap：${SWAP_MB} MB"
else
  warn "Swap：未启用（bootstrap 会在内存不足时创建 2G）"
fi

DISK_AVAIL=$(df -Pm / 2>/dev/null | awk 'NR==2 {print $4}')
DISK_G=$(awk -v m="${DISK_AVAIL:-0}" 'BEGIN {printf "%d", m/1024}')
if [ "${DISK_AVAIL:-0}" -ge 30000 ]; then
  ok "根分区可用：${DISK_G} G（镜像与构建缓存约占 8-12G）"
elif [ "${DISK_AVAIL:-0}" -ge 15000 ]; then
  warn "根分区可用：${DISK_G} G，偏紧，构建后建议 docker system prune"
else
  bad "根分区可用：${DISK_G} G，不足，构建大概率失败"
fi

# ---------------------------------------------------------------- 3 Docker
section "3. Docker"
if command -v docker >/dev/null 2>&1; then
  ok "Docker：$(docker --version)"

  if docker compose version >/dev/null 2>&1; then
    CV=$(docker compose version --short 2>/dev/null || echo "0.0.0")
    MAJOR=${CV%%.*}
    REST=${CV#*.}
    MINOR=${REST%%.*}
    if [ "${MAJOR:-0}" -gt 2 ]; then
      ok "Compose：${CV}（>=2.24，支持 ports override）"
    elif [ "${MAJOR:-0}" -eq 2 ] && [ "${MINOR:-0}" -ge 24 ]; then
      ok "Compose：${CV}（>=2.24，支持 ports override）"
    else
      bad "Compose：${CV}，低于 2.24，无法覆盖 80/443 端口，需升级"
    fi
  else
    bad "未安装 docker compose 插件"
  fi

  if docker info >/dev/null 2>&1; then
    ok "Docker 守护进程运行中"
  else
    warn "Docker 已安装但守护进程未运行（systemctl start docker）"
  fi
else
  warn "未安装 Docker，bootstrap 会用官方脚本安装"
fi

# ---------------------------------------------------------------- 4 端口
section "4. 端口占用（8080 必须空闲）"
if command -v ss >/dev/null 2>&1; then
  for p in 80 443 8080; do
    LINE=$(ss -lntp 2>/dev/null | awk -v port=":${p}" '$4 ~ port"$" {print $4; exit}')
    if [ -n "$LINE" ]; then
      warn "${p} 已被占用：${LINE}"
    else
      ok "${p} 空闲"
    fi
  done
else
  warn "缺少 ss 命令，跳过端口检查"
fi

# ---------------------------------------------------------------- 5 网络
section "5. 网络"
PUBLIC_IP=$(curl -fsS --max-time 4 https://ipinfo.io/ip 2>/dev/null || true)
if [ -z "$PUBLIC_IP" ]; then
  PUBLIC_IP=$(curl -fsS --max-time 4 https://api.ipify.org 2>/dev/null || true)
fi

if [ -n "$PUBLIC_IP" ]; then
  ok "公网 IP：${PUBLIC_IP}"
  printf "       验收地址将是：http://%s:8080/\n" "$PUBLIC_IP"
else
  warn "取不到公网 IP（可能无外网出口，或 curl 被限制）"
fi

if curl -fsS --max-time 4 https://gitee.com >/dev/null 2>&1; then
  ok "可访问 gitee.com（能拉代码）"
else
  bad "无法访问 gitee.com，克隆会失败，请检查安全组出方向与 DNS"
fi

if curl -fsS --max-time 4 https://api.deepseek.com >/dev/null 2>&1; then
  ok "可访问 api.deepseek.com（模型调用可用）"
else
  warn "无法访问 api.deepseek.com，AI 问答会降级为离线回答"
fi

# ---------------------------------------------------------------- 6 既有
section "6. 既有部署"
if [ -d /opt/fresh-rag ]; then
  warn "/opt/fresh-rag 已存在（bootstrap 会 git pull 而不是覆盖）"
  if [ -f /opt/fresh-rag/.env ]; then
    warn "已存在 .env，将被保留不覆盖"
  else
    ok "尚无 .env"
  fi
  if command -v docker >/dev/null 2>&1; then
    docker ps --format '  {{.Names}}  {{.Status}}' 2>/dev/null | head -10
  fi
else
  ok "/opt/fresh-rag 不存在（全新部署）"
fi

# ---------------------------------------------------------------- 结论
section "结论"
if [ "${MEM_MB:-0}" -lt 3500 ] || [ "${DISK_AVAIL:-0}" -lt 15000 ]; then
  printf "  ${YELLOW}可以部署，但资源偏紧，建议先升配到 4C8G / 40G 磁盘${NC}\n"
else
  printf "  ${GREEN}满足部署条件${NC}\n"
fi

printf "\n  下一步执行：\n\n"
printf "  curl -fsSL https://gitee.com/zzzz44444/fresh-rag/raw/main/deploy/bootstrap-server.sh -o /tmp/bootstrap.sh\n"
printf "  sudo bash /tmp/bootstrap.sh --llm-key 'sk-你的Key'\n\n"
printf "  想先看流程不执行：在最后追加 --dry-run\n\n"
