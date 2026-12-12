"""SYNTHETIC_EXAMPLE_DO_NOT_BID — independent pricing and witness checks."""
import unittest
from fractions import Fraction
from itertools import product
from random import Random

from blueprint_engine._pricing import PricingLimit, block_profile, price


class PricingTests(unittest.TestCase):
    def test_exhaustive_bounded_patterns(self):
        rng = Random(138)
        for _ in range(120):
            n = rng.randrange(1, 6)
            sizes = tuple(Fraction(rng.randint(3, 16), rng.randint(1, 3)) for _ in range(n))
            prices = tuple(Fraction(rng.randint(0, 10), rng.randint(1, 5)) for _ in range(n))
            room = Fraction(rng.randint(1, 21), 2)
            bounds = tuple(rng.randint(0, 4) for _ in range(n)) if rng.randrange(2) else None
            ranges = [range(1 + min(room // s, bounds[i] if bounds else room // s))
                      for i, s in enumerate(sizes)]
            optimum = max(sum(k * v for k, v in zip(c, prices))
                          for c in product(*ranges) if sum(k * s for k, s in zip(c, sizes)) <= room)
            value, counts = price(room, sizes, prices, bounds=bounds)
            self.assertEqual((value, counts), price(room, sizes, prices, bounds=bounds, native=False))
            self.assertEqual(value, optimum)
            self.assertEqual(value, sum(k * v for k, v in zip(counts, prices)))
            self.assertLessEqual(sum(k * s for k, s in zip(counts, sizes)), room)
            self.assertTrue(all(k in r for k, r in zip(counts, ranges)))

    def test_repeated_weights_and_zero_prices(self):
        self.assertEqual(block_profile(8, (1, 1), (1, 2)), ((5, 6), (3, 4), (5, 6), (3, 4)))
        self.assertEqual(price(8, (1, 1), (1, 2)), (16, (0, 8)))
        self.assertEqual(price(8, (1, 1), (0, 0)), (0, (0, 0)))
        self.assertEqual(price(0, (1,), (1,)), (0, (0,)))
        self.assertEqual(price(8, (9,), (1,)), (0, (0,)))

    def test_wide_prices_and_high_witness_bits(self):
        # Carry across the low limb and use both halves of each witness.
        sizes = (1,) * 128
        prices = tuple((1 << 100) + (1 << 63) + i for i in range(128))
        expected = 3 * sum(prices), (3,) * 128
        for native in (False, True):
            self.assertEqual(price(384, sizes, prices, bounds=(3,) * 128, native=native), expected)

    def test_arbitrary_precision_fallback(self):
        tiny = Fraction(1, 10**80)
        self.assertEqual(price(4, (2, 2 + tiny), (3, 3 + tiny)), (6, (2, 0)))
        self.assertEqual(price(4, (2, 2), (3, 3 + tiny)), (6 + 2 * tiny, (0, 2)))
        self.assertEqual(price(7, (1,) * 100, tuple(range(100))), (693, (0,) * 99 + (7,)))

    def test_frontier_limit_never_returns_a_partial_dual(self):
        sizes = tuple(1 << i for i in range(40))
        for native in (False, True):
            with self.assertRaises(PricingLimit):
                price(sum(sizes), sizes, sizes, bounds=(1,) * 40, native=native)

    def test_giant_coefficients_fail_closed(self):
        with self.assertRaises(PricingLimit):
            price(1 << 1200, (1,), (1,))
        with self.assertRaises(PricingLimit):
            price(2, (1, 2), (1, 1 << (3 << 20)))

    def test_invalid_input(self):
        for args in [(1, (1,), (-1,)), (1, (0,), (1,)), (1, (True,), (1,)),
                     (1, (1,), (1.0,)), (0.1, (1,), (1,)), (1, (1,), ())]:
            with self.assertRaises(ValueError):
                price(*args)
        for bounds in [(), (False,), (-1,)]:
            with self.assertRaises(ValueError):
                price(1, (1,), (1,), bounds=bounds)
