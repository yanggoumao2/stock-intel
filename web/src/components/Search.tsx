import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type SecurityHit } from "../api";
import { Icon, MarketTag } from "./ui";

/** Symbol search. With `onPick` it acts as a picker (alert form); otherwise it navigates to the stock page. */
export default function Search({ onPick, placeholder = "代码 / 名称  600519 · 腾讯 · AAPL" }: {
  onPick?: (h: SecurityHit) => void; placeholder?: string;
}) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SecurityHit[]>([]);
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState(0);
  const nav = useNavigate();
  const seq = useRef(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const term = q.trim();
    if (!term) { setHits([]); return; }
    const n = ++seq.current;
    const t = setTimeout(() => {
      api.search(term).then((h) => { if (n === seq.current) { setHits(h); setSel(0); } }).catch(() => {});
    }, 180);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    if (onPick) return;
    const k = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA") { e.preventDefault(); input.current?.focus(); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onPick]);

  const go = (h: SecurityHit | undefined) => {
    const symbol = h?.symbol ?? q.trim();
    if (!symbol) return;
    setQ(""); setOpen(false);
    input.current?.blur();
    if (onPick) { if (h) onPick(h); return; }
    nav(`/s/${symbol}`);
  };

  return (
    <div className="search">
      <div className="search-box">
        <Icon name="search" size={15} />
        <input
          ref={input}
          value={q}
          placeholder={placeholder}
          enterKeyHint="search"
          onChange={(e) => { setQ(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, hits.length - 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
            else if (e.key === "Enter") { e.preventDefault(); go(hits[sel]); }
            else if (e.key === "Escape") input.current?.blur();
          }}
        />
        {!onPick && !q && <kbd>/</kbd>}
      </div>
      {open && hits.length > 0 && (
        <ul className="search-pop">
          {hits.map((h, i) => (
            <li key={h.symbol} className={i === sel ? "sel" : ""} onMouseEnter={() => setSel(i)} onMouseDown={() => go(h)}>
              <MarketTag market={h.market} />
              <span className="ellipsis">{h.name}</span>
              <span className="sym">{h.symbol}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
