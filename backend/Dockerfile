# ---------- 构建阶段 ----------
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
COPY requirements.txt .

# 默认走阿里云 PyPI 镜像：国内服务器直连 pypi.org 经常卡到超时。
# 想用官方源，改这两个 ARG 即可（或在 compose 的 build.args 里覆盖）。
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ARG PIP_TRUSTED_HOST=mirrors.aliyun.com

RUN python -m venv /opt/venv && \
    /opt/venv/bin/pip install --upgrade pip \
        -i "$PIP_INDEX_URL" --trusted-host "$PIP_TRUSTED_HOST" && \
    /opt/venv/bin/pip install -r requirements.txt \
        -i "$PIP_INDEX_URL" --trusted-host "$PIP_TRUSTED_HOST"

# ---------- 运行阶段 ----------
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai \
    PATH="/opt/venv/bin:$PATH"

# 国内构建节点直连 deb.debian.org 可能长时间卡住：切阿里云镜像并强制 IPv4
RUN sed -i 's|deb.debian.org|mirrors.aliyun.com|g; s|security.debian.org|mirrors.aliyun.com|g' \
        /etc/apt/sources.list /etc/apt/sources.list.d/*.sources 2>/dev/null || true; \
    DEBIAN_FRONTEND=noninteractive apt-get \
        -o Acquire::ForceIPv4=true -o Acquire::Retries=3 update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends curl tzdata && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd -g 10001 app && useradd -u 10001 -g app -m -s /bin/bash app

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=app:app . /app

RUN mkdir -p /app/uploads /app/logs /app/data && chown -R app:app /app

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1

# 不启用 --proxy-headers：由 TRUSTED_PROXIES + X-Forwarded-For 在应用层解析客户端 IP。
# 若在此信任任意代理（--forwarded-allow-ips "*"），uvicorn 会把 scope["client"]
# 直接改写成客户端可伪造的 XFF，限流与审计的来源判定全部失效。
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
