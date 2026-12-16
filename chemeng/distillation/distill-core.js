/*
 * Binary distillation design engine.
 * VLE (constant relative volatility, or modified Raoult's law with Antoine
 * vapour pressures and van Laar activity coefficients), McCabe–Thiele stepping,
 * minimum reflux (pinch and Underwood), Fenske, Gilliland (Eduljee) and Kirkbride.
 *
 * Plain JS with no dependencies. Works in the browser (window.Distill) and in
 * Node (module.exports) so the same code is unit-tested and shipped.
 *
 * Conventions: x, y are mole fractions of the LIGHT (more volatile) component.
 * Stages are counted from the top. A total condenser is assumed and the partial
 * reboiler counts as one equilibrium stage.
 */
(function (root) {
  'use strict';

  const MMHG_PER_KPA = 760 / 101.325;

  // Antoine: log10(P/mmHg) = A - B / (C + T/°C). Hvap: kJ/mol at the normal boiling point.
  const COMPONENTS = {
    benzene:  { name: 'Benzene',   A: 6.90565, B: 1211.033, C: 220.790, Hvap: 30.72 },
    toluene:  { name: 'Toluene',   A: 6.95464, B: 1344.800, C: 219.482, Hvap: 33.18 },
    hexane:   { name: 'n-Hexane',  A: 6.87601, B: 1171.170, C: 224.410, Hvap: 28.85 },
    heptane:  { name: 'n-Heptane', A: 6.89677, B: 1264.900, C: 216.544, Hvap: 31.77 },
    methanol: { name: 'Methanol',  A: 8.08097, B: 1582.271, C: 239.726, Hvap: 35.21 },
    ethanol:  { name: 'Ethanol',   A: 8.20417, B: 1642.890, C: 230.300, Hvap: 38.56 },
    water:    { name: 'Water',     A: 8.07131, B: 1730.630, C: 233.426, Hvap: 40.65 },
  };

  // van Laar constants (natural-log form) from Perry's Chemical Engineers' Handbook.
  const SYSTEMS = {
    'constant-alpha':  { label: 'Constant relative volatility (α)', model: 'alpha' },
    'benzene-toluene': { label: 'Benzene / toluene', model: 'raoult', light: 'benzene', heavy: 'toluene' },
    'hexane-heptane':  { label: 'n-Hexane / n-heptane', model: 'raoult', light: 'hexane', heavy: 'heptane' },
    'methanol-water':  { label: 'Methanol / water (van Laar)', model: 'vanlaar', light: 'methanol', heavy: 'water', A12: 0.8041, A21: 0.5619 },
    'ethanol-water':   { label: 'Ethanol / water (van Laar)', model: 'vanlaar', light: 'ethanol', heavy: 'water', A12: 1.6798, A21: 0.9227 },
  };

  function psat(comp, T) { // kPa
    return Math.pow(10, comp.A - comp.B / (comp.C + T)) / MMHG_PER_KPA;
  }
  function tsat(comp, P) { // °C
    return comp.B / (comp.A - Math.log10(P * MMHG_PER_KPA)) - comp.C;
  }

  // Illinois (modified regula falsi) root finder on a bracketing interval.
  function solve(f, a, b, tol = 1e-12, maxIt = 200) {
    let fa = f(a), fb = f(b);
    if (fa === 0) return a;
    if (fb === 0) return b;
    if (fa * fb > 0) return NaN;
    let side = 0, c = a;
    for (let i = 0; i < maxIt; i++) {
      c = (a * fb - b * fa) / (fb - fa);
      const fc = f(c);
      if (Math.abs(b - a) < tol || fc === 0) break;
      if (fc * fb > 0) { b = c; fb = fc; if (side === -1) fa /= 2; side = -1; }
      else { a = c; fa = fc; if (side === 1) fb /= 2; side = 1; }
    }
    return c;
  }

  /* ---------- VLE model ---------- */
  function makeVLE(systemKey, opts = {}) {
    const sys = SYSTEMS[systemKey];
    if (!sys) throw new Error('Unknown system ' + systemKey);

    if (sys.model === 'alpha') {
      const a = opts.alpha;
      return {
        key: systemKey, label: sys.label, model: 'alpha', ideal: true,
        lightName: 'Light key', heavyName: 'Heavy key', alpha: a,
        y: x => a * x / (1 + (a - 1) * x),
        x: y => y / (a - (a - 1) * y),
        T: () => NaN,
        alphaAt: () => a,
      };
    }

    const P = opts.P;
    const L = COMPONENTS[sys.light], H = COMPONENTS[sys.heavy];
    const gammas = (x1) => {
      if (sys.model !== 'vanlaar') return [1, 1];
      const x2 = 1 - x1, A12 = sys.A12, A21 = sys.A21;
      const d = A12 * x1 + A21 * x2;
      return [Math.exp(A12 * Math.pow(A21 * x2 / d, 2)), Math.exp(A21 * Math.pow(A12 * x1 / d, 2))];
    };
    const TbL = tsat(L, P), TbH = tsat(H, P);
    const bubble = (x1) => {
      const [g1, g2] = gammas(x1);
      const f = T => x1 * g1 * psat(L, T) + (1 - x1) * g2 * psat(H, T) - P;
      const T = solve(f, Math.min(TbL, TbH) - 80, Math.max(TbL, TbH) + 5, 1e-10);
      return { T, y: x1 * g1 * psat(L, T) / P };
    };
    const y = (x) => x <= 0 ? 0 : x >= 1 ? 1 : bubble(x).y;
    return {
      key: systemKey, label: sys.label, model: sys.model, ideal: sys.model === 'raoult',
      lightName: L.name, heavyName: H.name, P, TbL, TbH,
      hvap: (x) => x * L.Hvap + (1 - x) * H.Hvap,
      y,
      x: (yy) => yy <= 0 ? 0 : yy >= 1 ? 1 : solve(xx => y(xx) - yy, 0, 1, 1e-13),
      T: (x) => x <= 0 ? TbH : x >= 1 ? TbL : bubble(x).T,
      gammas,
      alphaAt: (x) => {
        x = Math.min(Math.max(x, 1e-9), 1 - 1e-9);
        const yy = y(x);
        return (yy / x) / ((1 - yy) / (1 - x));
      },
    };
  }

  // Minimum-boiling azeotrope (y = x) inside (0,1), if any.
  function findAzeotrope(vle) {
    let prev = null, prevX = 0;
    for (let i = 1; i < 2000; i++) {
      const x = i / 2000, d = vle.y(x) - x;
      if (prev !== null && prev * d < 0) {
        const xa = solve(z => vle.y(z) - z, prevX, x, 1e-12);
        return { x: xa, T: vle.T(xa) };
      }
      prev = d; prevX = x;
    }
    return null;
  }

  /* ---------- Operating lines ---------- */
  function intersection(R, q, xF, xD) {
    // Rectifying line y = a x + b meets q-line q x - (q-1) y = xF
    const a = R / (R + 1), b = xD / (R + 1);
    const x = (xF + (q - 1) * b) / (q - (q - 1) * a);
    return { x, y: a * x + b };
  }

  function operatingLines(spec, R) {
    const { xF, xD, xB, q } = spec;
    const P = intersection(R, q, xF, xD);
    const rect = { m: R / (R + 1), c: xD / (R + 1) };
    const sm = (P.y - xB) / (P.x - xB);
    const strip = { m: sm, c: xB - sm * xB };
    return { rect, strip, xi: P.x, yi: P.y };
  }

  /* ---------- McCabe–Thiele stepping ---------- */
  function stepStages(vle, spec, R, maxStages = 400) {
    const { xD, xB } = spec;
    const total = !isFinite(R);
    const ops = total ? null : operatingLines(spec, R);
    const stages = [];
    let y = xD, xPrev = xD, stripping = false, feedStage = null;
    for (let n = 1; n <= maxStages; n++) {
      const x = vle.x(y);
      if (!(x < xPrev - 1e-12)) return { feasible: false, reason: 'pinch', stages, feedStage };
      stages.push({ n, x, y });
      if (x <= xB) {
        const frac = (xPrev - xB) / (xPrev - x);
        return { feasible: true, stages, feedStage, N: n - 1 + frac, Nint: n, frac };
      }
      if (!total && !stripping && x < ops.xi) { stripping = true; feedStage = n; }
      if (total) y = x;
      else {
        const line = stripping ? ops.strip : ops.rect;
        y = line.m * x + line.c;
      }
      xPrev = x;
    }
    return { feasible: false, reason: 'max', stages, feedStage };
  }

  /* ---------- Minimum reflux by pinch (works for non-ideal curves) ---------- */
  function rminPinch(vle, spec) {
    const { xF, xD, xB, q } = spec;
    // q-line ∩ equilibrium curve
    const g = x => q * x - (q - 1) * vle.y(x) - xF;
    const xs = solve(g, 1e-12, 1 - 1e-12, 1e-13);
    const grid = [];
    const n = 800;
    for (let i = 0; i <= n; i++) grid.push(xB + (xD - xB) * i / n);
    if (isFinite(xs) && xs > xB && xs < xD) grid.push(xs);
    const pts = grid.map(x => ({ x, y: vle.y(x) }));
    const feasible = (R) => {
      const o = operatingLines(spec, R);
      if (!(o.xi > xB && o.xi < xD)) return false;
      if (o.yi > vle.y(o.xi) + 1e-12) return false;
      for (const p of pts) {
        const line = p.x >= o.xi ? o.rect : o.strip;
        if (line.m * p.x + line.c > p.y + 1e-12) return false;
      }
      return true;
    };
    let lo = 0, hi = 1;
    while (!feasible(hi)) { hi *= 2; if (hi > 1e6) return { Rmin: NaN, xPinch: xs }; }
    if (feasible(lo)) return { Rmin: 0, xPinch: xs };
    for (let i = 0; i < 80; i++) { const m = (lo + hi) / 2; if (feasible(m)) hi = m; else lo = m; }
    // Where the operating lines touch the equilibrium curve at R = Rmin
    const o = operatingLines(spec, hi);
    let touch = null, gap = Infinity;
    for (const p of pts) {
      const line = p.x >= o.xi ? o.rect : o.strip;
      const d = p.y - (line.m * p.x + line.c);
      if (d < gap) { gap = d; touch = p; }
    }
    const type = isFinite(xs) && Math.abs(touch.x - xs) < 2e-3 ? 'feed' : 'tangent';
    return { Rmin: hi, xPinch: xs, yPinch: isFinite(xs) ? vle.y(xs) : NaN, touch, type };
  }

  /* ---------- Shortcut methods ---------- */
  function averageAlpha(vle, spec) {
    if (vle.model === 'alpha') return { top: vle.alpha, bottom: vle.alpha, avg: vle.alpha };
    const top = vle.alphaAt(spec.xD), bottom = vle.alphaAt(spec.xB);
    return { top, bottom, avg: Math.sqrt(top * bottom) };
  }
  function fenske(spec, alpha) {
    const { xD, xB } = spec;
    return Math.log((xD / (1 - xD)) * ((1 - xB) / xB)) / Math.log(alpha);
  }
  function underwood(spec, alpha) {
    const { xF, xD, q } = spec;
    const f = th => alpha * xF / (alpha - th) + (1 - xF) / (1 - th) - (1 - q);
    const theta = solve(f, 1 + 1e-10, alpha - 1e-10, 1e-14);
    const Rmin = alpha * xD / (alpha - theta) + (1 - xD) / (1 - theta) - 1;
    return { theta, Rmin };
  }
  // Closed form for a saturated-liquid feed (q = 1), used as an independent check.
  function underwoodSatLiquid(spec, alpha) {
    const { xF, xD } = spec;
    return (xD / xF - alpha * (1 - xD) / (1 - xF)) / (alpha - 1);
  }
  // Gilliland correlation, Eduljee (1975) form. N and Nmin include the reboiler.
  function gilliland(R, Rmin, Nmin) {
    const X = (R - Rmin) / (R + 1);
    const Y = 0.75 * (1 - Math.pow(X, 0.5668));
    return { X, Y, N: (Nmin + Y) / (1 - Y) };
  }
  // Kirkbride feed location: returns stages above feed / stages below feed ratio.
  function kirkbride(spec, D, B) {
    const { xF, xD, xB } = spec;
    return Math.pow(((1 - xF) / xF) * Math.pow(xB / (1 - xD), 2) * (B / D), 0.206);
  }

  function flows(spec, R, F) {
    const { xF, xD, xB, q } = spec;
    const D = F * (xF - xB) / (xD - xB), B = F - D;
    const L = R * D, V = (R + 1) * D;
    return { F, D, B, L, V, Ls: L + q * F, Vs: V - (1 - q) * F, recovery: D * xD / (F * xF) };
  }

  function validateSpec(spec) {
    const { xF, xD, xB } = spec;
    const errs = [];
    if (!(xB > 0 && xB < 1 && xD > 0 && xD < 1 && xF > 0 && xF < 1)) errs.push('Compositions must be between 0 and 1.');
    if (!(xB < xF && xF < xD)) errs.push('Need x_B < x_F < x_D.');
    if (!isFinite(spec.q)) errs.push('Feed q must be a number.');
    return errs;
  }

  /* ---------- Full design ---------- */
  function design(input) {
    const spec = { xF: input.xF, xD: input.xD, xB: input.xB, q: input.q };
    const errors = validateSpec(spec);
    const vle = makeVLE(input.system, { alpha: input.alpha, P: input.P });
    const out = { spec, vle, errors, warnings: [] };
    if (errors.length) return out;

    const az = vle.model === 'vanlaar' ? findAzeotrope(vle) : null;
    out.azeotrope = az;
    if (az && spec.xD >= az.x) {
      errors.push(`x_D = ${spec.xD} is at or beyond the azeotrope (x = ${az.x.toFixed(3)}); it cannot be reached by ordinary distillation.`);
      return out;
    }

    const pinch = rminPinch(vle, spec);
    const alpha = averageAlpha(vle, spec);
    const uw = underwood(spec, alpha.avg);
    const Rmin = pinch.Rmin;
    const R = input.refluxMode === 'absolute' ? input.R : input.ratio * Rmin;
    const Nmin = fenske(spec, alpha.avg);
    const total = stepStages(vle, spec, Infinity);
    const mt = stepStages(vle, spec, R);
    const F = input.F || 100;
    const fl = flows(spec, R, F);
    const gl = gilliland(R, uw.Rmin, Nmin);
    const kr = kirkbride(spec, fl.D, fl.B);
    const NR = gl.N * kr / (1 + kr);

    if (!vle.ideal) out.warnings.push('Fenske, Underwood and Gilliland assume constant relative volatility, so treat them as rough checks for this non-ideal system. The McCabe–Thiele result uses the full activity-coefficient model.');
    if (vle.model !== 'alpha' && Math.max(alpha.top / alpha.bottom, alpha.bottom / alpha.top) > 1.3) out.warnings.push(`α varies from ${alpha.bottom.toFixed(2)} (bottom) to ${alpha.top.toFixed(2)} (top), so the geometric-mean α is an approximation.`);
    if (R <= Rmin) out.warnings.push('Reflux ratio is at or below the minimum: the column cannot meet the specification with any number of stages.');

    const eff = input.efficiency || 1;
    const trays = mt.feasible ? Math.ceil((mt.N - 1) / eff - 1e-9) : NaN;

    Object.assign(out, {
      R, Rmin, pinch, alpha, underwood: uw, Nmin, total, mt, flows: fl,
      gilliland: gl, kirkbride: { ratio: kr, NR, feedStage: NR + 1 },
      actualTrays: trays,
      duties: vle.hvap ? { Qc: fl.V * vle.hvap(spec.xD) / 3.6, Qr: fl.Vs * vle.hvap(spec.xB) / 3.6 } : null, // kW for kmol/h
      ops: operatingLines(spec, R),
      temps: vle.model === 'alpha' ? null : { top: vle.T(spec.xD), bottom: vle.T(spec.xB), feed: vle.T(spec.xF) },
    });
    return out;
  }

  // Theoretical stages vs R/Rmin (for the sensitivity chart).
  function sweep(vle, spec, Rmin, Nmin, RminUW, ratios) {
    return ratios.map(r => {
      const R = r * Rmin;
      const s = stepStages(vle, spec, R);
      const gl = gilliland(r * RminUW, RminUW, Nmin);
      return { r, R, N: s.feasible ? s.N : NaN, NG: gl.N };
    });
  }

  const api = {
    COMPONENTS, SYSTEMS, psat, tsat, solve, makeVLE, findAzeotrope,
    intersection, operatingLines, stepStages, rminPinch, averageAlpha,
    fenske, underwood, underwoodSatLiquid, gilliland, kirkbride, flows, design, sweep,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Distill = api;
})(typeof window !== 'undefined' ? window : globalThis);
