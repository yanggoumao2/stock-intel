import { describe, expect, it } from "vitest";
import { boll, ema, kdj, macd, rsi, sma } from "./indicators";

const close = (xs: (number | null)[], ys: (number | null)[]) => {
  expect(xs.length).toBe(ys.length);
  xs.forEach((x, i) => (ys[i] == null ? expect(x).toBeNull() : expect(x as number).toBeCloseTo(ys[i] as number, 4)));
};

describe("indicators against hand-computed values", () => {
  it("sma", () => close(sma([1, 2, 3, 4, 5], 3), [null, null, 2, 3, 4]));

  it("ema seeded with the first value", () => close(ema([1, 2, 3], 2), [1, 5 / 3, 23 / 9]));

  it("boll uses population standard deviation", () => {
    const b = boll([1, 2, 3, 4, 5], 5, 2);
    close(b.mid, [null, null, null, null, 3]);
    close(b.upper, [null, null, null, null, 3 + 2 * Math.SQRT2]);
    close(b.lower, [null, null, null, null, 3 - 2 * Math.SQRT2]);
  });

  it("macd is zero on a flat series and positive on a rising one", () => {
    const flat = macd(new Array(40).fill(10));
    expect(flat.hist.every((h) => Math.abs(h) < 1e-12)).toBe(true);
    // two-step check: dif[1] = EMA12 − EMA26 after one +1 step = (2/13 − 2/27)
    const m = macd([10, 11]);
    expect(m.dif[1]).toBeCloseTo(2 / 13 - 2 / 27, 10);
    expect(m.dea[1]).toBeCloseTo(m.dif[1] * 0.2, 10);
    expect(m.hist[1]).toBeCloseTo(2 * (m.dif[1] - m.dea[1]), 10);
  });

  it("kdj starts from 50 and follows the 1/3 smoothing", () => {
    // close always at the high of the window → RSV = 100 from the second bar
    const h = [10, 11, 12], l = [9, 10, 11], c = [10, 11, 12];
    const r = kdj(h, l, c);
    // bar0: RSV = (10−9)/(10−9) = 100
    const k0 = (2 * 50 + 100) / 3, d0 = (2 * 50 + k0) / 3;
    const k1 = (2 * k0 + 100) / 3, d1 = (2 * d0 + k1) / 3;
    close(r.k.slice(0, 2), [k0, k1]);
    close(r.d.slice(0, 2), [d0, d1]);
    expect(r.j[1]).toBeCloseTo(3 * k1 - 2 * d1, 10);
  });

  it("rsi with Wilder smoothing", () => {
    expect(rsi([1, 2, 3, 4], 14).slice(1)).toEqual([100, 100, 100]);
    // +2 then −1: up = (13·2 + 0)/14, down = (13·0 + 1)/14 → RSI = 26/27·100
    const r = rsi([10, 12, 11], 14);
    expect(r[0]).toBeNull();
    expect(r[2] as number).toBeCloseTo((26 / 27) * 100, 6);
  });
});
