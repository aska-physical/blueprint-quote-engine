"""Deterministic 2,000-blueprint adversarial benchmark and Python-vs-C11 parity runner.

Evaluates 1,000 clean multi-room residential/commercial blueprints (including
15/30/45-degree rotated wings, circular arc fillets, and quadratic Bezier walls)
plus 1,000 planted quoting hazards across all 6 ambiguity classes and
Kantorovich contraction failures, comparing the fail-closed exact engine against
an unguarded IEEE-754 binary64 baseline with exact Holm-Bonferroni adjusted
McNemar & Fisher tests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path
from typing import Any

# Support direct script invocation without altering sys.path outside package root
_PKG_PARENT = str(Path(__file__).resolve().parents[1])
if _PKG_PARENT not in sys.path:
    sys.path.insert(0, _PKG_PARENT)

from python.ambiguity_detector import evaluate_blueprint_exact  # noqa: E402
from python.exact_geometry import (  # noqa: E402
    distance_diff_within_margin_q,
    orient2d_q,
    point_in_polygon_winding_q,
    polygon_is_self_intersecting_q,
    polygons_overlap_positive_area_q,
    segments_intersect_q,
    shoelace_twice_area_q,
)
from python.kantorovich import certify_kantorovich_1d_q, certify_kantorovich_2d_q  # noqa: E402
from python.naive_binary64 import evaluate_blueprint_naive_binary64  # noqa: E402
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


def make_synthetic_rate_card(unit_system: str = "imperial_ft", rounding_mode: str = "half_up_cent") -> RateCardQ:
    """Construct a deterministic synthetic example rate card (zero real client pricing)."""
    if unit_system == "metric_m":
        items = {
            "SLAB_CONC": RateItemQ("SLAB_CONC", "m2", 18500, Fraction(5, 100), Fraction(1, 1)),
            "DRYWALL_PART": RateItemQ("DRYWALL_PART", "m2", 6400, Fraction(3, 100), Fraction(0, 1)),
            "FINISH_TILE": RateItemQ("FINISH_TILE", "m2", 11200, Fraction(7, 100), Fraction(0, 1)),
        }
    else:
        items = {
            "SLAB_CONC": RateItemQ("SLAB_CONC", "sqft", 1725, Fraction(5, 100), Fraction(10, 1)),
            "DRYWALL_PART": RateItemQ("DRYWALL_PART", "sqft", 615, Fraction(3, 100), Fraction(0, 1)),
            "FINISH_TILE": RateItemQ("FINISH_TILE", "sqft", 1040, Fraction(7, 100), Fraction(0, 1)),
        }
    return RateCardQ(
        currency="USD",
        items=items,
        overhead_rate=Fraction(10, 100),
        profit_rate=Fraction(8, 100),
        tax_rate=Fraction(7, 100),
        mobilization_cents=25000,
        rounding_mode=rounding_mode,
    )


def _rect_segments(prefix: str, x0: Fraction, y0: Fraction, x1: Fraction, y1: Fraction) -> tuple[SegmentQ, ...]:
    p00 = PointQ(x0, y0)
    p10 = PointQ(x1, y0)
    p11 = PointQ(x1, y1)
    p01 = PointQ(x0, y1)
    return (
        SegmentQ(f"{prefix}_S0", p00, p10),
        SegmentQ(f"{prefix}_S1", p10, p11),
        SegmentQ(f"{prefix}_S2", p11, p01),
        SegmentQ(f"{prefix}_S3", p01, p00),
    )


def _build_clean_blueprint(idx: int, rng: random.Random) -> tuple[BlueprintSheet, RateCardQ, dict[str, Fraction]]:
    """Generate a clean well-conditioned multi-room blueprint with angled wing + curved arc/Bezier.

    Also returns independent analytic ground-truth room dimensions so the benchmark grades
    both the exact engine and the binary64 baseline against an independent analytic oracle.
    """
    metric = (idx % 4 == 0)
    unit_system = "metric_m" if metric else "imperial_ft"
    area_unit = "m2" if metric else "sqft"
    lin_unit = "m" if metric else "ft"
    rate_card = make_synthetic_rate_card(unit_system=unit_system, rounding_mode="half_up_cent")

    # Exact drawing scale: 1 drawing unit = scale_factor physical units (e.g., 1/4, 1/2, 1, 2)
    scale_choices = [Fraction(1, 1), Fraction(2, 1), Fraction(1, 2), Fraction(3, 2)]
    scale = scale_choices[idx % len(scale_choices)]
    bar_vec_len = Fraction(10, 1)
    scale_bar = ScaleBar(
        bar_id="SB_MAIN",
        p0=PointQ(Fraction(0, 1), Fraction(-20, 1)),
        p1=PointQ(bar_vec_len, Fraction(-20, 1)),
        declared_length=bar_vec_len * scale,
        declared_unit=lin_unit,
    )

    # Realistic UTM/State-Plane CAD coordinate offset (~5e8 units) on 25% of clean sheets
    offset_x = Fraction(5 * 10**8, 1) if (idx % 4 == 3) else Fraction(0, 1)
    offset_y = Fraction(4 * 10**8, 1) if (idx % 4 == 3) else Fraction(0, 1)

    w1 = Fraction(rng.randint(14, 32), 1)
    w2 = Fraction(rng.randint(12, 26), 1)
    h1 = Fraction(rng.randint(12, 24), 1)
    h2 = Fraction(rng.randint(10, 20), 1)

    # Three cleanly abutting rooms sharing walls with zero overlap
    r1 = PolygonRegion(
        region_id="RM_LOBBY",
        sku_code="SLAB_CONC",
        unit=area_unit,
        segments=_rect_segments("R1", offset_x, offset_y, offset_x + w1, offset_y + h1),
        layer="slab",
    )
    r2 = PolygonRegion(
        region_id="RM_OFFICE",
        sku_code="FINISH_TILE",
        unit=area_unit,
        segments=_rect_segments("R2", offset_x + w1, offset_y, offset_x + w1 + w2, offset_y + h1),
        layer="slab",
    )
    r3 = PolygonRegion(
        region_id="RM_HALL",
        sku_code="DRYWALL_PART",
        unit=area_unit,
        segments=_rect_segments("R3", offset_x, offset_y + h1, offset_x + w1, offset_y + h1 + h2),
        layer="slab",
    )

    # Exact dimension callouts matching vector lengths under scale
    callouts = (
        DimensionCallout(
            callout_id="DIM_W1",
            segment_id="R1_S0",
            p0=PointQ(offset_x, offset_y),
            p1=PointQ(offset_x + w1, offset_y),
            printed_length=w1 * scale,
            unit=lin_unit,
            tolerance=Fraction(1, 48),
        ),
        DimensionCallout(
            callout_id="DIM_H1",
            segment_id="R1_S3",
            p0=PointQ(offset_x, offset_y),
            p1=PointQ(offset_x, offset_y + h1),
            printed_length=h1 * scale,
            unit=lin_unit,
            tolerance=Fraction(1, 48),
        ),
    )

    # Well-separated floating label clearly attached to R1_S0 (distance 1 vs >10 to any other edge)
    labels = (
        LabelAnnotation(
            label_id="LBL_SLAB_1",
            anchor=PointQ(offset_x + w1 / 2, offset_y - Fraction(1, 1)),
            text="CONC SLAB 150MM",
            candidate_ids=("R1_S0", "R2_S1", "R3_S2"),
        ),
    )

    # Rotated wing registration at 15, 30, or 45 degrees (certified via exact rational Kantorovich!)
    wing_mode = idx % 3
    if wing_mode == 0:
        # 45-degree wing: exact rational control baseline (1000, 0) -> (7071, 7071)
        reg = RigidRegistrationPair(
            reg_id="REG_WING_45",
            p1=PointQ(Fraction(0, 1), Fraction(0, 1)),
            p2=PointQ(Fraction(1000, 1), Fraction(0, 1)),
            q1=PointQ(Fraction(0, 1), Fraction(0, 1)),
            q2=PointQ(Fraction(7071, 1), Fraction(7071, 1)),
            init_c=Fraction(707, 1000),
            init_s=Fraction(707, 1000),
            init_k=Fraction(10, 1),
            check_p3=PointQ(Fraction(0, 1), Fraction(100, 1)),
            check_q3=PointQ(Fraction(-7071, 10), Fraction(7071, 10)),
            check_tol=Fraction(1, 1),
        )
    elif wing_mode == 1:
        # 30-degree wing: (1000, 0) -> (8660, 5000)
        reg = RigidRegistrationPair(
            reg_id="REG_WING_30",
            p1=PointQ(Fraction(0, 1), Fraction(0, 1)),
            p2=PointQ(Fraction(1000, 1), Fraction(0, 1)),
            q1=PointQ(Fraction(0, 1), Fraction(0, 1)),
            q2=PointQ(Fraction(8660, 1), Fraction(5000, 1)),
            init_c=Fraction(866, 1000),
            init_s=Fraction(500, 1000),
            init_k=Fraction(10, 1),
            check_p3=PointQ(Fraction(0, 1), Fraction(100, 1)),
            check_q3=PointQ(Fraction(-500, 1), Fraction(866, 1)),
            check_tol=Fraction(1, 1),
        )
    else:
        # 15-degree wing: (1000, 0) -> (9659, 2588)
        reg = RigidRegistrationPair(
            reg_id="REG_WING_15",
            p1=PointQ(Fraction(0, 1), Fraction(0, 1)),
            p2=PointQ(Fraction(1000, 1), Fraction(0, 1)),
            q1=PointQ(Fraction(0, 1), Fraction(0, 1)),
            q2=PointQ(Fraction(9659, 1), Fraction(2588, 1)),
            init_c=Fraction(966, 1000),
            init_s=Fraction(259, 1000),
            init_k=Fraction(10, 1),
            check_p3=PointQ(Fraction(0, 1), Fraction(100, 1)),
            check_q3=PointQ(Fraction(-2588, 10), Fraction(9659, 10)),
            check_tol=Fraction(1, 1),
        )

    # Circular arc corner fillet (transverse line-circle intersection, guaranteed certified)
    arc_r = Fraction(rng.randint(2, 4), 1)
    curved_arcs: tuple[CurvedArcFillet, ...] = ()
    bezier_walls: tuple[QuadraticBezierWall, ...] = ()
    if idx % 2 == 0:
        curved_arcs = (
            CurvedArcFillet(
                arc_id="ARC_CORNER_1",
                sku_code="SLAB_CONC",
                unit=area_unit,
                center=PointQ(Fraction(10, 1), Fraction(10, 1)),
                radius=arc_r,
                line_origin=PointQ(Fraction(10, 1), Fraction(10, 1) + arc_r / 2),
                line_dir=PointQ(Fraction(1, 1), Fraction(0, 1)),
                init_t=arc_r * Fraction(866, 1000),
                chord_length=arc_r,
                arc_role="quarter_fillet_subtract" if (idx % 4 == 0) else "circular_segment_add",
            ),
        )
    else:
        # Quadratic Bezier wall bulge trimmed cleanly by vertical wall line x = 5 (unique transverse root in (0, 1))
        bezier_walls = (
            QuadraticBezierWall(
                curve_id="BEZ_BAY_1",
                sku_code="SLAB_CONC",
                unit=area_unit,
                p0=PointQ(Fraction(0, 1), Fraction(0, 1)),
                p1=PointQ(Fraction(4, 1), Fraction(3, 1)),
                p2=PointQ(Fraction(10, 1), Fraction(0, 1)),
                trim_a=Fraction(1, 1),
                trim_b=Fraction(0, 1),
                trim_c=Fraction(-5, 1),
                init_t=Fraction(54, 100),
                area_sign=1,
            ),
        )

    sheet = BlueprintSheet(
        sheet_id=f"CLEAN_{idx:04d}",
        unit_system=unit_system,
        scale_bars=(scale_bar,),
        polygons=(r1, r2, r3),
        dimension_callouts=callouts,
        labels=labels,
        curved_arcs=curved_arcs,
        bezier_walls=bezier_walls,
        registrations=(reg,),
    )
    # Independent analytic ground-truth areas for non-circular oracle verification
    analytic_truth = {
        "scale_sq": scale * scale,
        "rect_slab_area_vec": w1 * h1,
        "rect_tile_area_vec": w2 * h1,
        "rect_drywall_area_vec": w1 * h2,
        "curve_kind": Fraction(0 if idx % 4 == 0 else (1 if idx % 2 == 0 else 2), 1),
        "arc_r": arc_r,
    }
    return (sheet, rate_card, analytic_truth)


def _independent_analytic_quote_cents(truth: dict[str, Fraction], rate_card: RateCardQ) -> int:
    """Zero-shared-code independent ground-truth quote oracle using closed-form analytic areas."""
    scale_sq = truth["scale_sq"]
    slab_vec = truth["rect_slab_area_vec"]
    tile_vec = truth["rect_tile_area_vec"]
    drywall_vec = truth["rect_drywall_area_vec"]
    curve_kind = int(truth["curve_kind"].numerator)
    r = truth["arc_r"]

    # High-precision independent Machin-like rational pi enclosure: 3.14159265358979323846
    pi_lo = Fraction(31415926535897932384, 10**19)
    pi_hi = Fraction(31415926535897932385, 10**19)
    # Independent rational sqrt(3) enclosure: 1.7320508075688772935
    sqrt3_lo = Fraction(1732050807568877293, 10**18)
    sqrt3_hi = Fraction(1732050807568877294, 10**18)
    # Independent rational sqrt(26) for Bezier trim: 2 t^2 + 8 t - 5 = 0 => t = (-4 + sqrt(26))/2
    sqrt26_lo = Fraction(5099019513592784830, 10**18)
    sqrt26_hi = Fraction(5099019513592784831, 10**18)

    if curve_kind == 0:
        # Quarter fillet subtract: -R^2 (1 - pi/4)
        c_lo = -(r * r) * (Fraction(1, 1) - pi_lo / 4)
        c_hi = -(r * r) * (Fraction(1, 1) - pi_hi / 4)
    elif curve_kind == 1:
        # Circular segment with chord = R => central angle = pi/3, sin(pi/3) = sqrt(3)/2
        c_lo = Fraction(1, 2) * r * r * (pi_lo / 3 - sqrt3_hi / 2)
        c_hi = Fraction(1, 2) * r * r * (pi_hi / 3 - sqrt3_lo / 2)
    else:
        # Bezier (0,0)-(4,3)-(10,0) trimmed at x=5: x(t) = 2t^2 + 8t = 5 => t* = (sqrt(26)-4)/2
        # orient2d((0,0),(4,3),(10,0)) = -30, bulge = (t*)^3 * 30 / 3 = 10 * (t*)^3
        t_lo = (sqrt26_lo - 4) / 2
        t_hi = (sqrt26_hi - 4) / 2
        c_lo = 10 * t_lo * t_lo * t_lo
        c_hi = 10 * t_hi * t_hi * t_hi

    qty_lo = {
        "SLAB_CONC": (slab_vec + c_lo) * scale_sq,
        "FINISH_TILE": tile_vec * scale_sq,
        "DRYWALL_PART": drywall_vec * scale_sq,
    }
    qty_hi = {
        "SLAB_CONC": (slab_vec + c_hi) * scale_sq,
        "FINISH_TILE": tile_vec * scale_sq,
        "DRYWALL_PART": drywall_vec * scale_sq,
    }

    d_lo = Fraction(0, 1)
    d_hi = Fraction(0, 1)
    for code in ("DRYWALL_PART", "FINISH_TILE", "SLAB_CONC"):
        it = rate_card.items[code]
        b_lo = max(it.min_billable_qty, qty_lo[code])
        b_hi = max(it.min_billable_qty, qty_hi[code])
        f = Fraction(it.rate_cents, 1) * (Fraction(1, 1) + it.waste_factor)
        d_lo += b_lo * f
        d_hi += b_hi * f

    m = (
        (Fraction(1, 1) + rate_card.overhead_rate)
        * (Fraction(1, 1) + rate_card.profit_rate)
        * (Fraction(1, 1) + rate_card.tax_rate)
    )
    q_lo = (d_lo + rate_card.mobilization_cents) * m
    q_hi = (d_hi + rate_card.mobilization_cents) * m
    r_lo = (2 * q_lo.numerator + q_lo.denominator) // (2 * q_lo.denominator)
    r_hi = (2 * q_hi.numerator + q_hi.denominator) // (2 * q_hi.denominator)
    if r_lo != r_hi:
        raise RuntimeError(f"Independent ground-truth oracle straddled a cent boundary: {r_lo} vs {r_hi}")
    return r_lo


def _build_hazard_blueprint(idx: int, bucket: int, rng: random.Random) -> tuple[BlueprintSheet, RateCardQ, str]:
    """Generate a synthetic blueprint containing one planted quoting hazard from bucket 0..6."""
    base_sheet, rate_card, _ = _build_clean_blueprint(idx + 5000, rng)
    r1, r2, r3 = base_sheet.polygons

    if bucket == 0:
        # Class 1: SCALE_DIM_CONFLICT (callout disagrees with scale bar by 1.5..4.0 ft)
        sub = idx % 3
        if sub == 0:
            bad_callout = DimensionCallout(
                callout_id="DIM_W1_BAD",
                segment_id="R1_S0",
                p0=base_sheet.dimension_callouts[0].p0,
                p1=base_sheet.dimension_callouts[0].p1,
                printed_length=base_sheet.dimension_callouts[0].printed_length + Fraction(rng.randint(2, 5), 1),
                unit=base_sheet.dimension_callouts[0].unit,
                tolerance=Fraction(1, 48),
            )
            sheet = BlueprintSheet(
                sheet_id=f"HAZ_SCALE_{idx:04d}",
                unit_system=base_sheet.unit_system,
                scale_bars=base_sheet.scale_bars,
                polygons=base_sheet.polygons,
                dimension_callouts=(bad_callout, base_sheet.dimension_callouts[1]),
                labels=base_sheet.labels,
                curved_arcs=base_sheet.curved_arcs,
                bezier_walls=base_sheet.bezier_walls,
                registrations=base_sheet.registrations,
            )
        elif sub == 1:
            # Conflicting second scale bar
            sb0 = base_sheet.scale_bars[0]
            sb1 = ScaleBar(
                bar_id="SB_CONFLICT",
                p0=sb0.p0,
                p1=sb0.p1,
                declared_length=sb0.declared_length * Fraction(5, 4),
                declared_unit=sb0.declared_unit,
            )
            sheet = BlueprintSheet(
                sheet_id=f"HAZ_SCALE_{idx:04d}",
                unit_system=base_sheet.unit_system,
                scale_bars=(sb0, sb1),
                polygons=base_sheet.polygons,
                dimension_callouts=base_sheet.dimension_callouts,
                labels=base_sheet.labels,
                curved_arcs=base_sheet.curved_arcs,
                bezier_walls=base_sheet.bezier_walls,
                registrations=base_sheet.registrations,
            )
        else:
            # Sheared scanned registration failing 3rd anchor check
            bad_reg = RigidRegistrationPair(
                reg_id="REG_SHEARED",
                p1=PointQ(Fraction(0, 1), Fraction(0, 1)),
                p2=PointQ(Fraction(100, 1), Fraction(0, 1)),
                q1=PointQ(Fraction(0, 1), Fraction(0, 1)),
                q2=PointQ(Fraction(100, 1), Fraction(0, 1)),
                init_c=Fraction(1, 1),
                init_s=Fraction(0, 1),
                init_k=Fraction(1, 1),
                check_p3=PointQ(Fraction(0, 1), Fraction(100, 1)),
                check_q3=PointQ(Fraction(3, 1), Fraction(104, 1)),  # 4-unit shear!
                check_tol=Fraction(1, 100),
            )
            sheet = BlueprintSheet(
                sheet_id=f"HAZ_SCALE_{idx:04d}",
                unit_system=base_sheet.unit_system,
                scale_bars=base_sheet.scale_bars,
                polygons=base_sheet.polygons,
                dimension_callouts=base_sheet.dimension_callouts,
                labels=base_sheet.labels,
                curved_arcs=base_sheet.curved_arcs,
                bezier_walls=base_sheet.bezier_walls,
                registrations=(bad_reg,),
            )
        return (sheet, rate_card, "SCALE_DIM_CONFLICT")

    if bucket == 1:
        # Class 2: WILKINSON_UNCLOSED_GAP (micro unclosed gap or Wilkinson near-collinear cliff)
        sub = idx % 2
        if sub == 0:
            # Tiny unclosed corner gap 1/5000 unit that naive binary64 snaps silently
            s0, s1, s2, s3 = r1.segments
            gap_eps = Fraction(1, 5000)
            s3_open = SegmentQ(s3.seg_id, s3.p0, PointQ(s3.p1.x, s3.p1.y + gap_eps))
            bad_r1 = PolygonRegion(r1.region_id, r1.sku_code, r1.unit, (s0, s1, s2, s3_open), r1.layer)
        else:
            # Wilkinson near-collinear razor sliver on top wall (height 1/50000)
            s0, s1, s2, s3 = r1.segments
            mid_x = (s0.p0.x + s0.p1.x) / 2
            mid_y = s0.p0.y + Fraction(1, 50000)
            p_mid = PointQ(mid_x, mid_y)
            bad_r1 = PolygonRegion(
                r1.region_id,
                r1.sku_code,
                r1.unit,
                (
                    SegmentQ("R1_S0A", s0.p0, p_mid),
                    SegmentQ("R1_S0B", p_mid, s0.p1),
                    s1,
                    s2,
                    s3,
                ),
                r1.layer,
            )
        sheet = BlueprintSheet(
            sheet_id=f"HAZ_WILK_{idx:04d}",
            unit_system=base_sheet.unit_system,
            scale_bars=base_sheet.scale_bars,
            polygons=(bad_r1, r2, r3),
            dimension_callouts=base_sheet.dimension_callouts,
            labels=base_sheet.labels,
            curved_arcs=base_sheet.curved_arcs,
            bezier_walls=base_sheet.bezier_walls,
            registrations=base_sheet.registrations,
        )
        return (sheet, rate_card, "WILKINSON_UNCLOSED_GAP")

    if bucket == 2:
        # Class 3: OVERLAPPING_TAKEOFF_REGION (overlapping slabs, duplicate room, or self-intersecting bowtie)
        sub = idx % 3
        if sub == 0:
            # Shift r2 left by 2 units so it overlaps r1 (double-counted concrete!)
            shift = Fraction(2, 1)
            shifted_segs = tuple(
                SegmentQ(s.seg_id, PointQ(s.p0.x - shift, s.p0.y), PointQ(s.p1.x - shift, s.p1.y))
                for s in r2.segments
            )
            bad_r2 = PolygonRegion(r2.region_id, r2.sku_code, r2.unit, shifted_segs, r2.layer)
            polys = (r1, bad_r2, r3)
        elif sub == 1:
            # Exact duplicate slab on same layer
            dup_r1 = PolygonRegion("RM_LOBBY_DUP", r1.sku_code, r1.unit, r1.segments, r1.layer)
            polys = (r1, dup_r1, r2)
        else:
            # Self-intersecting bowtie polygon
            s0, s1, s2, s3 = r1.segments
            bow = PolygonRegion(
                r1.region_id,
                r1.sku_code,
                r1.unit,
                (
                    SegmentQ("B0", s0.p0, s1.p1),
                    SegmentQ("B1", s1.p1, s0.p1),
                    SegmentQ("B2", s0.p1, s2.p1),
                    SegmentQ("B3", s2.p1, s0.p0),
                ),
                r1.layer,
            )
            polys = (bow, r2, r3)
        sheet = BlueprintSheet(
            sheet_id=f"HAZ_OVLP_{idx:04d}",
            unit_system=base_sheet.unit_system,
            scale_bars=base_sheet.scale_bars,
            polygons=polys,
            dimension_callouts=base_sheet.dimension_callouts,
            labels=base_sheet.labels,
            curved_arcs=base_sheet.curved_arcs,
            bezier_walls=base_sheet.bezier_walls,
            registrations=base_sheet.registrations,
        )
        return (sheet, rate_card, "OVERLAPPING_TAKEOFF_REGION")

    if bucket == 3:
        # Class 4: AMBIGUOUS_LABEL_ATTACHMENT (equidistant between R1 and R2 shared wall or unattached)
        s1 = r1.segments[1]  # Shared wall between RM_LOBBY and RM_OFFICE
        mid = PointQ(s1.p0.x + Fraction(1, 20), (s1.p0.y + s1.p1.y) / 2)
        bad_lbl = LabelAnnotation(
            label_id="LBL_AMBIG_1",
            anchor=mid,
            text="SPEC 35MPA OR TILE?",
            candidate_ids=("RM_LOBBY", "RM_OFFICE"),
        )
        sheet = BlueprintSheet(
            sheet_id=f"HAZ_LBL_{idx:04d}",
            unit_system=base_sheet.unit_system,
            scale_bars=base_sheet.scale_bars,
            polygons=base_sheet.polygons,
            dimension_callouts=base_sheet.dimension_callouts,
            labels=(bad_lbl,),
            curved_arcs=base_sheet.curved_arcs,
            bezier_walls=base_sheet.bezier_walls,
            registrations=base_sheet.registrations,
        )
        return (sheet, rate_card, "AMBIGUOUS_LABEL_ATTACHMENT")

    if bucket == 4:
        # Class 5: UNPRICED_ELEMENT (unmapped SKU code — naive binary64 silently prices at $0.00!)
        bad_r2 = PolygonRegion(r2.region_id, "UNMAPPED_CUSTOM_TERRAZZO", r2.unit, r2.segments, r2.layer)
        sheet = BlueprintSheet(
            sheet_id=f"HAZ_SKU_{idx:04d}",
            unit_system=base_sheet.unit_system,
            scale_bars=base_sheet.scale_bars,
            polygons=(r1, bad_r2, r3),
            dimension_callouts=base_sheet.dimension_callouts,
            labels=base_sheet.labels,
            curved_arcs=base_sheet.curved_arcs,
            bezier_walls=base_sheet.bezier_walls,
            registrations=base_sheet.registrations,
        )
        return (sheet, rate_card, "UNPRICED_ELEMENT")

    if bucket == 5:
        # Class 6: UNIT_OR_ROUNDING_BOUNDARY (mixed imperial/metric OR exact half-cent tie under UNSPECIFIED rounding)
        if idx % 2 == 0:
            wrong_unit = "sqft" if base_sheet.unit_system == "metric_m" else "m2"
            bad_r1 = PolygonRegion(r1.region_id, r1.sku_code, wrong_unit, r1.segments, r1.layer)
            sheet = BlueprintSheet(
                sheet_id=f"HAZ_UNIT_{idx:04d}",
                unit_system=base_sheet.unit_system,
                scale_bars=base_sheet.scale_bars,
                polygons=(bad_r1, r2, r3),
                dimension_callouts=base_sheet.dimension_callouts,
                labels=base_sheet.labels,
                curved_arcs=base_sheet.curved_arcs,
                bezier_walls=base_sheet.bezier_walls,
                registrations=base_sheet.registrations,
            )
            return (sheet, rate_card, "UNIT_OR_ROUNDING_BOUNDARY")

        # Construct exact half-cent tie under UNSPECIFIED rounding policy (zero ambiguity in geometry)
        tie_rate_card = RateCardQ(
            currency="USD",
            items={"SLAB_CONC": RateItemQ("SLAB_CONC", "sqft", 101, Fraction(0, 1), Fraction(0, 1))},
            overhead_rate=Fraction(0, 1),
            profit_rate=Fraction(0, 1),
            tax_rate=Fraction(0, 1),
            mobilization_cents=0,
            rounding_mode="UNSPECIFIED",
        )
        # Rectangle of area 100.5 sqft * 101 cents/sqft = 10150.5 cents (exact half-cent tie!)
        tie_poly = PolygonRegion(
            region_id="RM_TIE",
            sku_code="SLAB_CONC",
            unit="sqft",
            segments=_rect_segments("RT", Fraction(0, 1), Fraction(0, 1), Fraction(201, 2), Fraction(1, 1)),
            layer="slab",
        )
        tie_sheet = BlueprintSheet(
            sheet_id=f"HAZ_TIE_{idx:04d}",
            unit_system="imperial_ft",
            scale_bars=(
                ScaleBar("SB_TIE", PointQ(Fraction(0, 1), Fraction(-5, 1)), PointQ(Fraction(10, 1), Fraction(-5, 1)), Fraction(10, 1), "ft"),
            ),
            polygons=(tie_poly,),
        )
        return (tie_sheet, tie_rate_card, "UNIT_OR_ROUNDING_BOUNDARY")

    # Bucket 6: AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW (Kantorovich failure: non-intersecting grazing arc / out-of-range Bezier)
    if idx % 2 == 0:
        # Line misses circle by 1/1000 unit -> no real root -> h > 1/2 guaranteed!
        bad_arc = CurvedArcFillet(
            arc_id="ARC_MISS",
            sku_code="SLAB_CONC",
            unit=r1.unit,
            center=PointQ(Fraction(10, 1), Fraction(10, 1)),
            radius=Fraction(3, 1),
            line_origin=PointQ(Fraction(10, 1), Fraction(13, 1) + Fraction(1, 1000)),
            line_dir=PointQ(Fraction(1, 1), Fraction(0, 1)),
            init_t=Fraction(1, 10),
            chord_length=Fraction(3, 1),
            arc_role="quarter_fillet_subtract",
        )
        sheet = BlueprintSheet(
            sheet_id=f"HAZ_KANT_{idx:04d}",
            unit_system=base_sheet.unit_system,
            scale_bars=base_sheet.scale_bars,
            polygons=base_sheet.polygons,
            dimension_callouts=base_sheet.dimension_callouts,
            labels=base_sheet.labels,
            curved_arcs=(bad_arc,),
            bezier_walls=(),
            registrations=base_sheet.registrations,
        )
    else:
        # Bezier wall never intersects trim line y = 10 -> no real root -> h > 1/2!
        bad_bez = QuadraticBezierWall(
            curve_id="BEZ_MISS",
            sku_code="SLAB_CONC",
            unit=r1.unit,
            p0=PointQ(Fraction(0, 1), Fraction(0, 1)),
            p1=PointQ(Fraction(5, 1), Fraction(4, 1)),
            p2=PointQ(Fraction(10, 1), Fraction(0, 1)),
            trim_a=Fraction(0, 1),
            trim_b=Fraction(1, 1),
            trim_c=Fraction(-10, 1),
            init_t=Fraction(1, 2),
            area_sign=1,
        )
        sheet = BlueprintSheet(
            sheet_id=f"HAZ_KANT_{idx:04d}",
            unit_system=base_sheet.unit_system,
            scale_bars=base_sheet.scale_bars,
            polygons=base_sheet.polygons,
            dimension_callouts=base_sheet.dimension_callouts,
            labels=base_sheet.labels,
            curved_arcs=(),
            bezier_walls=(bad_bez,),
            registrations=base_sheet.registrations,
        )
    return (sheet, rate_card, "AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW")


def exact_mcnemar_pvalue_str(b: int, c: int) -> tuple[float, str]:
    """Exact two-sided McNemar binomial p-value using exact integer combinatorics (zero scipy)."""
    n = b + c
    if n == 0:
        return (1.0, "1.0")
    k = min(b, c)
    num = sum(math.comb(n, i) for i in range(k + 1)) * 2
    denom = 1 << n
    if num >= denom:
        return (1.0, "1.0")
    # Exact base-10 scientific notation even when p < 1e-308 (float underflow!)
    log10_p = math.log10(num) - n * math.log10(2.0)
    exp10 = math.floor(log10_p)
    mant = 10.0 ** (log10_p - exp10)
    sci = f"{mant:.3e}".split("e")[0] + f"e{exp10:+d}"
    p_float = 0.0 if log10_p < -305.0 else (10.0 ** log10_p)
    return (p_float, sci)


def exact_fisher_one_sided_less_str(a: int, b: int, c: int, d: int) -> tuple[float, str]:
    """Exact Fisher test P(X <= a) for 2x2 table [[a, b], [c, d]] via exact math.comb."""
    r1 = a + b
    r2 = c + d
    c1 = a + c
    total = r1 + r2
    denom = math.comb(total, c1)
    lo = max(0, c1 - r2)
    num = sum(math.comb(r1, x) * math.comb(r2, c1 - x) for x in range(lo, a + 1))
    if num >= denom:
        return (1.0, "1.0")
    log10_p = math.log10(num) - math.log10(denom)
    exp10 = math.floor(log10_p)
    mant = 10.0 ** (log10_p - exp10)
    sci = f"{mant:.3e}".split("e")[0] + f"e{exp10:+d}"
    p_float = 0.0 if log10_p < -305.0 else (10.0 ** log10_p)
    return (p_float, sci)


def holm_adjust_sci(p_sci_list: list[tuple[str, str]]) -> dict[str, str]:
    """Exact Holm-Bonferroni adjustment operating on (name, scientific_str) pairs."""
    parsed: list[tuple[float, str, float, int]] = []
    for name, s in p_sci_list:
        if "e" in s:
            m_str, e_str = s.split("e")
            log10_v = math.log10(float(m_str)) + int(e_str)
        else:
            val = float(s)
            log10_v = 0.0 if val >= 1.0 else math.log10(max(val, 1e-320))
        parsed.append((log10_v, name, 0.0, 0))
    parsed.sort(key=lambda t: t[0])
    m = len(parsed)
    running_max = -1e9
    out: dict[str, str] = {}
    for rank, (log10_v, name, _, _) in enumerate(parsed):
        adj_log10 = log10_v + math.log10(m - rank)
        if adj_log10 > 0.0:
            adj_log10 = 0.0
        if adj_log10 > running_max:
            running_max = adj_log10
        final_log10 = running_max
        if final_log10 >= 0.0:
            out[name] = "1.0"
        else:
            exp10 = math.floor(final_log10)
            mant = 10.0 ** (final_log10 - exp10)
            out[name] = f"{mant:.3f}e{exp10:+d}"
    return out


def run_python_c11_parity(c11_bin: Path, seed: int = 20261214) -> dict[str, Any]:
    """Generate a diverse differential parity stream and verify 100% bit-exact agreement with C11."""
    rng = random.Random(seed + 77)
    cases: list[str] = []
    py_lines: list[str] = []

    # 1. 120 orient2d cases including UTM 10^12 Wilkinson cliffs & all 6 permutations
    for i in range(120):
        base = 10**12 if i < 60 else 0
        ax = base + rng.randint(-50, 50)
        ay = base + rng.randint(-50, 50)
        bx = base + rng.randint(-50, 50)
        by = base + rng.randint(-50, 50)
        cx = base + rng.randint(-50, 50)
        cy = base + rng.randint(-50, 50)
        cases.append(f"ORIENT {ax} {ay} {bx} {by} {cx} {cy}")
        val = orient2d_q(PointQ(ax, ay), PointQ(bx, by), PointQ(cx, cy))
        py_lines.append(f"ORIENT 1 {val.numerator}")

    # 2. 100 segment intersection cases (proper, endpoint, collinear overlap, disjoint)
    isect_map = {"NONE": 0, "PROPER": 1, "ENDPOINT": 2, "COLLINEAR_OVERLAP": 3}
    for i in range(100):
        if i % 4 == 0:
            # Collinear overlap or touch
            ax, ay = rng.randint(0, 10), rng.randint(0, 10)
            dx, dy = rng.randint(1, 5), rng.randint(0, 3)
            t1, t2 = rng.randint(0, 4), rng.randint(2, 8)
            bx, by = ax + dx * 6, ay + dy * 6
            cx, cy = ax + dx * t1, ay + dy * t1
            ex, ey = ax + dx * t2, ay + dy * t2
        else:
            ax, ay = rng.randint(-20, 20), rng.randint(-20, 20)
            bx, by = rng.randint(-20, 20), rng.randint(-20, 20)
            cx, cy = rng.randint(-20, 20), rng.randint(-20, 20)
            ex, ey = rng.randint(-20, 20), rng.randint(-20, 20)
        cases.append(f"ISECT {ax} {ay} {bx} {by} {cx} {cy} {ex} {ey}")
        kind, _ = segments_intersect_q(PointQ(ax, ay), PointQ(bx, by), PointQ(cx, cy), PointQ(ex, ey))
        py_lines.append(f"ISECT 1 {isect_map[kind]}")

    # 3. 60 Shoelace + self-intersection + PIP cases (convex, concave L-shape, bowtie, UTM-shifted)
    pip_map = {"OUTSIDE": 0, "BOUNDARY": 1, "INSIDE": 2}
    for i in range(60):
        off = 10**11 if i % 3 == 0 else 0
        if i % 5 == 0:
            verts = [PointQ(off, off), PointQ(off + 10, off + 10), PointQ(off + 10, off), PointQ(off, off + 10)]
        elif i % 2 == 0:
            # L-shaped concave room
            verts = [
                PointQ(off, off),
                PointQ(off + 20, off),
                PointQ(off + 20, off + 10),
                PointQ(off + 10, off + 10),
                PointQ(off + 10, off + 20),
                PointQ(off, off + 20),
            ]
        else:
            w = rng.randint(5, 30)
            h = rng.randint(5, 30)
            verts = [PointQ(off, off), PointQ(off + w, off), PointQ(off + w, off + h), PointQ(off, off + h)]
        flat = " ".join(f"{v.x.numerator} {v.y.numerator}" for v in verts)
        cases.append(f"SHOELACE {len(verts)} {flat}")
        twice = shoelace_twice_area_q(verts)
        si, _, _ = polygon_is_self_intersecting_q(verts)
        py_lines.append(f"SHOELACE 1 {1 if si else 0} {twice.numerator}")

        qx = off + rng.randint(-2, 22)
        qy = off + rng.randint(-2, 22)
        cases.append(f"PIP {qx} {qy} {len(verts)} {flat}")
        pk = point_in_polygon_winding_q(PointQ(qx, qy), verts)
        py_lines.append(f"PIP 1 {pip_map[pk]}")

    # 4. 60 pairwise polygon overlap cases (adjacent sharing wall, partial overlap, duplicate, nested, disjoint)
    for i in range(60):
        va = [PointQ(0, 0), PointQ(10, 0), PointQ(10, 10), PointQ(0, 10)]
        mode = i % 5
        if mode == 0:
            vb = [PointQ(10, 0), PointQ(20, 0), PointQ(20, 10), PointQ(10, 10)]  # adjacent sharing edge
        elif mode == 1:
            vb = [PointQ(8, 2), PointQ(18, 2), PointQ(18, 12), PointQ(8, 12)]    # partial overlap
        elif mode == 2:
            vb = [PointQ(0, 0), PointQ(10, 0), PointQ(10, 10), PointQ(0, 10)]    # exact duplicate
        elif mode == 3:
            vb = [PointQ(2, 2), PointQ(8, 2), PointQ(8, 8), PointQ(2, 8)]        # strictly nested
        else:
            vb = [PointQ(15, 15), PointQ(25, 15), PointQ(25, 25), PointQ(15, 25)]  # disjoint
        fa = " ".join(f"{v.x.numerator} {v.y.numerator}" for v in va)
        fb = " ".join(f"{v.x.numerator} {v.y.numerator}" for v in vb)
        cases.append(f"OVERLAP {len(va)} {len(vb)} {fa} {fb}")
        ov, _, _ = polygons_overlap_positive_area_q(va, vb)
        py_lines.append(f"OVERLAP 1 {1 if ov else 0}")

    # 5. 40 Kantorovich 1D cases (certified + failing, newton_steps=0 for exact single-point check!)
    kant1d_specs = [
        (Fraction(1, 1), Fraction(0, 1), Fraction(-2, 1), Fraction(577, 408)),
        (Fraction(1, 1), Fraction(0, 1), Fraction(-3, 1), Fraction(1351, 780)),
        (Fraction(1, 1), Fraction(0, 1), Fraction(1, 1), Fraction(1, 1)),
        (Fraction(1, 1), Fraction(-2, 1), Fraction(1, 1), Fraction(3, 2)),
        (Fraction(4, 1), Fraction(-12, 1), Fraction(5, 1), Fraction(51, 100)),
        (Fraction(2, 1), Fraction(0, 1), Fraction(-5, 1), Fraction(158, 100)),
        (Fraction(1, 1), Fraction(0, 1), Fraction(1, 1000), Fraction(1, 100)),
        (Fraction(1, 1), Fraction(-10, 1), Fraction(21, 1), Fraction(299, 100)),
    ]
    for i in range(40):
        a, b, c, x0 = kant1d_specs[i % len(kant1d_specs)]
        if i >= len(kant1d_specs):
            x0 = x0 + Fraction((i % 5) - 2, 1000)
        cases.append(
            f"KANT1D {a.numerator} {a.denominator} {b.numerator} {b.denominator} "
            f"{c.numerator} {c.denominator} {x0.numerator} {x0.denominator}"
        )
        kc = certify_kantorovich_1d_q("P", "1d", a, b, c, x0, newton_steps=0)
        py_lines.append(
            f"KANT1D {1 if kc.certified else 0} 0 {kc.h_value.numerator}/{kc.h_value.denominator}"
        )

    # 6. 20 Kantorovich 2D SO(2) cases (15/30/45 deg certified + bad init)
    kant2d_specs = [
        (1000, 0, 7071, 7071, Fraction(577, 816), Fraction(577, 816)),
        (1000, 0, 8660, 5000, Fraction(1351, 1560), Fraction(1, 2)),
        (1000, 0, 9659, 2588, Fraction(966, 1000), Fraction(259, 1000)),
        (1000, 0, 1000, 0, Fraction(1, 10), Fraction(1, 10)),
    ]
    for i in range(20):
        dpx, dpy, dqx, dqy, c0, s0 = kant2d_specs[i % len(kant2d_specs)]
        cross_pq = Fraction(dpx * dqy - dpy * dqx, 1)
        dot_pq = Fraction(dpx * dqx + dpy * dqy, 1)
        cases.append(
            f"KANT2D {dpx} {dpy} {dqx} {dqy} {c0.numerator} {c0.denominator} {s0.numerator} {s0.denominator}"
        )
        kc = certify_kantorovich_2d_q(
            "P2",
            "2d",
            lambda cv, sv, cr=cross_pq, dt=dot_pq: (cv * cv + sv * sv - 1, cv * cr - sv * dt),
            lambda cv, sv, cr=cross_pq, dt=dot_pq: (2 * cv, 2 * sv, cr, -dt),
            Fraction(4, 1),
            (c0, s0),
            newton_steps=0,
        )
        py_lines.append(
            f"KANT2D {1 if kc.certified else 0} 0 {kc.h_value.numerator}/{kc.h_value.denominator}"
        )

    # 7. 30 Label attachment margin & Quote interval gate cases
    for i in range(30):
        d1 = Fraction(rng.randint(1, 200), 4)
        d2 = d1 + Fraction(rng.randint(0, 60), 4)
        m = Fraction(1, 2)
        cases.append(f"LABELM {d1.numerator} {d1.denominator} {d2.numerator} {d2.denominator} {m.numerator} {m.denominator}")
        amb = distance_diff_within_margin_q(d1, d2, m)
        py_lines.append(f"LABELM 1 {1 if amb else 0}")

    qgate_specs = [
        (Fraction(1001, 10), Fraction(1004, 10), Fraction(1, 1), 0, 1, 100),
        (Fraction(1004, 10), Fraction(1006, 10), Fraction(1, 1), 0, 0, -1),
        (Fraction(2001, 2), Fraction(2001, 2), Fraction(1, 1), 3, 0, -1),
        (Fraction(2000, 1), Fraction(2000, 1), Fraction(1, 1), 3, 1, 2000),
        (Fraction(1000, 1), Fraction(1002, 1), Fraction(1, 1), 0, 0, -1),
        (Fraction(1001, 10), Fraction(1009, 10), Fraction(1, 1), 1, 1, 101),
    ]
    for qlo, qhi, mw, mode, exp_pass, exp_c in qgate_specs:
        cases.append(
            f"QGATE {qlo.numerator} {qlo.denominator} {qhi.numerator} {qhi.denominator} "
            f"{mw.numerator} {mw.denominator} {mode}"
        )
        py_lines.append(f"QGATE {exp_pass} {exp_c}")

    proc = subprocess.run(
        [str(c11_bin), "--parity", "-"],
        input="\n".join(cases) + "\n",
        check=True,
        capture_output=True,
        text=True,
    )

    c11_lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if len(c11_lines) != len(py_lines):
        raise RuntimeError(f"Parity line count mismatch: py={len(py_lines)} vs c11={len(c11_lines)}")

    mismatches: list[str] = []
    for idx, (pl, cl) in enumerate(zip(py_lines, c11_lines)):
        if pl != cl:
            mismatches.append(f"case {idx}: py='{pl}' vs c11='{cl}' (input='{cases[idx]}')")
    if mismatches:
        raise RuntimeError("Python vs C11 parity mismatch:\n" + "\n".join(mismatches[:10]))

    stream_bytes = ("\n".join(py_lines) + "\n").encode("utf-8")
    digest = hashlib.sha256(stream_bytes).hexdigest()
    return {
        "total_parity_cases": len(py_lines),
        "mismatches": 0,
        "stream_sha256": digest,
    }


def run_benchmark(
    n_clean: int = 1000,
    n_hazard: int = 1000,
    seed: int = 20261214,
    c11_bin: Path | None = None,
    c11_bench_n: int = 20000,
) -> dict[str, Any]:
    """Execute the full 2,000-blueprint benchmark comparing exact engine vs naive binary64."""
    rng = random.Random(seed)
    t_start = time.perf_counter()

    clean_certified = 0
    clean_false_alarms = 0
    clean_exact_silent_wrong = 0
    clean_b64_wrong_releases = 0
    clean_b64_false_holds = 0

    hazard_caught_exact_class = 0
    hazard_caught_any = 0
    hazard_exact_silent_wrong = 0
    hazard_b64_silent_wrong = 0
    hazard_b64_abstained = 0

    # Paired McNemar counts over all N = n_clean + n_hazard blueprints:
    # discordant_b: exact WRONG, b64 RIGHT; discordant_c: exact RIGHT, b64 WRONG
    mcnemar_b = 0
    mcnemar_c = 0

    bucket_names = [
        "SCALE_DIM_CONFLICT",
        "WILKINSON_UNCLOSED_GAP",
        "OVERLAPPING_TAKEOFF_REGION",
        "AMBIGUOUS_LABEL_ATTACHMENT",
        "UNPRICED_ELEMENT",
        "UNIT_OR_ROUNDING_BOUNDARY",
        "AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW",
    ]
    bucket_stats: dict[str, dict[str, int]] = {
        name: {"n": 0, "exact_caught": 0, "exact_silent_wrong": 0, "b64_silent_wrong": 0}
        for name in bucket_names
    }

    quote_digest_hasher = hashlib.sha256()

    # 1. Clean blueprints (graded against independent analytic ground-truth oracle!)
    for i in range(n_clean):
        sheet, rate_card, analytic_truth = _build_clean_blueprint(i, rng)
        gt_cents = _independent_analytic_quote_cents(analytic_truth, rate_card)
        ev = evaluate_blueprint_exact(sheet, rate_card)
        b64 = evaluate_blueprint_naive_binary64(sheet, rate_card)

        exact_ok = (ev.status == "CERTIFIED_EXACT" and ev.certified_quote_cents == gt_cents)
        if ev.status == "CERTIFIED_EXACT":
            if ev.certified_quote_cents == gt_cents:
                clean_certified += 1
                quote_digest_hasher.update(f"{sheet.sheet_id}:{ev.certified_quote_cents}\n".encode("utf-8"))
            else:
                clean_exact_silent_wrong += 1
        else:
            clean_false_alarms += 1

        b64_ok = (not b64.abstained) and (b64.emitted_quote_cents == gt_cents)
        if not b64_ok:
            if b64.abstained:
                clean_b64_false_holds += 1
            else:
                clean_b64_wrong_releases += 1
            if exact_ok:
                mcnemar_c += 1
        elif not exact_ok:
            mcnemar_b += 1

    # 2. Planted hazard blueprints (balanced across all 7 hazard classes)
    for i in range(n_hazard):
        bucket = i % len(bucket_names)
        sheet, rate_card, expected_class = _build_hazard_blueprint(i, bucket, rng)
        ev = evaluate_blueprint_exact(sheet, rate_card)
        b64 = evaluate_blueprint_naive_binary64(sheet, rate_card)

        st = bucket_stats[expected_class]
        st["n"] += 1

        exact_caught = (ev.status == "QUARANTINED_AMBIGUOUS") and (expected_class in ev.hazard_classes())
        if ev.status == "QUARANTINED_AMBIGUOUS":
            hazard_caught_any += 1
        if exact_caught:
            hazard_caught_exact_class += 1
            st["exact_caught"] += 1
            quote_digest_hasher.update(f"{sheet.sheet_id}:QUARANTINED:{expected_class}\n".encode("utf-8"))
        else:
            hazard_exact_silent_wrong += 1
            st["exact_silent_wrong"] += 1

        b64_silent_wrong = not b64.abstained
        if b64_silent_wrong:
            hazard_b64_silent_wrong += 1
            st["b64_silent_wrong"] += 1
        else:
            hazard_b64_abstained += 1

        if exact_caught and b64_silent_wrong:
            mcnemar_c += 1
        elif (not exact_caught) and (not b64_silent_wrong):
            mcnemar_b += 1

    py_elapsed_s = time.perf_counter() - t_start
    total_n = n_clean + n_hazard
    total_exact_silent_wrong = clean_exact_silent_wrong + hazard_exact_silent_wrong
    total_b64_wrong_releases = clean_b64_wrong_releases + hazard_b64_silent_wrong
    total_b64_false_holds = clean_b64_false_holds

    # Exact McNemar & Fisher tests + Holm-Bonferroni correction across 8 tests (overall + 7 buckets)
    raw_p_list: list[tuple[str, str]] = []
    _, overall_mcnemar_sci = exact_mcnemar_pvalue_str(mcnemar_b, mcnemar_c)
    _, overall_fisher_sci = exact_fisher_one_sided_less_str(
        total_exact_silent_wrong,
        total_n - total_exact_silent_wrong,
        total_b64_wrong_releases,
        total_n - total_b64_wrong_releases,
    )
    raw_p_list.append(("overall_silent_wrong_mcnemar", overall_mcnemar_sci))
    bucket_p_raw: dict[str, str] = {}
    for name in bucket_names:
        st = bucket_stats[name]
        _, p_sci = exact_mcnemar_pvalue_str(st["exact_silent_wrong"], st["b64_silent_wrong"])
        bucket_p_raw[name] = p_sci
        raw_p_list.append((f"bucket_{name}", p_sci))
    holm_map = holm_adjust_sci(raw_p_list)

    c11_bench: dict[str, Any] = {}
    if c11_bin is not None and c11_bin.exists():
        proc = subprocess.run(
            [str(c11_bin), "--bench", str(c11_bench_n)],
            check=True,
            capture_output=True,
            text=True,
        )
        c11_bench = json.loads(proc.stdout.strip())

    precision = (
        hazard_caught_exact_class / (hazard_caught_exact_class + clean_false_alarms)
        if (hazard_caught_exact_class + clean_false_alarms) > 0
        else 1.0
    )
    recall = hazard_caught_exact_class / n_hazard if n_hazard > 0 else 1.0

    return {
        "seed": seed,
        "total_blueprints": total_n,
        "n_clean": n_clean,
        "n_hazard": n_hazard,
        "exact_engine": {
            "clean_certified": clean_certified,
            "clean_false_alarms": clean_false_alarms,
            "false_alarm_rate_pct": round(100.0 * clean_false_alarms / n_clean, 4),
            "hazard_caught_exact_class": hazard_caught_exact_class,
            "hazard_caught_any": hazard_caught_any,
            "silent_wrong_quotes": total_exact_silent_wrong,
            "wrong_releases": total_exact_silent_wrong,
            "false_holds": clean_false_alarms,
            "silent_wrong_rate_pct": round(100.0 * total_exact_silent_wrong / total_n, 4),
            "precision_pct": round(100.0 * precision, 4),
            "recall_pct": round(100.0 * recall, 4),
            "python_elapsed_s": round(py_elapsed_s, 4),
            "python_blueprints_per_sec": round(total_n / max(py_elapsed_s, 1e-9), 2),
        },
        "naive_binary64_baseline": {
            "clean_wrong_releases": clean_b64_wrong_releases,
            "clean_false_holds": clean_b64_false_holds,
            "hazard_silent_wrong_quotes": hazard_b64_silent_wrong,
            "hazard_abstained": hazard_b64_abstained,
            "wrong_releases": total_b64_wrong_releases,
            "false_holds": total_b64_false_holds,
            "total_silent_wrong_quotes": total_b64_wrong_releases,
            "silent_wrong_rate_pct": round(100.0 * total_b64_wrong_releases / total_n, 4),
        },
        "statistics": {
            "mcnemar_discordant_exact_wrong_b64_right": mcnemar_b,
            "mcnemar_discordant_exact_right_b64_wrong": mcnemar_c,
            "overall_mcnemar_p_raw": overall_mcnemar_sci,
            "overall_mcnemar_p_holm": holm_map["overall_silent_wrong_mcnemar"],
            "overall_fisher_p_raw": overall_fisher_sci,
            "bucket_p_raw": bucket_p_raw,
            "bucket_p_holm": {name: holm_map[f"bucket_{name}"] for name in bucket_names},
        },
        "per_hazard_class": bucket_stats,
        "c11_throughput_bench": c11_bench,
        "verdict_stream_sha256": quote_digest_hasher.hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 2,000-blueprint benchmark and C11 parity verification")
    parser.add_argument("--c11-bin", type=Path, default=None, help="Path to compiled C11 exact driver binary")
    parser.add_argument("--out-summary", type=Path, default=None, help="Optional JSON output path for benchmark summary")
    parser.add_argument("--out-parity", type=Path, default=None, help="Optional JSON output path for parity digest")
    parser.add_argument("--n-clean", type=int, default=1000)
    parser.add_argument("--n-hazard", type=int, default=1000)
    parser.add_argument("--c11-bench-n", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=20261214)
    args = parser.parse_args()

    summary = run_benchmark(
        n_clean=args.n_clean,
        n_hazard=args.n_hazard,
        seed=args.seed,
        c11_bin=args.c11_bin,
        c11_bench_n=args.c11_bench_n,
    )

    if summary["exact_engine"]["silent_wrong_quotes"] != 0:
        raise RuntimeError(f"Exact engine emitted silent wrong quotes: {summary['exact_engine']['silent_wrong_quotes']}")
    if summary["exact_engine"]["clean_false_alarms"] != 0:
        raise RuntimeError(f"Exact engine emitted false alarms on clean sheets: {summary['exact_engine']['clean_false_alarms']}")

    if args.out_summary is not None:
        args.out_summary.parent.mkdir(parents=True, exist_ok=True)
        args.out_summary.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if args.c11_bin is not None:
        parity = run_python_c11_parity(args.c11_bin, seed=args.seed)
        if args.out_parity is not None:
            args.out_parity.parent.mkdir(parents=True, exist_ok=True)
            args.out_parity.write_text(json.dumps(parity, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(
            f"PARITY_PASS: {parity['total_parity_cases']} cases, 0 mismatches, "
            f"sha256={parity['stream_sha256']}"
        )

    ex = summary["exact_engine"]
    b64 = summary["naive_binary64_baseline"]
    st = summary["statistics"]
    print(
        f"BENCHMARK_PASS: exact wrong_releases={ex['wrong_releases']}/{summary['total_blueprints']} "
        f"false_holds={ex['false_holds']} vs binary64 wrong_releases={b64['wrong_releases']}"
        f"/{summary['total_blueprints']} ({b64['silent_wrong_rate_pct']:.2f}%) "
        f"false_holds={b64['false_holds']}, precision={ex['precision_pct']:.2f}%, "
        f"recall={ex['recall_pct']:.2f}%, p_holm={st['overall_mcnemar_p_holm']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
