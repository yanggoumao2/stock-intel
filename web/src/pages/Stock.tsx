import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api, fmtNum, fmtTime, type Bars, type Doc, type SecurityInfo, type WatchRow } from "../api";
import Chart from "../Chart";
import Brief from "../Brief";
import Financials from "../Financials";

const TABS: { kind: string; label: string; markets?: string[] }[] = [
  { kind: "brief", label: "AI 简报" },
  { kind: "financials", label: "财务" },
  { kind: "announcement", label: "公告", markets: ["SH", "SZ", "BJ"] },
  { kind: "filing", label: "SEC 文件", markets: ["US"] },
  { kind: "news", label: "新闻" },
  { kind: "research", label: "研报", markets: ["SH", "SZ", "BJ"] },
  { kind: "lhb", label: "龙虎榜", markets: ["SH", "SZ", "BJ"] },
];

export default function Stock({ watch, onWatchChange }: { watch: WatchRow[]; onWatchChange: () => void }) {
  const { symbol = "" } = useParams();
  const [info, setInfo] = useState<SecurityInfo | null>(null);
  const [err, setErr] = useState("");
  const [freq, setFreq] = useState("1d");
  const [bars, setBars] = useState<Bars | null>(null);
  const [tab, setTab] = useState("");
  const [docs, setDocs] = useState<Doc[] | null>(null);

  useEffect(() => {
    setInfo(null); setErr(""); setBars(null); setFreq("1d");
    api.security(symbol).then(setInfo).catch((e) => setErr(e.message));
  }, [symbol]);

  const canon = info?.symbol ?? "";
  const tabs = TABS.filter((t) => !t.markets || (info && t.markets.includes(info.market)));
  const isCN = info ? ["SH", "SZ", "BJ"].includes(info.market) : false;

  useEffect(() => {
    if (!canon) return;
    const load = () => api.bars(canon, freq).then(setBars).catch(() => setBars(null));
    load();
    const t = setInterval(load, freq === "1d" ? 300_000 : 60_000);
    return () => clearInterval(t);
  }, [canon, freq]);

  useEffect(() => {
    if (info && !tabs.some((t) => t.kind === tab)) setTab(tabs[0].kind);
  }, [info]); // eslint-disable-line react-hooks/exhaustive-deps

  const loadDocs = () => {
    if (!canon || !tab) return;
    if (tab === "financials") return setDocs([]);
    setDocs(null);
    api.docs(canon, tab).then(setDocs).catch(() => setDocs([]));
  };
  useEffect(loadDocs, [canon, tab]); // eslint-disable-line react-hooks/exhaustive-deps

  if (err) return <div className="card error">{err}</div>;
  if (!info) return <div className="muted">加载中…</div>;

  const watched = watch.some((w) => w.symbol === canon);
  const q = info.quote;
  const toggle = () => (watched ? api.unwatch(canon) : api.watch(canon)).then(onWatchChange);

  return (
    <div className="stock">
      <section className="card head">
        <div>
          <h1>{info.name || canon} <span className="muted">{canon}</span></h1>
          {q ? (
            <div className="quote">
              <span className={`price ${q.change_pct == null ? "" : q.change_pct >= 0 ? "up" : "down"}`}>{q.close.toFixed(2)}</span>
              {q.change_pct != null && <span className={q.change_pct >= 0 ? "up" : "down"}>{q.change_pct >= 0 ? "+" : ""}{q.change_pct.toFixed(2)}%</span>}
              <span className="muted small">{q.date} · 开 {q.open.toFixed(2)} 高 {q.high.toFixed(2)} 低 {q.low.toFixed(2)} · 成交额 {fmtNum(q.amount)} {info.currency}</span>
            </div>
          ) : (
            <div className="muted small">{watched ? "历史行情正在抓取，约一分钟后刷新。" : "加入自选后开始抓取行情。"}</div>
          )}
        </div>
        <button className={watched ? "" : "primary"} onClick={toggle}>{watched ? "移出自选" : "加自选"}</button>
      </section>

      <section className="card">
        <div className="seg">
          <button className={freq === "1d" ? "on" : ""} onClick={() => setFreq("1d")}>日 K</button>
          {isCN && <button className={freq === "5m" ? "on" : ""} onClick={() => setFreq("5m")}>5 分钟</button>}
        </div>
        {bars && bars.bars.length > 0 ? <Chart data={bars} /> : <div className="chart empty muted">暂无行情数据</div>}
        <div className="muted small">日 K 为前复权，数据来自新浪财经{isCN ? "；交易时段每 5 分钟刷新分钟线" : "；收盘后更新"}。</div>
      </section>

      <section className="card">
        <div className="tabs">
          {tabs.map((t) => (
            <button key={t.kind} className={tab === t.kind ? "on" : ""} onClick={() => setTab(t.kind)}>{t.label}</button>
          ))}
        </div>
        {tab === "financials" ? <Financials symbol={canon} /> : docs === null ? <div className="muted">加载中…</div> : tab === "brief" ? (
          <Brief symbol={canon} docs={docs} reload={loadDocs} />
        ) : docs.length === 0 ? (
          <div className="muted">暂无{watched ? "" : "（加入自选后开始抓取新闻、研报和 SEC 文件）"}</div>
        ) : (
          <ul className="docs">
            {docs.map((d, i) => (
              <li key={i}>
                <span className="time">{fmtTime(d.published_at)}</span>
                {d.url ? <a href={d.url} target="_blank" rel="noreferrer">{d.title}</a> : <span>{d.title}</span>}
                {d.kind === "research" && <span className="muted small"> {String(d.extra.org ?? "")} · {String(d.extra.rating ?? "")}</span>}
                {d.kind === "news" && d.extra.origin ? <span className="muted small"> {String(d.extra.origin)}</span> : null}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
