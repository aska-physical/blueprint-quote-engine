/*
 * blueprint-quote-engine — engineering showcase runtime.
 *
 * Two evaluators run side by side on the same vertex data:
 *   1. an exact rational engine on native BigInt (Rat = { num, den }, den > 0, gcd(num, den) = 1);
 *   2. a naive IEEE-754 binary64 parser that converts each coordinate with
 *      Number(num) / Number(den) and evaluates the same formulas unguarded.
 *
 * Nothing on the comparison panels is canned: every verdict, area, orientation
 * value, drift figure and quote is recomputed whenever the scenario, coordinate
 * frame or unit rate changes. Under Node.js the module exports the engine so CI
 * can test it directly; in a browser it mounts the interactive demo.
 */
(function () {
  'use strict';

  /* ------------------------------------------------------------------ *
   * 1. Exact rational arithmetic on BigInt
   * ------------------------------------------------------------------ */

  function absB(a) { return a < 0n ? -a : a; }

  function gcdB(a, b) {
    a = absB(a); b = absB(b);
    while (b !== 0n) { const t = a % b; a = b; b = t; }
    return a;
  }

  /** Construct a reduced rational with a positive denominator. */
  function Q(num, den) {
    let n = BigInt(num);
    let d = den === undefined ? 1n : BigInt(den);
    if (d === 0n) throw new RangeError('Rat: zero denominator');
    if (d < 0n) { n = -n; d = -d; }
    const g = gcdB(n, d);
    if (g > 1n) { n /= g; d /= g; }
    return Object.freeze({ num: n, den: d });
  }

  const ZERO = Q(0n);
  const ONE = Q(1n);

  function toQ(v) {
    if (v !== null && typeof v === 'object' && typeof v.num === 'bigint') return v;
    return Q(v);
  }

  const qAdd = (a, b) => Q(a.num * b.den + b.num * a.den, a.den * b.den);
  const qSub = (a, b) => Q(a.num * b.den - b.num * a.den, a.den * b.den);
  const qMul = (a, b) => Q(a.num * b.num, a.den * b.den);
  const qDiv = (a, b) => Q(a.num * b.den, a.den * b.num);
  const qNeg = (a) => Q(-a.num, a.den);
  const qAbs = (a) => (a.num < 0n ? qNeg(a) : a);
  const qSign = (a) => (a.num > 0n ? 1 : a.num < 0n ? -1 : 0);
  const qCmp = (a, b) => qSign(qSub(a, b));
  const qEq = (a, b) => a.num === b.num && a.den === b.den;
  const qMin = (a, b) => (qCmp(a, b) <= 0 ? a : b);
  const qMax = (a, b) => (qCmp(a, b) >= 0 ? a : b);

  /** floor() for a rational, as BigInt. */
  function qFloor(a) {
    const q = a.num / a.den;
    return (a.num < 0n && q * a.den !== a.num) ? q - 1n : q;
  }

  /** Half-up rounding toward +infinity: floor(a + 1/2) (used for non-negative integer-cent quotes). */
  function qRoundHalfUp(a) { return qFloor(qAdd(a, Q(1n, 2n))); }

  /** The naive parser's coordinate conversion: Number(num) / Number(den). */
  function qToNumber(a) { return Number(a.num) / Number(a.den); }

  /** Pure-BigInt integer floor square root via Newton iteration (arbitrary precision, no Number cast). */
  function isqrtB(n) {
    if (n < 0n) throw new RangeError('isqrt of negative');
    if (n < 2n) return n;
    let x = 1n << BigInt((n.toString(2).length + 1) >> 1);
    while (true) {
      const y = (x + n / x) >> 1n;
      if (y >= x) return x;
      x = y;
    }
  }

  /** Exact square root of a rational if it is a perfect square, else null. */
  function qSqrtExact(a) {
    if (a.num < 0n) return null;
    const rn = isqrtB(a.num), rd = isqrtB(a.den);
    return (rn * rn === a.num && rd * rd === a.den) ? Q(rn, rd) : null;
  }

  /* ---------- formatting ---------- */

  function groupDigits(s, sep) { return s.replace(/\B(?=(\d{3})+(?!\d))/g, sep || ','); }

  /** "num/den" (or "num" when den = 1). group: true (commas), false, or 'thin' (narrow spaces). */
  function qFrac(a, group) {
    const g = group === false ? (s) => s : group === 'thin' ? (s) => groupDigits(s, '\u202f') : (s) => groupDigits(s);
    const n = a.num < 0n ? '-' + g((-a.num).toString()) : g(a.num.toString());
    return a.den === 1n ? n : n + '/' + g(a.den.toString());
  }

  /** Fixed-point decimal string, rounded half away from zero at `places`. */
  function qFixed(a, places, group) {
    const p = places === undefined ? 2 : places;
    const scale = 10n ** BigInt(p);
    const n = absB(a.num) * scale;
    let q = n / a.den;
    const r = n % a.den;
    if (2n * r >= a.den) q += 1n;
    let s = q.toString().padStart(p + 1, '0');
    let ip = p > 0 ? s.slice(0, s.length - p) : s;
    const fp = p > 0 ? s.slice(-p) : '';
    if (group !== false) ip = groupDigits(ip);
    const neg = a.num < 0n && q !== 0n;
    return (neg ? '-' : '') + ip + (p > 0 ? '.' + fp : '');
  }

  /** Express a rational whose denominator divides a power of ten as "n/10^k". */
  function qPow10(a) {
    let d = a.den, k2 = 0, k5 = 0;
    while (d % 2n === 0n) { d /= 2n; k2++; }
    while (d % 5n === 0n) { d /= 5n; k5++; }
    if (d !== 1n) return null;
    const k = Math.max(k2, k5);
    if (k === 0) return null;
    const n = a.num * (10n ** BigInt(k)) / a.den;
    return { num: n, k };
  }

  const SUP = { 0: '⁰', 1: '¹', 2: '²', 3: '³', 4: '⁴', 5: '⁵', 6: '⁶', 7: '⁷', 8: '⁸', 9: '⁹' };
  const sup = (k) => String(k).split('').map((ch) => SUP[ch]).join('');

  /** "n/10ᵏ" rendering of a rational with a power-of-ten denominator, or null. */
  function pow10Str(a) { const p = qPow10(a); return p ? p.num + '/10' + sup(p.k) : null; }

  /** Rational lower approximation of sqrt(a) with `digits` decimal places. */
  function qSqrtApprox(a, digits) {
    const s = 10n ** BigInt(digits);
    return Q(isqrtB(qFloor(qMul(a, Q(s * s)))), s);
  }

  function fmtCents(c) {
    const neg = c < 0n; const v = neg ? -c : c;
    return (neg ? '-' : '') + '$' + groupDigits((v / 100n).toString()) + '.' + (v % 100n).toString().padStart(2, '0');
  }

  function fmtNum(x, places) {
    if (!Number.isFinite(x)) return String(x);
    const p = places === undefined ? 2 : places;
    const s = Math.abs(x).toFixed(p);
    const parts = s.split('.');
    const body = groupDigits(parts[0]) + (parts[1] ? '.' + parts[1] : '');
    return (x < 0 && Number(s) !== 0 ? '-' : '') + body;
  }

  function fmtDollars(x) {
    const neg = x < 0;
    return (neg ? '-' : '') + '$' + fmtNum(Math.abs(x), 2);
  }

  /* ------------------------------------------------------------------ *
   * 2. Exact planar geometry (PointQ / SegmentQ)
   * ------------------------------------------------------------------ */

  function PointQ(x, y) { return Object.freeze({ x: toQ(x), y: toQ(y) }); }
  function SegmentQ(p0, p1) { return Object.freeze({ p0, p1 }); }

  const ptAdd = (p, d) => PointQ(qAdd(p.x, d.x), qAdd(p.y, d.y));
  const ptSub = (p, d) => PointQ(qSub(p.x, d.x), qSub(p.y, d.y));
  const ptEq = (p, q) => qEq(p.x, q.x) && qEq(p.y, q.y);
  const dot = (u, v) => qAdd(qMul(u.x, v.x), qMul(u.y, v.y));
  const dist2Big = (a, b) => { const d = ptSub(b, a); return dot(d, d); };
  const lerpPt = (a, b, t) => PointQ(qAdd(a.x, qMul(t, qSub(b.x, a.x))), qAdd(a.y, qMul(t, qSub(b.y, a.y))));

  /** Exact orientation determinant (b - a) x (c - a). Positive = counter-clockwise. */
  function orient2dBig(a, b, c) {
    return qSub(qMul(qSub(b.x, a.x), qSub(c.y, a.y)), qMul(qSub(b.y, a.y), qSub(c.x, a.x)));
  }

  /** Exact twice-signed Shoelace area: sum of x_i * y_{i+1} - x_{i+1} * y_i. */
  function shoelaceTwiceAreaBig(pts) {
    let acc = ZERO;
    for (let i = 0; i < pts.length; i++) {
      const p = pts[i], q = pts[(i + 1) % pts.length];
      acc = qAdd(acc, qSub(qMul(p.x, q.y), qMul(q.x, p.y)));
    }
    return acc;
  }

  function onSegmentCollinear(a, b, p) {
    return qCmp(p.x, qMin(a.x, b.x)) >= 0 && qCmp(p.x, qMax(a.x, b.x)) <= 0 &&
           qCmp(p.y, qMin(a.y, b.y)) >= 0 && qCmp(p.y, qMax(a.y, b.y)) <= 0;
  }

  /**
   * Exact segment intersection. Returns
   *   { kind: 'proper', point, t }          interior crossing, point in Q^2
   *   { kind: 'touch', point }              an endpoint lies on the other segment
   *   { kind: 'overlap', from, to, length2 } collinear overlap of positive length
   *   { kind: 'none' }
   */
  function segmentIntersectionBig(p0, p1, q0, q1) {
    const d1 = orient2dBig(q0, q1, p0), d2 = orient2dBig(q0, q1, p1);
    const d3 = orient2dBig(p0, p1, q0), d4 = orient2dBig(p0, p1, q1);
    const s1 = qSign(d1), s2 = qSign(d2), s3 = qSign(d3), s4 = qSign(d4);
    if (s1 * s2 < 0 && s3 * s4 < 0) {
      const t = qDiv(d1, qSub(d1, d2));
      return { kind: 'proper', point: lerpPt(p0, p1, t), t };
    }
    if (s1 === 0 && s2 === 0 && s3 === 0 && s4 === 0) {
      const dir = ptSub(p1, p0);
      const L2 = dot(dir, dir);
      if (qSign(L2) === 0) return { kind: 'none' };
      const t0 = qDiv(dot(ptSub(q0, p0), dir), L2);
      const t1 = qDiv(dot(ptSub(q1, p0), dir), L2);
      const lo = qMax(ZERO, qMin(t0, t1));
      const hi = qMin(ONE, qMax(t0, t1));
      const c = qCmp(lo, hi);
      if (c < 0) {
        const span = qSub(hi, lo);
        return { kind: 'overlap', from: lerpPt(p0, p1, lo), to: lerpPt(p0, p1, hi), length2: qMul(L2, qMul(span, span)) };
      }
      if (c === 0) return { kind: 'touch', point: lerpPt(p0, p1, lo) };
      return { kind: 'none' };
    }
    if (s1 === 0 && onSegmentCollinear(q0, q1, p0)) return { kind: 'touch', point: p0 };
    if (s2 === 0 && onSegmentCollinear(q0, q1, p1)) return { kind: 'touch', point: p1 };
    if (s3 === 0 && onSegmentCollinear(p0, p1, q0)) return { kind: 'touch', point: q0 };
    if (s4 === 0 && onSegmentCollinear(p0, p1, q1)) return { kind: 'touch', point: q1 };
    return { kind: 'none' };
  }

  function ringSegments(ring) {
    return ring.map((p, i) => SegmentQ(p, ring[(i + 1) % ring.length]));
  }

  /** All non-adjacent edge contacts of a closed ring, plus adjacent collinear back-tracking. */
  function selfIntersectionsBig(ring) {
    const segs = ringSegments(ring), n = segs.length, out = [];
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        const adjacent = (j === i + 1) || (i === 0 && j === n - 1);
        const r = segmentIntersectionBig(segs[i].p0, segs[i].p1, segs[j].p0, segs[j].p1);
        if (adjacent ? r.kind === 'overlap' : r.kind !== 'none') out.push(Object.assign({ i, j }, r));
      }
    }
    return out;
  }

  /** Boundary chain continuity: seg[i].p1 must equal seg[i+1].p0 exactly (with wrap-around). */
  function chainClosureBig(segs) {
    const breaks = [];
    for (let i = 0; i < segs.length; i++) {
      const j = (i + 1) % segs.length;
      if (!ptEq(segs[i].p1, segs[j].p0)) {
        breaks.push({ i, j, from: segs[i].p1, to: segs[j].p0, gap2: dist2Big(segs[i].p1, segs[j].p0) });
      }
    }
    return { closed: breaks.length === 0, breaks };
  }

  /**
   * Wilkinson-tube pinch audit. For each vertex triple (a, b, c) the squared distance of b
   * from chord ac is orient^2 / |ac|^2. A non-zero orientation whose distance is below the
   * tube radius is a sub-tolerance pinch: rounding can silently collapse or keep the vertex.
   */
  function pinchAuditBig(pts, closed, tol) {
    const rows = [], n = pts.length, tol2 = qMul(tol, tol);
    const idx = [];
    if (closed) for (let i = 0; i < n; i++) idx.push([(i + n - 1) % n, i, (i + 1) % n]);
    else for (let i = 1; i < n - 1; i++) idx.push([i - 1, i, i + 1]);
    for (const [ia, ib, ic] of idx) {
      const a = pts[ia], b = pts[ib], c = pts[ic];
      const o = orient2dBig(a, b, c);
      const ac2 = dist2Big(a, c);
      const d2 = qSign(ac2) === 0 ? null : qDiv(qMul(o, o), ac2);
      const pinch = qSign(o) !== 0 && d2 !== null && qCmp(d2, tol2) < 0;
      rows.push({ ia, ib, ic, a, b, c, orient: o, dist2: d2, pinch, collinear: qSign(o) === 0 });
    }
    return rows;
  }

  /** Exact Sutherland–Hodgman clip of `subject` by convex counter-clockwise `clip`. */
  function clipConvexBig(subject, clip) {
    let out = subject.slice();
    for (let e = 0; e < clip.length && out.length; e++) {
      const A = clip[e], B = clip[(e + 1) % clip.length];
      const inp = out; out = [];
      for (let k = 0; k < inp.length; k++) {
        const P = inp[k], N = inp[(k + 1) % inp.length];
        const oP = orient2dBig(A, B, P), oN = orient2dBig(A, B, N);
        const sP = qSign(oP), sN = qSign(oN);
        if (sP >= 0) out.push(P);
        if ((sP > 0 && sN < 0) || (sP < 0 && sN > 0)) out.push(lerpPt(P, N, qDiv(oP, qSub(oP, oN))));
      }
      out = out.filter((p, i) => !ptEq(p, out[(i + 1) % out.length]) || out.length === 1);
    }
    return out;
  }

  function isConvexBig(ring) {
    if (ring.length < 3) return false;
    let sgn = 0;
    for (let i = 0; i < ring.length; i++) {
      const s = qSign(orient2dBig(ring[i], ring[(i + 1) % ring.length], ring[(i + 2) % ring.length]));
      if (s === 0) continue;
      if (sgn === 0) sgn = s; else if (s !== sgn) return false;
    }
    return sgn !== 0;
  }

  function ccw(ring) { return qSign(shoelaceTwiceAreaBig(ring)) < 0 ? ring.slice().reverse() : ring; }

  /** Exact overlap area of two convex rings, or null when either ring is non-convex. */
  function overlapBig(ringA, ringB) {
    if (!isConvexBig(ringA) || !isConvexBig(ringB)) return null;
    const poly = clipConvexBig(ccw(ringA), ccw(ringB));
    const twice = poly.length >= 3 ? qAbs(shoelaceTwiceAreaBig(poly)) : ZERO;
    return { polygon: poly, area: qDiv(twice, Q(2n)) };
  }

  /** Collinear duplicated boundary between two rings (positive-length overlaps only). */
  function duplicateEdgesBig(ringA, ringB) {
    const out = [];
    for (const a of ringSegments(ringA)) {
      for (const b of ringSegments(ringB)) {
        const r = segmentIntersectionBig(a.p0, a.p1, b.p0, b.p1);
        if (r.kind === 'overlap') out.push(r);
      }
    }
    return out;
  }

  /** Even–odd point-in-ring test, exact, half-open in y. */
  function pointInRingBig(p, ring) {
    let inside = false;
    for (let i = 0; i < ring.length; i++) {
      const a = ring[i], b = ring[(i + 1) % ring.length];
      if ((qCmp(a.y, p.y) > 0) !== (qCmp(b.y, p.y) > 0)) {
        const xint = qAdd(a.x, qDiv(qMul(qSub(p.y, a.y), qSub(b.x, a.x)), qSub(b.y, a.y)));
        if (qCmp(p.x, xint) < 0) inside = !inside;
      }
    }
    return inside;
  }

  /** Split a ring with exactly one proper self-crossing into its two lobes. */
  function splitAtCrossing(ring, i, j, X) {
    const lobeA = ring.slice(0, i + 1).concat([X], ring.slice(j + 1));
    const lobeB = [X].concat(ring.slice(i + 1, j + 1));
    return [lobeA, lobeB];
  }

  /* ------------------------------------------------------------------ *
   * 3. Units, rate card and exact integer-cent quoting
   * ------------------------------------------------------------------ */

  const FOOT_M = Q(3048n, 10000n);              // international foot, exact
  const SQFT_M2 = qMul(FOOT_M, FOOT_M);          // 9290304 / 100000000 m^2

  function lengthToMetres(v, unit) {
    if (unit === 'm') return v;
    if (unit === 'mm') return qDiv(v, Q(1000n));
    if (unit === 'ft') return qMul(v, FOOT_M);
    throw new RangeError('unknown length unit ' + unit);
  }

  const UNIT_FAMILY = { m2: 'metric', sqft: 'imperial' };
  const UNIT_LABEL = { m2: 'm²', sqft: 'ft²' };

  /**
   * Contractor pricing inputs. Each percentage is applied, in this order, to the running
   * subtotal above it; mobilisation is a flat amount added after tax. The contractor can edit
   * every one of them in the demo.
   */
  const MARKUP_STEPS = Object.freeze([
    { key: 'waste', label: 'Waste allowance' },
    { key: 'overhead', label: 'Overhead' },
    { key: 'profit', label: 'Profit' },
    { key: 'tax', label: 'Tax' },
  ]);
  const DEFAULT_PRICING = Object.freeze({
    waste: Q(5n), overhead: Q(10n), profit: Q(8n), tax: Q(7n), mobilisationCents: 25000n,
  });

  function pricingOf(p) {
    const o = p || {};
    const pick = (k) => (o[k] === undefined ? DEFAULT_PRICING[k] : toQ(o[k]));
    return {
      waste: pick('waste'), overhead: pick('overhead'), profit: pick('profit'), tax: pick('tax'),
      mobilisationCents: o.mobilisationCents === undefined ? DEFAULT_PRICING.mobilisationCents : BigInt(o.mobilisationCents),
    };
  }

  const pctFactor = (pct) => qAdd(ONE, qDiv(pct, Q(100n)));

  /**
   * Exact quote: rate_cents x quantity x (1 + waste) x (1 + overhead) x (1 + profit) x (1 + tax),
   * rounded half-up to an integer cent once, plus mobilisation. Defaults: 5 %, 10 %, 8 %, 7 % and
   * $250.00. Reports an exact half-cent tie.
   */
  function quoteCentsExact(qty, rateCents, pricing) {
    const pr = pricingOf(pricing);
    let x = qMul(qty, Q(rateCents));
    for (const m of MARKUP_STEPS) x = qMul(x, pctFactor(pr[m.key]));
    const line = qRoundHalfUp(x);
    return {
      preRounding: x,
      lineCents: line,
      totalCents: line + pr.mobilisationCents,
      halfCentTie: x.den === 2n,
    };
  }

  /**
   * The same exact quote written out line by line for the contractor. The engine keeps every
   * running subtotal as an exact fraction; each line shows that subtotal rounded to the cent, and
   * each line's dollar effect is the change between consecutive shown subtotals. The shown lines
   * therefore add up to the shown total exactly, and the total equals quoteCentsExact.
   */
  function priceBuildUp(qty, rateCents, pricing) {
    const pr = pricingOf(pricing);
    const base = qMul(qty, Q(rateCents));
    const baseCents = qRoundHalfUp(base);
    let run = base, shownPrev = baseCents;
    const steps = MARKUP_STEPS.map((m) => {
      const next = qMul(run, pctFactor(pr[m.key]));
      const shown = qRoundHalfUp(next);
      const step = { key: m.key, label: m.label, pct: pr[m.key], effectCents: shown - shownPrev, subtotalCents: shown, exactSubtotal: next };
      run = next; shownPrev = shown;
      return step;
    });
    return {
      qty, rateCents, base, baseCents, steps,
      lineCents: shownPrev,
      mobilisationCents: pr.mobilisationCents,
      totalCents: shownPrev + pr.mobilisationCents,
      preRounding: run,
    };
  }

  /** The naive parser's quote: unguarded float products and Math.round on dollars x 100. */
  function quoteFloat(qty, rateDollars, pricing) {
    const pr = pricingOf(pricing);
    let line = rateDollars * qty;
    for (const m of MARKUP_STEPS) line *= (100 + qToNumber(pr[m.key])) / 100;
    const lineRounded = Math.round(line * 100) / 100;
    return { line, lineRounded, total: lineRounded + Number(pr.mobilisationCents) / 100 };
  }

  /** Parse a dollar amount ("185", "185.00", "$1,250.5") exactly into integer cents. */
  function parseRateCents(str) {
    const s = String(str).trim().replace(/^\$/, '').replace(/,/g, '');
    const m = /^(\d{1,6})(?:\.(\d{0,2}))?$/.exec(s);
    if (!m) return null;
    const cents = BigInt(m[1]) * 100n + BigInt((m[2] || '').padEnd(2, '0'));
    return cents > 0n ? cents : null;
  }

  /** Parse a dollar amount that may be zero ("0", "250", "1,250.50") into integer cents. */
  function parseMoneyCents(str) {
    const s = String(str).trim().replace(/^\$/, '').replace(/,/g, '');
    const m = /^(\d{1,6})(?:\.(\d{0,2}))?$/.exec(s);
    if (!m) return null;
    return BigInt(m[1]) * 100n + BigInt((m[2] || '').padEnd(2, '0'));
  }

  /** Parse a percentage from 0 to 100 with at most two decimals ("7", "7.5", "12.25 %") as an exact rational. */
  function parsePercent(str) {
    const s = String(str).trim().replace(/\s*%$/, '');
    const m = /^(\d{1,3})(?:\.(\d{0,2}))?$/.exec(s);
    if (!m) return null;
    const hundredths = BigInt(m[1]) * 100n + BigInt((m[2] || '').padEnd(2, '0'));
    return hundredths <= 10000n ? Q(hundredths, 100n) : null;
  }

  function rateCard(rateCentsM2) {
    return {
      'CONC-SLAB-M2': { unit: 'm2', rateCents: rateCentsM2, label: 'Concrete slab / flooring' },
      'CONC-SLAB-SQFT': { unit: 'sqft', rateCents: 1725n, label: 'Concrete slab, imperial SKU' },
    };
  }

  /* ------------------------------------------------------------------ *
   * 4. Scenarios (local coordinates; the survey offset is added exactly)
   * ------------------------------------------------------------------ */

  const P = PointQ;
  const E8 = Q(1n, 100000000n);
  const FRAMES = Object.freeze({
    local: { id: 'local', label: 'Local Origin (0, 0)', offset: P(0, 0) },
    utm: { id: 'utm', label: 'UTM Survey (500,000,000, 400,000,000)', offset: P(500000000, 400000000) },
  });

  const HAZARD_CLASSES = Object.freeze([
    'SCALE_DIM_CONFLICT',
    'WILKINSON_UNCLOSED_GAP',
    'OVERLAPPING_TAKEOFF_REGION',
    'AMBIGUOUS_LABEL_ATTACHMENT',
    'UNPRICED_ELEMENT',
    'UNIT_OR_ROUNDING_BOUNDARY',
  ]);

  const TOL = Object.freeze({
    scaleRelTol: Q(1n, 200n),     // 0.5 %
    pinchTol: Q(1n, 100n),        // 0.01 m Wilkinson tube radius
    gapTol: Q(1n, 100n),          // gaps below 0.01 m are snap-ambiguous
  });

  const SCENARIOS = Object.freeze([
    {
      id: 's1', index: 1, title: 'Clean UTM survey footprint', tab: 'Clean UTM footprint',
      plainTitle: 'Clean L-shaped slab',
      plainBrief: 'An L-shaped concrete slab with nothing wrong with the drawing. Every check passes, so it gets a price you can send.',
      questions: [],
      expect: ['CERTIFIED'], defaultFrame: 'utm', sku: 'CONC-SLAB-M2',
      unitLabel: 'm', scaleBar: { du: Q(1n), metres: Q(1n) }, callouts: [], chains: [],
      regions: [{ id: 'S-1', name: 'Slab S-1', tag: P(5, 6),
        ring: [P(0, 0), P(18, 0), P(18, 10), P(11, 10), P(11, 16), P(0, 16)] }],
      brief: 'Orthogonal L-shaped concrete slab, 18 × 10 + 11 × 6 = 246.00 m² (exact 2A = 492). ' +
        'Survey offsets push each Shoelace product xᵢ·yᵢ₊₁ to about 2 × 10¹⁷, more than 22 × 2⁵³.',
    },
    {
      id: 's2', index: 2, title: 'Near-collinear sliver at UTM (5e8, 4e8)', tab: 'Near-collinear sliver',
      plainTitle: 'A line that almost bends',
      plainBrief: 'A thin parapet slab, plus a coping line drawn through three points. The middle point sits about 5 millionths of a millimetre off a straight line. That is far too small to draw on purpose, but the drawing does not say whether the line is straight or bent.',
      questions: ['Is the coping one straight line, or does it really bend at the middle point?'],
      expect: ['WILKINSON_UNCLOSED_GAP'], defaultFrame: 'utm', sku: 'CONC-SLAB-M2',
      unitLabel: 'm', scaleBar: { du: Q(1n), metres: Q(1n) }, callouts: [],
      regions: [{ id: 'PP-1', name: 'Parapet sliver', tag: P(12, 1),
        ring: [P(0, 0), P(12, 0), P(24, qAdd(ONE, E8)), P(12, 2)] }],
      chains: [{ id: 'C-1', name: 'Coping triad', pts: [P(0, 0), P(18, 1), P(36, qAdd(Q(2n), E8))] }],
      brief: 'Tapered parapet sliver plus the coping triad (0, 0) → (18, 1) → (36, 2 + 1/10⁸). ' +
        'The middle vertex sits about 5 × 10⁻⁹ m off its chord: inside the 0.01 m Wilkinson tube, yet not collinear.',
    },
    {
      id: 's3', index: 3, title: 'Self-intersecting boundary', tab: 'Self-intersecting bowtie',
      plainTitle: 'An outline that crosses itself',
      plainBrief: 'The slab outline crosses over itself like a bow tie. The drawing could mean two slabs that touch at one point, or one slab with two corners joined in the wrong order. Those give very different areas.',
      questions: ['Is this two separate slabs that touch at one point, or one slab with two corners joined in the wrong order?'],
      expect: ['OVERLAPPING_TAKEOFF_REGION'], defaultFrame: 'local', sku: 'CONC-SLAB-M2',
      unitLabel: 'm', scaleBar: { du: Q(1n), metres: Q(1n) }, callouts: [], chains: [],
      regions: [{ id: 'S-3', name: 'Bowtie slab', tag: P(9, 2),
        ring: [P(0, 0), P(20, 0), P(4, 12), P(20, 12)] }],
      brief: 'Asymmetric bowtie: edges (20, 0) → (4, 12) and (20, 12) → (0, 0) cross. ' +
        'The signed Shoelace sum is non-zero (2A = +48) because the two lobes cancel only partly.',
    },
    {
      id: 's4', index: 4, title: 'Unclosed wall loop', tab: 'Unclosed wall loop',
      plainTitle: 'An outline with a 2 mm gap',
      plainBrief: 'Four walls that should form a closed rectangle, but the last wall stops 2 mm short of the first corner. It could be a drawing slip or a real opening.',
      questions: ['Does the outline close at the bottom-left corner, or is the 2 mm gap a real opening?'],
      expect: ['WILKINSON_UNCLOSED_GAP'], defaultFrame: 'local', sku: 'CONC-SLAB-M2',
      unitLabel: 'm', scaleBar: { du: Q(1n), metres: Q(1n) }, callouts: [], chains: [],
      regions: [{ id: 'S-4', name: 'Slab S-4', tag: P(8, 5),
        segments: [
          SegmentQ(P(0, 0), P(16, 0)),
          SegmentQ(P(16, 0), P(16, 10)),
          SegmentQ(P(16, 10), P(0, 10)),
          SegmentQ(P(0, 10), P(0, Q(1n, 500n))),
        ] }],
      brief: 'Four wall segments that stop 2 mm (1/500 m) short of the origin. ' +
        'Exact chain continuity requires seg[i].p1 = seg[i+1].p0, including the wrap-around.',
    },
    {
      id: 's5', index: 5, title: 'Duplicate / overlapping segment', tab: 'Overlapping zones',
      plainTitle: 'Two zones that overlap',
      plainBrief: 'Zone A and Zone B both include the same 4 m × 10 m strip. Adding the two zones as drawn would charge the customer for that strip twice.',
      questions: ['Zone A and Zone B both include the same 4 m × 10 m strip. Which zone does it belong to?'],
      expect: ['OVERLAPPING_TAKEOFF_REGION'], defaultFrame: 'local', sku: 'CONC-SLAB-M2',
      unitLabel: 'm', scaleBar: { du: Q(1n), metres: Q(1n) }, callouts: [], chains: [],
      regions: [
        { id: 'A', name: 'Zone A', tag: P(5, 5), ring: [P(0, 0), P(14, 0), P(14, 10), P(0, 10)] },
        { id: 'B', name: 'Zone B', tag: P(18, 5), ring: [P(10, 0), P(22, 0), P(22, 10), P(10, 10)] },
      ],
      brief: 'Zone A [0, 14] × [0, 10] = 140 m² and Zone B [10, 22] × [0, 10] = 120 m² share a ' +
        '4 m × 10 m strip and duplicate collinear boundary on y = 0 and y = 10.',
    },
    {
      id: 's6', index: 6, title: 'Unit / scale mismatch', tab: 'Unit / scale mismatch',
      plainTitle: 'Scale and units disagree',
      plainBrief: 'Two problems at once. The scale bar makes the top wall 10 m long, but the size printed on the drawing says 35 ft (10.668 m). And the price list charges this item per square foot, while the drawing is in metres.',
      questions: ['The scale bar makes the top wall 10 m long, but the printed size says 35 ft (10.668 m). Which one is right?',
        'This item is priced per square foot, but the drawing is in metres. Do you confirm converting the area to square feet (1 ft² = 0.09290304 m², exactly)?'],
      expect: ['SCALE_DIM_CONFLICT', 'UNIT_OR_ROUNDING_BOUNDARY'], defaultFrame: 'local', sku: 'CONC-SLAB-SQFT',
      unitLabel: 'du', scaleBar: { du: Q(10n), metres: Q(10n) }, chains: [],
      callouts: [{ region: 0, edge: 2, value: Q(35n), unit: 'ft', text: '35\'-0"' }],
      regions: [{ id: 'S-6', name: 'Slab bay S-6', tag: P(5, 4),
        ring: [P(0, 0), P(10, 0), P(10, 8), P(0, 8)] }],
      brief: 'A 10 du × 8 du bay. The scale bar says 10 du = 10 m; the printed callout says the 10 du wall is 35 ft. ' +
        'The polygon is metric but its SKU is priced per ft².',
    },
  ]);

  function scenarioById(id) {
    const s = SCENARIOS.find((x) => x.id === id);
    if (!s) throw new RangeError('unknown scenario ' + id);
    return s;
  }

  /* ------------------------------------------------------------------ *
   * 5. Exact audit (fail-closed) and naive binary64 evaluation
   * ------------------------------------------------------------------ */

  function shiftRegion(r, d) {
    const segments = r.segments
      ? r.segments.map((s) => SegmentQ(ptAdd(s.p0, d), ptAdd(s.p1, d)))
      : ringSegments(r.ring.map((p) => ptAdd(p, d)));
    return { id: r.id, name: r.name, tag: ptAdd(r.tag, d), segments, vertices: segments.map((s) => s.p0) };
  }

  /** Largest |x_i * y_{i+1}| or |x_{i+1} * y_i| Shoelace product, exact. */
  function maxShoelaceProduct(pts) {
    let best = ZERO;
    for (let i = 0; i < pts.length; i++) {
      const p = pts[i], q = pts[(i + 1) % pts.length];
      for (const v of [qAbs(qMul(p.x, q.y)), qAbs(qMul(q.x, p.y))]) if (qCmp(v, best) > 0) best = v;
    }
    return best;
  }

  function runExact(scn, frame, card, pricing) {
    const d = FRAMES[frame].offset;
    const regions = scn.regions.map((r) => shiftRegion(r, d));
    const chains = scn.chains.map((c) => ({ id: c.id, name: c.name, pts: c.pts.map((p) => ptAdd(p, d)) }));
    const hazards = [];
    const add = (cls, detail, extra) => hazards.push(Object.assign({ cls, detail }, extra || {}));
    const scale = qDiv(scn.scaleBar.metres, scn.scaleBar.du);   // metres per drawing unit
    const scale2 = qMul(scale, scale);

    const regionResults = regions.map((r) => {
      const closure = chainClosureBig(r.segments);
      const pts = r.vertices;
      const openPts = closure.closed ? pts : pts.concat([r.segments[r.segments.length - 1].p1]);
      const pinches = pinchAuditBig(closure.closed ? pts : openPts, closure.closed, TOL.pinchTol);
      const crossings = closure.closed ? selfIntersectionsBig(pts) : [];
      const twiceArea = shoelaceTwiceAreaBig(pts);
      return { region: r, closure, pinches, crossings, twiceArea, maxProduct: maxShoelaceProduct(pts) };
    });

    // Stage 1a: WILKINSON_UNCLOSED_GAP — chain closure and tube pinches.
    for (const rr of regionResults) {
      for (const b of rr.closure.breaks) {
        const sub = qCmp(b.gap2, qMul(TOL.gapTol, TOL.gapTol)) < 0;
        add('WILKINSON_UNCLOSED_GAP',
          `${rr.region.name}: seg[${b.i}].p1 ≠ seg[${b.j}].p0; squared gap ${qFrac(b.gap2)} m²` +
          (sub ? ' (below the 0.01 m snap tolerance, so rounding would silently close it)' : ''),
          { kind: 'gap', region: rr.region.id, break: b,
            question: `Is the corner of ${rr.region.name} at seg[${b.j}].p0 closed, or is there a deliberate opening between ` +
              `${ptStr(b.from)} and ${ptStr(b.to)}?` });
      }
      for (const pr of rr.pinches.filter((x) => x.pinch)) {
        add('WILKINSON_UNCLOSED_GAP', `${rr.region.name}: vertex ${pr.ib} is a sub-tolerance pinch (orient2d = ${qFrac(pr.orient)})`,
          { kind: 'pinch', region: rr.region.id, row: pr });
      }
    }
    const chainResults = chains.map((c) => ({ chain: c, pinches: pinchAuditBig(c.pts, false, TOL.pinchTol) }));
    for (const cr of chainResults) {
      for (const pr of cr.pinches.filter((x) => x.pinch)) {
        const p10 = pow10Str(pr.orient);
        const distNm = qMul(qDiv(qAbs(pr.orient), qSqrtApprox(dist2Big(pr.a, pr.c), 12)), Q(10n ** 9n));
        add('WILKINSON_UNCLOSED_GAP',
          `${cr.chain.name}: orient2d(a, b, c) = ${qFrac(pr.orient)}${p10 ? ' = ' + p10 : ''} ≠ 0, ` +
          `yet b lies ≈ ${qFixed(distNm, 2)} × 10⁻⁹ m from chord ac, inside the 0.01 m tube`,
          { kind: 'pinch', chain: cr.chain.id, row: pr,
            question: `Is the ${cr.chain.name.toLowerCase()} one straight run (merge vertex b) or a genuine kink at ${ptStr(pr.b)}?` });
      }
    }

    // Stage 1b: OVERLAPPING_TAKEOFF_REGION — self-intersection, zero area, overlaps, duplicate edges.
    for (const rr of regionResults) {
      for (const c of rr.crossings) {
        add('OVERLAPPING_TAKEOFF_REGION',
          `${rr.region.name}: edge ${c.i} crosses edge ${c.j}` + (c.point ? ` at exact point ${ptStr(c.point)}` : ''),
          { kind: 'crossing', region: rr.region.id, crossing: c,
            question: `Should ${rr.region.name} be two separate slabs meeting at ${c.point ? ptStr(c.point) : 'the crossing'}, or is the vertex order wrong?` });
      }
      if (rr.closure.closed && qSign(rr.twiceArea) === 0) {
        add('OVERLAPPING_TAKEOFF_REGION', `${rr.region.name}: zero signed area loop`, { kind: 'zero-area', region: rr.region.id });
      }
    }
    const overlaps = [], duplicates = [];
    for (let i = 0; i < regionResults.length; i++) {
      for (let j = i + 1; j < regionResults.length; j++) {
        const A = regionResults[i], B = regionResults[j];
        const ov = overlapBig(A.region.vertices, B.region.vertices);
        if (ov === null) {
          add('OVERLAPPING_TAKEOFF_REGION', `${A.region.name} / ${B.region.name}: non-convex pair, overlap not certifiable`, { kind: 'overlap-unknown' });
        } else if (qSign(ov.area) > 0) {
          overlaps.push({ a: A.region.id, b: B.region.id, area: ov.area, polygon: ov.polygon });
          add('OVERLAPPING_TAKEOFF_REGION',
            `${A.region.name} ∩ ${B.region.name}: ${qFrac(qMul(ov.area, scale2))} m² billed twice`,
            { kind: 'overlap', area: ov.area,
              question: `Which zone owns the shared ${qFixed(qMul(ov.area, scale2), 2)} m² strip: ${A.region.name} or ${B.region.name}?` });
        }
        for (const dup of duplicateEdgesBig(A.region.vertices, B.region.vertices)) {
          duplicates.push(dup);
          add('OVERLAPPING_TAKEOFF_REGION',
            `Duplicated collinear boundary ${ptStr(dup.from)} → ${ptStr(dup.to)} (length² ${qFrac(dup.length2)} m²)`,
            { kind: 'duplicate', dup });
        }
      }
    }

    // Stage 1c: AMBIGUOUS_LABEL_ATTACHMENT — each tag must sit inside exactly its own region.
    for (const rr of regionResults) {
      if (!rr.closure.closed) continue;
      const hits = regionResults.filter((o) => o.closure.closed && pointInRingBig(rr.region.tag, o.region.vertices));
      if (hits.length !== 1 || hits[0] !== rr) {
        add('AMBIGUOUS_LABEL_ATTACHMENT', `${rr.region.name}: tag attaches to ${hits.length} regions`, { kind: 'label' });
      }
    }

    // Stage 1d: SCALE_DIM_CONFLICT — printed callouts against vector length x scale.
    const scaleChecks = [];
    for (const c of scn.callouts) {
      const rr = regionResults[c.region];
      const seg = rr.region.segments[c.edge];
      const len2m = qMul(dist2Big(seg.p0, seg.p1), scale2);
      const calloutM = lengthToMetres(c.value, c.unit);
      const c2 = qMul(calloutM, calloutM);
      const hi = qMul(len2m, qMul(qAdd(ONE, TOL.scaleRelTol), qAdd(ONE, TOL.scaleRelTol)));
      const lo = qMul(len2m, qMul(qSub(ONE, TOL.scaleRelTol), qSub(ONE, TOL.scaleRelTol)));
      const conflict = qCmp(c2, hi) > 0 || qCmp(c2, lo) < 0;
      const lenM = qSqrtExact(len2m);
      const rel = lenM ? qDiv(qAbs(qSub(calloutM, lenM)), lenM) : null;
      const check = { callout: c, lengthM: lenM, calloutM, rel, conflict, segment: seg };
      scaleChecks.push(check);
      if (conflict) {
        const p10 = rel ? pow10Str(rel) : null;
        add('SCALE_DIM_CONFLICT',
          `Callout ${c.text} = ${c.value.num} ft × 3048/10000 = ${qFrac(calloutM)} m, but edge ${c.edge} measures ` +
          `${lenM ? qFrac(lenM) : '√' + qFrac(len2m)} m by the scale bar; relative conflict ${rel ? qFrac(rel) : '—'}` +
          (p10 ? ` = ${p10} = ${qFixed(qMul(rel, Q(100n)), 2)} %` : '') + ' > 0.5 %',
          { kind: 'scale', check,
            question: `Which governs edge ${c.edge}: the scale bar (${lenM ? qFixed(lenM, 3) : '?'} m) or the printed ${c.text} callout (${qFixed(calloutM, 3)} m)?` });
      }
    }

    // Stage 1e: UNPRICED_ELEMENT and UNIT_OR_ROUNDING_BOUNDARY — rate-card resolution.
    const sku = card[scn.sku];
    if (!sku) add('UNPRICED_ELEMENT', `SKU ${scn.sku} is missing from the active rate card`, { kind: 'unpriced' });
    if (sku && UNIT_FAMILY[sku.unit] !== 'metric') {
      add('UNIT_OR_ROUNDING_BOUNDARY',
        `Polygon quantity is in m² (metric sheet) but SKU ${scn.sku} is priced per ${UNIT_LABEL[sku.unit]}; ` +
        `1 ft² = ${qFrac(SQFT_M2)} m² — no implicit conversion is allowed`,
        { kind: 'unit', question: `Re-price ${scn.sku} per m², or confirm an explicit m² → ft² conversion for this line item?` });
    }

    // Quantities.
    const netTwice = regionResults.reduce((acc, rr) => qAdd(acc, rr.twiceArea), ZERO);
    const areaM2 = qMul(qDiv(qAbs(netTwice), Q(2n)), scale2);

    // Exact reference quantity (used only for the drift readout; never released on HOLD):
    // lobe-resolved areas minus pairwise overlaps, converted into the SKU's unit.
    let refM2 = ZERO, lobes = null, refResolvable = true;
    for (const rr of regionResults) {
      const proper = rr.crossings.filter((c) => c.kind === 'proper');
      if (proper.length === 1) {
        const c = proper[0];
        lobes = splitAtCrossing(rr.region.vertices, c.i, c.j, c.point).map((l) => qDiv(qAbs(shoelaceTwiceAreaBig(l)), Q(2n)));
        refM2 = qAdd(refM2, qAdd(lobes[0], lobes[1]));
      } else if (proper.length > 1) {
        refResolvable = false;
      } else {
        refM2 = qAdd(refM2, qDiv(qAbs(rr.twiceArea), Q(2n)));
      }
    }
    for (const ov of overlaps) refM2 = qSub(refM2, ov.area);
    refM2 = qMul(refM2, scale2);
    const refQty = sku && sku.unit === 'sqft' ? qDiv(refM2, SQFT_M2) : refM2;

    // Stage 2: Newton–Kantorovich gate. Every primitive in these sheets is a straight segment, so the
    // Newton map is exact after one step: beta * eta * L = 0, h = 0 <= 1/2.
    const stage2 = { primitives: regions.reduce((n, r) => n + r.segments.length, 0) + chains.reduce((n, c) => n + c.pts.length - 1, 0),
      curved: 0, h: ZERO, pass: true };

    // Stage 3: monotone interval pricing and the tolerance gate.
    const policy = scn.roundingPolicy || 'HALF_UP';
    const stage1Pass = hazards.length === 0;
    let quote = null, stage3 = null;
    if (stage1Pass && sku) {
      const qLo = quoteCentsExact(areaM2, sku.rateCents, pricing);
      const qHi = quoteCentsExact(areaM2, sku.rateCents, pricing);   // interval [A, A]: no curved spread
      const spread = qAbs(qSub(qHi.preRounding, qLo.preRounding));
      stage3 = { qMin: qLo, qMax: qHi, spreadCents: spread, sameCent: qLo.lineCents === qHi.lineCents, halfCentTie: qLo.halfCentTie };
      if (qLo.halfCentTie && policy === 'UNSPECIFIED') {
        add('UNIT_OR_ROUNDING_BOUNDARY', 'Exact half-cent tie under UNSPECIFIED rounding policy', { kind: 'tie' });
      } else if (qCmp(spread, Q(1n)) <= 0 && stage3.sameCent) {
        quote = qLo;
      }
    }
    const refQuote = sku && refResolvable ? quoteCentsExact(refQty, sku.rateCents, pricing) : null;
    const classes = Array.from(new Set(hazards.map((h) => h.cls)));

    return {
      verdict: hazards.length === 0 && quote ? 'CERTIFIED' : 'HOLD',
      classes, hazards, regions: regionResults, chains: chainResults, overlaps, duplicates, scaleChecks,
      scale, twiceArea: netTwice, areaM2, lobes, refQty, refM2, refQuote, quote, stage2, stage3, sku,
      skuUnit: sku ? sku.unit : 'm2', frame, offset: d,
    };
  }

  function ptStr(p) { return '(' + qFrac(p.x, 'thin') + ', ' + qFrac(p.y, 'thin') + ')'; }

  /* ---------- naive binary64 parser ---------- */

  const toF = (p) => [qToNumber(p.x), qToNumber(p.y)];

  /** Unguarded binary64 Shoelace with implicit loop closure: acc += x0 * y1 - x1 * y0. */
  function shoelaceTwiceAreaF(pts) {
    let acc = 0;
    for (let i = 0; i < pts.length; i++) {
      const [x0, y0] = pts[i], [x1, y1] = pts[(i + 1) % pts.length];
      acc += x0 * y1 - x1 * y0;
    }
    return acc;
  }

  /** Unguarded binary64 orientation. */
  function orient2dF(a, b, c) {
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  }

  function runFloat(scn, frame, card, pricing) {
    const d = FRAMES[frame].offset;
    const regions = scn.regions.map((r) => shiftRegion(r, d));
    const scale = qToNumber(scn.scaleBar.metres) / qToNumber(scn.scaleBar.du);
    let qty = 0, twice = 0;
    const perRegion = regions.map((r) => {
      const ptsF = r.vertices.map(toF);            // takes seg.p0 only: the loop is closed implicitly
      const t = shoelaceTwiceAreaF(ptsF);
      const area = Math.abs(t) / 2 * scale * scale;
      qty += area; twice += t;
      return { id: r.id, twice: t, area };
    });
    const sku = card[scn.sku] || { rateCents: 0n, unit: 'm2' };
    const rateDollars = Number(sku.rateCents) / 100;   // unit family never checked
    return { qty, twice, perRegion, rateDollars, quote: quoteFloat(qty, rateDollars, pricing), verdict: 'QUOTED' };
  }

  /** Orientation rows: exact BigInt value against binary64 at every audited vertex triple. */
  function orientRows(exact) {
    const rows = [];
    const push = (label, pr) => {
      const f = orient2dF(toF(pr.a), toF(pr.b), toF(pr.c));
      const se = qSign(pr.orient), sf = Math.sign(f);
      rows.push({ label, exact: pr.orient, float: f, exactSign: se, floatSign: sf, flip: se !== sf, pinch: pr.pinch });
    };
    for (const cr of exact.chains) cr.pinches.forEach((pr) => push(`${cr.chain.id} · b = v${pr.ib}`, pr));
    for (const rr of exact.regions) rr.pinches.forEach((pr) => push(`${rr.region.id} · v${pr.ib}`, pr));
    return rows;
  }

  /* ---------- readings: the quantity under each answer to the hold question ---------- */

  const halfAbs = (twice) => qDiv(qAbs(twice), Q(2n));
  const m2s = (q) => qFixed(q, 2);

  /** Reverse the vertices between two crossing edges (the usual fix for corners joined out of order). */
  function uncrossRing(ring, i, j) {
    return ring.slice(0, i + 1).concat(ring.slice(i + 1, j + 1).reverse(), ring.slice(j + 1));
  }

  /**
   * Each reading is one possible answer to the scenario's question, with the area it implies in m²
   * (null when that answer leaves nothing to measure) and a plain account of where the area comes from.
   * A certified sheet has one reading: the drawing as drawn.
   */
  function readingsFor(scn, ex) {
    const k2 = qMul(ex.scale, ex.scale);
    switch (scn.id) {
      case 's1': return [{ id: 'drawn', label: 'As drawn', qtyM2: ex.areaM2,
        how: 'Split the L into two rectangles: 18 m × 10 m = 180 m², and 11 m × 6 m = 66 m². 180 + 66 = 246 m².' }];
      case 's2': {
        const how = 'Cut the parapet outline down the middle into two triangles. Each is 12 m long and 2 m wide: ' +
          '12 × 2 ÷ 2 = 12 m². 12 + 12 = 24 m². The bend question is about the coping line, not this outline, so the area is the same either way.';
        return [
          { id: 'straight', label: 'Coping is one straight line', qtyM2: ex.areaM2, how },
          { id: 'bend', label: 'Coping really bends at the middle point', qtyM2: ex.areaM2, how },
        ];
      }
      case 's3': {
        const rr = ex.regions[0];
        const c = rr.crossings.find((x) => x.kind === 'proper');
        const two = qMul(qAdd(ex.lobes[0], ex.lobes[1]), k2);
        const fixed = qMul(halfAbs(shoelaceTwiceAreaBig(uncrossRing(rr.region.vertices, c.i, c.j))), k2);
        return [
          { id: 'two', label: 'Two slabs that touch at one point', qtyM2: two,
            how: `The lines cross partway across. That makes two triangles: 20 m × 6⅔ m ÷ 2 = ${m2s(qMul(ex.lobes[0], k2))} m², ` +
              `and 16 m × 5⅓ m ÷ 2 = ${m2s(qMul(ex.lobes[1], k2))} m². Total ${m2s(two)} m².` },
          { id: 'order', label: 'Two corners joined in the wrong order', qtyM2: fixed,
            how: `Swap the last two corners and the outline becomes a four-sided shape with parallel sides of 20 m and 16 m, 12 m apart: ` +
              `(20 + 16) ÷ 2 × 12 = ${m2s(fixed)} m².` },
        ];
      }
      case 's4': {
        const closed = qMul(halfAbs(ex.regions[0].twiceArea), k2);
        return [
          { id: 'closed', label: 'Corner is closed (the gap is a drawing slip)', qtyM2: closed,
            how: `Close the corner and the outline is a 16 m × 10 m rectangle: ${m2s(closed)} m².` },
          { id: 'open', label: 'The gap is a real opening', qtyM2: null,
            how: 'An outline with an opening does not enclose an area, so there is no slab area to price until the drawing is fixed.' },
        ];
      }
      case 's5': {
        const [A, B] = ex.regions.map((rr) => qMul(halfAbs(rr.twiceArea), k2));
        const ov = qMul(ex.overlaps[0].area, k2);
        const total = qSub(qAdd(A, B), ov);
        return [
          { id: 'a', label: 'The strip belongs to Zone A', qtyM2: total,
            how: `Zone A keeps all ${m2s(A)} m². Zone B loses the ${m2s(ov)} m² strip: ${m2s(B)} − ${m2s(ov)} = ${m2s(qSub(B, ov))} m². Total ${m2s(total)} m².` },
          { id: 'b', label: 'The strip belongs to Zone B', qtyM2: total,
            how: `Zone B keeps all ${m2s(B)} m². Zone A loses the ${m2s(ov)} m² strip: ${m2s(A)} − ${m2s(ov)} = ${m2s(qSub(A, ov))} m². Total ${m2s(total)} m².` },
        ];
      }
      case 's6': {
        const chk = ex.scaleChecks[0];
        const k = qDiv(chk.calloutM, chk.lengthM);
        const printed = qMul(ex.areaM2, qMul(k, k));
        return [
          { id: 'bar', label: 'The scale bar is right', qtyM2: ex.areaM2,
            how: `The scale bar says 1 drawing unit = 1 m, so the bay is 10 m × 8 m = ${m2s(ex.areaM2)} m².` },
          { id: 'printed', label: 'The printed 35 ft is right', qtyM2: printed,
            how: `If the 10-unit wall is 35 ft, each unit is 3.5 ft, so the 8-unit wall is 28 ft. 35 ft × 28 ft = 980 ft², which is ${m2s(printed)} m².` },
        ];
      }
      default: return [{ id: 'drawn', label: 'As drawn', qtyM2: ex.areaM2, how: '' }];
    }
  }

  /**
   * Run one scenario end to end. `opts.frame` is 'local' or 'utm' (default: the scenario's
   * documented frame); `opts.rateCents` is the m² unit rate in integer cents (default 19500, as on the page);
   * `opts.pricing` overrides the contractor's waste, overhead, profit and tax percentages and
   * mobilisation cents (defaults 5, 10, 8, 7 and 25000).
   */
  function runScenario(id, opts) {
    const scn = scenarioById(id);
    const o = opts || {};
    const frame = o.frame || scn.defaultFrame;
    if (!FRAMES[frame]) throw new RangeError('unknown frame ' + frame);
    const rateCents = o.rateCents === undefined ? 19500n : BigInt(o.rateCents);
    const pricing = pricingOf(o.pricing);
    const card = rateCard(rateCents);
    const exact = runExact(scn, frame, card, pricing);
    const float = runFloat(scn, frame, card, pricing);
    const sqft = exact.sku && exact.sku.unit === 'sqft';
    const readings = readingsFor(scn, exact).map((r) => {
      const qty = r.qtyM2 === null ? null : sqft ? qDiv(r.qtyM2, SQFT_M2) : r.qtyM2;
      return Object.assign({}, r, {
        qty, unit: exact.skuUnit,
        buildUp: qty === null || !exact.sku ? null : priceBuildUp(qty, exact.sku.rateCents, pricing),
      });
    });
    const refQtyN = qToNumber(exact.refQty);
    const refTotal = exact.refQuote ? Number(exact.refQuote.totalCents) / 100 : NaN;
    const drift = {
      qty: float.qty - refQtyN,
      pct: refQtyN === 0 ? NaN : (float.qty - refQtyN) / refQtyN * 100,
      dollars: float.quote.total - refTotal,
      factor: float.qty === 0 ? NaN : refQtyN / float.qty,
      unit: UNIT_LABEL[exact.skuUnit],
    };
    return { scenario: scn, frame, rateCents, pricing, exact, float, drift, readings, orient: orientRows(exact) };
  }

  /* ------------------------------------------------------------------ *
   * 6. SVG blueprint renderer (string output; explicit viewBox, collision-checked labels)
   * ------------------------------------------------------------------ */

  function esc(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  const r1 = (v) => Math.round(v * 10) / 10;

  function LabelPlacer(W, H) { this.W = W; this.H = H; this.boxes = []; }
  LabelPlacer.prototype.reserve = function (x, y, w, h) { this.boxes.push([x, y, w, h]); };
  LabelPlacer.prototype.fits = function (b) {
    if (b[0] < 2 || b[1] < 2 || b[0] + b[2] > this.W - 2 || b[1] + b[3] > this.H - 2) return false;
    return !this.boxes.some((o) => b[0] < o[0] + o[2] + 2 && o[0] < b[0] + b[2] + 2 && b[1] < o[1] + o[3] + 2 && o[1] < b[1] + b[3] + 2);
  };
  /** Try candidate offsets; emit the first non-colliding label or nothing at all. */
  LabelPlacer.prototype.place = function (x, y, text, cls, size, candidates) {
    const w = text.length * size * 0.62, h = size * 1.3;
    for (const [dx, dy, anchor] of candidates) {
      const tx = x + dx, ty = y + dy;
      const left = anchor === 'middle' ? tx - w / 2 : anchor === 'end' ? tx - w : tx;
      const box = [left, ty - size * 0.98, w, h];
      if (this.fits(box)) {
        this.boxes.push(box);
        return `<text class="${cls}" x="${r1(tx)}" y="${r1(ty)}" text-anchor="${anchor}">${esc(text)}</text>`;
      }
    }
    return '';
  };

  const AROUND = (r) => [[r, -r, 'start'], [r, r + 8, 'start'], [-r, -r, 'end'], [-r, r + 8, 'end'],
    [0, -r - 2, 'middle'], [0, r + 12, 'middle'], [r + 4, 4, 'start'], [-r - 4, 4, 'end']];
  const CENTRED = [[0, 4, 'middle'], [0, -12, 'middle'], [0, 20, 'middle']];

  function niceStep(pxPerUnit, minPx) {
    for (const s of [0.25, 0.5, 1, 2, 5, 10, 20, 50, 100]) if (s * pxPerUnit >= minPx) return s;
    return 100;
  }

  function fmtTick(v) { return Math.abs(v - Math.round(v)) < 1e-9 ? String(Math.round(v)) : String(Math.round(v * 100) / 100); }

  /** Map local world coordinates into a plot rectangle with an optional vertical exaggeration. */
  function makeFrame(bounds, x, y, w, maxH, vex) {
    const spanX = bounds.maxX - bounds.minX, spanY = bounds.maxY - bounds.minY;
    let s = w / spanX;
    if (spanY * s * vex > maxH) s = maxH / (spanY * vex);
    const pw = spanX * s, ph = spanY * s * vex;
    const ox = x + (w - pw) / 2;
    return { s, vex, x: ox, y, w: pw, h: ph, bounds,
      X: (v) => ox + (v - bounds.minX) * s, Y: (v) => y + ph - (v - bounds.minY) * s * vex };
  }

  function drawGrid(f, placer, compact, unit) {
    const b = f.bounds, out = [];
    const sx = f.s, sy = f.s * f.vex;
    const gx = niceStep(sx, 12), gy = niceStep(sy, 12);
    const lx = niceStep(sx, compact ? 34 : 42), ly = niceStep(sy, 22);
    out.push(`<rect class="bp-plot" x="${r1(f.x)}" y="${r1(f.y)}" width="${r1(f.w)}" height="${r1(f.h)}"/>`);
    for (let k = Math.ceil(b.minX / gx - 1e-9); k * gx <= b.maxX + 1e-9; k++) {
      const v = k * gx;
      const major = Math.abs(v / lx - Math.round(v / lx)) < 1e-9;
      out.push(`<line class="${major ? 'bp-grid-major' : 'bp-grid'}" x1="${r1(f.X(v))}" y1="${r1(f.y)}" x2="${r1(f.X(v))}" y2="${r1(f.y + f.h)}"/>`);
      if (major) out.push(placer.place(f.X(v), f.y + f.h + 16, fmtTick(v), 'bp-tick', 11, [[0, 0, 'middle']]));
    }
    for (let k = Math.ceil(b.minY / gy - 1e-9); k * gy <= b.maxY + 1e-9; k++) {
      const v = k * gy;
      const major = Math.abs(v / ly - Math.round(v / ly)) < 1e-9;
      out.push(`<line class="${major ? 'bp-grid-major' : 'bp-grid'}" x1="${r1(f.x)}" y1="${r1(f.Y(v))}" x2="${r1(f.x + f.w)}" y2="${r1(f.Y(v))}"/>`);
      if (major) out.push(placer.place(f.x - 6, f.Y(v) + 4, fmtTick(v), 'bp-tick', 11, [[0, 0, 'end']]));
    }
    out.push(placer.place(f.x + f.w, f.y + f.h + 30, unit, 'bp-unit', 11, [[0, 0, 'end']]));
    return out.join('');
  }

  const localPt = (p, d) => [qToNumber(qSub(p.x, d.x)), qToNumber(qSub(p.y, d.y))];

  function polyPath(f, pts) {
    return pts.map((p, i) => (i ? 'L' : 'M') + r1(f.X(p[0])) + ' ' + r1(f.Y(p[1]))).join(' ');
  }

  function boundsOf(points, padFrac, minPad) {
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const [x, y] of points) { minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); }
    const pad = Math.max(minPad, Math.max(maxX - minX, maxY - minY) * padFrac);
    return { minX: minX - pad, maxX: maxX + pad, minY: minY - pad, maxY: maxY + pad };
  }

  /**
   * Render the active scenario as an inline SVG string. `opts.width` is the target width in CSS
   * pixels; the viewBox uses the same width so text renders at its true size (1 unit = 1 px).
   */
  function renderBlueprintSVG(res, opts) {
    const want = opts && opts.width ? opts.width : (opts && opts.compact ? 360 : 640);
    const W = Math.round(Math.min(900, Math.max(300, want)));
    const compact = W < 480;
    const sideInset = W >= 560;
    const L = 46, R = 16, T = 14;
    const ex = res.exact, scn = res.scenario, d = ex.offset;
    const parts = [], defs = [];
    let H = 0;

    defs.push('<pattern id="bp-hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">' +
      '<rect width="7" height="7" class="bp-hatch-bg"/><line x1="0" y1="0" x2="0" y2="7" class="bp-hatch-line"/></pattern>');

    const regionsLocal = ex.regions.map((rr) => ({ rr, pts: rr.region.vertices.map((p) => localPt(p, d)),
      segs: rr.region.segments.map((s) => [localPt(s.p0, d), localPt(s.p1, d)]), tag: localPt(rr.region.tag, d) }));

    // Panels: one plot for most scenarios, two stacked plots for the sliver (polygon + triad).
    const panels = [];
    const allPts = [];
    regionsLocal.forEach((r) => r.segs.forEach((s) => allPts.push(s[0], s[1])));
    if (scn.id === 's2') {
      panels.push({ title: 'Parapet slab', bounds: boundsOf(allPts, 0.04, 0.5), target: compact ? 96 : 120, kind: 'region' });
      const cp = ex.chains[0].chain.pts.map((p) => localPt(p, d));
      // Extra headroom above the coping line keeps the orient2d label clear of every segment.
      const tb = boundsOf(cp, 0.04, 0.5);
      tb.maxY += (tb.maxY - tb.minY) * 0.6;
      panels.push({ title: 'Coping line: straight or bent?', bounds: tb, target: compact ? 96 : 120, kind: 'triad', pts: cp });
    } else {
      panels.push({ bounds: boundsOf(allPts, 0.08, 1.5), kind: 'region' });
    }

    const extraRight = (sideInset && scn.id === 's4') ? 172 : 0;
    const plotW = W - L - R - extraRight;
    let y = T;
    // The printed-dimension callout sits above the plan; reserve room for its line and label.
    if (scn.id === 's6') y += 30;
    const frames = [];
    for (const pnl of panels) {
      if (pnl.title) y += 16;
      const b = pnl.bounds;
      let vex = 1;
      if (pnl.target) {
        const sGuess = plotW / (b.maxX - b.minX);
        vex = Math.max(1, Math.round(pnl.target / ((b.maxY - b.minY) * sGuess)));
      }
      const maxH = pnl.target ? pnl.target * 1.4 : (compact ? 300 : 380);
      const f = makeFrame(b, L, y, plotW, maxH, vex);
      frames.push({ pnl, f, titleY: y - 6 });
      y += f.h + 34;
    }
    const extraBottomTop = y;
    if (scn.id === 's6') y += 40;
    if (!sideInset && scn.id === 's4') y += 150;
    H = Math.ceil(y + 4);

    const placer = new LabelPlacer(W, H);

    for (const { pnl, f, titleY } of frames) {
      if (pnl.title) {
        const ttl = pnl.title + (f.vex > 1 ? `  ·  stretched up and down ×${f.vex} to fit` : '');
        parts.push(placer.place(L, titleY, ttl, 'bp-panel-title', 11.5, [[0, 0, 'start']]) ||
          placer.place(L, titleY, pnl.title, 'bp-panel-title', 11.5, [[0, 0, 'start']]));
      }
      parts.push(drawGrid(f, placer, compact, scn.unitLabel === 'du' ? 'drawing units' : 'metres'));

      if (pnl.kind === 'triad') {
        const [a, b, c] = pnl.pts;
        const row = ex.chains[0].pinches[0];
        parts.push(`<path class="bp-chord" d="M${r1(f.X(a[0]))} ${r1(f.Y(a[1]))} L${r1(f.X(c[0]))} ${r1(f.Y(c[1]))}"/>`);
        parts.push(`<path class="bp-chain" d="${polyPath(f, pnl.pts)}"/>`);
        pnl.pts.forEach((p, i) => {
          const cx = f.X(p[0]), cy = f.Y(p[1]);
          placer.reserve(cx - 4, cy - 4, 8, 8);
          parts.push(`<circle class="${i === 1 && row.pinch ? 'bp-vertex bp-fault' : 'bp-vertex'}" cx="${r1(cx)}" cy="${r1(cy)}" r="3.4"/>`);
        });
        const bx = f.X(b[0]), by = f.Y(b[1]);
        if (row.pinch) parts.push(`<circle class="bp-ring" cx="${r1(bx)}" cy="${r1(by)}" r="10"/>`);
        placer.reserve(bx - 11, by - 11, 22, 22);
        parts.push(placer.place(f.X(a[0]), f.Y(a[1]), 'a', 'bp-vlabel', 11.5, AROUND(7)));
        parts.push(placer.place(f.X(c[0]), f.Y(c[1]), 'c', 'bp-vlabel', 11.5, AROUND(7)));
        // Plain label first (how far b sits off the straight line a → c), then shorter fallbacks.
        const offNm = Math.round(qToNumber(qAbs(row.orient)) / Math.sqrt(qToNumber(dist2Big(row.a, row.c))) * 1e9);
        const texts = [`b · ${offNm} millionths of a mm off straight`, `b · ${offNm} millionths of a mm off`,
          'b · off straight'];
        const slope = Math.max(Math.abs((f.Y(c[1]) - by) / (f.X(c[0]) - bx)), Math.abs((by - f.Y(a[1])) / (bx - f.X(a[0]))));
        for (const txt of texts) {
          // Lift the label above b far enough that its box clears a → b, b → c and the a → c chord
          // across its full width (with a 6 px margin), then keep only offsets inside the plot frame.
          const tw = txt.length * 11.5 * 0.62;
          const lift = Math.max(20, Math.ceil(tw / 2 * slope + 10));
          const inFrame = ([dx, dy, anchor]) => {
            const left = anchor === 'middle' ? bx + dx - tw / 2 : anchor === 'end' ? bx + dx - tw : bx + dx;
            return by + dy - 11.5 * 0.98 >= f.y + 2 && left >= f.x + 2 && left + tw <= f.x + f.w - 2;
          };
          const out = placer.place(bx, by, txt, 'bp-fault-label bp-halo', 11.5,
            [[0, -lift, 'middle'], [0, -lift - 10, 'middle'], [-16, -lift, 'end'], [16, -lift, 'start']].filter(inFrame));
          if (out) { parts.push(out); break; }
        }
        continue;
      }

      // Regions.
      regionsLocal.forEach((r, ri) => {
        const closed = r.rr.closure.closed;
        const cls = ri === 0 ? 'bp-region' : 'bp-region bp-region-alt';
        if (closed) parts.push(`<path class="${cls}" d="${polyPath(f, r.pts)} Z"/>`);
        else parts.push(`<path class="bp-region-open" d="${polyPath(f, r.pts.concat([r.segs[r.segs.length - 1][1]]))}"/>`);
      });

      // Bowtie lobes and crossing edges.
      if (scn.id === 's3') {
        const rr = ex.regions[0];
        const c = rr.crossings.find((x) => x.kind === 'proper');
        if (c) {
          const X = localPt(c.point, d);
          const pts = regionsLocal[0].pts;
          const lobeA = pts.slice(0, c.i + 1).concat([X], pts.slice(c.j + 1));
          const lobeB = [X].concat(pts.slice(c.i + 1, c.j + 1));
          parts.push(`<path class="bp-lobe-pos" d="${polyPath(f, lobeA)} Z"/>`);
          parts.push(`<path class="bp-lobe-neg" d="${polyPath(f, lobeB)} Z"/>`);
          for (const k of [c.i, c.j]) {
            const s = regionsLocal[0].segs[k];
            parts.push(`<path class="bp-fault-edge" d="${polyPath(f, s)}"/>`);
          }
          const cx = f.X(X[0]), cy = f.Y(X[1]);
          parts.push(`<circle class="bp-cross" cx="${r1(cx)}" cy="${r1(cy)}" r="5.5"/>`);
          placer.reserve(cx - 7, cy - 7, 14, 14);
          parts.push(placer.place(cx, cy, 'crossing point', 'bp-fault-label', 11.5,
            [[12, 4, 'start'], [-12, 4, 'end'], [0, -12, 'middle'], [0, 22, 'middle']]));
        }
      }

      // Overlap strip and duplicated edges.
      for (const ov of ex.overlaps) {
        const poly = ov.polygon.map((p) => localPt(p, d));
        parts.push(`<path class="bp-overlap" d="${polyPath(f, poly)} Z"/>`);
      }
      for (const dup of ex.duplicates) {
        parts.push(`<path class="bp-fault-edge" d="${polyPath(f, [localPt(dup.from, d), localPt(dup.to, d)])}"/>`);
      }

      // Corner points. No letter labels: they mean nothing to a contractor.
      regionsLocal.forEach((r) => {
        const verts = r.rr.closure.closed ? r.pts : r.pts.concat([r.segs[r.segs.length - 1][1]]);
        verts.forEach((p) => placer.reserve(f.X(p[0]) - 4, f.Y(p[1]) - 4, 8, 8));
      });
      regionsLocal.forEach((r) => {
        const verts = r.rr.closure.closed ? r.pts : r.pts.concat([r.segs[r.segs.length - 1][1]]);
        verts.forEach((p, i) => {
          const X = f.X(p[0]), Y = f.Y(p[1]);
          const pinch = r.rr.pinches.some((pr) => pr.pinch && pr.ib === i);
          parts.push(`<circle class="${pinch ? 'bp-vertex bp-fault' : 'bp-vertex'}" cx="${r1(X)}" cy="${r1(Y)}" r="3.2"/>`);
        });
      });

      // Region tags.
      regionsLocal.forEach((r, ri) => {
        const rr = r.rr;
        const a2 = qMul(qDiv(qAbs(rr.twiceArea), Q(2n)), qMul(ex.scale, ex.scale));
        const tagNames = { s1: 'Slab', s2: 'Parapet slab', s5: rr.region.name };
        const full = `${tagNames[scn.id] || rr.region.id} · ${qFixed(a2, 2)} m²`;
        const X = f.X(r.tag[0]), Y = f.Y(r.tag[1]);
        const label = scn.id === 's3' ? 'Outline crosses itself'
          : scn.id === 's4' ? `${qFixed(a2, 2)} m² if closed`
          : scn.id === 's6' ? `${qFixed(a2, 2)} m² by scale bar` : full;
        let out = placer.place(X, Y, label, ri === 0 ? 'bp-tag' : 'bp-tag bp-tag-alt', 12.5, CENTRED);
        if (!out) out = placer.place(X, Y, tagNames[scn.id] || rr.region.id, ri === 0 ? 'bp-tag' : 'bp-tag bp-tag-alt', 12.5, CENTRED);
        parts.push(out);
      });
      for (const ov of ex.overlaps) {
        const poly = ov.polygon.map((p) => localPt(p, d));
        const mx = poly.reduce((s, p) => s + p[0], 0) / poly.length, my = poly.reduce((s, p) => s + p[1], 0) / poly.length;
        parts.push(placer.place(f.X(mx), f.Y(my) - 18, `${qFixed(qMul(ov.area, qMul(ex.scale, ex.scale)), 2)} m²`, 'bp-fault-label bp-on-hatch', 11.5,
          [[0, 0, 'middle'], [0, 40, 'middle']]));
      }

      // Unclosed corner: detail bubble on the plan, magnified detail beside or below it.
      if (scn.id === 's4') {
        const br = ex.regions[0].closure.breaks[0];
        if (br) {
          const g = localPt(br.to, d);
          const gx = f.X(g[0]), gy = f.Y(g[1]);
          parts.push(`<circle class="bp-ring" cx="${r1(gx)}" cy="${r1(gy)}" r="13"/>`);
          placer.reserve(gx - 14, gy - 14, 28, 28);
          parts.push(placer.place(gx, gy, 'A', 'bp-bubble', 11.5, [[-17, -10, 'end'], [17, -10, 'start'], [-17, 24, 'end'], [17, 24, 'start']]));
          const box = !sideInset ? { x: (W - 220) / 2, y: extraBottomTop + 4, w: 220, h: 136 } : { x: W - R - 160, y: f.y, w: 160, h: 140 };
          parts.push(renderGapDetail(box, br, d, f.s, placer));
        }
      }

      // Scale bar and printed dimension callout.
      if (scn.id === 's6') {
        const chk = ex.scaleChecks[0];
        const seg = chk.segment;
        const p0 = localPt(seg.p0, d), p1 = localPt(seg.p1, d);
        const yA = f.Y(p0[1]) - 22, xa = f.X(Math.min(p0[0], p1[0])), xb = f.X(Math.max(p0[0], p1[0]));
        parts.push(`<path class="bp-dim ${chk.conflict ? 'bp-dim-fault' : ''}" d="M${r1(xa)} ${r1(f.Y(p0[1]) - 4)} V${r1(yA - 5)} M${r1(xb)} ${r1(f.Y(p0[1]) - 4)} V${r1(yA - 5)} M${r1(xa)} ${r1(yA)} H${r1(xb)}"/>`);
        parts.push(`<path class="bp-dim-tick ${chk.conflict ? 'bp-dim-fault' : ''}" d="M${r1(xa - 4)} ${r1(yA + 4)} L${r1(xa + 4)} ${r1(yA - 4)} M${r1(xb - 4)} ${r1(yA + 4)} L${r1(xb + 4)} ${r1(yA - 4)}"/>`);
        placer.reserve(xa - 5, yA - 5, xb - xa + 10, 10);
        // Baseline 12 px above the dimension line so the label box clears the reserved tick band.
        const lenM = chk.lengthM ? qFixed(chk.lengthM, 3) : '?';
        const lenShort = lenM.replace(/\.?0+$/, '');
        const cv = chk.callout.value;
        const dimTxt = cv.den === 1n ? `${cv.num} ${chk.callout.unit}` : chk.callout.text;
        const xm = (xa + xb) / 2, yl = yA - 12;
        parts.push(placer.place(xm, yl, `${dimTxt} printed  ≠  ${lenM} m by scale bar`, 'bp-fault-label bp-halo', 11.5, [[0, 0, 'middle']]) ||
          placer.place(xm, yl, `${dimTxt} printed ≠ ${lenM} m`, 'bp-fault-label bp-halo', 11.5, [[0, 0, 'middle']]) ||
          placer.place(xm, yl, `${dimTxt} ≠ ${lenShort} m`, 'bp-fault-label bp-halo', 11.5, [[0, 0, 'middle']]));
        // Scale bar: 0 → 10 du, alternating fills, aligned with the plan mapping.
        const by = extraBottomTop + 4, x0 = f.X(0), seg5 = f.s * 5;
        parts.push(`<rect class="bp-scale-dark" x="${r1(x0)}" y="${r1(by)}" width="${r1(seg5)}" height="6"/>`);
        parts.push(`<rect class="bp-scale-light" x="${r1(x0 + seg5)}" y="${r1(by)}" width="${r1(seg5)}" height="6"/>`);
        parts.push(placer.place(x0, by + 21, '0', 'bp-tick', 11, [[0, 0, 'middle']]));
        parts.push(placer.place(x0 + 2 * seg5, by + 21, 'scale bar: 10 units = 10 m', 'bp-unit', 11, [[0, 0, 'end'], [0, 0, 'middle']]));
      }
    }

    return `<svg xmlns="http://www.w3.org/2000/svg" class="bp-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" ` +
      `aria-label="${esc('Drawing ' + scn.index + ': ' + scn.plainTitle + ', ' + (ex.verdict === 'CERTIFIED' ? 'ready to quote' : 'on hold'))}">` +
      `<defs>${defs.join('')}</defs>${parts.join('')}</svg>`;
  }

  function ptStrLocal(p, d) { return ptStr(ptSub(p, d)); }

  /** Magnified detail of the unclosed corner (local coordinates). */
  function renderGapDetail(box, br, d, mainScale, placer) {
    const a = localPt(br.to, d);      // seg[0].p0 (start of loop)
    const b = localPt(br.from, d);    // seg[3].p1 (end of loop)
    const win = { minX: a[0] - 0.004, maxX: a[0] + 0.008, minY: Math.min(a[1], b[1]) - 0.003, maxY: Math.max(a[1], b[1]) + 0.004 };
    const inner = { x: box.x + 8, y: box.y + 24, w: box.w - 16, h: box.h - 32 };
    const s = Math.min(inner.w / (win.maxX - win.minX), inner.h / (win.maxY - win.minY));
    const X = (v) => inner.x + (v - win.minX) * s;
    const Y = (v) => inner.y + inner.h - (v - win.minY) * s;
    const out = [];
    placer.reserve(box.x, box.y, box.w, box.h);
    out.push(`<rect class="bp-detail" x="${r1(box.x)}" y="${r1(box.y)}" width="${box.w}" height="${box.h}"/>`);
    out.push(`<text class="bp-panel-title" x="${r1(box.x + 8)}" y="${r1(box.y + 15)}">Detail A · ×${Math.round(s / mainScale).toLocaleString('en-GB')}</text>`);
    out.push(`<path class="bp-region-open" d="M${r1(X(a[0]))} ${r1(Y(a[1]))} H${r1(inner.x + inner.w)}"/>`);
    out.push(`<path class="bp-region-open" d="M${r1(X(b[0]))} ${r1(inner.y)} V${r1(Y(b[1]))}"/>`);
    out.push(`<circle class="bp-vertex" cx="${r1(X(a[0]))}" cy="${r1(Y(a[1]))}" r="3.2"/>`);
    out.push(`<circle class="bp-vertex bp-fault" cx="${r1(X(b[0]))}" cy="${r1(Y(b[1]))}" r="3.2"/>`);
    const dx = X(a[0]) - 12;
    out.push(`<path class="bp-dim bp-dim-fault" d="M${r1(dx)} ${r1(Y(a[1]))} V${r1(Y(b[1]))} M${r1(dx - 4)} ${r1(Y(a[1]))} H${r1(dx + 4)} M${r1(dx - 4)} ${r1(Y(b[1]))} H${r1(dx + 4)}"/>`);
    const gapMm = Math.round(Math.sqrt(qToNumber(br.gap2)) * 1000 * 1000) / 1000;
    out.push(`<text class="bp-fault-label" x="${r1(dx - 6)}" y="${r1((Y(a[1]) + Y(b[1])) / 2 + 4)}" text-anchor="end">${gapMm} mm</text>`);
    out.push(`<text class="bp-vlabel" x="${r1(X(a[0]) + 8)}" y="${r1(Y(a[1]) + 16)}">start</text>`);
    out.push(`<text class="bp-vlabel" x="${r1(X(b[0]) + 8)}" y="${r1(Y(b[1]) + 4)}">end</text>`);
    return out.join('');
  }

  /* ------------------------------------------------------------------ *
   * 7. Browser UI
   * ------------------------------------------------------------------ */

  const CLASS_DESCRIPTIONS = {
    SCALE_DIM_CONFLICT: 'Printed dimension or scale bar contradicts vector length × scale',
    WILKINSON_UNCLOSED_GAP: 'Unclosed chain, sub-tolerance gap or near-collinear pinch',
    OVERLAPPING_TAKEOFF_REGION: 'Self-intersection, zero-area loop, overlap or duplicate edge',
    AMBIGUOUS_LABEL_ATTACHMENT: 'Callout attaches to zero or several regions',
    UNPRICED_ELEMENT: 'SKU missing from the active rate card',
    UNIT_OR_ROUNDING_BOUNDARY: 'Unit-family mismatch or exact half-cent tie',
  };

  function fracHTML(q) {
    const p10 = qPow10(q);
    const main = `<span class="mono">${esc(qFrac(q))}</span>`;
    if (p10 && q.den !== 1n && String(p10.num).length < 14) return main + ` <span class="muted mono">= ${esc(groupDigits(String(p10.num)))}/10<sup>${p10.k}</sup></span>`;
    return main;
  }

  function signGlyph(s) { return s > 0 ? '+' : s < 0 ? '−' : '0'; }

  function minus(s) { return String(s).replace(/^-/, '−'); }

  /* ---------- plain-language demo panels ---------- */

  const PLAIN_CHECKS = {
    SCALE_DIM_CONFLICT: 'Scale bar agrees with the printed sizes',
    WILKINSON_UNCLOSED_GAP: 'Outlines close, with no hidden gaps or near-straight bends',
    OVERLAPPING_TAKEOFF_REGION: 'No outline crosses itself or overlaps another',
    AMBIGUOUS_LABEL_ATTACHMENT: 'Each label belongs to exactly one area',
    UNPRICED_ELEMENT: 'Every item is on the price list',
    UNIT_OR_ROUNDING_BOUNDARY: 'Units match the price list',
  };

  const UNIT_WORD = { m2: 'per m²', sqft: 'per ft²' };

  /** Percentage for display: "5", "7.5", "12.25". */
  function pctStr(q) { return qFixed(q, 2).replace(/\.?0+$/, ''); }

  /** A quantity for display, with its exact value when the two-decimal figure is rounded. */
  function qtyHTML(q, unit) {
    const shown = `${esc(qFixed(q, 2))} ${esc(UNIT_LABEL[unit])}`;
    const exact2 = qEq(Q(qRoundHalfUp(qMul(q, Q(100n))), 100n), q);
    if (exact2) return shown;
    const f = qFrac(q);
    return shown + `<span class="bu-sub">${f.length <= 14 ? 'exactly ' + esc(f) + ' ' + esc(UNIT_LABEL[unit]) : 'rounded for display'}</span>`;
  }

  /** Quantity as a short exact figure for a multiplication line, or marked rounded. */
  function qtyShort(q) {
    const exact2 = qEq(Q(qRoundHalfUp(qMul(q, Q(100n))), 100n), q);
    if (exact2) return qFixed(q, 2);
    const f = qFrac(q);
    return f.length <= 14 ? f : qFixed(q, 2) + ' (rounded)';
  }

  /** The line-by-line build-up, one column per reading. Every column reconciles on its own. */
  function buildUpTable(res, certified) {
    const rds = res.readings, sqft = res.exact.skuUnit === 'sqft';
    const multi = rds.length > 1;
    const cell = (rd, f) => `<td>${rd.buildUp ? f(rd.buildUp, rd) : '<span class="muted">—</span>'}</td>`;
    const row = (label, f, cls) => `<tr${cls ? ` class="${cls}"` : ''}><th scope="row">${label}</th>${rds.map((rd) => cell(rd, f)).join('')}</tr>`;
    const pr = res.pricing;
    const rows = [];
    if (sqft) {
      rows.push(`<tr><th scope="row">Area</th>${rds.map((rd) => `<td>${rd.qtyM2 ? qtyHTML(rd.qtyM2, 'm2') : '—'}</td>`).join('')}</tr>`);
      rows.push(row('Area in ft², if you confirm the conversion<span class="bu-sub">1 ft² = 0.09290304 m², exactly</span>', (b) => qtyHTML(b.qty, 'sqft')));
    } else {
      rows.push(row('Quantity', (b) => qtyHTML(b.qty, 'm2')));
    }
    rows.push(row(`Unit rate<span class="bu-sub">before markups and tax</span>`, (b, rd) => `${esc(fmtCents(b.rateCents))} ${UNIT_WORD[rd.unit]}`));
    rows.push(row('Base amount<span class="bu-sub">quantity × rate</span>',
      (b) => `${esc(fmtCents(b.baseCents))}<span class="bu-sub">${esc(qtyShort(b.qty))} × ${esc(fmtCents(b.rateCents))}</span>`, 'bu-base'));
    MARKUP_STEPS.forEach((m, i) => {
      rows.push(row(`+ ${esc(m.label)} ${esc(pctStr(pr[m.key]))}%`,
        (b) => `+${esc(fmtCents(b.steps[i].effectCents))}<span class="bu-sub">running total ${esc(fmtCents(b.steps[i].subtotalCents))}</span>`));
    });
    rows.push(row('+ Mobilisation<span class="bu-sub">flat fee to bring crew and equipment to site</span>', (b) => `+${esc(fmtCents(b.mobilisationCents))}`));
    rows.push(`<tr class="bu-total"><th scope="row">${certified ? 'Total' : 'Provisional total'}</th>${rds.map((rd) =>
      `<td>${rd.buildUp ? esc(fmtCents(rd.buildUp.totalCents)) : '<span class="bu-none">No area to price</span>'}</td>`).join('')}</tr>`);
    const head = multi
      ? `<thead><tr><th scope="col"><span class="sr-only">Line</span></th>${rds.map((rd, i) => `<th scope="col"><span class="bu-letter">Answer ${'AB'[i] || i + 1}</span>${esc(rd.label)}</th>`).join('')}</tr></thead>`
      : '';
    return `<div class="bu-wrap"><table class="buildup${multi ? ' buildup-multi' : ''}">${multi ? '' : '<caption class="sr-only">Price build-up</caption>'}${head}<tbody>${rows.join('')}</tbody></table></div>`;
  }

  function differenceHTML(res) {
    const priced = res.readings.filter((rd) => rd.buildUp);
    if (res.readings.length < 2) return '';
    if (priced.length < 2) {
      return `<p class="bu-diff">Only answer A gives an area to price. If the gap is a real opening, the drawing has to be fixed before any price is possible.</p>`;
    }
    const totals = priced.map((rd) => rd.buildUp.totalCents);
    const hi = totals.reduce((a, b) => (b > a ? b : a)), lo = totals.reduce((a, b) => (b < a ? b : a));
    if (hi === lo) {
      return `<p class="bu-diff">Both answers give the same total, so the answer does not change the price. The quote is still held, because the drawing is unclear and the rule is to ask instead of guess.</p>`;
    }
    return `<p class="bu-diff">Difference between the two answers: <strong class="mono">${esc(fmtCents(hi - lo))}</strong>. That is what this question is worth.</p>`;
  }

  function sourcesHTML(res) {
    const sqft = res.exact.skuUnit === 'sqft';
    const items = [];
    const hows = res.readings.filter((rd) => rd.how);
    const multi = res.readings.length > 1;
    hows.forEach((rd, i) => items.push(`<li><strong>${multi ? 'Area, answer ' + ('AB'[res.readings.indexOf(rd)] || i + 1) : 'Area'}:</strong> ${esc(rd.how)}</li>`));
    items.push(sqft
      ? '<li><strong>Unit rate:</strong> this drawing uses the price list item for concrete per square foot, fixed at $17.25 per ft² in this demo. The tool never multiplies an area in m² by a price per ft². The provisional figures above convert first, then price. Nothing is released until you confirm the conversion.</li>'
      : '<li><strong>Unit rate:</strong> the price per m² you typed above, before any markups or tax.</li>');
    items.push('<li><strong>Markups:</strong> the percentages you set above. Each one is added to the running total above it, in the order shown. Mobilisation is a flat amount added at the end, after tax.</li>');
    items.push('<li><strong>Rounding:</strong> the tool keeps every step exact and rounds to the cent only once. Each line is shown to the cent, and each line’s amount is the change in the running total, so the lines always add up to the total.</li>');
    return `<details class="sources"><summary>Where these numbers come from</summary><ul>${items.join('')}</ul></details>`;
  }

  function renderContractor(res) {
    const ex = res.exact;
    const certified = ex.verdict === 'CERTIFIED';
    const qs = res.scenario.questions || [];
    return [
      certified
        ? '<div class="verdict verdict-ok"><span class="verdict-k">Status</span><strong>CHECKED · READY TO SUBMIT</strong></div>'
        : '<div class="verdict verdict-hold"><span class="verdict-k">Status</span><strong>PROVISIONAL - DO NOT SUBMIT UNTIL THIS IS RESOLVED</strong></div>',
      certified
        ? '<p class="panel-note">All six drawing checks passed. This price can go to the customer quote.</p>'
        : `<div class="ask"><p class="ask-k">${qs.length > 1 ? 'Answer these before you submit' : 'Answer this before you submit'}</p><ol>${qs.map((q) => `<li>${esc(q)}</li>`).join('')}</ol></div>`,
      buildUpTable(res, certified),
      certified ? '' : differenceHTML(res),
      sourcesHTML(res),
    ].join('');
  }

  function renderCustomer(res) {
    const ex = res.exact;
    if (ex.verdict !== 'CERTIFIED') {
      return `<div class="cq-held"><span class="verdict-k">Status</span><strong>WITHHELD</strong>` +
        `<p>No customer quote yet. It is released only once the question or questions in your calculation are answered.</p></div>`;
    }
    return `<div class="cq">
      <p class="cq-k">Quote</p>
      <p class="cq-item">Supply and place concrete, L-shaped slab</p>
      <dl class="cq-dl"><dt>Area</dt><dd class="mono">${esc(qFixed(ex.areaM2, 2))} m²</dd></dl>
      <p class="cq-total mono">${esc(fmtCents(ex.quote.totalCents))}</p>
      <p class="cq-note">Total price, including ${esc(pctStr(res.pricing.tax))}% tax and mobilisation.</p>
    </div>`;
  }

  /** Why the unchecked calculation went wrong, in plain words. */
  function floatPlain(res) {
    const scn = res.scenario, fl = res.float, ex = res.exact;
    switch (scn.id) {
      case 's1': return res.frame === 'utm'
        ? `Ordinary software keeps about 16 digits for each number. Far from zero, the corner positions are huge numbers, and the area sum multiplies them together. The last digits are lost before they cancel out, so the area comes out as ${fmtNum(fl.qty, 2)} m² instead of ${qFixed(ex.areaM2, 2)} m². Nothing checks the result, so the wrong price goes out.`
        : 'Near zero the numbers are small, so ordinary software gets the same area here. The mistake only shows up when the drawing sits far from zero. Switch to survey coordinates to see it.';
      case 's2': return `It rounds the tiny bend away without asking, so the question never reaches a person. ${res.frame === 'utm' ? `Far from zero it also gets the area wrong: ${fmtNum(fl.qty, 2)} m² instead of ${qFixed(ex.areaM2, 2)} m².` : ''}`.trim();
      case 's3': return `It never checks whether the outline crosses itself. The two halves of the bow tie partly cancel each other out, and it prices the leftover ${fmtNum(fl.qty, 2)} m² as if that were the slab. Neither reading of the drawing gives that area.`;
      case 's4': return `It closes the 2 mm gap without telling anyone and prices the full ${fmtNum(fl.qty, 2)} m². If the gap was a real opening, that price is wrong, and nobody was asked.`;
      case 's5': return `It adds Zone A and Zone B separately, so the shared 40 m² strip is charged twice${res.frame === 'utm' ? ', and far from zero rounding changes the total again' : ''}: ${fmtNum(fl.qty, 2)} m² instead of 220.00 m².`;
      case 's6': return `It trusts the scale bar, ignores the printed 35 ft, and multiplies ${fmtNum(fl.qty, 2)} square metres by a price per square foot ($17.25), as if they were the same unit${res.frame === 'utm' ? '. Far from zero, rounding also shrinks the area from 80.00 m² to 64.00 m² before that mistake' : ''}. A square metre is about 10.76 square feet, so the quantity is read about ten times too small.`;
      default: return '';
    }
  }

  /** The same explanation in engineering terms. */
  function floatNarrative(res) {
    const scn = res.scenario, fl = res.float, frame = res.frame;
    switch (scn.id) {
      case 's1': return frame === 'utm'
        ? `Products near 2 × 10¹⁷ are rounded to multiples of 32 before they cancel, so the sum lands on ${fmtNum(fl.qty, 2)} m² and is quoted.`
        : 'At the local origin every product is below 2⁵³, so binary64 agrees with the exact engine on this sheet.';
      case 's2': return `orient2d on the coping triad evaluates to ${res.orient[0] ? minus(String(res.orient[0].float)) : '0'}, so the vertex is merged as collinear; the sliver is quoted at ${fmtNum(fl.qty, 2)} m².`;
      case 's3': return 'Edge crossings are never tested. The cancelled net signed area is quoted as if it were the slab.';
      case 's4': return 'Vertices are taken from seg.p0 and the loop is closed implicitly; the 2 mm gap disappears and a full quote is emitted.';
      case 's5': return 'Each zone is summed independently, so the shared 40 m² strip is billed twice.';
      case 's6': return `The scale bar is trusted, the 35 ft callout is ignored, and ${fmtNum(fl.qty, 2)} m² is multiplied by the $17.25 / ft² rate.`;
      default: return '';
    }
  }

  function renderUnchecked(res) {
    const ex = res.exact, fl = res.float;
    const certified = ex.verdict === 'CERTIFIED';
    const flCents = Math.round(fl.quote.total * 100);
    const matches = certified && BigInt(flCents) === ex.quote.totalCents;
    const matchesReading = !certified && res.readings.some((rd) => rd.buildUp && BigInt(flCents) === rd.buildUp.totalCents);
    const unit = UNIT_LABEL[ex.skuUnit];
    const areaShown = `${fmtNum(fl.qty, 2)} ${res.scenario.id === 's6' ? 'm², priced as if it were ' + unit : 'm²'}`;
    return [
      '<div class="verdict verdict-float"><span class="verdict-k">What it did</span><strong>PRICE RELEASED WITH NO CHECK</strong></div>',
      '<p class="unchecked-warn">This panel is only here to show the mistake the checks prevent. Do not use this price.</p>',
      '<dl class="kv">',
      `<dt>Area it measured</dt><dd class="mono">${esc(areaShown)}</dd>`,
      certified
        ? `<dt>Correct area</dt><dd class="mono">${esc(qFixed(ex.areaM2, 2))} m²</dd>`
        : '<dt>What the checks did</dt><dd>Problem found: held the quote and asked the question above</dd>',
      `<dt>${matches || matchesReading ? 'Unchecked price' : 'Wrong unchecked price'}</dt><dd class="mono warn">${esc(fmtDollars(fl.quote.total))}${matches ? ' <span class="muted">(matches here only because the numbers are small)</span>' : matchesReading ? ' <span class="muted">(same figure as one provisional answer, but released with no check)</span>' : ''}</dd>`,
      '</dl>',
      `<p class="panel-note"><strong>Why:</strong> ${esc(floatPlain(res))}</p>`,
      `<p class="panel-note view-tech"><strong>Engineering detail:</strong> ${esc(floatNarrative(res))}</p>`,
    ].join('');
  }


  /* ---------- walls and railing examples (whole-house phase 1) ---------- */

  // Worked examples with hand-checkable numbers. Both reuse the contractor
  // markups from the demo, so editing waste, overhead, profit, tax or
  // mobilisation reprices them at once. Rates are examples, not a price list.
  const HOUSE_EXAMPLES = Object.freeze({
    walls: Object.freeze({
      lengthM: Q(12n), heightM: Q(3n),
      openings: Object.freeze([
        Object.freeze({ label: 'Less one door', size: '1.0 m × 2.1 m', areaM2: Q(21n, 10n) }),
        Object.freeze({ label: 'Less two windows', size: '2 × (1.5 m × 1.2 m)', areaM2: Q(18n, 5n) }),
      ]),
      rateCents: 8500n, rateWord: 'per m²',
    }),
    railing: Object.freeze({
      runFt: Q(14n), dropFt: Q(4n), rateCents: 18000n, rateWord: 'per ft',
    }),
  });

  /** Net wall area: length × height minus each opening, all exact. */
  function wallNetAreaM2(w) {
    if (qCmp(w.lengthM, ZERO) <= 0 || qCmp(w.heightM, ZERO) <= 0) throw new RangeError('wall length and height must be above zero');
    let net = qMul(w.lengthM, w.heightM);
    for (const o of w.openings) net = qSub(net, o.areaM2);
    if (qCmp(net, ZERO) <= 0) throw new RangeError('openings leave no wall area to price: hold and ask');
    return net;
  }

  /**
   * Post count for one straight run: a post at each end, plus posts between
   * so no gap is over 6 ft (even 1 in over adds a post). Spacing is the run
   * divided by the number of spaces, shown rounded to the nearest half inch,
   * which is the only rounding in the railing rules.
   */
  function railingPosts(runFt) {
    if (qCmp(runFt, ZERO) <= 0) throw new RangeError('railing run must be above zero');
    const runIn = qMul(runFt, Q(12n));
    let spaces = 1n;
    while (qCmp(qDiv(runIn, Q(spaces)), Q(72n)) > 0) spaces += 1n;
    const spacingIn = qDiv(runIn, Q(spaces));
    const halfIn = qRoundHalfUp(qMul(spacingIn, Q(2n)));
    return { posts: spaces + 1n, spaces, spacingIn, spacingHalfIn: Q(halfIn, 2n) };
  }

  /** Railing and post height from the drop: up to 6 ft, then over 6 ft. */
  function railingHeights(dropFt) {
    if (qCmp(dropFt, ZERO) < 0) throw new RangeError('drop cannot be below zero');
    return qCmp(dropFt, Q(6n)) > 0
      ? { railingIn: 42, postIn: 43 }
      : { railingIn: 36, postIn: 37 };
  }

  function houseBuildUpRows(qty, rateCents, rateWord, pricing, qtyText, rateNote, baseNote) {
    const b = priceBuildUp(qty, rateCents, pricing);
    const pr = pricingOf(pricing);
    const rows = [
      `<tr><th scope="row">Quantity to price</th><td>${esc(qtyText)}</td></tr>`,
      `<tr><th scope="row">Unit rate<span class="bu-sub">${esc(rateNote)}</span></th><td>${esc(fmtCents(rateCents))} ${esc(rateWord)}</td></tr>`,
      `<tr class="bu-base"><th scope="row">Base amount<span class="bu-sub">${esc(baseNote || 'quantity × rate')}</span></th><td>${esc(fmtCents(b.baseCents))}</td></tr>`,
    ];
    MARKUP_STEPS.forEach((m, i) => {
      rows.push(`<tr><th scope="row">+ ${esc(m.label)} ${esc(pctStr(pr[m.key]))}%</th>` +
        `<td>+${esc(fmtCents(b.steps[i].effectCents))}<span class="bu-sub">running total ${esc(fmtCents(b.steps[i].subtotalCents))}</span></td></tr>`);
    });
    rows.push(`<tr><th scope="row">+ Mobilisation<span class="bu-sub">flat fee to bring crew and equipment to site</span></th><td>+${esc(fmtCents(b.mobilisationCents))}</td></tr>`);
    rows.push(`<tr class="bu-total"><th scope="row">Total</th><td>${esc(fmtCents(b.totalCents))}</td></tr>`);
    return { buildUp: b, rows };
  }

  function renderHouseWalls(pricing) {
    const w = HOUSE_EXAMPLES.walls;
    const gross = qMul(w.lengthM, w.heightM);
    const net = wallNetAreaM2(w);
    const head = [
      `<tr><th scope="row">Wall before openings<span class="bu-sub">12 m × 3 m</span></th><td>${esc(qFixed(gross, 2))} m²</td></tr>`,
    ].concat(w.openings.map((o) =>
      `<tr><th scope="row">${esc(o.label)}<span class="bu-sub">${esc(o.size)}</span></th><td>−${esc(qFixed(o.areaM2, 2))} m²</td></tr>`));
    head.push(`<tr class="bu-base"><th scope="row">Net wall area to price<span class="bu-sub">36.00 − 2.10 − 3.60</span></th><td>${esc(qFixed(net, 2))} m²</td></tr>`);
    const priced = houseBuildUpRows(net, w.rateCents, w.rateWord, pricing,
      qFixed(net, 2) + ' m²', 'example wall finish rate, before markups and tax',
      'quantity × rate: ' + qFixed(net, 2) + ' × ' + fmtCents(w.rateCents));
    const rows = head.concat(priced.rows.slice(1));
    return `<div class="bu-wrap"><table class="buildup"><caption class="sr-only">Wall quantity and price build-up</caption><tbody>${rows.join('')}</tbody></table></div>` +
      `<p class="panel-note">Customer sees one line: wall finish, ${esc(qFixed(net, 2))} m², <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax. Your markups stay in your calculation.</p>`;
  }

  function renderHouseRailing(pricing) {
    const r = HOUSE_EXAMPLES.railing;
    const p = railingPosts(r.runFt);
    const h = railingHeights(r.dropFt);
    const spacingFt = qFloor(qDiv(p.spacingHalfIn, Q(12n)));
    const spacingRemIn = qSub(p.spacingHalfIn, Q(spacingFt * 12n));
    const spacingText = `${spacingFt} ft ${qFixed(spacingRemIn, spacingRemIn.den === 1n ? 0 : 1)} in`;
    const head = [
      '<tr><th scope="row">Run length</th><td>14 ft 0 in</td></tr>',
      `<tr><th scope="row">Posts<span class="bu-sub">one at each end, plus posts between so no gap is over 6 ft</span></th><td>${p.posts} posts</td></tr>`,
      `<tr><th scope="row">Spaces between posts<span class="bu-sub">14 ft ÷ ${p.spaces} spaces, nearest half inch</span></th><td>${p.spaces} spaces of ${esc(spacingText)}</td></tr>`,
      `<tr><th scope="row">Heights<span class="bu-sub">drop of 4 ft, up to 6 ft band</span></th><td>${h.railingIn} in railing / ${h.postIn} in posts</td></tr>`,
    ];
    const priced = houseBuildUpRows(r.runFt, r.rateCents, r.rateWord, pricing,
      qFixed(r.runFt, 2) + ' ft', 'example railing rate including posts, before markups and tax',
      'quantity × rate: ' + qFixed(r.runFt, 0) + ' × ' + fmtCents(r.rateCents));
    const rows = head.concat(priced.rows);
    return `<div class="bu-wrap"><table class="buildup"><caption class="sr-only">Railing post count and price build-up</caption><tbody>${rows.join('')}</tbody></table></div>` +
      `<p class="panel-note">Customer sees one line: porch railing, 14 ft with ${p.posts} posts, <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax. Anchors are not in this price. The installer supplies them.</p>`;
  }


  /* ---------- rest of the house: worked examples, same build-up ---------- */

  // One made-up example house, 12 m by 10 m in plan, so the quantities tie
  // together and can be checked by hand. Every rate is an example, not a
  // price list. Each panel stands alone with its own mobilisation, except
  // the summary, where mobilisation is charged once. The materials panel is
  // a quantity and cost check only: it is not added into the summary, so no
  // dollar is counted twice. The held services example is not in the
  // summary either, because a held price does not go out.
  const HOUSE_TRADES = Object.freeze({
    ceiling: Object.freeze({ lengthM: Q(12n), widthM: Q(10n), rateCents: 4500n, rateWord: 'per m²' }),
    roof: Object.freeze({
      lengthM: Q(12n), widthM: Q(10n), rise: Q(5n), run: Q(12n), slope: Q(13n),
      rateCents: 9500n, rateWord: 'per m²',
    }),
    counted: Object.freeze([
      Object.freeze({ label: 'Internal doors, supplied', detail: '6 doors from the floor plan example: hall, bedrooms, bathroom', count: 6n, rateCents: 45000n, rateWord: 'each' }),
      Object.freeze({ label: 'Windows, supplied', detail: '8 windows from the elevations example, all one size', count: 8n, rateCents: 65000n, rateWord: 'each' }),
      Object.freeze({ label: 'Stair flight, supplied', detail: '1 straight flight from the stair section example', count: 1n, rateCents: 280000n, rateWord: 'per flight' }),
      Object.freeze({ label: 'Light fittings, supplied', detail: '4 feature fittings from the electrical sheet example; the other 8 light points take plain fittings that are not priced here, and all wiring is in the electrical panel', count: 4n, rateCents: 18000n, rateWord: 'each' }),
    ]),
    materials: Object.freeze([
      Object.freeze({ label: 'Concrete', detail: 'slab 12 m × 10 m × 0.15 m thick = 18.00 m³', qty: Q(18n), qtyText: '18.00 m³', rateCents: 22000n, rateWord: 'per m³' }),
      Object.freeze({ label: 'Wall studs', detail: '60 m of wall in the example takeoff, at 0.4 m spacing: 60 ÷ 0.4 = 150 spaces, plus 1 end stud = 151 studs', qty: Q(151n), qtyText: '151 studs', rateCents: 1200n, rateWord: 'each' }),
      Object.freeze({ label: 'Drywall sheets', detail: 'wall faces 180 m² in the example takeoff + ceiling 120 m² = 300 m²; one sheet 1.2 m × 2.4 m = 2.88 m²; 300 ÷ 2.88 = 104.17 sheets, rounded up', qty: Q(105n), qtyText: '105 sheets', rateCents: 2800n, rateWord: 'per sheet' }),
      Object.freeze({ label: 'Flooring material', detail: 'floor 120 m² less 20 m² wet areas = 100.00 m²', qty: Q(100n), qtyText: '100.00 m²', rateCents: 5500n, rateWord: 'per m²' }),
      Object.freeze({ label: 'Roofing bundles', detail: 'sloped roof 130 m²; one bundle covers 3 m²; 130 ÷ 3 = 43.33 bundles, rounded up', qty: Q(44n), qtyText: '44 bundles', rateCents: 4500n, rateWord: 'per bundle' }),
      Object.freeze({ label: 'Paint', detail: '300 m² of wall and ceiling, 2 coats = 600 m² to cover; 1 litre covers 10 m²; 600 ÷ 10 = 60 litres', qty: Q(60n), qtyText: '60 litres', rateCents: 1800n, rateWord: 'per litre' }),
    ]),
    // Services in detail, at Shahid's request: the old 40 electrical points
    // and 8 plumbing points are now counted out line by line, so Shahid and
    // Ahraz can check the counts room by room. Cable and pipe are priced on
    // their own lines, not hidden inside the point rates, so each dollar is
    // counted once. Lengths come from stated example layout assumptions.
    electrical: Object.freeze([
      Object.freeze({ label: 'Light points', detail: '12 lights counted by room: kitchen 3, living 3, dining 1, bedrooms 2, bathroom 1, hall 1, porch 1', count: 12n, rateCents: 9500n, rateWord: 'per point' }),
      Object.freeze({ label: 'Switches', detail: '10 switches counted by room: kitchen 2, living 2, dining 1, bedrooms 2, bathroom 1, hall 1, porch 1; switch plates included', count: 10n, rateCents: 6500n, rateWord: 'per switch' }),
      Object.freeze({ label: 'Sockets', detail: '18 sockets counted by room: kitchen 6, living 6, dining 2, bedrooms 4; socket plates included', count: 18n, rateCents: 8500n, rateWord: 'per socket' }),
      Object.freeze({ label: 'Lighting cable', detail: 'lights and switches are 12 + 10 = 22 points; example layout allows an average run of 6 m per point: 22 × 6 m = 132 m', qty: Q(132n), qtyText: '132 m', rateCents: 400n, rateWord: 'per metre' }),
      Object.freeze({ label: 'Socket cable', detail: '18 sockets; example layout allows an average run of 8 m per socket: 18 × 8 m = 144 m; total cable in this panel 132 + 144 = 276 m', qty: Q(144n), qtyText: '144 m', rateCents: 500n, rateWord: 'per metre' }),
      Object.freeze({ label: 'Consumer board', detail: '1 board at the hall cupboard in the example layout, supplied and installed', count: 1n, rateCents: 65000n, rateWord: 'each' }),
      Object.freeze({ label: 'Breakers', detail: '8 breakers in the board: 2 lighting, 3 socket, 1 kitchen, 1 bathroom, 1 spare', count: 8n, rateCents: 3500n, rateWord: 'each' }),
    ]),
    plumbing: Object.freeze([
      Object.freeze({ label: 'Kitchen sink with tap', detail: '1 sink and 1 tap in the kitchen, supplied and installed', count: 1n, rateCents: 45000n, rateWord: 'each' }),
      Object.freeze({ label: 'Dishwasher connection', detail: '1 connection point in the kitchen; the dishwasher itself is not in this price', count: 1n, rateCents: 25000n, rateWord: 'each' }),
      Object.freeze({ label: 'Toilets', detail: '2 toilets: 1 bathroom, 1 separate toilet room, supplied and installed', count: 2n, rateCents: 55000n, rateWord: 'each' }),
      Object.freeze({ label: 'Basins with taps', detail: '2 basins and 2 taps: 1 bathroom, 1 separate toilet room', count: 2n, rateCents: 40000n, rateWord: 'each' }),
      Object.freeze({ label: 'Shower with mixer tap', detail: '1 shower and 1 mixer tap in the bathroom; screen and tray included', count: 1n, rateCents: 70000n, rateWord: 'each' }),
      Object.freeze({ label: 'Bath with tap', detail: '1 bath and 1 tap in the bathroom, supplied and installed', count: 1n, rateCents: 80000n, rateWord: 'each' }),
      Object.freeze({ label: 'Cold supply pipe', detail: 'example layout runs: kitchen 10 m, bathroom 12 m, toilet room 6 m, laundry point 8 m; 10 + 12 + 6 + 8 = 36 m', qty: Q(36n), qtyText: '36 m', rateCents: 1800n, rateWord: 'per metre' }),
      Object.freeze({ label: 'Hot supply pipe', detail: 'example layout runs: kitchen 8 m, bathroom 12 m, toilet room 4 m, laundry point 4 m; 8 + 12 + 4 + 4 = 28 m; total supply pipe 36 + 28 = 64 m', qty: Q(28n), qtyText: '28 m', rateCents: 1800n, rateWord: 'per metre' }),
      Object.freeze({ label: 'Valves and fittings', detail: '16 in the example layout: 8 fixture valves, 4 branch tees, 4 elbows and joiners', count: 16n, rateCents: 2500n, rateWord: 'each' }),
    ]),
    drainage: Object.freeze([
      Object.freeze({ label: 'Waste pipe from fixtures', detail: 'example layout runs: kitchen sink and dishwasher 6 m, basins 6 m, shower 4 m, bath 4 m, laundry point 4 m; 6 + 6 + 4 + 4 + 4 = 24 m', qty: Q(24n), qtyText: '24 m', rateCents: 2200n, rateWord: 'per metre' }),
      Object.freeze({ label: 'Soil pipe from toilets', detail: '2 toilets, example layout allows 4 m each to the stack: 2 × 4 m = 8 m', qty: Q(8n), qtyText: '8 m', rateCents: 3500n, rateWord: 'per metre' }),
      Object.freeze({ label: 'Soil stack', detail: '1 vertical stack, 6 m in the example layout, from the bathroom down to the main drain', qty: Q(6n), qtyText: '6 m', rateCents: 4500n, rateWord: 'per metre' }),
      Object.freeze({ label: 'Vent pipe', detail: '1 vent, 6 m in the example layout, from the stack up through the roof', qty: Q(6n), qtyText: '6 m', rateCents: 2800n, rateWord: 'per metre' }),
      Object.freeze({ label: 'Main drain to outside point', detail: '12 m in the example layout, laid at a fall of 1 in 60, so it drops 12 ÷ 60 = 0.20 m over the run; trench digging and backfill are not in this price', qty: Q(12n), qtyText: '12 m', rateCents: 5500n, rateWord: 'per metre' }),
      Object.freeze({ label: 'Inspection and cleanout points', detail: '3 points: at the stack base, at the main drain bend, and at the outside point', count: 3n, rateCents: 9000n, rateWord: 'each' }),
    ]),
    heating: Object.freeze([
      Object.freeze({ label: 'Heating and cooling outlets', detail: '6 supply outlets with duct runs from the mechanical sheet example', count: 6n, rateCents: 42000n, rateWord: 'per outlet' }),
    ]),
    heldServices: Object.freeze({
      label: 'Basement bathroom rough-in',
      detail: '1 provisional item, counted from the basement plan example',
      count: 1n, rateCents: 180000n, rateWord: 'per item',
      question: 'The mechanical sheet for the basement is missing, and the drain route is not shown. Which route does the drain take, and where does it connect?',
    }),
  });

  function lineBaseCents(lines) {
    let total = 0n;
    for (const l of lines) {
      const qty = l.count !== undefined ? Q(l.count) : l.qty;
      const cents = qMul(qty, Q(l.rateCents));
      if (cents.den !== 1n) throw new RangeError('example line does not land on a whole cent: ' + l.label);
      total += cents.num;
    }
    return total;
  }

  function ceilingAreaM2(c) { return qMul(c.lengthM, c.widthM); }
  function roofPlanAreaM2(r) { return qMul(r.lengthM, r.widthM); }
  function roofSlopedAreaM2(r) { return qMul(roofPlanAreaM2(r), qDiv(r.slope, r.run)); }

  /** Build-up rows from a base amount in cents, for multi-line panels. */
  function baseBuildUpRows(baseCents, pricing, baseLabel, baseNote) {
    const b = priceBuildUp(ONE, baseCents, pricing);
    const pr = pricingOf(pricing);
    const rows = [
      `<tr class="bu-base"><th scope="row">${esc(baseLabel)}<span class="bu-sub">${esc(baseNote)}</span></th><td>${esc(fmtCents(b.baseCents))}</td></tr>`,
    ];
    MARKUP_STEPS.forEach((m, i) => {
      rows.push(`<tr><th scope="row">+ ${esc(m.label)} ${esc(pctStr(pr[m.key]))}%</th>` +
        `<td>+${esc(fmtCents(b.steps[i].effectCents))}<span class="bu-sub">running total ${esc(fmtCents(b.steps[i].subtotalCents))}</span></td></tr>`);
    });
    rows.push(`<tr><th scope="row">+ Mobilisation<span class="bu-sub">flat fee to bring crew and equipment to site</span></th><td>+${esc(fmtCents(b.mobilisationCents))}</td></tr>`);
    rows.push(`<tr class="bu-total"><th scope="row">Total</th><td>${esc(fmtCents(b.totalCents))}</td></tr>`);
    return { buildUp: b, rows };
  }

  function itemRows(lines) {
    return lines.map((l) => {
      const qty = l.count !== undefined ? Q(l.count) : l.qty;
      const qtyText = l.qtyText || String(l.count);
      const lineCents = qMul(qty, Q(l.rateCents)).num;
      return `<tr><th scope="row">${esc(l.label)}<span class="bu-sub">${esc(l.detail)}</span></th>` +
        `<td>${esc(qtyText)} × ${esc(fmtCents(l.rateCents))} ${esc(l.rateWord)}<span class="bu-sub">= ${esc(fmtCents(lineCents))}</span></td></tr>`;
    });
  }

  function houseTable(caption, rows, note) {
    return `<div class="bu-wrap"><table class="buildup"><caption class="sr-only">${esc(caption)}</caption><tbody>${rows.join('')}</tbody></table></div>` + note;
  }

  function renderHouseCeiling(pricing) {
    const c = HOUSE_TRADES.ceiling;
    const area = ceilingAreaM2(c);
    const head = [
      `<tr><th scope="row">Room size in plan<span class="bu-sub">the whole example house, 12 m × 10 m</span></th><td>12 m × 10 m</td></tr>`,
      `<tr class="bu-base"><th scope="row">Ceiling area to price<span class="bu-sub">12 × 10, no openings taken out in this example</span></th><td>${esc(qFixed(area, 2))} m²</td></tr>`,
    ];
    const priced = houseBuildUpRows(area, c.rateCents, c.rateWord, pricing,
      qFixed(area, 2) + ' m²', 'example ceiling finish rate, supplied and installed, before markups and tax',
      'quantity × rate: ' + qFixed(area, 2) + ' × ' + fmtCents(c.rateCents));
    return houseTable('Ceiling quantity and price build-up', head.concat(priced.rows.slice(1)),
      `<p class="panel-note">Customer sees one line: ceiling finish, ${esc(qFixed(area, 2))} m², <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax.</p>`);
  }

  function renderHouseRoof(pricing) {
    const r = HOUSE_TRADES.roof;
    const plan = roofPlanAreaM2(r);
    const sloped = roofSlopedAreaM2(r);
    const head = [
      `<tr><th scope="row">Roof size in plan<span class="bu-sub">12 m × 10 m, measured flat from above</span></th><td>${esc(qFixed(plan, 2))} m²</td></tr>`,
      `<tr><th scope="row">Pitch<span class="bu-sub">rises 5 for every 12 across, so the sloped length is 13 for every 12 across</span></th><td>5 up in 12 across</td></tr>`,
      `<tr><th scope="row">Pitch factor<span class="bu-sub">13 ÷ 12 = 1.0833, shown rounded; the area below uses the exact fraction</span></th><td>13/12</td></tr>`,
      `<tr class="bu-base"><th scope="row">Sloped roof area to price<span class="bu-sub">120.00 × 13 ÷ 12, exact, no rounding needed</span></th><td>${esc(qFixed(sloped, 2))} m²</td></tr>`,
    ];
    const priced = houseBuildUpRows(sloped, r.rateCents, r.rateWord, pricing,
      qFixed(sloped, 2) + ' m²', 'example roof covering rate, supplied and installed, before markups and tax',
      'quantity × rate: ' + qFixed(sloped, 2) + ' × ' + fmtCents(r.rateCents));
    return houseTable('Roof quantity and price build-up', head.concat(priced.rows.slice(1)),
      `<p class="panel-note">Customer sees one line: roof covering, ${esc(qFixed(sloped, 2))} m² sloped area, <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax. Overhangs, ridges and flashing are not in this example.</p>`);
  }

  function renderHouseCounted(pricing) {
    const lines = HOUSE_TRADES.counted;
    const base = lineBaseCents(lines);
    const priced = baseBuildUpRows(base, pricing, 'Base amount', 'the four supply lines above added together, before markups and tax');
    return houseTable('Counted items and price build-up', itemRows(lines).concat(priced.rows),
      `<p class="panel-note">Customer sees one line: doors, windows, stair and light fittings supplied, <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax. Supply is separate from the wall example: openings come out of the wall area, and the door and window units themselves are priced here, so nothing is charged twice and nothing is missed.</p>`);
  }

  function renderHouseMaterials(pricing) {
    const lines = HOUSE_TRADES.materials;
    const base = lineBaseCents(lines);
    const priced = baseBuildUpRows(base, pricing, 'Base amount', 'the six material lines above added together, before markups and tax');
    return houseTable('Material quantities and cost build-up', itemRows(lines).concat(priced.rows),
      `<p class="panel-note">This panel is a quantity and cost check, so the contractor can see what to order and what it should cost: <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax, standing alone. It is <strong>not</strong> added into the summary below. Some of these materials sit inside the supply-and-install rates above, and the rest need their own install lines on a real job. Adding this panel as well would count dollars twice. Cable and pipe are not in this panel either: they are priced on their own lines in the electrical, plumbing and drainage panels below. Sheets and bundles are rounded up to whole units. The waste percentage in the build-up is the only waste allowance; no extra waste quantity is hidden in the counts.</p>`);
  }

  /** Base for all services in detail: electrical + plumbing + drainage + heating. */
  function servicesBaseCents() {
    return lineBaseCents(HOUSE_TRADES.electrical) + lineBaseCents(HOUSE_TRADES.plumbing) +
      lineBaseCents(HOUSE_TRADES.drainage) + lineBaseCents(HOUSE_TRADES.heating);
  }

  function renderHouseElectrical(pricing) {
    const lines = HOUSE_TRADES.electrical;
    const base = lineBaseCents(lines);
    const priced = baseBuildUpRows(base, pricing, 'Base amount', 'the seven electrical lines above added together, before markups and tax');
    const head = [
      `<tr><th scope="row">Points counted<span class="bu-sub">12 lights + 10 switches + 18 sockets, counted by room below</span></th><td>40 points</td></tr>`,
    ];
    return houseTable('Electrical wiring count and price build-up', head.concat(itemRows(lines), priced.rows),
      `<p class="panel-note">Customer sees one line: electrical wiring, 40 points and 276 m of cable, <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax. Point rates cover the point and its plate. Cable, board and breakers are priced on their own lines, so nothing is hidden and nothing is counted twice. Light fittings are not in this panel: 4 feature fittings are in counted items, and plain fittings for the other 8 light points are not priced in this example. This is a worked example from a stated layout, not a takeoff. A real house needs its electrical sheet, local code checks, and a finished quote before this pattern is trusted.</p>`);
  }

  function renderHousePlumbing(pricing) {
    const lines = HOUSE_TRADES.plumbing;
    const base = lineBaseCents(lines);
    const priced = baseBuildUpRows(base, pricing, 'Base amount', 'the nine plumbing lines above added together, before markups and tax');
    const head = [
      `<tr><th scope="row">Fixtures counted<span class="bu-sub">kitchen sink, dishwasher point, 2 toilets, 2 basins, shower, bath</span></th><td>8 fixtures</td></tr>`,
      `<tr><th scope="row">Taps counted<span class="bu-sub">kitchen 1, basins 2, shower mixer 1, bath 1; each tap is inside its fixture line</span></th><td>5 taps</td></tr>`,
    ];
    return houseTable('Plumbing fixtures, taps, pipe and price build-up', head.concat(itemRows(lines), priced.rows),
      `<p class="panel-note">Customer sees one line: plumbing, 8 fixtures, 5 taps and 64 m of supply pipe, <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax. Fixture lines include their taps. Pipe, valves and fittings are priced on their own lines. The dishwasher itself and any water heater are not in this price. This is a worked example from a stated layout, not a takeoff. A real house needs its plumbing sheet, local code checks, and a finished quote before this pattern is trusted.</p>`);
  }

  function renderHouseDrainage(pricing) {
    const lines = HOUSE_TRADES.drainage;
    const base = lineBaseCents(lines);
    const priced = baseBuildUpRows(base, pricing, 'Base amount', 'the six drainage lines above added together, before markups and tax');
    const head = [
      `<tr><th scope="row">Drainage route<span class="bu-sub">every fixture to the stack, then one main drain to the outside point, as drawn in the example layout</span></th><td>route shown</td></tr>`,
    ];
    return houseTable('Drainage pipe, stack, vent and price build-up', head.concat(itemRows(lines), priced.rows),
      `<p class="panel-note">Customer sees one line: drainage as routed in the example, <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax. Pipe rates include the pipe and installing it. Trench digging, backfill and any connection fee outside the house are not in this price. If the drain route is not shown on a sheet, it is never guessed: that part is held, provisional and do not submit, as the basement panel below shows. A real house needs its drainage sheet, local code checks, and a finished quote before this pattern is trusted.</p>`);
  }

  function renderHouseHeating(pricing) {
    const lines = HOUSE_TRADES.heating;
    const base = lineBaseCents(lines);
    const priced = baseBuildUpRows(base, pricing, 'Base amount', 'the heating and cooling line above, before markups and tax');
    return houseTable('Heating and cooling outlets and price build-up', itemRows(lines).concat(priced.rows),
      `<p class="panel-note">Customer sees one line: heating and cooling outlets as counted, <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax. The heating and cooling unit itself is not in this example. Electrical, plumbing, drainage and heating together come to a base of ${esc(fmtCents(servicesBaseCents()))} before markups, and that base is the services line in the summary below, with mobilisation charged once there.</p>`);
  }

  function renderHouseHeldServices(pricing) {
    const h = HOUSE_TRADES.heldServices;
    const base = lineBaseCents([h]);
    const priced = baseBuildUpRows(base, pricing, 'Provisional base amount', 'before markups and tax; provisional because the question below is unanswered');
    const rows = [
      `<tr><th scope="row">Problem found<span class="bu-sub">a sheet is missing, so this part cannot be priced for the customer yet</span></th><td>ON HOLD</td></tr>`,
    ].concat(itemRows([h]), priced.rows.slice(0, -1), [
      `<tr class="bu-total"><th scope="row">Provisional total<span class="bu-sub">for the contractor only</span></th><td>${esc(fmtCents(priced.buildUp.totalCents))}</td></tr>`,
    ]);
    return houseTable('Held services example, provisional price build-up', rows,
      `<p class="panel-note"><strong>PROVISIONAL - DO NOT SUBMIT UNTIL THIS IS RESOLVED.</strong> Question to answer: ${esc(h.question)}</p>` +
      `<p class="panel-note">Customer quote for this item: <strong>WITHHELD</strong>. The customer is not shown a price until the missing sheet arrives and the route is confirmed. This provisional total is not in the summary below.</p>`);
  }

  /** Summary lines: each priced example once, at base, before markups. */
  function houseSummaryLines() {
    const wNet = wallNetAreaM2(HOUSE_EXAMPLES.walls);
    return [
      { label: 'Wall finish', detail: 'net wall area 30.30 m² at the example rate', baseCents: priceBuildUp(wNet, HOUSE_EXAMPLES.walls.rateCents, null).baseCents },
      { label: 'Porch railing', detail: '14 ft run with 4 posts at the example rate', baseCents: priceBuildUp(HOUSE_EXAMPLES.railing.runFt, HOUSE_EXAMPLES.railing.rateCents, null).baseCents },
      { label: 'Ceiling finish', detail: '120.00 m² at the example rate', baseCents: priceBuildUp(ceilingAreaM2(HOUSE_TRADES.ceiling), HOUSE_TRADES.ceiling.rateCents, null).baseCents },
      { label: 'Roof covering', detail: '130.00 m² sloped area at the example rate', baseCents: priceBuildUp(roofSlopedAreaM2(HOUSE_TRADES.roof), HOUSE_TRADES.roof.rateCents, null).baseCents },
      { label: 'Counted items supplied', detail: 'doors, windows, stair flight and light fittings', baseCents: lineBaseCents(HOUSE_TRADES.counted) },
      { label: 'Services in detail', detail: 'electrical wiring, plumbing, drainage and heating and cooling, counted line by line above', baseCents: servicesBaseCents() },
    ];
  }

  function renderHouseSummary(pricing) {
    const lines = houseSummaryLines();
    const base = lines.reduce((sum, l) => sum + l.baseCents, 0n);
    const priced = baseBuildUpRows(base, pricing, 'Base subtotal', 'the six priced lines above added together, before markups and tax');
    const rows = lines.map((l) =>
      `<tr><th scope="row">${esc(l.label)}<span class="bu-sub">${esc(l.detail)}</span></th><td>${esc(fmtCents(l.baseCents))}</td></tr>`
    ).concat(priced.rows);
    return houseTable('Combined example summary build-up', rows,
      `<p class="panel-note">Combined example total: <strong class="mono">${esc(fmtCents(priced.buildUp.totalCents))}</strong> including tax, with mobilisation charged once. Each dollar is counted once: the materials check panel and the held basement item are left out, for the reasons stated in those panels.</p>` +
      `<p class="panel-note">What this is: worked examples proving the same line-by-line calculation for each trade, with example rates. The wall line is one wall and the railing line is one run, so this combined total is not the price of a whole house. What this is not: a bid, and not a takeoff from real drawings. Before any trade here is trusted on a live job, it is checked against real drawings and a finished quote for that trade.</p>`);
  }

  const HOUSE_PANELS = Object.freeze([
    ['house-ceiling-body', renderHouseCeiling],
    ['house-roof-body', renderHouseRoof],
    ['house-counted-body', renderHouseCounted],
    ['house-materials-body', renderHouseMaterials],
    ['house-electrical-body', renderHouseElectrical],
    ['house-plumbing-body', renderHousePlumbing],
    ['house-drainage-body', renderHouseDrainage],
    ['house-heating-body', renderHouseHeating],
    ['house-held-body', renderHouseHeldServices],
    ['house-summary-body', renderHouseSummary],
  ]);

  function renderChecks(res) {
    const failed = new Set(res.exact.classes);
    const items = HAZARD_CLASSES.map((c) => `<li class="${failed.has(c) ? 'trace-fail' : 'trace-pass'}"><span>${esc(PLAIN_CHECKS[c])}</span>` +
      `<span class="trace-state">${failed.has(c) ? 'Problem found' : 'Pass'}</span></li>`).join('');
    const verdict = res.exact.verdict === 'CERTIFIED'
      ? '<p class="checks-out checks-ok">All six drawing checks pass, so the price can go out.</p>'
      : `<p class="checks-out checks-hold">${failed.size > 1 ? failed.size + ' checks found a problem' : 'One check found a problem'}, so the customer quote is held. Do not submit until the question is answered.</p>`;
    return `<ul class="trace-classes checks">${items}</ul>${verdict}` +
      '<p class="panel-note">Curved walls get a seventh check before pricing. Every drawing in this demo uses straight lines, so that check has nothing to do here.</p>';
  }

  function renderWitnesses(res) {
    const ex = res.exact;
    if (!ex.hazards.length) {
      return '<p class="panel-note">All six ambiguity classes pass on this straight-line sheet. The Kantorovich gate holds (h = 0, zero curved primitives) and the cent interval is a single point.</p>';
    }
    return `<ol class="witness">${ex.hazards.map((h) =>
      `<li><span class="mono cls">${esc(h.cls)}</span><span>${esc(h.detail)}</span>${h.question ? `<span class="question">Estimator question: ${esc(h.question)}</span>` : ''}</li>`).join('')}</ol>`;
  }

  function renderTrace(res) {
    const ex = res.exact;
    const byClass = {};
    ex.hazards.forEach((h) => { byClass[h.cls] = (byClass[h.cls] || 0) + 1; });
    const nPts = ex.regions.reduce((n, r) => n + r.region.vertices.length, 0) + ex.chains.reduce((n, c) => n + c.chain.pts.length, 0);
    const nSeg = ex.stage2.primitives;
    const s1 = HAZARD_CLASSES.map((c) => `<li class="${byClass[c] ? 'trace-fail' : 'trace-pass'}"><span class="mono">${c}</span>` +
      `<span class="trace-state">${byClass[c] ? byClass[c] + ' witness' + (byClass[c] > 1 ? 'es' : '') : 'pass'}</span></li>`).join('');
    const s3 = ex.stage3
      ? `|Q<sub>max</sub> − Q<sub>min</sub>| = ${esc(qFrac(ex.stage3.spreadCents))}¢ ≤ 1¢ · same cent: ${ex.stage3.sameCent ? 'yes' : 'no'}`
      : 'not reached: held at Stage 1';
    return `<ol class="trace">
      <li class="trace-pass"><span class="trace-k">Input</span><span>${nPts} PointQ · ${nSeg} SegmentQ · frame ${esc(FRAMES[res.frame].label)}</span></li>
      <li class="${ex.hazards.length ? 'trace-fail' : 'trace-pass'}"><span class="trace-k">Stage 1 · 6-class audit</span><ul class="trace-classes">${s1}</ul></li>
      <li class="trace-pass"><span class="trace-k">Stage 2 · Newton–Kantorovich</span><span>${ex.stage2.curved} curved primitives · h = β·η·L = ${esc(qFrac(ex.stage2.h))} ≤ 1/2</span></li>
      <li class="${ex.stage3 ? 'trace-pass' : 'trace-skip'}"><span class="trace-k">Stage 3 · interval pricing</span><span>${s3}</span></li>
    </ol>`;
  }

  function renderReadout(res) {
    const ex = res.exact, fl = res.float, dr = res.drift;
    const unit = UNIT_LABEL[ex.skuUnit];
    const rows = [];
    const off = ex.offset;
    rows.push(['Frame origin', `<span class="mono">(${esc(groupDigits(off.x.num.toString()))}, ${esc(groupDigits(off.y.num.toString()))})</span>`]);
    rows.push(['2A exact numerator / denominator', `<span class="mono">${esc(minus(groupDigits(ex.twiceArea.num.toString())))} / ${esc(groupDigits(ex.twiceArea.den.toString()))}</span>`]);
    rows.push(['2A binary64', `<span class="mono">${esc(minus(String(fl.twice)))}</span>`]);
    const mp = ex.regions.reduce((m, r) => (qCmp(r.maxProduct, m) > 0 ? r.maxProduct : m), ZERO);
    const mpInt = qFloor(mp);
    const bits = mpInt > 0n ? mpInt.toString(2).length : 0;
    const ulp = bits > 53 ? (2n ** BigInt(bits - 53)).toString() : '≤ 1';
    rows.push(['Largest Shoelace product |x·y|', `<span class="mono">${esc(qFixed(mp, 0))}</span> <span class="muted">= ${esc(qFixed(qDiv(mp, Q(2n ** 53n)), 2))} × 2<sup>53</sup>; binary64 spacing there: ${esc(ulp)}</span>`]);
    if (ex.lobes) rows.push(['Lobe areas (exact)', `${fracHTML(ex.lobes[0])} m² and ${fracHTML(ex.lobes[1])} m²`]);
    for (const h of ex.hazards) {
      if (h.kind === 'gap') rows.push(['Squared corner gap', `${fracHTML(h.break.gap2)} m² <span class="muted">at ${esc(ptStr(h.break.from))} → ${esc(ptStr(h.break.to))}</span>`]);
      if (h.kind === 'crossing' && h.crossing.point) rows.push(['Exact crossing point', `<span class="mono">${esc(ptStr(h.crossing.point))}</span>`]);
      if (h.kind === 'overlap') rows.push(['Double-counted strip', `${fracHTML(qMul(h.area, qMul(ex.scale, ex.scale)))} m²`]);
      if (h.kind === 'scale') rows.push(['Scale witness', `${fracHTML(h.check.calloutM)} m vs ${h.check.lengthM ? fracHTML(h.check.lengthM) : '—'} m · rel ${h.check.rel ? fracHTML(h.check.rel) : '—'}`]);
    }
    rows.push([`Exact reference quantity${ex.verdict === 'CERTIFIED' ? '' : ' (not released)'}`, `<span class="mono">${esc(qFixed(ex.refQty, 4))} ${unit}</span>${ex.refQty.den !== 1n && String(ex.refQty.den).length < 16 ? ` <span class="muted mono">= ${esc(qFrac(ex.refQty))}</span>` : ''}`]);
    if (ex.refQuote) rows.push(['Exact pre-rounding line cents', `${fracHTML(ex.refQuote.preRounding)} → <span class="mono">${esc(groupDigits(ex.refQuote.lineCents.toString()))}¢</span> + ${esc(groupDigits(res.pricing.mobilisationCents.toString()))}¢ mobilisation`]);

    const orientTable = res.orient.length ? `<table class="orient"><caption>orient2d at audited vertex triples</caption>
      <thead><tr><th scope="col">Triple</th><th scope="col">Exact BigInt</th><th scope="col">binary64</th><th scope="col">Status</th></tr></thead><tbody>
      ${res.orient.map((o) => `<tr class="${o.flip ? 'row-fault' : ''}"><th scope="row" class="mono">${esc(o.label)}</th>
        <td class="mono">${esc(minus(qFrac(o.exact)))}</td><td class="mono">${esc(minus(String(o.float)))}</td>
        <td>${o.flip ? `<span class="tag tag-fault">sign ${signGlyph(o.exactSign)} → ${signGlyph(o.floatSign)}</span>` : o.pinch ? '<span class="tag tag-warn">pinch</span>' : '<span class="tag tag-ok">agree</span>'}</td></tr>`).join('')}
      </tbody></table>` : '';

    const pct = Number.isFinite(dr.pct) ? (dr.pct >= 0 ? '+' : '−') + fmtNum(Math.abs(dr.pct), 2) + ' %' : '—';
    const driftCls = Math.abs(dr.qty) < 1e-9 ? 'ok' : 'fault';
    const driftHTML = `<div class="drift">
      <div class="drift-cell"><span class="drift-k">Δ quantity</span><span class="drift-v ${driftCls}">${esc((dr.qty >= 0 ? '+' : '−') + fmtNum(Math.abs(dr.qty), 2))} ${unit}</span></div>
      <div class="drift-cell"><span class="drift-k">Δ relative</span><span class="drift-v ${driftCls}">${esc(pct)}</span></div>
      <div class="drift-cell"><span class="drift-k">Δ quote</span><span class="drift-v ${Math.abs(dr.dollars) < 0.005 ? 'ok' : 'fault'}">${Number.isFinite(dr.dollars) ? esc((dr.dollars >= 0 ? '+' : '−') + fmtDollars(Math.abs(dr.dollars))) : '—'}</span></div>
      ${res.scenario.id === 's6' ? `<div class="drift-cell"><span class="drift-k">Quantity under-read factor</span><span class="drift-v fault">${esc(fmtNum(dr.factor, 2))}×</span></div>`
        : res.scenario.id === 's4' ? `<div class="drift-cell"><span class="drift-k">Released on an open boundary</span><span class="drift-v fault">${esc(fmtDollars(fl.quote.total))}</span></div>` : ''}
    </div>
    <p class="drift-note">binary64 result minus the exact reference quantity priced by the same exact formula. ${ex.verdict === 'CERTIFIED' ? 'Here the reference is the certified quote.' : 'On HOLD the reference resolves the hazard one way for comparison only; no figure is released.'}</p>`;

    return `<dl class="readout">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join('')}</dl>${orientTable}${driftHTML}`;
  }

  const LEGENDS = {
    base: [['sw-region', 'Area being priced'], ['sw-vertex', 'Corner point']],
    s2: [['sw-chain', 'Coping line'], ['sw-chord', 'Straight line from a to c'], ['sw-fault', 'Point b: straight or a real bend?']],
    s3: [['sw-lobe-pos', 'One half of the bow tie'], ['sw-lobe-neg', 'Other half, which cancels part of the area'], ['sw-fault', 'Crossing lines and crossing point X']],
    s4: [['sw-open', 'Outline that does not close'], ['sw-fault', 'The 2 mm gap (close-up in Detail A)']],
    s5: [['sw-region-alt', 'Zone B'], ['sw-overlap', 'Strip counted twice'], ['sw-fault', 'Edge drawn twice']],
    s6: [['sw-fault', 'Printed size that disagrees'], ['sw-scale', 'Scale bar']],
  };

  function renderLegend(scn) {
    const items = LEGENDS.base.concat(LEGENDS[scn.id] || []);
    return items.map(([cls, txt]) => `<li><span class="sw ${cls}" aria-hidden="true"></span>${esc(txt)}</li>`).join('');
  }

  // Reading view: Plain English by default, Engineering for technical
  // readers. A ?view=engineering link wins, then the stored choice.
  function resolveView(param, stored) {
    if (param === 'plain' || param === 'engineering') return param;
    if (stored === 'plain' || stored === 'engineering') return stored;
    return 'plain';
  }

  function mountViewToggle(doc, win) {
    const btns = Array.from(doc.querySelectorAll('[data-view-btn]'));
    if (!btns.length) return;
    let stored = null;
    try { stored = win.localStorage.getItem('bqe-view'); } catch (e) { stored = null; }
    const param = new win.URLSearchParams(win.location.search).get('view');
    const apply = (view) => {
      doc.body.dataset.view = view;
      btns.forEach((b) => b.setAttribute('aria-pressed',
        b.dataset.viewBtn === view ? 'true' : 'false'));
    };
    apply(resolveView(param, stored));
    btns.forEach((b) => b.addEventListener('click', () => {
      apply(b.dataset.viewBtn);
      try { win.localStorage.setItem('bqe-view', b.dataset.viewBtn); } catch (e) { /* private mode */ }
    }));
  }

  // Panels power on as they scroll into view. Purely presentational: nothing
  // is hidden unless this runs, and reduced-motion readers skip it entirely.
  function mountReveal(doc, win) {
    if (!win.IntersectionObserver) return;
    if (win.matchMedia && win.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const els = Array.from(doc.querySelectorAll('.section-head, .card, .kpi, .cta'));
    const io = new win.IntersectionObserver((entries) => {
      entries.forEach((e) => {
        if (!e.isIntersecting) return;
        e.target.classList.add('in');
        io.unobserve(e.target);
      });
    }, { rootMargin: '0px 0px -6% 0px', threshold: 0.06 });
    els.forEach((el) => {
      const peers = el.parentElement ? Array.from(el.parentElement.children).filter((c) => c.classList.contains('card') || c.classList.contains('kpi')) : [];
      const i = peers.indexOf(el);
      if (i > 0) {
        el.style.transitionDelay = Math.min(i, 5) * 70 + 'ms';
        el.addEventListener('transitionend', () => { el.style.transitionDelay = ''; }, { once: true });
      }
      el.classList.add('rv');
      io.observe(el);
    });
  }

  function mount(doc, win) {
    const root = doc.getElementById('demo-app');
    if (!root) return;
    const $ = (sel) => root.querySelector(sel);
    const state = { id: 's1', frame: scenarioById('s1').defaultFrame, rateCents: 19500n, pricing: pricingOf(null) };
    const tabs = Array.from(root.querySelectorAll('[data-scenario]'));
    const frameBtns = Array.from(root.querySelectorAll('[data-frame]'));
    const rateInput = $('#rate-input');
    const rateMsg = $('#rate-msg');
    const svgHost = $('#demo-svg');
    let last = null, lastW = 0;
    const hostWidth = () => {
      const cs = win.getComputedStyle(svgHost);
      return Math.floor(svgHost.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)) || 640;
    };
    const drawSVG = () => { lastW = hostWidth(); svgHost.innerHTML = renderBlueprintSVG(last, { width: lastW }); };

    function update() {
      const res = runScenario(state.id, { frame: state.frame, rateCents: state.rateCents, pricing: state.pricing });
      last = res;
      const scn = res.scenario;
      tabs.forEach((t) => {
        const on = t.dataset.scenario === state.id;
        t.setAttribute('aria-selected', on ? 'true' : 'false');
        t.tabIndex = on ? 0 : -1;
      });
      frameBtns.forEach((b) => b.setAttribute('aria-pressed', b.dataset.frame === state.frame ? 'true' : 'false'));
      $('#demo-title').textContent = `Drawing ${scn.index} · ${scn.plainTitle}`;
      $('#demo-brief').textContent = scn.plainBrief;
      $('#demo-brief-tech').textContent = `${scn.title}. ${scn.brief}`;
      $('#demo-expect').textContent = 'Expected exact verdict: ' + scn.expect.join(' + ') + ' · documented frame: ' + FRAMES[scn.defaultFrame].label;
      drawSVG();
      $('#demo-legend').innerHTML = renderLegend(scn);
      $('#demo-checks').innerHTML = renderChecks(res);
      $('#demo-trace').innerHTML = renderTrace(res);
      $('#contractor-body').innerHTML = renderContractor(res);
      const houseWalls = doc.getElementById('house-walls-body');
      if (houseWalls) houseWalls.innerHTML = renderHouseWalls(state.pricing);
      const houseRailing = doc.getElementById('house-railing-body');
      if (houseRailing) houseRailing.innerHTML = renderHouseRailing(state.pricing);
      for (const [id, render] of HOUSE_PANELS) {
        const el = doc.getElementById(id);
        if (el) el.innerHTML = render(state.pricing);
      }
      const houseStatus = doc.getElementById('house-status');
      if (houseStatus) {
        const wNet = wallNetAreaM2(HOUSE_EXAMPLES.walls);
        const wTotal = priceBuildUp(wNet, HOUSE_EXAMPLES.walls.rateCents, state.pricing).totalCents;
        const rTotal = priceBuildUp(HOUSE_EXAMPLES.railing.runFt, HOUSE_EXAMPLES.railing.rateCents, state.pricing).totalCents;
        const sBase = houseSummaryLines().reduce((sum, l) => sum + l.baseCents, 0n);
        const sTotal = priceBuildUp(ONE, sBase, state.pricing).totalCents;
        houseStatus.textContent = `Wall example total ${fmtCents(wTotal)}. Railing example total ${fmtCents(rTotal)}. Combined house example total ${fmtCents(sTotal)}.`;
      }
      $('#customer-body').innerHTML = renderCustomer(res);
      $('#panel-float-body').innerHTML = renderUnchecked(res);
      $('#demo-witness').innerHTML = renderWitnesses(res);
      $('#demo-readout').innerHTML = renderReadout(res);
      $('#rate-note').textContent = scn.sku === 'CONC-SLAB-SQFT'
        ? 'Drawing 6 is priced per square foot at $17.25. Your m² price applies to drawings 1 to 5.'
        : 'Used for drawings 1 to 5. Markups and tax are added in your calculation below.';
      const top = res.readings.filter((r) => r.buildUp).map((r) => fmtCents(r.buildUp.totalCents));
      $('#demo-status').textContent = `Drawing ${scn.index}: ${res.exact.verdict === 'CERTIFIED'
        ? 'checked, customer quote ' + fmtCents(res.exact.quote.totalCents)
        : 'on hold, provisional total ' + top.join(' or ') + ', customer quote withheld'}. Unchecked example price: ${fmtDollars(res.float.quote.total)}.`;
    }

    tabs.forEach((t, i) => {
      t.addEventListener('click', () => {
        state.id = t.dataset.scenario;
        state.frame = scenarioById(state.id).defaultFrame;
        update();
      });
      t.addEventListener('keydown', (e) => {
        const k = e.key;
        let n = null;
        if (k === 'ArrowRight' || k === 'ArrowDown') n = (i + 1) % tabs.length;
        else if (k === 'ArrowLeft' || k === 'ArrowUp') n = (i - 1 + tabs.length) % tabs.length;
        else if (k === 'Home') n = 0;
        else if (k === 'End') n = tabs.length - 1;
        if (n !== null) { e.preventDefault(); tabs[n].focus(); tabs[n].click(); }
      });
    });
    frameBtns.forEach((b) => b.addEventListener('click', () => { state.frame = b.dataset.frame; update(); }));
    rateInput.addEventListener('input', () => {
      const c = parseRateCents(rateInput.value);
      if (c === null) {
        rateInput.setAttribute('aria-invalid', 'true');
        rateMsg.textContent = 'Enter a price above zero and up to 999,999.99, with at most two decimals, e.g. 195.00';
        return;
      }
      rateInput.removeAttribute('aria-invalid');
      rateMsg.textContent = '';
      state.rateCents = c;
      update();
    });
    // Contractor markups: every field recomputes every figure at once.
    const mkFields = [
      ['waste', parsePercent, 'a percentage from 0 to 100 with at most two decimals, e.g. 5'],
      ['overhead', parsePercent, 'a percentage from 0 to 100 with at most two decimals, e.g. 10'],
      ['profit', parsePercent, 'a percentage from 0 to 100 with at most two decimals, e.g. 8'],
      ['tax', parsePercent, 'a percentage from 0 to 100 with at most two decimals, e.g. 7'],
      ['mobilisationCents', parseMoneyCents, 'a dollar amount from 0 to 999,999.99 with at most two decimals, e.g. 250.00'],
    ];
    const mkMsg = $('#mk-msg');
    const bad = new Set();
    mkFields.forEach(([key, parse, hint]) => {
      const input = $('#mk-' + key);
      if (!input) return;
      input.addEventListener('input', () => {
        const v = parse(input.value);
        if (v === null) {
          input.setAttribute('aria-invalid', 'true');
          bad.add(key);
          mkMsg.textContent = `Enter ${hint}.`;
          return;
        }
        input.removeAttribute('aria-invalid');
        bad.delete(key);
        if (!bad.size) mkMsg.textContent = '';
        state.pricing = Object.assign({}, state.pricing, { [key]: v });
        update();
      });
    });
    let raf = 0;
    const onResize = () => {
      if (raf) return;
      raf = win.requestAnimationFrame(() => { raf = 0; if (last && Math.abs(hostWidth() - lastW) >= 4) drawSVG(); });
    };
    if (win.ResizeObserver) new win.ResizeObserver(onResize).observe(svgHost); else win.addEventListener('resize', onResize);
    // Tab badges come from the engine itself, not from the markup.
    root.querySelectorAll('[data-verdict]').forEach((el) => {
      const r = runScenario(el.dataset.verdict, { rateCents: state.rateCents });
      const n = r.exact.classes.length;
      el.textContent = r.exact.verdict === 'CERTIFIED' ? 'Ready to quote' : `On hold · ${n} problem${n > 1 ? 's' : ''}`;
      el.classList.toggle('tab-v-ok', r.exact.verdict === 'CERTIFIED');
      el.classList.toggle('tab-v-hold', r.exact.verdict !== 'CERTIFIED');
    });
    root.classList.add('is-live');
    update();
  }

  /* ------------------------------------------------------------------ *
   * 8. Exports (CommonJS guard for CI) and browser mount
   * ------------------------------------------------------------------ */

  const api = {
    Q, ZERO, ONE, qAdd, qSub, qMul, qDiv, qNeg, qAbs, qSign, qCmp, qEq, qFloor, qRoundHalfUp, qToNumber,
    qFrac, qFixed, qPow10, qSqrtExact, isqrtB, gcdB, fmtCents,
    PointQ, SegmentQ, orient2dBig, shoelaceTwiceAreaBig, segmentIntersectionBig, selfIntersectionsBig,
    chainClosureBig, pinchAuditBig, overlapBig, duplicateEdgesBig, pointInRingBig, clipConvexBig,
    shoelaceTwiceAreaF, orient2dF, quoteCentsExact, quoteFloat, parseRateCents, rateCard,
    priceBuildUp, parsePercent, parseMoneyCents, DEFAULT_PRICING, MARKUP_STEPS, uncrossRing,
    FOOT_M, SQFT_M2, FRAMES, TOL, HAZARD_CLASSES, SCENARIOS, runScenario, renderBlueprintSVG, resolveView,
    HOUSE_EXAMPLES, wallNetAreaM2, railingPosts, railingHeights, renderHouseWalls, renderHouseRailing,
    HOUSE_TRADES, ceilingAreaM2, roofPlanAreaM2, roofSlopedAreaM2, lineBaseCents, houseSummaryLines,
    renderHouseCeiling, renderHouseRoof, renderHouseCounted, renderHouseMaterials,
    servicesBaseCents, renderHouseElectrical, renderHousePlumbing, renderHouseDrainage,
    renderHouseHeating, renderHouseHeldServices, renderHouseSummary,
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  if (typeof window !== 'undefined' && typeof document !== 'undefined') {
    window.BlueprintShowcase = api;
    const boot = () => { mountViewToggle(document, window); mount(document, window); mountReveal(document, window); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
  }
})();




