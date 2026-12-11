# 公网暴露：frp + 云服务器

链路：浏览器 → `https://域名`（VPS 上的 Caddy，自动 HTTPS）→ VPS `127.0.0.1:8600`（frps 映射）
→ frp 隧道 → 工作站 frpc → 工作站 `127.0.0.1:8600`（网站）。

工作站本身没有外网，所以 frpc 通过 Windows 上的隧道（`127.0.0.1:17897`，即 Windows 的 Clash HTTP 代理）去连 VPS。
**Windows 电脑必须开机，并保持 `stock-intel-tunnel` 计划任务在运行。**

上线前：
1. VPS 安全组只开放 80、443、7000 三个端口。8600 不要对外开放。
2. 生成一个长随机 token，同时填进 frps.toml 和 frpc.toml（不要提交到 git）。
3. 工作站的 `STOCK_INTEL_COOKIE_SECURE=true`，让登录 cookie 只走 HTTPS。
4. 把 SEC 要求的联系方式写进 `STOCK_INTEL_SEC_IDENTITY`（SEC 要求自动化访问声明身份和联系邮箱）。
