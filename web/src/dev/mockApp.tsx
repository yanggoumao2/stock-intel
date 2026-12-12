/** Dev-only: the full app against mocked /api responses (made-up numbers, NOT market data), for layout screenshots.
 * Open /mock.html (overview) or /mock.html → click into a stock. Add ?fx=lite to preview the "简洁" mode. */
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "../App";
import { briefFixture } from "./briefFixture";
import { technicalsFixture } from "./technicalsFixture";
import "../styles.css";

const q = new URLSearchParams(location.search);
if (q.get("fx")) localStorage.setItem("stockintel.fx", q.get("fx")!);
localStorage.setItem("si.guide.brief.v1", "1");
// ?to=/s/600000.SH opens that route directly (the dev server only serves mock.html at its own path)
if (q.get("to")) history.replaceState(null, "", q.get("to")!);

// deterministic pseudo-random so screenshots are repeatable
let seed = 7;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const walk = (n: number, start: number, vol: number) => { const o = [start]; for (let i = 1; i < n; i++) o.push(+(o[i - 1] * (1 + (rnd() - 0.5) * vol)).toFixed(2)); return o; };

const stocks: [string, string, string, number, number][] = [
  ["600519.SH", "贵州茅台", "SH", 1532.1, 1.82], ["000858.SZ", "五粮液", "SZ", 128.45, -0.94], ["300750.SZ", "宁德时代", "SZ", 251.3, 3.41],
  ["600000.SH", "浦发银行", "SH", 12.93, -2.12], ["601318.SH", "中国平安", "SH", 52.18, 0.37], ["00700.HK", "腾讯控股", "HK", 498.2, -1.36],
  ["002594.SZ", "比亚迪", "SZ", 312.6, 5.08], ["AAPL.US", "苹果", "US", 231.4, 0.0], ["600036.SH", "招商银行", "SH", 41.27, -0.48],
];
const quotes = stocks.map(([symbol, name, market, last, change_pct]) => ({
  symbol, name, market, date: "2026-12-11", last, change_pct, open: last * 0.99, high: last * 1.02, low: last * 0.98,
  volume: 1e7 * (1 + rnd()), amount: 1e9 * (1 + rnd() * 20), spark: walk(30, last * 0.97, 0.02),
}));
const overview = { as_of: "2026-12-11T15:00:00", indices: [
  ["000001.SH", "上证指数", "CN", 3412.56, 0.62], ["399001.SZ", "深证成指", "CN", 10876.3, -0.35], ["399006.SZ", "创业板指", "CN", 2241.8, 1.28],
  ["HSI", "恒生指数", "HK", 20512.4, -1.04], ["IXIC", "纳斯达克", "US", 19802.7, 0.21],
].map(([symbol, name, region, last, change_pct]) => ({ symbol, name, region, last, change_pct, spark: walk(40, (last as number) * 0.99, 0.006) })) };
const flash = [
  ["14:52", "【央行开展逆回购操作】今日开展 1500 亿元 7 天期逆回购操作，操作利率持平。"],
  ["14:31", "【新能源车 11 月销量公布】乘联会数据显示，11 月新能源乘用车零售销量同比增长。"],
  ["13:58", "多家券商发布年度策略报告，关注点集中在消费与科技板块。"],
  ["13:20", "【统计局发布 11 月 CPI】同比上涨 0.4%，环比持平。"],
  ["11:05", "【沪深两市成交额】上午收盘两市合计成交额约 7800 亿元。"],
  ["10:12", "港股开盘，恒生科技指数小幅低开。"],
  ["09:30", "A 股三大指数集体高开。"],
].map(([t, c]) => ({ kind: "flash", source: "cls", title: c, url: "", published_at: `2026-12-11T${t}:00`, extra: { content: c } }));

function bars(n: number) {
  const out: [string, number, number, number, number, number][] = [];
  let p = 14.5; const d0 = Date.UTC(2026, 0, 2);
  for (let i = 0, k = 0; out.length < n; k++) {
    const d = new Date(d0 + k * 864e5); if (d.getUTCDay() === 0 || d.getUTCDay() === 6) continue;
    const o = p, c = +(p * (1 + (rnd() - 0.5) * 0.05)).toFixed(2);
    out.push([d.toISOString().slice(0, 10), o, +(Math.max(o, c) * (1 + rnd() * 0.015)).toFixed(2), +(Math.min(o, c) * (1 - rnd() * 0.015)).toFixed(2), c, Math.round(3e5 + rnd() * 9e5)]);
    p = c; i++;
  }
  const k = 12.93 / out[out.length - 1][4];  // end on the quote shown in the header
  return out.map(([d, o, h, l, c, v]) => [d, +(o * k).toFixed(2), +(h * k).toFixed(2), +(l * k).toFixed(2), +(c * k).toFixed(2), v] as typeof out[0]);
}

const routes: [RegExp, (m: RegExpMatchArray) => unknown][] = [
  [/^\/api\/me$/, () => ({ username: "kunyu", is_admin: true })],
  [/^\/api\/watchlist$/, () => quotes.map(({ symbol, name }) => ({ symbol, name }))],
  [/^\/api\/watchlist\/quotes$/, () => quotes],
  [/^\/api\/notifications\/unread_count$/, () => ({ count: 3 })],
  [/^\/api\/market\/overview$/, () => overview],
  [/^\/api\/market\/movers/, () => ({ as_of: "2026-12-11T15:00:00", scope: "cn",
    gainers: [...quotes].sort((a, b) => b.change_pct - a.change_pct).slice(0, 5), losers: [...quotes].sort((a, b) => a.change_pct - b.change_pct).slice(0, 5) })],
  [/^\/api\/feed\?kind=flash/, () => flash],
  [/^\/api\/securities\/([^/?]+)\/bars/, () => ({ symbol: "600000.SH", freq: "1d", bars: bars(220) })],
  [/^\/api\/securities\/([^/?]+)\/documents\?kind=brief/, () => briefFixture("brief")],
  [/^\/api\/securities\/([^/?]+)\/documents/, () => []],
  [/^\/api\/securities\/([^/?]+)\/lhb/, () => []],
  // ?tfx=tech-short|tech-stale|tech-approx|tech-notail picks a technicals variant (default: tech)
  [/^\/api\/securities\/([^/?]+)\/technicals/, () => technicalsFixture(q.get("tfx") ?? "tech")],
  [/^\/api\/securities\/([^/?]+)\/fundamentals/, () => ({ summary: [], tables: [], source: "" })],
  [/^\/api\/securities\/([^/?]+)$/, (m) => {
    const s = stocks.find((x) => x[0] === decodeURIComponent(m[1])) ?? stocks[3];
    return { symbol: s[0], market: s[2], name: s[1], currency: "CNY",
      quote: { date: "2026-12-11", close: s[3], open: s[3] * 1.01, high: s[3] * 1.02, low: s[3] * 0.98, volume: 2.3e7, amount: 3.1e8, change_pct: s[4] } };
  }],
  [/^\/api\//, () => []],
];

const realFetch = window.fetch.bind(window);
window.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
  const url = typeof input === "string" ? input : input instanceof URL ? input.pathname + input.search : input.url;
  const path = url.replace(location.origin, "");
  for (const [re, fn] of routes) {
    const m = path.match(re);
    if (m) return new Response(JSON.stringify(fn(m)), { status: 200, headers: { "Content-Type": "application/json" } });
  }
  return realFetch(input, init);
}) as typeof fetch;

ReactDOM.createRoot(document.getElementById("root")!).render(<BrowserRouter><App /></BrowserRouter>);
