"""Canonical symbol format used everywhere in the app: CODE.MARKET

- A-shares: 600519.SH, 000001.SZ, 430047.BJ
- Hong Kong: 00700.HK (5 digits, zero padded)
- US: AAPL.US, BRK.B.US
"""
from dataclasses import dataclass
import re

MARKETS = ("SH", "SZ", "BJ", "HK", "US")


@dataclass(frozen=True)
class Symbol:
    code: str
    market: str

    def __str__(self) -> str:
        return f"{self.code}.{self.market}"

    @property
    def region(self) -> str:
        """CN / HK / US — which data-source family serves this symbol."""
        return {"SH": "CN", "SZ": "CN", "BJ": "CN"}.get(self.market, self.market)


def _a_share_market(code: str) -> str:
    if code.startswith(("60", "68", "90")):
        return "SH"
    if code.startswith(("00", "30", "20")):
        return "SZ"
    if code.startswith(("43", "83", "87", "88", "92")):
        return "BJ"
    raise ValueError(f"cannot infer exchange for A-share code {code}")


def parse(raw: str) -> Symbol:
    """Accept common user spellings and return the canonical Symbol.

    600519, sh600519, 600519.SS, 600519.SH -> 600519.SH
    700, 0700.HK, hk00700 -> 00700.HK
    aapl, AAPL.US, 105.AAPL -> AAPL.US
    """
    s = raw.strip().upper()
    if not s:
        raise ValueError("empty symbol")

    m = re.fullmatch(r"(SH|SZ|BJ)(\d{6})", s)
    if m:
        return Symbol(m.group(2), m.group(1))
    m = re.fullmatch(r"(\d{6})(?:\.(SH|SS|SZ|BJ))?", s)
    if m:
        code, suffix = m.group(1), m.group(2)
        market = {"SS": "SH"}.get(suffix, suffix) if suffix else _a_share_market(code)
        return Symbol(code, market)

    # A-share codes are always 6 digits, so a bare 1–5 digit number is a HK code
    m = re.fullmatch(r"HK(\d{1,5})", s) or re.fullmatch(r"(\d{1,5})(?:\.HK)?", s)
    if m:
        return Symbol(m.group(1).zfill(5), "HK")

    m = re.fullmatch(r"(?:\d{3}\.)?([A-Z][A-Z0-9]*(?:[.\-][A-Z])?)(?:\.US)?", s)
    if m:
        return Symbol(m.group(1).replace("-", "."), "US")

    raise ValueError(f"unrecognised symbol: {raw!r}")
