import { describe, expect, it } from "vitest";
import { fmtMoney, kv, parseTechnicals } from "./technicals";
import { technicalsFixture } from "../dev/technicalsFixture";
import { activitySentences, approxSentence, macdSentence, RULE_NOTE_FIXED, RULES_FOOT, TAIL_APPROX_CAVEAT, TAIL_CAVEAT } from "../components/Technicals";
import { ALERT_KINDS, RULE_KINDS, needsThreshold } from "../api";
import { conditionText } from "./alertInput";
import glossary from "../content/glossary.json";

// mirror of backend texts.BANNED_WORDS (docs/v3-copy-rules.md); program-written copy must contain none of them.
// The elder's own words are exempt only inside the `quote` field, shown in quotation marks with the source.
const BANNED = [
  "买入", "卖出", "加仓", "减仓", "建仓", "清仓", "建议持有", "继续持有", "上车", "下车", "抄底", "逃顶", "低吸",
  "高抛", "追涨", "止盈", "止损", "割肉", "补仓", "支撑", "压力位", "阻力位", "目标价", "合理价", "安全边际", "突破",
  "破位", "跌破", "看多", "看空", "看涨", "看跌", "利好兑现", "有望", "预计上涨", "预计下跌", "反弹在即", "见底", "见顶",
  "拐点", "机会", "风险释放", "便宜", "偏贵", "低估", "高估", "值得", "优质", "强烈", "偏热", "偏冷", "危险", "推荐",
  "建议", "重点关注", "信号", "评分", "胜率", "准确率", "综合评级", "诊股", "大概率", "量比", "换手", "放量", "缩量",
  "分位", "反弹", "阻力", "低位", "高位", "底部", "顶部", "接近高点", "接近低点", "介入",
];
const ADVICE = /(可以|可|应该|应当|宜|不妨|最好|赶紧|及时)\S{0,3}(买|卖|持有|入手|离场|出手)/;
const clean = (label: string, text: string) => {
  for (const w of BANNED) expect(text, `${label}: ${w}`).not.toContain(w);
  expect(text, `${label}: advice pattern`).not.toMatch(ADVICE);
};

describe("parseTechnicals", () => {
  it("accepts the contract sample", () => {
    const t = parseTechnicals(technicalsFixture("tech"))!;
    expect(t.as_of).toBe("2026-12-11");
    expect(t.rules.map((r) => r.key)).toEqual(["green_shrink", "red_shrink", "red_long", "activity_up", "first_red_lt10"]);
    expect(t.rules.find((r) => r.key === "first_red_lt10")).toMatchObject({ status: "pending", alert_kind: null });
    expect(t.tail).toMatchObject({ method: "bill", window: "14:30-14:57", auction_amt: 31200000 });
    const ap = parseTechnicals(technicalsFixture("tech-approx"))!.tail!;
    expect(ap).toMatchObject({ method: "5m_approx", net_active: null, net_active_big: null, share_of_day: 0.18, price_change_pct: 1.2 });
    expect(approxSentence(ap)).toBe("尾盘半小时成交 1.23 亿元，占全天 18.0%，这半小时价格涨 1.20%（5 分钟线量价近似，分不出买卖方，不是主力资金）");
    expect(approxSentence({ ...ap, total: null, share_of_day: null, price_change_pct: -0.5 })).toBe("这半小时价格跌 0.50%（5 分钟线量价近似，分不出买卖方，不是主力资金）");
  });

  it("drops malformed rules and unknown alert kinds instead of rendering them half-broken", () => {
    const t = parseTechnicals({
      as_of: "2026-12-11",
      rules: [
        { key: "x", label: "ok", status: "met", alert_kind: "buy_now" },
        { key: "y", label: "bad status", status: "buy" },
        { label: "no key", status: "met" },
        null,
      ],
      tail: { date: "2026-12-11", method: "secret_main_force" },
    })!;
    expect(t.rules).toHaveLength(1);
    expect(t.rules[0].alert_kind).toBeNull();
    expect(t.tail).toBeNull();
    expect(t.origin).toBe("长辈转述的看盘规则（个人经验，未经验证）");
  });

  it("null for garbage", () => {
    expect(parseTechnicals(null)).toBeNull();
    expect(parseTechnicals("x")).toBeNull();
    expect(parseTechnicals([])).toBeNull();
  });
});

describe("program sentences", () => {
  it("describes the MACD bar without judging it", () => {
    const s = macdSentence(parseTechnicals(technicalsFixture("tech"))!)!;
    expect(s).toBe("MACD 柱：红柱，已连续 5 天；今天 0.260，昨天 0.310（比昨天短）");
    expect(macdSentence(parseTechnicals(technicalsFixture("tech-short"))!)).toBeNull();
  });

  it("a zero bar (streak.color null from the backend) does not crash", () => {
    const raw = technicalsFixture("tech");
    raw.macd = { dif: 0.1, dea: 0.1, hist: 0, hist_prev: 0.02, streak: { color: null, days: 0 } };
    const t = parseTechnicals(raw)!;
    expect(t.macd?.streak).toBeNull();
    expect(macdSentence(t)).toBe("MACD 柱：柱子在 0 轴上；今天 0.000，昨天 0.020");
  });

  it("flags a colour change instead of comparing lengths across zero", () => {
    const raw = technicalsFixture("tech");
    raw.macd = { hist: -0.05, hist_prev: 0.02, streak: { color: "green", days: 1 } };
    expect(macdSentence(parseTechnicals(raw)!)).toContain("昨天还是另一种颜色");
  });

  it("activity lines skip missing numbers", () => {
    expect(activitySentences(parseTechnicals(technicalsFixture("tech"))!)[0]).toBe("近5日平均振幅 5.1%，前20日平均 3.2%（是前20日的 1.59 倍）");
    expect(activitySentences(parseTechnicals(technicalsFixture("tech-short"))!)).toHaveLength(2);
  });

  it("money always carries a word for the sign, not only a colour", () => {
    expect(fmtMoney(12345678)).toBe("多 1235 万元");
    expect(fmtMoney(-2.5e8)).toBe("少 2.50 亿元");
    expect(fmtMoney(null)).toBe("—");
  });

  it("values/params get readable names and units", () => {
    expect(kv("long_share", 0.62)).toEqual(["今天红柱不短于近120日红柱中的", "62%"]);
    expect(kv("min_red_days", 4)).toEqual(["至少连续红柱", "4 天"]);
    expect(kv("red_samples", 58)).toEqual(["近120日红柱根数", "58 根"]);
    expect(kv("amp_ratio_5_20", 1.59)[1]).toBe("1.59 倍");
    expect(kv("require_slowdown", true)[1]).toBe("是");
    expect(kv("unknown_key", 3)).toEqual(["unknown_key", "3"]);
  });
});

describe("copy rules", () => {
  it("every program-written sentence and label avoids banned words (quotes exempt)", () => {
    for (const v of ["tech", "tech-short", "tech-stale", "tech-approx", "tech-notail"]) {
      const t = parseTechnicals(technicalsFixture(v))!;
      for (const r of t.rules) clean(`${v}/${r.key}`, [r.label, r.detail, r.formula, ...Object.keys(r.values).map((k) => kv(k, 0)[0]),
        ...Object.keys(r.params).map((k) => kv(k, 0)[0])].join(" "));
      clean(`${v}/macd`, macdSentence(t) ?? "");
      clean(`${v}/activity`, activitySentences(t).join(" "));
      clean(`${v}/tail`, t.tail?.note ?? "");
    }
    clean("fixed", [TAIL_CAVEAT, TAIL_APPROX_CAVEAT, RULES_FOOT, RULE_NOTE_FIXED].join(" "));
    clean("approx", approxSentence(parseTechnicals(technicalsFixture("tech-approx"))!.tail!));
    const G = glossary as Record<string, { term: string; text: string; example?: string }>;
    for (const k of ["macd", "activity", "tail"]) clean(`glossary.${k}`, JSON.stringify(G[k]));
    for (const k of RULE_KINDS) clean(`alert ${k}`, conditionText(k, null) + ALERT_KINDS.find((a) => a.kind === k)!.label);
  });

  it("the elder's words are only ever in quote, and the tail note never says 主力 without negation", () => {
    const t = parseTechnicals(technicalsFixture("tech"))!;
    expect(t.rules.some((r) => /买|卖/.test(r.quote))).toBe(true);
    expect(TAIL_CAVEAT).toContain("不是主力资金");
  });
});

it("every key the backend sends in values/params has a readable name", () => {
  for (const v of ["tech", "tech-short"]) for (const r of parseTechnicals(technicalsFixture(v))!.rules)
    for (const k of [...Object.keys(r.values), ...Object.keys(r.params)]) expect(kv(k, 1)[0], `${r.key}.${k}`).not.toBe(k);
});

it("brief fact-card terms from the backend (macd/activity/tail) exist in the glossary", () => {
  for (const k of ["macd", "activity", "tail"]) expect(k in glossary, k).toBe(true);
});

it("5-minute fallback never shows a buy/sell difference, 0 or NaN when net fields are null", () => {
  const ap = parseTechnicals(technicalsFixture("tech-approx"))!.tail!;
  const txt = approxSentence(ap);
  expect(txt).not.toMatch(/NaN|买卖差|主动买|多 |少 /);
  expect(ap.net_active).toBeNull();
});

describe("rule alert kinds", () => {
  it("take no threshold and have a confirmation sentence", () => {
    for (const k of RULE_KINDS) {
      expect(needsThreshold(k), k).toBe(false);
      expect(ALERT_KINDS.some((a) => a.kind === k), k).toBe(true);
      expect(conditionText(k, null)).toContain("收盘后检查");
    }
    expect(needsThreshold("price_above")).toBe(true);
    expect(needsThreshold("new_announcement")).toBe(false);
  });
});
