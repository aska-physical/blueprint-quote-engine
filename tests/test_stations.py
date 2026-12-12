"""Perturb individual dimension witnesses independently of the plotter."""

import unittest
from fractions import Fraction as Q

from cad_takeoff.geometry import Review
from cad_takeoff.measure import Label, chain


class Plan:
    # Three perpendicular walls and a 2-part x dimension, deliberately
    # different from the generated floor plans. The annotations are above.
    levels = ([20, 128, 236], [40, 120])
    walls = [(i, 0, i, 1) for i in range(3)]
    bbox = (20, 40, 236, 120)

    def __init__(self):
        self.axis = (
            [(145, 20, 236), (180, 20, 236)],
            [(20, 124, 183), (128, 124, 148), (236, 124, 183)],
        )
        self.marks = [
            (x - 2, y - 2, x + 2, y + 2)
            for x, y in [(20, 145), (128, 145), (236, 145), (20, 180), (236, 180)]
        ]

    def around(self, *args):
        return self.marks


def measurements():
    return {
        Label((x - 12, y - 4, x + 12, y + 4), f"{feet} FT", 0): Q(feet * 12)
        for x, y, feet in [(74, 135, 6), (182, 135, 6), (128, 168, 12)]
    }


class StationTests(unittest.TestCase):
    def test_complete_continuous_baseline(self):
        data = measurements()
        spans, records, xs = chain(Plan(), 0, Q(48), data)
        self.assertEqual(xs, [0, 72, 144])
        self.assertEqual(spans[1], (1080000, Q(72)))
        self.assertEqual(records[1]["wall_anchors"], [(20, 120), (128, 120)])
        self.assertFalse(data)

    def test_unpaired_arrow(self):
        p = Plan()
        p.marks[1] = (128, 145, 133, 146)
        with self.assertRaisesRegex(Review, "tick or arrow"):
            chain(p, 0, Q(48), measurements())

    def test_duplicate_witness(self):
        p = Plan()
        p.axis[1].append((20.003, 124, 183))
        with self.assertRaisesRegex(Review, "ambiguous witness"):
            chain(p, 0, Q(48), measurements())

    def test_offset_witnesses_can_violate_scale_even_inside_snap(self):
        p = Plan()
        p.axis[1][0] = (19.993, 124, 183)
        p.axis[1][2] = (236.007, 124, 183)
        with self.assertRaisesRegex(Review, "scale disagree"):
            chain(p, 0, Q(48), measurements())

    def test_balanced_but_wrong_dimension_chain(self):
        data = measurements()
        a, b, _ = data
        data[a] += Q(1, 16)
        data[b] -= Q(1, 16)
        with self.assertRaisesRegex(Review, "scale disagree"):
            chain(Plan(), 0, Q(48), data)
