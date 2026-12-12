"""Stroke-order- and seam-invariant 2D CAD glyph and title-block decoder.

Enforces strict independence: text decoding never inspects span length or page scale.
Uses fused pure-NumPy BLAS inference on `CharCNN32` weights trained solely on synthetic CAD glyphs.
Zero network calls, zero bare asserts, zero hardcoded host paths.
"""
from __future__ import annotations

import math
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
import pymupdf

from blueprint_engine.parsers import (
    EXACT_UNREDUCED_SCALES,
    STANDARD_ARCH_SCALES_Q,
    parse_dimension_exact_q,
    parse_scale_exact_q,
)

CLASSES = (
    "0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
    "x", "/", "+",
    "1/2", "1/4", "3/4", "1/8", "3/8", "5/8", "7/8",
    "NON_DIGIT",
)
FRACTION_CLASSES = frozenset(("1/2", "1/4", "3/4", "1/8", "3/8", "5/8", "7/8"))
DIGIT_SET = frozenset("0123456789")

__all__ = [
    "CLASSES",
    "EXACT_UNREDUCED_SCALES",
    "FRACTION_CLASSES",
    "STANDARD_ARCH_SCALES_Q",
    "Stage3GlyphDecoder",
    "extract_cover_sheet_areas",
    "extract_title_block_scale_and_type",
    "parse_dimension_exact_q",
    "parse_scale_exact_q",
]


def _glyph_to_uv_items(
    g: dict[str, Any], orient: int, page_rot: int = 0
) -> tuple[tuple[float, float, float, float], list[tuple[str, Any]]]:
    """Transform a glyph's rect and vector items into horizontal reading order (u, v)."""
    x0, y0, x1, y1 = g["rect"]
    if page_rot == 270:
        if orient == 90:
            uv_rect = (y0, -x1, y1, -x0)

            def _pt(px: float, py: float) -> tuple[float, float]:
                return (py, -px)
        else:
            uv_rect = (x0, y0, x1, y1)

            def _pt(px: float, py: float) -> tuple[float, float]:
                return (px, py)
    else:
        if orient == 0:
            uv_rect = (x0, y0, x1, y1)

            def _pt(px: float, py: float) -> tuple[float, float]:
                return (px, py)
        else:
            uv_rect = (-y1, x0, -y0, x1)

            def _pt(px: float, py: float) -> tuple[float, float]:
                return (-py, px)

    uv_items: list[tuple[str, Any]] = []
    for it in g["items"]:
        op = it[0]
        if op == "l":
            p0, p1 = it[1], it[2]
            uv_items.append(("l", _pt(float(p0[0]), float(p0[1])), _pt(float(p1[0]), float(p1[1]))))
        elif op == "c":
            pts = [_pt(float(p[0]), float(p[1])) for p in it[1:5]]
            uv_items.append(("c", pts[0], pts[1], pts[2], pts[3]))
        elif op == "re":
            r = it[1]
            a = _pt(float(r[0]), float(r[1]))
            b = _pt(float(r[2]), float(r[3]))
            uv_items.append(("re", (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))))
    return uv_rect, uv_items


def _segment_label_into_tokens(
    glyphs: list[dict[str, Any]],
    indices: list[int],
    orient: int,
    page_rot: int = 0,
) -> list[dict[str, Any]]:
    """Segment an isolated dimension string's vector paths into character and punctuation tokens."""
    if not indices:
        return []

    raw_parts: list[dict[str, Any]] = []
    for idx in indices:
        g = glyphs[idx]
        (u0, v0, u1, v1), uv_items = _glyph_to_uv_items(g, orient, page_rot=page_rot)
        raw_parts.append(
            {
                "u0": u0,
                "v0": v0,
                "u1": u1,
                "v1": v1,
                "sw": g["sw"],
                "is_fill": g["is_fill"],
                "items": uv_items,
            }
        )

    tall_parts = [p for p in raw_parts if (p["v1"] - p["v0"]) >= 2.2]
    if len(tall_parts) >= 2:
        hs = sorted(p["v1"] - p["v0"] for p in tall_parts)
        med_h = hs[len(hs) // 2]
        reg = [p for p in tall_parts if 0.70 * med_h <= (p["v1"] - p["v0"]) <= 1.25 * med_h]
        if reg:
            v0s = sorted(p["v0"] for p in reg)
            v1s = sorted(p["v1"] for p in reg)
            v_min = v0s[len(v0s) // 2]
            v_max = v1s[len(v1s) // 2]
        else:
            v_min = min(p["v0"] for p in raw_parts)
            v_max = max(p["v1"] for p in raw_parts)
    else:
        v_min = min(p["v0"] for p in raw_parts)
        v_max = max(p["v1"] for p in raw_parts)
    line_h = max(2.2, v_max - v_min)

    punct_tokens: list[dict[str, Any]] = []
    body_parts: list[dict[str, Any]] = []

    for p in raw_parts:
        w = p["u1"] - p["u0"]
        h = p["v1"] - p["v0"]
        vc_rel = (0.5 * (p["v0"] + p["v1"]) - v_min) / line_h
        v0_rel = (p["v0"] - v_min) / line_h
        v1_rel = (p["v1"] - v_min) / line_h
        items = p["items"]
        is_vert_straight = (
            1 <= len(items) <= 2
            and all(
                it[0] == "l" and abs(it[2][0] - it[1][0]) <= max(0.38, 0.42 * abs(it[2][1] - it[1][1]))
                for it in items
            )
        )
        is_horiz_straight = (
            1 <= len(items) <= 2
            and all(
                it[0] == "l" and abs(it[2][1] - it[1][1]) <= max(0.35, 0.35 * abs(it[2][0] - it[1][0]))
                for it in items
            )
        )
        if is_vert_straight and h <= 0.44 * line_h and -0.20 <= v0_rel <= 0.35 and v1_rel <= 0.56 and w <= 0.25 * line_h:
            punct_tokens.append({"kind": "TICK", "u0": p["u0"], "u1": p["u1"], "v0": p["v0"], "v1": p["v1"], "parts": [p]})
        elif is_horiz_straight and h <= 0.34 * line_h and 0.24 <= vc_rel <= 0.78 and w >= 0.18 * line_h and w >= max(h, 0.08) * 1.50:
            punct_tokens.append({"kind": "DASH", "u0": p["u0"], "u1": p["u1"], "v0": p["v0"], "v1": p["v1"], "parts": [p]})
        elif vc_rel >= 0.72 and w <= 0.22 * line_h and h <= 0.22 * line_h and len(items) <= 2:
            punct_tokens.append({"kind": "DOT", "u0": p["u0"], "u1": p["u1"], "v0": p["v0"], "v1": p["v1"], "parts": [p]})
        else:
            body_parts.append(p)

    kept_punct: list[dict[str, Any]] = []
    for pt in punct_tokens:
        if pt["kind"] == "DASH":
            pt_w = max(0.1, pt["u1"] - pt["u0"])
            overlaps_body = any(
                (min(pt["u1"], bp["u1"]) - max(pt["u0"], bp["u0"])) >= 0.35 * pt_w
                for bp in body_parts
            )
            if overlaps_body:
                body_parts.extend(pt["parts"])
                continue
        elif pt["kind"] == "TICK":
            touches_body = any(
                (pt["u0"] <= bp["u1"] + 0.32 and pt["u1"] >= bp["u0"] - 0.32 and pt["v0"] <= bp["v1"] + 0.32 and pt["v1"] >= bp["v0"] - 0.32)
                for bp in body_parts
            )
            if touches_body:
                body_parts.extend(pt["parts"])
                continue
        kept_punct.append(pt)

    kept_punct.sort(key=lambda t: t["u0"])
    merged_punct: list[dict[str, Any]] = []
    i = 0
    while i < len(kept_punct):
        cur = kept_punct[i]
        if cur["kind"] == "DASH":
            u0, u1, v0, v1 = cur["u0"], cur["u1"], cur["v0"], cur["v1"]
            parts = list(cur["parts"])
            j = i + 1
            while j < len(kept_punct) and kept_punct[j]["kind"] == "DASH" and kept_punct[j]["u0"] <= u1 + 0.12 * line_h:
                u1 = max(u1, kept_punct[j]["u1"])
                v0 = min(v0, kept_punct[j]["v0"])
                v1 = max(v1, kept_punct[j]["v1"])
                parts.extend(kept_punct[j]["parts"])
                j += 1
            merged_punct.append({"kind": "PUNCT", "char": "-", "u0": u0, "u1": u1, "v0": v0, "v1": v1, "parts": parts})
            i = j
        elif cur["kind"] == "TICK":
            u0, u1, v0, v1 = cur["u0"], cur["u1"], cur["v0"], cur["v1"]
            parts = list(cur["parts"])
            cnt = 1
            j = i + 1
            while j < len(kept_punct) and kept_punct[j]["kind"] == "TICK" and kept_punct[j]["u0"] - u1 <= 0.36 * line_h:
                if kept_punct[j]["u0"] - u1 > 0.06 * line_h or (kept_punct[j]["u1"] - u0) >= 0.12 * line_h:
                    cnt += 1
                u1 = max(u1, kept_punct[j]["u1"])
                v0 = min(v0, kept_punct[j]["v0"])
                v1 = max(v1, kept_punct[j]["v1"])
                parts.extend(kept_punct[j]["parts"])
                j += 1
            ch = '"' if cnt >= 2 else "'"
            merged_punct.append({"kind": "PUNCT", "char": ch, "u0": u0, "u1": u1, "v0": v0, "v1": v1, "parts": parts})
            i = j
        else:
            merged_punct.append({"kind": "PUNCT", "char": ".", "u0": cur["u0"], "u1": cur["u1"], "v0": cur["v0"], "v1": cur["v1"], "parts": cur["parts"]})
            i += 1

    body_parts.sort(key=lambda p: (p["u0"], p["v0"]))
    char_cols: list[dict[str, Any]] = []
    for p in body_parts:
        placed = False
        pw = max(0.05, p["u1"] - p["u0"])
        for col in reversed(char_cols):
            ov = min(p["u1"], col["u1"]) - max(p["u0"], col["u0"])
            col_w = max(0.05, col["u1"] - col["u0"])
            if ov >= -0.02 * line_h:
                both_wide = pw >= 0.42 * line_h and col_w >= 0.42 * line_h
                if (not both_wide) or (ov >= 0.14 * min(pw, col_w)):
                    col["parts"].append(p)
                    col["u0"] = min(col["u0"], p["u0"])
                    col["u1"] = max(col["u1"], p["u1"])
                    col["v0"] = min(col["v0"], p["v0"])
                    col["v1"] = max(col["v1"], p["v1"])
                    placed = True
                    break
        if not placed:
            char_cols.append(
                {
                    "kind": "CHAR",
                    "u0": p["u0"],
                    "u1": p["u1"],
                    "v0": p["v0"],
                    "v1": p["v1"],
                    "parts": [p],
                    "line_h": line_h,
                    "v_min": v_min,
                }
            )

    foot_u_positions = [pt["u1"] for pt in merged_punct if pt["char"] in ("'", "-")]
    first_foot_u = min(foot_u_positions) if foot_u_positions else None

    expanded_cols: list[dict[str, Any]] = []
    for col in char_cols:
        parts = col["parts"]
        col_h = col["v1"] - col["v0"]
        after_foot = first_foot_u is not None and col["u0"] > first_foot_u
        if (after_foot or col_h >= 1.32 * line_h) and len(parts) >= 2 and col_h >= 1.26 * line_h:
            col_mid = 0.5 * (col["v0"] + col["v1"])
            bars = [
                p for p in parts
                if (p["v1"] - p["v0"]) <= 0.24 * col_h
                and abs(0.5 * (p["v0"] + p["v1"]) - col_mid) <= 0.18 * col_h
                and len(p["items"]) <= 2
            ]
            rem = [p for p in parts if p not in bars]
            top_p = [p for p in rem if 0.5 * (p["v0"] + p["v1"]) < col_mid]
            bot_p = [p for p in rem if 0.5 * (p["v0"] + p["v1"]) >= col_mid]
            if top_p and bot_p:
                tu0, tu1 = min(p["u0"] for p in top_p), max(p["u1"] for p in top_p)
                tv0, tv1 = min(p["v0"] for p in top_p), max(p["v1"] for p in top_p)
                bu0, bu1 = min(p["u0"] for p in bot_p), max(p["u1"] for p in bot_p)
                bv0, bv1 = min(p["v0"] for p in bot_p), max(p["v1"] for p in bot_p)
                if bv0 >= tv1 - 0.12 * col_h:
                    expanded_cols.append({"kind": "CHAR", "u0": tu0, "u1": tu1, "v0": tv0, "v1": tv1, "parts": top_p, "line_h": line_h, "v_min": v_min, "is_frac_num": True, "order_u": col["u0"] - 0.02})
                    expanded_cols.append({"kind": "PUNCT", "char": "/", "u0": col["u0"], "u1": col["u1"], "v0": tv1, "v1": bv0, "parts": bars, "order_u": col["u0"]})
                    expanded_cols.append({"kind": "CHAR", "u0": bu0, "u1": bu1, "v0": bv0, "v1": bv1, "parts": bot_p, "line_h": line_h, "v_min": v_min, "is_frac_den": True, "order_u": col["u0"] + 0.02})
                    continue
        col["order_u"] = col["u0"]
        expanded_cols.append(col)

    for pt in merged_punct:
        pt["order_u"] = pt["u0"]

    all_tokens = expanded_cols + merged_punct
    all_tokens.sort(key=lambda t: t["order_u"])
    return all_tokens


def _rasterize_char_cell_32(tok: dict[str, Any]) -> tuple[np.ndarray, tuple[float, float, float]]:
    """Render an isolated character's vector paths onto a 32x32 anti-aliased float32 bitmap."""
    u0, u1, v0, v1 = tok["u0"], tok["u1"], tok["v0"], tok["v1"]
    bw = max(0.05, u1 - u0)
    bh = max(0.05, v1 - v0)
    line_h = max(1.0, tok["line_h"])
    v_min = tok["v_min"]

    aspect = max(0.08, min(bw / bh, 4.0))
    if tok.get("is_frac_num") or tok.get("is_frac_den"):
        rel_h = 0.88
        vc_rel = 0.50
    else:
        rel_h = max(0.10, min(bh / line_h, 1.5))
        vc_rel = max(0.0, min((0.5 * (v0 + v1) - v_min) / line_h, 1.0))

    hi = 128
    pad = 14.0
    scale = (hi - 2.0 * pad) / max(bw, bh)
    ox = (hi - bw * scale) * 0.5 - u0 * scale
    oy = (hi - bh * scale) * 0.5 - v0 * scale

    img = Image.new("L", (hi, hi), 0)
    draw = ImageDraw.Draw(img)

    for p in tok["parts"]:
        raw_sw = p["sw"] if p["sw"] > 0.05 else 0.42
        sw_px = max(4, min(14, int(round(raw_sw * scale * 0.80))))
        r_cap = sw_px * 0.42
        is_fill = p["is_fill"]
        poly_pts: list[tuple[float, float]] = []

        for it in p["items"]:
            op = it[0]
            if op == "l":
                ax, ay = it[1][0] * scale + ox, it[1][1] * scale + oy
                bx, by = it[2][0] * scale + ox, it[2][1] * scale + oy
                if is_fill:
                    poly_pts.extend([(ax, ay), (bx, by)])
                else:
                    draw.line([(ax, ay), (bx, by)], fill=255, width=sw_px)
                    draw.ellipse([ax - r_cap, ay - r_cap, ax + r_cap, ay + r_cap], fill=255)
                    draw.ellipse([bx - r_cap, by - r_cap, bx + r_cap, by + r_cap], fill=255)
            elif op == "c":
                p0, p1, p2, p3 = it[1], it[2], it[3], it[4]
                pts: list[tuple[float, float]] = []
                for k in range(13):
                    t = k / 12.0
                    mt = 1.0 - t
                    px = (mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]) * scale + ox
                    py = (mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]) * scale + oy
                    pts.append((px, py))
                if is_fill:
                    poly_pts.extend(pts)
                else:
                    draw.line(pts, fill=255, width=sw_px, joint="curve")
            elif op == "re":
                rx0, ry0, rx1, ry1 = it[1]
                ax, bx = sorted((rx0 * scale + ox, rx1 * scale + ox))
                ay, by = sorted((ry0 * scale + oy, ry1 * scale + oy))
                if is_fill:
                    draw.rectangle([ax, ay, bx, by], fill=255)
                else:
                    draw.rectangle([ax, ay, bx, by], outline=255, width=sw_px)

        if is_fill and len(poly_pts) >= 3:
            draw.polygon(poly_pts, fill=255)

    small = img.resize((32, 32), Image.Resampling.LANCZOS)
    arr = np.asarray(small, dtype=np.float32) / 255.0
    return arr, (math.log(aspect), rel_h, vc_rel)


def _gelu_np(x: np.ndarray) -> np.ndarray:
    """Fast GELU approximation in pure NumPy."""
    return 0.5 * x * (1.0 + np.tanh(0.7978845608028654 * (x + 0.044715 * x * x * x)))


def _conv3x3_pad1_maxpool2_np(x: np.ndarray, w: np.ndarray, b: np.ndarray) -> np.ndarray:
    """BLAS-accelerated Conv2d(k=3, pad=1) + GELU + MaxPool2d(2) in pure NumPy."""
    n, cin, h, wi = x.shape
    cout = w.shape[0]
    xp = np.pad(x, ((0, 0), (0, 0), (1, 1), (1, 1)), mode="constant")
    s0, s1, s2, s3 = xp.strides
    cols = np.lib.stride_tricks.as_strided(
        xp,
        shape=(n, h, wi, cin, 3, 3),
        strides=(s0, s2, s3, s1, s2, s3),
    ).reshape(n * h * wi, cin * 9)
    w_mat = w.reshape(cout, cin * 9).T
    out = (cols @ w_mat + b).reshape(n, h, wi, cout)
    out = _gelu_np(out)
    out = out.reshape(n, h // 2, 2, wi // 2, 2, cout).max(axis=(2, 4))
    return np.ascontiguousarray(out.transpose(0, 3, 1, 2))


class Stage3GlyphDecoder:
    """Pure-NumPy BLAS CPU decoder using fused Conv+BN weights trained on synthetic CAD glyphs."""

    def __init__(self, weights_path: str | Path) -> None:
        with np.load(str(weights_path)) as data:
            self.w1 = data["w1"].astype(np.float32)
            self.b1 = data["b1"].astype(np.float32)
            self.w2 = data["w2"].astype(np.float32)
            self.b2 = data["b2"].astype(np.float32)
            self.w3 = data["w3"].astype(np.float32)
            self.b3 = data["b3"].astype(np.float32)
            self.fc1_w = data["fc1_w"].astype(np.float32).T  # (131, 96)
            self.fc1_b = data["fc1_b"].astype(np.float32)
            self.fc2_w = data["fc2_w"].astype(np.float32).T  # (96, 21)
            self.fc2_b = data["fc2_b"].astype(np.float32)

    def _forward_batch(self, x_img: np.ndarray, x_geo: np.ndarray) -> np.ndarray:
        f = _conv3x3_pad1_maxpool2_np(x_img, self.w1, self.b1)
        f = _conv3x3_pad1_maxpool2_np(f, self.w2, self.b2)
        f = _conv3x3_pad1_maxpool2_np(f, self.w3, self.b3)
        avg_p = f.mean(axis=(2, 3))
        max_p = f.max(axis=(2, 3))
        feat = np.concatenate([avg_p, max_p, x_geo], axis=1)
        h = _gelu_np(feat @ self.fc1_w + self.fc1_b)
        return h @ self.fc2_w + self.fc2_b

    def decode_dim_spans(self, cad_data: dict[str, Any]) -> dict[str, Any]:
        """Decode all labeled tick-to-tick dimension spans on a page in a single CPU batch.

        Strict independence: never inspects `span['len_pt']` or any page scale.
        """
        t0 = time.perf_counter()
        glyphs = cad_data.get("glyphs") or ()
        dim_spans = cad_data.get("dim_spans") or ()

        span_token_lists: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        cell_imgs: list[np.ndarray] = []
        cell_geos: list[tuple[float, float, float]] = []
        cell_refs: list[tuple[int, int]] = []

        page_rot = int(cad_data.get("page_rotation", 0))
        for sp in dim_spans:
            idxs = sp.get("label_glyph_indices") or []
            if not idxs:
                span_token_lists.append((sp, []))
                continue
            toks = _segment_label_into_tokens(glyphs, idxs, int(sp["orient"]), page_rot=page_rot)
            has_unit_punct = any(t["kind"] == "PUNCT" and t["char"] in ("'", '"', "-") for t in toks)
            n_chars = sum(1 for t in toks if t["kind"] == "CHAR")
            if len(toks) > 11 or (not has_unit_punct and n_chars > 3):
                span_token_lists.append((sp, []))
                continue
            s_idx = len(span_token_lists)
            span_token_lists.append((sp, toks))
            for t_idx, tok in enumerate(toks):
                if tok["kind"] == "CHAR":
                    arr, geo = _rasterize_char_cell_32(tok)
                    cell_imgs.append(arr)
                    cell_geos.append(geo)
                    cell_refs.append((s_idx, t_idx))

        t_rast = time.perf_counter()

        preds_by_ref: dict[tuple[int, int], tuple[str, float, float]] = {}
        glyph_consistency_conflicts = 0
        if cell_imgs:
            x_img = np.stack(cell_imgs, axis=0)[:, None, :, :].astype(np.float32)
            x_geo = np.asarray(cell_geos, dtype=np.float32)
            logits = self._forward_batch(x_img, x_geo)
            mx = logits.max(axis=1, keepdims=True)
            ex = np.exp(logits - mx)
            probs = ex / ex.sum(axis=1, keepdims=True)
            order = np.argsort(-probs, axis=1)
            top1_i = order[:, 0]
            top2_i = order[:, 1]
            top1_p = probs[np.arange(len(probs)), top1_i]
            top2_p = probs[np.arange(len(probs)), top2_i]
            margins = top1_p - top2_p

            flat = x_img.reshape(len(cell_imgs), -1)
            norms = np.linalg.norm(flat, axis=1, keepdims=True) + 1e-6
            emb = flat / norms
            digit_idxs = np.flatnonzero(top1_i < 10)
            if 2 <= len(digit_idxs) <= 1200:
                sub_emb = emb[digit_idxs]
                sim = sub_emb @ sub_emb.T
                np.fill_diagonal(sim, 0.0)
                sub_cls = top1_i[digit_idxs]
                hi_i, hi_j = np.where(sim >= 0.975)
                for a, b in zip(hi_i.tolist(), hi_j.tolist()):
                    if a < b and sub_cls[a] != sub_cls[b]:
                        glyph_consistency_conflicts += 1

            for k, ref in enumerate(cell_refs):
                preds_by_ref[ref] = (CLASSES[int(top1_i[k])], float(top1_p[k]), float(margins[k]))

        t_inf = time.perf_counter()

        decoded_spans: list[dict[str, Any]] = []
        for s_idx, (sp, toks) in enumerate(span_token_lists):
            if not toks:
                decoded_spans.append(
                    {
                        **sp,
                        "decoded_text": "",
                        "min_conf": 0.0,
                        "mean_conf": 0.0,
                        "min_margin": 0.0,
                        "parsed_dim": None,
                        "decode_status": "UNLABELED",
                    }
                )
                continue

            chars: list[str] = []
            confs: list[float] = []
            margins_l: list[float] = []
            has_non_digit = False
            prev_u1: float | None = None
            line_h = max(2.0, max(t["v1"] for t in toks) - min(t["v0"] for t in toks))

            for t_idx, tok in enumerate(toks):
                if tok.get("is_frac_num") and chars and chars[-1] in DIGIT_SET:
                    chars.append(" ")
                elif prev_u1 is not None and (tok["u0"] - prev_u1) >= 0.45 * line_h and chars and chars[-1] not in ("-", "'", "/", " "):
                    chars.append(" ")
                if tok["kind"] == "PUNCT":
                    chars.append(tok["char"])
                    confs.append(0.995)
                    margins_l.append(0.99)
                else:
                    ch, p1, mg = preds_by_ref[(s_idx, t_idx)]
                    if ch == "NON_DIGIT":
                        has_non_digit = True
                        chars.append("?")
                    elif ch in FRACTION_CLASSES:
                        if chars and chars[-1] in DIGIT_SET:
                            chars.append(" ")
                        chars.append(ch)
                    else:
                        chars.append(ch)
                    confs.append(p1)
                    margins_l.append(mg)
                prev_u1 = tok["u1"]

            raw_str = "".join(chars).strip()
            raw_str = re.sub(r"\s*(['\"-])\s*", r"\1", raw_str)
            raw_str = re.sub(r"\s*/\s*", "/", raw_str)

            min_c = min(confs) if confs else 0.0
            mean_c = sum(confs) / len(confs) if confs else 0.0
            min_m = min(margins_l) if margins_l else 0.0

            parsed = None if has_non_digit else parse_dimension_exact_q(raw_str)
            if has_non_digit:
                dstatus = "NON_DIM_TEXT"
            elif parsed is None:
                dstatus = "UNPARSEABLE_DIM"
            elif min_c >= 0.70 and min_m >= 0.22:
                dstatus = "PARSED_DIM"
            elif min_c >= 0.38 and mean_c >= 0.75:
                dstatus = "PARSED_DIM_TIER2"
            else:
                dstatus = "LOW_CONF_DIM"

            decoded_spans.append(
                {
                    **sp,
                    "decoded_text": raw_str,
                    "min_conf": round(min_c, 4),
                    "mean_conf": round(mean_c, 4),
                    "min_margin": round(min_m, 4),
                    "parsed_dim": parsed,
                    "decode_status": dstatus,
                }
            )

        t_end = time.perf_counter()
        return {
            "decoded_spans": decoded_spans,
            "n_chars_decoded": len(cell_imgs),
            "glyph_consistency_conflicts": glyph_consistency_conflicts,
            "raster_ms": round((t_rast - t0) * 1000.0, 1),
            "inference_ms": round((t_inf - t_rast) * 1000.0, 1),
            "decode_total_ms": round((t_end - t0) * 1000.0, 1),
        }


def _classify_sheet_type(text: str) -> str:
    u = text.upper()
    if "MAIN FLOOR" in u or "GROUND FLOOR" in u or "FIRST FLOOR" in u:
        return "MAIN_FLOOR_PLAN"
    if "SECOND FLOOR" in u or "UPPER FLOOR" in u:
        return "SECOND_FLOOR_PLAN"
    if "BASEMENT" in u or "FOUNDATION" in u:
        return "FOUNDATION_OR_BASEMENT"
    if "ELEVATION" in u:
        return "ELEVATION"
    if "SECTION" in u:
        return "SECTION"
    if "ROOF PLAN" in u:
        return "ROOF_PLAN"
    if "AREA CALC" in u or "DRAWING LIST" in u or "COVER" in u:
        return "COVER_SHEET"
    if "FLOOR PLAN" in u:
        return "FLOOR_PLAN"
    return "UNKNOWN"


def extract_title_block_scale_and_type(
    pdf_path: str | Path,
    page_index: int,
    live_tokens: list[dict[str, Any]],
    tmp_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Extract sheet title, architectural scale, and NTS flag from live text or title-block strip."""
    t0 = time.perf_counter()
    live_scales: list[dict[str, Any]] = []
    live_titles: list[str] = []
    for tok in live_tokens:
        txt = tok["text"]
        ps = parse_scale_exact_q(txt)
        if ps is not None:
            live_scales.append({**ps, "source": "live_truetype", "bbox": tok["bbox"]})
        if any(k in txt.upper() for k in ("FLOOR PLAN", "FOUNDATION", "ELEVATION", "SECTION", "ROOF PLAN", "AREA CALC")):
            live_titles.append(txt)

    if live_scales:
        valid = [s for s in live_scales if s["status"] == "VALID_SCALE"]
        chosen = valid[0] if valid else live_scales[0]
        return {
            "scale_info": chosen,
            "all_scales": live_scales,
            "sheet_type": _classify_sheet_type(" ".join(live_titles)),
            "source": "live_truetype",
            "title_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }

    doc = pymupdf.open(str(pdf_path))
    try:
        pg = doc[page_index]
        pw, ph = float(pg.rect.width), float(pg.rect.height)
        if pw > 1200 or ph > 1400:
            clips = [pymupdf.Rect(pw * 0.72, ph * 0.82, pw, ph), pymupdf.Rect(0, ph * 0.92, pw, ph)]
        else:
            clips = [pymupdf.Rect(pw * 0.34, ph * 0.915, pw * 0.78, ph), pymupdf.Rect(0, ph * 0.915, pw, ph)]

        ocr_lines: list[str] = []
        parsed_scale = None
        tess_env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
        td_arg = str(tmp_dir) if tmp_dir is not None else None
        with tempfile.TemporaryDirectory(dir=td_arg) as td:
            for ci, clip in enumerate(clips):
                pix = pg.get_pixmap(clip=clip, dpi=240)
                png = Path(td) / f"tb_{ci}.png"
                pix.save(str(png))
                try:
                    proc = subprocess.run(
                        ["tesseract", str(png), "stdout", "--psm", "6"],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        env=tess_env,
                    )
                except FileNotFoundError:
                    break
                if proc.returncode == 0:
                    ocr_lines.extend(ln.strip() for ln in proc.stdout.splitlines() if ln.strip())
                parsed_scale = parse_scale_exact_q("\n".join(ocr_lines))
                if parsed_scale is not None:
                    break
    finally:
        doc.close()

    joined = "\n".join(ocr_lines)
    if parsed_scale is None:
        parsed_scale = parse_scale_exact_q(joined)
    sheet_type = _classify_sheet_type(joined)
    return {
        "scale_info": parsed_scale,
        "all_scales": [parsed_scale] if parsed_scale else [],
        "sheet_type": sheet_type,
        "source": "title_block_strip_ocr",
        "title_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


def extract_cover_sheet_areas(
    pdf_path: str | Path,
    page_index: int = 0,
    tmp_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Extract numeric cover-sheet area summary with exact integer sum-closure check."""
    t0 = time.perf_counter()
    doc = pymupdf.open(str(pdf_path))
    try:
        pg = doc[page_index]
        pw, ph = float(pg.rect.width), float(pg.rect.height)
        clip = pymupdf.Rect(0, 0, pw, ph * 0.89)
        tess_env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
        td_arg = str(tmp_dir) if tmp_dir is not None else None
        txt = ""
        with tempfile.TemporaryDirectory(dir=td_arg) as td:
            pix = pg.get_pixmap(clip=clip, dpi=220)
            png = Path(td) / "cover.png"
            pix.save(str(png))
            try:
                proc = subprocess.run(
                    ["tesseract", str(png), "stdout", "--psm", "6"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    env=tess_env,
                )
                txt = proc.stdout if proc.returncode == 0 else ""
            except FileNotFoundError:
                txt = ""
    finally:
        doc.close()

    areas: dict[str, list[int]] = {
        "total_net_sqft": [],
        "main_floor_sqft": [],
        "second_floor_sqft": [],
        "front_porch_sqft": [],
        "rear_deck_sqft": [],
    }
    for line in txt.splitlines():
        u = line.upper()
        nums = [int(n.replace(",", "")) for n in re.findall(r"\b(\d{2,4}(?:,\d{3})?)\b", line)]
        if not nums:
            continue
        if "TOTAL" in u and ("AREA" in u or "NET" in u or "SQ" in u):
            areas["total_net_sqft"].extend(n for n in nums if 400 <= n <= 9000)
        elif ("MAIN FLOOR" in u or "GROUND FLOOR" in u or "FIRST FLOOR" in u) and (
            "AREA" in u or "SQ" in u or any(300 <= n <= 5000 for n in nums)
        ):
            areas["main_floor_sqft"].extend(n for n in nums if 300 <= n <= 5000)
        elif ("SECOND FLOOR" in u or "UPPER FLOOR" in u) and (
            "AREA" in u or "SQ" in u or any(300 <= n <= 5000 for n in nums)
        ):
            areas["second_floor_sqft"].extend(n for n in nums if 300 <= n <= 5000)
        elif "PORCH" in u and ("AREA" in u or "SQ" in u or any(10 <= n <= 800 for n in nums)):
            areas["front_porch_sqft"].extend(n for n in nums if 10 <= n <= 800)
        elif ("DECK" in u or "BALCONY" in u) and ("AREA" in u or "SQ" in u or any(10 <= n <= 800 for n in nums)):
            areas["rear_deck_sqft"].extend(n for n in nums if 10 <= n <= 800)

    sum_closed = False
    for t in areas["total_net_sqft"]:
        for m in areas["main_floor_sqft"]:
            for s in areas["second_floor_sqft"]:
                if m + s == t:
                    sum_closed = True
    return {
        "areas": {k: sorted(set(v)) for k, v in areas.items()},
        "area_sum_closed": sum_closed,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }
