"""Gate 1.5 Anime Face Likeness & Anti-Western-Shading Diagnostic Tool.

Generates a 3-panel visual comparison board:
  [1. 2D Reference Face Crop] | [2. 50% Alpha + Red(Ref)/Cyan(3D) Edge Contour Overlay] | [3. 3D Render Face Crop]

And quantitatively checks three common 'Western 3D doll / heavy makeup' failure modes:
1. Front-lit cheek/face skin flatness (flags muddy PBR eye-socket/cheek gradient shading when p10/p90 luma < min_flat_ratio).
2. Blush delicacy (flags heavy high-saturation rouge blobs when blush_median_sat - skin_median_sat > max_blush_delta_sat).
3. Eyeliner softness (flags pure dead-black #000000 cat-eye eyeliner when p10 eyeliner value < min_eyeliner_val).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage as ndi


def crop_roi(arr: np.ndarray, roi_spec: str) -> np.ndarray:
    vals = [float(x.strip()) for x in roi_spec.split(",")]
    if len(vals) != 4:
        raise ValueError(f"Expected x0,y0,x1,y1 ROI, got {roi_spec!r}")
    h, w = arr.shape[:2]
    if max(vals) <= 1.0:
        x0, y0, x1, y1 = int(round(vals[0] * w)), int(round(vals[1] * h)), int(round(vals[2] * w)), int(round(vals[3] * h))
    else:
        x0, y0, x1, y1 = int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3])
    x0, x1 = max(0, min(x0, w)), max(0, min(x1, w))
    y0, y1 = max(0, min(y0, h)), max(0, min(y1, h))
    if x0 >= x1 or y0 >= y1:
        raise ValueError(f"Empty ROI {(x0, y0, x1, y1)} on {w}x{h}")
    return arr[y0:y1, x0:x1]


def srgb_to_sv(pixels_u8: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    f = pixels_u8.astype(np.float64) / 255.0
    cmax = f.max(axis=1)
    cmin = f.min(axis=1)
    sat = np.divide(cmax - cmin, cmax, out=np.zeros_like(cmax), where=cmax > 1e-9)
    return sat, cmax


def edge_mask(rgb_u8: np.ndarray, percentile: float = 88.0) -> np.ndarray:
    gray = 0.2126 * rgb_u8[:, :, 0] + 0.7152 * rgb_u8[:, :, 1] + 0.0722 * rgb_u8[:, :, 2]
    gx = ndi.sobel(gray, axis=1)
    gy = ndi.sobel(gray, axis=0)
    mag = np.hypot(gx, gy)
    thresh = max(18.0, float(np.percentile(mag, percentile)))
    return mag >= thresh


def build_overlay_board(ref_rgb: np.ndarray, ren_rgb: np.ndarray) -> Image.Image:
    h, w, _ = ref_rgb.shape
    blend = (0.5 * ref_rgb.astype(np.float32) + 0.5 * ren_rgb.astype(np.float32)).astype(np.uint8)
    e_ref = edge_mask(ref_rgb)
    e_ren = edge_mask(ren_rgb)

    overlay = blend.copy()
    # Red = 2D illustration contour; Cyan = 3D model contour; White/Yellow = exact overlap
    only_ref = e_ref & (~e_ren)
    only_ren = e_ren & (~e_ref)
    both = e_ref & e_ren
    overlay[only_ref] = [255, 55, 75]
    overlay[only_ren] = [40, 225, 255]
    overlay[both] = [255, 245, 140]

    gap = 12
    board = np.full((h, w * 3 + gap * 2, 3), 20, dtype=np.uint8)
    board[:, 0:w] = ref_rgb
    board[:, w + gap : w * 2 + gap] = overlay
    board[:, w * 2 + gap * 2 : w * 3 + gap * 2] = ren_rgb
    return Image.fromarray(board)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref-crop", type=Path, required=True, help="Cropped front face from original 2D illustration")
    parser.add_argument("--render-crop", type=Path, required=True, help="Aligned front face render from 3D model")
    parser.add_argument("--size", type=int, default=768, help="Normalized square comparison side in pixels")
    parser.add_argument("--skin-roi", type=str, help="Lit cheek/forehead skin ROI x0,y0,x1,y1 for flatness check")
    parser.add_argument("--min-flat-ratio", type=float, default=0.84, help="Min p10/p90 luma ratio on front-lit face skin (blocks muddy 3D AO)")
    parser.add_argument("--blush-roi", type=str, help="Cheek blush ROI x0,y0,x1,y1 (requires --skin-roi)")
    parser.add_argument("--max-blush-delta-sat", type=float, default=0.15, help="Max allowed blush HSV saturation excess over base skin")
    parser.add_argument("--eyeliner-roi", type=str, help="Upper eye/eyelash ROI x0,y0,x1,y1 to check darkest 10% lash pixels")
    parser.add_argument("--min-eyeliner-val", type=float, default=0.10, help="Min HSV value for darkest 10% eyeliner pixels (blocks pure #000000 heavy liner)")
    parser.add_argument("--out-board", type=Path, required=True, help="Output 3-panel PNG diagnostic board")
    parser.add_argument("--out-json", type=Path, help="Optional JSON metrics output")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any quantitative check fails")
    args = parser.parse_args()

    ref_im = Image.open(args.ref_crop.resolve()).convert("RGB").resize((args.size, args.size), Image.Resampling.LANCZOS)
    ren_im = Image.open(args.render_crop.resolve()).convert("RGB").resize((args.size, args.size), Image.Resampling.LANCZOS)
    ref_np = np.asarray(ref_im, dtype=np.uint8)
    ren_np = np.asarray(ren_im, dtype=np.uint8)

    board = build_overlay_board(ref_np, ren_np)
    args.out_board.parent.mkdir(parents=True, exist_ok=True)
    board.save(args.out_board.resolve())

    e_ref = ndi.binary_dilation(edge_mask(ref_np), iterations=3)
    e_ren = ndi.binary_dilation(edge_mask(ren_np), iterations=3)
    contour_iou = round(float((e_ref & e_ren).sum() / max(1, (e_ref | e_ren).sum())), 4)

    violations: list[str] = []
    metrics: dict[str, Any] = {
        "ref_crop": str(args.ref_crop),
        "render_crop": str(args.render_crop),
        "board": str(args.out_board),
        "dilated_contour_iou": contour_iou,
    }

    skin_med_sat: float | None = None
    if args.skin_roi:
        patch = crop_roi(ren_np, args.skin_roi).reshape(-1, 3)
        luma = 0.2126 * patch[:, 0] + 0.7152 * patch[:, 1] + 0.0722 * patch[:, 2]
        p10, p90 = float(np.percentile(luma, 10)), float(np.percentile(luma, 90))
        flat_ratio = round(p10 / max(1e-6, p90), 4)
        sat, _ = srgb_to_sv(patch)
        skin_med_sat = float(np.median(sat))
        metrics["skin_flatness"] = {"p10_luma": round(p10, 2), "p90_luma": round(p90, 2), "p10_p90_ratio": flat_ratio, "median_sat": round(skin_med_sat, 4)}
        if flat_ratio < args.min_flat_ratio:
            violations.append(f"muddy_3d_facial_shading(p10_p90_ratio={flat_ratio}<{args.min_flat_ratio})")

    if args.blush_roi:
        if skin_med_sat is None:
            raise SystemExit("--blush-roi requires --skin-roi as baseline skin saturation")
        b_patch = crop_roi(ren_np, args.blush_roi).reshape(-1, 3)
        b_sat, _ = srgb_to_sv(b_patch)
        b_med_sat = float(np.median(b_sat))
        delta_sat = round(b_med_sat - skin_med_sat, 4)
        metrics["blush"] = {"blush_median_sat": round(b_med_sat, 4), "delta_sat_over_skin": delta_sat}
        if delta_sat > args.max_blush_delta_sat:
            violations.append(f"over_saturated_heavy_blush(delta_sat={delta_sat}>{args.max_blush_delta_sat})")

    if args.eyeliner_roi:
        e_patch = crop_roi(ren_np, args.eyeliner_roi).reshape(-1, 3)
        _, vals = srgb_to_sv(e_patch)
        darkest_p10_val = round(float(np.percentile(vals, 10)), 4)
        ref_e_patch = crop_roi(ref_np, args.eyeliner_roi).reshape(-1, 3)
        _, ref_vals = srgb_to_sv(ref_e_patch)
        ref_p10_val = round(float(np.percentile(ref_vals, 10)), 4)
        effective_limit = min(args.min_eyeliner_val, max(0.03, ref_p10_val - 0.05))
        metrics["eyeliner"] = {"render_darkest_p10_val": darkest_p10_val, "ref_darkest_p10_val": ref_p10_val, "min_limit": round(effective_limit, 4)}
        if darkest_p10_val < effective_limit:
            violations.append(f"dead_black_heavy_eyeliner(p10_val={darkest_p10_val}<{effective_limit:.3f})")

    metrics["ok"] = len(violations) == 0
    metrics["violations"] = violations
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[{'PASS' if metrics['ok'] else 'FAIL'}] {json.dumps(metrics, ensure_ascii=False)}", flush=True)
    if args.strict and not metrics["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
