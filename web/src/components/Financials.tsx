import { useEffect, useState } from "react";
import { Empty, Loading } from "./ui";
import { api, type Fundamentals } from "../api";

export default function Financials({ symbol }: { symbol: string }) {
  const [data, setData] = useState<Fundamentals | null>(null);
  useEffect(() => {
    setData(null);
    api.fundamentals(symbol).then(setData).catch(() => setData({ summary: [], tables: [], source: "" }));
  }, [symbol]);

  if (!data) return <Loading />;
  if (data.tables.length === 0) return <Empty text="暂无财务数据（加入自选后约一分钟内抓取）" />;
  return (
    <div className="fin">
      {data.summary.map((l, i) => <p key={i} className="fin-summary">{l}</p>)}
      {data.tables.map((t) => (
        <div key={t.span} className="fin-table">
          <div className="cap">{t.title}</div>
          <div className="tbl-wrap"><table className="tbl">
            <thead><tr><th>指标</th>{t.periods.map((p) => <th key={p}>{p}</th>)}</tr></thead>
            <tbody>
              {t.rows.map((r) => (
                <tr key={r.metric}>
                  <td>{r.label}</td>
                  {r.values.map((v, i) => <td key={i} className={v.startsWith("-") ? "down" : v.startsWith("+") ? "up" : ""}>{v || "—"}</td>)}
                </tr>
              ))}
            </tbody>
          </table></div>
        </div>
      ))}
      <p className="disclaimer">数据来源：{data.source}。同比由本站程序计算；上年同期为亏损时不计算同比。</p>
    </div>
  );
}
