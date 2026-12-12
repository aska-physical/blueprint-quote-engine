"""SYNTHETIC_EXAMPLE_DO_NOT_BID. Continuous tolerance and dual replay tests."""
import unittest
from dataclasses import replace
from fractions import Fraction as Q
from itertools import permutations

from blueprint_engine.planar_routing import (
    RoutingSheet, certify_routing, verify_kantorovich, verify_world,
)


def _square():
    return RoutingSheet(
        points=((0, 0), (1, 0), (1, 1), (0, 1)),
        edges=((0, 1), (1, 2), (2, 3), (3, 0)),
        intervals=((1, 4), (2, 5), (1, 4), (2, 5)),
        risers=(0, 2), fixtures=(1, 3), tiers=((10, "pipe"),), rates={"pipe": 3},
    )


def _brute(sheet, lengths):
    """Floyd-Warshall followed by enumeration in permutation tie order."""
    n = len(sheet.points)
    dist = [[0 if i == j else 1 + sum(lengths) for j in range(n)] for i in range(n)]
    for (u, v), x in zip(sheet.edges, lengths, strict=True):
        dist[u][v] = dist[v][u] = x
    for k in range(n):
        for i in range(n):
            for j in range(n):
                dist[i][j] = min(dist[i][j], dist[i][k] + dist[k][j])
    return min(
        (sum(dist[u][sheet.fixtures[j]] for u, j in zip(sheet.risers, perm)), perm)
        for perm in permutations(range(len(sheet.fixtures)))
    )


class RoutingToleranceTests(unittest.TestCase):
    def test_mixed_corner_changes_only_assignment(self):
        sheet = _square()
        result = certify_routing(sheet)
        self.assertEqual(result.verdict, "HOLD_AMBIGUOUS")
        self.assertIsNone(result.order)
        low, high = result.extremes
        self.assertEqual(low.key(), high.key())
        a, b = result.witness
        self.assertNotEqual(a.assignment, b.assignment)
        self.assertEqual((a.bom, a.total_cents), (b.bom, b.total_cents))
        for world in (low, high, a, b):
            verify_world(sheet, world)
            self.assertEqual(_brute(sheet, world.lengths), (sum(world.runs), world.assignment))

    def test_isolated_interior_tie_at_non_midpoint_changes_sku(self):
        # Only the final edge x varies. Near x=2 the incumbent length is
        # min(9+2x, 13). Its earlier rival has length 11+x, tying only at 2.
        # The endpoint and midpoint orders therefore all miss the long pipe.
        eps = Q(1, 10**50)
        fixed = (5, 4, 2, 2, 2, 5, 1, 1)
        sheet = RoutingSheet(
            points=((0, 0), (1, 0), (0, 1), (1, 1), (2, 1), (0, 2), (2, 2)),
            edges=((0, 1), (1, 4), (2, 3), (3, 4), (5, 6), (0, 2), (2, 5), (4, 6), (1, 3)),
            intervals=tuple((v, v) for v in fixed) + ((2 - eps, 2 + 2 * eps),),
            risers=(5, 0, 1), fixtures=(3, 4, 6),
            tiers=((7, "short"), (10, "long")), rates={"short": 10, "long": 15},
        )
        for offset in (-eps, -eps / 2, eps / 2, 2 * eps):
            self.assertEqual(_brute(sheet, (*fixed, 2 + offset)), (13 + min(0, 2 * offset), (2, 0, 1)))
        self.assertEqual(_brute(sheet, (*fixed, 2)), (13, (1, 2, 0)))
        result = certify_routing(sheet)
        self.assertEqual(result.verdict, "HOLD_AMBIGUOUS")
        self.assertEqual(result.extremes[0].key(), result.extremes[1].key())
        a, b = result.witness
        verify_world(sheet, a)
        verify_world(sheet, b)
        self.assertEqual(a.key(), ((2, 0, 1), {"short": 3}, 30))
        self.assertEqual(b.lengths, (*fixed, 2))
        self.assertEqual(b.key(), ((1, 2, 0), {"short": 2, "long": 1}, 35))

        # Reindex fixtures so the incumbent wins the isolated tie as well.
        stable = replace(sheet, fixtures=(6, 3, 4))
        release = certify_routing(stable)
        self.assertEqual(release.verdict, "RELEASE")
        self.assertEqual(release.order.key(), ((0, 1, 2), {"short": 3}, 30))
        for world in release.extremes:
            verify_world(stable, world)

    def test_bridge_costs_cancel_in_every_lexicographic_optimum(self):
        # Every matching pays the same edge multiplicities on this line.
        sheet = RoutingSheet(
            points=tuple((i, 0) for i in range(16)), edges=tuple((i, i+1) for i in range(15)),
            intervals=((1, 20),)*15, risers=(0, 1), fixtures=(14, 15),
            tiers=((500, "pipe"),), rates={"pipe": 5},
        )
        result = certify_routing(sheet)
        self.assertEqual(result.verdict, "RELEASE")
        self.assertEqual(result.order.assignment, (0, 1))
        for w in result.extremes:
            verify_world(sheet, w)

    def test_tier_includes_endpoint_and_half_cent_rounds_up(self):
        eps = Q(1, 2**320)
        sheet = RoutingSheet(
            points=((0, 0), (1, 0)), edges=((0, 1),), intervals=((6 - eps, 6),),
            risers=(0,), fixtures=(1,), tiers=((6, "short"), (7, "long")),
            rates={"short": 5, "long": 5},
        )
        release = certify_routing(sheet)
        self.assertEqual(release.verdict, "RELEASE")
        self.assertEqual(release.order.bom, {"short": 1})
        sku = certify_routing(replace(sheet, intervals=((6, 6 + eps),)))
        self.assertEqual(sku.verdict, "HOLD_AMBIGUOUS")
        self.assertEqual([w.bom for w in sku.witness], [{"short": 1}, {"long": 1}])
        money = certify_routing(replace(sheet, rates={**sheet.rates, "lf": 1}))
        self.assertEqual(money.verdict, "HOLD_AMBIGUOUS")
        self.assertEqual([w.total_cents for w in money.witness], [5, 6])

    def test_replay_rejects_corruption_and_noncanonical_optimum(self):
        sheet = replace(_square(), intervals=((1, 1),) * 4)
        world = certify_routing(sheet).order
        verify_world(sheet, world)
        self.assertEqual(world.assignment, (0, 1))
        costs = ((1, 1), (1, 1))
        # Both permutations are optimal, only one conforms to the sheet tie rule.
        self.assertEqual(verify_kantorovich(costs, (1, 0), world.supply, world.demand), 2)
        eps = Q(1, 10**80)
        for change in (
            {"assignment": (1, 0)}, {"assignment": (0, 0)}, {"assignment": (False, 1)},
            {"supply": (1 + eps, 1 - eps)}, {"supply": (1 - eps, 1)}, {"demand": (0.0, 0)},
            {"lengths": (1 + eps, 1, 1, 1)}, {"runs": (1 + eps, 1 - eps)},
            {"total_cents": 6.0}, {"bom": {"pipe": 2.0}}, {"bom": {"pipe": 1}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_world(sheet, replace(world, **change))
        with self.assertRaises(ValueError):
            verify_kantorovich(((1, 1), (1, 1.0)), (0, 1), (1, 1), (0, 0))

    def test_invalid_sheets_cannot_issue_orders(self):
        sheet = _square()
        for change in (
            {"risers": None}, {"intervals": (None,) * 4}, {"tiers": (None,)},
            {"complete": False}, {"fixtures": (0,)}, {"risers": (0, True)}, {"fixtures": (1, 4)},
            {"intervals": ((1, 2),)}, {"intervals": ((0, 1),) * 4}, {"intervals": ((3, 2),) * 4},
            {"intervals": ((1.0, 2),) * 4}, {"edges": ((0, 2), (1, 3), (0, 1), (2, 3))},
            {"rates": {"pipe": -1}}, {"rates": {"pipe": True}}, {"rates": {}},
            {"tiers": ((1, "pipe"),)}, {"tiers": ((2, "pipe"), (10, "pipe"))},
            {"tiers": ((10, "lf"),), "rates": {"lf": 1}},
        ):
            with self.subTest(change=change):
                result = certify_routing(replace(sheet, **change))
                self.assertEqual(result.verdict, "HOLD_UNKNOWN")
                self.assertTrue(result.reason)
                self.assertIsNone(result.order)
