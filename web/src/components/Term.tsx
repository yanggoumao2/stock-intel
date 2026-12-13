import { useState, type ReactNode } from "react";
import glossary from "../content/glossary.json";
import explainers from "../content/explainers.json";
import { Modal } from "./ui";

type Entry = { term: string; text: string };
type Card = { title: string; text: string };
const G = glossary as Record<string, Entry>;
const X = explainers as Record<string, Card>;

export function hasTerm(k: string | null | undefined): boolean {
  return !!k && k in G;
}

/** Terse definition of a term, opened by tap (works on phones, unlike hover titles).
 * `extra` adds a short site-specific line such as the formula behind this particular number. */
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
          {extra}
        </Modal>
      )}
    </>
  );
}

export function hasExplainer(k: string | null | undefined): boolean {
  return !!k && k in X;
}

/** "?" definition for an event type. Static text, never model output. */
export function ExplainerButton({ k }: { k: string }) {
  const [open, setOpen] = useState(false);
  const c = X[k];
  if (!c) return null;
  return (
    <>
      <button type="button" className="term icon-only" aria-label={`解释：${c.title}`} onClick={() => setOpen(true)}><span className="q" aria-hidden>?</span></button>
      {open && (
        <Modal title={c.title} onClose={() => setOpen(false)}>
          <p className="term-text">{c.text}</p>
        </Modal>
      )}
    </>
  );
}
