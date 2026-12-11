"""Minimal SEC EDGAR client (official, free). Fair-access rules: <=10 req/s and a declared User-Agent.

We use plain requests rather than edgartools because edgartools ignored the proxy env on the workstation.
"""
from datetime import datetime

import requests

from ..config import get_settings
from .base import LIMITER, DocRec, SecRec

KEEP_FORMS = {"10-K", "10-Q", "8-K", "20-F", "6-K", "10-K/A", "10-Q/A", "S-1", "DEF 14A", "SC 13D", "SC 13G"}


def _get(url: str) -> dict:
    LIMITER.wait("sec")
    s = get_settings()
    proxies = {"http": s.http_proxy, "https": s.http_proxy} if s.http_proxy else None
    r = requests.get(url, headers={"User-Agent": s.sec_identity}, timeout=60, proxies=proxies)
    r.raise_for_status()
    return r.json()


def to_securities(tickers: dict) -> tuple[list[SecRec], dict[str, int]]:
    secs, ciks = [], {}
    for row in tickers.values():
        t = str(row["ticker"]).upper().replace("-", ".")
        sym = f"{t}.US"
        if sym in ciks:
            continue
        ciks[sym] = int(row["cik_str"])
        secs.append(SecRec(sym, "US", str(row["title"]), "USD"))
    return secs, ciks


def fetch_universe() -> tuple[list[SecRec], dict[str, int]]:
    return to_securities(_get("https://www.sec.gov/files/company_tickers.json"))


def to_filings(sub: dict, symbol: str, cik: int, limit: int = 60) -> list[DocRec]:
    rec = sub["filings"]["recent"]
    out = []
    for i, form in enumerate(rec["form"]):
        if form not in KEEP_FORMS:
            continue
        acc = rec["accessionNumber"][i]
        doc = rec["primaryDocument"][i]
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}"
        desc = rec.get("primaryDocDescription", [""] * len(rec["form"]))[i] or ""
        out.append(DocRec(symbol, "filing", "sec", f"{form} {desc}".strip(), url,
                          datetime.strptime(rec["filingDate"][i], "%Y-%m-%d"),
                          {"form": form, "accession": acc, "report_date": rec.get("reportDate", [""] * len(rec["form"]))[i]}))
        if len(out) >= limit:
            break
    return out


def fetch_filings(symbol: str, cik: int) -> list[DocRec]:
    return to_filings(_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"), symbol, cik)
