"""Planar geometry properties checked against a small independent cell oracle."""

import unittest
from fractions import Fraction as F
from itertools import pairwise

from cad_takeoff import planar


def loop(*points):
    return [a + b for a, b in pairwise(points + points[:1])]


def rectangle(a, b, c, d):
    return loop((a, b), (c, b), (c, d), (a, d))


class PlanarTest(unittest.TestCase):
    def test_exact_t_junction_negative_fractional_origin(self):
        a, b = -F(1, 13), -F(2, 7)
        w, h, split = F(51, 8), F(123, 4), F(49, 32)
        lines = rectangle(a, b, a + w, b + h)
        lines.append((a + split, b, a + split, b + h))
        result = planar.analyze(lines)
        self.assertEqual(len(result["edges"]), 7)
        self.assertEqual(len(result["exterior"]), 6)
        self.assertEqual(result["wall_length"], 2 * w + 3 * h)
        self.assertEqual(
            [r["area"] for r in result["rooms"]], [split * h, (w - split) * h]
        )
        self.assertEqual(result["rooms"][0]["perimeter"], 2 * (split + h))

    def test_x_crossing_overdraw_and_unsorted_reversed_fragments(self):
        lines = rectangle(0, 0, 9, 7) + [(3, 0, 3, 7), (0, 2, 9, 2)]
        baseline = planar.analyze(lines)
        self.assertEqual(len(baseline["edges"]), 12)
        self.assertEqual([r["area"] for r in baseline["rooms"]], [6, 15, 12, 30])
        self.assertEqual(baseline["wall_length"], 48)
        self.assertEqual(
            baseline["rooms"][0]["vertices"], [(0, 0), (3, 0), (3, 2), (0, 2)]
        )
        self.assertEqual(baseline["exterior"][:2], [(0, 0), (0, 2)])
        changed = [(s, t, x, y) for x, y, s, t in reversed(lines)]
        changed.extend([(0, 2, 5, 2), (9, 2, 4, 2), (3, 2, 3, 4), (3, 4, 3, 7)])
        self.assertEqual(planar.analyze(changed), baseline)

    def test_concave_outline_and_concave_chamber(self):
        lines = loop((0, 0), (8, 0), (8, 3), (6, 3), (6, 7), (0, 7))
        lines.extend([(2, 0, 2, 2), (2, 2, 0, 2)])
        result = planar.analyze(lines)
        self.assertEqual(
            [(r["area"], r["perimeter"]) for r in result["rooms"]], [(4, 8), (44, 30)]
        )
        self.assertEqual(result["wall_length"], 34)

    def test_rejects_invalid_or_unsupported_topology(self):
        shell = rectangle(0, 0, 4, 4)
        inner = rectangle(1, 1, 3, 3)
        bad = [
            [],
            shell[:-1],
            shell + inner,
            shell + [(0, 0, 1, 1)],
            shell + [(1, 0, 1, 1)],
            shell + [(0, 0, 0, 0)],
            shell + rectangle(4, 4, 7, 7),
            shell + rectangle(6, 0, 7, 2),
            shell + inner + [(1, 0, 1, 1)],
            shell + [(2.0, 0, 2, 4)],
            shell[:-1] + [(0, 4, 0, F(1, 10**20))],
        ]
        for lines in bad:
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                planar.analyze(lines)

    def test_independent_chamber_check_detects_corrupt_measurements_and_labels(self):
        edges = planar._split(rectangle(0, 0, 4, 5) + [(1, 0, 1, 5)], 1)
        owner, faces = planar._cycles(edges)
        points, twice_area, perimeter = faces[-1]
        for corrupt in [
            (points, twice_area + 2, perimeter),
            (points, twice_area, perimeter + 2),
        ]:
            with self.assertRaises(ValueError):
                planar._verify_chambers(edges, owner, faces[:-1] + [corrupt])
        owner[(1, 0), (1, 5)] = owner[(1, 5), (1, 0)]
        with self.assertRaises(ValueError):
            planar._verify_chambers(edges, owner, faces)

    def test_all_partitions_of_three_by_two_cell_board(self):
        # Each of the seven independent wall bits joins or divides two cells.
        # On this board no internal island can form. If a selected wall has
        # both sides in the same cell component it is a dangling partition.
        cells = [(x, y) for x in range(3) for y in range(2)]
        dividers = [
            ((x, y), (x + 1, y), (x + 1, y, x + 1, y + 1)) for x, y in cells if x < 2
        ]
        dividers.extend(((x, 0), (x, 1), (x, 1, x + 1, 1)) for x in range(3))
        for mask in range(1 << len(dividers)):
            walls = rectangle(0, 0, 3, 2)
            component = {p: i for i, p in enumerate(cells)}
            for bit, (p, q, segment) in enumerate(dividers):
                if mask & (1 << bit):
                    walls.append(segment)
                else:
                    src, dst = component[p], component[q]
                    component = {
                        k: dst if v == src else v for k, v in component.items()
                    }
            with self.subTest(mask=mask):
                if any(
                    component[p] == component[q] for p, q, s in dividers if s in walls
                ):
                    with self.assertRaises(ValueError):
                        planar.analyze(walls)
                    continue
                expected = []
                for i in set(component.values()):
                    block = {k for k, v in component.items() if v == i}
                    perimeter = sum(
                        (x + dx, y + dy) not in block
                        for x, y in block
                        for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0))
                    )
                    expected.append((len(block), perimeter))
                result = planar.analyze(walls)
                self.assertEqual(result["wall_length"], 10 + mask.bit_count())
                self.assertEqual(
                    sorted((r["area"], r["perimeter"]) for r in result["rooms"]),
                    sorted(expected),
                )
