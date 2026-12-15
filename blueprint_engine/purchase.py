"""Prove purchase invariance on a continuous rational dimension envelope."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as Q
from itertools import combinations, pairwise
from math import ceil

from ._polytope import Bound, Point, Region, band, paired_point, point
from .cutting_stock import SearchLimit, _large_master, feasible_patterns, max_kits, min_bars
from .verifier import dual_checked_quote_cents

Length = int | Q
Interval = tuple[Length, Length]


@dataclass(frozen=True)
class Cutting:
    """Choose either minimum purchased bars or maximum kits from existing stocks."""

    bar: Length | None = None
    stocks: tuple[tuple[Length, int], ...] = ()
    demand: tuple[int, ...] | None = None


@dataclass(frozen=True)
class Blueprint:
    """Closed run intervals and inclusive bounds on sums of runs[start:stop].

    Rates are nonnegative integer cents per discrete item. The optional 'lf'
    rate adds linear footage to cost, so lengths must then be in inches.
    """

    runs: tuple[Interval, ...]
    rates: dict[str, int]
    chains: tuple[tuple[int, int, Length, Length], ...] = ()
    spacing: Length | None = None
    stock_length: Length | None = None
    tiers: tuple[tuple[Length, str], ...] = ()
    cutting: Cutting | None = None
    kerf: Interval = (0, 0)
    complete: bool = True


@dataclass(frozen=True)
class Envelope:
    """Two feasible realizations attaining the minimum and maximum total length."""

    shortest: Point
    longest: Point


@dataclass(frozen=True)
class Order:
    lengths: Point
    kerf: Q
    bom: dict[str, int]
    total_cents: int


@dataclass(frozen=True)
class Certificate:
    verdict: str
    envelope: Envelope | None = None
    order: Order | None = None
    witness: tuple[Order, Order] | None = None
    delta_cost_cents: int | None = None
    reason: str = ""


def _positive(x):
    return type(x) in (int, Q) and x > 0


def _axis(n, i):
    return tuple(int(j == i) for j in range(n))


def _geometry(spec: Blueprint) -> Region:
    if not all(isinstance(v, (tuple, list)) for v in (spec.runs, spec.chains, spec.kerf)):
        raise ValueError("expected bounded measurements and chains")
    n = len(spec.runs)
    fixed_order = (isinstance(spec.cutting, Cutting) and n <= 127 and len(spec.kerf) == 2
                   and all(lo == hi for lo, hi in spec.runs) and spec.kerf[0] == spec.kerf[1])
    if not n or (n > 32 and not fixed_order) or len(spec.chains) > 128:
        raise SearchLimit("missing or oversized dimension chain")
    rows = []
    for i, (lo, hi) in enumerate(spec.runs):
        if not _positive(lo) or not _positive(hi) or lo > hi:
            raise ValueError("invalid run interval")
        rows.extend(band(_axis(n + 1, i), lo, hi))
    for i, j, lo, hi in spec.chains:
        if not (type(i) is type(j) is int and 0 <= i < j <= n
                and _positive(lo) and _positive(hi) and lo <= hi):
            raise ValueError("invalid chain interval")
        rows.extend(band(tuple(int(i <= k < j) for k in range(n + 1)), lo, hi))
    lo, hi = spec.kerf
    if type(lo) not in (int, Q) or type(hi) not in (int, Q) or not 0 <= lo <= hi:
        raise ValueError("invalid kerf interval")
    rows.extend(band(_axis(n + 1, n), lo, hi))
    return tuple(rows)


def _envelope(rows: Region) -> Envelope | None:
    # Project onto a new first coordinate equal to the total, excluding kerf.
    n = len(rows[0].a) - 1
    augmented = band((1,) + (-1,) * n + (0,), 0, 0) + tuple(
        Bound((0,) + a, b) for a, b, _ in rows
    )
    low = point(augmented, minimize_first=True)
    if low is None:
        return None
    high = point(augmented)
    return Envelope(low[1:-1], high[1:-1])


def _validate_rules(spec: Blueprint):
    if not isinstance(spec.rates, dict) or any(type(rate) is not int or rate < 0 for rate in spec.rates.values()):
        raise ValueError("rates must be nonnegative integer cents")
    for step in (spec.spacing, spec.stock_length):
        if step is not None and not _positive(step):
            raise ValueError("invalid spacing or stock length")
    if not isinstance(spec.tiers, (tuple, list)):
        raise ValueError("expected an ordered sequence of tiers")
    previous = 0
    for limit, code in spec.tiers:
        if (not _positive(limit) or limit <= previous or not isinstance(code, str)
                or not code.strip() or code in {"posts", "stock", "bars", "kits", "lf"}):
            raise ValueError("invalid SKU or unordered tier limits")
        previous = limit
    cut = spec.cutting
    if cut is not None:
        if not isinstance(cut, Cutting) or not isinstance(cut.stocks, (tuple, list)):
            raise ValueError("invalid cutting rule")
        if (cut.bar is None) != bool(cut.stocks):
            raise ValueError("specify one bar length or a stock inventory")
        if cut.bar is not None and not _positive(cut.bar):
            raise ValueError("invalid bar length")
        if any(not _positive(x) or type(n) is not int or n < 0 for x, n in cut.stocks):
            raise ValueError("invalid inventory")
        if cut.demand is not None and (len(cut.demand) != len(spec.runs)
                                      or any(type(x) is not int or x <= 0 for x in cut.demand)):
            raise ValueError("supply a positive integer demand per run")
    if not (spec.spacing or spec.stock_length or spec.tiers or cut or "lf" in spec.rates):
        raise ValueError("no purchasing rules")


def _cut_count(cut: Cutting, lengths, kerf):
    if cut.bar is not None:
        return min_bars(cut.bar, lengths, kerf, cut.demand)
    return max_kits(cut.stocks, lengths, kerf, cut.demand).kits


def _order(spec: Blueprint, world: Point) -> Order:
    lengths, kerf = world[:-1], world[-1]
    bom = {}
    if spec.spacing:
        bom["posts"] = sum(1 + ceil(x / spec.spacing) for x in lengths)
    if spec.stock_length:
        bom["stock"] = sum(ceil(x / spec.stock_length) for x in lengths)
    if spec.tiers:
        for x in lengths:
            sku = next((code for limit, code in spec.tiers if x <= limit), None)
            if sku is None:
                raise ValueError("no SKU covers a feasible run")
            bom[sku] = bom.get(sku, 0) + 1
    cut = spec.cutting
    if cut:
        bom["bars" if cut.bar is not None else "kits"] = _cut_count(cut, lengths, kerf)

    missing = bom.keys() - spec.rates.keys()
    if missing:
        raise ValueError(f"missing rate for {min(missing)}")
    lines = [(Q(count), spec.rates[sku]) for sku, count in bom.items()]
    if "lf" in spec.rates:
        lines.append((sum(lengths) / 12, spec.rates["lf"]))
    quote = dual_checked_quote_cents(lines, tax_num=0, tax_den=1)
    if quote["status"] != "DUAL_VERIFIED_EXACT":
        raise ValueError("pricing checkers disagree")
    return Order(lengths, kerf, bom, quote["total_cents"])


def _price_boundary(spec: Blueprint, envelope: Envelope) -> Bound | None:
    n = len(spec.runs)
    # Discrete prices are integral. A direction changing rounded footage
    # cost can cross the first half-cent above the minimum with the same
    # support. If it crosses a later step, interpolate the two worlds toward
    # a common minimizer until the higher one hits the first step.
    rate = spec.rates.get("lf", 0)
    if rate:
        base = (sum(envelope.shortest) * rate + 6) // 12
        threshold = Q(12 * base + 6, rate)
        if sum(envelope.longest) >= threshold:
            return Bound((1,) * n + (0,), threshold, strict=True)
    return None


def _boundaries(spec: Blueprint):
    n = len(spec.runs)
    for i, (lo, hi) in enumerate(spec.runs):
        axis = _axis(n + 1, i)
        for step in (spec.spacing, spec.stock_length):
            if step:
                for k in range(ceil(Q(lo) / step), ceil(Q(hi) / step)):
                    yield Bound(axis, k * Q(step))
        for limit, _ in spec.tiers:
            if lo <= limit < hi:
                yield Bound(axis, Q(limit))

    cut = spec.cutting
    if cut:
        # Every feasible pattern occurs at the box's lower corner. Split on
        # its exact fill plane unless it also fits at the upper corner.
        small, large = zip(*spec.runs)
        stocks = ((cut.bar, 1),) if cut.bar else cut.stocks
        lo, hi = spec.kerf
        if small == large and lo == hi:
            return
        # Increasing lengths or kerf only removes patterns. Equal optima
        # at the two box corners certify the entire box, including every
        # feasible correlated subregion, without enumerating fill planes.
        if _large_master(tuple((s + lo, c) for s, c in stocks), tuple(x + lo for x in small)):
            if _cut_count(cut, small, lo) == _cut_count(cut, large, hi):
                return
        for length, count in stocks:
            if not count:
                continue
            for i, p in enumerate(feasible_patterns(length, small, spec.kerf[0])):
                if i >= 20_000:
                    raise SearchLimit("too many cutting patterns")
                if cut.bar and any(x > d for x, d in zip(p, cut.demand or (1,) * n)):
                    continue
                plane = Bound(p + (sum(p) - 1,), Q(length))
                if not plane.contains(large + (spec.kerf[1],)):
                    yield plane


def _cells(rows: Region, initial: Point, planes: tuple[Bound, ...]):
    """Split into disjoint cells, keeping equality on the correct side of each rule."""
    pending = [(rows, initial, 0)]
    checks = 0
    while pending:
        region, sample, start = pending.pop()
        for i in range(start, len(planes)):
            boundary = planes[i]
            other = boundary.complement() if boundary.contains(sample) else boundary
            checks += 1
            if checks > 10_000:
                raise SearchLimit("too many threshold intersections")
            alternative = point(region + (other,))
            if alternative is not None:
                pending.append((region + (other,), alternative, i + 1))
                region += (other.complement(),)
        yield region, sample


def _support_bound(spec: Blueprint) -> int:
    """Lower bound the number of coordinates changed by any two worlds."""
    if spec.kerf[0] != spec.kerf[1]:
        return 1
    # Exact sums make the changes of the two prefix lengths equal. Runs
    # between the same two groups must therefore all change together.
    group = list(range(len(spec.runs) + 1))
    fixed = [(i, i + 1) for i, (lo, hi) in enumerate(spec.runs) if lo == hi]
    fixed.extend((i, j) for i, j, lo, hi in spec.chains if lo == hi)
    for i, j in fixed:
        group = [group[i] if x == group[j] else x for x in group]
    edges = Counter(tuple(sorted((a, b))) for a, b in pairwise(group) if a != b)
    bound = min(edges.values(), default=1)
    # A change confined to one run also violates any exact sum covering it.
    if all(any(i <= k < j for i, j in fixed) for k in range(len(spec.runs))):
        bound = max(bound, 2)
    return bound


def _smaller_supports(varying, start, stop):
    for size in range(start, stop):
        yield from combinations(varying, size)


def _decide(spec: Blueprint, rows: Region, envelope: Envelope) -> Certificate:
    price = _price_boundary(spec, envelope)
    planes = {price: None} if price else {}
    for plane in _boundaries(spec):
        planes[plane] = None
        if len(planes) > 256:
            raise SearchLimit("too many distinct purchase boundaries")

    intervals = (*spec.runs, spec.kerf)
    varying = tuple(i for i, (lo, hi) in enumerate(intervals) if lo < hi)
    minimum = _support_bound(spec)
    checks = 0
    best_size = len(varying) + 1
    best = None
    seen = []
    initial = envelope.longest + (Q(spec.kerf[1]),)
    for region, sample in _cells(rows, initial, tuple(planes)):
        order = _order(spec, sample)
        # Within the upper price region further cent changes are possible.
        # Compare only properties guaranteed throughout each cell, so moving
        # to fewer changed measurements preserves the disagreement.
        key = (order.bom, price is not None and price.contains(sample))
        for old_region, old_sample, old_order, old_key in seen:
            if key == old_key:
                continue
            size = sum(a != b for a, b in zip(old_sample, sample))
            if size < best_size:
                best, best_size = (old_order, order), size
            for indices in _smaller_supports(varying, minimum, best_size):
                checks += 1
                if checks > 4096:
                    raise SearchLimit("too many witness comparisons")
                pair = paired_point(old_region, region, indices)
                if pair:
                    best = tuple(_order(spec, x) for x in pair)
                    best_size = len(indices)
                    break
            if best_size == minimum:
                break
        if best_size == minimum and best:
            break
        seen.append((region, sample, order, key))
    if best is None:
        return Certificate("RELEASE", envelope, order=seen[0][2])
    a, b = sorted(best, key=lambda x: x.total_cents)
    if a.bom == b.bom and a.total_cents == b.total_cents:
        raise ValueError("witness failed order replay")
    return Certificate("HOLD_AMBIGUOUS", envelope, witness=(a, b),
                       delta_cost_cents=b.total_cents - a.total_cents)


def certify_purchase(spec: Blueprint) -> Certificate:
    """Release only a nonempty, fully scoped component with one BOM and cent total.

    Witnesses minimize the number of changed measurements (including kerf).
    On a rational continuum a smallest positive distance need not exist.
    """
    if spec.complete is not True:
        return Certificate("HOLD_UNKNOWN", reason="incomplete scope")
    envelope = None
    try:
        rows = _geometry(spec)
        envelope = _envelope(rows)
        if envelope is None:
            return Certificate("HOLD_INFEASIBLE", reason="inconsistent dimension chain")
        _validate_rules(spec)
        return _decide(spec, rows, envelope)
    except (SearchLimit, ValueError) as exc:
        return Certificate("HOLD_UNKNOWN", envelope, reason=str(exc))
