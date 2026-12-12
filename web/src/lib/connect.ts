/** Pure helpers for the "connect phone" page: address classes, QR link, countdown. */

/** public: https on the open internet · private: https inside Tailscale / LAN · plain: unencrypted http */
export type AddrClass = "public" | "private" | "plain";
export type Addr = { url: string; host: string; cls: AddrClass };

const LOOPBACK = /^(localhost|127(?:\.\d{1,3}){3}|\[?::1\]?|0\.0\.0\.0)$/i;

function ipv4(host: string): number[] | null {
  const m = host.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (!m) return null;
  const p = m.slice(1).map(Number);
  return p.every((n) => n <= 255) ? p : null;
}

/** Private LAN ranges plus Tailscale's 100.64.0.0/10 and its *.ts.net names. */
export function isPrivateHost(host: string): boolean {
  const h = host.toLowerCase();
  if (h.endsWith(".ts.net") || h.endsWith(".local") || h.endsWith(".lan")) return true;
  const p = ipv4(h);
  if (!p) return false;
  const [a, b] = p;
  return a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) ||
    (a === 100 && b >= 64 && b <= 127) || (a === 169 && b === 254);
}

/** Normalised origin (+ optional base path, no trailing slash), or null for anything unusable. */
export function normalizeUrl(raw: string): string | null {
  let u: URL;
  try {
    u = new URL(raw.trim());
  } catch {
    return null;
  }
  if (u.protocol !== "https:" && u.protocol !== "http:") return null;
  if (u.username || u.password) return null;
  const path = u.pathname.replace(/\/+$/, "");
  return `${u.protocol}//${u.host}${path}`;
}

export function classify(url: string): Addr | null {
  const n = normalizeUrl(url);
  if (!n) return null;
  const u = new URL(n);
  const host = u.hostname.replace(/^\[|\]$/g, "");
  if (LOOPBACK.test(host) || LOOPBACK.test(u.hostname)) return null;
  const cls: AddrClass = u.protocol === "http:" ? "plain" : isPrivateHost(host) ? "private" : "public";
  return { url: n, host: u.host, cls };
}

const RANK: Record<AddrClass, number> = { public: 0, private: 1, plain: 2 };

/**
 * Candidate addresses a phone could use: the server's configured public URLs, then the page's
 * own origin; loopback dropped, duplicates removed, sorted public → private → plain
 * (configured order kept inside each class). The first entry is the default choice.
 */
export function candidateAddrs(publicUrls: string[] | undefined, origin: string): Addr[] {
  const out: Addr[] = [];
  for (const raw of [...(publicUrls ?? []), origin]) {
    const a = raw ? classify(raw) : null;
    if (a && !out.some((x) => x.url === a.url)) out.push(a);
  }
  return out.map((a, i) => ({ a, i })).sort((x, y) => RANK[x.a.cls] - RANK[y.a.cls] || x.i - y.i).map((x) => x.a);
}

export const ADDR_TEXT: Record<AddrClass, { mark: string; tone: "ok" | "info" | "warn"; hint: string }> = {
  public: { mark: "✓", tone: "ok", hint: "任何能上网的手机都可以" },
  private: { mark: "ⓘ", tone: "info", hint: "仅限你 Tailscale 里的手机，或同一 WiFi 的手机" },
  plain: { mark: "⚠", tone: "warn", hint: "明文连接，密码可能被看到" },
};

/** One-time codes are only ever offered for https addresses. */
export const canCarryCode = (a: Addr | undefined) => Boolean(a && a.cls !== "plain");

/** The QR content: `<base>/pair`, with the one-time code in the #fragment (never sent to servers or logs). */
export function pairLink(base: string, code?: string | null): string {
  return `${base.replace(/\/+$/, "")}/pair${code ? `#c=${encodeURIComponent(code)}` : ""}`;
}

/** Server timestamps are naive UTC ("2026-12-11T08:00:00"); treat a missing zone as UTC. */
export function parseServerTime(s: string): number {
  const iso = /[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`;
  return Date.parse(iso);
}

/** Whole seconds left (never negative). */
export const secondsLeft = (expiresAtMs: number, nowMs: number) => Math.max(0, Math.ceil((expiresAtMs - nowMs) / 1000));

/** 292 → "4:52" */
export function fmtCountdown(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** "最近活跃 3 分钟前" style relative time, from naive-UTC server timestamps. */
export function ago(iso: string | null | undefined, nowMs = Date.now()): string {
  if (!iso) return "";
  const t = parseServerTime(iso);
  if (!Number.isFinite(t)) return "";
  const m = Math.floor((nowMs - t) / 60000);
  if (m < 1) return "刚刚";
  if (m < 60) return `${m} 分钟前`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} 小时前`;
  const d = Math.floor(h / 24);
  return d < 30 ? `${d} 天前` : new Date(t).toLocaleDateString("zh-CN");
}
