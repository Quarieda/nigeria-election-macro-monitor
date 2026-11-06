"""Build the monthly estimation panel and the three constructed indices (ESI, FII, LII).

Input : data/interim/series_native.csv, data/raw/cbn/api_*_auctions.json, data/raw/manual/election_dates.csv
Output: data/processed/panel_monthly.csv         (levels, transforms, indices, interpolation flags)
        data/processed/panel_dictionary.csv      (definition of every column)

Assumptions (documented in docs/assumptions.md)
- Sample 2000-01 .. 2024-12 (monthly fiscal data end Dec 2024; monthly CPI starts Jan 2000).
- Frequency conversion: rates -> monthly average; stocks -> end of month; flows -> monthly sum;
  annual fiscal series 2000-2009 -> monthly by Denton-Cholette (flat indicator), flagged.
- Stationary transforms use 12-month log changes (x100), which also remove seasonality.
- FII = recurrent expenditure only (no consistent subsidy series exists).
- LII = equal-weight average of standardised M2 growth, net OMO injection and net NTB injection.
- ESI = deterministic election-window profile (ramp-up 6 months, peak in election month, 2-month fade).
Run from the project root:  python scripts/python/03_build_panel.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
OUT.mkdir(parents=True, exist_ok=True)

CFG = json.loads((ROOT / "config" / "pipeline.json").read_text(encoding="utf-8"))
EST_START, EST_END = CFG["estimation_start"] + "-01", CFG["estimation_end"] + "-01"
# The panel runs to the last COMPLETE calendar month, so partial months of daily/weekly data
# (exchange rates, OMO/NTB auctions) never enter a monthly average or sum.
START = CFG["monitor_start"] + "-01"
END = (pd.Timestamp.today().to_period("M") - 1).to_timestamp().strftime("%Y-%m-%d")
IDX = pd.date_range(START, END, freq="MS")
BUFFER_START = "1998-01-01"   # extra history so 3-month averages and 12-month changes exist from Jan 2000
IDX_BUF = pd.date_range(BUFFER_START, END, freq="MS")

native = pd.read_csv(ROOT / "data" / "interim" / "series_native.csv", parse_dates=["date"])
S = lambda sid: native.loc[native.series_id == sid].set_index("date")["value"].sort_index()
dictionary: list[dict] = []


def describe(col, label, unit, construction):
    dictionary.append({"column": col, "label": label, "unit": unit, "construction": construction})


# ------------------------------------------------------------------ helpers
def denton_cholette(annual: pd.Series, months: pd.DatetimeIndex) -> pd.Series:
    """Distribute annual totals over months so each year sums to its total and the monthly path
    is as smooth as possible (minimise squared first differences). Flat indicator."""
    years = sorted(set(months.year) & set(annual.index.year))
    m = pd.DatetimeIndex([d for d in months if d.year in years])
    n, k = len(m), len(years)
    D = np.diff(np.eye(n), axis=0)                     # first-difference operator
    C = np.zeros((k, n))
    for i, y in enumerate(years):
        C[i, m.year == y] = 1.0
    a = np.array([annual[annual.index.year == y].iloc[0] for y in years])
    # KKT system: [2D'D C'; C 0][x; lam] = [0; a]
    K = np.block([[2 * D.T @ D, C.T], [C, np.zeros((k, k))]])
    sol = np.linalg.solve(K, np.concatenate([np.zeros(n), a]))
    return pd.Series(sol[:n], index=m)


def splice_monthly(sid_m: str, sid_a: str) -> tuple[pd.Series, pd.Series]:
    """Monthly actuals where available; Denton-interpolated annual totals before that."""
    actual = S(sid_m)
    first = actual.index.min()
    interp = denton_cholette(S(sid_a), IDX_BUF[IDX_BUF < first])
    out = actual.combine_first(interp).reindex(IDX_BUF)
    flag = pd.Series(out.index < first, index=IDX_BUF).astype(int)
    return out, flag


def yoy(x: pd.Series) -> pd.Series:
    return 100 * np.log(x).diff(12)


def z(x: pd.Series) -> pd.Series:
    s = x.loc[EST_START:EST_END]  # fixed reference window, so past index values do not move with new data
    return (x - s.mean()) / s.std()


AUCTION_CAP = 5e6  # NGN million (NGN 5 trillion) per auction record
CORRECTIONS: list[dict] = []


def auction_flows(fname: str) -> pd.DataFrame:
    """Monthly sales and maturities of bills; maturities rebuilt from each issue's maturity date."""
    a = pd.DataFrame(json.loads((RAW / "cbn" / fname).read_text(encoding="utf-8")))
    a["issue"] = pd.to_datetime(a.auctionDate, format="%B-%d-%Y")
    a["mature"] = pd.to_datetime(a.maturityDate, format="%B-%d-%Y", errors="coerce")
    a["amt"] = pd.to_numeric(a.totalSuccessful, errors="coerce")
    a = a.dropna(subset=["amt"])
    # Unit screen: some CBN auction records are entered in NGN thousands instead of NGN millions (1,000x too
    # large; e.g. NTB May 2014 and Sep 2016, OMO Nov 2025 and Jun 2026). Genuine single auctions stay below
    # NGN 4 trillion, so a record above AUCTION_CAP, or more than 50x the amount offered, is divided by 1,000
    # until it passes. Every correction is logged to data/processed/auction_corrections.csv.
    offered = pd.to_numeric(a.amtOffered, errors="coerce")
    orig = a.amt.copy()
    for _ in range(3):
        bad = (a.amt > AUCTION_CAP) | ((offered > 0) & (a.amt > 50 * offered) & (a.amt > 1e5))
        a.loc[bad, "amt"] = a.loc[bad, "amt"] / 1000
    fixed = a.amt != orig
    CORRECTIONS.extend({"file": fname, "auction_date": d.strftime("%Y-%m-%d"), "tenor": tn,
                        "reported_ngn_million": o, "used_ngn_million": u}
                       for d, tn, o, u in zip(a.issue[fixed], a.tenor[fixed], orig[fixed], a.amt[fixed]))
    # where the maturity date is missing, use the tenor in days
    tenor = pd.to_numeric(a.tenor.astype(str).str.extract(r"(\d+)")[0], errors="coerce")
    a["mature"] = a.mature.fillna(a.issue + pd.to_timedelta(tenor, unit="D"))
    sales = a.groupby(a.issue.dt.to_period("M"))["amt"].sum()
    mats = a.dropna(subset=["mature"]).groupby(a.mature.dt.to_period("M"))["amt"].sum()
    df = pd.DataFrame({"sales": sales, "maturities": mats}).fillna(0.0)
    df.index = df.index.to_timestamp()
    return df.reindex(IDX_BUF).fillna(0.0)


# ------------------------------------------------------------------ panel
P = pd.DataFrame(index=IDX_BUF)

# Prices
P["inflation_yoy"] = S("inflation_yoy").reindex(IDX_BUF)
P["cpi_index"] = S("cpi_index").reindex(IDX_BUF)
P["inflation_mom"] = 100 * np.log(P.cpi_index).diff()
describe("inflation_yoy", "Headline inflation, year-on-year", "percent", "Published (NBS via CBN)")
describe("cpi_index", "Composite CPI", "Dec 2024 = 100", "Published (NBS via CBN)")
describe("inflation_mom", "Headline inflation, month-on-month", "percent (log x100)", "100*dlog(CPI)")

# Exchange rate
P["fx_ngn_usd"] = S("fx_official_avg").reindex(IDX_BUF)
P["fx_depreciation_yoy"] = yoy(P.fx_ngn_usd)
describe("fx_ngn_usd", "Official exchange rate, monthly average", "NGN per USD", "CBN ASB D.4.1")
describe("fx_depreciation_yoy", "Naira depreciation, year-on-year", "percent (log x100)",
         "100*[log FX_t - log FX_t-12]; positive = depreciation")

# Money
for sid in ["m2", "m3", "base_money"]:
    P[sid] = S(sid).reindex(IDX_BUF)
    P[f"{sid}_growth_yoy"] = yoy(P[sid])
    describe(sid, sid.upper().replace("_", " "), "NGN million", "CBN money & credit, end of month")
    describe(f"{sid}_growth_yoy", f"{sid.upper()} growth, year-on-year", "percent (log x100)",
             "100*12-month log change")

# OMO / NTB: net liquidity injection = maturities - new sales (positive = injection)
for key, fname in [("omo", "api_omo_auctions.json"), ("ntb", "api_ntb_auctions.json")]:
    f = auction_flows(fname)
    P[f"{key}_sales"] = f.sales
    P[f"{key}_maturities"] = f.maturities
    P[f"{key}_net_injection"] = f.maturities - f.sales
    # scale: 12-month cumulated net injection as % of M2 (12 months earlier)
    P[f"{key}_net_injection_pct_m2"] = 100 * P[f"{key}_net_injection"].rolling(12).sum() / P.m2.shift(12)
    describe(f"{key}_sales", f"{key.upper()} sales (successful bids)", "NGN million", "Sum over auctions in month")
    describe(f"{key}_maturities", f"{key.upper()} maturities", "NGN million",
             "Issues summed by their maturity month")
    describe(f"{key}_net_injection", f"{key.upper()} net liquidity injection", "NGN million",
             "maturities - sales (positive = liquidity injected)")
    describe(f"{key}_net_injection_pct_m2", f"{key.upper()} net injection, 12-month sum, % of M2",
             "percent", "100 * 12m sum of net injection / M2(t-12)")

# Fiscal (monthly from 2010, Denton-interpolated annual before)
fiscal = [
    ("recurrent_exp", "fgn_recurrent_expenditure_m", "fgn_recurrent_expenditure_a", "FGN recurrent expenditure"),
    ("total_exp", "fgn_total_expenditure_m", "fgn_total_expenditure_a", "FGN total expenditure"),
    ("capital_exp", "fgn_capital_expenditure_m", "fgn_capital_expenditure_a", "FGN capital expenditure"),
    ("retained_rev", "fgn_retained_revenue_m", "fgn_retained_revenue_a", "FGN retained revenue"),
    ("fiscal_balance", "fgn_fiscal_balance_m", "fgn_overall_balance_a", "FGN fiscal balance (deficit < 0)"),
    ("faac", "faac_distributable_m", "faac_total_a", "FAAC distributable pool"),
]
for col, sm, sa, label in fiscal:
    x, flag = splice_monthly(sm, sa)
    P[col], P[f"{col}_interp"] = x, flag
    describe(col, label, "NGN million", f"Monthly {sm} from 2010; Denton-Cholette of {sa} before")
    describe(f"{col}_interp", f"{label}: interpolated flag", "0/1", "1 = value interpolated from annual total")

for col in ["recurrent_exp", "total_exp", "faac"]:
    P[f"{col}_growth_yoy"] = yoy(P[col].rolling(3).mean().where(lambda s: s > 0))
    describe(f"{col}_growth_yoy", f"{col} growth, year-on-year (3-month average)", "percent (log x100)",
             "100*12-month log change of 3-month moving average")

# Deficit as share of 12-month expenditure (sign: deficit positive)
P["deficit_pct_exp"] = -100 * P.fiscal_balance.rolling(12).sum() / P.total_exp.rolling(12).sum()
describe("deficit_pct_exp", "FGN deficit, 12-month sum, % of expenditure", "percent",
         "-100 * 12m sum of balance / 12m sum of expenditure (positive = deficit)")

# Controls
P["oil_price"] = S("crude_oil_price").reindex(IDX_BUF)
P["mpr"] = S("mpr").reindex(IDX_BUF)
describe("oil_price", "Crude oil price (Bonny Light)", "USD per barrel", "CBN API (from 2006)")
describe("mpr", "Monetary policy rate", "percent", "CBN API (from 2006)")

# Monitoring series and candidate controls. The model does not use them, so they leave the paper's results unchanged.
# Updated automatically from CBN APIs: external reserves (GetAllReserves) and interbank liquidity (banks' balance at
# the CBN from GetAllFinancialData). Hand-compiled (02b_import_manual_series.py): ASI, FAAC shared (OAGF), GDP, and
# reserves before the CBN daily series starts (Apr 2006).
def cbn_daily(fname: str, date_col: str, value_col: str, scale: float) -> pd.Series:
    """Daily CBN API series: dd/mm/yyyy dates; on duplicate dates keep the latest record (highest id)."""
    d = pd.DataFrame(json.loads((RAW / "cbn" / fname).read_text(encoding="utf-8")))
    d["date"] = pd.to_datetime(d[date_col], format="%d/%m/%Y", errors="coerce")
    d["v"] = pd.to_numeric(d[value_col], errors="coerce") / scale
    d = d.dropna(subset=["date"]).sort_values(["date", "id"]).drop_duplicates("date", keep="last")
    return d.set_index("date").v


MAN = ROOT / "data" / "interim" / "manual"
rd = lambda f: pd.read_csv(MAN / f, parse_dates=["date"]).set_index("date").sort_index()

# External reserves, USD million, end of month: CBN daily gross reserves from Apr 2006, the workbook before that
res_d = cbn_daily("api_external_reserves_daily.json", "moveDate", "gross", 1e6)
res_m = res_d.groupby(res_d.index.to_period("M")).last()
res_m.index = res_m.index.to_timestamp()
if (MAN / "external_reserves_monthly.csv").exists():
    early = rd("external_reserves_monthly.csv").ext_reserves_usd_m
    res_m = res_m.combine_first(early[early.index < res_m.index.min()])
P["ext_reserves"] = res_m.reindex(IDX_BUF)
P["ext_reserves_growth_yoy"] = yoy(P.ext_reserves)
describe("ext_reserves", "Gross external reserves, end of month", "USD million",
         "CBN API GetAllReserves (daily gross, last value of the month) from Apr 2006; hand-compiled workbook before")
describe("ext_reserves_growth_yoy", "External reserves, year-on-year", "percent (log x100)", "100*12-month log change")

# Interbank liquidity, NGN billion: monthly average of banks' opening balance at the CBN (= previous working day's
# closing balance). Exact zeros sit between balances of NGN 50-300 bn and are blank records, so they are treated
# as missing; small negative balances are kept. Months with fewer than 5 records are left empty.
ibl = cbn_daily("api_cbn_daily_operations.json", "recDate", "opeBal", 1e3)
ibl = ibl.mask(ibl == 0)
g = ibl.groupby(ibl.index.to_period("M"))
ibl_m = g.mean().where(g.count() >= 5)
ibl_m.index = ibl_m.index.to_timestamp()
# The CBN feed has gaps (Aug 2010 - Feb 2011, Aug 2014, Oct 2022); those months come from the hand-compiled daily
# closing balances, which match the CBN series (same balance, one day apart; monthly correlation 0.96).
if (MAN / "interbank_balances_daily.csv").exists():
    wb = rd("interbank_balances_daily.csv").net_industry
    wg = wb.groupby(wb.index.to_period("M"))
    wb_m = wg.mean().where(wg.count() >= 5)
    wb_m.index = wb_m.index.to_timestamp()
    ibl_m = ibl_m.combine_first(wb_m)
P["interbank_net_bal"] = ibl_m.reindex(IDX_BUF)
describe("interbank_net_bal", "Interbank liquidity: banks' net balance at the CBN", "NGN billion",
         "CBN API GetAllFinancialData, monthly average of daily opening balances (previous day's closing), from "
         "Nov 2009; months the feed misses filled from the hand-compiled daily closing balances; zero records treated as missing")

if MAN.exists():
    P["asi"] = rd("asi_monthly.csv").asi.reindex(IDX_BUF)
    P["asi_growth_yoy"] = yoy(P.asi)
    P["faac_shared"] = rd("faac_shared_monthly.csv").faac_shared.reindex(IDX_BUF)
    describe("asi", "NGX All-Share Index", "index points", "Hand-compiled (v3 update workbook), monthly")
    describe("asi_growth_yoy", "All-Share Index, year-on-year", "percent (log x100)", "100*12-month log change")
    describe("faac_shared", "FAAC amount shared (OAGF)", "NGN million",
             "Office of the Accountant-General of the Federation, via the v3 update workbook (entered in NGN billion) "
             "from Jul 2023; a different measure from the CBN distributable pool (faac), kept separate")
    gdp = pd.read_csv(MAN / "gdp_quarterly.csv")
    gdp["govt_consumption_pct_ngdp"] = 100 * gdp.govt_consumption / gdp.ngdp
    gdp.round({"govt_consumption_pct_ngdp": 4}).to_csv(OUT / "gdp_quarterly.csv", index=False)  # full precision
else:
    print("NOTE: data/interim/manual not found; run 02b_import_manual_series.py to add the hand-compiled series.")

# ------------------------------------------------------------------ indices
# FII: recurrent expenditure only (subsidy series not available consistently)
P["FII"] = z(P.recurrent_exp_growth_yoy)
describe("FII", "Fiscal Injection Index", "standard deviations",
         "z-score of recurrent expenditure growth (yoy, 3m avg); subsidies excluded (no consistent data)")

# LII: equal-weight average of standardised components
P["LII"] = pd.concat([z(P.m2_growth_yoy), z(P.omo_net_injection_pct_m2),
                      z(P.ntb_net_injection_pct_m2)], axis=1).mean(axis=1, skipna=False)
describe("LII", "Liquidity Injection Index", "standard deviations",
         "mean of z(M2 growth), z(net OMO injection % M2), z(net NTB injection % M2)")

# ESI: election-window profile
el = pd.read_csv(RAW / "manual" / "election_dates.csv", parse_dates=["date"]).dropna(subset=["date"])
first_vote = el.groupby("cycle").date.min().dt.to_period("M").dt.to_timestamp()
profile = {-6: 1 / 6, -5: 2 / 6, -4: 3 / 6, -3: 4 / 6, -2: 5 / 6, -1: 1.0, 0: 1.0, 1: 0.5, 2: 0.25}
esi = pd.Series(0.0, index=IDX_BUF)
window = pd.Series(0, index=IDX_BUF)
for cyc, d in first_vote.items():
    for k, w in profile.items():
        t = d + pd.DateOffset(months=k)
        if t in esi.index:
            esi[t] = max(esi[t], w)
            window[t] = 1
P["ESI"], P["election_window"] = esi, window
P["election_month"] = P.index.isin(first_vote.values).astype(int)
describe("ESI", "Election Spending Index", "0-1",
         "Profile around first general-election month: linear ramp from t-6, peak t-1..t, 0.5 at t+1, 0.25 at t+2")
describe("election_window", "Election window dummy", "0/1", "1 from t-6 to t+2 around each election")
describe("election_month", "Election month dummy", "0/1", "1 in month of first general-election vote")

# Structural-break dummies for FX regime changes
for name, date in [("d_fx_2016", "2016-06-01"), ("d_fx_2023", "2023-06-01"), ("d_fx_2024", "2024-02-01")]:
    P[name] = (P.index >= date).astype(int)
    describe(name, f"FX regime dummy from {date[:7]}", "0/1", "Step dummy")

# ------------------------------------------------------------------ write
P = P.loc[START:END]
P["in_model_sample"] = ((P.index >= EST_START) & (P.index <= EST_END)).astype(int)
describe("in_model_sample", "Inside the estimation window", "0/1",
         f"1 from {CFG['estimation_start']} to {CFG['estimation_end']} (config/pipeline.json); later months are monitoring only")
P.index.name = "date"
P.to_csv(OUT / "panel_monthly.csv", float_format="%.6g")
pd.DataFrame(dictionary).to_csv(OUT / "panel_dictionary.csv", index=False)
pd.DataFrame(CORRECTIONS, columns=["file", "auction_date", "tenor", "reported_ngn_million", "used_ngn_million"]) \
    .to_csv(OUT / "auction_corrections.csv", index=False)
print(f"Auction unit corrections: {len(CORRECTIONS)} records (data/processed/auction_corrections.csv)")

core = ["ESI", "inflation_yoy", "fx_depreciation_yoy", "FII", "LII"]
est = P[P.in_model_sample == 1]
print(f"Panel {START[:7]}..{END[:7]}; estimation window {EST_START[:7]}..{EST_END[:7]} ({len(est)} months)")
print(est[core].describe().T[["count", "mean", "std", "min", "max"]].round(2))
print("\nLatest month available for each core series:")
print(P[core].apply(lambda s: s.last_valid_index().strftime("%Y-%m") if s.notna().any() else "none").to_string())
