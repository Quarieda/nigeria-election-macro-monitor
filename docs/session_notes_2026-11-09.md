# Session notes, 6–9 November 2026

## Done

- **2027 watch tab** added as the opening tab: countdown to the vote (16 January 2027), and cards for inflation, exchange rate, liquidity, interbank liquidity and reserves.
- **Light, airy design**: white, see-through look.
- **Hand-compiled workbook imported**: ASI, reserves, interbank balances, FAAC (OAGF) and GDP. Reserves and interbank liquidity added to the dashboard.
- **Projection to the vote tab**: conditional forecast of inflation and the exchange rate, running to six months after the vote.
  - Methods: OLS VARX, plus Bayesian models from bsvars and bsvarSIGNs.
  - Specifications: the paper's, and a pre/post-vote test version.
  - Election effect: its 90% interval includes zero in every Bayesian model.
- **Automation**: reserves and interbank liquidity now come from the CBN API. `scripts/run_pipeline.py` rebuilds everything; `/publish-dashboard` publishes. See `Automation.md`.
- **Public link**: <https://quarieda.github.io/nigeria-election-macro-monitor/>, with a shortcut on the desktop and in the `dashboard` folder. Share it by pasting the link; email blocks the shortcut file.
- **Tab order** (9 November): 2027 watch → Election window → Cycle by cycle → Projection to the vote → Model and counterfactual → History and latest data → Method and data.

## Open

- Review points from the departmental presentation (expected 10 November).
- Register the weekly job: `powershell -ExecutionPolicy Bypass -File scripts\schedule_weekly_update.ps1`.
- Whether to import `Supplemantary Data.xlsx`, which hasn't been opened yet.
- Whether to adopt the pre/post-vote specification in the paper.
- Government consumption data for 2025Q4–2026Q1.
- Sources of the hand-compiled ASI and GDP figures.
