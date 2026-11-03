"""Download raw CBN data into data/raw/cbn.

Sources
- CBN Annual Statistical Bulletin (2025 edition) Excel workbooks
- CBN JSON APIs behind cbn.gov.ng/rates pages (inflation, money market, exchange rates)

Raw files are saved untouched; every download is logged to data/raw/cbn/_download_log.csv.
Run from the project root:  python scripts/python/01_fetch_cbn.py
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "cbn"
RAW.mkdir(parents=True, exist_ok=True)
BASE = "https://www.cbn.gov.ng"
HEADERS = {"User-Agent": "Mozilla/5.0 (research data download)"}

API_ENDPOINTS = {
    "cbn_inflation_monthly.json": "/api/GetAllInflationRates",
    "cbn_money_market_monthly.json": "/api/GetAllMoneyMarketIndicators",
    "cbn_exchange_rates_daily.json": "/api/GetAllExchangeRates",
    "cbn_stat_bulletin_index.json": "/api/GetAnnualStatBulletin",
}

BULLETIN_YEAR = "2025"
BULLETIN_NAMES = {  # refNo suffix -> local file name
    "02": "statbulletin_2025_financial_sector.xlsx",
    "03": "statbulletin_2025_public_finance.xlsx",
    "04": "statbulletin_2025_real_sector.xlsx",
    "05": "statbulletin_2025_external_sector.xlsx",
    "01": "statbulletin_2025_explanatory_notes.pdf",
}


def fetch(path: str, dest: Path) -> dict:
    url = BASE + quote(path, safe="/:?=&")
    r = requests.get(url, headers=HEADERS, timeout=300)
    r.raise_for_status()
    dest.write_bytes(r.content)
    return {
        "file": dest.name,
        "url": url,
        "downloaded_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "bytes": len(r.content),
        "sha256": hashlib.sha256(r.content).hexdigest()[:16],
    }


def main() -> None:
    log = []
    for name, path in API_ENDPOINTS.items():
        log.append(fetch(path, RAW / name))
        print("ok", name)

    index = json.loads((RAW / "cbn_stat_bulletin_index.json").read_text(encoding="utf-8"))
    for item in index:
        ref = item.get("refNo", "")
        if ref.startswith(f"stabull-{BULLETIN_YEAR}-"):
            suffix = ref.rsplit("-", 1)[-1]
            if suffix in BULLETIN_NAMES:
                log.append(fetch(item["link"], RAW / BULLETIN_NAMES[suffix]))
                print("ok", BULLETIN_NAMES[suffix])

    with open(RAW / "_download_log.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(log[0].keys()))
        w.writeheader()
        w.writerows(log)


if __name__ == "__main__":
    main()
