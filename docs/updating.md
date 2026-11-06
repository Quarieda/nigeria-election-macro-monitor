# Updating the data and dashboard

**Link to share:** <https://quarieda.github.io/nigeria-election-macro-monitor/>. It opens in any browser with no
sign-in. `/publish-dashboard` refreshes it, and `scripts\publish_github_pages.ps1` refreshes it on its own. The page is
public.

## One command

```
python scripts/run_pipeline.py            # download; rebuild only if a source changed
python scripts/run_pipeline.py --force    # rebuild even if nothing changed
python scripts/run_pipeline.py --commit   # also commit the updated files to git
python scripts/run_pipeline.py --no-publish  # skip preparing the online dashboard update
```

Each run:
1. Downloads every CBN source.
2. Compares file checksums with the previous run (`data/raw/cbn/_download_log.csv`) and the hand-compiled files in `data/raw/manual/`, and stops if nothing changed.
3. Rebuilds the cleaned series, the monthly panel, the Python analysis and the dashboard data.
4. Re-runs the R replication and stops with an error if R and Python disagree.
5. Checks whether the paper's results moved; if they did, it rebuilds `docs/Sketch_revised_sections_5-8.docx`.
6. Rebuilds `dashboard/Nigeria_Election_Macro_Monitor.html` and the projections (Python and Bayesian R, about 12 minutes).
7. Lists the files the online dashboard needs (`logs/publish_manifest.json`); upload them with `/publish-dashboard` in Claude Code.
8. Writes `data/results/update_report.md` (what changed, latest month of each series) and a log in `logs/`.

## Weekly schedule (Windows Task Scheduler)

```
powershell -ExecutionPolicy Bypass -File scripts\schedule_weekly_update.ps1           # Mondays 08:00
powershell -ExecutionPolicy Bypass -File scripts\schedule_weekly_update.ps1 -Remove   # stop it
```

Weekly suits the release calendar:

| Data | Release frequency | How it enters the panel |
|---|---|---|
| Official exchange rate | Daily | Monthly average |
| OMO and Treasury bill auctions | Weekly to fortnightly | Monthly sum of sales; maturities placed in the month they fall due |
| CPI inflation, M2/M3, policy rate | Monthly (about 4–8 weeks after month end) | As published |
| Quarterly Statistical Bulletin | Quarterly | Latest edition found automatically |
| Annual Statistical Bulletin | Yearly | Latest edition found automatically |
| External reserves | Daily (CBN API) | End-of-month value |
| Interbank liquidity (banks' balance at the CBN) | Daily (CBN API) | Monthly average; gaps filled from the hand-compiled workbook |
| Monthly FGN finances, FAAC | Not published by CBN after December 2024 | Picked up automatically if CBN resumes the table |
| ASI, FAAC shared (OAGF), GDP (NBS) | Hand-compiled | Update `data/raw/manual/panel_monthly_updated_v3_update.csv`; the next run picks it up |

The panel always ends at the **last complete month**, so a partial month of daily or weekly data never enters a monthly average or sum.

## What changes with new data, and what does not

- **Monitoring** (History page, update report): extends to the latest release every run.
- **Model and paper** (event study, VARX, Tables 5–7, Figures 7–8): use the fixed estimation window in `config/pipeline.json` (`2000-01` to `2024-12`). New releases do not move them. They change only if CBN revises data inside that window; the run then reports it and rebuilds the paper sections.
- **Re-estimating on a longer sample:** change `estimation_end` in `config/pipeline.json` and run with `--force`. Do this once monthly fiscal data resume, because the Fiscal Injection Index currently ends in December 2024.

## Automatic data checks

| Check | Action |
|---|---|
| Auction records entered in thousands instead of millions (above ₦5 trillion, or 50 times the amount offered) | Divided by 1,000; listed in `data/processed/auction_corrections.csv` |
| CPI rebasing (January 2025, 2024 = 100) | Linked series to November 2024, official rebased headline from December 2024 |
| Inflation feed after the bulletin table ends | Used only for months the bulletin does not yet cover |
| R vs Python | Pipeline fails if any point estimate differs by more than 0.001 |

## Manual items

- `data/raw/manual/election_dates.csv` and `next_vote_date` in `config/pipeline.json`: change them if INEC moves the vote (currently 16 January 2027).
- **Online dashboard:** uploading needs your approval each time, so an unattended run cannot finish it. After a run, type `/publish-dashboard` in Claude Code; it uploads only the files that changed. The standalone HTML file updates automatically.
- If CBN renames a bulletin table (for example the CPI sheet `C1.1b`), the run stops with an error naming the missing sheet.
