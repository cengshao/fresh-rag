# 变更日志

## 2026-10-29

### 安全
- 修复管理员登录失败计数随请求事务回滚、账号锁定失效的问题；新增账号+IP 登录限流。
- 文件网关补齐 JWT 吊销与强制改密校验，登出后旧令牌不能再下载材料。
- 生产配置新增阻断项：关闭 Swagger、开启学生激活/强制改密、禁止 localhost CORS、禁止 dev-auto schema。
- Nginx 增加 HSTS 与 CSP Report-Only；平台超管支持 IP/CIDR 白名单。
- 支持 HttpOnly refresh Cookie 模式（`AUTH_COOKIE_MODE=cookie`，默认 bearer 兼容）。

### 数据库与迁移
- 新增 `SCHEMA_MODE`：生产只校验 Alembic 版本，不再隐式 `create_all`/补列。
- 新增 `python -m app.cli db-upgrade` / `db-stamp-existing`，兼容已有库首次接入 Alembic。
- 新增审计组合索引、学生组合索引、学生/账号 `deleted_at` 软删除字段。

### 可观测性
- 日志自动注入 request_id/user_id/school_id；5xx 记录请求上下文。
- 新增 webhook 告警与去重；审计写入失败落盘 `audit-failed.jsonl` 并告警。
- `/metrics` 改为 Prometheus 文本格式，支持 `METRICS_TOKEN`。

### 性能与稳定性
- 仪表盘改为 SQL 聚合，修正知识库 chunks 指标。
- `Student.progresses` 改为按需加载；新增组合索引。
- 上传改分块落盘 + 并发限制；文档切块移入线程池；SSE 不再持有请求级数据库连接。
- Redis 不可用时可配置为拒绝请求（`REDIS_REQUIRED=true`），避免多 worker 状态不一致。

### 数据与运维
- 学生/管理员删除改为软删除；名单/报表导出写审计；审计保留 180 天自动清理。
- 新增 `deploy/backup.sh`、`deploy/restore-drill.sh`。
- Compose 增加内存/CPU 限制、只读根文件系统、cap_drop、固定 certbot 版本。

### 工程
- CI 增加前端生产构建、依赖漏洞扫描；Node 升级到 22；Playwright 改为跨平台 Chromium。
- 新增 `packages/shared`（错误解析/地图投影/格式化）与全局前端错误兜底。
- 新增错误码、可观测性、安全加固、贡献与安全文档。
