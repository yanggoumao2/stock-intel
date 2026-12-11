"""Shared types and polite rate limiting for all data-source adapters."""
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class BarRec:
    symbol: str
    freq: str
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float | None = None
    amount: float | None = None


@dataclass
class DocRec:
    symbol: str | None
    kind: str  # announcement / filing / news / research / flash
    source: str
    title: str
    url: str = ""
    published_at: datetime | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class SecRec:
    symbol: str
    market: str
    name: str
    currency: str = ""


class RateLimiter:
    """Minimum interval between calls to the same upstream host family (thread-safe)."""

    def __init__(self, min_interval: dict[str, float], default: float = 1.0):
        self._min = min_interval
        self._default = default
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, key: str) -> None:
        with self._lock:
            gap = self._min.get(key, self._default)
            now = time.monotonic()
            sleep = self._last.get(key, 0) + gap - now
            self._last[key] = max(now, self._last.get(key, 0) + gap)
        if sleep > 0:
            time.sleep(sleep)


# Conservative defaults. Eastmoney push2 (quotes) rate-limited us on 2026-12-10, so quotes come from Sina.
LIMITER = RateLimiter({"sina": 1.5, "eastmoney": 2.0, "cninfo": 2.0, "cls": 2.0, "sec": 0.2})


def fnum(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f  # NaN -> None
