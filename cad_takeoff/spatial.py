"""Geometric stroke partition. No PDF content tags, colors or path order."""

import ctypes as ct
from array import array
from functools import cache
from pathlib import Path
from struct import Struct

_RUN = Struct("=4d2i")
_LINE = Struct("=5d")


@cache
def _native():
    lib = ct.CDLL(str(Path(__file__).resolve().parents[1] / "build/cluster.so"))
    lib.cluster.argtypes = [ct.c_char_p, ct.c_int, ct.c_double, *([ct.c_void_p] * 4)]
    lib.cluster.restype = ct.c_int
    return lib


def partition(raw, weight):
    n, rem = divmod(len(raw), _LINE.size)
    if rem or not 0 < n <= 1000000:
        raise ValueError("empty or excessive page geometry")
    ink = ct.create_string_buffer(n * 32)
    groups = ct.create_string_buffer(n * _RUN.size)
    candidates = ct.create_string_buffer(len(raw))
    counts = (ct.c_int * 3)()
    if not _native().cluster(raw, n, weight, ink, groups, candidates, counts):
        raise ValueError("invalid stroke stream")
    ng, naux, nhatch = counts
    runs = []
    for x, y, u, v, start, size in _RUN.iter_unpack(
        memoryview(groups)[: _RUN.size * ng]
    ):
        if size < 6 or size > 16384 or not 3 <= min(u - x, v - y) <= 20:
            continue
        data = array("d")
        data.frombytes(memoryview(ink)[32 * start : 32 * (start + size)])
        runs.append(((x, y, u, v), data))
    lines = list(_LINE.iter_unpack(memoryview(candidates)[: _LINE.size * naux]))
    return (
        lines,
        sorted(runs, key=lambda item: item[0]),
        {"strokes": n, "hatch": nhatch, "runs": len(runs)},
    )
