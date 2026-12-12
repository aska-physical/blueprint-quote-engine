"""Full PDF-to-BOM regressions and independent rejection controls."""

import json
import math
import subprocess
import sys
import tempfile
import unittest
import zlib
from fractions import Fraction as Q
from pathlib import Path
from unittest.mock import patch

from cad_takeoff import ABSTAIN, certificate, extract, parse_dimension, parse_scale
from cad_takeoff.benchmark import compare
from cad_takeoff.synthetic import FAULTS, SCALES, _pdf, generate

_ROOT = Path(__file__).resolve().parents[1]


class UnitTests(unittest.TestCase):
    def test_units(self):
        for text, length in (
            ("12'-6 1/2\"", Q(301, 2)),
            ("12 FT 6 1/2 IN", Q(301, 2)),
            ("1′−1/2″", Q(25, 2)),
            ('1/4"', Q(1, 4)),
            ("1.25 M", Q(6250, 127)),
            ("25.4 MM", 1),
            ("254 CM", 100),
        ):
            self.assertEqual(parse_dimension(text), length)
        for text, ratio in (
            ('SCALE: 3/16" = 1\'-0"', 64),
            ('1/4"=1\'-0"', 48),
            ("SCALE: 1:50", 50),
            ("1:12", 12),
            ("2 CM = 1 M", 50),
        ):
            self.assertEqual(parse_scale(text), ratio)

    def test_no_prefix_or_implied_units(self):
        for value in (
            "0",
            "3/0 IN",
            "1 5/3 IN",
            "2'-12\"",
            '1/2" EXTRA',
            "-6 IN",
            "2/3",
            "6 SQ FT",
            "6\nM\nM",
            "1.2.3 IN",
            "1'-2 4/4\"",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_dimension(value)
        for text in ("1:0", "SCALE:", "SCALE 1:50 EXTRA", "1=50", "0:1"):
            with self.assertRaises(ValueError):
                parse_scale(text)


class ProofTests(unittest.TestCase):
    def test_runtime_mutations(self):
        # One 2 x 1 inch room at 1:48. Both room and reversed outer use positive area.
        good = b"\n".join(
            [
                b"48 1 1 6",
                b"X 30000 2 15000 1 15000 1",
                b"Y 15000 1 15000 1",
                b"B 30000 2 30000 2",
                *[b"F 4 6 0 0 2 0 2 1 0 1 0 0"] * 2,
            ]
        )
        certificate.verify(good)
        for source, target in (
            (b"48 1 1 6", b"48 1 1 5"),  # wall conservation
            (b"48 1 1 6", b"47 1 1 6"),  # scale consistency
            (b"X 30000", b"X 30081"),  # out of tolerance by one tick
            (b"X 30000 2", b"X 45000 3"),  # valid individual, invalid sum
            (b"Y ", b"X "),
            (b"B ", b""),
            # The same rectangle shifted entirely off the measured stations.
            (b"0 0 2 0 2 1 0 1 0 0", b"1 0 3 0 3 1 1 1 1 0"),
            (b"F 4", b"F 5"),
            (b"F 4 6", b"F 4 5"),
            (b"2 1 0 1 0 0", b"2 1 0 1 0 2"),  # open circuit
            (b"2 1 0 1 0 0", b"2 1 1 0 0 0"),  # diagonal
        ):
            with (
                self.subTest(source=source, target=target),
                self.assertRaises(ValueError),
            ):
                certificate.verify(good.replace(source, target, 1))
        certificate.verify(good.replace(b"X 30000", b"X 30080"))
        for bad in (
            good + b"\0",
            good + b"\n",
            good + b" x",
            b"",
            b"\xff",
            good.rsplit(b"\n", 1)[0],
        ):
            with self.assertRaises(ValueError):
                certificate.verify(bad)


class PageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "unnamed.pdf"

    def test_four_scales_and_dense(self):
        angles = set()
        for i, scale in enumerate(SCALES):
            truth = generate(self.path, seed=i, dense=i == 2)
            self.assertGreaterEqual(truth["drawings"], 10000)
            result = extract(self.path)
            self.assertEqual(compare(truth, result), [])
            self.assertEqual(result["scale"], scale)
            self.assertEqual(result["stats"]["strokes"], truth["primitives"])
            self.assertGreater(result["stats"]["hatch"], 5000)
            self.assertIsInstance(result["takeoff"]["area"], Q)
            for rows in result["dimensions"].values():
                angles.update(row["angle"] for row in rows)
            if i == 2:
                self.assertGreater(truth["strokes"], 40000)
                self.assertGreater(len(result["notes"]), 150)
        self.assertEqual(angles, {0, 90, 180, 270})

    def test_replot_reorder_and_translation(self):
        truth = generate(self.path, seed=77)
        data = self.path.read_bytes()
        original = extract(self.path)
        self.assertEqual(compare(truth, original), [])
        self.assertEqual(original, extract(self.path))
        # Different PDF, reversed paint order, translated origin, same model.
        commands = zlib.decompress(data.split(b"stream\n", 1)[1]).splitlines()
        code = b"\n".join(
            [b"q 1 0 0 1 10 17 cm", commands[0], *reversed(commands[1:]), b"Q"]
        )
        self.path.write_bytes(_pdf(code, 2700, 1800))
        replay = extract(self.path)
        self.assertEqual(compare(truth, replay), [])
        self.assertEqual(original["certificate_sha256"], replay["certificate_sha256"])
        self.assertAlmostEqual(
            replay["model_origin_pt"][1] - original["model_origin_pt"][1], 17
        )

    def test_corruptions_have_boxes_and_no_takeoff(self):
        for i, fault in enumerate(FAULTS):
            with self.subTest(fault=fault):
                generate(self.path, seed=50 + i, fault=fault)
                review = extract(self.path)
                self.assertEqual(review["status"], ABSTAIN)
                self.assertNotIn("takeoff", review)
                issue = review["review"][0]
                a, b, c, d = issue["bbox"]
                self.assertTrue(
                    all(map(math.isfinite, (a, b, c, d))) and a < c and b < d
                )
                if fault == "closure":
                    self.assertIn("exact sum", issue["reason"])

    def test_rejected_proof_or_missing_evidence(self):
        generate(self.path, seed=1)
        with patch("cad_takeoff.certificate.verify", side_effect=ValueError("invalid")):
            result = extract(self.path)
            self.assertEqual(result["status"], ABSTAIN)
            self.assertEqual(result["review"][0]["stage"], "certificate")
            self.assertNotIn("takeoff", result)
        self.assertEqual(extract(self.path, page=21)["status"], ABSTAIN)
        self.path.write_bytes(_pdf(b"1 w 0 0 2 2 re f", 100, 100))
        self.assertEqual(extract(self.path)["status"], ABSTAIN)
        self.path.write_bytes(_pdf(b"BT ET", 100, 100))
        unsupported = extract(self.path)
        self.assertEqual(unsupported["review"][0]["bbox"], (0, 0, 100, 100))
        self.path.write_bytes(b"This is not a plan.")
        self.assertEqual(extract(self.path)["status"], ABSTAIN)

    def test_cli_status_and_exact_json(self):
        args = [
            sys.executable,
            "-I",
            "-B",
            str(_ROOT / "run.py"),
            "extract",
            str(self.path),
        ]
        truth = generate(self.path, seed=17)
        answer = json.loads(subprocess.check_output(args))
        self.assertEqual(Q(answer["takeoff"]["wall_length"]), truth["wall_length"])
        generate(self.path, seed=17, fault="witness")
        bad = subprocess.run(args, stdout=subprocess.PIPE, check=False)
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(json.loads(bad.stdout)["status"], ABSTAIN)
