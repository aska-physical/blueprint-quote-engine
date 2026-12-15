#include "exact_takeoff.h"

#include <limits.h>
#include <stdlib.h>

static ek_u128 ek_abs_u128(ek_i128 v) {
    if (v >= 0) {
        return (ek_u128)v;
    }
    return (ek_u128)(-(v + 1)) + (ek_u128)1;
}

static ek_u128 ek_gcd_u128(ek_u128 a, ek_u128 b) {
    while (b != 0) {
        ek_u128 t = a % b;
        a = b;
        b = t;
    }
    return a == 0 ? (ek_u128)1 : a;
}

static ek_i128 ek_i128_max_val(void) {
    return (ek_i128)((~(ek_u128)0) >> 1);
}

static int ek_mul_i128_checked(ek_i128 a, ek_i128 b, ek_i128 *out) {
    if (a == 0 || b == 0) {
        *out = 0;
        return 1;
    }
    ek_u128 ua = ek_abs_u128(a);
    ek_u128 ub = ek_abs_u128(b);
    ek_u128 limit = (ek_u128)ek_i128_max_val();
    if (ua > limit / ub) {
        return 0;
    }
    ek_u128 prod = ua * ub;
    int neg = (a < 0) ^ (b < 0);
    if (neg) {
        *out = -(ek_i128)prod;
    } else {
        *out = (ek_i128)prod;
    }
    return 1;
}

static int ek_add_i128_checked(ek_i128 a, ek_i128 b, ek_i128 *out) {
    ek_i128 maxv = ek_i128_max_val();
    ek_i128 minv = -maxv - 1;
    if (b > 0 && a > maxv - b) {
        return 0;
    }
    if (b < 0 && a < minv - b) {
        return 0;
    }
    *out = a + b;
    return 1;
}

static EkRat ek_rat_invalid(void) {
    EkRat r;
    r.num = 0;
    r.den = 1;
    r.ok = 0;
    return r;
}

EkRat ek_rat_make(ek_i128 num, ek_i128 den) {
    if (den == 0) {
        return ek_rat_invalid();
    }
    ek_i128 minv = -ek_i128_max_val() - 1;
    if (num == minv || den == minv) {
        return ek_rat_invalid();
    }
    if (den < 0) {
        num = -num;
        den = -den;
    }
    if (num == 0) {
        EkRat z = {0, 1, 1};
        return z;
    }
    ek_u128 g = ek_gcd_u128(ek_abs_u128(num), (ek_u128)den);
    EkRat r;
    r.num = num / (ek_i128)g;
    r.den = den / (ek_i128)g;
    r.ok = 1;
    return r;
}

EkRat ek_rat_add(EkRat a, EkRat b) {
    if (!a.ok || !b.ok) {
        return ek_rat_invalid();
    }
    ek_u128 g = ek_gcd_u128((ek_u128)a.den, (ek_u128)b.den);
    ek_i128 da = a.den / (ek_i128)g;
    ek_i128 db = b.den / (ek_i128)g;
    ek_i128 t1, t2, num, den;
    if (!ek_mul_i128_checked(a.num, db, &t1) ||
        !ek_mul_i128_checked(b.num, da, &t2) ||
        !ek_add_i128_checked(t1, t2, &num) ||
        !ek_mul_i128_checked(a.den, db, &den)) {
        return ek_rat_invalid();
    }
    return ek_rat_make(num, den);
}

EkRat ek_rat_sub(EkRat a, EkRat b) {
    if (!a.ok || !b.ok) {
        return ek_rat_invalid();
    }
    b.num = -b.num;
    return ek_rat_add(a, b);
}

EkRat ek_rat_mul(EkRat a, EkRat b) {
    if (!a.ok || !b.ok) {
        return ek_rat_invalid();
    }
    if (a.num == 0 || b.num == 0) {
        return ek_rat_make(0, 1);
    }
    ek_u128 g1 = ek_gcd_u128(ek_abs_u128(a.num), (ek_u128)b.den);
    ek_u128 g2 = ek_gcd_u128(ek_abs_u128(b.num), (ek_u128)a.den);
    ek_i128 an = a.num / (ek_i128)g1;
    ek_i128 bd = b.den / (ek_i128)g1;
    ek_i128 bn = b.num / (ek_i128)g2;
    ek_i128 ad = a.den / (ek_i128)g2;
    ek_i128 num, den;
    if (!ek_mul_i128_checked(an, bn, &num) || !ek_mul_i128_checked(ad, bd, &den)) {
        return ek_rat_invalid();
    }
    return ek_rat_make(num, den);
}

EkRat ek_rat_div(EkRat a, EkRat b) {
    if (!a.ok || !b.ok || b.num == 0) {
        return ek_rat_invalid();
    }
    EkRat inv = ek_rat_make(b.den, b.num);
    return ek_rat_mul(a, inv);
}

EkRat ek_rat_abs(EkRat a) {
    if (!a.ok) {
        return ek_rat_invalid();
    }
    if (a.num < 0) {
        a.num = -a.num;
    }
    return a;
}

int ek_rat_cmp(EkRat a, EkRat b, int *ok_out) {
    if (!a.ok || !b.ok) {
        if (ok_out) *ok_out = 0;
        return 0;
    }
    ek_u128 g = ek_gcd_u128((ek_u128)a.den, (ek_u128)b.den);
    ek_i128 da = a.den / (ek_i128)g;
    ek_i128 db = b.den / (ek_i128)g;
    ek_i128 lhs, rhs;
    if (!ek_mul_i128_checked(a.num, db, &lhs) || !ek_mul_i128_checked(b.num, da, &rhs)) {
        if (ok_out) *ok_out = 0;
        return 0;
    }
    if (ok_out) *ok_out = 1;
    if (lhs < rhs) return -1;
    if (lhs > rhs) return 1;
    return 0;
}

ek_u128 ek_u128_isqrt(ek_u128 n) {
    if (n == 0) return 0;
    ek_u128 x = n;
    /* Start from tight power-of-two upper bound using bit length */
    unsigned bits = 0;
    ek_u128 tmp = n;
    while (tmp > 0) {
        bits++;
        tmp >>= 1;
    }
    x = ((ek_u128)1) << ((bits + 1) / 2);
    for (;;) {
        ek_u128 y = (x + n / x) >> 1;
        if (y >= x) {
            return x;
        }
        x = y;
    }
}

int ek_point_in_bounds(EkPoint p) {
    return p.x >= -EK_MAX_COORD && p.x <= EK_MAX_COORD &&
           p.y >= -EK_MAX_COORD && p.y <= EK_MAX_COORD;
}

int ek_orient2d_i128(EkPoint a, EkPoint b, EkPoint c, ek_i128 *out) {
    if (!ek_point_in_bounds(a) || !ek_point_in_bounds(b) || !ek_point_in_bounds(c)) {
        return 0;
    }
    ek_i128 bax = (ek_i128)b.x - (ek_i128)a.x;
    ek_i128 bay = (ek_i128)b.y - (ek_i128)a.y;
    ek_i128 cax = (ek_i128)c.x - (ek_i128)a.x;
    ek_i128 cay = (ek_i128)c.y - (ek_i128)a.y;
    *out = bax * cay - bay * cax;
    return 1;
}

int ek_orient2d_sign(EkPoint a, EkPoint b, EkPoint c, int *ok_out) {
    ek_i128 val = 0;
    if (!ek_orient2d_i128(a, b, c, &val)) {
        if (ok_out) *ok_out = 0;
        return 0;
    }
    if (ok_out) *ok_out = 1;
    if (val > 0) return 1;
    if (val < 0) return -1;
    return 0;
}

int ek_point_on_segment(EkPoint p, EkPoint a, EkPoint b, int *ok_out) {
    int ok = 1;
    int s = ek_orient2d_sign(a, b, p, &ok);
    if (!ok) {
        if (ok_out) *ok_out = 0;
        return 0;
    }
    if (ok_out) *ok_out = 1;
    if (s != 0) return 0;
    int64_t min_x = a.x <= b.x ? a.x : b.x;
    int64_t max_x = a.x <= b.x ? b.x : a.x;
    int64_t min_y = a.y <= b.y ? a.y : b.y;
    int64_t max_y = a.y <= b.y ? b.y : a.y;
    return p.x >= min_x && p.x <= max_x && p.y >= min_y && p.y <= max_y;
}

EkIsectKind ek_segments_intersect(EkPoint a, EkPoint b, EkPoint c, EkPoint d, int *ok_out) {
    int ok1 = 1, ok2 = 1, ok3 = 1, ok4 = 1;
    int o1 = ek_orient2d_sign(a, b, c, &ok1);
    int o2 = ek_orient2d_sign(a, b, d, &ok2);
    int o3 = ek_orient2d_sign(c, d, a, &ok3);
    int o4 = ek_orient2d_sign(c, d, b, &ok4);
    if (!ok1 || !ok2 || !ok3 || !ok4) {
        if (ok_out) *ok_out = 0;
        return EK_ISECT_NONE;
    }
    if (ok_out) *ok_out = 1;

    if (o1 == 0 && o2 == 0 && o3 == 0 && o4 == 0) {
        int use_x = (a.x != b.x) || (c.x != d.x);
        int64_t a_lo = use_x ? (a.x <= b.x ? a.x : b.x) : (a.y <= b.y ? a.y : b.y);
        int64_t a_hi = use_x ? (a.x <= b.x ? b.x : a.x) : (a.y <= b.y ? b.y : a.y);
        int64_t c_lo = use_x ? (c.x <= d.x ? c.x : d.x) : (c.y <= d.y ? c.y : d.y);
        int64_t c_hi = use_x ? (c.x <= d.x ? d.x : c.x) : (c.y <= d.y ? d.y : c.y);
        int64_t lo = a_lo >= c_lo ? a_lo : c_lo;
        int64_t hi = a_hi <= c_hi ? a_hi : c_hi;
        if (lo > hi) return EK_ISECT_NONE;
        if (lo == hi) return EK_ISECT_ENDPOINT;
        return EK_ISECT_COLLINEAR_OVERLAP;
    }

    if (((o1 > 0 && o2 < 0) || (o1 < 0 && o2 > 0)) &&
        ((o3 > 0 && o4 < 0) || (o3 < 0 && o4 > 0))) {
        return EK_ISECT_PROPER;
    }

    int ok_p = 1;
    if (o1 == 0 && ek_point_on_segment(c, a, b, &ok_p)) return EK_ISECT_ENDPOINT;
    if (o2 == 0 && ek_point_on_segment(d, a, b, &ok_p)) return EK_ISECT_ENDPOINT;
    if (o3 == 0 && ek_point_on_segment(a, c, d, &ok_p)) return EK_ISECT_ENDPOINT;
    if (o4 == 0 && ek_point_on_segment(b, c, d, &ok_p)) return EK_ISECT_ENDPOINT;
    return EK_ISECT_NONE;
}

int ek_shoelace_twice_area_i128(const EkPoint *verts, size_t n, ek_i128 *out) {
    if (n < 3) {
        *out = 0;
        return 1;
    }
    ek_i128 total = 0;
    for (size_t i = 0; i < n; i++) {
        EkPoint p = verts[i];
        EkPoint q = verts[(i + 1) % n];
        if (!ek_point_in_bounds(p) || !ek_point_in_bounds(q)) {
            return 0;
        }
        ek_i128 term = (ek_i128)p.x * (ek_i128)q.y - (ek_i128)q.x * (ek_i128)p.y;
        if (!ek_add_i128_checked(total, term, &total)) {
            return 0;
        }
    }
    *out = total;
    return 1;
}

int ek_winding_number(EkPoint p, const EkPoint *verts, size_t n, int *ok_out) {
    if (!ek_point_in_bounds(p)) {
        if (ok_out) *ok_out = 0;
        return 0;
    }
    int wn = 0;
    for (size_t i = 0; i < n; i++) {
        EkPoint vi = verts[i];
        EkPoint vj = verts[(i + 1) % n];
        int ok = 1;
        if (vi.y <= p.y) {
            if (vj.y > p.y) {
                int s = ek_orient2d_sign(vi, vj, p, &ok);
                if (!ok) {
                    if (ok_out) *ok_out = 0;
                    return 0;
                }
                if (s > 0) wn++;
            }
        } else {
            if (vj.y <= p.y) {
                int s = ek_orient2d_sign(vi, vj, p, &ok);
                if (!ok) {
                    if (ok_out) *ok_out = 0;
                    return 0;
                }
                if (s < 0) wn--;
            }
        }
    }
    if (ok_out) *ok_out = 1;
    return wn;
}

EkPipKind ek_point_in_polygon(EkPoint p, const EkPoint *verts, size_t n, int *ok_out) {
    if (n < 3) {
        if (ok_out) *ok_out = 1;
        return EK_PIP_OUTSIDE;
    }
    for (size_t i = 0; i < n; i++) {
        int ok = 1;
        if (ek_point_on_segment(p, verts[i], verts[(i + 1) % n], &ok)) {
            if (ok_out) *ok_out = ok;
            return EK_PIP_BOUNDARY;
        }
        if (!ok) {
            if (ok_out) *ok_out = 0;
            return EK_PIP_OUTSIDE;
        }
    }
    int ok = 1;
    int wn = ek_winding_number(p, verts, n, &ok);
    if (ok_out) *ok_out = ok;
    if (!ok) return EK_PIP_OUTSIDE;
    return wn != 0 ? EK_PIP_INSIDE : EK_PIP_OUTSIDE;
}

EkRat ek_point_to_segment_dist_sq(EkPoint p, EkPoint a, EkPoint b) {
    if (!ek_point_in_bounds(p) || !ek_point_in_bounds(a) || !ek_point_in_bounds(b)) {
        return ek_rat_invalid();
    }
    ek_i128 dx = (ek_i128)b.x - (ek_i128)a.x;
    ek_i128 dy = (ek_i128)b.y - (ek_i128)a.y;
    ek_i128 len_sq = dx * dx + dy * dy;
    ek_i128 pax = (ek_i128)p.x - (ek_i128)a.x;
    ek_i128 pay = (ek_i128)p.y - (ek_i128)a.y;
    if (len_sq == 0) {
        return ek_rat_make(pax * pax + pay * pay, 1);
    }
    ek_i128 dot = pax * dx + pay * dy;
    if (dot <= 0) {
        return ek_rat_make(pax * pax + pay * pay, 1);
    }
    if (dot >= len_sq) {
        ek_i128 pbx = (ek_i128)p.x - (ek_i128)b.x;
        ek_i128 pby = (ek_i128)p.y - (ek_i128)b.y;
        return ek_rat_make(pbx * pbx + pby * pby, 1);
    }
    ek_i128 cross = pax * dy - pay * dx;
    ek_i128 cross_sq;
    if (!ek_mul_i128_checked(cross, cross, &cross_sq)) {
        return ek_rat_invalid();
    }
    return ek_rat_make(cross_sq, len_sq);
}

int ek_chain_has_gap(const EkSegment *segs, size_t n, size_t *gap_idx_out) {
    if (n < 3) {
        if (gap_idx_out) *gap_idx_out = 0;
        return 1;
    }
    for (size_t i = 0; i < n; i++) {
        size_t nxt = (i + 1) % n;
        if (segs[i].p1.x != segs[nxt].p0.x || segs[i].p1.y != segs[nxt].p0.y) {
            if (gap_idx_out) *gap_idx_out = i;
            return 1;
        }
    }
    return 0;
}

int ek_polygon_self_intersects(const EkPoint *verts, size_t n, int *ok_out) {
    if (n < 3) {
        if (ok_out) *ok_out = 1;
        return 1;
    }
    for (size_t i = 0; i < n; i++) {
        EkPoint a = verts[i];
        EkPoint b = verts[(i + 1) % n];
        EkPoint c = verts[(i + 2) % n];
        if (!ek_point_in_bounds(a) || !ek_point_in_bounds(b) || !ek_point_in_bounds(c)) {
            if (ok_out) *ok_out = 0;
            return 1;
        }
        if (a.x == b.x && a.y == b.y) {
            if (ok_out) *ok_out = 1;
            return 1;
        }
        int ok = 1;
        int s = ek_orient2d_sign(a, b, c, &ok);
        if (!ok) {
            if (ok_out) *ok_out = 0;
            return 1;
        }
        if (s == 0) {
            ek_i128 dot = ((ek_i128)b.x - a.x) * ((ek_i128)c.x - b.x) +
                          ((ek_i128)b.y - a.y) * ((ek_i128)c.y - b.y);
            if (dot < 0) {
                if (ok_out) *ok_out = 1;
                return 1;
            }
        }
    }
    for (size_t i = 0; i < n; i++) {
        EkPoint a = verts[i];
        EkPoint b = verts[(i + 1) % n];
        for (size_t j = i + 2; j < n; j++) {
            if (i == 0 && j == n - 1) continue;
            EkPoint c = verts[j];
            EkPoint d = verts[(j + 1) % n];
            int ok = 1;
            EkIsectKind kind = ek_segments_intersect(a, b, c, d, &ok);
            if (!ok) {
                if (ok_out) *ok_out = 0;
                return 1;
            }
            if (kind != EK_ISECT_NONE) {
                if (ok_out) *ok_out = 1;
                return 1;
            }
        }
    }
    if (ok_out) *ok_out = 1;
    return 0;
}

static EkPipKind ek_scaled_point_in_polygon(
    ek_i128 px, ek_i128 py, ek_i128 scale, const EkPoint *verts, size_t n, int *ok_out
) {
    /* Exact integer check for (px/scale, py/scale) inside integer polygon verts */
    int wn = 0;
    for (size_t i = 0; i < n; i++) {
        ek_i128 ax = (ek_i128)verts[i].x * scale;
        ek_i128 ay = (ek_i128)verts[i].y * scale;
        ek_i128 bx = (ek_i128)verts[(i + 1) % n].x * scale;
        ek_i128 by = (ek_i128)verts[(i + 1) % n].y * scale;
        ek_i128 ori = (bx - ax) * (py - ay) - (by - ay) * (px - ax);
        if (ori == 0) {
            ek_i128 min_x = ax <= bx ? ax : bx;
            ek_i128 max_x = ax <= bx ? bx : ax;
            ek_i128 min_y = ay <= by ? ay : by;
            ek_i128 max_y = ay <= by ? by : ay;
            if (px >= min_x && px <= max_x && py >= min_y && py <= max_y) {
                if (ok_out) *ok_out = 1;
                return EK_PIP_BOUNDARY;
            }
        }
        if (ay <= py) {
            if (by > py && ori > 0) wn++;
        } else {
            if (by <= py && ori < 0) wn--;
        }
    }
    if (ok_out) *ok_out = 1;
    return wn != 0 ? EK_PIP_INSIDE : EK_PIP_OUTSIDE;
}

static int ek_find_ear_centroid_x3(const EkPoint *verts, size_t n, ek_i128 *cx3, ek_i128 *cy3) {
    ek_i128 twice = 0;
    if (!ek_shoelace_twice_area_i128(verts, n, &twice) || twice == 0) {
        return 0;
    }
    EkPoint *clean = (EkPoint *)malloc(n * sizeof(EkPoint));
    if (!clean) return 0;

    size_t k = 0;
    for (size_t idx = 0; idx < n; idx++) {
        size_t i = twice > 0 ? idx : (n - 1 - idx);
        size_t ip = twice > 0 ? ((idx + n - 1) % n) : (n - 1 - ((idx + n - 1) % n));
        size_t in = twice > 0 ? ((idx + 1) % n) : (n - 1 - ((idx + 1) % n));
        int ok = 1;
        if (ek_orient2d_sign(verts[ip], verts[i], verts[in], &ok) != 0) {
            clean[k++] = verts[i];
        }
    }
    int found = 0;
    for (size_t i = 0; i < k && !found; i++) {
        EkPoint a = clean[(i + k - 1) % k];
        EkPoint b = clean[i];
        EkPoint c = clean[(i + 1) % k];
        int ok = 1;
        if (ek_orient2d_sign(a, b, c, &ok) <= 0) continue;
        int is_ear = 1;
        for (size_t j = 0; j < k; j++) {
            if (j == (i + k - 1) % k || j == i || j == (i + 1) % k) continue;
            int s1 = ek_orient2d_sign(a, b, clean[j], &ok);
            int s2 = ek_orient2d_sign(b, c, clean[j], &ok);
            int s3 = ek_orient2d_sign(c, a, clean[j], &ok);
            if (s1 >= 0 && s2 >= 0 && s3 >= 0) {
                is_ear = 0;
                break;
            }
        }
        if (is_ear) {
            ek_i128 tx = (ek_i128)a.x + (ek_i128)b.x + (ek_i128)c.x;
            ek_i128 ty = (ek_i128)a.y + (ek_i128)b.y + (ek_i128)c.y;
            if (ek_scaled_point_in_polygon(tx, ty, 3, clean, k, &ok) == EK_PIP_INSIDE) {
                *cx3 = tx;
                *cy3 = ty;
                found = 1;
            }
        }
    }
    free(clean);
    return found;
}

int ek_polygons_overlap_positive_area(
    const EkPoint *va, size_t na, const EkPoint *vb, size_t nb, int *ok_out
) {
    if (na < 3 || nb < 3) {
        if (ok_out) *ok_out = 1;
        return 0;
    }
    int64_t min_ax = va[0].x, max_ax = va[0].x, min_ay = va[0].y, max_ay = va[0].y;
    for (size_t i = 0; i < na; i++) {
        if (!ek_point_in_bounds(va[i])) {
            if (ok_out) *ok_out = 0;
            return 1;
        }
        if (va[i].x < min_ax) min_ax = va[i].x;
        if (va[i].x > max_ax) max_ax = va[i].x;
        if (va[i].y < min_ay) min_ay = va[i].y;
        if (va[i].y > max_ay) max_ay = va[i].y;
    }
    int64_t min_bx = vb[0].x, max_bx = vb[0].x, min_by = vb[0].y, max_by = vb[0].y;
    for (size_t j = 0; j < nb; j++) {
        if (!ek_point_in_bounds(vb[j])) {
            if (ok_out) *ok_out = 0;
            return 1;
        }
        if (vb[j].x < min_bx) min_bx = vb[j].x;
        if (vb[j].x > max_bx) max_bx = vb[j].x;
        if (vb[j].y < min_by) min_by = vb[j].y;
        if (vb[j].y > max_by) max_by = vb[j].y;
    }
    if (max_ax <= min_bx || max_bx <= min_ax || max_ay <= min_by || max_by <= min_ay) {
        if (ok_out) *ok_out = 1;
        return 0;
    }

    int ok = 1;
    for (size_t i = 0; i < na; i++) {
        for (size_t j = 0; j < nb; j++) {
            EkIsectKind k = ek_segments_intersect(va[i], va[(i + 1) % na], vb[j], vb[(j + 1) % nb], &ok);
            if (!ok) {
                if (ok_out) *ok_out = 0;
                return 1;
            }
            if (k == EK_ISECT_PROPER) {
                if (ok_out) *ok_out = 1;
                return 1;
            }
        }
    }
    for (size_t i = 0; i < na; i++) {
        if (ek_point_in_polygon(va[i], vb, nb, &ok) == EK_PIP_INSIDE) {
            if (ok_out) *ok_out = ok;
            return 1;
        }
    }
    for (size_t j = 0; j < nb; j++) {
        if (ek_point_in_polygon(vb[j], va, na, &ok) == EK_PIP_INSIDE) {
            if (ok_out) *ok_out = ok;
            return 1;
        }
    }
    for (size_t i = 0; i < na; i++) {
        ek_i128 mx2 = (ek_i128)va[i].x + (ek_i128)va[(i + 1) % na].x;
        ek_i128 my2 = (ek_i128)va[i].y + (ek_i128)va[(i + 1) % na].y;
        if (ek_scaled_point_in_polygon(mx2, my2, 2, vb, nb, &ok) == EK_PIP_INSIDE) {
            if (ok_out) *ok_out = ok;
            return 1;
        }
    }
    for (size_t j = 0; j < nb; j++) {
        ek_i128 mx2 = (ek_i128)vb[j].x + (ek_i128)vb[(j + 1) % nb].x;
        ek_i128 my2 = (ek_i128)vb[j].y + (ek_i128)vb[(j + 1) % nb].y;
        if (ek_scaled_point_in_polygon(mx2, my2, 2, va, na, &ok) == EK_PIP_INSIDE) {
            if (ok_out) *ok_out = ok;
            return 1;
        }
    }
    ek_i128 cx3 = 0, cy3 = 0;
    if (ek_find_ear_centroid_x3(va, na, &cx3, &cy3) &&
        ek_scaled_point_in_polygon(cx3, cy3, 3, vb, nb, &ok) == EK_PIP_INSIDE) {
        if (ok_out) *ok_out = ok;
        return 1;
    }
    if (ek_find_ear_centroid_x3(vb, nb, &cx3, &cy3) &&
        ek_scaled_point_in_polygon(cx3, cy3, 3, va, na, &ok) == EK_PIP_INSIDE) {
        if (ok_out) *ok_out = ok;
        return 1;
    }
    if (ok_out) *ok_out = 1;
    return 0;
}

int ek_wilkinson_proximity_hazard(
    const EkPoint *verts,
    size_t n,
    EkRat pinch_tol_sq,
    EkRat collinear_tol_sq,
    int *ok_out
) {
    if (!pinch_tol_sq.ok || !collinear_tol_sq.ok) {
        if (ok_out) *ok_out = 0;
        return 1;
    }
    for (size_t i = 0; i < n; i++) {
        EkPoint a = verts[(i + n - 1) % n];
        EkPoint b = verts[i];
        EkPoint c = verts[(i + 1) % n];
        ek_i128 ori = 0;
        if (!ek_orient2d_i128(a, b, c, &ori)) {
            if (ok_out) *ok_out = 0;
            return 1;
        }
        ek_i128 dx = (ek_i128)c.x - a.x;
        ek_i128 dy = (ek_i128)c.y - a.y;
        ek_i128 base_sq = dx * dx + dy * dy;
        if (ori != 0 && base_sq > 0) {
            ek_i128 ori_sq = 0;
            if (!ek_mul_i128_checked(ori, ori, &ori_sq)) {
                if (ok_out) *ok_out = 0;
                return 1;
            }
            EkRat h_sq = ek_rat_make(ori_sq, base_sq);
            int cmp_ok = 1;
            int cmp = ek_rat_cmp(h_sq, collinear_tol_sq, &cmp_ok);
            if (!cmp_ok) {
                if (ok_out) *ok_out = 0;
                return 1;
            }
            if (cmp <= 0) {
                if (ok_out) *ok_out = 1;
                return 1;
            }
        }
    }

    for (size_t i = 0; i < n; i++) {
        EkPoint v = verts[i];
        for (size_t j = 0; j < n; j++) {
            if (j == i || (j + 1) % n == i) continue;
            EkRat d_sq = ek_point_to_segment_dist_sq(v, verts[j], verts[(j + 1) % n]);
            if (!d_sq.ok) {
                if (ok_out) *ok_out = 0;
                return 1;
            }
            if (d_sq.num > 0) {
                int cmp_ok = 1;
                int cmp = ek_rat_cmp(d_sq, pinch_tol_sq, &cmp_ok);
                if (!cmp_ok) {
                    if (ok_out) *ok_out = 0;
                    return 1;
                }
                if (cmp <= 0) {
                    if (ok_out) *ok_out = 1;
                    return 1;
                }
            }
        }
    }
    if (ok_out) *ok_out = 1;
    return 0;
}

int ek_distance_diff_within_margin(EkRat d1_sq, EkRat d2_sq, EkRat margin, int *ok_out) {
    if (!d1_sq.ok || !d2_sq.ok || !margin.ok || d1_sq.num < 0 || d2_sq.num < 0 || margin.num < 0) {
        if (ok_out) *ok_out = 0;
        return 1;
    }
    int cmp_ok = 1;
    if (ek_rat_cmp(d2_sq, d1_sq, &cmp_ok) < 0) {
        EkRat tmp = d1_sq;
        d1_sq = d2_sq;
        d2_sq = tmp;
    }
    if (!cmp_ok) {
        if (ok_out) *ok_out = 0;
        return 1;
    }
    EkRat m2 = ek_rat_mul(margin, margin);
    EkRat delta = ek_rat_sub(ek_rat_sub(d2_sq, d1_sq), m2);
    if (!delta.ok) {
        if (ok_out) *ok_out = 0;
        return 1;
    }
    if (delta.num <= 0) {
        if (ok_out) *ok_out = 1;
        return 1;
    }
    EkRat lhs = ek_rat_mul(delta, delta);
    EkRat four = ek_rat_make(4, 1);
    EkRat rhs = ek_rat_mul(ek_rat_mul(four, m2), d1_sq);
    int res = ek_rat_cmp(lhs, rhs, &cmp_ok);
    if (ok_out) *ok_out = cmp_ok;
    if (!cmp_ok) return 1;
    return res <= 0 ? 1 : 0;
}

static EkRat ek_rat_sqrt_floor(EkRat val) {
    if (!val.ok || val.num < 0) return ek_rat_invalid();
    if (val.num == 0) return ek_rat_make(0, 1);
    /* Scale by k = 10^9 so k^2 = 10^18 fits safely alongside typical denominators in u128 */
    ek_u128 k = (ek_u128)1000000000ULL;
    ek_u128 k2 = k * k;
    ek_u128 unum = (ek_u128)val.num;
    ek_u128 uden = (ek_u128)val.den;
    /* Avoid u128 overflow: if unum > MAX_U128 / k2, fall back to smaller scale 10^6 */
    if (unum > (~(ek_u128)0) / k2) {
        k = (ek_u128)1000000ULL;
        k2 = k * k;
        if (unum > (~(ek_u128)0) / k2) {
            return val; /* valid lower bound since 0 <= val <= 1 implies val^2 <= val */
        }
    }
    ek_u128 root = ek_u128_isqrt((unum * k2) / uden);
    return ek_rat_make((ek_i128)root, (ek_i128)k);
}

EkKantorovichResult ek_certify_kantorovich_1d(EkRat a, EkRat b, EkRat c, EkRat x0) {
    EkKantorovichResult res;
    res.certified = 0;
    res.overflow = 0;
    res.h_val = ek_rat_make(1, 1);
    res.disc = ek_rat_make(-1, 1);
    res.r_cert = ek_rat_make(0, 1);
    res.r_uniq = ek_rat_make(0, 1);

    EkRat two = ek_rat_make(2, 1);
    EkRat one = ek_rat_make(1, 1);
    EkRat f_val = ek_rat_add(ek_rat_mul(ek_rat_add(ek_rat_mul(a, x0), b), x0), c);
    EkRat df_val = ek_rat_add(ek_rat_mul(ek_rat_mul(two, a), x0), b);
    if (!f_val.ok || !df_val.ok) {
        res.overflow = 1;
        return res;
    }
    if (df_val.num == 0) {
        return res;
    }
    EkRat beta = ek_rat_abs(ek_rat_div(one, df_val));
    EkRat eta = ek_rat_abs(ek_rat_div(f_val, df_val));
    EkRat lip = ek_rat_abs(ek_rat_mul(two, a));
    if (!beta.ok || !eta.ok || !lip.ok) {
        res.overflow = 1;
        return res;
    }
    if (lip.num == 0) {
        res.certified = 1;
        res.h_val = ek_rat_make(0, 1);
        res.disc = one;
        res.r_cert = ek_rat_make(0, 1);
        res.r_uniq = ek_rat_make(1000000000LL, 1);
        return res;
    }
    EkRat h_val = ek_rat_mul(ek_rat_mul(beta, eta), lip);
    EkRat disc = ek_rat_sub(one, ek_rat_mul(two, h_val));
    if (!h_val.ok || !disc.ok) {
        res.overflow = 1;
        return res;
    }
    res.h_val = h_val;
    res.disc = disc;
    if (disc.num < 0) {
        return res;
    }
    EkRat s_lb = ek_rat_sqrt_floor(disc);
    int cmp_ok = 1;
    if (ek_rat_cmp(s_lb, disc, &cmp_ok) < 0) {
        s_lb = disc;
    }
    EkRat denom_bl = ek_rat_mul(beta, lip);
    EkRat r_cert = ek_rat_div(ek_rat_sub(one, s_lb), denom_bl);
    EkRat r_uniq = ek_rat_div(ek_rat_add(one, s_lb), denom_bl);
    if (!r_cert.ok || !r_uniq.ok || !cmp_ok) {
        res.overflow = 1;
        return res;
    }
    res.certified = 1;
    res.r_cert = r_cert;
    res.r_uniq = r_uniq;
    return res;
}

EkKantorovichResult ek_certify_kantorovich_2d_so2(
    ek_i128 dpx, ek_i128 dpy, ek_i128 dqx, ek_i128 dqy, EkRat c0, EkRat s0
) {
    EkKantorovichResult res;
    res.certified = 0;
    res.overflow = 0;
    res.h_val = ek_rat_make(1, 1);
    res.disc = ek_rat_make(-1, 1);
    res.r_cert = ek_rat_make(0, 1);
    res.r_uniq = ek_rat_make(0, 1);

    /* Checked products: dp/dq are unbounded i128 inputs, so a bare multiply
       overflows signed __int128 (UB) and can certify on a wrapped value.
       Any product or sum that does not fit fails closed with overflow set. */
    ek_i128 cross_a, cross_b, dot_a, dot_b, cross_pq, dot_pq, neg_dot_pq;
    if (!ek_mul_i128_checked(dpx, dqy, &cross_a) ||
        !ek_mul_i128_checked(dpy, dqx, &cross_b) ||
        !ek_mul_i128_checked(dpx, dqx, &dot_a) ||
        !ek_mul_i128_checked(dpy, dqy, &dot_b) ||
        !ek_add_i128_checked(cross_a, -cross_b, &cross_pq) ||
        !ek_add_i128_checked(dot_a, dot_b, &dot_pq) ||
        dot_pq == -ek_i128_max_val() - 1) {
        res.overflow = 1;
        return res;
    }
    neg_dot_pq = -dot_pq;
    EkRat one = ek_rat_make(1, 1);
    EkRat two = ek_rat_make(2, 1);
    EkRat four = ek_rat_make(4, 1);
    EkRat r_cross = ek_rat_make(cross_pq, 1);
    EkRat r_dot = ek_rat_make(dot_pq, 1);

    EkRat f1 = ek_rat_sub(ek_rat_add(ek_rat_mul(c0, c0), ek_rat_mul(s0, s0)), one);
    EkRat f2 = ek_rat_sub(ek_rat_mul(c0, r_cross), ek_rat_mul(s0, r_dot));
    EkRat j11 = ek_rat_mul(two, c0);
    EkRat j12 = ek_rat_mul(two, s0);
    EkRat j21 = r_cross;
    EkRat j22 = ek_rat_make(neg_dot_pq, 1);
    EkRat det = ek_rat_sub(ek_rat_mul(j11, j22), ek_rat_mul(j12, j21));
    if (!f1.ok || !f2.ok || !det.ok) {
        res.overflow = 1;
        return res;
    }
    if (det.num == 0) {
        return res;
    }
    EkRat b11 = ek_rat_div(j22, det);
    EkRat b12 = ek_rat_div(ek_rat_make(-j12.num, j12.den), det);
    EkRat b21 = ek_rat_div(ek_rat_make(-j21.num, j21.den), det);
    EkRat b22 = ek_rat_div(j11, det);
    EkRat row1 = ek_rat_add(ek_rat_abs(b11), ek_rat_abs(b12));
    EkRat row2 = ek_rat_add(ek_rat_abs(b21), ek_rat_abs(b22));
    int cmp_ok = 1;
    EkRat beta = ek_rat_cmp(row1, row2, &cmp_ok) >= 0 ? row1 : row2;
    EkRat step1 = ek_rat_abs(ek_rat_add(ek_rat_mul(b11, f1), ek_rat_mul(b12, f2)));
    EkRat step2 = ek_rat_abs(ek_rat_add(ek_rat_mul(b21, f1), ek_rat_mul(b22, f2)));
    EkRat eta = ek_rat_cmp(step1, step2, &cmp_ok) >= 0 ? step1 : step2;
    EkRat h_val = ek_rat_mul(ek_rat_mul(beta, eta), four);
    EkRat disc = ek_rat_sub(one, ek_rat_mul(two, h_val));
    if (!beta.ok || !eta.ok || !h_val.ok || !disc.ok || !cmp_ok) {
        res.overflow = 1;
        return res;
    }
    res.h_val = h_val;
    res.disc = disc;
    if (disc.num < 0) {
        return res;
    }
    EkRat s_lb = ek_rat_sqrt_floor(disc);
    if (ek_rat_cmp(s_lb, disc, &cmp_ok) < 0) {
        s_lb = disc;
    }
    EkRat denom_bl = ek_rat_mul(beta, four);
    EkRat r_cert = ek_rat_div(ek_rat_sub(one, s_lb), denom_bl);
    EkRat r_uniq = ek_rat_div(ek_rat_add(one, s_lb), denom_bl);
    if (!r_cert.ok || !r_uniq.ok || !cmp_ok) {
        res.overflow = 1;
        return res;
    }
    res.certified = 1;
    res.r_cert = r_cert;
    res.r_uniq = r_uniq;
    return res;
}

int ek_round_half_up_cent(EkRat q_cents, int64_t *out) {
    if (!q_cents.ok || q_cents.num < 0) return 0;
    ek_i128 two_n, sum;
    if (!ek_mul_i128_checked(2, q_cents.num, &two_n) ||
        !ek_add_i128_checked(two_n, q_cents.den, &sum)) {
        return 0;
    }
    ek_i128 two_d;
    if (!ek_mul_i128_checked(2, q_cents.den, &two_d)) return 0;
    ek_i128 val = sum / two_d;
    if (val > INT64_MAX) return 0;
    *out = (int64_t)val;
    return 1;
}

int ek_round_half_even_cent(EkRat q_cents, int64_t *out) {
    if (!q_cents.ok || q_cents.num < 0) return 0;
    ek_i128 fl = q_cents.num / q_cents.den;
    ek_i128 rem = q_cents.num % q_cents.den;
    ek_i128 twice_rem;
    if (!ek_mul_i128_checked(2, rem, &twice_rem)) return 0;
    ek_i128 val = fl;
    if (twice_rem > q_cents.den) {
        val = fl + 1;
    } else if (twice_rem == q_cents.den && (fl % 2 != 0)) {
        val = fl + 1;
    }
    if (val > INT64_MAX) return 0;
    *out = (int64_t)val;
    return 1;
}

int ek_round_ceil_cent(EkRat q_cents, int64_t *out) {
    if (!q_cents.ok || q_cents.num < 0) return 0;
    ek_i128 sum;
    if (!ek_add_i128_checked(q_cents.num, q_cents.den - 1, &sum)) return 0;
    ek_i128 val = sum / q_cents.den;
    if (val > INT64_MAX) return 0;
    *out = (int64_t)val;
    return 1;
}

int ek_certify_quote_interval_gate(
    EkRat q_min_cents,
    EkRat q_max_cents,
    EkRat max_width_cents,
    int rounding_mode,
    int64_t *certified_cents_out
) {
    if (!q_min_cents.ok || !q_max_cents.ok || !max_width_cents.ok) return 0;
    int cmp_ok = 1;
    if (q_min_cents.num < 0 || ek_rat_cmp(q_max_cents, q_min_cents, &cmp_ok) < 0 || !cmp_ok) {
        return 0;
    }
    EkRat width = ek_rat_sub(q_max_cents, q_min_cents);
    if (!width.ok || ek_rat_cmp(width, max_width_cents, &cmp_ok) > 0 || !cmp_ok) {
        return 0;
    }
    if (rounding_mode == 3) {
        int64_t hu_lo = 0, hu_hi = 0, he_lo = 0, he_hi = 0, cl_hi = 0;
        if (!ek_round_half_up_cent(q_min_cents, &hu_lo) ||
            !ek_round_half_up_cent(q_max_cents, &hu_hi) ||
            !ek_round_half_even_cent(q_min_cents, &he_lo) ||
            !ek_round_half_even_cent(q_max_cents, &he_hi) ||
            !ek_round_ceil_cent(q_max_cents, &cl_hi)) {
            return 0;
        }
        if (hu_lo == hu_hi && hu_hi == he_lo && he_lo == he_hi && he_hi == cl_hi) {
            *certified_cents_out = hu_lo;
            return 1;
        }
        return 0;
    }
    int64_t r_lo = 0, r_hi = 0;
    int ok_lo = 0, ok_hi = 0;
    if (rounding_mode == 0) {
        ok_lo = ek_round_half_up_cent(q_min_cents, &r_lo);
        ok_hi = ek_round_half_up_cent(q_max_cents, &r_hi);
    } else if (rounding_mode == 1) {
        ok_lo = ek_round_ceil_cent(q_min_cents, &r_lo);
        ok_hi = ek_round_ceil_cent(q_max_cents, &r_hi);
    } else if (rounding_mode == 2) {
        ok_lo = ek_round_half_even_cent(q_min_cents, &r_lo);
        ok_hi = ek_round_half_even_cent(q_max_cents, &r_hi);
    } else {
        return 0;
    }
    if (!ok_lo || !ok_hi || r_lo != r_hi) {
        return 0;
    }
    *certified_cents_out = r_lo;
    return 1;
}
