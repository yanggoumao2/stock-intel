import { useEffect, useMemo, useState } from "react";
import { api, fmtNum, type LhbRow } from "../api";
import { Async, Panel } from "../components/ui";
import LhbTable from "../components/LhbTable";

type Sort = "net_buy" | "change_pct" | "turnover_amount";

export default function Lhb() {
  const [dates, setDates] = useState<string[] | null>(null);
  const [date, setDate] = useState<string>("");
  const [rows, setRows] = useState<LhbRow[] | null>(null);
  const [sort, setSort] = useState<Sort>("net_buy");

  useEffect(() => {
    api.lhbDates(30).then((d) => { setDates(d); if (d[0]) setDate(d[0]); else setRows([]); })
      .catch(() => { setDates([]); setRows([]); });
  }, []);

  useEffect(() => {
    if (!date) return;
    setRows(null);
    api.lhb(date).then(setRows).catch(() => setRows([]));
  }, [date]);

  const sorted = useMemo(() => rows && [...rows].sort((a, b) => (b[sort] ?? -Infinity) - (a[sort] ?? -Infinity)), [rows, sort]);
  const net = rows?.reduce((s, r) => s + (r.net_buy ?? 0), 0) ?? 0;
  const buyers = rows?.filter((r) => (r.net_buy ?? 0) > 0).length ?? 0;

  return (
    <div className="page">
      <div className="page-h">
        <h1>龙虎榜</h1>
        <span className="sub">东方财富 · 交易日 18:30 后更新</span>
        {dates && dates.length > 0 && (
          <select value={date} onChange={(e) => setDate(e.target.value)} style={{ width: "auto", marginLeft: "auto" }} className="mono">
            {dates.map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        )}
      </div>
      {rows && rows.length > 0 && (
        <div className="indices kpis">
          <div className="idx"><div className="nm">上榜个股</div><div className="px num">{rows.length}</div></div>
          <div className="idx"><div className="nm">净买入个股</div><div className="px num up">{buyers}</div></div>
          <div className="idx"><div className="nm">净卖出个股</div><div className="px num down">{rows.length - buyers}</div></div>
          <div className={`idx ${net >= 0 ? "up" : "down"}`}><div className="nm">合计净买额</div><div className={`px num ${net >= 0 ? "up" : "down"}`}>{fmtNum(net)}</div></div>
        </div>
      )}
      <Panel
        title={date ? `${date} 上榜明细` : "上榜明细"}
        flush
        extra={
          <div className="seg">
            <button className={sort === "net_buy" ? "on" : ""} onClick={() => setSort("net_buy")}>净买额</button>
            <button className={sort === "change_pct" ? "on" : ""} onClick={() => setSort("change_pct")}>涨跌幅</button>
            <button className={sort === "turnover_amount" ? "on" : ""} onClick={() => setSort("turnover_amount")}>成交额</button>
          </div>
        }
      >
        <Async data={sorted} empty="暂无龙虎榜数据">{(r) => <LhbTable rows={r} />}</Async>
      </Panel>
    </div>
  );
}
