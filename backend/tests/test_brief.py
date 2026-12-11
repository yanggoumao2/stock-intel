from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from stock_intel import auth, brief, db as dbmod, ingest, texts
from stock_intel.api.main import app
from stock_intel.models import Bar
from stock_intel.sources.base import BarRec, DocRec


def _bars(n=70, start=100.0):
    d0 = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=n)
    return [BarRec("600519.SH", "1d", d0 + timedelta(days=i), start + i, start + i + 1, start + i - 1, start + i,
                   1000.0 if i < n - 1 else 3000.0) for i in range(n)]


@pytest.fixture
def db(tmp_path):
    dbmod.init_db(f"sqlite:///{tmp_path / 't.db'}")
    with dbmod.session_scope() as s:
        yield s


def test_price_stats_numbers():
    rows = [Bar(**b.__dict__) for b in _bars()]
    st = brief.price_stats(rows)
    assert st["close"] == 169.0
    assert st["chg_1d_pct"] == round((169 / 168 - 1) * 100, 2)
    assert st["chg_20d_pct"] == round((169 / 149 - 1) * 100, 2)
    assert st["high_60d"] == 170.0 and st["low_60d"] == 109.0
    assert st["vol_vs_20d_avg"] == 3.0


def test_prompt_lists_only_recent_docs_with_ids(db):
    ingest.upsert_bars(db, _bars(), "sina")
    now = datetime.now()
    ingest.insert_documents(db, [
        DocRec("600519.SH", "announcement", "eastmoney", "关于回购股份的公告", "u1", now - timedelta(days=2)),
        DocRec("600519.SH", "research", "eastmoney", "业绩稳健", "u2", now - timedelta(days=5), {"org": "某证券", "rating": "买入"}),
        DocRec("600519.SH", "news", "eastmoney", "很久以前的新闻", "u3", now - timedelta(days=200)),
        DocRec("000001.SZ", "news", "eastmoney", "别的股票", "u4", now),
    ])
    inp = brief.collect(db, "600519.SH")
    prompt = brief.build_prompt(inp, brief.fact_cards(inp), brief.select_events(inp), None, {})
    assert "[D1]" in prompt and "[D2]" in prompt and "[D3]" not in prompt
    assert "关于回购股份的公告" in prompt and "某证券" in prompt
    assert "很久以前" not in prompt and "别的股票" not in prompt


def test_make_brief_keeps_inputs_for_checking(db, monkeypatch):
    ingest.upsert_bars(db, _bars(), "sina")
    ingest.insert_documents(db, [DocRec("600519.SH", "announcement", "eastmoney", "关于回购股份方案的公告", "u1",
                                        datetime.now())])
    seen = {}
    out = '{"headline": "公司公布了回购方案", "headline_refs": ["D1"], "event_notes": [{"ref": "D1", "note": "公司打算回购自己的股票"}]}'
    monkeypatch.setattr(brief, "call_llm", lambda p, schema=None: seen.setdefault("prompt", p) and out)
    doc = brief.make_brief(db, "600519.SH")
    st = doc.extra["structured"]
    assert doc.kind == "brief" and st["headline"] == "公司公布了回购方案" and st["headline_source"] == "llm"
    assert st["events"][0]["tag"] == "good" and st["events"][0]["note"] == "公司打算回购自己的股票"
    assert "公司公布了回购方案" in doc.extra["content"] and "[D1]" in doc.extra["content"]  # old frontend view
    assert doc.extra["refs"][0]["url"] == "u1" and doc.extra["stats"]["close"] == 169.0
    assert doc.extra["validation"]["first_pass"] and doc.extra["validation"]["tier1_covered"]
    assert "chg_20d_pct" not in seen["prompt"]  # the model sees Chinese sentences, not raw keys
    assert brief.make_brief(db, "AAPL.US") is None  # nothing known -> no LLM call, no brief


def test_brief_endpoint_is_throttled_and_needs_a_watch(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCK_INTEL_DATA_DIR", str(tmp_path))
    from stock_intel.config import get_settings
    get_settings.cache_clear()
    dbmod.init_db(f"sqlite:///{tmp_path / 't.db'}")
    monkeypatch.setattr(brief, "call_llm", lambda p, schema=None: '{"headline": "走势平稳", "headline_refs": ["行情"]}')
    with dbmod.session_scope() as s:
        ingest.upsert_bars(s, _bars(), "sina")
        code = auth.create_invite(s, None)
    with TestClient(app) as c:
        c.post("/api/auth/register", json={"invite_code": code, "username": "user1", "password": "pw123456"})
        r = c.post("/api/securities/600519/brief")
        assert r.status_code == 400 and "还没加自选" in r.json()["detail"]  # not watched by anyone (AAPL case)
        assert c.put("/api/watchlist/600519").status_code == 200
        assert c.post("/api/securities/600519/brief").status_code == 200
        assert c.post("/api/securities/600519/brief").status_code == 429
        assert texts.LLM_DOWN == "本地模型暂时不可用，请稍后再试"
        got = c.get("/api/securities/600519/documents?kind=brief").json()[0]["extra"]
        assert got["structured"]["headline"] == "走势平稳" and got["content"].startswith("走势平稳")
    get_settings.cache_clear()


def test_company_news_preferred_over_market_roundups(db):
    from stock_intel.models import Security
    db.add(Security(symbol="000547.SZ", market="SZ", name="航天发展"))
    db.commit()
    now = datetime.now()
    roundups = [DocRec("000547.SZ", "news", "eastmoney", f"93股股东户数连降{i}", f"r{i}", now - timedelta(hours=i))
                for i in range(6)]
    own = [DocRec("000547.SZ", "news", "eastmoney", "航天发展中标某项目", "o1", now - timedelta(days=3)),
           DocRec("000547.SZ", "news", "eastmoney", "000547午后拉升", "o2", now - timedelta(days=4)),
           DocRec("000547.SZ", "news", "eastmoney", "板块异动", "o3", now - timedelta(days=5),
                  {"snippet": "603198 迎驾贡酒 000547 航天发展 ..."})]  # round-up: code only in the body
    old_research = DocRec("000547.SZ", "research", "eastmoney", "深度报告", "p1", now - timedelta(days=120))
    ingest.insert_documents(db, roundups + own + [old_research])
    _, docs = brief.gather(db, "000547.SZ")
    news = [d.title for d in docs if d.kind == "news"]
    assert "航天发展中标某项目" in news and "000547午后拉升" in news  # name or code in the title
    generic = [t for t in news if t.startswith("93股") or t == "板块异动"]
    assert len(generic) == brief.GENERIC_NEWS_MAX
    assert any(d.kind == "research" for d in docs)  # 120-day-old report is inside the 180-day window
