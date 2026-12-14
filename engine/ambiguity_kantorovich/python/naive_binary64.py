"""Unguarded IEEE-754 binary64 baseline blueprint parser for adversarial comparison.

Models standard float64 CAD takeoff practices:
  - float64 vertex coordinates & heuristic snapping (silently welds small unclosed gaps)
  - float64 Shoelace area without self-intersection, overlap, or Wilkinson-tube guards
  - trusts primary scale bar without cross-checking callouts or 3rd registration anchor
  - silently defaults unknown SKUs to $0.00 and ignores unit-family/rounding ties
  - uses uncertified float64 Newton steps for circular arcs & Bezier curves

Strictly isolated as an empirical benchmark baseline against the fail-closed exact engine.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .schema import BlueprintSheet, RateCardQ


@dataclass(frozen=True)
class NaiveBinary64Result:
    """Output of the unguarded IEEE-754 binary64 baseline parser."""

    sheet_id: str
    emitted_quote_cents: int
    abstained: bool
    warning_count: int


def _float_shoelace_area(coords: list[tuple[float, float]]) -> float:
    n = len(coords)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x0, y0 = coords[i]
        x1, y1 = coords[(i + 1) % n]
        acc += x0 * y1 - x1 * y0
    return abs(acc) * 0.5


def evaluate_blueprint_naive_binary64(sheet: BlueprintSheet, rate_card: RateCardQ) -> NaiveBinary64Result:
    """Evaluate a blueprint with a typical unguarded IEEE-754 binary64 takeoff parser."""
    # Only abstains on explicit NTS flag or completely missing scale bars
    if sheet.not_to_scale or not sheet.scale_bars:
        return NaiveBinary64Result(sheet_id=sheet.sheet_id, emitted_quote_cents=0, abstained=True, warning_count=1)

    bar = sheet.scale_bars[0]
    dx = float(bar.p1.x) - float(bar.p0.x)
    dy = float(bar.p1.y) - float(bar.p0.y)
    bar_len = math.hypot(dx, dy)
    if bar_len <= 0.0:
        return NaiveBinary64Result(sheet_id=sheet.sheet_id, emitted_quote_cents=0, abstained=True, warning_count=1)
    scale = float(bar.declared_length) / bar_len
    scale_sq = scale * scale

    sku_qty: dict[str, float] = {}
    warnings = 0

    for poly in sheet.polygons:
        # Typical heuristic CAD snapping: silently accepts segment start points as a closed loop
        coords = [(float(seg.p0.x), float(seg.p0.y)) for seg in poly.segments]
        area = _float_shoelace_area(coords) * scale_sq * float(poly.thickness_q)
        sku_qty[poly.sku_code] = sku_qty.get(poly.sku_code, 0.0) + area

    for arc in sheet.curved_arcs:
        r = float(arc.radius)
        if arc.arc_role == "quarter_fillet_subtract":
            area = -(r * r * (1.0 - math.pi * 0.25)) * scale_sq * float(arc.thickness_q)
        else:
            c = float(arc.chord_length)
            u = max(-1.0, min(1.0, c / (2.0 * r))) if r > 0.0 else 0.0
            alpha = 2.0 * math.asin(u)
            seg_area = 0.5 * r * r * (alpha - math.sin(alpha))
            area = (-seg_area if arc.arc_role == "circular_segment_subtract" else seg_area) * scale_sq * float(
                arc.thickness_q
            )
        sku_qty[arc.sku_code] = sku_qty.get(arc.sku_code, 0.0) + area

    for wall in sheet.bezier_walls:
        # Uncertified float64 Newton for Bezier trim
        p0x, p0y = float(wall.p0.x), float(wall.p0.y)
        p1x, p1y = float(wall.p1.x), float(wall.p1.y)
        p2x, p2y = float(wall.p2.x), float(wall.p2.y)
        ax = p0x - 2.0 * p1x + p2x
        ay = p0y - 2.0 * p1y + p2y
        bx = 2.0 * (p1x - p0x)
        by = 2.0 * (p1y - p0y)
        ca = float(wall.trim_a) * ax + float(wall.trim_b) * ay
        cb = float(wall.trim_a) * bx + float(wall.trim_b) * by
        cc = float(wall.trim_a) * p0x + float(wall.trim_b) * p0y + float(wall.trim_c)
        t = float(wall.init_t)
        for _ in range(4):
            df = 2.0 * ca * t + cb
            if abs(df) > 1e-15:
                t -= ((ca * t + cb) * t + cc) / df
        t = max(0.0, min(1.0, t))
        ori = abs((p1x - p0x) * (p2y - p0y) - (p1y - p0y) * (p2x - p0x))
        area = (t * t * t) * ori / 3.0 * scale_sq * float(wall.thickness_q)
        if wall.area_sign < 0:
            area = -area
        sku_qty[wall.sku_code] = sku_qty.get(wall.sku_code, 0.0) + area

    direct = 0.0
    for code, qty in sku_qty.items():
        item = rate_card.items.get(code)
        if item is None:
            # Silent $0.00 fallback for unmapped SKU
            warnings += 1
            continue
        bill_q = max(float(item.min_billable_qty), max(0.0, qty))
        direct += bill_q * float(item.rate_cents) * (1.0 + float(item.waste_factor))

    mult = (
        (1.0 + float(rate_card.overhead_rate))
        * (1.0 + float(rate_card.profit_rate))
        * (1.0 + float(rate_card.tax_rate))
    )
    total_float = (direct + float(rate_card.mobilization_cents)) * mult
    emitted = int(math.floor(total_float + 0.5))
    return NaiveBinary64Result(
        sheet_id=sheet.sheet_id, emitted_quote_cents=emitted, abstained=False, warning_count=warnings
    )
