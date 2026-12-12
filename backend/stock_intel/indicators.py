"""MACD and activity as pure functions over ascending daily bars, plus the rule checks quoted by an elder user
("长辈转述的看盘规则（个人经验，未经验证）"). See docs in the 2026-12-12 discussion (final-plan.md, r2-reader.md).

The checks only say whether a described pattern is present in the data. They are not predictions or advice, and
all thresholds are adjustable conventions, not statistical findings.

macd() matches web/src/lib/indicators.ts exactly: EMA seeded with the first value, histogram = 2 × (DIF − DEA).
"""
from __future__ import annotations

from collections.abc import Sequence

WARMUP = 120  # fewer bars than this -> MACD rules are "insufficient" (EMA start-up would differ from 看盘软件)

DEFAULTS = {
    "min_green_days": 3,      # green bars before today (green_shrink)
    "min_red_days": 4,        # red bars including today (red_long)
    "long_lookback": 120,     # trading days of red bars that "long" is measured against
    "long_frac": 0.8,         # today's red bar is at least as long as this share of those red bars
    "long_min_samples": 10,   # fewer red bars than this in the look-back -> "insufficient"
    "require_slowdown": True,  # red bar still growing less than yesterday's growth
    "act_recent": 5,
    "act_base": 20,
    "amp_ratio": 1.5,
    "vol_ratio": 1.5,
    "act_max_days": 3,        # "开始": both conditions have held for at most this many days in a row
    "amp_big": 7.0,           # amplitude (%) counted by amp_ge7_days_5
}

ORIGIN = "长辈转述的看盘规则（个人经验，未经验证）"

# The elder's words, shown only in the "quote" field (they contain words the program itself must not use).
QUOTES = {
    "green_shrink": "绿柱开始缩买，红柱开始缩卖",
    "red_shrink": "绿柱开始缩买，红柱开始缩卖",
    "red_long": "红柱拉得有几天较长了就卖，不等缩，卖就提前点……估计红柱拉不长将缩就要处理",
    "activity_up": "活跃度看两个，一是振幅变大，二是量比前面平均有放大；一段时间同时出现这2个现象，说明活跃度开始增大",
    "first_red_lt10": "maCd 可以买时，如果一红指标小于10，是标准介入信号",
}

LABELS = {
    "green_shrink": "绿柱开始缩短",
    "red_shrink": "红柱开始缩短",
    "red_long": "红柱已连续较长，且变长的速度放慢",
    "activity_up": "振幅和成交量同时变大",
    "first_red_lt10": "“一红指标小于10”（含义待长辈确认）",
}

ALERT_KIND = {"green_shrink": "macd_green_shrink", "red_shrink": "macd_red_shrink", "red_long": "macd_red_long",
              "activity_up": "activity_up", "first_red_lt10": None}
RULE_KEYS = tuple(LABELS)


# ---------------- MACD ----------------
def ema(values: Sequence[float], n: int) -> list[float]:
    k = 2 / (n + 1)
    out: list[float] = []
    for i, v in enumerate(values):
        out.append(v if i == 0 else v * k + out[i - 1] * (1 - k))
    return out


def macd(closes: Sequence[float], fast: int = 12, slow: int = 26, signal: int = 9
         ) -> tuple[list[float], list[float], list[float]]:
    """(dif, dea, hist) with hist = 2 × (DIF − DEA), same length as closes."""
    ef, es = ema(closes, fast), ema(closes, slow)
    dif = [a - b for a, b in zip(ef, es)]
    dea = ema(dif, signal)
    return dif, dea, [2 * (d - e) for d, e in zip(dif, dea)]


def _sign(h: float) -> int:
    return 1 if h > 0 else (-1 if h < 0 else 0)


def streak(hist: Sequence[float], end: int | None = None) -> tuple[int, int]:
    """(sign, days): sign of hist[end] (1 red, -1 green, 0 none) and how many bars in a row up to `end` share it."""
    if not hist:
        return 0, 0
    end = len(hist) - 1 if end is None else end
    if end < 0:
        return 0, 0
    s = _sign(hist[end])
    if s == 0:
        return 0, 0
    n = 0
    for i in range(end, -1, -1):
        if _sign(hist[i]) != s:
            break
        n += 1
    return s, n


def _shrink_days(hist: Sequence[float], t: int | None = None) -> int:
    """Consecutive days (ending at t, default today) on which the bar kept its colour and got shorter."""
    n, t = 0, len(hist) - 1 if t is None else t
    while t >= 1 and _sign(hist[t]) != 0 and _sign(hist[t]) == _sign(hist[t - 1]) and abs(hist[t]) < abs(hist[t - 1]):
        n += 1
        t -= 1
    return n


def _r(v: float | None, nd: int = 3) -> float | None:
    return None if v is None else round(v, nd)


# ---------------- activity ----------------
def amplitudes(bars) -> list[float | None]:
    """Daily amplitude in % = (high − low) / previous close × 100 (None for the first bar)."""
    out: list[float | None] = [None]
    for prev, b in zip(bars, bars[1:]):
        out.append((b.high - b.low) / prev.close * 100 if prev.close else None)
    return out


def _avg(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _activity_at(amps, vols, end: int, p: dict) -> dict | None:
    """Ratios for the `act_recent` days ending at `end` vs. the `act_base` days before them."""
    r, b = p["act_recent"], p["act_base"]
    if end + 1 < r + b + 1:  # +1: the first bar has no amplitude
        return None
    rec = slice(end + 1 - r, end + 1)
    base = slice(end + 1 - r - b, end + 1 - r)
    a_rec, a_base = _avg(amps[rec]), _avg(amps[base])
    v_rec, v_base = _avg(vols[rec]), _avg(vols[base])
    if not a_base or not v_base or a_rec is None or v_rec is None:
        return None
    return {"amp_recent": a_rec, "amp_base": a_base, "amp_x": a_rec / a_base, "vol_x": v_rec / v_base,
            "big_days": sum(1 for a in amps[rec] if a is not None and a >= p["amp_big"])}


def activity(bars, params: dict | None = None) -> dict:
    """Numbers for the activity fact card. Fields are None when there are too few bars (never invented)."""
    p = DEFAULTS | (params or {})
    amps, vols = amplitudes(bars), [b.volume for b in bars]
    a = _activity_at(amps, vols, len(bars) - 1, p) if bars else None
    return {"amp_5d_avg": _r(a["amp_recent"], 2) if a else None, "amp_20d_avg": _r(a["amp_base"], 2) if a else None,
            "amp_ratio_5_20": _r(a["amp_x"], 2) if a else None, "vol_ratio_5_20": _r(a["vol_x"], 2) if a else None,
            "amp_ge7_days_5": a["big_days"] if a else None, "turnover_5d_avg": None}


# ---------------- rule checks ----------------
def _state(key: str, status: str, detail: str, formula: str, values: dict, params: dict) -> dict:
    return {"key": key, "label": LABELS[key], "status": status, "detail": detail, "formula": formula,
            "quote": QUOTES[key], "alert_kind": ALERT_KIND[key], "values": values, "params": params}


F_GREEN = ("MACD(12,26,9)，柱 = 2×(DIF−DEA)，柱小于 0 为绿柱。满足条件：今天和昨天都是绿柱，今天比昨天短，"
           "昨天没有比前一天短（今天是缩短的第一天），且今天之前已连续至少 {min_green_days} 天绿柱。")
F_RED = ("MACD(12,26,9)，柱 = 2×(DIF−DEA)，柱大于 0 为红柱。满足条件：今天和昨天都是红柱，今天比昨天短，"
         "昨天没有比前一天短（今天是缩短的第一天）。")
F_LONG = ("三条同时成立：① 红柱连续至少 {min_red_days} 天（含今天）；② 今天的红柱不短于本股近 {long_lookback} "
          "个交易日所有红柱里 {long_pct}% 的红柱；③ 今天比昨天变长的幅度小于昨天比前一天变长的幅度。")
F_ACT = ("振幅 =（最高−最低）÷ 前一天收盘。近 {act_recent} 日平均振幅 ÷ 之前 {act_base} 日平均振幅 ≥ {amp_ratio}，"
         "且近 {act_recent} 日平均成交量 ÷ 之前 {act_base} 日平均成交量 ≥ {vol_ratio}；两项同时成立的天数连续不超过 "
         "{act_max_days} 天，算“开始”。")
F_LT10 = ("原话的意思还没确认：MACD 柱的数值和股价有关，10 元左右的股票通常只有零点几，“小于10”几乎总是成立，"
          "所以这里不做判断，等长辈确认。")


def _formula(tpl: str, p: dict) -> str:
    return tpl.format(**p, long_pct=round(p["long_frac"] * 100))


def _green_shrink(h, p, t: int | None = None) -> dict:
    prm = {"min_green_days": p["min_green_days"]}
    t = len(h) - 1 if t is None else t
    before_sign, before_days = streak(h, t - 1)
    first = not (_sign(h[t - 2]) == _sign(h[t - 1]) and abs(h[t - 1]) < abs(h[t - 2]))
    met = (h[t] < 0 and h[t - 1] < 0 and abs(h[t]) < abs(h[t - 1]) and first
           and before_sign == -1 and before_days >= p["min_green_days"])
    vals = {"hist": _r(h[t]), "hist_prev": _r(h[t - 1]), "green_days_before": before_days if before_sign == -1 else 0,
            "shrink_days": _shrink_days(h, t) if h[t] < 0 else 0}
    if h[t] >= 0:
        detail = "今天不是绿柱"
    elif met:
        detail = f"连续 {before_days} 天绿柱后，今天绿柱由 {abs(h[t - 1]):.3f} 缩到 {abs(h[t]):.3f}"
    elif vals["shrink_days"] >= 2:
        detail = f"绿柱已连续 {vals['shrink_days']} 天缩短（缩短不是从今天开始）"
    elif abs(h[t]) < abs(h[t - 1]) and h[t - 1] < 0:
        detail = f"今天绿柱缩短，但之前只连续 {before_days} 天绿柱，少于 {p['min_green_days']} 天"
    else:
        detail = f"绿柱没有缩短（今天 {abs(h[t]):.3f}，前一天 {abs(h[t - 1]):.3f}）"
    return _state("green_shrink", "met" if met else "not_met", detail, _formula(F_GREEN, p), vals, prm)


def _red_shrink(h, p, t: int | None = None) -> dict:
    t = len(h) - 1 if t is None else t
    first = not (_sign(h[t - 2]) == _sign(h[t - 1]) and abs(h[t - 1]) < abs(h[t - 2]))
    met = h[t] > 0 and h[t - 1] > 0 and h[t] < h[t - 1] and first
    s, days = streak(h, t)
    vals = {"hist": _r(h[t]), "hist_prev": _r(h[t - 1]), "red_days": days if s == 1 else 0,
            "shrink_days": _shrink_days(h, t) if h[t] > 0 else 0}
    if h[t] <= 0:
        detail = "今天不是红柱"
    elif met:
        detail = f"连续 {days} 天红柱，今天红柱由 {h[t - 1]:.3f} 缩到 {h[t]:.3f}"
    elif vals["shrink_days"] >= 2:
        detail = f"红柱已连续 {vals['shrink_days']} 天缩短（缩短不是从今天开始）"
    else:
        detail = f"红柱没有缩短（今天 {h[t]:.3f}，前一天 {h[t - 1]:.3f}）"
    return _state("red_shrink", "met" if met else "not_met", detail, _formula(F_RED, p), vals, {})


def _red_long(h, p, first_valid: int, t: int | None = None) -> dict:
    prm = {k: p[k] for k in ("min_red_days", "long_lookback", "long_frac", "require_slowdown")}
    t = len(h) - 1 if t is None else t
    s, days = streak(h, t)
    lo = max(first_valid, t + 1 - p["long_lookback"])
    reds = [x for x in h[lo:t + 1] if x > 0]
    vals = {"hist": _r(h[t]), "red_days": days if s == 1 else 0, "red_samples": len(reds),
            "long_share": None, "growth": _r(h[t] - h[t - 1]), "growth_prev": _r(h[t - 1] - h[t - 2])}
    if h[t] <= 0:
        return _state("red_long", "not_met", "今天不是红柱", _formula(F_LONG, p), vals, prm)
    if len(reds) < p["long_min_samples"]:
        return _state("red_long", "insufficient",
                      f"近 {p['long_lookback']} 个交易日只有 {len(reds)} 根红柱，不够比较长短",
                      _formula(F_LONG, p), vals, prm)
    share = sum(1 for x in reds if x <= h[t]) / len(reds)
    vals["long_share"] = round(share, 3)
    slow = (h[t] - h[t - 1]) < (h[t - 1] - h[t - 2])
    c1, c2, c3 = days >= p["min_red_days"], share >= p["long_frac"], slow or not p["require_slowdown"]
    met = c1 and c2 and c3
    parts = [f"红柱已连续 {days} 天" + ("" if c1 else f"（少于 {p['min_red_days']} 天）"),
             f"今天红柱不短于近 {p['long_lookback']} 日红柱里的 {round(share * 100)}%"
             + ("" if c2 else f"（门槛 {round(p['long_frac'] * 100)}%）"),
             "变长的速度比昨天慢" if slow else "变长的速度没有放慢"]
    return _state("red_long", "met" if met else "not_met", "；".join(parts), _formula(F_LONG, p), vals, prm)


def _activity_rule(bars, p) -> dict:
    prm = {k: p[k] for k in ("act_recent", "act_base", "amp_ratio", "vol_ratio", "act_max_days")}
    amps, vols = amplitudes(bars), [b.volume for b in bars]
    t = len(bars) - 1
    now = _activity_at(amps, vols, t, p)
    if now is None:
        return _state("activity_up", "insufficient", "行情天数不够，或缺少成交量",
                      _formula(F_ACT, p), {}, prm)

    def both(a):
        return a is not None and a["amp_x"] >= p["amp_ratio"] and a["vol_x"] >= p["vol_ratio"]

    run = 0
    for i in range(t, -1, -1):
        if not both(_activity_at(amps, vols, i, p)):
            break
        run += 1
    met = 0 < run <= p["act_max_days"]
    vals = {"amp_ratio_5_20": _r(now["amp_x"], 2), "vol_ratio_5_20": _r(now["vol_x"], 2), "days_in_row": run}
    detail = (f"近{p['act_recent']}日平均振幅是之前{p['act_base']}日的 {now['amp_x']:.2f} 倍，"
              f"平均成交量是 {now['vol_x']:.2f} 倍")
    if run > p["act_max_days"]:
        detail += f"；两项同时变大已连续 {run} 天，不算刚开始"
    elif run == 0:
        detail += f"；门槛都是 {p['amp_ratio']} 倍，未同时达到"
    return _state("activity_up", "met" if met else "not_met", detail, _formula(F_ACT, p), vals, prm)


def rule_states(bars, params: dict | None = None) -> list[dict]:
    """One state per rule in RULE_KEYS order. status: met / not_met / insufficient / pending."""
    p = DEFAULTS | (params or {})
    out: list[dict] = []
    if len(bars) < WARMUP:
        for k in ("green_shrink", "red_shrink", "red_long"):
            out.append(_state(k, "insufficient", f"只有 {len(bars)} 天行情，少于计算 MACD 需要的 {WARMUP} 天",
                              _formula({"green_shrink": F_GREEN, "red_shrink": F_RED, "red_long": F_LONG}[k], p),
                              {}, {}))
    else:
        _, _, h = macd([b.close for b in bars])
        out += [_green_shrink(h, p), _red_shrink(h, p), _red_long(h, p, first_valid=WARMUP - 1)]
    out.append(_activity_rule(bars, p))
    out.append(_state("first_red_lt10", "pending", "这条规则的意思还在向长辈确认，暂不判断", F_LT10, {}, {}))
    return out


def macd_summary(bars) -> dict | None:
    """Latest MACD numbers for the technicals JSON; None below WARMUP bars."""
    if len(bars) < WARMUP:
        return None
    dif, dea, h = macd([b.close for b in bars])
    s, days = streak(h)
    return {"dif": _r(dif[-1]), "dea": _r(dea[-1]), "hist": _r(h[-1]), "hist_prev": _r(h[-2]),
            "streak": {"color": {1: "red", -1: "green"}.get(s), "days": days}}


def rule_series(bars, params: dict | None = None) -> list[dict[str, str]]:
    """Status of each alertable rule on every day, as rule_states(bars[:t + 1]) would give it (MACD and the
    activity windows only look backwards), computed in one pass for the offline backtest."""
    p = DEFAULTS | (params or {})
    n = len(bars)
    h = macd([b.close for b in bars])[2] if n else []
    amps, vols = amplitudes(bars), [b.volume for b in bars]
    out: list[dict[str, str]] = []
    run = 0
    for t in range(n):
        a = _activity_at(amps, vols, t, p)
        both = a is not None and a["amp_x"] >= p["amp_ratio"] and a["vol_x"] >= p["vol_ratio"]
        run = run + 1 if both else 0
        day = {"activity_up": "insufficient" if a is None else ("met" if 0 < run <= p["act_max_days"] else "not_met")}
        if t + 1 < WARMUP:
            day |= {"green_shrink": "insufficient", "red_shrink": "insufficient", "red_long": "insufficient"}
        else:
            day |= {"green_shrink": _green_shrink(h, p, t)["status"], "red_shrink": _red_shrink(h, p, t)["status"],
                    "red_long": _red_long(h, p, WARMUP - 1, t)["status"]}
        out.append(day)
    return out
