# QA 报告：电脑软件 + 连手机（2026-12-11）

作者：qa 队友。只写测试和审查，不改业务代码。状态标记：✅ 已修/通过 · ⏳ 已通知待修 · ℹ️ 建议

## 1. 安全测试 `backend/tests/test_pairing_security.py`

运行：`cd backend && .venv/bin/python -m pytest -q tests/test_pairing_security.py`
结果：**24 passed**（2026-12-11，接口已注册后全部启用，无跳过）。

| 规则（r2-link §1.2 / 定稿） | 用例 |
|---|---|
| 一次性码只存哈希（库里所有表都查不到明文码/会话令牌） | test_pair_code_hash_only_and_five_minutes, test_pair_code_single_use, test_pair_over_http_api |
| 5 分钟有效 | test_pair_code_hash_only_and_five_minutes, test_pair_code_expired_rejected |
| 只能用一次；6 线程并发兑换 ×5 轮只成功 1 次 | test_pair_code_single_use, test_pair_code_concurrent_claims_only_one_wins |
| 每用户只有 1 个有效码 | test_new_pair_code_voids_previous |
| 非 https 地址不发码 | test_pair_over_http_api |
| 兑换只接受 JSON（防跨站表单把浏览器登进别人账号） | test_pair_claim_requires_json |
| 兑换失败限流 429 | test_pair_claim_rate_limited |
| 撤销后手机会话失效；不能撤销别人的码 | test_revoke_pair_session_*, test_pair_revoke_over_http_api |
| 设备列表不泄露令牌哈希；下线设备后其 cookie 401；不能下线别人的设备 | test_device_list_and_sign_out_device |
| 退出其它所有设备 | test_revoke_others |
| 改密码：原密码错不生效；成功后其它会话 401、旧密码失效 | test_change_password_ends_other_sessions |
| 停用用户：已登录 cookie 401、不能再登录、不能兑换码；停用后混入的会话也无效 | test_disabled_user_* , test_admin_disable_endpoint |
| 作废邀请码无法注册 | test_revoked_invite_cannot_register |
| `/api/app/info` 未登录不含 public_urls（也不含主机名） | test_app_info_hides_public_urls_until_login |
| `/pair`、`/download` 免登录、不泄露用户名/内网主机名、不种 cookie | test_public_pages_need_no_login_and_leak_nothing |
| 下载只给 manifest 列出的文件，路径穿越无效 | test_download_files_no_path_traversal, test_download_serves_only_manifest_files |

说明：一条原测试“页面本身走 http 时不发码”已删除——Kunyu 电脑经 SSH 隧道用 `http://127.0.0.1:8600`，本机回环 http 出码是合理的，规则针对的是二维码里的地址。

## 2. 发现的问题

| # | 区域 | 问题 | 状态 |
|---|---|---|---|
| 1 | 后端 auth.current_user | 不检查账号停用：停用后若有会话混入（如兑换与停用并发），cookie 仍有效 | ✅ link 已在 current_user 加 is_disabled 检查，用例通过 |
| 2 | 安卓 ServerConfigPlugin.set()/pair() | Capacitor 插件方法远程网站 JS 也能调，不弹原生确认就切服务器 → 绕过“深链必须原生确认” | ✅ android 已修，qa 复审通过：set/pair 在桥接跑远程网站时（getServerUrl()≠null）拒绝 FORBIDDEN；远程只剩 get/reset/reload/check/parseLink（reset 最多让用户回设置页，不能切到别的服务器）。编译通过，模拟器未实测 |
| 3 | 安卓 MainActivity.confirmPair | 缺 `isFinishing()` 检查 | ✅ android 已加 isFinishing()/isDestroyed()（confirmPair、connect 回调、showMessage） |
| 4 | 安卓 capacitor.config | `allowMixedContent: true`（旧配置），公网发版前建议关 | ℹ️ |
| 5 | 电脑外壳 main.js | 引用 `desktop/assets/`（tray.png、overlay-dot.png 等）但目录不存在；`scripts/copy-shell-ui.js`、`test/` 未建，`npm test` 会失败 | ✅ 是早期快照；现已齐全，`npm test` 15 passed（qa 复跑） |
| 6 | 电脑外壳导航锁 | allowedInWindow 允许远程页把窗口导到本地 file:// 设置页（Chromium 通常会拦）；建议远程→file 一律拒绝 | ✅ desktop 已加：远程页→本地 file: 页一律拒绝（main.js will-navigate），并补 urlpolicy 用例 |
| 7 | 后端 /pair 兑换限流 | 按 IP 计数；Caddy/frp/Tailscale serve 反代时 client_ip 只认 `cf-connecting-ip`，所有人会共用 127.0.0.1 一个桶：8 次错误码即可让全站 15 分钟不能配对 | ✅ link 已修，qa 复审：反代头名可配 STOCK_INTEL_CLIENT_IP_HEADER（x-forwarded-for 取最后一项，仅信任本机来源）；反代未传 IP 时限流 key=IP+码前 8 位。部署时务必把该配置与 Caddy/frp 实际传的头对齐 |
| 8 | 后端 /download 页 | `sha256` 来自 manifest 未 html.escape（管理员可控，风险低） | ✅ 已全部转义（版本/文件名/大小/SHA-256/指纹） |

## 3. 审查结论（已通过的点）

- **电脑外壳**：contextIsolation/sandbox 开、nodeIntegration/webviewTag 关；will-navigate / will-redirect / window.open 锁定到配置 origin 与本地页，外链只放 http/https 走系统浏览器；主进程轮询只取配置 origin 的 cookie、`redirect:"error"`、跨 origin 直接拒绝；无 certificate-error 放行（不支持自签）；权限只放剪贴板写；所有 IPC 都核对 sender 与 frame url；本地页有 CSP，错误详情用 textContent 写入；通知按“服务器+用户”去重；URL 规则 http 只放本机/私网/100.64.0.0/10。
- **安卓深链**：每次原生 AlertDialog（标题含主机名、显示当前服务器与明文警告、提示“不是你扫的就取消”）；intent 被消费防旋转重弹；不跟随重定向；`/api/app/info` 校验 `app=="stock-intel"`；一次性码只在内存不落盘；`/pair` 页仅在 App 内且带 `from=app` 时自动兑换（App 已原生确认），浏览器里必须点按钮。
- **网页 http 禁用免密码**：`canCarryCode` 对 plain（http）返回 false，前端不调用出码；后端也对非 https 地址拒发（双保险）。离开页面时撤销未用的码。
- **颜色语义**：地址状态用 ok/info/warn 三档；token 里警告是 `--danger #ff6b4a`（橙红）+ 图标 + 文字、提示是 `--amber`，未用 `--up/--down`（红涨绿跌）表达状态。待确认：styles.css 里还没有 `.addr-hint.ok/.info/.warn` 与 `.note.warn` 的样式（visual 仍在写）。

## 4. 最终验收（2026-12-11 晚）

| 项 | 结果 |
|---|---|
| 后端全量 pytest | 264 passed |
| 其中 test_pairing_security.py | 24 passed |
| web vitest | 39 passed（5 个文件） |
| web tsc --noEmit | 通过 |
| web vite build | 通过（JS 442.6 kB / gzip 151.5 kB） |
| desktop npm test | 16 passed |

### 截图
- 位置：`Documents/Codex/CageArchives/stock-intel/discussion-20261211-desktop/qa-shots/`。共 27 个页面状态 × 3 种尺寸（1360×840、1024×640、390×844），共 81 张。
- 覆盖页面：总览、自选、个股、提醒、龙虎榜、我的（登录设备、改密码展开、退出其它设备确认）、连接手机（默认、模糊码、出码倒计时、已连上回执、http 地址、Tailscale 地址、无可用地址）、管理、登录、简洁模式，电脑外壳 setup（有/无历史地址）和 error（连不上、休眠 502、证书），以及 `/pair`（无码、带码）和 `/download`。
- 怎么拍：`web/e2e/qa.html`、`qaMock.ts` 在 mock.html 的基础上补了账号、配对、管理接口的示例数据；`web/e2e/shoot.mjs` 用无界面 Chromium 的调试协议截图，不需要 playwright；`web/e2e/shots.json` 是截图清单。电脑外壳页拍的是复制到临时目录、插了桥接假对象的副本，`/pair` 和 `/download` 由临时数据目录启动的真实后端提供。
- 自动溢出检查：所有截图都没有元素超出页面宽度。
- 截图方法本身的问题（不是页面缺陷）：
  - 批量无界面运行时，入场动画会卡住、页面发灰。这一轮改为模拟“减少动态效果”后拍；单独新开浏览器拍时页面正常。
  - 整页截图会把吸顶导航画到页面中间（07、08 两张）；真实滚动时吸顶正常，已单独核对。
  - 电脑外壳的 setup/error 页在 390 宽时显示缩小，因为外壳窗口最小 1024×640，不适用于手机宽度。

### 截图发现的问题
| # | 归属 | 问题 | 状态 |
|---|---|---|---|
| S1 | webapp · ConnectPhone | 手机连上后，二维码回到模糊状态，上面仍有“点击显示二维码”按钮，旁边却写“✓ 已连接”，意思矛盾，一点还会生成新码 | ✅ 已修，复拍 13/17：已连接、已撤销时遮罩上只显示文字，没有按钮，操作都在右侧 |
| S2 | webapp · Admin | 390 宽时“用户”表的“身份”列一字一行竖排，“在线设备/状态/操作”三列被截掉，手机上点不到停用 | ✅ 已修，复拍 20/21：单元格不换行，表格可横向滑动，390 宽能滑到“停用/恢复” |
| S3 | webapp · Admin/MePage（原有代码） | 抓取记录用红/绿表示失败/成功，“失败 n”、“退出登录”、“n 未读”用 `--up` 红色，违反“状态不用红绿” | ✅ 组长定本轮改：失败用橙红 --danger 加 ⚠，成功用青色 ✓，退出登录用 --danger；“未读”按定稿保留 --up 红，复拍 06/20 已核对 |
| S4 | link · /pair | 带码时按钮是“直接在浏览器里登录”，底部说明仍写“直接在浏览器里用” | ✅ link 已改，重拍 51-pair-code 三种尺寸已核对 |

通过的项：连接手机页三种地址的标识（✓ 青色公网、ⓘ 琥珀 Tailscale/局域网、⚠ 橙红明文）。明文地址会禁用免密码勾选并说明原因，免密码码有倒计时和“临时钥匙”警告；二维码白底留白足够。登录设备的长型号名在手机上用省略号截断；`/download` 页的 SHA-256 和指纹在三种宽度下都可读；登录页、setup 页、error 页没有错位。

### 复审：desktop 收紧旧版服务器识别（2026-12-11 晚）
`/api/app/info` 返回 404 时，现在要两项同时成立才认作旧版股票情报服务器：一是 `/manifest.webmanifest` 返回 200 且 name 为“股票情报”（与 web/public 一致）；二是 `/api/me` 返回 200 且带 username 字符串，或返回 401 且 detail 为“未登录”。请求仍只发往同一个 origin，遇到重定向就报错，网络异常时按“不是我们的服务器”处理。✅ 通过；`npm test` 16 passed。setup/error 两页去掉 ⌁ 字符、改由 CSS 画 logo 后重拍（40–44 号图），没有错位。
