"""Finite synthetic checks for competing quotas and cutting-stock round-up gaps.

SYNTHETIC_EXAMPLE_DO_NOT_BID. The trees implement Lemma 2.1 of *Additive
hardness and unbounded configuration gaps in bin packing*. The stock orders
below are separate small type-LP examples. The asymptotic reduction in
instance.tex uses P_0 = 100**11 and is outside this finite audit.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction as Q
from math import ceil

from .cutting_stock import max_kits, min_bars


@dataclass(eq=False)
class _Vertex:
    color: int = 0
    children: list[tuple[int, _Vertex]] = field(default_factory=list)

    def chains(self, length: int, count: int, compress: bool):
        # A multiplicity represents disjoint copies. Only compress in the last
        # phase, as earlier leaves receive different spines in the next phase.
        for _ in range(1 if compress else count):
            tip = self
            for step in range(length):
                child = _Vertex()
                tip.children.append((count if compress and not step else 1, child))
                tip = child
            yield tip


def _grow(d: int) -> tuple[_Vertex, tuple[int, ...]]:
    if type(d) is not int or d not in (1, 2):
        raise ValueError("finite tree audit supports d = 1 or 2")
    root = _Vertex()
    leaves = [root]
    quotas = []
    for phase in range(2 * d - 1):
        compress = phase == 2 * d - 2
        starts, leaves = leaves, []
        n = len(starts)
        for i, parent in enumerate(starts, 1):
            quota = 1 << (i - 1)
            quotas.append(quota)
            tails = 1 + (1 << n) - (1 << i)
            for color in (1, -1):
                for tip in parent.chains(i, quota, compress):
                    tip.color = color
                    leaves.extend(tip.chains(n - i, tails, compress))
    return root, tuple(quotas)


def _coverable(root: _Vertex, quotas: tuple[int, ...]) -> bool:
    """Exact depth-budget DP for all path covers of the auxiliary tree.

    Any shared cover projects to a cover here by taking the union of its
    marks. Projection can only reduce usage at a depth. Ruling out a cover
    here therefore excludes *every* shared allocation in the pruned copies.
    """
    zero = (0,) * len(quotas)

    def covers(node, level):
        # A minimal cover either selects this vertex or covers every child
        # independently. Earlier selections make subsequent marks redundant.
        options = set()
        if level and quotas[level - 1]:
            options.add(zero[:level - 1] + (1,) + zero[level:])
        if not node.children:
            return options
        children = [(count, covers(child, level + 1)) for count, child in node.children]
        if any(not choices for _, choices in children):
            return options

        # Reject an impossible convolution before expanding identical siblings.
        # Only levels used by some child option can contribute to this budget.
        required = sum(count * min(map(sum, choices)) for count, choices in children)
        available = sum(q for j, q in enumerate(quotas)
                        if any(v[j] for _, choices in children for v in choices))
        if required > available:
            return options
        totals = {zero}
        for count, choices in children:
            for _ in range(count):
                totals = {
                    tuple(x + y for x, y in zip(a, b))
                    for a in totals for b in choices
                    if all(x + y <= q for x, y, q in zip(a, b, quotas))
                }
        return options | totals

    return bool(covers(root, 0))


def competing_trees(d: int) -> dict:
    """Audit the two retained path families and their depth quotas exactly."""
    root, quotas = _grow(d)
    marked = {1: set(), -1: set()}

    def retain(node, red, blue):
        red += node.color == 1
        blue += node.color == -1
        if not node.children:
            if red + blue != 2 * d - 1:
                raise RuntimeError("invalid colored path")
            plus, minus = red >= d, blue >= d
        else:
            families = [retain(child, red, blue) for _, child in node.children]
            plus = any(a for a, _ in families)
            minus = any(b for _, b in families)
        if (node.color == 1 and plus) or (node.color == -1 and minus):
            marked[node.color].add(node)
        return plus, minus

    if not all(retain(root, 0, 0)):
        raise RuntimeError("empty retained tree")
    marks = {color: [0] * len(quotas) for color in marked}

    def replay(node, depth, copies, plus_hits, minus_hits):
        # Count actual marked vertices once per copy, independently of the
        # number of leaves below them. Check the hit count on every path.
        if node in marked[1]:
            plus_hits += 1
            marks[1][depth - 1] += copies
        if node in marked[-1]:
            minus_hits += 1
            marks[-1][depth - 1] += copies
        if not node.children:
            if depth != len(quotas) or (plus_hits >= d) == (minus_hits >= d):
                raise RuntimeError("separate markings did not partition all complete paths")
            return copies * (plus_hits >= d), copies * (minus_hits >= d)
        plus = minus = 0
        for count, child in node.children:
            a, b = replay(child, depth + 1, copies * count, plus_hits, minus_hits)
            plus += a
            minus += b
        return plus, minus

    paths = replay(root, 0, 1, 0, 0)
    if not all(paths) or any(n > q for counts in marks.values() for n, q in zip(counts, quotas)):
        raise RuntimeError("separate markings exceeded quotas")
    if _coverable(root, quotas):
        raise RuntimeError("shared quotas did not exclude a cover")
    return {
        "d": d, "depth": len(quotas), "quotas": quotas, "paths": paths,
        "marks": (marks[1], marks[-1]), "shared_cover": False,
    }


def _orders():
    # For reciprocal sizes, pure columns attain the volume lower bound.
    for denominators, demand in [((3, 4, 11), (2, 3, 6)), ((2, 3, 5), (1, 2, 4))]:
        sizes = tuple(Q(1, k) for k in denominators)
        columns = tuple(
            (Q(n, k), tuple(k if i == j else 0 for j in range(len(demand))))
            for i, (n, k) in enumerate(zip(demand, denominators))
        )
        yield sizes, demand, columns

    # Perturb 1/5 by integer offsets. Each listed five-piece pattern has
    # zero total offset. Their half-sum gives an integral ten-piece order.
    sizes = tuple(Q(70 + x, 350) for x in (-10, -6, 0, 2, 9))
    patterns = ((2, 0, 0, 1, 2), (0, 3, 0, 0, 2), (0, 1, 1, 3, 0), (0, 0, 5, 0, 0))
    yield sizes, (1, 2, 3, 2, 2), tuple((Q(1, 2), p) for p in patterns)


def _fits(pieces, rooms):
    """Exhaustive physical placement, independent of the pattern solver."""
    if not pieces:
        return True
    seen = set()
    for i, room in enumerate(rooms):
        if room >= pieces[0] and room not in seen:
            seen.add(room)
            remaining = rooms[:i] + (room - pieces[0],) + rooms[i + 1:]
            if _fits(pieces[1:], remaining):
                return True
    return False


def _gap(sizes, demand, columns):
    # Unit bar prices equal to item sizes are dual feasible by capacity.
    # Check a matching primal solution in the unrestricted numerical-type LP.
    volume = sum(n * s for n, s in zip(demand, sizes, strict=True))
    made = [Q(0)] * len(sizes)
    for weight, pattern in columns:
        if (weight <= 0 or any(type(n) is not int or n < 0 for n in pattern)
                or sum(n * s for n, s in zip(pattern, sizes, strict=True)) > 1):
            raise RuntimeError("invalid fractional cutting pattern")
        for i, n in enumerate(pattern):
            made[i] += weight * n
    if tuple(made) != demand or sum(w for w, _ in columns) != volume:
        raise RuntimeError("unmatched primal and dual bounds")
    rounded = ceil(volume)
    pieces = sorted((s for s, n in zip(sizes, demand) for _ in range(n)), reverse=True)
    if _fits(pieces, (1,) * rounded) or not _fits(pieces, (1,) * (rounded + 1)):
        raise RuntimeError("expected a one-bar round-up gap")
    short = max_kits(((1, rounded),), sizes, demand=demand)
    quoted = min_bars(1, sizes, demand=demand)
    if short.lp_bound != rounded / volume or short.kits:
        raise RuntimeError("integer stock verification failed")
    return {
        "lp": str(volume), "rounded": rounded, "optimal": rounded + 1,
        "quoted": quoted, "piece_limit": 1 // min(sizes),
    }


def run_audit() -> dict:
    """Fail closed on any incorrect marking, fractional bound or integer plan."""
    trees = [competing_trees(d) for d in (1, 2)]
    gaps = [_gap(*order) for order in _orders()]
    under_quotes = sum(gap["quoted"] < gap["optimal"] for gap in gaps)
    passed = all(gap["quoted"] == gap["optimal"] for gap in gaps)
    return {"trees": trees, "gaps": gaps, "under_quotes": under_quotes, "passed": passed}
