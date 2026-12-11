"""AKShare adapters (A-share / HK / US quotes via Sina; CN documents via Eastmoney datacenter, CNINFO, CLS).

Interface names checked against akshare 1.20.76 on 2026-12-10 (many were renamed in 1.20.4x).
`to_*` functions are pure DataFrame -> records conversions; `fetch_*` call the network.
"""
from datetime import datetime

import pandas as pd

from .. import symbols
from .base import LIMITER, BarRec, DocRec, SecRec, fnum


def _ak():
    import akshare as ak  # imported lazily: heavy, and only the worker needs it

    return ak


def _ts(v) -> datetime | None:
    if v is None or (isinstance(v, float) and v != v) or str(v) in ("", "NaT", "nan"):
        return None
    return pd.Timestamp(v).to_pydatetime().replace(tzinfo=None)


# ---------------- quotes ----------------
def to_bars(df: pd.DataFrame, symbol: str, freq: str = "1d") -> list[BarRec]:
    """Sina daily/minute frames: date|day, open, high, low, close, volume[, amount]."""
    tcol = "date" if "date" in df.columns else "day"
    out = []
    for r in df.to_dict("records"):
        ts = _ts(r[tcol])
        o, h, l, c = (fnum(r.get(k)) for k in ("open", "high", "low", "close"))
        if ts is None or None in (o, h, l, c):
            continue
        out.append(BarRec(symbol, freq, ts, o, h, l, c, fnum(r.get("volume")), fnum(r.get("amount"))))
    return out


def sina_code(sym: symbols.Symbol) -> str:
    if sym.region == "CN":
        return sym.market.lower() + sym.code
    return sym.code.replace(".", "") if sym.market == "US" else sym.code


def fetch_daily_bars(symbol: str, start: str = "19900101", end: str = "21000101") -> list[BarRec]:
    sym = symbols.parse(symbol)
    ak = _ak()
    LIMITER.wait("sina")
    if sym.region == "CN":
        df = ak.stock_zh_a_hist_sina(symbol=sina_code(sym), start_date=start, end_date=end, adjust="qfq")
    elif sym.market == "HK":
        df = ak.stock_hk_hist_sina(symbol=sym.code, adjust="qfq")
    else:
        df = ak.stock_us_hist_sina(symbol=sina_code(sym), adjust="qfq")
    bars = to_bars(df, str(sym))
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    return [b for b in bars if s <= b.ts <= e]


def fetch_minute_bars_cn(symbol: str, period: str = "5") -> list[BarRec]:
    sym = symbols.parse(symbol)
    LIMITER.wait("sina")
    df = _ak().stock_zh_a_hist_min_sina(symbol=sina_code(sym), period=period, adjust="")
    return to_bars(df, str(sym), f"{period}m")


# ---------------- universe ----------------
def to_cn_securities(spot: pd.DataFrame) -> list[SecRec]:
    out = []
    for r in spot.to_dict("records"):
        try:
            sym = symbols.parse(str(r["代码"]))
        except ValueError:
            continue
        out.append(SecRec(str(sym), sym.market, str(r["名称"]).strip(), "CNY"))
    return out


def fetch_cn_universe() -> list[SecRec]:
    LIMITER.wait("sina")
    return to_cn_securities(_ak().stock_zh_a_spot_sina())


def to_hk_securities(spot: pd.DataFrame) -> list[SecRec]:
    code_col = "代码" if "代码" in spot.columns else "symbol"
    name_col = "中文名称" if "中文名称" in spot.columns else ("名称" if "名称" in spot.columns else "name")
    out = []
    for r in spot.to_dict("records"):
        try:
            sym = symbols.parse(f"{str(r[code_col]).strip()}.HK")
        except ValueError:
            continue
        out.append(SecRec(str(sym), "HK", str(r[name_col]).strip(), "HKD"))
    return out


def fetch_hk_universe() -> list[SecRec]:
    LIMITER.wait("sina")
    return to_hk_securities(_ak().stock_hk_spot_sina())


# ---------------- documents ----------------
def to_disclosures_cninfo(df: pd.DataFrame) -> list[DocRec]:
    """CNINFO per-stock announcement history: 代码, 简称, 公告标题, 公告时间, 公告链接."""
    out = []
    for r in df.to_dict("records"):
        try:
            sym = str(symbols.parse(str(r["代码"])))
        except ValueError:
            continue
        out.append(DocRec(sym, "announcement", "cninfo", str(r["公告标题"]), str(r.get("公告链接") or ""),
                          _ts(r.get("公告时间"))))
    return out


def fetch_disclosures_cninfo(symbol: str, start: str, end: str) -> list[DocRec]:
    sym = symbols.parse(symbol)
    LIMITER.wait("cninfo")
    df = _ak().stock_zh_a_disclosure_report_cninfo(symbol=sym.code, market="沪深京", start_date=start, end_date=end)
    return [] if df is None or df.empty else to_disclosures_cninfo(df)


def to_notices_em(df: pd.DataFrame) -> list[DocRec]:
    out = []
    for r in df.to_dict("records"):
        try:
            sym = str(symbols.parse(str(r["代码"])))
        except ValueError:
            continue
        out.append(DocRec(sym, "announcement", "eastmoney", str(r["公告标题"]), str(r.get("网址") or ""),
                          _ts(r.get("公告日期")), {"type": str(r.get("公告类型") or "")}))
    return out


def fetch_notices_em(date: str) -> list[DocRec]:
    """All A-share announcements published on `date` (YYYYMMDD)."""
    LIMITER.wait("eastmoney")
    return to_notices_em(_ak().stock_notice_report(symbol="全部", date=date))


def to_news_em(df: pd.DataFrame, symbol: str) -> list[DocRec]:
    return [DocRec(symbol, "news", "eastmoney", str(r["新闻标题"]), str(r.get("新闻链接") or ""),
                   _ts(r.get("发布时间")), {"origin": str(r.get("文章来源") or ""),
                                            "snippet": str(r.get("新闻内容") or "")[:300]})
            for r in df.to_dict("records")]


def fetch_news_em(symbol: str) -> list[DocRec]:
    sym = symbols.parse(symbol)
    LIMITER.wait("eastmoney")
    return to_news_em(_ak().stock_news_em(symbol=sym.code), str(sym))


def to_research_em(df: pd.DataFrame, symbol: str) -> list[DocRec]:
    out = []
    for r in df.to_dict("records"):
        extra = {"rating": str(r.get("东财评级") or ""), "org": str(r.get("机构") or "")}
        for k, v in r.items():
            if "盈利预测" in str(k) and fnum(v) is not None:
                extra[str(k)] = fnum(v)
        out.append(DocRec(symbol, "research", "eastmoney", str(r["报告名称"]),
                          str(r.get("报告PDF链接") or ""), _ts(r.get("日期")), extra))
    return out


def fetch_research_em(symbol: str) -> list[DocRec]:
    sym = symbols.parse(symbol)
    LIMITER.wait("eastmoney")
    return to_research_em(_ak().stock_research_report_em(symbol=sym.code), str(sym))


def to_cls_flash(df: pd.DataFrame) -> list[DocRec]:
    out = []
    for r in df.to_dict("records"):
        body = str(r.get("内容") or "")
        title = str(r.get("标题") or "").strip() or body[:60]
        out.append(DocRec(None, "flash", "cls", title, "", _ts(f"{r.get('发布日期')} {r.get('发布时间')}"),
                          {"content": body[:1000]}))
    return out


def fetch_cls_flash() -> list[DocRec]:
    LIMITER.wait("cls")
    return to_cls_flash(_ak().stock_news_global_cls(symbol="全部"))


# ---------------- A-share market tables (dragon-tiger list) ----------------
def to_lhb(df: pd.DataFrame) -> list[DocRec]:
    out = []
    for r in df.to_dict("records"):
        try:
            sym = str(symbols.parse(str(r["代码"])))
        except ValueError:
            continue
        out.append(DocRec(sym, "lhb", "eastmoney", f"龙虎榜：{r.get('解读') or ''}".rstrip("："), "",
                          _ts(r.get("上榜日")),
                          {k: fnum(r.get(k)) for k in ("收盘价", "涨跌幅", "龙虎榜净买额", "龙虎榜买入额", "龙虎榜卖出额")}
                          | {"reason": str(r.get("上榜原因") or "")}))
    return out


def fetch_lhb(date: str) -> list[DocRec]:
    LIMITER.wait("eastmoney")
    try:
        df = _ak().stock_lhb_detail_em(start_date=date, end_date=date)
    except TypeError:  # akshare raises on an empty upstream reply (list not yet published / non-trading day)
        return []
    return [] if df is None or df.empty else to_lhb(df)
