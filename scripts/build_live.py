#!/usr/bin/env python3
"""Build data/live.json: the "live wire" feed for Turning Point Atlas.

Fetches the latest prints of ~20 UK and US macro signals from keyless primary
sources (FRED, US Treasury Fiscal Data, ONS, Bank of England) and writes one
JSON file the front end can read. Python 3.11 standard library only.

Rules:
  * Never invent numbers. If a source fails, the signal is recorded in
    "errors" and the previous value from the existing data/live.json is
    carried forward with "stale": true (or dropped if there is none).
  * Derived values (y/y %, monthly change, sign flips) are computed here from
    the raw published series and documented in scripts/LIVE_SOURCES.md.

Usage:  python scripts/build_live.py [--out data/live.json]
Optional env: FRED_API_KEY (not required; used only for FRED release dates).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(ROOT, "data", "live.json")
SPARK_N = 24

# FRED (Akamai) rejects browser-looking UAs from scripts; ONS/BoE prefer one.
UA_GENERIC = "turning-point-atlas/1.0"
UA_BROWSER = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 turning-point-atlas/1.0")

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
TODAY = dt.date.today()


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    # Honour a proxy CA bundle when one is configured (never disable checks).
    for var in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
        path = os.environ.get(var)
        if path and os.path.exists(path):
            ctx.load_verify_locations(cafile=path)
    if os.path.exists("/root/.ccr/ca-bundle.crt"):
        ctx.load_verify_locations(cafile="/root/.ccr/ca-bundle.crt")
    return ctx


_CTX = _ssl_context()


def fetch(url: str, ua: str = UA_GENERIC, timeout: int = 40) -> tuple[str, dict]:
    """GET url -> (text, headers). On 403 wait 30 s and retry once; on
    connection errors retry twice with a short backoff."""
    # No Accept header: FRED's CDN silently stalls requests that send "Accept: */*".
    headers = {"User-Agent": ua}
    last_err: Exception | None = None
    tried_403 = False
    attempt = 0
    while attempt < 3:
        attempt += 1
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
                raw = r.read()
                text = raw.decode("utf-8-sig", errors="replace")
                return text, dict(r.headers)
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code == 403 and not tried_403:
                tried_403 = True
                time.sleep(30)
                continue
            if e.code >= 500:
                time.sleep(5)
                continue
            break
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            last_err = e
            time.sleep(5)
    raise RuntimeError(f"fetch failed: {last_err}")


def http_date_to_iso(value: str | None) -> str | None:
    if not value:
        return None
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(value).date().isoformat()
    except Exception:
        return None


# --------------------------------------------------------------------------
# Period labels
# --------------------------------------------------------------------------
def label_for(date: dt.date, freq: str) -> str:
    if freq == "monthly":
        return f"{MONTHS[date.month - 1]} {date.year}"
    if freq == "quarterly":
        return f"Q{(date.month - 1) // 3 + 1} {date.year}"
    return date.isoformat()


def rnd(x: float, nd: int = 3) -> float:
    return round(x, nd)


# --------------------------------------------------------------------------
# Transforms on a list of (date, value) sorted ascending
# --------------------------------------------------------------------------
def t_level(obs, scale=1.0):
    return [(d, v * scale) for d, v in obs]


def _months_apart(a: dt.date, b: dt.date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def t_yoy(obs, lag=12):
    """% change on the same month a year earlier, matched by date so that a
    missing month (e.g. the Oct 2025 US shutdown gap) does not misalign."""
    by_month = {(d.year, d.month): v for d, v in obs}
    out = []
    for d, v in obs:
        y, m = divmod(d.year * 12 + d.month - 1 - lag, 12)
        v0 = by_month.get((y, m + 1))
        if v0:
            out.append((d, (v / v0 - 1) * 100))
    return out


def t_diff(obs, scale=1.0):
    """Month-on-month change; skipped where the previous month is missing."""
    return [(obs[i][0], (obs[i][1] - obs[i - 1][1]) * scale) for i in range(1, len(obs))
            if _months_apart(obs[i - 1][0], obs[i][0]) == 1]


def t_pct_change(obs):
    return [(obs[i][0], (obs[i][1] / obs[i - 1][1] - 1) * 100) for i in range(1, len(obs))
            if obs[i - 1][1] and _months_apart(obs[i - 1][0], obs[i][0]) == 1]


def month_end_sample(obs):
    """Keep the last observation of each calendar month (for daily policy rates
    whose day-to-day spark would be flat)."""
    by_month = {}
    for d, v in obs:
        by_month[(d.year, d.month)] = (d, v)
    return [by_month[k] for k in sorted(by_month)]


# --------------------------------------------------------------------------
# Signal assembly
# --------------------------------------------------------------------------
def make_signal(spec: dict, series: list, released: str | None, nd: int = 3) -> dict:
    if len(series) < 2:
        raise RuntimeError("not enough observations")
    freq = spec["freq"]
    last_d, last_v = series[-1]
    prev_v = series[-2][1]
    if spec.get("prev_lag"):  # compare with the same period N months earlier
        match = [v for d, v in series if _months_apart(d, last_d) == spec["prev_lag"]]
        if not match:
            raise RuntimeError("no comparison observation for prev")
        prev_v = match[-1]
    spark_src = month_end_sample(series) if spec.get("spark_monthly") else series
    # make sure the spark ends on the latest observation
    if spark_src[-1][0] != last_d:
        spark_src = spark_src + [series[-1]]
    spark_src = spark_src[-SPARK_N:]
    spark_freq = "monthly" if spec.get("spark_monthly") else freq
    sig = {
        "id": spec["id"],
        "region": spec["region"],
        "topic": spec["topic"],
        "name": spec["name"],
        "value": rnd(last_v, nd),
        "unit": spec["unit"],
        "period": spec.get("period_fmt", lambda d: label_for(d, freq))(last_d),
        "released": released,
        "prev": rnd(prev_v, nd),
        "change": rnd(rnd(last_v, nd) - rnd(prev_v, nd), nd),
        "freq": freq,
        "source": spec["source"],
        "series": spec["series"],
        "url": spec["url"],
        "spark": [rnd(v, nd) for _, v in spark_src],
        # month-end sampled sparks are labelled by month, except the latest point
        "spark_labels": [label_for(d, freq if d == last_d else spark_freq) for d, _ in spark_src],
    }
    if spec.get("note"):
        sig["note"] = spec["note"]
    return sig


# ---------------------------------- FRED ----------------------------------
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}&cosd={start}"
FRED_PAGE = "https://fred.stlouisfed.org/series/{id}"


def fred_obs(series_id: str, start: dt.date):
    text, headers = fetch(FRED_CSV.format(id=series_id, start=start.isoformat()), UA_GENERIC)
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or rows[0][0].lower() not in ("observation_date", "date"):
        raise RuntimeError("unexpected FRED CSV header: " + (rows[0][0] if rows else "empty"))
    obs = []
    for r in rows[1:]:
        if len(r) < 2 or r[1] in ("", "."):
            continue
        obs.append((dt.date.fromisoformat(r[0]), float(r[1])))
    return obs, http_date_to_iso(headers.get("Last-Modified"))


def fred_release_date(series_id: str) -> str | None:
    """With an optional FRED_API_KEY, return the start of the latest vintage
    (the date the current value was published). Otherwise None."""
    key = os.environ.get("FRED_API_KEY")
    if not key:
        return None
    try:
        url = ("https://api.stlouisfed.org/fred/series/observations?series_id="
               f"{series_id}&api_key={urllib.parse.quote(key)}&file_type=json"
               "&sort_order=desc&limit=1")
        text, _ = fetch(url, UA_GENERIC, timeout=30)
        o = json.loads(text)["observations"][0]
        return o.get("realtime_start")
    except Exception:
        return None


FRED_SPECS = [
    dict(id="us_cpi", series="CPIAUCSL", region="US", topic="Prices", name="US CPI inflation, y/y",
         unit="%", freq="monthly", years=4, transform=t_yoy, nd=2),
    dict(id="us_core_cpi", series="CPILFESL", region="US", topic="Prices", name="US core CPI, y/y",
         unit="%", freq="monthly", years=4, transform=t_yoy, nd=2),
    dict(id="us_core_pce", series="PCEPILFE", region="US", topic="Prices", name="US core PCE prices, y/y",
         unit="%", freq="monthly", years=4, transform=t_yoy, nd=2),
    dict(id="us_breakeven_5y", series="T5YIE", region="US", topic="Prices", name="US 5y breakeven inflation",
         unit="%", freq="daily", days=60, transform=t_level, nd=2),
    dict(id="us_unemployment", series="UNRATE", region="US", topic="Jobs", name="US unemployment rate",
         unit="%", freq="monthly", years=3, transform=t_level, nd=1),
    dict(id="us_payrolls", series="PAYEMS", region="US", topic="Jobs", name="US payrolls, monthly change",
         unit="k", freq="monthly", years=3, transform=t_diff, nd=0),
    dict(id="us_jobless_claims", series="ICSA", region="US", topic="Jobs", name="US initial jobless claims",
         unit="k", freq="weekly", days=240, transform=lambda o: t_level(o, 0.001), nd=1),
    dict(id="us_gdp", series="A191RL1Q225SBEA", region="US", topic="Growth",
         name="US real GDP, q/q annualised", unit="%", freq="quarterly", years=8, transform=t_level, nd=1),
    dict(id="us_fed_funds", series="DFF", region="US", topic="Rates", name="US effective fed funds rate",
         unit="%", freq="daily", years=3, transform=t_level, nd=2, spark_monthly=True),
    dict(id="us_2y", series="DGS2", region="US", topic="Rates", name="US 2y Treasury yield",
         unit="%", freq="daily", days=60, transform=t_level, nd=2),
    dict(id="us_10y", series="DGS10", region="US", topic="Rates", name="US 10y Treasury yield",
         unit="%", freq="daily", days=60, transform=t_level, nd=2),
    dict(id="us_curve_10y2y", series="T10Y2Y", region="US", topic="Rates", name="US 10y minus 2y spread",
         unit="%", freq="daily", days=60, transform=t_level, nd=2),
    dict(id="us_mortgage_30y", series="MORTGAGE30US", region="US", topic="Rates",
         name="US 30y mortgage rate", unit="%", freq="weekly", days=240, transform=t_level, nd=2),
]


def build_fred(spec: dict) -> dict:
    if "years" in spec:
        start = TODAY.replace(year=TODAY.year - spec["years"], day=1)
    else:
        start = TODAY - dt.timedelta(days=spec["days"])
    obs, last_mod = fred_obs(spec["series"], start)
    series = spec["transform"](obs)
    released = fred_release_date(spec["series"]) or last_mod
    full = dict(spec, source="FRED (St. Louis Fed)", url=FRED_PAGE.format(id=spec["series"]))
    if obs and series and obs[-1][0] > series[-1][0]:
        # e.g. Oct 2025 CPI was never collected (US government shutdown), so the
        # Oct 2026 y/y rate cannot be computed from the index. Say so; don't guess.
        full["note"] = (f"Index for {label_for(obs[-1][0], spec['freq'])} is published, but the "
                        f"year-earlier month is missing from the source, so the latest computable "
                        f"rate is {label_for(series[-1][0], spec['freq'])}.")
    return make_signal(full, series, released, spec.get("nd", 3))


# ------------------------------ Fiscal Data -------------------------------
FD = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service"


def build_debt() -> dict:
    url = (f"{FD}/v2/accounting/od/debt_to_penny?fields=record_date,tot_pub_debt_out_amt"
           "&sort=-record_date&page%5Bsize%5D=" + str(SPARK_N))
    text, _ = fetch(url, UA_GENERIC)
    data = json.loads(text)["data"]
    series = sorted((dt.date.fromisoformat(r["record_date"]), float(r["tot_pub_debt_out_amt"]) / 1e12)
                    for r in data)
    spec = dict(id="us_debt", region="US", topic="Borrowing", name="US total public debt outstanding",
                unit="$tn", freq="daily", source="US Treasury Fiscal Data",
                series="debt_to_penny.tot_pub_debt_out_amt",
                url="https://fiscaldata.treasury.gov/datasets/debt-to-the-penny/debt-to-the-penny")
    return make_signal(spec, series, None, 4)


def build_deficit() -> dict:
    url = (f"{FD}/v1/accounting/mts/mts_table_1?filter=classification_desc:eq:Year-to-Date"
           "&fields=record_date,classification_desc,current_month_dfct_sur_amt,line_code_nbr"
           "&sort=-record_date&page%5Bsize%5D=100")
    text, _ = fetch(url, UA_GENERIC)
    rows = json.loads(text)["data"]
    # Each monthly statement has two "Year-to-Date" rows: prior FY total and
    # current FY to date. The current FY row has the higher line number.
    best: dict[str, tuple[int, float]] = {}
    for r in rows:
        try:
            ln = int(r["line_code_nbr"])
            v = float(r["current_month_dfct_sur_amt"])
        except (TypeError, ValueError):
            continue
        rd = r["record_date"]
        if rd not in best or ln > best[rd][0]:
            best[rd] = (ln, v)
    series = sorted((dt.date.fromisoformat(k), v / 1e9) for k, (_, v) in best.items())[-SPARK_N:]

    def fy_label(d: dt.date) -> str:
        fy = d.year + 1 if d.month >= 10 else d.year
        return f"FY{fy} to {MONTHS[d.month - 1]} {d.year}"

    spec = dict(id="us_deficit_fytd", region="US", topic="Borrowing",
                name="US federal deficit, fiscal year to date", unit="$bn", freq="monthly",
                source="US Treasury Monthly Treasury Statement",
                series="mts_table_1.current_month_dfct_sur_amt (Year-to-Date)",
                url="https://fiscaldata.treasury.gov/datasets/monthly-treasury-statement/",
                period_fmt=fy_label, prev_lag=12,
                note="Positive = deficit. prev/change compare with the same point of the previous fiscal "
                     "year. Resets each October (start of US fiscal year), so the spark is a sawtooth.")
    return make_signal(spec, series, None, 1)


# ---------------------------------- ONS -----------------------------------
ONS_CSV = "https://www.ons.gov.uk/generator?format=csv&uri={uri}"
ONS_PAGE = "https://www.ons.gov.uk{uri}"
ONS_MON = {m.upper(): i + 1 for i, m in enumerate(MONTHS)}


def ons_obs(uri: str, freq: str):
    text, _ = fetch(ONS_CSV.format(uri=uri), UA_BROWSER)
    released = None
    obs = []
    for r in csv.reader(io.StringIO(text)):
        if len(r) < 2:
            continue
        key, val = r[0].strip(), r[1].strip()
        if key == "Release date":
            try:
                released = dt.datetime.strptime(val, "%d-%m-%Y").date().isoformat()
            except ValueError:
                pass
            continue
        parts = key.split()
        if len(parts) != 2 or not parts[0].isdigit() or val == "":
            continue
        year, p = int(parts[0]), parts[1].upper()
        if freq == "monthly" and p in ONS_MON:
            d = dt.date(year, ONS_MON[p], 1)
        elif freq == "quarterly" and p in ("Q1", "Q2", "Q3", "Q4"):
            d = dt.date(year, (int(p[1]) - 1) * 3 + 1, 1)
        else:
            continue
        try:
            obs.append((d, float(val)))
        except ValueError:
            continue
    obs.sort()
    if not obs:
        raise RuntimeError("no observations parsed from ONS CSV")
    return obs, released


ONS_SPECS = [
    dict(id="uk_cpi", series="D7G7", uri="/economy/inflationandpriceindices/timeseries/d7g7/mm23",
         region="UK", topic="Prices", name="UK CPI inflation, y/y", unit="%", freq="monthly", nd=1),
    dict(id="uk_core_cpi", series="DKO8", uri="/economy/inflationandpriceindices/timeseries/dko8/mm23",
         region="UK", topic="Prices", name="UK core CPI, y/y", unit="%", freq="monthly", nd=1),
    dict(id="uk_unemployment", series="MGSX",
         uri="/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms",
         region="UK", topic="Jobs", name="UK unemployment rate", unit="%", freq="monthly", nd=1,
         note="Labour Force Survey, rolling 3 months ending in the period shown."),
    dict(id="uk_regular_pay", series="KAI9",
         uri="/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai9/lms",
         region="UK", topic="Jobs", name="UK regular pay growth, y/y", unit="%", freq="monthly", nd=1,
         note="Average weekly earnings, regular pay, 3-month average vs a year earlier."),
    dict(id="uk_gdp", series="IHYQ", uri="/economy/grossdomesticproductgdp/timeseries/ihyq/pn2",
         region="UK", topic="Growth", name="UK real GDP, q/q", unit="%", freq="quarterly", nd=1,
         note="Not annualised (multiply by ~4 to compare with the US figure)."),
    dict(id="uk_gdp_monthly", series="ECY2", uri="/economy/grossdomesticproductgdp/timeseries/ecy2/mgdp",
         region="UK", topic="Growth", name="UK monthly GDP, m/m", unit="%", freq="monthly", nd=2,
         transform=t_pct_change, note="Month-on-month % change computed from the ONS monthly GVA index."),
    dict(id="uk_psnb", series="J5II",
         uri="/economy/governmentpublicsectorandtaxes/publicsectorfinance/timeseries/j5ii/pusf",
         region="UK", topic="Borrowing", name="UK public sector net borrowing, month", unit="£bn",
         freq="monthly", nd=1, transform=lambda o: t_level(o, -0.001),
         note="PSNB excluding public sector banks, not seasonally adjusted. ONS publishes borrowing as a "
              "negative number; sign flipped here so positive = borrowing."),
]


def build_ons(spec: dict) -> dict:
    obs, released = ons_obs(spec["uri"], spec["freq"])
    series = spec.get("transform", t_level)(obs)
    full = dict(spec, source="ONS", url=ONS_PAGE.format(uri=spec["uri"]))
    return make_signal(full, series, released, spec.get("nd", 3))


# ------------------------------ Bank of England ---------------------------
BOE_CSV = ("https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes"
           "&Datefrom={start}&Dateto=now&SeriesCodes={codes}&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N")
BOE_PAGE = ("https://www.bankofengland.co.uk/boeapps/database/fromshowcolumns.asp?"
            "Travel=NIxAZxSUx&FromSeries=1&ToSeries=50&DAT=RNG&FD=1&FM=Jan&FY=2020&TD=31&TM=Dec&TY=2099"
            "&FNY=Y&CSVF=TT&html.x=66&html.y=26&SeriesCodes={code}&UsingCodes=Y&Filter=N&title={code}&VPD=Y")

BOE_SPECS = [
    dict(id="uk_bank_rate", series="IUDBEDR", region="UK", topic="Rates", name="UK Bank Rate",
         unit="%", freq="daily", nd=2, spark_monthly=True),
    dict(id="uk_10y_gilt", series="IUDMNZC", region="UK", topic="Rates", name="UK 10y gilt yield",
         unit="%", freq="daily", nd=2, recent_only=True,
         note="Nominal zero-coupon yield at 10 years from the BoE fitted curve (published with ~1 day lag)."),
]


def build_boe_all() -> dict[str, dict]:
    start = TODAY.replace(year=TODAY.year - 3, day=1)
    codes = ",".join(s["series"] for s in BOE_SPECS)
    text, _ = fetch(BOE_CSV.format(start=f"{start.day:02d}/{MONTHS[start.month - 1]}/{start.year}",
                                   codes=codes), UA_BROWSER)
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or rows[0][0].strip().upper() != "DATE":
        raise RuntimeError("BoE returned non-CSV response (bad series code or blocked)")
    header = [h.strip() for h in rows[0]]
    cols = {code: [] for code in header[1:]}
    for r in rows[1:]:
        try:
            d = dt.datetime.strptime(r[0].strip(), "%d %b %Y").date()
        except ValueError:
            continue
        for i, code in enumerate(header[1:], start=1):
            if i < len(r) and r[i].strip() not in ("", "n/a"):
                try:
                    cols[code].append((d, float(r[i])))
                except ValueError:
                    pass
    out = {}
    for spec in BOE_SPECS:
        series = sorted(cols.get(spec["series"], []))
        if spec.get("recent_only"):
            series = series[-SPARK_N:]
        full = dict(spec, source="Bank of England", url=BOE_PAGE.format(code=spec["series"]))
        out[spec["id"]] = make_signal(full, series, None, spec.get("nd", 3))
    return out


# --------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()

    previous = {}
    if os.path.exists(args.out):
        try:
            with open(args.out, encoding="utf-8") as f:
                previous = {s["id"]: s for s in json.load(f).get("signals", [])}
        except Exception:
            previous = {}

    order: list[str] = []
    built: dict[str, dict] = {}
    errors: list[dict] = []

    def run(sid: str, fn):
        order.append(sid)
        try:
            built[sid] = fn()
        except Exception as e:  # record and continue
            errors.append({"id": sid, "message": str(e)[:300]})

    for spec in FRED_SPECS:
        run(spec["id"], lambda s=spec: build_fred(s))
    run("us_debt", build_debt)
    run("us_deficit_fytd", build_deficit)
    for spec in ONS_SPECS:
        run(spec["id"], lambda s=spec: build_ons(s))

    boe_ids = [s["id"] for s in BOE_SPECS]
    order.extend(boe_ids)
    try:
        built.update(build_boe_all())
    except Exception as e:
        for sid in boe_ids:
            errors.append({"id": sid, "message": str(e)[:300]})

    signals = []
    for sid in order:
        if sid in built:
            signals.append(built[sid])
        elif sid in previous:
            stale = dict(previous[sid])
            stale["stale"] = True
            signals.append(stale)

    out = {
        "generated": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "signals": signals,
        "errors": errors,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, args.out)

    w = max(len(s["id"]) for s in signals) if signals else 10
    for s in signals:
        flag = " (stale)" if s.get("stale") else ""
        print(f"{s['id']:<{w}}  {s['value']:>12} {s['unit']:<4} {s['period']:<22} {s['released'] or '-'}{flag}")
    for e in errors:
        print(f"ERROR {e['id']}: {e['message']}", file=sys.stderr)
    print(f"{len(signals)} signals, {len(errors)} errors -> {args.out}")
    return 0 if signals else 1


if __name__ == "__main__":
    sys.exit(main())
