"""Single fetch worker process (the only DB writer besides user actions). Times are Asia/Shanghai."""
import logging
import os
from datetime import datetime

from apscheduler.schedulers.blocking import BlockingScheduler

from ..config import get_settings
from ..db import init_db
from . import tasks

TZ = "Asia/Shanghai"


def _proxy_env() -> None:
    p = get_settings().http_proxy
    if p:  # akshare uses requests, which honours these
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            os.environ.setdefault(k, p)
        os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")


def build_scheduler() -> BlockingScheduler:
    s = BlockingScheduler(timezone=TZ, job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 300})
    s.add_job(tasks.job_universe, "cron", hour=8, minute=30, id="universe")
    s.add_job(tasks.job_backfill_missing, "interval", minutes=1, id="backfill")
    s.add_job(tasks.job_minute_cn, "cron", day_of_week="mon-fri", hour="9-15", minute="*/5", id="minute_cn")
    # daily bars: after CN/HK close, and after US close (Beijing morning)
    s.add_job(tasks.job_daily_bars, "cron", day_of_week="mon-fri", hour=16, minute=30, id="daily_bars_cn_hk")
    s.add_job(tasks.job_daily_bars, "cron", day_of_week="tue-sat", hour=6, minute=0, id="daily_bars_us")
    # catch-up: re-fetch bars the regular run missed (uplink down, source hiccup); briefs of caught-up symbols
    # are regenerated. Each check is a no-op when every watched symbol is current.
    for region, days, hours in (("CN", "mon-fri", "17,19,22"), ("HK", "mon-fri", "17,19,22"),
                                ("US", "tue-sat", "8,10,12")):
        s.add_job(tasks.job_catch_up_bars, "cron", day_of_week=days, hour=hours, minute=30, args=[region],
                  id=f"catch_up_bars_{region.lower()}")
    # indices: history hourly (also right at start, so the overview is filled after a restart or a close),
    # and Sina spot every 2 minutes while the CN or HK session is open
    s.add_job(tasks.job_index_daily, "interval", minutes=60, next_run_time=datetime.now(), id="index_daily")
    s.add_job(tasks.job_index_spot, "cron", day_of_week="mon-fri", hour="9-16", minute="*/2", id="index_spot")
    # closing half hour of watched A-shares from the Sina trade list (after the close, before the 16:30 bars)
    s.add_job(tasks.job_tail_flow, "cron", day_of_week="mon-fri", hour=15, minute=50, id="tail_flow")
    s.add_job(tasks.job_flash, "interval", minutes=5, id="flash")
    s.add_job(tasks.job_cn_notices, "interval", minutes=30, id="cn_notices")
    s.add_job(tasks.job_cn_news, "interval", minutes=30, id="cn_news")
    s.add_job(tasks.job_cn_research, "cron", hour=19, minute=0, id="cn_research")
    s.add_job(tasks.job_fundamentals, "cron", hour=21, minute=0, id="fundamentals")
    s.add_job(tasks.job_cn_disclosures, "cron", hour=20, minute=0, kwargs={"days": 7}, id="cn_disclosures")
    s.add_job(tasks.job_lhb, "cron", day_of_week="mon-fri", hour=18, minute=30, id="lhb")
    s.add_job(tasks.job_us_filings, "interval", hours=2, id="us_filings")
    s.add_job(tasks.job_briefs, "cron", day_of_week="mon-fri", hour=17, minute=0, args=["CN"], id="briefs_cn")
    s.add_job(tasks.job_briefs, "cron", day_of_week="mon-fri", hour=17, minute=20, args=["HK"], id="briefs_hk")
    s.add_job(tasks.job_briefs, "cron", day_of_week="tue-sat", hour=7, minute=0, args=["US"], id="briefs_us")
    return s


def run_forever() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    _proxy_env()
    init_db()
    tasks.job_universe() if os.environ.get("STOCK_INTEL_BOOT_UNIVERSE") == "1" else None
    build_scheduler().start()
