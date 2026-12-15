"""Exact-rational blueprint ambiguity detection and Kantorovich certification package."""
from __future__ import annotations

from .ambiguity_detector import (
    AmbiguityCertificate,
    BlueprintEvaluation,
    evaluate_blueprint_exact,
)
from .exact_geometry import (
    orient2d_q,
    point_in_polygon_winding_q,
    point_to_segment_dist_sq_q,
    polygon_is_self_intersecting_q,
    polygons_overlap_positive_area_q,
    segments_intersect_q,
    shoelace_twice_area_q,
)
from .kantorovich import (
    KantorovichCertificate,
    certify_arc_fillet_line_intersection_q,
    certify_bezier_wall_line_intersection_q,
    certify_kantorovich_1d_q,
    certify_kantorovich_2d_q,
    certify_rigid_registration_q,
)
from .schema import (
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

__all__ = [
    "AmbiguityCertificate",
    "BlueprintEvaluation",
    "BlueprintSheet",
    "CurvedArcFillet",
    "DimensionCallout",
    "KantorovichCertificate",
    "LabelAnnotation",
    "PointQ",
    "PolygonRegion",
    "QuadraticBezierWall",
    "RateCardQ",
    "RateItemQ",
    "RigidRegistrationPair",
    "ScaleBar",
    "SegmentQ",
    "certify_arc_fillet_line_intersection_q",
    "certify_bezier_wall_line_intersection_q",
    "certify_kantorovich_1d_q",
    "certify_kantorovich_2d_q",
    "certify_rigid_registration_q",
    "evaluate_blueprint_exact",
    "orient2d_q",
    "point_in_polygon_winding_q",
    "point_to_segment_dist_sq_q",
    "polygon_is_self_intersecting_q",
    "polygons_overlap_positive_area_q",
    "segments_intersect_q",
    "shoelace_twice_area_q",
]
