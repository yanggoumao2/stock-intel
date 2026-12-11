"""Read-side market helpers shared by the API and the alert evaluator: bar aggregation, quotes, indices."""
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import symbols
from .models import Bar, FetchLog, Security

SPARK_N = 30


# ---------------- weekly / monthly bars ----------------
def aggregate_bars(daily: Sequence[Bar], freq: str) -> list[list]:
    """Aggregate ascending daily bars into calendar weeks (Mon-Sun, '1w') or calendar months ('1M').

    Each output row is [ts, open, high, low, close, volume]; ts is the period's last trading day,
    open = first day's open, close = last day's close, high/low = extremes, volume = sum (None if no day has one).
    """
    if freq == "1w":
        key = lambda b: b.ts.isocalendar()[:2]  # noqa: E731
    elif freq == "1M":
        key = lambda b: (b.ts.year, b.ts.month)  # noqa: E731
    else:
        raise ValueError(freq)
    out: list[list] = []
    cur_key = None
    for b in daily:
        k = key(b)
        if k != cur_key:
            cur_key = k
            out.append([b.ts.isoformat(), b.open, b.high, b.low, b.close, b.volume])
            continue
        row = out[-1]
        row[0] = b.ts.isoformat()
        row[2] = max(row[2], b.high)
        row[3] = min(row[3], b.low)
        row[4] = b.close
        if b.volume is not None:
            row[5] = (row[5] or 0) + b.volume
    return out


# ---------------- quotes ----------------
def _pct(last: float | None, prev: float | None) -> float | None:
    return round((last / prev - 1) * 100, 2) if last is not None and prev else None


def quote(db: Session, sym: str, name: str = "", market: str | None = None) -> dict:
    """Latest quote for one security. Fields are None when there is no data yet (never invented).

    A-shares during the session: if the newest 5-minute bar is from a later day than the newest daily bar,
    last/open/high/low/volume/amount come from today's 5-minute bars and change_pct is against the last
    daily close (the previous trading day). Otherwise the newest daily bar is used.
    """
    market = market or symbols.parse(sym).market
    daily = list(db.scalars(select(Bar).where(Bar.symbol == sym, Bar.freq == "1d")
                            .order_by(Bar.ts.desc()).limit(SPARK_N + 1)))
    q = {"symbol": sym, "name": name, "market": market, "date": None, "ts": None, "last": None, "change_pct": None,
         "open": None, "high": None, "low": None, "volume": None, "amount": None, "spark": []}
    m5 = None
    if symbols.parse(sym).region == "CN":
        m5 = db.scalar(select(Bar).where(Bar.symbol == sym, Bar.freq == "5m").order_by(Bar.ts.desc()).limit(1))
    if m5 is not None and (not daily or m5.ts.date() > daily[0].ts.date()):
        day_start = datetime.combine(m5.ts.date(), datetime.min.time())
        today = list(db.scalars(select(Bar).where(Bar.symbol == sym, Bar.freq == "5m", Bar.ts >= day_start)
                                .order_by(Bar.ts)))
        prev = daily[0].close if daily else None
        vols = [b.volume for b in today if b.volume is not None]
        amts = [b.amount for b in today if b.amount is not None]
        q.update(date=m5.ts.date().isoformat(), ts=m5.ts.isoformat(), last=m5.close, change_pct=_pct(m5.close, prev),
                 open=today[0].open, high=max(b.high for b in today), low=min(b.low for b in today),
                 volume=sum(vols) if vols else None, amount=sum(amts) if amts else None,
                 spark=[b.close for b in reversed(daily[:SPARK_N - 1])] + [m5.close])
    elif daily:
        b = daily[0]
        prev = daily[1].close if len(daily) > 1 else None
        q.update(date=b.ts.date().isoformat(), ts=b.ts.isoformat(), last=b.close, change_pct=_pct(b.close, prev),
                 open=b.open, high=b.high, low=b.low, volume=b.volume, amount=b.amount,
                 spark=[x.close for x in reversed(daily[:SPARK_N])])
    return q


def quotes(db: Session, syms: Sequence[str]) -> list[dict]:
    secs = {s.symbol: s for s in db.scalars(select(Security).where(Security.symbol.in_(list(syms))))}
    return [quote(db, s, secs[s].name if s in secs else "", secs[s].market if s in secs else None) for s in syms]


def movers(qs: list[dict], limit: int) -> tuple[list[dict], list[dict]]:
    """Gainers: change_pct > 0, largest first. Losers: change_pct < 0, most negative first."""
    up = sorted((q for q in qs if q["change_pct"] is not None and q["change_pct"] > 0),
                key=lambda q: q["change_pct"], reverse=True)
    down = sorted((q for q in qs if q["change_pct"] is not None and q["change_pct"] < 0), key=lambda q: q["change_pct"])
    return up[:limit], down[:limit]


# ---------------- indices ----------------
@dataclass(frozen=True)
class IndexDef:
    key: str      # code as the Sina endpoint wants it
    name: str
    region: str   # CN / HK / US

    @property
    def bar_symbol(self) -> str:
        """Index bars live in the bars table under a '^' prefix so they never collide with securities."""
        return "^" + self.key


INDICES = (
    IndexDef("sh000001", "上证指数", "CN"),
    IndexDef("sz399001", "深证成指", "CN"),
    IndexDef("sz399006", "创业板指", "CN"),
    IndexDef("sh000300", "沪深300", "CN"),
    IndexDef("HSI", "恒生指数", "HK"),
    IndexDef(".IXIC", "纳斯达克综合", "US"),
    IndexDef(".INX", "标普500", "US"),
)


def overview(db: Session) -> dict:
    """Indices that have stored bars; missing ones are left out rather than filled in."""
    out = []
    for ix in INDICES:
        rows = list(db.scalars(select(Bar).where(Bar.symbol == ix.bar_symbol, Bar.freq == "1d")
                               .order_by(Bar.ts.desc()).limit(SPARK_N + 1)))
        if not rows:
            continue
        prev = rows[1].close if len(rows) > 1 else None
        out.append({"symbol": ix.key, "name": ix.name, "region": ix.region, "date": rows[0].ts.date().isoformat(),
                    "last": rows[0].close, "change_pct": _pct(rows[0].close, prev),
                    "spark": [r.close for r in reversed(rows[:SPARK_N])]})
    as_of = db.scalar(select(func.max(FetchLog.started_at))
                      .where(FetchLog.ok.is_(True), FetchLog.rows > 0, FetchLog.job.like("index_%")))
    return {"as_of": as_of.isoformat() if as_of else None, "indices": out}


def last_close_before(db: Session, bar_symbol: str, day: date) -> float | None:
    return db.scalar(select(Bar.close).where(Bar.symbol == bar_symbol, Bar.freq == "1d",
                                             Bar.ts < datetime.combine(day, datetime.min.time()))
                     .order_by(Bar.ts.desc()).limit(1))
