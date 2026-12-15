"""Construct rational points in bounded intersections of open and closed half-spaces."""
from __future__ import annotations

from fractions import Fraction
from math import gcd
from typing import NamedTuple

from .cutting_stock import SearchLimit

Point = tuple[Fraction, ...]


class Bound(NamedTuple):
    """a · x ≤ b, or a · x < b when strict."""

    a: tuple[int, ...]
    b: Fraction
    strict: bool = False

    def complement(self) -> Bound:
        return Bound(tuple(-x for x in self.a), -self.b, not self.strict)

    def contains(self, point: Point) -> bool:
        value = sum(c * x for c, x in zip(self.a, point) if c)
        return value < self.b if self.strict else value <= self.b


Region = tuple[Bound, ...]


def band(a, lo, hi) -> Region:
    return Bound(a, Fraction(hi)), Bound(tuple(-x for x in a), -Fraction(lo))


def _project(rows: Region) -> Region | None:
    """Fourier–Motzkin elimination. A lower/upper pair is strict if either end is."""
    lower, upper = [], []
    tight = {}

    def add(a, b, strict):
        scale = gcd(*a)
        if scale == 0:
            return b > 0 or (b == 0 and not strict)
        if scale != 1:
            a, b = tuple(x // scale for x in a), b / scale
        prev = tight.get(a)
        if prev is None or b < prev.b or b == prev.b and strict:
            tight[a] = Bound(a, b, strict)
        return True

    for a, b, strict in rows:
        if a[-1]:
            (upper if a[-1] > 0 else lower).append((a, b, strict))
        elif not add(a[:-1], b, strict):
            return None

    if len(lower) * len(upper) > 50_000:
        raise SearchLimit("too many projected inequalities")
    for a, b, s in lower:
        for c, d, t in upper:
            coef = tuple(c[-1] * x - a[-1] * y for x, y in zip(a[:-1], c[:-1]))
            if not add(coef, c[-1] * b - a[-1] * d, s or t):
                return None
    return tuple(tight.values())


def point(rows: Region, *, minimize_first=False) -> Point | None:
    """Project out the last coordinate, then back-substitute attainable bounds."""
    if not rows:
        return ()
    projected = _project(rows)
    if projected is None:
        return None
    prefix = point(projected, minimize_first=minimize_first)
    if prefix is None:
        return None
    lower, upper = [], []
    for a, b, strict in rows:
        if a[-1]:
            end = (b - sum(c * x for c, x in zip(a, prefix) if c)) / a[-1]
            if a[-1] > 0:
                upper.append((end, not strict))
            else:
                lower.append((end, strict))
    lo, open_lo = max(lower)
    hi, closed_hi = min(upper)
    if minimize_first and not prefix and not open_lo:
        x = lo
    else:
        x = hi if closed_hi else (lo + hi) / 2
    return prefix + (x,)


def paired_point(left: Region, right: Region, indices: tuple[int, ...]):
    """Find two worlds sharing all coordinates outside indices."""
    n = len(left[0].a)
    # Duplicate only the allowed coordinates for the second world.
    lhs = tuple(Bound(a + (0,) * len(indices), b, s) for a, b, s in left)
    rhs = tuple(
        Bound(tuple(0 if i in indices else x for i, x in enumerate(a))
              + tuple(a[i] for i in indices), b, s)
        for a, b, s in right
    )
    joined = point(lhs + rhs)
    if joined is not None:
        first = joined[:n]
        second = list(first)
        for i, value in zip(indices, joined[n:]):
            second[i] = value
        return first, tuple(second)
    return None
