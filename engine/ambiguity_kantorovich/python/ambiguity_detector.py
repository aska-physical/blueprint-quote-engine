"""Fail-closed 6-class blueprint ambiguity detector and exact interval quote engine.

Zero silent wrong quotes: every vector blueprint either receives a certified
exact-cent total backed by exact rational geometry + Kantorovich contraction
certificates, or halts cleanly with minimal structured AmbiguityCertificates
and concrete civil-engineer review questions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from .exact_geometry import (
    check_segment_chain_closure_q,
    orient2d_q,
    dist_sq_q,
    distance_diff_within_margin_q,
    point_to_segment_dist_sq_q,
    polygon_is_self_intersecting_q,
    polygons_overlap_positive_area_q,
    shoelace_twice_area_q,
    wilkinson_polygon_proximity_q,
)
from .kantorovich import (
    KantorovichCertificate,
    certify_arc_fillet_line_intersection_q,
    certify_bezier_wall_line_intersection_q,
    certify_rigid_registration_q,
)
from .schema import BlueprintSheet, PointQ, PolygonRegion, RateCardQ, SegmentQ

# Exact rational conversion factors to sheet base linear unit (ft for imperial_ft, m for metric_m)
_IMPERIAL_LINEAR_TO_FT: dict[str, Fraction] = {
    "ft": Fraction(1, 1),
    "lf": Fraction(1, 1),
    "in": Fraction(1, 12),
    "yd": Fraction(3, 1),
}
_METRIC_LINEAR_TO_M: dict[str, Fraction] = {
    "m": Fraction(1, 1),
    "cm": Fraction(1, 100),
    "mm": Fraction(1, 1000),
}
_IMPERIAL_AREA_VOL_UNITS = frozenset({"sqft", "cuft", "lf", "ft", "ea"})
_METRIC_AREA_VOL_UNITS = frozenset({"m2", "m3", "m", "ea"})


@dataclass(frozen=True)
class AmbiguityCertificate:
    """Minimal structured witness for a detected quoting hazard."""

    hazard_class: str
    element_ids: tuple[str, ...]
    witness_coords_q: tuple[PointQ, ...]
    numeric_witness: dict[str, str]
    engineer_question: str


@dataclass(frozen=True)
class BlueprintEvaluation:
    """Complete fail-closed evaluation verdict for a blueprint sheet."""

    sheet_id: str
    status: str  # "CERTIFIED_EXACT" or "QUARANTINED_AMBIGUOUS"
    certified_quote_cents: int | None
    quote_min_cents_q: Fraction | None
    quote_max_cents_q: Fraction | None
    ambiguities: tuple[AmbiguityCertificate, ...] = ()
    kantorovich_certs: tuple[KantorovichCertificate, ...] = ()
    sku_quantities_q: dict[str, tuple[Fraction, Fraction]] = field(default_factory=dict)

    def hazard_classes(self) -> set[str]:
        return {a.hazard_class for a in self.ambiguities}


def _frac_str(q: Fraction) -> str:
    return f"{q.numerator}/{q.denominator}"


def _round_half_up_cent(q: Fraction) -> int:
    """Exact half-up rounding to integer cents (zero float)."""
    if q < 0:
        raise ValueError("Cannot round negative quote cents")
    return (2 * q.numerator + q.denominator) // (2 * q.denominator)


def _round_half_even_cent(q: Fraction) -> int:
    """Exact banker's half-to-even rounding to integer cents (zero float)."""
    if q < 0:
        raise ValueError("Cannot round negative quote cents")
    floor_val = q.numerator // q.denominator
    rem = q.numerator % q.denominator
    twice_rem = 2 * rem
    if twice_rem < q.denominator:
        return floor_val
    if twice_rem > q.denominator:
        return floor_val + 1
    return floor_val if (floor_val % 2 == 0) else floor_val + 1


def _round_ceil_cent(q: Fraction) -> int:
    """Exact ceiling to integer cents (zero float)."""
    if q < 0:
        raise ValueError("Cannot round negative quote cents")
    return (q.numerator + q.denominator - 1) // q.denominator


def _round_with_mode(q: Fraction, mode: str) -> int:
    if mode == "half_up_cent":
        return _round_half_up_cent(q)
    if mode == "ceil_cent":
        return _round_ceil_cent(q)
    if mode == "half_even_cent":
        return _round_half_even_cent(q)
    raise ValueError(f"Unknown rounding mode: {mode}")


def _linear_to_sheet_unit_factor(unit: str, unit_system: str) -> Fraction | None:
    if unit_system == "imperial_ft":
        return _IMPERIAL_LINEAR_TO_FT.get(unit)
    if unit_system == "metric_m":
        return _METRIC_LINEAR_TO_M.get(unit)
    return None


def _unit_compatible_with_system(unit: str, unit_system: str) -> bool:
    if unit_system == "imperial_ft":
        return unit in _IMPERIAL_AREA_VOL_UNITS
    if unit_system == "metric_m":
        return unit in _METRIC_AREA_VOL_UNITS
    return False


def _polygon_vertices(poly: PolygonRegion) -> list[PointQ]:
    return [seg.p0 for seg in poly.segments]


def _min_dist_sq_point_to_polygon(p: PointQ, poly: PolygonRegion) -> Fraction:
    best: Fraction | None = None
    for seg in poly.segments:
        d2 = point_to_segment_dist_sq_q(p, seg.p0, seg.p1)
        if best is None or d2 < best:
            best = d2
    if best is None:
        return Fraction(10**18, 1)
    return best


def evaluate_blueprint_exact(sheet: BlueprintSheet, rate_card: RateCardQ) -> BlueprintEvaluation:
    """Audit a blueprint across all 6 ambiguity classes + Kantorovich bounds and price fail-closed."""
    ambiguities: list[AmbiguityCertificate] = []
    kantorovich_certs: list[KantorovichCertificate] = []

    # ------------------------------------------------------------------
    # Class 6a: Sheet-level unit system validation
    # ------------------------------------------------------------------
    unit_system_valid = sheet.unit_system in ("imperial_ft", "metric_m")
    if not unit_system_valid:
        ambiguities.append(
            AmbiguityCertificate(
                hazard_class="UNIT_OR_ROUNDING_BOUNDARY",
                element_ids=(sheet.sheet_id,),
                witness_coords_q=(),
                numeric_witness={"unit_system": sheet.unit_system},
                engineer_question=(
                    f"Sheet {sheet.sheet_id} declares ambiguous or mixed unit system "
                    f"'{sheet.unit_system}'. Confirm whether imperial feet or metric metres govern."
                ),
            )
        )

    # ------------------------------------------------------------------
    # Class 1: Scale-bar consistency & dimension-callout conflict audit
    # ------------------------------------------------------------------
    scale_sq_q: Fraction | None = None
    if sheet.not_to_scale:
        ambiguities.append(
            AmbiguityCertificate(
                hazard_class="SCALE_DIM_CONFLICT",
                element_ids=(sheet.sheet_id,),
                witness_coords_q=(),
                numeric_witness={"not_to_scale": "true"},
                engineer_question=(
                    f"Sheet {sheet.sheet_id} is marked NTS (Not To Scale). Confirm scaled drawing "
                    f"or governing dimension schedule before quoting."
                ),
            )
        )
    elif not sheet.scale_bars:
        ambiguities.append(
            AmbiguityCertificate(
                hazard_class="SCALE_DIM_CONFLICT",
                element_ids=(sheet.sheet_id,),
                witness_coords_q=(),
                numeric_witness={"scale_bars": "0"},
                engineer_question=(
                    f"Sheet {sheet.sheet_id} has no vector scale bar. Provide a verified scale bar "
                    f"or governing scale ratio before releasing a quote."
                ),
            )
        )
    else:
        for bar in sheet.scale_bars:
            vec_sq = dist_sq_q(bar.p0, bar.p1)
            conv = _linear_to_sheet_unit_factor(bar.declared_unit, sheet.unit_system) if unit_system_valid else None
            if unit_system_valid and conv is None:
                ambiguities.append(
                    AmbiguityCertificate(
                        hazard_class="UNIT_OR_ROUNDING_BOUNDARY",
                        element_ids=(bar.bar_id,),
                        witness_coords_q=(bar.p0, bar.p1),
                        numeric_witness={"bar_unit": bar.declared_unit, "sheet_unit_system": sheet.unit_system},
                        engineer_question=(
                            f"Scale bar {bar.bar_id} uses unit '{bar.declared_unit}', incompatible with "
                            f"sheet unit system '{sheet.unit_system}'. Confirm governing units."
                        ),
                    )
                )
                continue
            if vec_sq <= 0 or bar.declared_length <= 0:
                ambiguities.append(
                    AmbiguityCertificate(
                        hazard_class="SCALE_DIM_CONFLICT",
                        element_ids=(bar.bar_id,),
                        witness_coords_q=(bar.p0, bar.p1),
                        numeric_witness={
                            "vec_len_sq": _frac_str(vec_sq),
                            "declared_length": _frac_str(bar.declared_length),
                        },
                        engineer_question=(
                            f"Scale bar {bar.bar_id} has degenerate vector or declared length. "
                            f"Confirm true sheet scale."
                        ),
                    )
                )
                continue
            real_len = bar.declared_length * (conv if conv is not None else Fraction(1, 1))
            bar_scale_sq = (real_len * real_len) / vec_sq
            if scale_sq_q is None:
                scale_sq_q = bar_scale_sq
            elif bar_scale_sq != scale_sq_q:
                ambiguities.append(
                    AmbiguityCertificate(
                        hazard_class="SCALE_DIM_CONFLICT",
                        element_ids=(sheet.scale_bars[0].bar_id, bar.bar_id),
                        witness_coords_q=(bar.p0, bar.p1),
                        numeric_witness={
                            "primary_scale_sq": _frac_str(scale_sq_q),
                            "conflicting_scale_sq": _frac_str(bar_scale_sq),
                        },
                        engineer_question=(
                            f"Scale bars {sheet.scale_bars[0].bar_id} and {bar.bar_id} disagree on "
                            f"exact sheet scale ({_frac_str(scale_sq_q)} vs {_frac_str(bar_scale_sq)}). "
                            f"Confirm which scale bar governs."
                        ),
                    )
                )

    if scale_sq_q is not None and unit_system_valid:
        for callout in sheet.dimension_callouts:
            conv = _linear_to_sheet_unit_factor(callout.unit, sheet.unit_system)
            if conv is None:
                ambiguities.append(
                    AmbiguityCertificate(
                        hazard_class="UNIT_OR_ROUNDING_BOUNDARY",
                        element_ids=(callout.callout_id, callout.segment_id),
                        witness_coords_q=(callout.p0, callout.p1),
                        numeric_witness={"callout_unit": callout.unit, "sheet_unit_system": sheet.unit_system},
                        engineer_question=(
                            f"Dimension callout {callout.callout_id} on {callout.segment_id} is in "
                            f"'{callout.unit}', conflicting with sheet system '{sheet.unit_system}'."
                        ),
                    )
                )
                continue
            if callout.printed_length <= 0 or callout.tolerance < 0:
                ambiguities.append(
                    AmbiguityCertificate(
                        hazard_class="SCALE_DIM_CONFLICT",
                        element_ids=(callout.callout_id, callout.segment_id),
                        witness_coords_q=(callout.p0, callout.p1),
                        numeric_witness={"printed_length": _frac_str(callout.printed_length)},
                        engineer_question=(
                            f"Dimension callout {callout.callout_id} has non-positive printed length "
                            f"or negative tolerance. Confirm dimension on sheet."
                        ),
                    )
                )
                continue
            printed_base = callout.printed_length * conv
            tol_base = callout.tolerance * conv
            lo_len = printed_base - tol_base
            if lo_len < 0:
                lo_len = Fraction(0, 1)
            hi_len = printed_base + tol_base
            measured_sq = scale_sq_q * dist_sq_q(callout.p0, callout.p1)
            if measured_sq < lo_len * lo_len or measured_sq > hi_len * hi_len:
                ambiguities.append(
                    AmbiguityCertificate(
                        hazard_class="SCALE_DIM_CONFLICT",
                        element_ids=(callout.callout_id, callout.segment_id),
                        witness_coords_q=(callout.p0, callout.p1),
                        numeric_witness={
                            "measured_len_sq": _frac_str(measured_sq),
                            "printed_len": _frac_str(printed_base),
                            "tol": _frac_str(tol_base),
                        },
                        engineer_question=(
                            f"Callout {callout.callout_id} on {callout.segment_id} prints "
                            f"{_frac_str(printed_base)} (tol +/-{_frac_str(tol_base)}), disagreeing "
                            f"with vector length squared {_frac_str(measured_sq)} under the sheet scale bar. "
                            f"Confirm whether the printed callout or the vector geometry governs."
                        ),
                    )
                )

    # ------------------------------------------------------------------
    # Class 2 & Class 3: Polygon closure, Wilkinson gaps, self-intersection & pairwise overlap
    # ------------------------------------------------------------------
    valid_closed_polygons: list[tuple[PolygonRegion, list[PointQ], Fraction]] = []
    for poly in sheet.polygons:
        gaps = check_segment_chain_closure_q(poly.segments)
        if gaps:
            idx, nxt, end_pt, start_pt, gap_sq = gaps[0]
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="WILKINSON_UNCLOSED_GAP",
                    element_ids=(poly.region_id, poly.segments[idx].seg_id, poly.segments[nxt].seg_id),
                    witness_coords_q=(end_pt, start_pt),
                    numeric_witness={"gap_sq": _frac_str(gap_sq)},
                    engineer_question=(
                        f"Region {poly.region_id} has an unclosed boundary gap (squared gap "
                        f"{_frac_str(gap_sq)}) between {poly.segments[idx].seg_id} and "
                        f"{poly.segments[nxt].seg_id}. Confirm whether these walls close a takeoff slab "
                        f"or bound an open passage."
                    ),
                )
            )
            continue

        verts = _polygon_vertices(poly)
        self_int, witness_pt, edge_pair = polygon_is_self_intersecting_q(verts)
        if self_int:
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="OVERLAPPING_TAKEOFF_REGION",
                    element_ids=(poly.region_id,),
                    witness_coords_q=(witness_pt,) if witness_pt is not None else (),
                    numeric_witness={"edge_pair": str(edge_pair)},
                    engineer_question=(
                        f"Region {poly.region_id} is self-intersecting at edge pair {edge_pair}. "
                        f"Separate into clean non-overlapping polygons before pricing."
                    ),
                )
            )
            continue

        twice_area = shoelace_twice_area_q(verts)
        if twice_area == 0:
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="OVERLAPPING_TAKEOFF_REGION",
                    element_ids=(poly.region_id,),
                    witness_coords_q=(verts[0],),
                    numeric_witness={"twice_area": "0/1"},
                    engineer_question=(
                        f"Region {poly.region_id} collapses to zero signed area. Confirm geometry."
                    ),
                )
            )
            continue

        wilk_hit, wilk_pt, wilk_reason, wilk_metric = wilkinson_polygon_proximity_q(
            verts, sheet.wilkinson_gap_tol, sheet.wilkinson_collinear_tol
        )
        if wilk_hit:
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="WILKINSON_UNCLOSED_GAP",
                    element_ids=(poly.region_id,),
                    witness_coords_q=(wilk_pt,) if wilk_pt is not None else (),
                    numeric_witness={"reason": wilk_reason, "metric_sq": _frac_str(wilk_metric)},
                    engineer_question=(
                        f"Region {poly.region_id} triggers a near-degenerate topological clearance "
                        f"({wilk_reason}, squared metric {_frac_str(wilk_metric)}). Confirm whether "
                        f"this boundary pinches or merges into an adjacent zone."
                    ),
                )
            )
            continue

        valid_closed_polygons.append((poly, verts, abs(twice_area) / 2))

    # Pairwise overlap & inter-polygon Wilkinson near-touching gap check
    pinch_tol_sq = sheet.wilkinson_gap_tol * sheet.wilkinson_gap_tol
    num_valid = len(valid_closed_polygons)
    for i in range(num_valid):
        poly_a, verts_a, _ = valid_closed_polygons[i]
        for j in range(i + 1, num_valid):
            poly_b, verts_b, _ = valid_closed_polygons[j]
            if poly_a.layer == poly_b.layer:
                overlaps, witness_pt, reason = polygons_overlap_positive_area_q(verts_a, verts_b)
                if overlaps:
                    ambiguities.append(
                        AmbiguityCertificate(
                            hazard_class="OVERLAPPING_TAKEOFF_REGION",
                            element_ids=(poly_a.region_id, poly_b.region_id),
                            witness_coords_q=(witness_pt,) if witness_pt is not None else (),
                            numeric_witness={"reason": reason},
                            engineer_question=(
                                f"Takeoff regions {poly_a.region_id} and {poly_b.region_id} on layer "
                                f"'{poly_a.layer}' overlap ({reason}), risking double-counted area. "
                                f"Confirm exact zone split before pricing."
                            ),
                        )
                    )
                    continue
                # Check microscopic non-zero inter-polygon gap (e.g. near-touching
                # gap binary64 snaps). Both directions: vertices of each polygon
                # against edges of the other, so the verdict cannot depend on
                # which room is listed first.
                found_inter_gap = False
                for verts_src, poly_dst in ((verts_a, poly_b), (verts_b, poly_a)):
                    for v in verts_src:
                        for seg_dst in poly_dst.segments:
                            d2 = point_to_segment_dist_sq_q(v, seg_dst.p0, seg_dst.p1)
                            if 0 < d2 <= pinch_tol_sq:
                                ambiguities.append(
                                    AmbiguityCertificate(
                                        hazard_class="WILKINSON_UNCLOSED_GAP",
                                        element_ids=(poly_a.region_id, poly_b.region_id),
                                        witness_coords_q=(v, seg_dst.p0, seg_dst.p1),
                                        numeric_witness={"inter_polygon_gap_sq": _frac_str(d2)},
                                        engineer_question=(
                                            f"Regions {poly_a.region_id} and {poly_b.region_id} have a "
                                            f"microscopic gap (squared distance {_frac_str(d2)}). Confirm "
                                            f"whether these slabs abut cleanly or contain an expansion joint."
                                        ),
                                    )
                                )
                                found_inter_gap = True
                                break
                        if found_inter_gap:
                            break
                    if found_inter_gap:
                        break

    # ------------------------------------------------------------------
    # Class 4: Ambiguous label-to-geometry attachment
    # ------------------------------------------------------------------
    poly_by_id: dict[str, PolygonRegion] = {p.region_id: p for p in sheet.polygons}
    seg_by_id: dict[str, SegmentQ] = {}
    for p in sheet.polygons:
        for seg in p.segments:
            seg_by_id[seg.seg_id] = seg

    max_rad_sq = sheet.label_max_radius * sheet.label_max_radius
    for label in sheet.labels:
        if label.bound_element_id is not None:
            continue
        candidate_dists: list[tuple[Fraction, str]] = []
        target_ids = label.candidate_ids if label.candidate_ids else tuple(poly_by_id.keys())
        for cid in target_ids:
            if cid in seg_by_id:
                seg = seg_by_id[cid]
                d2 = point_to_segment_dist_sq_q(label.anchor, seg.p0, seg.p1)
                candidate_dists.append((d2, cid))
            elif cid in poly_by_id:
                d2 = _min_dist_sq_point_to_polygon(label.anchor, poly_by_id[cid])
                candidate_dists.append((d2, cid))
        candidate_dists.sort(key=lambda pair: (pair[0], pair[1]))

        if not candidate_dists or candidate_dists[0][0] > max_rad_sq:
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="AMBIGUOUS_LABEL_ATTACHMENT",
                    element_ids=(label.label_id,),
                    witness_coords_q=(label.anchor,),
                    numeric_witness={
                        "nearest_dist_sq": _frac_str(candidate_dists[0][0]) if candidate_dists else "inf",
                        "max_radius_sq": _frac_str(max_rad_sq),
                    },
                    engineer_question=(
                        f"Callout label {label.label_id} ('{label.text}') is unattached to any "
                        f"nearby wall or zone within radius {_frac_str(sheet.label_max_radius)}. "
                        f"Confirm which element this callout specifies."
                    ),
                )
            )
            continue

        if len(candidate_dists) >= 2:
            d1_sq, id1 = candidate_dists[0]
            d2_sq, id2 = candidate_dists[1]
            if distance_diff_within_margin_q(d1_sq, d2_sq, sheet.label_attach_margin):
                ambiguities.append(
                    AmbiguityCertificate(
                        hazard_class="AMBIGUOUS_LABEL_ATTACHMENT",
                        element_ids=(label.label_id, id1, id2),
                        witness_coords_q=(label.anchor,),
                        numeric_witness={
                            "d1_sq": _frac_str(d1_sq),
                            "d2_sq": _frac_str(d2_sq),
                            "margin": _frac_str(sheet.label_attach_margin),
                        },
                        engineer_question=(
                            f"Callout label {label.label_id} ('{label.text}') sits within margin "
                            f"{_frac_str(sheet.label_attach_margin)} between {id1} (d^2={_frac_str(d1_sq)}) "
                            f"and {id2} (d^2={_frac_str(d2_sq)}). Confirm which element owns this spec."
                        ),
                    )
                )

    # ------------------------------------------------------------------
    # Rigid Registration & Curved Primitive Exact Kantorovich Certification
    # ------------------------------------------------------------------
    for reg in sheet.registrations:
        rot_cert, scale_cert, _k_bounds, check3_ok = certify_rigid_registration_q(reg)
        kantorovich_certs.append(rot_cert)
        kantorovich_certs.append(scale_cert)
        if not (rot_cert.certified and scale_cert.certified):
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW",
                    element_ids=(reg.reg_id,),
                    witness_coords_q=(reg.p1, reg.p2, reg.q1, reg.q2),
                    numeric_witness={
                        "rot_h": _frac_str(rot_cert.h_value),
                        "scale_h": _frac_str(scale_cert.h_value),
                        "rot_reason": rot_cert.reason,
                        "scale_reason": scale_cert.reason,
                    },
                    engineer_question=(
                        f"Rotated wing registration {reg.reg_id} failed exact Kantorovich contraction "
                        f"({rot_cert.reason} / {scale_cert.reason}). Verify control anchors."
                    ),
                )
            )
        elif not check3_ok:
            transverse_unverified = (
                reg.check_p3 is None
                or reg.check_q3 is None
                or orient2d_q(reg.p1, reg.p2, reg.check_p3) == 0
                or orient2d_q(reg.q1, reg.q2, reg.check_q3) == 0
            )
            if transverse_unverified:
                reason = "TRANSVERSE_CALIBRATION_UNVERIFIED"
                question = (
                    f"Rotated registration {reg.reg_id} has no valid noncollinear 3rd anchor "
                    f"pair, so transverse scale is unverified and a sheared or anisotropic "
                    f"scan cannot be ruled out. Supply a 3rd anchor off the baseline on "
                    f"both sheets before quoting."
                )
            else:
                reason = "ANISOTROPIC_OR_SHEARED_REGISTRATION_CHECK3"
                question = (
                    f"Rotated registration {reg.reg_id} fails 3rd anchor consistency beyond "
                    f"tolerance {_frac_str(reg.check_tol)}, indicating scan shear or scale distortion."
                )
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="SCALE_DIM_CONFLICT",
                    element_ids=(reg.reg_id,),
                    witness_coords_q=(reg.check_p3, reg.check_q3) if reg.check_p3 and reg.check_q3 else (),
                    numeric_witness={"reason": reason},
                    engineer_question=question,
                )
            )

    sku_intervals: dict[str, tuple[Fraction, Fraction]] = {}

    def _accumulate_sku(elem_id: str, sku_code: str, elem_unit: str, q_lo: Fraction, q_hi: Fraction) -> None:
        # Class 5: Missing / unmapped SKU — fail closed, NEVER $0.00!
        if not sku_code or sku_code not in rate_card.items:
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="UNPRICED_ELEMENT",
                    element_ids=(elem_id,),
                    witness_coords_q=(),
                    numeric_witness={"sku_code": sku_code or "<MISSING>"},
                    engineer_question=(
                        f"Takeoff element {elem_id} references unmapped SKU '{sku_code}'. "
                        f"Add an approved unit rate to the rate card before quoting."
                    ),
                )
            )
            return
        rate_item = rate_card.items[sku_code]
        # Class 6b: Unit mismatch against rate card or sheet unit system
        if elem_unit != rate_item.unit or (unit_system_valid and not _unit_compatible_with_system(elem_unit, sheet.unit_system)):
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="UNIT_OR_ROUNDING_BOUNDARY",
                    element_ids=(elem_id,),
                    witness_coords_q=(),
                    numeric_witness={
                        "element_unit": elem_unit,
                        "rate_card_unit": rate_item.unit,
                        "sheet_unit_system": sheet.unit_system,
                    },
                    engineer_question=(
                        f"Element {elem_id} (SKU {sku_code}) uses unit '{elem_unit}', conflicting with "
                        f"rate card unit '{rate_item.unit}' or sheet system '{sheet.unit_system}'."
                    ),
                )
            )
            return
        prev_lo, prev_hi = sku_intervals.get(sku_code, (Fraction(0, 1), Fraction(0, 1)))
        sku_intervals[sku_code] = (prev_lo + q_lo, prev_hi + q_hi)

    # Accumulate polygon quantities in sheet physical units (area * scale^2 * thickness)
    eff_scale_sq = scale_sq_q if scale_sq_q is not None else Fraction(1, 1)
    for poly, _verts, area_vec in valid_closed_polygons:
        qty_phys = area_vec * eff_scale_sq * poly.thickness_q
        _accumulate_sku(poly.region_id, poly.sku_code, poly.unit, qty_phys, qty_phys)

    # Accumulate Kantorovich-certified circular arc fillets
    for arc in sheet.curved_arcs:
        cert, (a_lo, a_hi) = certify_arc_fillet_line_intersection_q(arc)
        kantorovich_certs.append(cert)
        if not cert.certified:
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW",
                    element_ids=(arc.arc_id,),
                    witness_coords_q=(arc.center, arc.line_origin),
                    numeric_witness={"h": _frac_str(cert.h_value), "reason": cert.reason},
                    engineer_question=(
                        f"Circular arc fillet {arc.arc_id} failed exact Kantorovich contraction "
                        f"({cert.reason}, h={_frac_str(cert.h_value)}). Inspect arc tangency."
                    ),
                )
            )
            continue
        _accumulate_sku(arc.arc_id, arc.sku_code, arc.unit, a_lo * eff_scale_sq, a_hi * eff_scale_sq)

    # Accumulate Kantorovich-certified quadratic Bezier walls
    for wall in sheet.bezier_walls:
        cert, (a_lo, a_hi) = certify_bezier_wall_line_intersection_q(wall)
        kantorovich_certs.append(cert)
        if not cert.certified:
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW",
                    element_ids=(wall.curve_id,),
                    witness_coords_q=(wall.p0, wall.p1, wall.p2),
                    numeric_witness={"h": _frac_str(cert.h_value), "reason": cert.reason},
                    engineer_question=(
                        f"Quadratic Bezier wall {wall.curve_id} failed exact Kantorovich trim "
                        f"certification ({cert.reason}, h={_frac_str(cert.h_value)}). Verify curve intersection."
                    ),
                )
            )
            continue
        _accumulate_sku(wall.curve_id, wall.sku_code, wall.unit, a_lo * eff_scale_sq, a_hi * eff_scale_sq)

    # Also validate SKU & units on any unclosed/overlapping polygons so multi-hazard sheets report completely
    valid_ids = {p.region_id for p, _, _ in valid_closed_polygons}
    for poly in sheet.polygons:
        if poly.region_id not in valid_ids:
            if not poly.sku_code or poly.sku_code not in rate_card.items:
                ambiguities.append(
                    AmbiguityCertificate(
                        hazard_class="UNPRICED_ELEMENT",
                        element_ids=(poly.region_id,),
                        witness_coords_q=(),
                        numeric_witness={"sku_code": poly.sku_code or "<MISSING>"},
                        engineer_question=(
                            f"Takeoff element {poly.region_id} references unmapped SKU '{poly.sku_code}'."
                        ),
                    )
                )

    if not sku_intervals:
        if not ambiguities:
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW",
                    element_ids=(sheet.sheet_id,),
                    witness_coords_q=(),
                    numeric_witness={"priced_skus": "0"},
                    engineer_question=f"Sheet {sheet.sheet_id} produced zero priced takeoff quantities.",
                )
            )
        return BlueprintEvaluation(
            sheet_id=sheet.sheet_id,
            status="QUARANTINED_AMBIGUOUS",
            certified_quote_cents=None,
            quote_min_cents_q=None,
            quote_max_cents_q=None,
            ambiguities=tuple(ambiguities),
            kantorovich_certs=tuple(kantorovich_certs),
            sku_quantities_q=sku_intervals,
        )

    # ------------------------------------------------------------------
    # Exact Fail-Closed Interval Quote Rollup [Q_min, Q_max]
    # ------------------------------------------------------------------
    direct_min = Fraction(0, 1)
    direct_max = Fraction(0, 1)
    for sku_code, (q_lo, q_hi) in sorted(sku_intervals.items()):
        if q_lo <= 0 or q_hi < q_lo:
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW",
                    element_ids=(sku_code,),
                    witness_coords_q=(),
                    numeric_witness={"qty_lo": _frac_str(q_lo), "qty_hi": _frac_str(q_hi)},
                    engineer_question=(
                        f"Net takeoff quantity interval for SKU {sku_code} is non-positive or inverted "
                        f"[{_frac_str(q_lo)}, {_frac_str(q_hi)}]. Confirm deductions."
                    ),
                )
            )
            continue
        item = rate_card.items[sku_code]
        bill_lo = q_lo if q_lo >= item.min_billable_qty else item.min_billable_qty
        bill_hi = q_hi if q_hi >= item.min_billable_qty else item.min_billable_qty
        factor = Fraction(item.rate_cents, 1) * (Fraction(1, 1) + item.waste_factor)
        direct_min += bill_lo * factor
        direct_max += bill_hi * factor

    markup_mult = (
        (Fraction(1, 1) + rate_card.overhead_rate)
        * (Fraction(1, 1) + rate_card.profit_rate)
        * (Fraction(1, 1) + rate_card.tax_rate)
    )
    q_min_cents = (direct_min + Fraction(rate_card.mobilization_cents, 1)) * markup_mult
    q_max_cents = (direct_max + Fraction(rate_card.mobilization_cents, 1)) * markup_mult
    q_width = q_max_cents - q_min_cents

    # Kantorovich interval width gate: |Q_max - Q_min| <= $0.01 (1 cent)
    if q_width > sheet.max_quote_interval_cents:
        ambiguities.append(
            AmbiguityCertificate(
                hazard_class="AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW",
                element_ids=(sheet.sheet_id,),
                witness_coords_q=(),
                numeric_witness={
                    "q_min_cents": _frac_str(q_min_cents),
                    "q_max_cents": _frac_str(q_max_cents),
                    "width_cents": _frac_str(q_width),
                },
                engineer_question=(
                    f"Certified quote interval width ({_frac_str(q_width)} cents) exceeds the "
                    f"{_frac_str(sheet.max_quote_interval_cents)}-cent threshold. Refine curved/rotated geometry."
                ),
            )
        )

    # Class 6c: Exact cent rounding boundary / tie ambiguity check
    final_cents: int | None = None
    if rate_card.rounding_mode == "UNSPECIFIED":
        r_hu_min = _round_half_up_cent(q_min_cents)
        r_hu_max = _round_half_up_cent(q_max_cents)
        r_he_min = _round_half_even_cent(q_min_cents)
        r_he_max = _round_half_even_cent(q_max_cents)
        r_cl_max = _round_ceil_cent(q_max_cents)
        if not (r_hu_min == r_hu_max == r_he_min == r_he_max == r_cl_max):
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="UNIT_OR_ROUNDING_BOUNDARY",
                    element_ids=(sheet.sheet_id,),
                    witness_coords_q=(),
                    numeric_witness={
                        "q_min_cents": _frac_str(q_min_cents),
                        "q_max_cents": _frac_str(q_max_cents),
                        "half_up": str(r_hu_max),
                        "half_even": str(r_he_min),
                        "ceil": str(r_cl_max),
                    },
                    engineer_question=(
                        f"Quote rollup [{_frac_str(q_min_cents)}, {_frac_str(q_max_cents)}] cents "
                        f"depends on rounding convention (half-up={r_hu_max}, half-even={r_he_min}, "
                        f"ceil={r_cl_max}) while rounding_mode is UNSPECIFIED. Confirm billing rounding rule."
                    ),
                )
            )
        else:
            final_cents = r_hu_min
    else:
        r_lo = _round_with_mode(q_min_cents, rate_card.rounding_mode)
        r_hi = _round_with_mode(q_max_cents, rate_card.rounding_mode)
        if r_lo != r_hi:
            ambiguities.append(
                AmbiguityCertificate(
                    hazard_class="UNIT_OR_ROUNDING_BOUNDARY",
                    element_ids=(sheet.sheet_id,),
                    witness_coords_q=(),
                    numeric_witness={
                        "q_min_cents": _frac_str(q_min_cents),
                        "q_max_cents": _frac_str(q_max_cents),
                        "rounded_lo": str(r_lo),
                        "rounded_hi": str(r_hi),
                        "rounding_mode": rate_card.rounding_mode,
                    },
                    engineer_question=(
                        f"Certified quote interval [{_frac_str(q_min_cents)}, {_frac_str(q_max_cents)}] cents "
                        f"straddles a cent rounding boundary ({r_lo} vs {r_hi} cents). Confirm governing figure."
                    ),
                )
            )
        else:
            final_cents = r_lo

    if ambiguities or final_cents is None:
        return BlueprintEvaluation(
            sheet_id=sheet.sheet_id,
            status="QUARANTINED_AMBIGUOUS",
            certified_quote_cents=None,
            quote_min_cents_q=q_min_cents,
            quote_max_cents_q=q_max_cents,
            ambiguities=tuple(ambiguities),
            kantorovich_certs=tuple(kantorovich_certs),
            sku_quantities_q=sku_intervals,
        )

    return BlueprintEvaluation(
        sheet_id=sheet.sheet_id,
        status="CERTIFIED_EXACT",
        certified_quote_cents=final_cents,
        quote_min_cents_q=q_min_cents,
        quote_max_cents_q=q_max_cents,
        ambiguities=(),
        kantorovich_certs=tuple(kantorovich_certs),
        sku_quantities_q=sku_intervals,
    )
