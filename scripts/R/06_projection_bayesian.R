# Bayesian conditional projection of inflation and the naira to the next vote.
#
# Same design as scripts/python/06_projection.py (the paper's VARX: y = [inflation, depreciation, FII, LII],
# exogenous ESI and FX regime dummies, one lag, estimation window from config/pipeline.json), estimated three
# Bayesian ways:
#   bsvars_sv  bsvars 4.0, stochastic volatility: shock variances change over time (2016 and 2023-24 turbulence)
#   bsvars     bsvars 4.0, constant volatility
#   signs      bsvarSIGNs 3.0, hierarchical Minnesota prior with estimated shrinkage (Giannone-Lenza-Primiceri)
# bayesianVARs is installed but not used: it cannot take exogenous regressors, so election spending cannot enter
# the model as it does in the paper.
#
# For every posterior draw: conditional forecast from Dec 2024 that reproduces published inflation, depreciation
# and LII (Waggoner-Zha), intercept correction for months after the last fully observed one (as in the Python
# script), then one draw of the remaining shocks. The spread across draws therefore carries parameter AND shock
# uncertainty. Election contribution per draw = dynamic multipliers x ESI path, holding other shocks fixed.
#
# Output: data/results/projection_bayesian.csv (quantiles by model, spending scenario, month and measure)
#         data/results/projection_bayesian_summary.csv (vote-month comparison across models, incl. the OLS VARX)
#         data/results/dashboard/projection_bayes.csv (copy for the dashboard)
# Two specifications, as in the Python script: 'paper' (single ESI) and 'prepost' (PRE + POST, test version).
# The projection runs to projection_months_after_vote after the vote.
# Run from the project root:  Rscript scripts/R/06_projection_bayesian.R
# Each package is loaded in its own R process (loading bsvars and bsvarSIGNs together crashes R 4.6.1).

# bsvars and bsvarSIGNs live in the user's package folder; started from PowerShell or Task Scheduler, R may not
# look there, so add it (child processes inherit it through R_LIBS_USER).
local({
  ul <- file.path(Sys.getenv("LOCALAPPDATA"), "R", "win-library",
                  paste(R.version$major, sub("\\..*", "", R.version$minor), sep = "."))
  if (nzchar(Sys.getenv("LOCALAPPDATA")) && dir.exists(ul)) {
    .libPaths(c(ul, .libPaths()))
    Sys.setenv(R_LIBS_USER = ul)
  }
})
args <- commandArgs(trailingOnly = TRUE)
root <- normalizePath(".")
cfg_txt <- paste(readLines(file.path(root, "config", "pipeline.json"), warn = FALSE), collapse = "\n")
cfg_get <- function(key) sub(paste0('.*"', key, '"\\s*:\\s*"([^"]*)".*'), "\\1", cfg_txt)
cfg_num <- function(key, default) {
  v <- regmatches(cfg_txt, regexec(paste0('"', key, '"[[:space:]]*:[[:space:]]*([0-9]+)'), cfg_txt))[[1]]
  if (length(v) > 1) as.integer(v[2]) else default
}
cfg <- list(estimation_start = cfg_get("estimation_start"), estimation_end = cfg_get("estimation_end"),
            next_vote_date = cfg_get("next_vote_date"))
AFTER <- cfg_num("projection_months_after_vote", 6); POST_LEN <- cfg_num("post_vote_months", 6)
out_dir <- file.path(root, "data", "results")
draws_dir <- file.path(out_dir, "bayes_draws"); dir.create(draws_dir, showWarnings = FALSE)

ENDOG <- c("inflation_yoy", "fx_depreciation_yoy", "FII", "LII")
DUMMIES <- c("d_fx_2016", "d_fx_2023", "d_fx_2024")
ELECT_OF <- list(paper = "ESI", prepost = c("PRE", "POST"))
OBSERVED <- c("inflation_yoy", "fx_depreciation_yoy", "LII")
S_BURN <- 2000; S_KEEP <- 5000; THIN <- 5            # 1,000 retained draws per model
SPEND <- c(0, 0.5, 1, 1.5, 2)
Q <- c(0.05, 0.16, 0.5, 0.84, 0.95)

P <- read.csv(file.path(root, "data", "processed", "panel_monthly.csv"))
P$date <- as.Date(P$date)
vote_date <- as.Date(cfg$next_vote_date)
vote <- as.Date(format(vote_date, "%Y-%m-01"))
mdiff <- function(d, v) (as.integer(format(d, "%Y")) - as.integer(format(v, "%Y"))) * 12 +
  as.integer(format(d, "%m")) - as.integer(format(v, "%m"))
kof <- function(d) mdiff(d, vote)
profile <- c("-6" = 1/6, "-5" = 2/6, "-4" = 3/6, "-3" = 4/6, "-2" = 5/6, "-1" = 1, "0" = 1, "1" = 0.5, "2" = 0.25)
PROF <- list(ESI = function(k) { v <- profile[as.character(k)]; if (is.na(v)) 0 else unname(v) },
             PRE = function(k) { v <- profile[as.character(k)]; if (is.na(v) || k > 0) 0 else unname(v) },
             POST = function(k) if (k >= 1 && k <= POST_LEN) 1 else 0)
el <- read.csv(file.path(root, "data", "raw", "manual", "election_dates.csv"))
el <- el[nzchar(el$date), ]; el$date <- as.Date(el$date)
votes <- as.Date(sapply(split(el$date, el$cycle), function(x) format(min(x), "%Y-%m-01")))
votes <- unique(c(votes, vote))
knear <- function(d) { ks <- sapply(votes, function(v) mdiff(d, v)); ks[which.min(abs(ks))] }
P$PRE <- sapply(P$date, function(d) PROF$PRE(knear(d)))
P$POST <- sapply(P$date, function(d) PROF$POST(knear(d)))

est <- P[P$date >= as.Date(paste0(cfg$estimation_start, "-01")) & P$date <= as.Date(paste0(cfg$estimation_end, "-01")), ]
est <- est[complete.cases(est[, c(ENDOG, "ESI", DUMMIES)]), ]
Y <- as.matrix(est[, ENDOG])
N <- length(ENDOG); t0 <- max(est$date)
months <- seq(seq(t0, by = "month", length.out = 2)[2], seq(vote, by = "month", length.out = AFTER + 1)[AFTER + 1], by = "month")
H <- length(months)
obs <- as.matrix(P[match(months, P$date), ENDOG])
obs[, !(ENDOG %in% OBSERVED)] <- NA
yT <- as.numeric(Y[nrow(Y), ])

# ------------------------------------------------------------------ one draw: conditional forecast
cond_draw <- function(A1, cst, Bx, Lfun, XE, Xf) {
  # A1 n x n, cst n, Bx n x k (exogenous coefficients), Lfun(h) -> n x n with Sigma_h = L L'
  m <- matrix(0, H, N); lag <- yT
  for (t in 1:H) { m[t, ] <- cst + Bx %*% Xf[t, ] + A1 %*% lag; lag <- m[t, ] }
  Psi <- vector("list", H); Psi[[1]] <- diag(N)
  if (H > 1) for (h in 2:H) Psi[[h]] <- Psi[[h - 1]] %*% A1
  R <- matrix(0, H * N, H * N)
  for (t in 1:H) for (s in 1:t) R[(t - 1) * N + 1:N, (s - 1) * N + 1:N] <- Psi[[t - s + 1]] %*% Lfun(s)
  ov <- as.vector(t(obs)); rows <- which(!is.na(ov)); mv <- as.vector(t(m))
  Rc <- R[rows, , drop = FALSE]
  G <- t(Rc) %*% solve(Rc %*% t(Rc))
  e <- G %*% (ov[rows] - mv[rows])
  full <- which(rowSums(!is.na(obs[, OBSERVED, drop = FALSE])) == length(OBSERVED)); last_full <- max(full)
  E <- matrix(e, H, N, byrow = TRUE)
  ebar <- colMeans(E[max(1, last_full - 11):last_full, , drop = FALSE])
  mu <- matrix(0, H, N); if (last_full < H) mu[(last_full + 1):H, ] <- rep(ebar, each = H - last_full)
  mu <- as.vector(t(mu))
  e <- mu + G %*% (ov[rows] - mv[rows] - Rc %*% mu)
  Proj <- diag(H * N) - G %*% Rc                    # covariance of the remaining shocks (idempotent)
  e <- e + Proj %*% rnorm(H * N)
  y <- matrix(mv + R %*% e, H, N, byrow = TRUE)
  ne <- ncol(XE); b <- Bx[, 1:ne, drop = FALSE]      # election coefficients, n x e
  M <- lapply(Psi, function(ps) ps %*% b)
  contrib <- t(sapply(1:H, function(t) Reduce(`+`, lapply(1:t, function(j) as.vector(M[[j]] %*% XE[t - j + 1, ])))))
  ahead <- matrix(0, H, N)
  for (j in 1:N) {
    seen <- which(!is.na(obs[, j])); first <- if (length(seen)) max(seen) + 1 else 1
    xa <- XE * (seq_len(H) >= first)
    ahead[, j] <- sapply(1:H, function(t) sum(sapply(1:t, function(s) (M[[s]] %*% xa[t - s + 1, ])[j])))
  }
  list(y = y, contrib = contrib, ahead = ahead)
}

# ------------------------------------------------------------------ estimate one model (run in a child process)
run_model <- function(model, spec) {
  set.seed(20261106)
  ELECT <- ELECT_OF[[spec]]; EXOG <- c(ELECT, DUMMIES)
  X <- as.matrix(est[, EXOG])
  XE <- matrix(sapply(ELECT, function(col) sapply(months, function(d) PROF[[col]](kof(d)))), nrow = H)
  Xf <- cbind(XE, matrix(1, H, length(DUMMIES)))
  if (model == "signs") {
    suppressMessages(library(bsvarSIGNs))
    mspec <- specify_bsvarSIGN$new(data = Y, p = 1, exogenous = X)
    post <- estimate(mspec, S = S_BURN + S_KEEP, thin = 1, show_progress = FALSE)
    keep <- seq(S_BURN + 1, S_BURN + S_KEEP, by = THIN)
    A <- post$posterior$A[, , keep]; Sig <- post$posterior$Sigma[, , keep]
    Lget <- function(s) { L <- t(chol(Sig[, , s])); function(h) L }
  } else {
    suppressMessages(library(bsvars))
    mspec <- if (model == "bsvars_sv") specify_bsvar_sv$new(data = Y, p = 1, exogenous = X)
            else specify_bsvar$new(data = Y, p = 1, exogenous = X)
    burn <- estimate(mspec, S = S_BURN, show_progress = FALSE)
    post <- estimate(burn, S = S_KEEP, thin = THIN, show_progress = FALSE)
    A <- post$posterior$A; Bm <- post$posterior$B
    if (model == "bsvars_sv") {
      sig <- post$posterior$sigma; rho <- post$posterior$rho; Tn <- dim(sig)[2]
      # structural sd at the end of the sample, decaying towards its long-run level at the estimated persistence
      Lget <- function(s) { Bi <- solve(Bm[, , s]); sT <- sig[, Tn, s]; r <- rho[, s]
        function(h) Bi %*% diag(sT^(r^h), N) }
    } else {
      df <- post$posterior$df
      Lget <- function(s) { Bi <- solve(Bm[, , s])
        v <- if (!is.null(df)) { d <- as.numeric(if (is.matrix(df)) df[, s] else df[s]); ifelse(d > 2, d / (d - 2), 1) } else 1
        L <- Bi %*% diag(sqrt(rep_len(v, N)), N); function(h) L }
    }
  }
  S <- dim(A)[3]
  yy <- array(NA, c(S, H, N)); cc <- yy; aa <- yy
  for (s in 1:S) {
    As <- A[, , s]
    r <- cond_draw(As[, 1:N], As[, N + 1], As[, (N + 2):(N + 1 + length(EXOG)), drop = FALSE], Lget(s), XE, Xf)
    yy[s, , ] <- r$y; cc[s, , ] <- r$contrib; aa[s, , ] <- r$ahead
  }
  esi_coef <- sapply(seq_along(ELECT), function(i) apply(A[, N + 1 + i, ], 1, median))
  esi_prob <- sapply(seq_along(ELECT), function(i) apply(A[, N + 1 + i, ] > 0, 1, mean))
  esi_coef <- matrix(esi_coef, nrow = N, dimnames = list(ENDOG, ELECT))
  esi_prob <- matrix(esi_prob, nrow = N, dimnames = list(ENDOG, ELECT))
  saveRDS(list(y = yy, contrib = cc, ahead = aa, esi_coef = esi_coef, esi_prob = esi_prob),
          file.path(draws_dir, paste0(model, "_", spec, ".rds")))
  cat(model, "/", spec, ": ", S, " draws; median election coefficients (inflation, depreciation): ",
      paste(sprintf("%s %.3f, %.3f [P(>0) %.2f, %.2f]", ELECT, esi_coef[1, ], esi_coef[2, ], esi_prob[1, ], esi_prob[2, ]),
            collapse = "; "), "\n", sep = "")
}

if (length(args) >= 2 && args[1] %in% c("bsvars_sv", "bsvars", "signs")) { run_model(args[1], args[2]); quit(save = "no") }

# ------------------------------------------------------------------ driver: each model in its own process
rscript <- file.path(R.home("bin"), "Rscript")
self <- file.path(root, "scripts", "R", "06_projection_bayesian.R")
MODELS <- c(bsvars_sv = "Bayesian VAR, stochastic volatility (bsvars)",
            bsvars = "Bayesian VAR, constant volatility (bsvars)",
            signs = "Bayesian VAR, hierarchical prior (bsvarSIGNs)")
SPECS <- c("paper", "prepost")
for (spec in SPECS) for (mdl in names(MODELS)) {
  st <- system2(rscript, c(shQuote(self), mdl, spec))
  if (st != 0) stop("model ", mdl, "/", spec, " failed")
}

# ------------------------------------------------------------------ summarise
lag12 <- sapply(months, function(d) P$fx_ngn_usd[match(seq(d, by = "-12 months", length.out = 2)[2], P$date)])
qs <- function(x) quantile(x, Q, na.rm = TRUE, names = FALSE)
rows <- list(); summ <- list()
for (spec in SPECS) for (mdl in names(MODELS)) {
  d <- readRDS(file.path(draws_dir, paste0(mdl, "_", spec, ".rds")))
  for (l in SPEND) {
    for (t in 1:H) {
      inf <- d$y[, t, 1] + (l - 1) * d$ahead[, t, 1]
      dep <- d$y[, t, 2] + (l - 1) * d$ahead[, t, 2]
      inf_no <- d$y[, t, 1] - d$contrib[, t, 1]; dep_no <- d$y[, t, 2] - d$contrib[, t, 2]
      fx <- lag12[t] * exp(dep / 100); fx_no <- lag12[t] * exp(dep_no / 100)
      meas <- list(infl = inf, fx = fx, infl_eff = inf - inf_no, fx_eff = fx - fx_no, infl_noel = inf_no, fx_noel = fx_no)
      for (nm in names(meas)) {
        q <- qs(meas[[nm]])
        rows[[length(rows) + 1]] <- data.frame(spec = spec, model = mdl, spend = l, date = format(months[t]), k = kof(months[t]),
          measure = nm, q05 = q[1], q16 = q[2], q50 = q[3], q84 = q[4], q95 = q[5])
      }
      if (kof(months[t]) %in% c(0, AFTER) && l == 1) summ[[paste(spec, mdl, t)]] <- data.frame(spec = spec, model = mdl,
        label = MODELS[[mdl]], k = kof(months[t]),
        coef_infl = paste(sprintf("%s %.2f (P>0 %.2f)", colnames(d$esi_coef), d$esi_coef[1, ], d$esi_prob[1, ]), collapse = "; "),
        coef_dep = paste(sprintf("%s %.2f (P>0 %.2f)", colnames(d$esi_coef), d$esi_coef[2, ], d$esi_prob[2, ]), collapse = "; "),
        infl_q50 = median(inf), infl_q05 = qs(inf)[1], infl_q95 = qs(inf)[5], infl_eff_q50 = median(inf - inf_no),
        infl_eff_q05 = qs(inf - inf_no)[1], infl_eff_q95 = qs(inf - inf_no)[5],
        fx_q50 = median(fx), fx_q05 = qs(fx)[1], fx_q95 = qs(fx)[5], fx_eff_q50 = median(fx - fx_no),
        fx_eff_q05 = qs(fx - fx_no)[1], fx_eff_q95 = qs(fx - fx_no)[5])
    }
  }
}
res <- do.call(rbind, rows)

# the standard (OLS) VARX projection from scripts/python/06_projection.py, in the same format (normal bands)
z <- qnorm(Q)
orow <- list()
for (spec in SPECS) {
ols <- read.csv(file.path(out_dir, if (spec == "paper") "projection.csv" else paste0("projection_", spec, ".csv")))
for (l in SPEND) for (i in seq_len(nrow(ols))) {
  r <- ols[i, ]
  inf <- r$infl_mean + (l - 1) * r$infl_ahead; dep <- r$dep_mean + (l - 1) * r$dep_ahead
  inf_no <- r$infl_mean - r$infl_contrib; dep_no <- r$dep_mean - r$dep_contrib
  lv <- function(x) r$fx_lag12 * exp(x / 100)
  meas <- list(infl = inf + z * r$infl_sd, fx = lv(dep + z * r$dep_sd), infl_eff = rep(inf - inf_no, 5),
               fx_eff = rep(lv(dep) - lv(dep_no), 5), infl_noel = rep(inf_no, 5), fx_noel = rep(lv(dep_no), 5))
  for (nm in names(meas)) orow[[length(orow) + 1]] <- data.frame(spec = spec, model = "ols", spend = l, date = r$date, k = r$k,
    measure = nm, q05 = meas[[nm]][1], q16 = meas[[nm]][2], q50 = meas[[nm]][3], q84 = meas[[nm]][4], q95 = meas[[nm]][5])
}
for (kk in c(0, AFTER)) {
  o <- ols[ols$k == kk, ]; lv <- function(x) o$fx_lag12 * exp(x / 100)
  summ[[paste(spec, "ols", kk)]] <- data.frame(spec = spec, model = "ols",
    label = "Standard VARX (least squares, shock uncertainty only)", k = kk, coef_infl = NA, coef_dep = NA,
    infl_q50 = o$infl_mean, infl_q05 = o$infl_mean - 1.645 * o$infl_sd, infl_q95 = o$infl_mean + 1.645 * o$infl_sd,
    infl_eff_q50 = o$infl_contrib, infl_eff_q05 = NA, infl_eff_q95 = NA,
    fx_q50 = lv(o$dep_mean), fx_q05 = lv(o$dep_mean - 1.645 * o$dep_sd), fx_q95 = lv(o$dep_mean + 1.645 * o$dep_sd),
    fx_eff_q50 = lv(o$dep_mean) - lv(o$dep_mean - o$dep_contrib), fx_eff_q05 = NA, fx_eff_q95 = NA)
}
}
res <- rbind(res, do.call(rbind, orow))
summary <- do.call(rbind, summ)

num <- sapply(res, is.numeric); res[num] <- lapply(res[num], round, 4)
write.csv(res, file.path(out_dir, "projection_bayesian.csv"), row.names = FALSE)
write.csv(res, file.path(out_dir, "dashboard", "projection_bayes.csv"), row.names = FALSE)
num <- sapply(summary, is.numeric); summary[num] <- lapply(summary[num], round, 3)
write.csv(summary, file.path(out_dir, "projection_bayesian_summary.csv"), row.names = FALSE)
cat("\nVote month (k = 0) and", AFTER, "months after, usual election spending:\n")
print(summary[, c("spec", "model", "k", "infl_q50", "infl_eff_q50", "infl_eff_q05", "infl_eff_q95",
                  "fx_q50", "fx_eff_q50", "fx_eff_q05", "fx_eff_q95")], row.names = FALSE)
