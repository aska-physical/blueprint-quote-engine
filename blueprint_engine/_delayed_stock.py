"""Exact Gilmore–Gomory relaxation and integral bar completion for large masters."""
from __future__ import annotations

from fractions import Fraction as Q
from math import ceil, gcd, lcm

from ._pricing import PricingLimit, price
from .cutting_stock import KitPlan, SearchLimit


def _units(inventory, sizes):
    """Change units, including all kerf shifts, without rounding."""
    lengths = (*sizes, *(s for s, _ in inventory))
    scale = lcm(*(s.denominator for s in lengths))
    values = [s.numerator * (scale // s.denominator) for s in lengths]
    unit = gcd(*values)
    return tuple(x // unit for x in values[len(sizes):]), tuple(x // unit for x in values[:len(sizes)])


def _price(*args, **kwargs):
    try:
        return price(*args, **kwargs)
    except PricingLimit as exc:
        raise SearchLimit(str(exc)) from exc


def _relaxation(rooms, counts, sizes, needs):
    """Return LP kit capacity, normalized part prices and basic pattern uses.

    Keep only the current inverse basis and its RHS, multiplied by the
    determinant. A pattern column is +1 in its stock row and -p in the
    part rows. All omitted columns, including former basic patterns, are
    checked by exact pricing before declaring optimality.
    """
    m, n = len(rooms), len(sizes)
    shortest = min(sizes)
    active = [j for j in range(m) if counts[j] and rooms[j] >= shortest]
    h = m + n
    rhs = counts + (0,) * n
    mat = [[int(i == j) for j in range(h)] + [b] for i, b in enumerate(rhs)]
    basis = [None] * h
    kits = None
    det = 1
    for _ in range(10_000_000 // (h * h)):
        entering = None
        if kits is None:
            # Initial kit column. Its first pivots are usually degenerate.
            column = list(enumerate(needs, m))
        else:
            # Kits is the only profit-bearing column, so its inverse row
            # gives all dual multipliers with a common denominator det.
            dual = mat[kits][:-1]
            if min(dual) < 0:
                column = [(dual.index(min(dual)), 1)]  # re-enter a slack
            else:
                weights = tuple(dual[m:])
                positive = [i for i, v in enumerate(weights) if v]
                gain = 0
                for j in active:
                    if len(positive) == 1:
                        i = positive[0]
                        copies = rooms[j] // sizes[i]
                        value = copies * weights[i]
                        pattern = (0,) * i + (copies,) + (0,) * (n - i - 1)
                    else:
                        value, pattern = _price(rooms[j], sizes, weights)
                    if value - dual[j] > gain:
                        gain, entering = value - dual[j], (j, pattern)
                if entering is None:
                    if (sum(v * k for v, k in zip(weights, needs)) != det
                            or sum(v * c for v, c in zip(dual, counts)) != mat[kits][-1]):
                        raise ArithmeticError("invalid delayed master certificate")
                    prices = tuple(Q(v, det) for v in weights)
                    bound = Q(mat[kits][-1], det)
                    uses = tuple((*p, Q(row[-1], det)) for p, row in zip(basis, mat) if p and row[-1])
                    return bound, prices, uses
                j, pattern = entering
                column = [(j, 1)] + [(i, -v) for i, v in enumerate(pattern, m) if v]

        direction = [sum(row[i] * v for i, v in column) for row in mat]
        # Perturb the initial RHS by successive positive infinitesimals.
        # The inverse columns give their exact lexicographic tie breakers.
        pivot = None
        for i, d in enumerate(direction):
            if d > 0:
                if pivot is None:
                    pivot = i
                    continue
                a, b = mat[i], mat[pivot]
                e = direction[pivot]
                delta = a[-1] * e - b[-1] * d
                if not delta:
                    delta = next((x * e - y * d for x, y in zip(a, b) if x * e != y * d), 0)
                if delta < 0:
                    pivot = i
        if pivot is None:
            raise ArithmeticError("unbounded stock relaxation")
        if kits is None:
            kits = pivot
        elif kits == pivot:
            kits = None
        basis[pivot] = entering
        new_det = direction[pivot]
        base = mat[pivot]
        for i, (row, d) in enumerate(zip(mat, direction)):
            if i != pivot:
                if d:
                    mat[i] = [(x * new_det - y * d) // det for x, y in zip(row, base)]
                elif det != new_det:
                    mat[i] = [x * new_det // det for x in row]
        det = new_det
    raise SearchLimit("delayed cutting-stock pivot budget exceeded")


def _greedy(rooms, counts, sizes, order, demand):
    """Batch identical bars together, even on very large inventories."""
    remaining = list(demand)
    plan = []
    for j in sorted(range(len(rooms)), key=rooms.__getitem__, reverse=True):
        left = counts[j]
        while left:
            p = [0] * len(sizes)
            free = rooms[j]
            copies = left
            for i in order:
                take = min(remaining[i], free // sizes[i])
                if take:
                    p[i] = take
                    free -= take * sizes[i]
                    copies = min(copies, remaining[i] // take)
            if not any(p):
                break
            plan.append((j, tuple(p), copies))
            left -= copies
            for i in order:
                remaining[i] -= p[i] * copies
    return None if any(remaining) else tuple(plan)


def _suffix_fills(room, indices, sizes, remaining, depth):
    """Reachable weights for tight integer branches on modest lattices.

    The per-level bit budget decreases with depth so suspended iterators
    together use less than 16 MiB of bitsets. Wider grids skip this filter.
    """
    if room * len(indices) * (depth + 1) > (16 << 20):
        return None
    keep = (1 << (room + 1)) - 1
    suffix = [1] * (len(indices) + 1)
    for k in reversed(range(len(indices))):
        i = indices[k]
        count = min(remaining[i], room // sizes[i])
        weight, reachable = sizes[i], suffix[k + 1]
        step = 1
        while count:
            copies = min(count, step)
            reachable |= (reachable << (weight * copies)) & keep
            count -= copies
            step *= 2
        suffix[k] = reachable
    return suffix


def _complete(rooms, counts, sizes, needs, target, lp_bound, prices, uses):
    """Construct target kits or refute the target by exact integral search."""
    demand = tuple(target * v for v in needs)
    order = sorted(range(len(sizes)), key=sizes.__getitem__, reverse=True)
    plan = _greedy(rooms, counts, sizes, order, demand)
    if plan is not None:
        return plan

    # A rounded-down fractional solution is only a starting point. Failure
    # here never eliminates a possible integer solution.
    prefix = []
    left, missing = list(counts), list(demand)
    for j, p, x in uses:
        k = int(x * target / lp_bound)
        if k:
            prefix.append((j, p, k))
            left[j] -= k
            for i, v in enumerate(p):
                missing[i] = max(0, missing[i] - k * v)
    if prefix:
        tail = _greedy(rooms, left, sizes, order, missing)
        if tail is not None:
            return tuple(prefix) + tail

    # Search over complete bars, so each branch fixes a pattern and the
    # residual problem still has unconstrained pattern variables. Reprice
    # the root dual under the residual copy caps for a valid node bound.
    budget = 500_000
    failed = set()

    def visit(remaining, stock, depth):
        nonlocal budget
        if not any(remaining):
            return ()
        if depth > 256:
            raise SearchLimit("cutting-stock completion depth exceeded")
        if (remaining, stock) in failed:
            return None
        budget -= 100
        if budget < 0:
            raise SearchLimit("cutting-stock completion budget exceeded")
        span = sum(w * v for w, v in zip(sizes, remaining))
        waste = sum(r * c for r, c in zip(rooms, stock)) - span
        indices = [i for i in order if remaining[i]]
        first = indices[0]
        bars = [j for j, c in enumerate(stock) if c]
        if waste < 0 or not any(rooms[j] >= sizes[first] for j in bars):
            return None
        bound = sum(stock[j] * _price(rooms[j], sizes, prices, bounds=remaining)[0] for j in bars)
        if bound < sum(p * v for p, v in zip(prices, remaining)):
            return None

        def patterns(k, free):
            nonlocal budget
            # Each individual bar can waste at most the global slack.
            if suffix is not None and free > waste and not ((suffix[k] >> (free - waste)) & mask):
                return
            i = indices[k]
            limit = min(remaining[i], free // sizes[i])
            # Some bar contains a longest outstanding item. Move other
            # pieces onto it until no further part fits. Thus we may fill
            # the final (shortest) type greedily without losing feasibility.
            least = max(int(k == 0), limit if k + 1 == len(indices) else 0)
            for v in range(limit, least - 1, -1):
                budget -= 1
                if budget < 0:
                    raise SearchLimit("cutting-stock completion budget exceeded")
                pattern[i] = v
                rest = free - v * sizes[i]
                if k + 1 < len(indices):
                    yield from patterns(k + 1, rest)
                elif rest <= waste:
                    yield tuple(pattern)

        tried = set()
        for j in bars:
            if rooms[j] < sizes[first] or rooms[j] in tried:
                continue
            tried.add(rooms[j])
            pattern = [0] * len(sizes)
            next_stock = stock[:j] + (stock[j] - 1,) + stock[j + 1:]
            suffix = _suffix_fills(rooms[j], indices, sizes, remaining, depth) if waste < rooms[j] else None
            mask = (1 << (waste + 1)) - 1 if suffix is not None else 0
            for p in patterns(0, rooms[j]):
                residual = tuple(a - b for a, b in zip(remaining, p))
                tail = visit(residual, next_stock, depth + 1)
                if tail is not None:
                    return ((j, p, 1),) + tail
        failed.add((remaining, stock))
        return None

    return visit(demand, counts, 0)


def delayed_kits(inventory, lengths, needs):
    rooms, sizes = _units(inventory, lengths)
    counts = tuple(n for _, n in inventory)
    bound, prices, uses = _relaxation(rooms, counts, sizes, needs)
    high, low, best = int(bound), 0, ()
    target = high
    while low < high:
        plan = _complete(rooms, counts, sizes, needs, target, bound, prices, uses)
        if plan is not None:
            low, best = target, plan
        else:
            high = target - 1
        target = (low + high + 1) // 2
    return KitPlan(low, best, prices, bound)


def delayed_bars(room, lengths, needs):
    rooms, sizes = _units(((room, 1),), lengths)
    # Homogeneity for a single stock: the minimum fractional bars per
    # order is the reciprocal of the maximum fractional kits per bar.
    bound, prices, uses = _relaxation(rooms, (1,), sizes, needs)
    low = ceil(1 / bound)
    high = sum((n + c - 1) // c for n, c in zip(needs, (rooms[0] // s for s in sizes)))
    target = low
    while low < high:
        plan = _complete(rooms, (target,), sizes, needs, 1, bound, prices, uses)
        if plan is not None:
            high = target
        else:
            low = target + 1
        target = (low + high) // 2
    return low
