"""Synthetic force diagrams and an exact finite-stiffness counterexample."""

import unittest
from fractions import Fraction as F
from itertools import combinations

from blueprint_engine.maxwell import (
    _equilibrium,
    _integrate,
    displacement_energy,
    verify_truss,
    warren_truss,
)


WHEEL = ((0, 0), (6, 0), (0, 6), (2, 2))
BARS = ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))


class MaxwellTest(unittest.TestCase):
    def test_rational_self_stress_and_dual(self):
        points = [(F(x, 7) - 5, F(y, 7) + 2) for x, y in WHEEL]
        result = verify_truss(points, BARS)
        self.assertEqual(result.self_stresses, ((-F(1, 3),) * 3 + (1,) * 3,))
        self.assertEqual((result.rank, result.mechanisms), (5, 0))
        self.assertEqual(len(result.faces), 4)
        self.assertEqual(
            set(result.dual_points),
            {(0, 0), (0, -F(2, 7)), (-F(2, 7), 0), (F(2, 7), F(2, 7))},
        )
        changed = list(result.stresses)
        changed[-1] += F(1, 10**80)
        with self.assertRaisesRegex(ValueError, "residual"):
            verify_truss(points, BARS, stresses=changed)

    def test_count_can_hide_a_mechanism_and_a_self_stress(self):
        points = WHEEL + ((-2, 0), (0, -2))
        edges = BARS + ((0, 4), (4, 5), (5, 0))
        r = verify_truss(points, edges)
        self.assertEqual((r.maxwell_count, r.mechanisms, len(r.self_stresses)), (0, 1, 1))

    def test_two_independent_stresses_and_a_superposition(self):
        points = WHEEL + ((0, -6), (2, -2))
        bars = BARS + ((1, 4), (4, 0), (0, 5), (1, 5), (4, 5))
        r = verify_truss(points, bars)
        a, b = r.self_stresses
        self.assertEqual((r.maxwell_count, r.mechanisms), (2, 0))
        self.assertNotEqual(a[3] * b[8], a[8] * b[3])
        for w in (a, b, tuple(2 * x - 3 * y for x, y in zip(a, b))):
            self.assertEqual(verify_truss(points, bars, stresses=w).stresses, w)
        loads = ((-6, 0), (6, 0)) + ((0, 0),) * 4
        loaded = verify_truss(points, bars, loads=loads)
        self.assertEqual(loaded.self_stresses, (a, b))
        shifted = tuple(x + y for x, y in zip(loaded.stresses, a))
        verify_truss(points, bars, loads=loads, stresses=shifted)

    def test_loaded_warren_diagram_and_reactions(self):
        for seed in range(20):
            p, edges, loads = warren_truss(seed)
            r = verify_truss(p, edges, loads=loads)
            self.assertEqual((r.mechanisms, r.self_stresses), (0, ()))
            self.assertTrue(any(r.stresses))
            self.assertEqual(
                {i for i, _, _ in r.load_edges},
                {i for i, f in enumerate(loads) if any(f)},
            )

            def force(a, b):
                x, y = r.dual_points[a]
                u, v = r.dual_points[b]
                return v - y, x - u

            for (a, b), w, dual in zip(edges, r.stresses, r.dual_edges):
                self.assertEqual(force(*dual), tuple(w * (q - t) for t, q in zip(p[a], p[b])))
            for i, a, b in r.load_edges:
                self.assertEqual(force(a, b), loads[i])
            reversed_bars = [(j, i) for i, j in edges[::-1]]
            check = verify_truss(p, reversed_bars, loads=loads, stresses=r.stresses[::-1])
            self.assertEqual(r.stresses, check.stresses[::-1])

    def test_reject_unbalanced_loads_and_open_reciprocal(self):
        with self.assertRaisesRegex(ValueError, "equilibrium"):
            verify_truss(WHEEL, BARS, loads=[(0, 1)] + [(0, 0)] * 3)
        with self.assertRaisesRegex(ValueError, "exterior"):
            verify_truss(WHEEL, BARS, loads=[(1, 1), (0, 0), (0, 0), (-1, -1)])
        with self.assertRaisesRegex(ValueError, "does not close"):
            _integrate(3, [(0, 1, (1, 1)), (1, 2, (-1, 0)), (2, 0, (0, F(-9, 10)))])

    def test_invalid_geometry_and_inexact_input(self):
        square = [(0, 0), (2, 0), (2, 2), (0, 2)]
        for points, edges in [
            (square, [(0, 1), (1, 3), (2, 0)]),  # Crossing
            (square, [(0, 1), (2, 3)]),
            (square + [(1, 0)], [(0, 1), (1, 2), (2, 3), (2, 4)]),  # T
            (square + [(1, 0)], [(0, 1), (1, 2), (2, 3), (0, 4)]),
            (WHEEL, BARS + ((1, 0),)),
            (WHEEL, BARS + ((0, -1),)),
            (WHEEL, BARS + ((1, 1),)),
            (WHEEL, BARS + ((True, 1),)),
            (WHEEL + ((0, 0),), BARS),
            ([(0.0, 0)] + square[1:], BARS),
        ]:
            with self.subTest(points=points, edges=edges), self.assertRaises(ValueError):
                verify_truss(points, edges)
        with self.assertRaises(ValueError):
            verify_truss(WHEEL, BARS, stresses=[0.0] * len(BARS))


def braced_f3():
    """Two parity cells. Intra bars and pore ties preserve parity, crosses flip it."""
    t = F(3, 5)
    axes = [
        tuple(sign if i == j else 0 for j in range(3))
        for i in range(3) for sign in (1, -1)
    ]
    members = []
    for base in (0, 6):
        for i, j in combinations(range(6), 2):
            if i // 2 == j // 2:
                vector = tuple(2 * (1 - t) * x for x in axes[i])
                members.append((base + i, 6 - base + j, vector, -2))
            else:
                delta = tuple(b - a for a, b in zip(axes[i], axes[j]))
                for scale, density in ((t, F(5, 3)), (t - 2, 1)):
                    members.append((base + i, base + j, tuple(scale * x for x in delta), density))
    return axes, members


class FiniteStiffnessTest(unittest.TestCase):
    def test_positive_mechanism_stress_does_not_prove_stability(self):
        axes, members = braced_f3()
        self.assertEqual(len(members), 54)
        rows = [{} for _ in range(36)]
        for k, (i, j, vector, _) in enumerate(members):
            for axis, v in enumerate(vector):
                if v:
                    self.assertEqual((5 * v).denominator, 1)
                    rows[3 * i + axis][k] = int(5 * v)
                    rows[3 * j + axis][k] = -int(5 * v)
        for row in rows:
            self.assertEqual(sum(members[k][3] * v for k, v in row.items()), 0)
        rank, _, _ = _equilibrium(rows, len(members))
        self.assertEqual(36 - 3 - rank, 6)  # Exclude the three translations.

        rotations = []
        for i, j in combinations(range(3), 2):
            for phase in (1, -1):
                field = []
                for sign in (1, phase):
                    for point in axes:
                        v = [0, 0, 0]
                        v[i], v[j] = -sign * point[j], sign * point[i]
                        field.append(v)
                stress = displacement_energy(field, members, 0)
                self.assertGreater(stress, 0)
                self.assertEqual(displacement_energy(field, members, 1), stress)
                # Polarization checks the full stress form on the six modes.
                for other, energy in rotations:
                    pair = [[x + y for x, y in zip(a, b)] for a, b in zip(field, other)]
                    self.assertEqual(displacement_energy(pair, members, 0), stress + energy)
                rotations.append((field, stress))

        def trial(a, b):
            v = [(sign * d, 0, 0) for sign in (1, -1) for d in (a, a, b, b, b, b)]
            return displacement_energy(v, members, F(39, 4))

        self.assertEqual(trial(1, 1), F(48, 25))
        self.assertEqual(trial(12, 13), -F(1784, 15))
