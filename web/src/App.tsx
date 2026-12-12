import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, fmtPrice, type Me, type Overview, type WatchQuote, type WatchRow } from "./api";
import { AppCtx, inApp, type AppState } from "./store";
import { BrandMark, Icon, Pct, usePoll } from "./components/ui";
import Search from "./components/Search";
import Login from "./pages/Login";
import Home from "./pages/Home";
import Watch from "./pages/Watch";
import Stock from "./pages/Stock";
import Lhb from "./pages/Lhb";
import Alerts from "./pages/Alerts";
import MePage from "./pages/MePage";
import Admin from "./pages/Admin";
import ConnectPhone from "./pages/ConnectPhone";
import { shell, useNativeNotifications } from "./lib/native";

function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);
  // Beijing wall clock regardless of the viewer's timezone
  const bj = new Date(now.getTime() + (now.getTimezoneOffset() + 480) * 60000);
  const hm = bj.getHours() * 60 + bj.getMinutes();
  const wd = bj.getDay();
  const open = wd >= 1 && wd <= 5 && ((hm >= 570 && hm < 690) || (hm >= 780 && hm < 900));
  const p = (n: number) => String(n).padStart(2, "0");
  return (
    <span className="clock" title="北京时间；绿点表示 A 股交易时段">
      <span className={`dot ${open ? "live" : ""}`} />
      {open ? "交易中" : "休市"} · {p(bj.getHours())}:{p(bj.getMinutes())}:{p(bj.getSeconds())} CST
    </span>
  );
}

function Ticker({ ov }: { ov: Overview | null }) {
  if (!ov || ov.indices.length === 0) return null;
  return (
    <div className="ticker">
      {ov.indices.map((i) => (
        <Link key={i.symbol} to="/" className="ticker-item">
          <span>{i.name}</span>
          <span className="num">{fmtPrice(i.last)}</span>
          <Pct v={i.change_pct} />
        </Link>
      ))}
    </div>
  );
}

function Rail({ quotes, watch }: { quotes: WatchQuote[] | null; watch: WatchRow[] }) {
  const loc = useLocation();
  const rows: (WatchRow & Partial<WatchQuote>)[] = watch.map((w) => ({ ...w, ...quotes?.find((q) => q.symbol === w.symbol) }));
  return (
    <aside className="rail">
      <div className="rail-h"><h3>自选 · {watch.length}</h3><Link to="/watch" className="xs">全部 ›</Link></div>
      {rows.length === 0 && <div className="empty">搜索股票后点“加自选”</div>}
      {rows.map((r) => (
        <Link key={r.symbol} to={`/s/${r.symbol}`} className={`rail-row ${loc.pathname === `/s/${r.symbol}` ? "active" : ""}`}>
          <div style={{ minWidth: 0 }}>
            <div className="nm ellipsis">{r.name || r.symbol}</div>
            <div className="sy">{r.symbol}</div>
          </div>
          <div>{r.spark && r.spark.length > 1 ? <MiniSpark data={r.spark} /> : null}</div>
          <div style={{ textAlign: "right" }}>
            <div className="px num">{fmtPrice(r.last)}</div>
            <Pct v={r.change_pct} />
          </div>
        </Link>
      ))}
    </aside>
  );
}

function MiniSpark({ data }: { data: number[] }) {
  const lo = Math.min(...data), hi = Math.max(...data), s = hi - lo || 1;
  const d = data.map((v, i) => `${i ? "L" : "M"}${((i / (data.length - 1)) * 56).toFixed(1)},${(2 + (1 - (v - lo) / s) * 18).toFixed(1)}`).join("");
  return <svg width="56" height="22" viewBox="0 0 56 22"><path d={d} fill="none" strokeWidth="1.2" stroke={data[data.length - 1] >= data[0] ? "var(--up)" : "var(--down)"} /></svg>;
}

function UserMenu({ me, logout }: { me: Me; logout: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  return (
    <div className="menu user-menu" ref={ref}>
      <button className="ghost user-btn" onClick={() => setOpen(!open)}><Icon name="user" size={16} />{me.username}</button>
      {open && (
        <div className="menu-pop" onClick={() => setOpen(false)}>
          <Link to="/me">账号与设备</Link>
          <Link to="/connect-phone">连接手机</Link>
          {me.is_admin && <Link to="/admin">管理后台</Link>}
          <button onClick={logout}>退出登录</button>
        </div>
      )}
    </div>
  );
}

/** Back button for pages that are not one of the bottom tabs (stock detail, admin). */
function BackButton() {
  const loc = useLocation();
  const nav = useNavigate();
  const isTab = loc.pathname === "/" || NAV.some((n) => n.to !== "/" && loc.pathname === n.to) || loc.pathname === "/me";
  if (isTab) return null;
  // react-router stores its position in history.state.idx; 0 means this page was opened directly.
  const canGoBack = ((window.history.state as { idx?: number } | null)?.idx ?? 0) > 0;
  return (
    <button className="ghost back-btn" aria-label="返回" onClick={() => (canGoBack ? nav(-1) : nav("/"))}>
      <Icon name="back" size={20} />
    </button>
  );
}

/** Full-screen toggle (browser Fullscreen API; the desktop app also maps F11). Hidden in the Android
 *  app, whose WebView does not support element full screen. */
function FullscreenButton() {
  const [on, setOn] = useState(() => Boolean(document.fullscreenElement));
  useEffect(() => {
    const sync = () => setOn(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);
  if (!document.fullscreenEnabled || shell().kind === "android") return null;
  const toggle = () => {
    const p = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
    p?.catch(() => undefined);
  };
  const label = on ? "退出全屏（Esc）" : "全屏（F11）";
  return (
    <button className="ghost fs-btn" aria-label={label} title={label} onClick={toggle}>
      <Icon name={on ? "compress" : "expand"} />
    </button>
  );
}

const NAV = [
  { to: "/", label: "总览", icon: "home" as const, end: true },
  { to: "/watch", label: "自选", icon: "star" as const },
  { to: "/lhb", label: "龙虎榜", icon: "list" as const },
  { to: "/alerts", label: "提醒", icon: "bell" as const },
];

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [watch, setWatch] = useState<WatchRow[]>([]);
  const nav = useNavigate();

  useEffect(() => {
    api.me().then(setMe).catch(() => setMe(null));
    if (inApp) document.documentElement.classList.add("in-app");
  }, []);

  if (me === undefined) return <div className="login-wrap"><div className="loading">STOCK INTEL </div></div>;
  if (me === null) return <Login onDone={setMe} />;
  return <Authed me={me} watch={watch} setWatch={setWatch} onLogout={() => api.logout().finally(() => { setMe(null); nav("/"); })} />;
}

function Authed({ me, watch, setWatch, onLogout }: { me: Me; watch: WatchRow[]; setWatch: (w: WatchRow[]) => void; onLogout: () => void }) {
  const reloadWatchRows = useCallback(() => api.watchlist().then(setWatch).catch(() => setWatch([])), [setWatch]);
  useEffect(() => { reloadWatchRows(); }, [reloadWatchRows]);
  const [quotes, reloadQuotes] = usePoll(api.watchQuotes, 60_000, [] as WatchQuote[]);
  const [unreadR, reloadUnread] = usePoll(api.unreadCount, 30_000, { count: 0 });
  const [ov] = usePoll(api.overview, 120_000, { as_of: null, indices: [] } as Overview);
  const unread = unreadR?.count ?? 0;
  useNativeNotifications(unread);

  const state: AppState = useMemo(() => ({
    me, watch, quotes, unread,
    reloadWatch: () => { reloadWatchRows(); reloadQuotes(); },
    reloadUnread, logout: onLogout,
  }), [me, watch, quotes, unread]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    document.title = unread > 0 ? `(${unread}) 股票情报` : "股票情报";
  }, [unread]);

  return (
    <AppCtx.Provider value={state}>
      <div className="shell">
        <header className="topbar">
          <BackButton />
          <Link to="/" className="brand">
            <BrandMark />
            <span className="brand-name">股票情报 <small>TERMINAL</small></span>
          </Link>
          <nav className="topnav">
            {NAV.map((n) => <NavLink key={n.to} to={n.to} end={n.end}>{n.label}</NavLink>)}
            {me.is_admin && <NavLink to="/admin">管理</NavLink>}
          </nav>
          <Search />
          <div className="topbar-r">
            <Clock />
            <FullscreenButton />
            <Link to="/alerts" className="bell" aria-label={`通知，${unread} 条未读`}>
              <Icon name="bell" />
              {unread > 0 && <span className="badge">{unread > 99 ? "99+" : unread}</span>}
            </Link>
            <UserMenu me={me} logout={onLogout} />
          </div>
        </header>
        <Ticker ov={ov} />
        <div className="body">
          <main className="main">
            <Routes>
              <Route path="/" element={<Home overview={ov} />} />
              <Route path="/watch" element={<Watch />} />
              <Route path="/s/:symbol" element={<Stock />} />
              <Route path="/lhb" element={<Lhb />} />
              <Route path="/alerts" element={<Alerts />} />
              <Route path="/me" element={<MePage />} />
              <Route path="/connect-phone" element={<ConnectPhone />} />
              <Route path="/admin" element={me.is_admin ? <Admin meName={me.username} /> : <Navigate to="/" />} />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </main>
          <Rail quotes={quotes} watch={watch} />
        </div>
        <nav className="tabbar">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end}>
              <span className="ico"><Icon name={n.icon} size={21} />{n.to === "/alerts" && unread > 0 && <span className="badge">{unread > 99 ? "99+" : unread}</span>}</span>
              {n.label}
            </NavLink>
          ))}
          <NavLink to="/me"><span className="ico"><Icon name="user" size={21} /></span>我的</NavLink>
        </nav>
      </div>
    </AppCtx.Provider>
  );
}
