"""Idempotent writes for the rules-phase-1 tables (tail_flow, market_bars_1d)."""
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .ingest import _chunks, _insert
from .models import MarketBar1d, TailFlow
from .sources.sina_bill import BIG_THRESHOLD, TailRec
from .sources.tencent import MarketBarRec

_BAR_COLS = ("open", "high", "low", "close", "volume", "amount", "turnover", "source")
_TAIL_COLS = ("buy_amt", "sell_amt", "total_amt", "big_buy_amt", "big_sell_amt", "auction_amt", "big_threshold",
              "ticks", "method", "source", "fetched_at")


def upsert_market_bars(db: Session, recs: Iterable[MarketBarRec], source: str = "tencent") -> int:
    rows = [{"symbol": b.symbol, "ts": b.ts, "open": b.open, "high": b.high, "low": b.low, "close": b.close,
             "volume": b.volume, "amount": b.amount, "turnover": b.turnover, "source": source} for b in recs]
    for part in _chunks(rows):
        stmt = _insert(db, MarketBar1d).values(part)
        db.execute(stmt.on_conflict_do_update(index_elements=["symbol", "ts"],
                                              set_={k: getattr(stmt.excluded, k) for k in _BAR_COLS}))
    db.commit()
    return len(rows)


def replace_market_bars(db: Session, symbol: str, recs: list[MarketBarRec], source: str = "tencent") -> int:
    """Front-adjusted history shifts after every dividend, so a re-fetch replaces the symbol's whole series."""
    db.query(MarketBar1d).filter(MarketBar1d.symbol == symbol).delete()
    db.flush()
    return upsert_market_bars(db, recs, source)


def last_market_bar_ts(db: Session, symbol: str) -> datetime | None:
    return db.scalar(select(func.max(MarketBar1d.ts)).where(MarketBar1d.symbol == symbol))


def upsert_tail(db: Session, rec: TailRec, method: str = "bill", source: str = "sina_bill") -> int:
    row = {"symbol": rec.symbol, "date": rec.date, "window": rec.window, "buy_amt": rec.buy_amt,
           "sell_amt": rec.sell_amt, "total_amt": rec.total_amt, "big_buy_amt": rec.big_buy_amt,
           "big_sell_amt": rec.big_sell_amt, "auction_amt": rec.auction_amt, "big_threshold": BIG_THRESHOLD,
           "ticks": rec.ticks, "method": method, "source": source, "fetched_at": datetime.now().replace(microsecond=0)}
    stmt = _insert(db, TailFlow).values([row])
    db.execute(stmt.on_conflict_do_update(index_elements=["symbol", "date", "window"],
                                          set_={k: getattr(stmt.excluded, k) for k in _TAIL_COLS}))
    db.commit()
    return 1
