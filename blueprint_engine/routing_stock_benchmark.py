"""SYNTHETIC_EXAMPLE_DO_NOT_BID. CPU gates with independent replay oracles."""
from __future__ import annotations

import ctypes as ct
from collections import Counter
from fractions import Fraction as Q
from itertools import permutations
from math import ceil, log2, sqrt
from random import Random
from resource import RUSAGE_SELF, getrusage
from time import perf_counter_ns

from ._pricing import block_profile, price
from .cutting_stock import SearchLimit, max_kits, min_bars
from .planar_routing import (
    RoutingSheet, _embed, _metric, _native, _paths, certify_routing, column_switch, verify_world,
)
from .stock_audit import run_audit


def layout(kind, width, height, seed):
    """Rooms with occasional cross-links, ladders, corridors and open grids."""
    rng = Random(seed)
    points = tuple((x, y) for y in range(height) for x in range(width))
    edges = []
    for v, (x, y) in enumerate(points):
        if x:
            edges.append((v-1, v))
        if y and (kind in ("grid", "chase") or x in (0, width-1) or x % (4 if kind == "rooms" else 13) == 1):
            edges.append((v-width, v))
    lengths = tuple(Q(rng.randrange(9, 18), 4) for _ in edges)
    return points, tuple(edges), lengths


def _floyd(n, edges, lengths):
    inf = 1 + sum(lengths)
    rows = [[inf] * n for _ in range(n)]
    for i in range(n):
        rows[i][i] = Q(0)
    for (u, v), x in zip(edges, lengths, strict=True):
        rows[u][v] = rows[v][u] = x
    for row in rows:
        for i, dest in enumerate(rows):
            step = row[i]
            for j, d in enumerate(row):
                if step + d < dest[j]:
                    dest[j] = step + d
    return rows


def _isometry():
    pairs = errors = 0
    for i in range(12):
        kind = ("grid", "rooms", "chase", "corridor")[i % 4]
        points, edges, lengths = layout(kind, 4 + i//4, 2 if kind == "chase" else 4, i)
        model = column_switch(points, edges, lengths, root=i % len(points))
        expected = _floyd(len(points), edges, lengths)
        for row, replay in zip(expected, model.distances(), strict=True):
            errors += sum(x != y for x, y in zip(row, replay, strict=True))
            pairs += len(row)
    return {"graphs": 12, "ordered_pairs": pairs, "errors": errors}


def _bourgain(adj, seed):
    """Euclidean intermediate, four independent subsets per dyadic scale."""
    n = len(adj)
    rng = Random(seed)
    matrix = (ct.c_int64 * (n*n))()
    add = _native().pl_squared
    add.argtypes = [ct.c_int, ct.POINTER(ct.c_int64), ct.POINTER(ct.c_int64)]
    for k in range(1, (n-1).bit_length()+1):
        for _ in range(4):
            sites = [(0, v) for v in range(n) if rng.getrandbits(k) == 0]
            field, _ = _paths(adj, sites or [(0, rng.randrange(n))])
            if not add(n, (ct.c_int64*n)(*field), matrix):
                raise ArithmeticError("invalid baseline range")
    return matrix


def _distortion(metric, column, euclidean):
    edges, lengths, adj = metric.edges, metric.ticks, metric.adj
    n = len(adj)
    # The maximum expansion on edges is the exact global Lipschitz
    # constant. Compare squared ratios for the Euclidean baseline.
    lip = max(Q(column[u*n+v], w) for (u, v), w in zip(edges, lengths))
    lip2 = max(Q(euclidean[u*n+v], w*w) for (u, v), w in zip(edges, lengths))
    a, b, c, e = 0, 1, 0, 1
    for i in range(n):
        row, _ = _paths(adj, [(0, i)])
        for j in range(i):
            d = row[j]
            v, w = column[i*n+j], euclidean[i*n+j]
            if not v:
                raise ArithmeticError("collapsed column distance")
            if a*v < d*b:
                a, b = d, v
            if c*w < d*d*e:
                c, e = d*d, w
    return round(float(lip * Q(a, b)), 4), round(sqrt(lip2 * Q(c, e)), 4) if e else "infinite"


def _graphs():
    rows = []
    for kind, width, height in (
        ("grid", 8, 4), ("rooms", 8, 8), ("chase", 64, 2), ("grid", 16, 16), ("corridor", 128, 4),
    ):
        n = width * height
        metric = _metric(*layout(kind, width, height, n))
        # Both timings start with the same validated metric, and include
        # construction and the dense distance table, excluding scoring.
        start = perf_counter_ns()
        cuts = _embed(metric, n, 4)
        mid = perf_counter_ns()
        baseline = _bourgain(metric.adj, n)
        end = perf_counter_ns()
        distortion, reference = _distortion(metric, cuts._matrix, baseline)
        rows.append({"family": kind, "vertices": n, "column_D": distortion, "bourgain_L2_D": reference,
                     "column_ms": round((mid-start)/1e6, 3), "bourgain_ms": round((end-mid)/1e6, 3)})
    return rows


def _sheets():
    rng = Random(1927)
    for case in range(300):
        if case % 5 == 0:
            # Both diagonal corners agree. Raising only the two incumbent
            # routes reverses the optimal permutation at equal cent cost.
            a = 10 + case
            b = a + Q(1, 2 ** (1 + case % 80))
            sheet = RoutingSheet(
                ((0, 0), (1, 0), (1, 1), (0, 1)), ((0, 1), (1, 2), (2, 3), (3, 0)),
                ((a, b),)*4, (0, 2), (1, 3), ((400, "pipe"),), {"pipe": 1},
            )
            yield sheet, [(a,)*4, (b, a, b, a)]
            continue
        points, edges, lengths = layout("grid", 3 + case % 2, 3, case)
        n = len(points)
        m = rng.randint(2, 4)
        terminals = rng.sample(range(n), 2*m)
        k = rng.randrange(len(edges))
        lo = lengths[k] / 2
        hi = lengths[k] * 4 if case % 3 else lo + Q(1, 1024)
        intervals = tuple((lo, hi) if i == k else (x, x) for i, x in enumerate(lengths))
        sheet = RoutingSheet(points, edges, intervals, tuple(terminals[:m]), tuple(terminals[m:]),
                             ((4, "short"), (8, "medium"), (120, "long")),
                             {"short": 7, "medium": 7, "long": 9, "lf": case % 9})
        # Deleting one grid edge leaves a connected graph. Each distance
        # is min(bypass, x + cheaper approach). Between consecutive kinks
        # every permutation is affine. Checking the incumbent at every
        # kink certifies the whole interval, with lexicographic ties.
        f = _floyd(n, edges[:k]+edges[k+1:], lengths[:k]+lengths[k+1:])
        u, v = edges[k]
        values = {lo, hi}
        for s in sheet.risers:
            for t in sheet.fixtures:
                x = f[s][t] - min(f[s][u]+f[v][t], f[s][v]+f[u][t])
                if lo < x < hi:
                    values.add(x)
        yield sheet, [lengths[:k] + (x,) + lengths[k+1:] for x in sorted(values)]


def _brute(sheet, lengths):
    f = _floyd(len(sheet.points), sheet.edges, lengths)
    matrix = [[f[s][t] for t in sheet.fixtures] for s in sheet.risers]
    cost, perm = min((sum(row[j] for row, j in zip(matrix, p)), p)
                     for p in permutations(range(len(matrix))))
    counts = Counter(next(code for limit, code in sheet.tiers if row[j] <= limit)
                     for row, j in zip(matrix, perm))
    cents = (cost * sheet.rates.get("lf", 0) + 6) // 12
    return perm, dict(counts), cents + sum(sheet.rates[k]*v for k, v in counts.items())


def _routing():
    released = false = held = pruned = pairs = runtime = 0
    failures = []
    for case, (sheet, probes) in enumerate(_sheets()):
        keys = [_brute(sheet, x) for x in probes]
        stable = all(k == keys[0] for k in keys)
        start = perf_counter_ns()
        result = certify_routing(sheet, seed=case)
        runtime += perf_counter_ns() - start
        if result.extremes:
            for w in result.extremes:
                pruned += w.pruned_pairs
                pairs += len(w.runs)**2
        if result.verdict == "RELEASE":
            released += 1
            ok = stable and result.order is not None and result.order.key() == keys[0]
            if result.order is not None:
                verify_world(sheet, result.order)
            false += not ok
        else:
            ok = (not stable and result.order is None and result.verdict == "HOLD_AMBIGUOUS"
                  and result.witness is not None and result.witness[0].key() != result.witness[1].key())
            held += ok
        for world in (result.extremes or ()) + (result.witness or ()):
            verify_world(sheet, world)
            ok = ok and _brute(sheet, world.lengths) == world.key()
        if not ok:
            failures.append(case)
    return {"sheets": case+1, "released": released, "verified_holds": held, "false_releases": false,
            "failures": failures, "pruned_pairs": pruned, "extreme_pairs": pairs,
            "mean_ms": round(runtime/(case+1)/1e6, 3)}


def _schedules():
    rng = Random(1939)
    for i in range(200):
        n = 16 + i % 21
        sizes = tuple(rng.sample(range(10, 49), n))
        needs = tuple(rng.randint(1, 3) for _ in sizes)
        # Count maximal columns without visiting them: fill the residual
        # with a shortest piece after choosing every other multiplicity.
        ways = [1] + [0] * 400
        for w in sorted(sizes)[1:]:
            for j in range(w, len(ways)):
                ways[j] += ways[j-w]
        room = rng.randint(180, 280)
        while sum(ways[:room+1]) < 100_000 and room < 400:
            room += 1
        yield room, sizes, needs, Q(i % 4, 8), sum(ways[:room+1])


def _check_plan(result, inventory, sizes, needs, maxima):
    made, used = [0]*len(sizes), [0]*len(inventory)
    for j, p, k in result.plan:
        if (not 0 <= j < len(inventory) or type(k) is not int or k <= 0
                or any(type(x) is not int or x < 0 for x in p)
                or sum(a*b for a, b in zip(p, sizes, strict=True)) > inventory[j][0]):
            raise ArithmeticError("invalid bar plan")
        used[j] += k
        for i, x in enumerate(p):
            made[i] += k*x
    dual = sum(value*count for value, (_, count) in zip(maxima, inventory, strict=True))
    if (min(result.prices) < 0 or sum(a*b for a, b in zip(result.prices, needs, strict=True)) != 1
            or any(n > cap for n, (_, cap) in zip(used, inventory)) or result.lp_bound != dual
            or min(x//y for x, y in zip(made, needs)) != result.kits or result.kits != int(dual)):
        raise ArithmeticError("unmatched integral and fractional kit certificates")


def _stock():
    solved = native_ns = python_ns = solve_ns = mixed_ns = above = 0
    patterns, failures, profiles, mixed = [], [], [], []
    for case, (room, sizes, needs, kerf, columns) in enumerate(_schedules()):
        patterns.append(columns)
        parts = tuple(w - kerf for w in sizes)
        start = perf_counter_ns()
        try:
            bars = min_bars(room-kerf, parts, kerf, needs)
            result = max_kits(((room-kerf, bars),), parts, kerf, needs)
            solve_ns += perf_counter_ns() - start
            if case % 4 == 0:
                inventory = ((room, bars*(1+case%5)), (room-15, bars))
                stocks = tuple((w-kerf, count) for w, count in inventory)
                start = perf_counter_ns()
                extra = max_kits(stocks, parts, kerf, needs)
                mixed_ns += perf_counter_ns() - start
                maxima = [price(w, sizes, extra.prices, native=False)[0] for w, _ in inventory]
                _check_plan(extra, inventory, sizes, needs, maxima)
                mixed.append(extra.kits)
        except SearchLimit:
            failures.append(case)
            continue
        start = perf_counter_ns()
        fast = price(room, sizes, result.prices)
        mid = perf_counter_ns()
        reference = price(room, sizes, result.prices, native=False)
        end = perf_counter_ns()
        native_ns += mid - start
        python_ns += end - mid
        profiles.extend(block_profile(room, sizes, result.prices))
        _check_plan(result, ((room, bars),), sizes, needs, (reference[0],))
        if fast != reference or result.kits < 1 or ceil(1/fast[0]) != bars:
            raise ArithmeticError(f"uncertified cutting order {case}")
        above += columns > 10**7
        solved += 1
    return {"orders": len(patterns), "types": [16, 36], "patterns": [min(patterns), max(patterns)],
            "over_ten_million": above, "solved_and_certified": solved, "failed_cases": failures,
            "additional_mixed_inventories": len(mixed), "mixed_kits": [min(mixed), max(mixed)] if mixed else [],
            "mixed_solve_ms": round(mixed_ns/1e6, 3),
            "mean_solve_ms": round(solve_ns/1e6/solved, 3) if solved else None,
            "native_pricing_ms": round(native_ns/1e6, 3), "python_pricing_ms": round(python_ns/1e6, 3),
            "pricing_speedup": round(python_ns/native_ns, 2) if native_ns else None,
            "max_block_deficiency": round(max((n-log2(k) for n, k in profiles), default=0), 2)}


def run_benchmark():
    isometry, graphs, routing, stock, audit = _isometry(), _graphs(), _routing(), _stock(), run_audit()
    rss = getrusage(RUSAGE_SELF).ru_maxrss
    return {"data": "SYNTHETIC_EXAMPLE_DO_NOT_BID", "isometry": isometry, "graphs": graphs,
            "routing": routing, "stock": stock, "audit": audit, "peak_rss_kib": rss,
            "passed": not isometry["errors"] and not routing["failures"] and routing["sheets"] >= 300
            and not routing["false_releases"] and stock["solved_and_certified"] == 200
            and stock["additional_mixed_inventories"] == 50
            and stock["patterns"][0] >= 100_000 and stock["over_ten_million"] > 0
            and audit["passed"] and rss * 10 < 13 * 1024**2}
