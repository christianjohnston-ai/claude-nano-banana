#!/usr/bin/env python3
"""diff_check.py - prove an edit stayed local: what percent of the picture changed, and where.

    python3 diff_check.py BEFORE AFTER
    python3 diff_check.py BEFORE AFTER --box 15%,55%,40%,75%     # the edit was only allowed inside this box
    python3 diff_check.py BEFORE AFTER --mask allowed.png         # white (or opaque) = allowed to change

It prints the share of pixels that visibly changed (any colour channel moved more than --threshold out of 255),
where the change sits, and a verdict. It also writes a heat map next to AFTER (AFTER_diff.png): the after picture
dimmed, every changed pixel painted red, the allowed box outlined in green.

Why a threshold: Nano Banana 3 re-draws the whole picture on every edit, so every pixel moves a little (JPEG noise,
a tiny tone shift). Moves under ~30/255 are invisible; the threshold counts only changes a person would see.
Measured on real chained edits (2026-12-09): a mug recolour changed 2.42 % of pixels, a font change 0.83 %,
a translation 0.85 %, each against the picture before it.

Needs Pillow and numpy:  python3 -m pip install --user pillow numpy
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import numpy as np
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - message for people without the two libraries
    sys.exit("diff_check needs Pillow and numpy. Install them once with:\n"
             "  python3 -m pip install --user pillow numpy\n"
             "(if pip says 'externally-managed-environment', use:  brew install pillow numpy)")

LOCAL_LIMIT = 5.0  # percent; an edit of one object that changes more than this has probably moved other things


def load_rgb(path: str | Path) -> Image.Image:
    im = Image.open(path)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        # Flatten transparency onto white so a cutout compares by what a person sees.
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im.convert("RGBA"))
        return bg.convert("RGB")
    return im.convert("RGB")


def parse_box(text: str, w: int, h: int) -> tuple[int, int, int, int]:
    """'x0,y0,x1,y1' in pixels, or in percent of the picture ('10%,50%,40%,80%')."""
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 4:
        raise ValueError("--box needs four numbers: x0,y0,x1,y1 (pixels or percents)")
    out = []
    for i, p in enumerate(parts):
        full = w if i % 2 == 0 else h
        v = float(p[:-1]) / 100 * full if p.endswith("%") else float(p)
        out.append(int(round(min(max(v, 0), full))))
    x0, y0, x1, y1 = out
    if x1 <= x0 or y1 <= y0:
        raise ValueError("--box must have x1 > x0 and y1 > y0")
    return x0, y0, x1, y1


def load_mask(path: str, size: tuple[int, int]) -> np.ndarray:
    im = Image.open(path)
    if im.size != size:
        im = im.resize(size, Image.NEAREST)
    if im.mode in ("RGBA", "LA"):
        return np.asarray(im.getchannel("A")) > 127
    return np.asarray(im.convert("L")) > 127


def where_words(cx: float, cy: float) -> str:
    col = "left" if cx < 1 / 3 else ("right" if cx > 2 / 3 else "centre")
    row = "top" if cy < 1 / 3 else ("bottom" if cy > 2 / 3 else "middle")
    return "centre" if (row, col) == ("middle", "centre") else f"{row}-{col}"


def compare(before: str | Path, after: str | Path, threshold: int = 30, box: str | None = None,
            mask: str | None = None, max_outside: float = 1.0, heatmap: str | Path | None = "auto") -> dict:
    """Compare two pictures. Returns a dict of measurements (also used by nb3.py and restack.py)."""
    b_im, a_im = load_rgb(before), load_rgb(after)
    res: dict = {"before": str(before), "after": str(after), "threshold": threshold,
                 "before_size": list(b_im.size), "after_size": list(a_im.size), "size_changed": b_im.size != a_im.size}
    # A new SHAPE means the framing moved, which breaks "keep everything else the same". A new size with the same
    # shape is just a resolution change (e.g. an edit made at 2K from a 1K picture: 895x1120 -> 1817x2272, measured
    # 2026-12-10) and is fine. Shapes within 1 % count as the same (Google's sizes are rounded).
    ratio_b, ratio_a = b_im.size[0] / b_im.size[1], a_im.size[0] / a_im.size[1]
    res["shape_changed"] = abs(ratio_a / ratio_b - 1) > 0.01
    if res["size_changed"]:
        a_im = a_im.resize(b_im.size, Image.LANCZOS)  # compare at the before size so the numbers still mean something
    b = np.asarray(b_im).astype(np.int16)
    a = np.asarray(a_im).astype(np.int16)
    d = np.abs(a - b).max(axis=2)
    changed = d > threshold
    h, w = changed.shape
    res["changed_pct"] = round(100 * float(changed.mean()), 2)
    # Average move of the pixels that did NOT visibly change: a high value means the whole picture drifted in tone or
    # colour (a global re-grade), which the changed-pixel count alone would miss.
    still = ~changed
    res["mean_shift"] = round(float(np.abs(a - b)[still].mean()) if still.any() else 0.0, 2)
    ys, xs = np.nonzero(changed)
    if len(xs):
        x0, x1 = (int(v) for v in np.percentile(xs, [1, 99]))
        y0, y1 = (int(v) for v in np.percentile(ys, [1, 99]))
        res["change_box"] = [x0, y0, x1, y1]
        res["change_where"] = where_words(float(xs.mean()) / w, float(ys.mean()) / h)
    else:
        res["change_box"], res["change_where"] = None, "nowhere"

    allowed = None
    if box:
        bx = parse_box(box, w, h)
        allowed = np.zeros_like(changed)
        allowed[bx[1]:bx[3], bx[0]:bx[2]] = True
        res["box"] = list(bx)
    elif mask:
        allowed = load_mask(mask, (w, h))
        res["mask"] = str(mask)
    if allowed is not None:
        outside = ~allowed
        res["outside_changed_pct"] = round(100 * float(changed[outside].mean()) if outside.any() else 0.0, 2)
        res["inside_changed_pct"] = round(100 * float(changed[allowed].mean()) if allowed.any() else 0.0, 2)
        res["share_of_change_inside"] = round(100 * float(changed[allowed].sum()) / max(int(changed.sum()), 1), 1)
        ok = res["outside_changed_pct"] <= max_outside and not res["shape_changed"]
        res["verdict"] = "PASS" if ok else "FAIL"
        res["verdict_reason"] = (f"{res['outside_changed_pct']} % of the pixels outside the allowed area changed "
                                 f"(limit {max_outside:g} %)" + ("; the picture's shape changed" if res["shape_changed"] else ""))
    else:
        local = res["changed_pct"] <= LOCAL_LIMIT and not res["shape_changed"]
        res["verdict"] = "LOCAL" if local else "WIDE"
        res["verdict_reason"] = (f"{res['changed_pct']} % of pixels changed; local means at most {LOCAL_LIMIT:g} %"
                                 + ("; the picture's shape changed" if res["shape_changed"] else ""))
    if res["mean_shift"] > 8:
        res["warning"] = ("the whole picture shifted in tone or colour (average move "
                          f"{res['mean_shift']}/255), even where nothing visibly changed")

    if heatmap:
        out = Path(after).with_name(Path(after).stem + "_diff.png") if heatmap == "auto" else Path(heatmap)
        dim = (np.asarray(a_im.convert("L")).astype(np.float32) * 0.45).astype(np.uint8)
        rgb = np.stack([dim, dim, dim], axis=2)
        strength = np.clip(d.astype(np.float32) / 120.0, 0.35, 1.0)
        rgb[changed, 0] = (255 * strength[changed]).astype(np.uint8)
        rgb[changed, 1] = (40 * strength[changed]).astype(np.uint8)
        rgb[changed, 2] = (40 * strength[changed]).astype(np.uint8)
        hm = Image.fromarray(rgb)
        if res.get("box"):
            ImageDraw.Draw(hm).rectangle(res["box"], outline=(60, 220, 90), width=max(2, w // 300))
        hm.save(out)
        res["heatmap"] = str(out)
    return res


def report(res: dict) -> str:
    lines = [f"before: {res['before']} {res['before_size'][0]}x{res['before_size'][1]}",
             f"after:  {res['after']} {res['after_size'][0]}x{res['after_size'][1]}"]
    if res["shape_changed"]:
        lines.append("WARNING: the picture's shape changed, so the framing moved (compared at the before size)")
    elif res["size_changed"]:
        lines.append("note: same shape, new resolution (compared at the before size)")
    lines.append(f"changed: {res['changed_pct']} % of pixels (moved more than {res['threshold']}/255)")
    if res["change_box"]:
        x0, y0, x1, y1 = res["change_box"]
        lines.append(f"where:   x {x0}-{x1}, y {y0}-{y1} ({res['change_where']})")
    if "outside_changed_pct" in res:
        lines.append(f"inside the allowed area: {res['inside_changed_pct']} % changed; "
                     f"outside it: {res['outside_changed_pct']} % changed; "
                     f"{res['share_of_change_inside']} % of all change is inside")
    if res.get("warning"):
        lines.append("WARNING: " + res["warning"])
    lines.append(f"verdict: {res['verdict']}: {res['verdict_reason']}")
    if res.get("heatmap"):
        lines.append(f"heat map: {res['heatmap']}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--box", help="allowed area x0,y0,x1,y1 in pixels or percents (e.g. 15%%,55%%,40%%,75%%)")
    ap.add_argument("--mask", help="picture of the allowed area: white or opaque = allowed to change")
    ap.add_argument("--threshold", type=int, default=30, help="how far (0-255) a pixel must move to count (default 30)")
    ap.add_argument("--max-outside", type=float, default=1.0,
                    help="with --box/--mask: most percent of outside pixels allowed to change (default 1.0)")
    ap.add_argument("--heatmap", default="auto", help="where to write the heat map (default AFTER_diff.png; 'none' to skip)")
    ap.add_argument("--json", action="store_true", help="print the measurements as JSON")
    args = ap.parse_args()
    if args.box and args.mask:
        ap.error("use --box or --mask, not both")
    try:
        res = compare(args.before, args.after, args.threshold, args.box, args.mask, args.max_outside,
                      None if args.heatmap == "none" else args.heatmap)
    except (OSError, ValueError) as e:
        sys.exit(f"diff_check: {e}")
    print(json.dumps(res, indent=2) if args.json else report(res))
    sys.exit(0 if res["verdict"] in ("PASS", "LOCAL") else 3)


if __name__ == "__main__":
    main()
