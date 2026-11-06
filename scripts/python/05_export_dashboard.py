"""Export tidy, compact CSV files for the published dashboard (data/results/dashboard/).
Run from the project root after 04_election_analysis.py:  python scripts/python/05_export_dashboard.py
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "data" / "results"
OUT = RES / "dashboard"
OUT.mkdir(parents=True, exist_ok=True)

P = pd.read_csv(ROOT / "data" / "processed" / "panel_monthly.csv", parse_dates=["date"])
# History runs to the latest complete month (monitoring); in_model_sample marks the estimation window.
hist = P[["date", "inflation_yoy", "fx_ngn_usd", "fx_depreciation_yoy", "FII", "LII", "ESI", "election_window",
          "in_model_sample"]].copy()
hist = hist.dropna(subset=["inflation_yoy", "fx_ngn_usd", "FII", "LII"], how="all")
hist["date"] = hist.date.dt.strftime("%Y-%m-%d")
hist.round(4).to_csv(OUT / "history_monthly.csv", index=False)

pd.read_csv(RES / "event_paths.csv").round(4).to_csv(OUT / "event_paths.csv", index=False)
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
import json
import numpy as np

CFG = json.loads((ROOT / "config" / "pipeline.json").read_text(encoding="utf-8"))
vote_date = pd.Timestamp(CFG["next_vote_date"])
vote = vote_date.to_period("M").to_timestamp()
S = P.set_index("date")
WATCH = {"inflation": ("inflation_yoy", "level"), "fx": ("fx_ngn_usd", "logpct"),
         "fii": ("FII", "level"), "lii": ("LII", "level")}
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

for f in sorted(OUT.glob("*.csv")):
    print(f"{f.name:28s} {f.stat().st_size/1024:7.1f} KB")
