"""Exact rational Newton-Kantorovich contraction and uniqueness certifier.

Certifies existence and uniqueness of roots for nonlinear architectural vector
primitives purely in `fractions.Fraction` and exact integers (zero floats):
  1. Circular arc fillet / line-circle intersection and exact area enclosure.
  2. Quadratic Bezier wall-curve / line trim intersection and exact parabolic
     bulge area enclosure.
  3. Rotated scale-fit registration R(theta) p + t = q (SO(2) unit-circle +
     baseline alignment + uniform scale factor) for angled wings (15/30/45 deg).

For every quadratic system F(x) = 0 with globally constant exact Lipschitz
bound L on DF, we iterate exact rational Newton steps (with rational rounding
of intermediate iterates to keep denominators bounded!) and then certify at x_0:
    beta = ||DF(x_0)^{-1}||_inf,
    eta  = ||DF(x_0)^{-1} F(x_0)||_inf,
    h    = beta * eta * L <= 1/2   (exact rational comparison: 2*beta*eta*L <= 1).

When h <= 1/2, Newton-Kantorovich guarantees a unique root x* inside the
certified ball B_inf(x_0, r_cert) with r_cert = (1 - s) / (beta * L) <= 2 * eta
where s in Q satisfies 0 <= s and s^2 <= 1 - 2*h, and uniqueness inside
B_inf(x_0, r_uniq) with r_uniq = (1 + s) / (beta * L).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from .exact_geometry import dist_sq_q, orient2d_q
from .schema import CurvedArcFillet, PointQ, QuadraticBezierWall, RigidRegistrationPair


@dataclass(frozen=True)
class KantorovichCertificate:
    """Exact rational Newton-Kantorovich existence & uniqueness certificate."""

    certified: bool
    primitive_id: str
    primitive_kind: str
    x0: tuple[Fraction, ...]
    beta: Fraction
    eta: Fraction
    lipschitz_L: Fraction
    h_value: Fraction
    discriminant: Fraction
    sqrt_lb_s: Fraction
    r_cert: Fraction
    r_uniq: Fraction
    reason: str


def rational_sqrt_floor_q(val: Fraction, scale_pow10: int = 12) -> Fraction:
    """Compute exact rational s >= 0 with s^2 <= val using integer math.isqrt only."""
    if val < 0:
        raise ValueError("Cannot take rational sqrt floor of negative Fraction")
    if val == 0:
        return Fraction(0, 1)
    k = 10**scale_pow10
    # s = floor(k * sqrt(num / den)) / k = isqrt(num * k^2 // den) / k
    scaled = (val.numerator * k * k) // val.denominator
    root_int = math.isqrt(scaled)
    s = Fraction(root_int, k)
    if s * s > val:
        raise RuntimeError("Integer isqrt floor invariant violated")
    return s


def _round_fraction_denom(q: Fraction, denom_limit: int = 10**12) -> Fraction:
    """Round an intermediate Newton iterate to bounded denominator (certification is always exact at final x0)."""
    if q.denominator <= denom_limit:
        return q
    # Exact nearest rational with denominator denom_limit
    num = (2 * q.numerator * denom_limit + q.denominator) // (2 * q.denominator)
    return Fraction(num, denom_limit)


def certify_kantorovich_1d_q(
    primitive_id: str,
    primitive_kind: str,
    a: Fraction,
    b: Fraction,
    c: Fraction,
    x_init: Fraction,
    *,
    newton_steps: int = 4,
    denom_limit: int = 10**12,
) -> KantorovichCertificate:
    """Exact rational Newton-Kantorovich certifier for scalar quadratic F(t) = a t^2 + b t + c = 0.

    Global exact Lipschitz constant on F'(t) = 2 a t + b is L = 2 |a|.
    """
    x0 = x_init
    for _ in range(newton_steps):
        f_val = (a * x0 + b) * x0 + c
        df_val = 2 * a * x0 + b
        if df_val == 0:
            break
        x_next = x0 - f_val / df_val
        x0 = _round_fraction_denom(x_next, denom_limit)

    f_val = (a * x0 + b) * x0 + c
    df_val = 2 * a * x0 + b
    if df_val == 0:
        return KantorovichCertificate(
            certified=False,
            primitive_id=primitive_id,
            primitive_kind=primitive_kind,
            x0=(x0,),
            beta=Fraction(0, 1),
            eta=Fraction(0, 1),
            lipschitz_L=abs(2 * a),
            h_value=Fraction(1, 1),
            discriminant=Fraction(-1, 1),
            sqrt_lb_s=Fraction(0, 1),
            r_cert=Fraction(0, 1),
            r_uniq=Fraction(0, 1),
            reason="SINGULAR_DERIVATIVE_AT_TANGENCY",
        )

    beta = abs(Fraction(1, 1) / df_val)
    eta = abs(f_val / df_val)
    lip = abs(2 * a)

    if lip == 0:
        # Linear case: exact root is x0 - f_val/df_val; certify zero radius at exact root
        x_exact = x0 - f_val / df_val
        return KantorovichCertificate(
            certified=True,
            primitive_id=primitive_id,
            primitive_kind=primitive_kind,
            x0=(x_exact,),
            beta=beta,
            eta=Fraction(0, 1),
            lipschitz_L=Fraction(0, 1),
            h_value=Fraction(0, 1),
            discriminant=Fraction(1, 1),
            sqrt_lb_s=Fraction(1, 1),
            r_cert=Fraction(0, 1),
            r_uniq=Fraction(10**9, 1),
            reason="CERTIFIED_LINEAR_EXACT",
        )

    h_val = beta * eta * lip
    disc = Fraction(1, 1) - 2 * h_val
    if disc < 0:
        return KantorovichCertificate(
            certified=False,
            primitive_id=primitive_id,
            primitive_kind=primitive_kind,
            x0=(x0,),
            beta=beta,
            eta=eta,
            lipschitz_L=lip,
            h_value=h_val,
            discriminant=disc,
            sqrt_lb_s=Fraction(0, 1),
            r_cert=Fraction(0, 1),
            r_uniq=Fraction(0, 1),
            reason="KANTOROVICH_H_EXCEEDS_HALF",
        )

    s_lb = rational_sqrt_floor_q(disc, scale_pow10=12)
    # Guarantee s_lb >= 1 - 2h so r_cert <= 2*eta strictly
    if s_lb < disc:
        s_lb = disc
    if s_lb * s_lb > disc:
        raise RuntimeError("Kantorovich sqrt lower bound exceeded discriminant")
    denom_bl = beta * lip
    r_cert = (Fraction(1, 1) - s_lb) / denom_bl
    r_uniq = (Fraction(1, 1) + s_lb) / denom_bl
    return KantorovichCertificate(
        certified=True,
        primitive_id=primitive_id,
        primitive_kind=primitive_kind,
        x0=(x0,),
        beta=beta,
        eta=eta,
        lipschitz_L=lip,
        h_value=h_val,
        discriminant=disc,
        sqrt_lb_s=s_lb,
        r_cert=r_cert,
        r_uniq=r_uniq,
        reason="CERTIFIED_KANTOROVICH_1D",
    )


def certify_kantorovich_2d_q(
    primitive_id: str,
    primitive_kind: str,
    f_eval,
    jac_eval,
    lipschitz_L: Fraction,
    x_init: tuple[Fraction, Fraction],
    *,
    newton_steps: int = 5,
    denom_limit: int = 10**12,
) -> KantorovichCertificate:
    """Exact rational Newton-Kantorovich certifier in R^2 under ||.||_inf norm."""
    x0, y0 = x_init
    for _ in range(newton_steps):
        f1, f2 = f_eval(x0, y0)
        j11, j12, j21, j22 = jac_eval(x0, y0)
        det = j11 * j22 - j12 * j21
        if det == 0:
            break
        dx = (j22 * f1 - j12 * f2) / det
        dy = (-j21 * f1 + j11 * f2) / det
        x0 = _round_fraction_denom(x0 - dx, denom_limit)
        y0 = _round_fraction_denom(y0 - dy, denom_limit)

    f1, f2 = f_eval(x0, y0)
    j11, j12, j21, j22 = jac_eval(x0, y0)
    det = j11 * j22 - j12 * j21
    if det == 0:
        return KantorovichCertificate(
            certified=False,
            primitive_id=primitive_id,
            primitive_kind=primitive_kind,
            x0=(x0, y0),
            beta=Fraction(0, 1),
            eta=Fraction(0, 1),
            lipschitz_L=lipschitz_L,
            h_value=Fraction(1, 1),
            discriminant=Fraction(-1, 1),
            sqrt_lb_s=Fraction(0, 1),
            r_cert=Fraction(0, 1),
            r_uniq=Fraction(0, 1),
            reason="SINGULAR_JACOBIAN_2D",
        )

    b11 = j22 / det
    b12 = -j12 / det
    b21 = -j21 / det
    b22 = j11 / det

    # Exact verification B0 * J0 == I
    if (
        b11 * j11 + b12 * j21 != 1
        or b11 * j12 + b12 * j22 != 0
        or b21 * j11 + b22 * j21 != 0
        or b21 * j12 + b22 * j22 != 1
    ):
        raise RuntimeError("Exact rational Jacobian inverse identity failed")

    # Induced infinity-norm ||B0||_inf = max(|b11|+|b12|, |b21|+|b22|)
    row1 = abs(b11) + abs(b12)
    row2 = abs(b21) + abs(b22)
    beta = row1 if row1 >= row2 else row2

    step1 = abs(b11 * f1 + b12 * f2)
    step2 = abs(b21 * f1 + b22 * f2)
    eta = step1 if step1 >= step2 else step2

    h_val = beta * eta * lipschitz_L
    disc = Fraction(1, 1) - 2 * h_val
    if disc < 0:
        return KantorovichCertificate(
            certified=False,
            primitive_id=primitive_id,
            primitive_kind=primitive_kind,
            x0=(x0, y0),
            beta=beta,
            eta=eta,
            lipschitz_L=lipschitz_L,
            h_value=h_val,
            discriminant=disc,
            sqrt_lb_s=Fraction(0, 1),
            r_cert=Fraction(0, 1),
            r_uniq=Fraction(0, 1),
            reason="KANTOROVICH_H_EXCEEDS_HALF_2D",
        )

    s_lb = rational_sqrt_floor_q(disc, scale_pow10=12)
    if s_lb < disc:
        s_lb = disc
    denom_bl = beta * lipschitz_L
    if denom_bl == 0:
        r_cert = Fraction(0, 1)
        r_uniq = Fraction(10**9, 1)
    else:
        r_cert = (Fraction(1, 1) - s_lb) / denom_bl
        r_uniq = (Fraction(1, 1) + s_lb) / denom_bl

    return KantorovichCertificate(
        certified=True,
        primitive_id=primitive_id,
        primitive_kind=primitive_kind,
        x0=(x0, y0),
        beta=beta,
        eta=eta,
        lipschitz_L=lipschitz_L,
        h_value=h_val,
        discriminant=disc,
        sqrt_lb_s=s_lb,
        r_cert=r_cert,
        r_uniq=r_uniq,
        reason="CERTIFIED_KANTOROVICH_2D",
    )


def exact_arcsin_interval_q(u: Fraction, terms: int = 32) -> tuple[Fraction, Fraction]:
    """Exact certified rational enclosure [lo, hi] for arcsin(u), 0 <= u^2 <= 1/2.

    Uses the monotone positive Taylor series arcsin(u) = sum_{k>=0} a_k u^{2k+1}
    with strictly decreasing coefficients a_{k+1} < a_k, bounding the tail by
    a_{M+1} u^{2M+3} / (1 - u^2).
    """
    if u < 0 or 2 * u * u > 1:
        raise ValueError("exact_arcsin_interval_q requires 0 <= u and u^2 <= 1/2")
    if u == 0:
        return (Fraction(0, 1), Fraction(0, 1))
    u2 = u * u
    # Maintain c_k = (2k)! / (4^k (k!)^2) and u_pow = u^{2k+1}
    c_k = Fraction(1, 1)
    u_pow = u
    s_lo = Fraction(0, 1)
    for k in range(terms):
        a_k = c_k / (2 * k + 1)
        s_lo += a_k * u_pow
        c_k = c_k * (2 * k + 1) / (2 * k + 2)
        u_pow = u_pow * u2
    # Tail bound using next term a_{terms} * u^{2*terms+1} / (1 - u^2)
    a_next = c_k / (2 * terms + 1)
    tail_hi = (a_next * u_pow) / (Fraction(1, 1) - u2)
    return (s_lo, s_lo + tail_hi)


def exact_pi_interval_q(terms: int = 24) -> tuple[Fraction, Fraction]:
    """Exact certified rational interval for pi = 6 * arcsin(1/2) (width < 10^-15)."""
    lo, hi = exact_arcsin_interval_q(Fraction(1, 2), terms=terms)
    return (6 * lo, 6 * hi)


def certify_arc_fillet_line_intersection_q(
    arc: CurvedArcFillet,
) -> tuple[KantorovichCertificate, tuple[Fraction, Fraction]]:
    """Certify circular arc-line intersection and return exact area contribution interval [A_min, A_max]."""
    if arc.radius <= 0:
        cert = KantorovichCertificate(
            certified=False,
            primitive_id=arc.arc_id,
            primitive_kind="circular_arc_fillet",
            x0=(arc.init_t,),
            beta=Fraction(0, 1),
            eta=Fraction(0, 1),
            lipschitz_L=Fraction(0, 1),
            h_value=Fraction(1, 1),
            discriminant=Fraction(-1, 1),
            sqrt_lb_s=Fraction(0, 1),
            r_cert=Fraction(0, 1),
            r_uniq=Fraction(0, 1),
            reason="NONPOSITIVE_ARC_RADIUS",
        )
        return (cert, (Fraction(0, 1), Fraction(0, 1)))

    dx = arc.line_dir.x
    dy = arc.line_dir.y
    ox = arc.line_origin.x - arc.center.x
    oy = arc.line_origin.y - arc.center.y
    a = dx * dx + dy * dy
    b = 2 * (ox * dx + oy * dy)
    c = ox * ox + oy * oy - arc.radius * arc.radius

    cert = certify_kantorovich_1d_q(
        primitive_id=arc.arc_id,
        primitive_kind="circular_arc_fillet",
        a=a,
        b=b,
        c=c,
        x_init=arc.init_t,
    )
    if not cert.certified:
        return (cert, (Fraction(0, 1), Fraction(0, 1)))

    r2 = arc.radius * arc.radius
    if arc.arc_role == "quarter_fillet_subtract":
        # Exact quarter-circle corner fillet subtraction: A = - R^2 (1 - pi/4)
        pi_lo, pi_hi = exact_pi_interval_q(terms=24)
        # Since subtracting, higher pi => smaller subtraction => higher net area
        sub_lo = r2 * (Fraction(1, 1) - pi_hi / 4)
        sub_hi = r2 * (Fraction(1, 1) - pi_lo / 4)
        return (cert, (-sub_hi * arc.thickness_q, -sub_lo * arc.thickness_q))

    if arc.arc_role in ("circular_segment_add", "circular_segment_subtract"):
        if arc.chord_length <= 0 or arc.chord_length * arc.chord_length > 2 * r2:
            bad = KantorovichCertificate(
                certified=False,
                primitive_id=arc.arc_id,
                primitive_kind="circular_arc_fillet",
                x0=cert.x0,
                beta=cert.beta,
                eta=cert.eta,
                lipschitz_L=cert.lipschitz_L,
                h_value=cert.h_value,
                discriminant=cert.discriminant,
                sqrt_lb_s=cert.sqrt_lb_s,
                r_cert=cert.r_cert,
                r_uniq=cert.r_uniq,
                reason="CHORD_OUT_OF_CERTIFIED_RANGE",
            )
            return (bad, (Fraction(0, 1), Fraction(0, 1)))

        u = arc.chord_length / (2 * arc.radius)
        asin_lo, asin_hi = exact_arcsin_interval_q(u, terms=32)
        alpha_lo = 2 * asin_lo
        alpha_hi = 2 * asin_hi

        # Certify v = sqrt(1 - u^2) via Kantorovich on v^2 - (1 - u^2) = 0
        one_minus_u2 = Fraction(1, 1) - u * u
        v_init = rational_sqrt_floor_q(one_minus_u2, scale_pow10=6)
        if v_init == 0:
            v_init = Fraction(1, 2)
        v_cert = certify_kantorovich_1d_q(
            primitive_id=f"{arc.arc_id}_cos",
            primitive_kind="sqrt_1_minus_u2",
            a=Fraction(1, 1),
            b=Fraction(0, 1),
            c=-one_minus_u2,
            x_init=v_init,
        )
        if not v_cert.certified:
            return (v_cert, (Fraction(0, 1), Fraction(0, 1)))
        v0 = v_cert.x0[0]
        v_lo = v0 - v_cert.r_cert
        v_hi = v0 + v_cert.r_cert
        if v_lo < 0:
            v_lo = Fraction(0, 1)
        sin_lo = 2 * u * v_lo
        sin_hi = 2 * u * v_hi
        area_lo = Fraction(1, 2) * r2 * (alpha_lo - sin_hi)
        area_hi = Fraction(1, 2) * r2 * (alpha_hi - sin_lo)
        if area_lo < 0:
            area_lo = Fraction(0, 1)
        if arc.arc_role == "circular_segment_subtract":
            return (cert, (-area_hi * arc.thickness_q, -area_lo * arc.thickness_q))
        return (cert, (area_lo * arc.thickness_q, area_hi * arc.thickness_q))

    raise ValueError(f"Unsupported arc_role: {arc.arc_role}")


def certify_bezier_wall_line_intersection_q(
    wall: QuadraticBezierWall,
) -> tuple[KantorovichCertificate, tuple[Fraction, Fraction]]:
    """Certify quadratic Bezier wall trim intersection t* in [0, 1] and exact parabolic area interval.

    For P(t) = (1-t)^2 P0 + 2t(1-t) P1 + t^2 P2, intersecting trim_a*x + trim_b*y + trim_c = 0
    yields F(t) = A t^2 + B t + C = 0. By De Casteljau subdivision, the exact parabolic area
    between chord P0-P(t*) and sub-curve P([0, t*]) is (t*)^3 * |orient2d(P0, P1, P2)| / 3.
    """
    ax = wall.p0.x - 2 * wall.p1.x + wall.p2.x
    ay = wall.p0.y - 2 * wall.p1.y + wall.p2.y
    bx = 2 * (wall.p1.x - wall.p0.x)
    by = 2 * (wall.p1.y - wall.p0.y)
    cx = wall.p0.x
    cy = wall.p0.y

    coef_a = wall.trim_a * ax + wall.trim_b * ay
    coef_b = wall.trim_a * bx + wall.trim_b * by
    coef_c = wall.trim_a * cx + wall.trim_b * cy + wall.trim_c

    cert = certify_kantorovich_1d_q(
        primitive_id=wall.curve_id,
        primitive_kind="quadratic_bezier_wall",
        a=coef_a,
        b=coef_b,
        c=coef_c,
        x_init=wall.init_t,
    )
    if not cert.certified:
        return (cert, (Fraction(0, 1), Fraction(0, 1)))

    t0 = cert.x0[0]
    t_lo = t0 - cert.r_cert
    t_hi = t0 + cert.r_cert
    if t_lo < 0 or t_hi > 1:
        out_cert = KantorovichCertificate(
            certified=False,
            primitive_id=wall.curve_id,
            primitive_kind="quadratic_bezier_wall",
            x0=cert.x0,
            beta=cert.beta,
            eta=cert.eta,
            lipschitz_L=cert.lipschitz_L,
            h_value=cert.h_value,
            discriminant=cert.discriminant,
            sqrt_lb_s=cert.sqrt_lb_s,
            r_cert=cert.r_cert,
            r_uniq=cert.r_uniq,
            reason="BEZIER_PARAMETER_OUTSIDE_UNIT_INTERVAL",
        )
        return (out_cert, (Fraction(0, 1), Fraction(0, 1)))

    ori_abs = abs(orient2d_q(wall.p0, wall.p1, wall.p2))
    area_lo = (t_lo * t_lo * t_lo) * ori_abs / 3 * wall.thickness_q
    area_hi = (t_hi * t_hi * t_hi) * ori_abs / 3 * wall.thickness_q
    if wall.area_sign < 0:
        return (cert, (-area_hi, -area_lo))
    return (cert, (area_lo, area_hi))


def certify_rigid_registration_q(
    reg: RigidRegistrationPair,
) -> tuple[KantorovichCertificate, KantorovichCertificate, tuple[Fraction, Fraction], bool]:
    """Certify 2D rotated scale-fit registration k * R(theta) * p + t = q.

    Solves exact SO(2) system:
      F1(c, s) = c^2 + s^2 - 1 = 0
      F2(c, s) = c*(dpx*dqy - dpy*dqx) - s*(dpx*dqx + dpy*dqy) = 0
    with exact global Lipschitz constant L = 4 under ||.||_inf, plus 1D Kantorovich
    certification of uniform scale k solving |dp|^2 k^2 - |dq|^2 = 0.

    Returns `(rot_cert, scale_cert, (k_lo, k_hi), check3_ok)`.
    """
    dpx = reg.p2.x - reg.p1.x
    dpy = reg.p2.y - reg.p1.y
    dqx = reg.q2.x - reg.q1.x
    dqy = reg.q2.y - reg.q1.y
    dp_sq = dpx * dpx + dpy * dpy
    dq_sq = dqx * dqx + dqy * dqy

    if dp_sq == 0 or dq_sq == 0:
        bad = KantorovichCertificate(
            certified=False,
            primitive_id=reg.reg_id,
            primitive_kind="rigid_registration",
            x0=(reg.init_c, reg.init_s),
            beta=Fraction(0, 1),
            eta=Fraction(0, 1),
            lipschitz_L=Fraction(4, 1),
            h_value=Fraction(1, 1),
            discriminant=Fraction(-1, 1),
            sqrt_lb_s=Fraction(0, 1),
            r_cert=Fraction(0, 1),
            r_uniq=Fraction(0, 1),
            reason="DEGENERATE_REGISTRATION_BASELINE",
        )
        return (bad, bad, (Fraction(0, 1), Fraction(0, 1)), False)

    cross_pq = dpx * dqy - dpy * dqx
    dot_pq = dpx * dqx + dpy * dqy

    def f_rot(c_val: Fraction, s_val: Fraction) -> tuple[Fraction, Fraction]:
        return (
            c_val * c_val + s_val * s_val - Fraction(1, 1),
            c_val * cross_pq - s_val * dot_pq,
        )

    def jac_rot(c_val: Fraction, s_val: Fraction) -> tuple[Fraction, Fraction, Fraction, Fraction]:
        return (2 * c_val, 2 * s_val, cross_pq, -dot_pq)

    rot_cert = certify_kantorovich_2d_q(
        primitive_id=f"{reg.reg_id}_rot",
        primitive_kind="rigid_registration_so2",
        f_eval=f_rot,
        jac_eval=jac_rot,
        lipschitz_L=Fraction(4, 1),
        x_init=(reg.init_c, reg.init_s),
    )

    scale_cert = certify_kantorovich_1d_q(
        primitive_id=f"{reg.reg_id}_scale",
        primitive_kind="rigid_registration_scale",
        a=dp_sq,
        b=Fraction(0, 1),
        c=-dq_sq,
        x_init=reg.init_k,
    )

    if not (rot_cert.certified and scale_cert.certified):
        return (rot_cert, scale_cert, (Fraction(0, 1), Fraction(0, 1)), False)

    # Confirm positive orientation (not 180-deg inverted) across entire certified ball
    c0, s0 = rot_cert.x0
    r_rot = rot_cert.r_cert
    # <R(c, s) dp, dq> = c * dot_pq + s * cross_pq
    align_min = (c0 * dot_pq + s0 * cross_pq) - r_rot * (abs(dot_pq) + abs(cross_pq))
    k0 = scale_cert.x0[0]
    k_lo = k0 - scale_cert.r_cert
    k_hi = k0 + scale_cert.r_cert
    if align_min <= 0 or k_lo <= 0:
        bad_rot = KantorovichCertificate(
            certified=False,
            primitive_id=rot_cert.primitive_id,
            primitive_kind=rot_cert.primitive_kind,
            x0=rot_cert.x0,
            beta=rot_cert.beta,
            eta=rot_cert.eta,
            lipschitz_L=rot_cert.lipschitz_L,
            h_value=rot_cert.h_value,
            discriminant=rot_cert.discriminant,
            sqrt_lb_s=rot_cert.sqrt_lb_s,
            r_cert=rot_cert.r_cert,
            r_uniq=rot_cert.r_uniq,
            reason="INVERTED_ORIENTATION_OR_NONPOSITIVE_SCALE",
        )
        return (bad_rot, scale_cert, (k_lo, k_hi), False)

    # Third anchor transverse check. Two baseline anchors cannot distinguish
    # a rigid scale fit from a sheared or anisotropic scan (identity versus
    # unchanged x scale with doubled y scale, for anchors on the x-axis), so
    # transverse calibration stays unverified, and check3_ok stays False,
    # until a valid noncollinear anchor pair is present on both sheets and
    # its residual clears check_tol.
    check3_ok = False
    if reg.check_p3 is not None and reg.check_q3 is not None:
        transverse_p = orient2d_q(reg.p1, reg.p2, reg.check_p3) != 0
        transverse_q = orient2d_q(reg.q1, reg.q2, reg.check_q3) != 0
        if transverse_p and transverse_q:
            vx = reg.check_p3.x - reg.p1.x
            vy = reg.check_p3.y - reg.p1.y
            # Center estimate of q3 = q1 + k0 * R(c0, s0) * v
            rx0 = c0 * vx - s0 * vy
            ry0 = s0 * vx + c0 * vy
            pred_x = reg.q1.x + k0 * rx0
            pred_y = reg.q1.y + k0 * ry0
            # Rigorous worst-case interval radius for k * (c*vx - s*vy)
            v_l1 = abs(vx) + abs(vy)
            r_scale = scale_cert.r_cert
            # |(k0+dk)*(rx0+drx) - k0*rx0| <= |k0|*drx + r_scale*|rx0| + r_scale*drx
            dr = r_rot * v_l1
            err_x_bound = abs(k0) * dr + r_scale * abs(rx0) + r_scale * dr
            err_y_bound = abs(k0) * dr + r_scale * abs(ry0) + r_scale * dr
            res_x = abs(pred_x - reg.check_q3.x)
            res_y = abs(pred_y - reg.check_q3.y)
            # Fail closed if maximum possible residual exceeds check_tol
            # (guaranteed conservative)
            check3_ok = (
                res_x + err_x_bound <= reg.check_tol
                and res_y + err_y_bound <= reg.check_tol
            )

    return (rot_cert, scale_cert, (k_lo, k_hi), check3_ok)
