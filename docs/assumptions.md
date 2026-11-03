# Data assumptions

These are the working assumptions behind `data/processed/panel_monthly.csv`. Each one names its alternative so it can be revisited.

## Sample
- **Estimation sample: Jan 2000 – Dec 2024 (300 months).** CBN monthly CPI starts in Jan 2000, and the monthly FGN fiscal table ends in Dec 2024.
- **Election cycles covered:** 2003, 2007, 2011, 2015, 2019 and 2023. The Feb 1999 election falls before the sample, and 2027 is out of sample (projection only).

## Frequency conversion
| Type | Rule | Series |
|---|---|---|
| Rates | Monthly average | Exchange rate, policy rate |
| Stocks | End of month | M2, M3, base money |
| Flows | Monthly sum | OMO and Treasury bill sales and maturities |
| Annual fiscal, 2000–2009 | Denton-Cholette to months (annual totals preserved, smooth path), flagged `*_interp = 1` | Expenditure, revenue, balance, FAAC |

- **Splice at 2010:** monthly CBN data replaces the interpolated values from Jan 2010, so a small level break at the 2009/2010 join is possible.
- **Seasonality:** removed by using 12-month log changes, after a 3-month average for the noisy fiscal flows.

## Constructed indices
- **ESI (Election Spending Index), 0–1:**
  - Ramps up linearly from 6 months before the first general-election vote of each cycle (primaries and campaign).
  - Equals 1 in the month before and the month of the vote.
  - Falls to 0.5 one month after and 0.25 two months after.
  - It is a deterministic (simulated) profile, entered as an exogenous shock. The counterfactual sets ESI = 0.
- **FII (Fiscal Injection Index):**
  - The z-score of FGN recurrent-expenditure growth.
  - **Fuel subsidies are excluded** because no consistent monthly or annual series exists over 2000–2024. Subsidies were also removed in May 2023.
- **LII (Liquidity Injection Index):** the average of three z-scores:
  - M2 growth.
  - Net OMO injection: 12-month sum as a percentage of M2.
  - Net Treasury bill injection: 12-month sum as a percentage of M2.
  - Net injection = maturities − new sales. Maturities are rebuilt from each auction's maturity date, because the published "repaid" field is mostly zero. Rebuilt OMO maturities match CBN daily-operations repayments with a correlation of 0.83.
- **M2** is used for the full sample. **M3** exists only from Dec 2009 and enters the extended model for 2010–2024 only.

## Exchange-rate regimes
Step dummies are included for Jun 2016 (flexible interbank window), Jun 2023 (unification under NFEM) and Feb 2024 (the post-unification jump). The official rate is used throughout, not the parallel-market rate.

## Data kept as published
- **Oct 2011:** FGN total expenditure is negative.
- **Mar and Dec 2017:** the values are unusually large, and the 2017 monthly sum is about 25–40% above the annual table.
- **Provisional figures:** fiscal data for 2022–2024 is provisional.

## Not available (and how it is handled)
| Item | Handling |
|---|---|
| Fuel subsidy | Excluded from FII; stated on the dashboard |
| Monthly fiscal data for 2025 onward | Outside the estimation sample |
| FAAC in 2000 | Missing (annual FAAC table starts in 2001), so FAAC models start in 2002 |
| 2027 election date | To confirm from the INEC timetable; used only for the dashboard projection |
