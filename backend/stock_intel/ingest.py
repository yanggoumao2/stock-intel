"""Write normalised records into the database (idempotent upserts)."""
import hashlib
import re
from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Bar, Document, Fundamental, Security
from .sources.base import BarRec, DocRec, SecRec


def _insert(db: Session, model):
    name = db.get_bind().dialect.name
    if name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    elif name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:  # pragma: no cover
        raise RuntimeError(f"unsupported dialect {name}")
    return insert(model)


def _chunks(rows: list[dict], n: int = 500):
    for i in range(0, len(rows), n):
        yield rows[i:i + n]


def upsert_securities(db: Session, recs: Iterable[SecRec], ciks: dict[str, int] | None = None) -> int:
    rows = [{"symbol": r.symbol, "market": r.market, "name": r.name, "currency": r.currency,
             "cik": (ciks or {}).get(r.symbol)} for r in recs]
    for part in _chunks(rows):
        stmt = _insert(db, Security).values(part)
        update = {"name": stmt.excluded.name, "currency": stmt.excluded.currency}
        if ciks:
            update["cik"] = stmt.excluded.cik
        db.execute(stmt.on_conflict_do_update(index_elements=["symbol"], set_=update))
    db.commit()
    return len(rows)


def upsert_bars(db: Session, recs: Iterable[BarRec], source: str) -> int:
    rows = [{"symbol": b.symbol, "freq": b.freq, "ts": b.ts, "open": b.open, "high": b.high, "low": b.low,
             "close": b.close, "volume": b.volume, "amount": b.amount, "source": source} for b in recs]
    for part in _chunks(rows):
        stmt = _insert(db, Bar).values(part)
        db.execute(stmt.on_conflict_do_update(
            index_elements=["symbol", "freq", "ts"],
            set_={k: getattr(stmt.excluded, k) for k in ("open", "high", "low", "close", "volume", "amount", "source")}))
    db.commit()
    return len(rows)


_PREFIX = re.compile(r"^[^:：]{1,12}[:：]")


def _norm_title(t: str) -> str:
    """Eastmoney prefixes announcement titles with "公司名:"; CNINFO does not. Strip it and all whitespace."""
    return re.sub(r"\s+", "", _PREFIX.sub("", t.strip(), count=1))


def dedup_key(d: DocRec) -> str:
    when = d.published_at.isoformat() if d.published_at else ""
    if d.kind == "announcement":  # same filing arrives from Eastmoney and CNINFO: ignore the source
        when = d.published_at.date().isoformat() if d.published_at else ""
        raw = "|".join(["announcement", d.symbol or "", _norm_title(d.title), when])
    else:
        raw = "|".join([d.source, d.symbol or "", d.kind, d.title.strip(), when])
    return hashlib.sha256(raw.encode()).hexdigest()


def insert_documents(db: Session, recs: Iterable[DocRec]) -> int:
    """Insert new documents, ignoring ones already stored. Returns number of new rows."""
    rows, seen = [], set()
    for d in recs:
        k = dedup_key(d)
        if k in seen:
            continue
        seen.add(k)
        rows.append({"dedup_key": k, "symbol": d.symbol, "kind": d.kind, "source": d.source, "title": d.title,
                     "url": d.url, "published_at": d.published_at, "extra": d.extra})
    before = db.scalar(select(func.count()).select_from(Document))
    for part in _chunks(rows):
        db.execute(_insert(db, Document).values(part).on_conflict_do_nothing(index_elements=["dedup_key"]))
    db.commit()
    return db.scalar(select(func.count()).select_from(Document)) - before


def last_bar_ts(db: Session, symbol: str, freq: str):
    return db.scalar(select(func.max(Bar.ts)).where(Bar.symbol == symbol, Bar.freq == freq))


def upsert_fundamentals(db: Session, recs) -> int:
    rows = [{"symbol": r.symbol, "period_end": r.period_end, "span": r.span, "metric": r.metric,
             "value": r.value, "unit": r.unit, "source": r.source} for r in recs]
    for part in _chunks(rows):
        stmt = _insert(db, Fundamental).values(part)
        db.execute(stmt.on_conflict_do_update(
            index_elements=["symbol", "period_end", "span", "metric"],
            set_={"value": stmt.excluded.value, "unit": stmt.excluded.unit, "source": stmt.excluded.source}))
    db.commit()
    return len(rows)
