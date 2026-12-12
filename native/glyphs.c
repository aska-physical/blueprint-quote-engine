/* Stroke recognition in cap-height units. Input paths may be shuffled,
 * reversed, segmented and slightly disconnected. No PDF path IDs are used. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum { FACES = 3, ASCII = 128, TEMPLATE = 48, STROKES = 512, TEXT = 256 };
typedef struct { double x, y; } Point;
typedef struct { Point a, b; } Edge;
typedef struct {
    double width, low, high, length, hist[8];
    int ends, junctions, euler, loops;
    uint64_t ink[64];
} Features;
typedef struct { int n; Features f; } Model;
typedef struct { Model models[FACES][ASCII]; } Bank;

static double distance2(Point a, Point b) {
    double x = a.x - b.x, y = a.y - b.y;
    return x*x + y*y;
}

/* The maximum glyph width is < 1.08 caps. Rasterize in a 64x64
 * local window at 56 samples per cap. Ink stays away from the frame. */
static void raster(Features *f, Edge e) {
    double dx = (e.b.x - e.a.x)*56, dy = (e.b.y - e.a.y)*56;
    double x = 1.5 + e.a.x*56, y = 1.5 + e.a.y*56;
    int steps = 1 + (int)fmax(dx, fabs(dy));
    dx /= steps;
    dy /= steps;
    for (int i = 0; i <= steps; ++i, x += dx, y += dy) {
        if (x >= 0 && x < 64 && y >= 0 && y < 64)
            f->ink[(int)y] |= UINT64_C(1) << (int)x;
    }
}

static int root(int *parent, int i) {
    while (parent[i] != i) {
        parent[i] = parent[parent[i]];
        i = parent[i];
    }
    return i;
}

/* Build the snapped endpoint multigraph. Splitting a stroke introduces a
 * degree-two vertex, leaving Euler characteristic and cycle rank unchanged.
 * Treat a crossing with no shared endpoint as two pen strokes. The graph
 * is auxiliary evidence since gaps can break connections. */
static void topology(Features *f, const Edge *e, int n) {
    int parent[2*STROKES], degree[2*STROKES];
    int vertex[2*STROKES];
    Point p[2*STROKES];
    int vertices = 0;
    for (int i = 0; i < 2*n; ++i) {
        Point q = i % 2 ? e[i/2].b : e[i/2].a;
        int j = 0;
        while (j < vertices && distance2(q, p[j]) > 0.027 * 0.027) ++j;
        if (j == vertices) {
            p[j] = q;
            parent[j] = j;
            degree[j] = 0;
            ++vertices;
        }
        vertex[i] = j;
        ++degree[j];
    }
    int components = vertices;
    for (int i = 0; i < n; ++i) {
        int u = root(parent, vertex[2*i]), v = root(parent, vertex[2*i+1]);
        if (u != v) {
            --components;
            parent[u] = v;
        }
    }
    for (int i = 0; i < vertices; ++i) {
        f->ends += degree[i] == 1;
        f->junctions += degree[i] >= 3;
    }
    f->euler = vertices - n;
    f->loops = components - f->euler;
}

/* Ink extents and length-weighted unsigned direction histogram. Linear
 * interpolation avoids hard bin boundaries for horizontal/vertical ink. */
static int describe(Features *f, Edge *e, int n, double left) {
    *f = (Features){.low=1};
    for (int i = 0; i < n; ++i) {
        Edge *s = e + i;
        s->a.x -= left;
        s->b.x -= left;
        f->width = fmax(f->width, s->b.x);
        f->low = fmin(f->low, fmin(s->a.y, s->b.y));
        f->high = fmax(f->high, fmax(s->a.y, s->b.y));
        double dx = s->b.x - s->a.x, dy = s->b.y - s->a.y;
        double len = sqrt(dx*dx + dy*dy);
        if (len == 0) continue;
        raster(f, *s);
        double bin = atan2(dy, dx) * (8 / 3.14159265358979323846) + 8;
        int k = (int)bin;
        f->hist[k % 8] += len * (1 - (bin - k));
        f->hist[(k + 1) % 8] += len * (bin - k);
        f->length += len;
    }
    if (f->length <= 0) return 0;
    for (int k = 0; k < 8; ++k) f->hist[k] /= f->length;
    topology(f, e, n);
    return 1;
}

static Edge ordered(Point a, Point b) {
    if (b.x < a.x || (b.x == a.x && b.y < a.y)) return (Edge){b,a};
    return (Edge){a,b};
}

size_t glyph_bank_size(void) { return sizeof(Bank); }

int glyph_add(Bank *bank, int face, int c, const double *p, int n) {
    if (face < 0 || face >= FACES || c < 1 || c >= ASCII || n < 1 || n > TEMPLATE)
        return 0;
    Model *m = &bank->models[face][c];
    m->n = n;
    Edge edges[TEMPLATE];
    double left = INFINITY;
    for (int i = 0; i < n; ++i, p += 4) {
        for (int j = 0; j < 4; ++j)
            if (!isfinite(p[j]) || p[j] < 0 || p[j] > 64) return 0;
        edges[i] = ordered((Point){p[0]/40, p[1]/40}, (Point){p[2]/40, p[3]/40});
        left = fmin(left, edges[i].a.x);
    }
    return describe(&m->f, edges, n, left);
}

/* Exact symmetric chamfer for a Chebyshev distance transform on ink
 * cells, rejecting any distance above two cells. The distance of a
 * point equals the number of successive dilations that fail to cover it.
 * Bit parallel rows make both directed passes inexpensive. */
static inline uint64_t dilate(uint64_t x) {
    return x | (x << 1) | (x >> 1);
}

static inline unsigned pop(uint64_t x) {
    #if defined(__GNUC__) || defined(__clang__)
    return (unsigned)__builtin_popcountll(x);
    #else
    unsigned n = 0;
    while (x) { x &= x-1; ++n; }
    return n;
    #endif
}

static double chamfer(const uint64_t *a, const uint64_t *b) {
    int count = 0, cost = 0;
    for (int i = 1; i <= 57; ++i) {
        uint64_t mask = a[i] ^ b[i];
        count += (int)pop(a[i]) + (int)pop(b[i]);
        if (mask == 0) continue;
        cost += (int)pop(mask);
        uint64_t aa = dilate(a[i-1] | a[i] | a[i+1]);
        uint64_t bb = dilate(b[i-1] | b[i] | b[i+1]);
        uint64_t miss_a = a[i] & ~bb, miss_b = b[i] & ~aa;
        if (miss_a | miss_b) {
            uint64_t a2 = dilate(dilate((i > 1 ? a[i-2] : 0) | a[i+2]) | aa);
            uint64_t b2 = dilate(dilate((i > 1 ? b[i-2] : 0) | b[i+2]) | bb);
            if ((miss_a & ~b2) || (miss_b & ~a2)) return INFINITY;
            cost += (int)pop(miss_a | miss_b);
        }
    }
    return count ? (double)cost / (56 * count) : INFINITY;
}

static double match(const Features *a, const Model *m) {
    const Features *b = &m->f;
    double width_error = fabs(a->width - b->width);
    if (width_error > 0.037 || fabs(a->low - b->low) > 0.032 ||
        fabs(a->high - b->high) > 0.032) return INFINITY;
    double length_error = fabs(a->length / b->length - 1);
    if (length_error > 0.28) return INFINITY;
    double hist = 0;
    for (int k = 0; k < 8; ++k) hist += fabs(a->hist[k] - b->hist[k]);
    /* A 1-unit dot in a 40-unit cap can have large angular noise. */
    if (b->width < 0.125 && b->length < 0.40) hist *= 0.2;
    if (hist > 0.80) return INFINITY;
    double d = chamfer(a->ink, b->ink);
    int graph = abs(a->ends - b->ends) + abs(a->junctions - b->junctions) +
                abs(a->euler - b->euler) + abs(a->loops - b->loops);
    return d + 0.1 * width_error + 0.012 * length_error +
           0.005 * hist + 0.0006 * (graph > 5 ? 5 : graph);
}

static int cmp(const void *va, const void *vb) {
    const Edge *a = va, *b = vb;
    if (a->a.x != b->a.x) return a->a.x < b->a.x ? -1 : 1;
    if (a->a.y != b->a.y) return a->a.y < b->a.y ? -1 : 1;
    if (a->b.x != b->b.x) return a->b.x < b->b.x ? -1 : 1;
    return (a->b.y > b->b.y) - (a->b.y < b->b.y);
}

typedef struct {
    int first, n;
    double left, right;
} Group;

/* Sweep the projected spans to find character and word boundaries.
 * A zero-length group records a space. Reuse one sort for both directions. */
static int segment(Edge *e, int n, Group *groups) {
    int len = 0;
    double right = 0;
    qsort(e, (size_t)n, sizeof *e, cmp);
    for (int i = 0; i < n;) {
        double left = e[i].a.x;
        double gap = left - right;
        if (i && gap > 0.40) {
            if (gap < 0.55 || gap > 1.02 || len >= TEXT) return 0;
            groups[len++] = (Group){0};
        }
        int j = i + 1;
        right = e[i].b.x;
        while (j < n && e[j].a.x - right < 0.16) {
            right = fmax(right, e[j].b.x);
            ++j;
        }
        if (len >= TEXT || j - i > STROKES || right - left > 1.10) return 0;
        groups[len++] = (Group){i, j-i, left, right};
        i = j;
    }
    return len;
}

/* Try every supported face for this run, but require a single face for all
 * letters. A line is evidence only if every observed stroke is explained. */
static int read_run(const Bank *bank, const Edge *e, const Group *groups,
                    int len, int reverse, char *result) {
    char words[FACES][TEXT + 1] = {{0}};
    int alive[FACES] = {1,1,1};
    Edge ink[STROKES];
    for (int k = 0; k < len; ++k) {
        Group g = groups[reverse ? len-1-k : k];
        if (!g.n) {
            for (int f = 0; f < FACES; ++f) words[f][k] = ' ';
            continue;
        }
        if (reverse) {
            for (int i = 0; i < g.n; ++i) {
                Edge z = e[g.first+i];
                ink[i] = (Edge){{g.right-z.b.x, 1-z.b.y}, {g.right-z.a.x, 1-z.a.y}};
            }
        } else memcpy(ink, e + g.first, (size_t)g.n * sizeof *ink);
        Features a;
        if (!describe(&a, ink, g.n, reverse ? 0 : g.left)) return 0;
        int any = 0;
        for (int f = 0; f < FACES; ++f) {
            if (!alive[f]) continue;
            double best = INFINITY, second = INFINITY;
            int chosen = 0;
            for (int c = 1; c < ASCII; ++c) {
                const Model *m = &bank->models[f][c];
                if (!m->n) continue;
                double score = match(&a, m);
                if (score < best) {
                    second = best;
                    best = score;
                    chosen = c;
                } else if (score < second) second = score;
            }
            if (best > 0.026 || second - best < 0.004) alive[f] = 0;
            else {
                words[f][k] = (char)chosen;
                any = 1;
            }
        }
        if (!any) return 0;
    }
    result[0] = 0;
    for (int f = 0; f < FACES; ++f) {
        if (alive[f]) {
            if (*result && strcmp(words[f], result)) return 0;
            memcpy(result, words[f], (size_t)len + 1);
        }
    }
    return *result != 0;
}

/* Lines are in y-up PDF points. Return -1 on missing or conflicting evidence.
 * Equivalent rotations of symmetric glyphs use the first canonical angle. */
int glyph_decode(const Bank *bank, const double *p, int n, char *out) {
    if (n <= 0 || n > 16384) return -1;
    double minx = INFINITY, miny = INFINITY, maxx = -INFINITY, maxy = -INFINITY;
    for (int i = 0; i < 2*n; ++i) {
        double x = p[2*i], y = p[2*i+1];
        if (!isfinite(x) || !isfinite(y) || fabs(x) > 1e9 || fabs(y) > 1e9) return -1;
        minx = fmin(minx, x);
        miny = fmin(miny, y);
        maxx = fmax(maxx, x);
        maxy = fmax(maxy, y);
    }
    double total = 0;
    for (int i = 0; i < n; ++i) {
        double dx = p[4*i+2] - p[4*i], dy = p[4*i+3] - p[4*i+1];
        if (dx == 0 && dy == 0) return -1;
        total += sqrt(dx*dx + dy*dy);
    }
    Edge *e = malloc((size_t)n * sizeof *e);
    if (!e) return -1;
    int angle = -1;
    for (int r = 0; r < 2; ++r) {
        double w = r % 2 ? maxy - miny : maxx - minx;
        double h = r % 2 ? maxx - minx : maxy - miny;
        if (h < 1e-6 || w > 384*h) continue;
        /* In these faces a cap-spanning run narrower than 0.265 cap
         * can only be a single I or 1. Both have <1.3 caps of ink. */
        if (w < 0.265*h && total > 1.65*h) continue;
        for (int i = 0; i < n; ++i) {
            Point q[2];
            for (int j = 0; j < 2; ++j) {
                double x = p[4*i+2*j], y = p[4*i+2*j+1];
                if (r) q[j] = (Point){(y-miny)/h,(maxx-x)/h};
                else q[j] = (Point){(x-minx)/h,(y-miny)/h};
            }
            e[i] = ordered(q[0], q[1]);
        }
        Group groups[TEXT];
        int len = segment(e, n, groups);
        if (!len) continue;
        for (int reverse = 0; reverse < 2; ++reverse) {
            char trial[TEXT + 1];
            if (read_run(bank, e, groups, len, reverse, trial)) {
                int rotation = 90 * r + 180 * reverse;
                if (angle >= 0 && strcmp(out, trial)) {
                    free(e);
                    return -1;
                }
                if (angle < 0 || rotation < angle) angle = rotation;
                strcpy(out, trial);
            }
        }
    }
    free(e);
    return angle;
}
