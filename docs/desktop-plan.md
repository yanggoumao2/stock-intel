# 电脑软件 + 赛博朋克界面 + 连手机：定稿与分工（2026-12-11）

讨论原稿：Documents/Codex/CageArchives/stock-intel/discussion-20261211-desktop/（00-brief、r1/r2-visual、r1/r2-desktop、r1/r2-link）。
本文件是组长定稿；与原稿冲突时以本文件为准。

## Kunyu 的最新要求（2026-12-11 深夜）
- 现阶段只在他自己的电脑上测试，**不买阿里云**。
- 但以后要部署到公网服务器，**公网相关功能一律保留**（https 公网地址、cookie_secure、/download 下载页、一次性配对码、设备管理、管理员停用、正式签名 APK 配置、更新提示等），不许因为现在用不上就删掉或写死本机地址。
- 本机测试地址：电脑上 `http://127.0.0.1:8600`（SSH 隧道）；手机走 Tailscale `https://my-pc.example-tailnet.ts.net:8600`（https，可测免密码配对）。

## 组长裁定（原稿分歧 / 待定项先按推荐默认实现，均可改）
- 免登录信息接口统一叫 **`GET /api/app/info`**（不叫 server-info）。`public_urls` 只在登录后返回，来自配置 `STOCK_INTEL_PUBLIC_URLS`（逗号分隔）。
- 一次性免密码码：做（5 分钟、一次、只存哈希、非 https 地址不发码、可撤销）；不做电脑端“允许”确认。
- 明文 http：电脑软件和安卓都只允许私有局域网 / 127.0.0.1 / 100.64.0.0/10（Tailscale）地址用 http 并显示琥珀提示；其它一律要求 https。不支持自签证书。
- 关窗口 = 缩到托盘；开机自启默认关；不做自动下载安装（只提示新版）；不买代码签名；不做局域网直连；不做 App 内扫码。
- 正式签名 APK：写好签名配置（读 Windows 用户目录里的密钥，不进 git），**生成和保管密钥等 Kunyu 决定**；本机测试继续用 debug 包。
- 界面：“框架霓虹、数据安静”为默认，提供“标准 / 简洁”效果开关；先出总览页截图给 Kunyu 定浓度；字号暂不整体 +1px。

## 分工（按目录，一人一写；队友不提交，组长审查后提交；不部署）
| 队友 | 拥有的文件 | 内容 |
|---|---|---|
| visual | web/src/styles.css、web/src/components/{ui,KLine,Quotes}.tsx、web/src/pages/Login.tsx、shell-ui/shell-ui.css、mobile/www/*.html 的样式、图标源 SVG（shell-ui/icon.svg） | 新 token 与组件样式、data-fx 开关组件 `FxToggle`（放 ui.tsx，由 link 放进“我的”页）、共用外壳样式、错误页/设置页的视觉与文案 |
| link | backend/**、web/src/api.ts、web/src/App.tsx、web/src/pages/{MePage,ConnectPhone,Admin}.tsx、web/src/components/{Devices,ChangePassword}.tsx、mobile/android/**、mobile/www/*.html 的脚本逻辑 | /api/app/info、/download、/pair、配对 4 接口、登录设备与下线、改密码、管理员停用用户/作废邀请码、新表 login_devices / pair_codes、后端测试；连接手机页与设备面板；安卓深链 stockintel://pair + 原生确认框 + 粘贴连接链接 + release 签名配置 |
| desktop | desktop/**、web/src/lib/native.ts（及其测试） | Electron 外壳（setup/error 本地页、托盘、主进程通知轮询、单实例、窗口记忆、导航锁、更新提示）、shell() 桥接适配层、Windows 构建脚本与 NSIS 安装包、图标导出 |

共用约定：外壳本地页引用 `shell-ui.css`（构建时复制）；服务器 `/static/shell-ui.css` 由 link 挂载；UA 标记 `StockIntelApp/…`（安卓）、`StockIntelDesktop/…`（电脑）。

## 验收（组长）
后端 pytest 全过；前端 vitest + build 通过；desktop node:test 通过；Windows 上产出安装包并在本机安装运行，连 127.0.0.1:8600 截图；MuMu 模拟器测 APK 深链；页面截图逐页看（1360×840、1024×640、手机宽度）。
