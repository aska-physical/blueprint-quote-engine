"""Fast local CAD vector, 45-degree architectural tick-mark, and dimension-chain extractor.

Zero network calls, zero client-specific strings, zero bare asserts.
"""
from __future__ import annotations

import math
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf


def _color_tag(color: Any) -> str:
    if not color or len(color) < 3:
        return "black"
    r, g, b = float(color[0]), float(color[1]), float(color[2])
    if r > 0.65 and g < 0.30 and b < 0.30:
        return "red_markup"
    if b > 0.55 and r < 0.35 and g < 0.45:
        return "blue"
    if r > 0.72 and g > 0.72 and b > 0.72:
        return "light_gray"
    return "black"


def _is_45deg_tick(d: dict[str, Any], bw: float, bh: float) -> bool:
    """Detect 45-degree architectural dimension tick marks (filled slash)."""
    if bw < 1.6 or bh < 1.6 or bw > 9.0 or bh > 9.0:
        return False
    if abs(bw - bh) > 1.8:
        return False
    items = d.get("items") or ()
    if len(items) == 0 or len(items) > 8:
        return False
    has_fill = d.get("fill") is not None
    if has_fill:
        for it in items:
            if it[0] == "l":
                dx = abs(float(it[2][0]) - float(it[1][0]))
                dy = abs(float(it[2][1]) - float(it[1][1]))
                if dx >= 1.2 and dy >= 1.2 and 0.60 <= (dx / dy) <= 1.67:
                    return True
        return False
    return False


def _fuse_stacked_fractions_on_span(
    text: str,
    bbox: tuple[float, float, float, float],
    fraction_bars: list[tuple[float, float, float, float]],
) -> tuple[str, int]:
    """Repair stacked CAD fractions such as 'SCALE: 14\"=1'-0\"' -> 'SCALE: 1/4\"=1'-0\"'."""
    x0, y0, x1, y1 = bbox
    pad = 5.0
    has_bar = any(
        (bx0 >= x0 - pad and bx1 <= x1 + pad and by0 >= y0 - pad and by1 <= y1 + pad)
        for (bx0, by0, bx1, by1) in fraction_bars
    )
    if not has_bar:
        return text, 0

    fixes = 0
    scale_map = (
        (r'(SCALE\s*[:=]?\s*)112(\s*["\u201d]\s*=\s*1)', r"\g<1>1-1/2\g<2>"),
        (r'(SCALE\s*[:=]?\s*)14(\s*["\u201d]\s*=\s*1)', r"\g<1>1/4\g<2>"),
        (r'(SCALE\s*[:=]?\s*)18(\s*["\u201d]\s*=\s*1)', r"\g<1>1/8\g<2>"),
        (r'(SCALE\s*[:=]?\s*)12(\s*["\u201d]\s*=\s*1)', r"\g<1>1/2\g<2>"),
        (r'(SCALE\s*[:=]?\s*)316(\s*["\u201d]\s*=\s*1)', r"\g<1>3/16\g<2>"),
        (r'(SCALE\s*[:=]?\s*)38(\s*["\u201d]\s*=\s*1)', r"\g<1>3/8\g<2>"),
        (r'(SCALE\s*[:=]?\s*)34(\s*["\u201d]\s*=\s*1)', r"\g<1>3/4\g<2>"),
        (r'(SCALE\s*[:=]?\s*)332(\s*["\u201d]\s*=\s*1)', r"\g<1>3/32\g<2>"),
        (r'(SCALE\s*[:=]?\s*)116(\s*["\u201d]\s*=\s*1)', r"\g<1>1/16\g<2>"),
    )
    out = text
    for pat, rep in scale_map:
        new_out, n = re.subn(pat, rep, out, flags=re.IGNORECASE)
        if n:
            out = new_out
            fixes += n
    return out, fixes


def _extract_live_text(
    page: pymupdf.Page,
    fraction_bars: list[tuple[float, float, float, float]],
) -> tuple[list[dict[str, Any]], int]:
    td = page.get_text("dict")
    tokens: list[dict[str, Any]] = []
    fixes = 0
    for b in td.get("blocks", ()):
        if b.get("type") != 0:
            continue
        for line in b.get("lines", ()):
            dx, dy = line.get("dir", (1.0, 0.0))
            ang = round(math.degrees(math.atan2(dy, dx)) % 360.0, 1)
            txt = "".join(sp.get("text", "") for sp in line.get("spans", ())).strip()
            if not txt:
                continue
            bbox = tuple(float(v) for v in line["bbox"])
            fixed, nfix = _fuse_stacked_fractions_on_span(txt, bbox, fraction_bars)
            fixes += nfix
            tokens.append(
                {
                    "text": fixed,
                    "bbox": [round(v, 2) for v in bbox],
                    "angle_deg": ang,
                    "fused": bool(nfix),
                }
            )
    return tokens, fixes


def _cluster_ticks_1d(vals: list[float], merge_tol: float = 2.0) -> list[float]:
    if not vals:
        return []
    sv = sorted(vals)
    out: list[float] = []
    acc = [sv[0]]
    for v in sv[1:]:
        if v - acc[-1] <= merge_tol:
            acc.append(v)
        else:
            out.append(sum(acc) / len(acc))
            acc = [v]
    out.append(sum(acc) / len(acc))
    return out


def _group_collinear_axis(
    raw_lines: list[tuple[float, float, float, float]],
    coord_tol: float = 0.85,
    max_bridge_gap: float = 52.0,
) -> list[tuple[float, float, float, float, list[tuple[float, float]]]]:
    """Group collinear segments (axis_coord, a, b, sw) into merged chains.

    Bridges gaps <= max_bridge_gap to handle DIMTAD=0 text-broken dimension lines.
    """
    if not raw_lines:
        return []
    raw_lines.sort(key=lambda r: (r[0], r[1]))
    coord_groups: list[list[tuple[float, float, float, float]]] = []
    cur: list[tuple[float, float, float, float]] = [raw_lines[0]]
    cur_c = raw_lines[0][0]
    for r in raw_lines[1:]:
        if abs(r[0] - cur_c) <= coord_tol:
            cur.append(r)
            cur_c = sum(x[0] for x in cur) / len(cur)
        else:
            coord_groups.append(cur)
            cur = [r]
            cur_c = r[0]
    coord_groups.append(cur)

    chains: list[tuple[float, float, float, float, list[tuple[float, float]]]] = []
    for grp in coord_groups:
        grp.sort(key=lambda r: r[1])
        merged_ivs: list[tuple[float, float, list[float]]] = []
        ca, cb, sws = grp[0][1], grp[0][2], [grp[0][3]]
        for _, a, b, sw in grp[1:]:
            if a <= cb + 1.2:
                cb = max(cb, b)
                sws.append(sw)
            else:
                merged_ivs.append((ca, cb, sws))
                ca, cb, sws = a, b, [sw]
        merged_ivs.append((ca, cb, sws))

        mean_c = sum(x[0] for x in grp) / len(grp)
        ch_a, ch_b = merged_ivs[0][0], merged_ivs[0][1]
        ch_sws = list(merged_ivs[0][2])
        ch_ivs = [(merged_ivs[0][0], merged_ivs[0][1])]
        for a, b, sw_list in merged_ivs[1:]:
            if a - ch_b <= max_bridge_gap:
                ch_b = max(ch_b, b)
                ch_sws.extend(sw_list)
                ch_ivs.append((a, b))
            else:
                ch_sws.sort()
                chains.append((mean_c, ch_a, ch_b, ch_sws[len(ch_sws) // 2], ch_ivs))
                ch_a, ch_b = a, b
                ch_sws = list(sw_list)
                ch_ivs = [(a, b)]
        ch_sws.sort()
        chains.append((mean_c, ch_a, ch_b, ch_sws[len(ch_sws) // 2], ch_ivs))
    return chains


class _GlyphSpatialGrid:
    """Vectorized NumPy bounding-box query over small glyph drawings."""

    def __init__(self, glyphs: list[dict[str, Any]]) -> None:
        self.glyphs = glyphs
        n = len(glyphs)
        if n == 0:
            self.cx = np.empty(0, dtype=np.float32)
            self.cy = np.empty(0, dtype=np.float32)
            self.ok = np.empty(0, dtype=np.bool_)
        else:
            cx = np.empty(n, dtype=np.float32)
            cy = np.empty(n, dtype=np.float32)
            ok = np.empty(n, dtype=np.bool_)
            for i, g in enumerate(glyphs):
                r = g["rect"]
                cx[i] = 0.5 * (r[0] + r[2])
                cy[i] = 0.5 * (r[1] + r[3])
                ok[i] = not (g["sw"] == 0.0 and not g["is_fill"])
            self.cx = cx
            self.cy = cy
            self.ok = ok

    def query(self, x0: float, y0: float, x1: float, y1: float) -> list[int]:
        if self.cx.size == 0:
            return []
        mask = self.ok & (self.cx >= x0) & (self.cx <= x1) & (self.cy >= y0) & (self.cy <= y1)
        return np.flatnonzero(mask).tolist()


def _select_best_label_cluster(
    glyphs: list[dict[str, Any]],
    cand_indices: list[int],
    orient: int,
    target_u: float,
    line_v: float,
    side_sign: int,
    span_len: float,
    sheet_scale: float = 1.0,
) -> tuple[list[int], tuple[float, float, float, float]] | None:
    """Isolate the single dimension string closest to a dimension span."""
    if not cand_indices:
        return None

    max_char_h = 10.5 * sheet_scale
    max_char_w = 12.5 * sheet_scale
    max_line_h = 9.5 * sheet_scale
    max_word_w = 52.0 * sheet_scale

    pts: list[tuple[float, float, float, float, int]] = []
    for idx in cand_indices:
        g = glyphs[idx]
        x0, y0, x1, y1 = g["rect"]
        if orient == 0:
            u0, u1, v0, v1 = x0, x1, y0, y1
        else:
            u0, u1, v0, v1 = -y1, -y0, x0, x1
        char_h = v1 - v0
        char_w = u1 - u0
        if char_h > max_char_h or char_w > max_char_w:
            continue
        pts.append((u0, u1, v0, v1, idx))

    if len(pts) < 2:
        return None

    pts.sort(key=lambda t: 0.5 * (t[2] + t[3]))
    v_bands: list[list[tuple[float, float, float, float, int]]] = []
    for item in pts:
        vc = 0.5 * (item[2] + item[3])
        placed = False
        for band in v_bands:
            b_v0 = min(x[2] for x in band)
            b_v1 = max(x[3] for x in band)
            b_h = max(3.0 * sheet_scale, b_v1 - b_v0)
            if (b_v0 - 0.35 * b_h) <= vc <= (b_v1 + 0.35 * b_h) and (max(b_v1, item[3]) - min(b_v0, item[2])) <= max_line_h:
                band.append(item)
                placed = True
                break
        if not placed:
            v_bands.append([item])

    best_word: tuple[float, list[int], tuple[float, float, float, float]] | None = None
    for band in v_bands:
        if len(band) < 2:
            continue
        band.sort(key=lambda t: t[0])
        b_v0 = min(x[2] for x in band)
        b_v1 = max(x[3] for x in band)
        line_h = max(2.8, b_v1 - b_v0)
        if line_h < 2.2 or line_h > max_line_h:
            continue
        max_gap = max(3.6 * sheet_scale, line_h * 0.98)

        words: list[list[tuple[float, float, float, float, int]]] = []
        w_cur = [band[0]]
        w_u1 = band[0][1]
        for item in band[1:]:
            if item[0] - w_u1 <= max_gap:
                w_cur.append(item)
                w_u1 = max(w_u1, item[1])
            else:
                words.append(w_cur)
                w_cur = [item]
                w_u1 = item[1]
        words.append(w_cur)

        for w in words:
            if len(w) < 2:
                continue
            wu0 = min(x[0] for x in w)
            wu1 = max(x[1] for x in w)
            wv0 = min(x[2] for x in w)
            wv1 = max(x[3] for x in w)
            ww = wu1 - wu0
            wh = wv1 - wv0
            if wh < 2.2 or wh > max_line_h or ww < 3.0 or ww > max_word_w:
                continue
            w_uc = 0.5 * (wu0 + wu1)
            w_vc = 0.5 * (wv0 + wv1)
            perp_dist = abs(w_vc - line_v)
            u_dist = abs(w_uc - target_u)
            max_u_off = max(28.0 * sheet_scale, min(span_len * 0.55, 65.0 * sheet_scale))
            if u_dist > max_u_off:
                continue
            if side_sign < 0 and wv1 > line_v + 1.5 * sheet_scale:
                continue
            if side_sign > 0 and wv0 < line_v - 1.5 * sheet_scale:
                continue
            h_pen = 0.0 if (2.8 * sheet_scale * 0.7) <= wh <= (7.5 * sheet_scale) else 8.0
            score = perp_dist * 2.5 + u_dist * 0.45 + h_pen
            idxs = [x[4] for x in w]
            rx0 = min(glyphs[i]["rect"][0] for i in idxs)
            ry0 = min(glyphs[i]["rect"][1] for i in idxs)
            rx1 = max(glyphs[i]["rect"][2] for i in idxs)
            ry1 = max(glyphs[i]["rect"][3] for i in idxs)
            if best_word is None or score < best_word[0]:
                best_word = (score, idxs, (rx0, ry0, rx1, ry1))

    if best_word is None:
        return None
    return best_word[1], best_word[2]


def _find_parallel_chain_hierarchies(
    spans: list[dict[str, Any]],
    perp_min: float = 8.0,
    perp_max: float = 75.0,
    end_tol: float = 2.4,
) -> list[dict[str, Any]]:
    """Detect parallel overall-vs-subspan dimension chains for sum-closure verification."""
    by_orient_line: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for sp in spans:
        by_orient_line[(sp["orient"], sp["chain_id"])].append(sp)

    chain_meta: list[tuple[int, int, float, list[dict[str, Any]]]] = []
    for (orient, cid), lst in by_orient_line.items():
        lst.sort(key=lambda s: s["t0"])
        chain_meta.append((orient, cid, lst[0]["line_coord"], lst))

    hierarchies: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, tuple[str, ...]]] = set()

    for orient in (0, 90):
        ochains = [cm for cm in chain_meta if cm[0] == orient]
        for _, cid_out, c_out, lst_out in ochains:
            for overall in lst_out:
                oa, ob = overall["t0"], overall["t1"]
                olen = ob - oa
                if olen < 30.0:
                    continue
                for _, cid_in, c_in, lst_in in ochains:
                    if cid_in == cid_out:
                        continue
                    pdist = abs(c_out - c_in)
                    if pdist < perp_min or pdist > perp_max:
                        continue
                    n_in = len(lst_in)
                    for i in range(n_in):
                        if abs(lst_in[i]["t0"] - oa) > end_tol:
                            continue
                        sub_ids = [lst_in[i]["span_id"]]
                        cur_end = lst_in[i]["t1"]
                        j = i + 1
                        while j < n_in and cur_end < ob - end_tol:
                            if abs(lst_in[j]["t0"] - cur_end) <= end_tol:
                                sub_ids.append(lst_in[j]["span_id"])
                                cur_end = lst_in[j]["t1"]
                                j += 1
                            else:
                                break
                        if len(sub_ids) >= 2 and abs(cur_end - ob) <= end_tol:
                            key = (overall["span_id"], tuple(sub_ids))
                            if key not in seen_pairs:
                                seen_pairs.add(key)
                                hierarchies.append(
                                    {
                                        "orient": orient,
                                        "overall_span_id": overall["span_id"],
                                        "sub_span_ids": sub_ids,
                                        "perp_dist_pt": round(pdist, 2),
                                        "overall_len_pt": round(olen, 2),
                                        "sub_sum_len_pt": round(
                                            sum(lst_in[k]["len_pt"] for k in range(i, j)), 2
                                        ),
                                    }
                                )
    return hierarchies


def _extract_structural_wall_segments(
    raw_wall_lines: list[tuple[float, float, float, float, float]],
) -> list[dict[str, Any]]:
    """Collapse collinear thick wall segments (sw >= 0.72pt) into orthogonal wall primitives."""
    h_map: dict[int, list[tuple[float, float, float]]] = defaultdict(list)
    v_map: dict[int, list[tuple[float, float, float]]] = defaultdict(list)
    for x0, y0, x1, y1, sw in raw_wall_lines:
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        if dy <= 0.45 and dx >= 6.0:
            yk = int(round(0.5 * (y0 + y1) * 2.0))
            h_map[yk].append((min(x0, x1), max(x0, x1), sw))
        elif dx <= 0.45 and dy >= 6.0:
            xk = int(round(0.5 * (x0 + x1) * 2.0))
            v_map[xk].append((min(y0, y1), max(y0, y1), sw))

    walls: list[dict[str, Any]] = []
    for yk, ivs in h_map.items():
        ivs.sort()
        a, b, sw = ivs[0]
        for na, nb, nsw in ivs[1:]:
            if na <= b + 1.0:
                b = max(b, nb)
                sw = max(sw, nsw)
            else:
                walls.append(
                    {"orient": 0, "x0": round(a, 2), "y0": round(yk * 0.5, 2), "x1": round(b, 2), "y1": round(yk * 0.5, 2), "len_pt": round(b - a, 2), "sw": sw}
                )
                a, b, sw = na, nb, nsw
        walls.append(
            {"orient": 0, "x0": round(a, 2), "y0": round(yk * 0.5, 2), "x1": round(b, 2), "y1": round(yk * 0.5, 2), "len_pt": round(b - a, 2), "sw": sw}
        )

    for xk, ivs in v_map.items():
        ivs.sort()
        a, b, sw = ivs[0]
        for na, nb, nsw in ivs[1:]:
            if na <= b + 1.0:
                b = max(b, nb)
                sw = max(sw, nsw)
            else:
                walls.append(
                    {"orient": 90, "x0": round(xk * 0.5, 2), "y0": round(a, 2), "x1": round(xk * 0.5, 2), "y1": round(b, 2), "len_pt": round(b - a, 2), "sw": sw}
                )
                a, b, sw = na, nb, nsw
        walls.append(
            {"orient": 90, "x0": round(xk * 0.5, 2), "y0": round(a, 2), "x1": round(xk * 0.5, 2), "y1": round(b, 2), "len_pt": round(b - a, 2), "sw": sw}
        )
    return walls


def extract_page_cad_structure(pdf_path: str | Path, page_index: int = 0) -> dict[str, Any]:
    """Extract CAD vector geometry, tick-delimited dimension chains, glyph clusters, live text, and walls."""
    t0 = time.perf_counter()
    doc = pymupdf.open(str(pdf_path))
    try:
        n_pages = len(doc)
        if page_index < 0 or page_index >= n_pages:
            raise ValueError(f"page_index {page_index} out of range 0..{n_pages - 1}")
        page = doc[page_index]
        pw = float(page.rect.width)
        ph = float(page.rect.height)
        page_rot = int(page.rotation) % 360
        cb = page.cropbox
        cb_x0, cb_y0, cb_x1, cb_y1 = float(cb.x0), float(cb.y0), float(cb.x1), float(cb.y1)
        sheet_scale = max(1.0, min(2.2, max(cb_x1 - cb_x0, cb_y1 - cb_y0) / 1226.0))
        ocgs = doc.get_ocgs() or {}
        ocg_count = len(ocgs)
        imgs = page.get_images()
        n_imgs = len(imgs)

        cd = page.get_cdrawings()
        t_cd = time.perf_counter()

        raw_draw_count = len(cd)
        clip_tol = 4.0
        glyph_max_major = 13.5 * sheet_scale
        glyph_max_minor = 11.5 * sheet_scale

        glyphs: list[dict[str, Any]] = []
        raw_ticks: list[tuple[float, float]] = []
        h_dim_lines: list[tuple[float, float, float, float]] = []
        v_dim_lines: list[tuple[float, float, float, float]] = []
        raw_wall_lines: list[tuple[float, float, float, float, float]] = []
        fraction_bars: list[tuple[float, float, float, float]] = []
        stipples_pruned = 0
        offpage_pruned = 0
        red_markup_count = 0

        for d in cd:
            r = d.get("rect")
            if r is None:
                continue
            rx0, ry0, rx1, ry1 = float(r[0]), float(r[1]), float(r[2]), float(r[3])
            if rx1 < cb_x0 - clip_tol or rx0 > cb_x1 + clip_tol or ry1 < cb_y0 - clip_tol or ry0 > cb_y1 + clip_tol:
                offpage_pruned += 1
                continue

            bw = abs(rx1 - rx0)
            bh = abs(ry1 - ry0)
            if bw <= 0.65 and bh <= 0.65:
                stipples_pruned += 1
                continue

            ctag = _color_tag(d.get("color") or d.get("fill"))
            if ctag == "red_markup":
                red_markup_count += 1

            sw_raw = d.get("width")
            sw = round(float(sw_raw), 2) if sw_raw is not None else 0.0
            is_fill = d.get("fill") is not None
            is_stroke = d.get("color") is not None
            items = d.get("items") or ()

            if _is_45deg_tick(d, bw, bh):
                raw_ticks.append((0.5 * (rx0 + rx1), 0.5 * (ry0 + ry1)))
                continue

            if max(bw, bh) <= glyph_max_major and min(bw, bh) <= glyph_max_minor:
                if 2.0 <= max(bw, bh) <= 13.0 * sheet_scale and len(items) <= 2:
                    for it in items:
                        if it[0] == "l":
                            dx = abs(float(it[2][0]) - float(it[1][0]))
                            dy = abs(float(it[2][1]) - float(it[1][1]))
                            if (dy <= 0.6 and dx >= 2.2) or (dx <= 0.6 and dy >= 2.2) or (dx >= 1.8 and dy >= 1.8):
                                fraction_bars.append((rx0, ry0, rx1, ry1))
                glyphs.append(
                    {
                        "rect": (rx0, ry0, rx1, ry1),
                        "sw": sw,
                        "is_fill": is_fill,
                        "is_stroke": is_stroke,
                        "color": ctag,
                        "items": items,
                    }
                )
                continue

            if ctag == "red_markup":
                continue
            for it in items:
                if it[0] != "l":
                    continue
                x0, y0 = float(it[1][0]), float(it[1][1])
                x1, y1 = float(it[2][0]), float(it[2][1])
                dx = abs(x1 - x0)
                dy = abs(y1 - y0)
                if dy <= 0.45 and dx >= 6.0:
                    a, b = (x0, x1) if x0 <= x1 else (x1, x0)
                    ym = 0.5 * (y0 + y1)
                    if sw <= 1.15:
                        h_dim_lines.append((ym, a, b, sw))
                    if sw >= 0.72:
                        raw_wall_lines.append((a, ym, b, ym, sw))
                elif dx <= 0.45 and dy >= 6.0:
                    a, b = (y0, y1) if y0 <= y1 else (y1, y0)
                    xm = 0.5 * (x0 + x1)
                    if sw <= 1.15:
                        v_dim_lines.append((xm, a, b, sw))
                    if sw >= 0.72:
                        raw_wall_lines.append((xm, a, xm, b, sw))

        live_tokens, frac_fixes = _extract_live_text(page, fraction_bars)
    finally:
        doc.close()

    if raw_draw_count < 25 and len(live_tokens) == 0 and n_imgs >= 1:
        return {
            "status": "SCANNED_RASTER",
            "page_index": page_index,
            "page_w_pt": round(pw, 2),
            "page_h_pt": round(ph, 2),
            "ocg_count": ocg_count,
            "image_count": n_imgs,
            "raw_drawings": raw_draw_count,
            "live_tokens": [],
            "fraction_fixes": 0,
            "ticks": [],
            "dim_spans": [],
            "chain_hierarchies": [],
            "walls": [],
            "glyphs": [],
            "red_markup_count": 0,
            "timing_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }

    tick_bins: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
    for tx, ty in raw_ticks:
        tick_bins[(int(round(tx / 1.8)), int(round(ty / 1.8)))].append((tx, ty))
    ticks: list[tuple[float, float]] = [
        (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        for pts in tick_bins.values()
    ]

    ticks_by_y: dict[int, list[tuple[float, float]]] = defaultdict(list)
    ticks_by_x: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for tx, ty in ticks:
        ticks_by_y[int(round(ty / 2.5))].append((tx, ty))
        ticks_by_x[int(round(tx / 2.5))].append((tx, ty))

    h_chains = _group_collinear_axis(h_dim_lines, coord_tol=0.85 * sheet_scale, max_bridge_gap=56.0 * sheet_scale)
    v_chains = _group_collinear_axis(v_dim_lines, coord_tol=0.85 * sheet_scale, max_bridge_gap=56.0 * sheet_scale)

    glyph_grid = _GlyphSpatialGrid(glyphs)
    dim_spans: list[dict[str, Any]] = []
    chain_counter = 0
    band_perp = 11.5 * sheet_scale
    mid_perp = 6.5 * sheet_scale

    def _process_chains(
        chains: list[tuple[float, float, float, float, list[tuple[float, float]]]],
        orient: int,
    ) -> None:
        nonlocal chain_counter
        tick_lookup = ticks_by_y if orient == 0 else ticks_by_x
        for coord, ca, cb, sw, _sub_ivs in chains:
            if cb - ca < 10.0:
                continue
            b_idx = int(round(coord / 2.5))
            cand_t: list[float] = []
            for nb in (b_idx - 1, b_idx, b_idx + 1):
                for tx, ty in tick_lookup.get(nb, ()):
                    perp = abs(ty - coord) if orient == 0 else abs(tx - coord)
                    along = tx if orient == 0 else ty
                    if perp <= 2.4 * sheet_scale and (ca - 3.8 * sheet_scale) <= along <= (cb + 3.8 * sheet_scale):
                        cand_t.append(along)
            snapped = _cluster_ticks_1d(cand_t, merge_tol=2.2 * sheet_scale)
            if len(snapped) < 2:
                continue
            chain_counter += 1
            cid = chain_counter
            for k in range(len(snapped) - 1):
                t0_pos, t1_pos = snapped[k], snapped[k + 1]
                slen = t1_pos - t0_pos
                if slen < 4.0:
                    continue
                mid = 0.5 * (t0_pos + t1_pos)
                pad_along = max(24.0 * sheet_scale, min(slen * 0.45, 58.0 * sheet_scale))
                if orient == 0:
                    qx0, qx1 = mid - pad_along, mid + pad_along
                    cands_primary = glyph_grid.query(qx0, coord - band_perp, qx1, coord - 0.3)
                    sel = _select_best_label_cluster(glyphs, cands_primary, 0, mid, coord, -1, slen, sheet_scale)
                    if sel is None:
                        cands_mid = glyph_grid.query(qx0, coord - mid_perp, qx1, coord + mid_perp)
                        sel = _select_best_label_cluster(glyphs, cands_mid, 0, mid, coord, 0, slen, sheet_scale)
                    if sel is None:
                        cands_below = glyph_grid.query(qx0, coord + 0.3, qx1, coord + band_perp)
                        sel = _select_best_label_cluster(glyphs, cands_below, 0, mid, coord, +1, slen, sheet_scale)
                    span_bbox = [round(t0_pos, 2), round(coord - 2.0, 2), round(t1_pos, 2), round(coord + 2.0, 2)]
                else:
                    qy0, qy1 = mid - pad_along, mid + pad_along
                    target_u = -mid
                    cands_primary = glyph_grid.query(coord - band_perp, qy0, coord - 0.3, qy1)
                    sel = _select_best_label_cluster(glyphs, cands_primary, 90, target_u, coord, -1, slen, sheet_scale)
                    if sel is None:
                        cands_mid = glyph_grid.query(coord - mid_perp, qy0, coord + mid_perp, qy1)
                        sel = _select_best_label_cluster(glyphs, cands_mid, 90, target_u, coord, 0, slen, sheet_scale)
                    if sel is None:
                        cands_right = glyph_grid.query(coord + 0.3, qy0, coord + band_perp, qy1)
                        sel = _select_best_label_cluster(glyphs, cands_right, 90, target_u, coord, +1, slen, sheet_scale)
                    span_bbox = [round(coord - 2.0, 2), round(t0_pos, 2), round(coord + 2.0, 2), round(t1_pos, 2)]

                label_idxs: list[int] = []
                label_bbox: list[float] | None = None
                if sel is not None:
                    label_idxs, lb = sel
                    label_bbox = [round(v, 2) for v in lb]

                dim_spans.append(
                    {
                        "span_id": f"D{'H' if orient == 0 else 'V'}{len(dim_spans)}",
                        "chain_id": cid,
                        "orient": orient,
                        "line_coord": round(coord, 2),
                        "t0": round(t0_pos, 2),
                        "t1": round(t1_pos, 2),
                        "len_pt": round(slen, 3),
                        "len_q100": int(round(slen * 100.0)),
                        "sw": sw,
                        "span_bbox": span_bbox,
                        "label_glyph_indices": label_idxs,
                        "label_bbox": label_bbox,
                    }
                )

    _process_chains(h_chains, 0)
    _process_chains(v_chains, 90)

    hierarchies = _find_parallel_chain_hierarchies(dim_spans)
    walls = _extract_structural_wall_segments(raw_wall_lines)
    if len(dim_spans) >= 4:
        sheet_regime = "DIMENSIONED_WORKING_DRAWING"
    elif len(walls) >= 15:
        sheet_regime = "MARKETING_OR_UNSCALED_PLAN"
    else:
        sheet_regime = "COVER_OR_SPEC_SHEET"
    t_end = time.perf_counter()

    return {
        "status": "VECTOR_CAD",
        "sheet_regime": sheet_regime,
        "page_index": page_index,
        "page_rotation": page_rot,
        "page_w_pt": round(pw, 2),
        "page_h_pt": round(ph, 2),
        "cropbox": [round(cb_x0, 2), round(cb_y0, 2), round(cb_x1, 2), round(cb_y1, 2)],
        "sheet_scale": round(sheet_scale, 3),
        "ocg_count": ocg_count,
        "image_count": n_imgs,
        "raw_drawings": raw_draw_count,
        "stipples_pruned": stipples_pruned,
        "offpage_pruned": offpage_pruned,
        "glyph_count": len(glyphs),
        "tick_count": len(ticks),
        "live_tokens": live_tokens,
        "fraction_fixes": frac_fixes,
        "dim_spans": dim_spans,
        "chain_hierarchies": hierarchies,
        "walls": walls,
        "glyphs": glyphs,
        "red_markup_count": red_markup_count,
        "timing_ms": round((t_end - t0) * 1000.0, 1),
        "cdrawings_ms": round((t_cd - t0) * 1000.0, 1),
    }
