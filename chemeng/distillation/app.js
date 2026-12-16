/* UI for the Distillation Column Designer. Calculations live in distill-core.js. */
(function () {
  'use strict';
  const D = window.Distill;
  const $ = (id) => document.getElementById(id);
  const NS = 'http://www.w3.org/2000/svg';

  /* ---------- theme ---------- */
  const toggle = $('theme-toggle');
  const setLabel = () => toggle.querySelector('span').textContent =
    document.documentElement.classList.contains('dark') ? 'Light' : 'Dark';
  setLabel();
  toggle.addEventListener('click', () => {
    const dark = document.documentElement.classList.toggle('dark');
    localStorage.setItem('theme', dark ? 'dark' : 'light');
    setLabel();
  });
  $('year').textContent = new Date().getFullYear();

  /* ---------- formatting ---------- */
  const f = (v, d = 3) => (v === null || v === undefined || !isFinite(v)) ? '—' : v.toFixed(d);
  const sig = (v, s = 4) => !isFinite(v) ? '—' : Number(v.toPrecision(s)).toString();

  /* ---------- svg helpers ---------- */
  function el(tag, attrs = {}, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function niceTicks(lo, hi, n = 5) {
    const span = hi - lo, raw = span / n;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => span / s <= n) || 10 * mag;
    const out = [];
    for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(10));
    return out;
  }
  let clipId = 0;
  function frame(container, { w = 640, h = 520, m = { t: 14, r: 18, b: 46, l: 56 }, xd, yd, xlabel, ylabel, xfmt, yfmt }) {
    container.innerHTML = '';
    const svg = el('svg', { viewBox: `0 0 ${w} ${h}`, role: 'img' }, container);
    const pw = w - m.l - m.r, ph = h - m.t - m.b;
    const sx = (x) => m.l + (x - xd[0]) / (xd[1] - xd[0]) * pw;
    const sy = (y) => m.t + ph - (y - yd[0]) / (yd[1] - yd[0]) * ph;
    const ix = (px) => xd[0] + (px - m.l) / pw * (xd[1] - xd[0]);
    const ax = el('g', { class: 'axis' }, svg);
    for (const t of niceTicks(xd[0], xd[1], 6)) {
      el('line', { class: 'gridline', x1: sx(t), x2: sx(t), y1: m.t, y2: m.t + ph }, ax);
      const tx = el('text', { x: sx(t), y: m.t + ph + 18, 'text-anchor': 'middle' }, ax);
      tx.textContent = xfmt ? xfmt(t) : t;
    }
    for (const t of niceTicks(yd[0], yd[1], 6)) {
      el('line', { class: 'gridline', x1: m.l, x2: m.l + pw, y1: sy(t), y2: sy(t) }, ax);
      const ty = el('text', { x: m.l - 8, y: sy(t) + 4, 'text-anchor': 'end' }, ax);
      ty.textContent = yfmt ? yfmt(t) : t;
    }
    el('rect', { class: 'frame', x: m.l, y: m.t, width: pw, height: ph }, ax);
    const xl = el('text', { x: m.l + pw / 2, y: h - 6, 'text-anchor': 'middle' }, ax); xl.textContent = xlabel;
    const yl = el('text', { x: 14, y: m.t + ph / 2, 'text-anchor': 'middle', transform: `rotate(-90 14 ${m.t + ph / 2})` }, ax); yl.textContent = ylabel;
    const id = 'clip' + (++clipId);
    const defs = el('defs', {}, svg);
    el('rect', { x: m.l, y: m.t, width: pw, height: ph }, el('clipPath', { id }, defs));
    const plot = el('g', { 'clip-path': `url(#${id})` }, svg);
    const top = el('g', {}, svg);
    return { svg, plot, top, sx, sy, ix, m, pw, ph, w, h };
  }
  const path = (pts, sx, sy) => pts.map((p, i) => (i ? 'L' : 'M') + sx(p[0]).toFixed(2) + ',' + sy(p[1]).toFixed(2)).join('');
  function legend(id, items) {
    $(id).innerHTML = items.map(([c, t, dash]) =>
      `<span><i class="${dash ? 'dash' : ''}" style="border-color:var(${c})"></i><em>${t}</em></span>`).join('');
  }

  /* ---------- inputs ---------- */
  const sysSel = $('system');
  for (const [k, s] of Object.entries(D.SYSTEMS)) {
    const o = document.createElement('option'); o.value = k; o.textContent = s.label; sysSel.appendChild(o);
  }
  sysSel.value = 'benzene-toluene';

  const num = (id) => parseFloat($(id).value);
  function readInputs() {
    return {
      system: sysSel.value, alpha: num('alpha'), P: num('P'),
      xF: num('xF'), xD: num('xD'), xB: num('xB'), q: num('q'),
      refluxMode: document.querySelector('input[name=rmode]:checked').value,
      ratio: num('ratio'), R: num('R'), F: num('F') || 100,
      efficiency: Math.min(Math.max(num('eff') || 100, 1), 100) / 100,
    };
  }
  function syncVisibility() {
    const alpha = sysSel.value === 'constant-alpha';
    $('alpha-field').hidden = !alpha;
    $('p-field').hidden = alpha;
    const abs = document.querySelector('input[name=rmode]:checked').value === 'absolute';
    $('abs-wrap').hidden = !abs; $('ratio-wrap').hidden = abs;
    $('ratio-out').textContent = num('ratio').toFixed(2);
  }
  $('qpreset').addEventListener('change', (e) => {
    if (e.target.value !== 'custom') $('q').value = e.target.value;
    update();
  });
  $('q').addEventListener('input', () => {
    const v = $('q').value, match = [...$('qpreset').options].find(o => o.value === String(parseFloat(v)));
    $('qpreset').value = match ? match.value : 'custom';
  });
  $('inputs').addEventListener('input', update);
  $('inputs').addEventListener('change', update);
  document.querySelectorAll('input[name=zoom]').forEach(r => r.addEventListener('change', () => last && drawMT(last)));

  $('load-example').addEventListener('click', () => {
    // Coulson & Richardson Vol. 2, Example 11.7 (also used in the validation section)
    sysSel.value = 'benzene-toluene'; $('P').value = 100;
    $('xF').value = 0.4; $('xD').value = 0.9; $('xB').value = 0.1;
    $('q').value = 1; $('qpreset').value = '1';
    document.querySelector('input[name=rmode][value=absolute]').checked = true;
    $('R').value = 3; $('F').value = 100;
    update();
  });

  /* ---------- main update ---------- */
  let last = null;
  function update() {
    syncVisibility();
    const inp = readInputs();
    let r;
    try { r = D.design(inp); } catch (e) { r = { errors: [e.message], warnings: [] }; }
    const msgs = r.errors.map(m => `<div class="msg error">${m}</div>`)
      .concat((r.warnings || []).map(m => `<div class="msg warn">${m}</div>`));
    $('messages').innerHTML = msgs.join('');
    if (r.errors.length || !isFinite(r.Rmin)) { last = null; clearOutputs(r); return; }
    r.input = inp;
    last = r;
    renderStats(r); drawMT(r); drawSweep(r); drawTxy(r); renderTables(r);
  }
  function clearOutputs(r) {
    $('stats').innerHTML = '';
    ['mt-chart', 'sweep-chart', 'txy-chart'].forEach(id => $(id).innerHTML = '');
    ['flows', 'shortcut', 'stage-table'].forEach(id => $(id).innerHTML = '');
    if (r && r.vle && r.spec && !r.errors.length) $('messages').innerHTML += '<div class="msg error">Could not find a minimum reflux for this specification.</div>';
  }

  function renderStats(r) {
    const mt = r.mt;
    const N = mt.feasible ? f(mt.N, 1) : '∞';
    const tiles = [
      ['Theoretical stages', N, mt.feasible ? `incl. reboiler · feed on stage ${mt.feedStage ?? '—'}` : 'below minimum reflux'],
      ['Reflux ratio R', f(r.R, 2), `R/R<sub>min</sub> = ${f(r.R / r.Rmin, 2)}`],
      ['Minimum reflux', f(r.Rmin, 3), `${r.pinch.type === 'tangent' ? 'tangent pinch' : 'pinch at feed'} · Underwood ${f(r.underwood.Rmin, 3)}`],
      ['Actual trays', isFinite(r.actualTrays) ? r.actualTrays : '—', `at E<sub>O</sub> = ${Math.round(r.input.efficiency * 100)}% + reboiler`],
    ];
    $('stats').innerHTML = tiles.map(([l, v, s]) =>
      `<div class="stat"><div class="label">${l}</div><div class="value">${v}</div><div class="sub">${s}</div></div>`).join('');
  }

  /* ---------- McCabe–Thiele chart ---------- */
  function drawMT(r) {
    const { spec, vle, ops, mt } = r;
    const zoom = document.querySelector('input[name=zoom]:checked').value;
    let d = [0, 1], dy = [0, 1];
    const stg = mt.stages, ns = stg.length;
    if (zoom !== 'full' && ns > 1) {
      // Zoom on roughly the top or bottom third of the stages
      const k = Math.max(2, Math.ceil(ns * 0.35));
      const sub = zoom === 'top' ? stg.slice(0, k) : stg.slice(Math.max(0, ns - k));
      const xs = [], ys = [];
      sub.forEach(s => { xs.push(s.x); ys.push(s.y); });
      if (zoom === 'top') { xs.push(spec.xD); ys.push(spec.xD); }
      else { xs.push(spec.xB); ys.push(spec.xB, sub[sub.length - 1].x); }
      const pad = (a) => { const lo = Math.min(...a), hi = Math.max(...a), p = (hi - lo) * 0.1 || 0.01; return [Math.max(0, lo - p), Math.min(1, hi + p)]; };
      d = pad(xs); dy = pad(ys);
    }
    const span = Math.min(d[1] - d[0], dy[1] - dy[0]);
    const dp = span < 0.02 ? 4 : span < 0.2 ? 3 : 1;
    const P = frame($('mt-chart'), {
      w: 640, h: 560, xd: d, yd: dy,
      xlabel: `x, liquid mole fraction ${vle.lightName.toLowerCase()}`,
      ylabel: `y, vapour mole fraction ${vle.lightName.toLowerCase()}`,
      xfmt: t => +t.toFixed(dp), yfmt: t => +t.toFixed(dp),
    });
    const { plot, top, sx, sy } = P;
    // diagonal
    el('line', { class: 'diag', x1: sx(0), y1: sy(0), x2: sx(1), y2: sy(1) }, plot);
    // equilibrium curve, sampled within the view
    const eq = [];
    for (let i = 0; i <= 240; i++) { const x = d[0] + (d[1] - d[0]) * i / 240; eq.push([x, vle.y(x)]); }
    el('path', { class: 'eq', d: path(eq, sx, sy) }, plot);
    // operating lines and q-line
    el('line', { class: 'rect', x1: sx(ops.xi), y1: sy(ops.yi), x2: sx(spec.xD), y2: sy(spec.xD) }, plot);
    el('line', { class: 'strip', x1: sx(spec.xB), y1: sy(spec.xB), x2: sx(ops.xi), y2: sy(ops.yi) }, plot);
    el('line', { class: 'qline', x1: sx(spec.xF), y1: sy(spec.xF), x2: sx(ops.xi), y2: sy(ops.yi) }, plot);
    // minimum-reflux rectifying line (faint) to the pinch point
    if (r.pinch.touch) {
      const t = r.pinch.touch;
      el('line', { class: 'diag', x1: sx(spec.xD), y1: sy(spec.xD), x2: sx(t.x), y2: sy(t.y), style: 'stroke-dasharray:2 4' }, plot);
      el('circle', { class: 'pt', cx: sx(t.x), cy: sy(t.y), r: 4.5, fill: 'var(--s1)' }, plot);
    }
    // stages
    const st = mt.stages;
    if (st.length) {
      const pts = [[spec.xD, spec.xD]];
      st.forEach((s, i) => {
        pts.push([s.x, s.y]);
        const yNext = i + 1 < st.length ? st[i + 1].y : s.x;
        pts.push([s.x, yNext]);
      });
      el('path', { class: 'steps', d: path(pts, sx, sy) }, plot);
      const minW = st.length > 1 ? Math.abs(sx(st[0].x) - sx(st[1].x)) : 99;
      st.forEach((s, i) => {
        const x0 = i ? st[i - 1].x : spec.xD;
        const yNext = i + 1 < st.length ? st[i + 1].y : s.x;
        const tri = [[x0, s.y], [s.x, s.y], [s.x, yNext]];
        const pstr = tri.map(p => sx(p[0]).toFixed(1) + ',' + sy(p[1]).toFixed(1)).join(' ');
        const hit = el('polygon', { class: 'stage-hit', points: pstr, 'data-n': s.n }, plot);
        el('polygon', { class: 'stage-hl', points: pstr, 'data-hl': s.n }, plot);
        hit.addEventListener('mouseenter', (e) => showStage(r, s.n, e));
        hit.addEventListener('mousemove', (e) => moveTip(e));
        hit.addEventListener('mouseleave', hideStage);
        const isFeed = s.n === mt.feedStage;
        const pxW = Math.abs(sx(x0) - sx(s.x));
        if (pxW > 13 || isFeed || (minW > 13)) {
          const t = el('text', { class: 'stage-label' + (isFeed ? ' feed-label' : ''), x: sx(s.x) - 4, y: sy(s.y) - 5, 'text-anchor': 'end' }, plot);
          t.textContent = isFeed ? `${s.n} feed` : s.n;
        }
      });
    }
    // key points
    [['xB', spec.xB], ['xF', spec.xF], ['xD', spec.xD]].forEach(([name, x]) => {
      if (x < d[0] || x > d[1] || x < dy[0] || x > dy[1]) return;
      el('circle', { class: 'pt', cx: sx(x), cy: sy(x), r: 4.5, fill: 'var(--text)' }, top);
      const t = el('text', { class: 'marker-text', x: sx(x) + 7, y: sy(x) + 14 }, top);
      t.innerHTML = `x<tspan baseline-shift="sub" font-size="8">${name[1]}</tspan>`;
    });
    legend('mt-legend', [
      ['--s1', 'Equilibrium curve'], ['--s2', 'Rectifying line'], ['--s3', 'Stripping line'],
      ['--s4', 'q-line'], ['--text', 'Stages'], ['--muted', 'R<sub>min</sub> line &amp; pinch', true],
    ]);
  }

  const tip = $('tip');
  function showStage(r, n, e) {
    const s = r.mt.stages[n - 1];
    const last = n === r.mt.stages.length;
    const T = r.vle.T(s.x);
    tip.innerHTML = `<b>Stage ${n}${last ? ' (reboiler)' : ''}${n === r.mt.feedStage ? ' · feed' : ''}</b><br>` +
      `x = ${f(s.x, 4)}<br>y = ${f(s.y, 4)}` + (isFinite(T) ? `<br>T = ${f(T, 1)} °C` : '') +
      (last && r.mt.frac < 0.999 ? `<br>fraction used = ${f(r.mt.frac, 2)}` : '');
    tip.hidden = false; moveTip(e);
    document.querySelectorAll(`[data-hl="${n}"]`).forEach(x => x.classList.add('on'));
    const row = document.querySelector(`#stage-table tr[data-n="${n}"]`);
    if (row) row.classList.add('hl');
  }
  function moveTip(e) {
    const host = tip.parentElement.getBoundingClientRect();
    let x = e.clientX - host.left + 14, y = e.clientY - host.top + 14;
    if (x + 190 > host.width) x -= 210;
    tip.style.left = x + 'px'; tip.style.top = y + 'px';
  }
  function hideStage() {
    tip.hidden = true;
    document.querySelectorAll('.stage-hl.on').forEach(x => x.classList.remove('on'));
    document.querySelectorAll('#stage-table tr.hl').forEach(x => x.classList.remove('hl'));
  }

  /* ---------- Stages vs R/Rmin ---------- */
  function drawSweep(r) {
    const ratios = [];
    for (let v = 1.04; v <= 4.0001; v += 0.04) ratios.push(+v.toFixed(2));
    const data = D.sweep(r.vle, r.spec, r.Rmin, r.Nmin, r.underwood.Rmin, ratios);
    const vals = data.filter(p => p.r >= 1.12).flatMap(p => [p.N, p.NG]).filter(isFinite);
    const ymax = Math.max(...vals, r.mt.feasible ? r.mt.N : 0) * 1.1;
    const cur = r.R / r.Rmin;
    const P = frame($('sweep-chart'), {
      w: 560, h: 380, xd: [1, 4], yd: [0, ymax],
      xlabel: 'R / Rmin', ylabel: 'Theoretical stages',
      xfmt: t => t.toFixed(1), yfmt: t => t,
    });
    const { plot, top, sx, sy } = P;
    el('path', { class: 'line-mt', d: path(data.filter(p => isFinite(p.N)).map(p => [p.r, p.N]), sx, sy) }, plot);
    el('path', { class: 'line-g', d: path(data.map(p => [p.r, p.NG]), sx, sy) }, plot);
    el('line', { class: 'diag', x1: sx(1), x2: sx(4), y1: sy(r.total.N), y2: sy(r.total.N) }, plot);
    const nl = el('text', { class: 'series-label', x: sx(3.95), y: sy(r.total.N) - 6, 'text-anchor': 'end' }, plot);
    nl.textContent = `N_min = ${f(r.total.N, 1)} (total reflux)`;
    if (r.mt.feasible && cur >= 1 && cur <= 4) {
      el('circle', { class: 'pt', cx: sx(cur), cy: sy(r.mt.N), r: 6, fill: 'var(--s1)' }, top);
    }
    legend('sw-legend', [['--s1', 'McCabe–Thiele'], ['--s2', 'Gilliland correlation', true], ['--muted', 'Minimum stages', true]]);
    // crosshair + tooltip
    const ch = el('line', { class: 'crosshair', y1: P.m.t, y2: P.m.t + P.ph, visibility: 'hidden' }, top);
    const hit = el('rect', { x: P.m.l, y: P.m.t, width: P.pw, height: P.ph, fill: 'transparent' }, top);
    const host = $('sweep-chart');
    hit.addEventListener('mousemove', (e) => {
      const b = P.svg.getBoundingClientRect();
      const px = (e.clientX - b.left) * P.w / b.width;
      const xr = P.ix(px);
      const p = data.reduce((a, c) => Math.abs(c.r - xr) < Math.abs(a.r - xr) ? c : a);
      ch.setAttribute('x1', sx(p.r)); ch.setAttribute('x2', sx(p.r)); ch.setAttribute('visibility', 'visible');
      showSimpleTip(host, e, `<b>R/R<sub>min</sub> = ${p.r.toFixed(2)}</b> (R = ${f(p.R, 2)})<br>McCabe–Thiele: ${f(p.N, 1)}<br>Gilliland: ${f(p.NG, 1)}`);
    });
    hit.addEventListener('mouseleave', () => { ch.setAttribute('visibility', 'hidden'); hideSimpleTip(host); });
  }
  function showSimpleTip(host, e, html) {
    let t = host.querySelector('.tip');
    if (!t) { t = document.createElement('div'); t.className = 'tip'; host.style.position = 'relative'; host.appendChild(t); }
    t.innerHTML = html; t.hidden = false;
    const b = host.getBoundingClientRect();
    let x = e.clientX - b.left + 14; if (x + 200 > b.width) x -= 220;
    t.style.left = x + 'px'; t.style.top = (e.clientY - b.top + 14) + 'px';
  }
  function hideSimpleTip(host) { const t = host.querySelector('.tip'); if (t) t.hidden = true; }

  /* ---------- T-x-y ---------- */
  function drawTxy(r) {
    const panel = $('txy-panel');
    if (r.vle.model === 'alpha') { panel.hidden = true; return; }
    panel.hidden = false;
    const v = r.vle, bub = [], dew = [];
    for (let i = 0; i <= 160; i++) { const x = i / 160, T = v.T(x); bub.push([x, T]); dew.push([v.y(x), T]); }
    const Ts = bub.map(p => p[1]);
    const lo = Math.floor(Math.min(...Ts) - 2), hi = Math.ceil(Math.max(...Ts) + 2);
    const P = frame($('txy-chart'), {
      w: 560, h: 380, xd: [0, 1], yd: [lo, hi],
      xlabel: `x, y mole fraction ${v.lightName.toLowerCase()}`, ylabel: 'Temperature (°C)',
      xfmt: t => t.toFixed(1),
    });
    const { plot, top, sx, sy } = P;
    el('path', { class: 'bub', d: path(bub, sx, sy) }, plot);
    el('path', { class: 'dew', d: path(dew.sort((a, b) => a[0] - b[0]), sx, sy) }, plot);
    [['Top', r.spec.xD, r.temps.top], ['Feed', r.spec.xF, r.temps.feed], ['Bottom', r.spec.xB, r.temps.bottom]].forEach(([n, x, T], i) => {
      el('circle', { class: 'pt', cx: sx(x), cy: sy(T), r: 5, fill: 'var(--text)' }, top);
      const t = el('text', { class: 'marker-text', x: sx(x) + (x > 0.7 ? -8 : 8), y: sy(T) + (i === 1 ? -8 : 16), 'text-anchor': x > 0.7 ? 'end' : 'start' }, top);
      t.textContent = `${n} ${T.toFixed(1)} °C`;
    });
    if (r.azeotrope) {
      const a = r.azeotrope;
      el('circle', { class: 'pt', cx: sx(a.x), cy: sy(a.T), r: 4.5, fill: 'var(--s4)' }, top);
      const t = el('text', { class: 'marker-text', x: sx(a.x) - 8, y: sy(a.T) - 10, 'text-anchor': 'end' }, top);
      t.textContent = `azeotrope ${a.x.toFixed(3)}, ${a.T.toFixed(1)} °C`;
    }
    legend('txy-legend', [['--s1', 'Bubble point (liquid)'], ['--s2', 'Dew point (vapour)']]);
  }

  /* ---------- tables ---------- */
  function rows(list) {
    return '<tbody>' + list.map(([a, b, c]) =>
      `<tr><td>${a}</td><td class="num">${b}</td><td class="muted">${c || ''}</td></tr>`).join('') + '</tbody>';
  }
  function renderTables(r) {
    const fl = r.flows, mt = r.mt, u = 'kmol/h';
    const list = [
      ['Distillate D', f(fl.D, 2), u], ['Bottoms B', f(fl.B, 2), u],
      ['Reflux L (rectifying)', f(fl.L, 2), u], ['Vapour V (rectifying)', f(fl.V, 2), u],
      ['Liquid L′ (stripping)', f(fl.Ls, 2), u], ['Vapour V′ (boil-up)', f(fl.Vs, 2), u],
      [`Recovery of ${r.vle.lightName.toLowerCase()} in distillate`, f(fl.recovery * 100, 1), '%'],
    ];
    if (r.duties) {
      list.push(['Condenser duty Q<sub>C</sub> (approx.)', f(r.duties.Qc, 0), 'kW']);
      list.push(['Reboiler duty Q<sub>R</sub> (approx.)', f(r.duties.Qr, 0), 'kW']);
    }
    if (r.temps) {
      list.push(['Top / feed / bottom T', `${f(r.temps.top, 1)} / ${f(r.temps.feed, 1)} / ${f(r.temps.bottom, 1)}`, '°C (bubble points)']);
    }
    $('flows').innerHTML = rows(list);

    const g = r.gilliland, k = r.kirkbride;
    $('shortcut').innerHTML = rows([
      ['α top / bottom / geometric mean', `${f(r.alpha.top, 3)} / ${f(r.alpha.bottom, 3)} / ${f(r.alpha.avg, 3)}`, ''],
      ['Fenske N<sub>min</sub>', f(r.Nmin, 2), `stepped at total reflux: ${f(r.total.N, 2)}`],
      ['Underwood R<sub>min</sub>', f(r.underwood.Rmin, 3), `pinch method: ${f(r.Rmin, 3)}`],
      ['Gilliland N at this R', f(g.N, 2), `X = ${f(g.X, 3)}, Y = ${f(g.Y, 3)}`],
      ['Kirkbride feed stage', f(k.feedStage, 1), `McCabe–Thiele: ${mt.feedStage ?? '—'}`],
      ['McCabe–Thiele N', mt.feasible ? f(mt.N, 2) : '∞', 'incl. reboiler'],
    ]);

    let html = '<thead><tr><th>Stage</th><th class="num">x</th><th class="num">y</th>' +
      (r.temps ? '<th class="num">T (°C)</th>' : '') + '<th>Section</th></tr></thead><tbody>';
    mt.stages.forEach((s) => {
      const lastS = s.n === mt.stages.length;
      const sec = lastS ? 'Reboiler' : (mt.feedStage && s.n === mt.feedStage) ? 'Feed stage' :
        (mt.feedStage && s.n > mt.feedStage) ? 'Stripping' : 'Rectifying';
      html += `<tr data-n="${s.n}" class="${s.n === mt.feedStage ? 'feed' : ''}"><td>${s.n}</td><td class="num">${f(s.x, 4)}</td>` +
        `<td class="num">${f(s.y, 4)}</td>` + (r.temps ? `<td class="num">${f(r.vle.T(s.x), 1)}</td>` : '') + `<td>${sec}</td></tr>`;
    });
    $('stage-table').innerHTML = html + '</tbody>';
  }

  /* ---------- validation ---------- */
  function runValidation() {
    const cases = [];
    const check = (name, ref, got, pass) => ({ name, ref, got, pass });

    // 1. Textbook: Coulson & Richardson Vol. 2, Example 11.7 (Lewis–Sorel, benzene–toluene)
    {
      const r = D.design({ system: 'benzene-toluene', P: 100, xF: 0.4, xD: 0.9, xB: 0.1, q: 1, refluxMode: 'absolute', R: 3, F: 100 });
      const book = [0.79, 0.644, 0.492, 0.382, 0.298, 0.208, 0.120, 0.048];
      const ours = r.mt.stages.map(s => s.x);
      cases.push({
        title: 'Textbook example: benzene–toluene column',
        text: 'Coulson &amp; Richardson\'s <i>Chemical Engineering</i> Vol. 2, Example 11.7. Feed 100 kmol at its boiling point, 40 mol% benzene; distillate 90%, bottoms 10%; R = 3; 100 kN/m². The book solves it plate by plate (Lewis–Sorel) with tabulated equilibrium data, and finds 7 plates plus the reboiler, feed on the 4th plate from the top. This tool uses Antoine + Raoult\'s law instead of the book\'s data, so small differences in plate compositions are expected.',
        checks: [
          check('Distillate D (kmol)', '37.5', f(r.flows.D, 2), Math.abs(r.flows.D - 37.5) < 1e-6),
          check('Bottoms W (kmol)', '62.5', f(r.flows.B, 2), Math.abs(r.flows.B - 62.5) < 1e-6),
          check('Rectifying line', 'y = 0.75x + 0.225', `y = ${f(r.ops.rect.m, 4)}x + ${f(r.ops.rect.c, 4)}`, Math.abs(r.ops.rect.m - 0.75) < 1e-9 && Math.abs(r.ops.rect.c - 0.225) < 1e-9),
          check('Stripping line', 'y = 1.415x − 0.042', `y = ${f(r.ops.strip.m, 4)}x − ${f(-r.ops.strip.c, 4)}`, Math.abs(r.ops.strip.m - 1.4167) < 2e-3 && Math.abs(r.ops.strip.c + 0.0417) < 1e-3),
          check('Feed stage (from top)', '4', String(r.mt.feedStage), r.mt.feedStage === 4),
          check('Ideal stages incl. reboiler', '8 (7 plates + reboiler)', `${f(r.mt.N, 2)} → ${r.mt.Nint}`, Math.abs(r.mt.Nint - 8) <= 1),
        ],
        compare: { book, ours },
        note: 'Pass band for the stage count is ±1 stage. The tool\'s plate compositions run about 0.01–0.03 lower than the book\'s because ideal Raoult\'s law gives benzene–toluene a slightly higher α (2.38–2.59) than the book\'s equilibrium curve, so the bottoms spec is reached a little sooner: 6.98 stages here versus about 7.3 if the book\'s last step is counted fractionally (it rounds up to 7 plates + reboiler).',
      });
    }

    // 2. Analytical: Underwood closed form vs numerical pinch (constant α)
    {
      const spec = { xF: 0.45, xD: 0.95, xB: 0.05 };
      const checks = [];
      for (const [alpha, q] of [[2.5, 1], [1.8, 1], [4, 1], [2.5, 0.5], [2.5, 0], [2.5, 1.3]]) {
        const r = D.design({ system: 'constant-alpha', alpha, ...spec, q, refluxMode: 'ratio', ratio: 1.5 });
        const exact = q === 1 ? D.underwoodSatLiquid({ ...spec, q }, alpha) : r.underwood.Rmin;
        checks.push(check(`α = ${alpha}, q = ${q}`, f(exact, 5) + (q === 1 ? ' (closed form)' : ' (Underwood θ)'), f(r.Rmin, 5), Math.abs(r.Rmin - exact) < 1e-4));
      }
      cases.push({
        title: 'Minimum reflux: numerical pinch vs Underwood',
        text: 'For constant α, Underwood\'s equation is exact. The general pinch search (the method used for non-ideal mixtures) must reproduce it. For a saturated-liquid feed the closed form R<sub>min</sub> = [x<sub>D</sub>/x<sub>F</sub> − α(1 − x<sub>D</sub>)/(1 − x<sub>F</sub>)]/(α − 1) is used as a fully independent check. x<sub>F</sub> = 0.45, x<sub>D</sub> = 0.95, x<sub>B</sub> = 0.05.',
        checks,
      });
    }

    // 3. Analytical: Fenske vs total-reflux stepping
    {
      const checks = [];
      for (const [alpha, xD, xB] of [[2.5, 0.95, 0.05], [1.5, 0.99, 0.01], [3.2, 0.999, 0.02]]) {
        const spec = { xF: 0.5, xD, xB, q: 1 };
        const vle = D.makeVLE('constant-alpha', { alpha });
        const s = D.stepStages(vle, spec, Infinity);
        const nf = D.fenske(spec, alpha);
        // At total reflux each stage multiplies x/(1-x) by 1/α, so whole stages must match Fenske exactly.
        const xAfter = s.stages[Math.floor(nf) - 1].x;
        const exact = (() => { const r0 = xD / (1 - xD) / Math.pow(alpha, Math.floor(nf)); return r0 / (1 + r0); })();
        checks.push(check(`α = ${alpha}, x_D = ${xD}, x_B = ${xB}`, `Fenske ${f(nf, 3)}`, `stepped ${f(s.N, 3)} (whole stages ${s.Nint - 1}, x after ${Math.floor(nf)} = ${f(xAfter, 5)} vs ${f(exact, 5)})`,
          s.Nint - 1 === Math.floor(nf) && Math.abs(xAfter - exact) < 1e-9));
      }
      cases.push({
        title: 'Minimum stages: Fenske vs stepping at total reflux',
        text: 'At total reflux the operating line is y = x, so the stepped stages must land exactly on the compositions Fenske predicts after each whole stage. The fractional last stage differs slightly because McCabe–Thiele interpolates it linearly while Fenske interpolates on a log scale.',
        checks,
      });
    }

    // 4. Thermodynamic data
    {
      const lit = { benzene: 80.1, toluene: 110.6, hexane: 68.7, heptane: 98.4, methanol: 64.7, ethanol: 78.4, water: 100.0 };
      const checks = Object.entries(lit).map(([k, T]) => {
        const c = D.COMPONENTS[k], got = D.tsat(c, 101.325);
        return check(`${c.name} normal boiling point`, `${T.toFixed(1)} °C`, `${got.toFixed(2)} °C`, Math.abs(got - T) < 0.5);
      });
      const az = D.findAzeotrope(D.makeVLE('ethanol-water', { P: 101.325 }));
      checks.push(check('Ethanol–water azeotrope composition', '0.894 mol frac', f(az.x, 3), Math.abs(az.x - 0.894) < 0.03));
      checks.push(check('Ethanol–water azeotrope temperature', '78.2 °C', `${f(az.T, 2)} °C`, Math.abs(az.T - 78.2) < 0.5));
      const mw = D.findAzeotrope(D.makeVLE('methanol-water', { P: 101.325 }));
      checks.push(check('Methanol–water azeotrope', 'none', mw ? f(mw.x, 3) : 'none', !mw));
      cases.push({
        title: 'Thermodynamic model vs literature',
        text: 'Antoine constants reproduce handbook normal boiling points, and the van Laar model predicts the ethanol–water azeotrope (literature: 89.4 mol% ethanol at 78.2 °C) and correctly finds none for methanol–water. Pass bands: ±0.5 °C, ±0.03 mole fraction.',
        checks,
      });
    }

    // 5. Material balance closure across a range of designs
    {
      let worst = 0, n = 0;
      for (const system of ['benzene-toluene', 'hexane-heptane', 'methanol-water', 'ethanol-water']) {
        for (const q of [0, 0.5, 1, 1.2]) {
          const r = D.design({ system, P: 101.325, xF: 0.3, xD: 0.8, xB: 0.02, q, refluxMode: 'ratio', ratio: 1.4, F: 100 });
          const fl = r.flows;
          worst = Math.max(worst,
            Math.abs(fl.F - fl.D - fl.B), Math.abs(fl.F * 0.3 - fl.D * 0.8 - fl.B * 0.02),
            Math.abs(fl.Ls - fl.Vs - fl.B), Math.abs(r.ops.strip.m - fl.Ls / fl.Vs));
          n++;
        }
      }
      cases.push({
        title: 'Material balances',
        text: `Overall, component and stripping-section balances (F = D + B, Fx<sub>F</sub> = Dx<sub>D</sub> + Bx<sub>B</sub>, L′ = V′ + B, stripping slope = L′/V′) checked across ${n} designs covering all four mixtures and feeds from saturated vapour to subcooled liquid.`,
        checks: [check('Largest balance error', '< 1e-9', worst.toExponential(1), worst < 1e-9)],
      });
    }

    const all = cases.flatMap(c => c.checks);
    const passed = all.filter(c => c.pass).length;
    let html = `<p class="vsummary">${passed} of ${all.length} checks pass.</p>`;
    for (const c of cases) {
      html += `<div class="vcase"><h3>${c.title}</h3><p>${c.text}</p><div class="table-scroll" style="max-height:none"><table class="data"><thead><tr><th>Check</th><th>Reference</th><th>This tool</th><th></th></tr></thead><tbody>`;
      html += c.checks.map(k => `<tr><td>${k.name}</td><td class="muted">${k.ref}</td><td>${k.got}</td><td><span class="badge ${k.pass ? 'pass' : 'fail'}">${k.pass ? '✓ pass' : '✗ fail'}</span></td></tr>`).join('');
      html += '</tbody></table></div>';
      if (c.compare) {
        html += '<p style="margin-top:12px">Liquid composition leaving each stage (top down):</p><div class="table-scroll" style="max-height:none"><table class="data"><thead><tr><th>Stage</th>' +
          c.compare.book.map((_, i) => `<th class="num">${i + 1}</th>`).join('') + '</tr></thead><tbody>' +
          '<tr><td>Book</td>' + c.compare.book.map(v => `<td class="num">${v.toFixed(3)}</td>`).join('') + '</tr>' +
          '<tr><td>This tool</td>' + c.compare.book.map((_, i) => `<td class="num">${c.compare.ours[i] !== undefined ? c.compare.ours[i].toFixed(3) : '—'}</td>`).join('') + '</tr></tbody></table></div>';
      }
      if (c.note) html += `<p style="margin-top:8px">${c.note}</p>`;
      html += '</div>';
    }
    $('validation-body').innerHTML = html;
    window.__validation = { passed, total: all.length };
  }

  update();
  runValidation();
})();
