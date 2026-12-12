"""Tencent (gtimg) front-adjusted daily bars with turnover, for the market-wide table `market_bars_1d`.

Endpoint (the one akshare's stock_zh_a_hist_tx uses, checked against the akshare 1.20.76 source):
  https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param=sz000001,day,START,END,640,qfq
Reply: `kline_dayqfqYYYY={json}`; json.data[code] holds "qfqday" (front-adjusted) or "day" (returned instead
when the stock never needed adjusting, e.g. sh688981 on 2026-12-12). Each row:
  [date, open, close, high, low, volume, {}, turnover %, amount (10k CNY), ...]
One request returns at most the LAST 640 bars of the window; we ask for two calendar years at a time (~490
sessions). Volume is in lots of 100 shares, except STAR Market (sh688/sh689), which is in shares.

Live checks 2026-12-12 (Windows proxy, one request each): sh600519, sz300750, sh688981, and the delisted
sh600747 (last bar 2019-12-06), sz000418 (2019-05-07), sh601268 (2014-04-28) all returned 640 bars. A delisted
stock only answers for windows that reach back into its trading life, so the backfill needs its delist year.

The workstation's quotes stay on Sina (`bars` table); this table is for screening and the offline backtest only,
so the two adjustment methods never mix in one series.
"""
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from .. import symbols
from .base import RateLimiter, fnum

URL = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
MAX_BARS = 640
YEARS_PER_REQUEST = 2
# Its own limiter: a market-wide backfill must not eat into the Sina budget of the live jobs.
LIMITER = RateLimiter({"tencent": 2.5})


@dataclass
class MarketBarRec:
    symbol: str
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float | None  # shares
    amount: float | None  # CNY
    turnover: float | None  # % of float shares


def tx_code(symbol: str) -> str:
    sym = symbols.parse(symbol)
    if sym.region != "CN":
        raise ValueError(f"Tencent daily bars are A-share only: {symbol}")
    return sym.market.lower() + sym.code


def volume_multiplier(code: str) -> int:
    return 1 if code.startswith(("sh688", "sh689")) else 100


def parse_kline(text: str, code: str, symbol: str) -> tuple[list[MarketBarRec], str]:
    """Reply text -> (bars sorted by date, key used: 'qfqday' | 'day' | '')."""
    start = text.find("={")
    payload = json.loads(text[start + 1:] if start >= 0 else text)
    node = (payload.get("data") or {}).get(code)
    if not isinstance(node, dict):
        return [], ""
    key = "qfqday" if node.get("qfqday") else ("day" if node.get("day") else "")
    mult = volume_multiplier(code)
    out: dict[datetime, MarketBarRec] = {}
    for row in node.get(key, []) if key else []:
        if not isinstance(row, list) or len(row) < 6:
            continue
        try:
            ts = datetime.strptime(str(row[0]), "%Y-%m-%d")
        except ValueError:
            continue
        o, c, h, l = (fnum(v) for v in row[1:5])
        if None in (o, c, h, l):
            continue
        vol = fnum(row[5])
        turnover = fnum(row[7]) if len(row) > 7 else None
        amount = fnum(row[8]) if len(row) > 8 else None
        out[ts] = MarketBarRec(symbol, ts, o, h, l, c, vol * mult if vol is not None else None,
                               amount * 10000 if amount is not None else None, turnover)
    return [out[k] for k in sorted(out)], key


def _http_get(url: str, params: dict) -> str:
    import requests  # proxies come from HTTP(S)_PROXY, which the worker sets

    r = requests.get(url, params=params, timeout=20,
                     headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
    r.raise_for_status()
    return r.text


def fetch_window(code: str, first_year: int, last_year: int, get: Callable[[str, dict], str] | None = None) -> str:
    LIMITER.wait("tencent")
    params = {"_var": f"kline_dayqfq{first_year}",
              "param": f"{code},day,{first_year}-01-01,{last_year}-12-31,{MAX_BARS},qfq", "r": "0.5"}
    return (get or _http_get)(URL, params)


def fetch_daily(symbol: str, start: date, end: date | None = None,
                get: Callable[[str, dict], str] | None = None) -> list[MarketBarRec]:
    """Front-adjusted daily bars between start and end (inclusive), two calendar years per request."""
    end = end or date.today()
    code = tx_code(symbol)
    bars: dict[datetime, MarketBarRec] = {}
    for y in range(start.year, end.year + 1, YEARS_PER_REQUEST):
        got, _ = parse_kline(fetch_window(code, y, min(y + YEARS_PER_REQUEST - 1, end.year), get), code, symbol)
        for b in got:
            bars[b.ts] = b
    lo, hi = datetime.combine(start, datetime.min.time()), datetime.combine(end, datetime.min.time())
    return [bars[k] for k in sorted(bars) if lo <= k <= hi]
