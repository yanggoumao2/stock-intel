#!/usr/bin/env bash
# === Run as root ON the cloud server ===  Installs frps + Caddy as systemd services.
# Usage: bash server-setup.sh PUBLIC_IP
# Expects in /root/stock-intel-kit: frp_<v>_linux_amd64.tar.gz, caddy_<v>_linux_amd64.tar.gz, frp-token (mode 600).
# Public ports: 80/443 (Caddy, HTTPS with a Let's Encrypt IP certificate), 7000 (frp control, token + TLS).
# The site itself (frps remotePort 8600) listens on 127.0.0.1 only.
set -euo pipefail
IP=${1:?usage: server-setup.sh PUBLIC_IP}
K=/root/stock-intel-kit
TOKEN=$(tr -d '\r\n' < "$K/frp-token")
[ ${#TOKEN} -ge 32 ] || { echo "token missing or too short"; exit 1; }

mkdir -p /opt/frp /etc/frp /etc/caddy
tar -xzf "$K"/frp_*_linux_amd64.tar.gz -C /opt/frp --strip-components=1
tar -xzf "$K"/caddy_*_linux_amd64.tar.gz -C /usr/local/bin caddy
chmod 755 /opt/frp/frps /usr/local/bin/caddy

umask 077
cat > /etc/frp/frps.toml <<CONF
bindPort = 7000
proxyBindAddr = "127.0.0.1"
auth.method = "token"
auth.token = "$TOKEN"
transport.tls.force = true
log.to = "console"
CONF
umask 022

cat > /etc/caddy/Caddyfile <<CONF
# Access by IP until a domain is filed (备案). Let's Encrypt IP certificates are short-lived (~6 days);
# Caddy renews them automatically. If issuance ever fails, replace the tls block with: tls internal
https://$IP {
	tls {
		issuer acme {
			profile shortlived
		}
	}
	encode gzip
	reverse_proxy 127.0.0.1:8600 {
		# the site keys login throttling on this header; never trust a client-supplied one
		header_up CF-Connecting-IP {remote_host}
	}
}
CONF
/usr/local/bin/caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile

id caddy >/dev/null 2>&1 || useradd --system --home-dir /var/lib/caddy --create-home --shell /usr/sbin/nologin caddy

cat > /etc/systemd/system/frps.service <<'UNIT'
[Unit]
Description=frp server (stock-intel tunnel)
After=network-online.target
Wants=network-online.target
[Service]
ExecStart=/opt/frp/frps -c /etc/frp/frps.toml
Restart=always
RestartSec=5
User=frps
Group=frps
[Install]
WantedBy=multi-user.target
UNIT
id frps >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin frps
chown frps:frps /etc/frp/frps.toml && chmod 600 /etc/frp/frps.toml   # the token is readable by frps only

cat > /etc/systemd/system/caddy.service <<'UNIT'
[Unit]
Description=Caddy (stock-intel HTTPS)
After=network-online.target
Wants=network-online.target
[Service]
User=caddy
Group=caddy
ExecStart=/usr/local/bin/caddy run --environ --config /etc/caddy/Caddyfile --adapter caddyfile
ExecReload=/usr/local/bin/caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile --force
AmbientCapabilities=CAP_NET_BIND_SERVICE
Restart=always
RestartSec=5
LimitNOFILE=65536
[Install]
WantedBy=multi-user.target
UNIT

# host firewall, if one is active (the cloud console's security group/firewall must also allow these)
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  for p in 22 80 443 7000; do ufw allow $p/tcp; done
elif systemctl is-active --quiet firewalld; then
  for p in 22 80 443 7000; do firewall-cmd --permanent --add-port=$p/tcp; done; firewall-cmd --reload
fi

systemctl daemon-reload
systemctl enable --now frps caddy
systemctl restart frps caddy
sleep 3
systemctl --no-pager --lines=5 status frps caddy | grep -E "Active:|frps|caddy" | head -6
