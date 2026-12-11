import { useEffect, useRef } from "react";
import { createChart, ColorType, type IChartApi, type UTCTimestamp } from "lightweight-charts";
import type { Bars } from "./api";

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// Bar timestamps are exchange-local wall-clock times; feed them as if UTC so the axis shows local time.
function toTime(ts: string): UTCTimestamp {
  return (Date.parse(ts.length <= 10 ? ts + "T00:00:00Z" : ts + "Z") / 1000) as UTCTimestamp;
}

export default function Chart({ data }: { data: Bars | null }) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);

  useEffect(() => {
    if (!box.current || !data) return;
    const up = cssVar("--up"), down = cssVar("--down");
    const c = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: cssVar("--muted") },
      grid: { vertLines: { color: cssVar("--grid") }, horzLines: { color: cssVar("--grid") } },
      rightPriceScale: { borderColor: cssVar("--line") },
      timeScale: { borderColor: cssVar("--line"), timeVisible: data.freq !== "1d" },
      localization: { locale: "zh-CN" },
    });
    chart.current = c;
    const candles = c.addCandlestickSeries({
      upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down,
    });
    const vol = c.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" } });
    c.priceScale("vol").applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    candles.priceScale().applyOptions({ scaleMargins: { top: 0.05, bottom: 0.25 } });
    candles.setData(data.bars.map(([t, o, h, l, cl]) => ({ time: toTime(t), open: o, high: h, low: l, close: cl })));
    vol.setData(data.bars.map(([t, o, , , cl, v]) => ({
      time: toTime(t), value: v ?? 0, color: (cl >= o ? up : down) + "66",
    })));
    if (data.freq === "1d" && data.bars.length > 180) {
      c.timeScale().setVisibleLogicalRange({ from: data.bars.length - 180, to: data.bars.length + 2 });
    } else {
      c.timeScale().fitContent();
    }
    return () => {
      c.remove();
      chart.current = null;
    };
  }, [data]);

  return <div className="chart" ref={box} />;
}
