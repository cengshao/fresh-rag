# CSP 与 Cookie 上线手册

> 适用版本：v1.0+ ｜ 最后验证：2026-10-30（HTTPS/Cookie 需在正式域名环境复测）

## CSP

当前 `deploy/nginx-security-headers.conf` 与 `deploy/nginx.http.conf` 已使用**强制 CSP**。

回退方式：

1. 把 `deploy/nginx-security-headers-report-only.conf` 复制为 `deploy/nginx-security-headers.conf`；
2. HTTP 阶段用同样的 Report-Only 头替换 `nginx.http.conf` 中的 `Content-Security-Policy`；
3. `docker compose restart web`。

注意：Vue 的内联 `style` 和 `script` 需要 `'unsafe-inline'`；高德地图需要 `https://*.amap.com` 与 `blob:` worker。等前端完成 nonce/外链化后再收紧。

## Cookie 模式

后端：

```dotenv
AUTH_COOKIE_MODE=cookie
```

前端构建时：

```bash
VITE_AUTH_COOKIE_MODE=1 npm run build
```

行为：

- access token 只放内存，刷新页面后由 `restoreSession()` 调 refresh 恢复；
- refresh token 只放 HttpOnly、Secure、SameSite=Strict Cookie；
- 所有业务写操作仍走 `Authorization: Bearer`，不使用 Cookie 鉴权，降低 CSRF 面；
- logout 删除 Cookie 并吊销 access token。

**限制**：Cookie 的 `Secure` 在生产模式强制开启，因此 HTTP 的 8080 端口无法完成 Cookie 登录；Cookie 模式必须在 HTTPS 域名下启用。

回退：`AUTH_COOKIE_MODE=bearer`，前端不设置 `VITE_AUTH_COOKIE_MODE`，继续使用 localStorage 兼容路径。
