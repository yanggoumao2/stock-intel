import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtNum, fmtTime, type Doc } from "../api";

export default function Home() {
  const [flash, setFlash] = useState<Doc[] | null>(null);
  const [lhb, setLhb] = useState<Doc[] | null>(null);

  useEffect(() => {
    const load = () => {
      api.feed("flash").then(setFlash).catch(() => setFlash([]));
      api.feed("lhb").then(setLhb).catch(() => setLhb([]));
    };
    load();
    const t = setInterval(load, 60_000);
    return () => clearInterval(t);
  }, []);

  return (
    <div className="grid2">
      <section className="card">
        <h2>财经快讯 <span className="muted small">财联社 · 每 5 分钟更新</span></h2>
        {flash === null ? <div className="muted">加载中…</div> : flash.length === 0 ? <div className="muted">暂无数据</div> : (
          <ul className="feed">
            {flash.map((d, i) => (
              <li key={i}>
                <span className="time">{fmtTime(d.published_at).slice(5)}</span>
                <span>{String(d.extra.content || d.title)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="card">
        <h2>龙虎榜 <span className="muted small">东方财富 · 交易日 18:30 后</span></h2>
        {lhb === null ? <div className="muted">加载中…</div> : lhb.length === 0 ? <div className="muted">暂无数据</div> : (
          <table className="table">
            <thead><tr><th>股票</th><th>涨跌幅</th><th>净买额</th><th>解读</th></tr></thead>
            <tbody>
              {lhb.map((d, i) => {
                const chg = d.extra["涨跌幅"] as number | null;
                return (
                  <tr key={i}>
                    <td><Link to={`/s/${d.symbol}`}>{d.symbol}</Link></td>
                    <td className={chg == null ? "" : chg >= 0 ? "up" : "down"}>{chg == null ? "—" : chg.toFixed(2) + "%"}</td>
                    <td>{fmtNum(d.extra["龙虎榜净买额"] as number | null)}</td>
                    <td className="small">{d.title.replace("龙虎榜：", "")}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
