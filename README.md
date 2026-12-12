# stock-intel

股票走势与情报网站（A 股 / 港股 / 美股），只对受邀用户开放。

## 组成

| 部分 | 位置 | 说明 |
|---|---|---|
| 后端 API | `backend/stock_intel/api` | FastAPI；邀请制注册、服务端会话（HttpOnly cookie） |
| 采集进程 | `backend/stock_intel/jobs` | APScheduler 单进程，是唯一的定时写入方；每次抓取写入 `fetch_log` |
| 数据源适配 | `backend/stock_intel/sources` | AKShare（新浪行情、东财公告/新闻/研报/龙虎榜、巨潮、财联社）；SEC EDGAR 官方接口 |
| AI 简报 | `backend/stock_intel/brief.py` | 本地 Ollama 模型，只依据已抓取的数据，每条结论标注来源编号 |
| 前端 | `web/` | Vite + React + TradingView lightweight-charts，构建后由后端一并提供 |
| 部署 | `deploy/` | `run.sh`（启停与保活）、`remote-update.sh`（工作站上更新）、`frp/`（公网暴露模板） |

数据库默认用 SQLite（WAL 模式）；通过 `STOCK_INTEL_DATABASE_URL` 可以换成 PostgreSQL。

## 数据源与刷新频率（2026-12-10 实测，akshare 1.20.76）

| 情报 | 来源 | 刷新 |
|---|---|---|
| 日 K（前复权） | 新浪（A / 港 / 美） | 新加自选：1 分钟内回填全部历史；之后 A 股和港股 16:30、美股北京时间 06:00 增量更新 |
| A 股 5 分钟线 | 新浪 | 交易时段每 5 分钟 |
| 证券列表 | 新浪（A / 港）、SEC 代码表（美） | 每天 08:30 |
| A 股公告 | 东方财富（全市场） | 每 30 分钟 |
| 美股公告 | SEC EDGAR submissions | 每 2 小时 |
| 个股新闻 / 研报 | 东方财富 | 每 30 分钟 / 每天 19:00 |
| 财经快讯 | 财联社 | 每 5 分钟 |
| 龙虎榜 | 东方财富 | 交易日 18:30 |
| AI 简报 | 本地 qwen3.6:35b-a3b（MoE，约 22 GB） | 收盘后自动生成；页面上可手动重新生成（每只股票每小时一次） |

已知限制：
- 东方财富 push2 行情接口在 2026-12-10 限流了出口 IP，所以行情改用新浪；
- 北向资金的每日净买入自 2024-08-19 起不再公布；
- 研报只存标题、评级和 PDF 链接，不转载全文。

## 开发

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -e '.[dev]' && .venv/bin/pytest -q
cd web && npm install && npm run build      # 开发时用 npm run dev，/api 会代理到 127.0.0.1:8600
```

## 运维（工作站，用户 yxy）

```bash
P=/home/yxy/data/projects/stock-intel
$P/app/deploy/run.sh status|start|stop          # web + worker + llm；crontab 每 5 分钟跑一次 ensure
cd $P/app/backend && STOCK_INTEL_DATA_DIR=$P/data $P/env/venv/bin/python -m stock_intel.cli invite "给谁"
cd $P/app/backend && STOCK_INTEL_DATA_DIR=$P/data $P/env/venv/bin/python -m stock_intel.cli make-admin 用户名
```

从 Windows 部署：先把仓库镜像到 `Documents/Codex/CageArchives/stock-intel/repo`，再运行同目录下的 `windows/deploy.ps1`。

## 许可与声明 / License

© 2026 Kunyu Yang（杨昆谕）。**源码公开，但不是开源软件**：本项目按 [PolyForm Strict License 1.0.0](LICENSE) 授权。
你可以阅读代码，并为非商业目的（个人学习、研究、教学、业余使用）安装和使用；未经书面许可，不得修改、基于它开发其他软件，
或分发其任何部分（源码或安装包，改过或没改过）。贡献者可以为提交 pull request 而修改代码（见 [LICENSE](LICENSE)）。
其他用途请联系 kyyang26@m.fudan.edu.cn。

Source-available, not open source: licensed under the [PolyForm Strict License 1.0.0](LICENSE). You may read the code
and use the software for noncommercial purposes; you may not change it, build on it or redistribute it without
written permission.

- 行情、公告、新闻、研报标题等数据来自新浪财经、东方财富、巨潮资讯、财联社和美国 SEC，版权归原发布方；本项目只为个人使用抓取，研报只给链接不转载。
- 本软件只整理公开信息，所显示的任何内容（包括 AI 简报）都**不构成投资建议**，使用风险自负。
- 第三方组件及其许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
