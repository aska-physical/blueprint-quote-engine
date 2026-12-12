"""Exact orthogonal wall arrangements, with independent chamber verification.

Coordinates are in inches in a right-handed frame. The caller has already
verified the scale and snapped walls to their surveyed positions. No fuzzy
joining, geometric rounding, or implicit gap filling is performed here.
"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from fractions import Fraction
from math import lcm


class _Rows:
    """Active ordinates in a sweep. Fenwick counts support rank and selection."""

    def __init__(self, rows):
        self.rows = sorted(set(rows))
        self.tree = [0] * (len(self.rows) + 1)

    def update(self, y, delta):
        i = bisect_left(self.rows, y) + 1
        while i < len(self.tree):
            self.tree[i] += delta
            i += i & -i

    def _count(self, n):
        result = 0
        while n:
            result += self.tree[n]
            n -= n & -n
        return result

    def _select(self, rank):
        i = 0
        step = 1 << len(self.rows).bit_length()
        while step:
            j = i + step
            if j < len(self.tree) and self.tree[j] < rank:
                rank -= self.tree[j]
                i = j
            step >>= 1
        if rank != 1 or i >= len(self.rows):
            raise ValueError("invalid sweep rank")
        return self.rows[i]

    def below(self, y):
        return self._select(self._count(bisect_left(self.rows, y)))

    def above(self, y):
        return self._select(self._count(bisect_right(self.rows, y)) + 1)

    def between(self, low, high):
        start = self._count(bisect_left(self.rows, low))
        end = self._count(bisect_right(self.rows, high))
        for rank in range(start + 1, end + 1):
            yield self._select(rank)


def _merge(grouped):
    """Unite collinear duplicates, touching segments and partial overlaps."""
    merged = []
    for row, intervals in grouped.items():
        intervals.sort()
        low, high = intervals[0]
        for a, b in intervals[1:]:
            if a > high:
                merged.append((row, low, high))
                low = a
            high = max(high, b)
        merged.append((row, low, high))
    return merged


def _split(lines, unit):
    horizontal, vertical = defaultdict(list), defaultdict(list)
    for line in lines:
        x, y, s, t = (v.numerator * (unit // v.denominator) for v in line)
        if y == t and x != s:
            horizontal[y].append((min(x, s), max(x, s)))
        elif x == s and y != t:
            vertical[x].append((min(y, t), max(y, t)))
        else:
            raise ValueError("zero-length or diagonal wall")
    if not horizontal or not vertical:
        raise ValueError("no closed walls")

    # Start before query before end includes T junctions and shared corners.
    events, cuts = [], {}
    for row, low, high in _merge(horizontal):
        events.extend(((low, 0, row, high), (high, 2, row, low)))
    for col, low, high in _merge(vertical):
        events.append((col, 1, low, high))

    active = _Rows(horizontal)
    edges = []
    for x, kind, y, end in sorted(events):
        if kind == 0:
            active.update(y, 1)
            cuts[y] = x
        elif kind == 2:
            active.update(y, -1)
            start = cuts.pop(y)
            if start != x:
                edges.append((start, y, x, y))
        else:
            prev = y
            for row in active.between(y, end):
                if prev != row:
                    edges.append((x, prev, x, row))
                if cuts[row] != x:
                    edges.append((cuts[row], row, x, row))
                cuts[row] = x
                prev = row
            if prev != end:
                edges.append((x, prev, x, end))
        if len(edges) > 100_000:
            raise ValueError("wall arrangement too large")
    return sorted(edges)


def _cycles(edges):
    neighbors = defaultdict(list)
    for x, y, s, t in edges:
        a, b = (x, y), (s, t)
        neighbors[a].append(b)
        neighbors[b].append(a)

    # Neighbors CCW from east. At the arrival vertex, take the edge just
    # clockwise of the twin. This keeps the traced face on our left.
    successor = {}
    for (x, y), ring in neighbors.items():
        if len(ring) < 2:
            raise ValueError("dangling wall")
        ring.sort(
            key=lambda p: 0 if p[0] > x else 1 if p[1] > y else 2 if p[0] < x else 3
        )
        for i, b in enumerate(ring):
            successor[b, (x, y)] = ((x, y), ring[i - 1])

    owner, faces = {}, []
    for start in sorted(successor):
        if start in owner:
            continue
        edge = start
        points = []
        twice_area = perimeter = 0
        while edge not in owner:
            (x, y), (s, t) = edge
            owner[edge] = len(faces)
            points.append((x, y))
            twice_area += x * t - s * y
            perimeter += abs(x - s) + abs(y - t)
            edge = successor[edge]
        if edge != start or len(points) != len(set(points)) or not twice_area:
            raise ValueError("open or non-simple wall boundary")
        faces.append((points, twice_area, perimeter))

    # One connected component, one clockwise exterior and E - V + 1 rooms.
    # The two sides of every edge cancel in the signed sum of boundaries.
    if (
        len(faces) != len(edges) - len(neighbors) + 2
        or sum(a < 0 for _, a, _ in faces) != 1
        or sum(a for _, a, _ in faces) != 0
    ):
        raise ValueError("disconnected or inconsistent faces")
    return owner, faces


def _verify_chambers(edges, owner, faces):
    """Independently flood open space in sparse vertical slabs.

    Each live band is bounded by consecutive horizontal walls or frame
    edges. Start a chamber fragment immediately to the right of each
    vertical barrier. Link fragments wherever bands meet past a wall end.
    An unchanged band is carried across arbitrarily many events at no cost.
    No rotation ordering, polygon area formula or dense raster is used here.
    """
    events = defaultdict(lambda: (set(), {}, []))
    ys = set()
    for x, y, s, t in edges:
        if y == t:
            events[x][0].add(y)
            events[s][1][y] = x
            ys.add(y)
        else:
            events[x][2].append((y, t))
    left, right = min(events) - 1, max(events) + 1
    floor, ceiling = min(ys) - 1, max(ys) + 1
    active = _Rows(ys | {floor, ceiling})
    active.update(floor, 1)
    active.update(ceiling, 1)
    # Index a band by its lower boundary. Fragment 0 contains the frame.
    band, since = {floor: 0}, {floor: left}
    area, rim, labels, links = [0], [0], [set()], [[]]

    for x, (starts, ends, barriers) in sorted(events.items()):
        # Split left bands to align the two partitions at every corner.
        for y in sorted(starts - ends.keys()):
            lo = active.below(y)
            band[y], since[y] = band[lo], since[lo]
            active.update(y, 1)
        for y, prev in ends.items():
            north, south = band[y], band[active.below(y)]
            rim[north] += x - prev
            rim[south] += x - prev
            labels[north].add(owner[(prev, y), (x, y)])
            labels[south].add(owner[(x, y), (prev, y)])
        for a, b in barriers:
            if active.above(a) != b:
                raise ValueError("unsplit wall intersection")
            west, east = band[a], len(area)
            area[west] += (x - since[a]) * (b - a)
            rim[west] += b - a
            labels[west].add(owner[(x, a), (x, b)])
            area.append(0)
            rim.append(b - a)
            labels.append({owner[(x, b), (x, a)]})
            links.append([])
            band[a], since[a] = east, x
        for y in sorted(ends.keys() - starts):
            lo, hi = active.below(y), active.above(y)
            below, above = band[lo], band.pop(y)
            area[below] += (x - since[lo]) * (y - lo)
            area[above] += (x - since.pop(y)) * (hi - y)
            links[below].append(above)
            links[above].append(below)
            active.update(y, -1)
            since[lo] = x
    area[band[floor]] += (right - since[floor]) * (ceiling - floor)

    seen, matched = set(), set()
    for seed in range(len(area)):
        if seed in seen:
            continue
        todo, ids = [seed], set()
        total = perimeter = 0
        while todo:
            i = todo.pop()
            if i not in seen:
                seen.add(i)
                todo.extend(links[i])
                ids.update(labels[i])
                total += area[i]
                perimeter += rim[i]
        if len(ids) != 1 or not ids.isdisjoint(matched):
            raise ValueError("chamber and cycle boundaries disagree")
        matched.update(ids)
        _, twice_area, length = faces[ids.pop()]
        if seed == 0:
            total -= (right - left) * (ceiling - floor)
        if twice_area != 2 * total or perimeter != length:
            raise ValueError("chamber and cycle measurements disagree")
    if len(matched) != len(faces):
        raise ValueError("missing chamber")


def analyze(lines):
    """Return exact centerline takeoff for one connected orthogonal plan.

    Input segments are (x0,y0,x1,y1), each coordinate an int or Fraction.
    Cycles start at the lexicographically smallest vertex and omit its final
    repetition. Room orientation is CCW, exterior orientation is clockwise.
    """
    lines = list(lines)
    unit = 1
    for line in lines:
        if len(line) != 4 or any(type(v) not in (int, Fraction) for v in line):
            raise ValueError("expected exact wall coordinates")
        for v in line:
            unit = lcm(unit, v.denominator)
            if unit.bit_length() > 512:
                raise ValueError("excessive wall coordinate precision")
    edges = _split(lines, unit)
    owner, faces = _cycles(edges)
    _verify_chambers(edges, owner, faces)
    length = sum(s - x + t - y for x, y, s, t in edges)
    if 2 * length != sum(p for _, _, p in faces):
        raise ValueError("wall length conservation failed")

    exact = {v: Fraction(v, unit) for v in {v for edge in edges for v in edge}}
    rooms = []
    exterior = []
    for points, twice_area, perimeter in faces:
        vertices = [(exact[x], exact[y]) for x, y in points]
        if twice_area < 0:
            exterior = vertices
        else:
            rooms.append(
                {
                    "vertices": vertices,
                    "area": Fraction(twice_area, 2 * unit**2),
                    "perimeter": Fraction(perimeter, unit),
                }
            )
    return {
        "rooms": rooms,
        "wall_length": Fraction(length, unit),
        "edges": [tuple(exact[v] for v in edge) for edge in edges],
        "exterior": exterior,
    }
