"""Sina trade list (CN_Bill) -> the closing half hour's active buying and selling of one A-share.

Endpoint (akshare stock_intraday_sina, akshare 1.20.76 source):
  https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_Bill.GetBillList
  ?symbol=sz000001&num=1000&page=1&sort=ticktime&asc=0&volume=0&amount=0&type=0&day=YYYY-MM-DD
Rows, newest first: {ticktime "14:56:42", price, volume (shares), prev_price, kind}; kind U = trade at the ask
(active buy), D = at the bid (active sell), E = neither. Rows are a few seconds apart (sh600519 2026-12-11: 60 rows
cover 14:54:01-15:00:01), so one row may merge several trades: the "big trade" split below is by row amount, not
by real order size. num=1000 worked on 2026-12-12 and reached back to ~14:07 for sz300750 and sh688981; the
previous session's list was still served the next day.

The closing call auction (14:57-15:00 in Shanghai and Shenzhen) has no active side, but Sina still labels its
single big print U or D (sz300750 2026-12-11: one D row of 790k shares at 15:00:00, nothing between 14:57:00 and
15:00:00). Rows after 14:57:00 are therefore kept out of the buy/sell sums and reported as auction_amt; the row
stamped 14:57:00 itself is a snapshot of the preceding seconds of continuous trading and counts normally.
"""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from .. import symbols
from .base import RateLimiter, fnum

URL = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_Bill.GetBillList"
WINDOW_START = "14:30:00"
AUCTION_AFTER = "14:57:00"  # a row stamped 14:57:00 still reports the last seconds of continuous trading
WINDOW_LABEL = "14:30-14:57"
BIG_THRESHOLD = 200_000.0  # CNY per row
PAGE_SIZE = 1000
MAX_PAGES = 10
# Separate from the shared Sina limiter on purpose: the tail job runs after the close, and its pacing is
# tuned on its own. It is still the same Sina egress, so keep it slow.
LIMITER = RateLimiter({"sina_bill": 2.0})


@dataclass
class Tick:
    time: str  # HH:MM:SS
    price: float
    volume: float
    kind: str  # U / D / E

    @property
    def amount(self) -> float:
        return self.price * self.volume


@dataclass
class TailRec:
    symbol: str
    date: date
    window: str
    buy_amt: float
    sell_amt: float
    total_amt: float  # every trade in the window except the closing auction, including kind E
    big_buy_amt: float
    big_sell_amt: float
    auction_amt: float
    ticks: int


def sina_symbol(symbol: str) -> str:
    sym = symbols.parse(symbol)
    if sym.region != "CN":
        raise ValueError(f"Sina trade list is A-share only: {symbol}")
    return sym.market.lower() + sym.code


def parse_ticks(rows) -> list[Tick]:
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        t = str(r.get("ticktime") or "")
        p, v = fnum(r.get("price")), fnum(r.get("volume"))
        if len(t) != 8 or p is None or v is None or p <= 0 or v <= 0:
            continue
        out.append(Tick(t, p, v, str(r.get("kind") or "E").upper()))
    return out


def aggregate(ticks: list[Tick], symbol: str, day: date, big: float = BIG_THRESHOLD) -> TailRec | None:
    """None when no trade fell in 14:30-15:00 (holiday, suspension, or the list was not served)."""
    rec = TailRec(symbol, day, WINDOW_LABEL, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)
    seen = False
    for t in ticks:
        if t.time < WINDOW_START or t.time > "15:00:59":
            continue
        seen = True
        if t.time > AUCTION_AFTER:
            rec.auction_amt += t.amount
            continue
        a = t.amount
        rec.ticks += 1
        rec.total_amt += a
        if t.kind == "U":
            rec.buy_amt += a
            rec.big_buy_amt += a if a >= big else 0.0
        elif t.kind == "D":
            rec.sell_amt += a
            rec.big_sell_amt += a if a >= big else 0.0
    return rec if seen else None


def _http_get(url: str, params: dict, referer: str):
    import requests

    r = requests.get(url, params=params, timeout=20, headers={"User-Agent": "Mozilla/5.0", "Referer": referer})
    r.raise_for_status()
    txt = r.text.strip()
    return [] if txt in ("", "null", "[]") else r.json()


def fetch_ticks(symbol: str, day: date, get: Callable | None = None) -> list[Tick]:
    """Newest-first pages until one reaches back before 14:30 (normally a single request)."""
    code = sina_symbol(symbol)
    referer = f"https://vip.stock.finance.sina.com.cn/quotes_service/view/cn_bill.php?symbol={code}"
    out: list[Tick] = []
    for page in range(1, MAX_PAGES + 1):
        LIMITER.wait("sina_bill")
        params = {"symbol": code, "num": str(PAGE_SIZE), "page": str(page), "sort": "ticktime", "asc": "0",
                  "volume": "0", "amount": "0", "type": "0", "day": day.isoformat()}
        rows = (get or _http_get)(URL, params, referer)
        ticks = parse_ticks(rows)
        out.extend(ticks)
        if len(rows or []) < PAGE_SIZE or not ticks or min(t.time for t in ticks) < WINDOW_START:
            break
    return out


def fetch_tail(symbol: str, day: date, get: Callable | None = None) -> TailRec | None:
    return aggregate(fetch_ticks(symbol, day, get), symbol, day)
