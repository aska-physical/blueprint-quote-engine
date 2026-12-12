"""Parametric CAD plotter. The answer key is computed in model space before plotting."""

import math
import random
import zlib
from fractions import Fraction as Q
from itertools import accumulate, pairwise

from .glyphs import advance, render

SCALES = (48, 96, 64, 50)
TITLES = {48: '1/4" = 1\'-0"', 96: '1/8" = 1\'-0"', 64: '3/16" = 1\'-0"', 50: "1:50"}
FAULTS = (
    "dimension",
    "overall",
    "scale",
    "bar",
    "witness",
    "mark",
    "opening",
    "rail",
    "text",
    "baseline",
    "conflict",
    "wall",
    "extra",
    "missing_scale",
    "shift",
    "closure",
    "snap",
    "bar_tick",
)


def _imperial(q):
    feet, inches = divmod(q, 12)
    whole, part = divmod(inches, 1)
    s = (str(whole) + " " if whole else "") + str(part) if part else str(whole)
    return f"{feet}'-{s}\""


def _pdf(content, w, h):
    packed = zlib.compress(content, 2)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Resources << >> /Contents 4 0 R >>".encode(),
        f"<< /Length {len(packed)} /Filter /FlateDecode >>\nstream\n".encode()
        + packed
        + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.6\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(out)
    out.extend(b"xref\n0 5\n0000000000 65535 f \n")
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(
        f"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def _model(rng, scale):
    nx, ny = rng.randint(3, 5), rng.randint(3, 4)

    def span():
        if scale == 50:
            return Q(5 * rng.randrange(3600, 5201, 25), 127)
        return Q(rng.randint(13, 19) * 12 + rng.randrange(12)) + Q(rng.randrange(8), 8)

    widths, heights = [span() for _ in range(nx)], [span() for _ in range(ny)]
    xs, ys = (
        list(accumulate(widths, initial=Q(0))),
        list(accumulate(heights, initial=Q(0))),
    )
    # Elementary cell sides. Remove shared walls, sometimes forming an L-shaped suite.
    walls = {(0, i, j) for i in range(nx) for j in range(ny + 1)}
    walls.update((1, j, i) for j in range(ny) for i in range(nx + 1))
    k = rng.randrange(4)
    if k & 1:
        walls.remove((1, 1, 1))
    if k & 2:
        walls.remove((0, 1, 1))
    if nx > 3 and rng.randrange(2):
        walls.remove((1, ny - 1, nx - 1))

    # Independent truth by cell union, counting solid boundaries from each side.
    cells = {(i, j) for i in range(nx) for j in range(ny)}
    rooms = []
    while cells:
        start = min(cells)
        cells.remove(start)
        todo = [start]
        area = perimeter = Q(0)
        while todo:
            i, j = todo.pop()
            area += widths[i] * heights[j]
            for wall, neighbor, length in (
                ((0, i, j), (i, j - 1), widths[i]),
                ((0, i, j + 1), (i, j + 1), widths[i]),
                ((1, j, i), (i - 1, j), heights[j]),
                ((1, j, i + 1), (i + 1, j), heights[j]),
            ):
                if wall in walls:
                    perimeter += length
                elif neighbor in cells:
                    cells.remove(neighbor)
                    todo.append(neighbor)
        rooms.append((area, perimeter))
    length = sum((widths, heights)[axis][i] for axis, i, j in walls)
    return xs, ys, sorted(walls), sorted(rooms), length


class Plot:
    def __init__(self, rng, dense):
        self.rng = rng
        self.dense = dense
        self.paths = []
        self.text_sizes = []
        self.count = 0
        self.font = rng.randrange(3)

    def draw(self, width, lines, batch=1):
        chunk = []
        for x, y, u, v in lines:
            if self.rng.randrange(2):
                x, y, u, v = u, v, x, y
            chunk.append(f"{x:.4f} {y:.4f} m {u:.4f} {v:.4f} l")
            self.count += 1
            if len(chunk) == batch:
                self.paths.append(f"{width:.3f} w " + " ".join(chunk) + " S\n")
                chunk = []
        if chunk:
            self.paths.append(f"{width:.3f} w " + " ".join(chunk) + " S\n")

    def line(self, width, *line):
        self.draw(width, [line])

    def text(self, s, cx, cy, h=7, angle=0, damage=False):
        u, v = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[angle]
        length = advance(s, h, self.font)
        x, y = cx - (u * length - v * h) / 2, cy - (v * length + u * h) / 2
        ink = []
        jitter = h * 0.0038
        noise = lambda: self.rng.uniform(-jitter, jitter)
        for a, b, c, d in render(s, x, y, h, angle, self.font):
            # Independent pen-up gaps, broken joins and arbitrary subdivision.
            n = 1 + int(self.rng.random() < 0.28)
            if self.dense:
                n = 3 if math.hypot(c - a, d - b) > h * 0.27 else 2
            for k in range(n):
                t0, t1 = k / n, (k + 1) / n
                ink.append(
                    (
                        a + (c - a) * t0 + noise(),
                        b + (d - b) * t0 + noise(),
                        a + (c - a) * t1 + noise(),
                        b + (d - b) * t1 + noise(),
                    )
                )
        if damage:
            ink = ink[: len(ink) // 2]
        self.rng.shuffle(ink)
        self.text_sizes.append(len(ink))
        self.draw(
            self.rng.choice((0.21, 0.28, 0.35, 0.40)),
            ink,
            self.rng.choice((18, 28, 40)) if self.dense else self.rng.choice((1, 3, 7)),
        )

    def write(self, path, w, h):
        self.rng.shuffle(self.paths)
        tree = _pdf(("1 J 1 j\n" + "".join(self.paths)).encode("ascii"), w, h)
        with open(path, "wb") as f:
            f.write(tree)


def _swap(axis, a, b):
    return (b, a) if axis else (a, b)


def _walls(plot, xs, ys, walls, factor, fault):
    rng = plot.rng
    ndoor = nwindow = 0
    bands = []
    half = rng.choice([2.5, 3, 3.5]) * factor
    weight = rng.uniform(0.74, 1.1)
    for idx, (axis, i, j) in enumerate(walls):
        along, across = (ys, xs) if axis else (xs, ys)
        a, b, c = along[i], along[i + 1], across[j]
        outer = j == 0 or j + 1 == len(across)
        kind = (
            ("window" if outer and idx else "door")
            if idx < 2 or rng.random() < 0.60
            else ""
        )
        spans = [(a, b)]

        def draw(w, s, t, u, v, axis=axis):
            plot.line(w, *_swap(axis, s, t), *_swap(axis, u, v))

        if kind:
            width = (
                rng.choice((36, 42, 48))
                if kind == "window"
                else rng.choice((30, 32, 36))
            )
            size = width * factor
            m = a + (b - a) * rng.uniform(0.30, 0.68)
            left, right = m - size / 2, m + size / 2
            spans = [(a, left), (right, b)]
            if kind == "window":
                nwindow += 1
                for off in [-0.68 * half, 0, 0.68 * half]:
                    draw(0.35, left, c + off, right, c + off)
                for s in (left, right):
                    draw(0.39, s, c - half, s, c + half)
            else:
                ndoor += 1
                sign = -1 if j + 1 == len(across) else 1
                if idx or fault != "opening":
                    draw(0.42, left, c, left, c + sign * size)
                pts = [
                    (
                        left + size * math.cos(k * math.pi / 32),
                        c + sign * size * math.sin(k * math.pi / 32),
                    )
                    for k in range(17)
                ]
                for p, q in pairwise(pts):
                    draw(0.24, *p, *q)
        for z, (start, end) in enumerate(spans):
            bands.append((axis, start, end, c, half))
            for side in (-1, 1):
                if idx == z == 0 and (
                    fault == "wall" or (fault == "rail" and side == 1)
                ):
                    continue
                # CAD snap gaps and occasional split rails with unmatched vertices.
                n = 2 if rng.random() < 0.19 else 1
                for k in range(n):
                    s = start + (end - start) * k / n + rng.uniform(0, 0.032)
                    if fault == "snap" and idx == z == k == 0:
                        s += 0.3
                    e = start + (end - start) * (k + 1) / n - rng.uniform(0, 0.032)
                    t = c + side * half + rng.uniform(-0.001, 0.001)
                    draw(weight, s, t, e, t)
    return ndoor, nwindow, bands


def _chains(plot, levels, axis, wall, values, scale, fault):
    rng = plot.rng
    height = rng.uniform(6.1, 8.2)
    near, far = wall - rng.uniform(42, 50), wall - rng.uniform(86, 98)

    def line(a, b, c, d):
        plot.line(0.24, *_swap(axis, a, b), *_swap(axis, c, d))

    for i, p in enumerate(levels):
        if i == 1 and fault == "witness":
            continue
        target = far if i in (0, len(levels) - 1) else near
        line(p, wall - 1.8, p, target - 4)
    for k, (s, t) in enumerate([*pairwise(levels), (levels[0], levels[-1])]):
        outer = k == len(values)
        b = far if outer else near
        if k or fault != "baseline":
            line(s, b, t, b)
        arrows = rng.randrange(2)
        for a, direction in ((s, 1), (t, -1)):
            if a == levels[0] and fault == "mark" and not outer:
                continue
            if arrows:
                for d in (-1, 1):
                    line(a, b, a + direction * 4, b + 1.4 * d)
            else:
                line(a - 2.4, b - 2.4, a + 2.4, b + 2.4)
        val = sum(values) if outer else values[k]
        if (k == 0 and fault == "dimension") or (outer and fault == "overall"):
            val += 1 if scale != 50 else Q(125, 127)
        if k == 0 and fault == "closure":
            # Pass the geometric tolerance, but violate the exact chain sum.
            val += Q(1, 256) if scale != 50 else Q(1, 2540)
        text = _imperial(val) if scale != 50 else f"{val * 127 / 5} MM"
        if k == 0 and fault == "closure" and scale == 50:
            text = f"{int(val * 127 / 5)}.01 MM"
        angle = (
            (90 if k % 2 == 0 else 270)
            if axis
            else (180 if rng.randrange(4) == 0 else 0)
        )
        center = (s + t) / 2 + (30 if fault == "shift" and not k else 0)
        plot.text(
            text,
            *_swap(axis, center, b + 17.5),
            height,
            angle,
            fault == "text" and not k,
        )


def _furnish(plot, xs, ys):
    rng = plot.rng
    for x0, x1 in pairwise(xs):
        for y0, y1 in pairwise(ys):
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            plot.text(
                rng.choice(("OFFICE", "LOBBY", "STUDIO", "KITCHEN", "STORAGE", "HALL")),
                x,
                y + 18,
                6.6,
            )
            plot.text(f"RM {rng.randint(100, 499)}", x, y, 6)
            for dx, dy, w, h in [
                (-25, -44, 50, 18),
                (-23, -41, 21, 12),
                (1, -41, 21, 12),
            ]:
                a, b = x + dx, y + dy
                pts = [(a, b), (a + w, b), (a + w, b + h), (a, b + h), (a, b)]
                plot.draw(0.28, ((*p, *q) for p, q in pairwise(pts)))
            for a in [x - 38, x + 38]:
                circle = [
                    (
                        a + 6 * math.cos(i * math.pi / 8),
                        y - 34 + 6 * math.sin(i * math.pi / 8),
                    )
                    for i in range(17)
                ]
                plot.draw(0.26, ((*p, *q) for p, q in pairwise(circle)), 4)


def generate(path, seed=0, scale=None, fault=None, dense=False):
    """Return exact, independent truth. Write a standalone PDF without an answer channel."""
    if fault is not None and fault not in FAULTS:
        raise ValueError("unknown corruption")
    rng = random.Random(seed)
    scale = SCALES[seed % 4] if scale is None else scale
    if scale not in SCALES:
        raise ValueError("unsupported synthetic scale")
    factor = 72 / scale
    x, y, walls, rooms, length = _model(rng, scale)
    plot = Plot(rng, dense)
    ox, oy = rng.uniform(179, 206), rng.uniform(182, 209)
    xs = [ox + float(q) * factor for q in x]
    ys = [oy + float(q) * factor for q in y]
    w, h = 2592, 1728
    doors, windows, bands = _walls(plot, xs, ys, walls, factor, fault)
    _furnish(plot, xs, ys)
    dx, dy = [[b - a for a, b in pairwise(row)] for row in (x, y)]
    _chains(plot, xs, 0, ys[0], dx, scale, fault)
    _chains(plot, ys, 1, xs[0], dy, scale, None)
    title = TITLES[scale if fault != "scale" else (96 if scale == 48 else 48)]
    tx, ty = w - 254, rng.uniform(130, 193)
    if fault != "missing_scale":
        plot.text("SCALE: " + title, tx, ty, 10)
    if fault == "conflict":
        plot.text("SCALE: 1:100", tx, ty + 47, 9)
    if fault == "extra":
        plot.text("16'-8\"", tx, ty + 47, 9)
    # Independent calibrated graphic scale.
    unit = float(Q(10000, 127)) if scale == 50 else 96
    step = unit * factor + (1.5 if fault == "bar" else 0)
    for k in range(3):
        s = tx + (k - 1) * step
        if k != 1 or fault != "bar_tick":
            plot.line(0.43, s, ty - 77, s, ty - 67)
        text = (f"{2 * k} M" if scale == 50 else f"{8 * k} FT") if k else "0"
        plot.text(text, s, ty - 50, 7)
    plot.line(0.48, tx - step, ty - 72, tx + step, ty - 72)
    # Title-block ruling, revision notes and leaders, independent from geometry.
    for a, b, c, d in [
        (32, 32, w - 32, 32),
        (w - 32, 32, w - 32, h - 32),
        (32, 32, 32, h - 32),
        (32, h - 32, w - 32, h - 32),
        (w - 485, 32, w - 485, h - 32),
    ]:
        plot.line(0.37, a, b, c, d)
    plot.text("GROUND FLOOR PLAN", tx, ty + 93, 10)
    plot.text(f"A-{101 + seed % 30}", tx, ty + 144, 14)
    for a in xs:
        plot.line(0.22, a, ys[-1] + 8, a, ys[-1] + 60)
        ring = [
            (
                a + 11 * math.cos(i * math.pi / 12),
                ys[-1] + 71 + 11 * math.sin(i * math.pi / 12),
            )
            for i in range(25)
        ]
        plot.draw(0.3, ((*p, *q) for p, q in pairwise(ring)), 6)
    for j in range(8):
        cx, cy = (
            (tx - 140 + (j % 4) * 107, 415 + (j // 4) * 75)
            if dense
            else (tx, 500 + 120 * j)
        )
        plot.line(0.24, cx - 36, cy, cx - 60, cy)
        plot.line(0.24, cx - 60, cy, cx - 74, cy - 21)
        plot.text("TYP WALL", cx, cy + 9, 7)
        plot.text(f"SEE DETAIL {j + 1}", cx, cy - 13, 6.5)
    if dense:
        for k in range(132):
            col, row = divmod(k, 44)
            plot.text(
                f"SECTION {k + 1} SEE NOTE {k % 9 + 1}",
                w - 415 + 138 * col,
                1650 - row * 25,
                6.3,
            )
    # Parallel diagonal hatches clipped to the wall bands, in alternating directions.
    # Keep the number of separately painted PDF paths in the commercial range.
    target = rng.randint(10500, 12900)
    total = sum(e - s for _, s, e, _, _ in bands)
    pitch = total / max(7000, target - len(plot.paths))
    for axis, s, e, c, r in bands:
        count = max(1, math.ceil((e - s) / pitch))
        sign = rng.choice((-1, 1))
        for k in range(count):
            a = s + (e - s) * (k + 0.5) / count
            d = min(r, a - s, e - a)
            plot.line(
                0.14,
                *_swap(axis, a - d, c - sign * d),
                *_swap(axis, a + d, c + sign * d),
            )
    plot.write(path, w, h)
    return dict(
        scale=Q(scale),
        rooms=rooms,
        wall_length=length,
        doors=doors,
        windows=windows,
        x=dx,
        y=dy,
        primitives=plot.count,
        drawings=len(plot.paths),
        clusters=len(plot.text_sizes),
        strokes=sum(plot.text_sizes),
    )
