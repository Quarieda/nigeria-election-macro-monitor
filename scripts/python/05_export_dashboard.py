"""Export tidy, compact CSV files for the published dashboard (data/results/dashboard/).
Run from the project root after 04_election_analysis.py:  python scripts/python/05_export_dashboard.py

Monitoring-only series (hand-compiled, not in the model) get their election event paths computed here, by the
same method as 04_election_analysis.py, and appended to the dashboard's event_paths.csv. The paper's own
results files in data/results/ are left untouched.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "data" / "results"
OUT = RES / "dashboard"
OUT.mkdir(parents=True, exist_ok=True)

P = pd.read_csv(ROOT / "data" / "processed" / "panel_monthly.csv", parse_dates=["date"])

# Month-on-month naira depreciation (log percent of the monthly average): shows turns that the year-on-year rate hides.
P["fx_depreciation_mom"] = 100 * np.log(P.fx_ngn_usd / P.fx_ngn_usd.shift(1))

# Fiscal injection proxy (monitoring only; the model keeps FII). The FII needs monthly FGN recurrent spending, which
# CBN stopped publishing after December 2024. FAAC distributions are the closest monthly fiscal flow still released:
# growth (year-on-year, 3-month average, log percent) of the CBN FAAC distributable pool to December 2024, then of the
# OAGF amount shared from January 2025, standardised on the CBN series over 2010-2024 (monthly data; earlier
# values are interpolated from annual totals). Over 2010-2024 its correlation with recurrent-spending growth is
# only about 0.2-0.4, so it shows the direction of fiscal flows, not the FII itself.
def _g(s: pd.Series) -> pd.Series:
    return 100 * np.log(s.where(s > 0).rolling(3).mean()).diff(12)
if {"faac", "faac_shared"} <= set(P.columns):
    g_cbn, g_oagf = _g(P.faac), _g(P.faac_shared)
    ref = g_cbn[(P.date >= "2010-01-01") & (P.date <= "2024-12-01")]
    g = g_cbn.where(P.date <= "2024-12-01", g_oagf)
    P["FII_proxy"] = (g - ref.mean()) / ref.std()
    # The same flows in plain naira for the dashboard card (dec 2026: readers found the standardised index unreadable).
    # faac_3m: 3-month average amount, NGN billion; each source is averaged on its own before splicing, and the CBN
    # pool only where it is genuine monthly data (2010 onwards), so past cycles start with 2011. faac_yoy: the
    # unstandardised growth behind FII_proxy (log percent), used for the warning signal.
    m = P.faac.where(P.get("faac_interp", 0) != 1)
    p3, o3 = m.rolling(3).mean() / 1e3, P.faac_shared.rolling(3).mean() / 1e3
    P["faac_3m"] = p3.where(P.date <= "2024-12-01", o3)
    P["faac_shared_bn"] = P.faac_shared / 1e3
    P["faac_yoy"] = g

# Broad money (M3) and its parts, NGN trillion (non-bank OMO bills in NGN billion, as they were near zero in 2025), for the M3 card. OMO bills held by non-banks ("CBN bills" in the
# monetary survey) count in M3 but are not in the panel, so they are read from the CBN money and credit feed.
mc = ROOT / "data" / "raw" / "cbn" / "api_money_credit_monthly.json"
if mc.exists():
    q = pd.DataFrame(json.loads(mc.read_text(encoding="utf-8")))
    q["date"] = pd.to_datetime(q.tyear.astype(str) + "-" + q.tmonth.astype(str) + "-01", format="%Y-%m-%d", errors="coerce")
    q = q.dropna(subset=["date"])
    q = q.drop_duplicates("date", keep="last").set_index("date")
    for src, out in [("moneySupply_M3", "m3_tn"), ("cbnBills", "omo_nonbank_bn"), ("baseMoney", "base_money_tn"),
                     ("netForeignAssets", "nfa_tn"), ("netDomesticAssets", "nda_tn")]:
        P[out] = P.date.map(pd.to_numeric(q[src], errors="coerce") / (1e3 if out.endswith("_bn") else 1e6))

# FGN finances, 12-month totals in NGN trillion (CBN monthly FGN finances; end December 2024 when CBN stopped the
# table). Deficit is shown positive. Monitoring only.
for col, out in [("recurrent_exp", "fgn_recurrent_12m"), ("capital_exp", "fgn_capital_12m"), ("fiscal_balance", "fgn_deficit_12m")]:
    if col in P.columns:
        x = P[col].rolling(12, min_periods=12).sum() / 1e6
        P[out] = -x if col == "fiscal_balance" else x

# History runs to the latest complete month (monitoring); in_model_sample marks the estimation window.
EXTRA = [c for c in ["ext_reserves", "interbank_net_bal", "fx_depreciation_mom", "FII_proxy", "faac_3m",
                     "faac_shared_bn", "faac_yoy", "m3_tn", "omo_nonbank_bn", "base_money_tn", "nfa_tn", "nda_tn",
                     "fgn_recurrent_12m", "fgn_capital_12m", "fgn_deficit_12m"] if c in P.columns]
hist = P[["date", "inflation_yoy", "fx_ngn_usd", "fx_depreciation_yoy", "FII", "LII", *EXTRA, "ESI", "election_window",
          "in_model_sample"]].copy()
hist = hist.dropna(subset=["inflation_yoy", "fx_ngn_usd", "FII", "LII"], how="all")
hist["date"] = hist.date.dt.strftime("%Y-%m-%d")
hist.round(4).to_csv(OUT / "history_monthly.csv", index=False)

CFG = json.loads((ROOT / "config" / "pipeline.json").read_text(encoding="utf-8"))
S = P.set_index("date")
BASE_K = -7

# Event paths for monitoring-only series, as in 04_election_analysis.py: change since k = -7 for each past
# cycle inside the estimation window, the cycles' average, min and max, and the normal-times average.
EST = S.loc[CFG["estimation_start"] + "-01":CFG["estimation_end"] + "-01"]
votes = EST.index[EST.election_month == 1]
gap = lambda t: min(abs((t.year - d.year) * 12 + t.month - d.month) for d in votes)
EXTRA_EVENTS = {k: v for k, v in {"ibl": ("interbank_net_bal", "level"), "res": ("ext_reserves", "logpct"),
                                   "fiip": ("faac_3m", "logpct")}.items() if v[0] in S.columns}
ev_rows = []
for key, (col, how) in EXTRA_EVENTS.items():
    s = EST[col].dropna()
    ch = lambda t0, t1: (np.nan if t0 not in s.index or t1 not in s.index
                         else 100 * np.log(s[t1] / s[t0]) if how == "logpct" else s[t1] - s[t0])
    anchors = [t for t in s.index if gap(t) >= 12 and t + pd.DateOffset(months=-12) >= s.index[0]
               and t + pd.DateOffset(months=12) <= s.index[-1]]
    for k in range(-12, 13):
        vals = pd.Series({str(d.year): ch(d + pd.DateOffset(months=BASE_K), d + pd.DateOffset(months=k)) for d in votes})
        ev_rows += [{"variable": key, "k": k, "series": c, "value": v} for c, v in vals.items()]
        v = vals.dropna()
        nm = pd.Series([ch(a + pd.DateOffset(months=BASE_K), a + pd.DateOffset(months=k)) for a in anchors]).dropna()
        ev_rows += [{"variable": key, "k": k, "series": "Election average", "value": v.mean()},
                    {"variable": key, "k": k, "series": "Election min", "value": v.min()},
                    {"variable": key, "k": k, "series": "Election max", "value": v.max()},
                    {"variable": key, "k": k, "series": "Normal times", "value": nm.mean()}]
pd.concat([pd.read_csv(RES / "event_paths.csv"), pd.DataFrame(ev_rows)]).round(4)     .to_csv(OUT / "event_paths.csv", index=False)
pd.read_csv(RES / "window_summary.csv").round(4).to_csv(OUT / "window_summary.csv", index=False)
pd.read_csv(RES / "varx_irf.csv").round(5).to_csv(OUT / "varx_irf.csv", index=False)
pd.read_csv(RES / "table5_counterfactual.csv").round(4).to_csv(OUT / "counterfactual_table.csv", index=False)
pd.read_csv(RES / "elections.csv").to_csv(OUT / "elections.csv", index=False)

cf = pd.read_csv(RES / "counterfactual_paths.csv")
long = []
for v in ["inflation", "fx", "fii", "lii"]:
    d = cf[["date", f"{v}_actual", f"{v}_no_election", f"{v}_election_contribution"]].copy()
    d.columns = ["date", "actual", "no_election", "election_contribution"]
    d.insert(1, "variable", v)
    long.append(d)
pd.concat(long).round(4).to_csv(OUT / "counterfactual_paths.csv", index=False)

# Next-election watch: the current cycle measured exactly like event_paths.csv (change since k = -7,
# log-percent for the naira, level change otherwise), using monitoring data up to the latest release.
vote_date = pd.Timestamp(CFG["next_vote_date"])
vote = vote_date.to_period("M").to_timestamp()
WATCH = {"inflation": ("inflation_yoy", "level"), "fx": ("fx_ngn_usd", "logpct"),
         "fii": ("FII", "level"), "lii": ("LII", "level"), **EXTRA_EVENTS}
watch = []
for key, (col, how) in WATCH.items():
    s = S[col].dropna()
    t0 = vote + pd.DateOffset(months=-7)
    if t0 not in s.index:
        continue
    for k in range(-12, 13):
        t = vote + pd.DateOffset(months=k)
        if t not in s.index:
            continue
        a, b = s[t0], s[t]
        watch.append({"variable": key, "k": k, "date": t.strftime("%Y-%m-%d"),
                      "value": 100 * np.log(b / a) if how == "logpct" else b - a})
pd.DataFrame(watch, columns=["variable", "k", "date", "value"]).round(4).to_csv(OUT / "watch_next.csv", index=False)
pd.DataFrame({"vote_month": [vote.strftime("%Y-%m-%d")], "vote_date": [vote_date.strftime("%Y-%m-%d")],
              "cycle": [str(vote.year)]}).to_csv(OUT / "next_vote.csv", index=False)

# Daily official naira rate (CBN central rate, US dollar) from January 2025 to the latest day published, including
# the current, incomplete month: the monthly panel stops at the last complete month and would hide recent turns.
fxd = pd.DataFrame(json.loads((ROOT / "data" / "raw" / "cbn" / "api_exchange_rates_daily.json").read_text(encoding="utf-8")))
fxd = fxd[fxd.currency.str.strip().str.upper() == "US DOLLAR"]
fxd = fxd.assign(date=pd.to_datetime(fxd.ratedate, errors="coerce"), rate=pd.to_numeric(fxd.centralrate, errors="coerce"))
fxd = fxd.dropna(subset=["date", "rate"]).groupby("date").rate.mean().sort_index()
fxd = fxd.rename("rate").to_frame()
# BDC (parallel-market) rate from the hand-compiled workbook, where available (02b_import_manual_series.py).
wb = ROOT / "data" / "interim" / "manual" / "fx_daily_workbook.csv"
if wb.exists():
    w = pd.read_csv(wb, parse_dates=["date"]).set_index("date")
    fxd = fxd.join(w[["bdc"]], how="outer")
fxd = fxd[(fxd.index >= "2025-01-01") & (fxd.index <= pd.Timestamp.today().normalize())]
fxd.reset_index().assign(date=lambda d: d.date.dt.strftime("%Y-%m-%d")).round(4).to_csv(OUT / "fx_daily.csv", index=False)

# Public debt (DMO quarterly reports, 01b_fetch_dmo.py): external and domestic stock of the FGN, States and FCT.
dmo = ROOT / "data" / "interim" / "dmo_public_debt_quarterly.csv"
if dmo.exists():
    q = pd.read_csv(dmo, parse_dates=["quarter_end"]).sort_values("quarter_end")
    debt = pd.DataFrame({
        "date": q.quarter_end.dt.strftime("%Y-%m-%d"),
        "external_trn": q.external_ngn_m / 1e6, "domestic_trn": q.domestic_ngn_m / 1e6, "total_trn": q.total_ngn_m / 1e6,
        "external_usd_bn": q.external_usd_m / 1e3, "total_usd_bn": q.total_usd_m / 1e3,
        "external_share": 100 * q.external_ngn_m / q.total_ngn_m})
    debt.round(4).to_csv(OUT / "debt.csv", index=False)

# Election-pressure scenarios for the Projection tab: start from the latest published month and add, for each past
# cycle, the change it showed from the same point of its own cycle (inflation in points, the naira in log percent).
# They show what past elections did next; they are not model forecasts.
EV = pd.read_csv(RES / "event_paths.csv")
CYC = ["2003", "2007", "2011", "2015", "2019", "2023"]
scen = []
for v, col, var, how in [("infl", "inflation_yoy", "inflation", "level"), ("fx", "fx_ngn_usd", "fx", "logpct")]:
    s = S[col].dropna()
    t0 = s.index[-1]
    k0 = (t0.year - vote.year) * 12 + t0.month - vote.month
    if k0 > 6:
        continue
    e = EV[(EV.variable == var) & EV.series.isin(CYC)].pivot(index="k", columns="series", values="value")
    for k in range(k0, 7):
        d = e.loc[k] - e.loc[k0]
        paths = s[t0] + d if how == "level" else s[t0] * np.exp(d / 100)
        row = {"variable": v, "k": k, "date": (vote + pd.DateOffset(months=k)).strftime("%Y-%m-%d"),
               "avg": paths.mean(), "low": paths.min(), "high": paths.max()}
        row.update({f"c{c}": paths[c] for c in CYC})
        scen.append(row)
pd.DataFrame(scen).round(4).to_csv(OUT / "scenarios.csv", index=False)

for f in sorted(OUT.glob("*.csv")):
    print(f"{f.name:28s} {f.stat().st_size/1024:7.1f} KB")
