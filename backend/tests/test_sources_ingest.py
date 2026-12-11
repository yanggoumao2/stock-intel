from datetime import datetime

import pandas as pd
import pytest

from stock_intel import db as dbmod, ingest
from stock_intel.models import Bar, Document, Security
from stock_intel.sources import akshare_src as aks, sec
from stock_intel.symbols import parse


@pytest.fixture
def db(tmp_path):
    dbmod.init_db(f"sqlite:///{tmp_path / 't.db'}")
    with dbmod.session_scope() as s:
        yield s


def test_sina_code_mapping():
    assert aks.sina_code(parse("600519")) == "sh600519"
    assert aks.sina_code(parse("000001.SZ")) == "sz000001"
    assert aks.sina_code(parse("BRK.B")) == "BRKB"


def test_bars_from_real_sina_rows_and_upsert_is_idempotent(db):
    df = pd.DataFrame([  # shapes copied from the 2026-12-10 probe
        {"date": "2026-12-09", "open": "1510", "high": "1530", "low": "1500", "close": "1520", "volume": "1", "amount": "2"},
        {"date": "2026-12-10", "open": "1520.0", "high": "1533.0", "low": "1510.8", "close": "1525.52",
         "volume": "2897585.0", "amount": "4424914467.0"},
        {"date": "2026-12-11", "open": "nan", "high": "1", "low": "1", "close": "1", "volume": "1", "amount": "1"},
    ])
    bars = aks.to_bars(df, "600519.SH")
    assert [b.ts for b in bars] == [datetime(2026, 12, 9), datetime(2026, 12, 10)]  # NaN row dropped
    ingest.upsert_bars(db, bars, "sina")
    bars[1].close = 1526.0  # intraday bar revised later in the day
    ingest.upsert_bars(db, bars, "sina")
    rows = db.query(Bar).order_by(Bar.ts).all()
    assert len(rows) == 2 and rows[1].close == 1526.0


def test_us_daily_has_datetime_strings_and_no_amount():
    df = pd.DataFrame([{"date": "2026-12-10 00:00:00", "open": "348.2", "high": "351.78", "low": "340.87",
                        "close": "341.43", "volume": "40289195.0"}])
    (b,) = aks.to_bars(df, "AAPL.US")
    assert b.ts == datetime(2026, 12, 10) and b.amount is None


def test_flash_news_without_symbol_is_not_duplicated(db):
    df = pd.DataFrame([{"标题": "", "内容": "财联社12月11日电，截至目前，南向资金净买入额达60亿港元。",
                        "发布日期": "2026-12-11", "发布时间": "13:54:15"}])
    recs = aks.to_cls_flash(df)
    assert recs[0].symbol is None and recs[0].title.startswith("财联社")
    assert ingest.insert_documents(db, recs) == 1
    assert ingest.insert_documents(db, aks.to_cls_flash(df)) == 0
    assert db.query(Document).count() == 1


def test_notices_map_codes_to_canonical_symbols(db):
    df = pd.DataFrame([
        {"代码": "603280", "名称": "南方路机", "公告标题": "关于召开业绩说明会的公告", "公告类型": "其他",
         "公告日期": "2026-12-09", "网址": "https://data.eastmoney.com/notices/detail/603280/x.html"},
        {"代码": "920309", "名称": "菊乐股份", "公告标题": "t", "公告类型": "其他", "公告日期": "2026-12-09", "网址": ""},
    ])
    recs = aks.to_notices_em(df)
    assert [r.symbol for r in recs] == ["603280.SH", "920309.BJ"]


def test_cn_universe_from_spot_codes():
    df = pd.DataFrame([{"代码": "sz302132", "名称": "中航成飞"}, {"代码": "bj920309", "名称": "菊乐股份"},
                       {"代码": "sh600519", "名称": "贵州茅台"}])
    assert [s.symbol for s in aks.to_cn_securities(df)] == ["302132.SZ", "920309.BJ", "600519.SH"]


def test_sec_universe_and_filings(db):
    tickers = {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
               "1": {"cik_str": 1067983, "ticker": "BRK-B", "title": "BERKSHIRE HATHAWAY INC"}}
    secs, ciks = sec.to_securities(tickers)
    assert ciks == {"AAPL.US": 320193, "BRK.B.US": 1067983}
    ingest.upsert_securities(db, secs, ciks)
    assert db.get(Security, "AAPL.US").cik == 320193

    sub = {"filings": {"recent": {
        "form": ["4", "10-Q", "8-K"], "accessionNumber": ["a", "0000320193-26-000105", "0000320193-26-000100"],
        "primaryDocument": ["x.xml", "aapl-20260927.htm", "ex.htm"], "filingDate": ["2026-12-10", "2026-10-31", "2026-10-30"],
        "reportDate": ["", "2026-09-27", ""], "primaryDocDescription": ["", "10-Q", ""]}}}
    docs = sec.to_filings(sub, "AAPL.US", 320193)
    assert [d.extra["form"] for d in docs] == ["10-Q", "8-K"]  # insider form 4 skipped
    assert docs[0].url == "https://www.sec.gov/Archives/edgar/data/320193/000032019326000105/aapl-20260927.htm"


def test_new_watch_backfills_bars_and_documents_once(db, monkeypatch):
    from stock_intel.jobs import tasks
    from stock_intel.models import FetchLog, User, WatchItem
    from stock_intel.sources.base import BarRec, DocRec

    calls = []
    monkeypatch.setattr(aks, "fetch_daily_bars", lambda s, start="19900101": calls.append(("bars", s)) or
                        [BarRec(s, "1d", datetime(2026, 12, 10), 1, 1, 1, 1)])
    monkeypatch.setattr(aks, "fetch_news_em", lambda s: calls.append(("news", s)) or
                        [DocRec(s, "news", "eastmoney", "n", "", datetime(2026, 12, 10))])
    monkeypatch.setattr(aks, "fetch_research_em", lambda s: calls.append(("research", s)) or [])
    db.add(User(id=1, username="u", password_hash="x"))
    db.add(WatchItem(user_id=1, symbol="000547.SZ"))
    db.commit()

    monkeypatch.setattr(aks, "fetch_disclosures_cninfo", lambda s, a, b: calls.append(("cninfo", s)) or [])
    tasks.job_backfill_missing()
    assert calls == [("bars", "000547.SZ"), ("news", "000547.SZ"), ("research", "000547.SZ"), ("cninfo", "000547.SZ")]
    tasks.job_backfill_missing()  # already has bars -> nothing fetched again
    assert len(calls) == 4
    t = db.query(FetchLog).first().started_at
    assert abs((t - datetime.now()).total_seconds()) < 60  # log times are local, not UTC


def test_same_announcement_from_eastmoney_and_cninfo_stored_once(db):
    em = aks.to_notices_em(pd.DataFrame([{"代码": "600519", "名称": "贵州茅台",
        "公告标题": "贵州茅台:贵州茅台关于召开2026年第三季度业绩说明会的公告", "公告类型": "其他",
        "公告日期": "2026-11-03", "网址": "https://data.eastmoney.com/x"}]))
    cn = aks.to_disclosures_cninfo(pd.DataFrame([{"代码": "600519", "简称": "贵州茅台",
        "公告标题": "贵州茅台关于召开2026年第三季度业绩说明会的公告", "公告时间": "2026-11-03 15:40:00",
        "公告链接": "http://www.cninfo.com.cn/x"}]))
    assert ingest.insert_documents(db, em) == 1
    assert ingest.insert_documents(db, cn) == 0
    other = aks.to_disclosures_cninfo(pd.DataFrame([{"代码": "600519", "简称": "贵州茅台",
        "公告标题": "贵州茅台关于回购股份的公告", "公告时间": "2026-11-03", "公告链接": ""}]))
    assert ingest.insert_documents(db, other) == 1


def test_rekey_documents_merges_old_cross_source_duplicates(tmp_path, monkeypatch, capsys):
    import sys
    from stock_intel import cli
    from stock_intel.config import get_settings
    from stock_intel.models import Document

    monkeypatch.setenv("STOCK_INTEL_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    dbmod.init_db()
    with dbmod.session_scope() as s:  # rows written under the old rule (source-specific keys)
        s.add_all([
            Document(dedup_key="old1", symbol="600519.SH", kind="announcement", source="eastmoney",
                     title="贵州茅台:关于回购的公告", url="a", published_at=datetime(2026, 11, 3), extra={}),
            Document(dedup_key="old2", symbol="600519.SH", kind="announcement", source="cninfo",
                     title="关于回购的公告", url="b", published_at=datetime(2026, 11, 3, 15, 40), extra={}),
            Document(dedup_key="old3", symbol=None, kind="flash", source="cls", title="快讯", url="",
                     published_at=datetime(2026, 12, 11, 9), extra={}),
        ])
        s.commit()
    monkeypatch.setattr(sys, "argv", ["stock-intel", "rekey-documents"])
    cli.main()
    assert "removed 1 duplicates" in capsys.readouterr().out
    with dbmod.session_scope() as s:
        rows = s.query(Document).order_by(Document.id).all()
        assert [r.source for r in rows] == ["eastmoney", "cls"]  # earliest copy kept
        assert not any(r.dedup_key.startswith(("old", "tmp:")) for r in rows)
    get_settings.cache_clear()


def test_init_db_tolerates_table_created_by_the_other_process(tmp_path, monkeypatch):
    """Web and worker start together; one may create a new table between the other's check and create."""
    from sqlalchemy.exc import OperationalError
    from stock_intel.db import Base

    real = Base.metadata.create_all
    calls = {"n": 0}

    def racy(engine, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            real(engine, **kw)  # the "other process" wins the race
            raise OperationalError("CREATE TABLE fundamentals", {}, Exception("table fundamentals already exists"))
        return real(engine, **kw)

    monkeypatch.setattr(Base.metadata, "create_all", racy)
    dbmod.init_db(f"sqlite:///{tmp_path / 'race.db'}")
    assert calls["n"] == 2
