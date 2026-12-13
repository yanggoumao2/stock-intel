import { describe, expect, it } from "vitest";
import { parseStructured, splitFacts, tagLabel } from "./brief";
import { briefFixture } from "../dev/briefFixture";
import explainers from "../content/explainers.json";
import glossary from "../content/glossary.json";

describe("parseStructured", () => {
  it("accepts the documented sample", () => {
    const s = parseStructured(briefFixture("brief")[0].extra.structured);
    expect(s?.facts).toHaveLength(4);
    expect(s?.events[0].tag).toBe("bad");
    expect(s?.levels.map((l) => l.alert_kind)).toEqual(["price_below", "price_above"]);
  });

  it("falls back (null) when there is nothing a reader can use, so the old text view shows", () => {
    expect(parseStructured(undefined)).toBeNull();
    expect(parseStructured("oops")).toBeNull();
    expect(parseStructured({ headline: "  ", facts: [], events: [] })).toBeNull();
  });

  it("drops malformed items instead of rendering them half-broken", () => {
    const s = parseStructured({
      headline: "x",
      facts: [{ key: "volume" }, null, { key: "rel_20d", text: "ok" }],
      events: [{ title: "t", tag: "buy" }, { tag: "good" }],
      levels: [
        { label: "近60日最低", price: "12", alert_kind: "price_below" },   // price not a number
        { label: "x", price: 9, alert_kind: "change_pct_above" },          // not a price alert
        { label: "近60日最高", price: 15.8, alert_kind: "price_above" },
      ],
    })!;
    expect(s.facts.map((f) => f.key)).toEqual(["rel_20d"]);
    expect(s.events).toHaveLength(1);
    expect(s.events[0].tag).toBe("none"); // unknown tag never becomes good/bad
    expect(s.levels).toEqual([{ label: "近60日最高", price: 15.8, alert_kind: "price_above" }]);
  });

  it("puts valuation under 更多 and keeps the first-screen order fixed", () => {
    const s = parseStructured(briefFixture("brief")[0].extra.structured)!;
    const { main, more } = splitFacts([...s.facts].reverse());
    expect(main.map((f) => f.key)).toEqual(["rel_20d", "volume", "range_60d"]);
    expect(more.map((f) => f.key)).toEqual(["valuation"]);
  });
});

describe("user-facing wording", () => {
  it("event tags use the agreed neutral phrasing", () => {
    expect([tagLabel("good"), tagLabel("bad"), tagLabel("none")]).toEqual(["利好", "利空", "未分类"]);
  });

  it("every explainer referenced by the contract exists with a title and a terse definition", () => {
    const X = explainers as Record<string, Record<string, string>>;
    for (const k of ["yjyg", "yjkb", "jiejin", "jianchi", "zengchi", "wenxun", "lian", "lhb"]) {
      for (const part of ["title", "text"]) expect(X[k]?.[part], `${k}.${part}`).toBeTruthy();
      expect(X[k].text.length, `${k} is short`).toBeLessThanOrEqual(60);
    }
  });

  it("glossary popups stay terse (one or two lines)", () => {
    for (const [k, e] of Object.entries(glossary as Record<string, { text: string }>)) expect(e.text.length, k).toBeLessThanOrEqual(100);
  });

  it("static copy avoids the banned trading words", () => {
    const banned = ["买入建议", "卖出建议", "支撑", "压力位", "止损", "低吸", "目标价", "加仓", "减仓", "抄底"];
    const all = JSON.stringify(explainers) + JSON.stringify(glossary);
    for (const w of banned) expect(all, w).not.toContain(w);
  });

  it("every fact term in the sample has a glossary entry", () => {
    const s = parseStructured(briefFixture("brief")[0].extra.structured)!;
    for (const f of s.facts) expect(f.term && f.term in glossary, f.key).toBe(true);
  });
});

describe("real backend output (make_brief with a stubbed LLM)", () => {
  it("parses, and every term/explainer it references exists in the static copy", () => {
    const s = parseStructured(briefFixture("brief-real")[0].extra.structured)!;
    expect(s.headline_source).toBe("llm");
    expect(splitFacts(s.facts).main.map((f) => f.key)).toEqual(["rel_20d", "volume", "range_60d"]);
    for (const f of s.facts) expect(f.term && f.term in glossary, `term ${f.term}`).toBe(true);
    for (const e of s.events) if (e.explainer) expect(e.explainer in explainers, `explainer ${e.explainer}`).toBe(true);
    expect(s.levels).toHaveLength(2);
  });
});

describe("财务要点", () => {
  it("parses financial lines and drops empty ones; missing field means no section", () => {
    const s = parseStructured({ headline: "x", financials_period: "2026年三季报（1–9月累计）",
      financials: [{ text: "营业收入 52.31亿元（同比 −15.1%）", term: "revenue" }, { text: "" }, null] })!;
    expect(s.financials).toEqual([{ text: "营业收入 52.31亿元（同比 −15.1%）", term: "revenue" }]);
    expect(parseStructured({ headline: "x" })!.financials).toEqual([]);
  });

  it("every metric the backend summarises (finsummary.ORDER) has a plain-language entry", () => {
    const order = ["revenue", "net_profit", "net_profit_deducted", "op_cashflow", "gross_margin", "roe", "debt_ratio",
      "eps", "equity", "goodwill", "yoy", "ytd"];
    for (const k of order) expect(k in glossary, k).toBe(true);
  });
});
