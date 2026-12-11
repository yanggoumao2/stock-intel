"""Turn stored financial rows into a short, pre-computed summary for the brief and the UI.

All arithmetic (YoY, unit scaling) happens here so the language model never computes numbers.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Fundamental
from .sources.fundamentals import AMOUNT_METRICS, METRIC_LABEL  # noqa: F401 (re-exported)

ORDER = ["revenue", "net_profit", "net_profit_deducted", "op_cashflow", "gross_margin", "roe", "debt_ratio",
         "eps", "equity", "goodwill"]
YOY_METRICS = {"revenue", "net_profit", "net_profit_deducted", "op_cashflow", "eps"}
_CN_PERIOD = {(3, 31): "一季报（1–3月累计）", (6, 30): "半年报（1–6月累计）", (9, 30): "三季报（1–9月累计）", (12, 31): "年报"}


_CCY_WORD = {"": "元", "CNY": "元", "HKD": "港元", "USD": "美元"}


@dataclass
class Row:
    metric: str
    value: float
    unit: str
    prev: float | None


def fmt_value(metric: str, v: float, unit: str) -> str:
    if metric in AMOUNT_METRICS:
        return f"{v / 1e8:.2f}亿{_CCY_WORD.get(unit, unit)}"
    if unit == "%":
        return f"{v:.2f}%"
    return f"{v:.2f}"


def yoy_text(metric: str, cur: float, prev: float | None, unit: str) -> str:
    if prev is None or metric not in YOY_METRICS:
        return ""
    if prev <= 0:  # growth rate against a loss or zero is meaningless; show both values instead
        return f"（上年同期 {fmt_value(metric, prev, unit)}，不计算同比）"
    return f"（同比 {(cur / prev - 1) * 100:+.1f}%）"


def _near(a: datetime, b: datetime, days: int = 10) -> bool:
    return abs((a - b).days) <= days


def period_label(end: datetime, span: str, region: str) -> str:
    if span == "YTD" and region == "CN":
        return f"{end.year}年{_CN_PERIOD.get((end.month, end.day), f'截至{end:%m-%d}累计')}"
    if span == "YTD":
        return f"截至{end:%Y-%m-%d}的本财年累计"
    if span == "Q":
        return f"截至{end:%Y-%m-%d}的单季度"
    if span == "FY":
        return f"截至{end:%Y-%m-%d}的财年"
    return f"{end:%Y-%m-%d}时点"


def latest_block(rows: list[Fundamental], span: str) -> tuple[datetime | None, list[Row]]:
    mine = [r for r in rows if r.span == span]
    if not mine:
        return None, []
    end = max(r.period_end for r in mine)
    last_year = end.replace(year=end.year - 1) if not (end.month == 2 and end.day == 29) else end - timedelta(days=365)
    out = []
    for m in ORDER:
        cur = next((r for r in mine if r.period_end == end and r.metric == m), None)
        if cur is None:
            continue
        prev = next((r.value for r in mine if r.metric == m and _near(r.period_end, last_year)), None)
        out.append(Row(m, cur.value, cur.unit, prev))
    return end, out


def summary_lines(db: Session, symbol: str, region: str) -> list[str]:
    rows = list(db.scalars(select(Fundamental).where(Fundamental.symbol == symbol)))
    lines = []
    for span in (("Q", "FY", "I") if region == "US" else ("YTD",)):
        end, block = latest_block(rows, span)
        if not block:
            continue
        parts = [f"{METRIC_LABEL[r.metric].rstrip('%')} {fmt_value(r.metric, r.value, r.unit)}"
                 f"{yoy_text(r.metric, r.value, r.prev, r.unit)}" for r in block]
        lines.append(f"{period_label(end, span, region)}：" + "；".join(parts))
    return lines
