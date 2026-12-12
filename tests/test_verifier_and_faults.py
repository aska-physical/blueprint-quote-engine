"""Unit and adversarial MUST_ABSTAIN fault tests for exact-Q geometry & quote verifiers."""
from __future__ import annotations

import unittest
from fractions import Fraction

from blueprint_engine.parsers import parse_dimension_exact_q, parse_scale_exact_q
from blueprint_engine.verifier import (
    audit_dual_quote_checkers,
    dual_checked_quote_cents,
    quote_checker_direct_q,
    quote_checker_lcm_int,
    verify_orthogonal_loop_via_cad_planar,
    verify_sheet_geometry_exact_q,
)


def _make_span(
    span_id: str,
    orient: int,
    stated_str: str,
    scale_q: Fraction = Fraction(1, 48),
    len_override_pt: Fraction | None = None,
    decode_status: str = "PARSED_DIM",
    min_conf: float = 0.96,
) -> dict:
    parsed = parse_dimension_exact_q(stated_str)
    if parsed is None:
        raise ValueError(f"bad test dimension string: {stated_str}")
    if len_override_pt is None:
        len_pt_q = parsed["inches"] * Fraction(72, 1) * scale_q
    else:
        len_pt_q = len_override_pt
    len_q100 = int(round(len_pt_q * 100))
    return {
        "span_id": span_id,
        "orient": orient,
        "len_q100": len_q100,
        "span_bbox": [0.0, 0.0, float(len_q100) / 100.0, 2.0],
        "label_bbox": [0.0, 2.0, 12.0, 8.0],
        "decoded_text": stated_str,
        "min_conf": min_conf,
        "parsed_dim": parsed,
        "decode_status": decode_status,
    }


class TestParsersAndExactQVerifier(unittest.TestCase):
    def test_parse_dimension_exact_q_imperial_and_metric(self) -> None:
        d1 = parse_dimension_exact_q("28'-0\"")
        self.assertIsNotNone(d1)
        self.assertEqual(d1["inches"], Fraction(336, 1))

        d2 = parse_dimension_exact_q("12'-6 1/2\"")
        self.assertIsNotNone(d2)
        self.assertEqual(d2["inches"], Fraction(301, 2))

        d3 = parse_dimension_exact_q("7-3/4\"")
        self.assertIsNotNone(d3)
        self.assertEqual(d3["inches"], Fraction(31, 4))

        d4 = parse_dimension_exact_q("2540 mm")
        self.assertIsNotNone(d4)
        self.assertEqual(d4["inches"], Fraction(100, 1))

        self.assertIsNone(parse_dimension_exact_q("12'-15\""))
        self.assertIsNone(parse_dimension_exact_q("0'-0\""))
        self.assertIsNone(parse_dimension_exact_q("12'-3 5/7\""))

    def test_parse_scale_rejects_unreduced_ocr_corruption(self) -> None:
        s_ok = parse_scale_exact_q('SCALE: 1/4"=1\'-0"')
        self.assertIsNotNone(s_ok)
        self.assertEqual(s_ok["status"], "VALID_SCALE")
        self.assertEqual(s_ok["scale_q"], Fraction(1, 48))

        s_metric = parse_scale_exact_q("SCALE 1:50")
        self.assertIsNotNone(s_metric)
        self.assertEqual(s_metric["scale_q"], Fraction(1, 50))

        s_nts = parse_scale_exact_q("DETAIL A - N.T.S.")
        self.assertIsNotNone(s_nts)
        self.assertEqual(s_nts["status"], "NTS")

        # OCR dropped '1' in '3/16' -> '3/6' must NOT reduce to 1/2"!
        self.assertIsNone(parse_scale_exact_q('SCALE: 3/6"=1\'-0"'))

    def test_clean_sheet_and_exact_chain_closure(self) -> None:
        spans = [
            _make_span("DH0", 0, "30'-0\""),
            _make_span("DH1", 0, "12'-6\""),
            _make_span("DH2", 0, "17'-6\""),
            _make_span("DV0", 90, "24'-0\""),
            _make_span("DV1", 90, "10'-0\""),
            _make_span("DV2", 90, "14'-0\""),
        ]
        hierarchies = [
            {"orient": 0, "overall_span_id": "DH0", "sub_span_ids": ["DH1", "DH2"]},
            {"orient": 90, "overall_span_id": "DV0", "sub_span_ids": ["DV1", "DV2"]},
        ]
        tb = parse_scale_exact_q('1/4"=1\'-0"')
        ver = verify_sheet_geometry_exact_q(spans, hierarchies, tb, "DIMENSIONED_WORKING_DRAWING")
        self.assertEqual(ver["sheet_verdict"], "VERIFIED_EXACT_SHEET")
        self.assertEqual(ver["scale_source"], "DUAL_VERIFIED_TITLE_AND_VECTOR")
        self.assertEqual(ver["verified_scale_q"], Fraction(1, 48))
        self.assertEqual(ver["metrics"]["verified_exact"], 6)
        self.assertEqual(ver["metrics"]["chains_exact_closed"], 2)
        self.assertEqual(ver["metrics"]["chains_mismatch"], 0)

    def test_tier2_triangle_inequality_blocks_integer_inch_misread(self) -> None:
        scale_q = Fraction(1, 48)
        true_pt = Fraction(120, 1) * Fraction(72, 1) * scale_q  # 10'-0" true vector length
        spans = [
            _make_span("DH0", 0, "20'-0\""),
            _make_span("DH1", 0, "15'-0\""),
            _make_span("DV0", 90, "18'-0\""),
            # Exact Tier-2 span (residual 0.00" <= 0.35") -> VERIFIED_EXACT
            _make_span("DH2", 0, "10'-0\"", len_override_pt=true_pt, decode_status="PARSED_DIM_TIER2", min_conf=0.55),
            # 1-inch misread Tier-2 span (residual 1.00" > 0.35") -> ABSTAIN_LOW_CONF
            _make_span("DH3", 0, "10'-1\"", len_override_pt=true_pt, decode_status="PARSED_DIM_TIER2", min_conf=0.55),
        ]
        tb = parse_scale_exact_q('1/4"=1\'-0"')
        ver = verify_sheet_geometry_exact_q(spans, [], tb, "DIMENSIONED_WORKING_DRAWING")
        by_id = {r["span_id"]: r for r in ver["span_results"]}
        self.assertEqual(by_id["DH2"]["status"], "VERIFIED_EXACT")
        self.assertEqual(by_id["DH3"]["status"], "ABSTAIN_LOW_CONF")

    def test_dual_quote_checkers_parity_and_ast_audit(self) -> None:
        audit = audit_dual_quote_checkers()
        self.assertEqual(audit["checker_a_findings"], [])
        self.assertEqual(audit["checker_b_findings"], [])
        self.assertTrue(audit["alpha_distinct"])

        test_cases = [
            [(Fraction(125, 12), 7800), (Fraction(4, 1), 9500), (Fraction(2, 1), 2800)],
            [(Fraction(1, 3), 1000), (Fraction(2, 7), 4321), (Fraction(19, 16), 8899)],
            [(Fraction(0, 1), 5000), (Fraction(100, 1), 0)],
            [(Fraction(301, 24), 13500), (Fraction(7, 8), 9200)],
        ]
        for items in test_cases:
            for tax_num, tax_den in ((0, 1), (5, 100), (13, 100), (14975, 100000)):
                res = dual_checked_quote_cents(items, tax_num=tax_num, tax_den=tax_den)
                self.assertEqual(res["status"], "DUAL_VERIFIED_EXACT")
                a = quote_checker_direct_q(items, tax_num=tax_num, tax_den=tax_den)
                b = quote_checker_lcm_int(items, tax_num=tax_num, tax_den=tax_den)
                self.assertEqual(a, b)

    def test_adversarial_must_abstain_faults(self) -> None:
        tb_quarter = parse_scale_exact_q('1/4"=1\'-0"')
        tb_eighth = parse_scale_exact_q('1/8"=1\'-0"')
        tb_nts = parse_scale_exact_q("NOT TO SCALE")

        # F01: Manual +12" dimension text override (vector says 10'-0", text says 11'-0")
        true_10ft_pt = Fraction(120, 1) * Fraction(72, 1) * Fraction(1, 48)
        f01_spans = [
            _make_span("DH0", 0, "20'-0\""),
            _make_span("DH1", 0, "14'-0\""),
            _make_span("DH_BAD", 0, "11'-0\"", len_override_pt=true_10ft_pt),
        ]
        v01 = verify_sheet_geometry_exact_q(f01_spans, [], tb_quarter, "DIMENSIONED_WORKING_DRAWING")
        by01 = {r["span_id"]: r for r in v01["span_results"]}
        self.assertEqual(by01["DH_BAD"]["status"], "ABSTAIN_DIM_GEOM_MISMATCH")
        self.assertEqual(v01["sheet_verdict"], "VERIFIED_SHEET_WITH_FLAGGED_EXCEPTIONS")

        # F02: Single-digit corruption (8'-0" misread as 3'-0")
        true_8ft_pt = Fraction(96, 1) * Fraction(72, 1) * Fraction(1, 48)
        f02_spans = [
            _make_span("DH0", 0, "20'-0\""),
            _make_span("DH1", 0, "12'-0\""),
            _make_span("DH_CORRUPT", 0, "3'-0\"", len_override_pt=true_8ft_pt),
        ]
        v02 = verify_sheet_geometry_exact_q(f02_spans, [], tb_quarter, "DIMENSIONED_WORKING_DRAWING")
        self.assertEqual({r["span_id"]: r["status"] for r in v02["span_results"]}["DH_CORRUPT"], "ABSTAIN_DIM_GEOM_MISMATCH")

        # F03: Half-scale title-vs-vector conflict (title says 1/8", vectors are 1/4")
        f03_spans = [
            _make_span("DH0", 0, "20'-0\"", scale_q=Fraction(1, 48)),
            _make_span("DH1", 0, "15'-0\"", scale_q=Fraction(1, 48)),
            _make_span("DV0", 90, "18'-0\"", scale_q=Fraction(1, 48)),
        ]
        v03 = verify_sheet_geometry_exact_q(f03_spans, [], tb_eighth, "DIMENSIONED_WORKING_DRAWING")
        self.assertEqual(v03["sheet_verdict"], "ABSTAIN_SCALE_CONFLICT")

        # F04: Anisotropic XY distortion (H is 1/4", V is 1/8")
        f04_spans = [
            _make_span("DH0", 0, "20'-0\"", scale_q=Fraction(1, 48)),
            _make_span("DH1", 0, "12'-0\"", scale_q=Fraction(1, 48)),
            _make_span("DH2", 0, "8'-0\"", scale_q=Fraction(1, 48)),
            _make_span("DV0", 90, "20'-0\"", scale_q=Fraction(1, 96)),
            _make_span("DV1", 90, "12'-0\"", scale_q=Fraction(1, 96)),
            _make_span("DV2", 90, "8'-0\"", scale_q=Fraction(1, 96)),
        ]
        v04 = verify_sheet_geometry_exact_q(f04_spans, [], tb_quarter, "DIMENSIONED_WORKING_DRAWING")
        self.assertEqual(v04["sheet_verdict"], "ABSTAIN_ANISOTROPIC_SCALE")

        # F05: NTS sheet must abstain immediately
        v05 = verify_sheet_geometry_exact_q(f03_spans, [], tb_nts, "DIMENSIONED_WORKING_DRAWING")
        self.assertEqual(v05["sheet_verdict"], "ABSTAIN_NTS")

        # F06: Broken chain-sum closure (overall 30'-0" != 12'-0" + 17'-0")
        f06_spans = [
            _make_span("DH0", 0, "30'-0\""),
            _make_span("DH1", 0, "12'-0\""),
            _make_span("DH2", 0, "17'-0\""),
        ]
        v06 = verify_sheet_geometry_exact_q(
            f06_spans,
            [{"orient": 0, "overall_span_id": "DH0", "sub_span_ids": ["DH1", "DH2"]}],
            tb_quarter,
            "DIMENSIONED_WORKING_DRAWING",
        )
        self.assertEqual(v06["sheet_verdict"], "ABSTAIN_CHAIN_SUM_MISMATCH")

        # F07: Unscaled / marketing brochure plan abstains cleanly
        v07 = verify_sheet_geometry_exact_q([], [], tb_quarter, "MARKETING_OR_UNSCALED_PLAN")
        self.assertEqual(v07["sheet_verdict"], "ABSTAIN_NO_EXTERIOR_DIM_CHAINS")

        # F08: Insufficient verified dimensions abstains cleanly
        v08 = verify_sheet_geometry_exact_q([], [], None, "DIMENSIONED_WORKING_DRAWING")
        self.assertEqual(v08["sheet_verdict"], "ABSTAIN_UNVERIFIED_SCALE")

        # F09: Closed orthogonal planar loop passes; open loop fails closed
        closed = [
            (Fraction(0), Fraction(0), Fraction(240), Fraction(0)),
            (Fraction(240), Fraction(0), Fraction(240), Fraction(180)),
            (Fraction(240), Fraction(180), Fraction(0), Fraction(180)),
            (Fraction(0), Fraction(180), Fraction(0), Fraction(0)),
        ]
        ok_planar = verify_orthogonal_loop_via_cad_planar(closed)
        self.assertEqual(ok_planar["status"], "PLANAR_CHAMBER_VERIFIED")
        self.assertEqual(ok_planar["total_area_sqin_q"], Fraction(43200, 1))

        open_loop = closed[:-1]  # missing closing wall
        bad_planar = verify_orthogonal_loop_via_cad_planar(open_loop)
        self.assertEqual(bad_planar["status"], "ABSTAIN_PLANAR_NON_CLOSED")


if __name__ == "__main__":
    unittest.main()
