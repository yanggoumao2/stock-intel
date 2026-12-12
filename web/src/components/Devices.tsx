import { useCallback, useEffect, useState } from "react";
import { api, type DeviceKind, type LoginDevice } from "../api";
import { ago } from "../lib/connect";
import { Loading } from "./ui";
import "../styles/account.css";

const KIND_PATH: Record<DeviceKind, string> = {
  desktop: "M3 5h18v11H3zM8 20h8M12 16v4",
  android: "M7 3h10v18H7zM11 18h2",
  web: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z",
};
const KIND_LABEL: Record<DeviceKind, string> = { desktop: "电脑软件", android: "手机 App", web: "浏览器" };

function KindIcon({ kind }: { kind: DeviceKind }) {
  return (
    <svg className="device-ico" width={20} height={20} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" role="img" aria-label={KIND_LABEL[kind] ?? "设备"}>
      <path d={KIND_PATH[kind] ?? KIND_PATH.web} />
    </svg>
  );
}

const VIA: Record<string, string> = { pair: "扫码连接", register: "注册", password: "密码登录" };

/**
 * "登录设备" panel body: every live session of this account. The current one is tagged 本机 and
 * cannot be signed out here (that is what 退出登录 is for). Confirmations are inline, not
 * window.confirm, because the Android WebView does not show JS dialogs.
 */
export default function Devices({ reloadKey = 0 }: { reloadKey?: number }) {
  const [rows, setRows] = useState<LoginDevice[] | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [confirmAll, setConfirmAll] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.sessions().then((r) => { setRows(r); setErr(""); }).catch((e) => { setRows([]); setErr((e as Error).message); });
  }, []);
  useEffect(() => { load(); }, [load, reloadKey]);

  const kick = async (d: LoginDevice) => {
    setBusy(true); setMsg(""); setErr("");
    try {
      await api.endSession(d.id);
      setMsg(`已让「${d.name || KIND_LABEL[d.kind]}」下线`);
      load();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const kickOthers = async () => {
    setBusy(true); setMsg(""); setErr("");
    try {
      const r = await api.endOtherSessions();
      setMsg(typeof r?.ended === "number" ? `已退出其它 ${r.ended} 台设备` : "已退出其它所有设备");
      setConfirmAll(false);
      load();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (rows === null) return <Loading />;
  const others = rows.filter((r) => !r.current).length;

  return (
    <div className="devices">
      <ul className="device-list">
        {rows.map((d) => (
          <li key={d.id} className={`device-row ${d.current ? "self" : ""}`}>
            <KindIcon kind={d.kind} />
            <div className="device-main">
              <div className="device-name">
                <span className="ellipsis">{d.name || KIND_LABEL[d.kind] || "未知设备"}</span>
                {d.current && <span className="tag self">本机</span>}
              </div>
              <div className="device-meta xs muted">
                最近活跃 {ago(d.last_seen_at) || "—"}
                {VIA[d.via] ? ` · ${VIA[d.via]}` : ""}
              </div>
            </div>
            {!d.current && <button className="ghost" disabled={busy} onClick={() => kick(d)}>下线</button>}
          </li>
        ))}
      </ul>
      {rows.length === 0 && !err && <div className="empty">没有找到登录记录</div>}
      <div className="device-foot">
        {confirmAll ? (
          <div className="confirm-row">
            <span className="small">确定让其它 {others} 台设备都退出登录吗？本机不受影响。</span>
            <button disabled={busy} onClick={kickOthers}>确定退出</button>
            <button className="ghost" disabled={busy} onClick={() => setConfirmAll(false)}>取消</button>
          </div>
        ) : (
          <button disabled={busy || others === 0} onClick={() => { setConfirmAll(true); setMsg(""); }}>退出其它所有设备</button>
        )}
        {msg && <div className="small ok" role="status">✓ {msg}</div>}
        {err && <div className="error small" role="alert">⚠ {err}</div>}
      </div>
    </div>
  );
}
