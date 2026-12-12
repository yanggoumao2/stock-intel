import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { dir, fmtNum, fmtPrice, type WatchQuote, type WatchRow } from "../api";
import { MarketTag, Pct, Sparkline } from "./ui";

export type Row = WatchRow & Partial<WatchQuote>;

export function mergeQuotes(watch: WatchRow[], quotes: WatchQuote[] | null): Row[] {
  return watch.map((w) => ({ ...w, ...quotes?.find((q) => q.symbol === w.symbol) }));
}

type Key = "name" | "last" | "change_pct" | "amount" | "volume";
const COLS: { key: Key; label: string; r?: boolean; m?: boolean }[] = [
  { key: "name", label: "名称 / 代码" },
  { key: "last", label: "最新", r: true },
  { key: "change_pct", label: "涨跌幅", r: true },
  { key: "amount", label: "成交额", r: true },
  { key: "volume", label: "成交量", r: true },
];

export function QuoteTable({ rows, compact }: { rows: Row[]; compact?: boolean }) {
  const [sort, setSort] = useState<{ k: Key; d: 1 | -1 } | null>(null);
  const nav = useNavigate();
  const sorted = useMemo(() => {
    if (!sort) return rows;
    return [...rows].sort((a, b) => {
      const x = a[sort.k], y = b[sort.k];
      if (x == null) return 1;
      if (y == null) return -1;
      return (x > y ? 1 : x < y ? -1 : 0) * sort.d;
    });
  }, [rows, sort]);
  const click = (k: Key) => setSort((s) => (s?.k === k ? (s.d === -1 ? { k, d: 1 } : null) : { k, d: -1 }));

  return (
    <>
      <div className="tbl-wrap as-cards">
        <table className="tbl">
          <thead>
            <tr>
              {COLS.filter((c) => !compact || c.key !== "volume").map((c) => (
                <th key={c.key} className={`sortable ${c.r ? "r" : ""} ${sort?.k === c.key ? "sorted" : ""}`} onClick={() => click(c.key)}>
                  {c.label}{sort?.k === c.key ? (sort.d === -1 ? " ↓" : " ↑") : ""}
                </th>
              ))}
              <th className="r">走势</th>
              {!compact && <th className="r">日期</th>}
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={r.symbol} className="click" onClick={() => nav(`/s/${r.symbol}`)}>
                <td>
                  <div className="nm-cell">
                    <span>{r.name || r.symbol}</span>
                    <span className="sy">{r.symbol}</span>
                  </div>
                </td>
                <td className={`r ${r.change_pct == null ? "" : dir(r.change_pct)}`}>{fmtPrice(r.last)}</td>
                <td className="r"><Pct v={r.change_pct} pill /></td>
                <td className="r">{fmtNum(r.amount)}</td>
                {!compact && <td className="r">{fmtNum(r.volume, 0)}</td>}
                <td className="r" style={{ width: 110 }}>{r.spark && r.spark.length > 1 ? <Sparkline data={r.spark} w={100} h={26} fill={false} /> : <span className="dim">—</span>}</td>
                {!compact && <td className="r dim xs">{r.date?.slice(5) ?? "—"}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="cards">
        {rows.map((r) => (
          <Link key={r.symbol} to={`/s/${r.symbol}`} className="qcard">
            <div style={{ minWidth: 0 }}>
              <div className="nm ellipsis">{r.name || r.symbol}</div>
              <div className="sy">{r.market && <MarketTag market={r.market} />}{r.symbol}</div>
            </div>
            <div>{r.spark && r.spark.length > 1 ? <Sparkline data={r.spark} w={64} h={26} fill={false} /> : null}</div>
            <div style={{ textAlign: "right" }}>
              <div className="px num">{fmtPrice(r.last)}</div>
              <Pct v={r.change_pct} pill />
            </div>
          </Link>
        ))}
      </div>
    </>
  );
}

/** Color intensity saturates at ±5 %; tile size grows with turnover (log scale). */
function heatColor(p: number | null | undefined): string {
  if (p == null) return "#1b2238";
  const t = Math.min(Math.abs(p) / 5, 1);
  const [r, g, b] = p >= 0 ? [255, 77, 94] : [31, 210, 138];  // --up / --down
  const base = [16, 20, 38];                                   // near --panel-2
  const mix = (a: number, c: number) => Math.round(a + (c - a) * (0.25 + 0.6 * t));
  return p === 0 ? "#252c44" : `rgb(${mix(base[0], r)},${mix(base[1], g)},${mix(base[2], b)})`;
}

export function Heatmap({ rows }: { rows: Row[] }) {
  const withAmt = rows.filter((r) => r.change_pct != null);
  if (withAmt.length === 0) return null;
  const amts = withAmt.map((r) => Math.log10(Math.max(r.amount ?? 1, 1)));
  const lo = Math.min(...amts), hi = Math.max(...amts);
  return (
    <div className="heat">
      {withAmt.map((r, i) => (
        <Link key={r.symbol} to={`/s/${r.symbol}`} style={{ background: heatColor(r.change_pct), flexGrow: 1 + (hi > lo ? ((amts[i] - lo) / (hi - lo)) * 2 : 0) }}
          title={`${r.name} ${r.symbol}`}>
          <span className="nm ellipsis">{r.name || r.symbol}</span>
          <span className="v">{r.change_pct! > 0 ? "+" : ""}{r.change_pct!.toFixed(2)}%</span>
        </Link>
      ))}
    </div>
  );
}
