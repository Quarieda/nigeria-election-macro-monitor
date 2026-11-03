"""Download raw CBN data into data/raw/cbn.

Sources (all public, cbn.gov.ng)
- JSON APIs behind the cbn.gov.ng/rates pages (money & credit, inflation, FX, OMO/NTB auctions,
  daily CBN operations incl. statutory allocations).
- Annual Statistical Bulletin workbooks (long annual / monthly history).
- Quarterly Statistical Bulletin workbooks (monthly fiscal tables, CPI, exchange rates).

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

# local file name -> API path
API_ENDPOINTS = {
    "api_money_credit_monthly.json": "/api/GetAllMoneyAndCreditStats",       # M1, M2, M3, base money... (monthly, from 1960)
    "api_inflation_monthly.json": "/api/GetAllInflationRates",               # headline/food/core inflation (monthly, from 2003)
    "api_money_market_monthly.json": "/api/GetAllMoneyMarketIndicators",     # MPR, T-bill rate, interbank (monthly, from 2006)
    "api_exchange_rates_daily.json": "/api/GetAllExchangeRates",             # official rates, all currencies (daily, from Dec 2001)
    "api_exchange_rates_monthly_avg.json": "/api/GetAllMonthlyAvgExchRates", # DAS/IFEM/BDC monthly averages (2004-2021)
    "api_ntb_auctions.json": "/api/GetAllSecuritiesNTB",                     # NTB primary auctions (from 2002)
    "api_omo_auctions.json": "/api/GetAllSecuritiesOMO",                     # OMO auctions (from 2002)
    "api_cbn_daily_operations.json": "/api/GetAllFinancialData",             # daily OMO sales/repay, statutory allocation (from Nov 2009)
    "api_crude_oil_monthly.json": "/api/GetAllCrudeOilPrices",               # control variable (from 2006)
    "api_annual_bulletin_index.json": "/api/GetAnnualStatBulletin",
    "api_quarterly_bulletin_index.json": "/api/GetQtrlyStatBulletin",
}

# (index file, refNo, local file name)
BULLETIN_FILES = [
    ("api_annual_bulletin_index.json", "stabull-2025-01", "asb2025_explanatory_notes.pdf"),
    ("api_annual_bulletin_index.json", "stabull-2025-02", "asb2025_financial_sector.xlsx"),
    ("api_annual_bulletin_index.json", "stabull-2025-04", "asb2025_real_sector.xlsx"),
    ("api_annual_bulletin_index.json", "stabull-2025-05", "asb2025_external_sector.xlsx"),
    # Last annual edition that still carries FGN finances (B1.1-B1.3) and FAAC (B.3.3)
    ("api_annual_bulletin_index.json", "stabull-2023-03", "asb2023_public_finance.xlsx"),
    # Last quarterly edition with monthly FGN finances (B1 revenue, B2 FGN finances), Jan 2010 - Dec 2024
    ("api_quarterly_bulletin_index.json", "stabull-2024-no4b", "qsb2024q4_tables.xlsx"),
    # Latest quarterly edition: CPI (Dec 2024 = 100) and exchange rates from Jan 2000
    ("api_quarterly_bulletin_index.json", "stabull-2026-no2b", "qsb2026q2_tables.xlsx"),
]


def fetch(path: str, dest: Path) -> dict:
    url = BASE + quote(path, safe="/:?=&")
    r = requests.get(url, headers=HEADERS, timeout=600)
    r.raise_for_status()
    dest.write_bytes(r.content)
    print(f"ok  {dest.name:45s} {len(r.content):>12,d} bytes")
    return {
        "file": dest.name,
        "url": url,
        "downloaded_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "bytes": len(r.content),
        "sha256_16": hashlib.sha256(r.content).hexdigest()[:16],
    }


def main() -> None:
    log = [fetch(path, RAW / name) for name, path in API_ENDPOINTS.items()]

    for index_file, ref, name in BULLETIN_FILES:
        index = json.loads((RAW / index_file).read_text(encoding="utf-8"))
        match = [i for i in index if i.get("refNo", "").strip() == ref]
        if not match:
            print(f"MISSING {ref} in {index_file}")
            continue
        log.append(fetch(match[0]["link"], RAW / name))

    with open(RAW / "_download_log.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(log[0].keys()))
        w.writeheader()
        w.writerows(log)


if __name__ == "__main__":
    main()
