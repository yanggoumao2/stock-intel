"""Invite-only accounts with server-side sessions (HttpOnly cookie)."""
import hashlib
import secrets
import threading
import time
from collections import deque
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_session, utcnow
from .models import AuthSession, Invite, User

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


def open_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token_hash=_sha(token), user_id=user.id,
                       expires_at=utcnow() + timedelta(days=get_settings().session_days)))
    db.commit()
    return token


def close_session(db: Session, token: str) -> None:
    s = db.get(AuthSession, _sha(token))
    if s:
        db.delete(s)
        db.commit()


def current_user(request: Request, db: Session = Depends(get_session)) -> User:
    token = request.cookies.get(COOKIE)
    if token:
        s = db.get(AuthSession, _sha(token))
        if s and s.expires_at > utcnow():
            user = db.get(User, s.user_id)
            if user:
                return user
    raise HTTPException(401, "未登录")


def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "需要管理员权限")
    return user
