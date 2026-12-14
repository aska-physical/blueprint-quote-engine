"""Strict 20-mutation test suite proving every ambiguity guard and Kantorovich check has live bite.

Each mutation dynamically transforms the live source AST of the target module in memory
(zero disk edits!), reloads it in an isolated module namespace, and asserts (without bare
`assert`) that the corresponding hazard detector or invariant test catches the defect.
"""
from __future__ import annotations

import sys
import types
from fractions import Fraction
from pathlib import Path

_MOD_ROOT = Path(__file__).resolve().parents[1]
if str(_MOD_ROOT) not in sys.path:
    sys.path.insert(0, str(_MOD_ROOT))

from python.ambiguity_detector import evaluate_blueprint_exact  # noqa: E402
from python.exact_geometry import orient2d_q, shoelace_twice_area_q  # noqa: E402
from python.kantorovich import certify_kantorovich_1d_q  # noqa: E402
from python.run_benchmark import make_synthetic_rate_card  # noqa: E402
from python.schema import (  # noqa: E402
    BlueprintSheet,
    CurvedArcFillet,
    DimensionCallout,
    LabelAnnotation,
    PointQ,
    PolygonRegion,
    RateCardQ,
    RateItemQ,
    RigidRegistrationPair,
    ScaleBar,
    SegmentQ,
)


def _load_mutated_module(src_path: Path, old: str, new: str, mod_name: str, pkg_name: str) -> types.ModuleType:
    src = src_path.read_text(encoding="utf-8")
    if old not in src:
        raise RuntimeError(f"Mutation target snippet not found in {src_path.name}: {old!r}")
    mutated = src.replace(old, new, 1)
    mod = types.ModuleType(mod_name)
    mod.__package__ = pkg_name
    mod.__file__ = str(src_path)
    code = compile(mutated, str(src_path), "exec")
    sys.modules[mod_name] = mod
    try:
        exec(code, mod.__dict__)
    finally:
        sys.modules.pop(mod_name, None)
    return mod


def _rect(prefix: str, x0: Fraction, y0: Fraction, x1: Fraction, y1: Fraction) -> tuple[SegmentQ, ...]:
    p00, p10, p11, p01 = PointQ(x0, y0), PointQ(x1, y0), PointQ(x1, y1), PointQ(x0, y1)
    return (
        SegmentQ(f"{prefix}_0", p00, p10),
        SegmentQ(f"{prefix}_1", p10, p11),
        SegmentQ(f"{prefix}_2", p11, p01),
        SegmentQ(f"{prefix}_3", p01, p00),
    )


def _run_mutations() -> list[tuple[str, bool]]:
    py_dir = _MOD_ROOT / "python"
    det_path = py_dir / "ambiguity_detector.py"
    geo_path = py_dir / "exact_geometry.py"
    kant_path = py_dir / "kantorovich.py"

    rc = make_synthetic_rate_card("imperial_ft", "half_up_cent")
    sb = ScaleBar("SB", PointQ(0, -10), PointQ(10, -10), Fraction(10, 1), "ft")
    r1 = PolygonRegion("R1", "SLAB_CONC", "sqft", _rect("R1", Fraction(0), Fraction(0), Fraction(20), Fraction(10)), "slab")
    r2 = PolygonRegion("R2", "FINISH_TILE", "sqft", _rect("R2", Fraction(20), Fraction(0), Fraction(35), Fraction(10)), "slab")

    results: list[tuple[str, bool]] = []

    def _expect_killed(name: str, unmutated_catches: bool, mutated_catches: bool) -> None:
        if not unmutated_catches:
            raise RuntimeError(f"{name}: baseline unmutated code failed to catch target hazard")
        killed = not mutated_catches
        if not killed:
            raise RuntimeError(f"{name}: SURVIVED — mutation was NOT caught by test witness!")
        results.append((name, killed))

    # M01: Disable Class 1 callout-vs-scale tolerance guard
    s_m01 = BlueprintSheet(
        "M01", "imperial_ft", (sb,), (r1,),
        dimension_callouts=(DimensionCallout("D1", "R1_0", PointQ(0, 0), PointQ(20, 0), Fraction(25, 1), "ft"),),
    )
    m01_mod = _load_mutated_module(
        det_path,
        "if measured_sq < lo_len * lo_len or measured_sq > hi_len * hi_len:",
        "if False:",
        "mut_m01", "python",
    )
    _expect_killed(
        "M01_scale_callout_guard",
        "SCALE_DIM_CONFLICT" in evaluate_blueprint_exact(s_m01, rc).hazard_classes(),
        "SCALE_DIM_CONFLICT" in m01_mod.evaluate_blueprint_exact(s_m01, rc).hazard_classes(),
    )

    # M02: Disable Class 1 conflicting dual scale bars guard
    sb2 = ScaleBar("SB2", PointQ(0, -10), PointQ(10, -10), Fraction(15, 1), "ft")
    s_m02 = BlueprintSheet("M02", "imperial_ft", (sb, sb2), (r1,))
    m02_mod = _load_mutated_module(det_path, "elif bar_scale_sq != scale_sq_q:", "elif False:", "mut_m02", "python")
    _expect_killed(
        "M02_dual_scale_bar_conflict",
        "SCALE_DIM_CONFLICT" in evaluate_blueprint_exact(s_m02, rc).hazard_classes(),
        "SCALE_DIM_CONFLICT" in m02_mod.evaluate_blueprint_exact(s_m02, rc).hazard_classes(),
    )

    # M03: Disable Class 1 NTS hard stop
    s_m03 = BlueprintSheet("M03", "imperial_ft", (sb,), (r1,), not_to_scale=True)
    m03_mod = _load_mutated_module(det_path, "if sheet.not_to_scale:", "if False:", "mut_m03", "python")
    _expect_killed(
        "M03_nts_hard_stop",
        "SCALE_DIM_CONFLICT" in evaluate_blueprint_exact(s_m03, rc).hazard_classes(),
        "SCALE_DIM_CONFLICT" in m03_mod.evaluate_blueprint_exact(s_m03, rc).hazard_classes(),
    )

    # M04: Disable Class 1 3rd-anchor sheared registration check
    reg_shear = RigidRegistrationPair(
        "REG_S", PointQ(0, 0), PointQ(100, 0), PointQ(0, 0), PointQ(100, 0),
        Fraction(1), Fraction(0), Fraction(1), PointQ(0, 100), PointQ(5, 105), Fraction(1, 100),
    )
    s_m04 = BlueprintSheet("M04", "imperial_ft", (sb,), (r1,), registrations=(reg_shear,))
    m04_mod = _load_mutated_module(det_path, "elif not check3_ok:", "elif False:", "mut_m04", "python")
    _expect_killed(
        "M04_sheared_registration_check3",
        "SCALE_DIM_CONFLICT" in evaluate_blueprint_exact(s_m04, rc).hazard_classes(),
        "SCALE_DIM_CONFLICT" in m04_mod.evaluate_blueprint_exact(s_m04, rc).hazard_classes(),
    )

    # M05: Disable Class 2 segment-chain unclosed gap detector
    gap_segs = list(_rect("G", Fraction(0), Fraction(0), Fraction(20), Fraction(10)))
    gap_segs[3] = SegmentQ("G_3", PointQ(0, 10), PointQ(0, Fraction(1, 4000)))
    s_m05 = BlueprintSheet("M05", "imperial_ft", (sb,), (PolygonRegion("G", "SLAB_CONC", "sqft", tuple(gap_segs)),))
    m05_mod = _load_mutated_module(det_path, "if gaps:", "if False:", "mut_m05", "python")
    _expect_killed(
        "M05_unclosed_chain_gap",
        "WILKINSON_UNCLOSED_GAP" in evaluate_blueprint_exact(s_m05, rc).hazard_classes(),
        "WILKINSON_UNCLOSED_GAP" in m05_mod.evaluate_blueprint_exact(s_m05, rc).hazard_classes(),
    )

    # M06: Disable Class 2 Wilkinson near-collinear razor sliver guard
    p_sliv = PointQ(Fraction(10, 1), Fraction(1, 50000))
    sliv_poly = PolygonRegion(
        "SLIV", "SLAB_CONC", "sqft",
        (
            SegmentQ("S0a", PointQ(0, 0), p_sliv),
            SegmentQ("S0b", p_sliv, PointQ(20, 0)),
            SegmentQ("S1", PointQ(20, 0), PointQ(20, 10)),
            SegmentQ("S2", PointQ(20, 10), PointQ(0, 10)),
            SegmentQ("S3", PointQ(0, 10), PointQ(0, 0)),
        ),
    )
    s_m06 = BlueprintSheet("M06", "imperial_ft", (sb,), (sliv_poly,))
    m06_mod = _load_mutated_module(det_path, "if wilk_hit:", "if False:", "mut_m06", "python")
    _expect_killed(
        "M06_wilkinson_near_collinear_cliff",
        "WILKINSON_UNCLOSED_GAP" in evaluate_blueprint_exact(s_m06, rc).hazard_classes(),
        "WILKINSON_UNCLOSED_GAP" in m06_mod.evaluate_blueprint_exact(s_m06, rc).hazard_classes(),
    )

    # M07: Disable Class 2 vertex-to-edge near-touching pinch guard in exact_geometry
    pinch_poly = [
        PointQ(0, 0), PointQ(20, 0), PointQ(20, 10),
        PointQ(11, 10), PointQ(10, Fraction(1, 2000)), PointQ(9, 10), PointQ(0, 10),
    ]
    m07_geo = _load_mutated_module(geo_path, "if 0 < dsq <= pinch_tol_sq:", "if False:", "mut_m07", "python")
    from python.exact_geometry import wilkinson_polygon_proximity_q

    _expect_killed(
        "M07_wilkinson_vertex_edge_pinch",
        wilkinson_polygon_proximity_q(pinch_poly, Fraction(1, 1000), Fraction(1, 10000))[0],
        m07_geo.wilkinson_polygon_proximity_q(pinch_poly, Fraction(1, 1000), Fraction(1, 10000))[0],
    )

    # M08: Disable Class 2 inter-polygon microscopic gap guard
    r2_micro = PolygonRegion(
        "R2M", "FINISH_TILE", "sqft",
        _rect("R2M", Fraction(20, 1) + Fraction(1, 2000), Fraction(0), Fraction(35), Fraction(10)), "slab",
    )
    s_m08 = BlueprintSheet("M08", "imperial_ft", (sb,), (r1, r2_micro))
    m08_mod = _load_mutated_module(det_path, "if 0 < d2 <= pinch_tol_sq:", "if False:", "mut_m08", "python")
    _expect_killed(
        "M08_inter_polygon_micro_gap",
        "WILKINSON_UNCLOSED_GAP" in evaluate_blueprint_exact(s_m08, rc).hazard_classes(),
        "WILKINSON_UNCLOSED_GAP" in m08_mod.evaluate_blueprint_exact(s_m08, rc).hazard_classes(),
    )

    # M09: Disable Class 3 self-intersecting bowtie check (asymmetric bowtie has nonzero signed area!)
    bow = PolygonRegion(
        "BOW", "SLAB_CONC", "sqft",
        (
            SegmentQ("B0", PointQ(0, 0), PointQ(10, 10)),
            SegmentQ("B1", PointQ(10, 10), PointQ(10, 0)),
            SegmentQ("B2", PointQ(10, 0), PointQ(0, 4)),
            SegmentQ("B3", PointQ(0, 4), PointQ(0, 0)),
        ),
    )
    s_m09 = BlueprintSheet("M09", "imperial_ft", (sb,), (bow,))
    m09_mod = _load_mutated_module(det_path, "if self_int:", "if False:", "mut_m09", "python")
    _expect_killed(
        "M09_self_intersecting_polygon",
        "OVERLAPPING_TAKEOFF_REGION" in evaluate_blueprint_exact(s_m09, rc).hazard_classes(),
        "OVERLAPPING_TAKEOFF_REGION" in m09_mod.evaluate_blueprint_exact(s_m09, rc).hazard_classes(),
    )

    # M10: Disable Class 3 pairwise overlap check
    r2_ov = PolygonRegion("R2O", "SLAB_CONC", "sqft", _rect("R2O", Fraction(15), Fraction(0), Fraction(30), Fraction(10)), "slab")
    s_m10 = BlueprintSheet("M10", "imperial_ft", (sb,), (r1, r2_ov))
    m10_mod = _load_mutated_module(det_path, "if overlaps:", "if False:", "mut_m10", "python")
    _expect_killed(
        "M10_pairwise_region_overlap",
        "OVERLAPPING_TAKEOFF_REGION" in evaluate_blueprint_exact(s_m10, rc).hazard_classes(),
        "OVERLAPPING_TAKEOFF_REGION" in m10_mod.evaluate_blueprint_exact(s_m10, rc).hazard_classes(),
    )

    # M11: Disable Class 3 ear-centroid duplicate-polygon check in exact_geometry
    v1 = [PointQ(0, 0), PointQ(10, 0), PointQ(10, 10), PointQ(0, 10)]
    geo_orig = geo_path.read_text(encoding="utf-8")
    m11_geo_src = geo_orig.replace(
        "ear_a = polygon_ear_interior_point_q(verts_a)", "ear_a = None"
    ).replace(
        "ear_b = polygon_ear_interior_point_q(verts_b)", "ear_b = None"
    )
    if m11_geo_src == geo_orig:
        raise RuntimeError("M11 target not found")
    m11_mod = types.ModuleType("mut_m11_both")
    m11_mod.__package__ = "python"
    m11_mod.__file__ = str(geo_path)
    sys.modules["mut_m11_both"] = m11_mod
    try:
        exec(compile(m11_geo_src, str(geo_path), "exec"), m11_mod.__dict__)
    finally:
        sys.modules.pop("mut_m11_both", None)
    from python.exact_geometry import polygons_overlap_positive_area_q

    _expect_killed(
        "M11_ear_centroid_duplicate_slab",
        polygons_overlap_positive_area_q(v1, v1)[0],
        m11_mod.polygons_overlap_positive_area_q(v1, v1)[0],
    )

    # M12: Disable Class 4 equidistant label attachment margin guard
    lbl_eq = LabelAnnotation("L_EQ", PointQ(Fraction(20), Fraction(5)), "SLAB?", ("R1", "R2"))
    s_m12 = BlueprintSheet("M12", "imperial_ft", (sb,), (r1, r2), labels=(lbl_eq,))
    m12_mod = _load_mutated_module(
        det_path,
        "if distance_diff_within_margin_q(d1_sq, d2_sq, sheet.label_attach_margin):",
        "if False:",
        "mut_m12", "python",
    )
    _expect_killed(
        "M12_ambiguous_label_margin",
        "AMBIGUOUS_LABEL_ATTACHMENT" in evaluate_blueprint_exact(s_m12, rc).hazard_classes(),
        "AMBIGUOUS_LABEL_ATTACHMENT" in m12_mod.evaluate_blueprint_exact(s_m12, rc).hazard_classes(),
    )

    # M13: Disable Class 4 max-radius unattached label guard
    lbl_far = LabelAnnotation("L_FAR", PointQ(Fraction(500), Fraction(500)), "ORPHAN", ("R1",))
    s_m13 = BlueprintSheet("M13", "imperial_ft", (sb,), (r1,), labels=(lbl_far,))
    m13_mod = _load_mutated_module(
        det_path,
        "if not candidate_dists or candidate_dists[0][0] > max_rad_sq:",
        "if not candidate_dists:",
        "mut_m13", "python",
    )
    _expect_killed(
        "M13_unattached_orphan_label",
        "AMBIGUOUS_LABEL_ATTACHMENT" in evaluate_blueprint_exact(s_m13, rc).hazard_classes(),
        "AMBIGUOUS_LABEL_ATTACHMENT" in m13_mod.evaluate_blueprint_exact(s_m13, rc).hazard_classes(),
    )

    # M14: Mutate Class 5 UNPRICED_ELEMENT to silently ignore missing SKU ($0.00 fallback!)
    r_unp = PolygonRegion("R_UNP", "MISSING_SKU_X", "sqft", _rect("RU", Fraction(20), Fraction(0), Fraction(30), Fraction(10)), "slab")
    s_m14 = BlueprintSheet("M14", "imperial_ft", (sb,), (r1, r_unp))
    m14_mod = _load_mutated_module(
        det_path,
        "if not sku_code or sku_code not in rate_card.items:",
        "if not sku_code or sku_code not in rate_card.items:\n            return\n        if False:",
        "mut_m14", "python",
    )
    _expect_killed(
        "M14_unpriced_sku_silent_zero",
        "UNPRICED_ELEMENT" in evaluate_blueprint_exact(s_m14, rc).hazard_classes(),
        "UNPRICED_ELEMENT" in m14_mod.evaluate_blueprint_exact(s_m14, rc).hazard_classes(),
    )

    # M15: Disable Class 6 mixed imperial/metric unit compatibility check
    r_m2 = PolygonRegion("R_M2", "SLAB_CONC", "m2", _rect("RM", Fraction(0), Fraction(0), Fraction(10), Fraction(10)), "slab")
    s_m15 = BlueprintSheet("M15", "imperial_ft", (sb,), (r_m2,))
    m15_mod = _load_mutated_module(
        det_path,
        "if elem_unit != rate_item.unit or (unit_system_valid and not _unit_compatible_with_system(elem_unit, sheet.unit_system)):",
        "if False:",
        "mut_m15", "python",
    )
    _expect_killed(
        "M15_mixed_unit_mismatch",
        "UNIT_OR_ROUNDING_BOUNDARY" in evaluate_blueprint_exact(s_m15, rc).hazard_classes(),
        "UNIT_OR_ROUNDING_BOUNDARY" in m15_mod.evaluate_blueprint_exact(s_m15, rc).hazard_classes(),
    )

    # M16: Disable Class 6 exact half-cent tie check under UNSPECIFIED rounding
    rc_tie = RateCardQ(
        "USD", {"SLAB_CONC": RateItemQ("SLAB_CONC", "sqft", 101)},
        Fraction(0), Fraction(0), Fraction(0), 0, "UNSPECIFIED",
    )
    r_tie = PolygonRegion("RT", "SLAB_CONC", "sqft", _rect("RT", Fraction(0), Fraction(0), Fraction(201, 2), Fraction(1)))
    s_m16 = BlueprintSheet("M16", "imperial_ft", (sb,), (r_tie,))
    m16_mod = _load_mutated_module(
        det_path,
        "if not (r_hu_min == r_hu_max == r_he_min == r_he_max == r_cl_max):",
        "if False:",
        "mut_m16", "python",
    )
    _expect_killed(
        "M16_half_cent_rounding_tie",
        "UNIT_OR_ROUNDING_BOUNDARY" in evaluate_blueprint_exact(s_m16, rc_tie).hazard_classes(),
        "UNIT_OR_ROUNDING_BOUNDARY" in m16_mod.evaluate_blueprint_exact(s_m16, rc_tie).hazard_classes(),
    )

    # M17: Drop factor of 2 in Kantorovich discriminant (1 - 2h -> 1 - h): falsely certifies F(t)=t^2+1=0 at h=5/8!
    m17_mod = _load_mutated_module(
        kant_path,
        "disc = Fraction(1, 1) - 2 * h_val",
        "disc = Fraction(1, 1) - h_val",
        "mut_m17", "python",
    )
    _expect_killed(
        "M17_kantorovich_h_half_threshold",
        not certify_kantorovich_1d_q("BAD", "1d", Fraction(1), Fraction(0), Fraction(1), Fraction(2), newton_steps=0).certified,
        not m17_mod.certify_kantorovich_1d_q("BAD", "1d", Fraction(1), Fraction(0), Fraction(1), Fraction(2), newton_steps=0).certified,
    )

    # M18: Disable Kantorovich quote interval width gate (|Q_max - Q_min| <= $0.01)
    # Use a sheet with tight max_quote_interval_cents = 10^-25 so a curved arc triggers the width gate
    arc_w = CurvedArcFillet(
        "AW", "SLAB_CONC", "sqft", PointQ(10, 10), Fraction(3, 1),
        PointQ(10, Fraction(23, 2)), PointQ(1, 0), Fraction(26, 10), Fraction(3, 1), "quarter_fillet_subtract",
    )
    s_m18 = BlueprintSheet(
        "M18", "imperial_ft", (sb,), (r1,), curved_arcs=(arc_w,),
        max_quote_interval_cents=Fraction(1, 10**25),
    )
    m18_mod = _load_mutated_module(
        det_path,
        "if q_width > sheet.max_quote_interval_cents:",
        "if False:",
        "mut_m18", "python",
    )
    _expect_killed(
        "M18_quote_interval_width_gate",
        "AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW" in evaluate_blueprint_exact(s_m18, rc).hazard_classes(),
        "AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW" in m18_mod.evaluate_blueprint_exact(s_m18, rc).hazard_classes(),
    )

    # M19: Corrupt orient2d_q formula sign -> caught by antisymmetry invariant
    m19_mod = _load_mutated_module(
        geo_path,
        "return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)",
        "return (b.x - a.x) * (c.y - a.y) + (b.y - a.y) * (c.x - a.x)",
        "mut_m19", "python",
    )
    pa, pb, pc = PointQ(0, 0), PointQ(3, 1), PointQ(1, 4)
    _expect_killed(
        "M19_orient2d_sign_corruption",
        orient2d_q(pa, pb, pc) == -orient2d_q(pa, pc, pb),
        m19_mod.orient2d_q(pa, pb, pc) == -m19_mod.orient2d_q(pa, pc, pb),
    )

    # M20: Corrupt shoelace_twice_area_q to binary64 float -> caught by UTM 5e8 translation invariance!
    m20_mod = _load_mutated_module(
        geo_path,
        "total += p.x * q.y - q.x * p.y",
        "total += Fraction(int(float(p.x) * float(q.y) - float(q.x) * float(p.y)), 1)",
        "mut_m20", "python",
    )
    off = Fraction(5 * 10**8, 1)
    poly_origin = [PointQ(0, 0), PointQ(17, 0), PointQ(17, 13), PointQ(0, 13)]
    poly_utm = [PointQ(p.x + off, p.y + off) for p in poly_origin]
    _expect_killed(
        "M20_shoelace_float_cancellation",
        shoelace_twice_area_q(poly_utm) == shoelace_twice_area_q(poly_origin),
        m20_mod.shoelace_twice_area_q(poly_utm) == m20_mod.shoelace_twice_area_q(poly_origin),
    )

    return results


def main() -> int:
    res = _run_mutations()
    killed = sum(1 for _, ok in res if ok)
    total = len(res)
    if killed != total or total < 16:
        raise RuntimeError(f"Mutation suite incomplete: {killed}/{total}")
    print(f"MUTATION_SUITE_PASS: {killed}/{total} mutations killed (100.0%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
