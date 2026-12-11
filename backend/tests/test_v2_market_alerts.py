"""v2 endpoints: weekly/monthly bars, quotes, indices, dragon-tiger list, alerts and notifications."""
from datetime import date, datetime, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from stock_intel import alerts, auth, db as dbmod, ingest
from stock_intel.api.main import app
from stock_intel.jobs import tasks
from stock_intel.models import AlertRule, Notification, Security
from stock_intel.sources import akshare_src as aks
from stock_intel.sources.base import BarRec, DocRec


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


def put_bars(rows, freq="1d", sym="600519.SH"):
    with dbmod.session_scope() as s:
        ingest.upsert_bars(s, [BarRec(sym, freq, ts, *ohlc, v) for ts, *ohlc, v in rows], "test")


def d(y, m, dd, h=0, mi=0):
    return datetime(y, m, dd, h, mi)


# ---------------- bars aggregation ----------------
def test_weekly_and_monthly_bars_aggregate_daily(client):
    login(client)
    put_bars([  # Thu 2026-11-26 .. Wed 2026-12-02: week boundary on Mon 11-30, month boundary on 12-01
        (d(2026, 11, 26), 10, 12, 9, 11, 100),
        (d(2026, 11, 27), 11, 13, 10, 12, None),
        (d(2026, 11, 30), 12, 15, 11, 14, 200),
        (d(2026, 12, 1), 14, 14, 8, 9, 300),
        (d(2026, 12, 2), 9, 10, 7, 8, 50),
    ])
    w = client.get("/api/securities/600519/bars?freq=1w").json()
    assert w["freq"] == "1w"
    assert w["bars"] == [["2026-11-27T00:00:00", 10, 13, 9, 12, 100],
                         ["2026-12-02T00:00:00", 12, 15, 7, 8, 550]]
    m = client.get("/api/securities/600519/bars?freq=1M&limit=1").json()["bars"]
    assert m == [["2026-12-02T00:00:00", 14, 14, 7, 8, 350]]  # limit keeps the newest period
    assert client.get("/api/securities/600519/bars?freq=5m").json()["bars"] == []
    assert client.get("/api/securities/600519/bars?freq=2h").status_code == 400


# ---------------- quotes / movers ----------------
def test_watchlist_quotes_prefer_intraday_5m_for_a_shares(client):
    login(client)
    for s in ("600519", "000001.SZ", "AAPL"):
        client.put(f"/api/watchlist/{s}")
    with dbmod.session_scope() as s:
        s.add(Security(symbol="600519.SH", market="SH", name="贵州茅台"))
        s.commit()
    put_bars([(d(2026, 12, 9), 1, 1, 1, 100, 1), (d(2026, 12, 10), 1, 1, 1, 110, 1)])
    put_bars([(d(2026, 12, 11, 9, 35), 111, 113, 109, 112, 10), (d(2026, 12, 11, 9, 40), 112, 116, 111, 115.5, 20)],
             freq="5m")
    put_bars([(d(2026, 12, 9), 1, 1, 1, 10, 1), (d(2026, 12, 10), 1, 1, 1, 9, 1)], sym="000001.SZ")
    q = {x["symbol"]: x for x in client.get("/api/watchlist/quotes").json()}
    m = q["600519.SH"]
    assert m["name"] == "贵州茅台" and m["market"] == "SH" and m["date"] == "2026-12-11"
    assert m["last"] == 115.5 and m["change_pct"] == 5.0  # vs previous trading day's close 110
    assert (m["open"], m["high"], m["low"], m["volume"]) == (111, 116, 109, 30)
    assert m["spark"] == [100, 110, 115.5]
    assert q["000001.SZ"]["change_pct"] == -10.0 and q["000001.SZ"]["date"] == "2026-12-10"
    assert q["AAPL.US"]["last"] is None and q["AAPL.US"]["spark"] == []  # no data: nulls, nothing invented

    mv = client.get("/api/market/movers?limit=5").json()
    assert mv["scope"] == "watchlist"
    assert [x["symbol"] for x in mv["gainers"]] == ["600519.SH"]
    assert [x["symbol"] for x in mv["losers"]] == ["000001.SZ"]
    assert client.get("/api/market/movers?scope=cn").status_code == 400


def test_after_close_daily_bar_wins_over_same_day_5m(client):
    login(client)
    client.put("/api/watchlist/600519")
    put_bars([(d(2026, 12, 10), 1, 1, 1, 100, 1), (d(2026, 12, 11), 1, 1, 1, 104, 1)])
    put_bars([(d(2026, 12, 11, 15, 0), 1, 1, 1, 103.9, 1)], freq="5m")
    q = client.get("/api/watchlist/quotes").json()[0]
    assert q["last"] == 104 and q["change_pct"] == 4.0


# ---------------- indices ----------------
def test_index_daily_job_and_overview_skip_missing_indices(client, monkeypatch):
    login(client)

    def fake(key, region):
        if key == "HSI":
            raise RuntimeError("upstream down")
        if region == "US":
            return []
        return aks.to_bars(pd.DataFrame([{"date": date(2026, 12, 9), "open": 1, "high": 1, "low": 1, "close": 100,
                                          "volume": 5},
                                         {"date": date(2026, 12, 10), "open": 1, "high": 1, "low": 1, "close": 101,
                                          "volume": 5}]), "^" + key)

    monkeypatch.setattr(aks, "fetch_index_daily", fake)
    tasks.job_index_daily()
    ov = client.get("/api/market/overview").json()
    assert [i["name"] for i in ov["indices"]] == ["上证指数", "深证成指", "创业板指", "沪深300"]
    assert ov["indices"][0] == {"symbol": "sh000001", "name": "上证指数", "region": "CN", "date": "2026-12-10",
                                "last": 101, "change_pct": 1.0, "spark": [100, 101]}
    assert ov["as_of"] is not None


def test_index_spot_rows_parsed_and_holiday_repeats_rejected(client):
    cn = pd.DataFrame([  # columns as index_zh_spot_sina returns them (akshare 1.20.76)
        {"代码": "sh000001", "名称": "上证指数", "最新价": 3400.5, "涨跌额": 10.5, "涨跌幅": 0.31, "昨收": 3390.0,
         "今开": 3392.0, "最高": 3405.0, "最低": 3388.0, "成交量": 1, "成交额": 1},
        {"代码": "sh000999", "名称": "其他", "最新价": 1, "涨跌额": 0, "涨跌幅": 0, "昨收": 1, "今开": 1,
         "最高": 1, "最低": 1, "成交量": 1, "成交额": 1},
        {"代码": "sz399001", "名称": "深证成指", "最新价": float("nan"), "涨跌额": 0, "涨跌幅": 0, "昨收": 1,
         "今开": 1, "最高": 1, "最低": 1, "成交量": 1, "成交额": 1},
    ])
    today = d(2026, 12, 11)
    spots = aks.to_index_spot(cn, {"SH000001": "sh000001", "SZ399001": "sz399001"}, today)
    assert len(spots) == 1
    bar, prev = spots[0]
    assert (bar.symbol, bar.ts, bar.close, bar.volume, prev) == ("^sh000001", today, 3400.5, None, 3390.0)
    hk = pd.DataFrame([{"代码": "HSI", "名称": "恒生指数", "最新价": 25000, "涨跌额": 0, "涨跌幅": 0, "昨收": 24900,
                        "今开": 24950, "最高": 25100, "最低": 24800}])
    assert aks.to_index_spot(hk, {"HSI": "HSI"}, today)[0][0].symbol == "^HSI"

    with dbmod.session_scope() as s:
        put_bars([(d(2026, 12, 10), 1, 1, 1, 3390.0, 1)], sym="^sh000001")
        assert tasks.spot_bars_to_store(s, spots, today.date()) == [bar]
        # holiday: Sina repeats the last session, whose previous close is not our last stored close
        stale = [(bar, 3350.0)]
        assert tasks.spot_bars_to_store(s, stale, today.date()) == []


def test_index_spot_job_only_runs_in_session(monkeypatch, client):
    calls = []
    monkeypatch.setattr(aks, "fetch_index_spot", lambda region, keys, day: calls.append(region) or [])
    tasks.job_index_spot(d(2026, 12, 12, 10, 0))  # Saturday
    tasks.job_index_spot(d(2026, 12, 11, 12, 30))  # lunch break
    assert calls == []
    tasks.job_index_spot(d(2026, 12, 11, 15, 30))  # CN closed, HK open
    assert calls == ["HK"]


# ---------------- dragon-tiger list ----------------
def lhb_df(day, code, name, reason, net):
    return {"序号": 1, "代码": code, "名称": name, "上榜日": day, "解读": "机构买入", "收盘价": 10.0, "涨跌幅": 9.99,
            "龙虎榜净买额": net, "龙虎榜买入额": 3e7, "龙虎榜卖出额": 1e7, "龙虎榜成交额": 4e7, "市场总成交额": 2e8,
            "净买额占总成交比": 1, "成交额占总成交比": 1, "换手率": 5.5, "流通市值": 3e9, "上榜原因": reason,
            "上榜后1日": None, "上榜后2日": None, "上榜后5日": None, "上榜后10日": None}


def test_lhb_endpoints(client):
    login(client)
    df = pd.DataFrame([lhb_df(date(2026, 12, 10), "000547", "航天发展", "日涨幅偏离值达7%", 2e7),
                       lhb_df(date(2026, 12, 10), "600519", "贵州茅台", "日跌幅偏离值达7%", -5e6),
                       lhb_df(date(2026, 12, 9), "000547", "航天发展", "连续三日涨幅偏离20%", 1e6)])
    with dbmod.session_scope() as s:
        ingest.insert_documents(s, aks.to_lhb(df))
        # a row stored before 2026-12-11 only has the first five numbers and no name
        ingest.insert_documents(s, [DocRec("300750.SZ", "lhb", "eastmoney", "龙虎榜", "", d(2026, 12, 8),
                                           {"收盘价": 200.0, "涨跌幅": -3.0, "龙虎榜净买额": 1.0,
                                            "龙虎榜买入额": 2.0, "龙虎榜卖出额": 1.0, "reason": "振幅达15%"})])
    assert client.get("/api/lhb/dates?limit=2").json() == ["2026-12-10", "2026-12-09"]
    rows = client.get("/api/lhb").json()  # latest day by default
    assert [r["symbol"] for r in rows] == ["000547.SZ", "600519.SH"]  # largest net buy first
    r = rows[0]
    assert (r["name"], r["reason"], r["close"], r["change_pct"], r["net_buy"], r["buy"], r["sell"],
            r["turnover_amount"], r["date"]) == ("航天发展", "日涨幅偏离值达7%", 10.0, 9.99, 2e7, 3e7, 1e7, 4e7,
                                                  "2026-12-10")
    assert r["url"] == "https://data.eastmoney.com/stock/lhb,2026-12-10,000547.html"
    old = client.get("/api/lhb?date=2026-12-08").json()[0]
    assert old["turnover_amount"] is None and old["name"] is None and old["reason"] == "振幅达15%"
    assert client.get("/api/lhb?date=12/08").status_code == 400
    hist = client.get("/api/securities/000547/lhb").json()
    assert [h["date"] for h in hist] == ["2026-12-10", "2026-12-09"]


# ---------------- alerts ----------------
def test_alert_crud_validation_and_ownership(client):
    login(client, "alice")
    assert client.post("/api/alerts", json={"symbol": "600519", "kind": "price_above"}).status_code == 400
    assert client.post("/api/alerts", json={"symbol": "600519", "kind": "nope", "threshold": 1}).status_code == 400
    a = client.post("/api/alerts", json={"symbol": "sh600519", "kind": "price_above", "threshold": 1500,
                                         "note": "突破"}).json()
    assert (a["symbol"], a["kind"], a["threshold"], a["enabled"], a["last_triggered_at"]) == \
        ("600519.SH", "price_above", 1500, True, None)
    ann = client.post("/api/alerts", json={"symbol": "600519", "kind": "new_announcement", "threshold": 3}).json()
    assert ann["threshold"] is None
    p = client.patch(f"/api/alerts/{a['id']}", json={"enabled": False, "threshold": 1600}).json()
    assert p["enabled"] is False and p["threshold"] == 1600 and p["note"] == "突破"
    assert client.patch(f"/api/alerts/{a['id']}", json={"kind": "price_below", "threshold": None}).status_code == 400
    assert [x["id"] for x in client.get("/api/alerts").json()] == [ann["id"], a["id"]]

    login(client, "bob")
    assert client.get("/api/alerts").json() == []
    assert client.patch(f"/api/alerts/{a['id']}", json={"enabled": True}).status_code == 404
    assert client.delete(f"/api/alerts/{a['id']}").status_code == 404
    client.cookies.clear()
    assert client.get("/api/alerts").status_code == 401


def test_price_alert_fires_once_per_trading_day(client):
    login(client)
    rid = client.post("/api/alerts", json={"symbol": "600519", "kind": "price_above", "threshold": 112}).json()["id"]
    client.post("/api/alerts", json={"symbol": "600519", "kind": "change_pct_below", "threshold": -3})
    put_bars([(d(2026, 12, 9), 1, 1, 1, 100, 1), (d(2026, 12, 10), 1, 1, 1, 110, 1)])
    with dbmod.session_scope() as s:
        assert alerts.evaluate_prices(s) == 0  # 110 < 112, +10% not below -3%
    put_bars([(d(2026, 12, 11, 9, 35), 111, 113, 109, 112.5, 10)], freq="5m")
    with dbmod.session_scope() as s:
        assert alerts.evaluate_prices(s) == 1
    put_bars([(d(2026, 12, 11, 9, 40), 112, 116, 111, 115, 10)], freq="5m")
    with dbmod.session_scope() as s:
        assert alerts.evaluate_prices(s) == 0  # same trading day
    put_bars([(d(2026, 12, 11), 111, 116, 109, 114, 20)])  # official daily bar after the close: still 12-11
    with dbmod.session_scope() as s:
        assert alerts.evaluate_prices(s) == 0
    put_bars([(d(2026, 12, 14), 1, 1, 1, 120, 1)])
    with dbmod.session_scope() as s:
        assert alerts.evaluate_prices(s) == 1  # next trading day fires again
        rule = s.get(AlertRule, rid)
        assert rule.last_triggered_at is not None and rule.last_trade_date == "2026-12-14"

    ns = client.get("/api/notifications").json()
    assert len(ns) == 2 and all(n["alert_id"] == rid and not n["read"] for n in ns)
    assert "到了你设的 112 或以上" in ns[0]["title"] and "120" in ns[0]["body"]
    assert client.get("/api/alerts").json()[-1]["last_triggered_at"] is not None


def test_disabled_rule_does_not_fire_and_change_pct_rule(client):
    login(client)
    a = client.post("/api/alerts", json={"symbol": "AAPL", "kind": "change_pct_above", "threshold": 5,
                                         "enabled": False}).json()
    put_bars([(d(2026, 12, 9), 1, 1, 1, 100, 1), (d(2026, 12, 10), 1, 1, 1, 106, 1)], sym="AAPL.US")
    with dbmod.session_scope() as s:
        assert alerts.evaluate_prices(s) == 0
    client.patch(f"/api/alerts/{a['id']}", json={"enabled": True})
    with dbmod.session_scope() as s:
        assert alerts.evaluate_prices(s) == 1
        assert alerts.evaluate_prices(s) == 0  # US date 12-10 stays the same across Beijing days


def test_announcement_alert_notifies_each_new_one_only(client):
    login(client)
    with dbmod.session_scope() as s:  # already stored before the rule: never notified
        ingest.insert_documents(s, [DocRec("600519.SH", "announcement", "cninfo", "旧公告", "", d(2026, 12, 1))])
    rid = client.post("/api/alerts", json={"symbol": "600519", "kind": "new_announcement"}).json()["id"]
    created = datetime.fromisoformat(client.get("/api/alerts").json()[0]["created_at"])
    with dbmod.session_scope() as s:
        ingest.insert_documents(s, [
            DocRec("600519.SH", "announcement", "eastmoney", "贵州茅台:关于回购的公告", "http://x/1", created),
            DocRec("600519.SH", "announcement", "cninfo", "关于分红的公告", "", created + timedelta(minutes=1)),
            DocRec("600519.SH", "announcement", "cninfo", "去年的公告（历史回补）", "", d(2025, 1, 1)),
            DocRec("600519.SH", "news", "eastmoney", "新闻不算公告", "", created),
            DocRec("000001.SZ", "announcement", "cninfo", "别的股票", "", created),
        ])
        assert alerts.evaluate_announcements(s) == 2
        assert alerts.evaluate_announcements(s) == 0
    ns = client.get("/api/notifications").json()
    assert [n["body"].split("\n")[0] for n in ns] == ["关于分红的公告", "贵州茅台:关于回购的公告"]
    assert all(n["alert_id"] == rid for n in ns)


def test_notifications_read_and_unread_count_are_per_user(client):
    from stock_intel.models import User
    login(client, "alice")
    with dbmod.session_scope() as s:
        uid = s.query(User).filter_by(username="alice").one().id
        s.add_all([Notification(user_id=uid, symbol="600519.SH", title=f"n{i}") for i in range(3)])
        s.commit()
    assert client.get("/api/notifications/unread_count").json() == {"count": 3}
    ids = [n["id"] for n in client.get("/api/notifications").json()]
    assert client.post("/api/notifications/read", json={"ids": ids[:1]}).json() == {"updated": 1}
    assert len(client.get("/api/notifications?unread_only=true").json()) == 2
    assert client.post("/api/notifications/read", json={}).status_code == 400

    login(client, "bob")
    assert client.get("/api/notifications/unread_count").json() == {"count": 0}
    assert client.post("/api/notifications/read", json={"ids": ids}).json() == {"updated": 0}
    client.cookies.clear()
    client.post("/api/auth/login", json={"username": "alice", "password": "pw123456"})
    assert client.post("/api/notifications/read", json={"all": True}).json() == {"updated": 2}
    assert client.get("/api/notifications/unread_count").json() == {"count": 0}


def test_deleting_rule_keeps_its_notifications(client):
    login(client)
    rid = client.post("/api/alerts", json={"symbol": "600519", "kind": "price_below", "threshold": 200}).json()["id"]
    put_bars([(d(2026, 12, 10), 1, 1, 1, 150, 1)])
    with dbmod.session_scope() as s:
        assert alerts.evaluate_prices(s) == 1
    client.delete(f"/api/alerts/{rid}")
    ns = client.get("/api/notifications").json()
    assert len(ns) == 1 and ns[0]["alert_id"] is None


def test_worker_jobs_evaluate_alerts_after_fetching(client, monkeypatch):
    login(client)
    client.put("/api/watchlist/600519")
    client.post("/api/alerts", json={"symbol": "600519", "kind": "price_above", "threshold": 100})
    client.post("/api/alerts", json={"symbol": "600519", "kind": "new_announcement"})
    monkeypatch.setattr(aks, "fetch_daily_bars", lambda s, start="19900101": [BarRec(s, "1d", d(2026, 12, 10),
                                                                                       1, 1, 1, 101)])
    tasks.job_daily_bars()
    monkeypatch.setattr(aks, "fetch_notices_em", lambda day: [DocRec("600519.SH", "announcement", "eastmoney",
                                                                     "新公告", "", datetime.now())])
    tasks.job_cn_notices(days=1)
    titles = [n["title"] for n in client.get("/api/notifications").json()]
    assert len(titles) == 2 and any("新公告" in t for t in titles) and any("或以上" in t for t in titles)



def test_spa_file_serves_dist_root_files_but_never_outside_dist(tmp_path):
    from stock_intel.api.main import spa_file

    dist = tmp_path / "dist"
    (dist / "icons").mkdir(parents=True)
    for f in ("index.html", "manifest.webmanifest", "icons/icon-192.png"):
        (dist / f).write_text(f)
    (tmp_path / "secret.txt").write_text("x")
    assert spa_file(dist, "manifest.webmanifest").read_text() == "manifest.webmanifest"
    assert spa_file(dist, "icons/icon-192.png").read_text() == "icons/icon-192.png"
    for p in ("", "stock/600519.SH", "icons", "../secret.txt", "icons/../../secret.txt"):
        assert spa_file(dist, p) == dist / "index.html", p
