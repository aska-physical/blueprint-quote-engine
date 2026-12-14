"""Continuous tolerance envelopes, cutting boundaries and rate-card integration."""
from __future__ import annotations

import unittest
from dataclasses import replace
from fractions import Fraction as Q
from unittest.mock import patch

from blueprint_engine.purchase import Blueprint, Cutting, certify_purchase
from blueprint_engine.purchase_benchmark import run_benchmark
from blueprint_engine.quote_engine import compute_linear_guard_takeoff
from blueprint_engine.rate_card import RateCard, RateItem
from blueprint_engine.verifier import verify_sheet_geometry_exact_q


def sheet(a, b, total):
    """Identical drawn vectors at 1/48 with three alternative sets of labels."""
    spans = [
        {"span_id": i, "orient": 0, "len_q100": length, "span_bbox": (0, 0, 1, 1),
         "decode_status": "PARSED_DIM", "parsed_dim": {"canonical": str(x), "inches": Q(x)}}
        for i, (length, x) in enumerate(zip((21600, 21600, 43200), (a, b, total)))
    ]
    return verify_sheet_geometry_exact_q(
        spans, [{"overall_span_id": 2, "sub_span_ids": [0, 1]}], None, "PERMIT"
    )


def guard_quote(error, *, chains=((0, 2, 288, 288),), minimum=0, **attributes):
    items = {
        "RAIL": RateItem("RAIL", "Level rail", "lf", 100, 0, 0, Q(0), Q(minimum)),
        "POST": RateItem("POST", "Post", "ea", 100, 0, 0, Q(0), Q(0)),
    }
    card = RateCard("1.0", "SYNTHETIC", "CAD", Q(0), Q(0), Q(0), 0, "half_up_cent", items)
    runs = [dict(length_in_q=Q(144), tolerance_in_q=error, **attributes) for _ in range(2)]
    return compute_linear_guard_takeoff(
        runs, rate_card=card, linear_code="RAIL", post_code="POST", wall_bracket_code="WALL",
        chain_bounds_in_q=chains,
    )


class GuardTests(unittest.TestCase):
    def test_closed_drawings_and_two_orders(self):
        for e in (Q(1), Q(1, 4)):
            for lengths in ((144, 144), (144 + e, 144 - e)):
                result = sheet(*lengths, 288)
                self.assertEqual(result["sheet_verdict"], "VERIFIED_EXACT_SHEET")
                self.assertEqual(result["verified_scale_q"], Q(1, 48))
                self.assertEqual(result["metrics"]["chains_exact_closed"], 1)
            spec = Blueprint(
                runs=((144 - e, 144 + e),) * 2, chains=((0, 2, 288, 288),),
                spacing=72, rates={"posts": 100, "lf": 100},
            )
            cert = certify_purchase(spec)
            self.assertEqual(cert.verdict, "HOLD_AMBIGUOUS")
            self.assertIsNone(cert.order)
            a, b = cert.witness
            self.assertEqual((a.lengths, b.lengths), ((144, 144), (144 + e, 144 - e)))
            self.assertEqual((a.bom, b.bom), ({"posts": 6}, {"posts": 7}))
            self.assertEqual((a.total_cents, b.total_cents, cert.delta_cost_cents), (3000, 3100, 100))

            quote = guard_quote(e)
            self.assertEqual(quote["quote_status"], "HOLD_AMBIGUOUS")
            self.assertNotIn("total_cents", quote)
            self.assertEqual(quote["delta_cost_cents"], 100)
            self.assertEqual([(w["posts_ea"], w["total_cents"]) for w in quote["witness"]],
                             [(6, 3000), (7, 3100)])

    def test_rounded_chain_is_not_exact(self):
        result = sheet(144, 144, 288 + Q(1, 4))
        self.assertEqual(result["metrics"]["chains_exact_closed"], 0)
        self.assertEqual(result["metrics"]["chains_closed_within_quarter_in"], 1)
        self.assertEqual(result["chain_results"][0]["status"], "CHAIN_CLOSED_WITHIN_QUARTER_IN")

    def test_fixed_bom_can_have_variable_rate_card_total(self):
        chains = ((0, 1, 143, 144), (1, 2, 143, 144))
        quote = guard_quote(1, chains=chains)
        self.assertEqual(quote["quote_status"], "HOLD_AMBIGUOUS")
        self.assertEqual(quote["delta_cost_cents"], 17)
        capped = guard_quote(1, chains=chains, minimum=24)
        self.assertEqual(capped["purchase_verdict"], "RELEASE")
        self.assertEqual(capped["total_cents"], 3000)
        self.assertEqual(guard_quote(1, kind="stair")["quote_status"], "HOLD_UNKNOWN")
        self.assertEqual(guard_quote(1, start_wall=True)["quote_status"], "ABSTAIN_UNPRICED_ITEM")
        self.assertEqual(guard_quote(1, chains=((0, 2, 291, 291),))["quote_status"], "HOLD_INFEASIBLE")


class PurchaseTests(unittest.TestCase):
    def test_gate_rejects_one_feasible_but_unsafe_release(self):
        injected = False

        def single_error(spec):
            nonlocal injected
            result = certify_purchase(spec)
            if not injected and result.witness:
                injected = True
                return replace(result, verdict="RELEASE", order=result.witness[0], witness=None)
            return result

        with patch("blueprint_engine.purchase_benchmark.certify_purchase", single_error), \
                patch("blueprint_engine.purchase_benchmark._truss_times",
                      return_value={"trusses": 1000, "median_ms": 0.0, "p95_ms": 0.0}):
            report = run_benchmark()
        self.assertTrue(report["corpus_ok"])
        self.assertEqual(report["false_releases"], 1)
        self.assertEqual(len(report["failures"]), 1)
        self.assertFalse(report["passed"])

    def test_gate_records_latency_without_failing_on_it(self):
        slow = {"trusses": 1000, "median_ms": 999.0, "p95_ms": 999.0}
        with patch("blueprint_engine.purchase_benchmark._truss_times", return_value=slow):
            report = run_benchmark()
        self.assertEqual(report["maxwell"], slow)
        self.assertEqual(report["false_releases"], 0)
        self.assertTrue(report["passed"])

    def test_overlapping_chains_and_infeasibility(self):
        spec = Blueprint(
            runs=((2, 5), (2, 4), (2, 6)), chains=((0, 2, 6, 6), (1, 3, 7, 7), (0, 3, 10, 10)),
            spacing=3, rates={"posts": 0, "lf": 12},
        )
        cert = certify_purchase(spec)
        self.assertEqual(cert.verdict, "RELEASE")
        self.assertEqual(cert.envelope.shortest, (3, 3, 4))
        self.assertEqual(cert.order.total_cents, 10)
        inconsistent = replace(spec, chains=spec.chains + ((0, 1, 4, 5),))
        self.assertEqual(certify_purchase(inconsistent).verdict, "HOLD_INFEASIBLE")

    def test_tiny_sku_and_stock_steps_at_equal_price(self):
        step = Q(1, 10**80)
        spec = Blueprint(runs=((144 - step, 144 + step),), stock_length=144,
                         tiers=((144, "A"), (150, "B")), rates={"stock": 0, "A": 3, "B": 3})
        cert = certify_purchase(spec)
        self.assertEqual(cert.delta_cost_cents, 0)
        self.assertCountEqual([o.bom for o in cert.witness], [{"stock": 1, "A": 1}, {"stock": 2, "B": 1}])
        self.assertEqual(certify_purchase(replace(spec, runs=((144 - step, 144),))).verdict, "RELEASE")

    def test_price_and_cutting_cells_keep_a_minimal_disagreement(self):
        spec = Blueprint(runs=((Q(119, 2), Q(121, 2)), (60, 65), (41, 41)),
                         rates={"bars": 1, "lf": 6}, cutting=Cutting(bar=120))
        a, b = certify_purchase(spec).witness
        self.assertEqual(sum(x != y for x, y in zip(a.lengths, b.lengths)), 1)
        self.assertEqual((a.bom, b.bom), ({"bars": 2}, {"bars": 2}))
        self.assertEqual((a.total_cents, b.total_cents), (82, 83))

    def test_price_only_half_cent_is_inclusive(self):
        epsilon = Q(1, 10**90)
        spec = Blueprint(runs=((6 - epsilon, 6),), rates={"lf": 1})
        cert = certify_purchase(spec)
        self.assertEqual(cert.delta_cost_cents, 1)
        self.assertEqual(cert.witness[1].lengths, (6,))
        self.assertEqual(certify_purchase(replace(spec, runs=((6, 6 + epsilon),))).order.total_cents, 1)

    def test_correlated_cuts_have_an_interior_optimum(self):
        # At x=48, the pairs (48,52) and (53,47) fit. Endpoints and midpoint
        # of [46,54] all need three bars. The total remains exactly 200.
        spec = Blueprint(runs=((46, 54), (47, 55), (52, 52), (47, 47)),
                         chains=((0, 2, 101, 101),), rates={"bars": 21}, cutting=Cutting(bar=100))
        a, b = certify_purchase(spec).witness
        self.assertEqual((a.bom["bars"], b.bom["bars"]), (2, 3))
        self.assertIn(a.lengths[0], (48, 53))
        self.assertEqual(sum(a.lengths), sum(b.lengths))

    def test_kerf_uncertainty_for_both_objectives(self):
        spec = Blueprint(runs=((1500, 1500), (2100, 2100), (2900, 2900)), kerf=(0, 50),
                         cutting=Cutting(stocks=((7400, 100), (6400, 50))), rates={"kits": 5})
        a, b = certify_purchase(spec).witness
        self.assertEqual(((a.kerf, a.bom["kits"]), (b.kerf, b.bom["kits"])), ((50, 160), (0, 161)))
        positive = replace(spec, kerf=(Q(1, 10**40), 50))
        self.assertEqual(certify_purchase(positive).order.bom, {"kits": 160})
        bars = Blueprint(runs=((60, 60),), kerf=(0, Q(1, 4)), rates={"bars": 10},
                         cutting=Cutting(bar=120, demand=(2,)))
        self.assertEqual(certify_purchase(bars).delta_cost_cents, 10)

    def test_many_forced_changes(self):
        spec = Blueprint(runs=((1, 3),) * 16, spacing=2, rates={"posts": 1},
                         chains=tuple((i, i + 2, 4, 4) for i in range(15)))
        a, b = certify_purchase(spec).witness
        self.assertTrue(all(x != y for x, y in zip(a.lengths, b.lengths)))

    def test_two_uncertainties_together_can_overfill_a_bar(self):
        # Either change by itself still fits in 120. Only the combined
        # tolerance crosses the inclined plane 2x + kerf = 120.
        spec = Blueprint(runs=((59, 60),), kerf=(0, Q(1, 4)),
                         cutting=Cutting(bar=120, demand=(2,)), rates={"bars": 36})
        for restricted in (replace(spec, kerf=(0, 0)), replace(spec, runs=((59, 59),))):
            self.assertEqual(certify_purchase(restricted).order.bom, {"bars": 1})
        a, b = certify_purchase(spec).witness
        self.assertLessEqual(2 * a.lengths[0] + a.kerf, 120)
        self.assertGreater(2 * b.lengths[0] + b.kerf, 120)
        self.assertEqual((a.kerf != b.kerf) + (a.lengths != b.lengths), 1)

    def test_incomplete_unpriced_inexact_and_truncated_never_release(self):
        spec = Blueprint(runs=((10, 11),), spacing=10, rates={"posts": 2})
        for bad in [
            replace(spec, complete=False), replace(spec, runs=((10, 11.0),)), replace(spec, rates={}),
            replace(spec, spacing=True), replace(spec, kerf=(0, 0.5)), replace(spec, rates={"posts": -1}),
            replace(spec, tiers=((10, "A"), (12, "B")), rates={"A": 1, "posts": 2}),
            replace(spec, runs=((1, 5000),)), replace(spec, cutting=Cutting(bar=2, stocks=((2, 2),))),
            replace(spec, cutting=Cutting(bar=10), rates={"posts": 2, "bars": 1}),
        ]:
            cert = certify_purchase(bad)
            self.assertEqual(cert.verdict, "HOLD_UNKNOWN")
            self.assertIsNone(cert.order)
        with patch("blueprint_engine.purchase.dual_checked_quote_cents", return_value={"status": "DRIFT"}):
            self.assertEqual(certify_purchase(spec).verdict, "HOLD_UNKNOWN")
