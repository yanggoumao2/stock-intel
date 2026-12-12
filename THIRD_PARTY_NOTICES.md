# Third-party notices

Stock Intel's own code is source-available under the PolyForm Strict License 1.0.0 (see [LICENSE](LICENSE)).
It uses the following components, which stay under their own licenses.

## Web front end (bundled into the site, the desktop app and the Android app)

| Component | License |
|---|---|
| React, React DOM 18.3.1 | MIT — © Meta Platforms, Inc. and affiliates |
| React Router 6.28.0 | MIT — © Remix Software Inc. |
| TradingView Lightweight Charts 4.2.3 | Apache-2.0 — © TradingView, Inc. The chart shows the TradingView attribution link as the license requires. |
| node-qrcode 1.5.4 | MIT — © Ryan Day |

## Desktop app (Windows installer)

| Component | License |
|---|---|
| Electron 44.12.2 (includes Chromium and Node.js) | MIT — © Electron contributors; Chromium and Node.js components under their own licenses, shipped as `LICENSES.chromium.html` in the app folder |
| electron-builder 26.18.0, NSIS (build time) | MIT; NSIS under the zlib/libpng license |

## Android app

| Component | License |
|---|---|
| Capacitor 7 (core, Android, Local Notifications) | MIT — © Ionic |
| AndroidX libraries | Apache-2.0 |

## Server (installed at build or run time)

| Component | License |
|---|---|
| FastAPI, Uvicorn, SQLAlchemy, Pydantic Settings, argon2-cffi, pandas, requests, APScheduler | MIT / BSD / Apache-2.0 |
| AKShare (data source adapters) | MIT |
| Ollama (local model runner) | MIT |
| Qwen3 model weights (AI brief, downloaded separately, not in this repository) | Apache-2.0 — © Alibaba Cloud |

## Data

Quotes, announcements, news, research titles and filings come from Sina Finance, East Money, CNINFO, Cailian Press
and the U.S. SEC (EDGAR). They belong to their publishers and are fetched for personal use under those sites'
terms; research reports are linked, not copied.
