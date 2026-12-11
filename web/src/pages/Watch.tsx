import { useState } from "react";
import { useApp } from "../store";
import { Empty, Loading, Panel } from "../components/ui";
import { Heatmap, QuoteTable, mergeQuotes } from "../components/Quotes";

export default function Watch() {
  const { watch, quotes } = useApp();
  const [view, setView] = useState<"table" | "heat">("table");
  const rows = mergeQuotes(watch, quotes);
  const up = rows.filter((r) => (r.change_pct ?? 0) > 0).length;
  const down = rows.filter((r) => (r.change_pct ?? 0) < 0).length;
  const asOf = rows.map((r) => r.date).filter(Boolean).sort().pop();

  return (
    <div className="page">
      <div className="page-h">
        <h1>自选股</h1>
        <span className="sub">{watch.length} 只 · <span className="up">涨 {up}</span> · <span className="down">跌 {down}</span>{asOf ? ` · ${asOf}` : ""}</span>
        <div className="seg" style={{ marginLeft: "auto" }}>
          <button className={view === "table" ? "on" : ""} onClick={() => setView("table")}>列表</button>
          <button className={view === "heat" ? "on" : ""} onClick={() => setView("heat")}>热力图</button>
        </div>
      </div>
      <Panel flush>
        {watch.length === 0 ? <Empty text="还没有自选股：搜索股票，进入详情页点“加自选”" /> :
          quotes === null ? <Loading /> :
          view === "heat" ? (rows.some((r) => r.change_pct != null) ? <Heatmap rows={rows} /> : <Empty text="暂无行情数据" />) :
          <QuoteTable rows={rows} />}
      </Panel>
    </div>
  );
}
