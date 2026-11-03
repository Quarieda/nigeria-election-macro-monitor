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
| api_cbn_daily_operations.json | GetAllFinancialData | OMO sales/repayments, SDF, repo | Daily | Nov 2009– |
| api_money_market_monthly.json | GetAllMoneyMarketIndicators | MPR, T-bill rate, interbank | Monthly | 2006– |
| api_crude_oil_monthly.json | GetAllCrudeOilPrices | Bonny Light price, production | Monthly | 2006– |

## CBN bulletins (Excel)

| File | Edition | Tables used |
|---|---|---|
| asb2025_external_sector.xlsx | Annual Statistical Bulletin 2025 | D.4.1 official NGN/USD monthly average, 1981–2025 |
| asb2025_real_sector.xlsx | Annual Statistical Bulletin 2025 | C.2.1 CPI (cross-check) |
| asb2025_financial_sector.xlsx | Annual Statistical Bulletin 2025 | A.1.3 quarterly monetary aggregates (cross-check) |
| asb2023_public_finance.xlsx | Annual Statistical Bulletin 2023 | B.1.1 FGN finances (annual, 1981–2023); B.3.3 FAAC by tier (2001–2023). This is the last edition with these tables. |
| qsb2024q4_tables.xlsx | Quarterly Statistical Bulletin, Dec 2024 | B.1 federally collected revenue and FAAC pool; B.2 monthly FGN finances (Jan 2010 – Dec 2024). This is the last edition with these tables. |
| qsb2026q2_tables.xlsx | Quarterly Statistical Bulletin, Jun 2026 | C.1.1a CPI (Dec 2024 = 100) from Jan 2000; D.13 exchange rates |

## Manual

| File | Content | Status |
|---|---|---|
| manual/election_dates.csv | General election dates 1999–2027 (INEC) | Entered by hand; the 2027 date is still to be confirmed |

## Known gaps (to be filled manually or by interpolation)

| Need | Gap | Proposed source |
|---|---|---|
| Monthly FGN fiscal data before 2010 | Only annual data exists for 1999–2009 | Disaggregate the annual series to months (Chow-Lin/Denton), flagged as interpolated |
| Monthly FGN fiscal data for 2025 onward | CBN stopped publishing the monthly table after the Dec 2024 edition | OAGF / Budget Office reports, or CBN Monthly Economic Reports (manual) |
| Monthly FAAC allocations before 2010 and in 2025 | Monthly table covers 2010–Jan 2025 only | FAAC communiqués / NBS FAAC disbursement reports (manual) |
| Fuel subsidy | No CBN series | NEITI / NNPC / Budget Office annual figures (manual); subsidy removed May 2023 |
| Monthly CPI for 1999 | CBN monthly CPI starts Jan 2000 | NBS archive (manual), or start the sample in Jan 2000 |
| M3 before Dec 2009 | Not published | Use M2 for the long sample, or splice M3 with M2 growth |
