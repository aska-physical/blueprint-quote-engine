"""Zero-float exact rational computational geometry for blueprint takeoff.

Every predicate (orient2d, segment intersection, Dan Sunday winding number,
Shoelace signed area, point-to-segment distance squared, Wilkinson-tube
proximity, self-intersection, and pairwise polygon overlap) is computed purely
in `fractions.Fraction` and `int`. No floating-point operations are used.
"""
from __future__ import annotations

from fractions import Fraction
from typing import Sequence

from .schema import PointQ, SegmentQ


def orient2d_q(a: PointQ, b: PointQ, c: PointQ) -> Fraction:
    """Exact signed twice-area of triangle (a, b, c): det([b-a, c-a])."""
    return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)


def dist_sq_q(a: PointQ, b: PointQ) -> Fraction:
    """Exact squared Euclidean distance between two rational points."""
    dx = b.x - a.x
    dy = b.y - a.y
    return dx * dx + dy * dy


def point_on_segment_q(p: PointQ, a: PointQ, b: PointQ) -> bool:
    """Return True iff p lies on the closed segment [a, b]."""
    if orient2d_q(a, b, p) != 0:
        return False
    min_x = a.x if a.x <= b.x else b.x
    max_x = b.x if a.x <= b.x else a.x
    min_y = a.y if a.y <= b.y else b.y
    max_y = b.y if a.y <= b.y else a.y
    return min_x <= p.x <= max_x and min_y <= p.y <= max_y


def point_to_segment_dist_sq_q(p: PointQ, a: PointQ, b: PointQ) -> Fraction:
    """Exact squared Euclidean distance from point p to closed segment [a, b]."""
    dx = b.x - a.x
    dy = b.y - a.y
    len_sq = dx * dx + dy * dy
    if len_sq == 0:
        return dist_sq_q(p, a)
    dot = (p.x - a.x) * dx + (p.y - a.y) * dy
    if dot <= 0:
        return dist_sq_q(p, a)
    if dot >= len_sq:
        return dist_sq_q(p, b)
    cross = (p.x - a.x) * dy - (p.y - a.y) * dx
    return (cross * cross) / len_sq


def segments_intersect_q(a: PointQ, b: PointQ, c: PointQ, d: PointQ) -> tuple[str, PointQ | None]:
    """Classify exact intersection of closed segments [a, b] and [c, d].

    Returns `(kind, witness_point)` where `kind` is one of:
      - `"NONE"`: disjoint
      - `"PROPER"`: strictly interior crossing at unique rational witness point
      - `"ENDPOINT"`: touch at a single shared/boundary point
      - `"COLLINEAR_OVERLAP"`: positive-length collinear overlap (midpoint witness)
    """
    o1 = orient2d_q(a, b, c)
    o2 = orient2d_q(a, b, d)
    o3 = orient2d_q(c, d, a)
    o4 = orient2d_q(c, d, b)

    if o1 == 0 and o2 == 0 and o3 == 0 and o4 == 0:
        # Collinear segments: compare along dominant axis
        use_x = (a.x != b.x) or (c.x != d.x)
        if use_x:
            a1, b1 = (a, b) if a.x <= b.x else (b, a)
            c1, d1 = (c, d) if c.x <= d.x else (d, c)
            lo = a1 if a1.x >= c1.x else c1
            hi = b1 if b1.x <= d1.x else d1
            if lo.x > hi.x:
                return ("NONE", None)
            if lo.x == hi.x:
                return ("ENDPOINT", lo)
            mid = PointQ((lo.x + hi.x) / 2, (lo.y + hi.y) / 2)
            return ("COLLINEAR_OVERLAP", mid)
        a1, b1 = (a, b) if a.y <= b.y else (b, a)
        c1, d1 = (c, d) if c.y <= d.y else (d, c)
        lo = a1 if a1.y >= c1.y else c1
        hi = b1 if b1.y <= d1.y else d1
        if lo.y > hi.y:
            return ("NONE", None)
        if lo.y == hi.y:
            return ("ENDPOINT", lo)
        mid = PointQ((lo.x + hi.x) / 2, (lo.y + hi.y) / 2)
        return ("COLLINEAR_OVERLAP", mid)

    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
        denom = (b.x - a.x) * (d.y - c.y) - (b.y - a.y) * (d.x - c.x)
        if denom == 0:
            raise RuntimeError("Degenerate denominator during proper segment intersection")
        num = (c.x - a.x) * (d.y - c.y) - (c.y - a.y) * (d.x - c.x)
        t = num / denom
        ix = a.x + t * (b.x - a.x)
        iy = a.y + t * (b.y - a.y)
        return ("PROPER", PointQ(ix, iy))

    if o1 == 0 and point_on_segment_q(c, a, b):
        return ("ENDPOINT", c)
    if o2 == 0 and point_on_segment_q(d, a, b):
        return ("ENDPOINT", d)
    if o3 == 0 and point_on_segment_q(a, c, d):
        return ("ENDPOINT", a)
    if o4 == 0 and point_on_segment_q(b, c, d):
        return ("ENDPOINT", b)

    return ("NONE", None)


def shoelace_twice_area_q(vertices: Sequence[PointQ]) -> Fraction:
    """Exact signed twice-area via Shoelace formula: sum(x_i * y_{i+1} - x_{i+1} * y_i)."""
    n = len(vertices)
    if n < 3:
        return Fraction(0, 1)
    total = Fraction(0, 1)
    for i in range(n):
        p = vertices[i]
        q = vertices[(i + 1) % n]
        total += p.x * q.y - q.x * p.y
    return total


def winding_number_q(p: PointQ, vertices: Sequence[PointQ]) -> int:
    """Exact Dan Sunday winding number for point p not on the polygon boundary."""
    n = len(vertices)
    wn = 0
    for i in range(n):
        vi = vertices[i]
        vj = vertices[(i + 1) % n]
        if vi.y <= p.y:
            if vj.y > p.y and orient2d_q(vi, vj, p) > 0:
                wn += 1
        else:
            if vj.y <= p.y and orient2d_q(vi, vj, p) < 0:
                wn -= 1
    return wn


def point_in_polygon_winding_q(p: PointQ, vertices: Sequence[PointQ]) -> str:
    """Classify point p relative to a closed polygon: INSIDE, BOUNDARY, or OUTSIDE."""
    n = len(vertices)
    if n < 3:
        return "OUTSIDE"
    for i in range(n):
        if point_on_segment_q(p, vertices[i], vertices[(i + 1) % n]):
            return "BOUNDARY"
    return "INSIDE" if winding_number_q(p, vertices) != 0 else "OUTSIDE"


def polygon_perimeter_sq_terms_q(vertices: Sequence[PointQ]) -> list[Fraction]:
    """Exact squared lengths of all polygon edges."""
    n = len(vertices)
    return [dist_sq_q(vertices[i], vertices[(i + 1) % n]) for i in range(n)]


def check_segment_chain_closure_q(segments: Sequence[SegmentQ]) -> list[tuple[int, int, PointQ, PointQ, Fraction]]:
    """Return list of unclosed gaps `(idx, next_idx, p_end, p_next_start, gap_sq)`."""
    n = len(segments)
    if n < 3:
        return [(0, 0, segments[0].p0, segments[-1].p1, Fraction(1, 1))] if n > 0 else []
    gaps: list[tuple[int, int, PointQ, PointQ, Fraction]] = []
    for i in range(n):
        nxt = (i + 1) % n
        end_pt = segments[i].p1
        start_pt = segments[nxt].p0
        if end_pt.x != start_pt.x or end_pt.y != start_pt.y:
            gaps.append((i, nxt, end_pt, start_pt, dist_sq_q(end_pt, start_pt)))
    return gaps


def polygon_is_self_intersecting_q(vertices: Sequence[PointQ]) -> tuple[bool, PointQ | None, tuple[int, int] | None]:
    """Check whether any non-adjacent edges intersect or adjacent edges fold collinearly."""
    n = len(vertices)
    if n < 3:
        return (True, vertices[0] if vertices else None, (0, 0))

    # Zero-length edge or immediate hairpin fold
    for i in range(n):
        a = vertices[i]
        b = vertices[(i + 1) % n]
        c = vertices[(i + 2) % n]
        if a == b:
            return (True, a, (i, (i + 1) % n))
        if orient2d_q(a, b, c) == 0:
            dot = (b.x - a.x) * (c.x - b.x) + (b.y - a.y) * (c.y - b.y)
            if dot < 0:
                return (True, b, (i, (i + 1) % n))

    for i in range(n):
        a = vertices[i]
        b = vertices[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            c = vertices[j]
            d = vertices[(j + 1) % n]
            kind, witness = segments_intersect_q(a, b, c, d)
            if kind != "NONE":
                return (True, witness, (i, j))
    return (False, None, None)


def _point_in_closed_triangle_q(p: PointQ, a: PointQ, b: PointQ, c: PointQ) -> bool:
    """Return True iff p lies inside or on the boundary of CCW triangle (a, b, c)."""
    return orient2d_q(a, b, p) >= 0 and orient2d_q(b, c, p) >= 0 and orient2d_q(c, a, p) >= 0


def polygon_ear_interior_point_q(vertices: Sequence[PointQ]) -> PointQ | None:
    """Compute a certified strictly-interior rational point of a simple polygon via an ear."""
    n = len(vertices)
    if n < 3:
        return None
    twice_area = shoelace_twice_area_q(vertices)
    if twice_area == 0:
        return None
    pts = list(vertices) if twice_area > 0 else list(reversed(vertices))

    # Remove strictly collinear redundant boundary vertices before ear search
    clean: list[PointQ] = []
    m = len(pts)
    for i in range(m):
        prev_p = pts[(i - 1) % m]
        curr_p = pts[i]
        next_p = pts[(i + 1) % m]
        if orient2d_q(prev_p, curr_p, next_p) != 0:
            clean.append(curr_p)
    if len(clean) < 3:
        return None
    k = len(clean)
    for i in range(k):
        a = clean[(i - 1) % k]
        b = clean[i]
        c = clean[(i + 1) % k]
        if orient2d_q(a, b, c) <= 0:
            continue
        is_ear = True
        for j in range(k):
            if j in ((i - 1) % k, i, (i + 1) % k):
                continue
            if _point_in_closed_triangle_q(clean[j], a, b, c):
                is_ear = False
                break
        if is_ear:
            centroid = PointQ((a.x + b.x + c.x) / 3, (a.y + b.y + c.y) / 3)
            if point_in_polygon_winding_q(centroid, clean) == "INSIDE":
                return centroid
    return None


def polygons_overlap_positive_area_q(
    verts_a: Sequence[PointQ], verts_b: Sequence[PointQ]
) -> tuple[bool, PointQ | None, str]:
    """Detect whether two simple polygons share positive-area overlap.

    Adjacent rooms sharing a common wall edge or corner vertex return `(False, None, "DISJOINT_OR_TOUCHING")`.
    Proper edge crossings, strict vertex containment, strict edge-midpoint containment,
    or strict ear-centroid containment return `(True, witness_point, reason)`.
    """
    na = len(verts_a)
    nb = len(verts_b)
    if na < 3 or nb < 3:
        return (False, None, "DEGENERATE")

    # Quick exact bounding-box rejection
    min_ax = min(p.x for p in verts_a)
    max_ax = max(p.x for p in verts_a)
    min_ay = min(p.y for p in verts_a)
    max_ay = max(p.y for p in verts_a)
    min_bx = min(p.x for p in verts_b)
    max_bx = max(p.x for p in verts_b)
    min_by = min(p.y for p in verts_b)
    max_by = max(p.y for p in verts_b)
    if max_ax <= min_bx or max_bx <= min_ax or max_ay <= min_by or max_by <= min_ay:
        return (False, None, "BBOX_DISJOINT")

    # 1. Proper edge crossings
    for i in range(na):
        a0, a1 = verts_a[i], verts_a[(i + 1) % na]
        for j in range(nb):
            b0, b1 = verts_b[j], verts_b[(j + 1) % nb]
            kind, witness = segments_intersect_q(a0, a1, b0, b1)
            if kind == "PROPER":
                return (True, witness, "PROPER_EDGE_CROSSING")

    # 2. Strict vertex containment
    for p in verts_a:
        if point_in_polygon_winding_q(p, verts_b) == "INSIDE":
            return (True, p, "VERTEX_STRICTLY_INSIDE")
    for p in verts_b:
        if point_in_polygon_winding_q(p, verts_a) == "INSIDE":
            return (True, p, "VERTEX_STRICTLY_INSIDE")

    # 3. Strict edge-midpoint containment
    for i in range(na):
        p0, p1 = verts_a[i], verts_a[(i + 1) % na]
        mid = PointQ((p0.x + p1.x) / 2, (p0.y + p1.y) / 2)
        if point_in_polygon_winding_q(mid, verts_b) == "INSIDE":
            return (True, mid, "EDGE_MIDPOINT_INSIDE")
    for j in range(nb):
        p0, p1 = verts_b[j], verts_b[(j + 1) % nb]
        mid = PointQ((p0.x + p1.x) / 2, (p0.y + p1.y) / 2)
        if point_in_polygon_winding_q(mid, verts_a) == "INSIDE":
            return (True, mid, "EDGE_MIDPOINT_INSIDE")

    # 4. Exact ear-centroid containment (catches identical or boundary-shared nested polygons)
    ear_a = polygon_ear_interior_point_q(verts_a)
    if ear_a is not None and point_in_polygon_winding_q(ear_a, verts_b) == "INSIDE":
        return (True, ear_a, "EAR_INTERIOR_CONTAINMENT")
    ear_b = polygon_ear_interior_point_q(verts_b)
    if ear_b is not None and point_in_polygon_winding_q(ear_b, verts_a) == "INSIDE":
        return (True, ear_b, "EAR_INTERIOR_CONTAINMENT")

    return (False, None, "DISJOINT_OR_TOUCHING")


def distance_diff_within_margin_q(d1_sq: Fraction, d2_sq: Fraction, margin: Fraction) -> bool:
    """Exact square-root-free check for `sqrt(d2_sq) - sqrt(d1_sq) <= margin` with `0 <= d1_sq <= d2_sq`."""
    if d1_sq < 0 or d2_sq < 0 or margin < 0:
        raise ValueError("Distances squared and margin must be non-negative")
    if d2_sq < d1_sq:
        d1_sq, d2_sq = d2_sq, d1_sq
    delta = d2_sq - d1_sq - margin * margin
    if delta <= 0:
        return True
    return delta * delta <= 4 * margin * margin * d1_sq


def wilkinson_polygon_proximity_q(
    vertices: Sequence[PointQ], pinch_tol: Fraction, collinear_tol: Fraction
) -> tuple[bool, PointQ | None, str, Fraction]:
    """Detect Wilkinson-tube near-touching pinches and razor-thin near-collinear cliffs."""
    n = len(vertices)
    pinch_tol_sq = pinch_tol * pinch_tol
    collinear_tol_sq = collinear_tol * collinear_tol

    # 1. Near-collinear razor slivers: 0 < h^2 = orient2d^2 / |c - a|^2 <= collinear_tol^2
    for i in range(n):
        a = vertices[(i - 1) % n]
        b = vertices[i]
        c = vertices[(i + 1) % n]
        ori = orient2d_q(a, b, c)
        base_sq = dist_sq_q(a, c)
        if ori != 0 and base_sq > 0:
            height_sq = (ori * ori) / base_sq
            if height_sq <= collinear_tol_sq:
                return (True, b, "WILKINSON_NEAR_COLLINEAR_CLIFF", height_sq)

    # 2. Non-adjacent vertex-to-edge near-touching pinch: 0 < d^2 <= pinch_tol^2
    for i in range(n):
        v = vertices[i]
        for j in range(n):
            if j == i or (j + 1) % n == i:
                continue
            e0 = vertices[j]
            e1 = vertices[(j + 1) % n]
            dsq = point_to_segment_dist_sq_q(v, e0, e1)
            if 0 < dsq <= pinch_tol_sq:
                return (True, v, "WILKINSON_NEAR_TOUCH_PINCH", dsq)

    return (False, None, "WELL_CONDITIONED", Fraction(0, 1))
