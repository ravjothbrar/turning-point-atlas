# US data sources (scripts/build_us.py → data/us.json)

Python 3.11+, standard library only (xlsx is read with zipfile + xml). No API keys needed;
`FRED_API_KEY` is used for ALFRED vintage dates if it is set. Run: `python3 scripts/build_us.py`.
If a source fails, that event or watch item keeps its previous version from data/us.json,
and the script prints a warning.

| Source | URL | Used for | Licence / terms |
|---|---|---|---|
| Philadelphia Fed SPF median levels | https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/survey-of-professional-forecasters/historical-data/medianlevel.xlsx | Sheets RGDP (RGDPA/RGDPB), UNEMP (UNEMP1-6), CPI (CPIA/B/C, Q4-on-Q4), TBOND (TBOND2) | Free to use with attribution to the Federal Reserve Bank of Philadelphia |
| SPF release dates | .../survey-of-professional-forecasters/spf-release-dates.txt | `forecast.published` (news release) and survey deadlines | same |
| Philly Fed Real-Time Data Set | .../real-time-data/data-files/xlsx/routputMvQd.xlsx, rucQvMd.xlsx, pcpiMvMd.xlsx | Real-time previous-year GDP level for SPF growth; first-release actuals for the 1990-2019 error bands | same |
| ALFRED (St. Louis Fed) | https://alfred.stlouisfed.org/graph/alfredgraph.csv?id=SERIES&vintage_date=YYYY-MM-DD ; vintage list from https://alfred.stlouisfed.org/series/downloaddata?seid=SERIES | First-published values and their dates: GDPC1, UNRATE, CPIAUCSL, MTSDS133FMS (publication dates of the September MTS) | Data from BEA/BLS/Treasury are US public domain; FRED/ALFRED terms of use apply to the service, and attribution is requested |
| FRED | https://fred.stlouisfed.org/graph/fredgraph.csv?id=SERIES (cosd/coed) | Latest vintages (revised): GDPC1, UNRATE, CPIAUCSL; GDP (fiscal-year nominal GDP); DGS2/DGS10 2010-2019 (daily-change bands) and 1992-2019 (TBOND band) | same |
| CBO eval-projections | https://raw.githubusercontent.com/US-CBO/eval-projections/main/input_data/baselines.csv and actuals.csv | Jan 2020 baseline deficits; spring baselines 1984-2019 and CBO actuals for deficit bands; latest baseline (Feb 2026) for the watch item | US government work, public domain |
| US Treasury par yield curve | https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/YEAR/all?type=daily_treasury_yield_curve&field_tdr_date_value=YEAR&page&_format=csv | Daily 2-year (SVB) and 10-year (tariffs, watch) closes. Falls back to FRED DGS2/DGS10 if unavailable | Public domain |
| Treasury Fiscal Data, MTS table 1 | https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/mts/mts_table_1 | Fiscal-year deficits (September Year-to-Date rows). The next September's prior-year block is used as "revised". Latest FYTD deficit for the watch item | Public domain |
| FRED release calendar | https://fred.stlouisfed.org/releases/calendar?rid=10 / 50 | `resolves` dates, when already scheduled | FRED terms |

## Usual-miss bands (90th percentile of absolute errors, linear interpolation)
- SPF GDP, CPI: surveys from the same quarter as the event survey, 1990-2019. Only target years up to 2019 are included, so the pandemic is left out. Actuals are first releases from the RTDSM vintages. Lehman also leaves out the 2008-09 targets. CPI vintages start in Nov 1998, so actuals before 1999 come from that first vintage. CPIC (two years ahead) exists only from 2007, giving 12 errors.
- SPF unemployment: every survey 1990-2019, grouped by quarters ahead (UNEMP2..6), 116-120 errors each.
- SPF TBOND (watch only): current-quarter forecasts 1992-2019 against quarterly averages of DGS10.
- CBO deficits: spring baselines 1984-2019, grouped by projection year, target FY up to 2019. Each error is taken as a share of fiscal-year nominal GDP (latest FRED GDP), then scaled back to $bn with the target year's GDP.
- Daily yields: 90th percentile of |y(t+k) - y(t)| over all 2010-2019 trading days, for k = 1..30. The expected path stays flat at the pre-event close. That is a market price, not a pure forecast.

## Values not obtained / caveats
- The SPF Q3 2008 survey has no 2010 annual GDP forecast (RGDPC/D start in 2010), so the Lehman event covers 2008-09 only.
- SPF Q1 2020 runs only to 2021 Q1 (five quarters), not 2021 Q4.
- October 2025 CPI and unemployment were never published (federal shutdown). Q4 2025 CPI averages two months. The 2026 CPI watch item therefore shows the September 2026 12-month rate.
- Exact CBO baseline publication days are not in the GitHub file, which gives months only. 28 Jan 2020 is hard-coded as a label. The watch item shows the month only. CBO may have published a newer baseline than the GitHub file holds.
- Publication dates of the September MTS come from ALFRED's first vintage of MTSDS133FMS, which normally matches the Treasury release day.
- `resolves` dates for releases in January 2027 and later are not on the FRED calendar yet, so they are given as a month.
- Philadelphia Fed and FRED ask for attribution. They do not claim copyright in the underlying federal statistics.
