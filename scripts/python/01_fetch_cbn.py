"""Download raw CBN data into data/raw/cbn.

Sources (all public, cbn.gov.ng)
- JSON APIs behind the cbn.gov.ng/rates pages: money & credit, inflation, FX (daily), OMO/NTB auctions
  (weekly), daily CBN operations, money-market rates, crude oil.
- Annual Statistical Bulletin (latest edition found automatically; 2023 edition kept for FGN finances/FAAC).
- Quarterly Statistical Bulletin (latest edition found automatically for CPI and exchange rates; the newest
  edition that still carries the monthly FGN finances table is used for fiscal data).

Raw files are saved untouched under stable names; data/raw/cbn/_download_log.csv records the URL, edition,
download time and SHA-256 of each file, which run_pipeline.py uses to detect new releases.
Run from the project root:  python scripts/python/01_fetch_cbn.py
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import re
import warnings
from pathlib import Path
from urllib.parse import quote

import openpyxl
import requests

warnings.filterwarnings("ignore", category=UserWarning)

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "cbn"
RAW.mkdir(parents=True, exist_ok=True)
BASE = "https://www.cbn.gov.ng"
HEADERS = {"User-Agent": "Mozilla/5.0 (research data download)"}

API_ENDPOINTS = {
    "api_money_credit_monthly.json": "/api/GetAllMoneyAndCreditStats",
    "api_inflation_monthly.json": "/api/GetAllInflationRates",
    "api_money_market_monthly.json": "/api/GetAllMoneyMarketIndicators",
    "api_exchange_rates_daily.json": "/api/GetAllExchangeRates",
    "api_exchange_rates_monthly_avg.json": "/api/GetAllMonthlyAvgExchRates",
    "api_ntb_auctions.json": "/api/GetAllSecuritiesNTB",
    "api_omo_auctions.json": "/api/GetAllSecuritiesOMO",
    "api_cbn_daily_operations.json": "/api/GetAllFinancialData",
    "api_external_reserves_daily.json": "/api/GetAllReserves",
    "api_crude_oil_monthly.json": "/api/GetAllCrudeOilPrices",
    "api_annual_bulletin_index.json": "/api/GetAnnualStatBulletin",
    "api_quarterly_bulletin_index.json": "/api/GetQtrlyStatBulletin",
}

# Annual bulletin: section number in refNo "stabull-YYYY-0N" -> local name
ASB_LATEST = {"02": "asb_latest_financial_sector.xlsx", "04": "asb_latest_real_sector.xlsx",
              "05": "asb_latest_external_sector.xlsx", "01": "asb_latest_explanatory_notes.pdf"}
ASB_PINNED = [("stabull-2023-03", "asb2023_public_finance.xlsx")]  # last edition with FGN finances & FAAC
QSB_FISCAL_FALLBACK = "stabull-2024-no4b"  # last edition known to carry monthly FGN finances (Jan 2010-Dec 2024)
FISCAL_SHEET_TITLE = re.compile(r"monthly\s+fgn\s+finances", re.I)


def get(path: str) -> tuple[bytes, str]:
    url = BASE + quote(path, safe="/:?=&")
    r = requests.get(url, headers=HEADERS, timeout=600)
    r.raise_for_status()
    return r.content, url


def save(content: bytes, url: str, name: str, edition: str, log: list) -> None:
    (RAW / name).write_bytes(content)
    log.append({"file": name, "edition": edition, "url": url,
                "downloaded_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "bytes": len(content), "sha256_16": hashlib.sha256(content).hexdigest()[:16]})
    print(f"ok  {name:40s} {edition:30s} {len(content):>12,d} bytes")


def latest_annual(index: list[dict]) -> dict[str, dict]:
    """Newest edition of each annual section, by the year in refNo."""
    best: dict[str, tuple[int, dict]] = {}
    for item in index:
        m = re.match(r"\s*stabull-(\d{4})-0*(\d+)\s*$", item.get("refNo", ""))
        if not m:
            continue
        year, sec = int(m.group(1)), f"{int(m.group(2)):02d}"
        if sec in ASB_LATEST and (sec not in best or year > best[sec][0]):
            best[sec] = (year, item)
    return {sec: item for sec, (_, item) in best.items()}


def quarterly_tables(index: list[dict]) -> list[dict]:
    """Quarterly 'Statistical Tables' editions, newest first (ordered by volume and number in the title)."""
    out = []
    for item in index:
        title = item.get("title", "")
        m = re.search(r"Vol(?:ume)?\.?\s*(\d+)\D+?N(?:o|umber)\.?\s*(\d+)", title, re.I)
        if m and re.search(r"tables", title, re.I) and item.get("link", "").lower().endswith((".xlsx", ".xls")):
            out.append((int(m.group(1)), int(m.group(2)), item))
    return [i for _, _, i in sorted(out, key=lambda x: (x[0], x[1]), reverse=True)]


def has_monthly_fiscal(content: bytes) -> bool:
    wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True)
    for ws in wb.worksheets:
        if not ws.title.strip().upper().startswith("B"):
            continue
        for row in ws.iter_rows(min_row=1, max_row=4, values_only=True):
            if any(isinstance(c, str) and FISCAL_SHEET_TITLE.search(c) for c in row):
                return True
    return False


def main() -> None:
    log: list[dict] = []
    for name, path in API_ENDPOINTS.items():
        content, url = get(path)
        save(content, url, name, "live API", log)

    annual = json.loads((RAW / "api_annual_bulletin_index.json").read_text(encoding="utf-8"))
    for sec, item in latest_annual(annual).items():
        content, url = get(item["link"])
        save(content, url, ASB_LATEST[sec], item["refNo"].strip(), log)
    for ref, name in ASB_PINNED:
        item = next(i for i in annual if i.get("refNo", "").strip() == ref)
        content, url = get(item["link"])
        save(content, url, name, ref, log)

    quarterly = quarterly_tables(json.loads((RAW / "api_quarterly_bulletin_index.json").read_text(encoding="utf-8")))
    latest = quarterly[0]
    content, url = get(latest["link"])
    save(content, url, "qsb_latest_tables.xlsx", latest["refNo"].strip(), log)

    # Monthly FGN finances: use the latest edition if CBN has resumed the table, otherwise the fallback edition.
    if has_monthly_fiscal(content):
        fiscal_item, fiscal_content, fiscal_url = latest, content, url
    else:
        fiscal_item = next(i for i in quarterly if i.get("refNo", "").strip() == QSB_FISCAL_FALLBACK)
        fiscal_content, fiscal_url = get(fiscal_item["link"])
    save(fiscal_content, fiscal_url, "qsb_fiscal_tables.xlsx", fiscal_item["refNo"].strip(), log)

    with open(RAW / "_download_log.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(log[0].keys()))
        w.writeheader()
        w.writerows(log)


if __name__ == "__main__":
    main()
