"""Exact bounded or unbounded knapsack pricing for the restricted master.

Use the disjoint-domain compression and actual-weight sorted streams from
"A Low-Space Algorithm for Worst-Case Subset Sum". We need an optimum and
a witness on every call, so the join is deterministic and never skips a
residue class. No randomized subset-sum complexity guarantee is assumed.
"""
from __future__ import annotations

import ctypes as ct
from collections.abc import Sequence
from fractions import Fraction
from functools import lru_cache
from heapq import merge
from math import gcd, lcm
from operator import itemgetter
from pathlib import Path

Number = int | Fraction
_MASK = (1 << 64) - 1


class PricingLimit(RuntimeError):
    """Frontier budget exhausted. A partial maximum is not a dual bound."""


@lru_cache(maxsize=1)
def _kernel():
    function = ct.CDLL(str(Path(__file__).resolve().parents[1] / "build/planar_l1_stock.so")).stock_price_blocks
    function.argtypes = ct.c_uint64, ct.POINTER(ct.c_size_t), ct.POINTER(ct.c_uint64), ct.POINTER(ct.c_uint64)
    function.restype = ct.c_int
    return function


def _units(values):
    if all(type(x) is int and x.bit_length() <= 256 for x in values):
        common = gcd(*values) or 1
        return [x // common for x in values], Fraction(common)
    # Limit the aggregate bit width *before* fanning a large common
    # denominator out over the full array of integer coefficients.
    width = (4 << 20) // len(values)
    denominator = 1
    for x in values:
        if x.numerator.bit_length() > width or x.denominator.bit_length() > width:
            raise PricingLimit("pricing coefficient bit budget exceeded")
        denominator = lcm(denominator, x.denominator)
        if denominator.bit_length() > width:
            raise PricingLimit("pricing scale bit budget exceeded")
    raw = [x.numerator * (denominator // x.denominator) for x in values]
    common = gcd(*raw) or 1
    return [x // common for x in raw], Fraction(common, denominator)


def _prepare(room, sizes, prices, bounds):
    n = len(sizes)
    if not n or len(prices) != n or type(room) not in (int, Fraction) or room < 0:
        raise ValueError("expected a nonnegative capacity and one price per size")
    if any(type(x) not in (int, Fraction) or x <= 0 for x in sizes):
        raise ValueError("expected positive rational sizes")
    if any(type(x) not in (int, Fraction) or x < 0 for x in prices):
        raise ValueError("expected nonnegative rational prices")
    if bounds is not None and (len(bounds) != n or any(type(x) is not int or x < 0 for x in bounds)):
        raise ValueError("expected one nonnegative integer bound per size")

    if n > 1024 or room.numerator.bit_length() + room.denominator.bit_length() > (1 << 20):
        raise PricingLimit("pricing input budget exceeded")
    weights, unit = _units(sizes)
    profits, price_unit = _units(prices)
    capacity = room // unit
    copies = []
    for i, (weight, value) in enumerate(zip(weights, profits)):
        if not value:
            continue
        count = capacity // weight
        if bounds is not None:
            count = min(count, bounds[i])
        if count:
            copies.append((weight, value, i, count))

    # Divide on type boundaries near half the total witness bit count.
    # Reserve up to three raw copies per side as the smaller join domain.
    # Its four possible counts need only four sorted row cursors.
    half = sum(c.bit_length() for _, _, _, c in copies) // 2
    middle = 0
    while half > 0:
        half -= copies[middle][3].bit_length()
        middle += 1
    blocks = []
    bundle_bits = 0
    for side in copies[:middle], copies[middle:]:
        tail = []
        if side:
            weight, value, i, count = side[-1]
            k = min(count, 3)
            tail.append((weight, value, i, k))
            side[-1] = (weight, value, i, count - k)
        for block in side, tail:
            bundles = []
            for weight, value, i, count in block:
                # Powers of two and a remainder span every copy count
                # independently within this block, even at a boundary.
                bits = count.bit_length()
                bundle_bits += bits * (weight.bit_length() + value.bit_length() + 3 * bits)
                if len(bundles) + bits > 1024 or bundle_bits > (20 << 20):
                    raise PricingLimit("pricing bundle budget exceeded")
                step = 1
                while count:
                    k = min(count, step)
                    bundles.append((weight * k, value * k, i, k))
                    count -= k
                    step *= 2
            blocks.append(bundles)
    return capacity, weights, profits, price_unit, blocks


def block_profile(room, sizes, prices, *, bounds=None):
    """Return (|V|, N(V)) per block, specifying d(V) = |V| − log₂ N(V).

    Each V contains raw item copies with positive prices. Count *all*
    distinct subset weights before capacity and Pareto pruning.
    This optional diagnostic uses bit sets only for modest integer ranges.
    """
    blocks = _prepare(room, sizes, prices, bounds)[-1]
    result = []
    for block in blocks:
        if sum(w for w, *_ in block) > (1 << 24):
            raise PricingLimit("block weight range exceeds profile budget")
        reachable = 1
        for weight, *_ in block:
            reachable |= reachable << weight
        result.append((sum(b[3] for b in block), reachable.bit_count()))
    return tuple(result)


def _native(capacity, bundles, lengths):
    words = (ct.c_uint64 * (3 * len(bundles)))(
        *(word for weight, value, _, _ in bundles for word in (weight, value & _MASK, value >> 64))
    )
    answer = (ct.c_uint64 * 6)()
    status = _kernel()(capacity, (ct.c_size_t * 4)(*lengths), words, answer)
    if status == 1:
        raise PricingLimit("native pricing frontier budget exceeded")
    if status:
        raise ArithmeticError("invalid native pricing inputs")
    value, left, right = (answer[i] | (answer[i+1] << 64) for i in (0, 2, 4))
    return value, left | (right << (lengths[0] + lengths[1]))


def _pairs(a, b, reverse=False):
    def row(w, v, m):
        for weight, value, mask in (reversed(a) if reverse else a):
            yield weight + w, value + v, mask | m

    return merge(*(row(*entry) for entry in b), key=itemgetter(0), reverse=reverse)


def _frontier(block, start, capacity, limit):
    states = [(0, 0, 0)]
    for i, (w, v, _, _) in enumerate(block, start):
        out = []
        for entry in _pairs(states, ((0, 0, 0), (w, v, 1 << i))):
            weight, value, _ = entry
            if weight > capacity:
                break
            if out and value <= out[-1][1]:
                continue
            if out and weight == out[-1][0]:
                out.pop()
            if len(out) == limit:
                raise PricingLimit("arbitrary-precision pricing frontier budget exceeded")
            out.append(entry)
        states = out
    return states


def _python(capacity, blocks, total):
    # At most three live main frontiers. Allow for tuple, list and integer
    # overhead plus the variable widths of the mask, profit and weight.
    bits = capacity.bit_length() + total.bit_length() + sum(map(len, blocks))
    limit = (6 << 20) // (224 + bits // 6)
    start = 0
    frontiers = []
    for block in blocks:
        frontiers.append(_frontier(block, start, capacity, limit))
        start += len(block)
    left = _pairs(*frontiers[:2], reverse=True)
    right = _pairs(*frontiers[2:])
    item = next(right)
    best = mask = best_right = right_mask = 0
    for w, v, m in left:
        if w > capacity:
            continue
        while item is not None and item[0] <= capacity - w:
            if item[1] > best_right:
                _, best_right, right_mask = item
            item = next(right, None)
        if v + best_right > best:
            best, mask = v + best_right, m | right_mask
    return best, mask


def price(room: Number, sizes: Sequence[Number], prices: Sequence[Number], *,
          bounds: Sequence[int] | None = None, native: bool = True) -> tuple[Fraction, tuple[int, ...]]:
    """Maximize nonnegative part prices under the effective stock capacity.

    Inputs already include kerf. Wider-than-native instances use arbitrary
    precision throughout. Return the exact objective and an attaining cut.
    """
    capacity, weights, profits, unit, blocks = _prepare(room, sizes, prices, bounds)
    lengths = tuple(map(len, blocks))
    bundles = [b for block in blocks for b in block]
    total = sum(b[1] for b in bundles)
    width = max(sum(lengths[:2]), sum(lengths[2:]))
    if native and width <= 128 and capacity < (1 << 63) and total < (1 << 128):
        value, mask = _native(capacity, bundles, lengths)
    else:
        value, mask = _python(capacity, blocks, total)

    pattern = [0] * len(sizes)
    while mask:
        bit = mask & -mask
        _, _, i, count = bundles[bit.bit_length() - 1]
        pattern[i] += count
        mask ^= bit
    if (sum(w * k for w, k in zip(weights, pattern)) > capacity
            or sum(v * k for v, k in zip(profits, pattern)) != value
            or (bounds is not None and any(k > cap for k, cap in zip(pattern, bounds)))):
        raise ArithmeticError("invalid pricing witness")
    return unit * value, tuple(pattern)
