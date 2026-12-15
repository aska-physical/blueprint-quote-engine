"""Exact Maxwell reciprocals for connected, straight-line planar trusses.

An edge density w gives force w * (p_j - p_i) at joint i. Positive values
mean tension. External forces include the reactions and act at exterior joints.
A closed reciprocal certifies equilibrium only. It gives no stability or load
rating, even in the absence of infinitesimal mechanisms.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from functools import cmp_to_key
from math import gcd, lcm
from random import Random

Point = tuple[Fraction, Fraction]
Edge = tuple[int, int]


@dataclass(frozen=True)
class Reciprocal:
    """The dual is rotated 90 degrees CCW from the force diagram.

    Each dual edge runs from the right to the left face of the input bar.
    At a loaded joint the exterior face splits into sectors. Additional dual
    nodes represent these sectors and load_edges gives (joint, start, end).
    The free-frame Maxwell count is bars - (2*joints - 3).
    """

    rank: int
    maxwell_count: int
    mechanisms: int
    self_stresses: tuple[tuple[Fraction, ...], ...]
    stresses: tuple[Fraction, ...]
    faces: tuple[tuple[int, ...], ...]
    dual_points: tuple[Point, ...]
    dual_edges: tuple[Edge, ...]
    load_edges: tuple[tuple[int, int, int], ...]


def _exact(values):
    values = tuple(values)
    if any(type(x) not in (int, Fraction) for x in values):
        raise ValueError("expected integers or Fractions")
    return values


def _vectors(values, dimension):
    vectors = tuple(_exact(v) for v in values)
    if any(len(v) != dimension for v in vectors):
        raise ValueError("wrong vector dimension")
    return vectors


def _check_edges(n, edges):
    for a, b in edges:
        if type(a) is not int or type(b) is not int or not (0 <= a < n and 0 <= b < n and a != b):
            raise ValueError("invalid joint index or loop")


def _orientation(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _embedding(points, edges):
    """Reject unsplit intersections, then trace faces with their interior left."""
    rings = [[] for _ in points]
    boxes = []
    for a, b in edges:
        p, q = points[a], points[b]
        x0, x1 = sorted((p[0], q[0]))
        y0, y1 = sorted((p[1], q[1]))
        for u, v, left, right, low, high in boxes:
            if x0 > right or x1 < left or y0 > high or y1 < low:
                continue
            if p in (u, v) or q in (u, v):
                # Incident edges may touch but overlapping rays are invalid.
                if (
                    _orientation(p, q, u) == _orientation(p, q, v) == 0
                    and (min(x1, right) > max(x0, left) or min(y1, high) > max(y0, low))
                ):
                    raise ValueError("overlapping bars")
            elif (
                _orientation(p, q, u) * _orientation(p, q, v) <= 0
                and _orientation(u, v, p) * _orientation(u, v, q) <= 0
            ):
                raise ValueError("unsplit intersection")
        boxes.append((p, q, x0, x1, y0, y1))
        rings[a].append(b)
        rings[b].append(a)

    successor = {}
    for i, ring in enumerate(rings):
        x, y = points[i]

        def compare(a, b):
            ax, ay = points[a]
            bx, by = points[b]
            lower_a = ay < y or (ay == y and ax < x)
            lower_b = by < y or (by == y and bx < x)
            return lower_a - lower_b or _orientation(points[i], points[b], points[a])

        ring.sort(key=cmp_to_key(compare))
        for j, v in enumerate(ring):
            successor[v, i] = i, ring[j - 1]

    owner, faces, areas = {}, [], []
    for first in successor:
        if first in owner:
            continue
        edge, cycle, area = first, [], 0
        while edge not in owner:
            owner[edge] = len(faces)
            a, b = edge
            cycle.append(a)
            area += _orientation((0, 0), points[a], points[b])
            edge = successor[edge]
        faces.append(tuple(cycle))
        areas.append(area)
    if not faces or len(faces) != len(edges) - len(points) + 2:
        raise ValueError("disconnected truss")
    exterior = areas.index(min(areas))
    return owner, tuple(faces), exterior


def _equilibrium(rows, m):
    """Sparse fraction-free elimination on [equilibrium matrix | minus loads]."""
    pivots = {}
    for row in rows:
        while row:
            j = min(row)
            if j == m:
                raise ValueError("loads outside equilibrium space")
            if j not in pivots:
                pivots[j] = row
                break
            other = pivots[j]
            d = gcd(row[j], other[j])
            a, b = other[j] // d, row[j] // d
            if a != 1:
                row = {k: a * v for k, v in row.items()}
            for k, v in other.items():
                value = row.get(k, 0) - b * v
                if value:
                    row[k] = value
                else:
                    row.pop(k, None)
            if row:
                d = gcd(*row.values())
                if d > 1:
                    row = {k: v // d for k, v in row.items()}

    def solve(free=None):
        values = [Fraction(0)] * m
        if free is not None:
            values[free] = Fraction(1)
        for j in sorted(pivots, reverse=True):
            row = pivots[j]
            rhs = row.get(m, 0) if free is None else 0
            for k, v in row.items():
                if k != m and k != j and values[k]:
                    rhs -= v * values[k]
            values[j] = Fraction(rhs, row[j])
        return tuple(values)

    basis = tuple(solve(j) for j in range(m) if j not in pivots)
    return len(pivots), basis, solve()


def _bar_forces(points, edges, stresses, loads):
    """Replay force balance in the original coordinates, independent of elimination."""
    residuals = [list(load) for load in loads]
    forces = []
    for (a, b), w in zip(edges, stresses):
        x, y = points[a]
        u, v = points[b]
        force = w * (u - x), w * (v - y)
        for j, f in enumerate(force):
            residuals[a][j] += f
            residuals[b][j] -= f
        forces.append(force)
    if any(x or y for x, y in residuals):
        raise ValueError("nonzero joint residual")
    return forces


def _split_exterior(owner, faces, exterior, loads):
    # Across a loaded exterior wedge the outgoing half-edge's left sector
    # connects to the incoming half-edge's left sector by the applied force.
    rim = faces[exterior]
    loaded = {i for i, load in enumerate(loads) if any(load)}
    if any(rim.count(i) != 1 for i in loaded):
        raise ValueError("loads need a unique exterior sector")
    if not loaded:
        return ()
    start = rim.index(min(loaded))
    rim = rim[start:] + rim[:start]
    sector, gaps = exterior, []
    for k, a in enumerate(rim):
        b = rim[(k + 1) % len(rim)]
        owner[a, b] = sector
        if b in loaded:
            following = exterior if b == rim[0] else len(faces) + len(gaps)
            gaps.append((b, following, sector))
            sector = following
    return tuple(gaps)


def _integrate(size, increments):
    """Integrate dual increments. Every alternative path must close exactly."""
    neighbors = [[] for _ in range(size)]
    for a, b, (fx, fy) in increments:
        neighbors[a].append((b, -fy, fx))
        neighbors[b].append((a, fy, -fx))
    points = [None] * size
    points[0] = (Fraction(0), Fraction(0))
    todo = [0]
    while todo:
        i = todo.pop()
        x, y = points[i]
        for j, dx, dy in neighbors[i]:
            target = x + dx, y + dy
            if points[j] is None:
                points[j] = target
                todo.append(j)
            elif points[j] != target:
                raise ValueError("reciprocal polygon does not close")
    if None in points:
        raise ValueError("disconnected dual")
    return tuple(points)


def verify_truss(points, edges, *, loads=None, stresses=None) -> Reciprocal:
    """Solve or check a pin-jointed framework. Inputs are integers or Fractions.

    Edges use zero-based joint indices. Supply one load per point including
    reactions. If stresses are omitted we solve with zero free coordinates,
    or select the first self-stress for an unloaded redundant frame. An
    unloaded isostatic frame necessarily gives a collapsed reciprocal.
    """
    points = _vectors(points, 2)
    edges = tuple(tuple(e) for e in edges)
    n, m = len(points), len(edges)
    if n < 2 or len(set(points)) != n:
        raise ValueError("expected distinct joints")
    _check_edges(n, edges)
    loads = ((0, 0),) * n if loads is None else _vectors(loads, 2)
    if len(loads) != n:
        raise ValueError("expected one load per joint")
    unit = lcm(*(v.denominator for p in points + loads for v in p))
    grid = tuple(tuple(int(v * unit) for v in p) for p in points)
    owner, faces, exterior = _embedding(grid, edges)
    gaps = _split_exterior(owner, faces, exterior, loads)
    rows = [{m: -int(v * unit)} if v else {} for load in loads for v in load]
    for k, (a, b) in enumerate(edges):
        dx, dy = grid[b][0] - grid[a][0], grid[b][1] - grid[a][1]
        for j, v in enumerate((dx, dy)):
            if v:
                rows[2 * a + j][k] = v
                rows[2 * b + j][k] = -v

    rank, basis, particular = _equilibrium(rows, m)
    count = m - (2 * n - 3)
    mechanisms = 2 * n - 3 - rank
    if mechanisms < 0 or len(basis) - mechanisms != count:
        raise ValueError("inconsistent Maxwell count")
    for mode in basis:
        _bar_forces(points, edges, mode, ((0, 0),) * n)
    if stresses is None:
        stresses = basis[0] if basis and not gaps else particular
    else:
        stresses = tuple(map(Fraction, _exact(stresses)))
    if len(stresses) != m:
        raise ValueError("expected one force density per bar")

    forces = _bar_forces(points, edges, stresses, loads)
    dual_edges = tuple((owner[b, a], owner[a, b]) for a, b in edges)
    increments = [(a, b, f) for (a, b), f in zip(dual_edges, forces)]
    increments.extend((a, b, loads[i]) for i, a, b in gaps)
    dual = _integrate(len(faces) + max(0, len(gaps) - 1), increments)
    return Reciprocal(rank, count, mechanisms, basis, stresses, faces, dual, dual_edges, gaps)


def warren_truss(seed: int):
    """Synthetic simply supported 6–10 panel Warren truss under deck loads."""
    rng = Random(seed)
    panels = rng.randrange(6, 11)
    half_width, height = rng.randrange(8, 17), rng.randrange(10, 22)
    n = 2 * panels + 1
    points = tuple((i * half_width, (i % 2) * height) for i in range(n))
    edges = tuple((i, i + gap) for gap in (1, 2) for i in range(n - gap))
    forces = [0 if i % 2 == 0 else -rng.randrange(1, 31) for i in range(n)]
    forces[-1] = Fraction(-sum(i * v for i, v in enumerate(forces)), n - 1)
    forces[0] = -sum(forces)
    return points, edges, tuple((0, v) for v in forces)


def displacement_energy(displacements, members, stiffness) -> Fraction:
    """Evaluate vᵀ(Ω ⊗ I + κRᵀR)v for one trial, with unnormalized bar vectors.

    Members are (start, end, bar_vector, density). Supplying the bar vector
    explicitly accommodates periodic offsets. A negative trial disproves
    stability. A positive trial says nothing about untested directions.
    """
    _exact((stiffness,))
    if stiffness < 0 or not displacements or not displacements[0]:
        raise ValueError("expected nonnegative stiffness and a displacement field")
    dim = len(displacements[0])
    velocities = _vectors(displacements, dim)
    total = Fraction(0)
    for i, j, bar, density in members:
        _check_edges(len(velocities), ((i, j),))
        _exact((density,))
        bar = _exact(bar)
        if len(bar) != dim or not any(bar):
            raise ValueError("invalid bar direction")
        diff = [a - b for a, b in zip(velocities[i], velocities[j])]
        rate = sum(d * v for d, v in zip(bar, diff))
        total += density * sum(v * v for v in diff) + stiffness * rate**2
    return total
