"""v3 structured brief: event rule table, fact-card thresholds, freshness, model-output validation and fallback,
and the catch-up job for missed daily bars."""
import json
import re
from datetime import date, datetime, timedelta

import pytest

from stock_intel import brief, db as dbmod, events, facts, ingest, texts
from stock_intel.facts import BarLite
from stock_intel.models import Security, User, WatchItem
from stock_intel.sources.base import BarRec, DocRec

D = datetime


# ---------------- event rules ----------------
@pytest.mark.parametrize("title,tier,tag,explainer", [
    ("2025年年度业绩预告", 1, "none", "yjyg"),  # no direction in the title: never guessed
    ("2025年年度业绩预增公告", 1, "good", "yjyg"),
    ("2025年度业绩预告（扭亏为盈）", 1, "good", "yjyg"),
    ("2025年年度业绩预亏公告", 1, "bad", "yjyg"),
    ("2025年年度业绩预告更正公告", 1, "none", "yjyg"),  # a corrected forecast is important, not routine
    ("2025年度业绩快报", 1, "none", "yjkb"),
    ("关于首次公开发行前已发行股份上市流通的提示性公告", 1, "bad", "jiejin"),
    ("关于限售股上市流通的提示性公告", 1, "bad", "jiejin"),
    ("关于限售股上市流通的核查意见", 3, "none", None),  # accompanying document: routine
    ("关于持股5%以上股东减持股份预披露公告", 1, "bad", "jianchi"),
    ("关于股东提前终止减持计划的公告", 1, "none", "jianchi"),
    ("关于控股股东增持公司股份的公告", 2, "none", "zengchi"),  # not a plan: tier 2
    ("关于以集中竞价交易方式回购股份方案的公告", 1, "good", "zengchi"),
    ("关于回购注销部分限制性股票的公告", 2, "none", None),  # incentive-plan clean-up, not a buyback
    ("关于终止回购股份的公告", 2, "none", "zengchi"),
    ("关于收到深圳证券交易所问询函的公告", 1, "bad", "wenxun"),
    ("关于对深圳证券交易所年报问询函回复的公告", 1, "none", "wenxun"),  # letter, not a periodic report
    ("关于收到中国证监会立案告知书的公告", 1, "bad", "lian"),
    ("关于重大合同中标的公告", 1, "good", None),
    ("2025年第三季度报告", 1, "none", None),
    ("2025年年度报告摘要", 3, "none", None),
    ("关于召开2025年第一次临时股东大会的通知", 3, "none", None),
    ("第八届董事会第十次会议决议公告", 3, "none", None),
    ("北京市某律师事务所关于公司2025年第一次临时股东大会的法律意见书", 3, "none", None),
    ("关于公司章程修订的公告", 3, "none", None),
    ("关于股票交易异常波动的公告", 2, "none", None),
    ("关于为子公司提供担保的进展公告", 2, "none", None),
])
def test_cn_announcement_rules(title, tier, tag, explainer):
    g = events.grade_cn_announcement(title)
    assert (g.tier, g.tag, g.explainer) == (tier, tag, explainer), g
    assert g.rule  # every result explains itself behind the "?"


def test_other_kinds_and_tag_wording():
    assert events.grade("filing", "10-Q", {"form": "10-Q"}).tier == 1
    assert events.grade("filing", "8-K", {"form": "8-K"}).tier == 2
    assert events.grade("filing", "SC 13G", {"form": "SC 13G"}).tier == 3
    assert events.grade("lhb", "龙虎榜：某某").explainer == "lhb"
    assert events.tag_text("bad").startswith("通常被视为利空") and events.tag_text("none") == "未分类"
    explainers = {r.explainer for r in events.CN_RULES if r.explainer} | {"lhb"}
    assert explainers == {"yjyg", "yjkb", "jiejin", "jianchi", "zengchi", "wenxun", "lian", "lhb"}  # the 8 cards


@pytest.mark.parametrize("t,ok", [("公告称控股股东计划减持部分股份", True), ("股东计划卖出部分股份", False), ("可能跌破前低", False),
                                 ("建议逢低买入", False), ("可以考虑买入", False), ("投资者应该卖出", False),
                                 ("近期上涨三成", False), ("成交放大两倍", False), ("一季度营收增长", True), ("上涨20%", False)])
def test_text_checks_allow_facts_but_not_advice(t, ok):
    assert (not brief.text_problems(t, 60)) is ok


# ---------------- fact thresholds ----------------
@pytest.mark.parametrize("pp,band", [(5.0, "similar"), (5.01, "strong"), (-5.0, "similar"), (-5.01, "weak"),
                                     (0, "similar")])
def test_rel_band_edges(pp, band):
    assert facts.rel_band(pp) == band


@pytest.mark.parametrize("ratio,band", [(0.49, "very_low"), (0.5, "low"), (0.69, "low"), (0.7, "normal"),
                                        (1.29, "normal"), (1.3, "high"), (1.99, "high"), (2.0, "very_high")])
def test_volume_band_edges(ratio, band):
    assert facts.vol_band(ratio) == band


def _series(closes, start=D(2026, 9, 1), vols=None, hl=0.0):
    return [BarLite(start + timedelta(days=i), c + hl, c - hl, c, (vols or [100.0] * len(closes))[i])
            for i, c in enumerate(closes)]


def test_rel_fact_aligns_benchmark_dates_and_reports_excess():
    stock = _series([100.0] * 10 + [100.0 + i for i in range(21)])  # last 21 closes 100..120 -> +20%
    bench = [b for b in _series([1000.0] * 10 + [1000.0 + 5 * i for i in range(21)]) if b.ts.day % 7]  # gaps
    f = facts.rel_fact(stock, bench, "沪深300")
    assert f["band"] == "strong" and f["stock_pct"] == 20.0
    assert f["value"] == round(f["stock_pct"] - f["bench_pct"], 2)
    assert "比大盘强" in f["text"] and "沪深300" in f["text"]
    assert facts.rel_fact(stock[:15], bench, "沪深300") is None  # not enough history: no card, no guess


def test_volume_and_range_facts():
    bars = _series([10.0] * 21, vols=[100.0] * 20 + [180.0])
    v = facts.volume_fact(bars)
    assert v["value"] == 1.8 and v["band"] == "high" and "1.8 倍" in v["text"]
    wide = _series([10.0, 20.0, 15.0], hl=0.0)
    r = facts.range_fact(wide)
    assert r["value"] == 0.5 and r["band"] == "normal" and "50%" in r["text"]
    narrow = _series([10.0, 10.5, 10.9])
    r = facts.range_fact(narrow)
    assert r["band"] == "narrow" and r["value"] is None and "窄幅" in r["text"]
    for t in (texts.RANGE_TEXT, texts.RANGE_NARROW_TEXT, texts.REL_DETAIL, texts.VOL_DETAIL):
        assert "接近高点" not in t and "接近低点" not in t
    lv = facts.levels(wide)
    assert lv[0]["price"] == 10.0 and lv[0]["alert_kind"] == "price_below" and lv[1]["price"] == 20.0


# ---------------- freshness ----------------
def test_freshness_uses_index_calendar_and_session_close():
    bench = [date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11)]
    # 2026-12-11 19:14: the 16:30 run failed, stock stuck on 12-10 while the index has 12-11 -> stale
    f = facts.freshness(date(2026, 12, 10), bench, "CN", D(2026, 12, 11, 19, 14))
    assert f["stale"] and f["lag"] == 1 and f["expected_as_of"] == "2026-12-11"
    # same day 10:00: today's bar is not due yet even though index spot wrote a provisional 12-11 bar
    assert not facts.freshness(date(2026, 12, 10), bench, "CN", D(2026, 12, 11, 10, 0))["stale"]
    # Saturday: Friday's bar present -> fresh
    assert not facts.freshness(date(2026, 12, 11), bench, "CN", D(2026, 12, 12, 9, 0))["stale"]


def test_freshness_holiday_vs_outage():
    # National Day: index also stops on 9-30; 10-1/10-2 are weekdays but not sessions -> not stale
    hol = facts.freshness(date(2026, 9, 30), [date(2026, 9, 29), date(2026, 9, 30)], "CN", D(2026, 10, 3, 12, 0))
    assert not hol["stale"]
    # uplink down for a week: index stale too, weekday rule still flags it
    out = facts.freshness(date(2026, 12, 4), [date(2026, 12, 4)], "CN", D(2026, 12, 11, 19, 0))
    assert out["stale"] and out["lag"] >= 4
    assert facts.freshness(None, [], "CN", D(2026, 12, 11, 19, 0))["stale"]


def test_expected_by_weekday_us_and_weekend():
    assert facts.expected_by_weekday("US", D(2026, 12, 12, 7, 0)) == date(2026, 12, 11)  # Sat morning: Fri
    assert facts.expected_by_weekday("US", D(2026, 12, 15, 5, 0)) == date(2026, 12, 11)  # Tue 05:00: Mon not ready
    assert facts.expected_by_weekday("CN", D(2026, 12, 13, 12, 0)) == date(2026, 12, 11)  # Sunday
    assert facts.expected_by_weekday("HK", D(2026, 12, 11, 16, 0)) == date(2026, 12, 10)  # HK bar due 16:30


# ---------------- validation, retry and fallback ----------------
@pytest.fixture
def db(tmp_path):
    dbmod.init_db(f"sqlite:///{tmp_path / 't.db'}")
    with dbmod.session_scope() as s:
        yield s


def _seed(db, n=70, sym="600519.SH"):
    d0 = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=n)
    ingest.upsert_bars(db, [BarRec(sym, "1d", d0 + timedelta(days=i), 100 + i, 101 + i, 99 + i, 100 + i, 1000.0)
                            for i in range(n)], "t")
    ingest.upsert_bars(db, [BarRec("^sh000300", "1d", d0 + timedelta(days=i), 4000, 4000, 4000, 4000, 1.0)
                            for i in range(n)], "t")
    now = datetime.now()
    routine = [DocRec(sym, "announcement", "cninfo", f"第八届董事会第{i}次会议决议公告", f"r{i}", now - timedelta(days=1))
               for i in range(10)]
    important = [DocRec(sym, "announcement", "cninfo", "关于持股5%以上股东减持股份预披露公告", "j1",
                        now - timedelta(days=20))]
    ingest.insert_documents(db, routine + important)


def _fake(monkeypatch, outputs):
    calls = []

    def call(prompt, schema=None):
        calls.append(prompt)
        assert schema["properties"].keys() == brief.SCHEMA["properties"].keys()  # Ollama gets the JSON schema
        return outputs[min(len(calls) - 1, len(outputs) - 1)]

    monkeypatch.setattr(brief, "call_llm", call)
    return calls


def _j(headline, refs=("行情",), notes=()):
    return json.dumps({"headline": headline, "headline_refs": list(refs),
                       "event_notes": [{"ref": r, "note": n} for r, n in notes]}, ensure_ascii=False)


def test_routine_announcements_are_counted_not_shown(db, monkeypatch):
    _seed(db)
    calls = _fake(monkeypatch, [_j("有股东计划减持", ("D1",))])
    doc = brief.make_brief(db, "600519.SH")
    st = doc.extra["structured"]
    assert st["routine_count"] == 10 and "董事会" not in calls[0]
    assert [e["title"] for e in st["events"]] == ["关于持股5%以上股东减持股份预披露公告"]
    assert st["events"][0]["tag"] == "bad" and st["events"][0]["explainer"] == "jianchi"
    assert st["benchmark"]["name"] == "沪深300" and {f["key"] for f in st["facts"]} - {"macd", "activity", "tail"} == {"rel_20d", "volume", "range_60d"}
    assert "另有 10 条例行公告" in doc.extra["content"]
    assert doc.extra["validation"]["tier1_covered"]


def test_digits_trigger_one_retry_then_pass(db, monkeypatch):
    _seed(db)
    calls = _fake(monkeypatch, [_j("近20日上涨20%"), _j("近期上涨，有股东计划减持", ("行情", "D1"))])
    v = brief.make_brief(db, "600519.SH").extra
    assert len(calls) == 2 and "含数字" in calls[1]  # the retry tells the model what was wrong
    assert v["structured"]["headline_source"] == "llm" and v["validation"]["retries"] == 1
    assert v["validation"]["headline_has_digits"] and v["validation"]["schema_first_pass"]
    assert not v["validation"]["first_pass"]


@pytest.mark.parametrize("bad", ["不是 JSON", _j("建议逢低买入"), _j("走势平稳", ("资料条目",)), _j("上涨三成 [D1]")])
def test_two_failures_fall_back_to_program_headline(db, monkeypatch, bad):
    _seed(db)
    calls = _fake(monkeypatch, [bad])
    doc = brief.make_brief(db, "600519.SH")
    st, v = doc.extra["structured"], doc.extra["validation"]
    assert len(calls) == 2 and st["headline_source"] == "fallback"
    assert not brief.DIGITS.search(st["headline"]) and not brief.text_problems(st["headline"], 999)
    assert st["facts"] and v["dropped"]  # fact cards survive; the reason is recorded
    assert "走势" in st["headline"]


def test_invalid_citation_marks_cite_not_ok(db, monkeypatch):
    _seed(db)
    _fake(monkeypatch, [_j("走势平稳", ("资料条目",))])
    assert brief.make_brief(db, "600519.SH").extra["validation"]["cite_ok"] is False


def test_bad_event_notes_are_dropped_individually(db, monkeypatch):
    _seed(db)
    _fake(monkeypatch, [_j("有股东计划减持", ("D1",), [("D1", "公告称控股股东计划减持部分股份"), ("D9", "不存在")])])
    doc = brief.make_brief(db, "600519.SH")
    assert doc.extra["structured"]["events"][0]["note"] == "公告称控股股东计划减持部分股份"
    assert doc.extra["validation"]["retries"] == 0 and any("D9" in x for x in doc.extra["validation"]["dropped"])
    _fake(monkeypatch, [_j("有股东计划减持", ("D1",), [("D1", "股东打算减持1%股份")])])
    doc = brief.make_brief(db, "600519.SH")
    assert doc.extra["structured"]["events"][0]["note"] == ""  # digits in a note: note dropped, headline kept
    assert doc.extra["structured"]["headline_source"] == "llm"


def test_stale_bars_still_produce_a_labelled_brief(db, monkeypatch):
    _seed(db)
    _fake(monkeypatch, [_j("走势平稳")])
    later = datetime.now() + timedelta(days=10)
    st = brief.make_brief(db, "600519.SH", now=later).extra["structured"]
    assert st["stale"] and st["as_of"] < st["expected_as_of"]


def test_no_benchmark_and_no_events_are_reported_as_gaps(db, monkeypatch):
    d0 = datetime.now() - timedelta(days=40)
    ingest.upsert_bars(db, [BarRec("600519.SH", "1d", d0 + timedelta(days=i), 10, 10.5, 9.5, 10, 100.0)
                            for i in range(30)], "t")
    _fake(monkeypatch, [_j("走势平稳")])
    st = brief.make_brief(db, "600519.SH").extra["structured"]
    assert "没有沪深300数据，无法和大盘比较" in st["gaps"] and texts.GAP_NO_EVENTS in st["gaps"]
    assert "rel_20d" not in {f["key"] for f in st["facts"]}


# ---------------- catch-up of missed daily bars ----------------
def test_catch_up_refetches_behind_symbols_and_regenerates_brief(tmp_path, monkeypatch):
    from stock_intel.jobs import tasks
    from stock_intel.sources import akshare_src as aks

    dbmod.init_db(f"sqlite:///{tmp_path / 'c.db'}")
    with dbmod.session_scope() as s:
        s.add(Security(symbol="600519.SH", market="SH", name="贵州茅台"))
        s.add(User(id=1, username="u", password_hash="x"))
        s.flush()
        s.add(WatchItem(user_id=1, symbol="600519.SH"))
        s.add(WatchItem(user_id=1, symbol="000001.SZ"))
        s.commit()
        ingest.upsert_bars(s, [BarRec("600519.SH", "1d", D(2026, 12, 10), 1, 1, 1, 1, 1.0),
                               BarRec("000001.SZ", "1d", D(2026, 12, 11), 1, 1, 1, 1, 1.0)], "t")
    now = D(2026, 12, 11, 17, 30)
    assert tasks.behind_symbols("CN", now) == ["600519.SH"]
    assert tasks.behind_symbols("CN", D(2026, 12, 11, 11, 0)) == []  # before the close nothing is due

    fetched = []
    monkeypatch.setattr(aks, "fetch_daily_bars", lambda s, start="19900101": fetched.append(s) or
                        [BarRec(s, "1d", D(2026, 12, 11), 2, 2, 2, 2, 1.0)])
    monkeypatch.setattr(brief, "call_llm", lambda p, schema=None: _j("走势平稳"))
    tasks.job_catch_up_bars("CN", now)
    assert fetched == ["600519.SH"]
    with dbmod.session_scope() as s:
        assert ingest.last_bar_ts(s, "600519.SH", "1d") == D(2026, 12, 11)
        from sqlalchemy import select
        from stock_intel.models import Document
        assert s.scalars(select(Document).where(Document.kind == "brief", Document.symbol == "600519.SH")).first()


# ---------------- copy rules (docs/v3-copy-rules.md section 5) ----------------
COPY_GREP = re.compile("买入|卖出|加仓|减仓|建仓|清仓|建议持有|抄底|逃顶|低吸|高抛|追涨|止盈|止损|割肉|补仓|支撑|压力位|阻力|"
                       "目标价|合理价|安全边际|突破|破位|看多|看空|看涨|看跌|有望|见底|见顶|拐点|机会|低估|高估|便宜|值得|"
                       "推荐|建议关注|重点关注|信号|评分|胜率|诊股|偏热|偏冷|大概率")


def test_program_copy_passes_the_copy_rules():
    program_texts = [v for k, v in vars(texts).items() if k.isupper() and isinstance(v, str)
                     and k not in ("ADVICE_PATTERN", "PREDICT_PATTERN", "ALERT_LEGACY_BELOW")]  # legacy text quotes the user's rule
    program_texts += [t for k, d in vars(texts).items() if k.isupper() and isinstance(d, dict) for t in d.values()]
    program_texts += [r.desc for r in events.CN_RULES]
    hits = [t for t in program_texts if COPY_GREP.search(t)]
    assert hits == []
    assert texts.DISCLAIMER == "这只是描述现状，不说明以后会涨还是会跌。"
    # the frontend shows DISCLAIMER once under every "?"; repeating it in the detail would show it twice
    assert not any(texts.DISCLAIMER in t for t in (texts.REL_DETAIL, texts.VOL_DETAIL, texts.RANGE_DETAIL))
    assert "买入" in brief.SYSTEM and "支撑" in brief.SYSTEM  # the model is told the banned words


@pytest.mark.parametrize("kind,th,chg,want", [
    ("change_pct_below", -5, -5.3, "当天跌了 5.30%，超过你设的 5%"),
    ("change_pct_above", 5, 6.1, "当天涨了 6.10%，超过你设的 5%"),
    ("change_pct_below", 5, 1.2, "当天涨了 1.20%，满足你设的旧条件"),  # legacy positive rule, not migrated
    ("price_above", 112, 1.0, "最新价 120，到了你设的 112 或以上"),
    ("price_below", 10.5, -1.0, "最新价 120，到了你设的 10.5 或以下"),
])
def test_alert_titles_are_plain_language(kind, th, chg, want):
    from stock_intel import alerts
    from stock_intel.models import AlertRule
    title = alerts.alert_title(AlertRule(kind=kind, threshold=th), {"change_pct": chg, "last": 120}, "茅台 600519.SH")
    assert want in title and not COPY_GREP.search(title)


def test_levels_are_rounded_to_cents():
    bars = _series([11.086026199934874, 12.5, 13.333333])
    assert [lv["price"] for lv in facts.levels(bars)] == [11.09, 13.33]


@pytest.mark.parametrize("head,bands,ok", [
    ("走势比大盘强，有股东减持", {"rel_20d": "strong"}, True),
    ("走势比大盘弱", {"rel_20d": "similar"}, False),  # ux's real-output case
    ("近期跑赢大盘", {"rel_20d": "weak"}, False),
    ("走势和大盘差不多", {"rel_20d": "strong"}, False),
    ("走势比大盘弱", {}, False),  # no card to back the claim
    ("成交比平时多", {"volume": "very_high"}, True),
    ("成交比平时多", {"volume": "normal"}, False),
    ("成交清淡", {"volume": "low"}, True),
    ("成交和平时差不多", {"volume": "high"}, False),
    ("公司公布了回购方案", {}, True),
])
def test_headline_direction_must_match_fact_cards(head, bands, ok):
    assert (not brief.consistency_problems(head, bands)) is ok


def test_inconsistent_headline_retries_then_falls_back(db, monkeypatch):
    _seed(db)  # the seeded stock rises far more than the flat benchmark: rel_20d band is "strong"
    calls = _fake(monkeypatch, [_j("走势比大盘弱")])
    doc = brief.make_brief(db, "600519.SH")
    assert len(calls) == 2 and "不一致" in calls[1]
    assert doc.extra["structured"]["headline_source"] == "fallback"
    assert "比大盘强" in doc.extra["structured"]["headline"]


# ---------------- financials block (dry run 2026-12-11: the v3 brief had lost all financial content) ----------------
from stock_intel import finsummary  # noqa: E402
from stock_intel.finsummary import Row  # noqa: E402


@pytest.mark.parametrize("row,text,direction", [
    (Row("revenue", 1.44e9, "CNY", 1.2e9), "营业收入 14.40亿元，比上年同期增长 20.0%", 1),
    (Row("revenue", 0.9e9, "CNY", 1.2e9), "营业收入 9.00亿元，比上年同期下降 25.0%", -1),
    (Row("net_profit", -3.33e8, "CNY", -4.89e8), "归母净利润 -3.33亿元，上年同期 -4.89亿元（仍亏损）", 1),
    (Row("net_profit", -1e8, "CNY", 2e8), "归母净利润 -1.00亿元，上年同期 2.00亿元（由盈利转为亏损）", -1),
    (Row("net_profit", 1e8, "CNY", -2e8), "归母净利润 1.00亿元，上年同期 -2.00亿元（由亏损转为盈利）", 1),
    (Row("op_cashflow", -3.77e8, "CNY", -0.17e8), "经营现金流净额 -3.77亿元，上年同期 -0.17亿元", -1),
    (Row("revenue", 1e9, "CNY", None), "营业收入 10.00亿元（没有找到上年同期数据）", None),
    (Row("revenue", 1.0004e9, "CNY", 1e9), "营业收入 10.00亿元，和上年同期基本持平", 0),  # not "增长 0.0%"
])
def test_plain_financial_sentences(row, text, direction):
    assert finsummary._plain_one(row) == (text, direction)


def test_financials_reach_structured_prompt_and_fallback(db, monkeypatch):
    from test_fundamentals import _cn_df
    from stock_intel.sources import fundamentals as fin
    _seed(db, sym="000547.SZ")
    ingest.upsert_fundamentals(db, fin.to_cn(_cn_df(), "000547.SZ"))
    calls = _fake(monkeypatch, ["不是 JSON"])
    doc = brief.make_brief(db, "000547.SZ")
    st = doc.extra["structured"]
    assert st["financials_period"] == "2026年三季报（1–9月累计）"
    assert [f["text"] for f in st["financials"]] == ["营业总收入 14.41亿元，比上年同期增长 20.1%",
                                                     "归母净利润 -3.33亿元，上年同期 -1.00亿元（仍亏损）"]
    assert st["financials"][0]["term"] == "revenue"
    assert "营业总收入 14.41亿元，比上年同期增长 20.1%" in calls[0]
    assert "营业总收入比上年同期增长" in st["headline"] and "亏损" in st["headline"]  # fallback covers financials too
    assert not brief.text_problems(st["headline"], 999) and not COPY_GREP.search(st["headline"])
    assert "财务（2026年三季报（1–9月累计））" in doc.extra["content"]


FIN = {"revenue": {"direction": -1, "value": 9e8, "prev": 1.2e9},
       "net_profit": {"direction": 1, "value": -3e8, "prev": -5e8}}


@pytest.mark.parametrize("head,ok", [
    ("营收下滑，仍处亏损", True),
    ("营收增长，有股东减持", False),
    ("利润有所改善但仍亏损", True),  # net profit direction +1 (loss narrowed)
    ("净利润下降", False),
    ("公司扭亏为盈", False),
    ("业绩预告显示利润增长", True),  # about the forecast event, not the latest report
    ("公司拟变更会计师事务所", True),
])
def test_financial_direction_words_must_match(head, ok):
    assert (not brief.fin_problems(head, FIN)) is ok
    assert brief.fin_problems("营收增长", {}) != []  # no financial data to back the claim


def test_schema_requires_one_note_per_event_but_missing_notes_do_not_retry(db, monkeypatch):
    sch = brief.schema_for(["D1", "D3"])
    assert sch["properties"]["event_notes"]["minItems"] == 2 and "event_notes" in sch["required"]
    assert sch["$defs"]["EventNote"]["properties"]["ref"]["enum"] == ["D1", "D3"]
    assert "minItems" not in brief.schema_for([])["properties"]["event_notes"]
    _seed(db)
    calls = _fake(monkeypatch, [_j("有股东计划减持", ("D1",))])  # no event notes at all
    v = brief.make_brief(db, "600519.SH").extra["validation"]
    assert len(calls) == 1 and v["notes_missing"] == 1 and "D1 缺少说明" in v["dropped"]


def test_cn_revenue_is_labelled_as_fetched():
    assert finsummary._plain_one(Row("revenue", 2e9, "CNY", 1e9), "CN")[0].startswith("营业总收入 ")
    assert finsummary._plain_one(Row("revenue", 2e9, "HKD", 1e9), "HK")[0].startswith("营业收入 ")


def test_llm_unavailable_still_saves_a_facts_only_brief(db, monkeypatch):
    import requests

    _seed(db)

    def down(prompt, schema=None):
        raise requests.ConnectionError("ollama not running")

    monkeypatch.setattr(brief, "call_llm", down)
    doc = brief.make_brief(db, "600519.SH")
    st, v = doc.extra["structured"], doc.extra["validation"]
    assert v["llm_unavailable"] is True and st["headline_source"] == "fallback"
    assert st["facts"] and st["events"] and st["headline"]
    assert any("本地模型不可用" in x for x in v["dropped"])


def test_llm_timeout_on_retry_keeps_the_first_failure(db, monkeypatch):
    import requests

    _seed(db)
    n = []

    def flaky(prompt, schema=None):
        n.append(1)
        if len(n) == 1:
            return _j("近20日上涨20%")
        raise requests.Timeout("slow")

    monkeypatch.setattr(brief, "call_llm", flaky)
    v = brief.make_brief(db, "600519.SH").extra["validation"]
    assert v["llm_unavailable"] and v["retries"] == 1 and v["headline_has_digits"]
    assert any("含数字" in x for x in v["dropped"])


@pytest.mark.parametrize("t,ok", [
    ("股价处于低位区间，公司拟变更会计师事务所", False),  # dry run 2026-12-11, 2 of 10 headlines
    ("股价在高位震荡", False), ("走势在底部徘徊", False), ("股价接近高点", False),
    ("营收实现高个位数增长", True), ("公司股价近期走势比大盘强", True), ("董事会换届", True),
])
def test_position_judgement_words_are_banned(t, ok):
    assert (not brief.text_problems(t, 60)) is ok


def test_low_range_headline_from_dry_run_retries_then_falls_back(db, monkeypatch):
    _seed(db)
    calls = _fake(monkeypatch, [_j("股价处于低位区间，有股东计划减持", ("行情", "D1"))])
    doc = brief.make_brief(db, "600519.SH")
    assert len(calls) == 2 and "低位" in calls[1]  # retry names the banned word
    assert doc.extra["structured"]["headline_source"] == "fallback"
    assert "低位" not in doc.extra["structured"]["headline"]
