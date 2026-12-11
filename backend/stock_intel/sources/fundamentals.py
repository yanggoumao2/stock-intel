"""Financial statements, normalised to one row per (symbol, period_end, span, metric).

span:
  YTD - cumulative from the start of the fiscal year (A-share and HK reports; Dec 31 = full year)
  Q   - single quarter (US, from SEC XBRL frames like CY2026Q3)
  FY  - fiscal year (US, frames like CY2025)
  I   - point in time balance-sheet value (US, frames like CY2026Q3I)

Metric keys: revenue, net_profit (attributable to shareholders), net_profit_deducted (A-share, excl. one-offs),
op_cashflow, gross_margin (%), roe (%), debt_ratio (%), eps, equity, goodwill.
Sources checked on 2026-12-11: Sina financial abstract (A), Eastmoney HK indicators, SEC companyfacts (US).
"""
from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from .. import symbols
from .base import LIMITER, fnum

METRIC_LABEL = {
    "revenue": "营业收入", "net_profit": "归母净利润", "net_profit_deducted": "扣非净利润",
    "op_cashflow": "经营现金流净额", "gross_margin": "毛利率%", "roe": "ROE%", "debt_ratio": "资产负债率%",
    "eps": "每股收益", "equity": "净资产", "goodwill": "商誉",
}
AMOUNT_METRICS = {"revenue", "net_profit", "net_profit_deducted", "op_cashflow", "equity", "goodwill"}


@dataclass
class FinRec:
    symbol: str
    period_end: datetime
    span: str
    metric: str
    value: float
    unit: str
    source: str


# ---------------- A-share: Sina financial abstract ----------------
CN_MAP = {"营业总收入": "revenue", "归母净利润": "net_profit", "扣非净利润": "net_profit_deducted",
          "经营现金流量净额": "op_cashflow", "毛利率": "gross_margin", "净资产收益率(ROE)": "roe",
          "资产负债率": "debt_ratio", "基本每股收益": "eps", "股东权益合计(净资产)": "equity", "商誉": "goodwill"}


def to_cn(df: pd.DataFrame, symbol: str, max_periods: int = 12) -> list[FinRec]:
    """Rows: 选项 | 指标 | 20260930 | 20260630 ... ; only the 常用指标 block (other blocks repeat metrics)."""
    periods = [c for c in df.columns if str(c).isdigit() and len(str(c)) == 8][:max_periods]
    out = []
    for r in df.to_dict("records"):
        if str(r.get("选项")) != "常用指标" or r.get("指标") not in CN_MAP:
            continue
        m = CN_MAP[r["指标"]]
        for p in periods:
            v = fnum(r.get(p))
            if v is not None:
                out.append(FinRec(symbol, datetime.strptime(str(p), "%Y%m%d"), "YTD", m, v,
                                  "%" if m in ("gross_margin", "roe", "debt_ratio") else "CNY", "sina"))
    return out


def fetch_cn(symbol: str) -> list[FinRec]:
    import akshare as ak

    sym = symbols.parse(symbol)
    LIMITER.wait("sina")
    return to_cn(ak.stock_financial_abstract(symbol=sym.code), str(sym))


# ---------------- HK: Eastmoney analysis indicators ----------------
HK_MAP = {"OPERATE_INCOME": "revenue", "HOLDER_PROFIT": "net_profit", "GROSS_PROFIT_RATIO": "gross_margin",
          "ROE_AVG": "roe", "DEBT_ASSET_RATIO": "debt_ratio", "BASIC_EPS": "eps"}
_CCY = {"人民币": "CNY", "港元": "HKD", "美元": "USD"}


def to_hk(df: pd.DataFrame, symbol: str, max_periods: int = 12) -> list[FinRec]:
    out = []
    for r in df.head(max_periods).to_dict("records"):
        end = pd.Timestamp(r["REPORT_DATE"]).to_pydatetime()
        ccy = _CCY.get(str(r.get("CURRENCY") or ""), str(r.get("CURRENCY") or ""))
        for col, m in HK_MAP.items():
            v = fnum(r.get(col))
            if v is not None:
                out.append(FinRec(symbol, end, "YTD", m, v,
                                  "%" if m in ("gross_margin", "roe", "debt_ratio") else ccy, "eastmoney"))
    return out


def fetch_hk(symbol: str) -> list[FinRec]:
    import akshare as ak

    sym = symbols.parse(symbol)
    LIMITER.wait("eastmoney")
    return to_hk(ak.stock_financial_hk_analysis_indicator_em(symbol=sym.code, indicator="报告期"), str(sym))


# ---------------- US: SEC companyfacts (XBRL frames) ----------------
US_DURATION = {"revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
               "net_profit": ["NetIncomeLoss"], "op_cashflow": ["NetCashProvidedByUsedInOperatingActivities"],
               "_gross_profit": ["GrossProfit"], "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasic"]}
US_INSTANT = {"equity": ["StockholdersEquity"], "_liabilities": ["Liabilities"], "_assets": ["Assets"],
              "goodwill": ["Goodwill"]}


def _span(frame: str) -> str | None:
    if not frame.startswith("CY"):
        return None
    if frame.endswith("I"):
        return "I"
    return "Q" if "Q" in frame else "FY"


def to_us(facts: dict, symbol: str, keep_years: int = 4) -> list[FinRec]:
    gaap = facts.get("facts", {}).get("us-gaap", {})
    vals: dict[tuple, float] = {}  # (period_end, span, metric) -> value
    units: dict[str, str] = {}
    for metric, concepts in {**US_DURATION, **US_INSTANT}.items():
        for concept in concepts:  # first concept that has framed data wins, but later ones fill gaps
            if concept not in gaap:
                continue
            for unit, items in gaap[concept]["units"].items():
                for it in items:
                    span = _span(it.get("frame") or "")
                    if not span or (span == "I") != (metric in US_INSTANT):
                        continue
                    key = (datetime.strptime(it["end"], "%Y-%m-%d"), span, metric)
                    if key not in vals:
                        vals[key] = float(it["val"])
                        units[metric] = "USD" if unit == "USD" else unit
    if not vals:
        return []
    cutoff = max(k[0] for k in vals).year - keep_years
    out = []
    for (end, span, metric), v in vals.items():
        if end.year < cutoff:
            continue
        if not metric.startswith("_"):
            out.append(FinRec(symbol, end, span, metric, v, units.get(metric, ""), "sec"))
        if metric == "_gross_profit" and vals.get((end, span, "revenue")):
            out.append(FinRec(symbol, end, span, "gross_margin", round(v / vals[(end, span, "revenue")] * 100, 4), "%", "sec"))
        if metric == "_liabilities" and vals.get((end, span, "_assets")):
            out.append(FinRec(symbol, end, span, "debt_ratio", round(v / vals[(end, span, "_assets")] * 100, 4), "%", "sec"))
    return out


def fetch_us(symbol: str, cik: int) -> list[FinRec]:
    from .sec import _get

    return to_us(_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"), symbol)
