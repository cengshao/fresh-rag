# 变更日志

## 2026-11-16（第六轮：全站功能测试与 30 项缺陷整改）

对 36 个页面做逐页功能审查（导航、表单、按钮、权限、异常、边界、空态、响应式），
共记录 30 条缺陷并全部整改；新增两套可复现审查脚本。

### 修复（P0/P1）
- **流程编排页整页不可用**：`FeeItemsEditor.vue` 误引学生端的 `@/lib/store`，
  Vite 动态导入 500。改引 `@/lib/toast`，页面恢复；同时把两端的 `typecheck`
  从空转的 `vue-tsc --noEmit` 改为 `vue-tsc -b`，让质量门禁真正生效。
- **缴费节点收费项编辑器必然 422**：请求 `size=200` 超过后端上限 100。
  改为 100，并在加载失败时禁用保存，避免「空列表覆盖删除既有规则」。
- **环节表单死锁**：报错字段的输入框会消失、同一条错误渲染两次（`v-else` 绑定错位）。
  恢复正确的 if/else 链。
- **删除/停用学校无二次确认**：新增 `UiConfirm` 组件，删除与停用均需确认。
- **校区权限耦合**：内置 `dept_admin`/`counselor` 补 `campus:read`，
  组织架构、迎新流程、校园地图、数据概览不再误报「没有校区」。
- **已发布流程仍可编辑**：进入即只读并提示复制新版本，避免保存 409 后修改全部丢失。
- **释放床位单击即执行**：改为二次确认。

### 修复（P2/P3）
- 写操作统一按 `xxx:write` 收口（学生、公告、组织、宿舍、消息、申请、系统、流程、地图、知识库）。
- 失败态与空态分离，管理端 8 处、学生端 5 页提供「重新加载」。
- 分页越界自动回退；筛选切换重置页码；消息、申请支持「加载更多」。
- 手机号输入放宽到 20 位，`+86` 与带空格号码可正确清洗为 11 位。
- 学生登录同意框默认不勾选；激活页支持粘贴完整身份证并取后 6 位。
- 报到码倒计时归零自动换码；流式问答断流后不再卡死输入框。
- 流程字段/材料 key 唯一化、缴费金额限 0–1,000,000、日期/金额校验补齐。
- 初始密码与重置密码框改为 `type=password`；危险操作按钮加 loading 防重。
- 学校信息页增加离开守卫；大屏轮询加并发锁；行程回填失败时禁止覆盖保存。

### 新增
- `scripts/review/page-sweep.mjs`：36 页逐页走查，采集 URL/控制台/4xx/横向溢出/截图。
- `scripts/review/interaction-tests.mjs`：21 条交互与边界用例（含 RBAC 临时账号）。
- `docs/47-全页面功能测试报告.md`：逐页覆盖、用例、缺陷与整改证据。

### 验证
- 两端 `vue-tsc -b`、`eslint` 全绿；单测 95 项通过（管理端 55／学生端 40）。
- 逐页走查：0 个 4xx、0 个控制台错误、0 横向溢出。
- 交互用例 21/21 通过，含 500 故障注入与 320px 窄屏。


## 2026-11-06（第五轮：工程补强）

针对「测试全绿但规模未知、钱和进度算两遍、文档数字打架」这一批问题。

### 修复
- **提交环节进度算两遍**：`submit_node` 先调 `refresh_student_percent`（内部跑
  `build_progress`），再调一次 `build_progress`，每次提交 8 个查询。新增
  `refresh_progress()` 一次返回 overview，提交路径降为 4 个查询。
- **文档指标漂移**：`docs/46` 还写着 Recall 78.33%，而 README 已更新为实测 100%。
  已同步，并注明「指标以 README 为唯一权威来源」。

### 新增
- **慢 SQL 日志**（`SLOW_SQL_MS`，默认 500ms）：SQLAlchemy 事件钩子，超阈值才输出，
  平时零成本。定位 N+1 与缺索引不再靠猜。
- **worker 任务级互斥**：7 个轮询任务各自持 advisory lock，多开 worker 不再重复执行；
  `main()` 支持 SIGTERM/SIGINT 优雅停机（取消任务 → 回收 → 记录退出）。
- **性能基线脚本** `scripts/bench_progress.py`：批量造学生 + 并发跑 `build_progress`，
  输出 P50/P95/P99 与 QPS。默认跑 SQLite（仅供本机前后对比），可在 PG 上跑容量。
- **管理端收费项目编辑**（`FeeItemsEditor.vue`）：在流程编辑器的缴费区增删收费项，
  支持专业下拉、宿舍类型、减免勾选。
- **缴费 E2E**（`e2e/h5-payment.spec.ts`）：进环节 → 看明细 → 确认 → 支付成功，
  已加入 CI。

### 实测基线（SQLite，本机）
| 场景 | P50 | P95 | P99 | QPS |
| --- | --- | --- | --- | --- |
| 200 学生 / 10 并发 | 70 ms | 142 ms | 168 ms | 83 |
| 500 学生 / 20 并发 | 145 ms | 185 ms | 210 ms | 89 |

单请求冷跑 13–14 ms，说明并发下主要是连接与 DB 争用，不是单条查询慢。
**这组数字不能当容量估算**（SQLite 单写者），要用 PG 重跑。

### 未做（有意为之）
- 大文件拆分（`chat_service.py` / `student/flow.py`）：缺组件级回归网，拆分风险大于收益
- 游标分页：需同步改前端分页组件，收益在深翻页场景，当前不紧迫
- schema 双轨（alembic + light_migrate）：合并需要停服迁移窗口

## 2026-11-06（第四轮：缴费设计缺陷修复）

上一版缴费只支持「一个节点一个价」，且有两个会出事的分支。本轮全部修掉。

### 修复
- **差异化收费**：新增 `fee_items` 收费项目表（迁移 `dd44ee55ff66`）。一个缴费节点可配多条规则
  （按专业、按宿舍类型，为空表示不限），下单时按学生属性匹配后求和；
  一条都没配时回退到节点上的 `config.amount`，兼容旧流程。
- **超时关单后到账会被吞掉（真 bug）**：原实现只允许 `pending → paid`，
  订单一旦被 `close_expired` 关掉，之后到达的支付成功回调会被当成「重复回调」返回 SUCCESS，
  钱收了系统不知道。现在 `closed` 也允许入账，并标记「超时关闭后到账，已自动认账」。
- **退款**：新增 `POST /admin/payments/{no}/refund`，退款后订单置 `refunded`、
  缴费节点退回未办理（否则会出现「钱退了、进度还是已完成」）。`refunded` 不再是死状态。
- **减免**：`fee_items.exempt_for_aid` 标记的项对绿色通道申请已通过的学生免缴；
  全额减免时不产生支付单，节点直接完成，接口返回 `exempted: true`。
- **回调限流**：`/payment/notify/{channel}` 走 IP 限流（120 次/分钟），
  验签挡伪造但挡不住刷。
- **前端支付确认**：H5 改为「查明细 → 底部确认层 → 确认支付」，
  不再点一下就直连 mock-pay；接真实网关时把确认层换成支付 SDK 调用即可。

### 新增接口
- `GET /student/payment/quote` 应缴明细（不产生订单）
- `GET /admin/payments` 缴费单列表、`GET /admin/payments/{no}` 详情
- `GET/PUT /admin/payments/fees/{node_id}` 收费项目配置

### 测试
- 新增 `tests/test_payment_fee.py`（8 项）：专业匹配过滤、绿色通道减免、
  全额减免不产生订单、超时关单后到账、退款回退节点、未支付不能退款、回调限流。

### 已知限制
- 收费项目**没有管理端页面**，只能通过 `PUT /admin/payments/fees/{node_id}` 配置。
  做一个选不了专业的半成品界面比不做更容易误导，故留待后续。
- 宿舍类型的匹配依赖学生已选床位的房间类型；未选床的学生只命中「不限宿舍类型」的规则。

## 2026-11-06（第三轮：在线缴费）

### 新增
- **缴费单表 `payment_orders`**（迁移 `cc33dd44ee55`）：与流程节点解耦，一个节点可产生多张单
  （超时关闭后重付）。金额一律存「分」，`(school_id, out_trade_no)` 唯一。
- **支付服务 `services/payment.py`**：创建/复用支付单、取调起参数、回调入账、
  超时关单、主动查单。金额只从节点配置取（`config.amount` 元 → 分），不接受前端传值。
- **网关抽象 `services/payment_gateway.py`**：`create_prepay` / `verify_notify` / `query`
  三个方法，mock 网关用 HMAC-SHA256 验签；接微信/支付宝只需换实现，业务层不动。
- **回调接口 `POST /api/v1/payment/notify/{channel}`**：无鉴权、靠验签，重复回调返回
  SUCCESS 但不重复入账（`UPDATE ... WHERE status='pending'` 影响行数判重）。
- **学生端接口**：`POST /student/payment/orders`（幂等复用）、`GET .../{no}`、
  `POST .../{no}/prepay`、`POST .../{no}/mock-pay`（仅 mock 且非生产）。
- **worker 增加支付维护循环**：先主动查单兜底，再关超时单（顺序不能反）。
- **H5 缴费页**：金额 > 0 时显示「立即支付」，底部提交入口自动隐藏，支付成功后流程节点自动推进。

### 变更
- 配了金额的缴费节点禁止手动提交（原先前端点一下就把缴费「完成」了，等于没有校验）。
- 管理端流程编辑器原有的「应缴金额（元）」字段直接生效，无需改前端。

### 已知限制
- 只有 mock 网关，没有真实资金通道——高校学费走财政非税或学校财务平台，
  商户号与对公账户属资质问题。替换 `PaymentGateway` 实现即可接入。

### 测试
- 新增 `tests/test_payment.py`（11 项）：下单幂等、回调验签失败不改单、金额不符拒绝、
  重复回调 REPEAT、支付后节点完成、手动提交被拒、超时关单、元→分换算。

## 2026-11-06（第二轮：代码审查修复）

本轮按「数据正确性 → 容量 → 边界加固」三档推进，7 个阶段各自独立提交、
独立可回退。用例 318 → 349，覆盖率 78.57% → 79.22%。

### 修复（P0 · 数据正确性）
- **未读数算错**：`unread_count` 由「可见总数 − 该生全部已读记录数」改为
  「可见且未被本人读过」的单条 SQL。原减法不校验已读记录对应消息是否还可见，
  过期消息、换院系后不再命中受众的消息会把未读数压低甚至夹成 0，学生漏看待办。
- **`expires_at` 从未生效**：该字段全库没有任何 WHERE 使用，过期消息一直可见
  且计入未读，现已纳入统一可见性条件。
- **列表与角标两套口径**：`list_for_student` 的 `unread` 原是「当前页 20 条里的
  未读数」，与顶栏角标对不上，现与 `unread_count` 同源。
- **SSE 断连丢回答**：客户端断开时 Starlette 取消请求任务，assistant 消息
  （原来在生成器末尾才落库）永久丢失，会话里只剩孤立的 user 消息。现生成与落库
  跑在独立 task，断连不影响落库。

### 修复（P1 · 容量）
- **关键词召回「先截断后排序」**：`ILIKE ... LIMIT 300` 没有 ORDER BY，取到的是
  物理顺序前 300 条。改为 SQL 层按命中词数排序后截断，候选池 300 → 1000（可配置）。
- **前端请求无超时**：`request()` 直接 `await fetch`，后端卡住时页面永远转圈。
  现内置 AbortController + 默认 15s 超时，取消与超时分别报 `ABORTED` / `TIMEOUT`。
- **向量缓存无上限**：`PythonVectorStore._cache` 只增不减；改 OrderedDict + LRU（默认 16）。
  矩阵运算搬进 `asyncio.to_thread`，不再阻塞事件循环。
- **messages 缺复合索引**：补 `(school_id, created_at)`（迁移 `aa11bb22cc33`）。

### 修复（P2 · 边界）
- `hnsw.ef_search` 写死 40 与 `RETRIEVE_VECTOR_TOP_K` 脱钩，改为 `max(top_k*2, 40)`。
- `mark_read` 只校验 `school_id` 不校验受众（同校别院系消息也能标已读），
  且先查后插在并发下会撞唯一约束返回 500；现统一 404 + SAVEPOINT 幂等。
- `message_count` 由读-改-写改为 `UPDATE ... +1`，并发提问不再丢计数。
- `push_reminder` 的去重检查不是原子的，worker 与手动催办并发会重复下发；
  新增 `core/locks.py`（PG 事务级 advisory lock / SQLite 进程内锁）。
- `chat_stats` 四次全表 count 合并为一次 `case` 聚合。

### 加固（P3）
- 知识库上传校验文件头（`sniff_document_kind`），挡住改名为 `.pdf` 的可执行文件。
- SSE 心跳帧（`: ping`，默认 15s），避免 nginx `proxy_read_timeout` 断开长回答。
- `roles` 增加 `school_id` 校域（迁移 `bb22cc33dd44`）：同 code 可跨校共存，
  跨校挂角色不授予权限。存量角色 `school_id` 为 NULL，语义与改动前一致，无需回填。

### 测试
- 新增 `test_message_unread`、`test_chat_stream_resilience`、`test_retriever_keyword_order`、
  `test_vector_cache_lru`、`test_upload_magic`、`test_role_school_scope`、
  `h5-web/src/lib/http.spec.ts`（共享请求层此前零覆盖）。
- `test_remind_batch` 增加「锁被占时跳过本轮」用例。

### 文档
- README 的 RAG 基线更正为 2026-11-06 实测：Recall 100% / MRR 0.975（原记的
  78.33% 是更早版本、之后未同步的过期数字）。并注明评测校只有 80 个 chunk，
  小于关键词截断阈值，该类规模性问题由单测覆盖而非端到端评测。

## 2026-11-06

### 安全
- 依赖升级清除全部已知漏洞（`pip-audit` 由 40+ CVE 降到 0）：`pypdf` 5.1.0→7.0.0、
  `fastapi` 0.115.6→0.162.0（`starlette` 0.41.3→1.10.0）、`PyJWT` 2.10.1→2.15.1、
  `cryptography` 44.0.0→50.0.2、`python-multipart` 0.0.20→0.0.33。318 项用例全绿。
- CI 依赖扫描由「只报告」改为阻断：Python 用 `pip-audit`，前端用
  `npm audit --audit-level=high`，不再允许带洞合并。
- 限流 Redis 故障处理：连接失败后 30 秒内不再重试，避免故障期每个请求都建连；
  计数异常改为每分钟一条降级日志，不再静默 `pass`。
- `alerts.py` 补测试（原覆盖率 0%，等于生产告警从未验证）。

### 性能
- 一键催办改为 SQL 下推 + 批量写入：3000 名新生由 2151 ms / 3000 次 INSERT
  降到 114 ms / 6 次（约 19×），并去掉全量名单在 Python 层做集合差的写法。
- 催办补上软删除过滤：此前会给已删除新生继续发提醒。
- 未报到预警改为 SQL 层过滤，单次最多返回 2000 条，`count` 仍返回真实总数，
  新增 `truncated` 标记。

### 修复
- 覆盖率统计缺 `concurrency = ["greenlet", "thread"]`，SQLAlchemy async 的同步 ORM
  调用未被 trace，service 层被系统性低估：全量 65.86%→78.36%（现 78.57%），
  `student_service` 38%→89%，`report` 36%→89%。门槛随之由 60% 提到 75%。
- README 与质量门禁文档中的用例数、覆盖率口径同步为当前实测值。

### 文档
- 新增 `docs/46-已知限制与未实现能力.md`：明确在线缴费、短信/微信推送等未接线能力，
  以及单机部署、令牌存储、RAG 指标口径的边界。

### 测试
- 新增 `tests/test_remind_batch.py`、`tests/test_alerts.py`、`tests/test_audit_fallback.py`；
  补充材料审核返回体的状态断言（防止「接口 200 但没落库」）。

## 2026-11-03

### 新增
- 新增共享校验库 `packages/shared/src/validation.ts`：手机号（容忍空格/短横线/全角）、邮箱、网址、账号、学号、编码、身份证、经纬度（中国范围）、日期真实性、长度与数值上下限，前后端口径统一。
- 管理端所有表单接入字段级校验：`FieldSpec` 支持 `format / maxLength / minLength / pattern / integer / inputMode`，`FormModal` 提交前整体校验、失焦即校验、提交后实时复检，错误定位到具体输入框并在高级设置折叠区自动展开。
- 原生表单补齐校验：管理员登录（账号/密码逐项提示、错误自动聚焦、只允许站内跳转）、首次改密、重置密码、消息群发（标题/正文/院系）、知识库提问与上传（格式、大小、标题长度）、扫码核销（学号/报到码）、建校向导（学校代码、经纬度、首任管理员账号密码）、学校管理员分配、数据包导入、地图校准、审核驳回原因。
- H5 端补齐校验：新生登录、账号激活、到站登记、绿色通道、修改密码、流程动态表单（必填/手机号/日期/选项/长度，失焦提示）、AI 提问与搜索长度上限；新增 `.field-error` 错误态样式。
- 管理端登录校验加固：访问令牌必须携带 `scope=admin`，学生端令牌无法调用后台接口；登录账号自动去除首尾空白、含空格直接 422；全空白密码 422；失败登录写入审计（`action=login_failed`）。

### 变更
- 审核入口收敛：有材料的环节不再显示环节级「通过/驳回」（材料全部通过后自动核验，只有一个入口）；无材料环节保持原样；材料区新增「全部通过（N）」，待审材料一次过完，必填材料齐全的环节即时核验并提示。

### 修复
- 环节核验通过时校验必填材料：存在待审核/未上传/被驳回材料时直接返回 422 并说明原因，避免「环节已核验、材料仍待审核」的矛盾状态；后台新生详情的环节行增加「还有 N 份材料待审核，审核通过后本环节自动核验」提示。
- 材料审核通过后不推进环节：必填材料全部通过时自动核验该环节并通知新生，管理端审核材料后同步刷新流程区，避免「管理员已通过、新生仍无法继续」。
- 必填材料被驳回时环节退回「已驳回」并写入驳回原因，新生改完材料可重新提交。
- 流程依赖返回中文环节名（`blocked_by`），并忽略指向旧模板节点的孤儿依赖，避免环节被永久锁死。
- 宿舍选床未校验前置环节：`/student/dorm/options|lock|confirm` 增加解锁校验，未完成前置环节时返回未解锁状态与原因，H5 展示引导页。
- 校园服务「迎新热线」不再跳到通知公告或直接使用 `tel:` 打开非法号码，改为弹层展示号码、一键拨打与复制；「缴费说明」改为弹层展示应缴金额、缴费方式与注意事项。
- 手机号补齐 11 位校验：流程表单 phone 字段、绿色通道联系电话、档案新增/修改接口统一校验并规范化（容忍空格与短横线）。
- 修复 `admin-web` 请求头类型声明导致的 `vue-tsc -b` 构建失败。

### 测试
- 新增 `backend/tests/test_flow_review_gate.py`：覆盖材料全审自动核验、材料驳回回退、宿舍解锁与手机号校验。
- 新增 `backend/tests/test_input_validation.py`：登录入参规范化、失败登录审计、管理端作用域隔离。
- 新增 `admin-web/src/lib/validation.spec.ts`、`h5-web/src/lib/validate.spec.ts`：字段规则、行程/绿色通道/动态表单/激活校验。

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
