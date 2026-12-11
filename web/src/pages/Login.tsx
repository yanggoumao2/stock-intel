import { useState } from "react";
import { api, type Me } from "../api";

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
    <div className="center">
      <form className="card login" onSubmit={submit}>
        <h1>股票情报</h1>
        <p className="muted small">仅限受邀用户。</p>
        {mode === "register" && (
          <label>邀请码<input value={invite} onChange={(e) => setInvite(e.target.value)} required /></label>
        )}
        <label>用户名<input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required /></label>
        <label>密码
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            autoComplete={mode === "login" ? "current-password" : "new-password"} required minLength={8} />
        </label>
        {err && <div className="error">{err}</div>}
        <button className="primary" disabled={busy}>{mode === "login" ? "登录" : "注册"}</button>
        <button type="button" className="link" onClick={() => { setMode(mode === "login" ? "register" : "login"); setErr(""); }}>
          {mode === "login" ? "有邀请码？注册账号" : "已有账号？登录"}
        </button>
      </form>
    </div>
  );
}
