# Blueprint Quote Engine

Construction quotes cannot absorb silent approximation. A single misread digit, an inverted scale, or floating-point rounding drift turns a clean takeoff into a losing bid. This repository is a local CAD vector extraction, exact-arithmetic verification, and rate-card pricing engine built around one hard rule: **zero silent errors**. When a sheet is scanned, unscaled, marked NTS, anisotropically distorted, or breaks a dimension chain, the engine refuses to emit a payable total and flags the exact failing region for an engineer.

## Architecture

The codebase separates geometry extraction, text recognition, exact verification, and pricing so that no single module can silently hide an error in another:

- **`cad_takeoff/`, `native/`, `formal/`** — A compiled C11 PDFio vector extractor paired with a Lean 4 formal checker (`formal/Check.lean` compiled into `build/check.so`). It verifies orthogonal wall chains, station coordinates, half-edge planar chambers, sparse-slab room flood fills, areas, and perimeters using unbounded exact integers.
- **`blueprint_engine/vector_extract.py`** — Cropbox-clipped PDF vector partitioner that prunes sub-point stipples and off-page model-space ghosts, locates 45° filled architectural tick marks, splits collinear `DIMTAD=1/0` dimension lines into exact tick-to-tick spans, pairs parallel overall-vs-subspan hierarchies, fuses broken stacked-fraction scales, and fails closed on scanned raster sheets.
- **`blueprint_engine/glyph_decoder.py` & `blueprint_engine/train_synth_char_cnn.py`** — Stroke-order- and seam-invariant `32×32` character rasterizer and pure-NumPy BLAS inference for `CharCNN32` (~53K parameters, 21 classes covering digits, stacked fractions, and clutter rejection). Text decoding never sees the span length or sheet scale, preserving strict independence between what the label says and what the vectors measure. Training uses procedural synthetic CAD strokes and open system fonts only; zero project files ever touch training.
- **`blueprint_engine/verifier.py`** — Exact `fractions.Fraction` scale checks, two-tier span checks, separate counts for literal and tolerance-based chain closure, planar loop verification, and two structurally distinct integer-cent quote checkers that must agree bit-for-bit.
- **`blueprint_engine/rate_card.py` & `blueprint_engine/quote_engine.py`** — Strict JSON and CSV rate-card validator (rejecting JSON float literals, negative rates, and unknown units) and exact-rational takeoff pricing with waste factors, minimum billable quantities, mobilization, overhead, profit, tax, and rounding.

## Local Data Boundary

No client drawings, filled historical quotes, spreadsheets, company names, project addresses, or proprietary unit-rate tables belong in git. `.gitignore` blocks PDFs, Excel workbooks, `private-data/`, `private-rates/`, and trained model weight binaries.

Keep project packages and live pricing strictly on local encrypted/restricted storage outside the repository (for example, `chmod 700` under a local `private-data/` directory) and pass paths explicitly at runtime:

```sh
export BLUEPRINT_RATE_CARD_PATH="/path/to/local/private-rates/rates.json"
python3 -I -B run.py validate-rate-card "$BLUEPRINT_RATE_CARD_PATH"
```

Synthetic example templates (`schemas/rate_card.example.json` and `schemas/rate_card.example.csv`) are included solely for schema reference and automated tests; they are marked `SYNTHETIC_EXAMPLE_DO_NOT_BID`.

## Build and Test

Linux prerequisites for the native C11 and Lean 4 core: Python 3.11+, GCC/C11, Make, `pkg-config`, PDFio, `libdeflate`, and Lean 4 (`lean` / `leanc`). Optional packages for full PDF vector extraction, glyph decoding, and synthetic trainer runs: `numpy`, `Pillow`, `pymupdf`, `tesseract` (for title-block strip fallback), and `torch` (for local `CharCNN32` training).

```sh
# Compile C11 modules and the Lean 4 verification bridge
make -B

# Run unit, synthetic, and adversarial MUST_ABSTAIN tests across all three isolated Python modes
make test-modes

# Check 1,000 synthetic purchasing decisions and time 1,000 loaded trusses
python3 -I -B run.py purchase-benchmark

# Validate the synthetic example rate card and run a dual-checked sample quote
python3 -I -B run.py validate-rate-card schemas/rate_card.example.json
python3 -I -B run.py quote-sample --rate-card schemas/rate_card.example.json \
  --item CONC_SLAB_M3=12 --item REBAR_DEFORMED_KG=450

# Clean compiled binaries and temporary build outputs
make clean
```

To train the synthetic `CharCNN32` weights locally (outputs land under gitignored `build/char_cnn/`):

```sh
python3 -I -B blueprint_engine/train_synth_char_cnn.py --mode gen --out-dir build/char_cnn
python3 -I -B blueprint_engine/train_synth_char_cnn.py --mode train --out-dir build/char_cnn
```

## Checking an order across tolerances

Two independent 144-inch guard runs need six posts at 72-inch spacing. Moving one inch from the second run to the first keeps the chain closed at 24 feet but adds a seventh post. A quarter inch is enough to do the same. The sheet verifier counts literal closure separately from a nonzero discrepancy accepted within a quarter inch.

```python
from fractions import Fraction
from blueprint_engine import Blueprint, Cutting, certify_purchase

e = Fraction(1, 4)
spec = Blueprint(
    runs=((144 - e, 144 + e),) * 2,
    chains=((0, 2, 288, 288),),
    spacing=72,
    rates={"lf": 100, "posts": 100},  # synthetic cents
)
result = certify_purchase(spec)
print(result.verdict, result.delta_cost_cents)  # HOLD_AMBIGUOUS 100
for world in result.witness:
    print(world.lengths, world.bom, world.total_cents)
```

Use integers or `Fraction` values. Each chain `(i, j, low, high)` bounds the sum of `runs[i:j]`, including both limits. Chains may overlap. Supply a complete set of bounds for one component and set `complete=False` when scope is unresolved. The detector does not infer tolerances from a drawing.

1. Exact elimination checks simultaneous feasibility and returns realizations with the shortest and longest totals. An empty intersection yields `HOLD_INFEASIBLE`.
2. The detector partitions the feasible set at spacing, stock, SKU, cutting-pattern and cent boundaries. It keeps strict inequalities separate from equality, so isolated interior optima count. `RELEASE` requires one discrete bill and one rounded total. `HOLD_AMBIGUOUS` returns two feasible worlds differing in the fewest input coordinates, counting kerf as one. Only a release has an `order`.

`spacing` counts posts at both ends of each run. `stock_length` buys whole lengths per run without sharing offcuts. `tiers` selects the first inclusive `(limit, sku)` for each run. Supply integer cents per enabled item. Optional `lf` bills the total length in inches by the foot, with half-up rounding on the subtotal. Missing rates, uncovered lengths and exhausted search budgets yield `HOLD_UNKNOWN`. The detector accepts up to 32 runs, 128 chains and 256 distinct decision boundaries. Projection, witness and cutting searches also have work limits.

For full rate cards, pass per-run `tolerance_in_q` and optional `chain_bounds_in_q` to `compute_linear_guard_takeoff`. With fixed post and bracket counts the priced total is monotone in level footage, so quoting both attainable extremes checks waste, minimums, markups, tax and rounding. Tolerance checks support independent level runs with fixed wall endpoints. Stairs and shared-corner deductions require review. Calls without intervals retain the point-quote behavior.

### Cutting stock

Use `Cutting(bar=length)` to minimize purchased bars, or `Cutting(stocks=((length, count), ...))` to maximize complete kits from inventory. The corresponding rate keys are `bars` and `kits`. Each run defines one part type. Optional `demand` gives multiplicities. A pattern of n pieces pays n−1 kerf gaps with no end trim. Use consistent units for all lengths and `kerf=(low, high)`.

```python
parts = (1500, 2100, 2900)  # millimetres
inventory = Cutting(stocks=((7400, 100), (6400, 50)))
result = certify_purchase(Blueprint(
    runs=tuple((x, x) for x in parts), rates={"kits": 1},
    cutting=inventory, kerf=(0, 50),
))
```

`max_kits` returns an integral cutting plan, rational dual prices and the root LP upper bound. Branch and bound resolves any remaining integrality gap. In Kantorovich’s 1939 example the zero-loss bound is 1450/9 and 161 kits fit. Any positive kerf rules out exact-fill patterns with multiple pieces. The remaining patterns bound production at 160 kits, and a plan at 50 mm proves attainability throughout that positive interval.

### Reciprocal statics

`verify_truss(points, edges, loads=..., stresses=...)` accepts a connected planar straight-line embedding with zero-based joint indices. Supply loads including reactions at joints with a unique exterior sector. Optional bar force densities are positive in tension. The verifier solves for omitted densities, checks the Maxwell count against rank and the self-stress basis, replays nodal balance and integrates the rotated forces across the planar dual. It returns the face walks, reciprocal coordinates and dual edges. Invalid diagrams raise `ValueError`.

Equilibrium alone cannot certify stability. The two-cell regression has positive stress on every nontranslation mechanism, yet a displacement at stiffness 39/4 gives energy −1784/15.

The benchmark compares each decision and witness to a separate synthetic oracle. It counts one manual touch per held case. The reduction measures review volume only. The timing gate covers the full verification of loaded 6–10 panel Warren trusses, excluding generation. The command exits nonzero on any false release, invalid witness, invariant coverage below 80%, touch reduction below 30%, or median or p95 latency at or above 5 ms.

## Abstention Contract

Any of the following halts automatic quoting and routes the sheet to a civil engineer with the offending bounding box or item code:

- Scanned or raster-only pages with insufficient vector primitives
- Missing scale, `NTS` / `NOT TO SCALE` callouts, title-vs-vector scale disagreement, or anisotropic X/Y scaling
- Any dimension label disagreeing with its measured tick-to-tick vector span beyond tolerance
- A parallel dimension chain with a residual greater than a quarter inch
- Unclosed planar wall loops
- Ambiguous specifications, unpriced line-item codes, unit mismatches, or dual quote-checker drift
