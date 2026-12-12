# Blueprint Quote Engine

Construction quotes cannot absorb silent approximation. A single misread digit, an inverted scale, or floating-point rounding drift turns a clean takeoff into a losing bid. This repository is a local CAD vector extraction, exact-arithmetic verification, and rate-card pricing engine built around one hard rule: **zero silent errors**. When a sheet is scanned, unscaled, marked NTS, anisotropically distorted, or breaks a dimension chain, the engine refuses to emit a payable total and flags the exact failing region for an engineer.

## Architecture

The codebase separates geometry extraction, text recognition, exact verification, and pricing so that no single module can silently hide an error in another:

- **`cad_takeoff/`, `native/`, `formal/`** — A compiled C11 PDFio vector extractor paired with a Lean 4 formal checker (`formal/Check.lean` compiled into `build/check.so`). It verifies orthogonal wall chains, station coordinates, half-edge planar chambers, sparse-slab room flood fills, areas, and perimeters using unbounded exact integers.
- **`blueprint_engine/vector_extract.py`** — Cropbox-clipped PDF vector partitioner that prunes sub-point stipples and off-page model-space ghosts, locates 45° filled architectural tick marks, splits collinear `DIMTAD=1/0` dimension lines into exact tick-to-tick spans, pairs parallel overall-vs-subspan hierarchies, fuses broken stacked-fraction scales, and fails closed on scanned raster sheets.
- **`blueprint_engine/glyph_decoder.py` & `blueprint_engine/train_synth_char_cnn.py`** — Stroke-order- and seam-invariant `32×32` character rasterizer and pure-NumPy BLAS inference for `CharCNN32` (~53K parameters, 21 classes covering digits, stacked fractions, and clutter rejection). Text decoding never sees the span length or sheet scale, preserving strict independence between what the label says and what the vectors measure. Training uses procedural synthetic CAD strokes and open system fonts only; zero project files ever touch training.
- **`blueprint_engine/verifier.py`** — Exact `fractions.Fraction` orthogonal H/V scale RANSAC, isotropy guard, title-vs-vector conflict detection, two-tier geometric span cross-checking (Tier-2 enforces `<= 0.35"`, strictly under half an inch so no `>= 1"` integer-inch misread can pass), exact dimension-chain sum closure (`sum(sub_spans) == overall`), planar loop verification, and two structurally distinct (`alpha`-skeleton-verified) integer-cent quote checkers (`quote_checker_direct_q` and `quote_checker_lcm_int`) that must agree bit-for-bit.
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

## Abstention Contract

Any of the following halts automatic quoting and routes the sheet to a civil engineer with the offending bounding box or item code:

- Scanned or raster-only pages with insufficient vector primitives
- Missing scale, `NTS` / `NOT TO SCALE` callouts, title-vs-vector scale disagreement, or anisotropic X/Y scaling
- Any dimension label disagreeing with its measured tick-to-tick vector span beyond tolerance
- Any broken parallel dimension chain (`sum(sub_spans) != overall`)
- Unclosed planar wall loops
- Ambiguous specifications, unpriced line-item codes, unit mismatches, or dual quote-checker drift
