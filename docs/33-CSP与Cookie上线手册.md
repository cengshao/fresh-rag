# CSP 与 Cookie 上线手册

> 适用版本：v1.0+ ｜ 最后验证：2026-10-29（配置已交付，浏览器灰度需在 staging 执行）

## CSP

当前 Nginx 使用 `Content-Security-Policy-Report-Only`，不会阻断页面。切换步骤：

1. staging 打开 `deploy/nginx-security-headers.conf` 的 Report-Only，观察 3–7 天违规报告；
2. 补齐高德地图、字体、图片与埋点域名；
3. 用 `deploy/nginx-security-headers-enforce.conf` 替换 `deploy/nginx-security-headers.conf`；
4. 先在 staging 强制，确认登录、地图、聊天、上传、打印均正常；
5. 生产灰度一台 Nginx 或按学校切换，保留回滚文件。

注意：Vue 的内联 `style` 目前需要 `style-src 'unsafe-inline'`；等样式改造完成再移除。

## Cookie 模式

后端 `AUTH_COOKIE_MODE=cookie` 时：

- 登录/刷新下发 `fresh_refresh` HttpOnly、Secure、SameSite=Strict Cookie；
- refresh token 不再返回 JSON；
- 前端刷新时请求体可为空，后端从 Cookie 读取；
- logout 删除 Cookie。

回退：改回 `AUTH_COOKIE_MODE=bearer`，前端继续使用 localStorage refresh token。

### 当前限制

access token 仍保存在 localStorage，尚未做到“仅内存”。完整闭环需要：

- 页面加载时先调 refresh 拿 access token；
- access token 只放内存；
- 所有请求失败 401 时只重试一次；
- 状态修改接口继续用 Bearer，避免 Cookie CSRF。

在上述改造完成前，生产建议保持 bearer，不要只开后端 Cookie 模式。
