"""Pixel-level verification for rendered PNGs: A/B/C gradient separation, white-tint HSV redlines, and driver Pixel Parity.

Modes:
1. A/B/C Gradient step check (prevents dead-black or indistinguishable A/B/C boards):
     python check_render_grades.py --grades A.png B.png C.png --roi 0.45,0.45,0.55,0.55 --min-step 15 --strict
2. White hair/frill anti-purple HSV saturation & value redline check:
     python check_render_grades.py --white-check front.png --roi 0.40,0.15,0.60,0.30 --max-sat 0.12 --min-val 0.80 --strict
3. Non-destructive driver encapsulation Pixel Parity check:
     python check_render_grades.py --parity confirmed_B.png driver_0.5.png --max-diff 0 --strict
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent))
from texture_contract import record


def crop_roi(rgb: np.ndarray, roi_spec: str) -> np.ndarray:
    vals = [float(x.strip()) for x in roi_spec.split(",")]
    if len(vals) != 4:
        raise ValueError(f"Expected x0,y0,x1,y1 ROI, got {roi_spec!r}")
    h, w, _ = rgb.shape
    if max(vals) <= 1.0:
        x0, y0, x1, y1 = int(round(vals[0] * w)), int(round(vals[1] * h)), int(round(vals[2] * w)), int(round(vals[3] * h))
    else:
        x0, y0, x1, y1 = int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3])
    x0, x1 = max(0, min(x0, w)), max(0, min(x1, w))
    y0, y1 = max(0, min(y0, h)), max(0, min(y1, h))
    if x0 >= x1 or y0 >= y1:
        raise ValueError(f"Empty ROI slice {(x0, y0, x1, y1)} for image {w}x{h}")
    return rgb[y0:y1, x0:x1]


def srgb_to_hsv(pixels_u8: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (saturation, value) in [0, 1] for an (N, 3) uint8 sRGB array."""
    f = pixels_u8.astype(np.float64) / 255.0
    cmax = f.max(axis=1)
    cmin = f.min(axis=1)
    delta = cmax - cmin
    sat = np.divide(delta, cmax, out=np.zeros_like(cmax), where=cmax > 1e-9)
    return sat, cmax


def sample_stats(path: Path, roi_spec: str, ignore_bright: int | None, mask: np.ndarray | None = None) -> dict[str, Any]:
    rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.uint8)
    patch = crop_roi(rgb, roi_spec).reshape(-1, 3)
    if mask is not None:
        patch = patch[mask]
    luma_all = 0.2126 * patch[:, 0] + 0.7152 * patch[:, 1] + 0.0722 * patch[:, 2]
    if ignore_bright is not None:
        keep = patch.max(axis=1) < ignore_bright
        if keep.any():
            patch = patch[keep]
            luma_all = luma_all[keep]
    sat, val = srgb_to_hsv(patch)
    return {
        "file": str(path),
        "sample_pixels": int(len(patch)),
        "median_srgb": [round(float(x), 2) for x in np.median(patch, axis=0)],
        "mean_luma_255": round(float(luma_all.mean()), 2),
        "median_luma_255": round(float(np.median(luma_all)), 2),
        "median_sat": round(float(np.median(sat)), 4),
        "p95_sat": round(float(np.percentile(sat, 95)), 4),
        "median_val": round(float(np.median(val)), 4),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grades", type=Path, nargs="+", help="Ordered A B C render PNGs to verify step separation")
    parser.add_argument("--min-step", type=float, default=15.0, help="Minimum sRGB median luma difference between adjacent grades")
    parser.add_argument("--ignore-bright", type=int, default=240, help="Exclude bright highlight/seam pixels >= threshold in grade ROI")
    parser.add_argument("--auto-changed", action="store_true", help="Focus grade sampling within ROI on foreground pixels that differ between first and last grade")
    parser.add_argument("--white-check", type=Path, nargs="+", help="Render PNGs to verify white shadow HSV saturation/value limits")
    parser.add_argument("--max-sat", type=float, default=0.12, help="Maximum median HSV saturation for white material shadows")
    parser.add_argument("--min-val", type=float, default=0.80, help="Minimum median HSV value for white material shadows")
    parser.add_argument("--roi", type=str, default="0.45,0.45,0.55,0.55", help="Normalized or pixel ROI x0,y0,x1,y1")
    parser.add_argument("--parity", type=Path, nargs=2, metavar=("REF_PNG", "TEST_PNG"), help="Verify pixel-exact parity between two renders")
    parser.add_argument("--max-diff", type=int, default=0, help="Maximum allowed per-channel sRGB absolute difference for --parity")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any check fails")
    parser.add_argument("--out", type=Path, help="Optional JSON report path")
    args = parser.parse_args()

    if not (args.grades or args.white_check or args.parity):
        raise SystemExit("Specify at least one of --grades, --white-check, or --parity")

    violations: list[str] = []
    report: dict[str, Any] = {"audit_signature": "anime-character-pipeline/grades-v1"}
    for key in ("grades", "white_check", "parity"):
        paths = getattr(args, key)
        if paths:
            report[key + "_files"] = [record(p) for p in paths]

    if args.grades:
        sizes = set()
        for image in args.grades:
            with Image.open(image) as frame:
                sizes.add(frame.size)
        if len(sizes) != 1:
            raise SystemExit("Grade images have different dimensions")
        if len(args.grades) < 2:
            raise SystemExit("--grades requires at least 2 images")
        fg_mask: np.ndarray | None = None
        if args.auto_changed:
            p0 = crop_roi(np.asarray(Image.open(args.grades[0].resolve()).convert("RGB"), dtype=np.int16), args.roi).reshape(-1, 3)
            p1 = crop_roi(np.asarray(Image.open(args.grades[-1].resolve()).convert("RGB"), dtype=np.int16), args.roi).reshape(-1, 3)
            if p0.shape != p1.shape:
                raise ValueError(f"Grade image ROI shape mismatch: {p0.shape} vs {p1.shape}")
            cand = np.abs(p1 - p0).max(axis=1) > 2
            if not cand.any():
                violations.append("no_changed_pixels_between_first_and_last_grade")
            else:
                fg_mask = cand
        rows = [sample_stats(p.resolve(), args.roi, args.ignore_bright, fg_mask) for p in args.grades]
        lumas = [r["median_luma_255"] for r in rows]
        steps = [round(abs(lumas[i + 1] - lumas[i]), 2) for i in range(len(lumas) - 1)]
        monotonic = all(lumas[i + 1] > lumas[i] for i in range(len(lumas) - 1)) or all(
            lumas[i + 1] < lumas[i] for i in range(len(lumas) - 1)
        )
        if not monotonic:
            violations.append(f"non_monotonic_grade_luma={lumas}")
        for idx, st in enumerate(steps):
            if st < args.min_step:
                violations.append(f"grade_step_{idx}_too_small({st}<{args.min_step})")
        report["grades"] = {"roi": args.roi, "min_step": args.min_step, "lumas": lumas, "steps": steps, "monotonic": monotonic, "samples": rows}

    if args.white_check:
        w_rows = [sample_stats(p.resolve(), args.roi, None) for p in args.white_check]
        for r in w_rows:
            if r["median_sat"] > args.max_sat:
                violations.append(f"white_purple_tint_sat({Path(r['file']).name}:{r['median_sat']}>{args.max_sat})")
            if r["median_val"] < args.min_val:
                violations.append(f"white_shadow_too_dark({Path(r['file']).name}:{r['median_val']}<{args.min_val})")
        report["white_check"] = {"roi": args.roi, "max_sat": args.max_sat, "min_val": args.min_val, "samples": w_rows}

    if args.parity:
        ref_p, tst_p = args.parity[0].resolve(), args.parity[1].resolve()
        a = np.asarray(Image.open(ref_p).convert("RGBA"), dtype=np.int16)
        b = np.asarray(Image.open(tst_p).convert("RGBA"), dtype=np.int16)
        if a.shape != b.shape:
            violations.append(f"parity_shape_mismatch({a.shape}!={b.shape})")
            report["parity"] = {"shape_a": list(a.shape), "shape_b": list(b.shape)}
        else:
            diff = np.abs(a - b)
            max_d = int(diff.max())
            mean_d = round(float(diff[:, :, :3].mean()), 5)
            changed_px = int((diff.max(axis=2) > args.max_diff).sum())
            if max_d > args.max_diff:
                violations.append(f"parity_max_diff({max_d}>{args.max_diff})")
            report["parity"] = {
                "ref": str(ref_p),
                "test": str(tst_p),
                "max_rgb_diff": int(diff[:, :, :3].max()),
                "max_rgba_diff": max_d,
                "mean_rgb_diff": mean_d,
                "changed_pixels": changed_px,
            }

    report["ok"] = len(violations) == 0
    report["violations"] = violations
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[{'PASS' if report['ok'] else 'FAIL'}] {json.dumps(report, ensure_ascii=False)}", flush=True)
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
