# 桌面版 / 连手机 后端接口契约（link，2026-12-11）

实现：`backend/stock_intel/api/account.py`（路由）、`backend/stock_intel/auth.py`（逻辑）。测试：`backend/tests/test_devices_pair.py`。
以本文件为准；要改字段请先 SendMessage 给 link。

## 通用
- 会话：HttpOnly cookie `si_session`（SameSite=Lax；`STOCK_INTEL_COOKIE_SECURE=true` 时加 Secure）。请求带 `credentials: "same-origin"`。
- 错误：非 2xx 时返回 `{"detail": "中文说明"}`，前端直接显示 `detail`。401 = 未登录，403 = 无权限/账号停用，404 = 不存在或不属于你，429 = 尝试过多，400 = 输入/状态不对，422 = 请求格式不对。
- **时间**：新接口的时间字段一律是 **UTC，ISO 格式带 `Z` 后缀**，如 `"2026-12-11T12:34:56Z"`，可直接 `new Date()`。（旧接口的时间仍是服务器本地时间、无后缀，不变。）
- 成功但无内容的操作返回 `{"ok": true}`（200），不用 204。

## 配置（环境变量，不写死任何地址）
| 变量 | 默认 | 说明 |
|---|---|---|
| `STOCK_INTEL_PUBLIC_URLS` | 空 | 手机能访问的地址，逗号分隔、按优先级；非 http(s) 的项被丢弃，末尾 `/` 去掉。本机测试例：`https://my-pc.example-tailnet.ts.net:8600` |
| `STOCK_INTEL_PAIR_MINUTES` | 5 | 一次性登录码有效期 |
| `STOCK_INTEL_DOWNLOADS_DIR` | `<data_dir>/downloads` | 安装包目录，含 `manifest.json` |
| `STOCK_INTEL_COOKIE_SECURE` | false | 公网 https 部署必须 true |
| `STOCK_INTEL_CLIENT_IP_HEADER` | `cf-connecting-ip` | 本机反代传真实客户端 IP 的头（只在请求来自 127.0.0.1 时信任）。Caddy（deploy/frp）用默认值；会追加 `X-Forwarded-For` 的反代设为 `x-forwarded-for`（取最后一项）【需核实 Tailscale serve 实际发的头】。没有头时兑换码限流按 IP+码前缀计，不会全站共用一个计数 |

## 1. 服务器信息（免登录）
`GET /api/app/info` → 200
```json
{
  "app": "stock-intel",
  "name": "股票情报",
  "server_version": "0.1.0",
  "apk":     {"version": "0.3.0", "url": "/download/files/stock-intel-0.3.0.apk", "file": "stock-intel-0.3.0.apk",
              "size": 5242880, "sha256": "…64位小写hex…", "cert_fp": "AB:CD:…"} ,
  "desktop": {"version": "0.1.0", "url": "/download/files/StockIntel-Setup-0.1.0.exe", "file": "…", "size": 0, "sha256": "…"},
  "public_urls": ["https://…"],
  "pair_minutes": 5
}
```
- `apk` / `desktop` 没发布时为 `null`；`cert_fp` 只在 manifest 写了时出现。
- **`public_urls`、`pair_minutes` 只在已登录时出现**（未登录时字段不存在）。
- 外壳用法：`app === "stock-intel"` 才认作本服务器；5xx（Caddy/Tailscale 502）= 工作站离线。
- 字段名是 `server_version`，不是 `version`。

## 2. 一次性登录码（连接手机）
### `POST /api/pair`（需登录）
请求 `{"url": "https://手机要打开的地址"}`（取自 public_urls 或当前地址，末尾 `/` 可有可无）
- `url` 不是 `https://` → **400** `只有 https 地址才能免密码登录；明文地址请在手机上输入账号密码`（不发码）。前端应在 http 地址上直接禁用勾选，不必请求。
- 成功 200：
```json
{"id": 12, "status": "pending", "expires_at": "…Z", "used_at": null, "device": "",
 "code": "43位base64url", "link": "https://地址/pair#c=43位码"}
```
- 二维码内容 = `link`。只带地址的二维码不调用本接口，直接用 `地址 + "/pair"`。
- 同一用户再次生成会作废旧码（旧码状态变 `cancelled`）。

### `GET /api/pair/{id}`（需登录，只能看自己的；否则 404）
```json
{"id": 12, "status": "pending|used|expired|cancelled|revoked", "expires_at": "…Z", "used_at": "…Z|null", "device": "NOH-AN00 · App"}
```
- `used` = 已被某设备兑换（`device` 有值）；`revoked` = 兑换后被“不是我，撤销”；`cancelled` = 未使用就被新码作废（或账号被停用）。
- 建议每 2 秒轮询，直到非 `pending` 或过期。

### `POST /api/pair/claim`（免登录，`/pair` 落地页用）
请求头必须 `Content-Type: application/json`，body `{"code": "…"}`（20–100 字符）
- 成功 200 `{"username": "alice"}` + Set-Cookie（新会话，`via=pair`）。
- 400 `连接码无效` / `连接码已过期或已经用过，请在电脑上重新生成`；403 `账号已停用…`；429 同一 IP 失败 8 次后 15 分钟；非 JSON → 415/422。

### `DELETE /api/pair/{id}/session`（需登录，自己的码）
让该码兑换出的手机会话立即下线，状态变 `revoked` → `{"ok": true}`；别人的码 404。

## 3. 登录设备
### `GET /api/sessions`（需登录）
按最近活跃倒序：
```json
[{"id": 3, "kind": "web|android|desktop", "name": "Windows · 电脑软件", "via": "password|register|pair|unknown",
  "created_at": "…Z", "last_seen_at": "…Z", "current": true}]
```
- `kind` 按 UA：含 `StockIntelApp/` = android，含 `StockIntelDesktop/` = desktop，其它 web。
- `last_seen_at` 最多 5 分钟更新一次。**不返回 IP。**
- 升级前已登录的会话，第一次访问后才出现（`via: "unknown"`）。

### `DELETE /api/sessions/{id}` → `{"ok": true}`
- 当前设备 → 400 `这是当前设备，请用“退出登录”`；别人的 → 404。

### `POST /api/sessions/revoke-others` → `{"ended": 2}`（字段名 `ended`）

## 4. 改密码
`POST /api/auth/password` `{"old_password": "…", "new_password": "…"}` → `{"ok": true}`
- 400：`原密码不对` / `新密码至少 8 位` / `新密码不能和原密码一样`；原密码错 8 次后 429。
- 成功后**其它所有设备自动下线**，当前设备保持登录。

## 5. 管理员（需管理员，否则 403）
### `GET /api/admin/users`
```json
[{"id": 1, "username": "root", "is_admin": true, "created_at": "…Z", "disabled": false,
  "sessions": 2, "last_seen_at": "…Z|null"}]
```
### `POST /api/admin/users/{id}/disable` → `{"ok": true}`
删除该用户全部会话、作废其未用的登录码；之后登录返回 403 `账号已停用，请联系管理员`。不能停用自己（400）；不存在 404。
### `POST /api/admin/users/{id}/enable` → `{"ok": true}`
（两个独立路径，**没有 body**；不是 `/disabled` + `{disabled}`。）

### `GET /api/admin/invites`（最近 200 条，新的在前）
```json
[{"id": 5, "note": "给小王", "expires_at": "…Z", "used_at": "…Z|null", "used_by": "wang|null", "status": "open|used|expired"}]
```
- 作废的邀请码显示为 `expired`（表里没有创建时间字段，故不返回 `created_at`）。
### `DELETE /api/admin/invites/{id}` → `{"ok": true}`
未使用的立即失效；已用过的 400（提示去停用该用户）；不存在 404。

生成邀请码沿用旧接口 `POST /api/admin/invites?note=…` → `{"code": "…"}`。

## 6. 免登录页面与下载
| 路径 | 说明 |
|---|---|
| `GET /pair` | 扫码落地页（静态 HTML，`backend/stock_intel/api/pages/pair.html`）。读 `#c=` 片段后立刻从地址栏抹掉；按钮：打开 App（安卓 Chrome 系用 `intent://…;package=com.stockintel.app;S.browser_fallback_url=/download`，其它用 `stockintel://pair?s=<origin>&c=<码>`）/ 下载 / 在浏览器里用。UA 含 `StockIntelApp/` 且片段有 `from=app` 时自动兑换后跳 `/`。响应头 no-store、X-Frame-Options: DENY、no-referrer |
| `GET /download` | 下载页（`pages/download.html`，服务端填入版本、大小、SHA-256、证书指纹） |
| `GET /download/files/{file}` | 只提供 manifest 里列出的文件；APK 的 Content-Type 为 `application/vnd.android.package-archive` |
| `GET /download/SHA256SUMS.txt` | `sha256  文件名` 每行一个 |
| `GET /static/shell-ui.css` | 仓库根 `shell-ui/shell-ui.css`（visual 维护），不存在时 404 |

`<downloads>/manifest.json` 格式（发版时更新，不改代码；`sha256` 可省略，服务器自动算）：
```json
{"apk": {"version": "0.3.0", "file": "stock-intel-0.3.0.apk", "cert_fp": "AB:CD:…"},
 "desktop": {"version": "0.1.0", "file": "StockIntel-Setup-0.1.0.exe"}}
```

## 7. 深链格式（安卓）
`stockintel://pair?s=<url 编码的服务器 origin>&c=<码，可无>`。App 确认后打开 `<server>/pair#c=<码>&from=app`，由落地页完成兑换。

## 8. 旧接口变化
- `POST /api/auth/login`：密码正确但账号停用 → 403。会话现在会记录设备。
- 任何已停用账号的 cookie 一律 401。
