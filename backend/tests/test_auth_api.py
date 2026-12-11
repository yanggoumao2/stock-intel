"""The site is public but invite-only: these are the access-boundary guarantees."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from stock_intel import auth, db as dbmod
from stock_intel.api.main import app
from stock_intel.models import Invite, User


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCK_INTEL_DATA_DIR", str(tmp_path))
    from stock_intel.config import get_settings
    get_settings.cache_clear()
    dbmod.init_db(f"sqlite:///{tmp_path / 't.db'}")
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def _invite(**kw):
    with dbmod.session_scope() as s:
        code = auth.create_invite(s, None)
        if kw:
            inv = s.query(Invite).order_by(Invite.id.desc()).first()
            for k, v in kw.items():
                setattr(inv, k, v)
            s.commit()
        return code


def test_data_requires_login(client):
    for path in ["/api/me", "/api/watchlist", "/api/securities/600519/bars", "/api/securities/search?q=a"]:
        assert client.get(path).status_code == 401


def test_register_needs_valid_single_use_invite(client):
    assert client.post("/api/auth/register", json={"invite_code": "nope", "username": "alice", "password": "pw123456"}).status_code == 400
    code = _invite()
    r = client.post("/api/auth/register", json={"invite_code": code, "username": "alice", "password": "pw123456"})
    assert r.status_code == 200
    assert client.get("/api/me").json()["username"] == "alice"
    client.cookies.clear()
    r = client.post("/api/auth/register", json={"invite_code": code, "username": "bob", "password": "pw123456"})
    assert r.status_code == 400  # reused invite


def test_expired_invite_rejected(client):
    code = _invite(expires_at=dbmod.utcnow() - timedelta(seconds=1))
    r = client.post("/api/auth/register", json={"invite_code": code, "username": "carol", "password": "pw123456"})
    assert r.status_code == 400


def test_login_logout_and_admin_gate(client):
    code = _invite()
    client.post("/api/auth/register", json={"invite_code": code, "username": "dave", "password": "pw123456"})
    assert client.post("/api/admin/invites").status_code == 403  # normal user cannot mint invites
    client.post("/api/auth/logout")
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/auth/login", json={"username": "dave", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "dave", "password": "pw123456"}).status_code == 200
    with dbmod.session_scope() as s:
        s.query(User).filter_by(username="dave").update({"is_admin": True})
        s.commit()
    assert len(client.post("/api/admin/invites").json()["code"]) > 10


def test_watchlist_is_per_user(client):
    for name in ("erin", "frank"):
        client.cookies.clear()
        client.post("/api/auth/register", json={"invite_code": _invite(), "username": name, "password": "pw123456"})
        if name == "erin":
            assert client.put("/api/watchlist/sh600519").json()["symbol"] == "600519.SH"
            assert [w["symbol"] for w in client.get("/api/watchlist").json()] == ["600519.SH"]
    assert client.get("/api/watchlist").json() == []


def test_login_locks_after_repeated_failures(client):
    from stock_intel import auth as a
    a._failures.clear()
    client = TestClient(app, client=("127.0.0.1", 50000))  # as seen behind the tunnel
    client.post("/api/auth/register", json={"invite_code": _invite(), "username": "erin", "password": "pw123456"})
    client.post("/api/auth/logout")
    attacker = {"cf-connecting-ip": "203.0.113.9"}
    for _ in range(a.LOGIN_MAX_FAILURES):
        r = client.post("/api/auth/login", json={"username": "erin", "password": "bad"}, headers=attacker)
        assert r.status_code == 401
    # the attacker is locked out, even with the right password and case variants...
    assert client.post("/api/auth/login", json={"username": "ERIN", "password": "pw123456"},
                       headers=attacker).status_code == 429
    # ...but the real owner from another address can still log in (no lockout of the admin by strangers)
    assert client.post("/api/auth/login", json={"username": "erin", "password": "pw123456"},
                       headers={"cf-connecting-ip": "198.51.100.1"}).status_code == 200
    a._failures.clear()


def test_login_lookups_do_not_grow_memory_and_input_is_bounded(client):
    from stock_intel import auth as a
    a._failures.clear()
    for i in range(20):
        client.post("/api/auth/login", json={"username": f"nobody{i}", "password": "x"})
    assert len(a._failures) == 20 and all(len(q) == 1 for q in a._failures.values())
    a.login_locked("never-seen")
    assert len(a._failures) == 20  # a lookup creates nothing
    assert client.post("/api/auth/login", json={"username": "x" * 5000, "password": "x"}).status_code == 422
    a._failures.clear()


def test_api_docs_not_public(client):
    assert client.get("/api/openapi.json").status_code == 404
    assert "swagger" not in client.get("/api/docs").text.lower()


def test_watchlist_rejects_unknown_symbols_and_is_capped(client, monkeypatch):
    from stock_intel.api import main
    from stock_intel.models import Security
    client.post("/api/auth/register", json={"invite_code": _invite(), "username": "gina", "password": "pw123456"})
    assert client.put("/api/watchlist/QWERTY123").status_code == 400  # not a ticker shape at all
    with dbmod.session_scope() as s:
        s.add(Security(symbol="AAPL.US", market="US", name="Apple"))
        s.commit()
    assert client.put("/api/watchlist/AAPL").status_code == 200
    assert client.put("/api/watchlist/ZZZZ").status_code == 404  # US list loaded, ZZZZ not in it
    monkeypatch.setattr(main, "MAX_WATCH", 2)
    assert client.put("/api/watchlist/600519").status_code == 200  # A-share list empty in this test: allowed
    assert client.put("/api/watchlist/000001").status_code == 400  # over the cap


def test_manual_brief_is_single_flight_and_capped_per_user(client, monkeypatch):
    from stock_intel.api import main
    client.post("/api/auth/register", json={"invite_code": _invite(), "username": "hank", "password": "pw123456"})
    main._BRIEF_LOCK.acquire()
    try:
        assert client.post("/api/securities/600519/brief").status_code == 429  # GPU busy
    finally:
        main._BRIEF_LOCK.release()
    main._brief_calls.clear()
    with dbmod.session_scope() as s:
        uid = s.query(User).filter_by(username="hank").one().id
    import time as _t
    main._brief_calls[uid] = [_t.monotonic()] * main.BRIEFS_PER_USER_HOUR
    r = client.post("/api/securities/600519/brief")
    assert r.status_code == 429 and "每小时" in r.json()["detail"]
    main._brief_calls.clear()
