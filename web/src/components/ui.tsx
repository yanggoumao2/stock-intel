import { useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { dir, fmtPct } from "../api";

/* ---------- 界面效果（标准 / 简洁） ---------- */
export type Fx = "full" | "lite";
const FX_KEY = "stockintel.fx";

/** Saved choice, else "lite" when the OS asks for reduced motion, else "full". */
export function readFx(): Fx {
  try {
    const v = localStorage.getItem(FX_KEY);
    if (v === "full" || v === "lite") return v;
  } catch { /* storage blocked */ }
  return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches ? "lite" : "full";
}

export function applyFx(fx: Fx) {
  document.documentElement.dataset.fx = fx;
}

if (typeof document !== "undefined") applyFx(readFx());

/** "界面效果" switch for the 我的 page / user menu: 标准 = animations + scanlines, 简洁 = static. */
export function FxToggle() {
  const [fx, setFx] = useState<Fx>(readFx);
  const pick = (v: Fx) => {
    setFx(v);
    applyFx(v);
    try { localStorage.setItem(FX_KEY, v); } catch { /* ignore */ }
  };
  return (
    <div className="fx-toggle">
      <div className="row between">
        <span>界面效果</span>
        <div className="seg" role="radiogroup" aria-label="界面效果">
          <button role="radio" aria-checked={fx === "full"} className={fx === "full" ? "on" : ""} onClick={() => pick("full")}>标准</button>
          <button role="radio" aria-checked={fx === "lite"} className={fx === "lite" ? "on" : ""} onClick={() => pick("lite")}>简洁</button>
        </div>
      </div>
      <div className="xs muted" style={{ marginTop: 4 }}>简洁：关闭动画和扫描线，更省电。</div>
    </div>
  );
}

type IconName = "home" | "star" | "list" | "bell" | "user" | "search" | "plus" | "trash" | "check" | "x" | "chevron" | "logout" | "shield" | "refresh" | "back" | "expand" | "compress";

const PATHS: Record<IconName, string> = {
  home: "M3 13h4v8H3zM10 8h4v13h-4zM17 3h4v18h-4z",
  star: "M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8L3.5 9.7l5.9-.9z",
  list: "M4 6h16M4 12h16M4 18h10",
  bell: "M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15zM10 20.5a2 2 0 0 0 4 0",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
  plus: "M12 5v14M5 12h14",
  trash: "M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3",
  check: "M5 12.5l4.5 4.5L19 7",
  x: "M6 6l12 12M18 6L6 18",
  chevron: "M9 6l6 6-6 6",
  logout: "M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10",
  shield: "M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6z",
  refresh: "M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7",
  back: "M15 6l-6 6 6 6",
  expand: "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5",
  compress: "M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5",
};

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={PATHS[name]} />
    </svg>
  );
}

export function BrandMark({ className = "brand-mark" }: { className?: string }) {
  return (
    // same drawing as shell-ui/icon.svg (source of the app / tray icons)
    <svg className={className} viewBox="0 0 64 64" aria-hidden>
      <path d="M1 1 H51 L63 13 V63 H13 L1 51 Z" fill="#0a0d1a" stroke="#2a3352" strokeWidth="2" strokeLinejoin="round" />
      <path d="M1 1 H16" stroke="#22e4f5" strokeWidth="2.5" />
      <path d="M12 43 L24 31 L33 38 L49 20" fill="none" stroke="#22e4f5" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="49" cy="20" r="4.5" fill="#ff3dbb" />
      <path d="M14 51 H50" stroke="#2a3352" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  );
}

/** `en` is an optional small English tag after the Chinese title (decoration only, e.g. "WATCHLIST"). */
export function Panel({ title, en, extra, children, flush, className = "" }: {
  title?: ReactNode; en?: string; extra?: ReactNode; children: ReactNode; flush?: boolean; className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      {(title || extra) && (
        <div className="panel-h">
          {title && <h2>{title}{en && <span className="en" aria-hidden>{en}</span>}</h2>}
          {extra && <div className="extra">{extra}</div>}
        </div>
      )}
      <div className={`panel-b ${flush ? "flush" : ""}`}>{children}</div>
    </section>
  );
}

export const Empty = ({ text = "暂无数据" }: { text?: string }) => <div className="empty">{text}</div>;
export const Loading = () => <div className="loading">正在载入 </div>;

/** Renders loading / empty / content for an async list (null = loading, [] or undefined-like = empty). */
export function Async<T>({ data, empty, children }: { data: T[] | null; empty?: string; children: (d: T[]) => ReactNode }) {
  if (data === null) return <Loading />;
  if (data.length === 0) return <Empty text={empty} />;
  return <>{children(data)}</>;
}

export const Pct = ({ v, pill }: { v: number | null | undefined; pill?: boolean }) => (
  <span className={`${pill ? "pct-pill" : "num"} ${dir(v)}`}>{fmtPct(v)}</span>
);

export function MarketTag({ market }: { market: string }) {
  const cls = ["SH", "SZ", "BJ"].includes(market) ? "cn" : market === "HK" ? "hk" : market === "US" ? "us" : "";
  return <span className={`tag ${cls}`}>{market}</span>;
}

export function Sparkline({ data, w = 120, h = 32, base, fill = true }: {
  data: number[]; w?: number; h?: number; base?: number; fill?: boolean;
}) {
  const pts = data.filter((x) => Number.isFinite(x));
  if (pts.length < 2) return <svg className="sk" width={w} height={h} />;
  const ref = base ?? pts[0];
  const lo = Math.min(...pts, ref), hi = Math.max(...pts, ref);
  const span = hi - lo || 1;
  const x = (i: number) => (i / (pts.length - 1)) * w;
  const y = (v: number) => 2 + (1 - (v - lo) / span) * (h - 4);
  const line = pts.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const color = pts[pts.length - 1] >= ref ? "var(--up)" : "var(--down)";
  const id = `g${Math.random().toString(36).slice(2, 8)}`;
  return (
    <svg className="sk" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" height={h} aria-hidden>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={color} stopOpacity="0.22" />
          <stop offset="1" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <line x1="0" x2={w} y1={y(ref)} y2={y(ref)} stroke="var(--line-2)" strokeDasharray="2 3" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      {fill && <path d={`${line}L${w},${h}L0,${h}Z`} fill={`url(#${id})`} />}
      <path d={line} fill="none" stroke={color} strokeWidth="1.4" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  );
}

export function Modal({ title, onClose, children, foot }: { title: string; onClose: () => void; children: ReactNode; foot?: ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  // Portal to <body>: panels use clip-path, which would otherwise clip this fixed overlay.
  return createPortal(
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-label={title}>
        <div className="panel-h"><h2>{title}</h2><div className="extra"><button className="ghost icon" onClick={onClose} aria-label="关闭"><Icon name="x" size={16} /></button></div></div>
        <div className="panel-b">{children}</div>
        {foot && <div className="foot">{foot}</div>}
      </div>
    </div>,
    document.body,
  );
}

export function useToast(): [ReactNode, (msg: string) => void] {
  const [msg, setMsg] = useState("");
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(() => setMsg(""), 2400);
    return () => clearTimeout(t);
  }, [msg]);
  return [msg ? <div className="toast">{msg}</div> : null, setMsg];
}

/** Polls `fn` every `ms` while the page is visible; returns null until the first load, [] style fallback on error. */
export function usePoll<T>(fn: () => Promise<T>, ms: number, fallback: T, deps: unknown[] = []): [T | null, () => void] {
  const [data, setData] = useState<T | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    const load = () => {
      if (document.visibilityState === "hidden") return;
      fn().then((d) => alive && setData(d)).catch(() => alive && setData((cur) => cur ?? fallback));
    };
    load();
    const t = setInterval(load, ms);
    const vis = () => document.visibilityState === "visible" && load();
    document.addEventListener("visibilitychange", vis);
    return () => { alive = false; clearInterval(t); document.removeEventListener("visibilitychange", vis); };
  }, [tick, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps
  return [data, () => setTick((x) => x + 1)];
}
