import { Link } from "react-router-dom";
import { fmtNum, fmtPrice, safeUrl, type LhbRow } from "../api";
import { Pct } from "./ui";

const signed = (n: number | null | undefined) => (n == null ? "" : n > 0 ? "up" : n < 0 ? "down" : "");

/** `withDate` shows the listing date (per-stock history) instead of the stock name column. */
export default function LhbTable({ rows, withDate }: { rows: LhbRow[]; withDate?: boolean }) {
  return (
    <>
      <div className="tbl-wrap as-cards">
        <table className="tbl">
          <thead>
            <tr>
              <th>{withDate ? "日期" : "股票"}</th>
              <th className="r">收盘</th>
              <th className="r">涨跌幅</th>
              <th className="r">龙虎榜净买</th>
              <th className="r">买入</th>
              <th className="r">卖出</th>
              <th className="r">成交额</th>
              <th>上榜原因</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={`${r.symbol}-${r.date ?? ""}-${i}`}>
                <td>
                  {withDate ? <span className="mono small">{r.date ?? "—"}</span> : (
                    <Link to={`/s/${r.symbol}`} className="nm-cell" style={{ color: "var(--text)" }}>
                      <span>{r.name || r.symbol}</span><span className="sy">{r.symbol}</span>
                    </Link>
                  )}
                </td>
                <td className="r">{fmtPrice(r.close)}</td>
                <td className="r"><Pct v={r.change_pct} pill /></td>
                <td className={`r ${signed(r.net_buy)}`}>{fmtNum(r.net_buy)}</td>
                <td className="r">{fmtNum(r.buy)}</td>
                <td className="r">{fmtNum(r.sell)}</td>
                <td className="r">{fmtNum(r.turnover_amount)}</td>
                <td className="small muted" style={{ minWidth: 200 }}>
                  {safeUrl(r.url) ? <a href={safeUrl(r.url)} target="_blank" rel="noreferrer">{r.reason || "详情"}</a> : r.reason || "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="cards">
        {rows.map((r, i) => (
          <Link key={`${r.symbol}-${r.date ?? ""}-${i}`} to={`/s/${r.symbol}`} className="qcard" style={{ gridTemplateColumns: "minmax(0,1fr) auto" }}>
            <div style={{ minWidth: 0 }}>
              <div className="nm ellipsis">{withDate ? r.date : r.name || r.symbol}</div>
              <div className="sy">{withDate ? "" : r.symbol}</div>
              <div className="xs muted" style={{ marginTop: 4, lineHeight: 1.45 }}>{r.reason || ""}</div>
            </div>
            <div style={{ textAlign: "right" }}>
              <Pct v={r.change_pct} pill />
              <div className="xs muted" style={{ marginTop: 6 }}>净买 <span className={`num ${signed(r.net_buy)}`}>{fmtNum(r.net_buy)}</span></div>
            </div>
          </Link>
        ))}
      </div>
    </>
  );
}
