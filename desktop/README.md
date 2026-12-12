# 股票情报 · Windows 电脑版（Electron 外壳）

电脑版是一个外壳：窗口直接打开你填写的服务器网站，另加托盘、后台系统通知、开机自启、新版提示。
定稿与分工见 `docs/desktop-plan.md`；发版步骤见 `docs/release-checklist.md`。

## 目录
| 路径 | 内容 | 负责 |
|---|---|---|
| `src/` | 主进程、preload、本地页（setup / error） | desktop |
| `package.json`、`package-lock.json` | Electron、electron-builder 精确版本；版本号的唯一来源 | desktop |
| `test/` | node:test 单测（`npm test`，Cage 里也能跑） | desktop |
| `electron-builder.yml` | 打包配置：NSIS 一键安装、装到用户目录、x64、不签名 | release |
| `build-desktop.ps1` | Windows 构建脚本 | release |
| `assets/` | 运行时图标（由 `scripts/make-icons.py` 从 `build/` 生成） | desktop |
| `build/` | 打包图标：`icon.svg`（源）、`icon.ico`、`icon.png`、`tray*.png`；`make-icons.py` 生成 | release（源图以 visual 的 `shell-ui/icon.svg` 为准） |

本地页样式 `shell-ui.css` 的唯一源在仓库根 `shell-ui/`，构建时复制到 `src/pages/`，不要在 `desktop/` 里改它。

## 安装包是什么样
- 文件名 `StockIntel-Setup-<版本>.exe`，只有 Windows 10/11 x64。
- NSIS 一键安装：不问路径，装到 `%LOCALAPPDATA%\Programs\股票情报\`（程序文件 `StockIntel.exe`），**不弹管理员授权**，装完自动打开。
- 建桌面和开始菜单快捷方式“股票情报”；卸载在“设置 → 应用”。用户数据（服务器地址、窗口位置）在 `%APPDATA%\股票情报\`，卸载和覆盖安装都保留。
- **不签名**：接收者第一次运行会看到 SmartScreen 蓝框，点“更多信息 → 仍要运行”。
- 托盘、窗口和任务栏红点图标打进 asar 的 `assets/`，主进程从那里读。`assets/` 由 desktop 的 `scripts/make-icons.py` 生成：先跑 `build/make-icons.py`，再把 `icon.png`、`tray*.png` 复制过去并补 `overlay-dot(@2x).png`。系统通知图标需要真实文件路径，打包后读 `process.resourcesPath/icon.png`（`extraResources` 从 `build/icon.png` 放入）。改了 `build/` 的图标后要再跑一次 `python3 desktop/scripts/make-icons.py`。

## 在 Windows 上构建
工作副本：`C:\Users\you\Documents\Codex\projects\stock-intel-desktop-win\`

```
stock-intel-desktop-win\
  build-desktop.ps1     # 与仓库 desktop/build-desktop.ps1 同一份
  repo\desktop\  repo\shell-ui\   # 从仓库同步来的源
  app\                  # 构建目录（脚本从 repo\desktop 镜像，保留 node_modules）
  tools\cache\          # npm / Electron / electron-builder 缓存
  out\                  # StockIntel-Setup-<版本>.exe 和 SHA256SUMS.txt
```

1. 同步源（在 Cage 里，仓库根目录执行）：
   ```bash
   W=/c/Users/you/Documents/Codex/projects/stock-intel-desktop-win
   rsync -a --delete --exclude node_modules --exclude out desktop shell-ui $W/repo/
   cp desktop/build-desktop.ps1 $W/
   ```
2. 构建（Windows PowerShell，耗时几分钟，首次要下载 Electron 约 100 MB）：
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File C:/Users/you/Documents/Codex/projects/stock-intel-desktop-win/build-desktop.ps1
   ```
   - 正式构建要求有 `package-lock.json`，用 `npm ci`。
   - `-Smoke`：冒烟用；缺 `src/main.js` 时在 `app/` 里放一个占位窗口，缺锁文件时用 `npm install`，缺 `shell-ui.css` 只警告。
   - `-SkipInstall`：依赖没变时跳过 `npm ci`。
   - `-Repo <路径>`：换源目录（例如 Windows 上另有 git 检出）。
3. 结果：最后几行打印安装包路径、体积、SHA-256；`out\SHA256SUMS.txt` 是 `sha256sum -c` 兼容格式，包含 `out\` 里所有 exe 和 apk。

脚本做的事：设 npmmirror 镜像（npm、Electron、electron-builder 二进制）和本目录缓存 → robocopy 同步 → 复制 `shell-ui.css` → `npm ci` → `electron-builder --win nsis --x64 --publish never` → 复制产物、算 SHA-256。
只在本目录装东西，不装全局、不改系统设置、防火墙或 Defender。

### 已知问题
- **winCodeSign 符号链接**：旧版 electron-builder 在 Windows 解压 winCodeSign-2.6.0.7z（内含 macOS 符号链接）时，没开开发者模式会报“客户端没有所需的特权”。实测 electron-builder 26.18.0 不签名时**根本不下载 winCodeSign**，exe 的图标和版本信息由内置的 JS 资源编辑写入（2026-12-11 构建：exe 图标正确、版本 0.1.0、ProductName 股票情报）。将来若要签名或升级后又出现该错误，可在 yml 加 `toolsets: { winCodeSign: "1.1.0" }`（zip 包、无符号链接，npmmirror 有）。
- 首次构建要下载：Electron（约 110 MB）、7zip、nsis-3.0.4.1、nsis-resources-3.4.1，都走 npmmirror，缓存在 `tools/cache/electron-builder/`。NSIS 压缩阶段较慢，整次构建约 5–7 分钟。
- 不签名不会让构建失败：没有配置任何证书，且设了 `CSC_IDENTITY_AUTO_DISCOVERY=false`。
- PowerShell 5.1 按 GBK 读无 BOM 的脚本：`build-desktop.ps1` 保存为 **UTF-8 带 BOM**，编辑时保持。

## 图标
`python3 desktop/build/make-icons.py`（只需 Pillow）生成全部图标。规格（r2-visual 第一节第 6 点）：深色 `#0a0d1a` 切角方块、`#2a3352` 边、青色 `#22e4f5` 上升折线、品红 `#ff3dbb` 终点；托盘版去掉品红点和底边线；未读版右上角红点 `#ff4d5e`（16px 图直径 6px、32px 图直径 10px，1px 深色描边）。
visual 的 `shell-ui/icon.svg` 定稿后，把它的几何搬进 `make-icons.py` 重新生成，保证网页、安卓、电脑同一个图形。
