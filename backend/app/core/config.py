"""全局配置：所有可变项通过环境变量注入，仓库内不保留任何密钥。"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BASE_DIR / ".env", BASE_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---------- 应用 ----------
    APP_NAME: str = "高校迎新智能服务系统"
    APP_VERSION: str = "1.0.0"
    ENV: str = "dev"  # dev | prod
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"
    DOCS_ENABLED: bool = True
    # dev-auto：开发库启动自动建表/补列；validate：生产只校验 Alembic 版本
    SCHEMA_MODE: str = ""

    # ---------- 安全 ----------
    SECRET_KEY: str = "dev-only-secret-key-please-replace-with-64-random-chars-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_MIN_LENGTH: int = 8
    LOGIN_MAX_ATTEMPTS: int = 10
    LOGIN_LOCK_SECONDS: int = 300
    # 同一账号 + IP 每分钟登录尝试上限（独立于全局限流）
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 10
    # 学生是否必须先自助激活（学号 + 姓名 + 身份证后 6 位）才能登录。
    # 默认 False 以兼容演示环境；正式上线建议开启，避免「学号后 6 位 + Qm」被人猜到。
    STUDENT_REQUIRE_ACTIVATION: bool = False
    # 首次登录/被重置密码后，后端是否强制先改密（前端另有路由守卫）。
    # 生产必须保持 True；自动化测试可用环境变量关闭，避免每个用例都先改密。
    ENFORCE_PASSWORD_CHANGE: bool = True
    # 激活接口限流：同一 IP + 学号每分钟可尝试次数
    ACTIVATE_RATE_LIMIT_PER_MINUTE: int = 5
    # 身份证等敏感字段加密密钥（32 字节 base64），留空则使用 SECRET_KEY 派生
    FIELD_ENCRYPT_KEY: str = ""
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:5174,http://127.0.0.1:5173,http://127.0.0.1:5174"
    TRUSTED_HOSTS: str = "*"
    # 平台超管来源白名单（IP/CIDR，逗号分隔）；留空表示不限制
    PLATFORM_ADMIN_IP_ALLOWLIST: str = ""
    # 受信反向代理：只有来自这些地址（IP 或 CIDR，逗号分隔）的 X-Forwarded-For 才被采信。
    # 留空表示不信任任何代理，客户端 IP 一律取 socket peer，防止伪造 XFF 绕过限流。
    TRUSTED_PROXIES: str = ""
    # bearer：仅 Authorization 头；cookie：额外下发 HttpOnly refresh Cookie（保留 bearer 兼容）
    AUTH_COOKIE_MODE: str = "bearer"

    # ---------- 存储 ----------
    DATABASE_URL: str = ""
    DB_ECHO: bool = False
    DB_POOL_SIZE: int = 10
    REDIS_URL: str = ""
    # 生产建议 true：Redis 不可用时不再静默退化为进程内限流/吊销
    REDIS_REQUIRED: bool = False
    UPLOAD_DIR: str = str(BASE_DIR / "uploads")
    MAX_UPLOAD_MB: int = 30
    ALLOWED_DOC_EXT: str = ".pdf,.docx,.doc,.xlsx,.xls,.csv,.txt,.md,.html,.htm"
    ALLOWED_IMAGE_EXT: str = ".jpg,.jpeg,.png,.webp,.heic"
    # 校验文件头与扩展名是否自洽（挡「改名的可执行文件」这类投毒）；出问题可一键关闭
    UPLOAD_MAGIC_ENFORCE: bool = True
    # 慢 SQL 日志阈值（毫秒），0 表示关闭。定位 N+1 与缺失索引的第一手证据
    SLOW_SQL_MS: int = 500

    # ---------- 缴费 ----------
    # mock：本地模拟网关（HMAC 验签），毕设/演示用；接真实渠道前不要改成别的值
    PAYMENT_PROVIDER: str = "mock"
    PAYMENT_MOCK_SECRET: str = "dev-mock-secret-change-me"
    # 支付单超时关单（分钟）：超时后置 closed，避免脏单一直挂在「待支付」
    PAYMENT_TIMEOUT_MIN: int = 30

    # ---------- 大模型 ----------
    # mock: 无需密钥，使用确定性哈希向量 + 抽取式回答，保证离线可跑通全链路
    LLM_PROVIDER: str = "mock"  # mock | dashscope | deepseek | zhipu | openai
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = ""
    CHAT_MODEL: str = "qwen-plus"
    EMBEDDING_MODEL: str = "text-embedding-v3"
    EMBEDDING_DIM: int = 1024
    # 向量服务可与对话模型分离：DeepSeek 只提供 chat，没有 embedding 接口，
    # 若要真实语义检索，把 EMBEDDING_PROVIDER 指向 dashscope/zhipu 并单独配 Key。
    EMBEDDING_PROVIDER: str = ""
    EMBEDDING_API_KEY: str = ""
    EMBEDDING_BASE_URL: str = ""
    RERANK_ENABLED: bool = True
    LLM_TIMEOUT: int = 60
    LLM_MAX_RETRIES: int = 2
    # SSE 心跳间隔：nginx proxy_read_timeout 默认 60s，超过就会断流。
    # 生成首 token 慢或回答很长时靠注释帧保活，线上可按网关配置调小。
    SSE_HEARTBEAT_SEC: int = 15

    # ---------- 检索 ----------
    VECTOR_BACKEND: str = "auto"  # auto | pgvector | python
    RETRIEVE_VECTOR_TOP_K: int = 30
    RETRIEVE_KEYWORD_TOP_K: int = 30
    # 关键词召回的候选池。原先固定 300 且「先 limit 再打分」，语料超过 300 条后
    # 取到的是物理顺序的前 300 条，与查询相关性无关。
    RETRIEVE_KEYWORD_CANDIDATES: int = 1000
    # pgvector HNSW 的 ef_search 下限；0 表示按 top_k*2 自动推导（不低于 40）
    RAG_HNSW_EF_SEARCH: int = 0
    # python 向量后端的进程内缓存条数（school:campus 维度），默认覆盖 2-3 校 × 2 校区
    RAG_VECTOR_CACHE_ENTRIES: int = 16
    RERANK_TOP_N: int = 8
    SCORE_THRESHOLD: float = 0.18
    # 可回答性判定：检索到「相关但没有答案」的片段时拒答，而不是硬拼一段回答
    RAG_ABSTAIN_ENABLED: bool = True
    # FAQ 增删改后是否自动重建问答索引。测试与批量导入时关掉，改由显式同步触发，
    # 避免后台任务跨请求生命周期运行（测试里会撞到事件循环已关闭）。
    FAQ_AUTO_INDEX: bool = True
    # 查询实词在片段中的覆盖率下限（低于则判定为答非所问）。
    # 0.12 是 60 条五层样本上的平衡点：完全无关的问题覆盖率为 0，同义改写通常 ≥ 0.2
    RAG_ABSTAIN_COVERAGE: float = 0.12
    # 高于该分数视为强相关，直接作答，避免同义改写被误拒
    RAG_HIGH_CONFIDENCE: float = 0.55
    CHUNK_SIZE: int = 700
    CHUNK_OVERLAP: int = 80
    # DashScope text-embedding-v3 单次最多 10 条，默认取 10 避免 400
    EMBED_BATCH_SIZE: int = 10

    # ---------- 地图 ----------
    AMAP_WEB_KEY: str = ""
    AMAP_JS_KEY: str = ""
    AMAP_SECURITY_CODE: str = ""

    # ---------- 限流 ----------
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_PER_MINUTE: int = 240
    CHAT_RATE_LIMIT_PER_MINUTE: int = 20

    # ---------- 观测 ----------
    LOG_LEVEL: str = "INFO"
    LOG_DIR: str = str(BASE_DIR / "logs")
    # 业务日界与展示时区；数据库仍统一存 UTC
    LOCAL_TIMEZONE: str = "Asia/Shanghai"
    ALERT_WEBHOOK: str = ""
    METRICS_TOKEN: str = ""
    AUDIT_RETENTION_DAYS: int = 180
    # 上传病毒扫描：默认关闭；生产可接 ClamAV，扫描失败时保守拒绝
    FILE_SCAN_ENABLED: bool = False
    CLAMAV_HOST: str = "127.0.0.1"
    CLAMAV_PORT: int = 3310
    FILE_SCAN_TIMEOUT: int = 10
    FILE_SCAN_FAIL_CLOSED: bool = True

    # ---------- 初始化 ----------
    SEED_ON_STARTUP: bool = True
    DEFAULT_ADMIN_USERNAME: str = "admin"
    DEFAULT_ADMIN_PASSWORD: str = "Admin@12345"

    # ----------------- 派生属性 -----------------
    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def trusted_host_list(self) -> list[str]:
        return [h.strip() for h in self.TRUSTED_HOSTS.split(",") if h.strip()]

    @property
    def trusted_proxy_list(self) -> list[str]:
        return [p.strip() for p in self.TRUSTED_PROXIES.split(",") if p.strip()]

    @property
    def platform_admin_ip_list(self) -> list[str]:
        return [p.strip() for p in self.PLATFORM_ADMIN_IP_ALLOWLIST.split(",") if p.strip()]

    @property
    def allowed_doc_ext(self) -> set[str]:
        return {e.strip().lower() for e in self.ALLOWED_DOC_EXT.split(",") if e.strip()}

    @property
    def allowed_image_ext(self) -> set[str]:
        return {e.strip().lower() for e in self.ALLOWED_IMAGE_EXT.split(",") if e.strip()}

    @property
    def resolved_database_url(self) -> str:
        """未显式配置时回退到 SQLite，保证零依赖即可启动。"""
        if self.DATABASE_URL:
            return self.DATABASE_URL
        data_dir = BASE_DIR / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite+aiosqlite:///{(data_dir / 'fresh_rag.db').as_posix()}"

    @property
    def schema_mode(self) -> str:
        mode = self.SCHEMA_MODE.strip().lower()
        if mode:
            return mode
        return "validate" if self.ENV == "prod" else "dev-auto"

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_database_url.startswith("sqlite")

    @property
    def vector_backend(self) -> str:
        if self.VECTOR_BACKEND != "auto":
            return self.VECTOR_BACKEND
        return "python" if self.is_sqlite else "pgvector"

    @property
    def upload_path(self) -> Path:
        p = Path(self.UPLOAD_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p

    def ensure_dirs(self) -> None:
        # 访问属性即触发上传目录创建
        _ = self.upload_path
        Path(self.LOG_DIR).mkdir(parents=True, exist_ok=True)
        if self.is_sqlite:
            db_file = self.resolved_database_url.split("///")[-1]
            Path(db_file).parent.mkdir(parents=True, exist_ok=True)


_PLACEHOLDER_MARKERS = (
    "请替换",
    "change-me",
    "changeme",
    "dev-only",
    "please-replace",
    "xxxxxxxx",
    "example",
)


def _has_placeholder(value: str) -> bool:
    text = (value or "").strip().lower()
    if not text:
        return True
    if any("\u4e00" <= ch <= "\u9fff" for ch in text):
        return True
    return any(marker in text for marker in _PLACEHOLDER_MARKERS)


def validate_production_settings(cfg: Settings) -> tuple[list[str], list[str]]:
    """生产配置自检：返回 (阻断项, 告警项)。

    单独成纯函数，便于单测直接构造 Settings 验证，不触发启动副作用。
    """
    errors: list[str] = []
    warnings: list[str] = []
    if cfg.ENV != "prod":
        return errors, warnings

    if cfg.schema_mode not in ("validate", "migrate"):
        errors.append("生产环境 SCHEMA_MODE 必须是 validate 或 migrate，不能使用 dev-auto")
    if cfg.DEBUG:
        errors.append("生产环境必须关闭 DEBUG")
    if cfg.DOCS_ENABLED:
        errors.append("生产环境必须关闭 DOCS_ENABLED，避免 Swagger/OpenAPI 暴露")
    if not cfg.DATABASE_URL.strip() or cfg.DATABASE_URL.strip().lower().startswith("sqlite"):
        errors.append("生产环境必须显式配置 PostgreSQL 的 DATABASE_URL，不能使用 SQLite")
    if not cfg.RATE_LIMIT_ENABLED:
        errors.append(
            "生产环境必须开启 RATE_LIMIT_ENABLED（Nginx 未配置 limit_req，应用层是唯一限流）"
        )
    provider = (cfg.LLM_PROVIDER or "mock").strip().lower()
    if provider == "mock":
        warnings.append("LLM_PROVIDER=mock：生产回答质量不可用于真实新生，请接入真实模型")
    elif not cfg.LLM_API_KEY.strip():
        errors.append(f"LLM_PROVIDER={provider} 但 LLM_API_KEY 为空")
    embedding_provider = (cfg.EMBEDDING_PROVIDER or "").strip().lower()
    if embedding_provider and embedding_provider != "mock" and not cfg.EMBEDDING_API_KEY.strip():
        errors.append(f"EMBEDDING_PROVIDER={embedding_provider} 但 EMBEDDING_API_KEY 为空")
    if not cfg.STUDENT_REQUIRE_ACTIVATION:
        errors.append("生产环境必须开启 STUDENT_REQUIRE_ACTIVATION")
    if not cfg.ENFORCE_PASSWORD_CHANGE:
        errors.append("生产环境必须开启 ENFORCE_PASSWORD_CHANGE")
    if cfg.ENV == "prod" and any(
        origin.startswith(("http://localhost", "http://127.0.0.1"))
        for origin in cfg.cors_origin_list
    ):
        errors.append("生产环境 CORS_ORIGINS 不能包含 localhost/127.0.0.1")
    if cfg.trusted_host_list == ["*"]:
        warnings.append("TRUSTED_HOSTS=*：建议配置正式域名白名单")
    if len(cfg.SECRET_KEY.strip()) < 32 or _has_placeholder(cfg.SECRET_KEY):
        errors.append("SECRET_KEY 必须是至少 32 位、非占位符的随机字符串")
    if len(cfg.DEFAULT_ADMIN_PASSWORD.strip()) < 12 or _has_placeholder(
        cfg.DEFAULT_ADMIN_PASSWORD
    ):
        errors.append("DEFAULT_ADMIN_PASSWORD 必须是至少 12 位、非占位符的强密码")

    if not cfg.FIELD_ENCRYPT_KEY:
        warnings.append(
            "FIELD_ENCRYPT_KEY 为空：身份证密文将随 SECRET_KEY 派生，轮换 SECRET_KEY 会导致旧数据无法解密"
        )
    if cfg.REDIS_REQUIRED and not cfg.REDIS_URL:
        errors.append("REDIS_REQUIRED=true 时必须配置 REDIS_URL")
    if not cfg.REDIS_REQUIRED:
        warnings.append("REDIS_REQUIRED=false：多 worker 下限流与令牌吊销退化为进程内状态")
    if not cfg.FILE_SCAN_ENABLED:
        warnings.append("FILE_SCAN_ENABLED=false：上传材料未做病毒扫描")
    if not cfg.METRICS_TOKEN:
        warnings.append("METRICS_TOKEN 为空：/metrics 未鉴权，建议设置令牌或仅内网暴露")
    if not cfg.TRUSTED_PROXIES:
        warnings.append("TRUSTED_PROXIES 为空：反向代理后的客户端 IP 将全部记为同一地址")
    return errors, warnings


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    errors, warnings = validate_production_settings(settings)
    for message in warnings:
        logging.getLogger(__name__).warning("生产配置告警：%s", message)
    if errors:
        raise RuntimeError("生产配置不安全：" + "；".join(errors))
    if os.name == "nt":
        os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    return settings


settings = get_settings()
