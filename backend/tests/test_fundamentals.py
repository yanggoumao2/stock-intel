from datetime import datetime

import pandas as pd
import pytest

from stock_intel import brief, db as dbmod, finsummary, ingest
from stock_intel.sources import fundamentals as fin


@pytest.fixture
def db(tmp_path):
    dbmod.init_db(f"sqlite:///{tmp_path / 't.db'}")
    with dbmod.session_scope() as s:
        yield s


def _cn_df():  # shape copied from the 2026-12-11 probe of 000547 (values abridged)
    return pd.DataFrame([
        {"选项": "常用指标", "指标": "营业总收入", "20260930": "1440776753.94", "20250930": "1200000000", "20251231": "1900000000"},
        {"选项": "常用指标", "指标": "归母净利润", "20260930": "-332613426.4", "20250930": "-100000000", "20251231": "nan"},
        {"选项": "常用指标", "指标": "毛利率", "20260930": "13.483787", "20250930": "15.0", "20251231": "14"},
        {"选项": "每股指标", "指标": "基本每股收益", "20260930": "-0.21", "20250930": "-0.06", "20251231": "-0.1"},  # other block ignored
        {"选项": "常用指标", "指标": "基本每股收益", "20260930": "-0.21", "20250930": "-0.06", "20251231": "-0.1"},
    ])


def test_cn_abstract_parsing_takes_common_block_only():
    recs = fin.to_cn(_cn_df(), "000547.SZ")
    eps = [r for r in recs if r.metric == "eps"]
    assert len(eps) == 3  # not duplicated by the 每股指标 block
    assert {r.span for r in recs} == {"YTD"}
    assert not any(r.metric == "net_profit" and r.period_end == datetime(2025, 12, 31) for r in recs)  # NaN skipped
    gm = next(r for r in recs if r.metric == "gross_margin" and r.period_end == datetime(2026, 9, 30))
    assert gm.unit == "%" and gm.value == pytest.approx(13.483787)


def test_cn_summary_yoy_and_loss_handling(db):
    ingest.upsert_fundamentals(db, fin.to_cn(_cn_df(), "000547.SZ"))
    (line,) = finsummary.summary_lines(db, "000547.SZ", "CN")
    assert line.startswith("2026年三季报（1–9月累计）")
    assert "营业总收入 14.41亿元（同比 +20.1%）" in line  # A-share figure is 营业总收入
    assert "归母净利润 -3.33亿元（上年同期 -1.00亿元，不计算同比）" in line  # no growth rate against a loss
    assert "毛利率 13.48%" in line and "同比" not in line.split("毛利率")[1].split("；")[0]


def test_hk_indicator_parsing():
    df = pd.DataFrame([{"REPORT_DATE": "2026-09-30 00:00:00", "OPERATE_INCOME": "608579000000", "HOLDER_PROFIT": "177727000000",
                        "GROSS_PROFIT_RATIO": "56.78", "ROE_AVG": "15.02", "DEBT_ASSET_RATIO": "44.69", "BASIC_EPS": "19.697",
                        "CURRENCY": "人民币"}])
    recs = {r.metric: r for r in fin.to_hk(df, "00700.HK")}
    assert recs["revenue"].unit == "CNY" and recs["revenue"].value == 608579000000
    assert recs["debt_ratio"].unit == "%"


def test_us_frames_split_quarter_year_and_instant(db):
    facts = {"facts": {"us-gaap": {
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
            {"end": "2026-06-27", "val": 364357000000, "frame": None},          # 9-month YTD: no frame -> ignored
            {"end": "2026-06-27", "val": 109417000000, "frame": "CY2026Q2"},
            {"end": "2025-06-28", "val": 100000000000, "frame": "CY2025Q2"},
            {"end": "2026-09-26", "val": 478834000000, "frame": "CY2026"}]}},
        "GrossProfit": {"units": {"USD": [{"end": "2026-06-27", "val": 54770000000, "frame": "CY2026Q2"}]}},
        "Liabilities": {"units": {"USD": [{"end": "2026-06-27", "val": 275746000000, "frame": "CY2026Q2I"}]}},
        "Assets": {"units": {"USD": [{"end": "2026-06-27", "val": 383266000000, "frame": "CY2026Q2I"}]}},
    }}}
    recs = fin.to_us(facts, "AAPL.US")
    q = {(r.metric, r.period_end.year) for r in recs if r.span == "Q"}
    assert ("revenue", 2026) in q and ("gross_margin", 2026) in q
    assert [r.value for r in recs if r.span == "FY" and r.metric == "revenue"] == [478834000000]
    debt = next(r for r in recs if r.metric == "debt_ratio")
    assert debt.span == "I" and debt.value == pytest.approx(275746 / 383266 * 100, rel=1e-4)
    assert not any(r.metric.startswith("_") for r in recs)

    ingest.upsert_fundamentals(db, recs)
    lines = finsummary.summary_lines(db, "AAPL.US", "US")
    assert lines[0].startswith("截至2026-06-27的单季度") and "营业收入 1094.17亿美元（同比 +9.4%）" in lines[0]
    assert any(l.startswith("截至2026-09-26的财年") for l in lines)


def test_brief_prompt_includes_financials(db, monkeypatch):
    ingest.upsert_fundamentals(db, fin.to_cn(_cn_df(), "000547.SZ"))
    seen = {}
    monkeypatch.setattr(brief, "call_llm", lambda p, schema=None: seen.setdefault("p", p) and '{"headline": "财务数据已更新", "headline_refs": ["财务"]}')
    doc = brief.make_brief(db, "000547.SZ")  # no bars and no documents, financials alone are enough
    assert "【财务摘要】" in seen["p"] and "营业总收入 14.41亿元" in seen["p"]
    assert doc.extra["financials"][0].startswith("2026年三季报")


def test_fundamentals_endpoint_table(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from stock_intel import auth
    from stock_intel.api.main import app
    from stock_intel.config import get_settings

    monkeypatch.setenv("STOCK_INTEL_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    dbmod.init_db(f"sqlite:///{tmp_path / 'e.db'}")
    with dbmod.session_scope() as s:
        ingest.upsert_fundamentals(s, fin.to_cn(_cn_df(), "000547.SZ"))
        code = auth.create_invite(s, None)
    with TestClient(app) as c:
        assert c.get("/api/securities/000547/fundamentals").status_code == 401
        c.post("/api/auth/register", json={"invite_code": code, "username": "fin_user", "password": "pw123456"})
        d = c.get("/api/securities/000547/fundamentals").json()
    (t,) = d["tables"]
    assert t["span"] == "YTD" and t["periods"] == ["2026-09-30", "2025-12-31", "2025-09-30"]
    rev = next(r for r in t["rows"] if r["metric"] == "revenue")
    assert rev["values"] == ["14.41亿元", "19.00亿元", "12.00亿元"]
    assert d["summary"][0].startswith("2026年三季报") and d["source"] == "新浪财经财务摘要"
    get_settings.cache_clear()
