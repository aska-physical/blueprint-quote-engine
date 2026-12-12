#!/usr/bin/env python3
"""JSON CLI for CAD vector takeoff, rate-card validation, and dual-checked quote generation."""
from __future__ import annotations

import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from blueprint_engine.quote_engine import compute_verified_quote  # noqa: E402
from blueprint_engine.rate_card import load_rate_card  # noqa: E402
from cad_takeoff import extract  # noqa: E402


def _rational(value):
    if isinstance(value, Fraction):
        return str(value)
    raise TypeError(f"unexpected value in output: {type(value).__name__}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")

    read = commands.add_parser("extract", help="read a zero-based page, exit 2 on review")
    read.add_argument("path", type=Path)
    read.add_argument("--page", type=int, default=0)
    read.add_argument("--wall-weight", type=float, default=0.62, help="minimum wall stroke width in points")

    from cad_takeoff.synthetic import FAULTS, SCALES, generate

    make = commands.add_parser("generate", help="write a synthetic PDF and print its answer key")
    make.add_argument("path", type=Path)
    make.add_argument("--seed", type=int, default=0)
    make.add_argument("--scale", type=int, choices=SCALES)
    make.add_argument("--dense", action="store_true")
    make.add_argument("--fault", choices=FAULTS)

    bench = commands.add_parser("benchmark", help="score and time full-page extraction")
    bench.add_argument("--start", type=int, default=10000)
    bench.add_argument("--clean", type=int, default=200)
    bench.add_argument("--dense", type=int, default=64, metavar="COUNT")
    bench.add_argument("--repeats", type=int, default=2)
    commands.add_parser("purchase-benchmark", help="check synthetic orders and time loaded trusses")

    commands.add_parser("routing-stock-benchmark", help="score synthetic routing and large cutting orders")

    val = commands.add_parser("validate-rate-card", help="validate a local JSON or CSV rate card")
    val.add_argument("rate_card", type=Path)

    qdemo = commands.add_parser("quote-sample", help="run a dual-checked quote against a rate card")
    qdemo.add_argument("--rate-card", type=Path, required=True)
    qdemo.add_argument("--item", action="append", required=True, help="CODE=QTY (exact rational or decimal)")

    args = parser.parse_args()
    code = 0
    if args.action == "extract":
        result = extract(args.path, args.page, wall_weight=args.wall_weight)
        if result["status"] != "ACCEPTED":
            code = 2
    elif args.action == "generate":
        result = generate(args.path, args.seed, args.scale, args.fault, args.dense)
    elif args.action == "benchmark":
        from cad_takeoff.benchmark import benchmark

        result = benchmark(args.start, args.clean, args.dense, args.repeats)
        if not (result["accuracy_gate"] and result["mean_latency_gate"]):
            code = 1
    elif args.action == "purchase-benchmark":
        from blueprint_engine.purchase_benchmark import run_benchmark

        result = run_benchmark()
        code = 0 if result["passed"] else 1
    elif args.action == "routing-stock-benchmark":
        from blueprint_engine.routing_stock_benchmark import run_benchmark

        result = run_benchmark()
        code = 0 if result["passed"] else 1
    elif args.action == "validate-rate-card":
        rc = load_rate_card(args.rate_card)
        result = {
            "status": "VALID_RATE_CARD",
            "source": rc.source,
            "currency": rc.currency,
            "tax_rate": rc.tax_rate,
            "overhead_rate": rc.overhead_rate,
            "profit_rate": rc.profit_rate,
            "item_count": len(rc.items),
            "codes": sorted(rc.items.keys()),
        }
    else:
        rc = load_rate_card(args.rate_card)
        lines = []
        for spec in args.item:
            if "=" not in spec:
                raise SystemExit(f"expected CODE=QTY, got {spec!r}")
            item_code, qty_str = spec.split("=", 1)
            lines.append({"code": item_code.strip(), "qty_q": Fraction(qty_str.strip())})
        result = compute_verified_quote(lines, rc)
        if not str(result.get("quote_status", "")).startswith("VERIFIED_"):
            code = 2

    print(json.dumps(result, default=_rational, sort_keys=True, indent=2, allow_nan=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
