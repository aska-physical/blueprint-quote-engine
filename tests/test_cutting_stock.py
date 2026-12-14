"""Independent pattern enumeration and exact cut-plan replay on synthetic stocks."""
from __future__ import annotations

import unittest
from fractions import Fraction
from itertools import product
from random import Random

from blueprint_engine.cutting_stock import SearchLimit, feasible_patterns, max_kits, min_bars


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def _brute_patterns(length, parts, loss):
    for p in product(*(range(1 + length // x) for x in parts)):
        if any(p) and _dot(p, parts) + (sum(p) - 1) * loss <= length:
            yield p


def _brute_kits(stocks, parts, loss, needs):
    made = {(0,) * len(parts)}
    for length, count in stocks:
        patterns = tuple(_brute_patterns(length, parts, loss))
        for _ in range(count):
            made |= {tuple(x + y for x, y in zip(v, p)) for v in made for p in patterns}
    return max(min(x // n for x, n in zip(v, needs)) for v in made)


class CuttingStockTests(unittest.TestCase):
    def check_certificate(self, result, stocks, parts, loss, needs):
        used, made = [0] * len(stocks), [0] * len(parts)
        for i, p, count in result.plan:
            self.assertGreater(count, 0)
            self.assertIn(p, _brute_patterns(stocks[i][0], parts, loss))
            used[i] += count
            for j, n in enumerate(p):
                made[j] += n * count
        self.assertTrue(all(n <= limit for n, (_, limit) in zip(used, stocks)))
        self.assertEqual(result.kits, min(x // n for x, n in zip(made, needs)))
        self.assertGreaterEqual(min(result.prices), 0)
        self.assertEqual(_dot(result.prices, needs), 1)
        dual = sum(
            count * max((_dot(result.prices, p) for p in _brute_patterns(length, parts, loss)), default=0)
            for length, count in stocks
        )
        self.assertEqual(result.lp_bound, dual)
        self.assertLessEqual(result.kits, dual)

    def test_two_stock_kerf_step(self):
        # Kantorovich (1939), example 6. All lengths in millimetres.
        stocks, parts = ((7400, 100), (6400, 50)), (1500, 2100, 2900)
        exact = max_kits(stocks, parts)
        self.check_certificate(exact, stocks, parts, 0, (1, 1, 1))
        self.assertEqual((exact.kits, exact.lp_bound), (161, Fraction(1450, 9)))

        # The 50 mm plan fits for every smaller loss. For every positive loss
        # exact-fill multicuts are excluded, even arbitrarily close to zero.
        end = max_kits(stocks, parts, 50)
        self.check_certificate(end, stocks, parts, 50, (1, 1, 1))
        self.assertEqual(end.kits, 160)
        prices = (6, 8, 11)
        maxima = [
            max(_dot(p, prices) for p in _brute_patterns(length, parts, 0)
                if sum(p) == 1 or _dot(p, parts) < length)
            for length, _ in stocks
        ]
        self.assertEqual(maxima, [28, 24])
        self.assertEqual(_dot(maxima, (100, 50)) // sum(prices), 160)
        self.assertEqual(max_kits(stocks, parts, Fraction(1, 10**40)).kits, 160)
        self.assertEqual(max_kits(stocks, parts, 51).kits, 150)

    def test_lp_rounding_alone_would_release_an_impossible_order(self):
        parts, needs = (44, 33, 12), (2, 3, 6)
        result = max_kits(((132, 2),), parts, demand=needs)
        self.assertEqual(result.lp_bound, Fraction(264, 259))
        self.assertEqual(result.kits, 0)
        self.assertEqual(min_bars(132, parts, demand=needs), 3)

    def test_100_small_exhaustive_instances(self):
        rng = Random(1939)
        for case in range(100):
            parts = tuple(Fraction(rng.randint(6, 14), 2) for _ in range(rng.randint(1, 3)))
            stocks = tuple((rng.randint(5, 11), rng.randint(1, 2)) for _ in range(2))
            loss = Fraction(rng.randint(0, 3), 4)
            needs = tuple(rng.randint(1, 2) for _ in parts)
            with self.subTest(case=case):
                for length, _ in stocks:
                    self.assertCountEqual(feasible_patterns(length, parts, loss), _brute_patterns(length, parts, loss))
                result = max_kits(stocks, parts, loss, needs)
                self.check_certificate(result, stocks, parts, loss, needs)
                self.assertEqual(result.kits, _brute_kits(stocks, parts, loss, needs))
                length = max(7, stocks[0][0])
                expected = next(n for n in range(1, sum(needs) + 1)
                                if _brute_kits(((length, n),), parts, loss, needs))
                self.assertEqual(min_bars(length, parts, loss, needs), expected)

    def test_singletons_and_invalid_orders(self):
        self.assertEqual(min_bars(4, (4,), 1000, (7,)), 7)
        self.assertEqual(max_kits(((4, 0),), (1,)).kits, 0)
        self.assertEqual(max_kits(((4, 3),), (5,)).kits, 0)
        for length, parts, loss, demand in [
            (4, (1.0,), 0, None), (4, (1,), -1, None), (4, (0,), 0, None),
            (4, (), 0, None), (4, (1,), 0, (1, 2)), (4, (1,), 0, (True,)),
            (4.0, (1,), 0, (1,)), (4, (1,), 0.0, (1,)),
        ]:
            with self.assertRaises(ValueError):
                max_kits(((length, 1),), parts, loss, demand)
            with self.assertRaises(ValueError):
                min_bars(length, parts, loss, demand)
        with self.assertRaises(ValueError):
            min_bars(3, (4,))
        with self.assertRaises(ValueError):
            max_kits(((5, -1),), (2,))
        self.assertEqual(max_kits(((5000, 2),), (1, 1)).kits, 5000)
        with self.assertRaises(SearchLimit):
            max_kits(((5000, 2),), (1,) * 128)
