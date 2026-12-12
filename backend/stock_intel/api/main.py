import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

import requests
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from .. import alerts, auth, brief, finsummary, market, symbols, technicals, texts
from ..config import get_settings
from ..db import db_ready, get_session, init_db
from .account import client_ip as _client_ip, router as account_router, set_cookie as _set_cookie
from ..models import AlertRule, Bar, Document, FetchLog, Fundamental, Notification, Security, User, WatchItem

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    if not db_ready():
        init_db()
    yield


app = FastAPI(title="stock-intel", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lifespan)


# ---------- auth ----------
class RegisterIn(BaseModel):
    invite_code: str = Field(max_length=64)
    username: str = Field(max_length=32)
    password: str = Field(max_length=256)


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


@app.post("/api/auth/register")
def register(body: RegisterIn, request: Request, resp: Response, db: Session = Depends(get_session)):
    user = auth.register(db, body.invite_code, body.username, body.password)
    _set_cookie(resp, auth.open_session(db, user, request, via="register", ip=_client_ip(request)))
    return {"username": user.username}


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, resp: Response, db: Session = Depends(get_session)):
    name = body.username.strip()
    key = f"{_client_ip(request)}|{name}"
    if auth.login_locked(key):
        raise HTTPException(429, "登录失败次数过多，请 15 分钟后再试")
    user = db.scalar(select(User).where(User.username == name))
    if not user or not auth.check_password(user, body.password):
        auth.note_login_failure(key)
        raise HTTPException(401, "用户名或密码错误")
    auth.clear_login_failures(key)
    if auth.is_disabled(db, user.id):  # checked after the password, so it reveals nothing to guessers
        raise HTTPException(403, "账号已停用，请联系管理员")
    _set_cookie(resp, auth.open_session(db, user, request, ip=_client_ip(request)))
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
    """1d / 5m as stored; 1w / 1M aggregated from daily bars (ts = the period's last trading day)."""
    sym = _canonical(raw)
    if freq not in ("1d", "1w", "1M", "5m"):
        raise HTTPException(400, "freq must be 1d, 1w, 1M or 5m")
    limit = max(1, min(limit, 10000))
    stmt = select(Bar).where(Bar.symbol == sym, Bar.freq == ("1d" if freq in ("1w", "1M") else freq))
    if start:
        stmt = stmt.where(Bar.ts >= start)
    if freq in ("1w", "1M"):
        out = market.aggregate_bars(list(db.scalars(stmt.order_by(Bar.ts))), freq)[-limit:]
    else:
        rows = list(db.scalars(stmt.order_by(Bar.ts.desc()).limit(limit)))[::-1]
        out = [[r.ts.isoformat(), r.open, r.high, r.low, r.close, r.volume] for r in rows]
    return {"symbol": sym, "freq": freq, "bars": out}


@app.get("/api/securities/{raw}/technicals")
def security_technicals(raw: str, _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    """MACD, activity and tail facts plus the quoted rule states (computed from stored daily bars)."""
    return technicals.technicals(db, _canonical(raw))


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
                table_rows.append({"metric": m, "label": finsummary.metric_label(m, region),
                                   "values": [finsummary.fmt_value(m, v.value, v.unit) if v else "" for v in vals]})
        tables.append({"span": span, "title": {"YTD": "累计口径（年初至报告期末）", "Q": "单季度", "FY": "全年",
                                               "I": "时点（资产负债表）"}[span],
                       "periods": [p.date().isoformat() for p in periods], "rows": table_rows})
    return {"summary": finsummary.summary_lines(db, sym, region), "tables": tables,
            "source": {"CN": "新浪财经财务摘要", "HK": "东方财富港股财务指标", "US": "SEC EDGAR XBRL"}[region]}


@app.post("/api/securities/{raw}/brief")
def regenerate_brief(raw: str, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    """Generate a fresh AI brief now (throttled per symbol and per user; one at a time on the local GPU)."""
    sym = _canonical(raw)
    if not _BRIEF_LOCK.acquire(blocking=False):
        raise HTTPException(429, "正在为其他请求生成简报，请稍后再试")
    try:
        return _regenerate_brief(sym, user, db)
    finally:
        _BRIEF_LOCK.release()


_BRIEF_LOCK = threading.Lock()
BRIEFS_PER_USER_HOUR = 5
_brief_calls: dict[int, list[float]] = {}


def _regenerate_brief(sym: str, user: User, db: Session):
    now = time.monotonic()
    calls = [t for t in _brief_calls.get(user.id, []) if now - t < 3600]
    if len(calls) >= BRIEFS_PER_USER_HOUR and not user.is_admin:
        raise HTTPException(429, f"每人每小时最多手动生成 {BRIEFS_PER_USER_HOUR} 次简报")
    last = db.scalar(select(Document).where(Document.symbol == sym, Document.kind == "brief")
                     .order_by(Document.published_at.desc()).limit(1))
    gap = timedelta(minutes=get_settings().brief_min_interval_minutes)
    if last and last.published_at and datetime.now() - last.published_at < gap:
        raise HTTPException(429, f"该股票的简报 {get_settings().brief_min_interval_minutes} 分钟内只能生成一次")
    # data is only fetched for watched symbols; a brief for anything else would say "no data" (AAPL, 2026-12-11)
    if db.scalar(select(func.count()).select_from(WatchItem).where(WatchItem.symbol == sym)) == 0:
        raise HTTPException(400, texts.NOT_WATCHED)
    try:
        doc = brief.make_brief(db, sym)
    except requests.RequestException as e:
        raise HTTPException(503, texts.LLM_DOWN) from e  # make_brief falls back itself; kept as a guard
    if doc is None:
        raise HTTPException(400, "还没有这只股票的行情或资料，先加自选等待抓取")
    _brief_calls[user.id] = calls + [now]
    db.add(doc)
    db.commit()
    return {"title": doc.title, "published_at": doc.published_at, "extra": doc.extra}


# ---------- watchlist ----------
@app.get("/api/watchlist")
def watchlist(user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    rows = db.execute(select(WatchItem.symbol, Security.name).outerjoin(Security, Security.symbol == WatchItem.symbol)
                      .where(WatchItem.user_id == user.id).order_by(WatchItem.added_at))
    return [{"symbol": s, "name": n or ""} for s, n in rows]


MAX_WATCH = 100


@app.put("/api/watchlist/{raw}")
def watch_add(raw: str, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    sym = _canonical(raw)
    if not db.get(WatchItem, (user.id, sym)):
        n = db.scalar(select(func.count()).select_from(WatchItem).where(WatchItem.user_id == user.id))
        if n >= MAX_WATCH:
            raise HTTPException(400, f"自选最多 {MAX_WATCH} 只")
        market = symbols.parse(sym).market
        if (db.get(Security, sym) is None
                and db.scalar(select(Security.symbol).where(Security.market == market).limit(1))):
            raise HTTPException(404, "证券列表里没有这个代码")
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


def _watched(db: Session, user: User) -> list[str]:
    return list(db.scalars(select(WatchItem.symbol).where(WatchItem.user_id == user.id).order_by(WatchItem.added_at)))


@app.get("/api/watchlist/quotes")
def watchlist_quotes(user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    return market.quotes(db, _watched(db, user))


# ---------- market ----------
@app.get("/api/market/overview")
def market_overview(_: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    return market.overview(db)


@app.get("/api/market/movers")
def market_movers(limit: int = 10, scope: str = "watchlist", user: User = Depends(auth.current_user),
                  db: Session = Depends(get_session)):
    if scope != "watchlist":
        raise HTTPException(400, "scope 目前只支持 watchlist")
    gainers, losers = market.movers(market.quotes(db, _watched(db, user)), max(1, min(limit, 100)))
    return {"as_of": datetime.now().replace(microsecond=0).isoformat(), "scope": scope,
            "gainers": gainers, "losers": losers}


# ---------- dragon-tiger list ----------
def _lhb_row(d: Document, names: dict[str, str]) -> dict:
    x = d.extra or {}
    day = d.published_at.date().isoformat() if d.published_at else None
    code = (d.symbol or "").split(".")[0]
    url = d.url or (f"https://data.eastmoney.com/stock/lhb,{day},{code}.html" if day and code else None)
    return {"symbol": d.symbol, "name": x.get("name") or names.get(d.symbol or "", "") or None, "date": day,
            "reason": x.get("reason") or None, "close": x.get("收盘价"), "change_pct": x.get("涨跌幅"),
            "net_buy": x.get("龙虎榜净买额"), "buy": x.get("龙虎榜买入额"), "sell": x.get("龙虎榜卖出额"),
            "turnover_amount": x.get("龙虎榜成交额"), "url": url, "extra": x}


def _lhb_rows(db: Session, docs: list[Document]) -> list[dict]:
    syms = {d.symbol for d in docs if d.symbol}
    names = dict(db.execute(select(Security.symbol, Security.name).where(Security.symbol.in_(syms))).all())
    return [_lhb_row(d, names) for d in docs]


@app.get("/api/lhb/dates")
def lhb_dates(limit: int = 30, _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    days = db.scalars(select(func.date(Document.published_at)).where(Document.kind == "lhb",
                                                                     Document.published_at.is_not(None))
                      .distinct().order_by(func.date(Document.published_at).desc()).limit(max(1, min(limit, 365))))
    return [str(d)[:10] for d in days]


@app.get("/api/lhb")
def lhb(date: str | None = None, _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    if date is None:
        latest = lhb_dates(1, _, db)
        if not latest:
            return []
        date = latest[0]
    try:
        day = datetime.strptime(date, "%Y-%m-%d")
    except ValueError as e:
        raise HTTPException(400, "date 格式为 YYYY-MM-DD") from e
    docs = list(db.scalars(select(Document).where(Document.kind == "lhb", Document.published_at >= day,
                                                  Document.published_at < day + timedelta(days=1))
                           .order_by(Document.id)))
    rows = _lhb_rows(db, docs)
    rows.sort(key=lambda r: r["net_buy"] if r["net_buy"] is not None else float("-inf"), reverse=True)
    return rows


@app.get("/api/securities/{raw}/lhb")
def security_lhb(raw: str, limit: int = 20, _: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    sym = _canonical(raw)
    docs = list(db.scalars(select(Document).where(Document.kind == "lhb", Document.symbol == sym)
                           .order_by(Document.published_at.desc(), Document.id.desc()).limit(max(1, min(limit, 200)))))
    return _lhb_rows(db, docs)


# ---------- alerts & notifications ----------
class AlertIn(BaseModel):
    symbol: str
    kind: str
    threshold: float | None = None
    enabled: bool = True
    note: str = ""


class AlertPatch(BaseModel):
    symbol: str | None = None
    kind: str | None = None
    threshold: float | None = None
    enabled: bool | None = None
    note: str | None = None


def _alert_out(r: AlertRule) -> dict:
    return {"id": r.id, "symbol": r.symbol, "kind": r.kind, "threshold": r.threshold, "enabled": r.enabled,
            "note": r.note, "created_at": r.created_at.isoformat(),
            "last_triggered_at": r.last_triggered_at.isoformat() if r.last_triggered_at else None}


def _own_alert(db: Session, user: User, alert_id: int) -> AlertRule:
    r = db.get(AlertRule, alert_id)
    if r is None or r.user_id != user.id:
        raise HTTPException(404, "提醒不存在")
    return r


@app.get("/api/alerts")
def alert_list(user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    return [_alert_out(r) for r in db.scalars(select(AlertRule).where(AlertRule.user_id == user.id)
                                               .order_by(AlertRule.id.desc()))]


@app.post("/api/alerts")
def alert_create(body: AlertIn, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    sym = _canonical(body.symbol)
    threshold = None if body.kind in alerts.NO_THRESHOLD_KINDS else body.threshold
    err = alerts.validate(body.kind, threshold)
    if err:
        raise HTTPException(400, err)
    r = AlertRule(user_id=user.id, symbol=sym, kind=body.kind, threshold=threshold, enabled=body.enabled,
                  note=body.note.strip()[:200], last_doc_id=alerts.max_doc_id(db))
    db.add(r)
    db.commit()
    return _alert_out(r)


@app.patch("/api/alerts/{alert_id}")
def alert_update(alert_id: int, body: AlertPatch, user: User = Depends(auth.current_user),
                 db: Session = Depends(get_session)):
    r = _own_alert(db, user, alert_id)
    sent = body.model_fields_set
    kind = body.kind if "kind" in sent and body.kind else r.kind
    threshold = body.threshold if "threshold" in sent else r.threshold
    if kind in alerts.NO_THRESHOLD_KINDS:
        threshold = None
    err = alerts.validate(kind, threshold)
    if err:
        raise HTTPException(400, err)
    sym = _canonical(body.symbol) if "symbol" in sent and body.symbol else r.symbol
    if (sym, kind, threshold) != (r.symbol, r.kind, r.threshold):
        r.last_trade_date = None  # a changed condition may fire again today
        if kind == "new_announcement" and (sym != r.symbol or r.kind != kind):
            r.last_doc_id = alerts.max_doc_id(db)
    r.symbol, r.kind, r.threshold = sym, kind, threshold
    if "enabled" in sent and body.enabled is not None:
        if body.enabled and not r.enabled and kind == "new_announcement":
            r.last_doc_id = alerts.max_doc_id(db)  # don't replay what arrived while it was off
        r.enabled = body.enabled
    if "note" in sent and body.note is not None:
        r.note = body.note.strip()[:200]
    db.commit()
    return _alert_out(r)


@app.delete("/api/alerts/{alert_id}")
def alert_delete(alert_id: int, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    db.delete(_own_alert(db, user, alert_id))
    db.commit()
    return {"ok": True}


class ReadIn(BaseModel):
    ids: list[int] = []
    all: bool = False


@app.get("/api/notifications")
def notification_list(unread_only: bool = False, limit: int = 50, user: User = Depends(auth.current_user),
                      db: Session = Depends(get_session)):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.read.is_(False))
    rows = db.scalars(stmt.order_by(Notification.id.desc()).limit(max(1, min(limit, 500))))
    return [{"id": n.id, "alert_id": n.alert_id, "symbol": n.symbol, "title": n.title, "body": n.body,
             "created_at": n.created_at.isoformat(), "read": n.read} for n in rows]


@app.get("/api/notifications/unread_count")
def notification_unread(user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    return {"count": db.scalar(select(func.count()).select_from(Notification)
                               .where(Notification.user_id == user.id, Notification.read.is_(False)))}


@app.post("/api/notifications/read")
def notification_mark_read(body: ReadIn, user: User = Depends(auth.current_user), db: Session = Depends(get_session)):
    if not body.all and not body.ids:
        raise HTTPException(400, "需要 ids 或 all:true")
    stmt = update(Notification).where(Notification.user_id == user.id, Notification.read.is_(False))
    if not body.all:
        stmt = stmt.where(Notification.id.in_(body.ids))
    n = db.execute(stmt.values(read=True)).rowcount
    db.commit()
    return {"updated": n}


app.include_router(account_router)  # before the SPA catch-all below, which would swallow /pair and /download


# ---------- frontend (built SPA) ----------
def spa_file(web: Path, path: str) -> Path:
    """A real file inside dist (PWA manifest, icons, ...) if the path names one, else index.html."""
    root = web.resolve()
    f = (root / path).resolve()
    return f if path and f.is_file() and f.is_relative_to(root) else web / "index.html"


_web = Path(__file__).resolve().parents[3] / "web" / "dist"
if _web.is_dir():
    app.mount("/assets", StaticFiles(directory=_web / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        f = spa_file(_web, path)
        return FileResponse(f, media_type="application/manifest+json" if f.suffix == ".webmanifest" else None)
