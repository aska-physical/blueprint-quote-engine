"""Recover orthogonal walls and opening evidence in unrotated paper points."""

from bisect import bisect_left
from collections import defaultdict
from itertools import pairwise
from math import hypot

# Only wall rails can use the wider snap. Measurement anchors are stricter.
SNAP = 0.085
ALIGN = 0.008


class Review(ValueError):
    def __init__(self, reason, box):
        super().__init__(reason)
        self.box = box


def xy(axis, a, b):
    return (b, a) if axis else (a, b)


def box(axis, a, b, c, d, pad=0):
    return (
        *xy(axis, min(a, c) - pad, min(b, d) - pad),
        *xy(axis, max(a, c) + pad, max(b, d) + pad),
    )


def closest(values, p, tol=SNAP):
    i = bisect_left(values, p - tol)
    if i == len(values) or abs(values[i] - p) > tol:
        return None
    if i + 1 < len(values) and abs(values[i + 1] - p) <= tol:
        raise ValueError("ambiguous coordinate snap")
    return i


def _union(intervals):
    merged = []
    for a, b in sorted(intervals):
        if merged and a <= merged[-1][1] + SNAP:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


def _pair(rails, axis):
    rows = []
    for t, a, b in sorted(rails):
        if not rows or t - rows[-1][0] > ALIGN:
            rows.append((t, []))
        rows[-1][1].append((a, b))
    if len(rows) < 4 or len(rows) % 2:
        raise ValueError("incomplete wall rail pairs")
    result = []
    for (c, u), (d, v) in zip(rows[::2], rows[1::2]):
        lower, upper = _union(u), _union(v)
        region = box(
            axis, min(lower[0][0], upper[0][0]), c, max(lower[-1][1], upper[-1][1]), d
        )
        if not 1 <= d - c <= 30 or len(lower) != len(upper):
            raise Review("inconsistent double wall", region)
        spans = []
        for (a, b), (s, t) in zip(lower, upper):
            if max(abs(a - s), abs(b - t)) > SNAP:
                raise Review(
                    "unpaired wall endpoint", box(axis, min(a, s), c, max(b, t), d)
                )
            spans.append(((a + s) / 2, (b + t) / 2))
        result.append(((c + d) / 2, (d - c) / 2, spans))
    return result


class Index:
    """Bucket short detail strokes and maintain both axis projections."""

    def __init__(self, lines, weight):
        rail = ([], [])
        self.axis = ([], [])
        self.grid = defaultdict(list)
        for x, y, u, v, w in lines:
            dx, dy = abs(x - u), abs(y - v)
            vertical = int(dy > dx)
            a, c = xy(vertical, x, y)
            b, d = xy(vertical, u, v)
            row = ((c + d) / 2, min(a, b), max(a, b))
            if w >= weight:
                if min(dx, dy) > ALIGN or max(dx, dy) < 1:
                    raise Review("unsupported heavy stroke", box(0, x, y, u, v, w))
                rail[vertical].append(row)
            else:
                if min(dx, dy) <= 0.0005 and max(dx, dy) > 6:
                    self.axis[vertical].append(row)
                if max(dx, dy) <= 140:
                    self.grid[int((x + u) // 48), int((y + v) // 48)].append(
                        (x, y, u, v)
                    )
        self.pairs = tuple(_pair(r, k) for k, r in enumerate(rail))
        self.levels = tuple([t for t, _, _ in rows] for rows in reversed(self.pairs))
        xs, ys = self.levels
        if (
            max(len(xs), len(ys)) > 256
            or min(b - a for vs in (xs, ys) for a, b in pairwise(vs)) < 8
        ):
            raise ValueError("ambiguous wall grid")
        self.bbox = (xs[0], ys[0], xs[-1], ys[-1])
        self.walls = []
        self.openings = []
        self._reconstruct()

    def around(self, axis, a, b, c, d):
        x, y, u, v = box(axis, a, b, c, d)
        for i in range(int(x // 24), int(u // 24) + 1):
            for j in range(int(y // 24), int(v // 24) + 1):
                for p, q, r, s in self.grid.get((i, j), ()):
                    yield (q, p, s, r) if axis else (p, q, r, s)

    def _opening(self, axis, a, b, c, h):
        """A bridge requires a leaf plus a quarter swing, or glazing plus jambs."""
        w = b - a
        region = box(axis, a, c - h, b, c + h)
        if not 10 < w < 138:
            raise Review("unsupported wall break", region)
        strokes = list(self.around(axis, a - 2, c - w - 2, b + 2, c + w + 2))
        panes, jambs, leaves = [], set(), set()
        for x, y, u, v in strokes:
            if (
                abs(y - v) < ALIGN
                and abs(y - c) < h
                and abs(min(x, u) - a) < SNAP
                and abs(max(x, u) - b) < SNAP
            ):
                panes.append(y)
            if abs(x - u) > ALIGN:
                continue
            for side in (a, b):
                if abs(side - x) > SNAP:
                    continue
                if abs(min(y, v) - (c - h)) < SNAP and abs(max(y, v) - (c + h)) < SNAP:
                    jambs.add(side)
                if (
                    min(abs(y - c), abs(v - c)) < SNAP
                    and abs(abs(y - v) - w) < 2 * SNAP
                ):
                    leaves.add((side, 1 if y + v > 2 * c else -1))
        if len(panes) == 3 and len(jambs) == 2 and not leaves:
            lo, mid, hi = sorted(panes)
            if (
                lo < c - 0.25 * h
                and hi > c + 0.25 * h
                and abs(mid - c) < SNAP
                and abs(lo + hi - 2 * c) < SNAP
            ):
                return "window", region
        if len(leaves) == 1 and not panes and not jambs:
            hinge, sign = leaves.pop()
            opposite = b if hinge == a else a
            # Check a continuous chain on a single radius, not just the leaf.
            arcs = []
            for x, y, u, v in strokes:
                if (
                    min(x, u) < a - SNAP
                    or max(x, u) > b + SNAP
                    or min(sign * (y - c), sign * (v - c)) < -SNAP
                ):
                    continue
                if (
                    abs(hypot(x - hinge, y - c) - w) < 0.16
                    and abs(hypot(u - hinge, v - c) - w) < 0.16
                    and hypot(u - x, v - y) < w * 0.35
                ):
                    arcs.append(sorted(((sign * (y - c), x), (sign * (v - c), u))))
            last = (0, opposite)
            for start, end in sorted(arcs):
                if hypot(start[0] - last[0], start[1] - last[1]) > 0.16:
                    raise Review("broken door arc", box(axis, a, c, b, c + sign * w))
                last = end
            if len(arcs) >= 5 and hypot(last[0] - w, last[1] - hinge) < 0.16:
                return "door", box(axis, a, c, b, c + sign * w)
        raise Review("unresolved opening", region)

    def _reconstruct(self):
        for axis, rows in enumerate(self.pairs):
            levels = self.levels[axis]
            for j, (t, h, spans) in enumerate(rows):
                start = closest(levels, spans[0][0])
                if start is None:
                    raise Review(
                        "wall starts off-grid",
                        box(axis, spans[0][0], t, spans[0][1], t, h),
                    )
                for k, (a, b) in enumerate(spans):
                    end = closest(levels, b)
                    if end is None and k + 1 < len(spans):
                        next_a = spans[k + 1][0]
                        if closest(levels, next_a) is not None or bisect_left(
                            levels, b
                        ) != bisect_left(levels, next_a):
                            raise Review(
                                "opening crosses a wall axis",
                                box(axis, b, t, next_a, t, h),
                            )
                        kind, region = self._opening(axis, b, next_a, t, h)
                        self.openings.append({"kind": kind, "bbox": region})
                        continue
                    if end is None or end <= start:
                        raise Review("unanchored wall", box(axis, a, t, b, t, h))
                    self.walls.append((*xy(axis, start, j), *xy(axis, end, j)))
                    if k + 1 < len(spans):
                        start = closest(levels, spans[k + 1][0])
                        if start is None:
                            raise Review(
                                "unanchored wall gap",
                                box(axis, b, t, spans[k + 1][0], t, h),
                            )

    def model_lines(self, xs, ys):
        return [(xs[x], ys[y], xs[u], ys[v]) for x, y, u, v in self.walls]
