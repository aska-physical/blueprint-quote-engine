/* PDFio handles objects, cross-references and stream filters. This interpreter
 * accepts a vector subset and never returns a partial list on a parse error.
 * Path coordinates are transformed when constructed. Width uses the graphics
 * state at paint time. Unpainted and fill-only paths roll back to path_start. */
#include <math.h>
#include <pdfio.h>
#include <string.h>
#ifdef CAD_LIBDEFLATE
#include <libdeflate.h>
#endif

enum {
    MAX_LINES = 2000000, MAX_BYTES = 128 * 1024 * 1024,
    MAX_DEPTH = 16, MAX_STACK = 128, MAX_STREAMS = 65536, MAX_DASH = 16, ERROR_LEN = 192
};

typedef struct { double x, y; } Point;
typedef struct { Point p, q; double width; } Line;
_Static_assert(sizeof(Line) == 5 * sizeof(double), "line ABI");
typedef struct { double a, b, c, d, e, f; } Matrix;
typedef struct { double lengths[MAX_DASH], phase; size_t count; } Dash;
typedef struct { Matrix m; pdfio_rect_t clip; double width; Dash dash; } State;

typedef struct {
    Line *lines;
    size_t size, capacity, decoded, streams, dash_steps;
    pdfio_dict_t *layers;
    char *error;
} Document;

typedef struct {
    Document *doc;
    State state;
    Point current, start;
    bool active, clipping, new_subpath;
    size_t path_start;
} Path;

static bool fail(Document *doc, const char *message) {
    if (!doc->error[0])
        snprintf(doc->error, ERROR_LEN, "%s", message);
    return false;
}

static bool report_error(pdfio_file_t *pdf, const char *message, void *ctx) {
    (void)pdf;
    (void)message;  /* Don't echo arbitrary document strings or local paths. */
    return fail(ctx, "PDF object or stream decoding failed");
}

static Point transform(Matrix m, double x, double y) {
    return (Point){m.a*x + m.c*y + m.e, m.b*x + m.d*y + m.f};
}

static bool concat(State *state, const double m[6]) {
    Matrix t = state->m;
    Point offset = transform(t, m[4], m[5]);
    Matrix r = {t.a*m[0] + t.c*m[1], t.b*m[0] + t.d*m[1],
                t.a*m[2] + t.c*m[3], t.b*m[2] + t.d*m[3], offset.x, offset.y};
    if (!(fabs(r.a*r.d - r.b*r.c) > 1e-16 && fabs(r.a) <= 1e9 &&
          fabs(r.b) <= 1e9 && fabs(r.c) <= 1e9 && fabs(r.d) <= 1e9 &&
          fabs(r.e) <= 1e12 && fabs(r.f) <= 1e12)) return false;
    state->m = r;
    return true;
}

static bool good_point(Point p) {
    return fabs(p.x) <= 1e9 && fabs(p.y) <= 1e9;
}

static bool move_to(Path *path, Point p) {
    path->active = path->new_subpath = true;
    path->current = path->start = p;
    return good_point(p);
}

static bool append(Document *doc, Line line) {
    if (doc->size == doc->capacity) {
        if (doc->capacity == MAX_LINES) return fail(doc, "PDF segment limit exceeded");
        size_t cap = doc->capacity ? 2 * doc->capacity : 4096;
        if (cap > MAX_LINES) cap = MAX_LINES;
        Line *lines = realloc(doc->lines, cap * sizeof(*lines));
        if (!lines) return fail(doc, "PDF segment allocation failed");
        doc->lines = lines;
        doc->capacity = cap;
    }
    doc->lines[doc->size++] = line;
    return true;
}

static bool line_to(Path *path, Point q) {
    if (!path->active || !good_point(q) || path->clipping) return false;
    Point p = path->current;
    if (p.x == q.x && p.y == q.y) return true;
    /* A negative pending width marks where the dash phase resets. */
    if (!append(path->doc,(Line){p,q,path->new_subpath ? -1 : 0})) return false;
    path->current = q;
    path->new_subpath = false;
    return true;
}

static Point mid(Point a, Point b) {
    return (Point){(a.x+b.x)*.5, (a.y+b.y)*.5};
}

/* The deviation of a Bézier from its linear interpolant is bounded
 * by the largest displacement of an interior control point. */
static bool cubic(Path *path, Point b, Point c, Point d, int depth) {
    if (!path->active || !good_point(b) || !good_point(c) || !good_point(d)) return false;
    Point a = path->current;
    if (hypot(3*b.x - 2*a.x - d.x, 3*b.y - 2*a.y - d.y) <= .12 &&
        hypot(3*c.x - 2*d.x - a.x, 3*c.y - 2*d.y - a.y) <= .12)
        return line_to(path, d);
    if (depth >= 16) return fail(path->doc, "PDF curve subdivision limit exceeded");
    Point ab = mid(a,b), bc = mid(b,c), cd = mid(c,d);
    Point x = mid(ab,bc), y = mid(bc,cd), z = mid(x,y);
    return cubic(path,ab,x,z,depth+1) && cubic(path,y,cd,d,depth+1);
}

static pdfio_rect_t intersect(pdfio_rect_t a, pdfio_rect_t b) {
    return (pdfio_rect_t){fmax(a.x1,b.x1), fmax(a.y1,b.y1),
                          fmin(a.x2,b.x2), fmin(a.y2,b.y2)};
}

/* Clip the segment centerline by intersecting its parameter interval with
 * both axis slabs. Never change an endpoint that lies in the rectangle. */
static bool slab(double origin, double delta, double lo, double hi, double *t0, double *t1) {
    if (delta == 0) return lo <= origin && origin <= hi;
    double a = (lo-origin)/delta, b = (hi-origin)/delta;
    *t0 = fmax(*t0, fmin(a,b));
    *t1 = fmin(*t1, fmax(a,b));
    return *t0 < *t1;
}

static bool clip_line(Line *l, pdfio_rect_t r) {
    if (r.x1 >= r.x2 || r.y1 >= r.y2) return false;
    Point p = l->p, q = l->q;
    if (r.x1 <= p.x && p.x <= r.x2 && r.y1 <= p.y && p.y <= r.y2 &&
        r.x1 <= q.x && q.x <= r.x2 && r.y1 <= q.y && q.y <= r.y2)
        return true;
    double t0 = 0, t1 = 1, dx = q.x-p.x, dy = q.y-p.y;
    if (!slab(p.x,dx,r.x1,r.x2,&t0,&t1) || !slab(p.y,dy,r.y1,r.y2,&t0,&t1))
        return false;
    if (t0 != 0) l->p = (Point){p.x + t0*dx, p.y + t0*dy};
    if (t1 != 1) l->q = (Point){p.x + t1*dx, p.y + t1*dy};
    return true;
}

static bool rectangle(Path *path, pdfio_rect_t *box) {
    Document *doc = path->doc;
    size_t n = doc->size - path->path_start;
    if (n != 3 && n != 4) return false;
    Line *s = doc->lines + path->path_start;
    Point a = s[0].p, c = s[2].p;
    if (a.x == c.x || a.y == c.y) return false;
    for (size_t i = 0; i < n; i++) {
        if (i && s[i].width < 0) return false;
        Point q = s[i].q, next = i+1 == n ? a : s[i+1].p;
        if (i < n-1 || n == 4) {
            if (q.x != next.x || q.y != next.y) return false;
        }
        if (q.x != s[i].p.x && q.y != s[i].p.y) return false;
    }
    Point b = s[0].q, d = s[2].q;
    if (!((b.x == c.x && b.y == a.y && d.x == a.x && d.y == c.y) ||
          (b.x == a.x && b.y == c.y && d.x == c.x && d.y == a.y))) return false;
    *box = (pdfio_rect_t){fmin(a.x,c.x), fmin(a.y,c.y), fmax(a.x,c.x), fmax(a.y,c.y)};
    return true;
}

static bool set_dash(State *state, Dash pattern, double phase) {
    if (!(phase >= 0 && phase <= 1e12)) return false;
    if (pattern.count) {
        double total = 0;
        for (size_t i = 0; i < pattern.count; i++) {
            double n = pattern.lengths[i];
            if (!(n >= 0 && n <= 1e12)) return false;
            total += n;
        }
        if (total <= 0) return false;
        pattern.phase = fmod(phase, (pattern.count % 2 ? 2 : 1) * total);
    }
    state->dash = pattern;
    return true;
}

typedef struct { size_t index; double remaining; } DashCursor;

/* Advance the pattern by the entire user-space segment, even if clipped.
 * Odd-sized arrays alternate polarity as they wrap. Zero-length dots have
 * no centerline, just as for an ordinary zero-length stroke. */
static bool dashed_line(Document *doc, State *g, DashCursor *cursor, Line l, double length) {
    Dash *d = &g->dash;
    if (l.width < 0) *cursor = (DashCursor){0, d->lengths[0] - d->phase};
    double dx = l.q.x - l.p.x, dy = l.q.y - l.p.y;
    double width = g->width * length * fabs(g->m.a*g->m.d - g->m.b*g->m.c) / hypot(dx,dy);
    if (!(width >= 0 && width <= 1e9) || !(length > 0)) return false;
    double pos = 0;
    while (pos < length) {
        if (++doc->dash_steps > 4*MAX_LINES) return fail(doc,"PDF dash expansion limit exceeded");
        if (cursor->remaining <= 0) {
            cursor->remaining += d->lengths[++cursor->index % d->count];
            continue;
        }
        double next = fmin(length, pos + cursor->remaining);
        if (next <= pos) return false;
        if (cursor->index % 2 == 0) {
            double t = pos / length, u = next / length;
            Line part = {{l.p.x + dx*t, l.p.y + dy*t}, {l.p.x + dx*u, l.p.y + dy*u}, width};
            if (clip_line(&part,g->clip) && !append(doc,part)) return false;
        }
        cursor->remaining = next == length ? cursor->remaining - (length-pos) : 0;
        pos = next;
    }
    return true;
}

static bool paint(Path *path, bool stroke) {
    Document *doc = path->doc;
    State *g = &path->state;
    pdfio_rect_t new_clip = g->clip;
    if (path->clipping) {
        pdfio_rect_t box;
        if (!rectangle(path, &box)) return fail(doc, "Unsupported nonrectangular PDF clip");
        new_clip = intersect(box, g->clip);
    }
    size_t end = doc->size;
    doc->size = path->path_start;
    if (stroke && g->dash.count) {
        /* Append after the source path while expanding, then compact. */
        Matrix m = g->m;
        DashCursor cursor = {0};
        doc->size = end;
        for (size_t i = path->path_start; i < end; i++) {
            Line l = doc->lines[i];
            double dx = l.q.x-l.p.x, dy = l.q.y-l.p.y;
            double length = hypot(m.d*dx-m.c*dy,m.a*dy-m.b*dx) / fabs(m.a*m.d-m.b*m.c);
            if (!dashed_line(doc,g,&cursor,l,length)) return false;
        }
        size_t count = doc->size - end;
        if (count) memmove(doc->lines+path->path_start,doc->lines+end,count*sizeof(Line));
        doc->size = path->path_start + count;
    } else if (stroke) {
        Matrix m = g->m;
        bool uniform = (m.a == m.d && m.b == -m.c) || (m.a == -m.d && m.b == m.c);
        double w = g->width * (m.b == 0 ? fabs(m.a) : hypot(m.a,m.b));
        for (size_t i = path->path_start; i < end; i++) {
            Line l = doc->lines[i];
            if (!uniform) {
                /* Effective thickness normal to the transformed tangent. */
                double dx = l.q.x - l.p.x, dy = l.q.y - l.p.y;
                w = g->width * hypot(m.d*dx-m.c*dy, m.a*dy-m.b*dx) / hypot(dx,dy);
            }
            if (!(w >= 0 && w <= 1e9)) return false;
            l.width = w;
            if (clip_line(&l,g->clip)) doc->lines[doc->size++] = l;
        }
    }
    g->clip = new_clip;
    path->clipping = path->active = false;
    path->path_start = doc->size;
    return true;
}

static bool valid_rect(pdfio_rect_t r) {
    return r.x1 < r.x2 && r.y1 < r.y2 &&
           good_point((Point){r.x1,r.y1}) && good_point((Point){r.x2,r.y2});
}

static pdfio_dict_t *get_dict(pdfio_dict_t *dict, const char *key) {
    if (!dict) return NULL;
    if (pdfioDictGetType(dict,key) == PDFIO_VALTYPE_INDIRECT) {
        pdfio_obj_t *obj = pdfioDictGetObj(dict,key);
        return obj ? pdfioObjGetDict(obj) : NULL;
    }
    return pdfioDictGetDict(dict,key);
}

static bool named(pdfio_dict_t *dict, const char *key, const char *expected) {
    const char *value = pdfioDictGetName(dict,key);
    return value && !strcmp(value,expected);
}

static bool graphics_state(State *state, pdfio_dict_t *resources, const char *name) {
    pdfio_dict_t *dict = get_dict(get_dict(resources,"ExtGState"),name);
    if (!dict) return false;
    size_t n = pdfioDictGetNumPairs(dict);
    for (size_t i = 0; i < n; i++) {
        const char *key = pdfioDictGetKey(dict,i);
        if (!strcmp(key,"LW")) {
            double w = pdfioDictGetNumber(dict,key);
            if (pdfioDictGetType(dict,key) != PDFIO_VALTYPE_NUMBER || !(w >= 0)) return false;
            state->width = w;
        } else if (!strcmp(key,"D")) {
            pdfio_array_t *d = pdfioDictGetArray(dict,key);
            if (!d || pdfioArrayGetSize(d) != 2 || pdfioArrayGetType(d,1) != PDFIO_VALTYPE_NUMBER)
                return false;
            pdfio_array_t *array = pdfioArrayGetArray(d,0);
            if (!array || pdfioArrayGetSize(array) > MAX_DASH) return false;
            Dash pattern = {.count=pdfioArrayGetSize(array)};
            for (size_t j = 0; j < pattern.count; j++) {
                if (pdfioArrayGetType(array,j) != PDFIO_VALTYPE_NUMBER) return false;
                pattern.lengths[j] = pdfioArrayGetNumber(array,j);
            }
            if (!set_dash(state,pattern,pdfioArrayGetNumber(d,1))) return false;
        } else if (!strcmp(key,"CA") || !strcmp(key,"ca")) {
            if (pdfioDictGetNumber(dict,key) != 1) return false;
        } else if (!strcmp(key,"BM")) {
            if (!named(dict,key,"Normal") && !named(dict,key,"Compatible")) return false;
        } else if (!strcmp(key,"SMask")) {
            if (!named(dict,key,"None")) return false;
        } else if (strcmp(key,"Type") && strcmp(key,"LC") && strcmp(key,"LJ") &&
                   strcmp(key,"ML") && strcmp(key,"SA") && strcmp(key,"RI") &&
                   strcmp(key,"FL")) return false;
    }
    return true;
}

static bool contains(pdfio_dict_t *config, const char *key, pdfio_obj_t *group, bool *found) {
    *found = false;
    if (!pdfioDictGetType(config,key)) return true;
    pdfio_array_t *array = pdfioDictGetArray(config,key);
    if (!array) return false;
    size_t count = pdfioArrayGetSize(array);
    for (size_t i = 0; i < count; i++) {
        pdfio_obj_t *item = pdfioArrayGetObj(array,i);
        if (!item) return false;
        if (item == group) *found = true;
    }
    return true;
}

/* Only static OCGs in the catalog's default configuration. Dynamic usage
 * policies and membership expressions cannot be resolved without a viewer. */
static bool layer_visibility(Document *doc, pdfio_obj_t *group, bool *visible) {
    pdfio_dict_t *config = get_dict(doc->layers,"D");
    pdfio_dict_t *dict = group ? pdfioObjGetDict(group) : NULL;
    if (!config || !dict || !named(dict,"Type","OCG") || pdfioDictGetType(config,"AS"))
        return false;
    bool known, on, off;
    if (!contains(doc->layers,"OCGs",group,&known) || !known ||
        !contains(config,"ON",group,&on) || !contains(config,"OFF",group,&off) ||
        (on && off)) return false;
    bool base = !pdfioDictGetType(config,"BaseState") || named(config,"BaseState","ON");
    if (!base && !named(config,"BaseState","OFF")) return false;
    *visible = on || (base && !off);
    return true;
}

static bool run(Document *doc, pdfio_obj_t *obj, pdfio_dict_t *resources, State initial, int depth);

static bool form(Document *doc, State state, pdfio_dict_t *resources, const char *name, int depth) {
    pdfio_dict_t *objects = get_dict(resources, "XObject");
    pdfio_obj_t *obj = objects ? pdfioDictGetObj(objects,name) : NULL;
    const char *kind = obj ? pdfioObjGetSubtype(obj) : NULL;
    if (!kind || strcmp(kind,"Form")) return fail(doc, "Unsupported PDF image or XObject");
    pdfio_dict_t *dict = pdfioObjGetDict(obj);
    if (pdfioDictGetType(dict,"OC")) {
        bool visible;
        if (!layer_visibility(doc,pdfioDictGetObj(dict,"OC"),&visible))
            return fail(doc,"Unsupported PDF Form layer");
        if (!visible) return true;
    }
    if (pdfioDictGetType(dict,"Group"))
        return fail(doc, "Unsupported PDF transparency group");
    if (pdfioDictGetType(dict,"Matrix")) {
        pdfio_array_t *a = pdfioDictGetArray(dict,"Matrix");
        if (!a || pdfioArrayGetSize(a) != 6) return false;
        double m[6];
        for (size_t i = 0; i < 6; i++) {
            if (pdfioArrayGetType(a,i) != PDFIO_VALTYPE_NUMBER) return false;
            m[i] = pdfioArrayGetNumber(a,i);
        }
        if (!concat(&state,m)) return false;
    }
    pdfio_rect_t box;
    if (!pdfioDictGetRect(dict, "BBox", &box) || !valid_rect(box)) return false;
    Matrix m = state.m;
    if (!((m.a == 0 && m.d == 0) || (m.b == 0 && m.c == 0)))
        return fail(doc, "Unsupported rotated PDF Form clip");
    Point p = transform(m,box.x1,box.y1), q = transform(m,box.x2,box.y2);
    pdfio_rect_t clip = {fmin(p.x,q.x), fmin(p.y,q.y), fmax(p.x,q.x), fmax(p.y,q.y)};
    state.clip = intersect(state.clip, clip);
    if (pdfioDictGetType(dict,"Resources")) {
        resources = get_dict(dict,"Resources");
        if (!resources) return false;
    }
    return run(doc,obj,resources,state,depth+1);
}

static bool space(char c) {
    return c == 0 || c == ' ' || c == '\n' || c == '\r' || c == '\t' || c == '\f';
}

static bool delimiter(char c) {
    return space(c) || c == '%' || c == '/' || c == '[' || c == ']' ||
           c == '(' || c == ')' || c == '<' || c == '>';
}

/* Single-pass, locale-independent PDF decimals. No exponent notation,
 * NaN or Inf. Count fractional digits separately for common CAD decimals. */
static bool number(const char **cursor, const char *end, double *value) {
    const char *s = *cursor;
    bool neg = *s == '-';
    if (neg || *s == '+') s++;
    const char *start = s;
    double v = 0;
    while (s < end && (unsigned)(*s-'0') < 10) {
        v = v * 10 + (*s++ - '0');
    }
    if (s < end && *s == '.') {
        const char *decimal = ++s;
        while (s < end && (unsigned)(*s-'0') < 10)
            v = v * 10 + (*s++ - '0');
        if (s == start + 1 || s - start > 32) return false;
        static const double scale[] = {
            1,1e1,1e2,1e3,1e4,1e5,1e6,1e7,1e8,1e9,1e10,1e11,1e12,1e13,1e14,1e15,
            1e16,1e17,1e18,1e19,1e20,1e21,1e22,1e23,1e24,1e25,1e26,1e27,1e28,1e29,1e30,1e31
        };
        v /= scale[s-decimal];
    }
    if (s == start || s - start > 32 || (s < end && !delimiter(*s)) || v > 1e12)
        return false;
    *cursor = s;
    *value = neg ? -v : v;
    return true;
}

static bool interpret(Document *doc, const char *s, const char *end, State initial,
                      pdfio_dict_t *resources, int depth) {
    Path p = {.doc=doc, .state=initial, .path_start=doc->size};
    State stack[MAX_STACK], *g = &p.state;
    size_t sp = 0, n = 0, marks = 0;
    bool visible[MAX_STACK+1] = {true};
    double a[6] = {0};
    char name[128] = {0}, property[128] = {0};
    int dash = 0;
    Dash pattern = {0};
    while (s < end) {
        if (space(*s)) { s++; continue; }
        if (*s == '%') {
            while (s < end && *s != '\n' && *s != '\r') s++;
            continue;
        }
        if ((unsigned)(*s-'0') < 10 || *s == '.' || *s == '+' || *s == '-') {
            if (dash == 1) {
                if (pattern.count == MAX_DASH || !number(&s,end,&pattern.lengths[pattern.count]))
                    return false;
                pattern.count++;
                continue;
            }
            if (n >= 6 || name[0] || !number(&s,end,&a[n])) return false;
            n++;
            continue;
        }
        const char *start = s++;
        if (*start != '[' && *start != ']')
            while (s < end && !delimiter(*s)) s++;
        size_t len = (size_t)(s-start);
        if (*start == '/' && !n && !property[0] && !dash) {
            if (len < 2 || len > sizeof(name) || memchr(start,'#',len)) return false;
            char *target = name[0] ? property : name;
            memcpy(target,start+1,len-1);
            target[len-1] = 0;
            continue;
        }
        if (*start == '[' && !n && !name[0] && !dash) {
            dash = 1;
            pattern.count = 0;
            continue;
        }
        if (dash == 1) {
            if (*start != ']') return fail(doc,"Unsupported PDF dash pattern");
            dash = 2;
            continue;
        }
        #define OP(k) (len == sizeof(k)-1 && !memcmp(start,(k),sizeof(k)-1))
        if (name[0]) {
            if (property[0]) {
                if (!OP("BDC") || strcmp(name,"OC") || marks == MAX_STACK || p.active)
                    return false;
                pdfio_dict_t *props = get_dict(resources,"Properties");
                bool show;
                if (!props || !layer_visibility(doc,pdfioDictGetObj(props,property),&show))
                    return fail(doc,"Unsupported PDF layer configuration");
                visible[marks+1] = visible[marks] && show;
                marks++;
                property[0] = 0;
            } else if (OP("Do") && !p.active) {
                if (visible[marks] && !form(doc,*g,resources,name,depth)) return false;
                p.path_start = doc->size;
            } else if (OP("BMC") && strcmp(name,"OC") && marks < MAX_STACK) {
                visible[marks+1] = visible[marks];
                marks++;
            } else if (OP("gs")) {
                if (!graphics_state(g,resources,name)) return fail(doc,"Unsupported PDF graphics state");
            } else if (!OP("ri") && !OP("CS") && !OP("cs")) {
                return fail(doc,"Unsupported named PDF operator or graphics state");
            }
            name[0] = 0;
        } else if (dash) {
            if (!OP("d") || n != 1 || !set_dash(g,pattern,a[0])) return false;
            dash = 0;
        } else if (OP("m") && n == 2 && !p.clipping) {
            if (!move_to(&p,transform(g->m,a[0],a[1]))) return false;
        } else if (OP("l") && n == 2) {
            if (!line_to(&p,transform(g->m,a[0],a[1]))) return false;
        } else if (OP("h") && !n) {
            if (!line_to(&p,p.start)) return false;
            p.new_subpath = true;
        } else if (OP("re") && n == 4 && !p.clipping) {
            if (!move_to(&p,transform(g->m,a[0],a[1])) ||
                !line_to(&p,transform(g->m,a[0]+a[2],a[1])) ||
                !line_to(&p,transform(g->m,a[0]+a[2],a[1]+a[3])) ||
                !line_to(&p,transform(g->m,a[0],a[1]+a[3])) ||
                !line_to(&p,p.start)) return false;
            p.new_subpath = true;
        } else if ((OP("c") && n == 6) || ((OP("v") || OP("y")) && n == 4)) {
            Point b = OP("v") ? p.current : transform(g->m,a[0],a[1]);
            Point c = OP("v") ? transform(g->m,a[0],a[1]) : transform(g->m,a[2],a[3]);
            if (!cubic(&p,b,c,transform(g->m,a[n-2],a[n-1]),0)) return false;
        } else if (!n && (OP("W") || OP("W*")) && p.active && !p.clipping) {
            p.clipping = true;
        } else if (!n && (OP("S") || OP("B") || OP("B*") || OP("s") || OP("b") || OP("b*"))) {
            if ((*start == 's' || *start == 'b') && !line_to(&p,p.start)) return false;
            if (!paint(&p,visible[marks])) return false;
        } else if (!n && (OP("n") || OP("f") || OP("F") || OP("f*"))) {
            if (!paint(&p,false)) return false;
        } else if (OP("cm") && n == 6) {
            if (!concat(g,a)) return false;
        } else if (OP("w") && n == 1 && a[0] >= 0) {
            g->width = a[0];
        } else if (OP("q") && !n && sp < MAX_STACK) {
            stack[sp++] = *g;
        } else if (OP("Q") && !n && sp) {
            *g = stack[--sp];
        } else if (OP("EMC") && !n && marks && !p.active) {
            marks--;
        } else if ((n == 1 && (OP("g") || OP("G") || OP("J") || OP("j") || OP("M") || OP("i"))) ||
                   (n == 3 && (OP("rg") || OP("RG"))) || (n == 4 && (OP("k") || OP("K"))) ||
                   (n && (OP("SC") || OP("sc") || OP("SCN") || OP("scn")))) {
            /* Colors, joins and caps do not alter the centerline. */
        } else return fail(doc, "Malformed or unsupported PDF content operator");
        #undef OP
        n = 0;
    }
    return !(n || sp || marks || name[0] || dash || p.active);
}

#ifdef CAD_LIBDEFLATE
/* Accelerate large standalone Flate streams. PDFio still resolves the object
 * and reads its payload. Filter chains and predictors stay on PDFio's path. */
static bool inflate_page(Document *doc, pdfio_obj_t *obj, pdfio_dict_t *resources,
                         State initial, size_t length) {
    size_t limit = MAX_BYTES - doc->decoded;
    if (!limit || length > MAX_BYTES) return fail(doc,"PDF stream limit exceeded");
    struct libdeflate_decompressor *decoder = libdeflate_alloc_decompressor();
    char *raw = malloc(length), *buf = NULL;
    size_t pos = 0, capacity = length * 3;
    bool ok = false;
    if (!raw || !decoder) goto done;
    pdfio_stream_t *st = pdfioObjOpenStream(obj,false);
    if (!st) goto done;
    while (pos < length) {
        ssize_t n = pdfioStreamRead(st,raw+pos,length-pos);
        if (n <= 0) break;
        pos += (size_t)n;
    }
    if (!pdfioStreamClose(st) || pos != length) goto done;
    for (;;) {
        if (capacity > limit) capacity = limit;
        char *tmp = realloc(buf,capacity);
        if (!tmp) goto done;
        buf = tmp;
        size_t consumed, size;
        enum libdeflate_result rc = libdeflate_zlib_decompress_ex(
            decoder,raw,length,buf,capacity,&consumed,&size);
        if (rc == LIBDEFLATE_SUCCESS && consumed == length) {
            doc->decoded += size;
            ok = interpret(doc,buf,buf+size,initial,resources,0);
            break;
        }
        if (rc != LIBDEFLATE_INSUFFICIENT_SPACE || capacity == limit) break;
        capacity *= 2;
    }
done:
    free(raw);
    free(buf);
    if (decoder) libdeflate_free_decompressor(decoder);
    return ok || fail(doc,"Malformed PDF Flate stream or page");
}
#endif

static bool run(Document *doc, pdfio_obj_t *obj, pdfio_dict_t *resources, State initial, int depth) {
    if (depth > MAX_DEPTH) return fail(doc,"PDF Form nesting limit exceeded");
    size_t count = depth ? 1 : pdfioPageGetNumStreams(obj);
    if (count > MAX_STREAMS - doc->streams) return fail(doc,"PDF stream limit exceeded");
    doc->streams += count;
#ifdef CAD_LIBDEFLATE
    if (!depth && count == 1) {
        pdfio_obj_t *contents = pdfioDictGetObj(pdfioObjGetDict(obj),"Contents");
        pdfio_dict_t *dict = contents ? pdfioObjGetDict(contents) : NULL;
        if (dict && named(dict,"Filter","FlateDecode") && !pdfioDictGetType(dict,"DecodeParms")) {
            size_t length = pdfioObjGetLength(contents);
            if (length >= 32768) return inflate_page(doc,contents,resources,initial,length);
        }
    }
#endif
    /* Finish reading before resolving nested Form objects, so there is only
     * one active stream on the underlying PDFio file at any time. */
    char *buf = NULL;
    size_t size = 0, capacity = 0;
    bool ok = true;
    for (size_t i = 0; ok && i < count; i++) {
        pdfio_stream_t *st = depth ? pdfioObjOpenStream(obj,true) : pdfioPageOpenStream(obj,i,true);
        if (!st) { ok = false; break; }
        for (;;) {
            if (size == capacity) {
                size_t cap = capacity ? 2 * capacity : 16384;
                if (cap > MAX_BYTES) { ok = false; break; }
                char *tmp = realloc(buf,cap);
                if (!tmp) { ok = false; break; }
                buf = tmp;
                capacity = cap;
            }
            ssize_t n = pdfioStreamRead(st,buf+size,capacity-size);
            if (n < 0 || (size_t)n > MAX_BYTES-doc->decoded) { ok = false; break; }
            if (!n) break;
            size += (size_t)n;
            doc->decoded += (size_t)n;
        }
        if (!pdfioStreamClose(st)) ok = false;
    }
    if (ok && size) ok = interpret(doc,buf,buf+size,initial,resources,depth);
    free(buf);
    return ok || fail(doc,"Malformed PDF page or stream limit exceeded");
}

static bool load(Document *doc, pdfio_file_t *pdf, size_t number, double *box) {
    if (number >= pdfioFileGetNumPages(pdf)) return fail(doc,"PDF page index out of range");
    doc->layers = get_dict(pdfioFileGetCatalog(pdf),"OCProperties");
    pdfio_obj_t *page = pdfioFileGetPage(pdf,number);
    pdfio_dict_t *dict = page ? pdfioObjGetDict(page) : NULL;
    if (!dict) return false;
    double unit = pdfioDictGetType(dict,"UserUnit") ? pdfioDictGetNumber(dict,"UserUnit") : 1;
    if (!(unit > 0 && unit <= 75000)) return fail(doc,"Invalid PDF UserUnit");
    pdfio_rect_t media = {0}, crop = {0};
    pdfio_dict_t *resources = NULL;
    for (int depth = 0; dict; depth++) {
        if (depth > MAX_DEPTH) return fail(doc,"PDF page tree limit exceeded");
        if (!valid_rect(media) && pdfioDictGetType(dict,"MediaBox") &&
            (!pdfioDictGetRect(dict,"MediaBox",&media) || !valid_rect(media))) return false;
        if (!valid_rect(crop) && pdfioDictGetType(dict,"CropBox") &&
            (!pdfioDictGetRect(dict,"CropBox",&crop) || !valid_rect(crop))) return false;
        if (!resources && pdfioDictGetType(dict,"Resources")) {
            resources = get_dict(dict,"Resources");
            if (!resources) return false;
        }
        dict = get_dict(dict,"Parent");
    }
    if (!valid_rect(media)) return fail(doc,"Invalid PDF MediaBox");
    pdfio_rect_t clip = valid_rect(crop) ? intersect(media,crop) : media;
    clip.x1 *= unit; clip.x2 *= unit; clip.y1 *= unit; clip.y2 *= unit;
    if (!valid_rect(clip)) return fail(doc,"Invalid PDF CropBox");
    box[0] = clip.x1; box[1] = clip.y1; box[2] = clip.x2; box[3] = clip.y2;
    State state = {.m={unit,0,0,unit,0,0}, .clip=clip, .width=1};
    return run(doc,page,resources,state,0);
}

int cad_pdf_read(const char *path, size_t page, double box[4], Line **lines, char error[ERROR_LEN]) {
    *lines = NULL;
    error[0] = 0;
    Document doc = {.error=error};
    pdfio_file_t *pdf = pdfioFileOpen(path,NULL,NULL,report_error,&doc);
    bool ok = pdf && load(&doc,pdf,page,box);
    if (pdf && !pdfioFileClose(pdf)) ok = false;
    if (!ok || error[0]) {
        fail(&doc,"Invalid or unreadable PDF");
        free(doc.lines);
        return -1;
    }
    *lines = doc.lines;
    return (int)doc.size;
}

void cad_pdf_free(Line *lines) {
    free(lines);
}
