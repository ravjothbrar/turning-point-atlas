# Live wire sources

`scripts/build_live.py` writes `data/live.json`. Every signal comes from a keyless
public primary source and is refreshed by `.github/workflows/refresh-data.yml`
every 6 hours (minute 17 UTC). The "Updates" column below is how often the
*source* publishes a new print, not how often we poll.

Honesty rules the script follows:

- No numbers are ever invented. If a source fails, the signal is listed in
  `errors` and the last good value from the previous `data/live.json` is kept
  with `"stale": true`. A signal with no previous value is simply omitted.
- Where a value is derived (y/y %, monthly change, sign flip, unit scaling) it is
  computed from the raw published series, as noted below.
- `released`: for ONS this is the CSV's "Release date". For FRED it is the
  series' HTTP `Last-Modified` date (the day FRED last updated it, which is
  usually the release day but can also be a revision day); with an optional
  `FRED_API_KEY` it is the start of the latest vintage (`realtime_start`)
  instead. For BoE and Treasury it is `null`, because the feeds don't give one.
- Policy-rate sparks (`us_fed_funds`, `uk_bank_rate`) use month-end values over
  ~24 months, because a 24-day daily spark would be flat. The last point is
  always the latest daily observation.

## United States

| id | Signal | Series / endpoint | Transform | Updates |
|---|---|---|---|---|
| us_cpi | CPI inflation, y/y | FRED `CPIAUCSL` (BLS CPI-U, SA) | 12-month % change of index | monthly |
| us_core_cpi | Core CPI, y/y | FRED `CPILFESL` (BLS) | 12-month % change | monthly |
| us_core_pce | Core PCE prices, y/y | FRED `PCEPILFE` (BEA) | 12-month % change | monthly |
| us_breakeven_5y | 5y breakeven inflation | FRED `T5YIE` | level | daily (business days) |
| us_unemployment | Unemployment rate | FRED `UNRATE` (BLS) | level | monthly |
| us_payrolls | Payrolls, monthly change | FRED `PAYEMS` (BLS) | month-on-month change, thousands | monthly |
| us_jobless_claims | Initial jobless claims | FRED `ICSA` (DOL) | level / 1000 | weekly (Thu) |
| us_gdp | Real GDP, q/q annualised | FRED `A191RL1Q225SBEA` (BEA) | level | quarterly (+ revisions monthly) |
| us_fed_funds | Effective fed funds rate | FRED `DFF` (NY Fed) | level | daily |
| us_2y | 2y Treasury yield | FRED `DGS2` (Treasury/Fed H.15) | level | daily |
| us_10y | 10y Treasury yield | FRED `DGS10` | level | daily |
| us_curve_10y2y | 10y minus 2y spread | FRED `T10Y2Y` | level | daily |
| us_mortgage_30y | 30y fixed mortgage rate | FRED `MORTGAGE30US` (Freddie Mac PMMS) | level | weekly (Thu) |
| us_debt | Total public debt outstanding | Fiscal Data `v2/accounting/od/debt_to_penny`, `tot_pub_debt_out_amt` | / 1e12 ($tn) | daily (business days, 1-day lag) |
| us_deficit_fytd | Federal deficit, fiscal YTD | Fiscal Data `v1/accounting/mts/mts_table_1`, current-FY "Year-to-Date" row, `current_month_dfct_sur_amt` | / 1e9 ($bn); positive = deficit; resets each October | monthly (~8th business day) |

URLs:

- FRED CSV: `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<ID>&cosd=<YYYY-MM-DD>`;
  human page `https://fred.stlouisfed.org/series/<ID>`
- Fiscal Data: `https://api.fiscaldata.treasury.gov/services/api/fiscal_service/...`;
  human pages <https://fiscaldata.treasury.gov/datasets/debt-to-the-penny/> and
  <https://fiscaldata.treasury.gov/datasets/monthly-treasury-statement/>

Licence: the underlying US data (BLS, BEA, DOL, Treasury, Federal Reserve H.15)
are works of the US federal government and in the public domain. FRED is a
redistributor run by the St. Louis Fed; the series used here carry no
third-party copyright notice on FRED. `MORTGAGE30US` is Freddie Mac data; FRED
redistributes it and Freddie Mac asks for attribution ("Freddie Mac Primary
Mortgage Market Survey"). University of Michigan sentiment (`UMCSENT`) was left
out on purpose because it is copyrighted and FRED lags it.

Notes:

- FRED's CDN stalls requests from scripts that send a browser-like User-Agent
  or an `Accept: */*` header, so the script sends only the generic
  `User-Agent: turning-point-atlas/1.0`.
- October 2025 CPI was never collected (US government shutdown), so FRED has no
  Oct 2025 index value and the Oct 2026 y/y rate can't be computed from it. The
  script shows the latest month it *can* compute and adds a `note` saying so.
  It never interpolates. Month-on-month changes (payrolls) also skip any pair
  with a missing month.
- `us_deficit_fytd`: `prev`/`change` compare with the same month of the previous
  fiscal year (not the previous month, which would be meaningless across the
  October reset).

## United Kingdom

| id | Signal | Series | Transform | Updates |
|---|---|---|---|---|
| uk_cpi | CPI inflation, y/y | ONS `D7G7` (MM23) | level | monthly (~3rd Wed) |
| uk_core_cpi | Core CPI, y/y | ONS `DKO8` (MM23; ex energy, food, alcohol, tobacco) | level | monthly |
| uk_unemployment | Unemployment rate (16+, SA) | ONS `MGSX` (LMS) | level; rolling 3-month LFS | monthly |
| uk_regular_pay | Regular pay growth, y/y | ONS `KAI9` (LMS; AWE regular pay, 3m avg) | level | monthly |
| uk_gdp | Real GDP, q/q (not annualised) | ONS `IHYQ` (PN2) | level | quarterly (first estimate + revisions) |
| uk_gdp_monthly | Monthly GDP, m/m | ONS `ECY2` (MGDP; GVA index) | month-on-month % change of the index | monthly |
| uk_psnb | Public sector net borrowing, month | ONS `J5II` (PUSF; PSNB ex banks, £m, NSA) | × −0.001: ONS shows borrowing as negative, flipped so positive = borrowing, in £bn | monthly |
| uk_bank_rate | Bank Rate | BoE `IUDBEDR` | level | changes at MPC meetings (8 a year), daily series |
| uk_10y_gilt | 10y gilt yield | BoE `IUDMNZC` (nominal zero-coupon, 10y, fitted curve) | level | daily (business days, ~1-day lag) |

URLs:

- ONS CSV: `https://www.ons.gov.uk/generator?format=csv&uri=<series uri>`, e.g.
  `/economy/inflationandpriceindices/timeseries/d7g7/mm23`; the human page is
  `https://www.ons.gov.uk<series uri>`.
- BoE CSV: `https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=01/Jan/2024&Dateto=now&SeriesCodes=IUDBEDR,IUDMNZC&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N`.
  An invalid code makes the whole request return an HTML error page, so codes are
  checked before being added. (`IUDMNPY` and `IUDSOIA` are *not* valid in the
  database.)

Licence:

- ONS: Open Government Licence v3.0. Attribute "Source: Office for National
  Statistics licensed under the Open Government Licence v.3.0".
- Bank of England: the statistical database is released under OGL v3.0
  ("Contains public sector information licensed under the Open Government
  Licence v3.0", Bank of England). Exclusions: the BoE terms leave out
  third-party data held in the database (for example some series sourced
  from commercial providers or other bodies, which keep their own terms), the
  Bank's logos and crest, and anything marked as third-party. Bank Rate and the
  BoE's own fitted gilt yield curves are Bank-produced, so OGL applies.
  Re-check the "Terms and conditions" link on any new series before adding it.

## Calling the sources from the browser (CORS)

Tested with `Origin: https://example.github.io` on 2026-11-29:

| Endpoint | `Access-Control-Allow-Origin` | Browser-pollable? |
|---|---|---|
| api.fiscaldata.treasury.gov | `*` | yes |
| home.treasury.gov daily yield-curve CSV | `*` | yes |
| api.bls.gov (v2 public API) | `*` | yes, but the keyless tier is capped per IP per day (25 queries), so a shared site would hit the cap. Better to poll once per visitor at most |
| fred.stlouisfed.org fredgraph.csv | none | no (needs this build script, or a proxy) |
| www.ons.gov.uk generator CSV | none | no |
| www.bankofengland.co.uk IADB CSV | none | no |

So the front end can poll Treasury (debt to the penny, MTS, daily par yield
curve) and, sparingly, BLS directly. FRED, ONS and BoE values have to come
through `data/live.json`.
