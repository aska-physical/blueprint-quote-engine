/* Exact stock pricing. All rational units have been cleared by the caller. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

#include "planar_l1.h"

/* Portable two-limb profits allow wide simplex duals under strict C11. */
typedef struct { uint64_t lo, hi; } StockValue;
typedef struct {
    uint64_t weight;
    StockValue value;
    uint64_t mask[2];
} StockState;

static inline bool stock_less(StockValue a, StockValue b)
{
    return a.hi == b.hi ? a.lo < b.lo : a.hi < b.hi;
}

static inline StockValue stock_add(StockValue a, StockValue b)
{
    uint64_t lo = a.lo + b.lo;
    return (StockValue){lo, a.hi + b.hi + (lo < a.lo)};
}

/* Pair the compressed main list with a small independent block. A
   cursor per row suffices for the sorted merge. The final streams use
   up to four rows, ordered by the second weight. */
typedef struct {
    const StockState *a, *b;
    size_t na, nb, cursor[4];
} StockStream;

static inline bool stock_next(StockStream *s, bool reverse, StockState *out)
{
    size_t row = s->nb, index = 0;
    uint64_t best = 0;
    for (size_t j = 0; j < s->nb; ++j) {
        size_t i = s->cursor[j];
        if (i == s->na)
            continue;
        if (reverse)
            i = s->na - 1 - i;
        uint64_t weight = s->a[i].weight + s->b[j].weight;
        if (row == s->nb || (reverse ? weight > best : weight < best)) {
            best = weight;
            row = j;
            index = i;
        }
    }
    if (row == s->nb)
        return false;
    const StockState *a = &s->a[index], *b = &s->b[row];
    *out = (StockState){best, stock_add(a->value, b->value),
                        {a->mask[0] | b->mask[0], a->mask[1] | b->mask[1]}};
    ++s->cursor[row];
    return true;
}

/* Compact equal weights and discard dominated states at each shift.
   A heavier prefix with no greater profit cannot improve any suffix,
   since the remaining bundles have disjoint domains. */
static size_t stock_block(uint64_t room, const uint64_t *items, size_t n,
                          size_t bit, StockState **list, StockState **scratch,
                          size_t limit)
{
    size_t size = 1;
    (*list)[0] = (StockState){0};
    for (size_t k = 0; k < n; ++k, ++bit) {
        const uint64_t w = items[3*k];
        const StockValue v = {items[3*k + 1], items[3*k + 2]};
        const StockState *src = *list;
        StockState *dst = *scratch;
        /* Merge the unshifted row and its translate once, retaining
           the better of coincident weights before Pareto pruning. */
        size_t m = 0, i = 0, j = 0;
        while (i < size || j < size) {
            uint64_t bare = i < size ? src[i].weight : UINT64_MAX;
            uint64_t shifted = j < size ? src[j].weight + w : UINT64_MAX;
            if (bare > room && shifted > room)
                break;
            StockState state;
            if (bare < shifted) {
                state = src[i];
            } else {
                state = src[j];
                state.weight = shifted;
                state.value = stock_add(state.value, v);
                state.mask[bit / 64] |= UINT64_C(1) << (bit % 64);
                if (bare == shifted && !stock_less(src[i].value, state.value))
                    state = src[i];
            }
            i += bare <= shifted;
            j += shifted <= bare;
            if (m && !stock_less(dst[m-1].value, state.value))
                continue;
            if (m == limit)
                return 0;
            dst[m++] = state;
        }
        *scratch = *list;
        *list = dst;
        size = m;
    }
    return size;
}

/* Triples are (weight, profit_lo, profit_hi). Answer words are the two
   profit limbs followed by two witness limbs per half. Return 1 on a
   resource limit and -1 for an invalid or unrepresentable input. */
int stock_price_blocks(uint64_t room, const size_t *blocks, const uint64_t *items,
                       uint64_t *answer)
{
    if (room > UINT64_MAX / 2 || !blocks || !items || !answer)
        return -1;
    size_t n = 0;
    for (size_t i = 0; i < 4; i += 2) {
        if (blocks[i+1] > 2 || blocks[i] > 128 - blocks[i+1])
            return -1;
        n += blocks[i] + blocks[i+1];
    }
    StockValue total = {0};
    for (size_t i = 0; i < n; ++i) {
        if (!items[3*i] || items[3*i] > room)
            return -1;
        StockValue v = {items[3*i + 1], items[3*i + 2]};
        StockValue sum = stock_add(total, v);
        if (stock_less(sum, total))
            return -1;
        total = sum;
    }

    /* Two frontiers and one alternating scratch buffer, 24 MiB total. */
    size_t limit = (24u << 20) / (3 * sizeof(StockState));
    if (room < limit)
        limit = (size_t)room + 1;
    size_t width = blocks[0] > blocks[2] ? blocks[0] : blocks[2];
    if (width < 20 && ((size_t)1 << width) < limit)
        limit = (size_t)1 << width;
    StockState *arena = malloc(3 * limit * sizeof(*arena));
    if (!arena)
        return 1;
    StockState *scratch = arena + 2 * limit, tails[2][8];
    StockStream pair[2];
    for (size_t i = 0; i < 2; ++i) {
        StockState *a = arena + i * limit, *b = tails[i], *tmp = b + 4;
        size_t large = blocks[2*i], small = blocks[2*i+1];
        size_t na = stock_block(room, items, large, 0, &a, &scratch, limit);
        items += 3 * large;
        size_t nb = stock_block(room, items, small, large, &b, &tmp, 4);
        items += 3 * small;
        if (!na || !nb) {
            free(arena);
            return 1;
        }
        pair[i] = (StockStream){a, b, na, nb, {0}};
    }

    /* Left weights decrease, so the feasible prefix of the ascending
       right pair-sum stream only grows. Keep its best profit and witness. */
    StockState l = {0}, r = {0}, best_r = {0};
    StockValue best = {0};
    bool more = stock_next(&pair[1], false, &r);
    for (size_t i = 0; i < 6; ++i)
        answer[i] = 0;
    while (stock_next(&pair[0], true, &l)) {
        if (l.weight > room)
            continue;
        while (more && r.weight <= room - l.weight) {
            if (stock_less(best_r.value, r.value))
                best_r = r;
            more = stock_next(&pair[1], false, &r);
        }
        StockValue v = stock_add(l.value, best_r.value);
        if (stock_less(best, v)) {
            best = v;
            answer[2] = l.mask[0];
            answer[3] = l.mask[1];
            answer[4] = best_r.mask[0];
            answer[5] = best_r.mask[1];
        }
    }
    answer[0] = best.lo;
    answer[1] = best.hi;
    free(arena);
    return 0;
}
