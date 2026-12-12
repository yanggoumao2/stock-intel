import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import QRCode from "qrcode";
import { api, type AppInfo } from "../api";
import { Loading, Panel } from "../components/ui";
import {
  ADDR_TEXT, candidateAddrs, canCarryCode, fmtCountdown, pairLink, parseServerTime, secondsLeft, type Addr,
} from "../lib/connect";
import "../styles/account.css";

type Live = { id: number; link: string; expMs: number };
type Phase = "idle" | "creating" | "live" | "expired" | "used" | "revoked";

/** Black-on-white QR as an SVG string (4-module quiet zone, generated locally, no network). */
function useQrSvg(text: string): string {
  const [svg, setSvg] = useState("");
  useEffect(() => {
    let alive = true;
    QRCode.toString(text, { type: "svg", margin: 4, errorCorrectionLevel: "M", color: { dark: "#000000", light: "#ffffff" } })
      .then((s) => alive && setSvg(s))
      .catch(() => alive && setSvg(""));
    return () => { alive = false; };
  }, [text]);
  return svg;
}

function hhmm(iso?: string | null) {
  if (!iso) return "";
  const d = new Date(parseServerTime(iso));
  return Number.isFinite(d.getTime()) ? d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false }) : "";
}

export default function ConnectPhone() {
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [infoErr, setInfoErr] = useState("");
  const [sel, setSel] = useState("");
  const [withCode, setWithCode] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [live, setLive] = useState<Live | null>(null);
  const [receipt, setReceipt] = useState<{ device: string; at: string } | null>(null);
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  const [err, setErr] = useState("");
  const [now, setNow] = useState(() => Date.now());
  const liveRef = useRef<Live | null>(null);
  liveRef.current = live;
  const phaseRef = useRef<Phase>(phase);
  phaseRef.current = phase;

  useEffect(() => {
    api.appInfo().then(setInfo).catch((e) => { setInfoErr((e as Error).message); setInfo({ app: "" }); });
  }, []);

  const addrs = useMemo(() => (info ? candidateAddrs(info.public_urls, window.location.origin) : []), [info]);
  useEffect(() => { if (addrs.length && !addrs.some((a) => a.url === sel)) setSel(addrs[0].url); }, [addrs, sel]);
  const addr: Addr | undefined = addrs.find((a) => a.url === sel);
  const codeAllowed = canCarryCode(addr);
  const codeMode = withCode && codeAllowed;

  /**
   * Drop the current code; if it is still unused, void it on the server too (best effort).
   * Never for a used code: that call would sign the phone out.
   */
  const discard = useCallback((voidOnServer: boolean) => {
    const l = liveRef.current;
    if (l && voidOnServer && phaseRef.current === "live") api.revokePair(l.id).catch(() => undefined);
    setLive(null); setReceipt(null); setConfirmRevoke(false); setPhase("idle"); setErr("");
  }, []);

  // a pending code must not outlive the page
  useEffect(() => () => {
    const l = liveRef.current;
    if (l && phaseRef.current === "live") api.revokePair(l.id).catch(() => undefined);
  }, []);

  const generate = async () => {
    if (!addr || !codeAllowed) return;
    setErr(""); setPhase("creating"); setReceipt(null); setConfirmRevoke(false);
    try {
      const p = await api.createPair(addr.url);
      const expMs = parseServerTime(p.expires_at);
      setLive({ id: p.id, link: p.link || pairLink(addr.url, p.code), expMs: Number.isFinite(expMs) ? expMs : Date.now() + 5 * 60_000 });
      setNow(Date.now());
      setPhase("live");
    } catch (e) {
      setErr((e as Error).message);
      setPhase("idle");
    }
  };

  // countdown tick
  useEffect(() => {
    if (phase !== "live") return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [phase]);
  const left = live ? secondsLeft(live.expMs, now) : 0;
  useEffect(() => { if (phase === "live" && left === 0) { setLive(null); setPhase("expired"); } }, [phase, left]);

  // receipt polling, every 2 s while a code is out
  useEffect(() => {
    if (phase !== "live" || !live) return;
    const id = live.id;
    const t = setInterval(() => {
      api.pairState(id).then((s) => {
        if (liveRef.current?.id !== id) return;
        if (s.status === "used") {
          setReceipt({ device: s.device || "一台手机", at: hhmm(s.used_at) });
          setPhase("used");
        } else if (s.status === "expired" || s.status === "cancelled") {
          setLive(null); setPhase("expired");
        } else if (s.status === "revoked") {
          setPhase("revoked");
        }
      }).catch(() => undefined);
    }, 2000);
    return () => clearInterval(t);
  }, [phase, live]);

  const revoke = async () => {
    if (!live) return;
    setErr("");
    try {
      await api.revokePair(live.id);
      setLive(null); setConfirmRevoke(false); setPhase("revoked");
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  // with a code the server's `link` is used verbatim; otherwise just `<address>/pair`
  const qrText = !addr ? "" : codeMode && phase === "live" && live ? live.link : pairLink(addr.url);
  const svg = useQrSvg(qrText || "about:blank");
  const blurred = codeMode && phase !== "live";

  if (info === null) return <div className="page"><Loading /></div>;

  return (
    <div className="page connect-page">
      <div className="page-h"><h1>连接手机</h1></div>
      <Panel title="手机要能访问的地址">
        {addrs.length === 0 ? (
          <div className="note info">
            <span className="mark">ⓘ</span> 还没有手机能访问的地址。现在是用本机地址打开的，手机连不上。
            请在服务器配置里填写 <code className="code">STOCK_INTEL_PUBLIC_URLS</code>（Tailscale 或公网 https 地址），
            或者用手机能打开的地址重新进入这一页。
            {infoErr && <div className="xs muted">（读取服务器信息失败：{infoErr}）</div>}
          </div>
        ) : (
          <>
            <select className="addr-select mono" value={sel} aria-label="手机要能访问的地址"
              onChange={(e) => { discard(true); setSel(e.target.value); }}>
              {addrs.map((a) => <option key={a.url} value={a.url}>{ADDR_TEXT[a.cls].mark} {a.url}</option>)}
            </select>
            {addr && (
              <div className={`addr-hint ${ADDR_TEXT[addr.cls].tone} small`}>
                {ADDR_TEXT[addr.cls].mark} {ADDR_TEXT[addr.cls].hint}
              </div>
            )}
            <label className={`pair-opt ${codeAllowed ? "" : "disabled"}`}>
              <input type="checkbox" checked={codeMode} disabled={!codeAllowed}
                onChange={(e) => { discard(true); setWithCode(e.target.checked); }} />
              同时让手机免输密码登录
              {!codeAllowed && <span className="muted small"> · 明文地址不安全，只能在手机上手动登录</span>}
            </label>
          </>
        )}
      </Panel>

      {addr && (
        <Panel title="用手机扫这个码">
          <div className="qr-area">
            <div className={`qr-frame ${blurred ? "blurred" : ""}`}>
              <i className="qr-corner tl" /><i className="qr-corner tr" /><i className="qr-corner bl" /><i className="qr-corner br" />
              <div className="qr-box" aria-hidden={blurred} dangerouslySetInnerHTML={{ __html: svg }} />
              {blurred && (phase === "used" || phase === "revoked") && (
                <div className="qr-spent small">
                  {phase === "used"
                    ? <span className="ok">✓ 已连接{receipt ? `：${receipt.device}` : ""}</span>
                    : <span className="ok">✓ 已撤销，那台手机已退出登录</span>}
                </div>
              )}
              {blurred && phase !== "used" && phase !== "revoked" && (
                <button className="qr-reveal primary" onClick={generate} disabled={phase === "creating"}>
                  {phase === "creating" ? "正在生成…" : phase === "expired" ? "已失效，点击生成新码" : "点击显示二维码"}
                </button>
              )}
            </div>
            <div className="qr-side">
              {codeMode ? (
                <>
                  {phase === "live" && (
                    <div className="small">
                      有效时间 <span className={`countdown mono ${left <= 30 ? "soon" : ""}`}>{fmtCountdown(left)}</span>，只能用一次
                    </div>
                  )}
                  {(phase === "live" || phase === "creating") && (
                    <div className="note warn"><span className="mark">⚠</span> 这个二维码等于你账号的临时钥匙，不要截图或发给别人。</div>
                  )}
                  <div className="pair-status mono small" role="status">
                    {phase === "live" && <span className="cursor">等待手机扫码</span>}
                    {phase === "expired" && <span className="info">ⓘ 码已失效，手机没有连上</span>}
                    {phase === "used" && receipt && (
                      <span className="ok">✓ 已连接：{receipt.device}{receipt.at ? ` · ${receipt.at}` : ""}</span>
                    )}
                    {phase === "revoked" && <span className="ok">✓ 已撤销，那台手机已退出登录</span>}
                  </div>
                  {phase === "used" && (
                    confirmRevoke ? (
                      <div className="confirm-row">
                        <span className="small">撤销后那台手机会立刻退出登录。</span>
                        <button onClick={revoke}>确定撤销</button>
                        <button className="ghost" onClick={() => setConfirmRevoke(false)}>取消</button>
                      </div>
                    ) : (
                      <div className="row wrap">
                        <button onClick={() => setConfirmRevoke(true)}>不是我，撤销</button>
                        <button className="ghost" onClick={() => discard(false)}>再连一台</button>
                      </div>
                    )
                  )}
                  {phase === "revoked" && <button className="ghost" onClick={() => discard(false)}>重新生成</button>}
                </>
              ) : (
                <div className="small muted">
                  用手机相机或微信扫一扫，打开后按页面提示安装 App 或直接在浏览器里用，然后输入用户名和密码登录。
                  <div className="mono xs" style={{ marginTop: 8, wordBreak: "break-all" }}>{qrText}</div>
                </div>
              )}
              {err && <div className="error small" role="alert">⚠ {err}</div>}
            </div>
          </div>
        </Panel>
      )}
    </div>
  );
}
