import { useState } from "react";
import { api, fmtTime, type Doc } from "./api";

type Ref = { id: string; kind: string; title: string; url: string; date: string | null };

function withCitations(text: string, refs: Ref[]) {
  const byId = new Map(refs.map((r) => [r.id, r]));
  return text.split(/(\[D\d+\])/g).map((part, i) => {
    const m = part.match(/^\[(D\d+)\]$/);
    const r = m && byId.get(m[1]);
    if (!r) return <span key={i}>{part}</span>;
    return r.url ? (
      <a key={i} className="cite" href={r.url} target="_blank" rel="noreferrer" title={`${r.date ?? ""} ${r.title}`}>{part}</a>
    ) : (
      <span key={i} className="cite" title={`${r.date ?? ""} ${r.title}`}>{part}</span>
    );
  });
}

export default function Brief({ symbol, docs, reload }: { symbol: string; docs: Doc[]; reload: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const latest = docs[0];
  const refs = (latest?.extra.refs as Ref[] | undefined) ?? [];

  const regen = () => {
    setBusy(true);
    setErr("");
    api.regenerateBrief(symbol).then(reload).catch((e) => setErr(e.message)).finally(() => setBusy(false));
  };

  return (
    <div className="brief">
      <div className="row between">
        <span className="muted small">
          {latest ? `${fmtTime(latest.published_at)} · 模型 ${String(latest.extra.model ?? "")} · 只依据本站已抓取的数据` : "还没有简报"}
        </span>
        <button onClick={regen} disabled={busy}>{busy ? "生成中（约半分钟）…" : "重新生成"}</button>
      </div>
      {err && <div className="error small">{err}</div>}
      {latest && (
        <>
          <div className="brief-text">{withCitations(String(latest.extra.content ?? ""), refs)}</div>
          {refs.length > 0 && (
            <details>
              <summary className="muted small">依据的 {refs.length} 条资料</summary>
              <ol className="refs small">
                {refs.map((r) => (
                  <li key={r.id}>
                    [{r.id}] {r.date} {r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.title}</a> : r.title}
                  </li>
                ))}
              </ol>
            </details>
          )}
          <p className="muted small">AI 生成内容可能有误，仅供参考，不构成投资建议。</p>
        </>
      )}
    </div>
  );
}
