# Automation: updating the Nigeria Election Macro Monitor

How to update the dashboard when new data are released, and what each step does.

**Public link to share:** <https://quarieda.github.io/nigeria-election-macro-monitor/>.
It opens in any browser with no sign-in. The page is public.

There is also a clickable shortcut in the `dashboard` folder:
`dashboard\Nigeria Election Macro Monitor (public link).url`.

---

## Where each series comes from

| Data | Source | Updated how |
|---|---|---|
| Inflation (headline, food, core) | CBN API and bulletins | Automatically |
| Official exchange rate (NGN/USD) | CBN API | Automatically |
| M2, M3, policy rate | CBN API | Automatically |
| OMO and Treasury-bill auctions | CBN API | Automatically |
| External reserves | CBN API (end-of-month value) | Automatically |
| Interbank liquidity (banks' balance at the CBN) | CBN API (monthly average) | Automatically; gaps filled from the workbook |
| Quarterly and Annual Statistical Bulletins | CBN website (latest edition found automatically) | Automatically |
| FAAC amount shared | Office of the Accountant-General of the Federation (OAGF) | By hand, in the workbook |
| NGX All-Share Index (ASI) | Hand-compiled | By hand, in the workbook |
| GDP and government final consumption | NBS | By hand, in the workbook |
| Public debt, external and domestic (quarterly) | Debt Management Office reports | Automatically (new quarter picked up when the DMO posts it) |
| FGN recurrent and capital spending, deficit | CBN monthly FGN finances (end December 2024) | Automatically if CBN resumes the table |
| BDC (parallel-market) exchange rate | Hand-compiled daily workbook | By hand (`data/raw/manual/exchange_rate_daily.xlsx`) |
| Election dates | INEC | By hand |

The hand-compiled workbook is `data/raw/manual/panel_monthly_updated_v3_update.csv`.

**Daily exchange rates, official and BDC:** these are in a separate workbook, `data/raw/manual/exchange_rate_daily.xlsx`, with the columns DATE, INTERBANK and BDC.
- To update it, add new days at the bottom in date order, typing dates as dd/mm/yyyy, and save over the same file.
- The import repairs dates that Excel has turned around or given the wrong year, and lists every repair in `data/interim/manual/manual_import_log.csv`.
- The BDC rate appears on the 2027 watch (the "Naira, day by day" card). The official rate there is also downloaded from the CBN automatically.

---

## Case A: new CBN data (most series)

You do not edit any files. The pipeline downloads the data itself.

1. **Open a terminal in the project folder.**
   In VS Code: **Terminal → New Terminal**.

2. **Run the pipeline:**
   ```
   python scripts/run_pipeline.py
   ```
   - It downloads every CBN source and compares it with the previous download.
   - If nothing has changed, it stops and says so.
   - If something has changed, it rebuilds everything. This takes about 25 minutes, most of it for the Bayesian projection.

3. **Check the result:**
   - `data/results/update_report.md` lists what changed and the latest month of each series.
   - The run's log is in the `logs` folder.
   - If any step fails, the run stops and names the step (for example, R and Python disagreeing).

4. **Publish:**
   In Claude Code, type `/publish-dashboard` and approve the uploads when asked. This updates:
   - the online dashboard: <https://claude.ai/artifact/J4EiDXyJR5WvQ7PThMMmbM>
   - the public link: <https://quarieda.github.io/nigeria-election-macro-monitor/>

   The standalone file `dashboard/Nigeria_Election_Macro_Monitor.html` is updated in step 2 without any action from you.

---

## Case B: new release of a hand-compiled series

This applies to the FAAC amount shared (OAGF), ASI, GDP and government consumption (NBS), and to older reserves or interbank figures.

1. **Add the new rows to the workbook.**
   Use the same columns and units as the existing rows:

   | Series | Unit | Frequency |
   |---|---|---|
   | FAAC amount shared | ₦ billion | Monthly |
   | GDP (nominal and real), government final consumption | ₦ million | Quarterly |
   | External reserves | USD million | Monthly |
   | Interbank net industry balance | ₦ billion | Daily |
   | ASI | Index points | Monthly |

2. **Save it as CSV**, overwriting `data/raw/manual/panel_monthly_updated_v3_update.csv`.
   Keep the same file name and column headers, because the import script looks for them.

3. **Run the pipeline:**
   ```
   python scripts/run_pipeline.py
   ```
   - It detects that the workbook changed and rebuilds.
   - Corrections it made are listed in `data/interim/manual/manual_import_log.csv`, for example fixed dates, or days with an exact-zero balance treated as missing.

4. **Publish** with `/publish-dashboard`, as in Case A.

---

## Running it every week without doing anything

Register the weekly job once:
```
powershell -ExecutionPolicy Bypass -File scripts\schedule_weekly_update.ps1
```

- Every Monday at 08:00 it runs steps 1–3 of Case A by itself.
- You only need to run `/publish-dashboard` when convenient.

Publishing cannot be fully automatic, because every upload to the online dashboard needs your approval.

To stop the weekly job:
```
powershell -ExecutionPolicy Bypass -File scripts\schedule_weekly_update.ps1 -Remove
```

---

## Useful options

```
python scripts/run_pipeline.py               # download; rebuild only if a source changed
python scripts/run_pipeline.py --force       # rebuild even if nothing changed
python scripts/run_pipeline.py --commit      # also commit the updated files to git
python scripts/run_pipeline.py --no-publish  # skip preparing the online dashboard update
```

To refresh only the public link (for example after changing the page layout):
```
powershell -ExecutionPolicy Bypass -File scripts\publish_github_pages.ps1
```

---

## Special situations

| Situation | What to do |
|---|---|
| INEC changes the 2027 election date | Edit `data/raw/manual/election_dates.csv` and `next_vote_date` in `config/pipeline.json`, then run `python scripts/run_pipeline.py --force` |
| Re-estimate the model and paper on newer data | Change `estimation_end` in `config/pipeline.json`, then run with `--force`. Wait until monthly fiscal data resume, because the Fiscal Injection Index currently ends in December 2024 |
| The run stops with "missing sheet" | CBN renamed a bulletin table; the script needs adjusting |
| The run stops with "R and Python disagree" | One of the two estimations has changed; nothing is published until this is fixed |

---

## What new data change, and what they do not

- **Change with every release:** the 2027 election watch, the History charts and the projections to the vote. They always extend to the latest complete month.
- **Do not change:** the paper's estimates (Tables 5–7, Figures 7–8). They use the fixed estimation window 2000-01 to 2024-12 in `config/pipeline.json`.
  - They move only if CBN revises data inside that window.
  - If that happens, the run reports it and rebuilds `docs/Sketch_revised_sections_5-8.docx` automatically.

The monthly panel always ends at the **last complete month**. A partial month of daily or weekly data never enters a monthly figure.

---

## Automatic data checks

| Check | What the pipeline does |
|---|---|
| Auction records entered in thousands instead of millions | Divides them by 1,000 and lists them in `data/processed/auction_corrections.csv` |
| CPI rebasing (January 2025, 2024 = 100) | Uses the linked series to November 2024 and the official rebased headline from December 2024 |
| Inflation API repeating a month | Bulletin tables take priority wherever they have a value |
| R and Python results | The run fails if any point estimate differs by more than 0.001 |

More detail on sources: `data/raw/SOURCES.md`. Technical notes: `docs/updating.md`.
