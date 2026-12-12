import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, dir, fmtPrice, fmtTime, type Doc, type Movers, type Overview, type WatchQuote } from "../api";
import { useApp } from "../store";
import { Async, Empty, Loading, Panel, Pct, Sparkline, usePoll } from "../components/ui";
import { Heatmap, QuoteTable, mergeQuotes } from "../components/Quotes";

function Indices({ ov }: { ov: Overview | null }) {
  if (ov === null) return <Loading />;
  if (ov.indices.length === 0) return <Panel><Empty text="暂无指数数据" /></Panel>;
  return (
    <div className="indices">
      {ov.indices.map((i) => {
        const d = i.change_pct == null ? "" : dir(i.change_pct);  // 0 → "flat" (neutral)
        return (
          <div key={i.symbol} className={`idx ${d}`}>
            <div className="nm"><span className="ellipsis">{i.name}</span><span className="region">{i.region}</span></div>
            <div className={`px num ${d}`}>{fmtPrice(i.last)}</div>
            <div className="chg"><Pct v={i.change_pct} /></div>
            <Sparkline data={i.spark} w={160} h={34} />
          </div>
        );
      })}
    </div>
  );
}

function splitFlash(text: string): [string, string] {
  const m = text.match(/^【([^】]{2,60})】(.*)$/s);
  return m ? [m[1], m[2]] : ["", text];
}

export function FlashFeed({ limit }: { limit?: number }) {
  const [flash] = usePoll(() => api.feed("flash"), 60_000, [] as Doc[]);
  const seen = useRef<Set<string> | null>(null);
  const [fresh, setFresh] = useState<Set<string>>(new Set());
  useEffect(() => {
    if (!flash) return;
    const keys = flash.map((d) => `${d.published_at}|${d.title}`);
    if (seen.current) setFresh(new Set(keys.filter((k) => !seen.current!.has(k))));
    seen.current = new Set(keys);
  }, [flash]);
  return (
    <Async data={flash && (limit ? flash.slice(0, limit) : flash)} empty="暂无快讯">
      {(items) => (
        <ul className="flash">
          {items.map((d) => {
            const k = `${d.published_at}|${d.title}`;
            const [head, body] = splitFlash(String(d.extra.content || d.title));
            return (
              <li key={k} className={fresh.has(k) ? "fresh" : ""}>
                <span className="t">{fmtTime(d.published_at).slice(11) || fmtTime(d.published_at).slice(5)}</span>
                <span className="c">{head && <b>{head}　</b>}{body}</span>
              </li>
            );
          })}
        </ul>
      )}
    </Async>
  );
}

function MoverList({ title, rows }: { title: string; rows: WatchQuote[] }) {
  return (
    <div>
      <h4>{title}</h4>
      {rows.length === 0 ? <Empty /> : rows.map((r, i) => (
        <Link key={r.symbol} to={`/s/${r.symbol}`} className="mv">
          <span className="rk">{String(i + 1).padStart(2, "0")}</span>
          <span className="ellipsis">{r.name || r.symbol} <span className="dim xs mono">{r.symbol}</span></span>
          <Pct v={r.change_pct} pill />
        </Link>
      ))}
    </div>
  );
}

export default function Home({ overview }: { overview: Overview | null }) {
  const { watch, quotes } = useApp();
  const [movers] = usePoll(() => api.movers(8), 120_000, { as_of: null, scope: "watchlist", gainers: [], losers: [] } as Movers);
  const [view, setView] = useState<"table" | "heat">("table");
  const rows = mergeQuotes(watch, quotes);

  return (
    <div className="page">
      <Indices ov={overview} />
      <div className="grid-2">
        <div className="col">
          <Panel
            title="自选行情"
            en="WATCHLIST"
            flush
            extra={
              <>
                <span className="dim xs mono hide-m">{watch.length} 只 · 每分钟刷新</span>
                <div className="seg">
                  <button className={view === "table" ? "on" : ""} onClick={() => setView("table")}>列表</button>
                  <button className={view === "heat" ? "on" : ""} onClick={() => setView("heat")}>热力图</button>
                </div>
              </>
            }
          >
            {watch.length === 0 ? <Empty text="还没有自选股：在顶部搜索股票，进入详情页点“加自选”" /> :
              quotes === null ? <Loading /> :
              view === "heat" ? (rows.some((r) => r.change_pct != null) ? <Heatmap rows={rows} /> : <Empty text="暂无行情数据" />) :
              <QuoteTable rows={rows} compact />}
          </Panel>
          <Panel title="涨跌榜" en="MOVERS" flush extra={<span className="dim xs mono">{movers?.scope === "cn" ? "A 股全市场" : "自选范围"}{movers?.as_of ? ` · ${fmtTime(movers.as_of)}` : ""}</span>}>
            {movers === null ? <Loading /> : !movers || (movers.gainers.length === 0 && movers.losers.length === 0) ? <Empty /> : (
              <div className="movers">
                <MoverList title="涨幅前列" rows={movers.gainers} />
                <MoverList title="跌幅前列" rows={movers.losers} />
              </div>
            )}
          </Panel>
        </div>
        <Panel title="财经快讯" en="FLASH" flush extra={<span className="dim xs mono">财联社 · 5 分钟</span>}>
          <FlashFeed />
        </Panel>
      </div>
    </div>
  );
}
