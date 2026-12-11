"""Fetch jobs. Each job logs to FetchLog; one failing symbol never aborts the rest."""
import logging
import time
import traceback
from collections.abc import Callable
from datetime import date, datetime, timedelta

from sqlalchemy import select

from .. import brief, ingest, symbols
from ..db import session_scope
from ..models import Bar, FetchLog, Security, WatchItem
from ..sources import akshare_src as aks
from ..sources import fundamentals as fin
from ..sources import sec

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


def cn_trading_now(now: datetime | None = None) -> bool:
    now = now or datetime.now()
    if now.weekday() >= 5:
        return False
    t = now.time()
    return (t >= datetime.strptime("09:30", "%H:%M").time() and t <= datetime.strptime("11:31", "%H:%M").time()) or \
           (t >= datetime.strptime("13:00", "%H:%M").time() and t <= datetime.strptime("15:01", "%H:%M").time())


def job_minute_cn() -> None:
    if not cn_trading_now():
        return
    for s in watched("CN"):
        def run(s=s):
            today = datetime.combine(date.today(), datetime.min.time())
            bars = [b for b in aks.fetch_minute_bars_cn(s, "5") if b.ts >= today - timedelta(days=5)]
            with session_scope() as db:
                return ingest.upsert_bars(db, bars, "sina")

        _record(f"minute_cn:{s}", "sina", run)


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


def job_cn_disclosures(syms: list[str] | None = None, days: int = 90) -> None:
    """Per-stock announcement history from CNINFO (the all-market Eastmoney feed only covers recent days)."""
    start = (date.today() - timedelta(days=days)).strftime("%Y%m%d")
    end = date.today().strftime("%Y%m%d")
    for s in syms if syms is not None else watched("CN"):
        _docs(f"cn_disclosures:{s}", "cninfo", lambda s=s: aks.fetch_disclosures_cninfo(s, start, end))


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


# ---------- AI brief ----------
def job_briefs(region: str | None = None) -> None:
    for s in watched(region):
        def run(s=s):
            with session_scope() as db:
                doc = brief.make_brief(db, s)
                if doc is None:
                    return 0
                db.add(doc)
                db.commit()
                return 1

        _record(f"brief:{s}", "llm", run)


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
