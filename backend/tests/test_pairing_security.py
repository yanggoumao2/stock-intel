"""Security guarantees for phone pairing, devices, password change and admin disable (desktop plan, r2-link §1.2).

Two layers:
- function level (stock_intel.auth): runs as soon as the auth functions exist;
- HTTP level: each test skips itself while its route is not registered yet, so the file can be written
  before docs/desktop-api.md is final. Request/response field names live in the CONTRACT block below.
"""
import hashlib
import threading
from datetime import timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from starlette.requests import Request

from stock_intel import auth, db as dbmod
from stock_intel.api.main import app
from stock_intel.models import AuthSession, Invite, User

# ---------- CONTRACT (adjust to docs/desktop-api.md) ----------
PAIR_CREATE = ("POST", "/api/pair")
PAIR_STATUS = ("GET", "/api/pair/{pair_id}")
PAIR_CLAIM = ("POST", "/api/pair/claim")
PAIR_REVOKE = ("DELETE", "/api/pair/{pair_id}/session")
SESSIONS = ("GET", "/api/sessions")
SESSION_DEL = ("DELETE", "/api/sessions/{device_id}")
REVOKE_OTHERS = ("POST", "/api/sessions/revoke-others")
PASSWORD = ("POST", "/api/auth/password")
APP_INFO = ("GET", "/api/app/info")
PW = "pw123456"
NEW_PW = "newpass789"
HTTPS_URL = "https://stock.example.com"
HTTP_URL = "http://stock.example.com"


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _all_routes(routes=None):
    """Flatten routes; FastAPI ≥0.16x wraps include_router() results in an _IncludedRouter."""
    for r in app.routes if routes is None else routes:
        inner = getattr(r, "original_router", None)
        if inner is not None:
            yield from _all_routes(inner.routes)
        else:
            yield r


def _has_route(method: str, path: str) -> bool:
    for r in _all_routes():
        if getattr(r, "path", None) == path and method in (getattr(r, "methods", None) or ()):
            return True
    return False


def need(*routes):
    missing = [f"{m} {p}" for m, p in routes if not _has_route(m, p)]
    if missing:
        pytest.skip("接口未实现: " + ", ".join(missing))


def _find_route(method: str, *candidates: str) -> str:
    for p in candidates:
        if _has_route(method, p):
            return p
    pytest.skip(f"接口未实现: {method} {' | '.join(candidates)}")


# ---------- fixtures ----------
@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCK_INTEL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STOCK_INTEL_PUBLIC_URLS", "https://secret-host.tail0000.ts.net:8600")
    from stock_intel.config import get_settings
    get_settings.cache_clear()
    dbmod.init_db(f"sqlite:///{tmp_path / 't.db'}")
    with auth._fail_lock:
        auth._failures.clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client(env):
    with TestClient(app, base_url="https://testserver") as c:
        yield c


def new_client():
    return TestClient(app, base_url="https://testserver")


def _invite() -> str:
    with dbmod.session_scope() as s:
        return auth.create_invite(s, None)


def _user(name="alice", admin=False) -> int:
    with dbmod.session_scope() as s:
        u = auth.register(s, _invite(), name, PW)
        if admin:
            u.is_admin = True
            s.commit()
        return u.id


def _login(c: TestClient, name: str, pw: str = PW):
    return c.post("/api/auth/login", json={"username": name, "password": pw})


def _fake_request(ua="Mozilla/5.0 (Linux; Android 14; HUAWEI-X Build/1) StockIntelApp/1.0") -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [(b"user-agent", ua.encode())],
                    "query_string": b"", "client": ("1.2.3.4", 1)})


def _all_db_text() -> str:
    """Every value in every table, as one string (to prove a secret was never stored)."""
    with dbmod.session_scope() as s:
        out = []
        for t in inspect(s.get_bind()).get_table_names():
            for row in s.execute(text(f'SELECT * FROM "{t}"')):
                out.append(" ".join(map(str, row)))
        return "\n".join(out)


# ======================================================================
# Function level
# ======================================================================
def test_pair_code_hash_only_and_five_minutes(env):
    uid = _user()
    with dbmod.session_scope() as s:
        pc, code = auth.create_pair_code(s, s.get(User, uid))
        assert len(code) >= 43  # 32 random bytes, urlsafe
        assert pc.code_hash == _sha(code)
        assert pc.expires_at - pc.created_at == timedelta(minutes=5)
    assert code not in _all_db_text()


def test_pair_code_single_use(env):
    uid = _user()
    with dbmod.session_scope() as s:
        _, code = auth.create_pair_code(s, s.get(User, uid))
    with dbmod.session_scope() as s:
        _, token = auth.claim_pair_code(s, code, _fake_request(), "1.2.3.4")
    with dbmod.session_scope() as s, pytest.raises(HTTPException) as e:
        auth.claim_pair_code(s, code, _fake_request(), "1.2.3.4")
    assert e.value.status_code == 400
    assert token not in _all_db_text()  # session tokens are hashed too


def test_pair_code_concurrent_claims_only_one_wins(env):
    uid = _user()
    for _round in range(5):
        with dbmod.session_scope() as s:
            _, code = auth.create_pair_code(s, s.get(User, uid))
        n = 6
        barrier = threading.Barrier(n)
        results: list[str] = []
        lock = threading.Lock()

        def go():
            barrier.wait()
            with dbmod.session_scope() as s:
                try:
                    auth.claim_pair_code(s, code, _fake_request(), "1.2.3.4")
                    r = "ok"
                except HTTPException as ex:
                    r = f"http{ex.status_code}"
                except Exception as ex:  # a DB lock error would also be a failure to report
                    r = f"err:{type(ex).__name__}:{ex}"
            with lock:
                results.append(r)

        ts = [threading.Thread(target=go) for _ in range(n)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert results.count("ok") == 1, results
        assert all(r == "http400" for r in results if r != "ok"), results


def test_pair_code_expired_rejected(env):
    uid = _user()
    with dbmod.session_scope() as s:
        pc, code = auth.create_pair_code(s, s.get(User, uid))
        pc.expires_at = dbmod.utcnow() - timedelta(seconds=1)
        s.commit()
    with dbmod.session_scope() as s, pytest.raises(HTTPException) as e:
        auth.claim_pair_code(s, code, _fake_request(), "1.2.3.4")
    assert e.value.status_code == 400


def test_new_pair_code_voids_previous(env):
    uid = _user()
    with dbmod.session_scope() as s:
        _, old = auth.create_pair_code(s, s.get(User, uid))
        auth.create_pair_code(s, s.get(User, uid))
    with dbmod.session_scope() as s, pytest.raises(HTTPException):
        auth.claim_pair_code(s, old, _fake_request(), "1.2.3.4")


def test_revoke_pair_session_kills_phone_session(env):
    uid = _user()
    with dbmod.session_scope() as s:
        pc, code = auth.create_pair_code(s, s.get(User, uid))
        pid = pc.id
    with dbmod.session_scope() as s:
        _, token = auth.claim_pair_code(s, code, _fake_request(), "1.2.3.4")
    with dbmod.session_scope() as s:
        auth.revoke_pair_session(s, s.get(User, uid), pid)
    with dbmod.session_scope() as s:
        assert s.get(AuthSession, _sha(token)) is None


def test_revoke_pair_session_of_other_user_404(env):
    a, b = _user("alice"), _user("bob")
    with dbmod.session_scope() as s:
        pc, _ = auth.create_pair_code(s, s.get(User, a))
        pid = pc.id
    with dbmod.session_scope() as s, pytest.raises(HTTPException) as e:
        auth.revoke_pair_session(s, s.get(User, b), pid)
    assert e.value.status_code == 404


def test_disabled_user_cannot_claim_pair_code(env):
    admin, uid = _user("root", admin=True), _user("alice")
    with dbmod.session_scope() as s:
        _, code = auth.create_pair_code(s, s.get(User, uid))
        auth.set_disabled(s, s.get(User, admin), uid, True)
    with dbmod.session_scope() as s, pytest.raises(HTTPException):
        auth.claim_pair_code(s, code, _fake_request(), "1.2.3.4")


# ======================================================================
# HTTP level
# ======================================================================
def test_disabled_user_cannot_login_and_old_cookie_dies(client):
    admin, uid = _user("root", admin=True), _user("alice")
    assert _login(client, "alice").status_code == 200
    assert client.get("/api/me").status_code == 200
    with dbmod.session_scope() as s:
        auth.set_disabled(s, s.get(User, admin), uid, True)
    assert client.get("/api/me").status_code == 401  # existing session gone
    client.cookies.clear()
    r = _login(client, "alice")
    assert r.status_code in (401, 403), r.text
    assert client.get("/api/me").status_code == 401


def test_disabled_user_session_rejected_even_if_one_slips_in(client):
    """Defence in depth: a session created around the moment of disabling (e.g. a racing pair claim)
    must not authenticate a disabled account."""
    admin, uid = _user("root", admin=True), _user("alice")
    with dbmod.session_scope() as s:
        auth.set_disabled(s, s.get(User, admin), uid, True)
        token = auth.open_session(s, s.get(User, uid))
    client.cookies.set(auth.COOKIE, token)
    assert client.get("/api/me").status_code == 401


def test_admin_disable_endpoint(client):
    _user("root", admin=True)
    uid = _user("alice")
    path = _find_route("POST", "/api/admin/users/{user_id}/disable", "/api/admin/users/{id}/disable")
    victim = new_client()
    assert _login(victim, "alice").status_code == 200
    _login(client, "root")
    # a normal user cannot disable anyone
    assert victim.post(path.replace("{user_id}", str(uid)).replace("{id}", str(uid))).status_code == 403
    r = client.post(path.replace("{user_id}", str(uid)).replace("{id}", str(uid)))
    assert r.status_code == 200, r.text
    assert victim.get("/api/me").status_code == 401
    assert _login(new_client(), "alice").status_code in (401, 403)


def test_revoked_invite_cannot_register(client):
    _user("root", admin=True)
    _login(client, "root")
    code = client.post("/api/admin/invites").json()["code"]
    with dbmod.session_scope() as s:
        inv_id = s.query(Invite).order_by(Invite.id.desc()).first().id
    path = _find_route("DELETE", "/api/admin/invites/{invite_id}", "/api/admin/invites/{id}")
    assert client.delete(path.replace("{invite_id}", str(inv_id)).replace("{id}", str(inv_id))).status_code == 200
    r = new_client().post("/api/auth/register", json={"invite_code": code, "username": "zed", "password": PW})
    assert r.status_code == 400


def _create_pair(c: TestClient, url: str):
    return c.post(PAIR_CREATE[1], json={"url": url})


def _code_of(resp) -> str:
    j = resp.json()
    return j.get("code") or j.get("c") or j["link"].split("#c=")[1]


def test_pair_over_http_api(client):
    need(PAIR_CREATE, PAIR_CLAIM, PAIR_STATUS)
    _user()
    _login(client, "alice")
    # non-https address: no code
    r = _create_pair(client, HTTP_URL)
    assert r.status_code == 400 or not (r.json().get("code") or r.json().get("c")), r.text
    r = _create_pair(client, HTTPS_URL)
    assert r.status_code == 200, r.text
    code, pid = _code_of(r), r.json()["id"]
    assert code not in _all_db_text()
    phone = new_client()
    assert phone.get("/api/me").status_code == 401
    assert phone.post(PAIR_CLAIM[1], json={"code": code}).status_code == 200
    assert phone.get("/api/me").json()["username"] == "alice"
    assert new_client().post(PAIR_CLAIM[1], json={"code": code}).status_code == 400  # second use
    assert client.get(PAIR_STATUS[1].format(pair_id=pid)).json()["status"] == "used"
    # someone else cannot read the receipt
    _user("bob")
    other = new_client()
    _login(other, "bob")
    assert other.get(PAIR_STATUS[1].format(pair_id=pid)).status_code in (403, 404)
    # pair creation needs login
    assert new_client().post(PAIR_CREATE[1], json={"url": HTTPS_URL}).status_code == 401


def test_pair_revoke_over_http_api(client):
    need(PAIR_CREATE, PAIR_CLAIM, PAIR_REVOKE)
    _user()
    _login(client, "alice")
    r = _create_pair(client, HTTPS_URL)
    code, pid = _code_of(r), r.json()["id"]
    phone = new_client()
    phone.post(PAIR_CLAIM[1], json={"code": code})
    assert phone.get("/api/me").status_code == 200
    assert client.delete(PAIR_REVOKE[1].format(pair_id=pid)).status_code == 200
    assert phone.get("/api/me").status_code == 401
    assert client.get("/api/me").status_code == 200


def test_pair_claim_rate_limited(client):
    need(PAIR_CLAIM)
    codes = [new_client().post(PAIR_CLAIM[1], json={"code": f"bad{i}" * 8}).status_code for i in range(40)]
    assert 429 in codes, codes


def test_device_list_and_sign_out_device(client):
    need(SESSIONS, SESSION_DEL)
    _user()
    _login(client, "alice")
    phone = new_client()
    phone.headers["user-agent"] = "Mozilla/5.0 (Linux; Android 14; HUAWEI-X Build/1) StockIntelApp/1.0"
    _login(phone, "alice")
    devs = client.get(SESSIONS[1]).json()
    devs = devs.get("devices", devs) if isinstance(devs, dict) else devs
    assert len(devs) == 2
    assert not any(len(str(v)) == 64 and all(ch in "0123456789abcdef" for ch in str(v))
                   for d in devs for v in d.values()), "token hash leaked in device list"
    other = next(d for d in devs if not d.get("current"))
    assert other.get("kind") == "android"
    assert client.delete(SESSION_DEL[1].format(device_id=other["id"])).status_code == 200
    assert phone.get("/api/me").status_code == 401
    assert client.get("/api/me").status_code == 200
    # bob cannot sign out alice's device
    _user("bob")
    bob = new_client()
    _login(bob, "bob")
    mine = next(d for d in (lambda j: j.get("devices", j) if isinstance(j, dict) else j)(client.get(SESSIONS[1]).json()))
    assert bob.delete(SESSION_DEL[1].format(device_id=mine["id"])).status_code == 404
    assert client.get("/api/me").status_code == 200


def test_revoke_others(client):
    need(REVOKE_OTHERS)
    _user()
    _login(client, "alice")
    others = [new_client() for _ in range(2)]
    for o in others:
        _login(o, "alice")
    assert client.post(REVOKE_OTHERS[1]).status_code == 200
    assert client.get("/api/me").status_code == 200
    assert all(o.get("/api/me").status_code == 401 for o in others)


def test_change_password_ends_other_sessions(client):
    need(PASSWORD)
    _user()
    _login(client, "alice")
    other = new_client()
    _login(other, "alice")
    body = {"old_password": PW, "new_password": NEW_PW}
    bad = client.post(PASSWORD[1], json={**body, "old_password": "wrong-one"})
    assert bad.status_code == 400
    assert other.get("/api/me").status_code == 200  # a wrong old password changes nothing
    r = client.post(PASSWORD[1], json=body)
    assert r.status_code == 200, r.text
    assert client.get("/api/me").status_code == 200
    assert other.get("/api/me").status_code == 401
    assert _login(new_client(), "alice").status_code == 401
    assert _login(new_client(), "alice", NEW_PW).status_code == 200


def test_app_info_hides_public_urls_until_login(client):
    need(APP_INFO)
    anon = client.get(APP_INFO[1])
    assert anon.status_code == 200
    j = anon.json()
    assert j.get("app") == "stock-intel"
    assert "public_urls" not in j and "secret-host" not in anon.text
    _user()
    _login(client, "alice")
    j = client.get(APP_INFO[1]).json()
    assert "https://secret-host.tail0000.ts.net:8600" in j.get("public_urls", [])


@pytest.mark.parametrize("path", ["/pair", "/download"])
def test_public_pages_need_no_login_and_leak_nothing(client, path):
    if not (_has_route("GET", path) or _has_route("HEAD", path)):
        pytest.skip(f"接口未实现: GET {path}")
    _user("alice")
    r = new_client().get(path)
    assert r.status_code == 200
    body = r.text
    assert "text/html" in r.headers.get("content-type", "")
    for secret in ("secret-host", "tail0000", "alice"):
        assert secret not in body, f"{path} leaks {secret!r}"
    # no app bundle that would need login; fine either way, but must not set a session
    assert auth.COOKIE not in r.headers.get("set-cookie", "")


def test_download_files_no_path_traversal(client, tmp_path):
    if not any(getattr(r, "path", "").startswith("/download/files") for r in _all_routes()):
        pytest.skip("接口未实现: /download/files")
    (tmp_path / "secret.txt").write_text("TOPSECRET")
    for p in ["/download/files/../secret.txt", "/download/files/..%2fsecret.txt",
              "/download/files/%2e%2e/secret.txt", "/download/files/../../t.db"]:
        r = new_client().get(p)
        # a client-normalised "../" may land on the SPA fallback (200 index.html); what matters is no leak
        assert "TOPSECRET" not in r.text, (p, r.status_code)
        assert r.headers.get("content-type", "").startswith("text/html") or r.status_code in (400, 403, 404), p


def test_pair_claim_requires_json(client):
    """A cross-site form post must not be able to log this browser into someone else's account."""
    need(PAIR_CREATE, PAIR_CLAIM)
    _user()
    _login(client, "alice")
    code = _code_of(_create_pair(client, HTTPS_URL))
    r = new_client().post(PAIR_CLAIM[1], data={"code": code})
    assert r.status_code in (400, 415, 422), r.status_code
    assert new_client().post(PAIR_CLAIM[1], json={"code": code}).status_code == 200  # form attempt did not spend it


def test_download_serves_only_manifest_files(client, tmp_path):
    if not any(getattr(r, "path", "").startswith("/download/files") for r in _all_routes()):
        pytest.skip("接口未实现: /download/files")
    d = tmp_path / "downloads"
    d.mkdir()
    (d / "app-1.0.apk").write_bytes(b"APK")
    (d / "notes.txt").write_text("PRIVATE")
    (d / "manifest.json").write_text('{"apk": {"version": "1.0", "file": "app-1.0.apk"}}')
    c = new_client()
    assert c.get("/download/files/app-1.0.apk").content == b"APK"
    assert c.get("/download/files/notes.txt").status_code == 404
    assert c.get("/download/files/manifest.json").status_code == 404
    sums = c.get("/download/SHA256SUMS.txt").text
    assert hashlib.sha256(b"APK").hexdigest() in sums and "notes" not in sums
