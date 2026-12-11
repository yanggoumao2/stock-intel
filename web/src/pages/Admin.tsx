import { useEffect, useMemo, useState } from "react";
import { api, fmtTime, type FetchRow } from "../api";
import { Async, Panel } from "../components/ui";

export default function Admin() {
  const [note, setNote] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [log, setLog] = useState<FetchRow[] | null>(null);
  const [onlyFail, setOnlyFail] = useState(false);

  const loadLog = () => api.fetchLog().then(setLog).catch(() => setLog([]));
  useEffect(() => { loadLog(); }, []);
  const shown = useMemo(() => log && (onlyFail ? log.filter((r) => !r.ok) : log), [log, onlyFail]);
  const fails = log?.filter((r) => !r.ok).length ?? 0;

  return (
    <div className="page">
      <div className="page-h"><h1>管理后台</h1></div>
      <Panel title="生成邀请码">
        <div className="row wrap">
          <input placeholder="备注（给谁）" value={note} onChange={(e) => setNote(e.target.value)} style={{ maxWidth: 320 }} />
          <button className="primary" onClick={() => { setErr(""); api.invite(note).then((r) => setCode(r.code)).catch((e) => setErr(e.message)); }}>生成</button>
        </div>
        {code && <p className="small">邀请码（只显示一次，7 天有效）：<code className="code">{code}</code></p>}
        {err && <p className="error small">{err}</p>}
      </Panel>
      <Panel
        title="最近抓取记录"
        flush
        extra={
          <>
            <span className="xs mono dim">{log?.length ?? 0} 条 · <span className={fails ? "up" : ""}>失败 {fails}</span></span>
            <div className="seg">
              <button className={!onlyFail ? "on" : ""} onClick={() => setOnlyFail(false)}>全部</button>
              <button className={onlyFail ? "on" : ""} onClick={() => setOnlyFail(true)}>失败</button>
            </div>
            <button className="ghost" onClick={loadLog}>刷新</button>
          </>
        }
      >
        <Async data={shown} empty="暂无记录">
          {(rows) => (
            <div className="tbl-wrap scroll">
              <table className="tbl">
                <thead><tr><th>时间</th><th>任务</th><th>来源</th><th className="r">行数</th><th className="r">耗时</th><th>结果</th></tr></thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      <td className="mono small">{fmtTime(r.started_at).slice(5)}</td>
                      <td className="small">{r.job}</td>
                      <td className="small muted">{r.source}</td>
                      <td className="r">{r.rows}</td>
                      <td className="r">{r.seconds}s</td>
                      <td className={r.ok ? "down small" : "up small"} title={r.error}>{r.ok ? "● 成功" : `● ${r.error.slice(0, 60)}`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Async>
      </Panel>
    </div>
  );
}
