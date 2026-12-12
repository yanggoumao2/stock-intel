"""Invite-only accounts with server-side sessions (HttpOnly cookie)."""
import hashlib
import re
import secrets
import threading
import time
from collections import deque
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_session, utcnow
from .models import AuthSession, DisabledUser, Invite, LoginDevice, PairCode, User

COOKIE = "si_session"
_ph = PasswordHasher()


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def check_password(user: User, pw: str) -> bool:
    try:
        return _ph.verify(user.password_hash, pw)
    except VerificationError:
        return False


# Public exposure: cap failed logins per username (the tunnel hides client IPs, so key on the account).
LOGIN_MAX_FAILURES = 8
LOGIN_WINDOW_S = 15 * 60
_failures: dict[str, deque] = {}
_fail_lock = threading.Lock()


def _prune(now: float) -> None:
    for k in [k for k, q in _failures.items() if not q or now - q[-1] > LOGIN_WINDOW_S]:
        del _failures[k]


def login_locked(key: str) -> bool:
    with _fail_lock:
        now = time.monotonic()
        q = _failures.get(key.lower())
        return bool(q) and sum(now - t <= LOGIN_WINDOW_S for t in q) >= LOGIN_MAX_FAILURES


def note_login_failure(key: str) -> None:
    with _fail_lock:
        now = time.monotonic()
        if len(_failures) > 10_000:
            _prune(now)
        q = _failures.setdefault(key.lower(), deque(maxlen=LOGIN_MAX_FAILURES))
        q.append(now)


def clear_login_failures(name: str) -> None:
    with _fail_lock:
        _failures.pop(name.lower(), None)


def create_invite(db: Session, created_by: int | None, note: str = "") -> str:
    code = secrets.token_urlsafe(12)
    db.add(Invite(code_hash=_sha(code), note=note, created_by=created_by,
                  expires_at=utcnow() + timedelta(days=get_settings().invite_days)))
    db.commit()
    return code


def register(db: Session, invite_code: str, username: str, password: str) -> User:
    username = username.strip()
    if not (3 <= len(username) <= 32) or not username.replace("_", "").isalnum():
        raise HTTPException(400, "用户名需为 3–32 位字母、数字或下划线")
    if len(password) < 8:
        raise HTTPException(400, "密码至少 8 位")
    inv = db.scalar(select(Invite).where(Invite.code_hash == _sha(invite_code.strip())))
    if inv is None or inv.used_at is not None or inv.expires_at < utcnow():
        raise HTTPException(400, "邀请码无效或已过期")
    if db.scalar(select(User).where(User.username == username)):
        raise HTTPException(400, "用户名已被占用")
    user = User(username=username, password_hash=hash_password(password))
    db.add(user)
    db.flush()
    inv.used_by, inv.used_at = user.id, utcnow()
    db.commit()
    return user


def device_kind(ua: str) -> str:
    if "StockIntelApp/" in ua:
        return "android"
    if "StockIntelDesktop/" in ua:
        return "desktop"
    return "web"


def device_name(ua: str) -> str:
    """A short human label from the User-Agent (only a label: a client can send anything here)."""
    kind = device_kind(ua)
    if kind == "desktop":
        return "Windows · 电脑软件" if "Windows" in ua else "电脑软件"
    m = re.search(r"Android [\d.]+; ([^;)]+?)(?: Build/|\))", ua)
    model = m.group(1).strip() if m and m.group(1).strip() not in ("K", "wv") else ""
    if kind == "android":
        return f"{model or '安卓手机'} · App"[:80]
    if "iPhone" in ua:
        os_ = "iPhone"
    elif "iPad" in ua:
        os_ = "iPad"
    elif "Android" in ua:
        os_ = model or "安卓手机"
    elif "Windows" in ua:
        os_ = "Windows"
    elif "Macintosh" in ua:
        os_ = "Mac"
    elif "Linux" in ua:
        os_ = "Linux"
    else:
        os_ = ""
    br = ("微信" if "MicroMessenger" in ua else "Edge" if "Edg/" in ua else "Firefox" if "Firefox/" in ua
          else "Chrome" if "Chrome/" in ua else "Safari" if "Safari/" in ua else "浏览器")
    return (f"{os_} · {br}" if os_ else br)[:80]


def _ua(request: Request | None) -> str:
    return (request.headers.get("user-agent", "") if request else "")[:400]


def open_session(db: Session, user: User, request: Request | None = None, via: str = "password",
                 ip: str = "") -> str:
    token = secrets.token_urlsafe(32)
    th = _sha(token)
    db.add(AuthSession(token_hash=th, user_id=user.id,
                       expires_at=utcnow() + timedelta(days=get_settings().session_days)))
    db.flush()
    ua = _ua(request)
    db.add(LoginDevice(token_hash=th, user_id=user.id, kind=device_kind(ua), name=device_name(ua), via=via,
                       last_ip=ip[:64]))
    db.commit()
    return token


def close_session(db: Session, token: str) -> None:
    s = db.get(AuthSession, _sha(token))
    if s:
        db.delete(s)
        db.commit()


SEEN_EVERY = timedelta(minutes=5)


def _touch_device(db: Session, request: Request, s: AuthSession) -> None:
    """Keep "last active" roughly current without a write on every request."""
    now = utcnow()
    dev = db.scalar(select(LoginDevice).where(LoginDevice.token_hash == s.token_hash))
    if dev is None:  # a session from before devices were recorded
        ua = _ua(request)
        db.add(LoginDevice(token_hash=s.token_hash, user_id=s.user_id, kind=device_kind(ua),
                           name=device_name(ua), via="unknown"))
    elif now - dev.last_seen_at >= SEEN_EVERY:
        dev.last_seen_at = now
    else:
        return
    db.commit()


def current_user(request: Request, db: Session = Depends(get_session)) -> User:
    token = request.cookies.get(COOKIE)
    if token:
        s = db.get(AuthSession, _sha(token))
        if s and s.expires_at > utcnow():
            user = db.get(User, s.user_id)
            # disabling deletes sessions; this also stops one created in a race with that
            if user and not is_disabled(db, user.id):
                try:
                    _touch_device(db, request, s)
                except Exception:  # bookkeeping must never lock anyone out (e.g. a concurrent insert)
                    db.rollback()
                return user
    raise HTTPException(401, "未登录")


def optional_user(request: Request, db: Session = Depends(get_session)) -> User | None:
    try:
        return current_user(request, db)
    except HTTPException:
        return None


def current_token_hash(request: Request) -> str | None:
    token = request.cookies.get(COOKIE)
    return _sha(token) if token else None


# ---------- devices ----------
def list_devices(db: Session, user: User) -> list[LoginDevice]:
    now = utcnow()
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.expires_at <= now))
    db.commit()
    live = select(AuthSession.token_hash).where(AuthSession.user_id == user.id)
    return list(db.scalars(select(LoginDevice).where(LoginDevice.user_id == user.id,
                                                     LoginDevice.token_hash.in_(live))
                           .order_by(LoginDevice.last_seen_at.desc())))


def end_sessions(db: Session, user_id: int, keep_token_hash: str | None = None) -> int:
    stmt = delete(AuthSession).where(AuthSession.user_id == user_id)
    if keep_token_hash:
        stmt = stmt.where(AuthSession.token_hash != keep_token_hash)
    n = db.execute(stmt).rowcount or 0
    # device rows go with their sessions (ON DELETE CASCADE); also clear them explicitly for databases
    # where foreign keys are not enforced
    db.execute(delete(LoginDevice).where(LoginDevice.user_id == user_id,
                                         LoginDevice.token_hash.not_in(select(AuthSession.token_hash))))
    db.commit()
    return n


def end_device(db: Session, user: User, device_id: int) -> None:
    dev = db.get(LoginDevice, device_id)
    if dev is None or dev.user_id != user.id:
        raise HTTPException(404, "没有这个设备")
    db.execute(delete(AuthSession).where(AuthSession.token_hash == dev.token_hash))
    db.execute(delete(LoginDevice).where(LoginDevice.id == device_id))
    db.commit()


def change_password(db: Session, user: User, old: str, new: str, keep_token_hash: str | None) -> None:
    if not check_password(user, old):
        raise HTTPException(400, "原密码不对")
    if len(new) < 8:
        raise HTTPException(400, "新密码至少 8 位")
    if new == old:
        raise HTTPException(400, "新密码不能和原密码一样")
    user.password_hash = hash_password(new)
    db.commit()
    end_sessions(db, user.id, keep_token_hash)  # a leaked password stops working everywhere else


# ---------- disabled accounts ----------
def is_disabled(db: Session, user_id: int) -> bool:
    return db.get(DisabledUser, user_id) is not None


def set_disabled(db: Session, admin: User, user_id: int, disabled: bool) -> None:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "没有这个用户")
    if target.id == admin.id:
        raise HTTPException(400, "不能停用自己")
    row = db.get(DisabledUser, user_id)
    if disabled and row is None:
        db.add(DisabledUser(user_id=user_id, disabled_by=admin.id))
        db.commit()
        end_sessions(db, user_id)
        db.execute(update(PairCode).where(PairCode.user_id == user_id, PairCode.used_at.is_(None))
                   .values(revoked=True))
        db.commit()
    elif not disabled and row is not None:
        db.delete(row)
        db.commit()


# ---------- one-time phone login codes ----------
def is_https(url: str) -> bool:
    return url.strip().lower().startswith("https://")


def create_pair_code(db: Session, user: User) -> tuple[PairCode, str]:
    now = utcnow()
    # one live code per user: making a new one voids the old
    db.execute(update(PairCode).where(PairCode.user_id == user.id, PairCode.used_at.is_(None),
                                      PairCode.revoked.is_(False)).values(revoked=True))
    code = secrets.token_urlsafe(32)
    pc = PairCode(code_hash=_sha(code), user_id=user.id, created_at=now,
                  expires_at=now + timedelta(minutes=get_settings().pair_minutes))
    db.add(pc)
    db.commit()
    return pc, code


def pair_status(pc: PairCode) -> str:
    if pc.used_at is not None:
        return "revoked" if pc.revoked else "used"
    if pc.revoked:
        return "cancelled"
    return "expired" if pc.expires_at <= utcnow() else "pending"


def claim_pair_code(db: Session, code: str, request: Request, ip: str) -> tuple[User, str]:
    """Spend a code exactly once; returns the user and a fresh session token for this phone."""
    h = _sha(code.strip())
    now = utcnow()
    pc = db.scalar(select(PairCode).where(PairCode.code_hash == h))
    if pc is None:
        raise HTTPException(400, "连接码无效")
    # the conditional UPDATE is the single-use guarantee, even with two phones racing
    won = db.execute(update(PairCode).where(PairCode.id == pc.id, PairCode.used_at.is_(None),
                                            PairCode.revoked.is_(False), PairCode.expires_at > now)
                     .values(used_at=now)).rowcount
    db.commit()
    if not won:
        raise HTTPException(400, "连接码已过期或已经用过，请在电脑上重新生成")
    user = db.get(User, pc.user_id)
    if user is None or is_disabled(db, pc.user_id):
        raise HTTPException(403, "账号已停用，请联系管理员")
    token = open_session(db, user, request, via="pair", ip=ip)
    db.refresh(pc)
    pc.used_token_hash = _sha(token)
    pc.used_device = device_name(_ua(request))
    db.commit()
    return user, token


def revoke_pair_session(db: Session, user: User, pair_id: int) -> None:
    pc = db.get(PairCode, pair_id)
    if pc is None or pc.user_id != user.id:
        raise HTTPException(404, "没有这个连接码")
    pc.revoked = True
    if pc.used_token_hash:
        db.execute(delete(AuthSession).where(AuthSession.token_hash == pc.used_token_hash))
        db.execute(delete(LoginDevice).where(LoginDevice.token_hash == pc.used_token_hash))
    db.commit()


def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "需要管理员权限")
    return user
