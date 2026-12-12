"""SYNTHETIC_EXAMPLE_DO_NOT_BID. Exact finite quota and stock regressions."""
import unittest
from fractions import Fraction as Q

from blueprint_engine.stock_audit import _coverable, _gap, _grow, _orders, competing_trees, run_audit


class StockAuditTests(unittest.TestCase):
    def test_pruned_trees_and_integer_gaps(self):
        results = run_audit()
        one, two = results["trees"]
        self.assertEqual((one["depth"], one["paths"]), (1, (1, 1)))
        self.assertEqual((two["depth"], two["paths"]), (13, (224818, 474232)))
        self.assertEqual(two["quotas"], (1, 1, 2, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512))
        for tree in (one, two):
            self.assertFalse(tree["shared_cover"])
            for marks in tree["marks"]:
                self.assertTrue(all(m <= p for m, p in zip(marks, tree["quotas"], strict=True)))
        self.assertEqual(
            [(g["lp"], g["rounded"], g["optimal"], g["piece_limit"]) for g in results["gaps"]],
            [("259/132", 2, 3, 11), ("59/30", 2, 3, 5), ("2", 2, 3, 5)],
        )
        self.assertEqual(results["under_quotes"], 0)
        self.assertTrue(results["passed"])

    def test_relaxed_first_depth_can_cover_both_branches(self):
        for d in (1, 2):
            root, quotas = _grow(d)
            self.assertFalse(_coverable(root, quotas))
            self.assertTrue(_coverable(root, (2, *quotas[1:])))
        for d in (0, 3, True, 1.0):
            with self.assertRaises(ValueError):
                competing_trees(d)

    def test_exact_five_item_columns_and_corrupt_mixture(self):
        sizes, demand, columns = tuple(_orders())[-1]
        self.assertGreater(min(sizes), Q(1, 6))
        self.assertTrue(all(sum(pattern) == 5 for _, pattern in columns))
        with self.assertRaises(RuntimeError):
            _gap(sizes, demand, columns[:-1])
        with self.assertRaises(RuntimeError):
            _gap(sizes, demand, (*columns, (Q(1, 10**60), (0, 0, 0, 0, 5))))
