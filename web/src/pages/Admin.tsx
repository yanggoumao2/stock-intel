import { useEffect, useState } from "react";
import { api, fmtTime, type FetchRow } from "../api";

export default function Admin() {
  const [note, setNote] = useState("");
  const [code, setCode] = useState("");
  const [log, setLog] = useState<FetchRow[]>([]);

  useEffect(() => {
    api.fetchLog().then(setLog).catch(() => setLog([]));
  }, []);

  return (
    <div className="stock">
      <section className="card">
        <h2>生成邀请码</h2>
        <div className="row">
          <input placeholder="备注（给谁）" value={note} onChange={(e) => setNote(e.target.value)} />
          <button className="primary" onClick={() => api.invite(note).then((r) => setCode(r.code))}>生成</button>
        </div>
        {code && <p>邀请码（只显示一次，7 天有效）：<code className="code">{code}</code></p>}
      </section>
      <section className="card">
        <h2>最近抓取记录</h2>
        <table className="table">
          <thead><tr><th>时间</th><th>任务</th><th>来源</th><th>行数</th><th>耗时</th><th>结果</th></tr></thead>
          <tbody>
            {log.map((r, i) => (
              <tr key={i}>
                <td className="small">{fmtTime(r.started_at)}</td>
                <td className="small">{r.job}</td>
                <td>{r.source}</td>
                <td>{r.rows}</td>
                <td>{r.seconds}s</td>
                <td className={r.ok ? "" : "down small"} title={r.error}>{r.ok ? "成功" : r.error.slice(0, 60)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
