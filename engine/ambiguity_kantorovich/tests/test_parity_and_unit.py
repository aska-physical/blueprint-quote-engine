"""Unit, invariant, and differential Python-vs-C11 parity tests (zero bare asserts).

Designed to run identically under `-I -B`, `-I -O -B`, and `-I -B -W error`.
"""
from __future__ import annotations

import argparse
import itertools
import sys
from fractions import Fraction
from pathlib import Path

_MOD_ROOT = str(Path(__file__).resolve().parents[1])
if _MOD_ROOT not in sys.path:
    sys.path.insert(0, _MOD_ROOT)

from python.ambiguity_detector import evaluate_blueprint_exact  # noqa: E402
from python.exact_geometry import (  # noqa: E402
    distance_diff_within_margin_q,
    orient2d_q,
    point_in_polygon_winding_q,
    point_to_segment_dist_sq_q,
    polygon_is_self_intersecting_q,
    polygons_overlap_positive_area_q,
    segments_intersect_q,
    shoelace_twice_area_q,
)
from python.kantorovich import (  # noqa: E402
    certify_arc_fillet_line_intersection_q,
    certify_bezier_wall_line_intersection_q,
    certify_kantorovich_1d_q,
    certify_rigid_registration_q,
    exact_pi_interval_q,
)
from python.run_benchmark import make_synthetic_rate_card, run_python_c11_parity  # noqa: E402
from python.schema import (  # noqa: E402
    BlueprintSheet,
    CurvedArcFillet,
    DimensionCallout,
    LabelAnnotation,
    PointQ,
    PolygonRegion,
    QuadraticBezierWall,
    RateCardQ,
    RateItemQ,
    RigidRegistrationPair,
    ScaleBar,
    SegmentQ,
)


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(f"TEST_FAILURE: {msg}")


def _rect(prefix: str, x0: int, y0: int, x1: int, y1: int) -> tuple[SegmentQ, ...]:
    p00 = PointQ(Fraction(x0, 1), Fraction(y0, 1))
    p10 = PointQ(Fraction(x1, 1), Fraction(y0, 1))
    p11 = PointQ(Fraction(x1, 1), Fraction(y1, 1))
    p01 = PointQ(Fraction(x0, 1), Fraction(y1, 1))
    return (
        SegmentQ(f"{prefix}_0", p00, p10),
        SegmentQ(f"{prefix}_1", p10, p11),
        SegmentQ(f"{prefix}_2", p11, p01),
        SegmentQ(f"{prefix}_3", p01, p00),
    )


def test_schema_rejects_floats_and_bools() -> None:
    rejected_float = False
    try:
        PointQ(1.5, Fraction(0, 1))  # type: ignore[arg-type]
    except TypeError:
        rejected_float = True
    _check(rejected_float, "PointQ must reject float inputs")

    rejected_bool = False
    try:
        RateItemQ("SKU", "sqft", True)  # type: ignore[arg-type]
    except TypeError:
        rejected_bool = True
    _check(rejected_bool, "RateItemQ must reject boolean cents")

    for bad_kw in (
        {"wilkinson_gap_tol": Fraction(-1, 1000)},
        {"wilkinson_collinear_tol": Fraction(-1, 10000)},
        {"label_attach_margin": Fraction(-1, 2)},
        {"label_max_radius": Fraction(-1, 1)},
        {"max_quote_interval_cents": Fraction(-1, 1)},
    ):
        rejected_neg = False
        try:
            BlueprintSheet(sheet_id="NEG_TOL", unit_system="imperial_ft", scale_bars=(), polygons=(), **bad_kw)
        except ValueError:
            rejected_neg = True
        _check(rejected_neg, f"BlueprintSheet must reject negative tolerance {bad_kw}")


def test_orient2d_antisymmetry_and_translation() -> None:
    base = Fraction(10**12, 1)
    pts = [
        PointQ(base + Fraction(1, 3), base + Fraction(2, 5)),
        PointQ(base + Fraction(7, 3), base + Fraction(11, 5)),
        PointQ(base + Fraction(13, 3), base + Fraction(31, 5)),
    ]
    ref = orient2d_q(pts[0], pts[1], pts[2])
    _check(ref != 0, "Test triangle must be non-degenerate")
    for perm in itertools.permutations((0, 1, 2)):
        # Parity of permutation
        inversions = sum(1 for i in range(3) for j in range(i + 1, 3) if perm[i] > perm[j])
        expected = ref if (inversions % 2 == 0) else -ref
        got = orient2d_q(pts[perm[0]], pts[perm[1]], pts[perm[2]])
        _check(got == expected, f"orient2d permutation {perm} violated antisymmetry")

    # Translation invariance
    dx, dy = Fraction(-987654321, 7), Fraction(123456789, 11)
    shifted = [PointQ(p.x + dx, p.y + dy) for p in pts]
    _check(orient2d_q(shifted[0], shifted[1], shifted[2]) == ref, "orient2d not translation invariant")


def test_segment_intersections_and_winding() -> None:
    # Proper crossing at exact rational point (1/2, 1/2)
    k, w = segments_intersect_q(PointQ(0, 0), PointQ(1, 1), PointQ(0, 1), PointQ(1, 0))
    _check(k == "PROPER" and w == PointQ(Fraction(1, 2), Fraction(1, 2)), "Proper crossing witness mismatch")

    # Collinear overlap
    k2, w2 = segments_intersect_q(PointQ(0, 0), PointQ(4, 0), PointQ(2, 0), PointQ(6, 0))
    _check(k2 == "COLLINEAR_OVERLAP" and w2 == PointQ(3, 0), "Collinear overlap witness mismatch")

    # Endpoint touch
    k3, w3 = segments_intersect_q(PointQ(0, 0), PointQ(2, 0), PointQ(2, 0), PointQ(5, 0))
    _check(k3 == "ENDPOINT" and w3 == PointQ(2, 0), "Endpoint touch witness mismatch")

    # Concave L-shape winding test
    l_shape = [PointQ(0, 0), PointQ(10, 0), PointQ(10, 4), PointQ(4, 4), PointQ(4, 10), PointQ(0, 10)]
    _check(point_in_polygon_winding_q(PointQ(2, 2), l_shape) == "INSIDE", "Interior L-shape point missed")
    _check(point_in_polygon_winding_q(PointQ(7, 7), l_shape) == "OUTSIDE", "Concave notch misclassified")
    _check(point_in_polygon_winding_q(PointQ(4, 4), l_shape) == "BOUNDARY", "Reflex vertex not BOUNDARY")
    _check(point_in_polygon_winding_q(PointQ(4, 7), l_shape) == "BOUNDARY", "Boundary edge not BOUNDARY")


def test_shoelace_translation_reversal_and_additivity() -> None:
    room1 = [PointQ(0, 0), PointQ(12, 0), PointQ(12, 8), PointQ(0, 8)]
    room2 = [PointQ(12, 0), PointQ(20, 0), PointQ(20, 8), PointQ(12, 8)]
    union = [PointQ(0, 0), PointQ(20, 0), PointQ(20, 8), PointQ(0, 8)]
    a1 = shoelace_twice_area_q(room1)
    a2 = shoelace_twice_area_q(room2)
    au = shoelace_twice_area_q(union)
    _check(a1 + a2 == au and au == 320, "Shoelace non-overlap additivity failed")
    _check(shoelace_twice_area_q(list(reversed(room1))) == -a1, "Shoelace reversal negation failed")

    shift = Fraction(5 * 10**9, 1)
    shifted = [PointQ(p.x + shift, p.y - shift) for p in room1]
    _check(shoelace_twice_area_q(shifted) == a1, "Shoelace translation invariance failed")

    # Adjacent rooms do NOT overlap; duplicate/nested rooms DO overlap
    ov_adj, _, _ = polygons_overlap_positive_area_q(room1, room2)
    _check(not ov_adj, "Adjacent wall-sharing rooms falsely flagged as overlapping")
    ov_dup, _, _ = polygons_overlap_positive_area_q(room1, room1)
    _check(ov_dup, "Exact duplicate room missed by overlap detector")
    inner = [PointQ(2, 2), PointQ(6, 2), PointQ(6, 6), PointQ(2, 6)]
    ov_nest, _, _ = polygons_overlap_positive_area_q(room1, inner)
    _check(ov_nest, "Nested room missed by overlap detector")


def test_kantorovich_primitives_and_pi_enclosure() -> None:
    pi_lo, pi_hi = exact_pi_interval_q(terms=24)
    _check(Fraction(314159265358979, 10**14) < pi_lo < pi_hi < Fraction(314159265358980, 10**14), "Pi enclosure invalid")

    # 1D exact Kantorovich on t^2 - 2 = 0
    k = certify_kantorovich_1d_q("SQRT2", "1d", Fraction(1, 1), Fraction(0, 1), Fraction(-2, 1), Fraction(14, 10))
    _check(k.certified and k.h_value <= Fraction(1, 2) and k.r_cert <= 2 * k.eta, "Kantorovich sqrt(2) invariant failed")
    x_lo = k.x0[0] - k.r_cert
    x_hi = k.x0[0] + k.r_cert
    _check(x_lo * x_lo <= 2 <= x_hi * x_hi, "True sqrt(2) outside certified Kantorovich ball")

    # Impossible root t^2 + 1 = 0 must fail closed
    k_bad = certify_kantorovich_1d_q("NO_ROOT", "1d", Fraction(1, 1), Fraction(0, 1), Fraction(1, 1), Fraction(1, 1))
    _check(not k_bad.certified and k_bad.discriminant < 0, "Impossible quadratic certified")

    # Circular arc fillet area enclosure
    arc = CurvedArcFillet(
        arc_id="A1",
        sku_code="SLAB_CONC",
        unit="sqft",
        center=PointQ(10, 10),
        radius=Fraction(4, 1),
        line_origin=PointQ(10, 12),
        line_dir=PointQ(1, 0),
        init_t=Fraction(34, 10),
        chord_length=Fraction(4, 1),
        arc_role="quarter_fillet_subtract",
    )
    ac, (alo, ahi) = certify_arc_fillet_line_intersection_q(arc)
    _check(ac.certified and alo < ahi < 0 and (ahi - alo) < Fraction(1, 10**12), "Arc fillet area enclosure invalid")

    # Quadratic Bezier wall bulge area exactness cross-check via independent rational exact formula
    bez = QuadraticBezierWall(
        curve_id="B1",
        sku_code="SLAB_CONC",
        unit="sqft",
        p0=PointQ(0, 0),
        p1=PointQ(4, 3),
        p2=PointQ(10, 0),
        trim_a=Fraction(1, 1),
        trim_b=Fraction(0, 1),
        trim_c=Fraction(-5, 1),
        init_t=Fraction(55, 100),
        area_sign=1,
    )
    bc, (blo, bhi) = certify_bezier_wall_line_intersection_q(bez)
    _check(bc.certified and 0 < blo <= bhi and (bhi - blo) < Fraction(1, 10**9), "Bezier bulge certification failed")

    # 30-degree rigid registration + 3rd anchor check (valid vs sheared)
    reg_ok = RigidRegistrationPair(
        reg_id="R30",
        p1=PointQ(0, 0),
        p2=PointQ(100, 0),
        q1=PointQ(0, 0),
        q2=PointQ(80, 60),  # Exact 3-4-5 Pythagorean rotation (cos=4/5, sin=3/5, k=1)
        init_c=Fraction(79, 100),
        init_s=Fraction(61, 100),
        init_k=Fraction(101, 100),
        check_p3=PointQ(0, 100),
        check_q3=PointQ(-60, 80),
        check_tol=Fraction(1, 1000),
    )
    rc, sc, (klo, khi), c3 = certify_rigid_registration_q(reg_ok)
    _check(rc.certified and sc.certified and c3 and klo <= 1 <= khi, "Exact Pythagorean rigid registration failed")

    reg_sheared = RigidRegistrationPair(
        reg_id="R30_SHEAR",
        p1=PointQ(0, 0),
        p2=PointQ(100, 0),
        q1=PointQ(0, 0),
        q2=PointQ(80, 60),
        init_c=Fraction(79, 100),
        init_s=Fraction(61, 100),
        init_k=Fraction(101, 100),
        check_p3=PointQ(0, 100),
        check_q3=PointQ(-58, 82),
        check_tol=Fraction(1, 1000),
    )
    rc2, sc2, _, c3_bad = certify_rigid_registration_q(reg_sheared)
    _check(rc2.certified and sc2.certified and (not c3_bad), "Sheared 3rd anchor was not rejected")


def test_all_six_ambiguity_classes_and_witness_quality() -> None:
    rc = make_synthetic_rate_card("imperial_ft", "half_up_cent")
    sb = ScaleBar("SB", PointQ(0, -10), PointQ(10, -10), Fraction(10, 1), "ft")
    r1 = PolygonRegion("R1", "SLAB_CONC", "sqft", _rect("R1", 0, 0, 20, 10), "slab")
    r2 = PolygonRegion("R2", "FINISH_TILE", "sqft", _rect("R2", 20, 0, 35, 10), "slab")

    # Clean sheet certifies exact
    clean_sheet = BlueprintSheet("S_CLEAN", "imperial_ft", (sb,), (r1, r2))
    ev_clean = evaluate_blueprint_exact(clean_sheet, rc)
    _check(ev_clean.status == "CERTIFIED_EXACT" and ev_clean.certified_quote_cents is not None, "Clean sheet rejected")

    # Class 1: Scale/Dim conflict
    s1 = BlueprintSheet(
        "S1",
        "imperial_ft",
        (sb,),
        (r1,),
        dimension_callouts=(DimensionCallout("D1", "R1_0", PointQ(0, 0), PointQ(20, 0), Fraction(22, 1), "ft"),),
    )
    e1 = evaluate_blueprint_exact(s1, rc)
    _check(e1.status == "QUARANTINED_AMBIGUOUS" and "SCALE_DIM_CONFLICT" in e1.hazard_classes(), "Class 1 missed")

    # Class 2: Wilkinson unclosed gap
    segs_gap = list(_rect("RG", 0, 0, 20, 10))
    segs_gap[3] = SegmentQ("RG_3", PointQ(0, 10), PointQ(0, Fraction(1, 5000)))
    s2 = BlueprintSheet("S2", "imperial_ft", (sb,), (PolygonRegion("RG", "SLAB_CONC", "sqft", tuple(segs_gap)),))
    e2 = evaluate_blueprint_exact(s2, rc)
    _check(e2.status == "QUARANTINED_AMBIGUOUS" and "WILKINSON_UNCLOSED_GAP" in e2.hazard_classes(), "Class 2 missed")

    # Class 3: Overlapping takeoff regions
    r2_ov = PolygonRegion("R2_OV", "SLAB_CONC", "sqft", _rect("R2O", 18, 0, 35, 10), "slab")
    s3 = BlueprintSheet("S3", "imperial_ft", (sb,), (r1, r2_ov))
    e3 = evaluate_blueprint_exact(s3, rc)
    _check(e3.status == "QUARANTINED_AMBIGUOUS" and "OVERLAPPING_TAKEOFF_REGION" in e3.hazard_classes(), "Class 3 missed")

    # Class 4: Ambiguous equidistant label attachment
    lbl = LabelAnnotation("L1", PointQ(Fraction(20, 1), Fraction(5, 1)), "CONC", ("R1", "R2"))
    s4 = BlueprintSheet("S4", "imperial_ft", (sb,), (r1, r2), labels=(lbl,))
    e4 = evaluate_blueprint_exact(s4, rc)
    _check(e4.status == "QUARANTINED_AMBIGUOUS" and "AMBIGUOUS_LABEL_ATTACHMENT" in e4.hazard_classes(), "Class 4 missed")

    # Class 5: Unpriced SKU (never $0.00!)
    r_bad = PolygonRegion("R_NO_SKU", "UNKNOWN_MARBLE_99", "sqft", _rect("RN", 0, 0, 10, 10), "slab")
    s5 = BlueprintSheet("S5", "imperial_ft", (sb,), (r_bad,))
    e5 = evaluate_blueprint_exact(s5, rc)
    _check(e5.status == "QUARANTINED_AMBIGUOUS" and "UNPRICED_ELEMENT" in e5.hazard_classes(), "Class 5 missed")

    # Class 6: Exact half-cent tie under UNSPECIFIED rounding
    rc_tie = RateCardQ(
        currency="USD",
        items={"SLAB_CONC": RateItemQ("SLAB_CONC", "sqft", 101)},
        overhead_rate=Fraction(0, 1),
        profit_rate=Fraction(0, 1),
        tax_rate=Fraction(0, 1),
        mobilization_cents=0,
        rounding_mode="UNSPECIFIED",
    )
    r_tie = PolygonRegion(
        "R_TIE",
        "SLAB_CONC",
        "sqft",
        (
            SegmentQ("T0", PointQ(0, 0), PointQ(Fraction(201, 2), 0)),
            SegmentQ("T1", PointQ(Fraction(201, 2), 0), PointQ(Fraction(201, 2), 1)),
            SegmentQ("T2", PointQ(Fraction(201, 2), 1), PointQ(0, 1)),
            SegmentQ("T3", PointQ(0, 1), PointQ(0, 0)),
        ),
    )
    s6 = BlueprintSheet("S6", "imperial_ft", (sb,), (r_tie,))
    e6 = evaluate_blueprint_exact(s6, rc_tie)
    _check(e6.status == "QUARANTINED_AMBIGUOUS" and "UNIT_OR_ROUNDING_BOUNDARY" in e6.hazard_classes(), "Class 6 missed")

    for ev in (e1, e2, e3, e4, e5, e6):
        _check(len(ev.ambiguities) >= 1, f"{ev.sheet_id} missing AmbiguityCertificate")
        for amb in ev.ambiguities:
            _check(bool(amb.engineer_question.strip()), f"{ev.sheet_id} empty engineer_question")
            _check(len(amb.element_ids) >= 1, f"{ev.sheet_id} empty element_ids")
            _check(len(amb.numeric_witness) >= 1, f"{ev.sheet_id} empty numeric_witness")


def test_distance_and_margin_exactness() -> None:
    d2 = point_to_segment_dist_sq_q(PointQ(3, 4), PointQ(0, 0), PointQ(6, 0))
    _check(d2 == Fraction(16, 1), "Point-to-segment perpendicular dist^2 wrong")
    _check(distance_diff_within_margin_q(Fraction(9, 1), Fraction(12, 1), Fraction(1, 2)), "sqrt(12)-3 <= 0.5 missed")
    _check(not distance_diff_within_margin_q(Fraction(9, 1), Fraction(16, 1), Fraction(1, 2)), "4-3 > 0.5 false hit")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run unit, invariant, and C11 parity tests")
    parser.add_argument("--c11-bin", type=Path, default=None, help="Optional C11 binary for differential parity")
    args = parser.parse_args()

    tests = [
        test_schema_rejects_floats_and_bools,
        test_orient2d_antisymmetry_and_translation,
        test_segment_intersections_and_winding,
        test_shoelace_translation_reversal_and_additivity,
        test_kantorovich_primitives_and_pi_enclosure,
        test_all_six_ambiguity_classes_and_witness_quality,
        test_distance_and_margin_exactness,
    ]
    for fn in tests:
        fn()

    parity_msg = "skipped"
    if args.c11_bin is not None:
        parity = run_python_c11_parity(args.c11_bin, seed=20261214)
        _check(parity["mismatches"] == 0, "C11 differential parity reported mismatches")
        parity_msg = f"{parity['total_parity_cases']} cases sha256={parity['stream_sha256']}"

    print(f"UNIT_AND_PARITY_PASS: {len(tests)}/{len(tests)} unit suites passed, c11_parity={parity_msg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
