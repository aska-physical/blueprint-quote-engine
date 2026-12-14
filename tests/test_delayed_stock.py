"""SYNTHETIC_EXAMPLE_DO_NOT_BID — delayed patterns and exact integer replay."""
from __future__ import annotations

import unittest
from fractions import Fraction as Q
from random import Random
from unittest.mock import patch

from blueprint_engine import Blueprint, Cutting, certify_purchase, max_kits, min_bars
from blueprint_engine._delayed_stock import delayed_bars, delayed_kits
from blueprint_engine._pricing import PricingLimit, price
from blueprint_engine.cutting_stock import SearchLimit, _large_master


def dot(x, y):
    return sum(a * b for a, b in zip(x, y, strict=True))


class DelayedStockTests(unittest.TestCase):
    def replay(self, result, stocks, parts, demand, kerf=0):
        used = [0] * len(stocks)
        made = [0] * len(parts)
        effective = tuple(x + kerf for x in parts)
        for j, p, count in result.plan:
            self.assertTrue(type(count) is int and count > 0)
            self.assertTrue(all(type(x) is int and x >= 0 for x in p))
            self.assertLessEqual(dot(effective, p), stocks[j][0] + kerf)
            used[j] += count
            for i, x in enumerate(p):
                made[i] += x * count
        self.assertEqual(min(a // b for a, b in zip(made, demand)), result.kits)
        self.assertTrue(all(a <= b for a, (_, b) in zip(used, stocks)))
        self.assertEqual(dot(result.prices, demand), 1)
        self.assertGreaterEqual(min(result.prices), 0)
        self.assertEqual(result.lp_bound, sum(
            n * price(length + kerf, effective, result.prices, native=False)[0] for length, n in stocks
        ))

    def test_threshold_and_stock_sum(self):
        self.assertFalse(_large_master(((4095, 1),), (1, 1)))
        self.assertTrue(_large_master(((4096, 1),), (1, 1)))
        self.assertFalse(_large_master(((2047, 3), (2047, 1), (5000, 0)), (1, 1)))
        self.assertTrue(_large_master(((2047, 3), (2048, 1)), (1, 1)))

    def test_against_original_full_master(self):
        rng = Random(105)
        for _ in range(60):
            parts = tuple(rng.randint(4, 11) for _ in range(rng.randint(1, 4)))
            stocks = tuple((rng.randint(4, 13), rng.randint(0, 4)) for _ in range(2))
            demand = tuple(rng.randint(1, 3) for _ in parts)
            old = max_kits(stocks, parts, demand=demand)
            result = delayed_kits(stocks, parts, demand)
            self.assertEqual((result.kits, result.lp_bound), (old.kits, old.lp_bound))
            self.replay(result, stocks, parts, demand)
            self.assertEqual(delayed_bars(13, parts, demand), min_bars(13, parts, demand=demand))

    def test_large_rational_order_never_enumerates(self):
        kerf = Q(1, 4)
        parts = tuple(i - kerf for i in range(12, 40))
        demand = (2, 1) * 14
        stocks = ((200 - kerf, 5), (185 - kerf, 1))
        with patch("blueprint_engine.cutting_stock._patterns", side_effect=RuntimeError("eager")):
            result = max_kits(stocks, parts, kerf, demand)
            self.assertEqual(result.kits, 1)
            self.assertEqual(min_bars(200 - kerf, parts, kerf, demand), 6)
        self.replay(result, stocks, parts, demand, kerf)

    def test_fixed_36_part_purchase(self):
        spec = Blueprint(runs=tuple((i, i) for i in range(12, 48)), rates={"bars": 17}, cutting=Cutting(bar=200))
        cert = certify_purchase(spec)
        self.assertEqual(cert.verdict, "RELEASE")
        self.assertEqual((cert.order.bom, cert.order.total_cents), ({"bars": 6}, 102))

    def test_greedy_failure_can_still_fill_both_bars(self):
        parts = (4, 7, 15, 23, 9, 14, 19, 26, 16, 29, 13)
        demand = (1, 2, 1, 2, 1, 2, 1, 2, 2, 1, 2)
        stocks = ((137, 2),)
        self.assertTrue(_large_master(stocks, parts))
        result = max_kits(stocks, parts, demand=demand)
        self.replay(result, stocks, parts, demand)
        self.assertEqual((result.kits, result.lp_bound), (1, Q(1)))
        self.assertEqual(min_bars(137, parts, demand=demand), 2)

    def test_integer_gap_at_large_and_five_piece_orders(self):
        # Tiny finishing pieces yield >4096 maximal patterns. They leave
        # the incompatibility among the three larger part types intact.
        parts, demand = (440, 330, 120, 1, 2), (2, 3, 6, 1, 1)
        stocks = ((1320, 2),)
        self.assertTrue(_large_master(stocks, parts))
        result = max_kits(stocks, parts, demand=demand)
        self.replay(result, stocks, parts, demand)
        self.assertEqual((result.lp_bound, result.kits), (Q(2640, 2593), 0))
        self.assertEqual(min_bars(1320, parts, demand=demand), 3)

        parts = tuple(Q(70 + x, 350) for x in (-10, -6, 0, 2, 9))
        demand = (1, 2, 3, 2, 2)
        result = delayed_kits(((1, 2),), parts, demand)
        self.assertEqual((result.lp_bound, result.kits), (Q(1), 0))
        self.assertEqual(delayed_bars(1, parts, demand), 3)

    def test_tolerance_purchase_and_exhausted_budget(self):
        spec = Blueprint(
            runs=((1, 1 + Q(1, 100000)),) * 2,
            rates={"kits": 1}, cutting=Cutting(stocks=((Q(10001, 2), 2),)),
        )
        with patch("blueprint_engine.purchase.feasible_patterns", side_effect=RuntimeError("eager")):
            cert = certify_purchase(spec)
            self.assertEqual(cert.verdict, "RELEASE")
            self.assertEqual(cert.order.bom, {"kits": 5000})
        with patch("blueprint_engine._delayed_stock.price", side_effect=PricingLimit("stopped")):
            with self.assertRaises(SearchLimit):
                max_kits(((5000, 2),), (1, 1))
            self.assertEqual(certify_purchase(spec).verdict, "HOLD_UNKNOWN")
