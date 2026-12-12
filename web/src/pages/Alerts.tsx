import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { alertText, api, fmtTime, type AlertRule, type Notice } from "../api";
import { useApp } from "../store";
import { Async, Icon, Panel, useToast } from "../components/ui";
import AlertForm from "../components/AlertForm";

export default function Alerts() {
  const { reloadUnread, watch } = useApp();
  const [notes, setNotes] = useState<Notice[] | null>(null);
  const [rules, setRules] = useState<AlertRule[] | null>(null);
  const [onlyUnread, setOnlyUnread] = useState(false);
  const [adding, setAdding] = useState(false);
  const [toast, say] = useToast();
  const nameOf = (s: string | null) => watch.find((w) => w.symbol === s)?.name || s || "";

  const loadNotes = () => api.notifications(onlyUnread, 100).then(setNotes).catch(() => setNotes([]));
  const loadRules = () => api.alerts().then(setRules).catch(() => setRules([]));
  useEffect(() => { loadNotes(); }, [onlyUnread]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadRules(); }, []);

  const read = (ids: number[] | "all") =>
    api.markRead(ids).then(() => { loadNotes(); reloadUnread(); }).catch((e) => say(e.message));
  const toggle = (r: AlertRule) =>
    api.updateAlert(r.id, { enabled: !r.enabled }).then(loadRules).catch((e) => say(e.message));
  const remove = (r: AlertRule) => {
    if (!confirm(`删除提醒：${nameOf(r.symbol)} ${alertText(r)}？`)) return;
    api.deleteAlert(r.id).then(loadRules).catch((e) => say(e.message));
  };
  const unreadN = notes?.filter((n) => !n.read).length ?? 0;

  return (
    <div className="page">
      <div className="page-h">
        <h1>提醒与通知</h1>
        <button className="primary" style={{ marginLeft: "auto" }} onClick={() => setAdding(true)}><Icon name="plus" size={14} />新建提醒</button>
      </div>
      <div className="grid-2">
        <Panel
          title="通知"
          en="INBOX"
          flush
          extra={
            <>
              <div className="seg">
                <button className={!onlyUnread ? "on" : ""} onClick={() => setOnlyUnread(false)}>全部</button>
                <button className={onlyUnread ? "on" : ""} onClick={() => setOnlyUnread(true)}>未读</button>
              </div>
              <button className="ghost" disabled={unreadN === 0} onClick={() => read("all")}><Icon name="check" size={14} />全部已读</button>
            </>
          }
        >
          <Async data={notes} empty={onlyUnread ? "没有未读通知" : "暂无通知"}>
            {(ns) => ns.map((n) => (
              <div key={n.id} className={`notice ${n.read ? "" : "unread"}`} onClick={() => !n.read && read([n.id])} style={{ cursor: n.read ? "default" : "pointer" }}>
                <span className="dot" />
                <div style={{ minWidth: 0 }}>
                  <div className="ttl">{n.title}</div>
                  {n.body && <div className="bd">{n.body}</div>}
                  {n.symbol && <Link to={`/s/${n.symbol}`} className="xs mono">{nameOf(n.symbol)} {n.symbol} ›</Link>}
                </div>
                <span className="tm">{fmtTime(n.created_at).slice(5)}</span>
              </div>
            ))}
          </Async>
        </Panel>
        <Panel title="提醒规则" en="RULES" flush extra={<span className="dim xs mono">{rules?.length ?? 0} 条</span>}>
          <Async data={rules} empty="还没有提醒规则">
            {(rs) => rs.map((r) => (
              <div key={r.id} className={`rule ${r.enabled ? "" : "off"}`}>
                <div style={{ minWidth: 0 }}>
                  <Link to={`/s/${r.symbol}`} style={{ color: "var(--text)" }}>{nameOf(r.symbol)} <span className="mono dim xs">{r.symbol}</span></Link>
                  <div className="cond">{alertText(r)}</div>
                  <div className="xs dim">
                    {r.note ? `${r.note} · ` : ""}{r.last_triggered_at ? `上次触发 ${fmtTime(r.last_triggered_at)}` : "尚未触发"}
                  </div>
                </div>
                <div className="row">
                  <input type="checkbox" className="switch" checked={r.enabled} onChange={() => toggle(r)} aria-label="启用" />
                  <button className="ghost icon danger" onClick={() => remove(r)} aria-label="删除"><Icon name="trash" size={15} /></button>
                </div>
              </div>
            ))}
          </Async>
        </Panel>
      </div>
      {adding && <AlertForm onClose={() => setAdding(false)} onSaved={() => { setAdding(false); loadRules(); say("提醒已保存"); }} />}
      {toast}
    </div>
  );
}
