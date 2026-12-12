"""Exact planar chase metrics and tolerance-aware riser takeoffs.

Coordinates certify rotation and choose sides. Lengths are independent rational
measurements. Internally a graph uses integer ticks (including half ticks at
switches). The native sweeps fall back to Python integers on wide inputs.
"""
from __future__ import annotations

import ctypes as ct
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as Q
from functools import cache
from heapq import heapify, heappop, heappush
from itertools import accumulate, pairwise
from math import lcm
from pathlib import Path
from random import Random

from .cutting_stock import SearchLimit
from .maxwell import _check_edges, _embedding, _exact, _vectors

Length = int | Q


def _settle(adj, sources, d, pred):
    """Yield settled vertices. Lazy assignment queries resume the same heap."""
    heap = list(sources)
    for cost, v in heap:
        if d[v] is None or cost < d[v]:
            d[v] = cost
    heapify(heap)
    while heap:
        cost, v = heappop(heap)
        if cost != d[v]:
            continue
        yield v
        for w, length in adj[v]:
            alt = cost + length
            if d[w] is None or alt < d[w]:
                d[w], pred[w] = alt, v
                heappush(heap, (alt, w))


def _paths(adj, sources, targets=None):
    d = [None] * len(adj)
    pred = [-1] * len(adj)
    for v in _settle(adj, sources, d, pred):
        if targets is not None:
            targets.discard(v)
            if not targets:
                break
    return d, pred


def _adj(n, edges, lengths):
    neighbors = [[] for _ in range(n)]
    for (u, v), length in zip(edges, lengths, strict=True):
        neighbors[u].append((v, length))
        neighbors[v].append((u, length))
    return neighbors


def _rotations(points, edges):
    n = len(points)
    if not n or len(set(points)) != n:
        raise ValueError("expected distinct graph vertices")
    _check_edges(n, edges)
    if n == 1:
        return ((),), frozenset()
    unit = lcm(*(v.denominator for p in points for v in p))
    grid = tuple(tuple(int(v * unit) for v in p) for p in points)
    owner, faces, _ = _embedding(grid, edges)
    bridges = frozenset(i for i, (u, v) in enumerate(edges) if owner[u, v] == owner[v, u])
    # Reverse each incoming -> outgoing face transition to recover CCW rings.
    succ = [{} for _ in points]
    for face in faces:
        for j, u in enumerate(face):
            succ[u][face[(j + 1) % len(face)]] = face[j - 1]
    rings = []
    for cycle in succ:
        if not cycle:
            raise ValueError("disconnected graph")
        ring = [min(cycle)]
        for _ in range(len(cycle) - 1):
            ring.append(cycle[ring[-1]])
        rings.append(tuple(ring))
    return tuple(rings), bridges


@dataclass(frozen=True)
class Columns:
    """Paths of vertex indices, ending at a leaf or at a shared tip index.

    A prefix link (i,j,v) identifies [0,heights[v]] on neighboring columns.
    A terminal link (i,j,v) identifies just the height of the common tip.
    """
    n: int
    heights: tuple[Q, ...]
    paths: tuple[tuple[int, ...], ...]
    prefixes: tuple[tuple[int, int, int], ...]
    terminals: tuple[tuple[int, int, int], ...]

    def distances(self):
        """Replay the quotient using only vertical segments and zero-cost links."""
        ids = []
        reps = [None] * self.n
        graph = []
        for path in self.paths:
            copy = {}
            ids.append(copy)
            for v in path:
                copy[v] = len(graph)
                graph.append([])
                if v < self.n:
                    reps[v] = copy[v]
            for a, b in pairwise(path):
                cost = self.heights[b] - self.heights[a]
                graph[copy[a]].append((copy[b], cost))
                graph[copy[b]].append((copy[a], cost))
        for i, j, end in self.prefixes:
            for v in self.paths[i]:
                a, b = ids[i][v], ids[j][v]
                graph[a].append((b, 0))
                graph[b].append((a, 0))
                if v == end:
                    break
        for i, j, tip in self.terminals:
            a, b = ids[i][tip], ids[j][tip]
            graph[a].append((b, 0))
            graph[b].append((a, 0))
        for a in reps:
            dist, _ = _paths(graph, [(Q(0), a)])
            yield tuple(dist[b] for b in reps)


def _contour(rings, edges, lengths, adj, root):
    n = len(rings)
    if type(root) is not int or not 0 <= root < n:
        raise ValueError("invalid root")
    h, pred = _paths(adj, [(0, root)])
    if None in h:
        raise ValueError("disconnected graph")
    tips = {}
    for (u, v), length in zip(edges, lengths, strict=True):
        if pred[u] != v and pred[v] != u:
            tips[u, v] = tips[v, u] = len(h)
            h.append((length + h[u] + h[v]) // 2)
    paths, terminals, first = [], [], {}
    stack = [(root, ())]
    while stack:
        u, prefix = stack.pop()
        path = prefix + (u,)
        if u >= n or len(rings[u]) == int(u != root):
            if u >= n:
                if u in first:
                    terminals.append((first[u], len(paths), u))
                else:
                    first[u] = len(paths)
            paths.append(path)
            continue
        ring = rings[u]
        if u != root:
            k = ring.index(pred[u])
            ring = ring[k+1:] + ring[:k]
        for v in reversed(ring):
            stack.append((tips.get((u, v), v), path))
    links = []
    if len(paths) > 1:
        for i, path in enumerate(paths):
            j = (i + 1) % len(paths)
            for a, b in zip(path, paths[j]):
                # Matching tips are distinct incidences until the quotient.
                if a != b or a >= n:
                    break
                end = a
            links.append((i, j, end))
    return h, paths, links, terminals


@dataclass(frozen=True)
class _Metric:
    rings: tuple
    edges: tuple
    ticks: list
    adj: list
    ranks: list
    unit: int
    bridges: frozenset[int]

    def contour(self, root):
        return _contour(self.rings, self.edges, self.ticks, self.adj, root)


def _metric(points, edges, lengths):
    edges = tuple(tuple(e) for e in edges)
    lengths = _exact(lengths)
    if len(edges) != len(lengths) or any(x <= 0 for x in lengths):
        raise ValueError("expected one positive length per edge")
    points = _vectors(points, 2)
    rings, bridges = _rotations(points, edges)
    unit = 2 * lcm(*(v.denominator for v in lengths))
    ticks = [int(v * unit) for v in lengths]
    # Rank the two drawing axes, taking the one with fewer levels first.
    # These ranks choose sides only. All field magnitudes use route lengths.
    ranks = []
    for axis in zip(*points):
        table = {x: i for i, x in enumerate(sorted(set(axis)))}
        ranks.append(tuple(table[x] for x in axis))
    ranks.sort(key=max)
    return _Metric(rings, edges, ticks, _adj(len(rings), edges, ticks), ranks, unit, bridges)


def column_switch(points, edges, lengths, root=0) -> Columns:
    """Isometric planar column realization, retaining zero-length incidences."""
    metric = _metric(points, edges, lengths)
    h, paths, links, tips = metric.contour(root)
    return Columns(len(metric.rings), tuple(Q(x, metric.unit) for x in h), tuple(paths), tuple(links), tuple(tips))


def _midpoints(h, paths, mid):
    # Subdivide each shared tree arc only once at the common midheight.
    # A tail is private to its column even at a paired leaf.
    height = h.copy()
    arcs = {}
    ids = []
    for i, path in enumerate(paths):
        marker = None
        for u, v in pairwise(path):
            if (u, v) not in arcs:
                if h[u] < mid < h[v]:
                    arcs[u, v] = len(height)
                    height.append(mid)
                else:
                    arcs[u, v] = None
            if h[v] == mid:
                marker = v
            elif arcs[u, v] is not None:
                marker = arcs[u, v]
        if marker is None:
            marker = len(height)
            height.append(mid)
        ids.append(marker)
    segments = []
    for (u, v), x in arcs.items():
        if x is None:
            segments.append((u, v))
        else:
            segments.extend(((u, x), (x, v)))
    for path, x in zip(paths, ids):
        if h[path[-1]] < mid:
            segments.append((path[-1], x))
    return height, segments, ids


def _radial_fields(n, contour, scale, rng):
    """Two-portal radial field and an ordered support on a midheight slice."""
    h, paths, links, tips = contour
    top = max(h[:n])
    mid = max(1, top * rng.randrange(2, 8) // 8)
    radius = max(1, top >> scale)
    low, high = max(0, mid - radius), mid + radius
    height, segments, ids = _midpoints(h, paths, mid)
    full = _adj(len(height), segments, (height[v] - height[u] for u, v in segments))
    # Clipping deletes only dead ends outside the band. Every shared
    # branch point and every switch inside it remains represented.
    band = [[(v, d) for v, d in row if low <= height[v] <= high] for row in full]
    active = [[] for _ in paths]
    for i, j, v in links + tips:
        if h[v] >= low and (v < n or h[v] <= high):
            active[i].append(j)
            active[j].append(i)
    base = rng.randrange(len(paths))
    radial, _ = _paths(band, [(0, ids[base])])
    b = [radial[v] for v in ids]
    far = max((i for i, x in enumerate(b) if x is not None), key=b.__getitem__)
    threshold = (b[far] + 1) // 2
    portals = [base]
    if threshold:
        seen, stack, entrances = {far}, [far], []
        while stack:
            i = stack.pop()
            if any(b[j] < threshold for j in active[i]):
                entrances.append(i)
            for j in active[i]:
                if j not in seen and b[j] >= threshold:
                    seen.add(j)
                    stack.append(j)
        if not entrances:
            raise ValueError("radial component has no entrance")
        a = entrances[0]
        d, _ = _paths(band, [(0, ids[a])])
        z = max(entrances, key=lambda i: d[ids[i]])
        portals = [a] if not d[ids[z]] else [a, z]
    # Extend portal distances globally so band seams require no extrapolation.
    near, _ = _paths(full, [(0, ids[i]) for i in portals])
    field = [min(x, 4 * radius) for x in near[:n]]
    a = portals[-1]
    dist, _ = _paths(full, [(0, ids[a])])
    target = max(range(len(ids)), key=lambda i: dist[ids[i]])
    # Running minima from target to source along the two arcs (ordered
    # support), then the 1-Lipschitz infimum extension from this slice.
    support = [dist[v] for v in ids]
    for step in (1, -1):
        i = target
        while i != a:
            j = (i + step) % len(ids)
            support[j] = min(support[j], support[i])
            i = j
    other, _ = _paths(full, zip(support, ids))
    return field, other[:n], tuple(portals)


@cache
def _native():
    lib = ct.CDLL(str(Path(__file__).resolve().parents[1] / "build" / "planar_l1_stock.so"))
    ints, longs = ct.POINTER(ct.c_int), ct.POINTER(ct.c_int64)
    lib.pl_sweep.argtypes = [ct.c_int, ct.c_int, ints, ints, ints, longs, ints, longs]
    lib.pl_chart.argtypes = [ct.c_int, longs, longs, longs]
    return lib


def _wide_sweep(rings, order, level, matrix):
    n = len(rings)
    component = [-1] * n
    parent = [-1] * n
    bags = [[i] for i in range(n)]
    for i in order:
        component[i] = i
        for v in rings[i]:
            j = component[v]
            if j == -1 or i == j:
                continue
            parent[j] = i
            for a in bags[i]:
                for b in bags[j]:
                    matrix[a*n+b] += level[a] + level[b] - 2*level[i]
                    matrix[b*n+a] = matrix[a*n+b]
            for b in bags[j]:
                component[b] = i
            bags[i].extend(bags[j])
            bags[j] = []
    return parent


@dataclass(frozen=True)
class CutMap:
    """Packed pair distances and nested cut trees. Column indices are per root."""
    roots: tuple[int, ...]
    portals: tuple[tuple[int, ...], ...]
    _trees: tuple
    _matrix: object
    _unit: int
    n: int

    def distance(self, i, j) -> Q:
        if not (0 <= i < self.n and 0 <= j < self.n):
            raise ValueError("invalid vertex")
        return Q(self._matrix[i*self.n+j], self._unit)

    def cuts(self):
        """Yield (subset bit mask, exact coordinate weight) without zero cuts."""
        for order, level, parent in self._trees:
            mask = [1 << i for i in range(self.n)]
            for i in order:
                j = parent[i]
                if j != -1:
                    if level[i] != level[j]:
                        yield mask[i], Q(level[i] - level[j], self._unit)
                    mask[j] |= mask[i]


def cut_embedding(points, edges, lengths, *, seed=0, roots=4) -> CutMap:
    """Finite deterministic multiscale map with a checked total edge budget."""
    if type(seed) is not int or type(roots) is not int or roots < 1:
        raise ValueError("integer seed and positive root count required")
    return _embed(_metric(points, edges, lengths), seed, roots)


def _transverse(adj, ranks, r):
    """Signed distance to sign-changing edge midpoints, in graph ticks.

    This local transverse coordinate resolves parallel runs whose radial
    heights nearly agree. Along any edge that changes sides, both absolute
    values are bounded by half its length. Other edges use ordinary distance.
    """
    axis = ranks[int(r % 4 == 3 or not max(ranks[0]))]
    mask = 1 + (r % 4) % min(3, max(axis))
    positive = [(x & mask).bit_count() % 2 for x in axis]
    sources = [(w//2, i) for i, row in enumerate(adj) for j, w in row if positive[i] != positive[j]]
    dist, _ = _paths(adj, sources)
    return [d if side else -d for d, side in zip(dist, positive)]


def _embed(metric, seed, roots):
    rings, edges, ticks, unit = metric.rings, metric.edges, metric.ticks, metric.unit
    n = len(rings)
    if n > 4096:
        raise SearchLimit("planar matrix budget exceeded")
    if n == 1:
        return CutMap((0,), ((),), (), [0], 1, 1)
    count = min(roots, n)
    if count * n > 500_000:
        raise SearchLimit("too many retained cut trees")
    rng = Random(seed)
    selected, portals, trees = [], [], []
    closest = [sum(ticks)] * n
    root = rng.randrange(n)
    # A: 2 equally weighted signs. B: integrate both signs in one
    # evaluation. Each pair costs at most twice the vertical length.
    factor = 8*n
    divisor = unit * factor * 4 * count
    bound = sum(ticks) * factor * 16 * count
    fast = bound < (1 << 63)
    if not fast and (n*n + 4*n*count) * (48 + bound.bit_length()//7) > (384 << 20):
        raise SearchLimit("wide cut matrix budget exceeded")
    if fast:
        lib = _native()
        vector = ct.c_int64 * n
        flat = [v for row in rings for v in row]
        neighbors = (ct.c_int * len(flat))(*flat)
        offsets = (ct.c_int * (n+1))(*accumulate(map(len, rings), initial=0))
        matrix = (ct.c_int64 * (n*n))()
    else:
        matrix = [0] * (n*n)
    for r in range(count):
        selected.append(root)
        contour = metric.contour(root)
        h = contour[0][:n]
        p, q, chosen = _radial_fields(n, contour, 1 + r % 4, rng)
        portals.append(chosen)
        for sign in (1, -1):
            level = [factor*x + sign * 6*n*y for x, y in zip(h, p)]
            offset = min(level)
            level = [v - offset for v in level]
            order = sorted(range(n), key=level.__getitem__, reverse=True)
            if fast:
                parent = (ct.c_int * n)()
                if not lib.pl_sweep(n, len(flat), offsets, neighbors, (ct.c_int*n)(*order),
                                    vector(*level), parent, matrix):
                    raise ValueError("native cut sweep failed")
            else:
                parent = _wide_sweep(rings, order, level, matrix)
            trees.append((order, level, tuple(parent)))
        # A tiny injective perturbation of B prevents collapse even when
        # all sampled roots are symmetric. Linearly interpolate i along
        # original edges. kappa Lip < 6/8 + 1/8 + 1/8 (each edge >= 2 ticks).
        height = [factor*x for x in h]
        transverse = _transverse(metric.adj, metric.ranks, r)
        field = [n*(x + 6*t) + i for i, (x, t) in enumerate(zip(q, transverse))]
        shift = min(field)
        field = [x - shift for x in field]
        if fast:
            if not lib.pl_chart(n, vector(*(2*x for x in height)),
                                vector(*(2*x for x in field)), matrix):
                raise ValueError("native chart failed")
        else:
            for i in range(n):
                for j in range(i):
                    matrix[i*n+j] += 2*max(abs(height[i]-height[j]), abs(field[i]-field[j]))
                    matrix[j*n+i] = matrix[i*n+j]
        for sign in (1, -1):
            level = [x + sign*y for x, y in zip(height, field)]
            order = sorted(range(n), key=level.__getitem__, reverse=True)
            parent = [-1] * n
            for i, j in pairwise(order):
                parent[i] = j
            trees.append((order, level, parent))
        closest = list(map(min, closest, h))
        root = max(range(n), key=closest.__getitem__)
    if any(matrix[u*n+v] * unit > d * divisor for (u, v), d in zip(edges, ticks)):
        raise ValueError("cut budget exceeded")
    return CutMap(tuple(selected), tuple(portals), tuple(trees), matrix, divisor, n)


@dataclass(frozen=True)
class RoutingSheet:
    """Independent closed edge intervals in inches. Terminals index points.

    Minimize total run length, breaking ties by the lexicographically first
    permutation of fixture indices. Price the selected routes afterwards.
    """
    points: tuple[tuple[Length, Length], ...]
    edges: tuple[tuple[int, int], ...]
    intervals: tuple[tuple[Length, Length], ...]
    risers: tuple[int, ...]
    fixtures: tuple[int, ...]
    tiers: tuple[tuple[Length, str], ...]
    rates: dict[str, int]
    complete: bool = True


@dataclass(frozen=True)
class RouteWorld:
    lengths: tuple[Q, ...]
    assignment: tuple[int, ...]
    runs: tuple[Q, ...]
    supply: tuple[Q, ...]
    demand: tuple[Q, ...]
    bom: dict[str, int]
    total_cents: int
    pruned_pairs: int

    def key(self):
        return self.assignment, self.bom, self.total_cents


@dataclass(frozen=True)
class RouteCertificate:
    verdict: str
    order: RouteWorld | None = None
    witness: tuple[RouteWorld, RouteWorld] | None = None
    extremes: tuple[RouteWorld, RouteWorld] | None = None
    reason: str = ""


def verify_kantorovich(costs, assignment, supply, demand) -> Q:
    """Check a primal permutation, feasible potentials and exact strong duality."""
    n = len(costs)
    if (not n or len(supply) != n or len(demand) != n or len(assignment) != n
            or any(type(i) is not int for i in assignment) or set(assignment) != set(range(n))
            or any(len(row) != n for row in costs)):
        raise ValueError("invalid transport dimensions or permutation")
    _exact(supply)
    _exact(demand)
    for u, row in zip(supply, costs):
        if any(u + v > c for c, v in zip(_exact(row), demand)):
            raise ValueError("infeasible dual potentials")
    total = sum((costs[i][j] for i, j in enumerate(assignment)), Q(0))
    if total != sum(supply) + sum(demand):
        raise ValueError("nonzero assignment duality gap")
    return total


def _hungarian(cost):
    """Shortest augmenting paths. Index zero is the unmatched sentinel."""
    n = len(cost)
    u, v, row, prev = ([0] * (n+1) for _ in range(4))
    for i in range(1, n+1):
        row[0] = i
        j = 0
        slack = [None] * (n+1)
        seen = [False] * (n+1)
        while row[j]:
            seen[j] = True
            a = row[j]
            step = None
            for k in range(1, n+1):
                if seen[k]:
                    continue
                delta = cost[a-1][k-1] - u[a] - v[k]
                if slack[k] is None or delta < slack[k]:
                    slack[k], prev[k] = delta, j
                if step is None or slack[k] < step:
                    step, best = slack[k], k
            for k in range(n+1):
                if seen[k]:
                    u[row[k]] += step
                    v[k] -= step
                else:
                    slack[k] -= step
            j = best
        while j:
            row[j] = row[prev[j]]
            j = prev[j]
    perm = [0] * n
    for j in range(1, n+1):
        perm[row[j]-1] = j-1
    return tuple(perm), u[1:], v[1:]


def _match(costs):
    unit = lcm(*(x.denominator for row in costs for x in row))
    integers = [[int(x * unit) for x in row] for row in costs]
    assignment, u, v = _hungarian(integers)
    n = len(costs)
    # Every optimum uses only tight edges. Minimize a base-n permutation
    # number there, retaining the original length dual without perturbation.
    if any(x == u[i] + v[j] and j < assignment[i]
           for i, row in enumerate(integers) for j, x in enumerate(row)):
        penalty = n ** n
        lex = [[j * n**(n-i-1) if x == u[i] + v[j] else penalty
                for j, x in enumerate(row)] for i, row in enumerate(integers)]
        assignment = _hungarian(lex)[0]
    supply, demand = (tuple(Q(x, unit) for x in p) for p in (u, v))
    verify_kantorovich(costs, assignment, supply, demand)
    return assignment, supply, demand


def _bill(sheet, runs):
    skus = Counter()
    for length in runs:
        code = next((code for limit, code in sheet.tiers if length <= limit), None)
        if code is None:
            raise ValueError("route exceeds SKU coverage")
        skus[code] += 1
    fixed = sum(sheet.rates[code] * count for code, count in skus.items())
    footage = sum(runs, Q(0)) * sheet.rates.get("lf", 0) / 12
    return dict(skus), fixed + (footage + Q(1, 2)) // 1


def _world(sheet, lengths, lower):
    """Generate true costs lazily. A tight match on lower bounds suffices
    exactly when every selected entry has been replaced by its true cost.
    """
    n = len(sheet.risers)
    unit = lcm(*(x.denominator for x in lengths))
    size = len(sheet.points)
    adj = _adj(size, sheet.edges, (int(x * unit) for x in lengths))
    costs = [row.copy() for row in lower]
    known, searches = set(), {}
    while True:
        assignment, supply, demand = _match(costs)
        missing = [(i, j) for i, j in enumerate(assignment) if (i, j) not in known]
        if not missing:
            break
        for i, j in missing:
            source, target = sheet.risers[i], sheet.fixtures[j]
            if source not in searches:
                d = [None] * size
                searches[source] = d, set(), _settle(adj, [(0, source)], d, [-1] * size)
            d, done, queue = searches[source]
            while target not in done:
                done.add(next(queue))
            exact = Q(d[target], unit)
            if exact < costs[i][j]:
                raise ValueError("screening bound exceeds true route length")
            costs[i][j] = exact
            known.add((i, j))
    runs = tuple(costs[i][j] for i, j in enumerate(assignment))
    bom, cents = _bill(sheet, runs)
    return RouteWorld(lengths, assignment, runs, supply, demand, bom, cents, n*n-len(known))


def _costs(sheet, lengths):
    adj = _adj(len(sheet.points), sheet.edges, lengths)
    rows = []
    for source in sheet.risers:
        d, _ = _paths(adj, [(Q(0), source)])
        rows.append([d[v] for v in sheet.fixtures])
    return rows


def verify_world(sheet: RoutingSheet, world: RouteWorld) -> None:
    """Replay all distances and the billed order independently of cut pruning."""
    _validate_sheet(sheet)
    if len(world.lengths) != len(sheet.edges) or any(
        not lo <= x <= hi for (lo, hi), x in zip(sheet.intervals, _exact(world.lengths))
    ):
        raise ValueError("route witness outside tolerance box")
    costs = _costs(sheet, world.lengths)
    verify_kantorovich(costs, world.assignment, world.supply, world.demand)
    runs = tuple(costs[i][j] for i, j in enumerate(world.assignment))
    if (_match(costs)[0] != world.assignment or runs != _exact(world.runs)
            or type(world.total_cents) is not int or any(type(x) is not int for x in world.bom.values())
            or _bill(sheet, runs) != (world.bom, world.total_cents)):
        raise ValueError("invalid routing order")


def _validate_sheet(sheet):
    if not isinstance(sheet, RoutingSheet) or any(not isinstance(x, (tuple, list)) for x in (
        sheet.points, sheet.edges, sheet.intervals, sheet.risers, sheet.fixtures, sheet.tiers,
    )) or any(not isinstance(pair, (tuple, list)) or len(pair) != 2
              for group in (sheet.points, sheet.edges, sheet.intervals, sheet.tiers) for pair in group):
        raise ValueError("malformed routing sheet")
    n = len(sheet.risers)
    if sheet.complete is not True or not n or n != len(sheet.fixtures):
        raise ValueError("incomplete or unbalanced routing sheet")
    if n > 256:
        raise SearchLimit("assignment matrix budget exceeded")
    if any(type(v) is not int or not 0 <= v < len(sheet.points)
           for v in (*sheet.risers, *sheet.fixtures)):
        raise ValueError("invalid routing terminal")
    if len(sheet.intervals) != len(sheet.edges):
        raise ValueError("expected one interval per edge")
    intervals = _vectors(sheet.intervals, 2)
    if any(not 0 < a <= b for a, b in intervals):
        raise ValueError("invalid length interval")
    if not isinstance(sheet.rates, dict) or any(type(x) is not int or x < 0 for x in sheet.rates.values()):
        raise ValueError("expected nonnegative integer-cent rates")
    last, seen = 0, set()
    for limit, code in sheet.tiers:
        if (type(limit) not in (int, Q) or limit <= last or not isinstance(code, str)
                or not code.strip() or code == "lf" or code in seen or code not in sheet.rates):
            raise ValueError("expected increasing tiers with distinct priced SKUs")
        last = limit
        seen.add(code)
    low = tuple(Q(a) for a, _ in intervals)
    high = tuple(Q(b) for _, b in intervals)
    return low, high, _metric(sheet.points, sheet.edges, low)


def _route_plane(sheet, assignment, lengths):
    """A supporting affine cost for the incumbent permutation at this world."""
    adj = _adj(len(sheet.points), sheet.edges, lengths)
    index = {tuple(sorted(e)): i for i, e in enumerate(sheet.edges)}
    uses = [0] * len(lengths)
    for start, j in zip(sheet.risers, assignment):
        v = sheet.fixtures[j]
        _, pred = _paths(adj, [(Q(0), start)], {v})
        while v != start:
            uses[index[tuple(sorted((v, pred[v])))]] += 1
            v = pred[v]
    return tuple(uses)


def _relevant_edges(sheet, metric, first, last):
    # Any optimum crosses a bridge exactly |net supply| times. Opposite
    # crossings could be shortened by exchanging endpoints. The incumbent
    # therefore pays the minimum possible coefficient on every bridge,
    # so its worst case against each alternative fixes bridges at low.
    candidates = {i for i, (a, b) in enumerate(sheet.intervals) if a < b and i not in metric.bridges}
    if len(candidates) <= 10:
        return sorted(candidates)
    # An edge unable to reach even one incumbent target within its high
    # cost can only hurt the alternatives as its length increases.
    relevant = set()
    for i, j in enumerate(first.assignment):
        ds, _ = _paths(metric.adj, [(0, sheet.risers[i])])
        dt, _ = _paths(metric.adj, [(0, sheet.fixtures[j])])
        cap = last.runs[i] * metric.unit
        for k in candidates - relevant:
            u, v = sheet.edges[k]
            if min(ds[u]+dt[v], ds[v]+dt[u]) + metric.ticks[k] <= cap:
                relevant.add(k)
    return sorted(relevant)


def _boundary_witness(sheet, metric, first, last, lower):
    """Separate alternatives even at isolated interior ties.

    The fixed permutation cost g is the minimum of linear route costs.
    Intersect the tolerance box times z >= 0 with z <= each discovered
    route plane. At each vertex, either cut off z > g or check the winner.
    Any competing route is linear, so checking all vertices also checks
    all convex combinations, including strict inequalities for earlier ties.
    """
    low, high = first.lengths, last.lengths
    varying = _relevant_edges(sheet, metric, first, last)
    if not varying:
        return None
    initial = _route_plane(sheet, first.assignment, low)
    corner = tuple(b if use else a for use, a, b in zip(initial, low, high))
    if corner not in (low, high):
        trial = _world(sheet, corner, lower)
        if trial.key() != first.key():
            return trial
    d = len(varying)
    if d > 10:
        raise SearchLimit("unresolved assignment across too many varying edges")

    def expand(x):
        world = list(low)
        for i, value in zip(varying, x):
            world[i] = value
        return tuple(world)

    def plane(uses):
        constant = sum(a*b for a, b in zip(uses, low))
        return lambda x: constant + sum(uses[i]*(v-low[i]) for i, v in zip(varying, x))

    # Each bit names a supporting facet. Adjacent vertices in dimension
    # d+1 share at least d facets. Extra intersections in degenerate cases
    # are feasible and harmless.
    upper = plane(initial)
    vertices = {}
    for mask in range(1 << d):
        x = tuple(high[i] if mask >> j & 1 else low[i] for j, i in enumerate(varying))
        facets = sum(1 << (2*j + (mask >> j & 1)) for j in range(d))
        for side, z in enumerate((Q(0), upper(x))):
            key = x + (z,)
            vertices[key] = vertices.get(key, 0) | facets | (1 << (2*d+side))
    tested = {tuple(world[i] for i in varying) for world in (low, high, corner)
              if expand(tuple(world[i] for i in varying)) == world}
    facet = 1 << (2*d+2)
    work = 0
    while True:
        for vertex in vertices:
            lengths = expand(vertex)
            if vertex[:-1] not in tested:
                trial = _world(sheet, lengths, lower)
                if trial.key() != first.key():
                    return trial
                tested.add(vertex[:-1])
            uses = _route_plane(sheet, first.assignment, lengths)
            if vertex[-1] > sum(a*b for a, b in zip(uses, lengths)):
                break
        else:
            return None
        cut = plane(uses)
        slack = {x: cut(x) - x[-1] for x in vertices}
        keep = {x: f | (facet if slack[x] == 0 else 0)
                for x, f in vertices.items() if slack[x] >= 0}
        inside = [x for x in keep if slack[x] > 0]
        outside = [x for x in vertices if slack[x] < 0]
        work += len(vertices) + len(inside)*len(outside)
        if work > 2_000_000 or len(vertices) > 4096:
            raise SearchLimit("route boundary budget exceeded")
        for a in inside:
            for b in outside:
                shared = vertices[a] & vertices[b]
                if shared.bit_count() >= d:
                    t = slack[a] / (slack[a] - slack[b])
                    x = tuple(u + t*(v-u) for u, v in zip(a, b))
                    keep[x] = keep.get(x, 0) | shared | facet
                    if len(keep) > 4096:
                        raise SearchLimit("too many route boundary vertices")
        vertices = keep
        facet <<= 1


def certify_routing(sheet: RoutingSheet, *, seed=0) -> RouteCertificate:
    """Release only one permutation, SKU bill and rounded total on the entire box."""
    try:
        low, high, metric = _validate_sheet(sheet)
        if type(seed) is not int:
            raise ValueError("expected an integer seed")
        cuts = _embed(metric, seed, 4)
        # Check the actual screening rows against every edge, independently
        # of the cut sweep. A zero diagonal and these inequalities certify a
        # lower bound on every path, including all higher tolerance worlds.
        for s in set(sheet.risers):
            row = s * cuts.n
            matrix = cuts._matrix
            if matrix[row+s] or any(
                abs(matrix[row+u] - matrix[row+v]) * metric.unit > ticks * cuts._unit
                for (u, v), ticks in zip(sheet.edges, metric.ticks)
            ):
                raise ValueError("invalid lower-bound row")
        lower = [[cuts.distance(u, v) for v in sheet.fixtures] for u in sheet.risers]
        first = _world(sheet, low, lower)
        last = first if low == high else _world(sheet, high, lower)
        extremes = first, last
        if first.key() != last.key():
            return RouteCertificate("HOLD_AMBIGUOUS", witness=extremes, extremes=extremes)
        if low != high:
            # Increase incumbent entries, decrease all competitors. Shared
            # entries cancel. Matching the worst matrix proves invariance.
            def stable(bounds):
                for i, j in enumerate(first.assignment):
                    bounds[i][j] = last.runs[i]
                return _match(bounds)[0] == first.assignment

            if not stable([row.copy() for row in lower]) and not stable(_costs(sheet, low)):
                other = _boundary_witness(sheet, metric, first, last, lower)
                if other is not None:
                    return RouteCertificate("HOLD_AMBIGUOUS", witness=(first, other), extremes=extremes)
        # With a fixed assignment every run is monotone. Distinct ordered
        # tiers and half-up rounding can only advance between these endpoints.
        return RouteCertificate("RELEASE", order=first, extremes=extremes)
    except (ValueError, SearchLimit) as exc:
        return RouteCertificate("HOLD_UNKNOWN", reason=str(exc))
