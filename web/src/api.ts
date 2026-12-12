import { conditionText } from "./lib/alertInput";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* not json */
    }
    throw new ApiError(r.status, msg);
  }
  if (r.status === 204) return undefined as T;
  const text = await r.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export type Me = { username: string; is_admin: boolean };
export type SecurityHit = { symbol: string; name: string; market: string };
export type Quote = {
  date: string; close: number; open: number; high: number; low: number;
  volume: number | null; amount: number | null; change_pct: number | null;
};
export type SecurityInfo = { symbol: string; market: string; name: string; currency: string; quote: Quote | null };
export type Bars = { symbol: string; freq: string; bars: [string, number, number, number, number, number | null][] };
export type Doc = {
  kind: string; source: string; title: string; url: string; published_at: string | null;
  extra: Record<string, unknown>; symbol?: string | null;
};
export type FinTable = { span: string; title: string; periods: string[]; rows: { metric: string; label: string; values: string[] }[] };
export type Fundamentals = { summary: string[]; tables: FinTable[]; source: string };
export type WatchRow = { symbol: string; name: string };
export type FetchRow = { job: string; source: string; started_at: string; seconds: number; ok: boolean; rows: number; error: string };
export type WatchQuote = {
  symbol: string; name: string; market: string; date: string | null; last: number | null; change_pct: number | null;
  open: number | null; high: number | null; low: number | null; volume: number | null; amount: number | null; spark: number[];
};
export type IndexQuote = { symbol: string; name: string; region: string; last: number | null; change_pct: number | null; spark: number[] };
export type Overview = { as_of: string | null; indices: IndexQuote[] };
export type Movers = { as_of: string | null; scope: string; gainers: WatchQuote[]; losers: WatchQuote[] };
export type LhbRow = {
  symbol: string; name: string | null; reason: string | null; close: number | null; change_pct: number | null;
  net_buy: number | null; buy: number | null; sell: number | null; turnover_amount: number | null;
  url: string | null; extra: Record<string, unknown> | null; date?: string | null;
};
export type AlertKind = "price_above" | "price_below" | "change_pct_above" | "change_pct_below" | "new_announcement"
  | "macd_green_shrink" | "macd_red_shrink" | "macd_red_long" | "activity_up";
export type AlertRule = {
  id: number; symbol: string; kind: AlertKind; threshold: number | null; enabled: boolean; note: string;
  created_at: string; last_triggered_at: string | null;
};
export type AlertIn = { symbol: string; kind: AlertKind; threshold: number | null; enabled: boolean; note: string };
export type Notice = { id: number; alert_id: number | null; symbol: string | null; title: string; body: string; created_at: string; read: boolean };

export type AppInfo = {
  app: string; name?: string; server_version?: string;
  apk?: { version: string; url: string; file?: string; size?: number; sha256?: string; cert_fp?: string } | null;
  desktop?: { version: string; url: string; file?: string; size?: number; sha256?: string } | null;
  /** only present when signed in */
  public_urls?: string[];
  pair_minutes?: number;
};
export type DeviceKind = "web" | "android" | "desktop";
/** New endpoints send UTC times with a Z suffix. */
export type LoginDevice = {
  id: number; kind: DeviceKind; name: string; via: "password" | "register" | "pair" | "unknown";
  created_at: string; last_seen_at: string; current: boolean;
};
export type PairStatus = "pending" | "used" | "expired" | "cancelled" | "revoked";
export type PairState = { id: number; status: PairStatus; expires_at: string; used_at: string | null; device: string };
export type PairCreated = PairState & { code: string; link: string };
export type AdminUser = {
  id: number; username: string; is_admin: boolean; created_at: string | null; disabled: boolean;
  sessions: number; last_seen_at: string | null;
};
export type AdminInvite = {
  id: number; note: string; expires_at: string | null; used_at: string | null; used_by: string | null;
  status: "open" | "used" | "expired";
};

export const api = {
  me: () => req<Me>("GET", "/api/me"),
  login: (username: string, password: string) => req<Me>("POST", "/api/auth/login", { username, password }),
  register: (invite_code: string, username: string, password: string) =>
    req<Me>("POST", "/api/auth/register", { invite_code, username, password }),
  logout: () => req("POST", "/api/auth/logout"),
  search: (q: string) => req<SecurityHit[]>("GET", `/api/securities/search?q=${encodeURIComponent(q)}`),
  security: (s: string) => req<SecurityInfo>("GET", `/api/securities/${encodeURIComponent(s)}`),
  bars: (s: string, freq: string, limit = 2000) =>
    req<Bars>("GET", `/api/securities/${encodeURIComponent(s)}/bars?freq=${freq}&limit=${limit}`),
  docs: (s: string, kind?: string) =>
    req<Doc[]>("GET", `/api/securities/${encodeURIComponent(s)}/documents${kind ? `?kind=${kind}` : ""}`),
  fundamentals: (s: string) => req<Fundamentals>("GET", `/api/securities/${encodeURIComponent(s)}/fundamentals`),
  technicals: (s: string) => req<unknown>("GET", `/api/securities/${encodeURIComponent(s)}/technicals`),
  regenerateBrief: (s: string) => req<Doc>("POST", `/api/securities/${encodeURIComponent(s)}/brief`),
  feed: (kind: "flash" | "lhb") => req<Doc[]>("GET", `/api/feed?kind=${kind}`),
  watchlist: () => req<WatchRow[]>("GET", "/api/watchlist"),
  watch: (s: string) => req<{ symbol: string }>("PUT", `/api/watchlist/${encodeURIComponent(s)}`),
  unwatch: (s: string) => req("DELETE", `/api/watchlist/${encodeURIComponent(s)}`),
  invite: (note: string) => req<{ code: string }>("POST", `/api/admin/invites?note=${encodeURIComponent(note)}`),
  fetchLog: () => req<FetchRow[]>("GET", "/api/admin/fetch-log"),
  watchQuotes: () => req<WatchQuote[]>("GET", "/api/watchlist/quotes"),
  overview: () => req<Overview>("GET", "/api/market/overview"),
  movers: (limit = 10) => req<Movers>("GET", `/api/market/movers?limit=${limit}`),
  lhbDates: (limit = 30) => req<string[]>("GET", `/api/lhb/dates?limit=${limit}`),
  lhb: (date?: string) => req<LhbRow[]>("GET", `/api/lhb${date ? `?date=${date}` : ""}`),
  stockLhb: (s: string, limit = 20) => req<LhbRow[]>("GET", `/api/securities/${encodeURIComponent(s)}/lhb?limit=${limit}`),
  alerts: () => req<AlertRule[]>("GET", "/api/alerts"),
  createAlert: (a: AlertIn) => req<AlertRule>("POST", "/api/alerts", a),
  updateAlert: (id: number, a: Partial<AlertIn>) => req<AlertRule>("PATCH", `/api/alerts/${id}`, a),
  deleteAlert: (id: number) => req("DELETE", `/api/alerts/${id}`),
  notifications: (unreadOnly = false, limit = 50) =>
    req<Notice[]>("GET", `/api/notifications?unread_only=${unreadOnly}&limit=${limit}`),
  unreadCount: () => req<{ count: number }>("GET", "/api/notifications/unread_count"),
  appInfo: () => req<AppInfo>("GET", "/api/app/info"),
  /** `url` = the address the phone will open; non-https → 400, no code issued */
  createPair: (url: string) => req<PairCreated>("POST", "/api/pair", { url }),
  pairState: (id: number) => req<PairState>("GET", `/api/pair/${id}`),
  revokePair: (id: number) => req("DELETE", `/api/pair/${id}/session`),
  sessions: () => req<LoginDevice[]>("GET", "/api/sessions"),
  endSession: (id: number) => req("DELETE", `/api/sessions/${id}`),
  endOtherSessions: () => req<{ ended: number }>("POST", "/api/sessions/revoke-others"),
  changePassword: (old_password: string, new_password: string) =>
    req("POST", "/api/auth/password", { old_password, new_password }),
  adminUsers: () => req<AdminUser[]>("GET", "/api/admin/users"),
  setUserDisabled: (id: number, disabled: boolean) => req("POST", `/api/admin/users/${id}/${disabled ? "disable" : "enable"}`),
  adminInvites: () => req<AdminInvite[]>("GET", "/api/admin/invites"),
  revokeInvite: (id: number) => req("DELETE", `/api/admin/invites/${id}`),
  markRead: (ids: number[] | "all") => req("POST", "/api/notifications/read", ids === "all" ? { all: true } : { ids }),
};

export const ALERT_KINDS: { kind: AlertKind; label: string; unit: string }[] = [
  { kind: "price_above", label: "价格涨到", unit: "" },
  { kind: "price_below", label: "价格跌到", unit: "" },
  { kind: "change_pct_above", label: "当天涨幅超过", unit: "%" },
  { kind: "change_pct_below", label: "当天跌幅超过", unit: "%" },
  { kind: "new_announcement", label: "有新公告", unit: "" },
  { kind: "macd_green_shrink", label: "MACD 绿柱开始缩短", unit: "" },
  { kind: "macd_red_shrink", label: "MACD 红柱开始缩短", unit: "" },
  { kind: "macd_red_long", label: "MACD 红柱已连续较长", unit: "" },
  { kind: "activity_up", label: "振幅和成交量同时放大", unit: "" },
];

/** Kinds checked once per trading day after the daily bars arrive; they take no number from the user. */
export const RULE_KINDS: AlertKind[] = ["macd_green_shrink", "macd_red_shrink", "macd_red_long", "activity_up"];
export const needsThreshold = (k: AlertKind) => k !== "new_announcement" && !RULE_KINDS.includes(k);

export function alertText(a: { kind: AlertKind; threshold: number | null }): string {
  return conditionText(a.kind, a.threshold);
}

export function fmtPct(n: number | null | undefined, digits = 2): string {
  if (n == null) return "—";
  return (n > 0 ? "+" : "") + n.toFixed(digits) + "%";
}

export function dir(n: number | null | undefined): "up" | "down" | "flat" {
  return n == null || n === 0 ? "flat" : n > 0 ? "up" : "down";
}

export function fmtPrice(n: number | null | undefined): string {
  if (n == null) return "—";
  return n.toFixed(Math.abs(n) >= 1000 ? 2 : Math.abs(n) < 1 ? 3 : 2);
}

export function fmtTime(s: string | null | undefined): string {
  if (!s) return "";
  return s.replace("T", " ").slice(0, 16).replace(" 00:00", "");
}

export function fmtNum(n: number | null | undefined, digits = 2): string {
  if (n == null) return "—";
  const a = Math.abs(n);
  if (a >= 1e12) return (n / 1e12).toFixed(2) + "万亿";
  if (a >= 1e8) return (n / 1e8).toFixed(2) + "亿";
  if (a >= 1e4) return (n / 1e4).toFixed(2) + "万";
  return n.toFixed(digits);
}

/** External links come from scraped data: only allow http(s), never javascript: or data:. */
export function safeUrl(u?: string | null): string | undefined {
  return u && /^https?:\/\//i.test(u.trim()) ? u.trim() : undefined;
}
