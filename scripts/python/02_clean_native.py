"""Parse raw CBN files into one tidy long table at each series' NATIVE frequency.

Output
- data/interim/series_native.csv : series_id, date, value, freq, source
- data/interim/series_catalog.csv: one row per series with label, unit, freq, coverage, source, notes

No interpolation or frequency conversion happens here (that is step 03).
Run from the project root:  python scripts/python/02_clean_native.py
"""
from __future__ import annotations

import datetime as dt
import json
import re
import warnings
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd

warnings.filterwarnings("ignore", category=UserWarning)

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "cbn"
OUT = ROOT / "data" / "interim"
OUT.mkdir(parents=True, exist_ok=True)

frames: list[pd.DataFrame] = []
catalog: list[dict] = []


def add(series_id: str, s: pd.Series, *, label: str, unit: str, freq: str, source: str,
        block: str, notes: str = "") -> None:
    """Register a series (index = date, values = float)."""
    s = pd.to_numeric(s, errors="coerce").dropna().sort_index()
    s = s[~s.index.duplicated(keep="last")]
    frames.append(pd.DataFrame({"series_id": series_id, "date": s.index, "value": s.values,
                                "freq": freq, "source": source}))
    catalog.append({"series_id": series_id, "block": block, "label": label, "unit": unit,
                    "freq": freq, "start": s.index.min().date(), "end": s.index.max().date(),
                    "n_obs": len(s), "source": source, "notes": notes})


def num(x) -> float:
    if x is None:
        return np.nan
    if isinstance(x, (int, float)):
        return float(x)
    x = str(x).replace(",", "").strip()
    try:
        return float(x)
    except ValueError:
        return np.nan


def month_start(d) -> pd.Timestamp:
    return pd.Timestamp(d).to_period("M").to_timestamp()


def load_json(name: str) -> pd.DataFrame:
    return pd.DataFrame(json.loads((RAW / name).read_text(encoding="utf-8")))


def sheet_rows(book: str, sheet: str) -> list[tuple]:
    wb = openpyxl.load_workbook(RAW / book, read_only=True, data_only=True)
    name = next(n for n in wb.sheetnames if n.strip() == sheet)
    return list(wb[name].iter_rows(values_only=True))


# ---------------------------------------------------------------- 1. Prices
def cpi_table(sheet: str) -> pd.DataFrame:
    rows = sheet_rows("qsb_latest_tables.xlsx", sheet)
    out = [(month_start(r[0]), num(r[1]), num(r[4])) for r in rows if isinstance(r[0], dt.datetime)]
    return pd.DataFrame(out, columns=["date", "idx", "yoy"]).set_index("date").sort_index()


# Headline inflation, official series in each period:
#   - to Nov 2024: QSB C.1.1a (series linked back to 2000; identical to the published old-base figures);
#   - from Dec 2024: QSB C.1.1b (NBS rebased CPI, 2024 = 100), the official headline after the Jan 2025 rebasing.
#     C.1.1a is not used from Dec 2024: its Dec 2024 index resets to 100 (y/y 15.4% instead of 34.8%) and it
#     runs about 3 points below the official headline from 2025;
#   - after the latest QSB table ends: CBN inflation API (matches C.1.1b where both exist, except a repeated
#     value in Jun 2025, which is why the tables take priority).
SWITCH = pd.Timestamp("2024-12-01")
linked, rebased = cpi_table("C1.1a"), cpi_table("C1.1b")
api_inf = load_json("api_inflation_monthly.json")
api_inf["date"] = pd.to_datetime(dict(year=api_inf.tyear, month=api_inf.tmonth, day=1))
api_yoy = api_inf.set_index("date")["allItemsYearOn"].map(num).sort_index()

yoy = pd.concat([linked.yoy[linked.index < SWITCH], rebased.yoy[rebased.index >= SWITCH]])
yoy = yoy[~yoy.index.duplicated()].combine_first(api_yoy[api_yoy.index >= SWITCH])
add("cpi_index", linked.idx[linked.index < SWITCH], label="Composite CPI, all items (linked series)",
    unit="index, Dec 2024=100", freq="M", source="CBN QSB latest, Table C.1.1a (NBS)", block="Prices",
    notes="Ends Nov 2024; from Dec 2024 the official CPI is the rebased series (2024 = 100).")
add("inflation_yoy", yoy, label="Headline inflation, year-on-year", unit="percent", freq="M",
    source="CBN QSB latest: C.1.1a to Nov 2024, C.1.1b (2024 = 100) from Dec 2024; CBN inflation API after the table end",
    block="Prices", notes="NBS rebased the CPI in Jan 2025 (2024 = 100); the switch to the rebased headline is in Dec 2024.")

# ---------------------------------------------------------------- 2. Exchange rate
rows = sheet_rows("asb_latest_external_sector.xlsx", "D.4.1")
rec = []
for r in rows:
    if isinstance(r[0], (int, float)) and 1900 < r[0] < 2100:
        for m in range(1, 13):
            rec.append((pd.Timestamp(int(r[0]), m, 1), num(r[m])))
fx_m = pd.DataFrame(rec, columns=["date", "v"]).set_index("date").v

fxd = load_json("api_exchange_rates_daily.json")
fxd = fxd[fxd.currency.str.strip().str.upper() == "US DOLLAR"].copy()
fxd["date"] = pd.to_datetime(fxd.ratedate)
fxd = fxd.set_index("date")["centralrate"].map(num)
add("fx_official_daily", fxd, label="Official NGN/USD rate (central)", unit="NGN per USD",
    freq="D", source="CBN API GetAllExchangeRates", block="External")

fx_from_daily = fxd.resample("MS").mean()
fx_m = fx_m.combine_first(fx_from_daily)  # bulletin monthly averages first, daily-API averages after
add("fx_official_avg", fx_m, label="Official NGN/USD rate, monthly average", unit="NGN per USD",
    freq="M", source="CBN ASB latest Table D.4.1; months after the bulletin = average of CBN daily API",
    block="External",
    notes="Reference rate changes: DAS 2002, WDAS 2006, RDAS 2013, interbank 2015, I&E 2021, "
          "unified NFEM June 2023. Structural break dummies recommended.")

# ---------------------------------------------------------------- 3. Money
mc = load_json("api_money_credit_monthly.json")
mc["date"] = pd.to_datetime(dict(year=mc.tyear, month=mc.tmonth.astype(int).clip(1, 12), day=1))
mc = mc[mc.period.str.strip().str.contains(r"[A-Za-z]")]  # drop annual-only rows such as " 1960"
mc = mc.set_index("date")
money = {
    "m3": ("moneySupply_M3", "Broad money M3"),
    "m2": ("moneySupply_M2", "Broad money M2"),
    "m1": ("narrowMoney", "Narrow money M1"),
    "base_money": ("baseMoney", "Base money (reserve money)"),
    "currency_in_circulation": ("currencyInCirculation", "Currency in circulation"),
    "credit_to_government": ("creditToGovernment", "Net credit to government"),
    "credit_to_private": ("creditToPrivateSector", "Credit to private sector"),
}
for sid, (col, label) in money.items():
    add(sid, mc[col].map(num), label=label, unit="NGN million", freq="M",
        source="CBN API GetAllMoneyAndCreditStats", block="Monetary",
        notes="M3 published from Dec 2009 only." if sid == "m3" else "")

# ---------------------------------------------------------------- 4. OMO and NTB auctions
for fname, sid, label in [("api_omo_auctions.json", "omo", "OMO"),
                          ("api_ntb_auctions.json", "ntb", "Nigerian Treasury Bills")]:
    a = load_json(fname)
    a["date"] = pd.to_datetime(a.auctionDate, format="%B-%d-%Y")
    a["sold"] = a.totalSuccessful.map(num)
    a["repaid"] = a.totalAmtRepaid.map(num)
    g = a.groupby("date")[["sold", "repaid"]].sum(min_count=1)
    add(f"{sid}_sales_auction", g.sold, label=f"{label} sales (successful bids) per auction date",
        unit="NGN million", freq="Auction", source=f"CBN API {fname}", block="Monetary")
    add(f"{sid}_repaid_auction", g.repaid, label=f"{label} repayments per auction date",
        unit="NGN million", freq="Auction", source=f"CBN API {fname}", block="Monetary",
        notes="Repayment field blank for many pre-2007 auctions.")

ops = load_json("api_cbn_daily_operations.json")
ops["date"] = pd.to_datetime(ops.recDate, format="%d/%m/%Y")
ops = ops.set_index("date")
add("omo_sales_daily", ops.omoSales.map(num), label="OMO sales (CBN daily operations)",
    unit="NGN million", freq="D", source="CBN API GetAllFinancialData", block="Monetary")
add("omo_repay_daily", ops.omoRepay.map(num), label="OMO repayments (CBN daily operations)",
    unit="NGN million", freq="D", source="CBN API GetAllFinancialData", block="Monetary")

# ---------------------------------------------------------------- 5. Fiscal, monthly (QSB 2024Q4)
def header_month(c) -> pd.Timestamp | None:
    """Header cells are datetimes, but a few are text such as 'Dec-19' or 'Jul-21 2' (footnote)."""
    if isinstance(c, dt.datetime):
        return month_start(c)
    m = re.match(r"^\s*([A-Za-z]{3})-(\d{2})\b", str(c or ""))
    return pd.Timestamp(dt.datetime.strptime(m.group(1) + m.group(2), "%b%y")) if m else None


def monthly_table(sheet: str) -> dict[str, pd.Series]:
    rows = sheet_rows("qsb_fiscal_tables.xlsx", sheet)
    hdr_i = next(i for i, r in enumerate(rows) if sum(isinstance(c, dt.datetime) for c in r) > 12)
    cols = {j: header_month(c) for j, c in enumerate(rows[hdr_i]) if header_month(c) is not None}
    out = {}
    for r in rows[hdr_i + 1:]:
        if r[0] is None:
            continue
        lab = re.sub(r"\s+", " ", str(r[0])).strip()
        vals = pd.Series({d: num(r[j]) for j, d in cols.items()})
        if vals.notna().sum() > 12:
            out.setdefault(lab, vals)
    return out

b1 = monthly_table("B1")
b2 = monthly_table("B2")
pick = lambda tbl, prefix: next(v for k, v in tbl.items() if k.lower().startswith(prefix.lower()))
QSB = "CBN QSB (latest edition with monthly FGN finances) Table {} (OAGF)"
fiscal_m = [
    ("fgn_retained_revenue_m", b2, "FGN Retained Revenue", "FGN retained revenue", "B.2"),
    ("fgn_total_expenditure_m", b2, "Total Expenditure", "FGN total expenditure", "B.2"),
    ("fgn_recurrent_expenditure_m", b2, "FGN Recurrent Expenditure", "FGN recurrent expenditure", "B.2"),
    ("fgn_capital_expenditure_m", b2, "Capital Expenditure", "FGN capital expenditure", "B.2"),
    ("fgn_fiscal_balance_m", b2, "FGN Fiscal (Deficit)", "FGN fiscal balance (deficit < 0)", "B.2"),
    ("federation_gross_revenue_m", b1, "Gross Revenue", "Federally collected gross revenue", "B.1"),
    ("faac_distributable_m", b1, "Net Distributable Federation Account",
     "Net distributable Federation Account revenue & VAT (FAAC pool)", "B.1"),
]
for sid, tbl, prefix, label, t in fiscal_m:
    add(sid, pick(tbl, prefix), label=label, unit="NGN million", freq="M",
        source=QSB.format(t), block="Fiscal",
        notes="2022-2024 provisional. Kept as published: Oct 2011 total expenditure is negative and "
              "Mar/Dec 2017 are unusually large (2017 monthly sum exceeds the annual table).")

# ---------------------------------------------------------------- 6. Fiscal, annual (ASB 2023)
def annual_table(sheet: str, block_start: int = 0) -> dict[str, pd.Series]:
    rows = sheet_rows("asb2023_public_finance.xlsx", sheet)
    out: dict[str, pd.Series] = {}
    years: dict[int, int] = {}
    for r in rows[block_start:]:
        lab = str(r[0]).strip() if r[0] is not None else ""
        if lab.lower() == "item":
            years = {j: int(str(c)[:4]) for j, c in enumerate(r)
                     if j > 0 and c is not None and re.match(r"^\d{4}", str(c))}
            continue
        if years and lab:
            vals = pd.Series({pd.Timestamp(y, 1, 1): num(r[j]) for j, y in years.items()})
            key = re.sub(r"\s+", " ", lab)
            out[key] = out[key].combine_first(vals) if key in out else vals
    return out

b11 = annual_table("B1.1")
ASB = "CBN ASB 2023 Table {} (FMF, OAGF)"
fiscal_a = [
    ("fgn_total_expenditure_a", "Total Expenditure", "FGN total expenditure"),
    ("fgn_recurrent_expenditure_a", "Recurrent Expenditure", "FGN recurrent expenditure"),
    ("fgn_capital_expenditure_a", "Capital Expenditure", "FGN capital expenditure"),
    ("fgn_retained_revenue_a", "Fed Govt Retained Revenue", "FGN retained revenue"),
    ("fgn_overall_balance_a", "Overall Surplus", "FGN overall balance (deficit < 0)"),
    ("federation_account_statutory_a", "Federation Account Statutory", "Federation Account statutory allocation"),
    ("total_federally_collected_revenue_a", "Total Federally Collected Revenue", "Total federally collected revenue"),
]
for sid, prefix, label in fiscal_a:
    s = next(v for k, v in b11.items() if k.lower().startswith(prefix.lower()))
    add(sid, s * 1000, label=label, unit="NGN million", freq="A", source=ASB.format("B.1.1"),
        block="Fiscal", notes="Converted from NGN billion.")

b33 = annual_table("B.3.3")
add("faac_total_a", b33["Total"] * 1000, label="FAAC allocation to all tiers, total",
    unit="NGN million", freq="A", source=ASB.format("B.3.3"), block="Fiscal",
    notes="Converted from NGN billion. 2022-2023 provisional.")
add("faac_fgn_a", b33["Federal Government"] * 1000, label="FAAC allocation to Federal Government",
    unit="NGN million", freq="A", source=ASB.format("B.3.3"), block="Fiscal",
    notes="Converted from NGN billion.")

# ---------------------------------------------------------------- 7. Controls
mm = load_json("api_money_market_monthly.json")
mm["date"] = pd.to_datetime(dict(year=mm.tyear, month=mm.tmonth, day=1))
mm = mm.set_index("date")
add("mpr", mm.mpr.map(num), label="Monetary policy rate", unit="percent", freq="M",
    source="CBN API GetAllMoneyMarketIndicators", block="Controls")
add("tbill_rate", mm.treasuryBill.map(num), label="Treasury bill rate", unit="percent", freq="M",
    source="CBN API GetAllMoneyMarketIndicators", block="Controls")
oil = load_json("api_crude_oil_monthly.json")
oil["date"] = pd.to_datetime(dict(year=oil.tyear, month=oil.tmonth, day=1))
add("crude_oil_price", oil.set_index("date").crudeOilPrice.map(num), label="Crude oil price (Bonny Light)",
    unit="USD per barrel", freq="M", source="CBN API GetAllCrudeOilPrices", block="Controls")

# ---------------------------------------------------------------- write
long = pd.concat(frames, ignore_index=True)
long["date"] = pd.to_datetime(long["date"]).dt.date
long.to_csv(OUT / "series_native.csv", index=False)
cat = pd.DataFrame(catalog)
cat.to_csv(OUT / "series_catalog.csv", index=False)
pd.set_option("display.width", 200)
print(cat[["series_id", "freq", "start", "end", "n_obs"]].to_string(index=False))
print(f"\n{len(long):,} observations, {len(cat)} series -> {OUT}")
