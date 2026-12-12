# 构建“股票情报”Windows 安装包（NSIS，x64，不签名）
# 只在本工作副本里装依赖和缓存，不装全局、不改系统设置。
#
# 目录（$root = 本脚本所在目录，通常是 C:/Users/you/Documents/Codex/projects/stock-intel-desktop-win）
#   repo/desktop, repo/shell-ui   从仓库同步来的源（Cage 里用 rsync 推过来，见 desktop/README.md）
#   app/                          实际构建目录（由脚本从 repo/desktop 镜像）
#   tools/cache/                  npm、Electron、electron-builder 缓存
#   out/                          最终安装包和 SHA256SUMS.txt
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File build-desktop.ps1            # 正式构建（要求有 package-lock.json，用 npm ci）
#   powershell -ExecutionPolicy Bypass -File build-desktop.ps1 -Smoke     # 冒烟：缺 main.js 时放占位，缺锁文件时 npm install
#   -Repo <路径>  指定源目录（默认 $root/repo），例如 Windows 上另有一份 git 检出
#   -SkipInstall  跳过 npm ci（依赖没变时节省时间）
param(
    [string]$Repo = '',
    [switch]$Smoke,
    [switch]$SkipInstall
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Repo) { $Repo = Join-Path $root 'repo' }
$app = Join-Path $root 'app'
$cache = Join-Path $root 'tools/cache'
$out = Join-Path $root 'out'

function Step($msg) { Write-Host "==> $msg" }

# 1. 镜像与缓存（只对本进程生效）
$env:npm_config_registry = 'https://registry.npmmirror.com'
$env:npm_config_cache = Join-Path $cache 'npm'
$env:npm_config_fund = 'false'
$env:npm_config_audit = 'false'
$env:npm_config_update_notifier = 'false'
$env:ELECTRON_MIRROR = 'https://npmmirror.com/mirrors/electron/'
$env:ELECTRON_BUILDER_BINARIES_MIRROR = 'https://npmmirror.com/mirrors/electron-builder-binaries/'
$env:ELECTRON_CACHE = Join-Path $cache 'electron'
$env:ELECTRON_BUILDER_CACHE = Join-Path $cache 'electron-builder'
$env:CSC_IDENTITY_AUTO_DISCOVERY = 'false'   # 不找证书、不签名
foreach ($d in @($env:npm_config_cache, $env:ELECTRON_CACHE, $env:ELECTRON_BUILDER_CACHE, $out)) {
    New-Item -ItemType Directory -Force $d | Out-Null
}

# 2. 同步源码：repo/desktop -> app（保留 app/node_modules 和 app/out）
Step "sync $Repo/desktop -> $app"
if (-not (Test-Path (Join-Path $Repo 'desktop/package.json'))) { throw "missing $Repo/desktop/package.json" }
robocopy (Join-Path $Repo 'desktop') $app /MIR /XD node_modules out /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy failed: $LASTEXITCODE" }

# 3. 共用外壳样式 shell-ui.css -> 本地页目录
$css = Join-Path $Repo 'shell-ui/shell-ui.css'
$pages = Join-Path $app 'src/pages'
New-Item -ItemType Directory -Force $pages | Out-Null
if (Test-Path $css) {
    Copy-Item $css (Join-Path $pages 'shell-ui.css') -Force
} elseif ($Smoke) {
    Write-Warning "shell-ui.css not found ($css); smoke build continues without it"
} else {
    throw "missing $css"
}

# 4. 冒烟：没有主进程时放一个占位 main.js（只写进 app/，不碰仓库）
if ($Smoke -and -not (Test-Path (Join-Path $app 'src/main.js'))) {
    Step 'smoke: writing placeholder src/main.js'
    @'
const { app, BrowserWindow } = require('electron');
app.whenReady().then(() => {
  const w = new BrowserWindow({ width: 640, height: 400 });
  w.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent('<h1>smoke build</h1>'));
});
app.on('window-all-closed', () => app.quit());
'@ | Set-Content -Encoding utf8 (Join-Path $app 'src/main.js')
}

# 5. 安装依赖
Set-Location $app
$lock = Join-Path $app 'package-lock.json'
if (-not $SkipInstall) {
    if (Test-Path $lock) {
        Step 'npm ci'
        npm.cmd ci --no-audit --no-fund
    } elseif ($Smoke) {
        Step 'smoke: no package-lock.json, npm install'
        npm.cmd install --no-audit --no-fund
    } else {
        throw 'missing desktop/package-lock.json (formal builds use npm ci)'
    }
    if ($LASTEXITCODE -ne 0) { throw "npm install failed: $LASTEXITCODE" }
}

# 6. winCodeSign：electron-builder 26.18 不签名时不下载它，exe 图标和版本信息由内置 JS 写入；
#    旧版 winCodeSign-2.6.0.7z 的符号链接解压问题若再出现，见 README“已知问题”。

# 7. 打包
Step 'electron-builder --win nsis --x64'
$appOut = Join-Path $app 'out'
if (Test-Path $appOut) { Remove-Item -Recurse -Force $appOut }
npx.cmd --no-install electron-builder --win nsis --x64 --publish never
if ($LASTEXITCODE -ne 0) { throw "electron-builder failed: $LASTEXITCODE" }

# 8. 收集产物与 SHA-256
$version = (Get-Content (Join-Path $app 'package.json') -Raw -Encoding UTF8 | ConvertFrom-Json).version
$name = "StockIntel-Setup-$version.exe"
$exe = Join-Path $appOut $name
if (-not (Test-Path $exe)) { throw "installer not found: $exe" }
Copy-Item $exe (Join-Path $out $name) -Force
$sums = Join-Path $out 'SHA256SUMS.txt'
$lines = Get-ChildItem $out -File | Where-Object { $_.Extension -in '.exe', '.apk' } | Sort-Object Name | ForEach-Object {
    '{0}  {1}' -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name
}
[IO.File]::WriteAllLines($sums, [string[]]$lines)   # sha256sum 兼容格式，UTF-8 无 BOM、LF 由读取端无所谓
$f = Get-Item (Join-Path $out $name)
$h = (Get-FileHash $f.FullName -Algorithm SHA256).Hash.ToLower()
Write-Host ("installer: {0}`nsize: {1:N1} MB ({2} bytes)`nsha256: {3}`nsums: {4}" -f $f.FullName, ($f.Length / 1MB), $f.Length, $h, $sums)
