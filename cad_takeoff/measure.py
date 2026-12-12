"""Match architectural lettering to witnessed wall spans and a graphic scale."""

from dataclasses import dataclass
from fractions import Fraction as Q
from itertools import accumulate, pairwise

from .certificate import TICKS
from .geometry import ALIGN, Review, box, closest, xy
from .glyphs import decode_ink
from .units import parse_dimension, parse_scale


@dataclass(frozen=True)
class Label:
    bbox: tuple
    text: str
    angle: int

    def center(self, axis=0):
        x, y, u, v = self.bbox
        return xy(axis, (x + u) / 2, (y + v) / 2)


def lettering(runs, page):
    scales, zeros, dimensions, notes = [], [], {}, []
    for bbox, ink in runs:
        result = decode_ink(ink)
        if not result:
            x, y, u, v = bbox
            if len(ink) >= 36 and max(u - x, v - y) > 2 * min(u - x, v - y):
                raise Review("unresolved text-like stroke cluster", bbox)
            continue
        label = Label(bbox, *result)
        s = label.text
        if s.startswith("SCALE") or "=" in s or ":" in s:
            try:
                scales.append((label, parse_scale(s)))
            except ValueError as exc:
                raise Review("invalid scale notation", bbox) from exc
        elif s == "0":
            zeros.append(label)
        elif s[:1].isdigit() and s.endswith(("'", '"', "FT", "IN", "M")):
            try:
                dimensions[label] = parse_dimension(s)
            except ValueError as exc:
                raise Review("malformed dimension", bbox) from exc
        else:
            notes.append({"bbox": bbox, "text": s, "angle": label.angle})
    if len(scales) != 1:
        raise Review(
            "missing or conflicting title scale", scales[-1][0].bbox if scales else page
        )
    if len(zeros) > 64 or len(dimensions) > 1024:
        raise Review("ambiguous dimension set", page)
    return *scales[0], zeros, dimensions, notes


def _span(a, b, value, scale, region):
    ticks = round(b * TICKS) - round(a * TICKS)
    if ticks <= 0 or abs(value * 72 * TICKS - ticks * scale) > 80 * scale:
        raise Review("dimension and title scale disagree", region)
    return (ticks, value)


def graphic(plan, title, scale, zeros, dimensions):
    """Find a horizontal bar with a zero and at least two marked cumulative lengths."""
    matches = []
    for zero in zeros:
        start, y = zero.center()
        labels = sorted(
            (
                p
                for p in dimensions
                if p.center()[0] > start
                and abs(p.center()[1] - y) < 0.25
                and p.angle % 180 == 0
            ),
            key=lambda p: p.center(),
        )
        if len(labels) < 2:
            continue
        end = labels[-1].center()[0]
        for t, a, b in plan.axis[0]:
            if 5 < abs(t - y) < 40 and abs(a - start) < 0.25 and abs(b - end) < 0.25:
                matches.append((zero, labels, t, a, b))
    if len(matches) != 1:
        raise Review(
            "missing or ambiguous graphic scale", zeros[0].bbox if zeros else title.bbox
        )
    zero, labels, t, a, b = matches[0]
    region = box(0, a, t, b, zero.center()[1], 8)
    positions = []
    for label in (zero, *labels):
        x = label.center()[0]
        ticks = [
            u
            for u, p, q in plan.axis[1]
            if abs(x - u) < 0.25 and p < t - 1 and q > t + 1
        ]
        if len(ticks) != 1:
            raise Review("missing graphic scale tick", label.bbox)
        positions.append(ticks[0])
    if max(abs(positions[0] - a), abs(positions[-1] - b)) > ALIGN:
        raise Review("graphic scale endpoint mismatch", region)
    values = [Q(0)] + [dimensions.pop(p) for p in labels]
    spans = [_span(a, b, values[-1], scale, region)]
    for (s, u), (lo, hi) in zip(pairwise(positions), pairwise(values)):
        spans.append(_span(s, u, hi - lo, scale, region))
    return spans, {"bbox": region, "points": positions, "values": values}


def _marked(plan, axis, a, b):
    arrows = set()
    for x, y, u, v in plan.around(axis, a - 7, b - 7, a + 7, b + 7):
        if min(abs(x - u), abs(y - v)) < 0.7 or max(abs(x - u), abs(y - v)) > 12:
            continue
        if abs(x + u - 2 * a) < 0.12 and abs(y + v - 2 * b) < 0.12:
            return True
        if abs(x - a) + abs(y - b) < 0.08:
            arrows.add((round(u - a, 2), round(v - b, 2)))
        if abs(u - a) + abs(v - b) < 0.08:
            arrows.add((round(x - a, 2), round(y - b, 2)))
    return any((x, -y) in arrows for x, y in arrows)


def _rows(plan, axis):
    levels, other = plan.levels[axis], plan.levels[1 - axis]
    rows = {}
    for t, a, b in plan.axis[axis]:
        if other[0] <= t <= other[-1]:
            continue
        i, j = closest(levels, a, ALIGN), closest(levels, b, ALIGN)
        if i is None or j is None or i >= j:
            continue
        rows.setdefault(t, []).append((i, j))
    if len(rows) != 2:
        raise Review(
            "expected subdivision and overall dimension rows",
            box(
                axis,
                levels[0],
                min(rows, default=other[0]),
                levels[-1],
                max(rows, default=other[-1]),
                20,
            ),
        )
    lo, hi = sorted(rows)
    if hi < other[0]:
        wall, near, far, edge = other[0], hi, lo, 0
    elif lo > other[-1]:
        wall, near, far, edge = other[-1], lo, hi, len(other) - 1
    else:
        raise Review("dimension rows on incompatible sides", plan.bbox)
    full = [(0, len(levels) - 1)]
    if (
        sorted(rows[near]) not in (list(pairwise(range(len(levels)))), full)
        or rows[far] != full
    ):
        raise Review(
            "gapped or ambiguous dimension baseline",
            box(axis, levels[0], near, levels[-1], far, 4),
        )
    witness = []
    # Every witness must reach the measured level at a perpendicular wall end.
    for i, s in enumerate(levels):
        t = far if i in (0, len(levels) - 1) else near
        region = box(axis, s, wall, s, t, 4)
        if not any(
            w[axis] == w[axis + 2] == i and edge in (w[1 - axis], w[3 - axis])
            for w in plan.walls
        ):
            raise Review("witness lacks a perpendicular wall", region)
        runs = [
            (p, a, b)
            for p, a, b in plan.axis[1 - axis]
            if abs(p - s) <= ALIGN
            and a <= min(t, wall) + 6
            and b >= max(t, wall) - 6
            and min(abs(a - wall), abs(b - wall)) <= 6
            and a <= t <= b
        ]
        if len(runs) != 1:
            raise Review("missing or ambiguous witness", region)
        witness.append(runs[0][0])
        if not _marked(plan, axis, s, near) or (
            t == far and not _marked(plan, axis, s, far)
        ):
            raise Review("missing dimension tick or arrow", region)
    return near, far, witness, wall


def chain(plan, axis, scale, dimensions):
    near, far, levels, wall = _rows(plan, axis)
    spans, records = [], []
    for k, (a, b) in enumerate([(levels[0], levels[-1]), *pairwise(levels)]):
        row = near if k else far
        region = box(axis, a, row, b, row, 24)
        options = []
        for label in dimensions:
            along, normal = label.center(axis)
            if (
                label.angle % 180 == 90 * axis
                and abs(along - (a + b) / 2) < min(8, (b - a) * 0.08)
                and abs(normal - row) < min(25, abs(near - far) * 0.61)
            ):
                options.append(label)
        if len(options) != 1:
            raise Review("unreadable, misplaced or ambiguous dimension", region)
        label = options[0]
        val = dimensions.pop(label)
        spans.append(_span(a, b, val, scale, label.bbox))
        t = plan.levels[axis]
        _span(t[k - 1] if k else t[0], t[k] if k else t[-1], val, scale, label.bbox)
        records.append(
            {
                "bbox": label.bbox,
                "text": label.text,
                "angle": label.angle,
                "anchors": [xy(axis, a, row), xy(axis, b, row)],
                "wall_anchors": [xy(axis, a, wall), xy(axis, b, wall)],
                "inches": val,
                "overall": k == 0,
            }
        )
    if sum(v for _, v in spans[1:]) != spans[0][1]:
        raise Review("overall does not equal exact sum of parts", records[0]["bbox"])
    coords = list(accumulate((v for _, v in spans[1:]), initial=Q(0)))
    for p, q in zip(levels[1:], coords[1:]):
        _span(levels[0], p, q, scale, plan.bbox)
    return spans, records, coords
