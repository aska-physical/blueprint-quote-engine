# Exact-Rational Blueprint Ambiguity Detector and Kantorovich Certifier

Construction quoting fails catastrophically when a parser silently emits a plausible number on broken geometry or an unpriced line item. A missing closure on a slab polygon, a duplicated floor layer, a dimension callout that contradicts the vector length, or floating-point cancellation on UTM coordinates can turn a clean bid into a five-figure margin loss without raising an exception.

This module replaces unguarded floating-point takeoff with a strictly fail-closed exact-rational pipeline (`fractions.Fraction` / `int` in Python paired with an independent zero-dependency C11 `__int128` engine sharing zero code). Every vector drawing either passes all geometric, pricing, and nonlinear contraction checks — emitting an exact certified integer-cent quote backed by interval bounds `[Q_min, Q_max]` — or refuses to quote and outputs minimal structured `AmbiguityCertificate` witnesses with exact coordinates and direct questions for the estimator.

## Architecture

1. **Exact Vector Takeoff (`python/exact_geometry.py`, `c/exact_takeoff.c`)**
   - Strictly rational coordinates (`PointQ`, `SegmentQ`, `PolygonRegion`) with float inputs rejected at schema construction (`python/schema.py`).
   - Exact zero-float `orient2d`, proper/improper segment intersection, exact winding-number point-in-polygon, ear-centroid overlap detection, squared point-to-segment distance, and Shoelace signed area. Because coordinates never pass through `binary64`, translating a floorplan by `(5e8, 4e8)` UTM units leaves every predicate and area bit-identical.

2. **Six-Class Fail-Closed Ambiguity Detector (`python/ambiguity_detector.py`)**
   Every sheet is audited across six quoting failure modes plus nonlinear geometry certification:
   - `SCALE_DIM_CONFLICT`: missing or inconsistent scale bars, or a printed dimension callout whose value disagrees with vector length × scale beyond exact tolerance.
   - `WILKINSON_UNCLOSED_GAP`: unclosed boundary gaps, near-collinear vertex pinches, or sub-tolerance microscopic gaps between adjacent rooms where floating-point snapping silently merges or splits slabs.
   - `OVERLAPPING_TAKEOFF_REGION`: self-intersecting polygons (including asymmetric bowties with nonzero signed area), zero-area loops, and positive-area room/slab overlaps that double-count concrete, drywall, or tile.
   - `AMBIGUOUS_LABEL_ATTACHMENT`: callout text equidistant between two regions within attachment margin `delta_attach`, or orphaned beyond maximum attachment radius.
   - `UNPRICED_ELEMENT`: any takeoff element whose SKU is absent from the active rate card (never silently valued at `$0.00`).
   - `UNIT_OR_ROUNDING_BOUNDARY`: imperial/metric unit mismatches across sheet, element, and rate card, or an exact half-cent tie when rounding policy is `UNSPECIFIED`.

3. **Exact Rational Newton–Kantorovich Certifier (`python/kantorovich.py`, `c/exact_takeoff.c`)**
   Curved primitives and scanned-sheet registrations cannot be resolved by linear Shoelace sums alone. The engine certifies three nonlinear tasks purely in exact rationals (`h = beta * eta * L <= 1/2`, using integer `math.isqrt` floor bounds `s^2 <= 1 - 2h` clamped to `s >= 1 - 2h` so `r_cert = (1 - s)/(beta * L)` satisfies `r_* <= r_cert <= 2*eta`):
   - **Circular arc fillets**: exact 1D Kantorovich contraction on line–circle tangency/intersection plus rational alternating-series enclosures of `arcsin` and `pi`.
   - **Quadratic Bézier wall curves**: exact 1D Kantorovich certification of the split parameter `t*` and exact De Casteljau cubic-scaling `(t*)^3` segment area enclosure.
   - **2D rigid scale-fit registration** (`R(theta) p + t = q`): exact 2×2 `||.||_inf` Newton–Kantorovich certification on the nonlinear `(cos theta, sin theta)` unit-circle + anchor-distance system, verified against a required noncollinear third anchor pair to catch shear or scan distortion. A missing, one-sided or collinear third anchor leaves transverse calibration unverified and holds any quote that depends on the registration, because two baseline anchors cannot distinguish a rigid fit from an anisotropic scan.

   All parameter radii propagate monotonically into `[A_min, A_max]` and `[Q_min, Q_max]`. If `Q_max - Q_min > $0.01` or the endpoints round to different cents, the engine emits `AMBIGUOUS_GEOMETRY_REQUIRES_REVIEW` rather than guessing.

4. **Pure-`Init` Lean 4.36.0 Soundness Certificates (`lean/BlueprintKantorovichCerts.lean`)**
   Forty-four formally checked public theorems with zero external library dependencies, zero `sorry`, zero custom `axiom`, zero `omega`, and verified `axioms ⊆ {propext}` via `leanchecker --fresh`:
   - *Kantorovich contraction*: discriminant nonnegativity (`2h <= 1 -> 1 - 2h >= 0`), Banach denominator positivity (`1 - h >= 1/2 > 0`), Newton step halving (`2 eta' <= eta`), quadratic contraction (`h' <= 2 h^2 <= h <= 1/2`), inductive `n`-step nested ball inclusion (`disp_n + 2 eta_n <= 2 eta_0`), inductive `2^n eta_n <= eta_0` decay, and exact `isqrt`-floor radius soundness (`eta <= r_cert <= 2 eta`, `r_cert <= r_uniq`, and exact majorant quadratic inclusion `u r_cert^2 + 2 eta <= 2 r_cert`).
   - *Fail-closed quote soundness*: per-line monotonicity, arbitrary bill-of-quantities list-sum enclosure, markup/overhead/tax/mobilization monotonicity, exact half-up cent rounding monotonicity and squeeze, and end-to-end executable `failClosedQuoteGate` soundness.
   - *Exact Shoelace geometry*: `orient2d` antisymmetry, wedge expansion, cyclic and translation invariance, exact closed-polygon translation invariance (`2 Area(P + d) = 2 Area(P)`), orientation reversal negation (`2 Area(rev P) = -2 Area(P)`), shared interior wall cancellation (`wedge b a + wedge a b = 0`), and non-overlap partition additivity.

## Empirical Benchmark (`N = 2,000` Synthetic Blueprints)

Because real client drawings and rate sheets are still pending on the project data-request issue, evaluation runs against a deterministic seeded corpus (`seed = 20261214`, `results/benchmark_summary.json`): `1,000` clean multi-room floorplans (including `15°/30°/45°` wings, circular fillets, quadratic Bézier walls, and `25%` UTM-offset sheets at `(5e8, 4e8)`, graded against an independent closed-form analytic ground-truth oracle) plus `1,000` planted hazards across all seven failure buckets.

| Metric | Exact Kantorovich + Ambiguity Engine | Naive `binary64` Baseline |
| --- | ---: | ---: |
| Wrong releases (`N = 2,000`) | **`0 / 2,000` (`0.00%`)** | `1,248 / 2,000` (`62.40%`) |
| False holds (`N = 2,000`) | **`0`** | `0` (baseline abstains only on NTS or missing scale) |
| Clean UTM sheets corrupted (`N = 1,000`) | **`0 / 1,000`** | `248 / 1,000` |
| Planted hazards silently quoted (`N = 1,000`) | **`0 / 1,000`** | `1,000 / 1,000` |
| Ambiguity precision / recall | **`100.00%` / `100.00%`** (`0` false alarms) | `0.00%` recall |
| Exact McNemar `p` (Holm-adjusted) | **`3.302e-375`** (`p_raw = 4.127e-376`; Fisher `8.869e-504`) | — |
| Per-class Holm `p` (all 7 buckets) | **`1.256e-42`** each | — |
| Cross-implementation Python ↔ C11 parity | **`496 / 496`** (`0` mismatches, 5-way Python/C11 parity) | — |
| Source-mutation kill rate | **`20 / 20` (`100.0%`)** across `-I -B`, `-I -O -B`, `-I -B -W error` | — |
| C11 synthetic fixture throughput (`N = 20,000`) | **`251,318.94 synthetic fixture blueprints/sec`** (`0.07958 s`, `0` wrong releases, `0` false holds) | — |
| Exact Python throughput (`N = 2,000`) | `724.16 blueprints/sec` (`2.7618 s`) | — |

## Scope & Honest Caveats

- **Known foundations vs new engineering**: exact integer/rational geometric predicates (Shewchuk-style orientation, Shoelace, winding numbers) and the Newton–Kantorovich theorem are classical mathematics. The contribution here is their coupled, fail-closed assembly for vector construction takeoff with dual zero-shared-code Python/C11 implementations, a 20-mutation verification harness, and Pure-`Init` Lean 4.36.0 soundness proofs covering the exact `isqrt`-floor radius clamp and cent-rounding gate.
- **Synthetic corpus boundary**: benchmark figures reflect exact-rational synthetic floorplans with planted degeneracies, not yet live rasterised or CAD-exported contractor PDFs. The C11 driver throughput measures synthetic rectangle and predicate fixtures, with no PDF extraction and no independently priced quotes. A unit regression runs one local synthetic vector PDF through content-stream extraction, the ambiguity certificate and pricing (200 sqft at $1.00/sqft certifies at 20,000 cents; a conflicting-scale revision holds). That regression covers this module's structured-sheet route; it is not a verified production PDF-to-quote path, and the repository PDFio extraction route is separate. Once real sample drawings and rate tables arrive, vector extraction tolerances (`scale_rel_tol`, `gap_tol`, `pinch_tol`, `label_attach_margin`) will need calibration against real CAD export jitter without loosening the fail-closed quarantine invariant.
- **C11 integer range**: the fast C11 path uses checked `__int128` exact arithmetic and fails closed on overflow (`EK_ERR_OVERFLOW`) rather than wrapping; arbitrary-precision fallback lives in the Python `Fraction` engine.

## Verification

```bash
bash engine/ambiguity_kantorovich/check.sh --with-bench
```

To verify the Pure-`Init` Lean 4.36.0 proofs independently:

```bash
cd engine/ambiguity_kantorovich/lean
lake build
LEAN_PATH=".lake/build/lib/lean" leanchecker --fresh BlueprintKantorovichCerts
LEAN_PATH=".lake/build/lib/lean" leanchecker --fresh VerifyAxioms
```
