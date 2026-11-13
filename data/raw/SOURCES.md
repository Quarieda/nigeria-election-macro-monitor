# Data sources

Raw files are downloaded by `scripts/python/01_fetch_cbn.py` and must not be edited by hand.
`data/raw/cbn/_download_log.csv` records the URL, download time and checksum of each file.
Files in `data/raw/manual/` are entered or downloaded by hand and documented below.

## CBN JSON APIs (cbn.gov.ng/api/...)

| File | Endpoint | Content | Frequency | Coverage |
|---|---|---|---|---|
| api_money_credit_monthly.json | GetAllMoneyAndCreditStats | M1, M2, M3, base money, credit | Monthly | M2 1993–, M3 Dec 2009– |
| api_inflation_monthly.json | GetAllInflationRates | Headline, food, core inflation | Monthly | 2003– |
| api_exchange_rates_daily.json | GetAllExchangeRates | Official rates, all currencies | Daily | Dec 2001– |
| api_exchange_rates_monthly_avg.json | GetAllMonthlyAvgExchRates | DAS / IFEM / BDC averages | Monthly | 2004–2021 |
| api_omo_auctions.json | GetAllSecuritiesOMO | OMO auction results | Per auction | 2002– |
| api_ntb_auctions.json | GetAllSecuritiesNTB | NTB primary auctions | Per auction | 2002– |
| api_cbn_daily_operations.json | GetAllFinancialData | OMO sales/repayments, SDF, repo; banks' opening balance at the CBN (interbank liquidity) | Daily | Nov 2009– |
| api_external_reserves_daily.json | GetAllReserves | Gross, liquid and blocked external reserves (USD) | Daily | Apr 2006– |
| api_money_market_monthly.json | GetAllMoneyMarketIndicators | MPR, T-bill rate, interbank | Monthly | 2006– |
| api_crude_oil_monthly.json | GetAllCrudeOilPrices | Bonny Light price, production | Monthly | 2006– |

## CBN bulletins (Excel)

File names are stable; the edition each run used is recorded in `_download_log.csv` (column `edition`).

| File | Edition | Tables used |
|---|---|---|
| asb_latest_external_sector.xlsx | Latest Annual Statistical Bulletin (found automatically) | D.4.1 official NGN/USD monthly average from 1981 |
| asb_latest_real_sector.xlsx | Latest Annual Statistical Bulletin | C.2.1 CPI (cross-check) |
| asb_latest_financial_sector.xlsx | Latest Annual Statistical Bulletin | A.1.3 quarterly monetary aggregates (cross-check) |
| asb2023_public_finance.xlsx | Annual Statistical Bulletin 2023 (fixed) | B.1.1 FGN finances (annual, 1981–2023); B.3.3 FAAC by tier (2001–2023). Last edition with these tables. |
| qsb_fiscal_tables.xlsx | Newest Quarterly Bulletin that carries "Monthly FGN Finances" (currently Dec 2024) | B.1 federally collected revenue and FAAC pool; B.2 monthly FGN finances (Jan 2010 – Dec 2024) |
| qsb_latest_tables.xlsx | Latest Quarterly Statistical Bulletin (found automatically) | C.1.1a CPI linked series (to Nov 2024); C.1.1b rebased CPI, 2024 = 100 (from Dec 2024); D.13 exchange rates |

## Known source-data issues handled in the code

| Issue | Handling |
|---|---|
| C.1.1a Dec 2024 index resets to 100 (y/y 15.4% instead of 34.8%) and runs ~3 points below the official headline from 2025 | Switch to C.1.1b (official rebased headline) from Dec 2024 |
| Inflation API repeats May 2025 in Jun 2025 | Bulletin tables take priority wherever they have a value |
| Some OMO/NTB auction records in NGN thousands instead of millions (NTB May 2014, Sep 2016; OMO Nov 2025, Jun 2026; NTB May and Aug 2026) | Records above NGN 5 trillion, or 50x the amount offered, divided by 1,000; logged in data/processed/auction_corrections.csv |

## Manual

| File | Content | Status |
|---|---|---|
| manual/election_dates.csv | General election dates 1999–2027 (INEC) | Entered by hand; the 2027 date is still to be confirmed |
| manual/exchange_rate_daily.xlsx | Daily naira per US dollar: interbank (official) and BDC (parallel market), Jan 2017 – (copy of the user's 'Exchange Rate_daily.xlsx', 13 Nov 2026, kept unchanged) | Read by `02b_import_manual_series.py`. Excel had converted some dd/mm/yyyy dates with day and month swapped and some typed with the wrong year; dates are resolved by row order and every repair is logged. Interbank matches the CBN API (median gap NGN 0.50); BDC is shown on the 2027 watch for monitoring only |
| manual/panel_monthly_updated_v3_update.csv | Hand-compiled workbook (v3 update, 6 Nov 2026), kept unchanged. Read by `02b_import_manual_series.py` for: NGX All-Share Index and gross external reserves (USD million), monthly Jan 2000 – Jun 2026; daily closing net industry balance (NGN billion), 9 Jun 2010 – 3 Nov 2026 (the DMB net balance column is not used; exact-zero days are treated as missing); FAAC amount shared from the Office of the Accountant-General of the Federation (entered in NGN billion), Jul 2023 – Sep 2026; quarterly NGDP, RGDP and government final consumption (NGN million), 2010Q1 – 2026Q1 | Its panel columns are ignored (Excel rounded them to 3 significant figures and they predate the CPI rebasing fix). Corrections are logged in `data/interim/manual/manual_import_log.csv`. FAAC: OAGF. Source of the other blocks still to be recorded |

## Known gaps (to be filled manually or by interpolation)

| Need | Gap | Proposed source |
|---|---|---|
| Monthly FGN fiscal data before 2010 | Only annual data exists for 1999–2009 | Disaggregate the annual series to months (Chow-Lin/Denton), flagged as interpolated |
| Monthly FGN fiscal data for 2025 onward | CBN stopped publishing the monthly table after the Dec 2024 edition | OAGF / Budget Office reports, or CBN Monthly Economic Reports (manual) |
| Monthly FAAC allocations before 2010 and in 2025 | Monthly table covers 2010–Jan 2025 only | FAAC communiqués / NBS FAAC disbursement reports (manual) |
| Fuel subsidy | No CBN series | NEITI / NNPC / Budget Office annual figures (manual); subsidy removed May 2023 |
| Monthly CPI for 1999 | CBN monthly CPI starts Jan 2000 | NBS archive (manual), or start the sample in Jan 2000 |
| M3 before Dec 2009 | Not published | Use M2 for the long sample, or splice M3 with M2 growth |
