/** QA-only: extends src/dev/mockApp.tsx (made-up data) with the v4 account endpoints.
 * Flags: ?anon=1 → logged out (login page); ?pair=used|live → pair receipt state; ?nodev=1 → no public url. */
// read the flags before mockApp rewrites the URL for ?to=
const q = new URLSearchParams(location.search);
const anon = q.get("anon") === "1";
const now = Date.now();
const iso = (msAgo: number) => new Date(now - msAgo).toISOString();
const pairState = q.get("pair") || "pending";

const extra: [RegExp, string | null, (m: RegExpMatchArray) => [number, unknown]][] = [
  [/^\/api\/me$/, null, () => (anon ? [401, { detail: "未登录" }] : [200, { username: "kunyu", is_admin: true }])],
  [/^\/api\/app\/info$/, null, () => [200, {
    app: "stock-intel", name: "股票情报", server_version: "0.4.0",
    apk: { version: "0.3.0", url: "/download/files/stock-intel-0.3.0.apk", size: 9_800_000, sha256: "ab".repeat(32) },
    desktop: { version: "0.1.0", url: "/download/files/StockIntel-Setup-0.1.0.exe", size: 88_000_000, sha256: "cd".repeat(32) },
    ...(anon ? {} : { public_urls: q.get("nodev") ? [] : ["https://47.100.20.30", "https://my-pc.example-tailnet.ts.net:8600", "http://192.168.1.20:8600"], pair_minutes: 5 }),
  }]],
  [/^\/api\/pair$/, "POST", () => [200, { id: 7, status: "pending", expires_at: new Date(now + 272_000).toISOString(), used_at: null, device: "",
    code: "Q".repeat(43), link: "https://47.100.20.30/pair#c=" + "Q".repeat(43) }]],
  [/^\/api\/pair\/(\d+)$/, null, () => [200, { id: 7, status: pairState, expires_at: new Date(now + 272_000).toISOString(),
    used_at: pairState === "used" ? iso(3000) : null, device: pairState === "used" ? "HUAWEI Mate 60 · App" : "" }]],
  [/^\/api\/sessions$/, null, () => [200, [
    { id: 1, kind: "web", name: "Windows · Chrome", via: "password", created_at: iso(86400e3 * 3), last_seen_at: iso(0), current: true },
    { id: 2, kind: "android", name: "HUAWEI Mate 60 Pro 超长型号名称测试 · App", via: "pair", created_at: iso(86400e3), last_seen_at: iso(600e3), current: false },
    { id: 3, kind: "desktop", name: "Windows · 电脑软件", via: "password", created_at: iso(86400e3 * 9), last_seen_at: iso(3600e3 * 5), current: false },
    { id: 4, kind: "web", name: "iPhone · 微信", via: "unknown", created_at: iso(86400e3 * 40), last_seen_at: iso(86400e3 * 35), current: false },
  ]]],
  [/^\/api\/admin\/users$/, null, () => [200, [
    { id: 1, username: "kunyu", is_admin: true, created_at: iso(86400e3 * 60), disabled: false, sessions: 3, last_seen_at: iso(0) },
    { id: 2, username: "friend_a", is_admin: false, created_at: iso(86400e3 * 20), disabled: false, sessions: 1, last_seen_at: iso(7200e3) },
    { id: 3, username: "old_user_with_a_long_name", is_admin: false, created_at: iso(86400e3 * 50), disabled: true, sessions: 0, last_seen_at: iso(86400e3 * 30) },
  ]]],
  [/^\/api\/admin\/invites$/, "GET", () => [200, [
    { id: 5, note: "给老同学", expires_at: iso(-86400e3 * 5), used_at: null, used_by: null, status: "open" },
    { id: 4, note: "", expires_at: iso(86400e3 * 2), used_at: null, used_by: null, status: "expired" },
    { id: 3, note: "家人", expires_at: iso(86400e3 * 10), used_at: iso(86400e3 * 12), used_by: "friend_a", status: "used" },
  ]]],
  [/^\/api\/admin\/fetch-log$/, null, () => [200, [
    { job: "quotes", source: "eastmoney", started_at: iso(60e3), seconds: 2.1, ok: true, rows: 120, error: "" },
    { job: "news", source: "cls", started_at: iso(300e3), seconds: 8.4, ok: false, rows: 0, error: "timeout after 8s" },
  ]]],
  [/^\/api\/alerts$/, "GET", () => [200, [
    { id: 1, symbol: "600519.SH", kind: "price_above", threshold: 1600, enabled: true, note: "", created_at: iso(86400e3), last_triggered_at: null },
    { id: 2, symbol: "300750.SZ", kind: "change_pct_below", threshold: -5, enabled: false, note: "大跌提醒", created_at: iso(86400e3 * 2), last_triggered_at: iso(3600e3) },
  ]]],
  [/^\/api\/notifications\?/, null, () => [200, [
    { id: 11, alert_id: 1, symbol: "600519.SH", title: "贵州茅台 突破 1600", body: "最新价 1602.30，高于你设的 1600。", created_at: iso(120e3), read: false },
    { id: 10, alert_id: 2, symbol: "300750.SZ", title: "宁德时代 跌幅超过 5%", body: "今日 -5.2%。", created_at: iso(3600e3), read: true },
  ]]],
];

await import("../src/dev/mockApp");
const inner = window.fetch;
window.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
  const url = typeof input === "string" ? input : input instanceof URL ? input.pathname + input.search : input.url;
  const path = url.replace(location.origin, "");
  const method = (init?.method || "GET").toUpperCase();
  for (const [re, m, fn] of extra) {
    const hit = path.match(re);
    if (hit && (!m || m === method)) {
      const [status, body] = fn(hit);
      return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    }
  }
  if (method !== "GET" && /^\/api\//.test(path)) return new Response(JSON.stringify({ ok: true }), { status: 200, headers: { "Content-Type": "application/json" } });
  return inner(input, init);
}) as typeof fetch;
