from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

import requests
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import auth, brief, finsummary, symbols
from ..config import get_settings
from ..db import db_ready, get_session, init_db
from ..models import Bar, Document, FetchLog, Fundamental, Security, User, WatchItem

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    if not db_ready():
        init_db()
    yield


app = FastAPI(title="stock-intel", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=_lifespan)


# ---------- auth ----------
class RegisterIn(BaseModel):
    invite_code: str
    username: str
    password: str


class LoginIn(BaseModel):
    username: str
    password: str


def _set_cookie(resp: Response, token: str) -> None:
    s = get_settings()
    resp.set_cookie(auth.COOKIE, token, httponly=True, samesite="lax", secure=s.cookie_secure,
                    max_age=s.session_days * 86400)


@app.post("/api/auth/register")
def register(body: RegisterIn, resp: Response, db: Session = Depends(get_session)):
    user = auth.register(db, body.invite_code, body.username, body.password)
    _set_cookie(resp, auth.open_session(db, user))
    return {"username": user.username}


@app.post("/api/auth/login")
def login(body: LoginIn, resp: Response, db: Session = Depends(get_session)):
    user = db.scalar(select(User).where(User.username == body.username.strip()))
    if not user or not auth.check_password(user, body.password):
        raise HTTPException(401, "用户名或密码错误")
    _set_cookie(resp, auth.open_session(db, user))
    return {"username": user.username}


@app.post("/api/auth/logout")
def logout(request: Request, resp: Response, db: Session = Depends(get_session)):
    token = request.cookies.get(auth.COOKIE)
    if token:
        auth.close_session(db, token)
    resp.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user: User = Depends(auth.current_user)):
    return {"username": user.username, "is_admin": user.is_admin}


@app.post("/api/admin/invites")
def new_invite(note: str = "", user: User = Depends(auth.admin_user), db: Session = Depends(get_session)):
    return {"code": auth.create_invite(db, user.id, note)}


@app.get("/api/admin/fetch-log")
def fetch_log(limit: int = 100, _: User = Depends(auth.admin_user), db: Session = Depends(get_session)):
    rows = db.scalars(select(FetchLog).order_by(FetchLog.id.desc()).limit(min(limit, 500)))
    return [{"job": r.job, "source": r.source, "started_at": r.started_at, "seconds": r.seconds,
             "ok": r.ok, "rows": r.rows, "error": r.error} for r in rows]


# ---------- securities ----------
def _canonical(raw: str) -> str:
    try:
        return str(symbols.parse(raw))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/securities/search")
def search(q: str, _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    q = q.strip()
    if not q:
        return []
    conds = [Security.name.contains(q), Security.symbol.startswith(q.upper())]
    try:
        conds.append(Security.symbol == str(symbols.parse(q)))
    except ValueError:
        pass
    rows = db.scalars(select(Security).where(or_(*conds)).limit(20))
    return [{"symbol": r.symbol, "name": r.name, "market": r.market} for r in rows]


@app.get("/api/securities/{raw}/bars")
def bars(raw: str, freq: str = "1d", start: datetime | None = None, limit: int = 2000,
         _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    sym = _canonical(raw)
    stmt = select(Bar).where(Bar.symbol == sym, Bar.freq == freq)
    if start:
        stmt = stmt.where(Bar.ts >= start)
    rows = list(db.scalars(stmt.order_by(Bar.ts.desc()).limit(min(limit, 10000))))[::-1]
    return {"symbol": sym, "freq": freq,
            "bars": [[r.ts.isoformat(), r.open, r.high, r.low, r.close, r.volume] for r in rows]}


@app.get("/api/securities/{raw}/documents")
def documents(raw: str, kind: str | None = None, limit: int = 50,
              _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    sym = _canonical(raw)
    stmt = select(Document).where(Document.symbol == sym)
    if kind:
        stmt = stmt.where(Document.kind == kind)
    rows = db.scalars(stmt.order_by(Document.published_at.desc()).limit(min(limit, 200)))
    return [{"kind": r.kind, "source": r.source, "title": r.title, "url": r.url,
             "published_at": r.published_at, "extra": r.extra} for r in rows]


@app.get("/api/securities/{raw}")
def security(raw: str, _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    sym = _canonical(raw)
    sec = db.get(Security, sym)
    last2 = list(db.scalars(select(Bar).where(Bar.symbol == sym, Bar.freq == "1d").order_by(Bar.ts.desc()).limit(2)))
    quote = None
    if last2:
        b = last2[0]
        prev = last2[1].close if len(last2) > 1 else None
        quote = {"date": b.ts.date().isoformat(), "close": b.close, "open": b.open, "high": b.high, "low": b.low,
                 "volume": b.volume, "amount": b.amount,
                 "change_pct": round((b.close / prev - 1) * 100, 2) if prev else None}
    return {"symbol": sym, "market": symbols.parse(sym).market, "name": sec.name if sec else "",
            "currency": sec.currency if sec else "", "quote": quote}


@app.get("/api/feed")
def feed(kind: str = "flash", limit: int = 50, _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    """Market-wide items: flash news (cls) or dragon-tiger list (lhb)."""
    if kind not in ("flash", "lhb"):
        raise HTTPException(400, "kind must be flash or lhb")
    rows = db.scalars(select(Document).where(Document.kind == kind)
                      .order_by(Document.published_at.desc()).limit(min(limit, 200)))
    return [{"symbol": r.symbol, "title": r.title, "url": r.url, "published_at": r.published_at, "extra": r.extra}
            for r in rows]


@app.get("/api/securities/{raw}/fundamentals")
def fundamentals(raw: str, _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    """Last 8 periods per span as a metric x period table, plus the same summary lines the AI brief sees."""
    sym = _canonical(raw)
    region = symbols.parse(sym).region
    rows = list(db.scalars(select(Fundamental).where(Fundamental.symbol == sym)))
    tables = []
    for span in (("Q", "FY", "I") if region == "US" else ("YTD",)):
        mine = [r for r in rows if r.span == span]
        periods = sorted({r.period_end for r in mine}, reverse=True)[:8]
        if not periods:
            continue
        cell = {(r.metric, r.period_end): r for r in mine}
        table_rows = []
        for m in finsummary.ORDER:
            vals = [cell.get((m, p)) for p in periods]
            if any(vals):
                table_rows.append({"metric": m, "label": finsummary.METRIC_LABEL[m],
                                   "values": [finsummary.fmt_value(m, v.value, v.unit) if v else "" for v in vals]})
        tables.append({"span": span, "title": {"YTD": "累计口径（年初至报告期末）", "Q": "单季度", "FY": "全年",
                                               "I": "时点（资产负债表）"}[span],
                       "periods": [p.date().isoformat() for p in periods], "rows": table_rows})
    return {"summary": finsummary.summary_lines(db, sym, region), "tables": tables,
            "source": {"CN": "新浪财经财务摘要", "HK": "东方财富港股财务指标", "US": "SEC EDGAR XBRL"}[region]}


@app.post("/api/securities/{raw}/brief")
def regenerate_brief(raw: str, _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    """Generate a fresh AI brief now (throttled per symbol; runs on the local GPU)."""
    sym = _canonical(raw)
    last = db.scalar(select(Document).where(Document.symbol == sym, Document.kind == "brief")
                     .order_by(Document.published_at.desc()).limit(1))
    gap = timedelta(minutes=get_settings().brief_min_interval_minutes)
    if last and last.published_at and datetime.now() - last.published_at < gap:
        raise HTTPException(429, f"该股票的简报 {get_settings().brief_min_interval_minutes} 分钟内只能生成一次")
    try:
        doc = brief.make_brief(db, sym)
    except requests.RequestException as e:
        raise HTTPException(503, f"本地大模型暂不可用：{type(e).__name__}") from e
    if doc is None:
        raise HTTPException(400, "还没有这只股票的行情或资料，先加自选等待抓取")
    db.add(doc)
    db.commit()
    return {"title": doc.title, "published_at": doc.published_at, "extra": doc.extra}


# ---------- watchlist ----------
@app.get("/api/watchlist")
def watchlist(user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    rows = db.execute(select(WatchItem.symbol, Security.name).outerjoin(Security, Security.symbol == WatchItem.symbol)
                      .where(WatchItem.user_id == user.id).order_by(WatchItem.added_at))
    return [{"symbol": s, "name": n or ""} for s, n in rows]


@app.put("/api/watchlist/{raw}")
def watch_add(raw: str, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    sym = _canonical(raw)
    if not db.get(WatchItem, (user.id, sym)):
        db.add(WatchItem(user_id=user.id, symbol=sym))
        db.commit()
    return {"symbol": sym}


@app.delete("/api/watchlist/{raw}")
def watch_remove(raw: str, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    item = db.get(WatchItem, (user.id, _canonical(raw)))
    if item:
        db.delete(item)
        db.commit()
    return {"ok": True}


# ---------- frontend (built SPA) ----------
_web = Path(__file__).resolve().parents[3] / "web" / "dist"
if _web.is_dir():
    app.mount("/assets", StaticFiles(directory=_web / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(_web / "index.html")
