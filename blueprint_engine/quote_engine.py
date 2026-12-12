"""Rate-card-driven exact-Q takeoff, dual-checked quote engine, and page pipeline.

Zero silent errors: any unpriced item, non-positive quantity, ambiguous specification,
missing/conflicting scale, scanned page, or dual-checker drift returns an explicit
`ABSTAIN_*` status without emitting a payable quote total.
"""
from __future__ import annotations

import time
from fractions import Fraction
from pathlib import Path
from typing import Any

from blueprint_engine.purchase import Blueprint, certify_purchase
from blueprint_engine.rate_card import RateCard
from blueprint_engine.verifier import (
    dual_checked_quote_cents,
    verify_orthogonal_loop_via_cad_planar,
    verify_sheet_geometry_exact_q,
)


def ceil_fraction_int(q: Fraction) -> int:
    """Exact integer ceiling of a nonnegative `Fraction` (zero float)."""
    if q <= 0:
        return 0
    return (q.numerator + q.denominator - 1) // q.denominator


def _round_cents_exact(q_cents: Fraction, mode: str) -> int:
    if mode == "ceil_cent":
        return ceil_fraction_int(q_cents)
    if mode == "ceil_dollar":
        dollars = ceil_fraction_int(q_cents * Fraction(1, 100))
        return dollars * 100
    # Default: half_up_cent
    return (2 * q_cents.numerator + q_cents.denominator) // (2 * q_cents.denominator)


def compute_verified_quote(
    takeoff_lines: list[dict[str, Any]],
    rate_card: RateCard,
    *,
    spec_ambiguous: bool = False,
    conditional_notes: list[str] | None = None,
) -> dict[str, Any]:
    """Price verified exact-Q takeoff quantities against a validated `RateCard`.

    Each entry in `takeoff_lines` must provide:
      - `code`: item code present in `rate_card.items`
      - `qty_q`: positive `fractions.Fraction` (in the item's native unit)
      - optional `unit`: if provided, must match `rate_card.items[code].unit`
      - optional `apply_waste`: bool (default True)
    """
    if spec_ambiguous:
        return {"quote_status": "ABSTAIN_SPEC_AMBIGUOUS", "reason": "ambiguous_specification"}
    if not takeoff_lines:
        return {"quote_status": "ABSTAIN_EMPTY_TAKEOFF", "reason": "zero_verified_lines"}

    direct_pairs: list[tuple[Fraction, int]] = []
    breakdown: list[dict[str, Any]] = []

    for idx, line in enumerate(takeoff_lines):
        code = str(line.get("code", "")).strip()
        if code not in rate_card.items:
            return {"quote_status": "ABSTAIN_UNPRICED_ITEM", "reason": f"missing_rate_code:{code}", "line_index": idx}
        item = rate_card.items[code]
        req_unit = line.get("unit")
        if req_unit is not None and str(req_unit).strip().lower() != item.unit:
            return {
                "quote_status": "ABSTAIN_UNIT_MISMATCH",
                "reason": f"{code}:expected_{item.unit}_got_{req_unit}",
                "line_index": idx,
            }
        qty_q = line.get("qty_q")
        if not isinstance(qty_q, Fraction) or qty_q <= 0:
            return {
                "quote_status": "ABSTAIN_INVALID_QUANTITY",
                "reason": f"{code}:qty_q must be positive Fraction",
                "line_index": idx,
            }

        apply_waste = bool(line.get("apply_waste", True))
        waste_mult = (Fraction(1, 1) + item.waste_factor) if apply_waste else Fraction(1, 1)
        adjusted_qty = qty_q * waste_mult
        billable_qty = max(adjusted_qty, item.min_billable_qty)
        line_ext_q = billable_qty * item.unit_rate_cents

        direct_pairs.append((billable_qty, item.unit_rate_cents))
        breakdown.append(
            {
                "code": item.code,
                "description": item.description,
                "unit": item.unit,
                "net_qty_q": str(qty_q),
                "waste_factor_q": str(item.waste_factor if apply_waste else Fraction(0, 1)),
                "billable_qty_q": str(billable_qty),
                "unit_rate_cents": item.unit_rate_cents,
                "line_cents_exact_round": _round_cents_exact(line_ext_q, "half_up_cent"),
            }
        )

    if rate_card.mobilization_cents > 0:
        direct_pairs.append((Fraction(1, 1), rate_card.mobilization_cents))
        breakdown.append(
            {
                "code": "MOBILIZATION",
                "description": "Site mobilization allowance",
                "unit": "ea",
                "net_qty_q": "1",
                "waste_factor_q": "0",
                "billable_qty_q": "1",
                "unit_rate_cents": rate_card.mobilization_cents,
                "line_cents_exact_round": rate_card.mobilization_cents,
            }
        )

    # Dual-check direct cost subtotal using both alpha-skeleton-distinct checkers (tax=0 on intermediate pass).
    direct_res = dual_checked_quote_cents(direct_pairs, tax_num=0, tax_den=1)
    if direct_res["status"] != "DUAL_VERIFIED_EXACT":
        return {"quote_status": "ABSTAIN_DUAL_CHECKER_DRIFT", **direct_res}

    direct_cents = direct_res["subtotal_cents"]
    overhead_cents = _round_cents_exact(Fraction(direct_cents, 1) * rate_card.overhead_rate, "half_up_cent")
    profit_base = direct_cents + overhead_cents
    profit_cents = _round_cents_exact(Fraction(profit_base, 1) * rate_card.profit_rate, "half_up_cent")

    pre_tax_pairs = [
        (Fraction(1, 1), direct_cents),
        (Fraction(1, 1), overhead_cents),
        (Fraction(1, 1), profit_cents),
    ]
    final_res = dual_checked_quote_cents(
        pre_tax_pairs,
        tax_num=rate_card.tax_rate.numerator,
        tax_den=rate_card.tax_rate.denominator,
    )
    if final_res["status"] != "DUAL_VERIFIED_EXACT":
        return {"quote_status": "ABSTAIN_DUAL_CHECKER_DRIFT", **final_res}

    final_total_cents = _round_cents_exact(Fraction(final_res["total_cents"], 1), rate_card.rounding)
    status = "VERIFIED_QUOTE_WITH_CONDITIONS" if conditional_notes else "VERIFIED_EXACT_QUOTE"
    return {
        "quote_status": status,
        "rate_card_source": rate_card.source,
        "currency": rate_card.currency,
        "rounding": rate_card.rounding,
        "line_items": breakdown,
        "direct_cost_cents": direct_cents,
        "overhead_cents": overhead_cents,
        "profit_cents": profit_cents,
        "pre_tax_subtotal_cents": final_res["subtotal_cents"],
        "tax_rate_q": str(rate_card.tax_rate),
        "tax_cents": final_res["tax_cents"],
        "total_cents": final_total_cents,
        "conditional_notes": list(conditional_notes or ()),
    }


def compute_linear_guard_takeoff(
    runs_in_q: list[dict[str, Any]],
    *,
    linear_code: str,
    post_code: str,
    wall_bracket_code: str,
    rate_card: RateCard,
    max_post_spacing_in: Fraction = Fraction(72, 1),
    stair_code: str | None = None,
    chain_bounds_in_q: tuple = (),
) -> dict[str, Any]:
    """Price verified runs, checking the full envelope when tolerances are supplied.

    A run's optional tolerance_in_q is a symmetric absolute error in inches.
    Each (start, stop, low, high) bounds the sum of lengths in runs[start:stop].
    """
    if not runs_in_q:
        return {"quote_status": "ABSTAIN_EMPTY_TAKEOFF", "reason": "zero_verified_runs"}
    if max_post_spacing_in <= 0:
        return {"quote_status": "ABSTAIN_INVALID_SPACING", "reason": "nonpositive_post_spacing"}
    if chain_bounds_in_q or any("tolerance_in_q" in run for run in runs_in_q):
        return _guard_envelope(
            runs_in_q, chain_bounds_in_q, linear_code=linear_code, post_code=post_code,
            wall_bracket_code=wall_bracket_code, rate_card=rate_card, max_post_spacing_in=max_post_spacing_in,
        )

    total_level_in_q = Fraction(0, 1)
    total_stair_in_q = Fraction(0, 1)
    posts_ea = 0
    brackets_ea = 0

    for run in runs_in_q:
        length_in_q = run.get("length_in_q")
        if not isinstance(length_in_q, Fraction) or length_in_q <= 0:
            return {"quote_status": "ABSTAIN_INVALID_QUANTITY", "reason": "nonpositive_run_length"}
        kind = str(run.get("kind", "level")).lower()
        if kind == "stair":
            total_stair_in_q += length_in_q
        else:
            total_level_in_q += length_in_q

        if bool(run.get("start_wall", False)):
            brackets_ea += 1
        else:
            posts_ea += 1
        if bool(run.get("end_wall", False)):
            brackets_ea += 1
        else:
            posts_ea += 1

        n_bays = ceil_fraction_int(length_in_q * Fraction(max_post_spacing_in.denominator, max_post_spacing_in.numerator))
        if n_bays > 1:
            posts_ea += n_bays - 1

    shared_corners = sum(max(0, int(run.get("shared_corner_deduct", 0))) for run in runs_in_q)
    posts_ea = max(0, posts_ea - shared_corners)

    lines: list[dict[str, Any]] = []
    if total_level_in_q > 0:
        lines.append({"code": linear_code, "qty_q": total_level_in_q * Fraction(1, 12), "unit": "lf"})
    if total_stair_in_q > 0:
        if not stair_code:
            return {"quote_status": "ABSTAIN_UNPRICED_ITEM", "reason": "missing_stair_code"}
        lines.append({"code": stair_code, "qty_q": total_stair_in_q * Fraction(1, 12), "unit": "lf"})
    if posts_ea > 0:
        lines.append({"code": post_code, "qty_q": Fraction(posts_ea, 1), "unit": "ea"})
    if brackets_ea > 0:
        lines.append({"code": wall_bracket_code, "qty_q": Fraction(brackets_ea, 1), "unit": "ea"})

    quote = compute_verified_quote(lines, rate_card)
    quote["derived_quantities"] = {
        "level_lf_q": str(total_level_in_q * Fraction(1, 12)),
        "stair_lf_q": str(total_stair_in_q * Fraction(1, 12)),
        "posts_ea": posts_ea,
        "wall_brackets_ea": brackets_ea,
    }
    return quote


def _guard_envelope(runs, chains, **options):
    """Certify discrete quantities first, then bound the complete rate-card total."""
    intervals = []
    for run in runs:
        if str(run.get("kind", "level")).lower() != "level" or run.get("shared_corner_deduct", 0):
            return {"quote_status": "HOLD_UNKNOWN", "reason": "requires_independent_level_runs"}
        length, error = run.get("length_in_q"), run.get("tolerance_in_q", 0)
        if type(length) not in (int, Fraction) or type(error) not in (int, Fraction) or error < 0:
            return {"quote_status": "HOLD_UNKNOWN", "reason": "invalid_measurement"}
        intervals.append((length - error, length + error))

    # Fixed wall endpoints subtract a constant number of posts and add the
    # same number of brackets. Only a change in bays can change the BOM.
    proof = certify_purchase(Blueprint(tuple(intervals), {"posts": 0}, chains,
                                       spacing=options["max_post_spacing_in"]))
    if proof.witness:
        worlds = tuple(order.lengths for order in proof.witness)
    elif proof.order:
        # With fixed quantities the nonnegative rate card, minima, markups,
        # taxes and rounding are monotone in the total level footage.
        worlds = (proof.envelope.shortest, proof.envelope.longest)
    else:
        return {"quote_status": proof.verdict, "reason": proof.reason}

    witness = []
    for lengths in worlds:
        exact = []
        for run, length in zip(runs, lengths):
            item = dict(run, length_in_q=length)
            item.pop("tolerance_in_q", None)
            exact.append(item)
        quote = compute_linear_guard_takeoff(exact, **options)
        if quote["quote_status"] != "VERIFIED_EXACT_QUOTE":
            return quote
        witness.append({"lengths_in_q": lengths, **quote["derived_quantities"],
                        "total_cents": quote["total_cents"]})
    if proof.witness or witness[0]["total_cents"] != witness[1]["total_cents"]:
        witness.sort(key=lambda order: order["total_cents"])
        return {"quote_status": "HOLD_AMBIGUOUS", "witness": witness,
                "delta_cost_cents": witness[1]["total_cents"] - witness[0]["total_cents"]}
    return {**quote, "purchase_verdict": "RELEASE", "lengths_in_q": worlds[1]}


def analyze_blueprint_page(
    pdf_path: str | Path,
    page_index: int,
    decoder: Any,
    check_cover_areas: bool = False,
    tmp_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Run full local PDF vector extraction, glyph decoding, exact-Q verification, and planar check."""
    from blueprint_engine.glyph_decoder import (
        extract_cover_sheet_areas,
        extract_title_block_scale_and_type,
    )
    from blueprint_engine.vector_extract import extract_page_cad_structure

    t_wall0 = time.perf_counter()
    t_cpu0 = time.process_time()

    cad = extract_page_cad_structure(pdf_path, page_index=page_index)
    if cad["status"] == "SCANNED_RASTER":
        t_wall1 = time.perf_counter()
        t_cpu1 = time.process_time()
        return {
            "status": "ABSTAIN_SCANNED_RASTER",
            "sheet_regime": "SCANNED_RASTER",
            "page_index": page_index,
            "page_w_pt": cad["page_w_pt"],
            "page_h_pt": cad["page_h_pt"],
            "sheet_type": "SCANNED_RASTER",
            "verified_scale_str": None,
            "scale_source": "NONE",
            "metrics": {
                "total_spans": 0,
                "parsed_high_conf": 0,
                "verified_exact": 0,
                "abstain_geom_mismatch": 0,
                "abstain_low_conf": 0,
                "chains_detected": 0,
                "chains_complete_verified": 0,
                "chains_exact_closed": 0,
                "chains_closed_within_quarter_in": 0,
                "chains_mismatch": 0,
            },
            "reasons": ["SCANNED_RASTER_ZERO_VECTORS_FAIL_CLOSED"],
            "timing": {
                "wall_ms": round((t_wall1 - t_wall0) * 1000.0, 1),
                "cpu_ms": round((t_cpu1 - t_cpu0) * 1000.0, 1),
                "extract_ms": cad["timing_ms"],
                "decode_ms": 0.0,
                "title_ms": 0.0,
                "verify_ms": 0.0,
            },
        }

    dec = decoder.decode_dim_spans(cad)
    tb = extract_title_block_scale_and_type(pdf_path, page_index, cad["live_tokens"], tmp_dir=tmp_dir)

    t_v0 = time.perf_counter()
    ver = verify_sheet_geometry_exact_q(
        decoded_spans=dec["decoded_spans"],
        chain_hierarchies=cad["chain_hierarchies"],
        title_scale_info=tb["scale_info"],
        sheet_regime=cad["sheet_regime"],
        red_markup_count=cad["red_markup_count"],
        glyph_consistency_conflicts=dec["glyph_consistency_conflicts"],
    )

    planar_check: dict[str, Any] = {"status": "SKIPPED_NO_OVERALL_PAIR"}
    verified_h = [s for s in ver["span_results"] if s["status"] == "VERIFIED_EXACT" and int(s["orient"]) == 0]
    verified_v = [s for s in ver["span_results"] if s["status"] == "VERIFIED_EXACT" and int(s["orient"]) == 90]
    if verified_h and verified_v:
        max_w_in: Fraction = max(s["stated_in_q"] for s in verified_h)
        max_d_in: Fraction = max(s["stated_in_q"] for s in verified_v)
        footprint_segs = [
            (Fraction(0), Fraction(0), max_w_in, Fraction(0)),
            (max_w_in, Fraction(0), max_w_in, max_d_in),
            (max_w_in, max_d_in, Fraction(0), max_d_in),
            (Fraction(0), max_d_in, Fraction(0), Fraction(0)),
        ]
        planar_check = verify_orthogonal_loop_via_cad_planar(footprint_segs)
        planar_check["overall_w_in"] = str(max_w_in)
        planar_check["overall_d_in"] = str(max_d_in)
        if planar_check.get("total_area_sqin_q") is not None:
            planar_check["bbox_area_sqft_q"] = str(planar_check["total_area_sqin_q"] * Fraction(1, 144))

    cover_info: dict[str, Any] | None = None
    if check_cover_areas and (page_index == 0 or tb["sheet_type"] == "COVER_SHEET"):
        cover_info = extract_cover_sheet_areas(pdf_path, page_index=page_index, tmp_dir=tmp_dir)

    t_wall1 = time.perf_counter()
    t_cpu1 = time.process_time()

    return {
        "status": ver["sheet_verdict"],
        "sheet_regime": cad["sheet_regime"],
        "sheet_type": tb["sheet_type"],
        "page_index": page_index,
        "page_w_pt": cad["page_w_pt"],
        "page_h_pt": cad["page_h_pt"],
        "ocg_count": cad["ocg_count"],
        "raw_drawings": cad["raw_drawings"],
        "stipples_pruned": cad["stipples_pruned"],
        "offpage_pruned": cad["offpage_pruned"],
        "tick_count": cad["tick_count"],
        "fraction_fixes": cad["fraction_fixes"],
        "verified_scale_str": ver["verified_scale_str"],
        "verified_scale_q": str(ver["verified_scale_q"]) if ver["verified_scale_q"] else None,
        "scale_source": ver["scale_source"],
        "title_scale_parsed": tb["scale_info"]["canonical"] if tb["scale_info"] else None,
        "metrics": {
            **ver["metrics"],
            "median_geom_err_in": round(float(ver["metrics"]["median_geom_err_in_q"]), 4),
            "max_geom_err_in": round(float(ver["metrics"]["max_geom_err_in_q"]), 4),
            "n_chars_decoded": dec["n_chars_decoded"],
            "glyph_consistency_conflicts": dec["glyph_consistency_conflicts"],
        },
        "reasons": ver["reasons"],
        "planar_footprint_check": {
            k: (str(v) if isinstance(v, Fraction) else v)
            for k, v in planar_check.items()
        },
        "cover_areas": cover_info,
        "span_results": ver["span_results"],
        "chain_results": ver["chain_results"],
        "timing": {
            "wall_ms": round((t_wall1 - t_wall0) * 1000.0, 1),
            "cpu_ms": round((t_cpu1 - t_cpu0) * 1000.0, 1),
            "extract_ms": cad["timing_ms"],
            "decode_ms": dec["decode_total_ms"],
            "raster_ms": dec["raster_ms"],
            "inference_ms": dec["inference_ms"],
            "title_ms": tb["title_ms"],
            "verify_ms": round((t_wall1 - t_v0) * 1000.0, 1),
        },
    }
