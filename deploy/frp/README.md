# 公网访问：国内云服务器 + frp + Caddy（2026-12-11 更新）

链路：浏览器 → `https://服务器IP`（Caddy，Let's Encrypt IP 证书，约 6 天一换、自动续期）
→ 服务器 `127.0.0.1:8600`（frps 映射，不对外）→ frp 隧道（口令 + TLS）→ 工作站 frpc → 工作站网站。

工作站本身没有外网，frpc 经 Windows 上的隧道（`127.0.0.1:17897`，即 Windows 的 Clash）去连服务器。
**Windows 电脑必须开机，并保持 `stock-intel-tunnel` 计划任务在运行。**

- `server-setup.sh`：在服务器上以 root 运行，安装 frps、Caddy 两个 systemd 服务。
- 部署入口是 Windows 上的 `CageArchives/stock-intel/windows/deploy-aliyun.ps1 -Ip <公网IP>`：
  生成口令（只存在 Windows 用户目录 `.stock-intel/`）、上传并校验安装包、配置服务器、
  在工作站写 `frpc.toml`（600 权限）、打开 `STOCK_INTEL_COOKIE_SECURE`，最后检查 `https://IP/`。
- 云控制台安全组 / 防火墙放行 22、80、443、7000。8600 不要放行。
- 以后有了备案域名：把 Caddyfile 的 `https://IP` 换成域名、删掉 `tls { issuer acme { profile shortlived } }` 即可。
- 网站的登录限流按 `CF-Connecting-IP` 计，Caddy 会把它改写成真实来源 IP，客户端伪造无效。
- 手机配对码兑换的限流也按真实来源 IP 计：`STOCK_INTEL_CLIENT_IP_HEADER` 要和反代实际传的头一致（Caddy + frp 用默认值 `cf-connecting-ip` 即可；换成别的反代且传 `X-Forwarded-For` 时设为 `x-forwarded-for`）。不一致时所有人会被当成 127.0.0.1。
- 公网部署还要在 `config.env` 设 `STOCK_INTEL_PUBLIC_URLS=https://<IP或域名>`，“连接手机”页才会给出手机能用的地址。
