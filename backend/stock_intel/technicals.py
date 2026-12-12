"""GET /api/securities/{raw}/technicals and the three technical fact cards of the brief.

Everything here is computed by the program from stored daily bars (and the tail-flow facts of tail.py). The rule
states are shown on the stock page only; they never go into the model prompt.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import facts, indicators, symbols, texts
from .models import Bar

N_BARS = 640  # enough for WARMUP plus a 120-day look-back of red bars

SOURCE_LABEL = {"sina": "新浪日线（前复权）", "tencent": "腾讯日线（前复权）"}


def daily_bars(db: Session, symbol: str, n: int = N_BARS) -> list[Bar]:
    return list(db.scalars(select(Bar).where(Bar.symbol == symbol, Bar.freq == "1d")
                           .order_by(Bar.ts.desc()).limit(n)))[::-1]


def tail_fact(db: Session, symbol: str) -> dict | None:
    """data's tail.tail_fact, if that module is present (it is developed in parallel); A-shares only."""
    if symbols.parse(symbol).region != "CN":
        return None
    try:
        from .tail import tail_fact as _tf
    except ImportError:
        return None
    return _tf(db, symbol)


def freshness(db: Session, symbol: str, bars: list[Bar], now: datetime | None = None) -> dict:
    region = symbols.parse(symbol).region
    bench = facts.benchmark_of(region)
    bench_dates = []
    if bench:
        bench_dates = [b.ts.date() for b in daily_bars(db, bench[0], 30)]
    return facts.freshness(bars[-1].ts.date() if bars else None, bench_dates, region, now or datetime.now())


def technicals(db: Session, symbol: str, now: datetime | None = None, params: dict | None = None) -> dict:
    bars = daily_bars(db, symbol)
    fresh = freshness(db, symbol, bars, now)
    src = bars[-1].source if bars else ""
    return {
        "symbol": symbol,
        "as_of": fresh["as_of"],
        "stale": bool(fresh["stale"]),
        "bars_used": len(bars),
        "source": SOURCE_LABEL.get(src, f"{src}日线" if src else ""),
        "origin": indicators.ORIGIN,
        "macd": indicators.macd_summary(bars),
        "rules": indicators.rule_states(bars, params),
        "activity": indicators.activity(bars, params),
        "tail": tail_fact(db, symbol),
    }


# ---------------- brief fact cards ----------------
def _wan(v: float) -> str:
    v = abs(v)
    return f"{v / 1e8:.2f} 亿元" if v >= 1e8 else f"{v / 1e4:.1f} 万元"


def macd_card(bars) -> dict | None:
    m = indicators.macd_summary(bars)
    if m is None or m["streak"]["color"] is None:
        return None
    color = m["streak"]["color"]
    word = texts.TECH_COLOR[color]
    cmp = "比前一天长" if abs(m["hist"]) > abs(m["hist_prev"]) else (
        "比前一天短" if abs(m["hist"]) < abs(m["hist_prev"]) else "和前一天一样")
    text = texts.TECH_MACD_TEXT.format(color=word, days=m["streak"]["days"], hist=f"{m['hist']:.3f}",
                                       prev=f"{m['hist_prev']:.3f}", cmp=cmp)
    return {"key": "macd", "text": text, "value": m["hist"], "band": color, "term": "macd",
            "detail": texts.TECH_MACD_DETAIL}


def activity_card(bars) -> dict | None:
    a = indicators.activity(bars)
    if a["amp_5d_avg"] is None:
        return None
    both = (a["amp_ratio_5_20"] >= indicators.DEFAULTS["amp_ratio"]
            and a["vol_ratio_5_20"] >= indicators.DEFAULTS["vol_ratio"])
    text = texts.TECH_ACT_TEXT.format(amp5=f"{a['amp_5d_avg']:.1f}", amp20=f"{a['amp_20d_avg']:.1f}",
                                      ax=f"{a['amp_ratio_5_20']:.1f}", vx=f"{a['vol_ratio_5_20']:.1f}")
    return {"key": "activity", "text": text, "value": a["vol_ratio_5_20"], "band": "both_up" if both else "normal",
            "term": "activity", "detail": texts.TECH_ACT_DETAIL}


def _tail_approx_card(tail: dict) -> dict | None:
    """5m_approx: closing half-hour volume and price only (who bought or sold is unknown)."""
    total = tail.get("total")
    if total is None:
        return None
    share, pct = tail.get("share_of_day"), tail.get("price_change_pct")
    parts = [texts.TECH_TAIL_5M_TOTAL.format(date=tail.get("date", ""), window=tail.get("window", "14:30-15:00"),
                                             amt=_wan(total))]
    if share is not None:
        parts.append(texts.TECH_TAIL_5M_SHARE.format(share=f"{share * 100:.0f}"))
    if pct is not None:
        parts.append(texts.TECH_TAIL_5M_PCT.format(dir="涨了" if pct > 0 else ("跌了" if pct < 0 else "持平"),
                                                   pct=f"{abs(pct):.2f}%" if pct else ""))
    text = "，".join(parts).rstrip() + texts.TECH_TAIL_5M_TAG
    return {"key": "tail", "text": text, "value": share, "band": "approx", "term": "tail",
            "detail": texts.TECH_TAIL_DETAIL_5M}


def tail_card(tail: dict | None) -> dict | None:
    if not tail:
        return None
    if tail.get("method") == "5m_approx":
        return _tail_approx_card(tail)
    net = tail.get("net_active")
    if net is None:
        return None
    if net > 0:
        band, side = "net_buy", "主动买成交额比主动卖成交额多"
    elif net < 0:
        band, side = "net_sell", "主动卖成交额比主动买成交额多"
    else:
        band, side = "flat", "主动买成交额和主动卖成交额相同"
    ratio = tail.get("net_ratio")
    text = texts.TECH_TAIL_TEXT.format(date=tail.get("date", ""), window=tail.get("window", "14:30-14:57"),
                                       side=side, amt=_wan(net),
                                       ratio=f"，占尾盘成交额 {abs(ratio) * 100:.0f}%" if ratio is not None else "")
    return {"key": "tail", "text": text, "value": net, "band": band, "term": "tail", "detail": texts.TECH_TAIL_DETAIL}


def brief_cards(db: Session, symbol: str) -> list[dict]:
    """MACD state, activity and tail cards: numbers and phenomena only, no rule verdicts."""
    bars = daily_bars(db, symbol)
    return [c for c in (macd_card(bars), activity_card(bars), tail_card(tail_fact(db, symbol))) if c]
