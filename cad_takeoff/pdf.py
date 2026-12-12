"""Read PDF stroke centerlines via the local PDFio-backed C11 interpreter.

Coordinates use the unrotated PDF axes, scaled by UserUnit into points. The
returned page box is the intersection of MediaBox and CropBox. This is a
geometry reader, not a rasterizer. It omits fill-only paths, annotations and
zero-length strokes. It does not model overpainting, color visibility, caps or
joins. Cubics are subdivided to 0.04 pt deviation; clips must be axis-aligned
rectangles. Static default optional-content layers, opaque ExtGState and dash
patterns up to 16 entries are supported. Text, images, dynamic visibility, transparency
and other unsupported stream operators reject the whole page.
"""

import ctypes as ct
import os
from functools import cache
from pathlib import Path
from struct import Struct

_LINE = Struct("=5d")


class PDFError(ValueError):
    """Keep the CropBox for review if the stream failed after page lookup."""

    def __init__(self, message, box):
        super().__init__(message)
        self.box = tuple(box) if box[0] < box[2] and box[1] < box[3] else None


@cache
def _native():
    library = ct.CDLL(str(Path(__file__).resolve().parents[1] / "build" / "pdf.so"))
    library.cad_pdf_read.argtypes = [
        ct.c_char_p,
        ct.c_size_t,
        ct.POINTER(ct.c_double),
        ct.POINTER(ct.c_void_p),
        ct.POINTER(ct.c_char),
    ]
    library.cad_pdf_read.restype = ct.c_int
    library.cad_pdf_free.argtypes = [ct.c_void_p]
    library.cad_pdf_free.restype = None
    return library


def read_buffer(path: str | os.PathLike, page: int = 0) -> tuple[tuple, bytes]:
    """Return (page_box, strokes) packed as native-endian doubles, five per line."""
    if type(page) is not int or not 0 <= page <= 2**31 - 1:
        raise ValueError("Invalid PDF page number")
    filename = os.fsencode(path)
    if not filename or b"\0" in filename:
        raise ValueError("Invalid PDF path")
    box = (ct.c_double * 4)()
    error = ct.create_string_buffer(192)
    pointer = ct.c_void_p()
    library = _native()
    count = library.cad_pdf_read(filename, page, box, ct.byref(pointer), error)
    if count < 0:
        raise PDFError(error.value.decode("ascii", errors="replace"), box)
    try:
        return tuple(box), ct.string_at(pointer, count * _LINE.size) if count else b""
    finally:
        library.cad_pdf_free(pointer)


def read_page(path: str | os.PathLike, page: int = 0) -> tuple[tuple, list[tuple]]:
    """Return ((x0,y0,x1,y1), [(x0,y0,x1,y1,width),...]) for a zero-based page.

    Malformed or unsupported content raises ValueError without partial strokes.
    """
    box, strokes = read_buffer(path, page)
    return box, list(_LINE.iter_unpack(strokes))
