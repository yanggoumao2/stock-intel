"use strict";
/**
 * Which server addresses the shell accepts (decided 2026-12-11): https anywhere; plain http
 * only for this machine, private LAN ranges and Tailscale's 100.64.0.0/10, shown with a
 * warning. Only the origin is kept: the site is always served from the root.
 */

function ipv4(host) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
  if (!m) return null;
  const n = m.slice(1).map(Number);
  return n.every((x) => x <= 255) ? n : null;
}

/** True for loopback, RFC 1918 private, link-local and Tailscale CGNAT addresses. */
function isPrivateHost(hostname) {
  const host = hostname.toLowerCase().replace(/^\[|\]$/g, "");
  if (host === "localhost" || host === "::1") return true;
  const ip = ipv4(host);
  if (!ip) return false;
  const [a, b] = ip;
  return a === 127 || a === 10 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31)
    || (a === 169 && b === 254) || (a === 100 && b >= 64 && b <= 127);
}

/**
 * Normalise what the user typed. Returns { ok: true, origin, insecure } or { ok: false, error }.
 * A missing scheme becomes http:// for private hosts and https:// otherwise.
 */
function checkServerUrl(raw) {
  let s = String(raw || "").trim();
  if (!s) return { ok: false, error: "请填写服务器地址" };
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(s)) {
    let host = "";
    try { host = new URL("http://" + s).hostname; } catch { /* handled below */ }
    s = (host && isPrivateHost(host) ? "http://" : "https://") + s;
  }
  let u;
  try { u = new URL(s); } catch { return { ok: false, error: "地址格式不对，应类似 https://example.com 或 http://127.0.0.1:8600" }; }
  if (u.protocol !== "http:" && u.protocol !== "https:") return { ok: false, error: "地址必须以 http:// 或 https:// 开头" };
  if (u.username || u.password) return { ok: false, error: "地址里不能带用户名或密码" };
  if (!u.hostname) return { ok: false, error: "地址里缺少主机名" };
  if (u.protocol === "http:" && !isPrivateHost(u.hostname)) {
    return { ok: false, error: "公网地址必须用 https://（http 只允许本机、家里局域网或 Tailscale 地址）" };
  }
  return { ok: true, origin: u.origin, insecure: u.protocol === "http:" };
}

/** Same origin as the configured server (scheme, host and port all equal). */
function sameOrigin(url, origin) {
  try { return new URL(url).origin === origin; } catch { return false; }
}

/** /api/me as an old 股票情报 server answers it: 200 {username} or 401 {detail: "未登录"}. */
function isLegacyMe(r) {
  if (!r || !r.body || typeof r.body !== "object") return false;
  if (r.status === 200) return typeof r.body.username === "string";
  return r.status === 401 && r.body.detail === "未登录";
}

module.exports = { isPrivateHost, checkServerUrl, sameOrigin, isLegacyMe };
