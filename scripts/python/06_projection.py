"""Conditional projection of inflation and the naira to the next election, given election spending.

Model: the paper's VARX (04_election_analysis.py), re-estimated identically on the estimation window:
    y_t = c + A_1 y_{t-1} + ... + A_p y_{t-p} + B x_t + u_t,   u_t ~ N(0, Sigma),
    y = [inflation_yoy, fx_depreciation_yoy, FII, LII],  x = [ESI, FX regime dummies].

Projection
1. Start from the last month in which all four variables are observed (Dec 2024; monthly FGN fiscal data stop
   there). Election spending follows the ESI profile around the next vote (config next_vote_date); the regime
   dummies stay switched on.
2. Condition on everything published since: the projection must reproduce observed inflation, depreciation and
   LII month by month. The structural shocks consistent with those observations are their conditional mean
   under Gaussian shocks (Waggoner-Zha style): e_hat = R_c' (R_c R_c')^-1 (y_obs - m_c), where m is the
   no-shock path and R maps orthogonalised shocks to outcomes. FII after Dec 2024 is inferred, not observed.
3. Uncertainty: conditional variance of the remaining shocks, R_u (I - R_c'(R_c R_c')^-1 R_c) R_u'. Parameter
   uncertainty is not included, so the bands are a lower bound.
4. Election contribution: sum_j M_j ESI_{t-j} with dynamic multipliers M_j, holding every other shock fixed
   (the paper's counterfactual). The dashboard scales it for spending scenarios: path(l) = mean + (l - 1) * contribution.

Specifications (first argument):
  paper    the paper's single Election Spending Index (ESI): ramp from 6 months before the vote, fading 2 months after
  prepost  test version: PRE (the same ramp up to the vote) and POST (1 in the post_vote_months after the vote),
           so the model can estimate a pre-vote effect and a separate post-vote catch-up
The projection runs to projection_months_after_vote after the vote (config/pipeline.json).

Output: data/results/projection.csv (paper) or projection_prepost.csv, copied to data/results/dashboard/.
The paper's results files are not touched. Run from the project root after 04:
    python scripts/python/06_projection.py [paper|prepost]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.tsa.api import VAR

ROOT = Path(__file__).resolve().parents[2]
CFG = json.loads((ROOT / "config" / "pipeline.json").read_text(encoding="utf-8"))
P = pd.read_csv(ROOT / "data" / "processed" / "panel_monthly.csv", parse_dates=["date"], index_col="date")
P.index.freq = "MS"

SPEC = sys.argv[1] if len(sys.argv) > 1 else "paper"
ENDOG = ["inflation_yoy", "fx_depreciation_yoy", "FII", "LII"]
DUMMIES = ["d_fx_2016", "d_fx_2023", "d_fx_2024"]
ELECT = {"paper": ["ESI"], "prepost": ["PRE", "POST"]}[SPEC]       # election regressors
EXOG = ELECT + DUMMIES
OBSERVED = ["inflation_yoy", "fx_depreciation_yoy", "LII"]          # conditioning set after the start month
AFTER = int(CFG.get("projection_months_after_vote", 6))
POST_LEN = int(CFG.get("post_vote_months", 6))

# election profiles by month relative to the vote (k = 0 is the vote month)
ESI_PROFILE = {-6: 1 / 6, -5: 2 / 6, -4: 3 / 6, -3: 4 / 6, -2: 5 / 6, -1: 1.0, 0: 1.0, 1: 0.5, 2: 0.25}  # as 03_build_panel
PROFILES = {"ESI": lambda k: ESI_PROFILE.get(k, 0.0),
            "PRE": lambda k: ESI_PROFILE.get(k, 0.0) if k <= 0 else 0.0,
            "POST": lambda k: 1.0 if 1 <= k <= POST_LEN else 0.0}
vote_date = pd.Timestamp(CFG["next_vote_date"])
vote = vote_date.to_period("M").to_timestamp()
el = pd.read_csv(ROOT / "data" / "raw" / "manual" / "election_dates.csv", parse_dates=["date"]).dropna(subset=["date"])
votes = sorted(set(el.groupby("cycle").date.min().dt.to_period("M").dt.to_timestamp()) | {vote})
k_near = lambda t: min(((t.year - d.year) * 12 + t.month - d.month for d in votes), key=abs)
for col in ["PRE", "POST"]:
    P[col] = [PROFILES[col](k_near(t)) for t in P.index]

# ---------------------------------------------------------------- 1. the paper's model, same sample and lag rule
est = P.loc[CFG["estimation_start"] + "-01":CFG["estimation_end"] + "-01", ENDOG + EXOG].dropna()
sel = VAR(est[ENDOG], exog=est[EXOG]).select_order(maxlags=6)
p = int(max(1, sel.selected_orders["bic"]))
res = VAR(est[ENDOG], exog=est[EXOG]).fit(p)
A = res.coefs                                   # (p, n, n)
c = res.params.loc["const"].values
B = res.params.loc[EXOG].values                 # (k, n)
L = np.linalg.cholesky(res.sigma_u.values)      # u_t = L e_t, e_t ~ N(0, I)
n = len(ENDOG)

# ---------------------------------------------------------------- 2. horizon and exogenous path
full = P[ENDOG].dropna()
t0 = full.index[-1]                              # last month with all four variables
vote_date = pd.Timestamp(CFG["next_vote_date"])
vote = vote_date.to_period("M").to_timestamp()
months = pd.date_range(t0 + pd.DateOffset(months=1), vote + pd.DateOffset(months=AFTER), freq="MS")
N = len(months)
k_of = lambda t: (t.year - vote.year) * 12 + t.month - vote.month
XE = np.column_stack([[PROFILES[col](k_of(t)) for t in months] for col in ELECT])    # election regressors, N x e
X = np.column_stack([XE] + [np.ones(N)] * len(DUMMIES))
esi = XE.sum(axis=1)                                                                    # for the output only

# no-shock path m_t (deterministic recursion from the observed history)
hist = [full.loc[:t0].values[-j] for j in range(1, p + 1)]   # y_{t0}, y_{t0-1}, ...
m = np.zeros((N, n))
lags = list(hist)
for t in range(N):
    m[t] = c + X[t] @ B + sum(A[j] @ lags[j] for j in range(p))
    lags = [m[t]] + lags[:-1]

# impulse matrices Psi_h (MA representation), then R: stacked y - m = R e
Psi = [np.eye(n)]
for h in range(1, N):
    Psi.append(sum(Psi[h - j] @ A[j - 1] for j in range(1, min(h, p) + 1)))
R = np.zeros((N * n, N * n))
for t in range(N):
    for s in range(t + 1):
        R[t * n:(t + 1) * n, s * n:(s + 1) * n] = Psi[t - s] @ L

# ---------------------------------------------------------------- 3. condition on observed data
obs = P.reindex(months)[ENDOG]
rows, vals = [], []
for t in range(N):
    for j, col in enumerate(ENDOG):
        if col in OBSERVED and pd.notna(obs.iloc[t, j]):
            rows.append(t * n + j)
            vals.append(obs.iloc[t, j])
rows = np.array(rows, dtype=int)
vals = np.array(vals)
Rc = R[rows]
G = Rc.T @ np.linalg.solve(Rc @ Rc.T, np.eye(len(rows)))     # R_c' (R_c R_c')^-1
e_hat = G @ (vals - m.reshape(-1)[rows])

# Intercept correction (Clements and Hendry). The 2023 and 2024 regime dummies were fitted on the unification and
# float, so with them switched on the model's long-run anchor is ~34% inflation and ~72% annual depreciation,
# which the 2025-26 data reject. Months after the last fully observed one therefore carry the average shock of
# the preceding 12 months: the projection assumes the post-2024 pattern continues rather than reverting to the
# 2023-24 devaluation. (Switching the two dummies off instead gives nearly the same path.) The election
# contribution below does not depend on this choice.
full_obs = [t for t in range(N) if all(pd.notna(obs.iloc[t][col]) for col in OBSERVED)]
last_full = full_obs[-1]
E = e_hat.reshape(N, n)
e_bar = E[max(0, last_full - 11):last_full + 1].mean(axis=0)
mu = np.zeros((N, n))
mu[last_full + 1:] = e_bar
mu = mu.reshape(-1)
e_hat = mu + G @ (vals - m.reshape(-1)[rows] - Rc @ mu)
mean = m.reshape(-1) + R @ e_hat
cov_e = np.eye(N * n) - G @ Rc
sd = np.sqrt(np.clip(np.einsum("ij,jk,ik->i", R, cov_e, R), 0, None))
mean, sd = mean.reshape(N, n), sd.reshape(N, n)

# ---------------------------------------------------------------- 4. election contribution (dynamic multipliers)
b_el = res.params.loc[ELECT].values                     # e x n
M = [Psi[h] @ b_el.T for h in range(N)]                  # n x e: response to each election regressor
contrib = np.array([sum(M[j] @ XE[t - j] for j in range(t + 1)) for t in range(N)])
# Spending still ahead: for each variable, the contribution of ESI in months it has not been observed yet. The
# dashboard's spending scenarios scale only this part (spending already made is in the observed data):
#   path(l) = mean + (l - 1) * ahead;  the 'no election spending' reference is mean - contrib.
ahead = np.zeros((N, n))
for j, col in enumerate(ENDOG):
    seen = [t for t in range(N) if pd.notna(obs.iloc[t][col])]
    first = (seen[-1] + 1) if seen else 0
    xa = XE * (np.arange(N) >= first)[:, None]
    ahead[:, j] = [sum(M[s][j] @ xa[t - s] for s in range(t + 1)) for t in range(N)]

# ---------------------------------------------------------------- 5. output
fx = P["fx_ngn_usd"]
out = pd.DataFrame({
    "date": months.strftime("%Y-%m-%d"),
    "k": [k_of(t) for t in months],
    "esi": esi,
    "infl_obs": obs.inflation_yoy.values,
    "infl_mean": mean[:, 0], "infl_sd": sd[:, 0], "infl_contrib": contrib[:, 0], "infl_ahead": ahead[:, 0],
    "dep_obs": obs.fx_depreciation_yoy.values,
    "dep_mean": mean[:, 1], "dep_sd": sd[:, 1], "dep_contrib": contrib[:, 1], "dep_ahead": ahead[:, 1],
    "fx_obs": fx.reindex(months).values,
    "fx_lag12": fx.reindex(months - pd.DateOffset(months=12)).values,   # level = fx_lag12 * exp(dep / 100)
    "fii_mean": mean[:, 2],
})
out.insert(0, "spec", SPEC)
RES = ROOT / "data" / "results"
name = "projection.csv" if SPEC == "paper" else f"projection_{SPEC}.csv"
out.round(4).to_csv(RES / name, index=False)
(RES / "dashboard").mkdir(exist_ok=True)
out.round(4).to_csv(RES / "dashboard" / name, index=False)
coef = res.params.loc[ELECT, ["inflation_yoy", "fx_depreciation_yoy"]].round(3)
tval = res.tvalues.loc[ELECT, ["inflation_yoy", "fx_depreciation_yoy"]].round(2)
print(f"[{SPEC}] election coefficients (inflation, depreciation):", coef.to_dict("index"), "t:", tval.to_dict("index"))

last = out[out.k == 0].iloc[0]
lvl = lambda d: last.fx_lag12 * np.exp(d / 100)
print(f"VARX({p}) on {est.index[0]:%Y-%m}..{est.index[-1]:%Y-%m}; projection {months[0]:%Y-%m}..{months[-1]:%Y-%m}, "
      f"conditioned on {len(rows)} observations")
print(f"Vote month {vote:%b %Y}: inflation {last.infl_mean:.1f}% (sd {last.infl_sd:.1f}; election contribution "
      f"{last.infl_contrib:+.2f} pp); NGN/USD {lvl(last.dep_mean):,.0f} (no election {lvl(last.dep_mean - last.dep_contrib):,.0f})")
