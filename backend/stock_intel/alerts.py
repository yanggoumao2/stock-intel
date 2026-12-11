"""Alert rules and their evaluation (run by the worker after quote and announcement fetches)."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import market
from .db import localnow
from .models import AlertRule, Document, Notification, Security

PRICE_KINDS = ("price_above", "price_below", "change_pct_above", "change_pct_below")
KINDS = PRICE_KINDS + ("new_announcement",)
DOC_KINDS = ("announcement", "filing")  # CN announcements, US SEC filings

_LABEL = {"price_above": "价格突破", "price_below": "价格跌破", "change_pct_above": "涨幅达到",
          "change_pct_below": "跌幅达到"}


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
        pct = f"{q['change_pct']:+.2f}%" if q["change_pct"] is not None else "涨跌幅未知"
        unit = "%" if r.kind.startswith("change_pct") else ""
        body = f"最新价 {_fmt(q['last'])}（{pct}），行情时间 {q['ts']}"
        if r.note:
            body += f"。备注：{r.note}"
        db.add(Notification(user_id=r.user_id, alert_id=r.id, symbol=r.symbol,
                            title=f"{who} {_LABEL[r.kind]} {_fmt(r.threshold)}{unit}", body=body))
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
