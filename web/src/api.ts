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
  return r.json() as Promise<T>;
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
export type AlertKind = "price_above" | "price_below" | "change_pct_above" | "change_pct_below" | "new_announcement";
export type AlertRule = {
  id: number; symbol: string; kind: AlertKind; threshold: number | null; enabled: boolean; note: string;
  created_at: string; last_triggered_at: string | null;
};
export type AlertIn = { symbol: string; kind: AlertKind; threshold: number | null; enabled: boolean; note: string };
export type Notice = { id: number; alert_id: number | null; symbol: string | null; title: string; body: string; created_at: string; read: boolean };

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
  markRead: (ids: number[] | "all") => req("POST", "/api/notifications/read", ids === "all" ? { all: true } : { ids }),
};

export const ALERT_KINDS: { kind: AlertKind; label: string; unit: string }[] = [
  { kind: "price_above", label: "价格高于", unit: "" },
  { kind: "price_below", label: "价格低于", unit: "" },
  { kind: "change_pct_above", label: "涨幅高于", unit: "%" },
  { kind: "change_pct_below", label: "跌幅低于", unit: "%" },
  { kind: "new_announcement", label: "有新公告", unit: "" },
];

export function alertText(a: { kind: AlertKind; threshold: number | null }): string {
  const k = ALERT_KINDS.find((x) => x.kind === a.kind);
  if (!k) return a.kind;
  return a.threshold == null ? k.label : `${k.label} ${a.threshold}${k.unit}`;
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
