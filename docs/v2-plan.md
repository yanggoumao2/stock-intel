# v2：界面重做 + 新功能 + 安卓 App（2026-12-11 定）

Kunyu 的要求：前端要高端、有科技感；功能太少；要手机能用的软件。
他选定：**深色终端风**（类似专业交易终端：深底、等宽数字、细线网格、红涨绿跌、少量霓虹点缀、信息密度高）；
新功能四项全要：市场总览仪表盘、K 线技术指标、龙虎榜 / 资金流页、价格/公告提醒；
手机端：**安卓 APK，用 Capacitor 打包**。

## 分工（一人一个目录，互不改对方的文件）

| 队友 | 负责目录 | 不碰 |
|---|---|---|
| backend | `backend/` | `web/`、`mobile/` |
| frontend | `web/` | `backend/`、`mobile/` |
| android | `mobile/` | `backend/`、`web/`（需要前端配合的地方发消息给 frontend） |

都在 worktree `/home/jamie17/code/stock-intel-mvp`（分支 feat/mvp）里改。**队友不做 git 提交**，由队长统一审查、提交、部署。
不要部署到工作站，不要改 Windows 网络/防火墙/Clash 设置。

## 新增/修改的接口约定（backend 实现，frontend 按此调用）

所有接口都要登录（沿用 `auth.current_user`）。时间一律 ISO 字符串（北京时间，无时区后缀，和现有接口一致）。

### 行情
- `GET /api/securities/{sym}/bars?freq=1d|1w|1M|5m&limit=` ：`1w`、`1M` 由服务端从日 K 聚合（周按自然周，月按自然月；open=首日开，close=末日收，high/low 取极值，volume 求和）。返回格式不变：`{symbol, freq, bars:[[ts,o,h,l,c,v],...]}`。`5m` 目前只有 A 股有数据，没有就返回空数组。
- `GET /api/watchlist/quotes` → `[{symbol, name, market, date, last, change_pct, open, high, low, volume, amount, spark:[最近 30 个收盘价]}]`。A 股盘中优先用最新 5 分钟线的收盘价作为 last（并基于上一交易日收盘算涨跌幅），否则用最新日 K。
- `GET /api/market/overview` → `{as_of, indices:[{symbol, name, region, last, change_pct, spark:[...]}]}`。指数至少：上证指数、深证成指、创业板指、沪深300、恒生指数、纳斯达克综合、标普500。数据怎么抓由 backend 决定（akshare 新浪指数接口等），worker 里加定时任务写库；抓不到的指数不返回，不要编造数据。
- `GET /api/market/movers?limit=10` → `{as_of, scope, gainers:[quote], losers:[quote]}`。scope 先做 `watchlist`（当前用户自选）；若能低成本拿到 A 股全市场快照，可加 `scope=cn`。

### 龙虎榜
- `GET /api/lhb/dates?limit=30` → `["2026-12-10", ...]`
- `GET /api/lhb?date=YYYY-MM-DD` → `[{symbol, name, reason, close, change_pct, net_buy, buy, sell, turnover_amount, url, extra}]`（字段从现有 lhb 文档的 extra 解析，缺的字段给 null）。不传 date 用最近一天。
- `GET /api/securities/{sym}/lhb?limit=20` → 同上结构，该股的上榜记录。

### 提醒与通知
- 规则：`{id, symbol, kind, threshold, enabled, note, created_at, last_triggered_at}`；
  kind ∈ `price_above`、`price_below`、`change_pct_above`、`change_pct_below`、`new_announcement`（threshold 为 null）。
- `GET /api/alerts`、`POST /api/alerts`（body 同规则，不含 id/时间）、`PATCH /api/alerts/{id}`、`DELETE /api/alerts/{id}`。
- `GET /api/notifications?unread_only=false&limit=50` → `[{id, alert_id, symbol, title, body, created_at, read}]`；`GET /api/notifications/unread_count` → `{count}`；`POST /api/notifications/read` body `{ids:[...]} 或 {all:true}`。
- 触发：worker 在分钟线、日 K、公告抓取之后评估规则；同一条价格类规则触发后，同一交易日不重复触发（用 last_triggered_at 判断）；公告类按“规则创建后出现的新公告”逐条通知。

### 接口细节补充（backend 实现时确定，2026-12-11）
- bars：`1w`/`1M` 每根的 ts 取**该周期最后一个交易日**；freq 不是 1d/1w/1M/5m 时返回 400。
- quotes 每项额外有 `ts`（最新一根 K 线的时间，盘中为 5 分钟线时间）；没有行情的自选股仍返回，行情字段为 null、spark 为 `[]`。
- movers：gainers 只含涨幅 >0、losers 只含 <0；`scope` 目前只支持 `watchlist`，其他值返回 400。
- overview：每个指数额外有 `date`（最新一根日 K 的日期）；`symbol` 为新浪代码：`sh000001`、`sz399001`、`sz399006`、`sh000300`、`HSI`、`.IXIC`、`.INX`。`as_of` 为最近一次成功写入指数数据的时间，无数据时为 null。
- 龙虎榜每行额外有 `date`；`url` 为空时由后端拼东财龙虎榜明细页链接；2026-12-11 之前抓的旧记录没有 name/turnover_amount（给 null，name 会尝试用证券表补）。`/api/lhb` 按净买额从大到小排序。
- alerts：PATCH 只改传了的字段；`new_announcement` 的 threshold 总是 null；价格类缺 threshold 返回 400；不是本人的规则返回 404。删除规则后其历史通知保留（alert_id 变 null）。
- `POST /api/notifications/read` 返回 `{updated: 被标记的条数}`；ids 和 all 都没给返回 400。

## 前端（frontend）
- 深色终端风整体重做；桌面和手机都要好看（响应式，手机底部 Tab 导航）。安卓 App 直接加载这套网页，所以手机布局就是 App 的界面。
- 页面：登录、市场总览（指数卡片 + 迷你走势、自选股行情表/热力图、涨跌榜、快讯滚动）、个股页（K 线 + 周期切换 + MA/EMA/BOLL 主图叠加 + VOL/MACD/KDJ/RSI 副图，资料/财务/AI 简报/龙虎榜页签，设置提醒入口）、龙虎榜页、提醒与通知中心、管理页。
- 技术指标在前端计算（纯函数，写单元测试或至少用已知数据核对）。
- 加 PWA 基础（manifest、图标、theme-color、safe-area），方便 App 外壳。

## 安卓（android）
- `mobile/`：Capacitor 工程。App 启动时让用户填服务器地址（记住，可在设置里改），然后 WebView 打开该地址，这样 cookie 登录和网页同源，不用改后端鉴权。
- 通知：App 在前台/恢复时轮询 `/api/notifications/unread_count` 和列表，用本地通知（@capacitor/local-notifications）弹出；不依赖 FCM（国内不可用）。
- 在 Windows 上构建 APK（Cage 内存 6G、磁盘紧，不适合装 Android SDK）。JDK、Android SDK 装到用户目录、不需要管理员、不改系统 PATH；工具放在 `C:/Users/you/Documents/Codex/projects/stock-intel-android/`。产出 debug APK 即可，写清楚构建和安装步骤。
