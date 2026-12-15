#ifndef EK_EXACT_TAKEOFF_H
#define EK_EXACT_TAKEOFF_H

#include <stddef.h>
#include <stdint.h>

__extension__ typedef __int128 ek_i128;
__extension__ typedef unsigned __int128 ek_u128;

#define EK_MAX_COORD ((int64_t)1000000000000000LL) /* 1e15: guaranteed overflow-free in i128 */

typedef struct {
    int64_t x;
    int64_t y;
} EkPoint;

typedef struct {
    EkPoint p0;
    EkPoint p1;
} EkSegment;

typedef struct {
    ek_i128 num;
    ek_i128 den; /* strictly > 0 when valid */
    int ok;      /* 1 = valid, 0 = overflow/div-by-zero fail-closed */
} EkRat;

typedef enum {
    EK_ISECT_NONE = 0,
    EK_ISECT_PROPER = 1,
    EK_ISECT_ENDPOINT = 2,
    EK_ISECT_COLLINEAR_OVERLAP = 3
} EkIsectKind;

typedef enum {
    EK_PIP_OUTSIDE = 0,
    EK_PIP_BOUNDARY = 1,
    EK_PIP_INSIDE = 2
} EkPipKind;

typedef struct {
    int certified;   /* 1 if h <= 1/2 certified exact, 0 otherwise */
    int overflow;    /* 1 if arithmetic exceeded i128 safe bounds (fail-closed) */
    EkRat h_val;
    EkRat disc;      /* 1 - 2*h */
    EkRat r_cert;    /* exact rational upper bound on r_- <= 2*eta */
    EkRat r_uniq;    /* exact rational lower bound on r_+ */
} EkKantorovichResult;

/* Rational helpers (overflow-safe, fail-closed) */
EkRat ek_rat_make(ek_i128 num, ek_i128 den);
EkRat ek_rat_add(EkRat a, EkRat b);
EkRat ek_rat_sub(EkRat a, EkRat b);
EkRat ek_rat_mul(EkRat a, EkRat b);
EkRat ek_rat_div(EkRat a, EkRat b);
EkRat ek_rat_abs(EkRat a);
int ek_rat_cmp(EkRat a, EkRat b, int *ok_out);
ek_u128 ek_u128_isqrt(ek_u128 n);

/* Exact integer geometry */
int ek_point_in_bounds(EkPoint p);
int ek_orient2d_i128(EkPoint a, EkPoint b, EkPoint c, ek_i128 *out);
int ek_orient2d_sign(EkPoint a, EkPoint b, EkPoint c, int *ok_out);
int ek_point_on_segment(EkPoint p, EkPoint a, EkPoint b, int *ok_out);
EkIsectKind ek_segments_intersect(EkPoint a, EkPoint b, EkPoint c, EkPoint d, int *ok_out);
int ek_shoelace_twice_area_i128(const EkPoint *verts, size_t n, ek_i128 *out);
int ek_winding_number(EkPoint p, const EkPoint *verts, size_t n, int *ok_out);
EkPipKind ek_point_in_polygon(EkPoint p, const EkPoint *verts, size_t n, int *ok_out);
EkRat ek_point_to_segment_dist_sq(EkPoint p, EkPoint a, EkPoint b);

/* Ambiguity & topology predicates */
int ek_chain_has_gap(const EkSegment *segs, size_t n, size_t *gap_idx_out);
int ek_polygon_self_intersects(const EkPoint *verts, size_t n, int *ok_out);
int ek_polygons_overlap_positive_area(const EkPoint *va, size_t na, const EkPoint *vb, size_t nb, int *ok_out);
int ek_wilkinson_proximity_hazard(
    const EkPoint *verts,
    size_t n,
    EkRat pinch_tol_sq,
    EkRat collinear_tol_sq,
    int *ok_out
);
int ek_distance_diff_within_margin(EkRat d1_sq, EkRat d2_sq, EkRat margin, int *ok_out);

/* Exact rational Newton-Kantorovich certifiers */
EkKantorovichResult ek_certify_kantorovich_1d(EkRat a, EkRat b, EkRat c, EkRat x0);
EkKantorovichResult ek_certify_kantorovich_2d_so2(
    ek_i128 dpx, ek_i128 dpy, ek_i128 dqx, ek_i128 dqy, EkRat c0, EkRat s0
);

/* Exact fail-closed quote cent rounding & interval gate */
int ek_round_half_up_cent(EkRat q_cents, int64_t *out);
int ek_round_half_even_cent(EkRat q_cents, int64_t *out);
int ek_round_ceil_cent(EkRat q_cents, int64_t *out);
int ek_certify_quote_interval_gate(
    EkRat q_min_cents,
    EkRat q_max_cents,
    EkRat max_width_cents,
    int rounding_mode, /* 0=half_up, 1=ceil, 2=half_even, 3=unspecified */
    int64_t *certified_cents_out
);

#endif /* EK_EXACT_TAKEOFF_H */
