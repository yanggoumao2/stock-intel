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

export const api = {
  me: () => req<Me>("GET", "/api/me"),
  login: (username: string, password: string) => req<Me>("POST", "/api/auth/login", { username, password }),
  register: (invite_code: string, username: string, password: string) =>
    req<Me>("POST", "/api/auth/register", { invite_code, username, password }),
  logout: () => req("POST", "/api/auth/logout"),
  search: (q: string) => req<SecurityHit[]>("GET", `/api/securities/search?q=${encodeURIComponent(q)}`),
  security: (s: string) => req<SecurityInfo>("GET", `/api/securities/${encodeURIComponent(s)}`),
  bars: (s: string, freq: string) => req<Bars>("GET", `/api/securities/${encodeURIComponent(s)}/bars?freq=${freq}`),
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
};

export function fmtTime(s: string | null | undefined): string {
  if (!s) return "";
  return s.replace("T", " ").slice(0, 16).replace(" 00:00", "");
}

export function fmtNum(n: number | null | undefined, digits = 2): string {
  if (n == null) return "—";
  const a = Math.abs(n);
  if (a >= 1e8) return (n / 1e8).toFixed(2) + " 亿";
  if (a >= 1e4) return (n / 1e4).toFixed(2) + " 万";
  return n.toFixed(digits);
}
