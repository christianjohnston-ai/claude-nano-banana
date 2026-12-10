#!/usr/bin/env python3
"""restack.py - put transparent layers back exactly where they belong, re-stack them, and measure the result.

    python3 restack.py ORIGINAL LAYER [LAYER ...] [--background PLATE] [--out DIR] [--order auto|given]

ORIGINAL  the picture the layers were cut from
LAYER     transparent PNG cutouts of objects in it (from `nb3.py cutout` or `nb3.py layers`)
PLATE     the clean background with the objects removed (from `nb3.py remove` or layer 0 of `nb3.py layers`);
          without it the lined-up layers are laid over the original itself, which shows how well each one fits

Why this exists: Nano Banana 3 DRAWS each layer; it does not copy pixels. Even when told to keep an object at its
exact position and size, a cutout can come back moved or resized (our 2026-12-09 test: the sign came back smaller
and shifted left, the croissant larger and centred). Stacking layers as returned then puts things in the wrong place.
This script finds each layer's real position and scale on the original (masked, normalised cross-correlation,
searched coarse to fine over scale 0.33x to 3x), writes each lined-up layer at full canvas size, stacks them on the
background, and reports how far each layer moved and how much of the rebuilt picture differs from the original,
before and after the line-up.

Output in --out (default ./restack): aligned_<layer>.png for each layer, restacked.png, as_returned.png,
layers.json (position, scale, match score and stacking order of every layer) and heat maps of what differs.

Needs Pillow and numpy:  python3 -m pip install --user pillow numpy
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except ImportError:  # pragma: no cover
    sys.exit("restack needs Pillow and numpy. Install them once with:\n  python3 -m pip install --user pillow numpy\n"
             "(if pip says 'externally-managed-environment', use:  brew install pillow numpy)")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diff_check  # noqa: E402

EPS = 1e-4          # keeps flat, featureless areas from scoring as matches
MIN_INSIDE = 0.6    # a candidate position must keep at least 60 % of the layer inside the picture
COARSE_LONG = 320   # long side of the picture for the first, wide search


def to_arr(im: Image.Image) -> np.ndarray:
    return np.asarray(im).astype(np.float32) / 255.0


def fast_len(n: int) -> int:
    """Smallest m >= n whose only prime factors are 2, 3 and 5. FFTs of such sizes are many times faster than FFTs of
    awkward sizes (a large prime can make one FFT 10x slower), and padding further changes nothing in the result."""
    m = n
    while True:
        k = m
        for p in (2, 3, 5):
            while k % p == 0:
                k //= p
        if k == 1:
            return m
        m += 1


def kfft(k: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    """FFT of a kernel, flipped, so that multiplying by it correlates."""
    return np.fft.rfft2(k[::-1, ::-1], shape)


def corr(a_f: np.ndarray, k_f: np.ndarray, hw: tuple[int, int], shape: tuple[int, int],
         out_hw: tuple[int, int]) -> np.ndarray:
    """Valid cross-correlation from two FFTs at `shape`: a_f of the picture, k_f of an (h, w) kernel (from kfft)."""
    h, w = hw
    full = np.fft.irfft2(a_f * k_f, shape)
    return full[h - 1:h - 1 + out_hw[0], w - 1:w - 1 + out_hw[1]]


def zncc_map(src: np.ndarray, tpl: np.ndarray, m: np.ndarray, pad: int,
             valid: np.ndarray | None = None) -> tuple[np.ndarray, int]:
    """Masked zero-mean normalised cross-correlation of template tpl (h,w,3) with weights m (h,w) over src (H,W,3).

    The source is zero-padded by `pad` on every side with a validity mask (`valid`, 1 = real picture pixel), so a
    layer that runs off the edge of the picture can still be found. Returns (score map, pad); map[y, x] is the score
    with the template's top-left at (x - pad, y - pad) in source pixels. Positions that leave less than MIN_INSIDE of
    the layer inside the picture score -1.
    """
    H, W, _ = src.shape
    h, w = m.shape
    P = np.pad(src, ((pad, pad), (pad, pad), (0, 0)))
    V = np.pad(np.ones((H, W), np.float32) if valid is None else valid.astype(np.float32), pad)
    Hp, Wp = V.shape
    out_hw = (Hp - h + 1, Wp - w + 1)
    if out_hw[0] < 1 or out_hw[1] < 1:
        return np.full((1, 1), -1.0, np.float32), pad
    shape = (fast_len(Hp + h - 1), fast_len(Wp + w - 1))
    hw = (h, w)
    Vf = np.fft.rfft2(V, shape)
    mf = kfft(m, shape)  # the weights' FFT is shared by every channel's picture-side sums
    n = corr(Vf, mf, hw, shape, out_hw)
    nn = np.maximum(n, 1e-6)
    total = m.sum()
    scores = np.zeros(out_hw, np.float64)
    for c in range(3):
        I = P[:, :, c].astype(np.float64)
        T = tpl[:, :, c].astype(np.float64)
        If, I2f = np.fft.rfft2(I * V, shape), np.fft.rfft2(I * I * V, shape)
        mTf, mTTf = kfft(m * T, shape), kfft(m * T * T, shape)
        mu_i = corr(If, mf, hw, shape, out_hw) / nn
        var_i = corr(I2f, mf, hw, shape, out_hw) / nn - mu_i ** 2
        mu_t = corr(Vf, mTf, hw, shape, out_hw) / nn
        var_t = corr(Vf, mTTf, hw, shape, out_hw) / nn - mu_t ** 2
        cov = corr(If, mTf, hw, shape, out_hw) / nn - mu_i * mu_t
        scores += cov / np.sqrt((np.maximum(var_i, 0) + EPS) * (np.maximum(var_t, 0) + EPS))
    scores /= 3
    scores[n < MIN_INSIDE * total] = -1
    return scores, pad


def window(full: np.ndarray, x0: int, y0: int, ww: int, hh: int) -> tuple[np.ndarray, np.ndarray]:
    """A ww x hh cut of `full` whose top-left is (x0, y0), which may hang off the picture; returns (pixels, valid)."""
    H, W, _ = full.shape
    win = np.zeros((hh, ww, 3), np.float32)
    valid = np.zeros((hh, ww), np.float32)
    sx0, sy0, sx1, sy1 = max(x0, 0), max(y0, 0), min(x0 + ww, W), min(y0 + hh, H)
    if sx1 > sx0 and sy1 > sy0:
        win[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = full[sy0:sy1, sx0:sx1]
        valid[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = 1
    return win, valid


def prep_layer(layer: Image.Image) -> tuple[Image.Image, tuple[int, int]]:
    """Crop a full-canvas cutout to its object (alpha > 50 %), keeping where the crop sat on the layer's canvas."""
    a = np.asarray(layer.getchannel("A"))
    ys, xs = np.nonzero(a > 127)
    if not len(xs):
        raise ValueError("the layer is fully transparent: nothing to line up")
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    return layer.crop((x0, y0, x1, y1)), (x0, y0)


def scaled(crop: Image.Image, s: float) -> tuple[np.ndarray, np.ndarray]:
    w, h = max(1, round(crop.width * s)), max(1, round(crop.height * s))
    a = to_arr(crop.resize((w, h), Image.LANCZOS))
    m = a[:, :, 3]
    m = np.where(m > 0.1, m, 0.0).astype(np.float32)  # ignore the faint alpha noise around generated cutouts
    return a[:, :, :3], m


def align(original: Image.Image, layer: Image.Image) -> dict:
    """Best scale and top-left position (in original pixels) of a cutout's object on the original picture."""
    crop, (cx0, cy0) = prep_layer(layer)
    W, H = original.size
    s0 = max(W, H) / max(layer.size)  # the layer canvas may be a different resolution from the original
    f = max(1.0, max(W, H) / COARSE_LONG)
    small = to_arr(original.convert("RGB").resize((round(W / f), round(H / f)), Image.LANCZOS))

    # 1. wide search at low resolution, scale 0.33x to 3x of what the model returned
    cands = []
    for s in np.geomspace(0.33, 3.0, 41) * s0:
        tpl, m = scaled(crop, s / f)
        if min(m.shape) < 6 or m.shape[0] > small.shape[0] * 1.5 or m.shape[1] > small.shape[1] * 1.5:
            continue
        sc, pad = zncc_map(small, tpl, m, max(m.shape) // 3)
        iy, ix = np.unravel_index(int(np.argmax(sc)), sc.shape)
        cands.append((float(sc[iy, ix]), float(s), (ix - pad) * f, (iy - pad) * f))
    if not cands:
        raise ValueError("the layer's object is too small or too large to search for")
    cands.sort(reverse=True)
    # Neighbouring scales find the same spot; keep up to 3 DIFFERENT spots that score close to the best one.
    picked = []
    for c in cands:
        if c[0] < cands[0][0] - 0.05 or len(picked) == 3:
            break
        if all(abs(np.log(c[1] / p[1])) > 0.08 or abs(c[2] - p[2]) + abs(c[3] - p[3]) > 4 * f for p in picked):
            picked.append(c)

    # 2. fine search at full resolution around each picked spot, scale +-8 % in 1 % steps (the wide search steps
    #    5.7 % apart, so +-8 % always covers the true scale)
    full = to_arr(original.convert("RGB"))
    best = None

    def try_at(s: float, x_c: float, y_c: float, r: int) -> None:
        nonlocal best
        tpl, m = scaled(crop, s)
        h, w = m.shape
        x_lo, y_lo = int(round(x_c)) - r, int(round(y_c)) - r
        win, valid = window(full, x_lo, y_lo, w + 2 * r, h + 2 * r)
        sc, _ = zncc_map(win, tpl, m, 0, valid)
        iy, ix = np.unravel_index(int(np.argmax(sc)), sc.shape)
        score = float(sc[iy, ix])
        if best is None or score > best[0]:
            best = (score, float(s), x_lo + ix, y_lo + iy, w, h)

    # The score is sharp in scale (1 % off can drop a perfect match from 0.99 to 0.83), and the commonest true answer
    # is "the layer was already in place", which a 1 % grid can step over. So test exactly that first.
    try_at(s0, cx0 * s0, cy0 * s0, 3)
    r = int(2 * f) + 4
    for _, s_c, x_c, y_c in picked:
        for s in s_c * np.linspace(0.92, 1.08, 17):
            try_at(s, x_c, y_c, r)
    # 3. polish: +-1 % in 0.2 % steps, +-3 px, around the winner
    _, s_b, x_b, y_b, _, _ = best
    for s in s_b * np.linspace(0.99, 1.01, 11):
        try_at(s, x_b, y_b, 3)
    score, s, x, y, w, h = best
    return {"score": round(score, 3), "scale": round(s, 4), "scale_vs_returned": round(s / s0, 3),
            "x": int(x), "y": int(y), "w": int(w), "h": int(h),
            "moved_x": int(round(x - cx0 * s0)), "moved_y": int(round(y - cy0 * s0)), "crop": crop}


def place(crop: Image.Image, fit: dict, size: tuple[int, int]) -> Image.Image:
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    canvas.paste(crop.resize((fit["w"], fit["h"]), Image.LANCZOS), (fit["x"], fit["y"]))
    return canvas


def run(original_path, background_path, layer_paths, out_dir, labels=None, order="auto") -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    original = Image.open(original_path).convert("RGB")
    size = original.size
    bg = Image.open(background_path).convert("RGBA") if background_path else original.convert("RGBA")
    if bg.size != size:
        print(f"note: background is {bg.size[0]}x{bg.size[1]}, original {size[0]}x{size[1]}; resized to match")
        bg = bg.resize(size, Image.LANCZOS)
    layers = []
    for i, p in enumerate(layer_paths):
        p = Path(p)
        lay = Image.open(p).convert("RGBA")
        print(f"lining up layer {i + 1} of {len(layer_paths)} ({p.name}) ...", flush=True)
        fit = align(original, lay)
        aligned = place(fit.pop("crop"), fit, size)
        af = out / f"aligned_{p.stem}.png"
        aligned.save(af)
        as_returned = lay if lay.size == size else lay.resize(size, Image.LANCZOS)
        a = np.asarray(aligned.getchannel("A"))
        ys = np.nonzero(a.max(axis=1) > 127)[0]
        layers.append({"label": (labels[i] if labels and i < len(labels) else p.stem), "file": str(p),
                       "aligned_file": str(af), "bottom": int(ys.max()) if len(ys) else 0, **fit,
                       "_aligned": aligned, "_returned": as_returned})
    if order == "auto":
        # Things lower in the frame are usually nearer the camera: stack from the highest bottom edge to the lowest.
        layers.sort(key=lambda L: L["bottom"])
    restacked, naive = bg.copy(), bg.copy()
    for z, L in enumerate(layers):
        restacked.alpha_composite(L.pop("_aligned"))
        naive.alpha_composite(L.pop("_returned"))
        L["z"] = z
    restacked.convert("RGB").save(out / "restacked.png")
    naive.convert("RGB").save(out / "as_returned.png")
    after = diff_check.compare(original_path, out / "restacked.png", heatmap=out / "restacked_diff.png")
    before = diff_check.compare(original_path, out / "as_returned.png", heatmap=out / "as_returned_diff.png")
    summary = {"original": str(original_path), "background": str(background_path) if background_path else None,
               "layers": layers, "restacked_changed_pct": after["changed_pct"],
               "as_returned_changed_pct": before["changed_pct"], "out": str(out)}
    (out / "layers.json").write_text(json.dumps(summary, indent=2))
    for L in layers:
        mv = f"moved {abs(L['moved_x'])} px {'right' if L['moved_x'] >= 0 else 'left'}, " \
             f"{abs(L['moved_y'])} px {'down' if L['moved_y'] >= 0 else 'up'}"
        warn = "  WEAK MATCH: check this layer by eye" if L["score"] < 0.5 else ""
        print(f"layer {L['z']} {L['label']}: {mv}, {L['scale_vs_returned']:.0%} of returned size, "
              f"match {L['score']:.2f}{warn}")
    print(f"rebuilt picture vs original: {after['changed_pct']} % of pixels differ after line-up "
          f"({before['changed_pct']} % with the layers as returned)")
    print(f"saved in {out}: restacked.png, layers.json, aligned_*.png, heat maps")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("original")
    ap.add_argument("layers", nargs="+")
    ap.add_argument("--background", help="clean background plate (default: the original itself)")
    ap.add_argument("--out", default="restack")
    ap.add_argument("--order", choices=("auto", "given"), default="auto",
                    help="stacking order: auto = by how low each object sits in the frame; given = as listed")
    a = ap.parse_args()
    try:
        run(a.original, a.background, a.layers, a.out, order=a.order)
    except (OSError, ValueError) as e:
        sys.exit(f"restack: {e}")


if __name__ == "__main__":
    main()
