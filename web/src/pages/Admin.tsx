import { useCallback, useEffect, useMemo, useState } from "react";
import { api, fmtTime, type AdminInvite, type AdminUser, type FetchRow } from "../api";
import { Async, Panel } from "../components/ui";
import { ago } from "../lib/connect";
import "../styles/account.css";

function inviteState(i: AdminInvite): { text: string; live: boolean } {
  if (i.status === "used") return { text: i.used_by ? `已被 ${i.used_by} 使用` : "已使用", live: false };
  if (i.status === "expired") return { text: "已过期或已作废", live: false };
  return { text: "未使用", live: true };
}

/** New admin endpoints send UTC with Z; show it in local wall time. */
function localTime(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString("zh-CN", { hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

/** Admin: switch accounts off / on (switching off signs them out everywhere). */
function UsersPanel({ meName }: { meName: string }) {
  const [rows, setRows] = useState<AdminUser[] | null>(null);
  const [ask, setAsk] = useState<number | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.adminUsers().then(setRows).catch((e) => { setRows([]); setErr((e as Error).message); }), []);
  useEffect(() => { load(); }, [load]);
  const set = (u: AdminUser, disabled: boolean) => {
    setErr("");
    api.setUserDisabled(u.id, disabled).then(() => { setAsk(null); load(); }).catch((e) => setErr((e as Error).message));
  };
  return (
    <Panel title="用户" en="USERS" className="admin-acct" flush extra={<button className="ghost" onClick={load}>刷新</button>}>
      {err && <p className="error small" style={{ padding: "0 var(--s4)" }}>⚠ {err}</p>}
      <Async data={rows} empty="暂无用户">
        {(list) => (
          <div className="tbl-wrap scroll">
            <table className="tbl">
              <thead><tr><th>用户名</th><th>身份</th><th>最近活跃</th><th className="r">在线设备</th><th>状态</th><th className="r">操作</th></tr></thead>
              <tbody>
                {list.map((u) => (
                  <tr key={u.id}>
                    <td>{u.username}</td>
                    <td className="small muted">{u.is_admin ? "管理员" : "受邀用户"}</td>
                    <td className="small muted">{ago(u.last_seen_at) || "—"}</td>
                    <td className="r">{u.sessions}</td>
                    <td className="small">{u.disabled ? <span className="tag off">已停用</span> : "正常"}</td>
                    <td className="r">
                      {u.username === meName ? <span className="xs muted">本人</span>
                        : u.disabled ? <button className="ghost" onClick={() => set(u, false)}>恢复</button>
                        : ask === u.id ? (
                          <span className="confirm-row">
                            <span className="xs">停用后立即下线、不能再登录</span>
                            <button onClick={() => set(u, true)}>确定停用</button>
                            <button className="ghost" onClick={() => setAsk(null)}>取消</button>
                          </span>
                        ) : <button className="ghost" onClick={() => setAsk(u.id)}>停用</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
    </Panel>
  );
}

function InvitesPanel({ reloadKey }: { reloadKey: number }) {
  const [rows, setRows] = useState<AdminInvite[] | null>(null);
  const [ask, setAsk] = useState<number | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.adminInvites().then(setRows).catch((e) => { setRows([]); setErr((e as Error).message); }), []);
  useEffect(() => { load(); }, [load, reloadKey]);
  const revoke = (id: number) => {
    setErr("");
    api.revokeInvite(id).then(() => { setAsk(null); load(); }).catch((e) => setErr((e as Error).message));
  };
  return (
    <Panel title="已发出的邀请码" en="INVITES" className="admin-acct" flush extra={<button className="ghost" onClick={load}>刷新</button>}>
      {err && <p className="error small" style={{ padding: "0 var(--s4)" }}>⚠ {err}</p>}
      <Async data={rows} empty="还没有发过邀请码">
        {(list) => (
          <div className="tbl-wrap scroll">
            <table className="tbl">
              <thead><tr><th>备注</th><th>有效期至</th><th>状态</th><th className="r">操作</th></tr></thead>
              <tbody>
                {list.map((i) => {
                  const st = inviteState(i);
                  return (
                    <tr key={i.id}>
                      <td className="small">{i.note || <span className="muted">（无备注）</span>}</td>
                      <td className="mono small">{localTime(i.expires_at)}</td>
                      <td className={`small ${st.live ? "" : "muted"}`}>{st.text}</td>
                      <td className="r">
                        {!st.live ? null : ask === i.id ? (
                          <span className="confirm-row">
                            <button onClick={() => revoke(i.id)}>确定作废</button>
                            <button className="ghost" onClick={() => setAsk(null)}>取消</button>
                          </span>
                        ) : <button className="ghost" onClick={() => setAsk(i.id)}>作废</button>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Async>
    </Panel>
  );
}

export default function Admin({ meName }: { meName: string }) {
  const [invKey, setInvKey] = useState(0);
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
    <div className="page admin-acct">
      <div className="page-h"><h1>管理后台</h1></div>
      <Panel title="生成邀请码">
        <div className="row wrap">
          <input placeholder="备注（给谁）" value={note} onChange={(e) => setNote(e.target.value)} style={{ maxWidth: 320 }} />
          <button className="primary" onClick={() => { setErr(""); api.invite(note).then((r) => { setCode(r.code); setInvKey((k) => k + 1); }).catch((e) => setErr(e.message)); }}>生成</button>
        </div>
        {code && <p className="small">邀请码（只显示一次，7 天有效）：<code className="code">{code}</code></p>}
        {err && <p className="error small">{err}</p>}
      </Panel>
      <InvitesPanel reloadKey={invKey} />
      <UsersPanel meName={meName} />
      <Panel
        title="最近抓取记录"
        flush
        extra={
          <>
            <span className="xs mono dim">{log?.length ?? 0} 条 · <span className={fails ? "warn" : ""}>{fails ? "⚠ " : ""}失败 {fails}</span></span>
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
                      <td className={r.ok ? "ok small" : "warn small"} title={r.error}>{r.ok ? "✓ 成功" : `⚠ ${r.error.slice(0, 60)}`}</td>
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
