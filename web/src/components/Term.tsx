import { useState, type ReactNode } from "react";
import glossary from "../content/glossary.json";
import explainers from "../content/explainers.json";
import { Modal } from "./ui";

type Entry = { term: string; text: string; example?: string };
type Card = { title: string; what: string; why: string; watch: string; where: string };
const G = glossary as Record<string, Entry>;
const X = explainers as Record<string, Card>;

/** Same sentence on every event card, kept here so no card can omit it. */
export const EVENT_CAVEAT = "这类事件之后股价涨跌都有可能，要看具体内容。";
export const NO_FORECAST = "这只是描述现状，不说明以后会涨还是会跌。";

export function hasTerm(k: string | null | undefined): boolean {
  return !!k && k in G;
}

/** Plain-language explanation of a term, opened by tap (works on phones, unlike hover titles).
 * `extra` adds a site-specific note such as how this particular number was computed. */
export function Term({ k, children, extra, icon }: { k: string; children?: ReactNode; extra?: ReactNode; icon?: boolean }) {
  const [open, setOpen] = useState(false);
  const e = G[k];
  if (!e) return <>{children}</>;
  return (
    <>
      <button type="button" className={`term ${icon ? "icon-only" : ""}`} onClick={(ev) => { ev.stopPropagation(); setOpen(true); }}
        aria-label={`解释：${e.term}`}>
        {!icon && (children ?? e.term)}<span className="q" aria-hidden>?</span>
      </button>
      {open && (
        <Modal title={e.term} onClose={() => setOpen(false)}>
          <p className="term-text">{e.text}</p>
          {e.example && <p className="term-ex">例：{e.example}</p>}
          {extra}
        </Modal>
      )}
    </>
  );
}

export function hasExplainer(k: string | null | undefined): boolean {
  return !!k && k in X;
}

/** "这是什么？" card for an event type. Static text, never model output. */
export function ExplainerButton({ k }: { k: string }) {
  const [open, setOpen] = useState(false);
  const c = X[k];
  if (!c) return null;
  return (
    <>
      <button type="button" className="link small what" onClick={() => setOpen(true)}>这是什么？</button>
      {open && (
        <Modal title={c.title} onClose={() => setOpen(false)}>
          <dl className="explainer">
            <dt>是什么</dt><dd>{c.what}</dd>
            <dt>为什么有人在意</dt><dd>{c.why}</dd>
            <dt>要注意什么</dt><dd>{c.watch}</dd>
            <dt>去哪看原文</dt><dd>{c.where}</dd>
          </dl>
          <p className="caveat">{EVENT_CAVEAT}</p>
        </Modal>
      )}
    </>
  );
}
