import { useEffect, useState } from "react";
import { api } from "../api";
import { Loading, Modal, Panel } from "./ui";
import { Term } from "./Term";
import type { AlertPreset } from "./AlertForm";
import {
  fmtAmount, fmtHist, fmtMoney, fmtPctNum, fmtRatio, kv, parseTechnicals, STATUS_TEXT, type Rule, type Tail, type Technicals as T,
} from "../lib/technicals";

export function macdSentence(t: T): string | null {
  const m = t.macd;
  if (!m || m.hist == null) return null;
  const color = m.hist > 0 ? "红柱" : m.hist < 0 ? "绿柱" : "柱子在 0 轴上";
  const days = m.streak ? `，已连续 ${m.streak.days} 天` : "";
  let cmp = "";
  if (m.hist_prev != null && m.hist !== 0) {
    const a = Math.abs(m.hist), b = Math.abs(m.hist_prev);
    cmp = Math.sign(m.hist) !== Math.sign(m.hist_prev) ? "（昨天还是另一种颜色）" : a < b ? "（比昨天短）" : a > b ? "（比昨天长）" : "（和昨天一样长）";
  }
  return `MACD 柱：${color}${days}；今天 ${fmtHist(m.hist)}，昨天 ${fmtHist(m.hist_prev)}${cmp}`;
}

export function activitySentences(t: T): string[] {
  const a = t.activity;
  if (!a) return [];
  const out: string[] = [];
  if (a.amp_5d_avg != null) out.push(`近5日平均振幅 ${fmtPctNum(a.amp_5d_avg)}，前20日平均 ${fmtPctNum(a.amp_20d_avg)}`
    + (a.amp_ratio_5_20 != null ? `（是前20日的 ${fmtRatio(a.amp_ratio_5_20)}）` : ""));
  else if (a.amp_ratio_5_20 != null) out.push(`近5日平均振幅是前20日平均的 ${fmtRatio(a.amp_ratio_5_20)}`);
  if (a.vol_ratio_5_20 != null) out.push(`近5日平均成交量是前20日平均的 ${fmtRatio(a.vol_ratio_5_20)}`);
  if (a.amp_ge7_days_5 != null) out.push(`近5日里振幅达到 7% 的有 ${a.amp_ge7_days_5} 天`);
  if (a.turnover_5d_avg != null) out.push(`近5日平均每天成交的股数占流通股的 ${fmtPctNum(a.turnover_5d_avg)}`);
  return out;
}

/** 5-minute fallback: volume and price only, never a buy/sell difference (the bars carry no trade direction). */
export function approxSentence(t: Tail): string {
  const parts: string[] = [];
  if (t.total != null) parts.push(`尾盘半小时成交 ${fmtAmount(t.total)}`);
  if (t.share_of_day != null) parts.push(`占全天 ${(t.share_of_day * 100).toFixed(1)}%`);
  if (t.price_change_pct != null) parts.push(t.price_change_pct === 0 ? "这半小时价格没涨没跌"
    : `这半小时价格${t.price_change_pct > 0 ? "涨" : "跌"} ${Math.abs(t.price_change_pct).toFixed(2)}%`);
  return parts.length ? parts.join("，") : "暂无数据";
}

function TailBlock({ tail, cn }: { tail: Tail | null; cn: boolean }) {
  if (!cn) return null;
  if (!tail) return <div className="tech-row"><div className="tech-k">尾盘</div><div className="tech-v muted">暂无数据</div></div>;
  const ratio = tail.net_ratio != null ? `，占这段时间成交额的 ${(tail.net_ratio * 100).toFixed(1)}%` : "";
  const bill = tail.method === "bill";
  const big = tail.big_threshold != null ? `单笔 ≥${(tail.big_threshold / 1e4).toFixed(0)} 万元` : "大额成交";
  return (
    <div className="tech-row">
      <div className="tech-k"><Term k="tail">{bill ? "尾盘主动买卖差" : "尾盘量价"}</Term><span className="xs dim">{tail.date.slice(5)} {tail.window}</span></div>
      <div className="tech-v">
        {bill ? (
          <div className="tail-pair">
            <div className="tail-cell"><div className="xs muted">全部</div>
              <div className="num">主动买的成交额比主动卖的 {fmtMoney(tail.net_active)}{ratio}</div></div>
            <div className="tail-cell"><div className="xs muted">{big}</div>
              <div className="num">主动买的成交额比主动卖的 {fmtMoney(tail.net_active_big)}</div></div>
          </div>
        ) : (
          <div className="tail-cell">
            <div className="xs stale-tag">5 分钟线近似</div>
            <div className="num">{approxSentence(tail)}</div>
          </div>
        )}
        {bill && tail.auction_amt != null && (
          <div className="xs muted tail-caveat">收盘集合竞价 {fmtAmount(tail.auction_amt)}（不计入）</div>
        )}
      </div>
    </div>
  );
}

function RuleRow({ r, onAlert }: { r: Rule; onAlert: (p: AlertPreset) => void }) {
  const [open, setOpen] = useState(false);
  const vals = Object.entries(r.values).map(([k, v]) => kv(k, v));
  const pars = Object.entries(r.params).map(([k, v]) => kv(k, v));
  return (
    <li className={`trule st-${r.status}`}>
      <div className="rule-h">
        <span className={`rule-st st-${r.status}`}>{STATUS_TEXT[r.status]}</span>
        <span className="rule-l">{r.label}</span>
        <button type="button" className="term icon-only" aria-label={`怎么算：${r.label}`} onClick={() => setOpen(true)}><span className="q" aria-hidden>?</span></button>
      </div>
      {r.detail && <div className="rule-d">{r.detail}</div>}
      {(vals.length > 0 || pars.length > 0) && (
        <div className="rule-kv xs">
          {vals.length > 0 && <span><span className="muted">实际：</span>{vals.map(([k, v]) => `${k} ${v}`).join("；")}</span>}
          {pars.length > 0 && <span><span className="muted">门槛：</span>{pars.map(([k, v]) => `${k} ${v}`).join("；")}</span>}
        </div>
      )}
      {r.alert_kind && (
        <button className="link small" onClick={() => onAlert({ kind: r.alert_kind!, label: r.label })}>出现时提醒我</button>
      )}
      {open && (
        <Modal title={r.label} onClose={() => setOpen(false)}>
          {r.formula && <p className="term-text">{r.formula}</p>}
        </Modal>
      )}
    </li>
  );
}

/** Stock page: program-computed MACD / activity / tail facts, then the rule-status card. Never a verdict.
 * The backend's `origin` and per-rule `quote` fields are parsed but deliberately not rendered; "pending" rules are hidden. */
export default function Technicals({ symbol, cn, watched, onAlert, onShowMacd }: {
  symbol: string; cn: boolean; watched: boolean; onAlert: (p: AlertPreset) => void; onShowMacd: () => void;
}) {
  const [t, setT] = useState<T | null | undefined>(undefined);
  useEffect(() => {
    setT(undefined);
    // dev only: ?fixture=tech | tech-short | tech-stale | tech-approx | tech-notail (stripped from production builds)
    const fx = import.meta.env.DEV ? new URLSearchParams(location.search).get("fixture") : null;
    if (fx?.startsWith("tech")) { import("../dev/technicalsFixture").then((m) => setT(parseTechnicals(m.technicalsFixture(fx)))); return; }
    api.technicals(symbol).then((r) => setT(parseTechnicals(r))).catch(() => setT(null));
  }, [symbol]);

  if (t === undefined) return <Panel title="技术指标"><Loading /></Panel>;
  if (t === null || !t.as_of) {
    return (
      <Panel title="技术指标">
        <div className="empty small">{watched ? "暂无数据" : "加入自选后显示"}</div>
      </Panel>
    );
  }
  const ms = macdSentence(t);
  const acts = activitySentences(t);
  const rules = t.rules.filter((r) => r.status !== "pending");
  return (
    <>
      <Panel title="技术指标" extra={<span className={`xs ${t.stale ? "stale-tag" : "muted"}`}>行情截至 {t.as_of}{t.stale ? "，可能过期" : ""}</span>}>
        <div className="tech">
          <div className="tech-row">
            <div className="tech-k"><Term k="macd">MACD</Term></div>
            <div className="tech-v">
              {ms ?? <span className="muted">暂无数据</span>}
              {ms && <button className="link small tech-show" onClick={onShowMacd}>显示 MACD 副图</button>}
            </div>
          </div>
          <div className="tech-row">
            <div className="tech-k"><Term k="activity">活跃度</Term></div>
            <div className="tech-v">{acts.length ? acts.map((s, i) => <div key={i}>{s}</div>) : <span className="muted">暂无数据</span>}</div>
          </div>
          <TailBlock tail={t.tail} cn={cn} />
        </div>
        {t.source && <div className="xs dim tech-foot">{t.source} · {t.bars_used} 根日线</div>}
      </Panel>

      {rules.length > 0 && (
        <Panel title="规则" className="rules-panel">
          {t.stale && <div className="small stale-tag">按 {t.as_of} 数据，可能过期</div>}
          <ul className="rules">{rules.map((r) => <RuleRow key={r.key} r={r} onAlert={onAlert} />)}</ul>
        </Panel>
      )}
    </>
  );
}
