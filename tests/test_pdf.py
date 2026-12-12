"""Synthetic content-stream fixtures independent of the floor-plan generator."""

import tempfile
import unittest
import zlib
from pathlib import Path
from struct import pack

from cad_takeoff.pdf import read_buffer, read_page


def _stream(code, extra=b""):
    payload = zlib.compress(code)
    return (
        b"<< /Filter /FlateDecode /Length %d " % len(payload)
        + extra
        + b" >>\nstream\n"
        + payload
        + b"\nendstream"
    )


def _pdf(code, tail=b"", form=b"", attrs=b"", single=False):
    content = b"4 0 R" if single else b"[4 0 R 5 0 R]"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /OCProperties << /OCGs [7 0 R 8 0 R] "
        b"/D << /BaseState /OFF /ON [7 0 R] >> >> >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [-10 -5 140 110] "
        b"/Resources << /XObject << /F1 6 0 R >> /Properties << /Walls 7 0 R /Hidden 8 0 R >> "
        b"/ExtGState << /Opaque << /LW 2.5 /BM /Normal /CA 1 /SMask /None >> "
        b"/Faint << /CA 0.25 >> >> >> >>",
        b"<< /Type /Page /Parent 2 0 R /Contents " + content + b" " + attrs + b" >>",
        _stream(code),
        _stream(tail or b"\n"),
        _stream(
            form or b"\n",
            b"/Type /XObject /Subtype /Form /BBox [0 0 10 10] /Matrix [2 0 0 2 1 3]",
        ),
        b"<< /Type /OCG /Name (Walls) >>",
        b"<< /Type /OCG /Name (Hidden) >>",
    ]
    data = bytearray(b"%PDF-1.7\n%\x80\xff\x88\xc0\n")
    offsets = []
    for i, item in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(b"%d 0 obj\n" % i + item + b"\nendobj\n")
    xref = len(data)
    data.extend(b"xref\n0 9\n0000000000 65535 f \n")
    for offset in offsets:
        data.extend(b"%010d 00000 n \n" % offset)
    data.extend(b"trailer\n<< /Size 9 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref)
    return data


class PDFReaderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.pdf"

    def read(self, *args, **kwargs):
        self.path.write_bytes(_pdf(*args, **kwargs))
        return read_page(self.path)

    def test_graphics_state_and_stream_array(self):
        box, lines = self.read(
            b"% a fake 50 20 m 3 3 l S\n0 0 1 RG 1 j 0 J []0 d "
            b".5 w q 0 2 -2 0 10 5 cm 1 1 m 4 1 l 4 2 l S Q -5 -4 m ",
            b"5 4 l S 0 0 1 1 re f 18 6 m 22 9 l n",
        )
        self.assertEqual(box, (-10, -5, 140, 110))
        self.assertEqual(
            lines, [(8, 7, 8, 13, 1), (8, 13, 6, 13, 1), (-5, -4, 5, 4, 0.5)]
        )

    def test_form_transform_clip_and_restore(self):
        _, lines = self.read(
            b"q 1 0 0 1 5 6 cm /F1 Do Q 5 4 m 4 5 l S",
            form=b".75 w 0 1 m 20 1 l S",
        )
        self.assertEqual(lines, [(6, 11, 26, 11, 1.5), (5, 4, 4, 5, 1)])

    def test_layers_and_graphics_state(self):
        box, lines = self.read(
            b"/OC /Walls BDC /Opaque gs 1 2 m 5 8 l S "
            b"/OC /Hidden BDC 2 2 m 8 8 l S /F1 Do EMC EMC"
        )
        self.assertEqual(lines, [(1, 2, 5, 8, 2.5)])
        self.assertEqual(read_buffer(self.path), (box, pack("=5d", *lines[0])))

    def test_single_large_flate_stream(self):
        code = b"".join(
            b"%d %d m %d %d l S\n" % (i % 137, i % 103, i % 119, i % 79)
            for i in range(8000)
        )
        self.assertGreater(len(zlib.compress(code)), 32768)
        normal = self.read(code)
        self.assertEqual(self.read(code, single=True), normal)

    def test_dashes_continue_across_vertices_and_restart_for_subpaths(self):
        _, lines = self.read(
            b"[3 2] 1 d 0 0 m 4 0 l 4 5 l 1 1 m 12 1 l S "
            b"q 2 0 0 2 0 0 cm [2] 0 d 0 2 m 5 2 l S Q "
            b"[] 0 d 5 5 m 55 5 l S"
        )
        self.assertEqual(
            lines,
            [
                (0, 0, 2, 0, 1),
                (4, 0, 4, 3, 1),
                (1, 1, 3, 1, 1),
                (5, 1, 8, 1, 1),
                (10, 1, 12, 1, 1),
                (0, 4, 4, 4, 2),
                (8, 4, 10, 4, 2),
                (5, 5, 55, 5, 1),
            ],
        )

    def test_unit_crop_rotation_and_anisotropic_width(self):
        box, lines = self.read(
            b"2 0 0 3 0 0 cm -1 0 m 10 0 l 10 10 l S",
            attrs=b"/UserUnit 2 /CropBox [0 -1 100 20] /Rotate 90",
        )
        self.assertEqual(box, (0, -2, 200, 40))
        self.assertEqual(lines, [(0, 0, 40, 0, 6), (40, 0, 40, 40, 4)])

    def test_rectangle_and_clipping(self):
        _, lines = self.read(
            b"q 1 1 10 10 re W n 0 2 m 50 2 l S 0 0 m 30 0 l S Q "
            b"0 0 3 1 re B* 0 0 m 3 0 l 3 3 l s"
        )
        self.assertEqual(
            lines,
            [
                (1, 2, 11, 2, 1),
                (0, 0, 3, 0, 1),
                (3, 0, 3, 1, 1),
                (3, 1, 0, 1, 1),
                (0, 1, 0, 0, 1),
                (0, 0, 3, 0, 1),
                (3, 0, 3, 3, 1),
                (3, 3, 0, 0, 1),
            ],
        )

    def test_cubic(self):
        _, lines = self.read(b"1 1 m 1 10 10 10 10 1 c S")
        self.assertGreater(len(lines), 10)
        self.assertEqual(lines[0][:2], (1, 1))
        self.assertEqual(lines[-1][2:4], (10, 1))
        self.assertEqual(max(line[3] for line in lines), 7.75)

    def test_never_return_partial_results(self):
        for code in (
            b"q",
            b"Q",
            b"5",
            b"/BOGUS Do",
            b"BT",
            b"1 2 l S",
            b"1 1 m",
            b"[0 0] 3 d",
            b"2 2 m 3 4 l W n",
            b"-1 w",
            b"1e2 0 m",
            b"1..0 w",
            b"/Faint gs",
            b"/OC /Missing BDC EMC",
            b"/OC /Hidden BDC",
            b"+. w",
        ):
            with self.subTest(code=code), self.assertRaises(ValueError):
                self.read(b"2 2 m 8 8 l S " + code)
        with self.assertRaises(ValueError):
            self.read(b"/F1 Do", form=b"/F1 Do")
        self.path.write_bytes(b"%PDF-1.7\ngarbage")
        with self.assertRaises(ValueError):
            read_page(self.path)

    def test_page_index_and_nul(self):
        self.read(b"0 0 m 1 1 l S")
        for value in (-1, False, 1, 2**64):
            with self.subTest(value=value), self.assertRaises(ValueError):
                read_page(self.path, value)
        with self.assertRaises(ValueError):
            read_page(str(self.path) + "\0bad")
