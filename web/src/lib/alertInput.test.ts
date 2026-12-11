import { describe, expect, it } from "vitest";
import { conditionText, toStored, toTyped } from "./alertInput";

describe("跌幅 alerts", () => {
  it("a typed 5 is stored as -5, which the backend reads as 'down 5% or more'", () => {
    expect(toStored("change_pct_below", 5)).toBe(-5);
    expect(toStored("change_pct_below", -5)).toBe(-5);
    expect(toTyped("change_pct_below", -5)).toBe(5);
  });

  it("other kinds are stored as typed", () => {
    expect(toStored("change_pct_above", 5)).toBe(5);
    expect(toStored("price_below", 12.3)).toBe(12.3);
  });

  it("describes rules in plain words, and flags old positive 跌幅 rules that fire almost every day", () => {
    expect(conditionText("change_pct_below", -5)).toBe("当天跌幅达到 5% 或以上");
    expect(conditionText("price_below", 12.3)).toBe("价格跌到 12.3 或以下");
    expect(conditionText("change_pct_below", 5)).toContain("旧规则");
  });
});
