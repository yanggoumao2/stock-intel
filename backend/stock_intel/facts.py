"""Program-computed fact cards for the structured brief (v3): relative to the market, volume band, 60-day range,
and data freshness. Pure functions over bar lists so the thresholds are easy to test.

Thresholds are conventions agreed in the 2026-12-11 team discussion, not statistical findings. They describe the
present only and say nothing about future prices.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from . import texts
from .market import INDICES

BENCHMARK = {"CN": "sh000300", "HK": "HSI", "US": ".INX"}  # keys of market.INDICES
REL_PP = 5.0  # excess return (percentage points) beyond which a stock is "stronger/weaker than the market"
VOL_EDGES = ((0.5, "very_low"), (0.7, "low"), (1.3, "normal"), (2.0, "high"))  # below edge -> band; else very_high
NARROW_WIDTH_PCT = 10.0
N_REL, N_VOL, N_RANGE = 20, 20, 60
STALE_WEEKDAYS = 4  # even when the benchmark is stale too (e.g. the whole uplink was down), flag this many weekdays

# local (Asia/Shanghai) time after which today's daily bar should exist, per region
CLOSE_READY = {"CN": time(15, 30), "HK": time(16, 30)}
US_READY = time(6, 0)  # US session of day D ends ~05:00 Beijing on D+1


@dataclass
class BarLite:
    """Minimal bar view (tests build these directly; models.Bar has the same attributes)."""
    ts: datetime
    high: float
    low: float
    close: float
    volume: float | None


def benchmark_of(region: str) -> tuple[str, str] | None:
    key = BENCHMARK.get(region)
    ix = next((i for i in INDICES if i.key == key), None)
    return (ix.bar_symbol, ix.name) if ix else None


def _fmt_pct(v: float) -> str:
    return f"{abs(v):.1f}"


def _dir(v: float) -> str:
    return "涨了" if v > 0 else ("跌了" if v < 0 else "持平")


# ---------------- relative to the market ----------------
def close_on_or_before(bars, day: date) -> float | None:
    out = None
    for b in bars:  # ascending
        if b.ts.date() <= day:
            out = b.close
        else:
            break
    return out


def rel_band(excess_pp: float) -> str:
    if excess_pp > REL_PP:
        return "strong"
    if excess_pp < -REL_PP:
        return "weak"
    return "similar"


def rel_fact(bars, bench_bars, bench_name: str) -> dict | None:
    """Stock vs benchmark over the stock's last N_REL trading days, benchmark aligned on the same dates."""
    if len(bars) <= N_REL or not bench_bars:
        return None
    start, end = bars[-1 - N_REL], bars[-1]
    b0, b1 = close_on_or_before(bench_bars, start.ts.date()), close_on_or_before(bench_bars, end.ts.date())
    if not b0 or not b1 or not start.close:
        return None
    s_ret = (end.close / start.close - 1) * 100
    b_ret = (b1 / b0 - 1) * 100
    excess = round(s_ret - b_ret, 2)
    band = rel_band(excess)
    text = texts.REL_TEXT.format(stock_dir=_dir(s_ret), stock_abs=_fmt_pct(s_ret), bench=bench_name,
                                 bench_dir=_dir(b_ret), bench_abs=_fmt_pct(b_ret), band=texts.REL_BAND[band])
    return {"key": "rel_20d", "text": text, "value": excess, "band": band, "term": texts.TERM["rel_20d"],
            "detail": texts.REL_DETAIL.format(bench=bench_name),
            "stock_pct": round(s_ret, 2), "bench_pct": round(b_ret, 2)}


# ---------------- volume ----------------
def vol_band(ratio: float) -> str:
    for edge, band in VOL_EDGES:
        if ratio < edge:
            return band
    return "very_high"


def volume_fact(bars) -> dict | None:
    if len(bars) < 2 or not bars[-1].volume:
        return None
    prev = [b.volume for b in bars[-1 - N_VOL:-1] if b.volume]
    if not prev:
        return None
    ratio = round(bars[-1].volume / (sum(prev) / len(prev)), 2)
    band = vol_band(ratio)
    return {"key": "volume", "text": texts.VOL_TEXT.format(ratio=f"{ratio:.1f}", band=texts.VOL_BAND[band]),
            "value": ratio, "band": band, "term": texts.TERM["volume"], "detail": texts.VOL_DETAIL}


# ---------------- 60-day range ----------------
def range_fact(bars) -> dict | None:
    if len(bars) < 2:
        return None
    window = bars[-N_RANGE:]
    hi, lo, last = max(b.high for b in window), min(b.low for b in window), bars[-1].close
    if lo <= 0:
        return None
    width = (hi / lo - 1) * 100
    base = {"key": "range_60d", "term": texts.TERM["range_60d"], "detail": texts.RANGE_DETAIL,
            "low": round(lo, 2), "high": round(hi, 2)}
    if width < NARROW_WIDTH_PCT:
        return base | {"text": texts.RANGE_NARROW_TEXT.format(width=f"{width:.1f}"), "value": None, "band": "narrow"}
    pos = round((last - lo) / (hi - lo), 4)
    return base | {"text": texts.RANGE_TEXT.format(pos=round(pos * 100)), "value": pos, "band": "normal"}


def levels(bars) -> list[dict]:
    if len(bars) < 2:
        return []
    window = bars[-N_RANGE:]
    # 2 decimals so the fact card, the level and the prefilled alert show the same number
    return [{"label": texts.LEVEL_LOW, "price": round(min(b.low for b in window), 2), "alert_kind": "price_below"},
            {"label": texts.LEVEL_HIGH, "price": round(max(b.high for b in window), 2), "alert_kind": "price_above"}]


# ---------------- freshness ----------------
def _prev_weekday(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def expected_by_weekday(region: str, now: datetime) -> date:
    """Latest session whose daily bar should exist by `now` (Beijing time), ignoring holidays."""
    if region == "US":
        d = now.date() - timedelta(days=1) if now.time() >= US_READY else now.date() - timedelta(days=2)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        return d
    d = now.date()
    if d.weekday() < 5 and now.time() >= CLOSE_READY.get(region, CLOSE_READY["CN"]):
        return d
    return _prev_weekday(d) if d.weekday() < 5 else _prev_weekday(d + timedelta(days=1))


def weekdays_between(a: date, b: date) -> int:
    """Number of weekdays in (a, b]."""
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        n += d.weekday() < 5
    return n


def freshness(as_of: date | None, bench_dates: list[date], region: str, now: datetime) -> dict:
    """Use the benchmark index as the trading calendar (handles holidays); fall back to weekdays.

    stale if the benchmark has sessions after `as_of`, or if `as_of` is STALE_WEEKDAYS+ weekdays behind the
    weekday calendar (catches the case where the uplink was down and the index is stale too).
    """
    wk = expected_by_weekday(region, now)
    if as_of is None:
        return {"as_of": None, "expected_as_of": wk.isoformat(), "stale": True, "lag": None}
    later = sorted(d for d in bench_dates if as_of < d <= wk)
    expected = later[-1] if later else as_of
    lag = len(later)
    if weekdays_between(as_of, wk) >= STALE_WEEKDAYS:
        expected, lag = wk, max(lag, weekdays_between(as_of, wk))
    if not bench_dates:  # no calendar at all: weekdays only
        expected, lag = (wk, weekdays_between(as_of, wk)) if wk > as_of else (as_of, 0)
    return {"as_of": as_of.isoformat(), "expected_as_of": expected.isoformat(), "stale": lag >= 1, "lag": lag}
