import { useCallback, useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { api, ApiError, type Me, type WatchRow } from "./api";
import Login from "./pages/Login";
import Home from "./pages/Home";
import Stock from "./pages/Stock";
import Admin from "./pages/Admin";
import Search from "./Search";

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [watch, setWatch] = useState<WatchRow[]>([]);
  const nav = useNavigate();

  const loadWatch = useCallback(() => api.watchlist().then(setWatch).catch(() => setWatch([])), []);

  useEffect(() => {
    api.me().then(setMe).catch((e) => setMe(e instanceof ApiError && e.status === 401 ? null : null));
  }, []);
  useEffect(() => {
    if (me) loadWatch();
  }, [me, loadWatch]);

  if (me === undefined) return <div className="center muted">加载中…</div>;
  if (me === null) return <Login onDone={setMe} />;

  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand">股票情报</Link>
        <Search />
        <nav className="topnav">
          {me.is_admin && <Link to="/admin">管理</Link>}
          <span className="muted">{me.username}</span>
          <button className="link" onClick={() => api.logout().finally(() => { setMe(null); nav("/"); })}>退出</button>
        </nav>
      </header>
      <aside className="side">
        <div className="side-title">自选股</div>
        {watch.length === 0 && <div className="muted small">搜索股票后点“加自选”</div>}
        {watch.map((w) => (
          <Link key={w.symbol} to={`/s/${w.symbol}`} className="watch-row">
            <span>{w.name || w.symbol}</span>
            <span className="muted small">{w.symbol}</span>
          </Link>
        ))}
      </aside>
      <main className="main">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/s/:symbol" element={<Stock watch={watch} onWatchChange={loadWatch} />} />
          <Route path="/admin" element={me.is_admin ? <Admin /> : <Navigate to="/" />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
    </div>
  );
}
