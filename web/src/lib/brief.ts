/** Structured AI brief (docs/v3-plan.md "结构化简报数据约定"): types plus defensive parsing.
 * Anything malformed is dropped rather than shown half-broken; a brief without usable structure falls back to the old text view. */
import type { AlertKind } from "../api";

export type FactKey = "rel_20d" | "volume" | "range_60d" | "valuation";
export type Fact = { key: string; text: string; value: number | null; band: string; term: string | null; detail: string; low?: number | null; high?: number | null };
export type EventTag = "good" | "bad" | "none";
export type BriefEvent = {
  date: string; title: string; url: string; ref: string; tier: number;
  tag: EventTag; rule: string; explainer: string | null; note: string;
};
export type FinLine = { text: string; term: string | null };
export type Level = { label: string; price: number; alert_kind: AlertKind };
export type StructuredBrief = {
  as_of: string | null; expected_as_of: string | null; stale: boolean;
  benchmark: { symbol: string; name: string } | null;
  headline: string; headline_source: "llm" | "fallback";
  facts: Fact[]; financials: FinLine[]; financials_period: string; events: BriefEvent[]; routine_count: number; levels: Level[]; gaps: string[];
};

const str = (v: unknown) => (typeof v === "string" ? v : "");
const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null);

/** Only price alerts may be prefilled from a level; anything else is ignored. */
const LEVEL_KINDS: AlertKind[] = ["price_above", "price_below"];

export function parseStructured(raw: unknown): StructuredBrief | null {
  const o = obj(raw);
  if (!o) return null;
  const facts = arr(o.facts).map(obj).filter(Boolean).map((f) => ({
    key: str(f!.key), text: str(f!.text), value: num(f!.value), band: str(f!.band),
    term: str(f!.term) || null, detail: str(f!.detail), low: num(f!.low), high: num(f!.high),
  })).filter((f) => f.text);
  const events = arr(o.events).map(obj).filter(Boolean).map((e) => {
    const tag = str(e!.tag);
    return {
      date: str(e!.date), title: str(e!.title), url: str(e!.url), ref: str(e!.ref), tier: num(e!.tier) ?? 2,
      tag: (tag === "good" || tag === "bad" ? tag : "none") as EventTag, rule: str(e!.rule),
      explainer: str(e!.explainer) || null, note: str(e!.note),
    };
  }).filter((e) => e.title);
  const levels = arr(o.levels).map(obj).filter(Boolean).map((l) => ({
    label: str(l!.label), price: num(l!.price), alert_kind: str(l!.alert_kind) as AlertKind,
  })).filter((l): l is Level => !!l.label && l.price != null && l.price > 0 && LEVEL_KINDS.includes(l.alert_kind));
  const headline = str(o.headline).trim();
  // nothing a reader could use: let the caller show the plain-text brief instead
  if (!headline && facts.length === 0 && events.length === 0) return null;
  const bm = obj(o.benchmark);
  return {
    as_of: str(o.as_of) || null, expected_as_of: str(o.expected_as_of) || null, stale: o.stale === true,
    benchmark: bm && str(bm.name) ? { symbol: str(bm.symbol), name: str(bm.name) } : null,
    headline, headline_source: o.headline_source === "llm" ? "llm" : "fallback",
    facts, events,
    financials: arr(o.financials).map(obj).filter(Boolean).map((x) => ({ text: str(x!.text), term: str(x!.term) || null }))
      .filter((x) => x.text),
    financials_period: str(o.financials_period), routine_count: Math.max(0, num(o.routine_count) ?? 0), levels,
    gaps: arr(o.gaps).map(str).filter(Boolean),
  };
}

/** Fact cards on the first screen, in a fixed order; valuation goes under "更多". */
export function splitFacts(facts: Fact[]): { main: Fact[]; more: Fact[] } {
  const order = ["rel_20d", "volume", "range_60d"];
  const main = order.map((k) => facts.find((f) => f.key === k)).filter((f): f is Fact => !!f);
  const more = facts.filter((f) => !main.includes(f));
  return { main, more };
}

export function tagLabel(tag: EventTag): string {
  return tag === "good" ? "通常被视为利好" : tag === "bad" ? "通常被视为利空" : "未分类";
}

export function shortDate(d: string | null | undefined): string {
  return d ? d.slice(5) : "";
}
