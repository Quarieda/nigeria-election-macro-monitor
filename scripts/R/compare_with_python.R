# Compare the R replication (data/results/R) with the Python results (data/results).
# Point estimates should agree to rounding; bootstrap bands differ only through random draws.
# Run from the project root: "C:/Program Files/R/R-4.6.1/bin/Rscript.exe" scripts/R/compare_with_python.R

py <- function(f) read.csv(file.path("data", "results", f))
r  <- function(f) read.csv(file.path("data", "results", "R", f))
maxdiff <- function(a, b) max(abs(a - b), na.rm = TRUE)

ev_p <- py("event_paths.csv"); ev_r <- r("event_paths.csv")
key <- function(d) paste(d$variable, d$k, d$series)
m <- match(key(ev_p), key(ev_r))
ws_p <- py("window_summary.csv"); ws_r <- r("window_summary.csv")
mw <- match(paste(ws_p$variable, ws_p$segment, ws_p$cycle), paste(ws_r$variable, ws_r$segment, ws_r$cycle))
ir_p <- py("varx_irf.csv"); ir_r <- r("varx_irf.csv")
mi <- match(paste(ir_p$variable, ir_p$h), paste(ir_r$variable, ir_r$h))
cf_p <- py("counterfactual_paths.csv"); cf_r <- r("counterfactual_paths.csv")
t5_p <- py("table5_counterfactual.csv"); t5_r <- r("table5_counterfactual.csv")

res <- data.frame(
  check = c("Event paths (all values)", "Window summary: excess", "Window summary: t-stat",
            "IRF point estimates", "IRF cumulative", "IRF 90% bands (bootstrap)",
            "Counterfactual contributions", "Table 5 differences"),
  max_abs_difference = c(
    maxdiff(ev_p$value, ev_r$value[m]),
    maxdiff(ws_p$excess, ws_r$excess[mw]),
    maxdiff(ws_p$t_stat, ws_r$t_stat[mw]),
    maxdiff(ir_p$response, ir_r$response[mi]),
    maxdiff(ir_p$cumulative, ir_r$cumulative[mi]),
    maxdiff(c(ir_p$lo90, ir_p$hi90), c(ir_r$lo90[mi], ir_r$hi90[mi])),
    maxdiff(as.matrix(cf_p[, grep("contribution", names(cf_p))]), as.matrix(cf_r[, grep("contribution", names(cf_r))])),
    maxdiff(t5_p$difference, t5_r$difference[match(t5_p$variable, t5_r$variable)])))
res$verdict <- ifelse(grepl("bootstrap", res$check), "random draws differ (expected)",
                      ifelse(res$max_abs_difference < 1e-3, "match", "MISMATCH"))
print(res, row.names = FALSE, digits = 3)
write.csv(res, file.path("data", "results", "R", "comparison_with_python.csv"), row.names = FALSE)
