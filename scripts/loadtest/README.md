# 压测与容量基线

## 前提

- 使用 staging 或独立压测库，不要压生产。
- 先造数：1 万 / 2 万新生时分别跑一轮；名单可用 `app.cli import-schools` 或 SQL 批量插入。
- 记录环境：CPU、内存、Postgres 连接数、Redis、uvicorn worker 数。

## 安装 k6

Windows：`winget install k6`；macOS：`brew install k6`；Linux 参考 k6 官方仓库。

## 执行

```bash
k6 run scripts/loadtest/k6-baseline.js \
  -e BASE_URL=https://staging.example.edu.cn \
  -e ADMIN_USER=admin \
  -e ADMIN_PASS='***'
```

默认 20 VU 仪表盘 + 10 VU 名单，持续 2 分钟。需要更高并发时复制场景并调整 `vus`。

## 必须记录的指标

| 场景 | 指标 | 目标 |
| --- | --- | --- |
| 仪表盘 1 万/2 万学生 | P95、5xx、DB 连接 | P95 < 1s，5xx < 1% |
| 名单分页 | P95 | P95 < 500ms |
| SSE 50/100 并发 | 首字延迟、完成率、连接池 | 无连接池耗尽 |
| 1 万行导入 | 总耗时、失败率、内存 | 可完成且失败可重试 |
| 500 chunk 索引 | 耗时、embedding 失败率 | 可完成且可重试 |

## SSE 压测

k6 可用 `http.post` 读取流式响应；建议单独写脚本，统计首字延迟与完整响应时间。没有压测环境时，交付脚本和记录模板，不伪造数据。
