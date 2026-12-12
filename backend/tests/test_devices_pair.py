"""Phone pairing, device list, password change and admin account control: the guarantees people rely on
once the site and its installers are handed to other people."""
import json
import threading
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from stock_intel import auth, db as dbmod
from stock_intel.api.main import app
from stock_intel.models import PairCode, User

PHONE_UA = ("Mozilla/5.0 (Linux; Android 12; NOH-AN00 Build/HUAWEINOH-AN00; wv) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Version/4.0 Chrome/120.0 Mobile Safari/537.36 StockIntelApp/0.3.0")
PC_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36 StockIntelDesktop/0.1.0"
HTTPS = "https://phone.example.test"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCK_INTEL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STOCK_INTEL_PUBLIC_URLS", f"{HTTPS}/, http://192.168.1.5:8600 ,not a url")
    from stock_intel.config import get_settings
    get_settings.cache_clear()
    auth._failures.clear()
    dbmod.init_db(f"sqlite:///{tmp_path / 't.db'}")
    yield tmp_path
    auth._failures.clear()
    get_settings.cache_clear()


def _client(ua=PC_UA, ip="10.0.0.1"):
    return TestClient(app, headers={"user-agent": ua}, client=(ip, 50000))


def _user(c: TestClient, name="alice", admin=False):
    with dbmod.session_scope() as s:
        code = auth.create_invite(s, None)
    assert c.post("/api/auth/register", json={"invite_code": code, "username": name, "password": "pw123456"}).status_code == 200
    if admin:
        with dbmod.session_scope() as s:
            s.query(User).filter_by(username=name).update({"is_admin": True})
            s.commit()
    return c


def test_app_info_hides_internal_addresses_from_strangers(env):
    anon = _client()
    info = anon.get("/api/app/info").json()
    assert info["app"] == "stock-intel" and "public_urls" not in info
    pc = _user(_client())
    urls = pc.get("/api/app/info").json()["public_urls"]
    assert urls == [HTTPS, "http://192.168.1.5:8600"]  # normalised, junk dropped, nothing hard-coded


def test_pair_code_only_on_https(env):
    pc = _user(_client())
    assert pc.post("/api/pair", json={"url": "http://192.168.1.5:8600"}).status_code == 400
    r = pc.post("/api/pair", json={"url": HTTPS + "/"})
    assert r.status_code == 200
    j = r.json()
    assert j["link"] == f"{HTTPS}/pair#c={j['code']}" and j["status"] == "pending"
    with dbmod.session_scope() as s:  # only the hash is stored
        assert j["code"] not in {p.code_hash for p in s.query(PairCode)}


def test_phone_logs_in_once_and_computer_sees_and_can_revoke_it(env):
    pc = _user(_client())
    j = pc.post("/api/pair", json={"url": HTTPS}).json()
    phone = _client(PHONE_UA, ip="10.0.0.2")
    r = phone.post("/api/pair/claim", json={"code": j["code"]})
    assert r.status_code == 200 and r.json()["username"] == "alice"
    assert phone.get("/api/me").status_code == 200
    # single use
    other = _client(PHONE_UA, ip="10.0.0.3")
    assert other.post("/api/pair/claim", json={"code": j["code"]}).status_code == 400
    st = pc.get(f"/api/pair/{j['id']}").json()
    assert st["status"] == "used" and "NOH-AN00" in st["device"]
    devs = pc.get("/api/sessions").json()
    assert {d["kind"] for d in devs} == {"desktop", "android"}
    assert [d["via"] for d in devs if d["kind"] == "android"] == ["pair"]
    # "not me": revoke
    assert pc.delete(f"/api/pair/{j['id']}/session").status_code == 200
    assert phone.get("/api/me").status_code == 401
    assert pc.get(f"/api/pair/{j['id']}").json()["status"] == "revoked"


def test_pair_code_expires_is_replaced_and_belongs_to_its_owner(env):
    pc = _user(_client())
    first = pc.post("/api/pair", json={"url": HTTPS}).json()
    second = pc.post("/api/pair", json={"url": HTTPS}).json()
    phone = _client(PHONE_UA)
    assert phone.post("/api/pair/claim", json={"code": first["code"]}).status_code == 400  # replaced
    with dbmod.session_scope() as s:
        s.get(PairCode, second["id"]).expires_at = dbmod.utcnow() - timedelta(seconds=1)
        s.commit()
    assert phone.post("/api/pair/claim", json={"code": second["code"]}).status_code == 400  # expired
    assert pc.get(f"/api/pair/{second['id']}").json()["status"] == "expired"
    bob = _user(_client(), "bob")
    assert bob.get(f"/api/pair/{second['id']}").status_code == 404
    assert bob.delete(f"/api/pair/{second['id']}/session").status_code == 404


def test_claim_needs_json_and_is_rate_limited(env):
    pc = _user(_client())
    code = pc.post("/api/pair", json={"url": HTTPS}).json()["code"]
    phone = _client(PHONE_UA, ip="10.9.9.9")
    # a cross-site form post cannot carry JSON
    r = phone.post("/api/pair/claim", content=json.dumps({"code": code}), headers={"content-type": "text/plain"})
    assert r.status_code in (415, 422) and auth.COOKIE not in r.cookies
    for _ in range(auth.LOGIN_MAX_FAILURES):
        assert phone.post("/api/pair/claim", json={"code": "x" * 43}).status_code == 400
    assert phone.post("/api/pair/claim", json={"code": code}).status_code == 429


def test_concurrent_claims_give_one_session(env):
    pc = _user(_client())
    code = pc.post("/api/pair", json={"url": HTTPS}).json()["code"]
    results = []

    def go(i):
        results.append(_client(PHONE_UA, ip=f"10.1.0.{i}").post("/api/pair/claim", json={"code": code}).status_code)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results).count(200) == 1


def test_device_list_signs_out_others_and_password_change(env):
    pc = _user(_client())
    phone = _client(PHONE_UA)
    assert phone.post("/api/auth/login", json={"username": "alice", "password": "pw123456"}).status_code == 200
    devs = pc.get("/api/sessions").json()
    me = next(d for d in devs if d["current"])
    assert pc.delete(f"/api/sessions/{me['id']}").status_code == 400  # use logout for this device
    other = next(d for d in devs if not d["current"])
    assert pc.delete(f"/api/sessions/{other['id']}").status_code == 200
    assert phone.get("/api/me").status_code == 401
    # someone else's device id is not ours to end
    bob = _user(_client(), "bob")
    assert bob.delete(f"/api/sessions/{me['id']}").status_code == 404
    # password change ends every other session, keeps this one
    phone.post("/api/auth/login", json={"username": "alice", "password": "pw123456"})
    assert pc.post("/api/auth/password", json={"old_password": "nope", "new_password": "newpass99"}).status_code == 400
    assert pc.post("/api/auth/password", json={"old_password": "pw123456", "new_password": "short"}).status_code == 400
    assert pc.post("/api/auth/password", json={"old_password": "pw123456", "new_password": "newpass99"}).status_code == 200
    assert pc.get("/api/me").status_code == 200 and phone.get("/api/me").status_code == 401
    assert phone.post("/api/auth/login", json={"username": "alice", "password": "pw123456"}).status_code == 401
    phone.post("/api/auth/login", json={"username": "alice", "password": "newpass99"})
    assert pc.post("/api/sessions/revoke-others").json()["ended"] == 1
    assert phone.get("/api/me").status_code == 401


def test_sessions_from_before_devices_still_listed(env):
    pc = _user(_client())
    with dbmod.session_scope() as s:
        user = s.query(User).filter_by(username="alice").one()
        token = auth.open_session(s, user)
        from stock_intel.models import LoginDevice
        s.query(LoginDevice).filter_by(token_hash=auth._sha(token)).delete()
        s.commit()
    assert len(pc.get("/api/sessions").json()) == 1  # the legacy session has no device row yet
    old = _client(PHONE_UA)
    old.cookies.set(auth.COOKIE, token)
    assert old.get("/api/me").status_code == 200  # first use records it
    assert len(pc.get("/api/sessions").json()) == 2


def test_admin_disables_user_and_voids_invites(env):
    admin = _user(_client(), "root", admin=True)
    carol = _user(_client(PHONE_UA), "carol")
    code = carol.post("/api/pair", json={"url": HTTPS}).json()["code"]
    assert carol.get("/api/admin/users").status_code == 403
    users = {u["username"]: u for u in admin.get("/api/admin/users").json()}
    assert users["carol"]["sessions"] == 1 and not users["carol"]["disabled"]
    assert admin.post(f"/api/admin/users/{users['root']['id']}/disable").status_code == 400  # not yourself
    assert admin.post(f"/api/admin/users/{users['carol']['id']}/disable").status_code == 200
    assert carol.get("/api/me").status_code == 401
    assert carol.post("/api/auth/login", json={"username": "carol", "password": "pw123456"}).status_code == 403
    assert _client().post("/api/pair/claim", json={"code": code}).status_code == 400  # her code died too
    admin.post(f"/api/admin/users/{users['carol']['id']}/enable")
    assert carol.post("/api/auth/login", json={"username": "carol", "password": "pw123456"}).status_code == 200

    new = admin.post("/api/admin/invites?note=friend").json()["code"]
    inv = next(i for i in admin.get("/api/admin/invites").json() if i["note"] == "friend")
    assert inv["status"] == "open"
    assert admin.delete(f"/api/admin/invites/{inv['id']}").status_code == 200
    r = _client().post("/api/auth/register", json={"invite_code": new, "username": "dan", "password": "pw123456"})
    assert r.status_code == 400
    used = next(i for i in admin.get("/api/admin/invites").json() if i["status"] == "used")
    assert admin.delete(f"/api/admin/invites/{used['id']}").status_code == 400


def test_public_pages_and_downloads(env):
    c = _client()
    r = c.get("/pair")
    assert r.status_code == 200 and "stockintel://pair" in r.text and r.headers["x-frame-options"] == "DENY"
    assert "暂未提供" in c.get("/download").text
    dl = env / "downloads"
    dl.mkdir()
    (dl / "stock-intel-0.3.0.apk").write_bytes(b"apk-bytes")
    (dl / "secret.txt").write_text("x")
    (dl / "manifest.json").write_text(json.dumps({
        "apk": {"version": "0.3.0", "file": "stock-intel-0.3.0.apk", "cert_fp": "AA:BB"},
        "desktop": {"version": "0.1.0", "file": "../../etc/passwd"},
    }))
    info = c.get("/api/app/info").json()
    assert info["apk"]["url"] == "/download/files/stock-intel-0.3.0.apk" and info["desktop"] is None
    import hashlib
    assert info["apk"]["sha256"] == hashlib.sha256(b"apk-bytes").hexdigest()
    page = c.get("/download").text
    assert info["apk"]["sha256"] in page and "AA:BB" in page
    f = c.get("/download/files/stock-intel-0.3.0.apk")
    assert f.status_code == 200 and f.content == b"apk-bytes"
    assert f.headers["content-type"] == "application/vnd.android.package-archive"
    assert c.get("/download/files/manifest.json").status_code == 404
    assert c.get("/download/files/secret.txt").status_code == 404  # not in the manifest
    assert "x" != c.get("/download/files/..%2Fsecret.txt").text  # never the file itself
    assert info["apk"]["sha256"] in c.get("/download/SHA256SUMS.txt").text


def test_device_names():
    assert auth.device_kind(PHONE_UA) == "android" and auth.device_name(PHONE_UA) == "NOH-AN00 · App"
    assert auth.device_name(PC_UA) == "Windows · 电脑软件"
    iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1"
    assert auth.device_name(iphone) == "iPhone · Safari"
    wx = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36 MicroMessenger/8.0"
    assert auth.device_name(wx) == "安卓手机 · 微信"


def test_claim_limit_is_per_real_client_behind_a_proxy(env, monkeypatch):
    pc = _user(_client())
    code = pc.post("/api/pair", json={"url": HTTPS}).json()["code"]
    proxied = _client(PHONE_UA, ip="127.0.0.1")
    bad = {"cf-connecting-ip": "203.0.113.9"}
    for _ in range(auth.LOGIN_MAX_FAILURES):
        proxied.post("/api/pair/claim", json={"code": "y" * 43}, headers=bad)
    assert proxied.post("/api/pair/claim", json={"code": code}, headers=bad).status_code == 429
    # another phone behind the same proxy is not blocked
    assert proxied.post("/api/pair/claim", json={"code": code},
                        headers={"cf-connecting-ip": "198.51.100.7"}).status_code == 200


def test_client_ip_header_is_configurable_and_only_trusted_from_loopback(env, monkeypatch):
    from starlette.requests import Request
    from stock_intel.api.account import client_ip
    from stock_intel.config import get_settings

    def req(host, headers):
        return Request({"type": "http", "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
                        "client": (host, 1)})

    assert client_ip(req("127.0.0.1", {"cf-connecting-ip": "1.1.1.1"})) == "1.1.1.1"
    assert client_ip(req("8.8.8.8", {"cf-connecting-ip": "1.1.1.1"})) == "8.8.8.8"  # not from our proxy
    assert client_ip(req("127.0.0.1", {})) == "127.0.0.1"
    monkeypatch.setenv("STOCK_INTEL_CLIENT_IP_HEADER", "X-Forwarded-For")
    get_settings.cache_clear()
    # the last entry is the one the local proxy appended; a client-forged first entry is ignored
    assert client_ip(req("127.0.0.1", {"x-forwarded-for": "6.6.6.6, 100.101.102.103"})) == "100.101.102.103"
    assert client_ip(req("127.0.0.1", {"cf-connecting-ip": "1.1.1.1"})) == "127.0.0.1"


def test_unknown_client_address_does_not_share_one_claim_bucket(env):
    pc = _user(_client())
    code = pc.post("/api/pair", json={"url": HTTPS}).json()["code"]
    loop = _client(PHONE_UA, ip="127.0.0.1")  # proxy passed no address
    for _ in range(auth.LOGIN_MAX_FAILURES + 1):
        loop.post("/api/pair/claim", json={"code": "z" * 43})
    assert loop.post("/api/pair/claim", json={"code": code}).status_code == 200


def test_download_page_escapes_manifest_values(env):
    dl = env / "downloads"
    dl.mkdir()
    (dl / "a.apk").write_bytes(b"1")
    (dl / "manifest.json").write_text(json.dumps({"apk": {
        "version": "<script>v</script>", "file": "a.apk", "sha256": "<img src=x>", "cert_fp": "<b>fp</b>"}}))
    page = _client().get("/download").text
    assert "<script>v" not in page and "<img" not in page and "<b>fp" not in page
    assert "&lt;script&gt;v" in page and "&lt;img src=x&gt;" in page
