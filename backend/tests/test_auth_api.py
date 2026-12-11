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
    client.post("/api/auth/register", json={"invite_code": _invite(), "username": "erin", "password": "pw123456"})
    client.post("/api/auth/logout")
    for _ in range(a.LOGIN_MAX_FAILURES):
        assert client.post("/api/auth/login", json={"username": "erin", "password": "bad"}).status_code == 401
    # locked: even the right password is refused, case variants too; other accounts are unaffected
    assert client.post("/api/auth/login", json={"username": "erin", "password": "pw123456"}).status_code == 429
    assert client.post("/api/auth/login", json={"username": "ERIN", "password": "pw123456"}).status_code == 429
    assert client.post("/api/auth/login", json={"username": "other", "password": "x"}).status_code == 401
    a._failures.clear()
