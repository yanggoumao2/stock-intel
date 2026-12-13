"""Rules phase 1, data layer: Tencent daily bars, Sina trade list -> closing half hour, tail fact, jobs, scripts.

No network: replies are trimmed copies of live answers captured on 2026-12-12 (tests/fixtures/p1) or hand-made.
"""
import importlib.util
import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from stock_intel import db as dbmod
from stock_intel import ingest, market_store, tail, texts
from stock_intel.jobs import tasks
from stock_intel.models import FetchLog, MarketBar1d, TailFlow
from stock_intel.sources import sina_bill, tencent
from stock_intel.sources.base import BarRec

FIX = Path(__file__).parent / "fixtures" / "p1"
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCK_INTEL_DATA_DIR", str(tmp_path))
    from stock_intel.config import get_settings
    get_settings.cache_clear()
    dbmod.init_db(f"sqlite:///{tmp_path / 't.db'}")
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setitem(tencent.LIMITER._min, "tencent", 0)
    monkeypatch.setitem(sina_bill.LIMITER._min, "sina_bill", 0)


# ---------------- Tencent ----------------
def test_tencent_parse_front_adjusted_reply():
    bars, key = tencent.parse_kline((FIX / "tx_sh600519_2025.txt").read_text("utf-8"), "sh600519", "600519.SH")
    assert key == "qfqday" and len(bars) == 8
    b = bars[0]
    # row: [date, open, close, high, low, volume(lots), {}, turnover %, amount (10k CNY)] -- close comes 2nd
    assert (b.ts, b.open, b.close, b.high, b.low) == (datetime(2024, 4, 24), 1562.64, 1559.26, 1565.57, 1548.99)
    assert b.volume == 17086 * 100 and b.turnover == 0.14 and b.amount == pytest.approx(289355.56 * 10000)
    assert bars[-1].ts == datetime(2026, 12, 11)
    assert [x.ts for x in bars] == sorted(x.ts for x in bars)


def test_tencent_star_market_uses_day_key_and_shares():
    bars, key = tencent.parse_kline((FIX / "tx_sh688981_2025.txt").read_text("utf-8"), "sh688981", "688981.SH")
    assert key == "day"
    assert bars[0].volume == 18526991  # STAR volume is already in shares
    # sanity: amount / volume lands inside the day's range (the unit check akshare documents)
    assert bars[0].low <= bars[0].amount / bars[0].volume <= bars[0].high


def test_tencent_delisted_stock_history():
    bars, _ = tencent.parse_kline((FIX / "tx_sh600747_2018.txt").read_text("utf-8"), "sh600747", "600747.SH")
    assert bars[-1].ts == datetime(2019, 12, 6) and bars[-1].close == 0.26


def test_tencent_parse_empty_and_unknown_code():
    assert tencent.parse_kline('kline_dayqfq2026={"code":0,"data":{}}', "sh600000", "600000.SH") == ([], "")
    assert tencent.parse_kline('kline_dayqfq2026={"code":0,"data":{"sh600000":{"qt":{}}}}',
                               "sh600000", "600000.SH") == ([], "")


def test_tencent_fetch_daily_windows_and_filter():
    calls = []
    text = (FIX / "tx_sh600519_2025.txt").read_text("utf-8")

    def get(url, params):
        calls.append(params["param"])
        return text

    bars = tencent.fetch_daily("600519.SH", date(2024, 5, 1), date(2026, 12, 11), get=get)
    assert calls == ["sh600519,day,2024-01-01,2025-12-31,640,qfq", "sh600519,day,2026-01-01,2026-12-31,640,qfq"]
    assert bars and all(datetime(2024, 5, 1) <= b.ts <= datetime(2026, 12, 11) for b in bars)
    assert len({b.ts for b in bars}) == len(bars)  # overlapping windows are de-duplicated


def test_tencent_rejects_non_a_share():
    with pytest.raises(ValueError):
        tencent.tx_code("00700.HK")


# ---------------- Sina trade list ----------------
def T(t, price, vol, kind):
    return {"ticktime": t, "price": str(price), "volume": str(vol), "prev_price": str(price), "kind": kind}


def test_aggregate_window_sides_auction_and_big_split():
    rows = [
        T("15:00:00", 10.0, 50000, "D"),     # closing auction: own bucket, not a sell
        T("14:57:03", 10.0, 1000, "U"),      # after 14:57:00: auction period
        T("14:57:00", 10.0, 30000, "U"),     # 300,000 -> big buy; the 14:57:00 snapshot is still continuous
        T("14:45:00", 10.0, 1000, "D"),      # 10,000 sell
        T("14:40:00", 10.0, 500, "E"),       # neutral: total only
        T("14:30:00", 10.0, 25000, "D"),     # 250,000 -> big sell, window start is inclusive
        T("14:29:59", 10.0, 99999, "U"),     # before the window
    ]
    rec = sina_bill.aggregate(sina_bill.parse_ticks(rows), "000001.SZ", date(2026, 12, 11))
    assert rec.window == "14:30-14:57"
    assert rec.buy_amt == 300000 and rec.sell_amt == 260000
    assert rec.total_amt == 300000 + 10000 + 5000 + 250000
    assert rec.big_buy_amt == 300000 and rec.big_sell_amt == 250000
    assert rec.auction_amt == 500000 + 10000
    assert rec.ticks == 4


def test_aggregate_none_without_window_trades():
    rows = [T("11:20:00", 10.0, 100, "U")]
    assert sina_bill.aggregate(sina_bill.parse_ticks(rows), "000001.SZ", date(2026, 12, 11)) is None
    assert sina_bill.aggregate([], "000001.SZ", date(2026, 12, 11)) is None


def test_parse_ticks_skips_bad_rows():
    rows = [T("14:31:00", 10.0, 100, "U"), {"ticktime": "14:31", "price": "1", "volume": "1"},
            {"ticktime": "14:32:00", "price": "", "volume": "1"}, T("14:33:00", 10.0, 0, "D"), "junk"]
    assert [t.time for t in sina_bill.parse_ticks(rows)] == ["14:31:00"]


def test_aggregate_real_reply_sz300750():
    rows = json.loads((FIX / "bill_sz300750_20261211.json").read_text("utf-8"))
    rec = sina_bill.aggregate(sina_bill.parse_ticks(rows), "300750.SZ", date(2026, 12, 11))
    assert rec.auction_amt == pytest.approx(206.34 * 793749)  # the single 15:00:00 print, labelled D by Sina
    assert 0 < rec.buy_amt + rec.sell_amt <= rec.total_amt
    assert rec.big_buy_amt <= rec.buy_amt and rec.big_sell_amt <= rec.sell_amt
    in_window = [r for r in rows if "14:30:00" <= r["ticktime"] <= "14:57:00"]
    assert rec.ticks == len(in_window) > 100


def test_fetch_ticks_pages_until_before_window():
    pages = {1: [T(f"14:{50 - i // 100:02d}:{i % 60:02d}", 10, 100, "U") for i in range(1000)],
             2: [T("14:31:00", 10, 100, "D"), T("14:20:00", 10, 100, "U")]}
    seen = []

    def get(url, params, referer):
        seen.append((params["page"], params["day"], params["symbol"]))
        return pages[int(params["page"])]

    ticks = sina_bill.fetch_ticks("300750.SZ", date(2026, 12, 11), get=get)
    assert [p for p, _, _ in seen] == ["1", "2"] and seen[0][1:] == ("2026-12-11", "sz300750")
    assert len(ticks) == 1002


def test_fetch_ticks_single_page_when_it_reaches_14_30():
    seen = []

    def get(url, params, referer):
        seen.append(params["page"])
        return [T("14:59:00", 10, 100, "U")] * 999 + [T("14:10:00", 10, 100, "U")]

    sina_bill.fetch_ticks("600519.SH", date(2026, 12, 11), get=get)
    assert seen == ["1"]


# ---------------- storage + tail fact ----------------
def rec(day=date(2026, 12, 11), buy=300.0, sell=100.0, total=1000.0):
    return sina_bill.TailRec("600519.SH", day, "14:30-14:57", buy, sell, total, 200.0, 0.0, 50.0, 12)


def test_tail_fact_from_bill_row_is_idempotent_and_wordsafe(db):
    with dbmod.session_scope() as s:
        market_store.upsert_tail(s, rec())
        market_store.upsert_tail(s, rec(buy=400.0))
        assert len(list(s.scalars(select(TailFlow)))) == 1
        f = tail.tail_fact(s, "600519.SH")
    assert f["method"] == "bill" and f["date"] == "2026-12-11" and f["window"] == "14:30-14:57"
    assert f["net_active"] == 300.0 and f["net_ratio"] == 0.3
    assert f["net_active_big"] == 200.0 and f["big_threshold"] == 200000
    for note in (tail.NOTE_BILL, tail.NOTE_5M):
        assert not [w for w in texts.BANNED_WORDS if w in note], note
        assert "主力" not in note and len(note) <= 30


def put5m(day, closes, sym="600519.SH"):
    """5-minute bars ending 14:25 .. 15:00 with the given closes, volume 100 each."""
    t0 = datetime.combine(day, datetime.min.time()) + timedelta(hours=14, minutes=25)
    with dbmod.session_scope() as s:
        ingest.upsert_bars(s, [BarRec(sym, "5m", t0 + timedelta(minutes=5 * i), c, c, c, c, 100.0)
                               for i, c in enumerate(closes)], "test")


def test_tail_fact_falls_back_to_5m_when_bill_is_older(db):
    with dbmod.session_scope() as s:
        market_store.upsert_tail(s, rec(day=date(2026, 12, 10)))
    # 14:25, 14:30 | 14:35 up, 14:40 down, 14:45 flat, 14:50 up, 14:55 up, 15:00 down
    put5m(date(2026, 12, 11), [10, 10, 11, 10, 10, 12, 13, 12])
    with dbmod.session_scope() as s:
        f = tail.tail_fact(s, "600519.SH")
    assert f["method"] == "5m_approx" and f["date"] == "2026-12-11" and f["window"] == "14:30-15:00"
    assert f["net_active"] is None and f["net_ratio"] is None and f["net_active_big"] is None
    assert f["total"] == (11 + 10 + 10 + 12 + 13 + 12) * 100
    assert f["share_of_day"] == round(68 / 88, 4)  # whole day = these 8 bars
    assert f["price_change_pct"] == 20.0  # 14:30 close 10 -> 15:00 close 12


def test_tail_fact_ignores_unfinished_session(db):
    with dbmod.session_scope() as s:
        market_store.upsert_tail(s, rec(day=date(2026, 12, 10)))
    put5m(date(2026, 12, 11), [10, 10, 11])  # ends at 14:35: session still open
    with dbmod.session_scope() as s:
        f = tail.tail_fact(s, "600519.SH")
    assert f["method"] == "bill" and f["date"] == "2026-12-10"


def test_tail_fact_none_without_data(db):
    with dbmod.session_scope() as s:
        assert tail.tail_fact(s, "600519.SH") is None


def test_replace_market_bars(db):
    mk = lambda d, c: tencent.MarketBarRec("600519.SH", datetime(2026, 12, d), c, c, c, c, 1.0, 1.0, 0.1)
    with dbmod.session_scope() as s:
        market_store.upsert_market_bars(s, [mk(9, 1.0), mk(10, 1.0)])
        market_store.replace_market_bars(s, "600519.SH", [mk(10, 2.0), mk(11, 2.0)])
        rows = list(s.scalars(select(MarketBar1d).order_by(MarketBar1d.ts)))
        assert [(r.ts.day, r.close) for r in rows] == [(10, 2.0), (11, 2.0)]
        assert market_store.last_market_bar_ts(s, "600519.SH") == datetime(2026, 12, 11)


# ---------------- jobs ----------------
def test_job_tail_flow_stores_logs_and_skips_weekend(db, monkeypatch):
    monkeypatch.setattr(tasks, "watched", lambda region=None: ["000001.SZ", "600519.SH", "688981.SH"])

    def fake(sym, day):
        if sym == "000001.SZ":
            raise RuntimeError("HTTP 456")
        if sym == "688981.SH":
            return None
        return sina_bill.TailRec(sym, day, "14:30-14:57", 1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 1)

    monkeypatch.setattr(sina_bill, "fetch_tail", fake)
    tasks.job_tail_flow(date(2026, 12, 12))  # Saturday: nothing
    with dbmod.session_scope() as s:
        assert not list(s.scalars(select(FetchLog)))
    tasks.job_tail_flow(date(2026, 12, 11))
    with dbmod.session_scope() as s:
        logs = {l.job: l for l in s.scalars(select(FetchLog))}
        flows = list(s.scalars(select(TailFlow)))
    assert [f.symbol for f in flows] == ["600519.SH"]
    assert logs["tail_flow:000001.SZ"].ok is False and "456" in logs["tail_flow:000001.SZ"].error
    assert logs["tail_flow:688981.SH"].ok and logs["tail_flow:688981.SH"].rows == 0
    assert len(logs) == 3  # one attempt each, no retry


def test_tail_symbols_capped(monkeypatch):
    monkeypatch.setattr(tasks, "watched", lambda region=None: [f"{600000 + i}.SH" for i in range(80)])
    assert len(tasks.tail_symbols()) == 50


def test_minute_cutoff_tops_up_then_goes_incremental(db):
    today = date(2026, 12, 11)
    full = datetime(2026, 11, 11)
    assert tasks.minute_cutoff("600519.SH", today) == full
    put5m(date(2026, 12, 8), [10, 10])  # only a few days stored (the old 5-day retention)
    assert tasks.minute_cutoff("600519.SH", today) == full
    put5m(date(2026, 11, 12), [10, 10])  # now ~a month of history
    assert tasks.minute_cutoff("600519.SH", today) == datetime(2026, 12, 7)


def test_worker_schedules_tail_flow():
    pytest.importorskip("apscheduler")
    from stock_intel.jobs import worker
    jobs = {j.id: j for j in worker.build_scheduler().get_jobs()}
    assert "tail_flow" in jobs
    assert "hour='15'" in str(jobs["tail_flow"].trigger) and "minute='50'" in str(jobs["tail_flow"].trigger)


# ---------------- scripts ----------------
def test_backfill_plan_and_run_one(db, tmp_path):
    bf = load_script("backfill_market")
    plan = bf.plan(["600519.SH"], {"600747.SH": date(2019, 12, 9), "600519.SH": date(2020, 1, 1)}, 3,
                   date(2026, 12, 12))
    assert plan[0] == ("600519.SH", date(2026, 12, 12) - timedelta(days=1095), date(2026, 12, 12))
    assert plan[1] == ("600747.SH", date(2019, 12, 9) - timedelta(days=1095), date(2019, 12, 9))
    assert len(plan) == 2  # a listed symbol is not fetched twice

    text = (FIX / "tx_sh600747_2018.txt").read_text("utf-8")
    ok, rows, err = bf.run_one("600747.SH", date(2016, 12, 9), date(2019, 12, 9), get=lambda u, p: text)
    assert ok and rows > 0 and err == ""

    def boom(u, p):
        raise ConnectionError("reset")

    ok, rows, err = bf.run_one("600519.SH", date(2024, 1, 1), date(2026, 12, 11), get=boom)
    assert not ok and "reset" in err
    with dbmod.session_scope() as s:
        logs = [(l.job, l.ok) for l in s.scalars(select(FetchLog).order_by(FetchLog.id))]
    assert logs == [("backfill_market:600747.SH", True), ("backfill_market:600519.SH", False)]

    p = tmp_path / "prog.json"
    prog = bf.load_progress(p)
    prog["done"]["600747.SH"] = "x"
    bf.save_progress(p, prog)
    assert bf.load_progress(p)["done"] == {"600747.SH": "x"}


def synthetic(n=260, seed=0.0):
    out = []
    for i in range(n):
        c = 10 + 2 * math.sin(i / 9 + seed) + i * 0.01
        out.append(tencent.MarketBarRec("x", datetime(2025, 1, 1) + timedelta(days=i), c, c * 1.02, c * 0.98, c,
                                        1000 + 500 * (1 + math.sin(i / 5)), None, None))
    return out


def test_backtest_counts_and_report():
    bt = load_script("backtest_rules")
    series = {"600001.SH": synthetic(), "300001.SZ": synthetic(seed=1.0)}
    accs = bt.evaluate(series)
    from stock_intel import indicators
    per_symbol = 260 - indicators.WARMUP  # days WARMUP-1 .. n-2
    assert accs["baseline"].n == 2 * per_symbol
    assert len(accs["baseline"].ret[20]) == 2 * (per_symbol - 19)
    assert accs["green_shrink"].n > 0 and accs["red_shrink"].n > 0  # a sine wave has both turns
    text = bt.report(accs, bt.meta_of(series))
    for must in ("幸存者偏差", "手续费", "涨跌停", "不独立", "第 20 个交易日", "全部交易日（基准）"):
        assert must in text


def test_backtest_fast_series_matches_prefix_rule_states(monkeypatch):
    """The one-pass indicators.rule_series must give what rule_states says on each prefix (the alert path)."""
    bt = load_script("backtest_rules")
    from stock_intel import indicators
    bars = synthetic(200) + synthetic(60, seed=2.0)
    fast = bt.daily_states(bars)
    monkeypatch.delattr(indicators, "rule_series", raising=False)
    slow = bt.daily_states(bars)
    assert slow[indicators.WARMUP - 2] is None
    start = indicators.WARMUP - 1
    assert fast[start:] == slow[start:]
    assert any(fast[start:])
