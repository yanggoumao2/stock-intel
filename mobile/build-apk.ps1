# 构建股票情报 debug APK（只用本目录 tools 下的 JDK 21 和 Android SDK，不改系统设置）
# 正式签名包：-Release（需要 keystore.properties，见 android/app/build.gradle 顶部说明）
param(
  [string]$ShellUiCss = '',   # 仓库根 shell-ui/shell-ui.css 的路径；不填则按下面顺序找
  [switch]$Release
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

# 共用外壳样式：构建前复制进 www/（www/shell-ui.css 不进 git）
$cssCandidates = @($ShellUiCss, $env:STOCKINTEL_SHELL_UI_CSS, "$root/shell-ui/shell-ui.css", "$root/../shell-ui/shell-ui.css") | Where-Object { $_ }
$css = $cssCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $css) { throw "找不到 shell-ui.css（试过：$($cssCandidates -join '; ')）。请用 -ShellUiCss 指定仓库根 shell-ui/shell-ui.css" }
Copy-Item $css "$root/app/www/shell-ui.css" -Force
"shell-ui.css <- $css"
$env:JAVA_HOME = "$root/tools/jdk21"
$env:ANDROID_HOME = "$root/tools/android-sdk"
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$env:GRADLE_USER_HOME = "$root/tools/gradle-home"
$env:Path = "$env:JAVA_HOME/bin;$env:Path"
Set-Location "$root/app"
npx.cmd cap sync android
Set-Location "$root/app/android"
"sdk.dir=$($env:ANDROID_HOME -replace '\\','/')" | Set-Content -Encoding ascii local.properties
$variant = if ($Release) { 'release' } else { 'debug' }
$task = if ($Release) { 'assembleRelease' } else { 'assembleDebug' }
./gradlew.bat $task --no-daemon
if ($LASTEXITCODE -ne 0) { throw "gradle failed: $LASTEXITCODE" }
New-Item -ItemType Directory -Force "$root/out" | Out-Null
$apk = "$root/out/stock-intel-$variant.apk"
Copy-Item "$root/app/android/app/build/outputs/apk/$variant/app-$variant.apk" $apk -Force
Get-Item $apk | Select-Object FullName, Length
(Get-FileHash $apk -Algorithm SHA256).Hash.ToLower()
