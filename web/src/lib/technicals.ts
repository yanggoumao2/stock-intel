import type { AlertKind } from "../api";

/** GET /api/securities/{raw}/technicals (contract: discussion-20261212-screener/p1-contract.md).
 * Everything here is computed by the backend from the stock's own Sina daily bars; the page only displays it. */
export type RuleKey = "green_shrink" | "red_shrink" | "red_long" | "activity_up" | "first_red_lt10";
export type RuleStatus = "met" | "not_met" | "insufficient" | "pending";
export type Num = number | null;

export type Rule = {
  key: string; label: string; status: RuleStatus; detail: string; formula: string; quote: string;
  alert_kind: AlertKind | null; values: Record<string, unknown>; params: Record<string, unknown>;
};
export type Tail = {
  date: string; window: string; method: "bill" | "5m_approx"; net_active: Num; net_ratio: Num;
  net_active_big: Num; big_threshold: Num; note: string;
  buy: Num; sell: Num; total: Num; auction_amt: Num; share_of_day: Num; price_change_pct: Num;
};
export type Technicals = {
  symbol: string; as_of: string | null; stale: boolean; bars_used: number; source: string; origin: string;
  macd: { dif: Num; dea: Num; hist: Num; hist_prev: Num; streak: { color: "red" | "green"; days: number } | null } | null;
  rules: Rule[];
  activity: { amp_5d_avg: Num; amp_20d_avg: Num; amp_ratio_5_20: Num; vol_ratio_5_20: Num; amp_ge7_days_5: Num; turnover_5d_avg: Num } | null;
  tail: Tail | null;
};

export const ORIGIN = "长辈转述的看盘规则（个人经验，未经验证）";
const STATUSES: RuleStatus[] = ["met", "not_met", "insufficient", "pending"];
const ALERTS: AlertKind[] = ["macd_green_shrink", "macd_red_shrink", "macd_red_long", "activity_up"];

const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const num = (v: unknown): Num => (typeof v === "number" && Number.isFinite(v) ? v : null);
const str = (v: unknown): string => (typeof v === "string" ? v : "");

/** Defensive parse: a malformed item is dropped rather than shown half-broken; null means "nothing usable". */
export function parseTechnicals(raw: unknown): Technicals | null {
  const o = obj(raw);
  if (!o) return null;
  const rules: Rule[] = [];
  for (const r of Array.isArray(o.rules) ? o.rules : []) {
    const x = obj(r);
    if (!x || !str(x.key) || !str(x.label) || !STATUSES.includes(x.status as RuleStatus)) continue;
    const ak = x.alert_kind as AlertKind;
    rules.push({
      key: str(x.key), label: str(x.label), status: x.status as RuleStatus, detail: str(x.detail), formula: str(x.formula),
      quote: str(x.quote), alert_kind: ALERTS.includes(ak) ? ak : null, values: obj(x.values) ?? {}, params: obj(x.params) ?? {},
    });
  }
  const m = obj(o.macd);
  const st = m && obj(m.streak);
  const a = obj(o.activity);
  const t = obj(o.tail);
  const method = t?.method === "bill" || t?.method === "5m_approx" ? t.method : null;
  return {
    symbol: str(o.symbol), as_of: str(o.as_of) || null, stale: o.stale === true, bars_used: num(o.bars_used) ?? 0,
    source: str(o.source), origin: str(o.origin) || ORIGIN,
    macd: m ? {
      dif: num(m.dif), dea: num(m.dea), hist: num(m.hist), hist_prev: num(m.hist_prev),
      streak: st && (st.color === "red" || st.color === "green") && num(st.days) != null ? { color: st.color, days: num(st.days)! } : null,
    } : null,
    rules,
    activity: a ? {
      amp_5d_avg: num(a.amp_5d_avg), amp_20d_avg: num(a.amp_20d_avg), amp_ratio_5_20: num(a.amp_ratio_5_20), vol_ratio_5_20: num(a.vol_ratio_5_20),
      amp_ge7_days_5: num(a.amp_ge7_days_5), turnover_5d_avg: num(a.turnover_5d_avg),
    } : null,
    tail: t && method && str(t.date) ? {
      date: str(t.date), window: str(t.window) || "14:30-14:57", method, net_active: num(t.net_active), net_ratio: num(t.net_ratio),
      net_active_big: num(t.net_active_big), big_threshold: num(t.big_threshold), note: str(t.note),
      buy: num(t.buy), sell: num(t.sell), total: num(t.total), auction_amt: num(t.auction_amt),
      share_of_day: num(t.share_of_day), price_change_pct: num(t.price_change_pct),
    } : null,
  };
}

export const STATUS_TEXT: Record<RuleStatus, string> = {
  met: "现在满足", not_met: "现在不满足", insufficient: "数据不足", pending: "待确认",
};

/** Yuan amount in 万/亿 with an explicit sign word, so colour is never the only cue. */
export function fmtMoney(v: Num): string {
  if (v == null) return "—";
  const a = Math.abs(v);
  const s = a >= 1e8 ? `${(a / 1e8).toFixed(2)} 亿元` : a >= 1e4 ? `${(a / 1e4).toFixed(0)} 万元` : `${a.toFixed(0)} 元`;
  return v > 0 ? `多 ${s}` : v < 0 ? `少 ${s}` : "0 元";
}

/** Unsigned yuan amount in 万/亿 (turnover, auction). */
export function fmtAmount(v: Num): string {
  if (v == null) return "—";
  const a = Math.abs(v);
  return a >= 1e8 ? `${(a / 1e8).toFixed(2)} 亿元` : a >= 1e4 ? `${(a / 1e4).toFixed(0)} 万元` : `${a.toFixed(0)} 元`;
}

export const fmtRatio = (v: Num, d = 2) => (v == null ? "—" : `${v.toFixed(d)} 倍`);
export const fmtPctNum = (v: Num, d = 1) => (v == null ? "—" : `${v.toFixed(d)}%`);
export const fmtHist = (v: Num) => (v == null ? "—" : v.toFixed(3));

/** Readable names for the values/params keys agreed with the backend; unknown keys are shown raw. */
const KEY_LABEL: Record<string, string> = {
  hist: "今天柱值", hist_prev: "昨天柱值", green_days_before: "之前连续绿柱", red_days: "已连续红柱", shrink_days: "已连续变短",
  red_samples: "近120日红柱根数", long_share: "今天红柱不短于近120日红柱中的", growth: "今天比昨天变长", growth_prev: "昨天比前天变长",
  amp_ratio_5_20: "振幅倍数", vol_ratio_5_20: "成交量倍数", days_in_row: "已连续出现",
  min_green_days: "之前至少连续绿柱", min_red_days: "至少连续红柱", long_lookback: "比较长短的范围", long_frac: "“较长”要不短于",
  require_slowdown: "要求变长速度放慢", act_recent: "近几日", act_base: "对比前几日", amp_ratio: "振幅倍数至少", vol_ratio: "成交量倍数至少",
  act_max_days: "只在刚出现的几天内算",
};
const DAY_KEYS = new Set(["green_days_before", "red_days", "shrink_days", "days_in_row", "min_green_days", "min_red_days", "long_lookback",
  "act_recent", "act_base", "act_max_days"]);
const PCT_KEYS = new Set(["long_share", "long_frac"]);
const RATIO_KEYS = new Set(["amp_ratio_5_20", "vol_ratio_5_20", "amp_ratio", "vol_ratio"]);
const COUNT_KEYS = new Set(["red_samples"]);
const BAR_KEYS = new Set(["hist", "hist_prev", "growth", "growth_prev"]);

export function kv(k: string, v: unknown): [string, string] {
  const label = KEY_LABEL[k] ?? k;
  if (typeof v === "boolean") return [label, v ? "是" : "否"];
  if (typeof v !== "number" || !Number.isFinite(v)) return [label, v == null ? "—" : String(v)];
  if (DAY_KEYS.has(k)) return [label, `${v} 天`];
  if (PCT_KEYS.has(k)) return [label, `${Math.round(v * 100)}%`];
  if (RATIO_KEYS.has(k)) return [label, `${v.toFixed(2)} 倍`];
  if (COUNT_KEYS.has(k)) return [label, `${v} 根`];
  if (BAR_KEYS.has(k)) return [label, v.toFixed(3)];
  return [label, String(v)];
}
