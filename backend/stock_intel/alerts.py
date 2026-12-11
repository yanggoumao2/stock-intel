"""Alert rules and their evaluation (run by the worker after quote and announcement fetches)."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import market, texts
from .db import localnow
from .models import AlertRule, Document, Notification, Security

PRICE_KINDS = ("price_above", "price_below", "change_pct_above", "change_pct_below")
KINDS = PRICE_KINDS + ("new_announcement",)
DOC_KINDS = ("announcement", "filing")  # CN announcements, US SEC filings



def validate(kind: str, threshold: float | None) -> str | None:
    """Return an error message, or None if the combination is valid."""
    if kind not in KINDS:
        return f"kind 必须是 {', '.join(KINDS)} 之一"
    if kind in PRICE_KINDS and threshold is None:
        return "价格类提醒需要 threshold"
    if kind in ("price_above", "price_below") and threshold is not None and threshold <= 0:
        return "价格阈值必须大于 0"
    return None


def max_doc_id(db: Session) -> int:
    return db.scalar(select(func.max(Document.id))) or 0


def _hit(kind: str, threshold: float, q: dict) -> bool:
    if kind == "price_above":
        return q["last"] is not None and q["last"] >= threshold
    if kind == "price_below":
        return q["last"] is not None and q["last"] <= threshold
    if q["change_pct"] is None:
        return False
    if kind == "change_pct_above":
        return q["change_pct"] >= threshold
    return q["change_pct"] <= threshold  # change_pct_below, e.g. threshold -5 means "down 5% or more"


def _fmt(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".")


def alert_title(r: AlertRule, q: dict, who: str) -> str:
    th, chg = r.threshold, q["change_pct"]
    if r.kind == "price_above":
        return texts.ALERT_PRICE_ABOVE.format(who=who, last=_fmt(q["last"]), threshold=_fmt(th))
    if r.kind == "price_below":
        return texts.ALERT_PRICE_BELOW.format(who=who, last=_fmt(q["last"]), threshold=_fmt(th))
    if r.kind == "change_pct_above":
        return texts.ALERT_UP.format(who=who, chg=f"{chg:.2f}", threshold=_fmt(th))
    if th > 0:  # legacy change_pct_below rule with a positive number (see texts.ALERT_LEGACY_BELOW)
        move = f"涨了 {chg:.2f}%" if chg > 0 else (f"跌了 {abs(chg):.2f}%" if chg < 0 else "没涨没跌")
        return texts.ALERT_LEGACY_BELOW.format(who=who, move=move, threshold=_fmt(th))
    return texts.ALERT_DOWN.format(who=who, chg=f"{abs(chg):.2f}", threshold=_fmt(abs(th)))


def alert_body(r: AlertRule, q: dict) -> str:
    pct = f"{q['change_pct']:+.2f}%" if q["change_pct"] is not None else "涨跌幅未知"
    body = texts.ALERT_BODY.format(last=_fmt(q["last"]), pct=pct, ts=q["ts"])
    return body + (f"。备注：{r.note}" if r.note else "")


def evaluate_prices(db: Session) -> int:
    """Fire enabled price rules whose condition holds on the latest quote. A rule fires at most once per
    trading date of the quote (last_trade_date), so re-running on unchanged data never repeats it."""
    rules = list(db.scalars(select(AlertRule).where(AlertRule.enabled.is_(True), AlertRule.kind.in_(PRICE_KINDS))))
    if not rules:
        return 0
    quotes = {q["symbol"]: q for q in market.quotes(db, sorted({r.symbol for r in rules}))}
    n = 0
    for r in rules:
        q = quotes[r.symbol]
        if q["date"] is None or r.threshold is None or r.last_trade_date == q["date"]:
            continue
        if not _hit(r.kind, r.threshold, q):
            continue
        who = f"{q['name']} {r.symbol}".strip()
        db.add(Notification(user_id=r.user_id, alert_id=r.id, symbol=r.symbol, title=alert_title(r, q, who),
                            body=alert_body(r, q)))
        r.last_triggered_at = localnow()
        r.last_trade_date = q["date"]
        n += 1
    db.commit()
    return n


def evaluate_announcements(db: Session) -> int:
    """One notification per announcement/filing stored after the rule was created (document id above the
    rule's watermark) and published no earlier than the rule's creation day, so history backfills stay quiet."""
    rules = list(db.scalars(select(AlertRule).where(AlertRule.enabled.is_(True),
                                                    AlertRule.kind == "new_announcement")))
    n = 0
    for r in rules:
        docs = list(db.scalars(select(Document).where(Document.symbol == r.symbol, Document.kind.in_(DOC_KINDS),
                                                      Document.id > r.last_doc_id).order_by(Document.id)))
        if not docs:
            continue
        name = db.scalar(select(Security.name).where(Security.symbol == r.symbol)) or ""
        day0 = r.created_at.replace(hour=0, minute=0, second=0, microsecond=0)
        for d in docs:
            if d.published_at is None or d.published_at < day0:
                continue
            db.add(Notification(user_id=r.user_id, alert_id=r.id, symbol=r.symbol,
                                title=f"{name} {r.symbol} 新公告".strip(),
                                body=f"{d.title}" + (f"\n{d.url}" if d.url else "")))
            r.last_triggered_at = localnow()
            n += 1
        r.last_doc_id = docs[-1].id
    db.commit()
    return n
