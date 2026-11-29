/* Turning Point Atlas — instrument. Plain JS + hand-written SVG, no dependencies. */
(function () {
  'use strict';
  var D = window.TPA_DATA;
  var NS = 'http://www.w3.org/2000/svg';
  var $ = function (id) { return document.getElementById(id); };
  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---------- helpers ---------- */
  function dy(s) { // 'YYYY-MM-DD' -> decimal year
    var p = s.split('-').map(Number);
    var a = Date.UTC(p[0], 0, 1), b = Date.UTC(p[0] + 1, 0, 1);
    return p[0] + (Date.UTC(p[0], p[1] - 1, p[2] || 1) - a) / (b - a);
  }
  var MON = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
  var Mon = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function fmtDate(s, upper) { var p = s.split('-').map(Number); return p[2] + ' ' + (upper ? MON : Mon)[p[1] - 1] + ' ' + p[0]; }
  function fmtMonth(s) { var p = s.split('-').map(Number); return MON[p[1] - 1] + ' ' + p[0]; }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function el(tag, attrs, parent) {
    var n = document.createElementNS(NS, tag);
    for (var k in attrs) if (attrs[k] != null) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  function txt(parent, x, y, s, attrs) { var t = el('text', Object.assign({ x: x, y: y, class: 'svl' }, attrs || {}), parent); t.textContent = s; return t; }
  function clear(n) { while (n.firstChild) n.removeChild(n.firstChild); }
  function fmtV(e, v, signed) {
    var sign = signed && v > 0 ? '+' : '';
    if (e.unit === '£bn' || e.unit === '$bn') return (v < 0 ? '−' : sign) + e.unit[0] + Math.abs(v).toFixed(Math.abs(v) < 100 ? 1 : 0) + 'bn';
    if (e.unit === '$tn') return (v < 0 ? '−' : sign) + '$' + Math.abs(v).toFixed(2) + 'tn';
    if (e.unit === 'k') return (v < 0 ? '−' : sign) + Math.abs(v).toFixed(0) + 'k';
    var dp = e.axis === 'day' ? 2 : 1;
    return (v < 0 ? '−' : sign) + Math.abs(v).toFixed(dp) + '%';
  }
  function fmtGap(e, v) {
    if (e.unit === '£bn' || e.unit === '$bn') return (v < 0 ? '−' : '+') + e.unit[0] + Math.abs(v).toFixed(0) + 'bn';
    if (e.unit === '$tn') return (v < 0 ? '−' : '+') + '$' + Math.abs(v).toFixed(2) + 'tn';
    if (e.axis === 'day') return (v < 0 ? '−' : '+') + Math.round(Math.abs(v) * 100) + 'bp';
    return (v < 0 ? '−' : '+') + Math.abs(v).toFixed(1) + ' pts';
  }
  function fmtR(r) { return r == null ? '—' : r.toFixed(1) + '×'; }
  function labelYear(lbl) { return parseInt(String(lbl).slice(0, 4), 10); }

  /* ---------- state ---------- */
  var START = 2006, MONTHS = 251; // Jan 2006 .. Nov 2026
  var state = {
    topic: 'All',
    region: 'ALL',
    rtab: 'guide',
    sel: 'ukraine',
    rw: MONTHS - 1,
    layers: { expected: true, obs: true, revised: true, band: true, gap: true, context: true },
    guide: null // layer key when showing a layer card
  };
  try {
    var q = new URLSearchParams(location.search).get('e');
    if (q && D.events.some(function (e) { return e.id === q; })) state.sel = q;
  } catch (err) { /* ignore */ }

  function rwISO() { var y = START + Math.floor(state.rw / 12), m = state.rw % 12 + 1; var last = new Date(Date.UTC(y, m, 0)).getUTCDate(); return y + '-' + String(m).padStart(2, '0') + '-' + last; }
  function rwY() { return dy(rwISO()); }
  function atLatest() { return state.rw >= MONTHS - 1; }
  function seen(pub) { return dy(pub) <= rwY() + 1e-9; }
  function sel() { return D.events.find(function (e) { return e.id === state.sel; }); }
  function inTopic(e) { return (state.topic === 'All' || e.topic === state.topic) && (state.region === 'ALL' || e.region === state.region); }
  function ctxOk(c, region) { return region ? c.region === region : (state.region === 'ALL' || c.region === state.region); }
  function onMap(e) { return inTopic(e) && seen(e.date); }

  // gap analysis using only first-published outcomes visible at the rewind date
  function analyse(e, useAll) {
    var out = [], best = null, ev = dy(e.date);
    // only score periods that end after the event (annual ±0.5y, fiscal/quarter/month by axis)
    var half = { year: 0.5, fy: 0.5, quarter: 0.125, month: 0.042, day: 0.002 }[e.axis] || 0.5;
    e.obs.forEach(function (o) {
      if (!useAll && !seen(o.pub)) return;
      if (o.x + half < ev) return;
      var f = e.forecast.points.find(function (p) { return p.label === o.label; });
      if (!f || !f.band) return;
      var gap = o.v - f.v, r = Math.abs(gap) / f.band;
      var row = { label: o.label, x: o.x, fc: f.v, obs: o.v, gap: gap, band: f.band, ratio: r, pub: o.pub };
      out.push(row);
      if (!best || r > best.ratio) best = row;
    });
    return { rows: out, best: best };
  }

  /* ---------- tooltip ---------- */
  var tip = $('tip');
  function showTip(html, ev) {
    tip.innerHTML = html; tip.hidden = false;
    var x = ev.clientX + 14, y = ev.clientY + 14;
    var w = tip.offsetWidth, h = tip.offsetHeight;
    if (x + w > innerWidth - 8) x = ev.clientX - w - 14;
    if (y + h > innerHeight - 8) y = ev.clientY - h - 14;
    tip.style.left = x + 'px'; tip.style.top = y + 'px';
  }
  function hideTip() { tip.hidden = true; }

  /* ---------- layer swatches ---------- */
  var LAYER_ORDER = ['expected', 'obs', 'revised', 'band', 'gap', 'context'];
  function swatch(key) {
    var s = '<svg width="22" height="10" viewBox="0 0 22 10" aria-hidden="true">';
    if (key === 'expected') s += '<line x1="1" y1="5" x2="21" y2="5" stroke="#d7e3e0" stroke-width="1.4" stroke-dasharray="3 2.5"/>';
    if (key === 'obs') s += '<line x1="1" y1="5" x2="21" y2="5" stroke="#64f0c8" stroke-width="2"/><circle cx="11" cy="5" r="2.2" fill="#64f0c8"/>';
    if (key === 'revised') s += '<line x1="1" y1="5" x2="21" y2="5" stroke="#4cc9f0" stroke-width="1.4" stroke-dasharray="1 2.5"/><rect x="9" y="3" width="4" height="4" fill="#4cc9f0"/>';
    if (key === 'band') s += '<rect x="1" y="1" width="20" height="8" fill="url(#hatchSw)" stroke="#7f9a96" stroke-width=".6"/><defs><pattern id="hatchSw" width="3" height="3" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="3" stroke="#7f9a96" stroke-width=".8"/></pattern></defs>';
    if (key === 'gap') s += '<rect x="1" y="1" width="20" height="8" fill="#64f0c8" fill-opacity=".22"/>';
    if (key === 'context') s += '<path d="M11 1 L15 5 L11 9 L7 5 Z" fill="#8c8aa8"/>';
    return s + '</svg>';
  }

  /* ---------- header: tabs ---------- */
  function buildTabs() {
    var tabs = $('tabs'); tabs.innerHTML = '';
    function mk(label, kind, val) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'rtab'; b.textContent = label; b.dataset.kind = kind; b.dataset.val = val;
      b.addEventListener('click', function () {
        state[kind] = val;
        var s = sel();
        if (!inTopic(s)) { var first = D.events.find(inTopic); if (first) state.sel = first.id; }
        render();
      });
      tabs.appendChild(b);
    }
    [['UK + US', 'ALL'], ['UK', 'UK'], ['US', 'US']].forEach(function (r) { mk(r[0], 'region', r[1]); });
    var sep = document.createElement('span'); sep.className = 'tab-sep'; sep.setAttribute('aria-hidden', 'true'); tabs.appendChild(sep);
    ['All'].concat(D.topics).forEach(function (t) { mk(t.toUpperCase(), 'topic', t); });
  }

  /* ---------- left: layers ---------- */
  function buildLayers() {
    var box = $('layers');
    LAYER_ORDER.forEach(function (k) {
      var L = D.layers[k];
      var row = document.createElement('div');
      row.style.position = 'relative';
      row.innerHTML = '<button type="button" class="lrow" data-k="' + k + '" aria-pressed="true">' + swatch(k) +
        '<span>' + esc(L.name.toUpperCase()) + '</span><em>' + L.tag + '</em><span></span></button>';
      var q = document.createElement('button');
      q.type = 'button'; q.className = 'qbtn'; q.textContent = '?';
      q.setAttribute('aria-label', 'Signal guide: ' + L.name);
      q.style.cssText = 'position:absolute;right:8px;top:50%;transform:translateY(-50%)';
      q.addEventListener('click', function (ev) { ev.stopPropagation(); state.guide = k; renderGuide(); });
      row.appendChild(q);
      row.querySelector('.lrow').addEventListener('click', function () { state.layers[k] = !state.layers[k]; render(); });
      box.appendChild(row);
    });
  }
  function renderLayers() {
    var n = 0;
    document.querySelectorAll('.lrow').forEach(function (b) {
      var on = state.layers[b.dataset.k]; if (on) n++;
      b.classList.toggle('on', on); b.classList.toggle('off', !on);
      b.setAttribute('aria-pressed', on);
    });
    $('layerCount').textContent = n + '/6 ON';
  }

  /* ---------- left: gaps by year ---------- */
  function renderSpark() {
    var box = $('spark'); box.innerHTML = '';
    var years = []; for (var y = 2008; y <= 2026; y++) years.push(y);
    var best = {};
    D.events.filter(onMap).forEach(function (e) {
      analyse(e).rows.forEach(function (r) {
        var yr = labelYear(r.label);
        if (!best[yr] || r.ratio > best[yr].ratio) best[yr] = { ratio: r.ratio, id: e.id, label: r.label, e: e };
      });
    });
    var MAX = 7;
    var line = document.createElement('div'); line.className = 'one';
    box.appendChild(line);
    var barH = 92 - 14; line.style.bottom = (14 + 3 + barH * (1 / MAX)) + 'px';
    years.forEach(function (yr) {
      var b = best[yr];
      var btn = document.createElement('button'); btn.type = 'button'; btn.className = 'sp';
      var h = b ? Math.max(2, Math.min(1, b.ratio / MAX) * barH) : 2;
      btn.innerHTML = '<i style="height:' + h + 'px"></i><span>' + String(yr).slice(2) + '</span>';
      if (b) {
        if (b.ratio >= 1) btn.classList.add('hot');
        if (b.id === state.sel) btn.classList.add('on');
        btn.setAttribute('aria-label', yr + ': largest gap ' + fmtR(b.ratio) + ' usual, ' + b.e.short);
        btn.addEventListener('click', function () { select(b.id); });
        btn.addEventListener('mousemove', function (ev) { showTip('<b>' + yr + '</b> · ' + esc(b.e.short) + '<br>' + esc(b.label) + ' gap ' + fmtR(b.ratio) + ' usual miss', ev); });
        btn.addEventListener('mouseleave', hideTip);
      } else { btn.disabled = true; btn.setAttribute('aria-label', yr + ': no scored outcome'); }
      box.appendChild(btn);
    });
  }

  /* ---------- centre: break map ---------- */
  function renderBreakMap() {
    var svg = $('breakmap'); clear(svg);
    var W = svg.clientWidth || 700, H = svg.clientHeight || 236;
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    var narrow = W < 520;
    var L = narrow ? 78 : 104, R = 18, T = 26, B = 26;
    var x0 = 2006, x1 = 2027;
    var X = function (v) { return L + (v - x0) / (x1 - x0) * (W - L - R); };
    var rows = D.topics, rh = (H - T - B) / rows.length;
    var Y = function (t) { return T + rh * (rows.indexOf(t) + 0.5); };

    var ax = el('g', { class: 'ax' }, svg);
    for (var yr = 2006; yr <= 2026; yr += (narrow ? 4 : 2)) {
      el('line', { x1: X(yr), x2: X(yr), y1: T - 6, y2: H - B }, ax);
      txt(ax, X(yr), H - 8, String(yr), { 'text-anchor': 'middle' });
    }
    rows.forEach(function (t) {
      var dim = state.topic !== 'All' && state.topic !== t;
      el('line', { x1: L, x2: W - R, y1: Y(t), y2: Y(t), class: 'row-line', 'stroke-dasharray': '1 4', opacity: dim ? 0.3 : 1 }, svg);
      txt(svg, 16, Y(t) + 3, t.toUpperCase(), { fill: dim ? '#44585a' : '#d7e3e0' });
    });

    // context diamonds along top
    if (state.layers.context) {
      D.context.forEach(function (c) {
        if (!seen(c.date) || !ctxOk(c)) return;
        var cx = X(c.x), cy = T - 12;
        var p = el('path', { d: 'M' + cx + ' ' + (cy - 4) + ' L' + (cx + 4) + ' ' + cy + ' L' + cx + ' ' + (cy + 4) + ' L' + (cx - 4) + ' ' + cy + ' Z', class: 'ctx-mark', tabindex: 0, role: 'img', 'aria-label': c.label + ', ' + fmtDate(c.date) }, svg);
        p.addEventListener('mousemove', function (ev) { showTip('<b>CONTEXT</b> · ' + fmtDate(c.date, true) + '<br>' + esc(c.label), ev); });
        p.addEventListener('mouseleave', hideTip);
      });
    }

    // events (selected first so its label wins)
    var placed = [];
    var dotOf = function (e) {
      var a0 = analyse(e).best, r0 = a0 ? a0.ratio : null;
      var rr = r0 == null ? 5 : Math.max(4, Math.min(narrow ? 11 : 15, 3 + 4.2 * Math.log2(1 + r0)));
      var yy = Y(e.topic) + (e.region === 'US' ? 1 : -1) * (state.region === 'ALL' ? Math.min(11, rh * 0.24) : 0);
      return { x: X(dy(e.date)) - rr - 4, y: yy - rr - 4, w: 2 * rr + 8, h: 2 * rr + 8 };
    };
    D.events.filter(onMap).forEach(function (e) { placed.push(dotOf(e)); });
    D.events.filter(onMap).sort(function (a, b) { return (b.id === state.sel) - (a.id === state.sel); }).forEach(function (e) {
      var a = analyse(e).best;
      var r = a ? a.ratio : null;
      var rad = r == null ? 5 : Math.max(4, Math.min(narrow ? 11 : 15, 3 + 4.2 * Math.log2(1 + r)));
      var cx = X(dy(e.date)), cy = Y(e.topic);
      cy += (e.region === 'US' ? 1 : -1) * (state.region === 'ALL' ? Math.min(11, rh * 0.24) : 0);
      var cls = 'ev-dot ' + (r == null ? 'pending' : r >= 1 ? 'unusual' : 'within') + (e.id === state.sel ? ' sel' : '');
      var g = el('g', { class: cls, tabindex: 0, role: 'button', 'aria-pressed': e.id === state.sel, 'aria-label': e.title + ', ' + fmtDate(e.date) + ', gap ' + (r == null ? 'not yet scored' : fmtR(r) + ' usual miss') }, svg);
      el('circle', { class: 'hit', cx: cx, cy: cy, r: Math.max(rad + 6, 18) }, g);
      if (e.region === 'US') {
        el('rect', { class: 'ring', x: cx - rad - 4, y: cy - rad - 4, width: 2 * rad + 8, height: 2 * rad + 8 }, g);
        el('rect', { class: 'core', x: cx - rad, y: cy - rad, width: 2 * rad, height: 2 * rad }, g);
      } else {
        el('circle', { class: 'ring', cx: cx, cy: cy, r: rad + 4 }, g);
        el('circle', { class: 'core', cx: cx, cy: cy, r: rad }, g);
      }
      var right = cx < W - 150;
      var t = el('text', { x: right ? cx + rad + 8 : cx - rad - 8, y: cy + 3.5, 'text-anchor': right ? 'start' : 'end' }, g);
      t.textContent = (narrow && e.id !== state.sel) ? (r == null ? '…' : fmtR(r)) : (state.region === 'ALL' ? e.region + ' · ' : '') + e.short.toUpperCase() + ' ' + (r == null ? '· PENDING' : fmtR(r));
      // keep labels from colliding: try right, then left, then ratio only
      var bb = function () { var q = t.getBBox(); return { x: q.x - 2, y: q.y, w: q.width + 4, h: q.height }; };
      var hit = function (q) { return placed.some(function (p) { return q.x < p.x + p.w && p.x < q.x + q.w && q.y < p.y + p.h && p.y < q.y + q.h; }) || q.x < L - 4 || q.x + q.w > W; };
      var box = bb();
      if (hit(box)) { t.setAttribute('x', right ? cx - rad - 8 : cx + rad + 8); t.setAttribute('text-anchor', right ? 'end' : 'start'); box = bb(); }
      if (hit(box) && e.id !== state.sel) { t.textContent = r == null ? '' : fmtR(r); box = bb(); if (hit(box)) t.textContent = ''; box = bb(); }
      placed.push(box);
      g.addEventListener('click', function () { select(e.id); });
      g.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); select(e.id); } });
      g.addEventListener('mousemove', function (ev) {
        showTip('<b>' + e.region + ' · ' + esc(e.title) + '</b><br>' + fmtDate(e.date, true) + ' · ' + esc(e.measure) + '<br>' +
          (a ? esc(a.label) + ': expected ' + fmtV(e, a.fc) + ', first published ' + fmtV(e, a.obs) + '<br>gap ' + fmtGap(e, a.gap) + ' = <b>' + fmtR(r) + '</b> usual miss' : 'No outcome published yet at this rewind date'), ev);
      });
      g.addEventListener('mouseleave', hideTip);
    });

    // rewind mask
    if (!atLatest()) {
      var rx = X(rwY());
      if (rx < W - R) {
        el('rect', { x: rx, y: 0, width: W - rx, height: H - B + 4, class: 'masked' }, svg);
        el('line', { x1: rx, x2: rx, y1: 4, y2: H - B, class: 'rew-line' }, svg);
        txt(svg, rx + 6, 12, 'REWOUND · ' + fmtMonth(rwISO()), { fill: '#64f0c8' });
      }
    }
  }

  /* ---------- centre: fork view ---------- */
  function renderFork() {
    var e = sel(), svg = $('fork'); clear(svg);
    var W = svg.clientWidth || 700, H = svg.clientHeight || 340;
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    var narrow = W < 520;
    var L = narrow ? 52 : 64, R = narrow ? 64 : 92, T = 22, B = 46;

    $('forkTitle').textContent = e.region + ' · ' + e.title.toUpperCase();
    $('forkSub').textContent = e.measure + ' · expected: ' + e.forecast.label;
    svg.setAttribute('aria-label', e.region + ' ' + e.title + ': ' + e.measure + ', expected versus first published.');

    var defs = el('defs', {}, svg);
    var pat = el('pattern', { id: 'hatch', width: 5, height: 5, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' }, defs);
    el('line', { x1: 0, y1: 0, x2: 0, y2: 5, stroke: '#7f9a96', 'stroke-width': 0.7, 'stroke-opacity': 0.55 }, pat);

    if (!seen(e.forecast.published)) {
      txt(svg, W / 2, H / 2 - 8, 'NOT YET FORECAST AT ' + fmtMonth(rwISO()), { 'text-anchor': 'middle', fill: '#d7e3e0' });
      txt(svg, W / 2, H / 2 + 12, 'Expected path published ' + fmtDate(e.forecast.published) + '. Move the rewind slider forward.', { 'text-anchor': 'middle' });
      return;
    }

    var fc = e.forecast.points;
    var hist = e.history.filter(function (p) { return seen(p.pub); });
    var obs = e.obs.filter(function (p) { return seen(p.pub); });
    var rev = e.revised.filter(function (p) { return seen(p.pub); });

    // y domain from everything (stable across rewind so shapes don't jump)
    var vals = [];
    fc.forEach(function (p) { vals.push(p.v + (p.band || 0), p.v - (p.band || 0)); });
    e.history.concat(e.obs, e.revised).forEach(function (p) { vals.push(p.v); });
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
    var pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
    var x0 = e.domain[0], x1 = e.domain[1];
    var X = function (v) { return L + (v - x0) / (x1 - x0) * (W - L - R); };
    var Y = function (v) { return T + (1 - (v - lo) / (hi - lo)) * (H - T - B); };

    // axes
    var ax = el('g', { class: 'ax' }, svg);
    var step = niceStep((hi - lo) / 5);
    for (var v = Math.ceil(lo / step) * step; v <= hi; v += step) {
      el('line', { x1: L, x2: W - R, y1: Y(v), y2: Y(v) }, ax);
      txt(ax, L - 8, Y(v) + 3, (e.unit === '£bn' || e.unit === '$bn') ? e.unit[0] + Math.round(v) : e.unit === 'k' ? Math.round(v) + 'k' : e.unit === '$tn' ? '$' + v.toFixed(1) : (Math.abs(v) < 1e-9 ? '0' : v.toFixed(step < 1 ? (step < 0.1 ? 2 : 1) : 0)) + '%', { 'text-anchor': 'end' });
    }
    if (lo < 0 && hi > 0) el('line', { x1: L, x2: W - R, y1: Y(0), y2: Y(0), stroke: '#7f9a96', 'stroke-opacity': 0.4 }, svg);
    // x ticks
    var ticks = [];
    if (e.axis === 'day') {
      var all = e.history.concat(e.obs);
      all.forEach(function (p, i) { if (i % (narrow ? 8 : 4) === 0) ticks.push({ x: p.x, s: fmtDate(p.label).replace(/ 20\d\d$/, '') }); });
    } else {
      var seenL = {};
      e.history.concat(fc, e.obs).forEach(function (p) { if (!seenL[p.label]) { seenL[p.label] = 1; ticks.push({ x: p.x, s: p.label }); } });
      ticks.sort(function (a, b) { return a.x - b.x; });
      var maxT = narrow ? 6 : 10;
      if (ticks.length > maxT) { var k = Math.ceil(ticks.length / maxT); ticks = ticks.filter(function (t, i) { return i % k === 0; }); }
    }
    ticks.forEach(function (t) { txt(ax, X(t.x), H - B + 16, t.s, { 'text-anchor': 'middle' }); });

    // band of usual misses
    var bandPts = fc.filter(function (p) { return p.band > 0; });
    if (state.layers.band && bandPts.length) {
      var start = fc[0].band > 0 ? [] : [fc[0]];
      var up = start.concat(bandPts).map(function (p) { return [X(p.x), Y(p.v + (p.band || 0))]; });
      var dn = start.concat(bandPts).map(function (p) { return [X(p.x), Y(p.v - (p.band || 0))]; }).reverse();
      el('path', { d: 'M' + up.concat(dn).map(function (q) { return q.join(','); }).join(' L') + ' Z', fill: 'url(#hatch)', stroke: '#7f9a96', 'stroke-opacity': 0.35, 'stroke-width': 0.6 }, svg);
    }

    // gap shading between expected and first-published
    var pairs = [];
    fc.forEach(function (f) { var o = obs.find(function (p) { return p.label === f.label; }); if (o) pairs.push({ x: f.x, f: f.v, o: o.v }); });
    if (state.layers.gap && pairs.length) {
      var anchor = fc[0]; var h = hist[hist.length - 1];
      var poly = [];
      if (!pairs.some(function (p) { return p.x === anchor.x; })) poly.push([X(anchor.x), Y(anchor.v)]);
      poly = poly.concat(pairs.map(function (p) { return [X(p.x), Y(p.o)]; }));
      var back = pairs.map(function (p) { return [X(p.x), Y(p.f)]; }).reverse();
      el('path', { d: 'M' + poly.concat(back).map(function (q) { return q.join(','); }).join(' L') + ' Z', fill: '#64f0c8', 'fill-opacity': 0.14 }, svg);
      // biggest gap marker
      var a = analyse(e).best;
      if (a) {
        var gx = X(a.x);
        el('line', { x1: gx, x2: gx, y1: Y(a.fc), y2: Y(a.obs), stroke: '#64f0c8', 'stroke-width': 1, 'stroke-dasharray': '2 2' }, svg);
        var mid = (Y(a.fc) + Y(a.obs)) / 2;
        var gl = txt(svg, gx + 8, mid + 3, 'GAP ' + fmtGap(e, a.gap) + ' · ' + fmtR(a.ratio), { fill: '#64f0c8' });
        if (gx > W - R - 150) { gl.setAttribute('x', gx - 8); gl.setAttribute('text-anchor', 'end'); }
      }
    }

    // event line
    var ex = X(dy(e.date));
    if (seen(e.date)) {
      el('line', { x1: ex, x2: ex, y1: T - 8, y2: H - B, stroke: '#d7e3e0', 'stroke-opacity': 0.55, 'stroke-dasharray': '2 3' }, svg);
      txt(svg, ex + 6, T - 2, 'EVENT · ' + fmtDate(e.date, true), { fill: '#d7e3e0' });
    }
    // forecast date tick
    var fx = X(dy(e.forecast.published));
    if (fx >= L) {
      el('line', { x1: fx, x2: fx, y1: H - B, y2: H - B + 5, stroke: '#7f9a96' }, svg);
      var ft = txt(svg, fx, H - 8, '▲ FORECAST ' + (e.axis === 'day' ? fmtDate(e.forecast.published, true) : fmtMonth(e.forecast.published)), { 'text-anchor': 'middle', fill: '#7f9a96' });
      if (fx < L + 60) ft.setAttribute('text-anchor', 'start');
    }

    // history (solid, neutral)
    if (hist.length) path(svg, hist, X, Y, { stroke: '#d7e3e0', 'stroke-width': 1.4, 'stroke-opacity': 0.75 });

    // expected path
    if (state.layers.expected) {
      path(svg, fc, X, Y, { stroke: '#d7e3e0', 'stroke-width': 1.5, 'stroke-dasharray': '5 4' });
      endLabel(svg, fc, X, Y, 'EXPECTED', '#d7e3e0', W, R);
    }
    // revised
    if (state.layers.revised && rev.length) {
      var rp = hist.length ? [hist[hist.length - 1]].concat(rev) : rev;
      path(svg, rp, X, Y, { stroke: '#4cc9f0', 'stroke-width': 1.4, 'stroke-dasharray': '1 3', 'stroke-linecap': 'round' });
      rev.forEach(function (p) { el('rect', { x: X(p.x) - 2.5, y: Y(p.v) - 2.5, width: 5, height: 5, fill: '#4cc9f0' }, svg); });
      endLabel(svg, rev, X, Y, 'REVISED', '#4cc9f0', W, R, 12);
    }
    // what happened (first published)
    if (state.layers.obs && obs.length) {
      var op = hist.length ? [hist[hist.length - 1]].concat(obs) : obs;
      path(svg, op, X, Y, { stroke: '#64f0c8', 'stroke-width': 2.2, filter: null });
      obs.forEach(function (p) { if (e.axis !== 'day') el('circle', { cx: X(p.x), cy: Y(p.v), r: 3, fill: '#64f0c8' }, svg); });
      endLabel(svg, obs, X, Y, 'ACTUAL', '#64f0c8', W, R, -12);
    }
    if (!obs.length && seen(e.forecast.published)) {
      txt(svg, W - R - 4, T + 14, 'NO OUTCOME PUBLISHED YET', { 'text-anchor': 'end', fill: '#f2b84b' });
    }

    // context diamonds
    if (state.layers.context) {
      D.context.forEach(function (c) {
        if (c.x < x0 || c.x > x1 || !seen(c.date) || !ctxOk(c, e.region)) return;
        var cx = X(c.x), cy = H - B - 6;
        var p = el('path', { d: 'M' + cx + ' ' + (cy - 5) + ' L' + (cx + 5) + ' ' + cy + ' L' + cx + ' ' + (cy + 5) + ' L' + (cx - 5) + ' ' + cy + ' Z', class: 'ctx-mark', tabindex: 0, role: 'img', 'aria-label': c.label + ', ' + fmtDate(c.date) }, svg);
        p.addEventListener('mousemove', function (ev) { showTip('<b>CONTEXT</b> · ' + fmtDate(c.date, true) + '<br>' + esc(c.label), ev); });
        p.addEventListener('mouseleave', hideTip);
      });
    }

    // rewind mask
    if (!atLatest()) {
      var rx = X(rwY());
      if (rx > L && rx < W - R) {
        el('rect', { x: rx, y: 0, width: W - rx, height: H - B + 2, class: 'masked' }, svg);
        el('line', { x1: rx, x2: rx, y1: 0, y2: H - B, class: 'rew-line' }, svg);
        txt(svg, rx - 6, 12, 'REWOUND · ' + fmtMonth(rwISO()), { fill: '#64f0c8', 'text-anchor': 'end' });
      }
    }

    // hover columns
    var xs = {};
    e.history.concat(fc, e.obs).forEach(function (p) { xs[p.label] = p.x; });
    var keys = Object.keys(xs).sort(function (a, b) { return xs[a] - xs[b]; });
    keys.forEach(function (k, i) {
      var cx = X(xs[k]);
      var prev = i ? X(xs[keys[i - 1]]) : L, next = i < keys.length - 1 ? X(xs[keys[i + 1]]) : W - R;
      var r = el('rect', { x: (cx + prev) / 2, y: T, width: Math.max(1, (next - prev) / 2), height: H - T - B, fill: 'transparent' }, svg);
      r.addEventListener('mousemove', function (ev) {
        var f = fc.find(function (p) { return p.label === k; });
        var o = obs.find(function (p) { return p.label === k; }) || hist.find(function (p) { return p.label === k; });
        var rv = rev.find(function (p) { return p.label === k; });
        var lines = ['<b>' + esc(e.axis === 'day' ? fmtDate(k, true) : k) + '</b>'];
        if (f && state.layers.expected) lines.push('EXPECTED ' + fmtV(e, f.v) + (f.band ? ' ± ' + fmtV(e, f.band).replace(/^[+]/, '') : ''));
        if (o) lines.push('FIRST PUB ' + fmtV(e, o.v) + ' <span style="color:#7f9a96">(' + (e.axis === 'day' ? 'close' : fmtDate(o.pub)) + ')</span>');
        if (rv && state.layers.revised) lines.push('REVISED ' + fmtV(e, rv.v));
        if (f && o && f.band) lines.push('GAP ' + fmtGap(e, o.v - f.v) + ' = <b>' + fmtR(Math.abs(o.v - f.v) / f.band) + '</b>');
        showTip(lines.join('<br>'), ev);
      });
      r.addEventListener('mouseleave', hideTip);
    });
  }
  function path(svg, pts, X, Y, attrs) {
    var s = pts.slice().sort(function (a, b) { return a.x - b.x; });
    return el('path', Object.assign({ d: 'M' + s.map(function (p) { return X(p.x).toFixed(1) + ',' + Y(p.v).toFixed(1); }).join(' L'), fill: 'none', 'stroke-linejoin': 'round' }, attrs), svg);
  }
  function endLabel(svg, pts, X, Y, s, col, W, R, dyOff) {
    var p = pts.slice().sort(function (a, b) { return a.x - b.x; }).pop();
    txt(svg, Math.min(X(p.x) + 8, W - R + 6), Y(p.v) + 3 + (dyOff || 0), s, { fill: col });
  }
  function niceStep(raw) {
    var p = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / p;
    return (n < 1.5 ? 1 : n < 3 ? 2 : n < 7 ? 5 : 10) * p;
  }

  /* ---------- legend ---------- */
  function renderLegend() {
    var box = $('legend'); box.innerHTML = '';
    var items = LAYER_ORDER.filter(function (k) { return state.layers[k]; }).map(function (k) { return [swatch(k), D.layers[k].name]; });
    items.unshift(['<svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="#d7e3e0" stroke-opacity=".75" stroke-width="1.4"/></svg>', 'Before the forecast']);
    items.push(['<svg width="10" height="12" aria-hidden="true"><line x1="5" y1="0" x2="5" y2="12" stroke="#d7e3e0" stroke-dasharray="2 2"/></svg>', 'Event date']);
    items.forEach(function (it) { var s = document.createElement('span'); s.className = 'li'; s.innerHTML = it[0] + esc(it[1]); box.appendChild(s); });
  }

  /* ---------- right: guide, gap, tests, sources ---------- */
  function renderGuide() {
    var e = sel(), g, kicker, name;
    if (state.guide) {
      var L = D.layers[state.guide];
      g = L; kicker = 'LAYER · ' + L.tag; name = L.name;
      $('guideState').textContent = 'LAYER';
    } else {
      g = e.guide; kicker = e.region + ' · ' + e.topic.toUpperCase() + ' · ' + fmtDate(e.date, true); name = e.title;
      $('guideState').textContent = 'EVENT';
    }
    $('gKicker').textContent = kicker;
    $('gName').textContent = name;
    $('guide').innerHTML = [['Meaning', g.meaning], ['Why it matters', g.why], ['Weakness', g.weakness], ['Example', g.example]]
      .map(function (r, i) { return '<div><dt>' + r[0] + '</dt><dd' + (i === 3 ? ' class="ex"' : '') + '>' + esc(r[1]) + '</dd></div>'; }).join('') +
      (state.guide ? '<div><dt></dt><dd><button type="button" class="btn" id="backEv" style="margin-top:4px">← BACK TO EVENT</button></dd></div>' : '');
    var back = $('backEv'); if (back) back.addEventListener('click', function () { state.guide = null; renderGuide(); });
  }

  function renderGap() {
    var e = sel(), A = analyse(e), a = A.best;
    var big = $('bigRatio');
    if (!seen(e.forecast.published)) {
      big.innerHTML = '—'; big.className = ''; $('gapChip').textContent = 'NOT FORECAST';
      $('rows').innerHTML = '<p class="note">At ' + fmtMonth(rwISO()) + ' the expected path had not been published.</p>';
      return;
    }
    if (!a) {
      big.innerHTML = '—<small> PENDING</small>'; big.className = '';
      $('gapChip').textContent = 'NO OUTCOME YET';
    } else {
      big.innerHTML = a.ratio.toFixed(1) + '<small>× USUAL</small>';
      big.className = a.ratio >= 1 ? 'mint' : '';
      $('gapChip').textContent = a.ratio >= 1 ? 'UNUSUAL' : 'WITHIN USUAL';
    }
    var f0 = a ? e.forecast.points.find(function (p) { return p.label === a.label; }) : e.forecast.points.find(function (p) { return p.band > 0; });
    var rv = a ? e.revised.find(function (p) { return p.label === a.label && seen(p.pub); }) : null;
    var lab = a ? a.label : f0.label, labS = e.axis === 'day' ? fmtDate(lab, true) : lab;
    var html = '';
    html += row('EXPECTED · ' + labS, fmtV(e, f0.v), e.forecast.label, 'FORECAST');
    html += row('FIRST PUBLISHED', a ? fmtV(e, a.obs) : '—', a ? (e.axis === 'day' ? 'Close of day' : 'Published ' + fmtDate(a.pub)) : 'Not published by ' + fmtMonth(rwISO()), 'OBS');
    if (e.revised.length) html += row('LATER REVISION', rv ? fmtV(e, rv.v) : '—', rv ? 'Latest vintage' : 'Not yet available', 'REVISED');
    else html += row('LATER REVISION', 'n/a', e.revisedNote || '', 'REVISED');
    html += row('GAP', a ? fmtGap(e, a.gap) : '—', 'First published minus expected', 'DERIVED');
    html += row('USUAL MISS', '± ' + fmtV(e, f0.band).replace(/^[+]/, ''), '90th-pct past miss at this horizon · provisional', 'DERIVED');
    if (A.rows.length > 1) {
      html += '<div class="row"><span class="lbl">ALL HORIZONS<small>' + A.rows.map(function (r) { return esc(e.axis === 'day' ? fmtDate(r.label).replace(/ 20\d\d$/, '') : r.label) + ' ' + fmtR(r.ratio); }).slice(0, e.axis === 'day' ? 6 : 6).join(' · ') + (A.rows.length > 6 ? ' …' : '') + '</small></span></div>';
    }
    $('rows').innerHTML = html;
    function row(l, v, small, tag) { return '<div class="row"><span class="lbl">' + esc(l) + ' <i class="tag" style="color:#7f9a96;border-color:#d7e3e01a">' + tag + '</i><small>' + esc(small) + '</small></span><b>' + esc(v) + '</b></div>'; }
  }

  function renderTests() {
    var e = sel(), a = analyse(e).best;
    var fcBefore = dy(e.forecast.published) < dy(e.date);
    var lead = Math.round((Date.parse(e.date) - Date.parse(e.forecast.published)) / 864e5);
    var t = [
      ['A clear date: ' + fmtDate(e.date), seen(e.date) ? 'ok' : 'no', seen(e.date) ? 'PASS' : 'AHEAD'],
      ['Expectation published before it (' + (lead > 60 ? Math.round(lead / 30.4) + ' months' : lead + ' day' + (lead === 1 ? '' : 's')) + ' earlier)', fcBefore && seen(e.forecast.published) ? 'ok' : 'no', fcBefore && seen(e.forecast.published) ? 'PASS' : '—'],
      ['Real data shows what happened next', a ? 'ok' : 'no', a ? 'PASS' : 'PENDING'],
      ['Gap bigger than 9 in 10 past misses', a ? (a.ratio >= 1 ? 'ok' : 'warn') : 'no', a ? (a.ratio >= 1 ? 'PASS' : 'FAIL') : 'PENDING']
    ];
    var n = t.filter(function (r) { return r[1] === 'ok'; }).length;
    $('testState').textContent = n + '/4 · PROVISIONAL';
    $('tests').innerHTML = t.map(function (r) { return '<li><span>' + esc(r[0]) + '</span><b class="' + r[1] + '">' + r[2] + '</b></li>'; }).join('') +
      (e.forecast.note ? '<li style="grid-template-columns:16px 1fr"><span class="note" style="grid-column:2;margin:0">' + esc(e.forecast.note) + '</span></li>' : '');
  }

  function renderSources() {
    $('srcs').innerHTML = sel().sources.map(function (s) { return '<li>' + esc(s) + '</li>'; }).join('');
  }

  function renderChips() {
    var e = sel(), a = analyse(e).best;
    var n = D.events.filter(onMap).length;
    $('cEvents').textContent = n + '/' + D.events.length;
    $('cYear').textContent = e.date.slice(0, 4);
    $('cFc').textContent = fmtMonth(e.forecast.published);
    $('cGap').textContent = a ? fmtR(a.ratio) : '—';
    $('rewindVal').innerHTML = atLatest() ? 'TODAY <small style="color:#7f9a96;font-size:10px;letter-spacing:.1em">· ALL DATA</small>' : fmtMonth(rwISO());
    document.querySelectorAll('.rtab').forEach(function (b) { var on = state[b.dataset.kind] === b.dataset.val; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
    $('wmSub').textContent = (state.region === 'ALL' ? 'UK + US' : state.region) + ' ECONOMY · ' + D.events.filter(function (x) { return state.region === 'ALL' || x.region === state.region; }).length + ' CANDIDATE EVENTS';
  }

  function renderTable() {
    var head = '<tr><th>EVENT</th><th>REGION</th><th>DATE</th><th>TOPIC</th><th>MEASURE</th><th>EXPECTED</th><th>FIRST PUB</th><th>GAP</th><th>× USUAL</th></tr>';
    var rows = D.events.filter(inTopic).map(function (e) {
      var a = analyse(e).best;
      var hide = !seen(e.date);
      return '<tr data-k="' + e.id + '" tabindex="0"><td>' + esc(e.title) + '</td><td>' + e.region + '</td><td>' + fmtDate(e.date) + '</td><td>' + e.topic + '</td><td>' + esc(e.measure) + '</td>' +
        '<td>' + (a && !hide ? esc(a.label) + ' ' + fmtV(e, a.fc) : '—') + '</td><td>' + (a && !hide ? fmtV(e, a.obs) : '—') + '</td><td>' + (a && !hide ? fmtGap(e, a.gap) : '—') + '</td><td>' + (a && !hide ? fmtR(a.ratio) : 'PENDING') + '</td></tr>';
    }).join('');
    var t = $('eventTable'); t.innerHTML = head + rows;
    t.querySelectorAll('tr[data-k]').forEach(function (tr) {
      var go = function () { select(tr.dataset.k); toggleTable(false); };
      tr.addEventListener('click', go);
      tr.addEventListener('keydown', function (ev) { if (ev.key === 'Enter') go(); });
    });
  }
  function toggleTable(on) {
    var tv = $('tableView'), b = $('tblBtn');
    if (on == null) on = tv.hidden;
    tv.hidden = !on; b.setAttribute('aria-pressed', on);
    b.textContent = on ? 'MAP' : 'TBL';
    b.setAttribute('aria-label', on ? 'Switch to map view' : 'Switch to table view');
    if (on) renderTable();
  }

  /* ---------- guide modal ---------- */
  function openModal(focusKey) {
    var g = $('gmGrid');
    g.innerHTML = LAYER_ORDER.map(function (k) {
      var L = D.layers[k];
      return '<div class="gcard' + (k === focusKey ? ' focus' : '') + '"><h4>' + esc(L.name) + '<span>' + L.tag + '</span></h4><dl class="guide compact">' +
        [['Meaning', L.meaning], ['Why it matters', L.why], ['Weakness', L.weakness], ['Example', L.example]].map(function (r) { return '<div><dt>' + r[0] + '</dt><dd>' + esc(r[1]) + '</dd></div>'; }).join('') + '</dl></div>';
    }).join('');
    $('guideModal').hidden = false; $('gmClose').focus();
  }
  function closeModal() { $('guideModal').hidden = true; $('guideBtn').focus(); }

  /* ---------- evidence (page) ---------- */
  function renderEvidence() {
    var rows = D.events.map(function (e) { return { e: e, a: analyse(e, true).best }; }).filter(function (r) { return r.a; }).sort(function (p, q) { return q.a.ratio - p.a.ratio; });
    var max = Math.max.apply(null, rows.map(function (r) { return r.a.ratio; })) * 1.05;
    var pass = rows.filter(function (r) { return r.a.ratio >= 1; }).length;
    $('evBig').textContent = pass + '/' + rows.length;
    $('evRows').innerHTML = rows.map(function (r) {
      return '<div class="ev-row' + (r.a.ratio >= 1 ? ' pass' : '') + '"><span>' + r.e.region + ' · ' + esc(r.e.short.toUpperCase()) + ' · ' + esc(r.a.label) + '</span>' +
        '<div class="ev-track"><i style="width:' + (r.a.ratio / max * 100).toFixed(1) + '%"></i><span class="one" style="left:' + (1 / max * 100).toFixed(1) + '%"></span></div><b>' + fmtR(r.a.ratio) + '</b></div>';
    }).join('') + '<div class="ev-row" style="height:20px"><span></span><div class="ev-track" style="height:0"><span class="one" style="left:' + (1 / max * 100).toFixed(1) + '%;top:0;bottom:auto;height:0;border:0"></span><span style="position:absolute;left:' + (1 / max * 100).toFixed(1) + '%;transform:translateX(-50%);font-size:10px;color:#7f9a96">1×</span></div><b></b></div>';
  }


  /* ---------- live wire ---------- */
  var LIVE = { signals: [], watch: [], generated: null, fiscal: null, yields: {} };
  function getJSON(url) {
    var bust = url + (url.indexOf('?') < 0 ? '?' : '&') + 't=' + Math.floor(Date.now() / 6e5);
    return fetch(bust, { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
  }
  function fmtS(sg, v) {
    if (v == null || isNaN(v)) return '—';
    var u = sg.unit || '';
    if (u === '$tn') return '$' + v.toFixed(3) + 'tn';
    if (u === '$bn' || u === '£bn') return (v < 0 ? '−' : '') + u[0] + Math.abs(v).toLocaleString('en-GB', { maximumFractionDigits: 0 }) + 'bn';
    if (u === 'k') return (v < 0 ? '−' : '') + Math.abs(v).toLocaleString('en-GB', { maximumFractionDigits: 0 }) + 'k';
    if (u === '%') return v.toFixed(2).replace(/0$/, '') + '%';
    return v.toLocaleString('en-GB', { maximumFractionDigits: 2 }) + (u ? ' ' + u : '');
  }
  function fmtChg(sg) {
    if (sg.change == null || isNaN(sg.change)) return '';
    var c = sg.change, u = sg.unit;
    var s = Math.abs(c);
    var body = u === '%' ? (s * 100 >= 1 && sg.freq === 'daily' ? Math.round(s * 100) + 'bp' : s.toFixed(2).replace(/0$/, '') + 'pt') : fmtS(sg, s);
    return (c > 0 ? '▲ ' : c < 0 ? '▼ ' : '· ') + body;
  }
  function sparkSVG(vals, w, h) {
    vals = (vals || []).filter(function (v) { return v != null && !isNaN(v); });
    if (vals.length < 2) return '';
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals); if (hi === lo) { hi += 1; lo -= 1; }
    var pts = vals.map(function (v, i) { return (i / (vals.length - 1) * (w - 4) + 2).toFixed(1) + ',' + (h - 2 - (v - lo) / (hi - lo) * (h - 4)).toFixed(1); });
    var last = pts[pts.length - 1].split(',');
    return '<svg width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '" aria-hidden="true"><polyline points="' + pts.join(' ') + '" fill="none" stroke="#7f9a96" stroke-width="1"/><circle cx="' + last[0] + '" cy="' + last[1] + '" r="2" fill="#64f0c8"/></svg>';
  }
  function allSignals() {
    var sigs = LIVE.signals.slice();
    if (LIVE.fiscal) {
      sigs = sigs.filter(function (g) { return !/debt.?to.?(the.?)?penny|tot_pub_debt|public debt/i.test((g.series || '') + ' ' + (g.name || '')); });
      sigs.unshift(LIVE.fiscal);
    }
    Object.keys(LIVE.yields).forEach(function (id) {
      var y = LIVE.yields[id], i = -1;
      sigs.forEach(function (g, k) { if (g.id === id) i = k; });
      if (i >= 0) sigs[i] = Object.assign({}, sigs[i], y); else sigs.push(y);
    });
    return sigs.filter(function (g) { return state.region === 'ALL' || g.region === state.region; });
  }
  function renderLive() {
    var sigs = allSignals();
    var gen = LIVE.generated ? new Date(LIVE.generated) : null;
    var stale = !gen || (Date.now() - gen.getTime()) > 36 * 36e5;
    $('liveN').textContent = sigs.length ? sigs.length + ' SIGNALS' : 'OFFLINE';
    $('liveChip').classList.toggle('stale', stale && !LIVE.fiscal);
    $('wireChip').textContent = gen ? 'FEED ' + gen.toISOString().slice(5, 16).replace('T', ' ') + ' UTC' : 'NO FEED';
    // wire
    var html = '';
    ['US', 'UK'].forEach(function (rg) {
      var g = sigs.filter(function (x) { return x.region === rg; });
      if (!g.length) return;
      html += '<div class="grp">' + rg + '</div>';
      g.forEach(function (sg) {
        var chg = fmtChg(sg);
        html += '<div class="sig' + (sg.livefeed ? ' livefeed' : '') + '"' + (sg.note ? ' title="' + esc(sg.note) + '"' : '') + '><span class="nm">' + esc(sg.name) + '</span>' +
          '<span class="vl">' + fmtS(sg, sg.value) + (chg ? '<small class="' + (sg.change > 0 ? 'up' : '') + '">' + chg + '</small>' : '') + '</span>' +
          '<span class="mt">' + esc(sg.period || '') + ' · ' + (sg.url ? '<a href="' + esc(sg.url) + '" target="_blank" rel="noopener" style="color:inherit">' + esc(sg.source || '') + '</a>' : esc(sg.source || '')) + (sg.released ? ' · out ' + esc(fmtDate(sg.released)) : '') + (sg.stale ? ' · <span class="amber">STALE</span>' : '') + (sg.note ? ' · <span title="' + esc(sg.note) + '">ⓘ</span>' : '') + '</span>' +
          sparkSVG(sg.spark, 72, 18) + '</div>';
      });
    });
    $('wire').innerHTML = html || '<p class="empty">No live feed yet. The scheduled refresh writes data/live.json.</p>';
    // ticker
    var tk = sigs.map(function (sg) {
      var chg = fmtChg(sg);
      return '<span class="tk"><span class="rg">' + sg.region + '</span>' + esc(String(sg.name).toUpperCase()) + ' <b>' + fmtS(sg, sg.value) + '</b>' + (chg ? '<span class="' + (sg.change > 0 ? 'up' : 'dn') + '">' + chg + '</span>' : '') + '</span>';
    }).join('');
    $('tickerTrack').innerHTML = tk ? tk + tk : '<span class="tk">LIVE WIRE OFFLINE · SHOWING ARCHIVED EVENTS</span>';
    // watch
    var w = LIVE.watch.filter(function (q) { return state.region === 'ALL' || (q.region || 'US') === state.region; });
    $('watchChip').textContent = w.length + ' OPEN';
    $('watch').innerHTML = w.length ? w.map(function (q) {
      var unitObj = { unit: q.unit, axis: 'year' };
      var r = q.ratio_so_far == null ? null : Math.abs(q.ratio_so_far), max = 3;
      return '<div class="wq"><p>' + esc(q.question) + '</p>' +
        '<div class="wr"><span>EXPECTED</span><b>' + (q.forecast ? fmtV(unitObj, q.forecast.value) : '—') + '</b></div>' +
        '<div class="mt">' + esc(q.forecast ? (q.forecast.source || '') + (q.forecast.published ? ', ' + fmtDate(q.forecast.published) : '') : '') + '</div>' +
        '<div class="wr"><span>LATEST</span><b>' + (q.latest ? fmtV(unitObj, q.latest.value) : '—') + '</b></div>' +
        '<div class="mt">' + esc(q.latest ? (q.latest.period || '') + (q.latest.source ? ' · ' + q.latest.source : '') : '') + '</div>' +
        (r != null ? '<div class="bar"><i class="' + (r >= 1 ? 'hot' : '') + '" style="width:' + Math.min(100, r / max * 100) + '%"></i><s style="left:' + (100 / max) + '%"></s></div><div class="wr"><span>GAP SO FAR</span><b class="' + (r >= 1 ? 'mint' : '') + '">' + fmtR(r) + '</b></div>' : '') +
        '<div class="wr"><span>USUAL MISS</span><b>' + (q.band != null ? '± ' + fmtV(unitObj, q.band).replace(/^\+/, '') : '—') + '</b></div>' +
        '<div class="wr"><span>RESOLVES</span><b>' + esc(q.resolves ? (/^\d{4}-\d\d-\d\d$/.test(q.resolves) ? fmtDate(q.resolves) : q.resolves) : '—') + '</b></div>' +
        (q.note ? '<div class="mt">' + esc(q.note) + '</div>' : '') + '</div>';
    }).join('') : '<p class="empty">No open questions in the feed yet.</p>';
  }
  function pollFiscal() {
    var url = 'https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny?fields=record_date,tot_pub_debt_out_amt&sort=-record_date&page%5Bsize%5D=30';
    fetch(url).then(function (r) { return r.json(); }).then(function (j) {
      var rows = (j.data || []).slice().reverse();
      if (!rows.length) return;
      var vals = rows.map(function (r) { return +r.tot_pub_debt_out_amt / 1e12; });
      var last = rows[rows.length - 1];
      LIVE.fiscal = {
        id: 'live_debt', region: 'US', topic: 'Borrowing', name: 'US public debt outstanding', livefeed: true,
        value: vals[vals.length - 1], prev: vals[vals.length - 2], change: vals[vals.length - 1] - vals[vals.length - 2],
        unit: '$tn', period: fmtDate(last.record_date), released: null, freq: 'daily', source: 'Treasury Fiscal Data',
        url: 'https://fiscaldata.treasury.gov/datasets/debt-to-the-penny/', spark: vals
      };
      renderLive();
    }).catch(function () { /* offline: keep the archived feed */ });
  }
  function pollYields() {
    var yr = new Date().getUTCFullYear();
    var url = 'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/' + yr + '/all?type=daily_treasury_yield_curve&field_tdr_date_value=' + yr + '&page&_format=csv';
    fetch(url).then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); }).then(function (t) {
      var lines = t.trim().split(/\r?\n/), head = lines.shift().split(',').map(function (h) { return h.replace(/"/g, ''); });
      var rows = lines.map(function (l) { return l.split(','); }).slice(0, 24).reverse(); // oldest first
      if (rows.length < 2) return;
      function iso(us) { var p = us.split('/'); return p[2] + '-' + p[0] + '-' + p[1]; }
      function col(name) { var i = head.indexOf(name); return rows.map(function (r) { return parseFloat(r[i]); }); }
      var y2 = col('2 Yr'), y10 = col('10 Yr'), last = rows[rows.length - 1];
      var period = iso(last[0]);
      function mk(id, name, vals) {
        var n = vals.length;
        return { id: id, region: 'US', topic: 'Rates', name: name, value: vals[n - 1], prev: vals[n - 2], change: +(vals[n - 1] - vals[n - 2]).toFixed(3),
          unit: '%', period: period, released: period, freq: 'daily', source: 'US Treasury', livefeed: true,
          url: 'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve', spark: vals };
      }
      LIVE.yields.us_2y = mk('us_2y', '2-year Treasury yield', y2);
      LIVE.yields.us_10y = mk('us_10y', '10-year Treasury yield', y10);
      LIVE.yields.us_curve_10y2y = mk('us_curve_10y2y', '10y minus 2y spread', y10.map(function (v, i) { return +(v - y2[i]).toFixed(2); }));
      renderLive();
    }).catch(function () { /* fall back to data/live.json */ });
  }
  function tickClock() { var d = new Date(); $('clock').textContent = d.toISOString().slice(11, 19); }
  function setRTab(t) {
    state.rtab = t;
    ['guide', 'live'].forEach(function (k) {
      var on = k === t, b = $(k === 'guide' ? 'rtGuide' : 'rtLive');
      b.classList.toggle('on', on); b.setAttribute('aria-selected', on);
      $(k === 'guide' ? 'paneGuide' : 'paneLive').hidden = !on;
    });
  }
  function loadExtra() {
    return Promise.allSettled([getJSON('data/us.json'), getJSON('data/live.json')]).then(function (res) {
      if (res[0].status === 'fulfilled' && res[0].value && res[0].value.events) {
        res[0].value.events.forEach(function (e) {
          e.region = e.region || 'US';
          e.revised = e.revised || []; e.history = e.history || [];
          if (D.topics.indexOf(e.topic) < 0) D.topics.push(e.topic);
          if (!D.events.some(function (x) { return x.id === e.id; })) D.events.push(e);
        });
        LIVE.watch = (res[0].value.watch || []).map(function (q) { q.region = q.region || 'US'; return q; });
      }
      if (res[1].status === 'fulfilled' && res[1].value) {
        LIVE.signals = res[1].value.signals || [];
        LIVE.generated = res[1].value.generated || null;
      }
    });
  }

  /* ---------- orchestration ---------- */
  function select(id) {
    state.sel = id; state.guide = null;
    var e = sel(); if (!inTopic(e)) state.topic = 'All';
    try { history.replaceState(null, '', '?e=' + id + location.hash); } catch (err) { /* file:// */ }
    render();
  }
  function render() {
    renderChips(); renderLayers(); renderSpark(); renderBreakMap(); renderFork(); renderLegend();
    renderGuide(); renderGap(); renderTests(); renderSources();
    if (!$('tableView').hidden) renderTable();
    renderLive();
  }

  function boot() {
    var box = $('boot'), log = $('bootLog'), lines = [], done = false;
    function finish() { if (done) return; done = true; box.remove(); }
    $('bootSkip').addEventListener('click', finish);
    window.addEventListener('keydown', function (ev) { if (ev.key === 'Escape') finish(); }, { once: true });
    if (reduced) { finish(); return; }
    var seq = ['INITIALIZING ATLAS ENGINE', 'CONNECTING 9 SOURCES', '├─ OBR FORECAST DATABASE', '├─ ONS OUTTURNS + REVISIONS', '├─ BANK OF ENGLAND YIELD CURVES', '├─ PHILADELPHIA FED SPF', '├─ CBO PROJECTIONS', '├─ FRED / ALFRED VINTAGES', '├─ US TREASURY YIELDS', '└─ TREASURY FISCAL DATA · LIVE', 'READY · ' + D.events.length + ' EVENTS · ' + D.context.length + ' CONTEXT MARKS'];
    var i = 0;
    (function next() {
      if (done) return;
      lines.push(seq[i++]); log.textContent = lines.join('\n');
      if (i < seq.length) setTimeout(next, i === 1 ? 180 : 110); else setTimeout(finish, 260);
    })();
  }

  function init() {
    $('dataDate').textContent = fmtDate(D.builtOn, true);
    buildTabs(); buildLayers();
    var rw = $('rewind'); rw.max = MONTHS - 1; rw.value = state.rw;
    rw.addEventListener('input', function () { state.rw = +rw.value; render(); });
    rw.setAttribute('aria-valuetext', 'Today');
    rw.addEventListener('change', function () { rw.setAttribute('aria-valuetext', atLatest() ? 'Today' : fmtMonth(rwISO())); });
    $('tblBtn').addEventListener('click', function () { toggleTable(); });
    $('guideBtn').addEventListener('click', function () { openModal(state.guide); });
    $('gmClose').addEventListener('click', closeModal);
    $('guideModal').addEventListener('keydown', function (ev) { if (ev.key === 'Escape') closeModal(); });
    var copy = $('copyBtn');
    copy.addEventListener('click', function () {
      var t = $('cmdText').textContent.replace(/^> /gm, '');
      (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(function () { copy.textContent = 'COPIED'; }, function () { copy.textContent = 'SELECT'; });
      setTimeout(function () { copy.textContent = 'COPY'; }, 1400);
    });
    $('rtGuide').addEventListener('click', function () { setRTab('guide'); });
    $('rtLive').addEventListener('click', function () { setRTab('live'); });
    tickClock(); setInterval(tickClock, 1000);
    render(); renderEvidence(); boot();
    loadExtra().then(function () {
      try { var q2 = new URLSearchParams(location.search).get('e'); if (q2 && D.events.some(function (e) { return e.id === q2; })) state.sel = q2; } catch (err) { /* ignore */ }
      buildTabs(); render(); renderEvidence();
    });
    pollFiscal(); setInterval(pollFiscal, 10 * 60 * 1000);
    pollYields(); setInterval(pollYields, 15 * 60 * 1000);
    setInterval(function () { loadExtra().then(function () { render(); }); }, 30 * 60 * 1000);
    var tmr; window.addEventListener('resize', function () { clearTimeout(tmr); tmr = setTimeout(function () { renderBreakMap(); renderFork(); }, 120); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
