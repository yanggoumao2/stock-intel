/** Development-only sample following docs/v3-plan.md "结构化简报数据约定" (made-up numbers, not real market data).
 * Loaded only when import.meta.env.DEV and the URL has ?fixture=brief (or brief-stale / brief-legacy). */
import type { Doc } from "../api";
// real backend output: make_brief() on a throwaway DB with a stubbed LLM (data's v3 brief.py, 2026-12-11)
import real from "./brief-real.json";

const refs = [
  { id: "D1", kind: "announcement", title: "2025年年度业绩预告", url: "https://www.cninfo.com.cn/", date: "2026-12-05" },
  { id: "D2", kind: "announcement", title: "关于持股5%以上股东减持股份计划的预披露公告", url: "https://www.cninfo.com.cn/", date: "2026-11-28" },
  { id: "D3", kind: "announcement", title: "关于收到上海证券交易所问询函的公告", url: "https://www.cninfo.com.cn/", date: "2026-11-20" },
  { id: "D4", kind: "announcement", title: "2026年第三次临时股东大会决议公告", url: "https://www.cninfo.com.cn/", date: "2026-11-18" },
];

const structured = {
  as_of: "2026-12-11", expected_as_of: "2026-12-11", stale: false,
  benchmark: { symbol: "^sh000300", name: "沪深300" },
  headline: "最近一个月走势弱于大盘，期间公司发布了业绩预告下修和股东减持计划。",
  headline_source: "llm",
  facts: [
    { key: "rel_20d", text: "近一个月跌 8.2%，比沪深300多跌 5.4 个百分点（比大盘弱）", value: -5.4, band: "weak", term: "rel_20d",
      detail: "近20个交易日涨跌幅 −8.2%，沪深300 同期 −2.8%，差 −5.4 个百分点；差值超过 ±5 个百分点才算强或弱。" },
    { key: "volume", text: "今天成交量是近20日平均的 0.6 倍（比平时少）", value: 0.6, band: "low", term: "volume",
      detail: "今日成交量 ÷ 前20个交易日平均成交量 = 0.6；分档：<0.5 / 0.5–0.7 / 0.7–1.3 / 1.3–2 / ≥2。" },
    { key: "range_60d", text: "股价位于近3个月区间的 18% 处（0% 为最低，100% 为最高）", value: 0.18, band: "low", term: "range_60d",
      detail: "近60个交易日最低 12.30、最高 15.80，现价 12.93：(12.93 − 12.30) ÷ (15.80 − 12.30) ≈ 18%。" },
    { key: "valuation", text: "市盈率高于过去5年中 62% 的交易日", value: 0.62, band: "normal", term: "valuation",
      detail: "市盈率（TTM）在过去5年日数据中的百分位。" },
  ],
  financials_period: "2026年三季报（1–9月累计）",
  financials: [
    { text: "营业收入 52.31亿元（同比 −15.1%）", term: "revenue" },
    { text: "归母净利润 3.08亿元（同比 −42.6%）", term: "net_profit" },
    { text: "经营现金流净额 −1.20亿元（上年同期 2.45亿元）", term: "op_cashflow" },
  ],
  events: [
    { date: "2026-12-05", title: "2025年年度业绩预告：预计净利润同比下降", url: "https://www.cninfo.com.cn/", ref: "D1", tier: 1,
      tag: "bad", rule: "公告类型：业绩预告·预减", explainer: "yjyg", note: "公司预计全年利润比去年减少，原因写的是主要产品价格下降。" },
    { date: "2026-11-28", title: "持股5%以上股东减持股份计划", url: "https://www.cninfo.com.cn/", ref: "D2", tier: 1,
      tag: "bad", rule: "标题关键词：减持", explainer: "jianchi", note: "" },
    { date: "2026-11-20", title: "收到上海证券交易所问询函", url: "https://www.cninfo.com.cn/", ref: "D3", tier: 1,
      tag: "none", rule: "", explainer: "wenxun", note: "" },
  ],
  routine_count: 7,
  levels: [
    { label: "近60日最低", price: 12.3, alert_kind: "price_below" },
    { label: "近60日最高", price: 15.8, alert_kind: "price_above" },
  ],
  gaps: ["近 30 天没有点名该公司的新闻", "没有近期研报"],
};

const content = "1) 走势概况：近20个交易日下跌，弱于沪深300 [行情]。\n2) 近期重要事项：发布年度业绩预告，预计净利润下降 [D1]；持股5%以上股东披露减持计划 [D2]。";

export function briefFixture(mode: string): Doc[] {
  const base = { kind: "brief", source: "llm", title: "AI 简报（示例数据）", url: "", published_at: "2026-12-11T16:45:00" };
  if (mode === "brief-real") return [real as Doc];
  if (mode === "brief-legacy") return [{ ...base, extra: { content, refs, model: "qwen" } }];
  const s = mode === "brief-stale" ? { ...structured, as_of: "2026-12-09", stale: true } : structured;
  return [{ ...base, extra: { content, refs, structured: s, model: "qwen" } }];
}
