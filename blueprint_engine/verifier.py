"""Exact-Q geometric closure, planar chamber check, and dual quote-arithmetic verifier.

Zero floating-point literals or float division inside the exact rational verification core.
Fail-closed design: any scale conflict, anisotropy, NTS flag, dimension mismatch, open loop,
or checker drift triggers an explicit `ABSTAIN_*` verdict with diagnostics.
"""
from __future__ import annotations

import ast
import hashlib
import inspect
import math
from fractions import Fraction
from typing import Any

from blueprint_engine.parsers import STANDARD_ARCH_SCALES_Q


def _span_agrees_with_scale_exact_q(
    len_q100: int,
    stated_in_q: Fraction,
    scale_q: Fraction,
    abs_tol_in: Fraction = Fraction(1, 2),
    rel_tol: Fraction = Fraction(1, 100),
) -> tuple[bool, Fraction]:
    """Check whether vector span `len_q100 / 100` pt matches `stated_in_q` at `scale_q`.

    Uses exact `Fraction` arithmetic exclusively (zero IEEE-754 float operations).
    Returns `(agrees, abs_err_in_q)`.
    """
    if len_q100 <= 0 or stated_in_q <= 0 or scale_q <= 0:
        return False, Fraction(999999, 1)
    len_pt_q = Fraction(len_q100, 100)
    pt_per_in_q = Fraction(72, 1) * scale_q
    implied_in_q = len_pt_q * Fraction(pt_per_in_q.denominator, pt_per_in_q.numerator)
    err_in_q = abs(stated_in_q - implied_in_q)
    tol_q = max(abs_tol_in, stated_in_q * rel_tol)
    return err_in_q <= tol_q, err_in_q


def _best_scale_for_subset(
    items: list[tuple[int, Fraction]],
) -> tuple[str | None, Fraction | None, int, int]:
    """Find the modal standard scale maximizing exact-Q inliers."""
    if not items:
        return None, None, 0, 0
    best_name: str | None = None
    best_q: Fraction | None = None
    best_inliers = 0
    second_inliers = 0
    for name, sq in STANDARD_ARCH_SCALES_Q:
        inliers = 0
        for len_q100, din in items:
            ok, _ = _span_agrees_with_scale_exact_q(len_q100, din, sq)
            if ok:
                inliers += 1
        if inliers > best_inliers:
            second_inliers = best_inliers
            best_inliers = inliers
            best_name = name
            best_q = sq
        elif inliers > second_inliers:
            second_inliers = inliers
    return best_name, best_q, best_inliers, second_inliers


def _empty_metrics() -> dict[str, Any]:
    return {
        "total_spans": 0,
        "parsed_high_conf": 0,
        "verified_exact": 0,
        "abstain_geom_mismatch": 0,
        "abstain_low_conf": 0,
        "non_dim_or_unparseable": 0,
        "unlabeled": 0,
        "chains_detected": 0,
        "chains_complete_verified": 0,
        "chains_exact_closed": 0,
        "chains_closed_within_quarter_in": 0,
        "chains_mismatch": 0,
        "median_geom_err_in_q": Fraction(0, 1),
        "max_geom_err_in_q": Fraction(0, 1),
    }


def verify_sheet_geometry_exact_q(
    decoded_spans: list[dict[str, Any]],
    chain_hierarchies: list[dict[str, Any]],
    title_scale_info: dict[str, Any] | None,
    sheet_regime: str,
    red_markup_count: int = 0,
    glyph_consistency_conflicts: int = 0,
) -> dict[str, Any]:
    """Run orthogonal H/V scale RANSAC, title-vs-vector cross-check, per-span exact
    verification, and parallel dimension-chain sum closure.
    """
    reasons: list[str] = []

    if title_scale_info and title_scale_info.get("status") == "NTS":
        return {
            "sheet_verdict": "ABSTAIN_NTS",
            "reasons": ["NTS_MARKED_IN_TITLE_BLOCK"],
            "verified_scale_str": None,
            "verified_scale_q": None,
            "scale_source": "NTS",
            "span_results": [],
            "chain_results": [],
            "metrics": _empty_metrics(),
        }

    if sheet_regime == "MARKETING_OR_UNSCALED_PLAN":
        return {
            "sheet_verdict": "ABSTAIN_NO_EXTERIOR_DIM_CHAINS",
            "reasons": ["MARKETING_OR_UNSCALED_PLAN_NO_TICK_CHAINS"],
            "verified_scale_str": title_scale_info.get("canonical") if title_scale_info else None,
            "verified_scale_q": title_scale_info.get("scale_q") if title_scale_info else None,
            "scale_source": "TITLE_ONLY_UNVERIFIED",
            "span_results": [],
            "chain_results": [],
            "metrics": _empty_metrics(),
        }

    if sheet_regime == "COVER_OR_SPEC_SHEET":
        return {
            "sheet_verdict": "COVER_OR_SPEC_NON_DIMENSIONED",
            "reasons": ["NON_DIMENSIONED_COVER_OR_SPEC_SHEET"],
            "verified_scale_str": title_scale_info.get("canonical") if title_scale_info else None,
            "verified_scale_q": title_scale_info.get("scale_q") if title_scale_info else None,
            "scale_source": "TITLE_BLOCK" if title_scale_info else "NONE",
            "span_results": [],
            "chain_results": [],
            "metrics": _empty_metrics(),
        }

    h_items: list[tuple[int, Fraction]] = []
    v_items: list[tuple[int, Fraction]] = []
    all_items: list[tuple[int, Fraction]] = []
    for sp in decoded_spans:
        if sp.get("decode_status") == "PARSED_DIM" and sp.get("parsed_dim") is not None:
            pair = (int(sp["len_q100"]), sp["parsed_dim"]["inches"])
            all_items.append(pair)
            if int(sp["orient"]) == 0:
                h_items.append(pair)
            else:
                v_items.append(pair)

    h_name, h_q, h_in, _ = _best_scale_for_subset(h_items)
    v_name, v_q, v_in, _ = _best_scale_for_subset(v_items)
    all_name, all_q, all_in, all_second = _best_scale_for_subset(all_items)

    # 1. Orthogonal isotropy guard: independent H and V scales must agree.
    if h_in >= 3 and v_in >= 3 and h_q is not None and v_q is not None and h_q != v_q:
        reasons.append(f"ANISOTROPIC_SCALE_H_{h_name}_VS_V_{v_name}")
        return {
            "sheet_verdict": "ABSTAIN_ANISOTROPIC_SCALE",
            "reasons": reasons,
            "verified_scale_str": None,
            "verified_scale_q": None,
            "scale_source": "ANISOTROPIC_CONFLICT",
            "h_scale": h_name,
            "v_scale": v_name,
            "span_results": [],
            "chain_results": [],
            "metrics": _empty_metrics(),
        }

    # 2. Title-block scale vs independent vector RANSAC cross-check.
    tb_q: Fraction | None = None
    tb_name: str | None = None
    if title_scale_info and title_scale_info.get("status") == "VALID_SCALE":
        tb_q = title_scale_info.get("scale_q")
        tb_name = title_scale_info.get("canonical")

    verified_q: Fraction | None = None
    verified_name: str | None = None
    scale_source = "NONE"

    if tb_q is not None and all_q is not None and all_in >= 2:
        if tb_q == all_q:
            verified_q = tb_q
            verified_name = tb_name
            scale_source = "DUAL_VERIFIED_TITLE_AND_VECTOR"
        else:
            tb_in = sum(1 for lq, din in all_items if _span_agrees_with_scale_exact_q(lq, din, tb_q)[0])
            reasons.append(f"SCALE_CONFLICT_TITLE_{tb_name}_IN{tb_in}_VS_VECTOR_{all_name}_IN{all_in}")
            return {
                "sheet_verdict": "ABSTAIN_SCALE_CONFLICT",
                "reasons": reasons,
                "verified_scale_str": None,
                "verified_scale_q": None,
                "scale_source": "CONFLICT",
                "title_scale": tb_name,
                "vector_scale": all_name,
                "span_results": [],
                "chain_results": [],
                "metrics": _empty_metrics(),
            }
    elif all_q is not None and all_in >= 3 and all_in > all_second:
        verified_q = all_q
        verified_name = all_name
        scale_source = "VECTOR_RANSAC_CONSENSUS"
        if tb_q is None:
            reasons.append("TITLE_SCALE_NOT_PRESENT_USING_VECTOR_CONSENSUS")
    elif tb_q is not None and all_in >= 1:
        tb_in = sum(1 for lq, din in all_items if _span_agrees_with_scale_exact_q(lq, din, tb_q)[0])
        if tb_in >= 1:
            verified_q = tb_q
            verified_name = tb_name
            scale_source = "TITLE_VERIFIED_BY_VECTOR"
        else:
            reasons.append("INSUFFICIENT_VECTOR_SUPPORT_FOR_TITLE_SCALE")
    else:
        reasons.append("UNVERIFIED_SCALE_INSUFFICIENT_DIMS")

    if verified_q is None:
        return {
            "sheet_verdict": "ABSTAIN_UNVERIFIED_SCALE",
            "reasons": reasons,
            "verified_scale_str": None,
            "verified_scale_q": None,
            "scale_source": scale_source,
            "span_results": [],
            "chain_results": [],
            "metrics": _empty_metrics(),
        }

    # 3. Per-span independent exact geometric cross-verification.
    span_results: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    n_verified = 0
    n_mismatch = 0
    n_low_conf = 0
    n_non_dim = 0
    n_unlabeled = 0
    err_in_list: list[Fraction] = []

    pt_per_in_q = Fraction(72, 1) * verified_q
    inv_pt_per_in_q = Fraction(pt_per_in_q.denominator, pt_per_in_q.numerator)

    for sp in decoded_spans:
        dstat = sp.get("decode_status", "UNLABELED")
        len_q100 = int(sp["len_q100"])
        implied_in_q = Fraction(len_q100, 100) * inv_pt_per_in_q

        if dstat == "UNLABELED":
            n_unlabeled += 1
            rec: dict[str, Any] = {
                "span_id": sp["span_id"],
                "orient": sp["orient"],
                "status": "UNLABELED",
                "decoded_text": "",
                "implied_in_q": implied_in_q,
                "span_bbox": sp["span_bbox"],
                "label_bbox": sp.get("label_bbox"),
            }
        elif dstat in ("NON_DIM_TEXT", "UNPARSEABLE_DIM"):
            n_non_dim += 1
            rec = {
                "span_id": sp["span_id"],
                "orient": sp["orient"],
                "status": dstat,
                "decoded_text": sp.get("decoded_text", ""),
                "implied_in_q": implied_in_q,
                "span_bbox": sp["span_bbox"],
                "label_bbox": sp.get("label_bbox"),
            }
        elif dstat == "LOW_CONF_DIM":
            n_low_conf += 1
            rec = {
                "span_id": sp["span_id"],
                "orient": sp["orient"],
                "status": "ABSTAIN_LOW_CONF",
                "decoded_text": sp.get("decoded_text", ""),
                "min_conf": sp.get("min_conf", 0),
                "implied_in_q": implied_in_q,
                "span_bbox": sp["span_bbox"],
                "label_bbox": sp.get("label_bbox"),
            }
        elif dstat == "PARSED_DIM_TIER2":
            # Tier-2 triangle-inequality check (only after Tier-1 locks scale):
            # Strict <= 7/20" (0.35", strictly < 0.5") ensures no >= 1" integer-inch misread can pass.
            stated_in_q_t2: Fraction = sp["parsed_dim"]["inches"]
            agrees_t2, err_q_t2 = _span_agrees_with_scale_exact_q(
                len_q100,
                stated_in_q_t2,
                verified_q,
                abs_tol_in=Fraction(7, 20),
                rel_tol=Fraction(0, 1),
            )
            if agrees_t2:
                n_verified += 1
                err_in_list.append(err_q_t2)
                rec = {
                    "span_id": sp["span_id"],
                    "orient": sp["orient"],
                    "status": "VERIFIED_EXACT",
                    "tier": 2,
                    "decoded_text": sp["parsed_dim"]["canonical"],
                    "stated_in_q": stated_in_q_t2,
                    "implied_in_q": implied_in_q,
                    "residual_in_q": err_q_t2,
                    "min_conf": sp.get("min_conf", 0),
                    "span_bbox": sp["span_bbox"],
                    "label_bbox": sp.get("label_bbox"),
                }
            else:
                n_low_conf += 1
                rec = {
                    "span_id": sp["span_id"],
                    "orient": sp["orient"],
                    "status": "ABSTAIN_LOW_CONF",
                    "decoded_text": sp["parsed_dim"]["canonical"],
                    "stated_in_q": stated_in_q_t2,
                    "implied_in_q": implied_in_q,
                    "residual_in_q": err_q_t2,
                    "min_conf": sp.get("min_conf", 0),
                    "span_bbox": sp["span_bbox"],
                    "label_bbox": sp.get("label_bbox"),
                }
        else:
            stated_in_q: Fraction = sp["parsed_dim"]["inches"]
            agrees, err_q = _span_agrees_with_scale_exact_q(len_q100, stated_in_q, verified_q)
            if agrees:
                n_verified += 1
                err_in_list.append(err_q)
                rec = {
                    "span_id": sp["span_id"],
                    "orient": sp["orient"],
                    "status": "VERIFIED_EXACT",
                    "decoded_text": sp["parsed_dim"]["canonical"],
                    "stated_in_q": stated_in_q,
                    "implied_in_q": implied_in_q,
                    "residual_in_q": err_q,
                    "min_conf": sp.get("min_conf", 0),
                    "span_bbox": sp["span_bbox"],
                    "label_bbox": sp.get("label_bbox"),
                }
            else:
                n_mismatch += 1
                rec = {
                    "span_id": sp["span_id"],
                    "orient": sp["orient"],
                    "status": "ABSTAIN_DIM_GEOM_MISMATCH",
                    "decoded_text": sp["parsed_dim"]["canonical"],
                    "stated_in_q": stated_in_q,
                    "implied_in_q": implied_in_q,
                    "residual_in_q": err_q,
                    "min_conf": sp.get("min_conf", 0),
                    "span_bbox": sp["span_bbox"],
                    "label_bbox": sp.get("label_bbox"),
                }
        span_results.append(rec)
        by_id[sp["span_id"]] = rec

    # 4. Keep literal closure distinct from an accepted CAD rounding discrepancy.
    chain_results: list[dict[str, Any]] = []
    n_chains_complete = 0
    n_chains_exact_closed = 0
    n_chains_rounded = 0
    n_chains_mismatch = 0

    for ch in chain_hierarchies:
        ov = by_id.get(ch["overall_span_id"])
        subs = [by_id.get(sid) for sid in ch["sub_span_ids"]]
        if ov is None or any(s is None for s in subs):
            continue
        if ov["status"] == "VERIFIED_EXACT" and all(s is not None and s["status"] == "VERIFIED_EXACT" for s in subs):
            n_chains_complete += 1
            ov_in: Fraction = ov["stated_in_q"]
            sub_sum: Fraction = sum((s["stated_in_q"] for s in subs if s is not None), Fraction(0, 1))
            diff_q = abs(ov_in - sub_sum)
            exact_zero = diff_q == Fraction(0, 1)
            within_cad_round = diff_q <= Fraction(1, 4)
            if exact_zero:
                n_chains_exact_closed += 1
                c_status = "CHAIN_EXACT_CLOSED"
            elif within_cad_round:
                n_chains_rounded += 1
                c_status = "CHAIN_CLOSED_WITHIN_QUARTER_IN"
            else:
                n_chains_mismatch += 1
                c_status = "ABSTAIN_CHAIN_SUM_MISMATCH"
                reasons.append(f"CHAIN_SUM_MISMATCH_{ch['overall_span_id']}_DIFF_{diff_q}")
            chain_results.append(
                {
                    "overall_span_id": ch["overall_span_id"],
                    "sub_span_ids": ch["sub_span_ids"],
                    "overall_in_q": ov_in,
                    "sub_sum_in_q": sub_sum,
                    "diff_in_q": diff_q,
                    "status": c_status,
                }
            )

    if red_markup_count > 10:
        reasons.append(f"RED_ENGINEER_MARKUP_PRESENT_{red_markup_count}")
    if glyph_consistency_conflicts > 0:
        reasons.append(f"GLYPH_TEMPLATE_CONFLICTS_{glyph_consistency_conflicts}")

    if n_chains_mismatch > 0:
        verdict = "ABSTAIN_CHAIN_SUM_MISMATCH"
    elif n_verified < 2:
        verdict = "ABSTAIN_TOO_FEW_VERIFIED_DIMS"
    else:
        verdict = (
            "VERIFIED_SHEET_WITH_FLAGGED_EXCEPTIONS"
            if (n_mismatch > 0 or red_markup_count > 10)
            else "VERIFIED_EXACT_SHEET"
        )

    med_err = sorted(err_in_list)[len(err_in_list) // 2] if err_in_list else Fraction(0, 1)
    max_err = max(err_in_list) if err_in_list else Fraction(0, 1)

    return {
        "sheet_verdict": verdict,
        "reasons": reasons,
        "verified_scale_str": verified_name,
        "verified_scale_q": verified_q,
        "scale_source": scale_source,
        "h_scale": h_name,
        "v_scale": v_name,
        "span_results": span_results,
        "chain_results": chain_results,
        "metrics": {
            "total_spans": len(decoded_spans),
            "parsed_high_conf": n_verified + n_mismatch,
            "verified_exact": n_verified,
            "abstain_geom_mismatch": n_mismatch,
            "abstain_low_conf": n_low_conf,
            "non_dim_or_unparseable": n_non_dim,
            "unlabeled": n_unlabeled,
            "chains_detected": len(chain_hierarchies),
            "chains_complete_verified": n_chains_complete,
            "chains_exact_closed": n_chains_exact_closed,
            "chains_closed_within_quarter_in": n_chains_rounded,
            "chains_mismatch": n_chains_mismatch,
            "median_geom_err_in_q": med_err,
            "max_geom_err_in_q": max_err,
        },
    }


# ---------------------------------------------------------------------------
# Dual Alpha-Skeleton-Distinct Exact-Q Quote Checkers
# ---------------------------------------------------------------------------

def quote_checker_direct_q(
    line_items: list[tuple[Fraction, int]],
    tax_num: int = 13,
    tax_den: int = 100,
) -> tuple[int, int, int]:
    """Checker A: Direct exact `Fraction` subtotal, tax, and total in integer cents.

    `line_items`: list of `(qty_exact_q, unit_rate_cents_int)`.
    Uses exact half-up integer cent rounding via integer floor division (zero floats).
    """
    if tax_num < 0 or tax_den <= 0:
        raise ValueError("invalid tax fraction")
    subtotal_q = Fraction(0, 1)
    for qty_q, rate_cents in line_items:
        if qty_q < 0 or rate_cents < 0:
            raise ValueError("negative quantity or rate")
        subtotal_q = subtotal_q + (qty_q * rate_cents)
    sub_num = subtotal_q.numerator
    sub_den = subtotal_q.denominator
    subtotal_cents = (2 * sub_num + sub_den) // (2 * sub_den)
    tax_q = Fraction(subtotal_cents * tax_num, tax_den)
    tax_cents = (2 * tax_q.numerator + tax_q.denominator) // (2 * tax_q.denominator)
    total_cents = subtotal_cents + tax_cents
    return subtotal_cents, tax_cents, total_cents


def quote_checker_lcm_int(
    line_items: list[tuple[Fraction, int]],
    tax_num: int = 13,
    tax_den: int = 100,
) -> tuple[int, int, int]:
    """Checker B (structurally distinct): Pure integer LCM denominator clearing."""
    if tax_num < 0 or tax_den <= 0:
        raise ValueError("invalid tax fraction")
    common_den = 1
    idx = 0
    n_items = len(line_items)
    while idx < n_items:
        q_item, r_item = line_items[idx]
        if q_item.numerator < 0 or r_item < 0:
            raise ValueError("negative quantity or rate")
        d_item = q_item.denominator
        g = math.gcd(common_den, d_item)
        common_den = (common_den // g) * d_item
        idx += 1

    scaled_sum = 0
    for q_item, r_item in line_items:
        mult = common_den // q_item.denominator
        scaled_sum += q_item.numerator * mult * r_item

    half_den = common_den
    sub_cents = (scaled_sum * 2 + half_den) // (common_den * 2)
    tax_scaled = sub_cents * tax_num
    tax_cents = (tax_scaled * 2 + tax_den) // (tax_den * 2)
    grand_cents = sub_cents + tax_cents
    return sub_cents, tax_cents, grand_cents


def dual_checked_quote_cents(
    line_items: list[tuple[Fraction, int]],
    tax_num: int = 13,
    tax_den: int = 100,
) -> dict[str, Any]:
    """Run both structurally distinct exact-Q quote checkers and require bit-exact equality."""
    a = quote_checker_direct_q(line_items, tax_num, tax_den)
    b = quote_checker_lcm_int(line_items, tax_num, tax_den)
    if a != b:
        return {"status": "ABSTAIN_DUAL_CHECKER_DRIFT", "checker_a": a, "checker_b": b}
    return {
        "status": "DUAL_VERIFIED_EXACT",
        "subtotal_cents": a[0],
        "tax_cents": a[1],
        "total_cents": a[2],
    }


def _alpha_skeleton_sha256(src: str) -> str:
    """Compute alpha-renamed AST skeleton digest (variable/function names normalized)."""
    tree = ast.parse(src)
    tokens: list[str] = []
    for node in ast.walk(tree):
        kind = type(node).__name__
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            tokens.append(f"Const:{type(node.value).__name__}")
        else:
            tokens.append(kind)
    return hashlib.sha256("|".join(tokens).encode("ascii")).hexdigest()


def _audit_exact_math_ast(src: str) -> list[str]:
    """Verify a quote checker AST contains zero float literals, float casts, or true-division."""
    tree = ast.parse(src)
    findings: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            findings.append(f"float_literal_line_{getattr(node, 'lineno', 0)}")
        elif isinstance(node, ast.Div):
            findings.append(f"true_div_line_{getattr(node, 'lineno', 0)}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "float":
            findings.append(f"float_call_line_{getattr(node, 'lineno', 0)}")
    return findings


def audit_dual_quote_checkers() -> dict[str, Any]:
    """Self-audit both quote checkers for exact-integer/Fraction hygiene and AST distinctness."""
    src_a = inspect.getsource(quote_checker_direct_q)
    src_b = inspect.getsource(quote_checker_lcm_int)
    findings_a = _audit_exact_math_ast(src_a)
    findings_b = _audit_exact_math_ast(src_b)
    sha_a = _alpha_skeleton_sha256(src_a)
    sha_b = _alpha_skeleton_sha256(src_b)
    return {
        "checker_a_findings": findings_a,
        "checker_b_findings": findings_b,
        "alpha_sha_a": sha_a[:16],
        "alpha_sha_b": sha_b[:16],
        "alpha_distinct": sha_a != sha_b,
    }


def verify_orthogonal_loop_via_cad_planar(
    segments_in: list[tuple[Fraction, Fraction, Fraction, Fraction]],
) -> dict[str, Any]:
    """Verify closed orthogonal footprint geometry via local `cad_takeoff.planar`."""
    try:
        from cad_takeoff.planar import analyze

        res = analyze(segments_in)
        return {
            "status": "PLANAR_CHAMBER_VERIFIED",
            "n_rooms": len(res["rooms"]),
            "total_area_sqin_q": sum((r["area"] for r in res["rooms"]), Fraction(0, 1)),
            "exterior_perim_in_q": (
                sum((r["perimeter"] for r in res["rooms"]), Fraction(0, 1))
                if len(res["rooms"]) == 1
                else res["wall_length"]
            ),
            "wall_length_in_q": res["wall_length"],
        }
    except Exception as exc:
        return {"status": "ABSTAIN_PLANAR_NON_CLOSED", "reason": str(exc)}
