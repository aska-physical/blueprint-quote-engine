"""Original CAD stroke programs and recognition of unordered, unlabelled ink.

The authoring grid uses a 40-unit cap. Each face is compiled to an in-memory
AutoCAD-86 SHX shapes stream. Only the small subset emitted here is interpreted.
There are no application fonts, text operators or IDs in the resulting PDF ink.
"""

import ctypes as ct
import math
import struct
from array import array
from functools import lru_cache
from itertools import chain
from pathlib import Path

# Each whitespace-separated pair is an absolute grid point. A bar lifts the pen.
_SIMPLE = {
    "0": "9,0 5,1 2,5 0,11 0,29 2,35 5,39 9,40 15,40 19,39 22,35 24,29 24,11 22,5 19,1 15,0 9,0",
    "1": "0,32 5,35 10,40 10,0",
    "2": "0,31 2,36 6,39 10,40 15,40 20,38 23,35 24,30 23,25 20,21 0,0 24,0",
    "3": "0,40 23,40 9,24 15,24 20,22 23,19 24,14 24,10 23,6 20,2 15,0 9,0 4,2 0,7",
    "4": "18,0 18,40 0,12 26,12",
    "5": "23,40 3,40 1,22 5,25 10,26 15,26 19,24 23,20 24,15 24,11 22,5 18,1 14,0 8,0 4,2 0,7",
    "6": "23,34 20,38 15,40 10,40 5,38 2,33 0,25 0,14 1,8 4,3 9,0 15,0 20,2 23,6 24,12 23,17 20,21 15,23 9,23 4,21 0,16",
    "7": "0,40 24,40 7,0",
    "8": "12,21 5,23 1,27 1,34 5,38 10,40 14,40 19,38 23,34 23,27 19,23 12,21 4,18 0,13 0,7 4,2 10,0 14,0 20,2 24,7 24,13 20,18 12,21",
    "9": "1,6 4,2 9,0 14,0 19,2 22,7 24,15 24,26 23,32 20,37 15,40 9,40 4,38 1,34 0,28 1,23 4,19 9,17 15,17 20,19 24,24",
    "A": "0,0 14,40 28,0|5,14 23,14",
    "B": "0,0 0,40 15,40 21,38 24,34 24,27 21,23 15,21 0,21|15,21 22,19 25,14 25,7 22,2 16,0 0,0",
    "C": "28,32 24,38 19,40 10,40 5,37 2,32 0,25 0,15 2,8 5,3 10,0 19,0 24,2 28,8",
    "D": "0,0 0,40 13,40 20,38 25,33 28,25 28,15 25,7 20,2 13,0 0,0",
    "E": "24,40 0,40 0,0 24,0|0,21 18,21",
    "F": "24,40 0,40 0,0|0,21 18,21",
    "G": "28,32 24,38 19,40 10,40 5,37 2,32 0,25 0,15 2,8 5,3 10,0 19,0 25,2 28,6 28,17 17,17",
    "H": "0,40 0,0|26,40 26,0|0,21 26,21",
    "I": "0,40 12,40|6,40 6,0|0,0 12,0",
    "J": "0,9 2,4 6,1 10,0 16,0 20,2 23,7 23,40",
    "K": "0,0 0,40|26,40 0,14|9,23 27,0",
    "L": "0,40 0,0 22,0",
    "M": "0,0 0,40 16,0 32,40 32,0",
    "N": "0,0 0,40 27,0 27,40",
    "O": "11,0 5,3 2,8 0,15 0,25 2,32 5,37 11,40 19,40 25,37 28,32 30,25 30,15 28,8 25,3 19,0 11,0",
    "P": "0,0 0,40 15,40 21,38 25,33 25,26 21,21 15,19 0,19",
    "Q": "11,0 5,3 2,8 0,15 0,25 2,32 5,37 11,40 19,40 25,37 28,32 30,25 30,15 28,8 25,3 19,0 11,0|18,12 32,0",
    "R": "0,0 0,40 15,40 21,38 25,33 25,26 21,21 15,19 0,19|13,19 26,0",
    "S": "25,34 21,38 16,40 9,40 4,38 1,34 1,29 4,25 9,22 19,19 24,16 26,12 26,7 22,2 16,0 9,0 4,2 0,7",
    "T": "0,40 28,40|14,40 14,0",
    "U": "0,40 0,11 2,5 7,1 11,0 16,0 20,1 25,5 27,11 27,40",
    "V": "0,40 14,0 28,40",
    "W": "0,40 9,0 18,40 27,0 36,40",
    "X": "0,40 28,0|0,0 28,40",
    "Y": "0,40 14,20 28,40|14,20 14,0",
    "Z": "0,40 26,40 0,0 26,0",
    "'": "0,30 2,40",
    '"': "0,30 2,40|7,30 9,40",
    "/": "0,0 24,40",
    "-": "0,17 18,17",
    "=": "0,24 24,24|0,13 24,13",
    ".": "0,1 1,2 2,1 1,0 0,1",
    ":": "0,24 1,25 2,24 1,23 0,24|0,5 1,6 2,5 1,4 0,5",
}

_ROMAN = {
    "1": "1,34 7,36 11,40 11,0|0,0 22,0",
    "4": "18,0 18,40 0,12 26,12|12,0 24,0",
    "7": "0,33 1,40 26,40 10,0",
    "A": "0,0 14,40 28,0|5,14 23,14|-4,0 5,0|23,0 32,0",
    "L": "-5,40 5,40|0,40 0,0|-5,0 22,0 23,6",
    "T": "0,34 0,40 30,40 30,34|15,40 15,0|9,0 21,0",
    "'": "0,30 3,37 1,40 0,37 3,37",
    '"': "0,30 3,37 1,40 0,37 3,37|8,30 11,37 9,40 8,37 11,37",
}

_ARCH = {
    "0": "8,0 3,2 0,8 0,31 3,38 8,40 16,40 21,38 24,31 24,8 21,2 16,0 8,0|2,5 22,35",
    "1": "3,31 11,40 11,0|0,0 20,0",
    "4": "1,40 0,15 26,15|18,29 18,0",
    "7": "0,38 24,40 7,0|5,20 23,20",
    "A": "0,0 14,40 28,0|-1,14 27,16",
    "E": "26,40 0,38 0,0 25,2|-2,19 18,22",
    "I": "0,40 0,0",
    "R": "0,0 0,40 17,40 24,35 24,27 18,21 0,19 27,0",
    "T": "0,38 30,40|15,40 14,0",
}

_MAGIC = b"AutoCAD-86 shapes 1.0\r\n\x1a"
_NAMES = (b"PLAN", b"LEDGER", b"SKETCH")


def _program(char, font):
    if char == " ":
        return b"\x00\x02\x08\x16\x00\x01\x00"
    spec = ({}, _ROMAN, _ARCH)[font].get(char, _SIMPLE[char])

    def point(s):
        x, y = map(int, s.split(","))
        if font == 1:
            x = round(x * 0.86)
        elif font == 2:
            x = round(x * 1.05 + y * 0.09)
        return x, y

    paths = [[point(p) for p in path.split()] for path in spec.split("|")]
    ink = [x for x, _ in chain.from_iterable(paths)]
    left = 4 - min(ink)
    # Empty shape name; 2 = lift, 8 = single displacement, 1 = lower,
    # 9 = displacement sequence terminated by (0,0).
    code = bytearray([0])
    x = y = 0
    for path in paths:
        a, b = path[0]
        code.extend(struct.pack("<BBbbBB", 2, 8, a + left - x, b - y, 1, 9))
        x, y = a + left, b
        for a, b in path[1:]:
            if (a + left, b) != (x, y):
                code.extend(struct.pack("<bb", a + left - x, b - y))
                x, y = a + left, b
        code.extend((0, 0))
    code.extend(struct.pack("<BBbbBB", 2, 8, max(ink) + left + 4 - x, -y, 1, 0))
    return bytes(code)


@lru_cache(maxsize=3)
def shx_font(font=0):
    """Return a synthetic, binary SHX shapes font, including its glyph directory."""
    if font not in (0, 1, 2):
        raise ValueError("unknown stroke face")
    records = {0: _NAMES[font] + bytes([0, 40, 0, 0, 0])}
    for c in sorted(" " + "".join(_SIMPLE)):
        records[ord(c)] = _program(c, font)
    header = struct.pack("<3H", min(records), max(records), len(records))
    index = b"".join(struct.pack("<2H", k, len(v)) for k, v in records.items())
    return _MAGIC + header + index + b"".join(records.values()) + b"EOF"


def _read_shx(data):
    """Interpret the local compiler's pen and displacement instructions."""
    start = len(_MAGIC)
    first, last, count = struct.unpack_from("<3H", data, start)
    ptr = start + 6 + 4 * count
    if not data.startswith(_MAGIC) or first or last > 127:
        raise ValueError("invalid SHX directory")
    face = {}
    for char, size in struct.iter_unpack("<2H", data[start + 6 : ptr]):
        entry = data[ptr : ptr + size]
        ptr += size
        i = entry.index(0) + 1
        if not char:
            if entry[i:] != bytes([40, 0, 0, 0]):
                raise ValueError("invalid SHX font metrics")
            continue
        x = y = 0
        down = True
        strokes = []
        while entry[i]:
            op = entry[i]
            i += 1
            if op in (1, 2):
                down = op == 1
            elif op in (8, 9):
                while True:
                    dx, dy = struct.unpack_from("<bb", entry, i)
                    i += 2
                    if op == 9 and dx == dy == 0:
                        break
                    if down:
                        strokes.append((x, y, x + dx, y + dy))
                    x, y = x + dx, y + dy
                    if op == 8:
                        break
            else:
                raise ValueError("unsupported SHX opcode")
        if y or i != size - 1 or x <= 0:
            raise ValueError("invalid SHX character advance")
        face[chr(char)] = (x, tuple(strokes))
    if data[ptr:] != b"EOF":
        raise ValueError("invalid SHX terminator")
    return face


_FACES = tuple(_read_shx(shx_font(i)) for i in range(3))
_BASIS = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}


def advance(text, height, font=0):
    """Total advance in PDF points, including left and right bearings."""
    if font not in (0, 1, 2) or not math.isfinite(height) or height <= 0:
        raise ValueError("invalid SHX face or height")
    return sum(_FACES[font][c][0] for c in text) * height / 40


def render(text, x, y, height, rotation=0, font=0):
    """Yield pen-down segments in PDF points, counterclockwise from +x."""
    if (
        font not in (0, 1, 2)
        or not math.isfinite(height)
        or height <= 0
        or rotation not in _BASIS
    ):
        raise ValueError("invalid SHX height or rotation")
    u, v = _BASIS[rotation]
    s = height / 40
    for c in text:
        step, strokes = _FACES[font][c]
        for a, b, d, e in strokes:
            yield (
                x + (u * a - v * b) * s,
                y + (v * a + u * b) * s,
                x + (u * d - v * e) * s,
                y + (v * d + u * e) * s,
            )
        x += step * u * s
        y += step * v * s


@lru_cache(maxsize=1)
def _recognizer():
    lib = ct.CDLL(str(Path(__file__).resolve().parents[1] / "build/glyphs.so"))
    lib.glyph_bank_size.restype = ct.c_size_t
    lib.glyph_add.argtypes = [ct.c_void_p, ct.c_int, ct.c_int, ct.c_void_p, ct.c_int]
    lib.glyph_decode.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_int, ct.c_char_p]
    bank = ct.create_string_buffer(lib.glyph_bank_size())
    for i, face in enumerate(_FACES):
        for c, (_, strokes) in face.items():
            if strokes:
                ink = array("d", chain.from_iterable(strokes))
                if not lib.glyph_add(
                    bank, i, ord(c), ink.buffer_info()[0], len(strokes)
                ):
                    raise RuntimeError("invalid stroke template")
    return lib, bank


def decode(lines):
    """Read one isolated cap-height text run. Reject damaged or ambiguous ink."""
    return decode_ink(array("d", chain.from_iterable(lines)))


def decode_ink(ink):
    """As decode, taking a contiguous array('d') of x0,y0,x1,y1 records."""
    if not isinstance(ink, array) or ink.typecode != "d":
        raise TypeError("expected array('d') of PDF coordinates")
    lib, bank = _recognizer()
    n = len(ink) // 4
    if not n or n > 16384 or len(ink) != 4 * n:
        return None
    out = ct.create_string_buffer(257)
    # Hold an exported view so the array cannot be resized during the call.
    view = ct.c_double.from_buffer(ink)
    angle = lib.glyph_decode(bank, ct.byref(view), n, out)
    return (out.value.decode("ascii"), angle) if angle >= 0 else None
