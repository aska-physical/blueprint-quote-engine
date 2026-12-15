#define _POSIX_C_SOURCE 200809L

#include "exact_takeoff.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static void print_i128(ek_i128 v) {
    if (v == 0) {
        putchar('0');
        return;
    }
    if (v < 0) {
        putchar('-');
        ek_u128 uv = (ek_u128)(-(v + 1)) + 1;
        char buf[64];
        int pos = 0;
        while (uv > 0) {
            buf[pos++] = (char)('0' + (int)(uv % 10));
            uv /= 10;
        }
        while (pos > 0) putchar(buf[--pos]);
        return;
    }
    ek_u128 uv = (ek_u128)v;
    char buf[64];
    int pos = 0;
    while (uv > 0) {
        buf[pos++] = (char)('0' + (int)(uv % 10));
        uv /= 10;
    }
    while (pos > 0) putchar(buf[--pos]);
}

static int parse_i128(const char *s, ek_i128 *out) {
    if (!s || !*s || !out) return 0;
    int neg = 0;
    if (*s == '-') {
        neg = 1;
        s++;
    } else if (*s == '+') {
        s++;
    }
    if (!*s) return 0;
    /* Cap magnitude at INT128_MAX so signed negation never overflows. */
    const ek_u128 limit = (((ek_u128)1) << 127) - (ek_u128)1;
    ek_u128 acc = 0;
    while (*s) {
        if (*s < '0' || *s > '9') return 0;
        ek_u128 digit = (ek_u128)(*s - '0');
        if (acc > (limit - digit) / (ek_u128)10) return 0;
        acc = acc * (ek_u128)10 + digit;
        s++;
    }
    *out = neg ? -(ek_i128)acc : (ek_i128)acc;
    return 1;
}

static int run_selftest(void) {
    /* 1. Large UTM-offset Wilkinson orient2d exact antisymmetry test */
    EkPoint a = {1000000000000LL, 1000000000000LL};
    EkPoint b = {1000000000001LL, 1000000000002LL};
    EkPoint c = {1000000000002LL, 1000000000005LL};
    ek_i128 o1 = 0, o2 = 0, o3 = 0;
    if (!ek_orient2d_i128(a, b, c, &o1) || !ek_orient2d_i128(a, c, b, &o2) ||
        !ek_orient2d_i128(b, c, a, &o3)) {
        fprintf(stderr, "SELFTEST FAIL: orient2d bounds\n");
        return 1;
    }
    if (o1 != 1 || o2 != -1 || o3 != 1) {
        fprintf(stderr, "SELFTEST FAIL: orient2d antisymmetry\n");
        return 1;
    }

    /* 2. Exact Shoelace translation invariance */
    EkPoint poly1[4] = {{0, 0}, {24000, 0}, {24000, 18000}, {0, 18000}};
    EkPoint poly2[4] = {
        {1000000000000LL, 2000000000000LL},
        {1000000024000LL, 2000000000000LL},
        {1000000024000LL, 2000000018000LL},
        {1000000000000LL, 2000000018000LL},
    };
    ek_i128 a1 = 0, a2 = 0;
    if (!ek_shoelace_twice_area_i128(poly1, 4, &a1) ||
        !ek_shoelace_twice_area_i128(poly2, 4, &a2) || a1 != a2 || a1 != 864000000LL) {
        fprintf(stderr, "SELFTEST FAIL: shoelace translation invariance\n");
        return 1;
    }

    /* 3. Adjacent rooms sharing a wall edge must NOT overlap; duplicate rooms MUST overlap */
    EkPoint room_a[4] = {{0, 0}, {1000, 0}, {1000, 1000}, {0, 1000}};
    EkPoint room_b[4] = {{1000, 0}, {2000, 0}, {2000, 1000}, {1000, 1000}};
    EkPoint room_dup[4] = {{0, 0}, {1000, 0}, {1000, 1000}, {0, 1000}};
    int ok = 1;
    if (ek_polygons_overlap_positive_area(room_a, 4, room_b, 4, &ok) != 0 || !ok) {
        fprintf(stderr, "SELFTEST FAIL: adjacent rooms false overlap\n");
        return 1;
    }
    if (ek_polygons_overlap_positive_area(room_a, 4, room_dup, 4, &ok) != 1 || !ok) {
        fprintf(stderr, "SELFTEST FAIL: duplicate rooms missed overlap\n");
        return 1;
    }

    /* 4. Exact rational Kantorovich 1D: t^2 - 2 = 0 at t0 = 577/408 (sqrt(2) convergent) */
    EkKantorovichResult k1 = ek_certify_kantorovich_1d(
        ek_rat_make(1, 1), ek_rat_make(0, 1), ek_rat_make(-2, 1), ek_rat_make(577, 408)
    );
    if (!k1.certified || k1.overflow) {
        fprintf(stderr, "SELFTEST FAIL: kantorovich sqrt(2) rejected\n");
        return 1;
    }
    /* No real root: t^2 + 1 = 0 must fail closed */
    EkKantorovichResult k_bad = ek_certify_kantorovich_1d(
        ek_rat_make(1, 1), ek_rat_make(0, 1), ek_rat_make(1, 1), ek_rat_make(1, 1)
    );
    if (k_bad.certified) {
        fprintf(stderr, "SELFTEST FAIL: impossible root certified\n");
        return 1;
    }

    /* 5. Exact 2D SO(2) Kantorovich check for 45-degree rotation (c0=577/816, s0=577/816) */
    EkKantorovichResult k2 = ek_certify_kantorovich_2d_so2(
        1000, 0, 707107, 707107, ek_rat_make(577, 816), ek_rat_make(577, 816)
    );
    if (!k2.certified || k2.overflow) {
        fprintf(stderr, "SELFTEST FAIL: 2D SO(2) kantorovich rejected\n");
        return 1;
    }

    /* 5b. SO(2) certifier overflow: cross/dot products that do not fit in
       signed __int128 fail closed (overflow set, certified clear), including
       the 2^70 / 2^69 case whose true cross product is 2^139. */
    {
        ek_i128 big70 = (ek_i128)1 << 70;
        ek_i128 big69 = (ek_i128)1 << 69;
        EkKantorovichResult k_ov1 = ek_certify_kantorovich_2d_so2(
            big70, 0, big69, big69, ek_rat_make(1, 1), ek_rat_make(0, 1)
        );
        EkKantorovichResult k_ov2 = ek_certify_kantorovich_2d_so2(
            big70, 0, big69 + 1, big69, ek_rat_make(1, 1), ek_rat_make(0, 1)
        );
        if (k_ov1.certified || !k_ov1.overflow || k_ov2.certified || !k_ov2.overflow) {
            fprintf(stderr, "SELFTEST FAIL: SO(2) i128 overflow not fail-closed\n");
            return 1;
        }
    }

    /* 6. Quote interval gate: straddling half-cent fails closed, tight interval certifies */
    int64_t q_out = 0;
    if (ek_certify_quote_interval_gate(
            ek_rat_make(1004, 10), ek_rat_make(1006, 10), ek_rat_make(1, 1), 0, &q_out
        ) != 0) {
        fprintf(stderr, "SELFTEST FAIL: boundary-straddling quote certified\n");
        return 1;
    }
    if (ek_certify_quote_interval_gate(
            ek_rat_make(1001, 10), ek_rat_make(1004, 10), ek_rat_make(1, 1), 0, &q_out
        ) != 1 || q_out != 100) {
        fprintf(stderr, "SELFTEST FAIL: clean quote interval rejected\n");
        return 1;
    }

    /* 7. parse_i128 fail-closed overflow guard */
    ek_i128 parsed = 0;
    if (parse_i128("9999999999999999999999999999999999999999", &parsed) != 0 ||
        parse_i128("-170141183460469231731687303715884105728", &parsed) != 0 ||
        parse_i128("170141183460469231731687303715884105727", &parsed) != 1 ||
        parse_i128("-170141183460469231731687303715884105727", &parsed) != 1) {
        fprintf(stderr, "SELFTEST FAIL: parse_i128 overflow boundary\n");
        return 1;
    }

    printf("C11_SELFTEST_PASS\n");
    return 0;
}

static int run_parity(const char *path) {
    int use_stdin = (strcmp(path, "-") == 0);
    FILE *fp = use_stdin ? stdin : fopen(path, "r");
    if (!fp) {
        fprintf(stderr, "Cannot open parity file: %s\n", path);
        return 1;
    }
    char line[4096];
    while (fgets(line, sizeof(line), fp)) {
        if (line[0] == '\n' || line[0] == '#' || line[0] == '\0') continue;
        char cmd[32];
        if (sscanf(line, "%31s", cmd) != 1) continue;

        if (strcmp(cmd, "ORIENT") == 0) {
            int64_t ax, ay, bx, by, cx, cy;
            if (sscanf(line, "%*s %" SCNd64 " %" SCNd64 " %" SCNd64 " %" SCNd64 " %" SCNd64 " %" SCNd64,
                       &ax, &ay, &bx, &by, &cx, &cy) != 6) {
                if (!use_stdin) fclose(fp);
                return 1;
            }
            ek_i128 val = 0;
            int ok = ek_orient2d_i128((EkPoint){ax, ay}, (EkPoint){bx, by}, (EkPoint){cx, cy}, &val);
            printf("ORIENT %d ", ok);
            print_i128(val);
            putchar('\n');
        } else if (strcmp(cmd, "ISECT") == 0) {
            int64_t ax, ay, bx, by, cx, cy, dx, dy;
            if (sscanf(line,
                       "%*s %" SCNd64 " %" SCNd64 " %" SCNd64 " %" SCNd64
                       " %" SCNd64 " %" SCNd64 " %" SCNd64 " %" SCNd64,
                       &ax, &ay, &bx, &by, &cx, &cy, &dx, &dy) != 8) {
                if (!use_stdin) fclose(fp);
                return 1;
            }
            int ok = 1;
            EkIsectKind k = ek_segments_intersect(
                (EkPoint){ax, ay}, (EkPoint){bx, by}, (EkPoint){cx, cy}, (EkPoint){dx, dy}, &ok
            );
            printf("ISECT %d %d\n", ok, (int)k);
        } else if (strcmp(cmd, "SHOELACE") == 0) {
            char *p = line + 8;
            unsigned n = 0;
            int consumed = 0;
            if (sscanf(p, "%u%n", &n, &consumed) != 1 || n > 64) {
                if (!use_stdin) fclose(fp);
                return 1;
            }
            p += consumed;
            EkPoint verts[64];
            for (unsigned i = 0; i < n; i++) {
                if (sscanf(p, "%" SCNd64 " %" SCNd64 "%n", &verts[i].x, &verts[i].y, &consumed) != 2) {
                    if (!use_stdin) fclose(fp);
                    return 1;
                }
                p += consumed;
            }
            ek_i128 twice = 0;
            int ok = ek_shoelace_twice_area_i128(verts, n, &twice);
            int self_ok = 1;
            int self_int = ek_polygon_self_intersects(verts, n, &self_ok);
            printf("SHOELACE %d %d ", ok && self_ok, self_int);
            print_i128(twice);
            putchar('\n');
        } else if (strcmp(cmd, "PIP") == 0) {
            char *p = line + 3;
            int64_t qx = 0, qy = 0;
            unsigned n = 0;
            int consumed = 0;
            if (sscanf(p, "%" SCNd64 " %" SCNd64 " %u%n", &qx, &qy, &n, &consumed) != 3 || n > 64) {
                if (!use_stdin) fclose(fp);
                return 1;
            }
            p += consumed;
            EkPoint verts[64];
            for (unsigned i = 0; i < n; i++) {
                if (sscanf(p, "%" SCNd64 " %" SCNd64 "%n", &verts[i].x, &verts[i].y, &consumed) != 2) {
                    if (!use_stdin) fclose(fp);
                    return 1;
                }
                p += consumed;
            }
            int ok = 1;
            EkPipKind kind = ek_point_in_polygon((EkPoint){qx, qy}, verts, n, &ok);
            printf("PIP %d %d\n", ok, (int)kind);
        } else if (strcmp(cmd, "OVERLAP") == 0) {
            char *p = line + 7;
            unsigned na = 0, nb = 0;
            int consumed = 0;
            if (sscanf(p, "%u %u%n", &na, &nb, &consumed) != 2 || na > 64 || nb > 64) {
                if (!use_stdin) fclose(fp);
                return 1;
            }
            p += consumed;
            EkPoint va[64], vb[64];
            for (unsigned i = 0; i < na; i++) {
                if (sscanf(p, "%" SCNd64 " %" SCNd64 "%n", &va[i].x, &va[i].y, &consumed) != 2) {
                    if (!use_stdin) fclose(fp);
                    return 1;
                }
                p += consumed;
            }
            for (unsigned j = 0; j < nb; j++) {
                if (sscanf(p, "%" SCNd64 " %" SCNd64 "%n", &vb[j].x, &vb[j].y, &consumed) != 2) {
                    if (!use_stdin) fclose(fp);
                    return 1;
                }
                p += consumed;
            }
            int ok = 1;
            int ov = ek_polygons_overlap_positive_area(va, na, vb, nb, &ok);
            printf("OVERLAP %d %d\n", ok, ov);
        } else if (strcmp(cmd, "KANT1D") == 0) {
            char s[8][128];
            if (sscanf(line, "%*s %127s %127s %127s %127s %127s %127s %127s %127s",
                       s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7]) != 8) {
                if (!use_stdin) fclose(fp);
                return 1;
            }
            ek_i128 v[8];
            for (int i = 0; i < 8; i++) {
                if (!parse_i128(s[i], &v[i])) {
                    if (!use_stdin) fclose(fp);
                    return 1;
                }
            }
            EkKantorovichResult kr = ek_certify_kantorovich_1d(
                ek_rat_make(v[0], v[1]),
                ek_rat_make(v[2], v[3]),
                ek_rat_make(v[4], v[5]),
                ek_rat_make(v[6], v[7])
            );
            printf("KANT1D %d %d ", kr.certified, kr.overflow);
            print_i128(kr.h_val.num);
            putchar('/');
            print_i128(kr.h_val.den);
            putchar('\n');
        } else if (strcmp(cmd, "KANT2D") == 0) {
            char s[8][128];
            if (sscanf(line, "%*s %127s %127s %127s %127s %127s %127s %127s %127s",
                       s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7]) != 8) {
                if (!use_stdin) fclose(fp);
                return 1;
            }
            ek_i128 v[8];
            for (int i = 0; i < 8; i++) {
                if (!parse_i128(s[i], &v[i])) {
                    if (!use_stdin) fclose(fp);
                    return 1;
                }
            }
            EkKantorovichResult kr = ek_certify_kantorovich_2d_so2(
                v[0], v[1], v[2], v[3], ek_rat_make(v[4], v[5]), ek_rat_make(v[6], v[7])
            );
            printf("KANT2D %d %d ", kr.certified, kr.overflow);
            print_i128(kr.h_val.num);
            putchar('/');
            print_i128(kr.h_val.den);
            putchar('\n');
        } else if (strcmp(cmd, "LABELM") == 0) {
            char s[6][128];
            if (sscanf(line, "%*s %127s %127s %127s %127s %127s %127s",
                       s[0], s[1], s[2], s[3], s[4], s[5]) != 6) {
                if (!use_stdin) fclose(fp);
                return 1;
            }
            ek_i128 v[6];
            for (int i = 0; i < 6; i++) {
                if (!parse_i128(s[i], &v[i])) {
                    if (!use_stdin) fclose(fp);
                    return 1;
                }
            }
            int ok = 1;
            int amb = ek_distance_diff_within_margin(
                ek_rat_make(v[0], v[1]), ek_rat_make(v[2], v[3]), ek_rat_make(v[4], v[5]), &ok
            );
            printf("LABELM %d %d\n", ok, amb);
        } else if (strcmp(cmd, "QGATE") == 0) {
            char s[6][128];
            int mode = 0;
            if (sscanf(line, "%*s %127s %127s %127s %127s %127s %127s %d",
                       s[0], s[1], s[2], s[3], s[4], s[5], &mode) != 7) {
                if (!use_stdin) fclose(fp);
                return 1;
            }
            ek_i128 v[6];
            for (int i = 0; i < 6; i++) {
                if (!parse_i128(s[i], &v[i])) {
                    if (!use_stdin) fclose(fp);
                    return 1;
                }
            }
            int64_t cents = -1;
            int pass = ek_certify_quote_interval_gate(
                ek_rat_make(v[0], v[1]),
                ek_rat_make(v[2], v[3]),
                ek_rat_make(v[4], v[5]),
                mode,
                &cents
            );
            printf("QGATE %d %" PRId64 "\n", pass, cents);
        }
    }
    if (!use_stdin) {
        fclose(fp);
    }
    return 0;
}

static uint64_t lcg_next(uint64_t *state) {
    *state = (*state) * 6364136223846793005ULL + 1442695040888963407ULL;
    return *state;
}

static int run_bench(int n_blueprints) {
    if (n_blueprints < 200) n_blueprints = 2000;
    int n_clean = n_blueprints / 2;
    int n_hazard = n_blueprints - n_clean;

    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);

    uint64_t rng = 0x5A17BEEF12345678ULL;
    int certified_clean = 0;
    int false_alarms = 0;
    int caught_hazards = 0;
    int silent_wrong = 0;
    uint64_t checksum = 0;

    EkRat pinch_tol_sq = ek_rat_make(1, 1000000);
    EkRat col_tol_sq = ek_rat_make(1, 100000000);

    /* Clean multi-room floorplans with exact polygons + Kantorovich arc/rotation checks */
    for (int i = 0; i < n_clean; i++) {
        int64_t w1 = (int64_t)(12000 + (lcg_next(&rng) % 24000));
        int64_t h1 = (int64_t)(10000 + (lcg_next(&rng) % 18000));
        int64_t w2 = (int64_t)(10000 + (lcg_next(&rng) % 20000));
        EkPoint r1[4] = {{0, 0}, {w1, 0}, {w1, h1}, {0, h1}};
        EkPoint r2[4] = {{w1, 0}, {w1 + w2, 0}, {w1 + w2, h1}, {w1, h1}};

        int ok = 1;
        int s1 = ek_polygon_self_intersects(r1, 4, &ok);
        int s2 = ek_polygon_self_intersects(r2, 4, &ok);
        int ov = ek_polygons_overlap_positive_area(r1, 4, r2, 4, &ok);
        int wk1 = ek_wilkinson_proximity_hazard(r1, 4, pinch_tol_sq, col_tol_sq, &ok);
        int wk2 = ek_wilkinson_proximity_hazard(r2, 4, pinch_tol_sq, col_tol_sq, &ok);
        ek_i128 a1 = 0, a2 = 0;
        ok = ok && ek_shoelace_twice_area_i128(r1, 4, &a1) && ek_shoelace_twice_area_i128(r2, 4, &a2);

        /* Kantorovich 1D arc-line check + 2D 30/45-deg registration check */
        EkKantorovichResult k1 = ek_certify_kantorovich_1d(
            ek_rat_make(1, 1), ek_rat_make(0, 1), ek_rat_make(-2, 1), ek_rat_make(577, 408)
        );
        EkKantorovichResult k2 = ek_certify_kantorovich_2d_so2(
            10000, 0, 8660254, 5000000, ek_rat_make(1351, 1560), ek_rat_make(1, 2)
        );

        int64_t q_cents = 0;
        EkRat base_q = ek_rat_make((a1 + a2) / 2000, 1);
        int q_ok = ek_certify_quote_interval_gate(base_q, base_q, ek_rat_make(1, 1), 0, &q_cents);

        if (ok && !s1 && !s2 && !ov && !wk1 && !wk2 && k1.certified && k2.certified && q_ok) {
            certified_clean++;
            checksum ^= (uint64_t)q_cents + (uint64_t)i;
        } else {
            false_alarms++;
        }
    }

    /* Planted hazards: unclosed gaps, self-intersections, overlapping rooms, Wilkinson pinches, singular Kantorovich, rounding tie */
    for (int i = 0; i < n_hazard; i++) {
        int htype = i % 6;
        int caught = 0;
        int ok = 1;
        if (htype == 0) {
            /* Unclosed Wilkinson gap */
            EkSegment segs[4] = {
                {{0, 0}, {10000, 0}},
                {{10000, 0}, {10000, 10000}},
                {{10000, 10000}, {0, 10000}},
                {{0, 10000}, {0, 1}} /* 1-unit gap */
            };
            size_t gidx = 0;
            caught = ek_chain_has_gap(segs, 4, &gidx);
        } else if (htype == 1) {
            /* Overlapping slabs */
            EkPoint r1[4] = {{0, 0}, {12000, 0}, {12000, 10000}, {0, 10000}};
            EkPoint r2[4] = {{11000, 0}, {22000, 0}, {22000, 10000}, {11000, 10000}};
            caught = ek_polygons_overlap_positive_area(r1, 4, r2, 4, &ok);
        } else if (htype == 2) {
            /* Self-intersecting bowtie */
            EkPoint bow[4] = {{0, 0}, {10000, 10000}, {10000, 0}, {0, 10000}};
            caught = ek_polygon_self_intersects(bow, 4, &ok);
        } else if (htype == 3) {
            /* Ambiguous equidistant label attachment */
            caught = ek_distance_diff_within_margin(
                ek_rat_make(100, 1), ek_rat_make(102, 1), ek_rat_make(1, 2), &ok
            );
        } else if (htype == 4) {
            /* Non-contracting Kantorovich arc (no real root) */
            EkKantorovichResult kbad = ek_certify_kantorovich_1d(
                ek_rat_make(1, 1), ek_rat_make(0, 1), ek_rat_make(1, 1000), ek_rat_make(1, 100)
            );
            caught = !kbad.certified;
        } else {
            /* Exact half-cent rounding tie under UNSPECIFIED rounding */
            int64_t q_cents = 0;
            int q_ok = ek_certify_quote_interval_gate(
                ek_rat_make(2001, 2), ek_rat_make(2001, 2), ek_rat_make(1, 1), 3, &q_cents
            );
            caught = !q_ok;
        }
        if (caught) {
            caught_hazards++;
        } else {
            silent_wrong++;
        }
        checksum ^= (uint64_t)(caught + i);
    }

    clock_gettime(CLOCK_MONOTONIC, &t1);
    double elapsed_s = (double)(t1.tv_sec - t0.tv_sec) + (double)(t1.tv_nsec - t0.tv_nsec) * 1e-9;
    if (elapsed_s <= 0.0) elapsed_s = 1e-9;
    double bps = (double)n_blueprints / elapsed_s;

    /* Synthetic rectangle and predicate fixtures only: no PDF extraction
       and no independently priced quotes run in this driver. */
    printf(
        "{\"workload\": \"synthetic_rectangle_and_predicate_fixtures\", "
        "\"n_blueprints\": %d, \"n_clean\": %d, \"n_hazard\": %d, "
        "\"certified_clean\": %d, \"false_holds\": %d, \"caught_hazards\": %d, "
        "\"wrong_releases\": %d, \"elapsed_s\": %.6f, "
        "\"synthetic_fixture_blueprints_per_sec\": %.2f, "
        "\"checksum\": %" PRIu64 "}\n",
        n_blueprints, n_clean, n_hazard, certified_clean, false_alarms,
        caught_hazards, silent_wrong, elapsed_s, bps, checksum
    );
    return (false_alarms == 0 && silent_wrong == 0) ? 0 : 1;
}

int main(int argc, char **argv) {
    if (argc >= 2 && strcmp(argv[1], "--selftest") == 0) {
        return run_selftest();
    }
    if (argc >= 3 && strcmp(argv[1], "--parity") == 0) {
        return run_parity(argv[2]);
    }
    if (argc >= 2 && strcmp(argv[1], "--bench") == 0) {
        int n = (argc >= 3) ? atoi(argv[2]) : 2000;
        return run_bench(n);
    }
    fprintf(stderr, "Usage: %s --selftest | --parity <file> | --bench [N]\n", argv[0]);
    return 2;
}
