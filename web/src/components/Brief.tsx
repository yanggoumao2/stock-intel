import { useState } from "react";
import { api, fmtPrice, fmtTime, safeUrl, type Doc } from "../api";
import { parseStructured, shortDate, splitFacts, tagLabel, type Fact, type StructuredBrief } from "../lib/brief";
import { ExplainerButton, NO_FORECAST, Term, hasExplainer, hasTerm } from "./Term";
import type { AlertPreset } from "./AlertForm";

type Ref = { id: string; kind: string; title: string; url: string; date: string | null };

const GUIDE_KEY = "si.guide.brief.v1";

function withCitations(text: string, refs: Ref[]) {
  const byId = new Map(refs.map((r) => [r.id, r]));
  // citations look like [D3] or a range [D1-D8]; a range links to its first item and lists all in the tooltip
  return text.split(/(\[D\d+(?:-D\d+)?\])/g).map((part, i) => {
    const m = part.match(/^\[D(\d+)(?:-D(\d+))?\]$/);
    const ids = m ? Array.from({ length: Math.max(1, (Number(m[2] ?? m[1]) - Number(m[1])) + 1) }, (_, k) => `D${Number(m[1]) + k}`) : [];
    const r = ids.length ? byId.get(ids[0]) : undefined;
    if (r && ids.length > 1) {
      const tip = ids.map((id) => byId.get(id)).filter(Boolean).map((x) => `[${x!.id}] ${x!.date ?? ""} ${x!.title}`).join("\n");
      return <span key={i} className="cite" title={tip}>{part}</span>;
    }
    if (!r) return <span key={i}>{part}</span>;
    return r.url ? (
      <a key={i} className="cite" href={safeUrl(r.url)} target="_blank" rel="noreferrer" title={`${r.date ?? ""} ${r.title}`}>{part}</a>
    ) : (
      <span key={i} className="cite" title={`${r.date ?? ""} ${r.title}`}>{part}</span>
    );
  });
}

function RefList({ refs, ids }: { refs: Ref[]; ids?: boolean }) {
  if (refs.length === 0) return null;
  return (
    <details className="fold">
      <summary className="muted small">依据的 {refs.length} 条资料</summary>
      <ol className="refs small">
        {refs.map((r) => (
          <li key={r.id}>
            {ids ? `[${r.id}] ` : ""}{r.date} {safeUrl(r.url) ? <a href={safeUrl(r.url)} target="_blank" rel="noreferrer">{r.title}</a> : r.title}
          </li>
        ))}
      </ol>
    </details>
  );
}

function Guide() {
  const [shown, setShown] = useState(() => { try { return localStorage.getItem(GUIDE_KEY) !== "1"; } catch { return true; } });
  if (!shown) return null;
  const close = () => { setShown(false); try { localStorage.setItem(GUIDE_KEY, "1"); } catch { /* private mode */ } };
  return (
    <div className="guide" role="note">
      <div className="guide-b">
        <b>这页怎么看</b>
        <ol>
          <li>先看最上面的一句话，了解最近发生了什么。</li>
          <li>再看“发生了什么”，不懂的事件点“这是什么？”。</li>
          <li>想盯某个价位，就点“到这个价提醒我”。这里不告诉你该买还是该卖。</li>
        </ol>
      </div>
      <button className="ghost small" onClick={close}>知道了</button>
    </div>
  );
}

function RangeBar({ value, low, high }: { value: number; low?: number | null; high?: number | null }) {
  const v = Math.min(1, Math.max(0, value));
  return (
    <div className="rangebar" aria-hidden>
      <div className="track"><span className="dot" style={{ left: `${v * 100}%` }} /></div>
      <div className="ends"><span>最低{low != null ? ` ${fmtPrice(low)}` : ""}</span><span>最高{high != null ? ` ${fmtPrice(high)}` : ""}</span></div>
    </div>
  );
}

function FactCard({ f }: { f: Fact }) {
  const extra = (
    <>
      {f.detail && <p className="term-detail">本卡的算法：{f.detail}</p>}
      {!f.detail.includes("不说明以后") && <p className="caveat">{NO_FORECAST}</p>}
    </>
  );
  return (
    <div className="fact">
      <div className="fact-t">{f.text}</div>
      {f.key === "range_60d" && f.value != null && <RangeBar value={f.value} low={f.low} high={f.high} />}
      {hasTerm(f.term) && <div className="fact-q"><Term k={f.term!} extra={extra}>怎么算的</Term></div>}
    </div>
  );
}

function Financials({ s, onOpenFin }: { s: StructuredBrief; onOpenFin?: () => void }) {
  if (s.financials.length === 0) return null;
  return (
    <>
      <h3 className="sec">财务要点{s.financials_period && `（${s.financials_period}）`}</h3>
      <ul className="finlines">
        {s.financials.map((x, i) => (
          <li key={i}>{x.text}{hasTerm(x.term) && <> <Term k={x.term!} icon /></>}</li>
        ))}
      </ul>
      <div className="small muted fin-note">
        {s.financials_period.includes("月累计") && <>数字是<Term k="ytd">累计口径</Term>，</>}<Term k="yoy">同比</Term>指和去年同期比。
        {onOpenFin ? <> 完整报表见 <button className="link small" onClick={onOpenFin}>“财务”页签</button></> : " 完整报表见“财务”页签。"}
      </div>
    </>
  );
}

function StructuredView({ s, onAlert, onOpenFin }: { s: StructuredBrief; onAlert?: (p: AlertPreset) => void; onOpenFin?: () => void }) {
  const { main, more } = splitFacts(s.facts);
  const [showMore, setShowMore] = useState(false);
  return (
    <>
      <p className="headline">{s.headline || "暂时没有一句话总结，下面是程序算出的客观情况。"}</p>

      {main.length > 0 && (
        <div className="facts">
          {main.map((f) => <FactCard key={f.key} f={f} />)}
        </div>
      )}
      {more.length > 0 && (
        showMore
          ? <div className="facts">{more.map((f) => <FactCard key={f.key} f={f} />)}</div>
          : <button className="link small" onClick={() => setShowMore(true)}>更多（估值等）</button>
      )}
      <div className={`asof small ${s.stale ? "stale" : "muted"}`}>
        {s.as_of ? `行情截至 ${s.as_of}` : "暂无行情日期"}
        {s.benchmark && ` · 对比基准 ${s.benchmark.name}`}
        {s.stale && (
          <> · <Term k="stale">可能过期</Term>{s.expected_as_of ? `（最近交易日应为 ${s.expected_as_of}）` : ""}</>
        )}
      </div>

      <Financials s={s} onOpenFin={onOpenFin} />

      <h3 className="sec">发生了什么</h3>
      {s.events.length === 0 ? <div className="muted small">近期没有重要公告或事件。</div> : (
        <ul className="events">
          {s.events.map((e, i) => (
            <li key={`${e.ref}-${i}`}>
              <div className="ev-h">
                <span className="ev-d mono">{shortDate(e.date)}</span>
                <span className={`ev-tag ${e.tag}`} title={e.rule || undefined}>{tagLabel(e.tag)}</span>
                {e.tag !== "none" && <Term k="event_tag" icon extra={e.rule ? <p className="term-detail">这条命中的规则：{e.rule}</p> : undefined} />}
              </div>
              <div className="ev-t">{e.title}</div>
              {e.note && <div className="ev-n">{e.note}</div>}
              <div className="ev-a">
                {safeUrl(e.url) && <a className="small" href={safeUrl(e.url)} target="_blank" rel="noreferrer">原文</a>}
                {hasExplainer(e.explainer) && <ExplainerButton k={e.explainer!} />}
              </div>
            </li>
          ))}
        </ul>
      )}
      {s.routine_count > 0 && (
        <div className="muted small">另有 {s.routine_count} 条<Term k="routine">例行公告</Term>，可在“资料”页查看。</div>
      )}

      {s.levels.length > 0 && (
        <>
          <h3 className="sec">关键价位与日期</h3>
          <ul className="levels">
            {s.levels.map((l, i) => (
              <li key={i}>
                <span>{l.label}</span>
                <span className="num">{fmtPrice(l.price)}</span>
                {onAlert && (
                  <button className="small" onClick={() => onAlert({ kind: l.alert_kind, threshold: Number(fmtPrice(l.price)), label: l.label })}>到这个价提醒我</button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}

      {s.gaps.length > 0 && (
        <div className="gaps small">
          <span className="muted">资料不足：</span>{s.gaps.join("；")}
        </div>
      )}
    </>
  );
}

export default function Brief({ symbol, docs, reload, onAlert, onOpenFin }: {
  symbol: string; docs: Doc[]; reload: () => void; onAlert?: (p: AlertPreset) => void; onOpenFin?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const latest = docs[0];
  const refs = (latest?.extra.refs as Ref[] | undefined) ?? [];
  const structured = latest ? parseStructured(latest.extra.structured) : null;
  const llmDown = (latest?.extra.validation as { llm_unavailable?: boolean } | undefined)?.llm_unavailable === true;
  const text = String(latest?.extra.content ?? "");

  const regen = () => {
    setBusy(true);
    setErr("");
    api.regenerateBrief(symbol).then(reload).catch((e) => setErr(e.message)).finally(() => setBusy(false));
  };
  const regenBtn = <button className="ghost small" onClick={regen} disabled={busy}>{busy ? "生成中（约半分钟）…" : "重新生成"}</button>;

  if (!latest) {
    return (
      <div className="brief">
        <div className="row between wrap"><span className="muted small">还没有简报</span>{regenBtn}</div>
        {err && <div className="error small">{err}</div>}
      </div>
    );
  }

  return (
    <div className="brief">
      <Guide />
      {err && <div className="error small">{err}</div>}
      {structured ? (
        <>
          {llmDown && <div className="small muted">本地模型暂时不可用，下面先显示程序算出的事实。</div>}
          <StructuredView s={structured} onAlert={onAlert} onOpenFin={onOpenFin} />
          {text && (
            <details className="fold">
              <summary className="muted small">完整文字版</summary>
              <div className="brief-text">{withCitations(text, refs)}</div>
            </details>
          )}
          <RefList refs={refs} ids />
        </>
      ) : (
        <>
          <div className="brief-text">{withCitations(text, refs)}</div>
          <RefList refs={refs} ids />
        </>
      )}
      <div className="brief-foot">
        <span className="muted xs">{fmtTime(latest.published_at)} 生成 · 只依据本站已抓取的数据</span>
        {regenBtn}
      </div>
      <p className="disclaimer">内容由程序和 AI 根据公开资料整理，可能有误或滞后；不构成投资建议。</p>
    </div>
  );
}
