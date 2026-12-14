"""Exact one-dimensional cutting stock with loss only between adjacent pieces."""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, comb

Length = int | Fraction
Pattern = tuple[int, ...]


class SearchLimit(RuntimeError):
    """The exact solve exceeded its work budget. No purchase is certified."""


@dataclass(frozen=True)
class KitPlan:
    """Integral cuts and the root relaxation's upper bound.

    Each plan entry is (stock index, part multiplicities, number of bars).
    Prices are nonnegative part weights normalized to one per complete kit.
    Sum each stock's maximum pattern weight times its inventory to replay
    lp_bound. Branching proves optimality if its floor exceeds kits.
    """

    kits: int
    plan: tuple[tuple[int, Pattern, int], ...]
    prices: tuple[Fraction, ...]
    lp_bound: Fraction


def _length(value: Length, *, allow_zero: bool = False) -> Fraction:
    if type(value) not in (int, Fraction) or value < 0 or (not allow_zero and not value):
        raise ValueError("expected a positive rational length or nonnegative kerf")
    return Fraction(value)


def _parts(lengths: Sequence[Length], kerf: Length) -> tuple[tuple[Fraction, ...], Fraction]:
    loss = _length(kerf, allow_zero=True)
    sizes = tuple(_length(length) + loss for length in lengths)
    if not sizes:
        raise ValueError("at least one part is required")
    return sizes, loss


def _demand(demand: Sequence[int] | None, n: int) -> Pattern:
    counts = (1,) * n if demand is None else tuple(demand)
    if len(counts) != n or any(type(c) is not int or c <= 0 for c in counts):
        raise ValueError("expected one positive integer demand per part")
    return counts


def _patterns(room: Fraction, sizes: tuple[Fraction, ...], maximal: bool) -> Iterator[Pattern]:
    # For kit production, surplus is allowed. Every pattern can be extended
    # to a maximal one by filling the residual capacity with the shortest part.
    last = min(range(len(sizes)), key=sizes.__getitem__)
    order = [i for i in range(len(sizes)) if i != last] + [last]
    counts = [0] * len(sizes)

    def visit(depth: int, remaining: Fraction) -> Iterator[Pattern]:
        i = order[depth]
        limit = remaining // sizes[i]
        for n in range(limit if maximal and i == last else 0, limit + 1):
            counts[i] = n
            if i != last:
                yield from visit(depth + 1, remaining - n * sizes[i])
            elif any(counts):
                yield tuple(counts)

    yield from visit(0, room)


def feasible_patterns(stock_length: Length, lengths: Sequence[Length], kerf: Length = 0) -> Iterator[Pattern]:
    """Enumerate every nonempty count vector with n pieces and n−1 kerf gaps."""
    sizes, loss = _parts(lengths, kerf)
    return _patterns(_length(stock_length) + loss, sizes, maximal=False)


def _large_master(inventory, sizes) -> bool:
    """Count maximal columns up to the switch point without allocating them.

    Omit one shortest type. Every feasible vector on the remaining types
    extends uniquely to a maximal pattern by filling with that type.
    """
    shortest, *others = sorted(sizes)
    remaining = 4096

    def count(room, n, limit):
        if not n:
            return 1
        if n == 1:
            return 1 + room // others[0]
        # Every multiset of up to k copies from the first n types fits.
        k = room // others[n - 1]
        if k >= limit or comb(n + k, n) > limit:
            return limit + 1
        total = 0
        for _ in range(k + 1):
            total += count(room, n - 1, limit - total)
            if total > limit:
                break
            room -= others[n - 1]
        return total

    for room, stock in inventory:
        if stock and room >= shortest:
            # For one stock, an upper bound can settle a small master.
            k = room // shortest
            if len(inventory) == 1 and k < remaining and comb(len(others) + k, len(others)) <= remaining:
                return False
            remaining -= count(room, len(others), remaining)
            if remaining < 0:
                return True
    return False


def _simplex(rows: list[list[int]], budget: int) -> tuple[list[Fraction], list[Fraction], int]:
    """Maximize the last variable with nonnegative variables and Ax ≤ b, b ≥ 0."""
    n = len(rows[0]) - 1
    basis = list(range(n, n + len(rows)))
    for i, row in enumerate(rows):
        row[-1:-1] = [int(i == j) for j in range(len(rows))]
    table = [list(map(Fraction, row)) for row in rows]
    objective = [Fraction(0)] * len(table[0])
    objective[n - 1] = Fraction(-1)
    table.append(objective)

    # Bland's rule resolves degeneracy, including the zero initial part bounds.
    while True:
        col = next((j for j, v in enumerate(objective[:-1]) if v < 0), None)
        if col is None:
            break
        budget -= len(table) * len(objective)
        if budget < 0:
            raise SearchLimit("cutting-stock pivot budget exceeded")
        pivot = min(
            (i for i, row in enumerate(table[:-1]) if row[col] > 0),
            key=lambda i: (table[i][-1] / table[i][col], basis[i]),
        )
        row = table[pivot]
        row[:] = [v / row[col] for v in row]
        basis[pivot] = col
        for other in table:
            if other is not row and other[col]:
                other[:] = [a - other[col] * b for a, b in zip(other, row)]

    values = [Fraction(0)] * n
    for i, j in enumerate(basis):
        if j < n:
            values[j] = table[i][-1]
    return values, objective[n:-1], budget


def max_kits(
    stocks: Sequence[tuple[Length, int]],
    lengths: Sequence[Length],
    kerf: Length = 0,
    demand: Sequence[int] | None = None,
) -> KitPlan:
    """Maximize complete kits from finite (length, count) stocks by exact branch and bound."""
    sizes, loss = _parts(lengths, kerf)
    needs = _demand(demand, len(sizes))
    inventory = tuple((_length(length) + loss, count) for length, count in stocks)
    if not inventory or any(type(n) is not int or n < 0 for _, n in inventory):
        raise ValueError("expected stocks with nonnegative integer counts")
    if len(inventory) + len(sizes) > 128:
        raise SearchLimit("too many stock or part types")
    if _large_master(inventory, sizes):
        from ._delayed_stock import delayed_kits

        return delayed_kits(inventory, sizes, needs)

    columns = []
    for i, (room, count) in enumerate(inventory):
        if not count:
            continue
        for pattern in _patterns(room, sizes, maximal=True):
            columns.append((i, pattern))
    columns.sort()
    n = len(columns)

    # One variable per pattern and one for kits. Stock rows limit usage.
    # Part rows impose made[i] >= kits * needs[i].
    matrix = [[int(j == i) for j, _ in columns] + [0, count] for i, (_, count) in enumerate(inventory)]
    matrix += [[-p[i] for _, p in columns] + [need, 0] for i, need in enumerate(needs)]
    best = 0
    plan = ()
    pending: list[tuple[list[int], dict[int, int]]] = [([0] * n, {})]
    # Charge the number of tableau cells at each node and every simplex pivot.
    budget = 10_000_000
    while pending:
        lower, upper = pending.pop()
        # Shift mandatory pattern uses out of the variables. Each lower bound
        # was rounded up within integral residual stock, so zero stays feasible.
        height = len(matrix) + len(upper)
        budget -= height * (n + height + 2)
        if budget < 0:
            raise SearchLimit("cutting-stock branch budget exceeded")
        rows = [r[:-1] + [r[-1] - sum(a * b for a, b in zip(r, lower))] for r in matrix]
        rows += [[int(j == i) for j in range(n)] + [0, cap - lower[i]] for i, cap in upper.items()]
        values, dual, budget = _simplex(rows, budget)
        bound = values.pop()
        if not upper and not any(lower):
            lp_bound = bound
            prices = tuple(dual[len(inventory):])
        if int(bound) <= best:
            continue

        # Rounding pattern uses down preserves stock feasibility. Recount kits
        # from the integer plan before updating the incumbent.
        cuts = [(i, p, lo + int(x)) for (i, p), lo, x in zip(columns, lower, values) if lo or int(x)]
        kits = min(sum(p[i] * c for _, p, c in cuts) // need for i, need in enumerate(needs))
        if kits > best:
            best, plan = kits, tuple(cuts)
            if best == int(lp_bound):
                break
        if best < int(bound):
            # The gap guarantees some pattern count is fractional.
            i = max(range(n), key=lambda j: values[j] % 1)
            floor = lower[i] + int(values[i])
            pending.append((lower, upper | {i: floor}))
            more = lower.copy()
            more[i] = floor + 1
            pending.append((more, upper))
    return KitPlan(best, plan, prices, lp_bound)


def min_bars(
    stock_length: Length,
    lengths: Sequence[Length],
    kerf: Length = 0,
    demand: Sequence[int] | None = None,
) -> int:
    """Minimum identical bars for one order. Feasibility is monotone in stock count."""
    sizes, loss = _parts(lengths, kerf)
    # Equal cuts are interchangeable for a single order. Adding one kerf
    # to the bar and each part reduces the solve to zero loss.
    grouped = {}
    for s, n in zip(sizes, _demand(demand, len(sizes))):
        grouped[s] = grouped.get(s, 0) + n
    sizes, needs = tuple(grouped), tuple(grouped.values())
    room = _length(stock_length) + loss
    if max(sizes) > room:
        raise ValueError("a part is longer than the stock")
    low = ceil(sum(n * s for n, s in zip(needs, sizes)) / room)
    if low == 1:
        return 1
    if len(sizes) < 128 and _large_master(((room, 1),), sizes):
        from ._delayed_stock import delayed_bars

        return delayed_bars(room, sizes, needs)
    high = sum(ceil(Fraction(n, room // s)) for n, s in zip(needs, sizes))
    while low < high:
        mid = (low + high) // 2
        if max_kits(((room, mid),), sizes, demand=needs).kits:
            high = mid
        else:
            low = mid + 1
    return low
