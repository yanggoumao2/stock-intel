import { useEffect, useMemo, useRef, useState } from "react";
import {
  createChart, ColorType, CrosshairMode, LineStyle,
  type IChartApi, type ISeriesApi, type LogicalRange, type SeriesType, type UTCTimestamp,
} from "lightweight-charts";
import type { Bars } from "../api";
import { boll, ema, kdj, macd, rsi, sma, type Num } from "../lib/indicators";

export type Overlay = "MA" | "EMA" | "BOLL";
export type SubInd = "VOL" | "MACD" | "KDJ" | "RSI";

// Chart colors come from the theme tokens in styles.css (one place to restyle); fallbacks for tests / missing vars.
// Values must stay 6-digit hex: volume bars append an alpha suffix ("b0").
const FALLBACK = {
  up: "#ff4d5e", down: "#1fd28a", text: "#7482a0", grid: "#10162a", line: "#1b2238",
  cross: "#4d5878", l1: "#ffc24b", l2: "#22e4f5", l3: "#9d7bff", l4: "#ff3dbb",
};
const VARS: Record<keyof typeof FALLBACK, string> = {
  up: "--up", down: "--down", text: "--chart-text", grid: "--grid", line: "--line",
  cross: "--chart-cross", l1: "--chart-l1", l2: "--chart-l2", l3: "--chart-l3", l4: "--chart-l4",
};
function palette(): typeof FALLBACK {
  if (typeof document === "undefined") return FALLBACK;
  const cs = getComputedStyle(document.documentElement);
  const out = { ...FALLBACK };
  for (const k of Object.keys(VARS) as (keyof typeof FALLBACK)[]) {
    const v = cs.getPropertyValue(VARS[k]).trim();
    if (/^#[0-9a-f]{6}$/i.test(v)) out[k] = v;
  }
  return out;
}
// read lazily: at import time the stylesheet may not be applied yet
let cached: typeof FALLBACK | null = null;
const pal = () => (cached ??= palette());

// Bar timestamps are exchange-local wall-clock times; feed them as if UTC so the axis shows local time.
function toTime(ts: string): UTCTimestamp {
  return (Date.parse(ts.length <= 10 ? ts + "T00:00:00Z" : ts + "Z") / 1000) as UTCTimestamp;
}

type Line = { key: string; color: string; values: Num[]; kind?: "hist" };

function overlayLines(ov: Overlay[], close: number[]): Line[] {
  const out: Line[] = [];
  if (ov.includes("MA")) {
    [5, 10, 20, 60].forEach((n, i) => out.push({ key: `MA${n}`, color: [pal().l1, pal().l2, pal().l3, pal().l4][i], values: sma(close, n) }));
  }
  if (ov.includes("EMA")) {
    out.push({ key: "EMA12", color: "#fbbf24", values: ema(close, 12) });
    out.push({ key: "EMA26", color: "#60a5fa", values: ema(close, 26) });
  }
  if (ov.includes("BOLL")) {
    const b = boll(close, 20, 2);
    out.push({ key: "UB", color: "#e879f9", values: b.upper }, { key: "MID", color: "#94a3b8", values: b.mid }, { key: "LB", color: "#e879f9", values: b.lower });
  }
  return out;
}

function subLines(ind: SubInd, bars: Bars["bars"]): Line[] {
  const close = bars.map((b) => b[4]), high = bars.map((b) => b[2]), low = bars.map((b) => b[3]);
  if (ind === "MACD") {
    const m = macd(close);
    return [
      { key: "MACD", color: "", values: m.hist, kind: "hist" },
      { key: "DIF", color: pal().l1, values: m.dif },
      { key: "DEA", color: pal().l2, values: m.dea },
    ];
  }
  if (ind === "KDJ") {
    const k = kdj(high, low, close);
    return [{ key: "K", color: pal().l1, values: k.k }, { key: "D", color: pal().l2, values: k.d }, { key: "J", color: pal().l3, values: k.j }];
  }
  if (ind === "RSI") {
    return [{ key: "RSI6", color: pal().l1, values: rsi(close, 6) }, { key: "RSI12", color: pal().l2, values: rsi(close, 12) }, { key: "RSI24", color: pal().l3, values: rsi(close, 24) }];
  }
  const vol = bars.map((b) => b[5] ?? 0);
  return [
    { key: "VOL", color: "", values: vol, kind: "hist" },
    { key: "MA5", color: pal().l1, values: sma(vol, 5) },
    { key: "MA10", color: pal().l2, values: sma(vol, 10) },
  ];
}

const fmtV = (v: Num | undefined, d = 2) => {
  if (v == null || !Number.isFinite(v)) return "—";
  const a = Math.abs(v);
  if (a >= 1e8) return (v / 1e8).toFixed(2) + "亿";
  if (a >= 1e4) return (v / 1e4).toFixed(2) + "万";
  return v.toFixed(d);
};

function baseOptions(showTime: boolean, intraday: boolean, logo: boolean, priceFormatter?: (v: number) => string) {
  return {
    autoSize: true,
    layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: pal().text, fontSize: 11,
      attributionLogo: logo, // lightweight-charts (Apache-2.0) attribution: kept once, on the main pane
      fontFamily: '"JetBrains Mono","SF Mono",ui-monospace,Menlo,Consolas,monospace' },
    grid: { vertLines: { color: pal().grid }, horzLines: { color: pal().grid } },
    crosshair: { mode: CrosshairMode.Normal,
      vertLine: { color: pal().cross, labelBackgroundColor: pal().line, style: LineStyle.Dashed },
      horzLine: { color: pal().cross, labelBackgroundColor: pal().line, style: LineStyle.Dashed } },
    rightPriceScale: { borderColor: pal().line, minimumWidth: 84 },
    timeScale: { borderColor: pal().line, visible: showTime, timeVisible: intraday, secondsVisible: false, rightOffset: 4 },
    localization: { locale: "zh-CN", ...(priceFormatter ? { priceFormatter } : {}) },
    handleScale: { axisPressedMouseMove: { time: true, price: false } },
  };
}

export default function KLine({ data, overlays, sub }: { data: Bars; overlays: Overlay[]; sub: SubInd }) {
  const mainBox = useRef<HTMLDivElement>(null);
  const subBox = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const bars = data.bars;
  const intraday = data.freq === "5m";

  const close = useMemo(() => bars.map((b) => b[4]), [bars]);
  const ovl = useMemo(() => overlayLines(overlays, close), [overlays, close]);
  const sbl = useMemo(() => subLines(sub, bars), [sub, bars]);

  useEffect(() => {
    if (!mainBox.current || !subBox.current || bars.length === 0) return;
    const times = bars.map((b) => toTime(b[0]));
    const idxOf = new Map(times.map((t, i) => [t as number, i]));

    const main = createChart(mainBox.current, baseOptions(false, intraday, true));
    const subc = createChart(subBox.current, baseOptions(true, intraday, false, sub === "VOL" ? (v) => fmtV(v, 0) : undefined));
    const candles = main.addCandlestickSeries({
      upColor: pal().up, downColor: pal().down, borderUpColor: pal().up, borderDownColor: pal().down, wickUpColor: pal().up, wickDownColor: pal().down,
      priceLineColor: pal().cross, priceLineStyle: LineStyle.Dotted,
    });
    const narrow = mainBox.current.clientWidth < 600; // phone: legend wraps to 2–3 lines, keep candles below it
    candles.priceScale().applyOptions({ scaleMargins: { top: narrow ? 0.2 : 0.08, bottom: 0.06 } });
    candles.setData(bars.map(([t, o, h, l, c], i) => ({ time: times[i], open: o, high: h, low: l, close: c })));

    const addLines = (chart: IChartApi, lines: Line[]) => {
      let first: ISeriesApi<SeriesType> | null = null;
      for (const ln of lines) {
        if (ln.kind === "hist") {
          const s = chart.addHistogramSeries({ priceLineVisible: false, lastValueVisible: false, priceFormat: ln.key === "VOL" ? { type: "custom", formatter: (v: number) => fmtV(v, 0), minMove: 1 } : { type: "price", precision: 3, minMove: 0.001 } });
          s.setData(ln.values.map((v, i) => {
            const up = ln.key === "VOL" ? bars[i][4] >= bars[i][1] : (v ?? 0) >= 0;
            return { time: times[i], value: v ?? 0, color: up ? pal().up + (ln.key === "VOL" ? "b0" : "") : pal().down + (ln.key === "VOL" ? "b0" : "") };
          }));
          first ??= s;
        } else {
          const s = chart.addLineSeries({ color: ln.color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
          s.setData(ln.values.flatMap((v, i) => (v == null ? [] : [{ time: times[i], value: v }])));
          first ??= s;
        }
      }
      return first;
    };
    addLines(main, ovl);
    const subFirst = addLines(subc, sbl);
    if (sub === "KDJ" || sub === "RSI") {
      const ref = subc.addLineSeries({ color: "transparent", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      ref.setData(times.map((t) => ({ time: t, value: 50 })));
      [20, 80].forEach((p) => ref.createPriceLine({ price: p, color: pal().line, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: false, title: "" }));
    }

    // keep both panes on the same logical range
    let syncing = false;
    const link = (a: IChartApi, b: IChartApi) => a.timeScale().subscribeVisibleLogicalRangeChange((r: LogicalRange | null) => {
      if (!r || syncing) return;
      syncing = true; b.timeScale().setVisibleLogicalRange(r); syncing = false;
    });
    link(main, subc); link(subc, main);

    // shared crosshair + legend
    main.subscribeCrosshairMove((p) => {
      const i = p.time != null ? idxOf.get(p.time as number) : undefined;
      setHover(i ?? null);
      if (i != null && subFirst) subc.setCrosshairPosition(0, p.time!, subFirst); else subc.clearCrosshairPosition();
    });
    subc.subscribeCrosshairMove((p) => {
      const i = p.time != null ? idxOf.get(p.time as number) : undefined;
      setHover(i ?? null);
      if (i != null) main.setCrosshairPosition(bars[i][4], p.time!, candles); else main.clearCrosshairPosition();
    });

    const visible = narrow ? (intraday ? 96 : 80) : intraday ? 240 : 150;
    if (bars.length > visible) main.timeScale().setVisibleLogicalRange({ from: bars.length - visible, to: bars.length + 3 });
    else main.timeScale().fitContent();

    return () => { main.remove(); subc.remove(); };
  }, [bars, ovl, sbl, sub, intraday]);

  const i = hover ?? bars.length - 1;
  const b = bars[i];
  const prev = i > 0 ? bars[i - 1][4] : b?.[1];
  const chg = b && prev ? (b[4] / prev - 1) * 100 : null;
  const cls = chg == null ? "" : chg > 0 ? "up" : chg < 0 ? "down" : "flat";

  return (
    <div className="kline">
      {b && (
        <div className="legend top">
          <span>{b[0].replace("T", " ").slice(0, intraday ? 16 : 10)}</span>
          <span>开 <b className={cls}>{fmtV(b[1])}</b></span>
          <span>高 <b className={cls}>{fmtV(b[2])}</b></span>
          <span>低 <b className={cls}>{fmtV(b[3])}</b></span>
          <span>收 <b className={cls}>{fmtV(b[4])}</b></span>
          <span className={cls}>{chg == null ? "" : (chg >= 0 ? "+" : "") + chg.toFixed(2) + "%"}</span>
          {ovl.map((l) => <span key={l.key} style={{ color: l.color }}>{l.key} {fmtV(l.values[i])}</span>)}
        </div>
      )}
      <div className="main-c" ref={mainBox} />
      <div style={{ position: "relative" }}>
        <div className="legend" style={{ top: 4 }}>
          <span>{sub}{sub === "MACD" ? "(12,26,9)" : sub === "KDJ" ? "(9,3,3)" : sub === "RSI" ? "(6,12,24)" : ""}</span>
          {sbl.map((l) => (
            <span key={l.key} style={{ color: l.color || undefined }} className={l.color ? "" : (l.values[i] ?? 0) >= 0 && (l.key !== "VOL" || (b && b[4] >= b[1])) ? "up" : "down"}>
              {l.key} {fmtV(l.values[i], sub === "VOL" ? 0 : sub === "MACD" ? 3 : 2)}
            </span>
          ))}
        </div>
        <div className="sub-c" ref={subBox} />
      </div>
    </div>
  );
}
