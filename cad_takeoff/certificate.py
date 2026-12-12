"""Encode a model on one integer lattice and invoke the compiled Lean checker."""

import ctypes as ct
from functools import cache
from itertools import chain, pairwise
from math import lcm
from pathlib import Path

TICKS = 10000


def encode(scale, chains, model):
    grid = lcm(*(span[1].denominator for spans in chains.values() for span in spans))
    if grid.bit_length() > 100:
        raise ValueError("incompatible measurement grids")

    def exact(q):
        if q.denominator != 1:
            raise ValueError("off-grid model measurement")
        return int(q)

    rows = [
        [scale.numerator, scale.denominator, grid, exact(model["wall_length"] * grid)]
    ]
    for label in ("X", "Y", "B"):
        rows.append(
            [
                label,
                *chain.from_iterable((pt, exact(q * grid)) for pt, q in chains[label]),
            ]
        )
    outside = list(reversed(model["exterior"]))
    perimeter = sum(
        abs(x - u) + abs(y - v) for (x, y), (u, v) in pairwise(outside + [outside[0]])
    )
    exterior = {"vertices": outside, "perimeter": perimeter, "area": model["area"]}
    for r in (exterior, *model["rooms"]):
        coords = r["vertices"]
        rows.append(
            [
                "F",
                exact(2 * r["area"] * grid * grid),
                exact(r["perimeter"] * grid),
                *(exact(v * grid) for pt in (*coords, coords[0]) for v in pt),
            ]
        )
    return "\n".join(" ".join(map(str, row)) for row in rows).encode("ascii")


@cache
def _checker():
    lib = ct.PyDLL(str(Path(__file__).resolve().parents[1] / "build/check.so"))
    lib.cad_verify.argtypes = [ct.c_char_p]
    lib.cad_verify.restype = ct.c_int
    return lib


def verify(payload):
    if (
        not payload.isascii()
        or b"\0" in payload
        or len(payload) > 2**21
        or _checker().cad_verify(payload) != 1
    ):
        raise ValueError("independent circuit or measurement check failed")
