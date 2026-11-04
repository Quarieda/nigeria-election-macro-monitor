"""Election-window analysis for the dashboard.

1. Event study: path of each variable from 12 months before to 6 months after each election
   (2003-2023), measured as the change since the month before the window opens (k = -7),
   compared with the same-length change in 'normal' periods (no election within the span).
2. Structural counterfactual (VARX): endogenous y = [inflation, FX depreciation, FII, LII],
   exogenous ESI (plus FX regime dummies). Dynamic multipliers Phi_h * B give the response to a
   unit election-spending impulse; the counterfactual sets ESI = 0, holding all other shocks at
   their historical values. Residual bootstrap gives 90% bands.

Output: data/results/*.csv (also used by the dashboard).
Run from the project root:  python scripts/python/04_election_analysis.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.tsa.api import VAR

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "results"
OUT.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(20261103)

CFG = __import__("json").loads((ROOT / "config" / "pipeline.json").read_text(encoding="utf-8"))
P = pd.read_csv(ROOT / "data" / "processed" / "panel_monthly.csv", parse_dates=["date"], index_col="date")
# Estimation window from config/pipeline.json; months after it are monitoring data only.
P = P.loc[CFG["estimation_start"] + "-01":CFG["estimation_end"] + "-01"].copy()
P.index.freq = "MS"
elections = P.index[P.election_month == 1]
cycles = {d.year: d for d in elections}

VARS = {
    "inflation": ("inflation_yoy", "level", "Inflation (y/y)", "pp"),
    "fx": ("fx_ngn_usd", "logpct", "Naira per US dollar", "%"),
    "fii": ("FII", "level", "Fiscal Injection Index", "sd"),
    "lii": ("LII", "level", "Liquidity Injection Index", "sd"),
}
K = range(-12, 13)
BASE_K = -7


def change(series: pd.Series, how: str, t0: pd.Timestamp, t1: pd.Timestamp) -> float:
    if t0 not in series.index or t1 not in series.index:
        return np.nan
    a, b = series[t0], series[t1]
    return 100 * np.log(b / a) if how == "logpct" else b - a


# ---------------------------------------------------------------- 1. event study
rows = []


# "Normal times": anchor months at least 12 months away from any vote (elections are 48 months
# apart, so a span fully clear of elections hardly exists; this keeps ~half of all months).
def months_to_nearest_vote(t: pd.Timestamp) -> int:
    return min(abs((t.year - d.year) * 12 + t.month - d.month) for d in elections)

normal_anchors = [t for t in P.index
                  if months_to_nearest_vote(t) >= 12
                  and t + pd.DateOffset(months=-12) >= P.index[0]
                  and t + pd.DateOffset(months=12) <= P.index[-1]]

for key, (col, how, label, unit) in VARS.items():
    s = P[col]
    for k in K:
        vals = {}
        for yr, d in cycles.items():
            t0, t1 = d + pd.DateOffset(months=BASE_K), d + pd.DateOffset(months=k)
            vals[yr] = change(s, how, t0, t1)
            rows.append({"variable": key, "k": k, "series": str(yr), "value": vals[yr]})
        v = pd.Series(vals).dropna()
        normal = pd.Series([change(s, how, a + pd.DateOffset(months=BASE_K), a + pd.DateOffset(months=k))
                            for a in normal_anchors]).dropna()
        rows += [
            {"variable": key, "k": k, "series": "Election average", "value": v.mean()},
            {"variable": key, "k": k, "series": "Election min", "value": v.min()},
            {"variable": key, "k": k, "series": "Election max", "value": v.max()},
            {"variable": key, "k": k, "series": "Normal times", "value": normal.mean()},
        ]
event = pd.DataFrame(rows)
event.to_csv(OUT / "event_paths.csv", index=False, float_format="%.4f")

# window summary: run-up (k=-7 -> 0) and aftermath (k=0 -> +6), elections vs normal times
SEGMENTS = {"build_up": (BASE_K, 0, "Run-up to the vote (7 months)"),
            "after_vote": (0, 6, "Six months after the vote")}
summ = []
for key, (col, how, label, unit) in VARS.items():
    s = P[col]
    for seg, (k0, k1, seg_label) in SEGMENTS.items():
        el = pd.Series({yr: change(s, how, d + pd.DateOffset(months=k0), d + pd.DateOffset(months=k1))
                        for yr, d in cycles.items()}).dropna()
        nm = pd.Series([change(s, how, a + pd.DateOffset(months=k0), a + pd.DateOffset(months=k1))
                        for a in normal_anchors]).dropna()
        excess = el.mean() - nm.mean()
        se = np.sqrt(el.var(ddof=1) / len(el) + nm.var(ddof=1) / len(nm))
        summ.append({"variable": key, "segment": seg, "segment_label": seg_label, "cycle": "All",
                     "election_change": el.mean(), "normal_change": nm.mean(), "excess": excess,
                     "t_stat": excess / se, "cycles_above_normal": int((el > nm.mean()).sum()),
                     "cycles": len(el), "unit": unit})
        for yr, v in el.items():
            summ.append({"variable": key, "segment": seg, "segment_label": seg_label, "cycle": str(yr),
                         "election_change": v, "normal_change": nm.mean(), "excess": v - nm.mean(),
                         "t_stat": np.nan, "cycles_above_normal": np.nan, "cycles": 1, "unit": unit})
pd.DataFrame(summ).to_csv(OUT / "window_summary.csv", index=False, float_format="%.4f")
pd.DataFrame({"cycle": [str(y) for y in cycles], "vote_month": [d.strftime("%Y-%m-%d") for d in cycles.values()],
              "n_normal_anchors": len(normal_anchors)}).to_csv(OUT / "elections.csv", index=False)

# ---------------------------------------------------------------- 2. VARX counterfactual
ENDOG = ["inflation_yoy", "fx_depreciation_yoy", "FII", "LII"]
NAMES = ["inflation", "fx", "fii", "lii"]
EXOG = ["ESI", "d_fx_2016", "d_fx_2023", "d_fx_2024"]
data = P[ENDOG + EXOG].dropna()
Y, X = data[ENDOG], data[EXOG]
sel = VAR(Y, exog=X).select_order(maxlags=6)
p = int(max(1, sel.selected_orders["bic"]))
res = VAR(Y, exog=X).fit(p)
H = 24


def multipliers(coefs: np.ndarray, b: np.ndarray, h: int = H) -> np.ndarray:
    """Response of y_{t+s} to a unit ESI impulse at t (dynamic multipliers), shape (h+1, n)."""
    n = coefs.shape[1]
    Phi = [np.eye(n)]
    for s in range(1, h + 1):
        Phi.append(sum(Phi[s - j] @ coefs[j - 1] for j in range(1, min(s, len(coefs)) + 1)))
    return np.array([ph @ b for ph in Phi])


def esi_col(r) -> int:
    names = list(r.exog_names) if hasattr(r, "exog_names") else list(r.params.index)
    return [i for i, nm in enumerate(r.params.index) if nm == "ESI"][0]


b_hat = res.params.loc["ESI"].values
irf = multipliers(res.coefs, b_hat)

# residual bootstrap (recursive design)
B = int(CFG.get("bootstrap_reps", 500))
boot = np.empty((B, H + 1, len(ENDOG)))
resid = res.resid.values
fitted_start = Y.values[:p]
Xv = X.values[p:]
const = res.params.loc["const"].values
bx = res.params.loc[EXOG].values  # (k_exog, n)
for i in range(B):
    e = resid[rng.integers(0, len(resid), len(resid))]
    y = np.vstack([fitted_start, np.zeros((len(resid), len(ENDOG)))])
    for t in range(p, len(y)):
        y[t] = const + Xv[t - p] @ bx + sum(res.coefs[j] @ y[t - j - 1] for j in range(p)) + e[t - p]
    rb = VAR(pd.DataFrame(y, columns=ENDOG, index=Y.index), exog=X).fit(p)
    boot[i] = multipliers(rb.coefs, rb.params.loc["ESI"].values)
lo, hi = np.percentile(boot, [5, 95], axis=0)

irf_rows = []
for j, nm in enumerate(NAMES):
    cum = np.cumsum(irf[:, j]); cum_b = np.cumsum(boot[:, :, j], axis=1)
    clo, chi = np.percentile(cum_b, [5, 95], axis=0)
    for h in range(H + 1):
        irf_rows.append({"variable": nm, "h": h, "response": irf[h, j], "lo90": lo[h, j], "hi90": hi[h, j],
                         "cumulative": cum[h], "cum_lo90": clo[h], "cum_hi90": chi[h]})
pd.DataFrame(irf_rows).to_csv(OUT / "varx_irf.csv", index=False, float_format="%.5f")

# historical counterfactual: election contribution = sum_j M_j * ESI_{t-j}
esi = X["ESI"].values
M = multipliers(res.coefs, b_hat, h=len(esi))
contrib = np.array([sum(M[j] * esi[t - j] for j in range(t + 1)) for t in range(len(esi))])
cf = pd.DataFrame(index=Y.index)
for j, (nm, col) in enumerate(zip(NAMES, ENDOG)):
    cf[f"{nm}_actual"] = Y[col]
    cf[f"{nm}_election_contribution"] = contrib[:, j]
    cf[f"{nm}_no_election"] = Y[col] - contrib[:, j]
cf["ESI"] = X["ESI"]
cf.index.name = "date"
cf.to_csv(OUT / "counterfactual_paths.csv", float_format="%.4f")

# Table 5 analogue: average over election windows, baseline vs counterfactual
win = P.loc[Y.index, "election_window"] == 1
t5 = []
for nm in NAMES:
    a = cf.loc[win, f"{nm}_actual"].mean(); c = cf.loc[win, f"{nm}_no_election"].mean()
    t5.append({"variable": nm, "baseline_with_elections": a, "counterfactual_no_elections": c,
               "difference": a - c})
pd.DataFrame(t5).to_csv(OUT / "table5_counterfactual.csv", index=False, float_format="%.4f")

with open(OUT / "varx_model_info.txt", "w") as f:
    f.write(f"VARX lag order (BIC): {p}\nSample: {Y.index[0].date()} to {Y.index[-1].date()} ({len(Y)} obs)\n")
    f.write(f"Endogenous: {ENDOG}\nExogenous: {EXOG}\nBootstrap reps: {B}\n\n")
    f.write(str(res.params.loc[["ESI"]].T))

# ---------------------------------------------------------------- console summary
pd.set_option("display.width", 200)
print(f"VARX lag order (BIC) = {p}, obs = {len(Y)}")
print("\nWindow summary (pooled):")
s = pd.DataFrame(summ)
print(s[s.cycle == "All"].drop(columns=["segment_label"]).round(2).to_string(index=False))
print("\nVARX: impact and cumulative responses to a unit ESI impulse")
ir = pd.DataFrame(irf_rows)
print(ir[ir.h.isin([0, 1, 2, 3, 6, 12])].round(3).to_string(index=False))
print("\nCounterfactual (election-window averages):")
print(pd.DataFrame(t5).round(3).to_string(index=False))
