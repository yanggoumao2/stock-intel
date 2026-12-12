"""Fetch jobs. Each job logs to FetchLog; one failing symbol never aborts the rest."""
import logging
import time
import traceback
from collections.abc import Callable
from datetime import date, datetime, timedelta

from sqlalchemy import func, select

from .. import alerts, brief, facts, ingest, market, market_store, symbols
from ..db import session_scope
from ..models import Bar, FetchLog, Security, WatchItem
from ..sources import akshare_src as aks
from ..sources import fundamentals as fin
from ..sources import sec
from ..sources import sina_bill

log = logging.getLogger("stock_intel.jobs")


def _record(job: str, source: str, fn: Callable[[], int]) -> int:
    t0 = time.time()
    ok, rows, err = False, 0, ""
    try:
        rows = fn() or 0
        ok = True
    except Exception as e:  # noqa: BLE001 - logged and surfaced in /api/admin/fetch-log
        err = f"{type(e).__name__}: {e}"[:2000]
        log.warning("%s failed: %s\n%s", job, err, traceback.format_exc(limit=3))
    with session_scope() as db:
        db.add(FetchLog(job=job, source=source, seconds=round(time.time() - t0, 2), ok=ok, rows=rows, error=err))
        db.commit()
    return rows


def watched(region: str | None = None) -> list[str]:
    with session_scope() as db:
        syms = sorted(set(db.scalars(select(WatchItem.symbol))))
    return [s for s in syms if region is None or symbols.parse(s).region == region]


# ---------- universe ----------
def job_universe() -> None:
    def cn():
        with session_scope() as db:
            return ingest.upsert_securities(db, aks.fetch_cn_universe())

    def hk():
        with session_scope() as db:
            return ingest.upsert_securities(db, aks.fetch_hk_universe())

    def us():
        secs, ciks = sec.fetch_universe()
        with session_scope() as db:
            return ingest.upsert_securities(db, secs, ciks)

    _record("universe_cn", "sina", cn)
    _record("universe_hk", "sina", hk)
    _record("universe_us", "sec", us)


# ---------- quotes ----------
def job_daily_bars(syms: list[str] | None = None, lookback_days: int = 10) -> None:
    """Incremental daily bars; a symbol with no history gets a full backfill."""
    for s in syms if syms is not None else watched():
        def run(s=s):
            with session_scope() as db:
                last = ingest.last_bar_ts(db, s, "1d")
            start = (last - timedelta(days=lookback_days)).strftime("%Y%m%d") if last else "19900101"
            bars = aks.fetch_daily_bars(s, start=start)
            with session_scope() as db:
                return ingest.upsert_bars(db, bars, "sina")

        _record(f"daily_bars:{s}", "sina", run)
    job_alerts_price()
    job_alerts_rules()


def behind_symbols(region: str, now: datetime | None = None) -> list[str]:
    """Watched symbols of `region` whose latest daily bar is older than the session that should exist by now
    (weekday calendar; on a holiday this only costs one harmless re-fetch)."""
    now = now or datetime.now()
    want = facts.expected_by_weekday(region, now)
    out = []
    with session_scope() as db:
        for s in watched(region):
            last = ingest.last_bar_ts(db, s, "1d")
            if last is not None and last.date() < want:
                out.append(s)
    return out


def job_catch_up_bars(region: str, now: datetime | None = None) -> None:
    """Re-fetch daily bars that the regular run missed (e.g. 2026-12-11 16:30: uplink down, no retry), and
    regenerate the brief of a symbol whose bars advanced, so tonight's brief is not left on stale data."""
    behind = behind_symbols(region, now)
    if not behind:
        return
    with session_scope() as db:
        before = {s: ingest.last_bar_ts(db, s, "1d") for s in behind}
    job_daily_bars(behind)
    with session_scope() as db:
        advanced = [s for s in behind if (ingest.last_bar_ts(db, s, "1d") or before[s]) > before[s]]
    for s in advanced:
        _brief_one(s)


def job_backfill_missing() -> None:
    """Newly watched symbols get history within a minute instead of waiting for the evening run."""
    with session_scope() as db:
        have = set(db.scalars(select(Bar.symbol).where(Bar.freq == "1d").distinct()))
    missing = [s for s in watched() if s not in have]
    if not missing:
        return
    job_daily_bars(missing)
    cn = [s for s in missing if symbols.parse(s).region == "CN"]
    us = [s for s in missing if symbols.parse(s).region == "US"]
    if cn:
        job_cn_news(cn)
        job_cn_research(cn)
        job_cn_disclosures(cn)
    if us:
        job_us_filings(us)
    job_fundamentals(missing)


def _in_windows(now: datetime, windows: tuple[tuple[str, str], ...]) -> bool:
    if now.weekday() >= 5:
        return False
    t = now.strftime("%H:%M")
    return any(a <= t <= b for a, b in windows)


def hk_trading_now(now: datetime | None = None) -> bool:
    return _in_windows(now or datetime.now(), (("09:30", "12:01"), ("13:00", "16:11")))


def cn_trading_now(now: datetime | None = None) -> bool:
    now = now or datetime.now()
    if now.weekday() >= 5:
        return False
    t = now.time()
    return (t >= datetime.strptime("09:30", "%H:%M").time() and t <= datetime.strptime("11:31", "%H:%M").time()) or \
           (t >= datetime.strptime("13:00", "%H:%M").time() and t <= datetime.strptime("15:01", "%H:%M").time())


MINUTE_KEEP_DAYS = 30  # the 5-minute reply reaches back ~40 sessions (datalen 1970); keep 30 calendar days
MINUTE_MIN_DAYS = 25


def minute_cutoff(symbol: str, today: date | None = None) -> datetime:
    """Insert window for one 5-minute run: the full 30 days until this symbol holds >= 25 days of history
    (one-off top-up for symbols that only kept 5 days before 2026-12), then just from the day before the
    newest stored bar, so each 5-minute run upserts a day instead of a month."""
    today = today or date.today()
    start_of_today = datetime.combine(today, datetime.min.time())
    full = start_of_today - timedelta(days=MINUTE_KEEP_DAYS)
    with session_scope() as db:
        first = db.scalar(select(func.min(Bar.ts)).where(Bar.symbol == symbol, Bar.freq == "5m"))
        last = ingest.last_bar_ts(db, symbol, "5m")
    if first is None or last is None or first > start_of_today - timedelta(days=MINUTE_MIN_DAYS):
        return full
    return max(full, datetime.combine(last.date() - timedelta(days=1), datetime.min.time()))


def job_minute_cn() -> None:
    if not cn_trading_now():
        return
    for s in watched("CN"):
        def run(s=s):
            bars = [b for b in aks.fetch_minute_bars_cn(s, "5") if b.ts >= minute_cutoff(s)]
            with session_scope() as db:
                return ingest.upsert_bars(db, bars, "sina")

        _record(f"minute_cn:{s}", "sina", run)
    job_alerts_price()


# ---------- documents ----------
def _docs(job: str, source: str, fetch: Callable[[], list]) -> int:
    def run():
        recs = fetch()
        with session_scope() as db:
            return ingest.insert_documents(db, recs)

    return _record(job, source, run)


def job_cn_notices(days: int = 2) -> None:
    for i in range(days):
        d = (date.today() - timedelta(days=i)).strftime("%Y%m%d")
        _docs(f"cn_notices:{d}", "eastmoney", lambda d=d: aks.fetch_notices_em(d))
    job_alerts_announcements()


def job_cn_disclosures(syms: list[str] | None = None, days: int = 90) -> None:
    """Per-stock announcement history from CNINFO (the all-market Eastmoney feed only covers recent days)."""
    start = (date.today() - timedelta(days=days)).strftime("%Y%m%d")
    end = date.today().strftime("%Y%m%d")
    for s in syms if syms is not None else watched("CN"):
        _docs(f"cn_disclosures:{s}", "cninfo", lambda s=s: aks.fetch_disclosures_cninfo(s, start, end))
    job_alerts_announcements()


def job_cn_news(syms: list[str] | None = None) -> None:
    for s in syms if syms is not None else watched("CN"):
        _docs(f"cn_news:{s}", "eastmoney", lambda s=s: aks.fetch_news_em(s))


def job_cn_research(syms: list[str] | None = None) -> None:
    for s in syms if syms is not None else watched("CN"):
        _docs(f"cn_research:{s}", "eastmoney", lambda s=s: aks.fetch_research_em(s))


def job_flash() -> None:
    _docs("flash_cls", "cls", aks.fetch_cls_flash)


def job_lhb() -> None:
    d = date.today().strftime("%Y%m%d")
    _docs(f"lhb:{d}", "eastmoney", lambda: aks.fetch_lhb(d))


def job_us_filings(syms: list[str] | None = None) -> None:
    us = syms if syms is not None else watched("US")
    with session_scope() as db:
        ciks = dict(db.execute(select(Security.symbol, Security.cik).where(Security.symbol.in_(us))).all())
    for s in us:
        if ciks.get(s):
            _docs(f"sec_filings:{s}", "sec", lambda s=s: sec.fetch_filings(s, ciks[s]))
    job_alerts_announcements()


# ---------- AI brief ----------
def _brief_one(s: str) -> None:
    def run():
        with session_scope() as db:
            doc = brief.make_brief(db, s)
            if doc is None:
                return 0
            db.add(doc)
            db.commit()
            return 1

    _record(f"brief:{s}", "llm", run)


def job_briefs(region: str | None = None) -> None:
    for s in watched(region):
        _brief_one(s)


# ---------- financial statements ----------
def job_fundamentals(syms: list[str] | None = None) -> None:
    syms = syms if syms is not None else watched()
    with session_scope() as db:
        ciks = dict(db.execute(select(Security.symbol, Security.cik).where(Security.symbol.in_(syms))).all())
    for s in syms:
        region = symbols.parse(s).region
        if region == "CN":
            fetch, source = (lambda s=s: fin.fetch_cn(s)), "sina"
        elif region == "HK":
            fetch, source = (lambda s=s: fin.fetch_hk(s)), "eastmoney"
        elif ciks.get(s):
            fetch, source = (lambda s=s: fin.fetch_us(s, ciks[s])), "sec"
        else:
            continue

        def run(fetch=fetch):
            recs = fetch()
            with session_scope() as db:
                return ingest.upsert_fundamentals(db, recs)

        _record(f"fundamentals:{s}", source, run)


# ---------- market indices ----------
def job_index_daily(lookback_days: int = 10) -> None:
    """Daily history for the overview indices (full history the first time, then the last few days)."""
    for ix in market.INDICES:
        def run(ix=ix):
            with session_scope() as db:
                last = ingest.last_bar_ts(db, ix.bar_symbol, "1d")
            bars = aks.fetch_index_daily(ix.key, ix.region)
            if last:
                bars = [b for b in bars if b.ts >= last - timedelta(days=lookback_days)]
            with session_scope() as db:
                return ingest.upsert_bars(db, bars, "sina")

        _record(f"index_daily:{ix.key}", "sina", run)


def spot_bars_to_store(db, spots: list, day: date) -> list:
    """Keep a spot-derived bar for today only if its previous close equals our stored close before today.

    Sina spot rows carry no date, so on a holiday they repeat the last session; that check (and the
    session-hours guard in job_index_spot) keeps a stale quote from being written as a bar for today.
    """
    keep = []
    for bar, prev in spots:
        stored = market.last_close_before(db, bar.symbol, day)
        if prev and stored and abs(prev / stored - 1) < 1e-4:
            keep.append(bar)
    return keep


def job_index_spot(now: datetime | None = None) -> None:
    now = now or datetime.now()
    today = datetime.combine(now.date(), datetime.min.time())
    for region, open_ in (("CN", cn_trading_now(now)), ("HK", hk_trading_now(now))):
        if not open_:
            continue
        keys = [ix.key for ix in market.INDICES if ix.region == region]

        def run(region=region, keys=keys):
            spots = aks.fetch_index_spot(region, keys, today)
            with session_scope() as db:
                return ingest.upsert_bars(db, spot_bars_to_store(db, spots, today.date()), "sina_spot")

        _record(f"index_spot:{region}", "sina", run)


# ---------- alerts ----------
def job_alerts_price() -> None:
    def run():
        with session_scope() as db:
            return alerts.evaluate_prices(db)

    _record("alerts:price", "local", run)


def job_alerts_announcements() -> None:
    def run():
        with session_scope() as db:
            return alerts.evaluate_announcements(db)

    _record("alerts:announcement", "local", run)


# ---------- rules phase 1: closing half hour and rule alerts ----------
TAIL_MAX_SYMBOLS = 50


def tail_symbols() -> list[str]:
    """Watched A-shares (SH/SZ/BJ), at most 50, in code order."""
    return watched("CN")[:TAIL_MAX_SYMBOLS]


def job_tail_flow(day: date | None = None) -> None:
    """15:50 on weekdays: Sina trade list -> tail_flow for each watched A-share. One request per symbol in
    the normal case; a failure is logged and not retried (the card falls back to the 5-minute estimate)."""
    day = day or date.today()
    if day.weekday() >= 5:
        return
    for s in tail_symbols():
        def run(s=s):
            rec = sina_bill.fetch_tail(s, day)
            if rec is None:  # holiday, suspension or nothing served: store nothing
                return 0
            with session_scope() as db:
                return market_store.upsert_tail(db, rec)

        _record(f"tail_flow:{s}", "sina_bill", run)


def job_alerts_rules() -> None:
    """Rule alerts (MACD bars, activity) once the day's daily bars are stored; deduplicated per trading day
    inside alerts.evaluate_rules."""
    def run():
        with session_scope() as db:
            return alerts.evaluate_rules(db)

    _record("alerts:rules", "local", run)
