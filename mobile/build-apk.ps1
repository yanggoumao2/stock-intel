# 构建股票情报 debug APK（只用本目录 tools 下的 JDK 21 和 Android SDK，不改系统设置）
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:JAVA_HOME = "$root/tools/jdk21"
$env:ANDROID_HOME = "$root/tools/android-sdk"
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$env:GRADLE_USER_HOME = "$root/tools/gradle-home"
$env:Path = "$env:JAVA_HOME/bin;$env:Path"
Set-Location "$root/app"
npx.cmd cap sync android
Set-Location "$root/app/android"
"sdk.dir=$($env:ANDROID_HOME -replace '\\','/')" | Set-Content -Encoding ascii local.properties
./gradlew.bat assembleDebug --no-daemon
if ($LASTEXITCODE -ne 0) { throw "gradle failed: $LASTEXITCODE" }
New-Item -ItemType Directory -Force "$root/out" | Out-Null
$apk = "$root/out/stock-intel-debug.apk"
Copy-Item "$root/app/android/app/build/outputs/apk/debug/app-debug.apk" $apk -Force
Get-Item $apk | Select-Object FullName, Length
