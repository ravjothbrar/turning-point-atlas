/* Turning Point Atlas — UK event data.
 * Checked 29 Nov 2026 against: OBR Historical official forecasts database (Oct 2026),
 * ONS real-time databases and current series (Nov 2026), BoE IUDMNZC + yield-curve archive.
 * `band` = 90th percentile of past absolute forecast errors at the same horizon, from
 * the OBR database (scored against latest outturns). Gilt band = 0.077·sqrt(trading days),
 * the 1998–2022 p90 of k-day moves. Some 2006–2011 publication days are month-accurate only.
 */
(function () {
  // decimal year from 'YYYY-MM-DD'
  function d(s) {
    var p = s.split('-').map(Number);
    var start = Date.UTC(p[0], 0, 1), end = Date.UTC(p[0] + 1, 0, 1);
    return p[0] + (Date.UTC(p[0], p[1] - 1, p[2]) - start) / (end - start);
  }
  // gilt helper: [date, value] -> {x, v, pub}
  function g(rows) { return rows.map(function (r) { return { x: d(r[0]), v: r[1], pub: r[0], label: r[0] }; }); }
  function gb(rows) {
    return rows.map(function (r, i) {
      return { x: d(r[0]), v: r[1], band: +(0.077 * Math.sqrt(i)).toFixed(3), label: r[0] };
    });
  }

  var giltDays = [
    ['2022-09-23', 3.84], ['2022-09-26', 4.18], ['2022-09-27', 4.43], ['2022-09-28', 4.05],
    ['2022-09-29', 4.12], ['2022-09-30', 4.10], ['2022-10-03', 3.98], ['2022-10-04', 3.90],
    ['2022-10-05', 4.05], ['2022-10-06', 4.21], ['2022-10-07', 4.28], ['2022-10-10', 4.54],
    ['2022-10-11', 4.48], ['2022-10-12', 4.54], ['2022-10-13', 4.30], ['2022-10-14', 4.39],
    ['2022-10-17', 4.07], ['2022-10-18', 4.00], ['2022-10-19', 3.94], ['2022-10-20', 3.92],
    ['2022-10-21', 4.11], ['2022-10-24', 3.82], ['2022-10-25', 3.73], ['2022-10-26', 3.68],
    ['2022-10-27', 3.58], ['2022-10-28', 3.54]
  ];
  // Expected path: 10y spot yield implied by the BoE curve at the 22 Sep close (forward drift ~3.552 → 3.563).
  var giltFc = [['2022-09-22', 3.55]].concat(giltDays.map(function (r, i) {
    return [r[0], +(3.5516 + 0.00044 * (i + 1)).toFixed(3)];
  }));

  window.TPA_DATA = {
    builtOn: '2026-11-29',
    topics: ['Growth', 'Prices', 'Jobs', 'Borrowing', 'Rates'],

    events: [
      {
        id: 'lehman',
        title: 'Lehman Brothers collapse',
        short: 'Lehman',
        date: '2008-09-15',
        region: 'UK',
        topic: 'Growth',
        measure: 'UK real GDP growth, annual',
        unit: '%', unitShort: '%',
        axis: 'year',
        forecast: {
          label: 'HM Treasury, Budget 2008 (range midpoints)',
          published: '2008-03-12',
          points: [
            { x: 2007.5, v: 3.0, band: 0, label: '2007' },
            { x: 2008.5, v: 2.0, band: 1.8, label: '2008' },
            { x: 2009.5, v: 2.5, band: 2.9, label: '2009' },
            { x: 2010.5, v: 2.75, band: 3.2, label: '2010' }
          ]
        },
        history: [
          { x: 2005.5, v: 1.8, pub: '2006-01-25', label: '2005' },
          { x: 2006.5, v: 2.7, pub: '2007-01-24', label: '2006' },
          { x: 2007.5, v: 3.1, pub: '2008-01-23', label: '2007' }
        ],
        obs: [
          { x: 2008.5, v: 0.7, pub: '2009-01-23', label: '2008' },
          { x: 2009.5, v: -4.8, pub: '2010-01-26', label: '2009' },
          { x: 2010.5, v: 1.4, pub: '2011-01-25', label: '2010' }
        ],
        revised: [
          { x: 2008.5, v: 0.0, pub: '2026-11-12', label: '2008' },
          { x: 2009.5, v: -4.5, pub: '2026-11-12', label: '2009' },
          { x: 2010.5, v: 2.4, pub: '2026-11-12', label: '2010' }
        ],
        domain: [2005, 2011.2],
        guide: {
          meaning: 'Growth the Treasury expected six months before Lehman, against growth first reported.',
          why: 'The largest output miss in the UK forecast record since the 1970s.',
          weakness: 'The Budget 2008 forecast predates the summer slowdown; part of the gap was already building.',
          example: '2009: expected +2.5%, first reported −4.8%.'
        },
        sources: ['HM Treasury, Budget 2008 (HC 388), table B1', 'ONS, GDP preliminary estimates, Jan 2009–Jan 2011', 'ONS, GDP (ABMI/IHYP), dataset PN2, 12 Nov 2026 (revised)']
      },
      {
        id: 'brexit',
        title: 'EU referendum',
        short: 'EU vote',
        date: '2016-06-23',
        region: 'UK',
        topic: 'Growth',
        measure: 'Business investment growth, annual',
        unit: '%', unitShort: '%',
        axis: 'year',
        forecast: {
          label: 'OBR Economic and fiscal outlook, March 2016',
          published: '2016-03-16',
          points: [
            { x: 2015.5, v: 4.7, band: 0, label: '2015' },
            { x: 2016.5, v: 2.6, band: 5.4, label: '2016' },
            { x: 2017.5, v: 6.1, band: 3.8, label: '2017' },
            { x: 2018.5, v: 5.8, band: 4.9, label: '2018' }
          ]
        },
        history: [
          { x: 2013.5, v: -1.2, pub: '2014-02-26', label: '2013' },
          { x: 2014.5, v: 6.8, pub: '2015-02-26', label: '2014' },
          { x: 2015.5, v: 4.7, pub: '2016-02-25', label: '2015' }
        ],
        obs: [
          { x: 2016.5, v: -1.5, pub: '2017-02-22', label: '2016' },
          { x: 2017.5, v: 2.2, pub: '2018-02-22', label: '2017' },
          { x: 2018.5, v: -0.9, pub: '2019-02-11', label: '2018' }
        ],
        revised: [
          { x: 2016.5, v: 8.2, pub: '2026-11-12', label: '2016' },
          { x: 2017.5, v: 0.8, pub: '2026-11-12', label: '2017' },
          { x: 2018.5, v: -1.3, pub: '2026-11-12', label: '2018' }
        ],
        domain: [2013, 2019.2],
        guide: {
          meaning: 'Investment growth the OBR expected before the vote, against growth first reported.',
          why: 'Investment is where uncertainty about trade terms should show first.',
          weakness: 'Heavily revised: 2016 was first reported −1.5% and now reads +8.2%. Bands rest on few forecasts.',
          example: '2018: expected +5.8%, first reported −0.9%.'
        },
        sources: ['OBR historical official forecasts database (Oct 2026), March 2016 row', 'ONS, Business investment real-time database, first estimates', 'ONS, Business investment (NPEL), 12 Nov 2026 (revised)']
      },
      {
        id: 'covid',
        title: 'First UK Covid lockdown',
        short: 'Lockdown',
        date: '2020-03-23',
        region: 'UK',
        topic: 'Borrowing',
        measure: 'Public sector net borrowing, fiscal year',
        unit: '£bn', unitShort: '£bn',
        axis: 'fy',
        forecast: {
          label: 'OBR Economic and fiscal outlook, March 2020',
          published: '2020-03-11',
          note: 'Forecast closed before the pandemic’s scale was known; it assumed no lockdown. Bands: past errors as % of GDP, scaled to 2020.',
          points: [
            { x: 2019.75, v: 47.4, band: 27, label: '2019–20' },
            { x: 2020.75, v: 54.8, band: 51, label: '2020–21' },
            { x: 2021.75, v: 66.7, band: 87, label: '2021–22' },
            { x: 2022.75, v: 61.5, band: 147, label: '2022–23' }
          ]
        },
        history: [
          { x: 2016.75, v: 52.0, pub: '2017-04-25', label: '2016–17' },
          { x: 2017.75, v: 42.6, pub: '2018-04-24', label: '2017–18' },
          { x: 2018.75, v: 24.7, pub: '2019-04-24', label: '2018–19' }
        ],
        obs: [
          { x: 2019.75, v: 48.7, pub: '2020-04-23', label: '2019–20' },
          { x: 2020.75, v: 303.1, pub: '2021-04-23', label: '2020–21' },
          { x: 2021.75, v: 151.8, pub: '2022-04-26', label: '2021–22' },
          { x: 2022.75, v: 139.2, pub: '2023-04-25', label: '2022–23' }
        ],
        revised: [
          { x: 2019.75, v: 58.8, pub: '2026-11-20', label: '2019–20' },
          { x: 2020.75, v: 310.8, pub: '2026-11-20', label: '2020–21' },
          { x: 2021.75, v: 116.0, pub: '2026-11-20', label: '2021–22' },
          { x: 2022.75, v: 123.8, pub: '2026-11-20', label: '2022–23' }
        ],
        domain: [2016.2, 2023.4],
        guide: {
          meaning: 'Borrowing the OBR expected twelve days before lockdown, against borrowing first reported.',
          why: 'The biggest peacetime fiscal miss on record: one year’s gap exceeds a decade of normal error.',
          weakness: 'Mostly a policy choice (furlough, loans), not a forecasting failure about the economy.',
          example: '2020–21: expected £54.8bn, first reported £303.1bn.'
        },
        sources: ['OBR, Economic and fiscal outlook, March 2020, table 4.1', 'ONS, Public sector finances, first full-year estimates Apr 2020–Apr 2023', 'ONS, Public sector finances (J5II), 20 Nov 2026 (revised)']
      },
      {
        id: 'ukraine',
        title: 'Russia’s full-scale invasion of Ukraine',
        short: 'Ukraine',
        date: '2022-02-24',
        region: 'UK',
        topic: 'Prices',
        measure: 'CPI inflation, annual average',
        unit: '%', unitShort: '%',
        axis: 'year',
        forecast: {
          label: 'OBR Economic and fiscal outlook, October 2021',
          published: '2021-10-27',
          points: [
            { x: 2021.5, v: 2.3, band: 0.1, label: '2021' },
            { x: 2022.5, v: 4.0, band: 1.2, label: '2022' },
            { x: 2023.5, v: 2.6, band: 1.3, label: '2023' },
            { x: 2024.5, v: 2.1, band: 1.5, label: '2024' }
          ]
        },
        history: [
          { x: 2018.5, v: 2.5, pub: '2019-01-16', label: '2018' },
          { x: 2019.5, v: 1.8, pub: '2020-01-15', label: '2019' },
          { x: 2020.5, v: 0.9, pub: '2021-01-20', label: '2020' }
        ],
        obs: [
          { x: 2021.5, v: 2.6, pub: '2022-01-19', label: '2021' },
          { x: 2022.5, v: 9.1, pub: '2023-01-18', label: '2022' },
          { x: 2023.5, v: 7.3, pub: '2024-01-17', label: '2023' },
          { x: 2024.5, v: 2.5, pub: '2025-01-15', label: '2024' }
        ],
        revised: [],
        revisedNote: 'CPI is not revised after publication.',
        domain: [2018, 2025.2],
        guide: {
          meaning: 'Inflation the OBR expected four months before the invasion, against inflation reported.',
          why: 'The highest UK inflation in 41 years, driven by gas and food prices.',
          weakness: 'Inflation was already rising before February 2022; energy prices had jumped in late 2021.',
          example: '2022: expected 4.0%, reported 9.1%.'
        },
        sources: ['OBR, Economic and fiscal outlook, October 2021, table 3.1', 'ONS, Consumer price inflation (series D7G7), annual averages']
      },
      {
        id: 'minibudget',
        title: 'September mini-budget',
        short: 'Mini-budget',
        date: '2022-09-23',
        region: 'UK',
        topic: 'Rates',
        measure: '10-year gilt spot yield, daily',
        unit: '%', unitShort: '%',
        axis: 'day',
        forecast: {
          label: 'Bank of England spot curve, 22 Sep 2022 close',
          published: '2022-09-22',
          note: 'A market curve is a price, not a pure forecast.',
          points: gb(giltFc)
        },
        history: g([
          ['2022-09-12', 3.11], ['2022-09-13', 3.19], ['2022-09-14', 3.17], ['2022-09-15', 3.19],
          ['2022-09-16', 3.21], ['2022-09-20', 3.34], ['2022-09-21', 3.37], ['2022-09-22', 3.55]
        ]),
        obs: g(giltDays),
        revised: [],
        revisedNote: 'Market yields are not revised.',
        domain: [d('2022-09-10'), d('2022-10-30')],
        guide: {
          meaning: 'The yield the market priced the night before, against the yields that followed.',
          why: 'Forced the Bank of England into emergency gilt buying within five days.',
          weakness: 'Pension-fund (LDI) selling amplified the move; it was not all about the budget.',
          example: '27 Sep: priced ~3.55%, closed ~4.43%.'
        },
        sources: ['Bank of England database, IUDMNZC (10-year nominal zero-coupon yield), and yield-curve archive, Sep–Oct 2022', 'Bank of England, Financial Stability Report, Dec 2022']
      }
    ],

    context: [
      { date: '2007-09-14', label: 'Northern Rock run' },
      { date: '2008-10-08', label: 'Coordinated rate cuts, bank rescue' },
      { date: '2009-03-05', label: 'Bank Rate 0.5%, QE begins' },
      { date: '2010-05-11', label: 'Coalition government formed' },
      { date: '2016-08-04', label: 'Bank Rate cut to 0.25%' },
      { date: '2017-03-29', label: 'Article 50 triggered' },
      { date: '2020-01-31', label: 'UK leaves the EU' },
      { date: '2020-03-19', label: 'Bank Rate cut to 0.1%' },
      { date: '2020-12-08', label: 'First Covid vaccine dose' },
      { date: '2021-12-16', label: 'First Bank Rate rise since 2018' },
      { date: '2022-04-01', label: 'Energy price cap up 54%' },
      { date: '2022-09-28', label: 'BoE emergency gilt purchases' },
      { date: '2022-10-14', label: 'Chancellor replaced' },
      { date: '2022-10-17', label: 'Most tax cuts reversed' },
      { date: '2022-10-20', label: 'Prime Minister resigns' },
      { date: '2023-08-03', label: 'Bank Rate peaks at 5.25%' },
      { date: '2008-03-16', label: 'Bear Stearns rescued', region: 'US' },
      { date: '2008-10-03', label: 'TARP signed', region: 'US' },
      { date: '2020-03-15', label: 'Fed cuts to zero', region: 'US' },
      { date: '2020-03-27', label: 'CARES Act signed', region: 'US' },
      { date: '2022-03-16', label: 'Fed’s first hike since 2018', region: 'US' },
      { date: '2023-03-12', label: 'Fed deposit backstop (BTFP)', region: 'US' },
      { date: '2023-05-01', label: 'First Republic fails', region: 'US' },
      { date: '2024-09-18', label: 'Fed’s first cut since 2020', region: 'US' },
      { date: '2025-04-09', label: '90-day tariff pause', region: 'US' }
    ].map(function (c) { return { x: d(c.date), date: c.date, label: c.label, region: c.region || 'UK' }; }),

    layers: {
      expected: { name: 'Expected path', tag: 'FORECAST',
        meaning: 'The path published before the event date.',
        why: 'Sets the baseline the surprise is measured from.',
        weakness: 'Some forecasts assume government policy stays as announced.',
        example: 'OBR, Oct 2021: CPI 4.0% in 2022.' },
      obs: { name: 'What happened', tag: 'OBS',
        meaning: 'The outturn as it was first published.',
        why: 'What a forecaster could have been scored against at the time.',
        weakness: 'First estimates are often revised, sometimes by more than the gap.',
        example: 'ONS, Jan 2010: GDP −4.8% in 2009.' },
      revised: { name: 'Later revisions', tag: 'REVISED',
        meaning: 'The same outturn in today’s data.',
        why: 'Shows whether the surprise survived revision.',
        weakness: 'Revisions change methods too, not only information.',
        example: '2016 business investment: −1.5% first, +8.2% now.' },
      band: { name: 'Usual range of misses', tag: 'DERIVED',
        meaning: 'Expected path ± the 90th-percentile past miss at the same horizon.',
        why: 'A gap only matters if it is bigger than normal error.',
        weakness: 'Past errors include past shocks; small samples for some measures.',
        example: 'UK CPI one year ahead: about ±1.2 points.' },
      gap: { name: 'Gap', tag: 'DERIVED',
        meaning: 'The space between expected and first published.',
        why: 'The size of the break, in the measure’s own units.',
        weakness: 'A gap shows expectations broke. It does not prove the event caused it.',
        example: 'Lockdown: £248bn on 2020–21 borrowing.' },
      context: { name: 'Other major events', tag: 'CONTEXT',
        meaning: 'Other things that happened in the same window.',
        why: 'Rivals the event as an explanation for the gap.',
        weakness: 'Hand-picked, and far from complete.',
        example: '28 Sep 2022: BoE emergency gilt buying.' }
    }
  };
})();
