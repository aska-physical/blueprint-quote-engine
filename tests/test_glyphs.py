"""Read unordered SHX ink without any character, pen, path or font IDs."""

import math
import random
import struct
import unittest
from array import array
from itertools import chain

from cad_takeoff.glyphs import advance, decode, decode_ink, render, shx_font


def jitter(lines, h, rng):
    # Chop each segment in a different place from the PDF generator.
    # Leave a 0.6%-of-cap central gap on long strokes. Reverse at random.
    result = []
    for a, b, x, y in lines:
        length = math.hypot(x - a, y - b)
        if length < 0.085 * h:
            pieces = [(0, 1)]
        else:
            offset = rng.uniform(0.28, 0.72)
            gap = 0.003 * h / length
            pieces = [(0, offset - gap), (offset + gap, 1)]
        for s, t in pieces:
            if rng.randrange(2):
                s, t = t, s
            coords = (
                a + s * (x - a),
                b + s * (y - b),
                a + t * (x - a),
                b + t * (y - b),
            )
            result.append(tuple(z + h * rng.uniform(-0.004, 0.004) for z in coords))
    rng.shuffle(result)
    return result


class GlyphTests(unittest.TestCase):
    def test_shx_directory(self):
        for face in range(3):
            shx = shx_font(face)
            header = b"AutoCAD-86 shapes 1.0\r\n\x1a"
            self.assertTrue(shx.startswith(header))
            first, last, count = struct.unpack_from("<3H", shx, len(header))
            start = len(header) + 6
            end = start + count * 4
            directory = dict(struct.iter_unpack("<2H", shx[start:end]))
            self.assertEqual((first, last, count), (0, ord("Z"), len(directory)))
            self.assertEqual(shx[end + sum(directory.values()) :], b"EOF")
            self.assertTrue(
                set(map(ord, "0123456789SCALE: FTIN'\"/-=")) <= directory.keys()
            )
        self.assertEqual(len({shx_font(f) for f in range(3)}), 3)

    def test_ink_from_handwritten_coordinates(self):
        ink = [
            (0, 32, 5, 35),
            (5, 35, 10, 40),
            (10, 40, 10, 0),
            (40, 40, 64, 40),
            (40, 0, 40, 40),
            (40, 21, 58, 21),
            (72, 40, 100, 40),
            (86, 0, 86, 40),
        ]
        self.assertEqual(decode(ink), ("1 FT", 0))
        packed = array("d", chain.from_iterable(reversed(ink)))
        self.assertEqual(decode_ink(packed), ("1 FT", 0))

    def test_noisy_rotations(self):
        rng = random.Random(705061)
        for face in range(3):
            for angle in range(0, 360, 90):
                for text in (
                    "0123456789",
                    "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                    "12'-6 1/2\"",
                    'SCALE: 1/4" = 1\'-0"',
                    'SCALE: 1/8" = 1\'-0"',
                    'SCALE: 3/16" = 1\'-0"',
                    "SCALE: 1:50",
                    "4625 MM",
                    "3.5 IN",
                    "16 FT",
                    "SQ FT",
                ):
                    with self.subTest(face=face, angle=angle, text=text):
                        h = rng.uniform(3, 24)
                        ink = jitter(render(text, -173, 860, h, angle, face), h, rng)
                        self.assertEqual(decode(ink), (text, angle))
                        self.assertEqual(decode(reversed(ink)), (text, angle))
                        self.assertGreater(advance(text, h, face), h)

    def test_ambiguous_and_damaged(self):
        for face in range(3):
            self.assertIsNone(decode(render("6", 0, 0, 12, 0, face)))
            self.assertIsNone(decode(render("9", 0, 0, 12, 180, face)))
            self.assertEqual(decode(render("0", 0, 0, 12, 180, face)), ("0", 0))
            self.assertEqual(decode(render("6 FT", 0, 0, 12, 270, face)), ("6 FT", 270))
            oval = list(render("0", 0, 0, 12, 0, face))
            self.assertIsNone(decode(oval[3:]))
            self.assertIsNone(decode(oval + [(3, 3, 7, 3)]))
        self.assertIsNone(decode([]))
        self.assertIsNone(decode([(1, 0, math.nan, 3)]))
        self.assertIsNone(decode([(1, 0, math.inf, 3)]))
        self.assertIsNone(decode_ink(array("d", [0] * 5)))
        with self.assertRaises(TypeError):
            decode_ink(array("f"))
        with self.assertRaises(ValueError):
            list(render("A", 0, 0, 10, 45))
