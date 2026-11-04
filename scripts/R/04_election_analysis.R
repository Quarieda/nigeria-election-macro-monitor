# Replication in R of scripts/python/04_election_analysis.py (base R only, no packages).
#
# 1. Event study around the six general elections 2003-2023 versus "normal times".
# 2. VARX: y = [inflation, FX depreciation, FII, LII], exogenous ESI + FX regime dummies,
#    lag order by BIC (max 6), dynamic multipliers, residual bootstrap 90% bands,
#    and the no-election counterfactual (ESI set to zero).
# 3. Figures 7 (event paths) and 8 (impulse responses) for the paper (docs/figures/).
#
# Input : data/processed/panel_monthly.csv
# Output: data/results/R/*.csv, docs/figures/fig8_irf.png, docs/figures/fig7_event_paths.png
# Run from the project root:
#   "C:/Program Files/R/R-4.6.1/bin/Rscript.exe" scripts/R/04_election_analysis.R

set.seed(20261103)
root <- getwd()
out_dir <- file.path(root, "data", "results", "R")
fig_dir <- file.path(root, "docs", "figures")
dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(fig_dir, recursive = TRUE, showWarnings = FALSE)

# Estimation window from config/pipeline.json (read with a regex: base R has no JSON parser)
cfg_txt <- paste(readLines(file.path(root, "config", "pipeline.json"), warn = FALSE), collapse = "")
cfg <- function(key) sub(sprintf('.*"%s"\\s*:\\s*"?([^",}]+)"?.*', key), "\\1", cfg_txt)
P <- read.csv(file.path(root, "data", "processed", "panel_monthly.csv"))
P$date <- as.Date(P$date)
P <- P[P$date >= as.Date(paste0(cfg("estimation_start"), "-01")) & P$date <= as.Date(paste0(cfg("estimation_end"), "-01")), ]
N <- nrow(P)
e_idx <- which(P$election_month == 1)
cycles <- format(P$date[e_idx], "%Y")

VARS <- list(
  inflation = list(col = "inflation_yoy", how = "level",  unit = "pp"),
  fx        = list(col = "fx_ngn_usd",    how = "logpct", unit = "%"),
  fii       = list(col = "FII",           how = "level",  unit = "sd"),
  lii       = list(col = "LII",           how = "level",  unit = "sd")
)
K <- -12:12
BASE_K <- -7

change <- function(s, how, i0, i1) {
  if (i0 < 1 || i1 < 1 || i0 > N || i1 > N) return(NA_real_)
  a <- s[i0]; b <- s[i1]
  if (how == "logpct") 100 * log(b / a) else b - a
}

# ---------------------------------------------------------------- 1. event study
dist_vote <- sapply(seq_len(N), function(i) min(abs(i - e_idx)))
normal_anchors <- which(dist_vote >= 12 & seq_len(N) - 12 >= 1 & seq_len(N) + 12 <= N)

ev_rows <- list()
for (v in names(VARS)) {
  s <- P[[VARS[[v]]$col]]; how <- VARS[[v]]$how
  for (k in K) {
    el <- sapply(e_idx, function(e) change(s, how, e + BASE_K, e + k))
    nm <- sapply(normal_anchors, function(a) change(s, how, a + BASE_K, a + k))
    ev_rows[[length(ev_rows) + 1]] <- data.frame(
      variable = v, k = k,
      series = c(cycles, "Election average", "Election min", "Election max", "Normal times"),
      value = c(el, mean(el, na.rm = TRUE), min(el, na.rm = TRUE), max(el, na.rm = TRUE), mean(nm, na.rm = TRUE)))
  }
}
event <- do.call(rbind, ev_rows)
write.csv(event, file.path(out_dir, "event_paths.csv"), row.names = FALSE)

SEGMENTS <- list(build_up = c(BASE_K, 0), after_vote = c(0, 6))
sm_rows <- list()
for (v in names(VARS)) {
  s <- P[[VARS[[v]]$col]]; how <- VARS[[v]]$how
  for (seg in names(SEGMENTS)) {
    k0 <- SEGMENTS[[seg]][1]; k1 <- SEGMENTS[[seg]][2]
    el <- sapply(e_idx, function(e) change(s, how, e + k0, e + k1))
    nm <- sapply(normal_anchors, function(a) change(s, how, a + k0, a + k1))
    nm <- nm[!is.na(nm)]
    excess <- mean(el) - mean(nm)
    se <- sqrt(var(el) / length(el) + var(nm) / length(nm))
    sm_rows[[length(sm_rows) + 1]] <- data.frame(
      variable = v, segment = seg, cycle = c("All", cycles),
      election_change = c(mean(el), el), normal_change = mean(nm),
      excess = c(excess, el - mean(nm)), t_stat = c(excess / se, rep(NA, length(el))),
      cycles_above_normal = c(sum(el > mean(nm)), rep(NA, length(el))), unit = VARS[[v]]$unit)
  }
}
summ <- do.call(rbind, sm_rows)
write.csv(summ, file.path(out_dir, "window_summary.csv"), row.names = FALSE)

# ---------------------------------------------------------------- 2. VARX
ENDOG <- c("inflation_yoy", "fx_depreciation_yoy", "FII", "LII")
NAMES <- c("inflation", "fx", "fii", "lii")
EXOG <- c("ESI", "d_fx_2016", "d_fx_2023", "d_fx_2024")
Y <- as.matrix(P[, ENDOG]); X <- as.matrix(P[, EXOG])
n <- ncol(Y)

# OLS VARX(p) on rows (p0+1):T, where p0 trims the start (common sample for lag selection)
fit_varx <- function(Y, X, p, p0 = p) {
  T <- nrow(Y); rows <- (p0 + 1):T
  Z <- cbind(1, X[rows, , drop = FALSE])
  for (j in 1:p) Z <- cbind(Z, Y[rows - j, , drop = FALSE])
  B <- solve(crossprod(Z), crossprod(Z, Y[rows, , drop = FALSE]))
  E <- Y[rows, , drop = FALSE] - Z %*% B
  kx <- ncol(X)
  A <- lapply(1:p, function(j) t(B[(2 + kx + (j - 1) * n):(1 + kx + j * n), , drop = FALSE]))
  list(B = B, A = A, const = B[1, ], bx = B[2:(1 + kx), , drop = FALSE], resid = E, p = p, nobs = length(rows))
}

# Lag order by BIC on a common sample (max 6 lags), counting lag coefficients and the constant
# (the statsmodels select_order convention)
maxp <- 6
bic <- sapply(1:maxp, function(p) {
  f <- fit_varx(Y, X, p, p0 = maxp)
  S <- crossprod(f$resid) / f$nobs
  log(det(S)) + log(f$nobs) / f$nobs * (p * n^2 + n)
})
p <- which.min(bic)
res <- fit_varx(Y, X, p)
H <- 24

multipliers <- function(A, b, h = H) {
  Phi <- list(diag(n))
  for (s in 1:h) {
    acc <- matrix(0, n, n)
    for (j in 1:min(s, length(A))) acc <- acc + Phi[[s - j + 1]] %*% A[[j]]
    Phi[[s + 1]] <- acc
  }
  t(sapply(Phi, function(ph) ph %*% b))
}
b_hat <- res$bx["ESI", ]
irf <- multipliers(res$A, b_hat)

# residual bootstrap, recursive design
Bn <- as.integer(cfg("bootstrap_reps"))
boot <- array(NA_real_, c(Bn, H + 1, n))
T <- nrow(Y)
for (r in 1:Bn) {
  e <- res$resid[sample.int(nrow(res$resid), replace = TRUE), , drop = FALSE]
  y <- Y; y[(p + 1):T, ] <- 0
  for (t in (p + 1):T) {
    v <- res$const + as.vector(X[t, ] %*% res$bx) + e[t - p, ]
    for (j in 1:p) v <- v + as.vector(res$A[[j]] %*% y[t - j, ])
    y[t, ] <- v
  }
  rb <- fit_varx(y, X, p)
  boot[r, , ] <- multipliers(rb$A, rb$bx["ESI", ])
}
q <- function(a, pr) apply(a, c(2, 3), quantile, probs = pr, names = FALSE)
lo <- q(boot, .05); hi <- q(boot, .95)
cumb <- aperm(apply(boot, c(1, 3), cumsum), c(2, 1, 3))
clo <- q(cumb, .05); chi <- q(cumb, .95)

irf_out <- do.call(rbind, lapply(1:n, function(j) data.frame(
  variable = NAMES[j], h = 0:H, response = irf[, j], lo90 = lo[, j], hi90 = hi[, j],
  cumulative = cumsum(irf[, j]), cum_lo90 = clo[, j], cum_hi90 = chi[, j])))
write.csv(irf_out, file.path(out_dir, "varx_irf.csv"), row.names = FALSE)

# historical counterfactual: election contribution = sum_j M_j ESI_{t-j}
esi <- X[, "ESI"]
M <- multipliers(res$A, b_hat, h = T)
contrib <- t(sapply(1:T, function(t) colSums(M[1:t, , drop = FALSE] * esi[t:1])))
cf <- data.frame(date = P$date)
for (j in 1:n) {
  cf[[paste0(NAMES[j], "_actual")]] <- Y[, j]
  cf[[paste0(NAMES[j], "_election_contribution")]] <- contrib[, j]
  cf[[paste0(NAMES[j], "_no_election")]] <- Y[, j] - contrib[, j]
}
write.csv(cf, file.path(out_dir, "counterfactual_paths.csv"), row.names = FALSE)

win <- P$election_window == 1
t5 <- data.frame(variable = NAMES,
  baseline_with_elections = sapply(NAMES, function(v) mean(cf[win, paste0(v, "_actual")])),
  counterfactual_no_elections = sapply(NAMES, function(v) mean(cf[win, paste0(v, "_no_election")])))
t5$difference <- t5$baseline_with_elections - t5$counterfactual_no_elections
write.csv(t5, file.path(out_dir, "table5_counterfactual.csv"), row.names = FALSE)
writeLines(c(sprintf("VARX lag order (BIC): %d", p), sprintf("Obs used: %d", res$nobs),
             sprintf("BIC by lag 1..%d: %s", maxp, paste(round(bic, 4), collapse = ", "))),
           file.path(out_dir, "varx_model_info.txt"))

# ---------------------------------------------------------------- 3. figures for the paper
TITLES <- c(inflation = "Inflation (pp)", fx = "Naira depreciation (pp)",
            fii = "Fiscal Injection Index (sd)", lii = "Liquidity Injection Index (sd)")
ACC <- "#1f5f8b"; BAND <- adjustcolor(ACC, alpha.f = .18); MUTED <- "grey45"
WIN <- adjustcolor("#d98c1f", alpha.f = .12)

png(file.path(fig_dir, "fig8_irf.png"), width = 2000, height = 1400, res = 220)
par(mfrow = c(2, 2), mar = c(4, 4.2, 2.6, 1), mgp = c(2.4, .7, 0), las = 1, cex.axis = .85, family = "sans")
for (j in 1:n) {
  d <- irf_out[irf_out$variable == NAMES[j], ]
  plot(d$h, d$response, type = "n", ylim = range(d$lo90, d$hi90, 0), xlab = "Months after impulse",
       ylab = "", main = TITLES[NAMES[j]], font.main = 1, cex.main = 1, bty = "l")
  abline(h = pretty(range(d$lo90, d$hi90, 0)), col = "grey92")
  polygon(c(d$h, rev(d$h)), c(d$lo90, rev(d$hi90)), col = BAND, border = NA)
  abline(h = 0, col = "grey55")
  lines(d$h, d$response, col = ACC, lwd = 2.2)
}
dev.off()

png(file.path(fig_dir, "fig7_event_paths.png"), width = 2000, height = 1400, res = 220)
par(mfrow = c(2, 2), mar = c(4, 4.2, 2.6, 1), mgp = c(2.4, .7, 0), las = 1, cex.axis = .85, family = "sans")
ET <- c(inflation = "Inflation (pp change)", fx = "Naira per US$ (% change)",
        fii = "Fiscal Injection Index (sd change)", lii = "Liquidity Injection Index (sd change)")
for (v in names(VARS)) {
  d <- event[event$variable == v, ]
  g <- function(s) d$value[d$series == s]
  yl <- range(g("Election min"), g("Election max"), g("Normal times"), 0)
  plot(K, g("Election average"), type = "n", ylim = yl, xlab = "Months relative to the vote",
       ylab = "", main = ET[v], font.main = 1, cex.main = 1, bty = "l", xaxt = "n")
  axis(1, at = c(-12, -6, 0, 6, 12), labels = c("-12", "-6", "Vote", "+6", "+12"))
  rect(-6, yl[1] - 1e3, 2, yl[2] + 1e3, col = WIN, border = NA)
  abline(h = 0, col = "grey55"); abline(v = 0, lty = 3, col = "grey40")
  polygon(c(K, rev(K)), c(g("Election min"), rev(g("Election max"))), col = BAND, border = NA)
  lines(K, g("Normal times"), col = MUTED, lwd = 2, lty = 2)
  lines(K, g("Election average"), col = ACC, lwd = 2.4)
}
dev.off()

cat(sprintf("VARX lag order (BIC) = %d, obs = %d\n", p, res$nobs))
print(format(summ[summ$cycle == "All", ], digits = 3), row.names = FALSE)
print(irf_out[irf_out$h %in% c(0, 1, 2, 6, 12), c("variable", "h", "response", "lo90", "hi90")], digits = 3, row.names = FALSE)
print(t5, row.names = FALSE, digits = 4)
