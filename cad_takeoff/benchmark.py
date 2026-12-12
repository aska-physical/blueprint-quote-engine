"""Reproducible whole-page scoring and timing on standalone synthetic PDFs."""

import hashlib
import math
import platform
import statistics
import tempfile
import time
from collections import Counter
from pathlib import Path

from .engine import ABSTAIN, extract
from .synthetic import FAULTS, generate


def compare(truth, result):
    if result["status"] != "ACCEPTED":
        return [result["review"][0]["reason"]]
    model = result["takeoff"]
    errors = [k for k in ("doors", "windows", "wall_length") if model[k] != truth[k]]
    if result["scale"] != truth["scale"]:
        errors.append("scale")
    rooms = sorted((r["area"], r["perimeter"]) for r in model["rooms"])
    if rooms != truth["rooms"] or model["area"] != sum(a for a, _ in truth["rooms"]):
        errors.append("rooms")
    for key in ("x", "y"):
        values = [d["inches"] for d in result["dimensions"][key]]
        if values != [sum(truth[key]), *truth[key]]:
            errors.append("dimensions." + key)
    return errors


def timing(samples):
    ordered = sorted(samples)
    return {
        k: round(v, 3)
        for k, v in dict(
            mean=statistics.mean(samples),
            p50=statistics.median(samples),
            p95=ordered[math.ceil(0.95 * len(samples)) - 1],
            max=ordered[-1],
        ).items()
    }


def _batch(folder, start, n, dense, reject):
    wall, cpu, bad = [], [], []
    totals = Counter()
    reasons = Counter()
    corpus = hashlib.sha256()
    ranges = {k: [] for k in ("primitives", "drawings", "clusters")}
    for i in range(n):
        seed = start + i
        path = folder / "plan.pdf"
        fault = FAULTS[i % len(FAULTS)] if reject else None
        truth = generate(path, seed=seed, dense=dense, fault=fault)
        if truth["primitives"] < 10000:
            raise ValueError("insufficient geometric clutter")
        corpus.update(hashlib.sha256(path.read_bytes()).digest())
        for k in ranges:
            ranges[k].append(truth[k])
        totals["text_strokes"] += truth["strokes"]
        totals["clusters"] += truth["clusters"]
        c0 = time.process_time_ns()
        t0 = time.perf_counter_ns()
        result = extract(path)
        wall.append((time.perf_counter_ns() - t0) / 1e6)
        cpu.append((time.process_time_ns() - c0) / 1e6)
        if reject:
            review = result.get("review", [{}])[0]
            ok = (
                result["status"] == ABSTAIN
                and "takeoff" not in result
                and review.get("bbox")
                and len(review["bbox"]) == 4
            )
            reasons[review.get("reason", "MISSED")] += 1
            errors = [] if ok else [fault]
        else:
            errors = compare(truth, result)
            totals["dimensions"] += len(truth["x"]) + len(truth["y"]) + 2
            totals["rooms"] += len(truth["rooms"])
            totals["openings"] += truth["doors"] + truth["windows"]
        if errors:
            bad.append({"seed": seed, "fault": fault, "errors": errors})
            totals["silent"] += int(result["status"] == "ACCEPTED")
    return dict(
        start=start,
        pages=n,
        dense=dense,
        corrupt=reject,
        failed=bad,
        correct=n - len(bad),
        silent=totals["silent"],
        percent=100 * (n - len(bad)) / n,
        wall_ms=timing(wall),
        cpu_ms=timing(cpu),
        under_200_ms=sum(t < 200 for t in wall),
        mean_speedup_vs_22100_ms=round(22100 / statistics.mean(wall), 2),
        ranges={k: [min(v), max(v)] for k, v in ranges.items()},
        strokes_per_cluster=round(totals["text_strokes"] / totals["clusters"], 2),
        counts=dict(totals),
        review_reasons=dict(reasons),
        corpus_sha256=corpus.hexdigest(),
    )


def benchmark(start=10000, clean=200, dense=64, repeats=2):
    if min(clean, dense, repeats) <= 0:
        raise ValueError("need positive batch sizes")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        # One disjoint warmup loads the native libraries. No repeated page timing.
        generate(folder / "warm.pdf", seed=start - 1)
        extract(folder / "warm.pdf")
        batches = [
            _batch(folder, start, clean, False, False),
            _batch(folder, start + clean, dense, True, False),
            _batch(folder, start + clean + dense, repeats * len(FAULTS), False, True),
            _batch(
                folder,
                start + clean + dense + repeats * len(FAULTS),
                len(FAULTS),
                True,
                True,
            ),
        ]
    passed = all(
        b["silent"] == 0 and b["percent"] >= (100 if b["corrupt"] else 99.5)
        for b in batches
    )
    return dict(
        python=platform.python_version(),
        machine=platform.machine(),
        batches=batches,
        accuracy_gate=passed,
        mean_latency_gate=all(b["wall_ms"]["mean"] < 200 for b in batches),
        every_page_under_200=all(b["under_200_ms"] == b["pages"] for b in batches),
    )
