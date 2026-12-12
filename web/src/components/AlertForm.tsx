import { useState } from "react";
import { ALERT_KINDS, RULE_KINDS, api, needsThreshold, type AlertKind, type AlertRule } from "../api";
import { Modal } from "./ui";
import Search from "./Search";
import { conditionText, toStored } from "../lib/alertInput";

export type AlertPreset = { kind: AlertKind; threshold?: number; label?: string };

/** Create an alert. `symbol` fixes the stock (stock page); without it the user picks one.
 * `preset` (from the brief's "关键价位") only fills the form; nothing is saved until the user presses 保存. */
export default function AlertForm({ symbol, name, last, preset, onClose, onSaved }: {
  symbol?: string; name?: string; last?: number | null; preset?: AlertPreset | null; onClose: () => void; onSaved: (a: AlertRule) => void;
}) {
  const [sym, setSym] = useState(symbol ?? "");
  const [symName, setSymName] = useState(name ?? "");
  const [kind, setKind] = useState<AlertKind>(preset?.kind ?? "price_above");
  const [threshold, setThreshold] = useState(preset?.threshold != null ? String(preset.threshold) : last != null ? String(last) : "");
  const [note, setNote] = useState(preset?.label ? `${preset.label}${preset.threshold != null ? ` ${preset.threshold}` : ""}` : "");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const meta = ALERT_KINDS.find((k) => k.kind === kind)!;
  const needsValue = needsThreshold(kind);
  const isRule = RULE_KINDS.includes(kind);

  const save = () => {
    const t = Number(threshold);
    if (!sym) return setErr("请选择股票");
    if (needsValue && (threshold.trim() === "" || !Number.isFinite(t))) return setErr("请输入数值");
    if (needsValue && t <= 0) return setErr(kind.startsWith("change") ? "请填正数，例如 5 表示 5%" : "价格要大于 0");
    setBusy(true); setErr("");
    api.createAlert({ symbol: sym, kind, threshold: needsValue ? toStored(kind, t) : null, enabled: true, note })
      .then(onSaved)
      .catch((e) => setErr(e.status === 404 ? "提醒暂时保存不了，请稍后再试。" : e.message))
      .finally(() => setBusy(false));
  };

  return (
    <Modal
      title="新建提醒"
      onClose={onClose}
      foot={<><button onClick={onClose}>取消</button><button className="primary" onClick={save} disabled={busy}>{busy ? "保存中…" : "保存"}</button></>}
    >
      {symbol ? (
        <div className="row"><span>{symName || sym}</span><span className="mono muted small">{sym}</span></div>
      ) : (
        <label className="field">股票
          {sym ? (
            <div className="row"><span>{symName}</span><span className="mono muted small">{sym}</span><button className="link" onClick={() => setSym("")}>更换</button></div>
          ) : <Search onPick={(h) => { setSym(h.symbol); setSymName(h.name); }} placeholder="搜索代码或名称" />}
        </label>
      )}
      <div className="field">条件
        <div className="chips">
          {ALERT_KINDS.map((k) => (
            <button key={k.kind} className={`chip ${kind === k.kind ? "on" : ""}`} onClick={() => setKind(k.kind)}>{k.label}</button>
          ))}
        </div>
      </div>
      {needsValue && (
        <label className="field">{meta.label}{meta.unit ? `（${meta.unit}）` : ""}
          <input className="mono" inputMode="decimal" value={threshold} onChange={(e) => setThreshold(e.target.value)}
            placeholder={kind.startsWith("change") ? "填正数，如 5" : "价格"} />
        </label>
      )}
      {needsValue && Number(threshold) > 0 && <div className="small">将在 <b>{conditionText(kind, toStored(kind, Number(threshold)))}</b> 时提醒你。</div>}
      {kind === "new_announcement" && <div className="small muted">规则创建后出现的每条新公告都会通知一次。</div>}
      {isRule && (
        <div className="small rule-note">
          <div>将在 <b>{conditionText(kind, null)}</b> 时提醒你。</div>
          <div className="muted">每个交易日收盘、日线更新后检查一次，同一天最多提醒一次；行情没更新的那天不检查。
            条件来自一位长辈转述的看盘经验，未经验证；提醒只告诉你现象出现了，不代表该做什么。</div>
        </div>
      )}
      <label className="field">备注（可选）<input value={note} onChange={(e) => setNote(e.target.value)} /></label>
      {!isRule && <div className="xs dim">价格类提醒同一交易日只触发一次；在行情更新后检查（A 股盘中约每 5 分钟）。</div>}
      {err && <div className="error small">{err}</div>}
    </Modal>
  );
}
