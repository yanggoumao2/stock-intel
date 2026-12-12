"""The closing-half-hour fact for the technicals card (the `tail` object of GET /api/securities/{raw}/technicals).

Preferred: method "bill" (Sina trade list, stored by jobs.tasks.job_tail_flow at 15:50). When the latest session
with 5-minute bars has no bill row (the job failed, or the symbol was watched later), fall back to "5m_approx":
only the half hour's turnover, its share of the day and the 14:30->15:00 price change (5-minute bars cannot tell
active buying from selling, so net_active / net_ratio are None and no brief card is made from it).
Neither is "main-force money" (主力资金), and the texts never call it that.
"""
from datetime import date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Bar, TailFlow
from .sources.sina_bill import BIG_THRESHOLD

NOTE_BILL = ("按新浪成交明细的买卖方向推算，约 3 秒合并一条，不是主力资金；"
             "14:57 以后的收盘集合竞价没有买卖方向，不计入")
NOTE_5M = ("当天没有成交明细，只能用 5 分钟线看尾盘半小时的成交额和涨跌，"
           "分不出主动买卖，所以不给买卖差；不是主力资金")
WINDOW_5M = "14:30-15:00"


def _ratio(net: float, total: float) -> float | None:
    return round(net / total, 4) if total > 0 else None


def from_row(r: TailFlow) -> dict:
    net = r.buy_amt - r.sell_amt
    return {"date": r.date.isoformat(), "window": r.window, "method": r.method,
            "net_active": round(net, 2), "net_ratio": _ratio(net, r.total_amt),
            "net_active_big": round(r.big_buy_amt - r.big_sell_amt, 2), "big_threshold": r.big_threshold,
            "buy": round(r.buy_amt, 2), "sell": round(r.sell_amt, 2), "total": round(r.total_amt, 2),
            "auction_amt": round(r.auction_amt, 2), "note": NOTE_BILL}


def approx_from_5m(bars: list[Bar]) -> dict | None:
    """bars: one session's 5-minute bars (any order); ts is the bar's end time, as Sina labels them.

    5-minute bars cannot tell active buying from selling, so net_active / net_ratio stay None; the card gets the
    half hour's turnover (total), its share of the day, and the price change from 14:30 to 15:00 instead."""
    bars = sorted(bars, key=lambda b: b.ts)
    if not bars or bars[-1].ts.time() < time(15, 0):  # session not finished yet: no partial numbers
        return None
    amt = lambda b: b.amount if b.amount else (b.volume or 0) * b.close  # noqa: E731
    before = [b for b in bars if b.ts.time() <= time(14, 30)]
    window = [b for b in bars if time(14, 30) < b.ts.time() <= time(15, 0)]
    if not before or not window:
        return None
    total = sum(amt(b) for b in window)
    day_total = sum(amt(b) for b in bars)
    base = before[-1].close
    return {"date": bars[0].ts.date().isoformat(), "window": WINDOW_5M, "method": "5m_approx",
            "net_active": None, "net_ratio": None, "net_active_big": None, "big_threshold": None,
            "buy": None, "sell": None, "total": round(total, 2), "auction_amt": None,
            "share_of_day": round(total / day_total, 4) if day_total > 0 else None,
            "price_change_pct": round((window[-1].close / base - 1) * 100, 2) if base else None,
            "note": NOTE_5M}


def _bars_of_day(db: Session, symbol: str, day: date) -> list[Bar]:
    lo = datetime.combine(day, time.min)
    hi = datetime.combine(day, time.max)
    return list(db.scalars(select(Bar).where(Bar.symbol == symbol, Bar.freq == "5m", Bar.ts >= lo, Bar.ts <= hi)))


def tail_fact(db: Session, symbol: str) -> dict | None:
    row = db.scalars(select(TailFlow).where(TailFlow.symbol == symbol, TailFlow.method == "bill")
                     .order_by(TailFlow.date.desc()).limit(1)).first()
    last5 = db.scalar(select(func.max(Bar.ts)).where(Bar.symbol == symbol, Bar.freq == "5m"))
    m5_day = last5.date() if last5 else None
    if row is not None and (m5_day is None or row.date >= m5_day):
        return from_row(row)
    if m5_day is not None:
        approx = approx_from_5m(_bars_of_day(db, symbol, m5_day))
        if approx is not None:
            return approx
    return from_row(row) if row is not None else None


__all__ = ["tail_fact", "approx_from_5m", "from_row", "NOTE_BILL", "NOTE_5M", "BIG_THRESHOLD"]
