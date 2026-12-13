"""Phase 1 (2026-12-12): MACD / activity rule states, technicals API, rule alerts and brief cards. No network."""
import math
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from stock_intel import alerts, auth, db as dbmod, indicators as ind, ingest, technicals, texts
from stock_intel.api.main import app
from stock_intel.facts import BarLite
from stock_intel.models import AlertRule, Notification
from stock_intel.sources.base import BarRec

P = ind.DEFAULTS


# ---------------- helpers ----------------
def weekdays(n: int, end: datetime = datetime(2026, 12, 11)) -> list[datetime]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


def bars_from(closes, amps=None, vols=None, end=datetime(2026, 12, 11)):
    """Bars whose high/low give amplitude `amps[i]` % of the previous close (default 2%)."""
    ts = weekdays(len(closes), end)
    out = []
    for i, c in enumerate(closes):
        prev = closes[i - 1] if i else c
        a = (amps[i] if amps else 2.0) / 100 * prev
        out.append(BarLite(ts[i], c + a / 2, c - a / 2, c, vols[i] if vols else 1000.0))
    return out


def wave(n=300):
    return [10 + math.sin(i / 7) * 2 + i * 0.01 for i in range(n)]


def strings_of(state: dict) -> list[str]:
    return [state["label"], state["detail"], state["formula"]]


# ---------------- MACD parity with web/src/lib/indicators.ts ----------------
def test_macd_matches_frontend_golden_values():
    # golden numbers printed by the frontend macd() (node --experimental-strip-types) on the same series
    c = [10 + math.sin(i / 5) * 2 + i * 0.05 for i in range(60)]
    dif, dea, hist = ind.macd(c)
    assert dif[-3:] == pytest.approx([-0.3113767549480251, -0.29827699864179813, -0.2599962648825134], abs=1e-9)
    assert dea[-3:] == pytest.approx([-0.0587169305395358, -0.10662894415998828, -0.1373024083044933], abs=1e-9)
    assert hist[-3:] == pytest.approx([-0.5053196488169786, -0.3832961089636197, -0.24538771315604013], abs=1e-9)


def test_macd_conventions():
    dif, dea, hist = ind.macd([10.0] * 40)
    assert max(map(abs, hist)) == 0
    dif, dea, hist = ind.macd([10, 11])
    assert dea[1] == pytest.approx(dif[1] * 0.2)  # EMA seeded with the first value
    assert hist[1] == pytest.approx(2 * (dif[1] - dea[1]))


def test_streak():
    assert ind.streak([1, -1, -2, -3]) == (-1, 3)
    assert ind.streak([-1, 2, 3]) == (1, 2)
    assert ind.streak([1, 0]) == (0, 0)


# ---------------- rule checks on histogram shapes ----------------
def g(h):
    return ind._green_shrink(h, P)


def test_green_shrink_first_day_only():
    assert g([1, -1, -2, -3, -2])["status"] == "met"          # 3 green bars, then the first shorter one
    assert g([1, -1, -2, -3, -2, -1])["status"] == "not_met"  # second shrinking day: not "开始"
    assert "连续 2 天缩短" in g([1, -1, -2, -3, -2, -1])["detail"]
    assert g([1, 1, -2, -3, -2])["status"] == "not_met"       # only 2 green bars before today
    assert g([1, -1, -2, -3, -4])["status"] == "not_met"      # still lengthening
    assert g([-1, -2, -3, -2, 1])["status"] == "not_met"      # today red
    assert g([1, -1, -2, -3, -2], )["values"]["green_days_before"] == 3


def test_red_shrink_first_day_only():
    r = lambda h: ind._red_shrink(h, P)["status"]  # noqa: E731
    assert r([-1, 1, 2, 1.5]) == "met"
    assert r([-1, 2, 1.5]) == "met"          # shrinking already on the second red day
    assert r([-1, 1, 2, 1.5, 1]) == "not_met"
    assert r([-1, 1, 2, 3]) == "not_met"
    assert r([1, 2, -1]) == "not_met"


def test_red_long_three_conditions():
    base = [0.5] * 20 + [-0.1] * 5  # 20 short red bars as the look-back sample
    ok = base + [0.2, 0.6, 0.9, 1.1]  # 4 red days, today longest, growth 0.2 < 0.3
    st = ind._red_long(ok, P, first_valid=0)
    assert st["status"] == "met", st["detail"]
    assert st["values"]["long_share"] == 1.0
    assert ind._red_long(base + [0.6, 0.9, 1.1], P, 0)["status"] == "not_met"            # only 3 red days
    assert ind._red_long(base + [0.2, 0.3, 0.6, 1.0], P, 0)["status"] == "not_met"       # still accelerating
    assert ind._red_long(base + [0.1, 0.15, 0.2, 0.22], P, 0)["status"] == "not_met"     # not long vs history
    assert ind._red_long(base + [0.2, 0.3, 0.6, 1.0], P | {"require_slowdown": False}, 0)["status"] == "met"
    assert ind._red_long([-1] * 5 + [0.2, 0.3, 0.4, 0.45], P, 0)["status"] == "insufficient"  # < 10 red samples


# ---------------- full rule_states on bars ----------------
def test_insufficient_below_warmup_and_pending_rule():
    states = {s["key"]: s for s in ind.rule_states(bars_from(wave(100)))}
    assert [s for s in ind.RULE_KEYS] == list(states)
    for k in ("green_shrink", "red_shrink", "red_long"):
        assert states[k]["status"] == "insufficient"
    assert states["first_red_lt10"]["status"] == "pending"
    assert states["first_red_lt10"]["alert_kind"] is None
    assert ind.macd_summary(bars_from(wave(100))) is None


def test_rule_states_agree_with_histogram_scan():
    """Walking a wave day by day, green_shrink is met exactly on first-shrink days after >=3 green bars."""
    closes = wave(320)
    _, _, h = ind.macd(closes)
    hits = 0
    for t in range(ind.WARMUP, len(closes)):
        st = {s["key"]: s for s in ind.rule_states(bars_from(closes[:t + 1]))}
        sign, days = ind.streak(h, t - 1)
        expect = (h[t] < 0 and h[t - 1] < 0 and abs(h[t]) < abs(h[t - 1]) and abs(h[t - 1]) >= abs(h[t - 2])
                  and sign == -1 and days >= 3)
        assert (st["green_shrink"]["status"] == "met") == expect, t
        hits += expect
        assert st["red_shrink"]["alert_kind"] == "macd_red_shrink"
    assert hits >= 2  # the wave has several troughs


def test_activity_started_vs_ongoing():
    n = 60
    closes = [10.0] * n
    amps, vols = [2.0] * n, [1000.0] * n
    for i in range(n - 2, n):  # last 2 days: big amplitude and volume
        amps[i], vols[i] = 12.0, 5000.0
    st = [s for s in ind.rule_states(bars_from(closes, amps, vols)) if s["key"] == "activity_up"][0]
    assert st["status"] == "met", st["detail"]
    a = ind.activity(bars_from(closes, amps, vols))
    assert a["amp_20d_avg"] == pytest.approx(2.0, abs=0.01)
    assert a["amp_ge7_days_5"] == 2 and a["turnover_5d_avg"] is None

    for i in range(n - 8, n):  # 8 days in a row: no longer "开始"
        amps[i], vols[i] = 12.0, 5000.0
    st = [s for s in ind.rule_states(bars_from(closes, amps, vols)) if s["key"] == "activity_up"][0]
    assert st["status"] == "not_met" and st["values"]["days_in_row"] > 3

    st = [s for s in ind.rule_states(bars_from([10.0] * 10)) if s["key"] == "activity_up"][0]
    assert st["status"] == "insufficient"


def test_program_text_has_no_banned_words_quotes_carry_origin():
    closes = wave(320)
    seen = 0
    for t in range(ind.WARMUP, len(closes), 3):
        for s in ind.rule_states(bars_from(closes[:t + 1])):
            for txt in strings_of(s):
                bad = [w for w in texts.BANNED_WORDS if w in txt]
                assert not bad, (s["key"], txt, bad)
            seen += 1
    assert seen > 100
    assert ind.ORIGIN == "自定义规则"
    neutral = [ind.ORIGIN, *ind.QUOTES.values(), *ind.LABELS.values()]
    for w in ("长辈", "个人经验", "未经验证", "确认", "买", "卖"):
        assert not [t for t in neutral if w in t], w


# ---------------- API + alerts + brief (sqlite, no network) ----------------
@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCK_INTEL_DATA_DIR", str(tmp_path))
    from stock_intel.config import get_settings
    get_settings.cache_clear()
    dbmod.init_db(f"sqlite:///{tmp_path / 't.db'}")
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def login(client, name="alice"):
    client.cookies.clear()
    with dbmod.session_scope() as s:
        code = auth.create_invite(s, None)
    r = client.post("/api/auth/register", json={"invite_code": code, "username": name, "password": "pw123456"})
    assert r.status_code == 200


def store(bars, sym="600519.SH"):
    with dbmod.session_scope() as s:
        ingest.upsert_bars(s, [BarRec(sym, "1d", b.ts, b.close, b.high, b.low, b.close, b.volume) for b in bars], "sina")


def first_green_shrink_prefix():
    closes = wave(400)
    for t in range(200, len(closes)):
        st = {s["key"]: s for s in ind.rule_states(bars_from(closes[:t + 1]))}
        if st["green_shrink"]["status"] == "met":
            return closes[:t + 1]
    raise AssertionError("no green shrink in the wave")


def test_technicals_endpoint_shape(client):
    login(client)
    store(bars_from(wave(300)))
    r = client.get("/api/securities/600519.SH/technicals")
    assert r.status_code == 200
    j = r.json()
    assert j["symbol"] == "600519.SH" and j["as_of"] == "2026-12-11" and j["bars_used"] == 300
    assert j["source"] == "新浪日线（前复权）" and j["origin"] == ind.ORIGIN
    assert set(j["macd"]) == {"dif", "dea", "hist", "hist_prev", "streak"}
    assert j["macd"]["streak"]["color"] in ("red", "green")
    assert [x["key"] for x in j["rules"]] == list(ind.RULE_KEYS)
    for x in j["rules"]:
        assert set(x) >= {"key", "label", "status", "detail", "formula", "quote", "alert_kind", "values", "params"}
    assert set(j["activity"]) >= {"amp_5d_avg", "amp_20d_avg", "vol_ratio_5_20", "amp_ge7_days_5", "turnover_5d_avg"}
    assert "tail" in j

    empty = client.get("/api/securities/000001.SZ/technicals").json()
    assert empty["as_of"] is None and empty["stale"] is True and empty["macd"] is None and empty["tail"] is None


def test_rule_alert_fires_once_per_trading_day_and_skips_stale(client):
    login(client)
    closes = first_green_shrink_prefix()
    bars = bars_from(closes)
    store(bars)
    r = client.post("/api/alerts", json={"symbol": "600519.SH", "kind": "macd_green_shrink", "threshold": 5})
    assert r.status_code == 200 and r.json()["threshold"] is None  # threshold not used by rule kinds
    for k in ("macd_red_shrink", "macd_red_long", "activity_up"):
        assert client.post("/api/alerts", json={"symbol": "600519.SH", "kind": k}).status_code == 200

    now = bars[-1].ts.replace(hour=17)
    with dbmod.session_scope() as s:
        assert alerts.evaluate_rules(s, now=now) == 1
        assert alerts.evaluate_rules(s, now=now) == 0  # same trading date: once only
        n = s.query(Notification).one()
        assert n.title == "600519.SH：绿柱开始缩短" and "不说明以后" not in n.body
        assert not [w for w in texts.BANNED_WORDS if w in n.title + n.body]

    # data a week behind the calendar: nothing is evaluated
    with dbmod.session_scope() as s:
        for a in s.query(AlertRule):
            a.last_trade_date = None
        assert alerts.evaluate_rules(s, now=now + timedelta(days=7)) == 0


def test_brief_cards_numbers_only(client):
    store(bars_from(wave(300)))
    with dbmod.session_scope() as s:
        cards = technicals.brief_cards(s, "600519.SH")
    keys = [c["key"] for c in cards]
    assert keys[:2] == ["macd", "activity"]
    for c in cards:
        assert set(c) >= {"key", "text", "value", "band", "term", "detail"}
        assert not [w for w in texts.BANNED_WORDS if w in c["text"] + c["detail"]]
        assert ind.ORIGIN not in c["text"]
        for q in ind.QUOTES.values():
            assert q not in c["text"]


def test_tail_card_texts():
    t = {"date": "2026-12-11", "window": "14:30-15:00", "method": "bill", "net_active": 12_345_678.0,
         "net_ratio": 0.12, "net_active_big": 2_345_678.0, "big_threshold": 200000, "note": ""}
    c = technicals.tail_card(t)
    assert c["band"] == "net_buy" and "1234.6 万元" in c["text"] and "12%" in c["text"]
    assert technicals.tail_card(t | {"net_active": -5e6})["band"] == "net_sell"
    assert technicals.tail_card(None) is None and technicals.tail_card(t | {"net_active": None}) is None
    approx = {"date": "2026-12-11", "window": "14:30-15:00", "method": "5m_approx", "net_active": None,
              "net_ratio": None, "net_active_big": None, "big_threshold": None, "total": 3.2e8,
              "share_of_day": 0.18, "price_change_pct": -1.25, "note": ""}
    a = technicals.tail_card(approx)
    assert a["text"] == ("2026-12-11 尾盘半小时（14:30-15:00）成交 3.20 亿元，占全天 18%，这半小时价格跌了 1.25%"
                         "（5分钟线估算）"), a["text"]
    assert a["band"] == "approx" and "主动买" not in a["text"]
    assert technicals.tail_card(approx | {"total": None}) is None
    only_total = technicals.tail_card(approx | {"share_of_day": None, "price_change_pct": None})
    assert "占全天" not in only_total["text"] and only_total["text"].endswith("（5分钟线估算）")
    assert "14:30-14:57" in technicals.tail_card(t | {"window": "14:30-14:57"})["text"]
    for c in (technicals.tail_card(t), a):
        assert "主力" not in c["text"] + c["detail"]
        assert not [w for w in texts.BANNED_WORDS if w in c["text"] + c["detail"]]


def test_rule_series_equals_prefix_rule_states():
    closes = wave(260)
    amps = [2.0 + (3.0 if 150 <= i < 154 or 200 <= i < 210 else 0) for i in range(len(closes))]
    vols = [1000.0 * (3 if 150 <= i < 154 or 200 <= i < 210 else 1) for i in range(len(closes))]
    bars = bars_from(closes, amps, vols)
    series = ind.rule_series(bars)
    assert len(series) == len(bars)
    met = {k: 0 for k in series[0]}
    for t in range(0, len(bars)):
        want = {s["key"]: s["status"] for s in ind.rule_states(bars[:t + 1]) if s["alert_kind"]}
        assert series[t] == want, t
        for k, v in want.items():
            met[k] += v == "met"
    assert met["green_shrink"] and met["red_shrink"] and met["activity_up"]
