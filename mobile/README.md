# 股票情报 安卓 App（Capacitor 7 外壳）

App 本身不带业务界面：首次打开填服务器地址，之后 WebView 直接打开这个网站（同源，登录 cookie 照常用）。
所以网站前端（`web/`）更新后，App 不用重新安装，重新打开就是新界面。

## 结构

| 路径 | 作用 |
|---|---|
| `www/` | 打包进 APK 的两个本地页面：`index.html` 填服务器地址，`error.html` 连不上时显示（重试 / 修改地址） |
| `android/app/src/main/java/com/stockintel/app/MainActivity.java` | 读取保存的地址；有地址就把它设为 Capacitor 的 `server.url` 打开网站，没有就显示 `www/index.html` |
| `android/.../ServerConfigPlugin.java` | 原生插件 `ServerConfig`：`get / set / reset / reload`，地址存在 SharedPreferences，改完重建 Activity |
| `MainActivity.NativeShell` | 给本地报错页用的 JS 接口 `window.StockIntelShell`（报错页不经过 Capacitor 桥，拿不到插件） |
| `build-apk.ps1` / `probe.mjs` | Windows 构建脚本（按 Windows 工作副本的目录布局写的：`app/` 放本目录内容，`tools/` 放 JDK 和 SDK）；`probe.mjs` 用 DevTools 协议在 debug 包的 WebView 里执行一段 JS，用来自测 |
| `capacitor.config.json` | appId `com.stockintel.app`，名称“股票情报”，允许 http 明文（内网阶段需要） |

网站里与 App 相关的代码在 `web/src/lib/native.ts`：
- 检测到 `window.Capacitor.Plugins.LocalNotifications` 时，未读数变化就拉取未读通知，对没弹过的（按 id 记录）弹系统通知，点通知跳到对应股票或提醒页；
- “我的”页在 App 内多出“切换服务器”。

通知只在 App 打开或切回前台时检查（网页每 30 秒轮询未读数）。App 完全在后台时不会弹，因为没有用 FCM（国内不可用）。

## 构建（Windows）

工具都装在 `C:/Users/you/Documents/Codex/projects/stock-intel-android/tools/`（JDK 21、Android SDK 35、Gradle 缓存），不改系统 PATH：

```powershell
cd C:/Users/you/Documents/Codex/projects/stock-intel-android
powershell -ExecutionPolicy Bypass -File ./build-apk.ps1      # 产出 out/stock-intel-debug.apk
```

`build-apk.ps1` 会 `cap sync` 后用 Gradle（腾讯镜像下载 Gradle，阿里云 Maven 镜像）构建 debug APK。
Windows 上的工程是构建用的工作副本；本目录是源码（不含 node_modules、build 产物）。改了这里的文件要同步过去再构建。

## 安装与使用

1. 把 `stock-intel-debug.apk` 发到手机安装（需要允许“安装未知来源应用”）。debug 包用调试签名，不能上架。
2. 打开后填服务器地址：
   - 公网（以后配好 frp + 域名）：`https://你的域名`
   - 手机和 Windows 笔记本在同一 WLAN：目前网站只监听在 Windows 的 `127.0.0.1:8600`（SSH 隧道），手机访问不到；需要另外把端口暴露到局域网（会涉及 Windows 防火墙，需要 Kunyu 决定）。
   - MuMu 模拟器（同一台 Windows 上）：`http://10.0.2.2:8600` 之类的宿主机地址，视模拟器网络模式而定。
3. 登录后在“我的 → 切换服务器”可以改地址；连不上时会显示错误页，可重试或改地址。

## 已验证（2026-12-11，MuMu 模拟器 Android 12，debug 包）

- 首次打开显示服务器设置页；填 `http://127.0.0.1:8600`（`adb reverse` 到 Windows 本机的网站）后打开网站登录页；
- 填一个没人监听的地址时显示报错页，“修改地址”回到设置页，重新填对后能打开网站；
- 网站页面里 `window.Capacitor` 可用，插件有 ServerConfig、LocalNotifications，UA 带 `StockIntelApp/0.2`；
- 在网站页面里调用 LocalNotifications 发出的系统通知能在通知栏看到。

还没验证：真机安装；新版网站（v2）在 App 里的显示，以及“我的 → 切换服务器”和提醒自动弹通知的完整流程（工作站还没部署 v2）。

## 已知限制

- 后台推送：没有。只在 App 打开时弹通知。
- 安卓 15 起强制全屏绘制，这里在主题里关闭了（`windowOptOutEdgeToEdgeEnforcement`），状态栏为深色。
- 只构建了 debug 包；正式签名包需要生成签名密钥（密钥要妥善保存，不进 git）。
