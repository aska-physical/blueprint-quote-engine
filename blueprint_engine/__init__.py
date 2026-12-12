"""Local exact-arithmetic CAD vector takeoff and construction quote engine."""
from __future__ import annotations

from blueprint_engine.parsers import (
    EXACT_UNREDUCED_SCALES,
    STANDARD_ARCH_SCALES_Q,
    parse_dimension_exact_q,
    parse_scale_exact_q,
)
from blueprint_engine.rate_card import RateCard, RateItem, load_rate_card
from blueprint_engine.verifier import (
    audit_dual_quote_checkers,
    dual_checked_quote_cents,
    quote_checker_direct_q,
    quote_checker_lcm_int,
    verify_orthogonal_loop_via_cad_planar,
    verify_sheet_geometry_exact_q,
)
from blueprint_engine.quote_engine import compute_verified_quote

__all__ = [
    "EXACT_UNREDUCED_SCALES",
    "STANDARD_ARCH_SCALES_Q",
    "RateCard",
    "RateItem",
    "audit_dual_quote_checkers",
    "compute_verified_quote",
    "dual_checked_quote_cents",
    "load_rate_card",
    "parse_dimension_exact_q",
    "parse_scale_exact_q",
    "quote_checker_direct_q",
    "quote_checker_lcm_int",
    "verify_orthogonal_loop_via_cad_planar",
    "verify_sheet_geometry_exact_q",
]
