#!/usr/bin/env python3
"""Run unit, synthetic, and adversarial MUST_ABSTAIN checks across isolated Python modes."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def _has_vector_deps() -> bool:
    return all(importlib.util.find_spec(m) is not None for m in ("numpy", "PIL", "pymupdf"))


def fingerprint() -> str:
    from blueprint_engine.verifier import audit_dual_quote_checkers
    from cad_takeoff import ABSTAIN, extract
    from cad_takeoff.benchmark import compare
    from cad_takeoff.synthetic import generate

    audit = audit_dual_quote_checkers()
    if audit["checker_a_findings"] or audit["checker_b_findings"] or not audit["alpha_distinct"]:
        raise RuntimeError(f"dual quote checker audit failed: {audit}")

    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "drawing.pdf"
        for seed, fault in [(701, None), (702, "closure"), (703, None)]:
            key = generate(path, seed, fault=fault, dense=seed == 701)
            result = extract(path)
            if fault:
                if result["status"] != ABSTAIN or "takeoff" in result:
                    raise RuntimeError("unsafe corrupt-sheet response")
            elif compare(key, result):
                raise RuntimeError("synthetic replay changed")
            data = json.dumps(result, sort_keys=True, default=str, allow_nan=False)
            digest.update(data.encode("ascii"))
    return digest.hexdigest()


def main() -> int:
    loader = unittest.defaultTestLoader
    suite = loader.discover(str(ROOT / "tests"), pattern="test_*.py")
    if _has_vector_deps():
        suite.addTests(loader.discover(str(ROOT / "tests"), pattern="integration_*.py"))
        mode_tag = "full(stdlib+native+vector)"
    else:
        mode_tag = "core(stdlib+native)"

    if not suite.countTestCases():
        raise RuntimeError("no tests discovered")
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful() or result.skipped:
        return 1
    print(f"suite={mode_tag} tests={result.testsRun} worker_sha256={fingerprint()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
