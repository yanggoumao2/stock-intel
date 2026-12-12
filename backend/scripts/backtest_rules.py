"""Offline backtest of the elder's rules (indicators.rule_states) on market_bars_1d. Report for Kunyu only.

For every day a rule is "met", it takes the return from that day's close to the close 5 / 10 / 20 trading days
later, and compares the distribution with the same horizons over ALL eligible days of the same stocks (the
baseline). A rule is only interesting if its distribution differs from the baseline.

  python scripts/backtest_rules.py --out report.md                 # all symbols in market_bars_1d
  python scripts/backtest_rules.py --sample 300 --seed 1 --out r.md # random subset (pure Python is slow)

Limits written into the report: survivorship (only symbols that were back-filled; delisted ones only if the
back-fill included them), no fees/stamp duty/slippage, entry at the trigger day's close, limit-up/down days (a
next-day gap to the limit price may make the entry impossible; its share is reported), overlapping windows (a rule
met on consecutive days counts each day, so samples are not independent).
"""
import argparse
import random
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from stock_intel import db as dbmod  # noqa: E402
from stock_intel import indicators  # noqa: E402
from stock_intel.models import MarketBar1d  # noqa: E402

HORIZONS = (5, 10, 20)
SIMPLE_RED_DAYS = 5  # product's simpler "red bars long" variant, comparison only


@dataclass
class B:
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float | None


def limit_pct(symbol: str) -> float:
    code = symbol.split(".")[0]
    if symbol.endswith(".BJ"):
        return 30.0
    if code.startswith(("300", "301", "688", "689")):
        return 20.0
    return 10.0  # main board; ST stocks (5%) are not identifiable from bars alone


def daily_states(bars: list, params: dict | None = None) -> list[set[str] | None]:
    """Per index: the set of rule keys that are "met" on that day (None before the warm-up).

    Uses indicators.rule_series(bars, params) if the indicators module offers one; otherwise calls
    rule_states on each prefix (exact, but O(n^2))."""
    series = getattr(indicators, "rule_series", None)
    if series is not None:
        out = []
        for st in series(bars, params):
            out.append(None if st is None else {k for k, v in st.items() if v == "met"})
        return out
    out: list[set[str] | None] = []
    for i in range(len(bars)):
        if i + 1 < indicators.WARMUP:
            out.append(None)
            continue
        out.append({s["key"] for s in indicators.rule_states(bars[:i + 1], params) if s["status"] == "met"})
    return out


def simple_red_long(bars: list) -> list[bool]:
    _, _, h = indicators.macd([b.close for b in bars])
    out = []
    for i in range(len(bars)):
        if i + 1 < indicators.WARMUP:
            out.append(False)
            continue
        s, days = indicators.streak(h, i)
        out.append(s == 1 and days >= SIMPLE_RED_DAYS)
    return out


class Acc:
    def __init__(self):
        self.ret = {h: [] for h in HORIZONS}
        self.n = 0
        self.gap = 0  # next open already at (or within 0.5 pt of) the limit-up price
        self.symbols: set[str] = set()

    def add(self, sym: str, bars: list, i: int, lim: float) -> None:
        self.n += 1
        self.symbols.add(sym)
        c = bars[i].close
        for h in HORIZONS:
            if i + h < len(bars):
                self.ret[h].append((bars[i + h].close / c - 1) * 100)
        if i + 1 < len(bars) and (bars[i + 1].open / c - 1) * 100 >= lim - 0.5:
            self.gap += 1


def evaluate(series: dict[str, list], params: dict | None = None) -> dict[str, Acc]:
    accs: dict[str, Acc] = defaultdict(Acc)
    for sym, bars in series.items():
        if len(bars) < indicators.WARMUP + 1:
            continue
        lim = limit_pct(sym)
        states = daily_states(bars, params)
        simple = simple_red_long(bars)
        for i in range(indicators.WARMUP - 1, len(bars) - 1):
            accs["baseline"].add(sym, bars, i, lim)
            for k in states[i] or ():
                accs[k].add(sym, bars, i, lim)
            if simple[i]:
                accs["red_long_simple"].add(sym, bars, i, lim)
    return accs


def summary(xs: list[float]) -> dict | None:
    if len(xs) < 2:
        return None
    q1, med, q3 = statistics.quantiles(xs, n=4)
    return {"n": len(xs), "median": med, "q1": q1, "q3": q3, "mean": statistics.fmean(xs),
            "up": sum(1 for x in xs if x > 0) / len(xs)}


NAMES = {"baseline": "全部交易日（基准）", "red_long_simple": f"对照：红柱已连续 ≥{SIMPLE_RED_DAYS} 天（简单版）",
         **indicators.LABELS}


def report(accs: dict[str, Acc], meta: dict) -> str:
    L = ["# 长辈转述的看盘规则：离线回测（只给 Kunyu 看）", "",
         f"- 生成时间：{datetime.now():%Y-%m-%d %H:%M}",
         f"- 数据：market_bars_1d（腾讯前复权日线），{meta['symbols']} 只股票，{meta['start']} 至 {meta['end']}",
         f"- 其中最后一根日线比样本末日早 30 天以上（已退市或长期停牌）的：{meta['stale']} 只",
         f"- 规则口径：stock_intel/indicators.py 的 rule_states，默认参数；预热 {indicators.WARMUP} 根后才开始计",
         "- 收益：触发当天收盘价到第 5/10/20 个交易日收盘价的涨跌幅（%）", "",
         "## 局限（请先读）", "",
         "- 幸存者偏差：只含回填过的股票；退市股只有在回填时加了 --delisted 才在样本里，即使加了也可能不全。",
         "- 没有计手续费、印花税、滑点；假设能以触发当天收盘价成交。",
         "- 涨跌停：第二天开盘就到涨停价附近时可能根本买不进，下表给出这种情况的占比；ST 股（5% 涨跌停）无法从日线识别，按 10% 算。",
         "- 同一规则连续几天都满足时每天各算一次，样本之间不独立，样本数会显得比实际多。",
         "- 这是历史统计，不说明以后会怎样；和基准差别小，就说明在这段时间里这条规则看不出区别。", ""]
    order = ["baseline", *indicators.RULE_KEYS, "red_long_simple"]
    for h in HORIZONS:
        L += [f"## 第 {h} 个交易日", "",
              "| 情形 | 触发次数 | 涉及股票 | 中位数 | 四分位（下/上） | 平均 | 上涨占比 | 次日开盘近涨停占比 |",
              "|---|---|---|---|---|---|---|---|"]
        base = summary(accs["baseline"].ret[h]) if "baseline" in accs else None
        for k in order:
            a = accs.get(k)
            s = summary(a.ret[h]) if a else None
            if not a or s is None:
                if k != "first_red_lt10":
                    L.append(f"| {NAMES.get(k, k)} | {a.n if a else 0} | {len(a.symbols) if a else 0} | – | – | – | – | – |")
                continue
            diff = f"（基准 {base['median']:+.2f}）" if base and k != "baseline" else ""
            L.append(f"| {NAMES.get(k, k)} | {a.n} | {len(a.symbols)} | {s['median']:+.2f}{diff} | "
                     f"{s['q1']:+.2f} / {s['q3']:+.2f} | {s['mean']:+.2f} | {s['up'] * 100:.1f}% | "
                     f"{a.gap / a.n * 100:.1f}% |")
        L.append("")
    L += ["“一红指标小于10”的含义还在向长辈确认，没有回测。", ""]
    return "\n".join(L)


def load(db_url: str | None, symbols: list[str] | None, sample: int | None, seed: int) -> dict[str, list]:
    dbmod.init_db(db_url)
    with dbmod.session_scope() as db:
        syms = sorted(set(db.scalars(select(MarketBar1d.symbol).distinct())))
        if symbols:
            syms = [s for s in syms if s in set(symbols)]
        if sample and sample < len(syms):
            syms = sorted(random.Random(seed).sample(syms, sample))
        out = {}
        for s in syms:
            rows = db.scalars(select(MarketBar1d).where(MarketBar1d.symbol == s).order_by(MarketBar1d.ts))
            out[s] = [B(r.ts, r.open, r.high, r.low, r.close, r.volume) for r in rows]
    return out


def meta_of(series: dict[str, list]) -> dict:
    ends = [b[-1].ts for b in series.values() if b]
    starts = [b[0].ts for b in series.values() if b]
    if not ends:
        return {"symbols": 0, "start": "-", "end": "-", "stale": 0}
    last = max(ends)
    return {"symbols": len(series), "start": f"{min(starts):%Y-%m-%d}", "end": f"{last:%Y-%m-%d}",
            "stale": sum(1 for e in ends if (last - e).days > 30)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db")
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--sample", type=int)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    series = load(a.db, a.symbols, a.sample, a.seed)
    if not series:
        print("market_bars_1d is empty; run scripts/backfill_market.py first", file=sys.stderr)
        return 2
    text = report(evaluate(series), meta_of(series))
    a.out.write_text(text, encoding="utf-8")
    print(f"wrote {a.out} ({len(series)} symbols)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
