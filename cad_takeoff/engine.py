"""Public, fail-closed takeoff entrypoint. No benchmark or answer-key import."""

import hashlib
import math

from . import certificate, measure, pdf, planar, spatial
from .geometry import Index, Review

ABSTAIN = "ABSTAIN_NEEDS_REVIEW"


def extract(path, page=0, *, wall_weight=0.62):
    """Read a single zero-indexed vector PDF page. Return exact model inches."""
    pagebox = region = None
    stage = "pdf"
    stats = {}
    try:
        pagebox, raw = pdf.read_buffer(path, page)
        region = pagebox
        stage = "geometry"
        if not math.isfinite(wall_weight) or wall_weight <= 0:
            raise ValueError("invalid wall lineweight threshold")
        lines, runs, stats = spatial.partition(raw, wall_weight)
        plan = Index(lines, wall_weight)
        stage = "scale"
        title, scale, zeros, dims, notes = measure.lettering(runs, pagebox)
        bar, graphic = measure.graphic(plan, title, scale, zeros, dims)
        stage = "x_chain"
        x, xd, xs = measure.chain(plan, 0, scale, dims)
        stage = "y_chain"
        y, yd, ys = measure.chain(plan, 1, scale, dims)
        if dims:
            raise Review("unassociated dimension", next(iter(dims)).bbox)
        region = plan.bbox
        stage = "rooms"
        model = planar.analyze(plan.model_lines(xs, ys))
        stage = "certificate"
        model["area"] = sum(r["area"] for r in model["rooms"])
        payload = certificate.encode(scale, {"X": x, "Y": y, "B": bar}, model)
        certificate.verify(payload)
        counts = {
            k + "s": sum(o["kind"] == k for o in plan.openings)
            for k in ("door", "window")
        }
        return {
            "status": "ACCEPTED",
            "page": page,
            "page_bbox": pagebox,
            "stats": stats,
            "scale": scale,
            "title": {"text": title.text, "bbox": title.bbox},
            "graphic_scale": graphic,
            "dimensions": {"x": xd, "y": yd},
            "model_origin_pt": (plan.levels[0][0], plan.levels[1][0]),
            "takeoff": {**model, **counts, "openings": plan.openings},
            "notes": notes,
            "certificate_sha256": hashlib.sha256(payload).hexdigest(),
        }
    except (ValueError, OSError, ArithmeticError) as exc:
        if isinstance(exc, pdf.PDFError):
            pagebox = exc.box
        return {
            "status": ABSTAIN,
            "page": page,
            "page_bbox": pagebox,
            "stats": stats,
            "review": [
                {
                    "stage": stage,
                    "reason": str(exc),
                    "bbox": getattr(exc, "box", region),
                }
            ],
        }
