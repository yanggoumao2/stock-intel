import { useState } from "react";
import { api } from "../api";
import "../styles/account.css";

/** Change password; the server then signs out every other device (a leaked password stops working). */
export default function ChangePassword({ onDone }: { onDone?: () => void }) {
  const [old, setOld] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [err, setErr] = useState("");
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(""); setOk(false);
    if (pw.length < 8) return setErr("新密码至少 8 位");
    if (pw !== pw2) return setErr("两次输入的新密码不一样");
    if (pw === old) return setErr("新密码不能和原密码一样");
    setBusy(true);
    try {
      await api.changePassword(old, pw);
      setOk(true); setOld(""); setPw(""); setPw2("");
      onDone?.();
    } catch (ex) {
      setErr((ex as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="pw-form" onSubmit={submit}>
      <label className="field">原密码
        <input type="password" value={old} onChange={(e) => setOld(e.target.value)} autoComplete="current-password" required />
      </label>
      <label className="field">新密码（至少 8 位）
        <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" required minLength={8} />
      </label>
      <label className="field">再输一次新密码
        <input type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" required minLength={8} />
      </label>
      {err && <div className="error small" role="alert">⚠ {err}</div>}
      {ok && <div className="small ok" role="status">✓ 密码已改好，其它设备都已退出登录</div>}
      <button className="primary" disabled={busy}>{busy ? "请稍候…" : "修改密码"}</button>
    </form>
  );
}
