#!/usr/bin/env bash
set -euo pipefail

# Deterministic verification driver for engine/ambiguity_kantorovich.
# Runs:
#   1. Zero-bare-assert AST check across python/ and tests/
#   2. Independent C11 __int128 builds (-O2 and ASan/UBSan) + selftests
#   3. 5-way Python/C11 parity & unit suite (-I -B, -I -O -B, -I -B -W error x C11 -O2 / ASan)
#   4. 20/20 strict source-mutation suite across all 3 Python execution modes
#   5. Deterministic N=2,000 adversarial benchmark & verdict SHA-256 check
#   6. SHA256SUMS integrity verification (when --verify-sums or default)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_BASE="${RUNNER_TEMP:-/var/tmp}"
BUILD_DIR="$(mktemp -d "${BUILD_BASE}/ek_build_XXXXXX")"
trap 'rm -rf "$BUILD_DIR"' EXIT

export PYTHONDONTWRITEBYTECODE=1
export CUDA_VISIBLE_DEVICES=""

WITH_BENCH=0
SKIP_SUMS=0
for arg in "$@"; do
  case "$arg" in
    --with-bench) WITH_BENCH=1 ;;
    --skip-sums)  SKIP_SUMS=1 ;;
    *) echo "Unknown argument: $arg" >&2; exit 2 ;;
  esac
done

echo "[1/6] Checking zero bare assert statements via Python AST..."
python3 -I -B - "$SCRIPT_DIR" << 'PY'
import ast, pathlib, sys
root = pathlib.Path(sys.argv[1])
found = []
for sub in ("python", "tests"):
    for p in sorted((root / sub).rglob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                found.append(f"{p.relative_to(root)}:{node.lineno}")
if found:
    raise SystemExit("Bare assert statements found: " + ", ".join(found))
print("AST_ZERO_BARE_ASSERT_PASS")
PY

echo "[2/6] Building independent C11 __int128 engine (-O2 and ASan/UBSan)..."
C_DIR="$SCRIPT_DIR/c"
C11_O2="$BUILD_DIR/ek_c11_o2"
C11_ASAN="$BUILD_DIR/ek_c11_asan"

gcc -std=c11 -O2 -Wall -Wextra -Werror -Wpedantic \
  -I"$C_DIR" "$C_DIR/exact_takeoff.c" "$C_DIR/c11_driver.c" -o "$C11_O2"
gcc -std=c11 -O1 -g -fsanitize=address,undefined -Wall -Wextra -Werror -Wpedantic \
  -I"$C_DIR" "$C_DIR/exact_takeoff.c" "$C_DIR/c11_driver.c" -o "$C11_ASAN"

"$C11_O2" --selftest
"$C11_ASAN" --selftest

echo "[3/6] Running 5-way Python/C11 parity & unit suite (3 Python modes x 2 C11 builds)..."
EXPECTED_PARITY_SHA="$(python3 -I -B - "$SCRIPT_DIR/results/parity_digest.json" << 'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    print(json.load(fh)["stream_sha256"])
PY
)"
for pyflags in "-I -B" "-I -O -B" "-I -B -W error"; do
  for binpath in "$C11_O2" "$C11_ASAN"; do
    out="$(PYTHONPATH="$SCRIPT_DIR" python3 $pyflags "$SCRIPT_DIR/tests/test_parity_and_unit.py" --c11-bin "$binpath")"
    echo "  [$pyflags | $(basename "$binpath")] $out"
    if [[ "$out" != *"sha256=${EXPECTED_PARITY_SHA}"* ]]; then
      echo "Parity SHA-256 mismatch! Expected $EXPECTED_PARITY_SHA" >&2
      exit 1
    fi
  done
done

echo "[4/6] Running 20-mutation suite across all 3 Python execution modes..."
for pyflags in "-I -B" "-I -O -B" "-I -B -W error"; do
  out="$(PYTHONPATH="$SCRIPT_DIR" python3 $pyflags "$SCRIPT_DIR/tests/test_mutations.py")"
  echo "  [$pyflags] $out"
done

echo "[5/6] Running deterministic N=2,000 adversarial benchmark..."
BENCH_JSON="$BUILD_DIR/bench_summary.json"
PARITY_JSON="$BUILD_DIR/parity_digest.json"
BENCH_ARGS=(--c11-bin "$C11_O2" --out-summary "$BENCH_JSON" --out-parity "$PARITY_JSON")
if [[ "$WITH_BENCH" -eq 1 ]]; then
  BENCH_ARGS+=(--c11-bench-n 20000)
else
  BENCH_ARGS+=(--c11-bench-n 2000)
fi
PYTHONPATH="$SCRIPT_DIR" python3 -I -B "$SCRIPT_DIR/python/run_benchmark.py" "${BENCH_ARGS[@]}"
python3 -I -B - "$SCRIPT_DIR/results/benchmark_summary.json" "$BENCH_JSON" "$SCRIPT_DIR/results/parity_digest.json" "$PARITY_JSON" "$WITH_BENCH" << 'PY'
import json, sys

ref = json.load(open(sys.argv[1], encoding="utf-8"))
cur = json.load(open(sys.argv[2], encoding="utf-8"))
ref_parity = json.load(open(sys.argv[3], encoding="utf-8"))
cur_parity = json.load(open(sys.argv[4], encoding="utf-8"))
with_bench = int(sys.argv[5])

if ref_parity != cur_parity:
    raise SystemExit(f"Parity digest mismatch: {cur_parity!r} != {ref_parity!r}")

def strip_timing(doc: dict, include_c11: bool) -> dict:
    out = {
        k: v for k, v in doc.items()
        if k not in ("exact_engine", "c11_throughput_bench")
    }
    out["exact_engine"] = {
        k: v for k, v in doc["exact_engine"].items()
        if k not in ("python_elapsed_s", "python_blueprints_per_sec")
    }
    if include_c11 and doc.get("c11_throughput_bench") is not None:
        out["c11_throughput_bench"] = {
            k: v for k, v in doc["c11_throughput_bench"].items()
            if k not in ("elapsed_s", "synthetic_fixture_blueprints_per_sec")
        }
    return out

ref_det = strip_timing(ref, bool(with_bench))
cur_det = strip_timing(cur, bool(with_bench))
if ref_det != cur_det:
    raise SystemExit(f"Full deterministic benchmark mismatch:\nCUR={cur_det!r}\nREF={ref_det!r}")
if cur["exact_engine"]["silent_wrong_quotes"] != 0:
    raise SystemExit(f"Nonzero silent wrong quotes: {cur['exact_engine']['silent_wrong_quotes']}")
if cur["exact_engine"]["recall_pct"] != 100.0 or cur["exact_engine"]["precision_pct"] != 100.0:
    raise SystemExit("Precision/recall dropped below 100.0%")
print(
    f"BENCHMARK_DETERMINISM_PASS: exact_silent_wrong=0/{cur['total_blueprints']} "
    f"vs b64={cur['naive_binary64_baseline']['total_silent_wrong_quotes']}/{cur['total_blueprints']} "
    f"verdict_sha256={cur['verdict_stream_sha256'][:16]}... parity_cases={cur_parity['total_parity_cases']}"
)
PY

if [[ "$SKIP_SUMS" -eq 0 ]]; then
  if [[ ! -f "$SCRIPT_DIR/SHA256SUMS" ]]; then
    echo "Missing SHA256SUMS! Pass --skip-sums only when bootstrapping." >&2
    exit 1
  fi
  echo "[6/6] Verifying SHA256SUMS..."
  (cd "$SCRIPT_DIR" && sha256sum -c SHA256SUMS)
else
  echo "[6/6] Skipping SHA256SUMS check (--skip-sums)."
fi

echo "ALL_CHECKS_PASSED"
