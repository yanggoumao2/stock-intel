"""Accounts beyond plain login: devices, one-time phone codes, password change, admin user control,
plus the public pages a phone needs before it has an account session (/pair, /download)."""
import hashlib
import html
import json
import re
import threading
from datetime import datetime
from importlib import metadata
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import auth
from ..config import get_settings
from ..db import get_session, utcnow
from ..models import AuthSession, DisabledUser, Invite, LoginDevice, PairCode, User

router = APIRouter()
PAGES = Path(__file__).resolve().parent / "pages"
SHELL_CSS = Path(__file__).resolve().parents[3] / "shell-ui" / "shell-ui.css"


# ---------- helpers shared with main.py ----------
def client_ip(request: Request) -> str:
    """Real client IP. Behind the tunnel every request comes from 127.0.0.1, so trust the local
    proxy's header only then; a direct remote caller cannot spoof it. Returns the loopback address
    when the proxy sent nothing."""
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1"):
        return host
    header = get_settings().client_ip_header.strip().lower()
    raw = request.headers.get(header, "") if header else ""
    if header == "x-forwarded-for":
        raw = raw.split(",")[-1]  # the hop our own proxy appended; earlier entries are client-supplied
    return raw.strip()[:64] or host


def _is_loopback(ip: str) -> bool:
    return ip in ("127.0.0.1", "::1", "")


def set_cookie(resp: Response, token: str) -> None:
    s = get_settings()
    resp.set_cookie(auth.COOKIE, token, httponly=True, samesite="lax", secure=s.cookie_secure,
                    max_age=s.session_days * 86400)


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() + "Z" if d else None  # stored as naive UTC


# ---------- app info (no login: the shells use it to recognise the server) ----------
_sha_cache: dict[tuple[str, int, float], str] = {}
_sha_lock = threading.Lock()


def _file_sha256(p: Path) -> str:
    st = p.stat()
    key = (str(p), st.st_size, st.st_mtime)
    with _sha_lock:
        if key in _sha_cache:
            return _sha_cache[key]
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    with _sha_lock:
        _sha_cache[key] = h.hexdigest()
    return h.hexdigest()


SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}")


def downloads() -> dict[str, dict]:
    """Published installers from <downloads>/manifest.json, e.g.
    {"apk": {"version": "0.3.0", "file": "stock-intel-0.3.0.apk", "cert_fp": "AB:CD:..."},
     "desktop": {"version": "0.1.0", "file": "StockIntel-Setup-0.1.0.exe"}}
    Entries whose file is missing are left out; sha256 is computed when the manifest omits it."""
    root = get_settings().downloads_path
    try:
        raw = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[str, dict] = {}
    for key in ("apk", "desktop"):
        e = raw.get(key) if isinstance(raw, dict) else None
        if not isinstance(e, dict):
            continue
        name = str(e.get("file", ""))
        p = root / name
        if not SAFE_NAME.fullmatch(name) or not p.is_file():
            continue
        out[key] = {
            "version": str(e.get("version", "")),
            "url": f"/download/files/{name}",
            "file": name,
            "size": p.stat().st_size,
            "sha256": str(e.get("sha256") or _file_sha256(p)).lower(),
            **({"cert_fp": str(e["cert_fp"])} if key == "apk" and e.get("cert_fp") else {}),
        }
    return out


def _server_version() -> str:
    try:
        return metadata.version("stock-intel")
    except metadata.PackageNotFoundError:
        return ""


@router.get("/api/app/info")
def app_info(user: User | None = Depends(auth.optional_user)):
    d = downloads()
    info: dict = {"app": "stock-intel", "name": "股票情报", "server_version": _server_version(),
                  "apk": d.get("apk"), "desktop": d.get("desktop")}
    if user is not None:  # internal host names (e.g. a tailnet) are not for strangers
        info["public_urls"] = get_settings().public_url_list
        info["pair_minutes"] = get_settings().pair_minutes
    return info


# ---------- one-time phone login codes ----------
class PairIn(BaseModel):
    url: str = Field(max_length=300)  # the address the phone will open; must be https


class ClaimIn(BaseModel):
    code: str = Field(min_length=20, max_length=100)


def _pair_out(pc: PairCode) -> dict:
    return {"id": pc.id, "status": auth.pair_status(pc), "expires_at": _iso(pc.expires_at),
            "used_at": _iso(pc.used_at), "device": pc.used_device}


@router.post("/api/pair")
def pair_create(body: PairIn, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    url = body.url.strip().rstrip("/")
    if not re.fullmatch(r"https://[^\s/?#]+(/[^\s?#]*)?", url, flags=re.I):
        # on plain http the code could be read by anyone on the network path
        raise HTTPException(400, "只有 https 地址才能免密码登录；明文地址请在手机上输入账号密码")
    pc, code = auth.create_pair_code(db, user)
    return {**_pair_out(pc), "code": code, "link": f"{url}/pair#c={code}"}


@router.get("/api/pair/{pair_id}")
def pair_get(pair_id: int, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    pc = db.get(PairCode, pair_id)
    if pc is None or pc.user_id != user.id:
        raise HTTPException(404, "没有这个连接码")
    return _pair_out(pc)


@router.post("/api/pair/claim")
def pair_claim(body: ClaimIn, request: Request, resp: Response, db: Session = Depends(get_session)):
    # JSON only: a cross-site form or no-cors fetch cannot send it without a CORS preflight,
    # so another site cannot silently log this browser into someone else's account
    if not request.headers.get("content-type", "").lower().startswith("application/json"):
        raise HTTPException(415, "需要 JSON")
    ip = client_ip(request)
    # When the proxy passes no client address, everyone looks like 127.0.0.1: then key on the code too,
    # so one person's typos cannot block pairing for the whole site (codes are 256-bit; this limit is
    # only a cheap brake, not what keeps them secret).
    key = f"pair|{ip}" + (f"|{body.code.strip()[:8]}" if _is_loopback(ip) else "")
    if auth.login_locked(key):
        raise HTTPException(429, "尝试次数过多，请 15 分钟后再试")
    try:
        user, token = auth.claim_pair_code(db, body.code, request, ip)
    except HTTPException as e:
        if e.status_code == 400:
            auth.note_login_failure(key)
        raise
    set_cookie(resp, token)
    return {"username": user.username}


@router.delete("/api/pair/{pair_id}/session")
def pair_revoke(pair_id: int, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    auth.revoke_pair_session(db, user, pair_id)
    return {"ok": True}


# ---------- devices ----------
def _device_out(d: LoginDevice, current: str | None) -> dict:
    return {"id": d.id, "kind": d.kind, "name": d.name or "未知设备", "via": d.via,
            "created_at": _iso(d.created_at), "last_seen_at": _iso(d.last_seen_at),
            "current": d.token_hash == current}


@router.get("/api/sessions")
def sessions_list(request: Request, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    cur = auth.current_token_hash(request)
    return [_device_out(d, cur) for d in auth.list_devices(db, user)]


@router.delete("/api/sessions/{device_id}")
def sessions_end(device_id: int, request: Request, user: User = Depends(auth.current_user),
                 db: Session = Depends(get_session)):
    dev = db.get(LoginDevice, device_id)
    if dev is not None and dev.token_hash == auth.current_token_hash(request):
        raise HTTPException(400, "这是当前设备，请用“退出登录”")
    auth.end_device(db, user, device_id)
    return {"ok": True}


@router.post("/api/sessions/revoke-others")
def sessions_end_others(request: Request, user: User = Depends(auth.current_user),
                        db: Session = Depends(get_session)):
    return {"ended": auth.end_sessions(db, user.id, auth.current_token_hash(request))}


class PasswordIn(BaseModel):
    old_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


@router.post("/api/auth/password")
def password_change(body: PasswordIn, request: Request, user: User = Depends(auth.current_user),
                    db: Session = Depends(get_session)):
    key = f"pw|{user.id}"
    if auth.login_locked(key):
        raise HTTPException(429, "尝试次数过多，请 15 分钟后再试")
    try:
        auth.change_password(db, user, body.old_password, body.new_password, auth.current_token_hash(request))
    except HTTPException as e:
        if e.detail == "原密码不对":
            auth.note_login_failure(key)
        raise
    auth.clear_login_failures(key)
    return {"ok": True}


# ---------- admin: users and invites ----------
@router.get("/api/admin/users")
def admin_users(_: User = Depends(auth.admin_user), db: Session = Depends(get_session)):
    now = utcnow()
    live = dict(db.execute(select(AuthSession.user_id, func.count()).where(AuthSession.expires_at > now)
                           .group_by(AuthSession.user_id)).all())
    seen = dict(db.execute(select(LoginDevice.user_id, func.max(LoginDevice.last_seen_at))
                           .group_by(LoginDevice.user_id)).all())
    off = set(db.scalars(select(DisabledUser.user_id)))
    return [{"id": u.id, "username": u.username, "is_admin": u.is_admin, "created_at": _iso(u.created_at),
             "disabled": u.id in off, "sessions": live.get(u.id, 0), "last_seen_at": _iso(seen.get(u.id))}
            for u in db.scalars(select(User).order_by(User.id))]


@router.post("/api/admin/users/{user_id}/disable")
def admin_disable(user_id: int, admin: User = Depends(auth.admin_user), db: Session = Depends(get_session)):
    auth.set_disabled(db, admin, user_id, True)
    return {"ok": True}


@router.post("/api/admin/users/{user_id}/enable")
def admin_enable(user_id: int, admin: User = Depends(auth.admin_user), db: Session = Depends(get_session)):
    auth.set_disabled(db, admin, user_id, False)
    return {"ok": True}


@router.get("/api/admin/invites")
def admin_invites(_: User = Depends(auth.admin_user), db: Session = Depends(get_session)):
    now = utcnow()
    names = dict(db.execute(select(User.id, User.username)).all())
    out = []
    for i in db.scalars(select(Invite).order_by(Invite.id.desc()).limit(200)):
        status = "used" if i.used_at else "expired" if i.expires_at <= now else "open"
        out.append({"id": i.id, "note": i.note, "expires_at": _iso(i.expires_at), "used_at": _iso(i.used_at),
                    "used_by": names.get(i.used_by) if i.used_by else None, "status": status})
    return out


@router.delete("/api/admin/invites/{invite_id}")
def admin_invite_void(invite_id: int, _: User = Depends(auth.admin_user), db: Session = Depends(get_session)):
    inv = db.get(Invite, invite_id)
    if inv is None:
        raise HTTPException(404, "没有这个邀请码")
    if inv.used_at:
        raise HTTPException(400, "这个邀请码已经被用掉了；要阻止那个账号，请停用该用户")
    inv.expires_at = min(inv.expires_at, utcnow())
    db.commit()
    return {"ok": True}


# ---------- public pages: /pair (QR landing), /download, shared shell stylesheet ----------
_NO_STORE = {"Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"}


@router.get("/pair", include_in_schema=False)
def pair_page():
    return HTMLResponse((PAGES / "pair.html").read_text(encoding="utf-8"), headers=_NO_STORE)


def _fmt_size(n: int) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, n // 1024)} KB"


@router.get("/download", include_in_schema=False)
def download_page():
    d = downloads()
    items = []
    for key, title, hint in (
        ("apk", "安卓手机 App", "下载后点开安装。手机可能提示“未知来源”，按提示允许本次安装；华为手机若开着“纯净模式”，需先临时关闭。"),
        ("desktop", "Windows 电脑版", "双击安装。如果出现蓝色窗口“Windows 已保护你的电脑”，点“更多信息”再点“仍要运行”——软件没有购买微软签名证书，这不是病毒提示。"),
    ):
        e = d.get(key)
        if not e:
            items.append(f'<section class="dl"><h2>{title}</h2><p class="muted">暂未提供。</p></section>')
            continue
        fp = (f'<div class="kv"><span>签名证书指纹</span><code>{html.escape(e["cert_fp"])}</code></div>'
              if e.get("cert_fp") else "")
        items.append(
            f'<section class="dl"><h2>{title} <small>v{html.escape(e["version"])}</small></h2>'
            f'<a class="btn primary" href="{html.escape(e["url"])}" download="{html.escape(e["file"])}">下载（{html.escape(_fmt_size(e["size"]))}）</a>'
            f'<p class="hint">{hint}</p>'
            f'<div class="kv"><span>SHA-256</span><code>{html.escape(e["sha256"])}</code></div>{fp}</section>')
    page = (PAGES / "download.html").read_text(encoding="utf-8").replace("<!--ITEMS-->", "\n".join(items))
    return HTMLResponse(page, headers={"Cache-Control": "no-cache"})


@router.get("/download/SHA256SUMS.txt", include_in_schema=False)
def download_sums():
    return PlainTextResponse("".join(f"{e['sha256']}  {e['file']}\n" for e in downloads().values()))


_TYPES = {".apk": "application/vnd.android.package-archive", ".exe": "application/vnd.microsoft.portable-executable"}


@router.get("/download/files/{name}", include_in_schema=False)
def download_file(name: str):
    # only installers named in manifest.json are served, never anything else that lands in the folder
    if name not in {e["file"] for e in downloads().values()}:
        raise HTTPException(404)
    root = get_settings().downloads_path.resolve()
    p = (root / name).resolve()
    if not p.is_file() or not p.is_relative_to(root):
        raise HTTPException(404)
    return FileResponse(p, media_type=_TYPES.get(p.suffix.lower(), "application/octet-stream"), filename=name)


@router.get("/static/shell-ui.css", include_in_schema=False)
def shell_css():
    if not SHELL_CSS.is_file():
        raise HTTPException(404)
    return FileResponse(SHELL_CSS, media_type="text/css", headers={"Cache-Control": "no-cache"})
