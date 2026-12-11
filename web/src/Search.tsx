import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type SecurityHit } from "./api";

export default function Search() {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SecurityHit[]>([]);
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  const seq = useRef(0);

  useEffect(() => {
    const term = q.trim();
    if (!term) return setHits([]);
    const n = ++seq.current;
    const t = setTimeout(() => {
      api.search(term).then((h) => n === seq.current && setHits(h)).catch(() => {});
    }, 200);
    return () => clearTimeout(t);
  }, [q]);

  const go = (symbol: string) => {
    setQ("");
    setOpen(false);
    nav(`/s/${symbol}`);
  };

  return (
    <div className="search">
      <input
        value={q}
        placeholder="代码或名称：600519 / 腾讯 / AAPL"
        onChange={(e) => { setQ(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === "Enter") go(hits[0]?.symbol ?? q.trim());
        }}
      />
      {open && hits.length > 0 && (
        <ul className="search-pop">
          {hits.map((h) => (
            <li key={h.symbol} onMouseDown={() => go(h.symbol)}>
              <span>{h.name}</span>
              <span className="muted small">{h.symbol}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
