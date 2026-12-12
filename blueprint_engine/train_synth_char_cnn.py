#!/usr/bin/env python3
"""Deterministic 100%-synthetic trainer for the 2D CAD character recognizer (`CharCNN32`).

Privacy invariant: trains exclusively on procedural synthetic CAD SHX/Simplex/Romans/Archstyl
polylines and open-license local system TrueType fonts (`/usr/share/fonts/`). Zero client files
or real project drawings ever touch training. Exports fused pure-NumPy `.npz` weights locally
under `--out-dir` (gitignored).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import time
from pathlib import Path
from typing import Any

import numpy as np

CLASSES = [
    "0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
    "x", "/", "+",
    "1/2", "1/4", "3/4", "1/8", "3/8", "5/8", "7/8",
    "NON_DIGIT",
]
CLASS_TO_IDX = {c: i for i, c in enumerate(CLASSES)}
FRACTION_CLASSES = ("1/2", "1/4", "3/4", "1/8", "3/8", "5/8", "7/8")

SHX_GLYPHS: dict[str, list[list[list[tuple[float, float]]]]] = {
    "0": [
        [[(35, 2), (16, 12), (6, 32), (6, 68), (16, 88), (35, 98), (65, 98), (84, 88), (94, 68), (94, 32), (84, 12), (65, 2), (35, 2)]],
        [[(48, 2), (24, 8), (8, 28), (4, 58), (12, 84), (32, 98), (58, 98), (82, 86), (95, 62), (96, 32), (82, 10), (60, 2), (48, 2)]],
        [[(35, 2), (14, 14), (6, 36), (6, 66), (16, 88), (36, 98), (64, 98), (84, 88), (94, 66), (94, 34), (84, 14), (64, 2), (35, 2)], [(16, 84), (84, 16)]],
        [[(30, 0), (14, 16), (14, 84), (30, 100), (70, 100), (86, 84), (86, 16), (70, 0), (30, 0)]],
    ],
    "1": [
        [[(50, 2), (50, 98)]],
        [[(24, 22), (52, 2), (52, 98)]],
        [[(22, 20), (50, 2), (50, 98)], [(20, 98), (80, 98)]],
        [[(56, 2), (44, 98)]],
    ],
    "2": [
        [[(10, 24), (24, 8), (48, 2), (76, 8), (90, 22), (88, 40), (70, 58), (38, 78), (6, 96), (96, 96)]],
        [[(8, 28), (22, 10), (50, 2), (78, 10), (92, 26), (86, 44), (10, 96), (94, 96)]],
        [[(14, 20), (38, 4), (72, 6), (88, 22), (78, 46), (44, 72), (6, 94), (96, 94)]],
    ],
    "3": [
        [[(12, 16), (30, 3), (62, 3), (84, 14), (88, 30), (74, 44), (42, 48), (78, 54), (92, 70), (86, 88), (64, 98), (30, 98), (10, 86)]],
        [[(10, 4), (90, 4), (48, 44), (72, 44), (90, 56), (94, 72), (84, 88), (62, 98), (28, 98), (8, 84)]],
        [[(8, 8), (88, 4), (46, 42), (76, 46), (92, 62), (86, 84), (62, 96), (26, 96), (10, 86)]],
    ],
    "4": [
        [[(72, 98), (72, 2), (6, 66), (96, 66)]],
        [[(26, 4), (8, 64), (94, 64)], [(74, 26), (74, 98)]],
        [[(68, 98), (74, 2), (8, 68), (94, 68)]],
        [[(70, 98), (70, 2), (8, 66), (94, 66)], [(52, 98), (88, 98)]],
    ],
    "5": [
        [[(88, 4), (16, 4), (12, 46), (36, 38), (68, 40), (88, 52), (94, 70), (84, 88), (60, 98), (28, 98), (8, 86)]],
        [[(12, 8), (92, 4)], [(16, 4), (12, 48), (42, 40), (74, 42), (92, 56), (90, 78), (72, 94), (40, 98), (12, 88)]],
        [[(86, 4), (16, 4), (14, 44), (72, 44), (90, 56), (90, 82), (72, 96), (26, 96), (10, 84)]],
    ],
    "6": [
        [[(84, 14), (66, 3), (38, 4), (18, 18), (8, 46), (8, 74), (20, 92), (48, 98), (76, 92), (90, 74), (88, 54), (72, 42), (44, 40), (18, 48), (8, 64)]],
        [[(66, 2), (24, 42), (10, 66), (18, 88), (44, 98), (76, 92), (92, 74), (84, 52), (56, 44), (24, 50), (10, 66)]],
    ],
    "7": [
        [[(6, 4), (94, 4), (32, 98)]],
        [[(6, 16), (10, 4), (94, 4), (62, 48), (36, 98)]],
        [[(14, 6), (86, 4), (58, 52), (42, 98)]],
        [[(8, 4), (92, 4), (34, 98)], [(26, 50), (78, 50)]],
    ],
    "8": [
        [[(50, 46), (22, 40), (12, 24), (22, 8), (50, 2), (78, 8), (88, 24), (78, 40), (50, 46), (18, 54), (6, 72), (18, 92), (50, 98), (82, 92), (94, 72), (82, 54), (50, 46)]],
        [[(54, 44), (26, 38), (18, 22), (32, 6), (62, 2), (86, 12), (86, 28), (68, 42), (54, 44)],
         [(50, 44), (18, 54), (8, 74), (20, 94), (50, 98), (80, 90), (92, 70), (78, 50), (50, 44)]],
    ],
    "9": [
        [[(16, 86), (34, 97), (62, 96), (82, 82), (92, 54), (92, 26), (80, 8), (52, 2), (24, 8), (10, 26), (12, 46), (28, 58), (56, 60), (82, 52), (92, 36)]],
        [[(90, 32), (80, 10), (52, 2), (22, 10), (10, 30), (20, 50), (50, 56), (82, 46), (90, 32)], [(90, 26), (52, 98)]],
    ],
    "x": [
        [[(10, 12), (90, 88)], [(90, 12), (10, 88)]],
        [[(12, 6), (88, 94)], [(88, 6), (12, 94)]],
    ],
    "/": [
        [[(12, 96), (88, 4)]],
        [[(20, 98), (80, 2)]],
    ],
    "+": [
        [[(50, 12), (50, 88)], [(12, 50), (88, 50)]],
        [[(50, 10), (50, 74)], [(14, 42), (86, 42)], [(14, 88), (86, 88)]],
    ],
}

NON_DIGIT_LETTERS = list("ACDEFGHKLMNPQRTUVWY")


def _discover_open_ttfs() -> list[str]:
    roots = [
        Path("/usr/share/fonts/liberation"),
        Path("/usr/share/fonts/Adwaita"),
        Path("/usr/share/fonts/noto"),
        Path("/usr/share/fonts/TTF"),
    ]
    ttfs: list[str] = []
    for root in roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.ttf")):
            name = p.name.lower()
            if any(k in name for k in ("emoji", "symbol", "math", "cjk", "arabic", "hebrew", "thai")):
                continue
            ttfs.append(str(p))
    return ttfs[:36]


def _render_polylines_32(
    polylines: list[list[tuple[float, float]]],
    rng: random.Random,
    double_pass: bool = False,
) -> tuple[np.ndarray, float]:
    from PIL import Image, ImageDraw

    shear = rng.uniform(-0.22, 0.22)
    sx = rng.uniform(0.60, 1.25)
    sy = rng.uniform(0.85, 1.15)
    jit = rng.uniform(0.0, 2.2)

    transformed: list[list[tuple[float, float]]] = []
    all_x: list[float] = []
    all_y: list[float] = []
    for pl in polylines:
        tpl: list[tuple[float, float]] = []
        for x, y in pl:
            tx = x * sx + (50.0 - y) * shear + rng.uniform(-jit, jit)
            ty = y * sy + rng.uniform(-jit, jit)
            tpl.append((tx, ty))
            all_x.append(tx)
            all_y.append(ty)
        transformed.append(tpl)

    x0, x1 = min(all_x), max(all_x)
    y0, y1 = min(all_y), max(all_y)
    bw = max(12.0, x1 - x0)
    bh = max(12.0, y1 - y0)
    aspect = (x1 - x0) / max(y1 - y0, 1.0)

    hi = 128
    pad = rng.uniform(10.0, 18.0)
    scale = (hi - 2.0 * pad) / max(bw, bh)
    ox = (hi - (x1 - x0) * scale) * 0.5 - x0 * scale
    oy = (hi - (y1 - y0) * scale) * 0.5 - y0 * scale

    img = Image.new("L", (hi, hi), 0)
    draw = ImageDraw.Draw(img)
    sw = max(3, int(round(rng.uniform(4.0, 13.5))))

    def _draw_pass(dx: float, dy: float, width: int) -> None:
        for pl in transformed:
            pts = [(x * scale + ox + dx, y * scale + oy + dy) for x, y in pl]
            if len(pts) >= 2:
                draw.line(pts, fill=255, width=width, joint="curve")
                r = width * 0.42
                for px, py in pts:
                    draw.ellipse([px - r, py - r, px + r, py + r], fill=255)

    _draw_pass(0.0, 0.0, sw)
    if double_pass:
        d_off = rng.uniform(2.0, 5.5)
        ang = rng.uniform(0.0, math.pi)
        _draw_pass(d_off * math.cos(ang), d_off * math.sin(ang), max(3, int(sw * 0.85)))

    small = img.resize((32, 32), Image.Resampling.LANCZOS)
    arr = np.asarray(small, dtype=np.float32) / 255.0
    return arr, float(max(0.08, min(aspect, 4.0)))


def _render_fraction_32(frac_str: str, rng: random.Random) -> tuple[np.ndarray, float]:
    num_ch, den_ch = frac_str.split("/")
    num_pl = rng.choice(SHX_GLYPHS[num_ch])
    den_pl = rng.choice(SHX_GLYPHS[den_ch])
    diag_style = rng.random() < 0.72
    combined: list[list[tuple[float, float]]] = []
    if diag_style:
        for pl in num_pl:
            combined.append([(x * 0.42 + 2.0, y * 0.44 + 2.0) for x, y in pl])
        combined.append([(14.0, 92.0), (86.0, 8.0)])
        for pl in den_pl:
            combined.append([(x * 0.42 + 54.0, y * 0.44 + 54.0) for x, y in pl])
    else:
        for pl in num_pl:
            combined.append([(x * 0.48 + 26.0, y * 0.40 + 2.0) for x, y in pl])
        combined.append([(12.0, 50.0), (88.0, 50.0)])
        for pl in den_pl:
            combined.append([(x * 0.48 + 26.0, y * 0.40 + 58.0) for x, y in pl])
    return _render_polylines_32(combined, rng, double_pass=(rng.random() < 0.40))


def _render_ttf_32(
    ch: str,
    font_path: str,
    rng: random.Random,
    font_cache: dict[tuple[str, int], Any],
) -> tuple[np.ndarray, float] | None:
    from PIL import Image, ImageDraw, ImageFont

    sz = rng.choice([76, 88, 96, 108])
    key = (font_path, sz)
    if key not in font_cache:
        try:
            font_cache[key] = ImageFont.truetype(font_path, sz)
        except Exception:
            return None
    font = font_cache[key]
    hi = 128
    canvas = Image.new("L", (hi, hi), 0)
    draw = ImageDraw.Draw(canvas)
    try:
        bbox = draw.textbbox((0, 0), ch, font=font)
    except Exception:
        return None
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    if tw <= 2 or th <= 4:
        return None
    draw.text((16 - bbox[0], 16 - bbox[1]), ch, fill=255, font=font)
    crop = canvas.crop((16, 16, 16 + tw, 16 + th))

    if rng.random() < 0.45:
        sh = rng.uniform(-0.18, 0.18)
        crop = crop.transform(
            (tw, th),
            Image.Transform.AFFINE,
            (1.0, sh, -sh * th * 0.5, 0.0, 1.0, 0.0),
            resample=Image.Resampling.BILINEAR,
        )

    if rng.random() < 0.30 and tw >= 12 and th >= 12:
        cd = ImageDraw.Draw(crop)
        if rng.random() < 0.5:
            sx_pos = int(tw * rng.uniform(0.38, 0.62))
            cd.line([(sx_pos, 0), (sx_pos, th)], fill=0, width=rng.choice([1, 2]))
        else:
            sy_pos = int(th * rng.uniform(0.38, 0.62))
            cd.line([(0, sy_pos), (tw, sy_pos)], fill=0, width=rng.choice([1, 2]))

    pad = rng.randint(10, 18)
    scale = (hi - 2 * pad) / max(tw, th)
    nw = max(4, min(hi - 6, int(round(tw * scale * rng.uniform(0.85, 1.15)))))
    nh = max(4, min(hi - 6, int(round(th * scale))))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    out_im = Image.new("L", (hi, hi), 0)
    out_im.paste(resized, ((hi - nw) // 2, (hi - nh) // 2))
    small = out_im.resize((32, 32), Image.Resampling.LANCZOS)
    arr = np.asarray(small, dtype=np.float32) / 255.0
    aspect = float(max(0.08, min(nw / max(nh, 1.0), 4.0)))
    return arr, aspect


def _render_garbage_32(rng: random.Random) -> tuple[np.ndarray, float]:
    from PIL import Image, ImageDraw

    hi = 128
    img = Image.new("L", (hi, hi), 0)
    draw = ImageDraw.Draw(img)
    mode = rng.randint(0, 4)
    sw = rng.randint(3, 12)
    if mode == 0:
        ang = rng.uniform(0, math.pi)
        for k in range(rng.randint(2, 5)):
            off = (k - 2) * rng.uniform(14, 24)
            cx, cy = 64 + off * math.sin(ang), 64 - off * math.cos(ang)
            draw.line([(cx - 50 * math.cos(ang), cy - 50 * math.sin(ang)), (cx + 50 * math.cos(ang), cy + 50 * math.sin(ang))], fill=255, width=sw)
    elif mode == 1:
        for _ in range(rng.randint(1, 3)):
            draw.line([(rng.uniform(10, 118), rng.uniform(10, 118)), (rng.uniform(10, 118), rng.uniform(10, 118))], fill=255, width=sw)
    elif mode == 2:
        pts = [(rng.uniform(15, 113), rng.uniform(15, 113)) for _ in range(3)]
        draw.polygon(pts, fill=255)
    elif mode == 3:
        x0, y0 = rng.uniform(12, 40), rng.uniform(12, 40)
        x1, y1 = rng.uniform(88, 116), rng.uniform(88, 116)
        draw.rectangle([x0, y0, x1, y1], outline=255, width=sw)
    else:
        draw.arc([14, 14, 114, 114], start=rng.randint(0, 180), end=rng.randint(190, 350), fill=255, width=sw)
    small = img.resize((32, 32), Image.Resampling.LANCZOS)
    return np.asarray(small, dtype=np.float32) / 255.0, rng.uniform(0.3, 2.5)


def _build_char_cnn_class() -> Any:
    import torch
    import torch.nn as nn

    class CharCNN32(nn.Module):
        """Lightweight (~53K-param) 2D stroke-order- and seam-invariant CAD character ConvNet."""

        def __init__(self, n_classes: int = len(CLASSES)) -> None:
            super().__init__()
            self.conv = nn.Sequential(
                nn.Conv2d(1, 24, kernel_size=3, padding=1, bias=False),
                nn.BatchNorm2d(24),
                nn.GELU(),
                nn.MaxPool2d(2),
                nn.Conv2d(24, 48, kernel_size=3, padding=1, bias=False),
                nn.BatchNorm2d(48),
                nn.GELU(),
                nn.MaxPool2d(2),
                nn.Conv2d(48, 64, kernel_size=3, padding=1, bias=False),
                nn.BatchNorm2d(64),
                nn.GELU(),
                nn.MaxPool2d(2),
            )
            self.head = nn.Sequential(
                nn.Linear(64 * 2 + 3, 96),
                nn.GELU(),
                nn.Dropout(0.08),
                nn.Linear(96, n_classes),
            )

        def forward(self, img: torch.Tensor, geo: torch.Tensor) -> torch.Tensor:
            f = self.conv(img)
            avg_p = f.mean(dim=(2, 3))
            max_p = f.amax(dim=(2, 3))
            feat = torch.cat([avg_p, max_p, geo], dim=1)
            return self.head(feat)

    return CharCNN32


def generate_dataset(n_samples: int, seed: int, ttfs: list[str]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = random.Random(seed)
    font_cache: dict[tuple[str, int], Any] = {}
    imgs = np.zeros((n_samples, 1, 32, 32), dtype=np.uint8)
    geos = np.zeros((n_samples, 3), dtype=np.float32)
    labels = np.zeros((n_samples,), dtype=np.int64)

    for i in range(n_samples):
        u = rng.random()
        if u < 0.72:
            ch = str(rng.randint(0, 9))
            cls_idx = CLASS_TO_IDX[ch]
        elif u < 0.84:
            ch = rng.choice(FRACTION_CLASSES)
            cls_idx = CLASS_TO_IDX[ch]
        elif u < 0.87:
            ch = "x"
            cls_idx = CLASS_TO_IDX["x"]
        elif u < 0.89:
            ch = "/"
            cls_idx = CLASS_TO_IDX["/"]
        elif u < 0.90:
            ch = "+"
            cls_idx = CLASS_TO_IDX["+"]
        else:
            ch = "NON_DIGIT"
            cls_idx = CLASS_TO_IDX["NON_DIGIT"]

        if ch in FRACTION_CLASSES:
            arr, asp = _render_fraction_32(ch, rng)
            rel_h = rng.uniform(0.85, 1.45)
            vc = rng.uniform(0.42, 0.58)
        elif ch == "NON_DIGIT":
            if rng.random() < 0.65 and ttfs:
                letter = rng.choice(NON_DIGIT_LETTERS)
                res = _render_ttf_32(letter, rng.choice(ttfs), rng, font_cache)
                arr, asp = res if res is not None else _render_garbage_32(rng)
            else:
                arr, asp = _render_garbage_32(rng)
            rel_h = rng.uniform(0.35, 1.05)
            vc = rng.uniform(0.25, 0.75)
        else:
            use_shx = (rng.random() < 0.60) or (not ttfs)
            if use_shx:
                pl = rng.choice(SHX_GLYPHS[ch])
                arr, asp = _render_polylines_32(pl, rng, double_pass=(rng.random() < 0.45))
            else:
                t_ch = rng.choice(["x", "X"]) if ch == "x" else ch
                res = _render_ttf_32(t_ch, rng.choice(ttfs), rng, font_cache)
                arr, asp = res if res is not None else _render_polylines_32(rng.choice(SHX_GLYPHS[ch]), rng, double_pass=False)
            if ch in "0123456789" and rng.random() < 0.16:
                rel_h = rng.uniform(0.38, 0.62)
                vc = rng.choice([rng.uniform(0.22, 0.38), rng.uniform(0.62, 0.80)])
            else:
                rel_h = rng.uniform(0.72, 1.02)
                vc = rng.uniform(0.42, 0.58)

        if rng.random() < 0.25:
            arr = np.clip(arr * rng.uniform(0.75, 1.25), 0.0, 1.0)
        imgs[i, 0] = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
        geos[i] = (math.log(max(asp, 0.08)), rel_h, vc)
        labels[i] = cls_idx

    return imgs, geos, labels


def main() -> None:
    ap = argparse.ArgumentParser(description="Train synthetic CharCNN32 CAD glyph recognizer.")
    ap.add_argument("--mode", choices=["gen", "train"], required=True)
    ap.add_argument("--out-dir", type=Path, default=Path("build/char_cnn"))
    ap.add_argument("--n-train", type=int, default=16000)
    ap.add_argument("--n-val", type=int, default=2500)
    ap.add_argument("--epochs", type=int, default=12)
    args = ap.parse_args()

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    ds_path = out_dir / "synth_char_ds.npz"

    if args.mode == "gen":
        t0 = time.perf_counter()
        ttfs = _discover_open_ttfs()
        print(f"Discovered {len(ttfs)} open local TTF fonts (0 real project data)")
        tr_x, tr_g, tr_y = generate_dataset(args.n_train, seed=20261212, ttfs=ttfs)
        va_x, va_g, va_y = generate_dataset(args.n_val, seed=20261299, ttfs=ttfs)
        np.savez(str(ds_path), tr_x=tr_x, tr_g=tr_g, tr_y=tr_y, va_x=va_x, va_g=va_g, va_y=va_y, n_ttfs=np.array([len(ttfs)]))
        print(f"Saved {ds_path} ({ds_path.stat().st_size // 1024} KiB) in {time.perf_counter() - t0:.2f}s")
        return

    import torch
    import torch.nn.functional as F

    t0 = time.perf_counter()
    torch.manual_seed(20261212)
    np.random.seed(20261212)
    random.seed(20261212)

    with np.load(str(ds_path)) as data:
        tr_x, tr_g, tr_y = data["tr_x"], data["tr_g"], data["tr_y"]
        va_x, va_g, va_y = data["va_x"], data["va_g"], data["va_y"]
        n_ttfs = int(data["n_ttfs"][0])
    n_train, n_val = len(tr_y), len(va_y)

    device = torch.device("cpu")
    torch.set_num_threads(4)
    CharCNN32 = _build_char_cnn_class()
    model = CharCNN32(len(CLASSES)).to(device)
    n_params = sum(p.numel() for p in model.parameters())

    opt = torch.optim.AdamW(model.parameters(), lr=4.2e-3, weight_decay=1e-4)
    bs = 256
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.epochs)

    tr_x_t = torch.from_numpy(tr_x)
    tr_g_t = torch.from_numpy(tr_g)
    tr_y_t = torch.from_numpy(tr_y)
    va_x_t = torch.from_numpy(va_x).to(device=device, dtype=torch.float32) / 255.0
    va_g_t = torch.from_numpy(va_g).to(device)
    va_y_t = torch.from_numpy(va_y).to(device)

    best_acc = 0.0
    best_state: dict[str, Any] | None = None
    for ep in range(1, args.epochs + 1):
        model.train()
        perm = torch.randperm(n_train)
        tot_loss = 0.0
        for s in range(0, n_train, bs):
            idx = perm[s : s + bs]
            bx = tr_x_t[idx].to(device=device, dtype=torch.float32) / 255.0
            bg = tr_g_t[idx].to(device)
            by = tr_y_t[idx].to(device)
            opt.zero_grad(set_to_none=True)
            logits = model(bx, bg)
            loss = F.cross_entropy(logits, by, label_smoothing=0.015)
            loss.backward()
            opt.step()
            tot_loss += float(loss.item()) * len(idx)
        sched.step()

        model.eval()
        with torch.no_grad():
            v_logits = model(va_x_t, va_g_t)
            v_preds = v_logits.argmax(dim=1)
            v_acc = float((v_preds == va_y_t).float().mean().item())
        if v_acc > best_acc:
            best_acc = v_acc
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval().cpu()

    def _fuse(conv: Any, bn: Any) -> tuple[np.ndarray, np.ndarray]:
        w = conv.weight.detach().numpy()
        scale = bn.weight.detach().numpy() / np.sqrt(bn.running_var.detach().numpy() + bn.eps)
        return (
            (w * scale[:, None, None, None]).astype(np.float32),
            (bn.bias.detach().numpy() - bn.running_mean.detach().numpy() * scale).astype(np.float32),
        )

    w1, b1 = _fuse(model.conv[0], model.conv[1])
    w2, b2 = _fuse(model.conv[4], model.conv[5])
    w3, b3 = _fuse(model.conv[8], model.conv[9])
    fc1_w = model.head[0].weight.detach().numpy().astype(np.float32)
    fc1_b = model.head[0].bias.detach().numpy().astype(np.float32)
    fc2_w = model.head[3].weight.detach().numpy().astype(np.float32)
    fc2_b = model.head[3].bias.detach().numpy().astype(np.float32)

    npz_path = out_dir / "char_cnn_weights.npz"
    meta_path = out_dir / "char_cnn_meta.json"
    np.savez(str(npz_path), w1=w1, b1=b1, w2=w2, b2=b2, w3=w3, b3=b3, fc1_w=fc1_w, fc1_b=fc1_b, fc2_w=fc2_w, fc2_b=fc2_b)
    meta = {
        "classes": CLASSES,
        "n_params": n_params,
        "val_acc": round(best_acc, 5),
        "n_train": n_train,
        "n_val": n_val,
        "n_open_ttfs": n_ttfs,
        "project_bytes_in_training": 0,
        "train_elapsed_sec": round(time.perf_counter() - t0, 2),
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    ds_path.unlink(missing_ok=True)
    print(f"Exported fused NPZ ({npz_path.stat().st_size // 1024} KiB), best_val_acc={best_acc*100:.2f}%")


if __name__ == "__main__":
    main()
