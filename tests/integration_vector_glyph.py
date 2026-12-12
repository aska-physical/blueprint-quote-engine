"""Optional vector/glyph/synthetic-PDF integration tests (requires pymupdf, numpy, Pillow)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image
import pymupdf

from blueprint_engine.glyph_decoder import CLASSES, Stage3GlyphDecoder, extract_title_block_scale_and_type
from blueprint_engine.quote_engine import analyze_blueprint_page
from blueprint_engine.train_synth_char_cnn import generate_dataset
from blueprint_engine.vector_extract import extract_page_cad_structure


def _save_dummy_weights(path: Path) -> None:
    rng = np.random.default_rng(12345)
    np.savez(
        str(path),
        w1=rng.normal(0, 0.05, (24, 1, 3, 3)).astype(np.float32),
        b1=np.zeros((24,), dtype=np.float32),
        w2=rng.normal(0, 0.05, (48, 24, 3, 3)).astype(np.float32),
        b2=np.zeros((48,), dtype=np.float32),
        w3=rng.normal(0, 0.05, (64, 48, 3, 3)).astype(np.float32),
        b3=np.zeros((64,), dtype=np.float32),
        fc1_w=rng.normal(0, 0.05, (96, 131)).astype(np.float32),
        fc1_b=np.zeros((96,), dtype=np.float32),
        fc2_w=rng.normal(0, 0.05, (len(CLASSES), 96)).astype(np.float32),
        fc2_b=np.zeros((len(CLASSES),), dtype=np.float32),
    )


class TestSyntheticVectorAndGlyphPipeline(unittest.TestCase):
    def test_scanned_raster_pdf_abstains_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            img_path = Path(td) / "scan.png"
            pdf_path = Path(td) / "scan.pdf"
            weights_path = Path(td) / "w.npz"
            _save_dummy_weights(weights_path)

            Image.new("L", (200, 200), 240).save(img_path)
            doc = pymupdf.open()
            page = doc.new_page(width=612, height=792)
            page.insert_image(pymupdf.Rect(0, 0, 612, 792), filename=str(img_path))
            doc.save(str(pdf_path))
            doc.close()

            cad = extract_page_cad_structure(pdf_path, page_index=0)
            self.assertEqual(cad["status"], "SCANNED_RASTER")

            dec = Stage3GlyphDecoder(weights_path)
            res = analyze_blueprint_page(pdf_path, 0, dec, tmp_dir=td)
            self.assertEqual(res["status"], "ABSTAIN_SCANNED_RASTER")

    def test_vector_tick_chain_and_stacked_fraction_scale_fusion(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pdf_path = Path(td) / "synth_ticks.pdf"
            weights_path = Path(td) / "w.npz"
            _save_dummy_weights(weights_path)

            doc = pymupdf.open()
            page = doc.new_page(width=792, height=612)
            shape = page.new_shape()
            # Draw horizontal dimension line from x=100 to x=460 at y=100 with 3 filled 45-deg ticks
            shape.draw_line(pymupdf.Point(100, 100), pymupdf.Point(460, 100))
            shape.finish(color=(0, 0, 0), width=0.5)
            for tx in (100.0, 280.0, 460.0):
                sh_t = page.new_shape()
                sh_t.draw_polyline([
                    pymupdf.Point(tx - 2.5, 102.5),
                    pymupdf.Point(tx + 2.5, 97.5),
                    pymupdf.Point(tx + 3.0, 98.0),
                    pymupdf.Point(tx - 2.0, 103.0),
                ])
                sh_t.finish(fill=(0, 0, 0), closePath=True)
                sh_t.commit()
            # Draw a stacked-fraction bar next to live text 'SCALE: 14"=1\'-0"'
            bar = page.new_shape()
            bar.draw_line(pymupdf.Point(145, 560), pymupdf.Point(153, 560))
            bar.finish(color=(0, 0, 0), width=0.5)
            bar.commit()
            shape.commit()
            page.insert_text(pymupdf.Point(100, 564), 'SCALE: 14"=1\'-0"', fontsize=10)
            doc.save(str(pdf_path))
            doc.close()

            cad = extract_page_cad_structure(pdf_path, page_index=0)
            self.assertEqual(cad["status"], "VECTOR_CAD")
            self.assertEqual(cad["tick_count"], 3)
            self.assertEqual(len(cad["dim_spans"]), 2)
            self.assertEqual(cad["fraction_fixes"], 1)

            tb = extract_title_block_scale_and_type(pdf_path, 0, cad["live_tokens"], tmp_dir=td)
            self.assertIsNotNone(tb["scale_info"])
            self.assertEqual(tb["scale_info"]["canonical"], '1/4"=1\'-0"')

            dec = Stage3GlyphDecoder(weights_path)
            x_img = np.zeros((4, 1, 32, 32), dtype=np.float32)
            x_geo = np.zeros((4, 3), dtype=np.float32)
            logits = dec._forward_batch(x_img, x_geo)
            self.assertEqual(logits.shape, (4, len(CLASSES)))

    def test_synthetic_char_cnn_dataset_generator(self) -> None:
        imgs, geos, labels = generate_dataset(n_samples=32, seed=42, ttfs=[])
        self.assertEqual(imgs.shape, (32, 1, 32, 32))
        self.assertEqual(geos.shape, (32, 3))
        self.assertEqual(labels.shape, (32,))
        self.assertTrue(int(labels.min()) >= 0 and int(labels.max()) < len(CLASSES))


if __name__ == "__main__":
    unittest.main()
