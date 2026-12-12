"""Back-fill market-wide front-adjusted daily bars from Tencent into market_bars_1d (resumable, slow on purpose).

Default runs only 20 symbols. The full market (~5,600 symbols, ~2 requests each at one per 2.5 s, roughly 4-8
hours) needs Kunyu's go-ahead and an explicit --all.

  python scripts/backfill_market.py --limit 20                  # trial
  python scripts/backfill_market.py --symbols 600519.SH 000001.SZ
  python scripts/backfill_market.py --all --delisted            # full run, plus delisted stocks (akshare)
  python scripts/backfill_market.py --all --delisted-file delisted.csv   # CSV: symbol,delist_date

Progress goes to a JSON file (default: <data dir>/backfill_market_progress.json) and one fetch_log row per symbol
(job "backfill_market:<symbol>"); a rerun skips symbols already done. A failed symbol is not retried within the
run; rerun with --retry-failed. Each symbol's series is replaced as a whole, because front-adjusted prices shift.
"""
import argparse
import csv
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from stock_intel import db as dbmod  # noqa: E402
from stock_intel import market_store, symbols  # noqa: E402
from stock_intel.config import get_settings  # noqa: E402
from stock_intel.models import FetchLog, Security  # noqa: E402
from stock_intel.sources import tencent  # noqa: E402

DEFAULT_LIMIT = 20


def load_progress(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"done": {}, "failed": {}, "empty": []}


def save_progress(path: Path, prog: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(prog, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def cn_universe() -> list[str]:
    with dbmod.session_scope() as db:
        return sorted(db.scalars(select(Security.symbol).where(Security.market.in_(("SH", "SZ", "BJ")))))


def delisted_from_akshare() -> dict[str, date]:
    """Exchange delisting lists (akshare stock_info_sh_delist / stock_info_sz_delist; SSE returns at most 500)."""
    import akshare as ak
    import pandas as pd

    out: dict[str, date] = {}
    sh = ak.stock_info_sh_delist(symbol="全部")
    for r in sh.to_dict("records"):
        d = pd.to_datetime(r.get("暂停上市日期"), errors="coerce")
        if pd.notna(d):
            out[f"{str(r['公司代码']).zfill(6)}.SH"] = d.date()
    sz = ak.stock_info_sz_delist(symbol="终止上市公司")
    for r in sz.to_dict("records"):
        d = pd.to_datetime(r.get("终止上市日期"), errors="coerce")
        if pd.notna(d):
            out[f"{str(r['证券代码']).zfill(6)}.SZ"] = d.date()
    return out


def delisted_from_csv(path: Path) -> dict[str, date]:
    out = {}
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[str(symbols.parse(r["symbol"]))] = date.fromisoformat(r["delist_date"])
    return out


def plan(universe: list[str], delisted: dict[str, date], years: int, today: date) -> list[tuple[str, date, date]]:
    """(symbol, start, end) per symbol; a delisted symbol's window ends at its delisting date."""
    out = []
    for s in universe:
        out.append((s, today - timedelta(days=365 * years), today))
    for s, d in sorted(delisted.items()):
        if s not in universe:
            out.append((s, d - timedelta(days=365 * years), d))
    return out


def run_one(sym: str, start: date, end: date, get=None) -> tuple[bool, int, str]:
    """Fetch and store one symbol; logs one fetch_log row. Never raises."""
    t0 = time.time()
    ok, rows, err = False, 0, ""
    try:
        bars = tencent.fetch_daily(sym, start, end, get=get)
        if bars:
            with dbmod.session_scope() as db:
                rows = market_store.replace_market_bars(db, sym, bars)
        ok = True
    except Exception as e:  # noqa: BLE001 - recorded, the run goes on
        err = f"{type(e).__name__}: {e}"[:2000]
    with dbmod.session_scope() as db:
        db.add(FetchLog(job=f"backfill_market:{sym}", source="tencent", seconds=round(time.time() - t0, 2),
                        ok=ok, rows=rows, error=err))
        db.commit()
    return ok, rows, err


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=None, help=f"at most this many symbols (default {DEFAULT_LIMIT})")
    ap.add_argument("--all", action="store_true", help="whole market (needs Kunyu's go-ahead)")
    ap.add_argument("--symbols", nargs="*", help="only these symbols")
    ap.add_argument("--years", type=int, default=3, help="history length (default 3 years, ~730 bars)")
    ap.add_argument("--interval", type=float, default=2.5, help="seconds between requests (default 2.5)")
    ap.add_argument("--delisted", action="store_true", help="add delisted stocks from the exchange lists (akshare)")
    ap.add_argument("--delisted-file", type=Path, help="CSV with columns symbol,delist_date")
    ap.add_argument("--progress", type=Path, help="progress JSON path")
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--db", help="database URL (default from settings)")
    a = ap.parse_args(argv)

    dbmod.init_db(a.db)
    tencent.LIMITER._min["tencent"] = a.interval
    progress_path = a.progress or Path(get_settings().data_dir) / "backfill_market_progress.json"
    prog = load_progress(progress_path)

    delisted: dict[str, date] = {}
    if a.delisted:
        delisted.update(delisted_from_akshare())
    if a.delisted_file:
        delisted.update(delisted_from_csv(a.delisted_file))
    universe = [str(symbols.parse(s)) for s in a.symbols] if a.symbols else cn_universe()
    if not universe and not delisted:
        print("no A-share symbols in the securities table; run the universe job first", file=sys.stderr)
        return 2
    jobs = [j for j in plan(universe, delisted, a.years, date.today())
            if j[0] not in prog["done"] and (a.retry_failed or j[0] not in prog["failed"])]
    limit = None if a.all else (a.limit if a.limit is not None else DEFAULT_LIMIT)
    if limit is not None:
        jobs = jobs[:limit]
    print(f"{len(jobs)} symbols to fetch ({len(prog['done'])} already done); progress file {progress_path}")

    for i, (sym, start, end) in enumerate(jobs, 1):
        ok, rows, err = run_one(sym, start, end)
        if ok:
            prog["done"][sym] = datetime.now().isoformat(timespec="seconds")
            prog["failed"].pop(sym, None)
            if rows == 0:
                prog["empty"] = sorted(set(prog["empty"]) | {sym})
        else:
            prog["failed"][sym] = err[:300]
        save_progress(progress_path, prog)
        print(f"[{i}/{len(jobs)}] {sym} {start}..{end}: {rows} bars" + ("" if ok else f" FAILED {err[:120]}"))
    print(f"done={len(prog['done'])} failed={len(prog['failed'])} empty={len(prog['empty'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
