"""Tests for strict exact-arithmetic rate cards and fail-closed quote generation."""
from __future__ import annotations

import json
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from blueprint_engine.quote_engine import compute_linear_guard_takeoff, compute_verified_quote
from blueprint_engine.rate_card import load_rate_card

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_JSON = ROOT / "schemas" / "rate_card.example.json"
EXAMPLE_CSV = ROOT / "schemas" / "rate_card.example.csv"


class TestRateCardAndQuoteEngine(unittest.TestCase):
    def test_load_synthetic_json_and_csv_rate_cards_match(self) -> None:
        rc_json = load_rate_card(EXAMPLE_JSON)
        rc_csv = load_rate_card(EXAMPLE_CSV)
        self.assertEqual(rc_json.source, "SYNTHETIC_EXAMPLE_DO_NOT_BID")
        self.assertEqual(set(rc_json.items.keys()), set(rc_csv.items.keys()))
        for code, item_j in rc_json.items.items():
            item_c = rc_csv.items[code]
            self.assertEqual(item_j.unit, item_c.unit)
            self.assertEqual(item_j.unit_rate_cents, item_c.unit_rate_cents)
            self.assertEqual(item_j.waste_factor, item_c.waste_factor)
            self.assertEqual(item_j.min_billable_qty, item_c.min_billable_qty)

    def test_rate_card_rejects_floats_and_invalid_entries(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad_float.json"
            p.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "source": "TEST",
                        "currency": "CAD",
                        "tax_rate": 0.13,  # float disallowed!
                        "items": [
                            {
                                "code": "ITEM_A",
                                "description": "Test",
                                "unit": "m",
                                "material_cents": 100,
                                "labour_cents": 0,
                                "equipment_cents": 0,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_rate_card(p)

            p_neg = Path(td) / "bad_neg.json"
            p_neg.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "source": "TEST",
                        "currency": "CAD",
                        "tax_rate": "0.13",
                        "items": [
                            {
                                "code": "ITEM_A",
                                "description": "Test",
                                "unit": "m",
                                "material_cents": -10,
                                "labour_cents": 0,
                                "equipment_cents": 0,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_rate_card(p_neg)

    def test_compute_verified_quote_exact_math_and_abstentions(self) -> None:
        rc = load_rate_card(EXAMPLE_JSON)
        quote = compute_verified_quote(
            [
                {"code": "CONC_SLAB_M3", "qty_q": Fraction(12, 1), "unit": "m3"},
                {"code": "REBAR_DEFORMED_KG", "qty_q": Fraction(450, 1), "unit": "kg"},
            ],
            rc,
        )
        self.assertEqual(quote["quote_status"], "VERIFIED_EXACT_QUOTE")
        # Direct: 12 * 1.05 * 33000 = 415800; 450 * 1.07 * 440 = 211860; mobilization = 45000 -> 672660 cents
        self.assertEqual(quote["direct_cost_cents"], 672660)
        # Overhead 10%: 67266; Profit 8% on (672660 + 67266 = 739926) = 59194.08 -> 59194
        self.assertEqual(quote["overhead_cents"], 67266)
        self.assertEqual(quote["profit_cents"], 59194)
        self.assertEqual(quote["pre_tax_subtotal_cents"], 799120)
        # Tax 13% on 799120 = 103885.6 -> 103886; total = 903006
        self.assertEqual(quote["tax_cents"], 103886)
        self.assertEqual(quote["total_cents"], 903006)

        # Abstention checks
        self.assertEqual(
            compute_verified_quote([{"code": "UNKNOWN_SKU", "qty_q": Fraction(1)}], rc)["quote_status"],
            "ABSTAIN_UNPRICED_ITEM",
        )
        self.assertEqual(
            compute_verified_quote([{"code": "CONC_SLAB_M3", "qty_q": Fraction(1), "unit": "lf"}], rc)["quote_status"],
            "ABSTAIN_UNIT_MISMATCH",
        )
        self.assertEqual(
            compute_verified_quote([{"code": "CONC_SLAB_M3", "qty_q": Fraction(0)}], rc)["quote_status"],
            "ABSTAIN_INVALID_QUANTITY",
        )
        self.assertEqual(
            compute_verified_quote(
                [{"code": "CONC_SLAB_M3", "qty_q": Fraction(2)}], rc, spec_ambiguous=True
            )["quote_status"],
            "ABSTAIN_SPEC_AMBIGUOUS",
        )

    def test_linear_guard_takeoff_and_quote(self) -> None:
        rc = load_rate_card(EXAMPLE_JSON)
        runs = [
            {"length_in_q": Fraction(150, 1), "kind": "level", "start_wall": True, "end_wall": False},
            {"length_in_q": Fraction(96, 1), "kind": "level", "start_wall": False, "end_wall": True, "shared_corner_deduct": 1},
            {"length_in_q": Fraction(60, 1), "kind": "stair", "start_wall": False, "end_wall": False},
        ]
        res = compute_linear_guard_takeoff(
            runs,
            linear_code="EXT_GUARD_PICKET_LF",
            post_code="GUARD_POST_EA",
            wall_bracket_code="WALL_BRACKET_EA",
            stair_code="EXT_GUARD_STAIR_LF",
            rate_card=rc,
        )
        self.assertEqual(res["quote_status"], "VERIFIED_EXACT_QUOTE")
        dq = res["derived_quantities"]
        self.assertEqual(dq["level_lf_q"], "41/2")
        self.assertEqual(dq["stair_lf_q"], "5")
        self.assertEqual(dq["wall_brackets_ea"], 2)
        # Run 1: 1 end post + ceil(150/72)-1=2 intermediate = 3; Run 2: 1 end + ceil(96/72)-1=1 intermediate = 2;
        # Run 3: 2 end + 0 intermediate = 2; minus 1 shared corner = 6 posts.
        self.assertEqual(dq["posts_ea"], 6)


if __name__ == "__main__":
    unittest.main()
