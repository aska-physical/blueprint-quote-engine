/* Exact, fixed-point evaluation of the finite column cuts.
 * Vertices enter in descending threshold order. A switch at a tip
 * connects its endpoints as soon as BOTH are active: along each
 * ascending branch the threshold can only increase. Thus one sweep of
 * the original incidence graph suffices, including zero-length branches.
 */
#ifndef BLUEPRINT_PLANAR_L1_H
#define BLUEPRINT_PLANAR_L1_H

#include <stdint.h>
#include <stdlib.h>

static int pl_root(int *component, int i)
{
    while (component[i] != i) {
        component[i] = component[component[i]];
        i = component[i];
    }
    return i;
}

/* Append one refined chart to the symmetric matrix. The membership
 * lists partition the active vertices. Each unordered pair is visited
 * once, at the level where its two components coalesce. Parent links
 * retain the actual nested cuts for independent replay. */
int pl_sweep(int n, int m, const int *offset, const int *neighbor,
             const int *order, const int64_t *level, int *parent,
             int64_t *distance)
{
    if (n <= 0 || n > 4096 || m < 0 || offset[0] || offset[n] != m)
        return 0;
    int *component = malloc(3u * (size_t)n * sizeof(int));
    if (!component)
        return 0;
    int *next = component + n, *tail = next + n;
    for (int i = 0; i < n; ++i) {
        component[i] = -1;
        next[i] = -1;
        tail[i] = i;
        parent[i] = -1;
    }
    int ok = 0;
    for (int k = 0; k < n; ++k) {
        int i = order[k];
        if (i < 0 || i >= n || component[i] != -1 ||
            offset[i] < 0 || offset[i] > offset[i+1] || offset[i+1] > m ||
            level[i] < 0 || level[i] > INT64_MAX / 2 ||
            (k && level[i] > level[order[k-1]]))
            goto done;
        component[i] = i;
        for (int e = offset[i]; e < offset[i+1]; ++e) {
            int v = neighbor[e];
            if (v < 0 || v >= n)
                goto done;
            if (component[v] == -1)
                continue;
            int j = pl_root(component, v);
            if (j == i)
                continue;
            for (int a = i; a != -1; a = next[a]) {
                for (int b = j; b != -1; b = next[b]) {
                    int64_t delta = (level[a] - level[i]) + (level[b] - level[i]);
                    int64_t old = distance[a*n+b];
                    if (old > INT64_MAX - delta)
                        goto done;
                    distance[a*n+b] = distance[b*n+a] = old + delta;
                }
            }
            parent[j] = component[j] = i;
            next[tail[i]] = j;
            tail[i] = tail[j];
        }
    }
    ok = 1;
done:
    free(component);
    return ok;
}

/* An unrefined signed pair integrates to max(|dh|, |kappa dP|).
 * This also evaluates a single scalar coordinate when p == height. */
int pl_chart(int n, const int64_t *height, const int64_t *p, int64_t *distance)
{
    if (n <= 0 || n > 4096)
        return 0;
    for (int i = 0; i < n; ++i) {
        if (height[i] < 0 || p[i] < 0)
            return 0;
        for (int j = 0; j < i; ++j) {
            int64_t h = llabs(height[i] - height[j]), r = llabs(p[i] - p[j]);
            int64_t delta = h > r ? h : r;
            int64_t old = distance[i*n+j];
            if (old > INT64_MAX - delta)
                return 0;
            distance[i*n+j] = distance[j*n+i] = old + delta;
        }
    }
    return 1;
}
/* Integer squared Euclidean distance for the random-subset benchmark.
 * Domains are nonnegative. Check both the square and the running sum. */
int pl_squared(int n, const int64_t *field, int64_t *distance)
{
    if (n <= 0 || n > 4096)
        return 0;
    for (int i = 0; i < n; ++i) {
        if (field[i] < 0)
            return 0;
        for (int j = 0; j < i; ++j) {
            int64_t v = llabs(field[i] - field[j]);
            if (v > INT64_C(3037000499) || distance[i*n+j] > INT64_MAX - v*v)
                return 0;
            distance[i*n+j] += v*v;
            distance[j*n+i] = distance[i*n+j];
        }
    }
    return 1;
}
#endif
