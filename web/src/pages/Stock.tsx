import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api, dir, fmtNum, fmtPrice, fmtTime, safeUrl, type Bars, type Doc, type LhbRow, type SecurityInfo } from "../api";
import { isCN, useApp } from "../store";
import { Async, Icon, Loading, MarketTag, Panel, Pct, useToast } from "../components/ui";
import KLine, { type Overlay, type SubInd } from "../components/KLine";
import Brief from "../components/Brief";
import Financials from "../components/Financials";
import LhbTable from "../components/LhbTable";
import AlertForm, { type AlertPreset } from "../components/AlertForm";
import { Term } from "../components/Term";
import Technicals from "../components/Technicals";

const FREQS = [
  { f: "5m", label: "5分", cn: true },
  { f: "1d", label: "日K" },
  { f: "1w", label: "周K" },
  { f: "1M", label: "月K" },
];
const OVERLAYS: Overlay[] = ["MA", "EMA", "BOLL"];
const SUBS: SubInd[] = ["VOL", "MACD", "KDJ", "RSI"];
const DOC_KINDS = [
  { kind: "announcement", label: "公告", markets: ["SH", "SZ", "BJ"] },
  { kind: "filing", label: "SEC 文件", markets: ["US"] },
  { kind: "news", label: "新闻" },
  { kind: "research", label: "研报", markets: ["SH", "SZ", "BJ"] },
];

function load<T>(key: string, def: T): T {
  try { const v = localStorage.getItem(key); return v ? (JSON.parse(v) as T) : def; } catch { return def; }
}
function save(key: string, v: unknown) {
  try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* private mode */ }
}

function Docs({ symbol, market, watched }: { symbol: string; market: string; watched: boolean }) {
  const kinds = DOC_KINDS.filter((k) => !k.markets || k.markets.includes(market));
  const [kind, setKind] = useState(kinds[0].kind);
  const [docs, setDocs] = useState<Doc[] | null>(null);
  useEffect(() => {
    setDocs(null);
    api.docs(symbol, kind).then(setDocs).catch(() => setDocs([]));
  }, [symbol, kind]);
  return (
    <>
      <div className="subtabs">
        {kinds.map((k) => <button key={k.kind} className={`chip ${kind === k.kind ? "on" : ""}`} onClick={() => setKind(k.kind)}>{k.label}</button>)}
      </div>
      <Async data={docs} empty={watched ? "暂无" : "暂无（加入自选后开始抓取新闻、研报和公告）"}>
        {(ds) => (
          <ul className="docs">
            {ds.map((d, i) => (
              <li key={i}>
                <span className="t">{fmtTime(d.published_at)}</span>
                <span>
                  {safeUrl(d.url) ? <a href={safeUrl(d.url)} target="_blank" rel="noreferrer">{d.title}</a> : d.title}
                  {d.kind === "research" && <span className="meta">{String(d.extra.org ?? "")} · {String(d.extra.rating ?? "")}</span>}
                  {d.kind === "news" && d.extra.origin ? <span className="meta">{String(d.extra.origin)}</span> : null}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </>
  );
}

function StockLhb({ symbol }: { symbol: string }) {
  const [rows, setRows] = useState<LhbRow[] | null>(null);
  useEffect(() => { setRows(null); api.stockLhb(symbol, 30).then(setRows).catch(() => setRows([])); }, [symbol]);
  return <Async data={rows} empty="近期没有上榜记录">{(r) => <div style={{ margin: "0 calc(-1 * var(--s3))" }}><LhbTable rows={r} withDate /></div>}</Async>;
}

function BriefTab({ symbol, onAlert, onOpenFin }: { symbol: string; onAlert: (p: AlertPreset) => void; onOpenFin: () => void }) {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const reload = () => {
    // dev only: ?fixture=brief | brief-stale | brief-legacy shows sample data in the v3 format (stripped from production builds)
    const fx = import.meta.env.DEV ? new URLSearchParams(location.search).get("fixture") : null;
    if (fx?.startsWith("brief")) return import("../dev/briefFixture").then((m) => setDocs(m.briefFixture(fx)));
    return api.docs(symbol, "brief").then(setDocs).catch(() => setDocs([]));
  };
  useEffect(() => { setDocs(null); reload(); }, [symbol]); // eslint-disable-line react-hooks/exhaustive-deps
  return docs === null ? <Loading /> : <Brief symbol={symbol} docs={docs} reload={reload} onAlert={onAlert} onOpenFin={onOpenFin} />;
}

export default function Stock() {
  const { symbol = "" } = useParams();
  const { watch, quotes, reloadWatch } = useApp();
  const [info, setInfo] = useState<SecurityInfo | null>(null);
  const [err, setErr] = useState("");
  const [freq, setFreq] = useState("1d");
  const [bars, setBars] = useState<Bars | null | undefined>(undefined);
  const [overlays, setOverlays] = useState<Overlay[]>(() => load("si.overlays", ["MA"]));
  const [sub, setSub] = useState<SubInd>(() => load("si.sub", "VOL"));
  const [tab, setTab] = useState("brief");
  const [alerting, setAlerting] = useState(false);
  const [preset, setPreset] = useState<AlertPreset | null>(null);
  const [moreInd, setMoreInd] = useState(() => load("si.moreInd", false));
  const [toast, say] = useToast();

  useEffect(() => {
    setInfo(null); setErr(""); setBars(undefined); setFreq("1d"); setTab("brief");
    api.security(symbol).then(setInfo).catch((e) => setErr(e.message));
  }, [symbol]);

  const canon = info?.symbol ?? "";
  const cn = info ? isCN(info.market) : false;

  useEffect(() => {
    if (!canon) return;
    setBars(undefined);
    const ld = () => api.bars(canon, freq).then(setBars).catch(() => setBars(null));
    ld();
    const t = setInterval(ld, freq === "5m" ? 60_000 : 300_000);
    return () => clearInterval(t);
  }, [canon, freq]);

  useEffect(() => save("si.overlays", overlays), [overlays]);
  useEffect(() => save("si.sub", sub), [sub]);
  useEffect(() => save("si.moreInd", moreInd), [moreInd]);

  if (err) return <Panel><div className="empty error">{err}</div></Panel>;
  if (!info) return <Loading />;

  const watched = watch.some((w) => w.symbol === canon);
  const wq = quotes?.find((q) => q.symbol === canon);
  const q = info.quote;
  const last = wq?.last ?? q?.close ?? null;
  const chg = wq?.change_pct ?? q?.change_pct ?? null;
  const d = chg == null ? "" : dir(chg);
  const toggleWatch = () => (watched ? api.unwatch(canon) : api.watch(canon))
    .then(() => { reloadWatch(); say(watched ? "已移出自选" : "已加入自选，行情约一分钟内开始抓取"); })
    .catch((e) => say(e.message));
  const tabs = [
    { k: "brief", label: "AI 简报" },
    { k: "fin", label: "财务" },
    { k: "docs", label: "资料" },
    ...(cn ? [{ k: "lhb", label: "龙虎榜" }] : []),
  ];

  return (
    <div className="page">
      <section className="panel">
        <div className="quote-h">
          <div className="id">
            <h1>{info.name || canon} <MarketTag market={info.market} /></h1>
            <span className="sym">{canon}{info.currency ? ` · ${info.currency}` : ""}</span>
          </div>
          {last != null ? (
            <div className="big">
              <span className={`px num ${d}`}>{fmtPrice(last)}</span>
              <span className={`chg num ${d}`}>
                {chg != null && q && last != null ? `${chg >= 0 ? "+" : ""}${(last - last / (1 + chg / 100)).toFixed(2)} ` : ""}<Pct v={chg} />
              </span>
            </div>
          ) : (
            <div className="muted small">{watched ? "历史行情正在抓取，约一分钟后刷新。" : "加入自选后开始抓取行情。"}</div>
          )}
          {q && (
            <div className="stats num">
              <div><span>开</span><span>{fmtPrice(wq?.open ?? q.open)}</span></div>
              <div><span>高</span><span className="up">{fmtPrice(wq?.high ?? q.high)}</span></div>
              <div><span>低</span><span className="down">{fmtPrice(wq?.low ?? q.low)}</span></div>
              <div><span>日期</span><span>{(wq?.date ?? q.date)?.slice(5)}</span></div>
              <div><span>成交量</span><span>{fmtNum(wq?.volume ?? q.volume, 0)}</span></div>
              <div><span><Term k="amount">成交额</Term></span><span>{fmtNum(wq?.amount ?? q.amount)}</span></div>
            </div>
          )}
          <div className="acts">
            <button className={watched ? "watching" : "primary"} onClick={toggleWatch}>
              <Icon name="star" size={14} />{watched ? "已自选" : "加自选"}
            </button>
            <button onClick={() => { setPreset(null); setAlerting(true); }}><Icon name="bell" size={14} />设提醒</button>
          </div>
        </div>
      </section>

      <section className="panel kline-panel" id="kline-panel">
        <div className="chart-bar">
          <div className="seg">
            {FREQS.filter((f) => !f.cn || cn).map((f) => (
              <button key={f.f} className={freq === f.f ? "on" : ""} onClick={() => setFreq(f.f)}>{f.label}</button>
            ))}
          </div>
          {moreInd ? (
            <>
              <span className="lbl hide-m">主图</span>
              <div className="seg">
                {OVERLAYS.map((o) => (
                  <button key={o} className={overlays.includes(o) ? "on" : ""}
                    onClick={() => setOverlays(overlays.includes(o) ? overlays.filter((x) => x !== o) : [...overlays, o])}>{o}</button>
                ))}
              </div>
              <span className="lbl hide-m">副图</span>
              <div className="seg">
                {SUBS.map((s) => <button key={s} className={sub === s ? "on" : ""} onClick={() => setSub(s)}>{s}</button>)}
              </div>
              <button className="link small" onClick={() => { setMoreInd(false); setOverlays(["MA"]); setSub("VOL"); }}>恢复简洁</button>
            </>
          ) : (
            <>
              <span className="muted small">图上：<Term k="ma">均线</Term> · <Term k="vol">成交量柱</Term></span>
              <button className="link small" onClick={() => setMoreInd(true)}>更多指标</button>
            </>
          )}
        </div>
        {bars === undefined ? <div className="kline"><div className="empty" style={{ display: "grid" }}><Loading /></div></div> :
          bars && bars.bars.length > 0 ? <KLine data={bars} overlays={moreInd ? overlays : ["MA"]} sub={moreInd ? sub : "VOL"} /> :
          <div className="kline"><div className="empty" style={{ display: "grid" }}>暂无行情数据</div></div>}
        <div className="chart-note">
          {freq === "5m" ? "5 分钟线，交易时段每 5 分钟刷新" : <><Term k="fq">前复权</Term>；周 / 月 K 由日 K 聚合</>}，数据来自新浪财经。<Term k="kline">怎么看 K 线</Term>
        </div>
        {moreInd && sub === "MACD" && (
          <div className="chart-note macd-note">
            MACD 副图：柱子在 0 轴上方是红柱、下方是绿柱，柱子变短说明 DIF 和 DEA 两条线在靠近；两条线是 DIF（快）和 DEA（慢）。参数 12、26、9，和常见看盘软件相同。<Term k="macd">详细说明</Term>
          </div>
        )}
      </section>

      <Technicals symbol={canon} cn={cn} watched={watched}
        onAlert={(p) => { setPreset(p); setAlerting(true); }}
        onShowMacd={() => { setMoreInd(true); setSub("MACD"); document.getElementById("kline-panel")?.scrollIntoView({ behavior: "smooth", block: "start" }); }} />

      <section className="panel info-panel">
        <div className="tabs">
          {tabs.map((t) => <button key={t.k} className={tab === t.k ? "on" : ""} onClick={() => setTab(t.k)}>{t.label}</button>)}
        </div>
        <div className="panel-b">
          {tab === "brief" && <BriefTab symbol={canon} onAlert={(p) => { setPreset(p); setAlerting(true); }} onOpenFin={() => setTab("fin")} />}
          {tab === "fin" && <Financials symbol={canon} />}
          {tab === "docs" && <Docs symbol={canon} market={info.market} watched={watched} />}
          {tab === "lhb" && <StockLhb symbol={canon} />}
        </div>
      </section>

      {alerting && (
        <AlertForm symbol={canon} name={info.name} last={last} preset={preset} onClose={() => setAlerting(false)}
          onSaved={() => { setAlerting(false); say("提醒已保存，可在“提醒”页管理"); }} />
      )}
      {toast}
    </div>
  );
}
