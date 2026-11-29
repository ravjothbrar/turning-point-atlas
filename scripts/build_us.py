#!/usr/bin/env python3
"""Turning Point Atlas -- US data pipeline.

Python 3.11+, standard library only (xlsx files are read with zipfile + xml).
Writes data/us.json. Run from anywhere:  python3 scripts/build_us.py

Every number comes from a primary, keyless source fetched at run time:
  * Philadelphia Fed Survey of Professional Forecasters (SPF) medians, release dates
  * Philadelphia Fed Real-Time Data Set (RTDSM) vintages, used to score past SPF errors
  * ALFRED / FRED (St. Louis Fed) vintages, used for first-published values and dates
  * CBO eval-projections (GitHub) baselines + actuals, used for CBO deficit errors
  * US Treasury: daily par yield curve CSV; Fiscal Data API (Monthly Treasury Statement)
Hard-coded here: event dates, which forecast vintage to use, labels and guide text.

Optional env FRED_API_KEY: if set, ALFRED vintage dates come from api.stlouisfed.org;
otherwise they are read from the public ALFRED download page.

Robustness: each event / watch item is built independently. If one fails (network,
format change), the previous value with the same id in the existing data/us.json is
kept and a warning is printed. If nothing could be built, the file is not touched.
"""
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'us.json')
TODAY = dt.date.today().isoformat()
UA = 'turning-point-atlas-build/1.0 (static research site)'
WARN = []

# ---------------------------------------------------------------------------- sources
PHIL = 'https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data'
URL = {
    'spf_level': PHIL + '/survey-of-professional-forecasters/historical-data/medianlevel.xlsx',
    'spf_dates': PHIL + '/survey-of-professional-forecasters/spf-release-dates.txt',
    'rt_routput': PHIL + '/real-time-data/data-files/xlsx/routputMvQd.xlsx',
    'rt_ruc': PHIL + '/real-time-data/data-files/xlsx/rucQvMd.xlsx',
    'rt_pcpi': PHIL + '/real-time-data/data-files/xlsx/pcpiMvMd.xlsx',
    'cbo_baselines': 'https://raw.githubusercontent.com/US-CBO/eval-projections/main/input_data/baselines.csv',
    'cbo_actuals': 'https://raw.githubusercontent.com/US-CBO/eval-projections/main/input_data/actuals.csv',
    'fred': 'https://fred.stlouisfed.org/graph/fredgraph.csv',
    'alfred': 'https://alfred.stlouisfed.org/graph/alfredgraph.csv',
    'alfred_page': 'https://alfred.stlouisfed.org/series/downloaddata?seid=',
    'tsy': 'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv',
    'mts1': 'https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/mts/mts_table_1',
    'fred_cal': 'https://fred.stlouisfed.org/releases/calendar?rid={rid}&view=year&vs={vs}&ve={ve}',
}
SOURCES = [
    {'name': 'Philadelphia Fed, Survey of Professional Forecasters: median forecasts (medianlevel.xlsx) and release dates',
     'url': 'https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/survey-of-professional-forecasters',
     'licence': 'Free to use with attribution to the Federal Reserve Bank of Philadelphia (see philadelphiafed.org terms).'},
    {'name': 'Philadelphia Fed, Real-Time Data Set for Macroeconomists (ROUTPUT, RUC, PCPI vintages)',
     'url': 'https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/real-time-data-set-for-macroeconomists',
     'licence': 'Free to use with attribution to the Federal Reserve Bank of Philadelphia.'},
    {'name': 'ALFRED / FRED, Federal Reserve Bank of St. Louis (GDPC1, UNRATE, CPIAUCSL, MTSDS133FMS, GDP, DGS2, DGS10)',
     'url': 'https://alfred.stlouisfed.org/',
     'licence': 'Underlying BEA/BLS/Treasury/Fed data are US public domain; FRED terms of use apply to the service.'},
    {'name': 'Congressional Budget Office, eval-projections (baselines.csv, actuals.csv)',
     'url': 'https://github.com/US-CBO/eval-projections',
     'licence': 'US government work, public domain.'},
    {'name': 'US Treasury, Daily Treasury Par Yield Curve Rates',
     'url': 'https://home.treasury.gov/resource-center/data-chart-center/interest-rates',
     'licence': 'US government work, public domain.'},
    {'name': 'US Treasury, Fiscal Data: Monthly Treasury Statement table 1',
     'url': 'https://fiscaldata.treasury.gov/datasets/monthly-treasury-statement/',
     'licence': 'US government work, public domain.'},
]


# ---------------------------------------------------------------------------- http
_cache = {}


def get(url, binary=False, tries=3, timeout=90):
    if url in _cache:
        return _cache[url]
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
            out = body if binary else body.decode('utf-8', 'replace')
            _cache[url] = out
            if 'alfred' in url:
                time.sleep(0.25)  # be polite to ALFRED
            return out
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError('fetch failed: %s (%s)' % (url, last))


def num(s):
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s).strip()
    if s in ('', '.', '#N/A', 'null', 'NA', 'N/A'):
        return None
    try:
        return float(s)
    except ValueError:
        return None


# ---------------------------------------------------------------------------- xlsx (stdlib)
_NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
       'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}


def read_xlsx(data):
    """Return {sheet_name: [row lists]} with numbers as float, text as str."""
    z = zipfile.ZipFile(io.BytesIO(data))
    ss = []
    if 'xl/sharedStrings.xml' in z.namelist():
        for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', _NS):
            ss.append(''.join(t.text or '' for t in si.iter('{%s}t' % _NS['m'])))
    wb = ET.fromstring(z.read('xl/workbook.xml'))
    rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
    out = {}
    for s in wb.find('m:sheets', _NS):
        t = rels[s.get('{%s}id' % _NS['r'])].lstrip('/')
        t = t if t.startswith('xl/') else 'xl/' + t
        rows = []
        for row in ET.fromstring(z.read(t)).iter('{%s}row' % _NS['m']):
            r = []
            for c in row.findall('m:c', _NS):
                col = re.match(r'[A-Z]+', c.get('r')).group()
                ci = 0
                for ch in col:
                    ci = ci * 26 + ord(ch) - 64
                ci -= 1
                v = c.find('m:v', _NS)
                ty = c.get('t')
                if ty == 's' and v is not None:
                    val = ss[int(v.text)]
                elif ty == 'inlineStr':
                    val = ''.join(x.text or '' for x in c.iter('{%s}t' % _NS['m']))
                elif v is not None:
                    val = num(v.text) if num(v.text) is not None else v.text
                else:
                    val = None
                while len(r) < ci:
                    r.append(None)
                r.append(val)
            rows.append(r)
        out[s.get('name')] = rows
    return out


# ---------------------------------------------------------------------------- stats & dates
def p90(xs):
    """90th percentile, linear interpolation between order statistics (numpy default)."""
    xs = sorted(xs)
    if not xs:
        return None
    h = (len(xs) - 1) * 0.9
    lo = int(h)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (h - lo)


def dyear(s):
    """Decimal year, identical to d() in assets/data.js."""
    y, m, d = map(int, s.split('-'))
    a = dt.date(y, 1, 1)
    return y + (dt.date(y, m, d) - a).days / (dt.date(y + 1, 1, 1) - a).days


def qx(y, q):
    return round(y + (q - 1) / 4 + 0.125, 4)


def qadd(y, q, k):
    n = y * 4 + (q - 1) + k
    return n // 4, n % 4 + 1


def r1(v, n=1):
    return None if v is None else round(v, n)


def fmt(v, unit, n=1, sign=False):
    s = ('%+.*f' if sign else '%.*f') % (n, v)
    s = s.replace('-', '−')
    return s + ('%' if unit == '%' else '')


# ---------------------------------------------------------------------------- FRED / ALFRED
def parse_fred_csv(text):
    rows = list(csv.reader(io.StringIO(text)))
    out = {}
    for r in rows[1:]:
        if len(r) >= 2:
            out[r[0]] = num(r[1])
    return out


def fred(sid, cosd=None, coed=None):
    q = {'id': sid}
    if cosd:
        q['cosd'] = cosd
    if coed:
        q['coed'] = coed
    return parse_fred_csv(get(URL['fred'] + '?' + urllib.parse.urlencode(q)))


_vint = {}


def alfred_vintages(sid):
    if sid in _vint:
        return _vint[sid]
    key = os.environ.get('FRED_API_KEY')
    vds = []
    if key:
        try:
            u = ('https://api.stlouisfed.org/fred/series/vintagedates?series_id=%s&api_key=%s'
                 '&file_type=json&limit=10000' % (sid, key))
            vds = json.loads(get(u))['vintage_dates']
        except Exception as e:  # fall back to the public page
            WARN.append('FRED API vintagedates failed for %s: %s' % (sid, e))
    if not vds:
        page = get(URL['alfred_page'] + sid)
        sel = page.split('form_selected_vintage_dates', 1)[1].split('</select>', 1)[0]
        vds = re.findall(r'option value="(\d{4}-\d{2}-\d{2})"', sel)
    if not vds:
        raise RuntimeError('no ALFRED vintages for ' + sid)
    _vint[sid] = sorted(set(vds))
    return _vint[sid]


def alfred(sid, vdate, cosd=None):
    q = {'id': sid, 'vintage_date': vdate}
    if cosd:
        q['cosd'] = cosd
    return parse_fred_csv(get(URL['alfred'] + '?' + urllib.parse.urlencode(q)))


def first_vintage_with(sid, obs_dates, not_before, cosd=None, look=8):
    """First ALFRED vintage on/after not_before in which all obs_dates have values."""
    for v in [v for v in alfred_vintages(sid) if v >= not_before][:look]:
        d = alfred(sid, v, cosd)
        if all(d.get(o) is not None for o in obs_dates):
            return v, d
    raise RuntimeError('%s: no vintage after %s with %s' % (sid, not_before, obs_dates))


def vintage_at(sid, date, cosd=None):
    """Latest ALFRED vintage published on or before date."""
    v = [v for v in alfred_vintages(sid) if v <= date][-1]
    return v, alfred(sid, v, cosd)


def latest(sid, cosd=None):
    """Current FRED values plus the date of the latest vintage."""
    return alfred_vintages(sid)[-1], fred(sid, cosd)


def mavg(d, months, min_n=None):
    """Average of monthly values (keys YYYY-MM-01); min_n allows months never published."""
    v = [d.get(m) for m in months]
    ok = [x for x in v if x is not None]
    if len(ok) == len(v) or (min_n and len(ok) >= min_n):
        return sum(ok) / len(ok), len(v) - len(ok)
    return None, None


def qmonths(y, q):
    return ['%d-%02d-01' % (y, 3 * (q - 1) + i) for i in (1, 2, 3)]


def gdp_annual_growth(d, y):
    def a(yy):
        v = [d.get('%d-%02d-01' % (yy, m)) for m in (1, 4, 7, 10)]
        return sum(v) / 4 if all(x is not None for x in v) else None
    a1, a0 = a(y), a(y - 1)
    return None if a1 is None or a0 is None else (a1 / a0 - 1) * 100


def cpi_q4q4(d, y):
    """Q4/Q4 % change of the quarterly-average CPI (the SPF definition). A month that was
    never published (Oct 2025, federal shutdown) is skipped: Q4 is then a 2-month average."""
    a1, m1 = mavg(d, qmonths(y, 4), min_n=2)
    a0, m0 = mavg(d, qmonths(y - 1, 4), min_n=2)
    if a1 is None or a0 is None:
        return None, 0
    return (a1 / a0 - 1) * 100, (m1 or 0) + (m0 or 0)


# ---------------------------------------------------------------------------- Philadelphia Fed
_spf = None


def spf():
    """{sheet: {(year, quarter): {column: value}}} from medianlevel.xlsx."""
    global _spf
    if _spf is None:
        _spf = {}
        for name, rows in read_xlsx(get(URL['spf_level'], binary=True)).items():
            if not rows or not rows[0] or rows[0][0] != 'YEAR':
                continue
            h = rows[0]
            tab = {}
            for r in rows[1:]:
                if len(r) > 1 and isinstance(r[0], float):
                    tab[(int(r[0]), int(r[1]))] = {h[i]: num(r[i]) for i in range(2, min(len(h), len(r)))}
            _spf[name] = tab
    return _spf


def spf_val(sheet, y, q, col):
    return spf()[sheet].get((y, q), {}).get(col)


_spfd = None


def spf_dates():
    """{(y, q): (deadline ISO, release ISO)} parsed from spf-release-dates.txt."""
    global _spfd
    if _spfd is None:
        _spfd = {}
        year = None
        for line in get(URL['spf_dates']).splitlines():
            m = re.match(r'\s*(\d{4})?\s+Q([1-4])\s+(\d+/\d+/\d+)\**\s+(\d+/\d+/\d+)', line)
            if not m:
                continue
            if m.group(1):
                year = int(m.group(1))

            def iso(s):
                mo, da, yy = map(int, s.split('/'))
                return '%04d-%02d-%02d' % ((1900 + yy) if yy >= 50 else (2000 + yy), mo, da)
            _spfd[(year, int(m.group(2)))] = (iso(m.group(3)), iso(m.group(4)))
    return _spfd


_rt = {}


def rtdsm(key):
    """Real-Time Data Set file -> (vintage column names in order, {date key: {col: value}})."""
    if key not in _rt:
        sheets = read_xlsx(get(URL[key], binary=True))
        rows = list(sheets.values())[0]
        h = rows[0]
        data = {}
        for r in rows[1:]:
            if r and isinstance(r[0], str):
                data[r[0]] = {h[i]: num(r[i]) for i in range(1, min(len(h), len(r)))}
        _rt[key] = (h[1:], data)
    return _rt[key]


def rt_cols_from(key, prefix, y, sub):
    """Vintage columns at or after year y, sub-period sub (month or quarter)."""
    cols, _ = rtdsm(key)
    out = []
    for c in cols:
        m = re.match(prefix + r'(\d\d)([MQ])(\d+)$', c)
        if not m:
            continue
        yy = int(m.group(1))
        yy += 1900 if yy >= 50 else 2000
        if (yy, int(m.group(3))) >= (y, sub):
            out.append(c)
    return out


def rt_col(prefix, y, sub, kind):
    return '%s%02d%s%d' % (prefix, y % 100, kind, sub)


# --- real GDP, annual-average growth
def rt_gdp_avg(col, y):
    _, d = rtdsm('rt_routput')
    v = [d.get('%d:Q%d' % (y, q), {}).get(col) for q in (1, 2, 3, 4)]
    return sum(v) / 4 if all(x is not None for x in v) else None


def spf_gdp_growth(y, q):
    """SPF median annual-average real GDP growth for (current year, next year).
    Current-year growth = RGDPA / (previous-year level in the RTDSM vintage the forecasters
    saw, i.e. the mid-month vintage of the survey's middle month) - 1; next year = RGDPB/RGDPA - 1."""
    col = rt_col('ROUTPUT', y, 3 * q - 1, 'M')
    prev = rt_gdp_avg(col, y - 1)
    a, b = spf_val('RGDP', y, q, 'RGDPA'), spf_val('RGDP', y, q, 'RGDPB')
    cur = None if (a is None or prev is None) else (a / prev - 1) * 100
    nxt = None if (a is None or b is None) else (b / a - 1) * 100
    return cur, nxt


def rt_gdp_first(y):
    """First-release annual-average growth for year y: first monthly vintage after y with y:Q4."""
    for c in rt_cols_from('rt_routput', 'ROUTPUT', y + 1, 1):
        a1, a0 = rt_gdp_avg(c, y), rt_gdp_avg(c, y - 1)
        if a1 is not None and a0 is not None:
            return (a1 / a0 - 1) * 100
    return None


# --- unemployment, quarterly average
def rt_u_first(y, q):
    """First-release quarterly-average unemployment: first quarterly vintage after the quarter."""
    _, d = rtdsm('rt_ruc')
    ny, nq = qadd(y, q, 1)
    for c in rt_cols_from('rt_ruc', 'RUC', ny, nq):
        v = [d.get('%d:%02d' % (y, 3 * (q - 1) + i), {}).get(c) for i in (1, 2, 3)]
        if all(x is not None for x in v):
            return sum(v) / 3
    return None


# --- CPI, Q4/Q4
def rt_cpi_first(y):
    """First-release Q4/Q4 CPI inflation. RTDSM CPI vintages start 1998M11; for earlier
    years the earliest vintage is used (CPI is revised only through seasonal factors)."""
    _, d = rtdsm('rt_pcpi')
    cols = rt_cols_from('rt_pcpi', 'PCPI', y + 1, 1) or []
    if y + 1 < 1999:
        cols = rt_cols_from('rt_pcpi', 'PCPI', 1998, 11)[:1]
    for c in cols:
        def q4(yy):
            v = [d.get('%d:%02d' % (yy, m), {}).get(c) for m in (10, 11, 12)]
            return sum(v) / 3 if all(x is not None for x in v) else None
        a1, a0 = q4(y), q4(y - 1)
        if a1 is not None and a0 is not None:
            return (a1 / a0 - 1) * 100
    return None


# ---------------------------------------------------------------------------- usual-miss bands
# All SPF bands: survey years 1990-2019, target periods <= 2019 (so the pandemic is not in
# the sample), absolute error = |first-release actual - SPF median|, band = p90 of those.
_band = {}


def band_gdp(q, exclude=()):
    """{0: current-year band, 1: next-year band} for SPF surveys taken in quarter q.
    exclude: target years left out (the event's own years, so a shock does not set its own band)."""
    if ('gdp', q, exclude) not in _band:
        e0, e1 = [], []
        for y in range(1990, 2020):
            cur, nxt = spf_gdp_growth(y, q)
            a0 = rt_gdp_first(y)
            a1 = rt_gdp_first(y + 1) if y + 1 <= 2019 else None
            if cur is not None and a0 is not None and y not in exclude:
                e0.append(abs(a0 - cur))
            if nxt is not None and a1 is not None and y + 1 not in exclude:
                e1.append(abs(a1 - nxt))
        _band[('gdp', q, exclude)] = ({0: p90(e0), 1: p90(e1)}, {0: len(e0), 1: len(e1)})
    return _band[('gdp', q, exclude)]


def band_unemp():
    """{k: band} for SPF column UNEMP{k}; k=2 is the survey quarter, k=6 four quarters on.
    Uses all four survey quarters (the horizon in quarters is what matters)."""
    if 'u' not in _band:
        errs = {k: [] for k in range(2, 7)}
        for (y, q), row in spf()['UNEMP'].items():
            if not 1990 <= y <= 2019:
                continue
            for k in range(2, 7):
                ty, tq = qadd(y, q, k - 2)
                f = row.get('UNEMP%d' % k)
                if ty > 2019 or f is None:
                    continue
                a = rt_u_first(ty, tq)
                if a is not None:
                    errs[k].append(abs(a - f))
        _band['u'] = ({k: p90(v) for k, v in errs.items()}, {k: len(v) for k, v in errs.items()})
    return _band['u']


def band_cpi(q):
    """{0,1,2: band} for CPIA/CPIB/CPIC (Q4/Q4 for survey year, +1, +2) from quarter-q surveys."""
    if ('cpi', q) not in _band:
        errs = {0: [], 1: [], 2: []}
        for y in range(1990, 2020):
            for j, col in enumerate(('CPIA', 'CPIB', 'CPIC')):
                f = spf_val('CPI', y, q, col)
                if f is None or y + j > 2019:
                    continue
                a = rt_cpi_first(y + j)
                if a is not None:
                    errs[j].append(abs(a - f))
        _band[('cpi', q)] = ({j: p90(v) for j, v in errs.items()}, {j: len(v) for j, v in errs.items()})
    return _band[('cpi', q)]


def band_tbond(k=2):
    """Band for SPF TBOND{k} (quarterly average 10-year yield; k=2 = survey quarter) against the
    actual quarterly average of daily DGS10 (market data, not revised). Surveys 1992-2019."""
    if ('tb', k) not in _band:
        d = fred('DGS10', '1992-01-01', '2020-12-31')
        qa = {}
        for date, v in d.items():
            if v is None:
                continue
            y, m = int(date[:4]), int(date[5:7])
            qa.setdefault((y, (m - 1) // 3 + 1), []).append(v)
        errs = []
        for (y, q), row in spf()['TBOND'].items():
            if not 1992 <= y <= 2019:
                continue
            ty, tq = qadd(y, q, k - 2)
            f = row.get('TBOND%d' % k)
            if f is None or ty > 2019 or (ty, tq) not in qa:
                continue
            errs.append(abs(sum(qa[(ty, tq)]) / len(qa[(ty, tq)]) - f))
        _band[('tb', k)] = (p90(errs), len(errs))
    return _band[('tb', k)]


def band_yield_days(sid, kmax):
    """{k: p90 of |y(t+k) - y(t)|} over all trading days 2010-2019 (FRED DGS2/DGS10)."""
    if (sid, kmax) not in _band:
        d = fred(sid, '2010-01-01', '2019-12-31')
        y = [v for _, v in sorted(d.items()) if v is not None]
        _band[(sid, kmax)] = {k: p90([abs(y[i + k] - y[i]) for i in range(len(y) - k)])
                              for k in range(1, kmax + 1)}
    return _band[(sid, kmax)]


_cbo = None


def cbo():
    """(baselines rows for deficit Total, {fy: actual deficit $bn, positive = deficit})."""
    global _cbo
    if _cbo is None:
        base = [r for r in csv.DictReader(io.StringIO(get(URL['cbo_baselines'])))
                if r['component'] == 'deficit' and r['category'] == 'Total' and r['subcategory'] == 'Total']
        act = {int(r['fiscal_year']): -float(r['actual_value'])
               for r in csv.DictReader(io.StringIO(get(URL['cbo_actuals'])))
               if r['component'] == 'deficit' and r['category'] == 'Total' and r['subcategory'] == 'Total'}
        _cbo = (base, act)
    return _cbo


_fygdp = None


def fy_gdp(fy):
    """Nominal GDP for a federal fiscal year (Oct-Sep), $bn: mean of the four quarters, latest FRED GDP."""
    global _fygdp
    if _fygdp is None:
        _fygdp = fred('GDP', '1982-01-01')
    qs = ['%d-10-01' % (fy - 1), '%d-01-01' % fy, '%d-04-01' % fy, '%d-07-01' % fy]
    v = [_fygdp.get(x) for x in qs]
    return sum(v) / 4 if all(x is not None for x in v) else None


def band_cbo():
    """{n: p90 of |actual - projected| / FY GDP} for CBO spring baselines 1984-2019, projection
    year n (1 = fiscal year in progress), target FY <= 2019. Uses CBO's own evaluation actuals."""
    if 'cbo' not in _band:
        base, act = cbo()
        errs = {}
        for r in base:
            by, fy, n = int(r['baseline_date'][:4]), int(r['projected_fiscal_year']), int(r['projected_year_number'])
            if r['Spring_flag'] != 'True' or not 1984 <= by <= 2019 or fy > 2019 or fy not in act:
                continue
            g = fy_gdp(fy)
            if g:
                errs.setdefault(n, []).append(abs(act[fy] - (-float(r['value']))) / g)
        _band['cbo'] = ({n: p90(v) for n, v in errs.items()}, {n: len(v) for n, v in errs.items()})
    return _band['cbo']


# ---------------------------------------------------------------------------- Treasury
_tsy = {}
TSY_FALLBACK = set()


def tsy_year(y):
    if y not in _tsy:
        out = {}
        try:
            rows = list(csv.DictReader(io.StringIO(get(URL['tsy'].format(y=y)))))
            for r in rows:
                m, d, yy = r['Date'].split('/')
                out['%s-%s-%s' % (yy, m, d)] = {k: num(v) for k, v in r.items() if k != 'Date'}
            if not out:
                raise RuntimeError('empty Treasury CSV')
        except Exception as e:  # fall back to FRED (H.15 copies Treasury's par yields)
            WARN.append('Treasury CSV %d failed (%s); using FRED DGS2/DGS10' % (y, e))
            TSY_FALLBACK.add(y)
            for sid, col in (('DGS2', '2 Yr'), ('DGS10', '10 Yr')):
                for k, v in fred(sid, '%d-01-01' % y, '%d-12-31' % y).items():
                    if v is not None:
                        out.setdefault(k, {})[col] = v
        _tsy[y] = out
    return _tsy[y]


def tsy_series(col, start, end):
    out = []
    for y in range(int(start[:4]), int(end[:4]) + 1):
        for k, v in tsy_year(y).items():
            if start <= k <= end and v.get(col) is not None:
                out.append((k, v[col]))
    return sorted(out)


def mts_fy(fy):
    """Monthly Treasury Statement table 1 for September of fy: (deficit fy, deficit fy-1) $bn,
    positive = deficit. The September MTS restates the previous fiscal year too."""
    q = urllib.parse.urlencode({'filter': 'record_date:eq:%d-09-30' % fy, 'page[size]': '100'})
    rows = json.loads(get(URL['mts1'] + '?' + q))['data']
    ytd = sorted((int(r['src_line_nbr']), num(r['current_month_dfct_sur_amt']))
                 for r in rows if r['classification_desc'] == 'Year-to-Date')
    if len(ytd) < 2:
        raise RuntimeError('MTS %d: Year-to-Date rows not found' % fy)
    # line order: prior FY block first, current FY block second
    return ytd[-1][1] / 1e9, ytd[0][1] / 1e9


def mts_pub(fy):
    """Date the September MTS for fy was first published: first ALFRED vintage of
    MTSDS133FMS containing September of fy."""
    v, _ = first_vintage_with('MTSDS133FMS', ['%d-09-01' % fy], '%d-10-01' % fy, cosd='%d-01-01' % fy)
    return v


# ---------------------------------------------------------------------------- calendar
def next_release(rid, after):
    """Next FRED-calendar release date (ISO) after `after` for release id rid, or None."""
    try:
        a = dt.date.fromisoformat(after)
        url = URL['fred_cal'].format(rid=rid, vs=a.isoformat(), ve=(a + dt.timedelta(days=150)).isoformat())
        t = re.sub(r'<[^>]+>', ' ', get(url))
        for m in re.finditer(r'(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2}), (\d{4})', t):
            d = dt.datetime.strptime(' '.join(m.groups()), '%B %d %Y').date()
            if d > a:
                return d.isoformat()
    except Exception as e:
        WARN.append('FRED calendar rid=%s: %s' % (rid, e))
    return None


# ---------------------------------------------------------------------------- events
def pt(x, v, label, pub=None, band=None, n=2):
    p = {'x': round(x, 4), 'v': r1(v, n), 'label': label}
    if pub is not None:
        p['pub'] = pub
    if band is not None:
        p['band'] = r1(band, 2)
    return p


def ev_lehman():
    SY, SQ = 2008, 3  # SPF 2008:Q3, the last survey before 15 Sep 2008
    deadline, release = spf_dates()[(SY, SQ)]
    cur, nxt = spf_gdp_growth(SY, SQ)
    col = rt_col('ROUTPUT', SY, 3 * SQ - 1, 'M')
    anchor = (rt_gdp_avg(col, SY - 1) / rt_gdp_avg(col, SY - 2) - 1) * 100
    bands, nobs = band_gdp(SQ, exclude=(2008, 2009))
    fc = [pt(2007.5, anchor, '2007', band=0), pt(2008.5, cur, '2008', band=bands[0]),
          pt(2009.5, nxt, '2009', band=bands[1])]

    def first(y):
        v, d = first_vintage_with('GDPC1', ['%d-10-01' % y], '%d-01-01' % (y + 1), cosd='%d-01-01' % (y - 1))
        return pt(y + 0.5, gdp_annual_growth(d, y), str(y), pub=v)
    hist = [first(y) for y in (2005, 2006, 2007)]
    obs = [first(y) for y in (2008, 2009)]
    lv, ld = latest('GDPC1', '2004-01-01')
    rev = [pt(y + 0.5, gdp_annual_growth(ld, y), str(y), pub=lv) for y in (2008, 2009)]
    o9, f9 = obs[1]['v'], fc[2]['v']
    return {
        'id': 'us-lehman', 'region': 'US', 'title': 'Lehman Brothers collapse', 'short': 'Lehman',
        'date': '2008-09-15', 'topic': 'Growth', 'measure': 'US real GDP growth, annual average',
        'unit': '%', 'unitShort': '%', 'axis': 'year',
        'forecast': {'label': 'Philadelphia Fed SPF, %d Q%d (median)' % (SY, SQ), 'published': release,
                     'note': 'Survey deadline %s. Annual growth derived from the median level forecasts.' % deadline,
                     'points': fc},
        'history': hist, 'obs': obs, 'revised': rev,
        'domain': [2004.8, 2009.9],
        'guide': {
            'meaning': 'Growth the median professional forecaster expected a month before Lehman, against growth first reported.',
            'why': 'The 2009 contraction was outside anything the survey had been missing by in normal times.',
            'weakness': ('Band = 90th percentile of |first release - median| for Q3 surveys 1990-2019, '
                         'leaving out 2008-09 (%d and %d years); growth was already slowing before September.'
                         % (nobs[0], nobs[1])),
            'example': '2009: expected %s, first reported %s.' % (fmt(f9, '%', sign=True), fmt(o9, '%', sign=True)),
        },
        'sources': ['Philadelphia Fed SPF medianlevel.xlsx, sheet RGDP (RGDPA, RGDPB), survey %d Q%d' % (SY, SQ),
                    'Philadelphia Fed RTDSM routputMvQd.xlsx, vintage %s (2006-07 levels)' % col,
                    'ALFRED GDPC1, first vintage after each year end (first published)',
                    'FRED GDPC1, vintage %s (revised)' % lv],
    }


def ev_covid_jobs():
    SY, SQ = 2020, 1
    deadline, release = spf_dates()[(SY, SQ)]
    bands, nobs = band_unemp()
    fc = [pt(qx(2019, 4), spf_val('UNEMP', SY, SQ, 'UNEMP1'), '2019 Q4', band=0)]
    for k in range(2, 7):
        y, q = qadd(SY, SQ, k - 2)
        fc.append(pt(qx(y, q), spf_val('UNEMP', SY, SQ, 'UNEMP%d' % k), '%d Q%d' % (y, q), band=bands[k]))

    def first(y, q):
        ms = qmonths(y, q)
        ny, nq = qadd(y, q, 1)
        v, d = first_vintage_with('UNRATE', [ms[-1]], '%d-%02d-01' % (ny, 3 * nq - 2), cosd='%d-01-01' % (y - 1))
        return pt(qx(y, q), mavg(d, ms)[0], '%d Q%d' % (y, q), pub=v)
    hist = [first(2019, q) for q in (1, 2, 3, 4)]
    obs = [first(*qadd(SY, SQ, k)) for k in range(0, 5)]
    lv, ld = latest('UNRATE', '2019-01-01')
    rev = [pt(qx(*qadd(SY, SQ, k)), mavg(ld, qmonths(*qadd(SY, SQ, k)))[0],
              '%d Q%d' % qadd(SY, SQ, k), pub=lv) for k in range(0, 5)]
    # Example: April 2020 as first printed
    av, ad = first_vintage_with('UNRATE', ['2020-04-01'], '2020-05-01')
    apr = ad['2020-04-01']
    prior_max = max(v for k, v in ad.items() if v is not None and k < '2020-04-01')
    q2f = [p for p in fc if p['label'] == '2020 Q2'][0]['v']
    note = ' (the highest in that vintage, back to 1948)' if apr > prior_max else ''
    return {
        'id': 'us-covid-jobs', 'region': 'US', 'title': 'First US Covid lockdowns', 'short': 'Lockdowns',
        'date': '2020-03-13', 'topic': 'Jobs', 'measure': 'US unemployment rate, quarterly average',
        'unit': '%', 'unitShort': '%', 'axis': 'quarter',
        'forecast': {'label': 'Philadelphia Fed SPF, %d Q%d (median)' % (SY, SQ), 'published': release,
                     'note': 'Survey deadline %s, a month before the national emergency.' % deadline,
                     'points': fc},
        'history': hist, 'obs': obs, 'revised': rev,
        'revisedNote': 'Unemployment is revised only through seasonal factors; changes are small.',
        'domain': [2018.9, 2021.4],
        'guide': {
            'meaning': 'Unemployment forecasters expected a month before the emergency, against the rate first reported.',
            'why': 'Job losses in spring 2020 were the fastest in the post-war record.',
            'weakness': ('Band = 90th percentile of |first release - median| by quarters ahead, all SPF surveys '
                         '1990-2019 (%d-%d errors each); lockdowns were a policy choice, not an economic forecast miss.'
                         % (min(nobs.values()), max(nobs.values()))),
            'example': 'April 2020: first reported %s%s; Q2 expected %s.' % (fmt(apr, '%'), note, fmt(q2f, '%')),
        },
        'sources': ['Philadelphia Fed SPF medianlevel.xlsx, sheet UNEMP (UNEMP1-UNEMP6), survey %d Q%d' % (SY, SQ),
                    'Philadelphia Fed RTDSM rucQvMd.xlsx (bands)',
                    'ALFRED UNRATE, first vintage after each quarter (first published; April 2020 vintage %s)' % av,
                    'FRED UNRATE, vintage %s (revised)' % lv],
    }


def ev_covid_deficit():
    BASE = '2020-01-01'          # CBO, The Budget and Economic Outlook: 2020 to 2030
    PUBLISHED = '2020-01-28'
    base, _ = cbo()
    bands, nobs = band_cbo()
    proj = {int(r['projected_fiscal_year']): (-float(r['value']), int(r['projected_year_number']))
            for r in base if r['baseline_date'] == BASE}
    first = {}
    for fy in range(2017, 2024):
        cur, prev = mts_fy(fy)
        first[fy] = cur
        if fy - 1 in first:
            first[(fy - 1, 'rev')] = (prev, fy)
    pubs = {fy: mts_pub(fy) for fy in range(2017, 2024)}

    def lab(fy):
        return 'FY%d' % fy

    def x(fy):
        return fy - 1 + 0.75
    fc = [pt(x(2019), first[2019], lab(2019), band=0, n=0)]
    for fy in (2020, 2021, 2022):
        v, n = proj[fy]
        fc.append(pt(x(fy), v, lab(fy), band=bands[n] * fy_gdp(fy), n=0))
    hist = [pt(x(fy), first[fy], lab(fy), pub=pubs[fy], n=0) for fy in (2017, 2018, 2019)]
    obs = [pt(x(fy), first[fy], lab(fy), pub=pubs[fy], n=0) for fy in (2020, 2021, 2022)]
    rev = []
    for fy in (2020, 2021, 2022):
        v, nfy = first[(fy, 'rev')]
        rev.append(pt(x(fy), v, lab(fy), pub=pubs[nfy], n=0))
    return {
        'id': 'us-covid-deficit', 'region': 'US', 'title': 'First US Covid lockdowns', 'short': 'Lockdowns',
        'date': '2020-03-13', 'topic': 'Borrowing', 'measure': 'Federal budget deficit, fiscal year (Oct-Sep)',
        'unit': '$bn', 'unitShort': '$bn', 'axis': 'fy',
        'forecast': {'label': 'CBO, Budget and Economic Outlook, January 2020', 'published': PUBLISHED,
                     'note': 'A baseline assumes current law continues; it is not a forecast of new policy.',
                     'points': fc},
        'history': hist, 'obs': obs, 'revised': rev,
        'revisedNote': 'Revised = the figure restated in the following September Monthly Treasury Statement.',
        'domain': [2016.4, 2022.1],
        'guide': {
            'meaning': 'The deficit CBO projected six weeks before the emergency, against the deficit Treasury first reported.',
            'why': 'Pandemic relief laws made FY2020 the largest deficit in dollars on record.',
            'weakness': ('Band = 90th percentile of |actual - projection| as a share of GDP, CBO spring baselines '
                         '1984-2019 (%d-%d errors per year ahead), scaled by each year’s nominal GDP; '
                         'mostly a policy gap.' % (min(nobs[n] for n in (1, 2, 3)), max(nobs[n] for n in (1, 2, 3)))),
            'example': 'FY2020: projected $%s bn, first reported $%s bn.' % (
                format(round(proj[2020][0]), ','), format(round(first[2020]), ',')),
        },
        'sources': ['CBO eval-projections baselines.csv, deficit Total, baseline_date %s' % BASE,
                    'CBO eval-projections actuals.csv (bands)',
                    'Treasury Fiscal Data, MTS table 1, September of each FY (Year-to-Date deficit)',
                    'ALFRED MTSDS133FMS vintage dates (publication dates)', 'FRED GDP (fiscal-year GDP for bands)'],
    }


def _cpi_event(eid, title, short, date, SY, SQ, hist_years, obs_years, domain, why, weakness_extra, example_year):
    deadline, release = spf_dates()[(SY, SQ)]
    bands, nobs = band_cpi(SQ)
    av, ad = vintage_at('CPIAUCSL', deadline, cosd='%d-01-01' % (SY - 3))
    anchor, _ = cpi_q4q4(ad, SY - 1)
    fc = [pt(SY - 1 + 0.5, anchor, str(SY - 1), band=0)]
    for j, col in enumerate(('CPIA', 'CPIB', 'CPIC')):
        v = spf_val('CPI', SY, SQ, col)
        if v is not None:
            fc.append(pt(SY + j + 0.5, v, str(SY + j), band=bands[j]))
    gaps = []

    def first(y):
        v, d = first_vintage_with('CPIAUCSL', ['%d-12-01' % y], '%d-01-01' % (y + 1), cosd='%d-01-01' % (y - 1))
        val, miss = cpi_q4q4(d, y)
        if miss:
            gaps.append(y)
        return pt(y + 0.5, val, str(y), pub=v)
    hist = [first(y) for y in hist_years]
    obs = [first(y) for y in obs_years]
    lv, ld = latest('CPIAUCSL', '%d-01-01' % (min(obs_years) - 1))
    rev = [pt(y + 0.5, cpi_q4q4(ld, y)[0], str(y), pub=lv) for y in obs_years]
    fe = [p for p in fc if p['label'] == str(example_year)][0]['v']
    oe = [p for p in obs if p['label'] == str(example_year)][0]['v']
    w = ('Band = 90th percentile of |first release - median| for Q%d surveys 1990-2019 (%s errors for 0/1/2 years '
         'ahead).' % (SQ, '/'.join(str(nobs[j]) for j in (0, 1, 2))))
    if gaps:
        w += ' October 2025 CPI was never published (shutdown), so Q4 2025 averages two months.'
    return {
        'id': eid, 'region': 'US', 'title': title, 'short': short, 'date': date, 'topic': 'Prices',
        'measure': 'US CPI inflation, Q4 on Q4', 'unit': '%', 'unitShort': '%', 'axis': 'year',
        'forecast': {'label': 'Philadelphia Fed SPF, %d Q%d (median)' % (SY, SQ), 'published': release,
                     'note': 'Survey deadline %s. SPF annual CPI forecasts are Q4-on-Q4 rates.' % deadline,
                     'points': fc},
        'history': hist, 'obs': obs, 'revised': rev,
        'revisedNote': 'Seasonally adjusted CPI is revised only through seasonal factors.',
        'domain': domain,
        'guide': {
            'meaning': 'Inflation the median forecaster expected before the event, against inflation first reported.',
            'why': why,
            'weakness': w + (' ' + weakness_extra if weakness_extra else ''),
            'example': '%d: expected %s, first reported %s.' % (example_year, fmt(fe, '%'), fmt(oe, '%')),
        },
        'sources': ['Philadelphia Fed SPF medianlevel.xlsx, sheet CPI (CPIA, CPIB, CPIC), survey %d Q%d' % (SY, SQ),
                    'Philadelphia Fed RTDSM pcpiMvMd.xlsx (bands)',
                    'ALFRED CPIAUCSL, vintage %s (anchor) and first vintage after each December (first published)' % av,
                    'FRED CPIAUCSL, vintage %s (revised)' % lv],
    }


def ev_ukraine():
    return _cpi_event('us-ukraine-cpi', 'Russia’s full-scale invasion of Ukraine', 'Ukraine', '2022-02-24',
                      2022, 1, (2018, 2019, 2020), (2022, 2023, 2024), [2017.8, 2025.2],
                      'The highest US inflation in four decades, already rising before the invasion.',
                      'Pre-1999 actuals use the earliest RTDSM CPI vintage (Nov 1998).', 2022)


def ev_tariffs_cpi():
    return _cpi_event('us-tariffs-cpi', '“Liberation Day” tariffs', 'Tariffs', '2025-04-02',
                      2025, 1, (2022, 2023, 2024), (2025,), [2021.8, 2027.2],
                      'The largest US tariff increase in decades; a test after most AI training cut-offs.',
                      '2026-27 are still open.', 2025)


def _rates_event(eid, title, short, date, anchor_date, sid, col, ndays, nhist, measure, label, why, weakness):
    end = (dt.date.fromisoformat(anchor_date) + dt.timedelta(days=int(ndays * 1.6) + 10)).isoformat()
    start = (dt.date.fromisoformat(anchor_date) - dt.timedelta(days=int(nhist * 1.6) + 7)).isoformat()
    s = tsy_series(col, start, end)
    i0 = [k for k, _ in s].index(anchor_date)
    a = s[i0][1]
    after = s[i0 + 1:i0 + 1 + ndays]
    bands = band_yield_days(sid, ndays)
    fc = [pt(dyear(anchor_date), a, anchor_date, band=0)] + [
        pt(dyear(k), a, k, band=bands[i + 1]) for i, (k, _) in enumerate(after)]
    obs = [pt(dyear(k), v, k, pub=k) for k, v in after]
    hist = [pt(dyear(k), v, k, pub=k) for k, v in s[max(0, i0 - nhist + 1):i0 + 1]]
    big = max(range(len(after)), key=lambda i: abs(after[i][1] - a) / bands[i + 1])
    kd, kv = after[big]
    return {
        'id': eid, 'region': 'US', 'title': title, 'short': short, 'date': date, 'topic': 'Rates',
        'measure': measure, 'unit': '%', 'unitShort': '%', 'axis': 'day',
        'forecast': {'label': label, 'published': anchor_date,
                     'note': 'Flat at the prior close: a market price, not a pure forecast.', 'points': fc},
        'history': hist, 'obs': obs, 'revised': [], 'revisedNote': 'Market yields are not revised.',
        'domain': [round(dyear(hist[0]['label']) - 0.003, 4), round(dyear(after[-1][0]) + 0.006, 4)],
        'guide': {
            'meaning': 'The yield at the close before the event, held flat, against the closes that followed.',
            'why': why,
            'weakness': ('Band = 90th percentile of |k-trading-day change| in %s, 2010-2019. %s' % (sid, weakness)),
            'example': '%s: priced %s, closed %s.' % (kd, fmt(a, '%', 2), fmt(kv, '%', 2)),
        },
        'sources': [('FRED %s (Treasury CSV unavailable at build time)' % sid if int(anchor_date[:4]) in TSY_FALLBACK else
                     'US Treasury, Daily Treasury Par Yield Curve Rates (%s column)' % col) + ', %s to %s' % (start[:7], end[:7]),
                    'FRED %s, 2010-2019 (bands)' % sid],
    }


def ev_svb():
    return _rates_event('us-svb', 'Silicon Valley Bank failure', 'SVB', '2023-03-10', '2023-03-08', 'DGS2', '2 Yr',
                        30, 8, 'US 2-year Treasury yield, daily close', 'Treasury par curve, 8 Mar 2023 close (held flat)',
                        'Markets abruptly priced out further Fed hikes as bank runs spread.',
                        'SVB announced its losses after the 8 Mar close; the Fed still raised rates on 22 Mar.')


def ev_tariffs_rates():
    return _rates_event('us-tariffs-10y', '“Liberation Day” tariffs', 'Tariffs', '2025-04-02', '2025-04-02',
                        'DGS10', '10 Yr', 30, 8, 'US 10-year Treasury yield, daily close',
                        'Treasury par curve, 2 Apr 2025 close (held flat)',
                        'Long yields rose while stocks fell, unusual for a risk-off shock; a post-cut-off test.',
                        'Tariffs were announced after the 2 Apr close and partly paused on 9 Apr.')


# ---------------------------------------------------------------------------- watch list
def latest_spf():
    y, q = max(k for k, v in spf()['CPI'].items() if v.get('CPIA') is not None)
    return y, q, spf_dates().get((y, q), (None, None))[1]


def w_cpi():
    y, q, rel = latest_spf()
    f = spf_val('CPI', y, q, 'CPIA')
    b = band_cpi(q)[0][0]
    lv, ld = latest('CPIAUCSL', '%d-01-01' % (y - 2))
    # latest month whose 12-month change is computable (Oct 2025 was never published)
    last = max(k for k, v in ld.items() if v is not None
               and ld.get('%d-%s' % (int(k[:4]) - 1, k[5:])) is not None)
    newest = max(k for k, v in ld.items() if v is not None)
    yoy = (ld[last] / ld['%d-%s' % (int(last[:4]) - 1, last[5:])] - 1) * 100
    # running Q4/Q4: average of the Q4 months published so far vs last year's Q4
    a1, m1 = mavg(ld, qmonths(y, 4), min_n=1)
    a0, _ = mavg(ld, qmonths(y - 1, 4), min_n=2)
    run = (a1 / a0 - 1) * 100 if a1 and a0 else None
    return {
        'id': 'us-watch-cpi-%d' % y, 'question': 'Will US CPI inflation for %d (Q4 on Q4) land within the usual miss of the latest SPF median?' % y,
        'measure': 'CPI inflation, Q4 on Q4', 'unit': '%', 'topic': 'Prices',
        'forecast': {'value': r1(f, 2), 'source': 'Philadelphia Fed SPF %d Q%d median (CPIA)' % (y, q), 'published': rel},
        'latest': {'value': r1(yoy, 2), 'period': last[:7], 'released': lv,
                   'source': 'FRED CPIAUCSL, 12-month change'},
        'band': r1(b, 2), 'ratio_so_far': r1((run - f) / b, 2) if run is not None else None,
        'resolves': next_release(10, '%d-01-01' % (y + 1)) or '%d-01 (December CPI release; date not yet on FRED calendar)' % (y + 1),
        'note': (('Running ratio uses the Q4 %d months published so far (%d of 3) against Q4 %d, '
                  'which lacks October 2025 (never published).' % (y, 3 - m1, y - 1)) if run is not None else '')
                + (' Latest 12-month rate shown is for %s; %s has no year-earlier month.' % (last[:7], newest[:7])
                   if newest != last else ''),
    }


def w_unemp():
    y, q, rel = latest_spf()
    f = spf_val('UNEMP', y, q, 'UNEMP2')
    b = band_unemp()[0][2]
    lv, ld = latest('UNRATE', '%d-01-01' % (y - 1))
    last = max(k for k, v in ld.items() if v is not None)
    a, miss = mavg(ld, qmonths(y, q), min_n=1)
    return {
        'id': 'us-watch-unemp-%dq%d' % (y, q), 'question': 'Will the US unemployment rate in %d Q%d average within the usual miss of the SPF median?' % (y, q),
        'measure': 'Unemployment rate, quarterly average', 'unit': '%', 'topic': 'Jobs',
        'forecast': {'value': r1(f, 2), 'source': 'Philadelphia Fed SPF %d Q%d median (UNEMP2)' % (y, q), 'published': rel},
        'latest': {'value': ld[last], 'period': last[:7], 'released': lv, 'source': 'FRED UNRATE'},
        'band': r1(b, 2), 'ratio_so_far': r1((a - f) / b, 2) if a is not None else None,
        'resolves': next_release(50, '%d-01-01' % (y + 1)) or '%d-01 (December jobs report; date not yet on FRED calendar)' % (y + 1),
        'note': 'Running ratio uses %d of 3 months of the quarter.' % (3 - (miss or 0)) if a is not None else '',
    }


def w_gdp():
    y, q, rel = latest_spf()
    cur, _ = spf_gdp_growth(y, q)
    b = band_gdp(q)[0][0]
    lv, ld = latest('GDPC1', '%d-01-01' % (y - 1))
    last = max(k for k, v in ld.items() if v is not None)
    qs = ['%d-%02d-01' % (y, m) for m in (1, 4, 7, 10)]
    have = [ld.get(k) for k in qs if ld.get(k) is not None]
    prev = [ld.get('%d-%02d-01' % (y - 1, m)) for m in (1, 4, 7, 10)]
    run = None
    if have and all(v is not None for v in prev):
        filled = have + [have[-1]] * (4 - len(have))  # carry-over: later quarters flat at the last one
        run = (sum(filled) / sum(prev) - 1) * 100
    return {
        'id': 'us-watch-gdp-%d' % y, 'question': 'Will US real GDP growth for %d (annual average) land within the usual miss of the SPF median?' % y,
        'measure': 'Real GDP growth, annual average', 'unit': '%', 'topic': 'Growth',
        'forecast': {'value': r1(cur, 2), 'source': 'Philadelphia Fed SPF %d Q%d median (RGDPA over RTDSM %d level)' % (y, q, y - 1), 'published': rel},
        'latest': {'value': r1(run, 2), 'period': '%d Q%d' % (int(last[:4]), int(last[5:7]) // 3 + 1), 'released': lv,
                   'source': 'FRED GDPC1; growth so far if later quarters stay flat (carry-over)'},
        'band': r1(b, 2), 'ratio_so_far': r1((run - cur) / b, 2) if run is not None else None,
        'resolves': '%d-01 (Q4 advance GDP; date not yet on FRED calendar)' % (y + 1),
        'note': 'Latest value is a carry-over estimate, not a published annual figure; revisions continue for years.',
    }


def w_tbond():
    y, q, rel = latest_spf()
    f = spf_val('TBOND', y, q, 'TBOND2')
    b, nb = band_tbond(2)
    s = tsy_series('10 Yr', '%d-%02d-01' % (y, 3 * q - 2), TODAY)
    avg = sum(v for _, v in s) / len(s) if s else None
    qend = dt.date(y, 3 * q, 1) + dt.timedelta(days=31)
    qend = (qend.replace(day=1) - dt.timedelta(days=1)).isoformat()
    return {
        'id': 'us-watch-10y-%dq%d' % (y, q), 'question': 'Will the 10-year Treasury yield average for %d Q%d land within the usual miss of the SPF median?' % (y, q),
        'measure': '10-year Treasury yield, quarterly average', 'unit': '%', 'topic': 'Rates',
        'forecast': {'value': r1(f, 2), 'source': 'Philadelphia Fed SPF %d Q%d median (TBOND2)' % (y, q), 'published': rel},
        'latest': {'value': s[-1][1] if s else None, 'period': s[-1][0] if s else None, 'released': s[-1][0] if s else None,
                   'source': 'US Treasury daily par yield curve, 10 Yr'},
        'band': r1(b, 2), 'ratio_so_far': r1((avg - f) / b, 2) if avg is not None else None,
        'resolves': qend,
        'note': 'Running ratio uses the average of %d trading days so far; band from %d past current-quarter forecasts.' % (len(s), nb),
    }


def w_cbo():
    base, _ = cbo()
    bd = max(r['baseline_date'] for r in base)
    rows = {int(r['projected_fiscal_year']): r for r in base if r['baseline_date'] == bd}
    t = dt.date.fromisoformat(TODAY)
    fy = t.year + 1 if t.month >= 10 else t.year
    r = rows[fy]
    n = int(r['projected_year_number'])
    bands, _ = band_cbo()
    g = fy_gdp(fy) or fy_gdp(fy - 1) or fy_gdp(fy - 2)
    # Latest MTS: fiscal-year-to-date deficit
    q = urllib.parse.urlencode({'sort': '-record_date', 'page[size]': '60'})
    data = json.loads(get(URL['mts1'] + '?' + q))['data']
    rd = data[0]['record_date']
    ytd = sorted((int(x['src_line_nbr']), num(x['current_month_dfct_sur_amt']))
                 for x in data if x['record_date'] == rd and x['classification_desc'] == 'Year-to-Date')
    mts_rel = None
    try:
        mts_rel, _ = first_vintage_with('MTSDS133FMS', [rd[:8] + '01'], rd[:8] + '01', cosd=rd[:4] + '-01-01')
    except Exception:
        pass
    return {
        'id': 'us-watch-deficit-fy%d' % fy, 'question': 'Will the FY%d federal deficit land within the usual miss of CBO’s latest baseline?' % fy,
        'measure': 'Federal budget deficit, fiscal year', 'unit': '$bn', 'topic': 'Borrowing',
        'forecast': {'value': round(-float(r['value'])), 'source': 'CBO baseline %s (eval-projections baselines.csv), year %d' % (bd[:7], n),
                     'published': bd[:7]},
        'latest': {'value': round(ytd[-1][1] / 1e9), 'period': 'FY%d to %s' % (fy, rd[:7]), 'released': mts_rel,
                   'source': 'Treasury Fiscal Data, MTS table 1, Year-to-Date deficit'},
        'band': round(bands[n] * g) if g else None, 'ratio_so_far': None,
        'resolves': '%d-10 (September MTS for FY%d)' % (fy, fy),
        'note': ('Fiscal-year-to-date only, so no running ratio. Band = year-%d CBO usual miss (share of GDP) '
                 'times the latest full fiscal-year GDP. CBO may have published a newer baseline than the GitHub file.' % n),
    }


# ---------------------------------------------------------------------------- main
# (id or id-prefix, builder). The id is used to keep the last good version if a build fails.
EVENTS = [('us-lehman', ev_lehman), ('us-covid-jobs', ev_covid_jobs), ('us-covid-deficit', ev_covid_deficit),
          ('us-ukraine-cpi', ev_ukraine), ('us-svb', ev_svb), ('us-tariffs-cpi', ev_tariffs_cpi),
          ('us-tariffs-10y', ev_tariffs_rates)]
WATCH = [('us-watch-cpi-', w_cpi), ('us-watch-unemp-', w_unemp), ('us-watch-gdp-', w_gdp),
         ('us-watch-10y-', w_tbond), ('us-watch-deficit-', w_cbo)]


def check_event(e):
    assert e['forecast']['points'] and e['obs'], 'empty forecast/obs'
    for k in ('obs', 'history', 'revised'):
        for p in e[k]:
            assert p.get('pub') and p.get('v') is not None, '%s point missing pub/v: %s' % (k, p)
    for p in e['forecast']['points']:
        assert p.get('band') is not None and p.get('v') is not None, 'forecast point missing band/v: %s' % p
    assert e['topic'] in ('Growth', 'Prices', 'Jobs', 'Borrowing', 'Rates')


def summary(events):
    rows = [('event', 'horizon', 'forecast', 'first pub', 'gap', 'band', 'ratio')]
    for e in events:
        fc = {p['label']: p for p in e['forecast']['points']}
        pairs = [(o, fc[o['label']]) for o in e['obs'] if o['label'] in fc and fc[o['label']]['band']]
        if e['axis'] == 'day' and pairs:
            best = max(pairs, key=lambda t: abs(t[0]['v'] - t[1]['v']) / t[1]['band'])
            pairs = [best, pairs[-1]] if best is not pairs[-1] else [best]
        for o, f in pairs:
            g = o['v'] - f['v']
            rows.append((e['id'], o['label'], '%g' % f['v'], '%g' % o['v'], '%+.2f' % g, '%g' % f['band'],
                         '%.1f' % (abs(g) / f['band'])))
    w = [max(len(r[i]) for r in rows) for i in range(7)]
    return '\n'.join('  '.join(c.ljust(w[i]) for i, c in enumerate(r)) for r in rows)


def main():
    prev = {}
    if os.path.exists(OUT):
        try:
            with open(OUT) as fh:
                prev = json.load(fh)
        except Exception as ex:
            WARN.append('could not read previous %s: %r' % (OUT, ex))
    events, watch, built = [], [], 0
    for eid, f in EVENTS:
        try:
            e = f()
            check_event(e)
            events.append(e)
            built += 1
            print('ok   event', eid, file=sys.stderr)
        except Exception as ex:
            keep = [e for e in prev.get('events', []) if e.get('id') == eid]
            WARN.append('event %s failed: %r (kept %d previous)' % (eid, ex, len(keep)))
            events.extend(keep)
    for prefix, f in WATCH:
        try:
            w = f()
            watch.append(w)
            built += 1
            print('ok   watch', w['id'], file=sys.stderr)
        except Exception as ex:
            keep = [w for w in prev.get('watch', []) if w.get('id', '').startswith(prefix)]
            WARN.append('watch %s failed: %r (kept %d previous)' % (prefix, ex, len(keep)))
            watch.extend(keep)
    if built == 0:
        print('Nothing built; leaving %s untouched.' % OUT, file=sys.stderr)
        return 1
    out = {'generated': dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
           'region': 'US', 'events': events, 'watch': watch, 'sources': SOURCES}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    with open(tmp) as fh:
        json.load(fh)  # validate before replacing
    os.replace(tmp, OUT)
    print(summary(events))
    print()
    for w in watch:
        print('watch %-26s fc %-7s latest %-7s (%s) band %-6s ratio %-6s resolves %s' % (
            w['id'], w['forecast']['value'], w['latest']['value'], w['latest']['period'], w['band'],
            w['ratio_so_far'], w['resolves']))
    for m in WARN:
        print('WARNING:', m, file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
