"""Synthetic purchase gates with independent closed-form oracles and full truss timings."""

from collections import Counter
from fractions import Fraction as Q
from math import ceil, floor
from time import perf_counter_ns

from .maxwell import verify_truss, warren_truss
from .purchase import Blueprint, Cutting, certify_purchase


def _cases():
    """Yield specifications and feasible worlds attaining every possible bill.

    The probes follow from each construction. Only the scorer sees them.
    The detector receives the continuous specification alone.
    """
    for i in range(250):
        s, e = 36 + i % 49, Q(1, 2 ** (i % 80 + 1))
        a, b = (2 + i // 49) * s, 3 * s
        rates = {"posts": i % 101, "lf": 100}

        # Compensating errors. Both endpoints add one post. Only the interior
        # point (a, b) has both measurements exactly at a spacing multiple.
        spec = Blueprint(
            runs=((a - e, a + 2 * e), (b - 2 * e, b + e)),
            chains=((0, 2, a + b, a + b),), spacing=s, rates=rates,
        )
        yield "compensating", spec, (((a, b), 0), ((a - e, b + e), 0))

        # The first interval crosses a, but the subtotal forces both runs
        # below their multiples. The overall chain fixes the footage while
        # the other two to six runs can move within their spacing bands.
        tail = tuple(j * s + s // 2 for j in range(1, 3 + i % 5))
        subtotal = a + b - 3 * e / 2
        total = subtotal + sum(tail)
        runs = ((a - e, a + e), (b - e, b - e / 2), *((x - e, x + e) for x in tail))
        spec = Blueprint(
            runs=runs, spacing=s, rates=rates,
            chains=((0, 2, subtotal, subtotal), (0, len(runs), total, total)),
        )
        yield "constrained", spec, (((a - e, b - e / 2, *tail), 0), ((a - e / 2, b - e, *tail), 0))

    for i in range(100):
        s, e = 24 + i, Q(1, 2 ** (i % 80 + 1))
        spec = Blueprint(runs=((s - e, s),), spacing=s, rates={"posts": 10}, complete=False)
        yield "missing_scope", spec, ()

        # Single-run monotone thresholds. SKU swaps cost the same.
        lo, hi = s - e, s + e if i % 2 else s
        if i % 4 < 2:
            spec = Blueprint(
                runs=((lo, hi),), rates={"short": 5, "long": 5},
                tiers=((s, "short"), (2 * s, "long")),
            )
            yield "tier", spec, (((lo,), 0), ((hi,), 0))
        else:
            spec = Blueprint(runs=((lo, hi),), rates={"stock": 11}, stock_length=s)
            yield "stock", spec, (((lo,), 0), ((hi,), 0))

        # At an odd rate, a half foot lands exactly on a half cent.
        rate = 2 * i + 1
        edge = 12 * s + 6
        lo, hi = edge - e / rate, edge if i % 2 else edge - e / (2 * rate)
        spec = Blueprint(runs=((lo, hi),), rates={"lf": rate})
        yield "rounding", spec, (((lo,), 0), ((hi,), 0))

        # Two kits require two short parts in the short bar and two long
        # parts in the long bar. Positive kerf precludes both exact fills.
        parts = (s, s + 1)
        k = 0 if i % 2 else e
        spec = Blueprint(
            runs=((s, s), (s + 1, s + 1)), rates={"kits": 17}, kerf=(k, 2 * e),
            cutting=Cutting(stocks=((2 * s, 1), (2 * s + 2, 1))),
        )
        yield "kerf", spec, ((parts, k), (parts, 2 * e))

        # Four cuts total exactly two bars. Pairing them without slack
        # requires t=-2e or 3e. The midpoint and both endpoints miss both.
        # One pair fits everywhere, so the only alternative is three bars.
        d = 4 * e if i % 2 else e
        total, c, f = 2 * s + e, s + 2 * e, s - 3 * e
        spec = Blueprint(
            runs=((s - d, s + d), (s + e - d, s + e + d), (c, c), (f, f)),
            chains=((0, 2, total, total),), rates={"bars": 29}, cutting=Cutting(bar=2 * s),
        )
        t = -2 * e if i % 2 else d
        yield "cut_length", spec, (((s, s + e, c, f), 0), ((s + t, s + e - t, c, f), 0))


def _bill(spec, lengths, kerf):
    """Check a world and price it independently for the families above."""
    if (
        len(lengths) != len(spec.runs)
        or any(type(x) not in (int, Q) for x in (*lengths, kerf))
        or not spec.kerf[0] <= kerf <= spec.kerf[1]
        or any(not lo <= x <= hi for x, (lo, hi) in zip(lengths, spec.runs))
        or any(not lo <= sum(lengths[i:j]) <= hi for i, j, lo, hi in spec.chains)
    ):
        raise ValueError("world outside the feasible set")
    bom = {}
    if spec.spacing:
        bom["posts"] = sum(1 + ceil(Q(x, spec.spacing)) for x in lengths)
    if spec.stock_length:
        bom["stock"] = ceil(Q(lengths[0], spec.stock_length))
    if spec.tiers:
        sku = next(code for limit, code in spec.tiers if lengths[0] <= limit)
        bom[sku] = 1
    if spec.cutting:
        if spec.cutting.bar:
            # Each piece exceeds one third of a bar. Matching the shortest
            # with the longest gives the smallest possible maximum pair sum.
            a, b, c, d = sorted(lengths)
            bom["bars"] = 2 if max(a + d, b + c) <= spec.cutting.bar else 3
        else:
            bom["kits"] = 2 if kerf == 0 else 1
    cents = Q(sum(lengths), 12) * spec.rates.get("lf", 0)
    cents += sum(n * spec.rates[sku] for sku, n in bom.items())
    return bom, floor(cents + Q(1, 2))


def _valid_order(spec, order, expected):
    if order is None or type(order.total_cents) is not int:
        return False
    if any(type(value) is not int for value in order.bom.values()):
        return False
    bill = order.bom, order.total_cents
    try:
        return bill in expected and bill == _bill(spec, order.lengths, order.kerf)
    except ValueError:
        return False


def _truss_times():
    samples = []
    for seed in range(1000):
        points, edges, loads = warren_truss(seed)
        start = perf_counter_ns()
        result = verify_truss(points, edges, loads=loads)
        samples.append(perf_counter_ns() - start)
        if result.mechanisms or result.self_stresses or not any(result.stresses):
            raise RuntimeError(f"unexpected truss result for seed {seed}")
    samples.sort()
    median = Q(samples[499] + samples[500], 2)
    p95 = samples[949]  # nearest rank
    # Latency depends on the machine that ran it. Record it for that
    # machine and keep it out of the deterministic pass gate below.
    return {
        "trusses": len(samples),
        "median_ms": float(median / 1_000_000),
        "p95_ms": p95 / 1_000_000,
    }


def run_benchmark():
    """Count one manual touch per held case. No reviewer times are inferred."""
    failures = []
    families = Counter()
    invariant = ambiguous = released = false_releases = witnessed = 0
    for case, (family, spec, probes) in enumerate(_cases()):
        families[family] += 1
        bills = [_bill(spec, *world) for world in probes]
        stable = bool(bills) and bills[0] == bills[1]
        invariant += stable
        ambiguous += bool(bills) and not stable
        result = certify_purchase(spec)
        if result.verdict == "RELEASE":
            ok = stable and _valid_order(spec, result.order, bills)
            released += ok
            false_releases += not ok
        elif result.order is not None:
            ok = False
            false_releases += 1
        elif stable or not bills:
            ok = result.verdict == "HOLD_UNKNOWN"
        else:
            pair = result.witness
            ok = (
                result.verdict == "HOLD_AMBIGUOUS" and pair is not None and len(pair) == 2
                and all(_valid_order(spec, order, bills) for order in pair)
                and (pair[0].bom, pair[0].total_cents) != (pair[1].bom, pair[1].total_cents)
                and result.delta_cost_cents == pair[1].total_cents - pair[0].total_cents
            )
            witnessed += ok
        if not ok:
            failures.append({"case": case, "family": family, "verdict": result.verdict})

    total = sum(families.values())
    corpus_ok = (
        total == 1000 and invariant == ambiguous == 450
        and families["missing_scope"] == 100 and families["compensating"] == 250
    )
    latency = _truss_times()
    return {
        "cases": total,
        "families": dict(families),
        "corpus_ok": corpus_ok,
        "invariant_cases": invariant,
        "ambiguous_cases": ambiguous,
        "missing_scope_cases": families["missing_scope"],
        "invariant_auto_releases": released,
        "invariant_coverage_percent": 100 * released / invariant if invariant else None,
        "verified_witnesses": witnessed,
        "false_releases": false_releases,
        "manual_touches_before": total,
        "manual_touches_after": total - released,
        "touch_reduction_percent": 100 * released / total if total else None,
        "maxwell": latency,
        "failures": failures,
        "passed": (
            corpus_ok and not failures and not false_releases and witnessed == ambiguous
            and 5 * released >= 4 * invariant and 10 * released >= 3 * total
        ),
    }
