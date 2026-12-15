"""Exact-rational data structures for vector blueprint graphs and rate cards.

All coordinates, dimensions, scale factors, tolerances, and pricing factors are
represented exclusively as exact integers or `fractions.Fraction`. Floating-point
inputs are rejected at construction time so silent rounding drift cannot enter
the exact takeoff pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction


def require_fraction(value: Fraction | int, name: str) -> Fraction:
    """Validate and convert an int or Fraction without accepting floats or bools."""
    if isinstance(value, bool):
        raise TypeError(f"{name}: boolean values are forbidden")
    if isinstance(value, Fraction):
        return value
    if isinstance(value, int):
        return Fraction(value, 1)
    raise TypeError(f"{name}: expected Fraction or int, got {type(value).__name__}")


def require_nonneg_int(value: int, name: str) -> int:
    """Validate a non-negative integer without accepting bools or floats."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name}: expected int, got {type(value).__name__}")
    if value < 0:
        raise ValueError(f"{name}: negative integer ({value}) is forbidden")
    return value


@dataclass(frozen=True)
class PointQ:
    """Exact rational 2D blueprint coordinate in sheet drawing units."""

    x: Fraction
    y: Fraction

    def __post_init__(self) -> None:
        object.__setattr__(self, "x", require_fraction(self.x, "PointQ.x"))
        object.__setattr__(self, "y", require_fraction(self.y, "PointQ.y"))

    def as_pair_str(self) -> list[str]:
        return [f"{self.x.numerator}/{self.x.denominator}", f"{self.y.numerator}/{self.y.denominator}"]


@dataclass(frozen=True)
class SegmentQ:
    """Directed exact-rational vector segment between two blueprint vertices."""

    seg_id: str
    p0: PointQ
    p1: PointQ


@dataclass(frozen=True)
class PolygonRegion:
    """Takeoff polygon defined by an ordered chain of directed vector segments."""

    region_id: str
    sku_code: str
    unit: str
    segments: tuple[SegmentQ, ...]
    layer: str = "slab"
    thickness_q: Fraction = Fraction(1, 1)

    def __post_init__(self) -> None:
        object.__setattr__(self, "thickness_q", require_fraction(self.thickness_q, "PolygonRegion.thickness_q"))


@dataclass(frozen=True)
class ScaleBar:
    """Drawing scale bar pairing exact PDF vector endpoints with a printed real length."""

    bar_id: str
    p0: PointQ
    p1: PointQ
    declared_length: Fraction
    declared_unit: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "declared_length", require_fraction(self.declared_length, "ScaleBar.declared_length")
        )


@dataclass(frozen=True)
class DimensionCallout:
    """Printed architectural/civil dimension annotation linked to a measured vector span."""

    callout_id: str
    segment_id: str
    p0: PointQ
    p1: PointQ
    printed_length: Fraction
    unit: str
    tolerance: Fraction = Fraction(1, 48)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "printed_length", require_fraction(self.printed_length, "DimensionCallout.printed_length")
        )
        object.__setattr__(self, "tolerance", require_fraction(self.tolerance, "DimensionCallout.tolerance"))


@dataclass(frozen=True)
class LabelAnnotation:
    """Floating text label or material callout whose attachment to walls/zones is audited."""

    label_id: str
    anchor: PointQ
    text: str
    candidate_ids: tuple[str, ...] = ()
    bound_element_id: str | None = None


@dataclass(frozen=True)
class CurvedArcFillet:
    """Circular arc fillet or bay-window segment certified via rational Newton-Kantorovich."""

    arc_id: str
    sku_code: str
    unit: str
    center: PointQ
    radius: Fraction
    line_origin: PointQ
    line_dir: PointQ
    init_t: Fraction
    chord_length: Fraction
    arc_role: str = "quarter_fillet_subtract"
    thickness_q: Fraction = Fraction(1, 1)

    def __post_init__(self) -> None:
        object.__setattr__(self, "radius", require_fraction(self.radius, "CurvedArcFillet.radius"))
        object.__setattr__(self, "init_t", require_fraction(self.init_t, "CurvedArcFillet.init_t"))
        object.__setattr__(self, "chord_length", require_fraction(self.chord_length, "CurvedArcFillet.chord_length"))
        object.__setattr__(self, "thickness_q", require_fraction(self.thickness_q, "CurvedArcFillet.thickness_q"))


@dataclass(frozen=True)
class QuadraticBezierWall:
    """Quadratic Bezier wall bulge trimmed by a line ax + by + c = 0."""

    curve_id: str
    sku_code: str
    unit: str
    p0: PointQ
    p1: PointQ
    p2: PointQ
    trim_a: Fraction
    trim_b: Fraction
    trim_c: Fraction
    init_t: Fraction
    area_sign: int = 1
    thickness_q: Fraction = Fraction(1, 1)

    def __post_init__(self) -> None:
        object.__setattr__(self, "trim_a", require_fraction(self.trim_a, "QuadraticBezierWall.trim_a"))
        object.__setattr__(self, "trim_b", require_fraction(self.trim_b, "QuadraticBezierWall.trim_b"))
        object.__setattr__(self, "trim_c", require_fraction(self.trim_c, "QuadraticBezierWall.trim_c"))
        object.__setattr__(self, "init_t", require_fraction(self.init_t, "QuadraticBezierWall.init_t"))
        object.__setattr__(self, "thickness_q", require_fraction(self.thickness_q, "QuadraticBezierWall.thickness_q"))


@dataclass(frozen=True)
class RigidRegistrationPair:
    """Rotated scale-fit registration control pairs (R(theta) p + t = q) for angled wings."""

    reg_id: str
    p1: PointQ
    p2: PointQ
    q1: PointQ
    q2: PointQ
    init_c: Fraction
    init_s: Fraction
    init_k: Fraction
    check_p3: PointQ | None = None
    check_q3: PointQ | None = None
    check_tol: Fraction = Fraction(1, 100)

    def __post_init__(self) -> None:
        object.__setattr__(self, "init_c", require_fraction(self.init_c, "RigidRegistrationPair.init_c"))
        object.__setattr__(self, "init_s", require_fraction(self.init_s, "RigidRegistrationPair.init_s"))
        object.__setattr__(self, "init_k", require_fraction(self.init_k, "RigidRegistrationPair.init_k"))
        object.__setattr__(self, "check_tol", require_fraction(self.check_tol, "RigidRegistrationPair.check_tol"))


@dataclass(frozen=True)
class RateItemQ:
    """Exact-integer unit rate schedule entry (in minor currency units / cents)."""

    code: str
    unit: str
    rate_cents: int
    waste_factor: Fraction = Fraction(0, 1)
    min_billable_qty: Fraction = Fraction(0, 1)

    def __post_init__(self) -> None:
        require_nonneg_int(self.rate_cents, f"RateItemQ[{self.code}].rate_cents")
        object.__setattr__(self, "waste_factor", require_fraction(self.waste_factor, "RateItemQ.waste_factor"))
        object.__setattr__(
            self, "min_billable_qty", require_fraction(self.min_billable_qty, "RateItemQ.min_billable_qty")
        )
        if self.waste_factor < 0:
            raise ValueError(f"RateItemQ[{self.code}].waste_factor must be non-negative")
        if self.min_billable_qty < 0:
            raise ValueError(f"RateItemQ[{self.code}].min_billable_qty must be non-negative")


@dataclass(frozen=True)
class RateCardQ:
    """Exact-rational bill-of-quantities pricing schedule."""

    currency: str
    items: dict[str, RateItemQ]
    overhead_rate: Fraction = Fraction(10, 100)
    profit_rate: Fraction = Fraction(8, 100)
    tax_rate: Fraction = Fraction(13, 100)
    mobilization_cents: int = 0
    rounding_mode: str = "half_up_cent"

    def __post_init__(self) -> None:
        object.__setattr__(self, "overhead_rate", require_fraction(self.overhead_rate, "RateCardQ.overhead_rate"))
        object.__setattr__(self, "profit_rate", require_fraction(self.profit_rate, "RateCardQ.profit_rate"))
        object.__setattr__(self, "tax_rate", require_fraction(self.tax_rate, "RateCardQ.tax_rate"))
        require_nonneg_int(self.mobilization_cents, "RateCardQ.mobilization_cents")
        if self.overhead_rate < 0 or self.profit_rate < 0 or self.tax_rate < 0:
            raise ValueError("RateCardQ markup/tax rates must be non-negative")


@dataclass(frozen=True)
class BlueprintSheet:
    """Complete exact-rational blueprint vector graph for ambiguity auditing and quoting."""

    sheet_id: str
    unit_system: str
    scale_bars: tuple[ScaleBar, ...]
    polygons: tuple[PolygonRegion, ...]
    dimension_callouts: tuple[DimensionCallout, ...] = ()
    labels: tuple[LabelAnnotation, ...] = ()
    curved_arcs: tuple[CurvedArcFillet, ...] = ()
    bezier_walls: tuple[QuadraticBezierWall, ...] = ()
    registrations: tuple[RigidRegistrationPair, ...] = ()
    not_to_scale: bool = False
    wilkinson_gap_tol: Fraction = Fraction(1, 1000)
    wilkinson_collinear_tol: Fraction = Fraction(1, 10000)
    label_attach_margin: Fraction = Fraction(1, 2)
    label_max_radius: Fraction = Fraction(20, 1)
    max_quote_interval_cents: Fraction = Fraction(1, 1)
    metadata: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "wilkinson_gap_tol", require_fraction(self.wilkinson_gap_tol, "BlueprintSheet.wilkinson_gap_tol")
        )
        object.__setattr__(
            self,
            "wilkinson_collinear_tol",
            require_fraction(self.wilkinson_collinear_tol, "BlueprintSheet.wilkinson_collinear_tol"),
        )
        object.__setattr__(
            self,
            "label_attach_margin",
            require_fraction(self.label_attach_margin, "BlueprintSheet.label_attach_margin"),
        )
        object.__setattr__(
            self, "label_max_radius", require_fraction(self.label_max_radius, "BlueprintSheet.label_max_radius")
        )
        object.__setattr__(
            self,
            "max_quote_interval_cents",
            require_fraction(self.max_quote_interval_cents, "BlueprintSheet.max_quote_interval_cents"),
        )
        for tol_name in (
            "wilkinson_gap_tol",
            "wilkinson_collinear_tol",
            "label_attach_margin",
            "label_max_radius",
            "max_quote_interval_cents",
        ):
            if getattr(self, tol_name) < 0:
                raise ValueError(f"BlueprintSheet.{tol_name} must be non-negative")
