import { useState } from "react";
import { api, type Me } from "../api";
import { BrandMark } from "../components/ui";

export default function Login({ onDone }: { onDone: (m: Me) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [invite, setInvite] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      if (mode === "register") await api.register(invite, username, password);
      else await api.login(username, password);
      onDone(await api.me());
    } catch (ex) {
      setErr((ex as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-wrap">
      <form className="panel login" onSubmit={submit}>
        <div className="brand">
          <BrandMark />
          <div>
            <h1>股票情报</h1>
            <div className="boot-line" aria-hidden>STOCK INTEL // TERMINAL</div>
            <div className="xs muted" style={{ marginTop: 6 }}>A 股 · 港股 · 美股 情报终端</div>
          </div>
        </div>
        <div className="sub">{mode === "login" ? "仅限受邀用户登录。" : "使用邀请码注册新账号。"}</div>
        {mode === "register" && (
          <label className="field">邀请码<input className="mono" value={invite} onChange={(e) => setInvite(e.target.value)} required autoComplete="off" /></label>
        )}
        <label className="field">用户名<input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoCapitalize="none" required /></label>
        <label className="field">密码
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            autoComplete={mode === "login" ? "current-password" : "new-password"} required minLength={8} />
        </label>
        {err && <div className="error small" role="alert">⚠ {err}</div>}
        <button className="primary" disabled={busy}>{busy ? "请稍候…" : mode === "login" ? "登录" : "注册并登录"}</button>
        <div className="foot">
          <span>仅限受邀 · INVITE ONLY</span>
          <button type="button" className="link small" onClick={() => { setMode(mode === "login" ? "register" : "login"); setErr(""); }}>
            {mode === "login" ? "有邀请码？注册" : "已有账号？登录"}
          </button>
        </div>
      </form>
    </div>
  );
}
