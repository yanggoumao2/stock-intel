// Technical indicators as pure functions. Every output array has the same length as the input;
// positions without enough history are null.

export type Num = number | null;

export function sma(values: number[], n: number): Num[] {
  const out: Num[] = new Array(values.length).fill(null);
  let sum = 0;
  for (let i = 0; i < values.length; i++) {
    sum += values[i];
    if (i >= n) sum -= values[i - n];
    if (i >= n - 1) out[i] = sum / n;
  }
  return out;
}

/** EMA seeded with the first value (the convention used by 通达信/同花顺 for MACD). */
export function ema(values: number[], n: number): number[] {
  const k = 2 / (n + 1);
  const out: number[] = [];
  values.forEach((v, i) => out.push(i === 0 ? v : v * k + out[i - 1] * (1 - k)));
  return out;
}

/** Bollinger bands: middle = SMA(n), bands = middle ± k × population standard deviation. */
export function boll(values: number[], n = 20, k = 2): { mid: Num[]; upper: Num[]; lower: Num[] } {
  const mid = sma(values, n);
  const upper: Num[] = [], lower: Num[] = [];
  values.forEach((_, i) => {
    const m = mid[i];
    if (m == null) { upper.push(null); lower.push(null); return; }
    let s = 0;
    for (let j = i - n + 1; j <= i; j++) s += (values[j] - m) ** 2;
    const sd = Math.sqrt(s / n);
    upper.push(m + k * sd);
    lower.push(m - k * sd);
  });
  return { mid, upper, lower };
}

/** MACD with the Chinese-market histogram convention: MACD bar = 2 × (DIF − DEA). */
export function macd(values: number[], fast = 12, slow = 26, signal = 9): { dif: number[]; dea: number[]; hist: number[] } {
  const ef = ema(values, fast), es = ema(values, slow);
  const dif = values.map((_, i) => ef[i] - es[i]);
  const dea = ema(dif, signal);
  return { dif, dea, hist: dif.map((d, i) => 2 * (d - dea[i])) };
}

/** KDJ(9,3,3): RSV over n bars, K and D smoothed with weight 1/3 starting from 50, J = 3K − 2D. */
export function kdj(high: number[], low: number[], close: number[], n = 9, m1 = 3, m2 = 3): { k: number[]; d: number[]; j: number[] } {
  const k: number[] = [], d: number[] = [], j: number[] = [];
  let pk = 50, pd = 50;
  for (let i = 0; i < close.length; i++) {
    const from = Math.max(0, i - n + 1);
    let hh = -Infinity, ll = Infinity;
    for (let t = from; t <= i; t++) { hh = Math.max(hh, high[t]); ll = Math.min(ll, low[t]); }
    const rsv = hh === ll ? 50 : ((close[i] - ll) / (hh - ll)) * 100;
    pk = ((m1 - 1) * pk + rsv) / m1;
    pd = ((m2 - 1) * pd + pk) / m2;
    k.push(pk); d.push(pd); j.push(3 * pk - 2 * pd);
  }
  return { k, d, j };
}

/** RSI with Wilder smoothing (SMA(x, n, 1) in 通达信 notation), seeded by the first change. */
export function rsi(values: number[], n = 14): Num[] {
  const out: Num[] = new Array(values.length).fill(null);
  let up = 0, down = 0;
  for (let i = 1; i < values.length; i++) {
    const ch = values[i] - values[i - 1];
    const g = Math.max(ch, 0), l = Math.max(-ch, 0);
    if (i === 1) { up = g; down = l; } else { up = (up * (n - 1) + g) / n; down = (down * (n - 1) + l) / n; }
    out[i] = up + down === 0 ? 50 : (up / (up + down)) * 100;
  }
  return out;
}
