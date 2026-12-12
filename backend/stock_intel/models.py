from datetime import date as Date
from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, localnow, utcnow


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Invite(Base):
    __tablename__ = "invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)  # sha256 of the code; plain code never stored
    note: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime]
    used_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    used_at: Mapped[datetime | None]


class AuthSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime]


class Security(Base):
    __tablename__ = "securities"
    symbol: Mapped[str] = mapped_column(String(24), primary_key=True)  # canonical CODE.MARKET
    market: Mapped[str] = mapped_column(String(4))
    name: Mapped[str] = mapped_column(String(120), default="")
    currency: Mapped[str] = mapped_column(String(8), default="")
    cik: Mapped[int | None] = mapped_column(Integer)  # SEC company id, US only
    __table_args__ = (Index("ix_securities_name", "name"),)


class Bar(Base):
    """OHLCV bar. ts is the bar's date/time in the exchange's local time (naive)."""

    __tablename__ = "bars"
    symbol: Mapped[str] = mapped_column(String(24), primary_key=True)
    freq: Mapped[str] = mapped_column(String(4), primary_key=True)  # 1d / 5m
    ts: Mapped[datetime] = mapped_column(primary_key=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(32), default="")


class Document(Base):
    """Announcement, filing, news item or research-report summary. Stores metadata + link, not full text."""

    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    dedup_key: Mapped[str] = mapped_column(String(64), unique=True)  # sha256(source|symbol|kind|title|published_at)
    symbol: Mapped[str | None] = mapped_column(String(24), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # announcement / filing / news / research
    source: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime | None] = mapped_column(index=True)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    fetched_at: Mapped[datetime] = mapped_column(default=localnow)
    __table_args__ = (Index("ix_documents_kind_time", "kind", "published_at"),)


class WatchItem(Base):
    __tablename__ = "watchlist"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(24), primary_key=True)
    added_at: Mapped[datetime] = mapped_column(default=utcnow)


class FetchLog(Base):
    """One row per fetch job run, so source failures and rate limits are visible."""

    __tablename__ = "fetch_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    job: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(default=localnow)
    seconds: Mapped[float] = mapped_column(Float, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    rows: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")


class Fundamental(Base):
    """Financial statement value; see sources/fundamentals.py for span and metric meanings."""

    __tablename__ = "fundamentals"
    symbol: Mapped[str] = mapped_column(String(24), primary_key=True)
    period_end: Mapped[datetime] = mapped_column(primary_key=True)
    span: Mapped[str] = mapped_column(String(4), primary_key=True)
    metric: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(16), default="")
    source: Mapped[str] = mapped_column(String(32), default="")


class AlertRule(Base):
    """Per-user price / announcement alert. See alerts.py for when each kind fires."""

    __tablename__ = "alert_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    symbol: Mapped[str] = mapped_column(String(24), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    threshold: Mapped[float | None] = mapped_column(Float)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=localnow)
    last_triggered_at: Mapped[datetime | None]
    # internal: trading date of the quote that last fired a price rule (once per trading day, also for US
    # whose trading date lags Beijing time), and the newest document id already considered for announcements
    last_trade_date: Mapped[str | None] = mapped_column(String(10))
    last_doc_id: Mapped[int] = mapped_column(Integer, default=0)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("alert_rules.id", ondelete="SET NULL"))
    symbol: Mapped[str] = mapped_column(String(24), default="")
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=localnow)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (Index("ix_notifications_user_read", "user_id", "read"),)


# ---------- devices, phone pairing, disabled accounts (v4) ----------
# New tables only: the app has no migrations (create_all), so columns cannot be added to old tables.
class LoginDevice(Base):
    """Readable facts about one login session, so people can see and sign out their devices."""
    __tablename__ = "login_devices"
    id: Mapped[int] = mapped_column(primary_key=True)  # public id; the session token hash is never exposed
    token_hash: Mapped[str] = mapped_column(ForeignKey("sessions.token_hash", ondelete="CASCADE"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12), default="web")  # web | android | desktop
    name: Mapped[str] = mapped_column(String(80), default="")
    via: Mapped[str] = mapped_column(String(12), default="password")  # password | register | pair | unknown
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_ip: Mapped[str] = mapped_column(String(64), default="")


class PairCode(Base):
    """One-time phone login code shown as a QR code on a signed-in computer (only its hash is stored)."""
    __tablename__ = "pair_codes"
    id: Mapped[int] = mapped_column(primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    used_token_hash: Mapped[str | None] = mapped_column(String(64))
    used_device: Mapped[str] = mapped_column(String(80), default="")
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class DisabledUser(Base):
    """An account an admin has switched off: it cannot log in, and its sessions were deleted."""
    __tablename__ = "disabled_users"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    disabled_at: Mapped[datetime] = mapped_column(default=utcnow)
    disabled_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


# ---------- rules phase 1 (2026-12-12): closing-half-hour flow and market-wide daily bars ----------
class TailFlow(Base):
    """One A-share's active buying/selling in the closing half hour of one session.

    method "bill": Sina trade list, U/D side per row (rows merge a few seconds of trades); the closing call
    auction (from 14:57) is excluded from buy/sell/total and kept in auction_amt. Amounts in CNY.
    """
    __tablename__ = "tail_flow"
    symbol: Mapped[str] = mapped_column(String(24), primary_key=True)
    date: Mapped[Date] = mapped_column(primary_key=True)
    window: Mapped[str] = mapped_column(String(16), primary_key=True)  # e.g. 14:30-14:57
    buy_amt: Mapped[float] = mapped_column(Float, default=0)
    sell_amt: Mapped[float] = mapped_column(Float, default=0)
    total_amt: Mapped[float] = mapped_column(Float, default=0)
    big_buy_amt: Mapped[float] = mapped_column(Float, default=0)
    big_sell_amt: Mapped[float] = mapped_column(Float, default=0)
    auction_amt: Mapped[float] = mapped_column(Float, default=0)
    big_threshold: Mapped[float] = mapped_column(Float, default=200000)
    ticks: Mapped[int] = mapped_column(Integer, default=0)
    method: Mapped[str] = mapped_column(String(16), default="bill")
    source: Mapped[str] = mapped_column(String(32), default="sina_bill")
    fetched_at: Mapped[datetime] = mapped_column(default=localnow)


class MarketBar1d(Base):
    """Market-wide front-adjusted daily bars from Tencent (screening and the offline backtest only).

    Kept apart from `bars` (Sina, watched symbols) so two adjustment methods never mix in one series.
    volume in shares, amount in CNY, turnover in % of float shares.
    """
    __tablename__ = "market_bars_1d"
    symbol: Mapped[str] = mapped_column(String(24), primary_key=True)
    ts: Mapped[datetime] = mapped_column(primary_key=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    turnover: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(32), default="tencent")
