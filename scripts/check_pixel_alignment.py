"""Opt-in Strict-PixelAlign auditor & Blender clean visible structural line projector.

Provides two subcommands:
1. `extract-lines` (runs inside headless Blender, read-only):
   Casts camera rays onto evaluated visible meshes (excluding outline hulls & ZZ_ backups)
   to render clean 2D structural lines (silhouette + occlusion depth jumps + normal creases)
   and an exact binary silhouette mask, free from dense wireframe triangle clutter.

   blender -b --factory-startup --disable-autoexec model.blend --python-exit-code 1 \
     -P check_pixel_alignment.py -- extract-lines --out-lines QA/vis_lines.png --out-mask QA/vis_mask.png

2. `audit` (runs in standalone Python with numpy + Pillow):
   Registers the reference illustration onto the model render using an optional single global
   2D similarity transform from independent calibration anchors (enforcing the Independent Anchor
   Rule: calibration anchors cannot be reused as verification checkpoints), then measures:
   - Rigid-ROI silhouette mask IoU
   - Multi-height horizontal scanline left/right edge pixel deltas (Δleft_px, Δright_px)
   - Optional landmark checkpoint & polyline pixel deviations
   Outputs a 3-panel visual alignment board + JSON report.

   python check_pixel_alignment.py audit --ref-img ref.png --model-img render.png \
     --visible-lines QA/vis_lines.png --out-board QA/pixel_align_board.png --out-json QA/pixel_align.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np


# ---------------------------------------------------------------------------
# Subcommand 1: Headless Blender Clean Visible Structural Line Extractor
# ---------------------------------------------------------------------------


def run_extract_lines_blender(argv: list[str]) -> int:
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    parser = argparse.ArgumentParser(prog="check_pixel_alignment.py extract-lines")
    parser.add_argument("--camera", default="", help="Camera object name (defaults to scene.camera)")
    parser.add_argument("--frame", type=int, help="Frame number to evaluate")
    parser.add_argument("--width", type=int, help="Output width (defaults to scene render resolution)")
    parser.add_argument("--height", type=int, help="Output height (defaults to scene render resolution)")
    parser.add_argument("--crease-deg", type=float, default=48.0, help="Normal crease threshold in degrees")
    parser.add_argument(
        "--include-env",
        action="store_true",
        help="Include studio/backdrop/floor meshes (excluded by default so character silhouette is isolated)",
    )
    parser.add_argument("--exclude-regex", default="", help="Optional extra regex of object/collection names to skip")
    parser.add_argument("--out-lines", type=Path, required=True, help="Output PNG path for clean visible lines")
    parser.add_argument("--out-mask", type=Path, help="Optional output PNG path for binary silhouette mask")
    args = parser.parse_args(argv)

    scene = bpy.context.scene
    if args.frame is not None:
        scene.frame_set(args.frame)

    # Temporarily mute Solidify modifiers used strictly for inverted-hull outlines so pure surface is measured
    muted_mods: list[tuple[bpy.types.Modifier, bool]] = []
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        for mod in obj.modifiers:
            if mod.type == "SOLIDIFY" and (
                "outline" in mod.name.lower() or "line" in mod.name.lower() or mod.material_offset > 0 and mod.use_flip_normals
            ):
                muted_mods.append((mod, mod.show_render))
                mod.show_render = False

    try:
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        cam_obj = bpy.data.objects.get(args.camera) if args.camera else scene.camera
        if cam_obj is None or cam_obj.type != "CAMERA":
            raise SystemExit("No active camera found; pass --camera NAME.")
        cam_eval = cam_obj.evaluated_get(depsgraph)
        cam_data: bpy.types.Camera = cam_eval.data
        if cam_data.type not in {"PERSP", "ORTHO"}:
            raise SystemExit(f"Unsupported camera type {cam_data.type}")

        pct = scene.render.resolution_percentage / 100.0
        w = args.width or max(1, round(scene.render.resolution_x * pct))
        h = args.height or max(1, round(scene.render.resolution_y * pct))

        cam_inv = cam_eval.matrix_world.normalized().inverted()
        vert_chunks: list[np.ndarray] = []
        tri_chunks: list[np.ndarray] = []
        id_chunks: list[np.ndarray] = []
        v_offset = 0
        part_id = 0

        import re

        env_rx = re.compile(
            r"(backdrop|background|cyclorama|studio|stage|turntable|floor|ground|horizon|skydome|^sky($|[._])|^bg($|[._])|^env($|[._])|^plane(\.\d+)?$)",
            re.IGNORECASE,
        )
        user_rx = re.compile(args.exclude_regex, re.IGNORECASE) if args.exclude_regex else None

        for inst in depsgraph.object_instances:
            obj = inst.object
            if obj.type != "MESH" or obj.hide_render or not inst.show_self:
                continue
            src = obj.original if hasattr(obj, "original") and obj.original else obj
            col_names = [c.name for c in src.users_collection]
            mat_names = [s.material.name for s in obj.material_slots if s.material is not None]
            if any(c.name.startswith("ZZ_") or c.hide_render for c in src.users_collection):
                continue
            if "outline" in obj.name.lower():
                continue
            if not args.include_env:
                if (
                    env_rx.search(obj.name)
                    or any(env_rx.search(cn) for cn in col_names)
                    or any(env_rx.search(mn) for mn in mat_names)
                ):
                    continue
            if user_rx and (user_rx.search(obj.name) or any(user_rx.search(cn) for cn in col_names)):
                continue

            mesh = obj.to_mesh()
            if mesh is None:
                continue
            try:
                mesh.calc_loop_triangles()
                n_tris = len(mesh.loop_triangles)
                if n_tris == 0:
                    continue
                co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
                mesh.vertices.foreach_get("co", co)
                co = co.reshape(-1, 3)
                tris = np.empty(n_tris * 3, dtype=np.int32)
                mesh.loop_triangles.foreach_get("vertices", tris)
                tris = tris.reshape(-1, 3)

                xform = np.asarray(cam_inv @ inst.matrix_world, dtype=np.float32)
                cam_co = co @ xform[:3, :3].T + xform[:3, 3]
                part_id += 1
                vert_chunks.append(cam_co)
                tri_chunks.append(tris + v_offset)
                id_chunks.append(np.full(n_tris, part_id, dtype=np.int32))
                v_offset += len(co)
            finally:
                obj.to_mesh_clear()

        if not tri_chunks:
            raise SystemExit("No visible evaluated geometry found in camera view.")

        all_verts = np.concatenate(vert_chunks, axis=0)
        all_tris = np.concatenate(tri_chunks, axis=0)
        tri_part_ids = np.concatenate(id_chunks, axis=0)
        bvh = BVHTree.FromPolygons(all_verts.tolist(), all_tris.tolist(), all_triangles=True)

        corners = np.asarray([v[:] for v in cam_data.view_frame(scene=scene)], dtype=np.float64)
        is_persp = cam_data.type == "PERSP"
        if is_persp:
            corners = corners / (-corners[:, 2:3])
        x0, y0 = corners[:, :2].min(axis=0)
        dx, dy = (corners[:, :2].max(axis=0) - np.array([x0, y0])) / np.array([w, h], dtype=np.float64)
        near_d, far_d = float(cam_data.clip_start), float(cam_data.clip_end)

        hit_ids = np.zeros((h, w), dtype=np.int32)
        z_buf = np.zeros((h, w), dtype=np.float32)
        n_buf = np.zeros((h, w, 3), dtype=np.float32)

        xs = (x0 + (np.arange(w, dtype=np.float64) + 0.5) * dx).tolist()
        cast = bvh.ray_cast
        ortho_dir = Vector((0.0, 0.0, -1.0))

        # Row index 0 is top of PNG image -> camera space highest Y
        for row in range(h):
            cy = float(y0 + (h - 0.5 - row) * dy)
            for col, cx in enumerate(xs):
                if is_persp:
                    rdir = Vector((cx, cy, -1.0))
                    rorig = near_d * rdir
                    rmax = (far_d - near_d) * rdir.length
                    rdir.normalize()
                else:
                    rdir = ortho_dir
                    rorig = Vector((cx, cy, -near_d))
                    rmax = far_d - near_d
                loc, norm, f_idx, _ = cast(rorig, rdir, rmax)
                if f_idx is not None:
                    hit_ids[row, col] = tri_part_ids[f_idx]
                    z_buf[row, col] = float(-loc.z)
                    n_buf[row, col] = (norm.x, norm.y, norm.z)

        if not np.any(hit_ids):
            raise SystemExit("Camera frustum hit zero foreground pixels.")

        cos_thresh = math.cos(math.radians(args.crease_deg))
        ink = np.zeros((h, w), dtype=bool)
        for axis, step_unit in ((0, float(dy)), (1, float(dx))):
            ids_v = np.swapaxes(hit_ids, 0, axis)
            zv = np.swapaxes(z_buf, 0, axis)
            nv = np.swapaxes(n_buf, 0, axis)
            ink_v = np.swapaxes(ink, 0, axis)

            part_edge = ids_v[1:] != ids_v[:-1]
            both_fg = (ids_v[1:] > 0) & (ids_v[:-1] > 0)
            ndot = np.einsum("ijk,ijk->ij", nv[1:], nv[:-1])
            dz = np.abs(np.diff(zv, axis=0))
            dz_pad = np.pad(dz, ((1, 1), (0, 0)), mode="edge")
            local_slope = np.maximum(dz_pad[2:], dz_pad[:-2])
            pitch = step_unit * np.minimum(zv[1:], zv[:-1]) if is_persp else step_unit
            depth_jump = both_fg & (dz > 3.0 * pitch) & (dz > 2.2 * local_slope)
            crease = both_fg & (ndot < cos_thresh)

            stroke = part_edge | depth_jump | crease
            ink_v[1:] |= stroke

        def save_gray_png(path: Path, gray_float: np.ndarray) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Blender Image.pixels expects bottom-to-top row order
            flipped = np.flipud(gray_float)
            rgba = np.ones((h, w, 4), dtype=np.float32)
            rgba[:, :, 0] = flipped
            rgba[:, :, 1] = flipped
            rgba[:, :, 2] = flipped
            img = bpy.data.images.new("TmpOut", width=w, height=h, alpha=False)
            try:
                img.pixels.foreach_set(rgba.ravel())
                img.file_format = "PNG"
                img.filepath_raw = str(path.resolve())
                img.save()
            finally:
                bpy.data.images.remove(img)

        save_gray_png(args.out_lines, np.where(ink, 0.08, 1.0).astype(np.float32))
        if args.out_mask:
            save_gray_png(args.out_mask, np.where(hit_ids > 0, 1.0, 0.0).astype(np.float32))

        fg_ratio = round(float(np.mean(hit_ids > 0)), 4)
        ink_ratio = round(float(np.mean(ink)), 4)
        print(
            json.dumps(
                {
                    "status": "OK",
                    "resolution": [w, h],
                    "visible_parts": part_id,
                    "foreground_ratio": fg_ratio,
                    "ink_ratio": ink_ratio,
                    "out_lines": str(args.out_lines),
                    "out_mask": str(args.out_mask) if args.out_mask else None,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        return 0
    finally:
        for mod, prev in muted_mods:
            mod.show_render = prev


# ---------------------------------------------------------------------------
# Subcommand 2: Standalone Python Similarity Registration & Pixel-Align Audit
# ---------------------------------------------------------------------------


def solve_similarity_2d(pairs: list[tuple[tuple[float, float], tuple[float, float]]]) -> dict[str, Any]:
    """Fit orientation-preserving 2D similarity q ≈ s * R * p + t via complex least squares."""
    if len(pairs) < 2:
        raise ValueError("At least 2 independent anchor pairs are required for similarity registration.")
    p = np.array([complex(a[0], a[1]) for a, _ in pairs], dtype=np.complex128)
    q = np.array([complex(b[0], b[1]) for _, b in pairs], dtype=np.complex128)
    pm, qm = p.mean(), q.mean()
    denom = float(np.sum(np.abs(p - pm) ** 2))
    if denom < 1e-8:
        raise ValueError("Degenerate reference anchors (coincident points).")
    m = np.sum(np.conj(p - pm) * (q - qm)) / denom
    scale = float(np.abs(m))
    if scale < 1e-8:
        raise ValueError("Degenerate model anchors (zero scale).")
    t = qm - m * pm
    residuals = [round(float(abs((m * pi + t) - qi)), 3) for pi, qi in zip(p, q)]
    rot_deg = math.degrees(math.atan2(m.imag, m.real))
    return {
        "m_real": float(m.real),
        "m_imag": float(m.imag),
        "tx": float(t.real),
        "ty": float(t.imag),
        "scale": round(scale, 5),
        "rotation_deg": round(rot_deg, 4),
        "anchor_residuals_px": residuals,
        "max_anchor_residual_px": max(residuals),
    }


def transform_point(sim: dict[str, Any], xy: tuple[float, float]) -> tuple[float, float]:
    z = complex(sim["m_real"], sim["m_imag"]) * complex(xy[0], xy[1]) + complex(sim["tx"], sim["ty"])
    return float(z.real), float(z.imag)


def warp_pil_by_similarity(img: Any, sim: dict[str, Any], dst_size: tuple[int, int], fill: tuple[int, ...]) -> Any:
    from PIL import Image

    # PIL Image.transform AFFINE expects inverse mapping (dst -> src): p = (q - t) / m
    m = complex(sim["m_real"], sim["m_imag"])
    t = complex(sim["tx"], sim["ty"])
    inv_m = 1.0 / m
    inv_t = -t * inv_m
    # p_x = inv_m.real * q_x - inv_m.imag * q_y + inv_t.real
    # p_y = inv_m.imag * q_x + inv_m.real * q_y + inv_t.imag
    coeffs = (inv_m.real, -inv_m.imag, inv_t.real, inv_m.imag, inv_m.real, inv_t.imag)
    return img.transform(dst_size, Image.Transform.AFFINE, coeffs, resample=Image.Resampling.BICUBIC, fillcolor=fill)


def extract_foreground_mask(rgba: np.ndarray, bg_tol: float = 18.0) -> np.ndarray:
    """Extract foreground boolean mask from alpha channel (if present) or corner background color."""
    alpha = rgba[:, :, 3]
    if int(alpha.min()) < 245 and np.mean(alpha < 128) > 0.03:
        return alpha >= 128
    rgb = rgba[:, :, :3].astype(np.float32)
    h, w, _ = rgb.shape
    pad = max(2, min(h, w) // 40)
    corners = np.concatenate(
        [
            rgb[:pad, :pad].reshape(-1, 3),
            rgb[:pad, -pad:].reshape(-1, 3),
            rgb[-pad:, :pad].reshape(-1, 3),
            rgb[-pad:, -pad:].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_median = np.median(corners, axis=0)
    dist = np.linalg.norm(rgb - bg_median[None, None, :], axis=2)
    return dist > bg_tol


def resample_polyline(pts: list[tuple[float, float]], n: int = 101) -> np.ndarray:
    arr = np.asarray(pts, dtype=np.float64)
    if len(arr) < 2:
        raise ValueError("Polyline requires at least 2 points.")
    seg = np.linalg.norm(np.diff(arr, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = float(cum[-1])
    if total < 1e-6:
        raise ValueError("Zero-length polyline.")
    targets = np.linspace(0.0, total, n)
    xs = np.interp(targets, cum, arr[:, 0])
    ys = np.interp(targets, cum, arr[:, 1])
    return np.stack([xs, ys], axis=1)


def run_audit_python(argv: list[str]) -> int:
    from PIL import Image, ImageDraw

    parser = argparse.ArgumentParser(prog="check_pixel_alignment.py audit")
    parser.add_argument("--ref-img", type=Path, required=True, help="Reference 2D illustration PNG/JPG")
    parser.add_argument("--model-img", type=Path, required=True, help="3D model render PNG/JPG")
    parser.add_argument("--visible-lines", type=Path, help="Optional clean visible structural lines PNG from extract-lines")
    parser.add_argument("--model-mask", type=Path, help="Optional exact binary silhouette mask PNG from extract-lines")
    parser.add_argument("--spec-json", type=Path, help="Optional JSON with independent 'anchors', 'checkpoints', 'polylines'")
    parser.add_argument("--roi", default="0.0,0.0,1.0,1.0", help="Normalized rigid core ROI x0,y0,x1,y1")
    parser.add_argument("--scan-heights", default="0.15,0.28,0.42,0.56,0.70,0.85", help="Normalized scanline fractions inside union bbox")
    parser.add_argument("--bg-tol", type=float, default=18.0, help="Background color tolerance for opaque images")
    parser.add_argument("--min-iou", type=float, default=0.82, help="Minimum rigid-core silhouette IoU in --strict mode")
    parser.add_argument("--max-scanline-px", type=float, default=16.0, help="Maximum median scanline edge error (px) in --strict mode")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if Strict-PixelAlign thresholds or anchor rules fail")
    parser.add_argument("--out-board", type=Path, required=True, help="Output 3-panel diagnostic board PNG")
    parser.add_argument("--out-json", type=Path, help="Optional JSON report path")
    args = parser.parse_args(argv)

    ref_pil = Image.open(args.ref_img).convert("RGBA")
    mod_pil = Image.open(args.model_img).convert("RGBA")
    mw, mh = mod_pil.size

    # Extract reference foreground mask BEFORE warping so out-of-bounds border fill never pollutes background detection
    raw_ref_mask_pil = Image.fromarray((extract_foreground_mask(np.asarray(ref_pil), bg_tol=args.bg_tol).astype(np.uint8) * 255), mode="L")

    violations: list[str] = []
    registration_info: dict[str, Any] = {"mode": "isotropic_fit_no_anchors"}
    spec: dict[str, Any] = {}

    if args.spec_json:
        spec = json.loads(args.spec_json.read_text(encoding="utf-8-sig"))
        anchors_dict: dict[str, Any] = spec.get("anchors") or {}
        chk_dict: dict[str, Any] = spec.get("checkpoints") or {}
        poly_dict: dict[str, Any] = spec.get("polylines") or {}

        # Independent Anchor Rule: anchors used to calibrate transform CANNOT be reused as verification targets
        overlap_names = sorted((set(anchors_dict.keys()) & set(chk_dict.keys())) | (set(anchors_dict.keys()) & set(poly_dict.keys())))
        if overlap_names:
            violations.append(f"anchor_reused_as_verification_target({overlap_names})")

        if anchors_dict:
            pairs = [((float(v[0][0]), float(v[0][1])), (float(v[1][0]), float(v[1][1]))) for v in anchors_dict.values()]
            sim = solve_similarity_2d(pairs)
            registration_info = {"mode": "independent_anchor_similarity", "anchors": list(anchors_dict.keys()), **sim}
            ref_registered = warp_pil_by_similarity(ref_pil, sim, (mw, mh), fill=(255, 255, 255, 0))
            ref_mask_registered = warp_pil_by_similarity(raw_ref_mask_pil, sim, (mw, mh), fill=0)
        else:
            sim = None
            ref_registered = ref_pil
            ref_mask_registered = raw_ref_mask_pil
    else:
        sim = None
        ref_registered = ref_pil
        ref_mask_registered = raw_ref_mask_pil

    if ref_registered.size != (mw, mh):
        # Preserve aspect ratio (no non-uniform horizontal/vertical stretching!)
        rw, rh = ref_registered.size
        scale = min(mw / rw, mh / rh)
        nw, nh = max(1, round(rw * scale)), max(1, round(rh * scale))
        resized = ref_registered.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (mw, mh), (255, 255, 255, 0))
        ox, oy = (mw - nw) // 2, (mh - nh) // 2
        canvas.paste(resized, (ox, oy))
        ref_registered = canvas

        m_resized = ref_mask_registered.resize((nw, nh), Image.Resampling.NEAREST)
        m_canvas = Image.new("L", (mw, mh), 0)
        m_canvas.paste(m_resized, (ox, oy))
        ref_mask_registered = m_canvas
        registration_info.update({"isotropic_scale": round(scale, 5), "offset_px": [ox, oy]})

    ref_np = np.asarray(ref_registered)
    mod_np = np.asarray(mod_pil)
    ref_mask = np.asarray(ref_mask_registered) >= 128
    if args.model_mask and args.model_mask.exists():
        mm_pil = Image.open(args.model_mask).convert("L").resize((mw, mh), Image.Resampling.NEAREST)
        mod_mask = np.asarray(mm_pil) >= 128
    else:
        mod_mask = extract_foreground_mask(mod_np, bg_tol=args.bg_tol)

    rx0, ry0, rx1, ry1 = [float(x) for x in args.roi.split(",")]
    ix0, iy0 = max(0, int(rx0 * mw)), max(0, int(ry0 * mh))
    ix1, iy1 = min(mw, int(rx1 * mw)), min(mh, int(ry1 * mh))
    roi_mask = np.zeros((mh, mw), dtype=bool)
    roi_mask[iy0:iy1, ix0:ix1] = True

    ref_roi = ref_mask & roi_mask
    mod_roi = mod_mask & roi_mask
    inter = int(np.sum(ref_roi & mod_roi))
    union = int(np.sum(ref_roi | mod_roi))
    iou = round(inter / max(1, union), 4)

    if iou < args.min_iou:
        violations.append(f"silhouette_iou_below_threshold({iou}<{args.min_iou})")

    # Horizontal scanline measurements inside the union vertical span
    union_rows = np.flatnonzero(np.any(ref_roi | mod_roi, axis=1))
    scan_results: list[dict[str, Any]] = []
    abs_edge_deltas: list[float] = []

    if len(union_rows) >= 4:
        top_y, bot_y = int(union_rows[0]), int(union_rows[-1])
        span_y = max(1, bot_y - top_y)
        fracs = [float(f) for f in args.scan_heights.split(",") if f.strip()]
        for frac in fracs:
            y = min(mh - 1, max(0, round(top_y + frac * span_y)))
            r_xs = np.flatnonzero(ref_roi[y])
            m_xs = np.flatnonzero(mod_roi[y])
            if len(r_xs) == 0 or len(m_xs) == 0:
                scan_results.append({"height_frac": frac, "y_px": y, "status": "missing_span"})
                continue
            rl, rr = int(r_xs[0]), int(r_xs[-1])
            ml, mr = int(m_xs[0]), int(m_xs[-1])
            dl = ml - rl
            dr = mr - rr
            abs_edge_deltas.extend([abs(dl), abs(dr)])
            if abs(dl) <= 3 and abs(dr) <= 3:
                pattern = "aligned"
            elif dl * dr > 0 and abs(dl - dr) <= max(6, 0.35 * abs(dl + dr)):
                pattern = "global_shift_x"
            elif dl < -3 and dr > 3:
                pattern = "model_too_wide"
            elif dl > 3 and dr < -3:
                pattern = "model_too_narrow"
            else:
                pattern = "asymmetric_deviation"
            scan_results.append(
                {
                    "height_frac": frac,
                    "y_px": y,
                    "ref_span_px": [rl, rr],
                    "model_span_px": [ml, mr],
                    "delta_left_px": dl,
                    "delta_right_px": dr,
                    "width_diff_px": (mr - ml) - (rr - rl),
                    "diagnosis": pattern,
                }
            )

    median_scan_err = round(float(np.median(abs_edge_deltas)), 2) if abs_edge_deltas else 999.0
    if median_scan_err > args.max_scanline_px:
        violations.append(f"scanline_median_edge_error_exceeded({median_scan_err}px>{args.max_scanline_px}px)")

    # Optional independent checkpoints & polylines from spec
    checkpoint_metrics: dict[str, Any] = {}
    polyline_metrics: dict[str, Any] = {}
    if spec and sim is not None:
        for name, pair in (spec.get("checkpoints") or {}).items():
            tx, ty = transform_point(sim, (float(pair[0][0]), float(pair[0][1])))
            ax, ay = float(pair[1][0]), float(pair[1][1])
            dist_px = round(math.hypot(ax - tx, ay - ty), 3)
            checkpoint_metrics[name] = {"target_px": [round(tx, 2), round(ty, 2)], "actual_px": [ax, ay], "error_px": dist_px}
        for name, pair in (spec.get("polylines") or {}).items():
            ref_pts = [transform_point(sim, (float(p[0]), float(p[1]))) for p in pair["ref"]]
            mod_pts = [(float(p[0]), float(p[1])) for p in pair["model"]]
            ra = resample_polyline(ref_pts, 101)
            ma = resample_polyline(mod_pts, 101)
            dists = np.linalg.norm(ma - ra, axis=1)
            polyline_metrics[name] = {
                "mean_px": round(float(dists.mean()), 3),
                "max_px": round(float(dists.max()), 3),
                "max_at_arc_pct": int(np.argmax(dists)),
            }

    # Compose 3-panel visual diagnostic board
    def composite_on_white(arr_rgba: np.ndarray) -> np.ndarray:
        a = arr_rgba[:, :, 3:4].astype(np.float32) / 255.0
        rgb = arr_rgba[:, :, :3].astype(np.float32)
        return np.clip(rgb * a + 255.0 * (1.0 - a), 0, 255).astype(np.uint8)

    p1 = Image.fromarray(composite_on_white(ref_np), mode="RGB")
    p3_arr = composite_on_white(mod_np)

    # Panel 2: Red (Ref only) / Cyan (Model only) / Soft Gray (Overlap) + Visible Geometry Lines
    diff_rgb = np.full((mh, mw, 3), 246, dtype=np.uint8)
    both = ref_roi & mod_roi
    only_ref = ref_roi & (~mod_roi)
    only_mod = mod_roi & (~ref_roi)
    diff_rgb[both] = [212, 218, 226]
    diff_rgb[only_ref] = [255, 110, 115]   # Red = Reference extends further / missing on 3D model
    diff_rgb[only_mod] = [75, 205, 245]    # Cyan = 3D model extends outside reference

    if args.visible_lines and args.visible_lines.exists():
        vl_pil = Image.open(args.visible_lines).convert("L").resize((mw, mh), Image.Resampling.BILINEAR)
        vl = np.asarray(vl_pil)
        ink_mask = vl < 180
        diff_rgb[ink_mask] = [28, 36, 56]
        p3_arr = np.where(ink_mask[:, :, None], (p3_arr.astype(np.int32) * 55 // 100).astype(np.uint8), p3_arr)

    p2 = Image.fromarray(diff_rgb, mode="RGB")
    p3 = Image.fromarray(p3_arr, mode="RGB")

    d1, d2 = ImageDraw.Draw(p1), ImageDraw.Draw(p2)
    for sc in scan_results:
        y = sc["y_px"]
        d1.line([(ix0, y), (ix1, y)], fill=(120, 160, 255), width=1)
        if "ref_span_px" in sc:
            rl, rr = sc["ref_span_px"]
            ml, mr = sc["model_span_px"]
            d2.line([(rl, y - 4), (rl, y + 4)], fill=(220, 30, 50), width=2)
            d2.line([(rr, y - 4), (rr, y + 4)], fill=(220, 30, 50), width=2)
            d2.line([(ml, y - 4), (ml, y + 4)], fill=(0, 130, 210), width=2)
            d2.line([(mr, y - 4), (mr, y + 4)], fill=(0, 130, 210), width=2)

    gap = 12
    board = Image.new("RGB", (mw * 3 + gap * 2, mh), (22, 26, 36))
    board.paste(p1, (0, 0))
    board.paste(p2, (mw + gap, 0))
    board.paste(p3, ((mw + gap) * 2, 0))
    args.out_board.parent.mkdir(parents=True, exist_ok=True)
    board.save(args.out_board)

    report = {
        "mode": "Strict-PixelAlign (Opt-In Verification)",
        "anti_flat_relief_reminder": "Mandatory companion check: verify 45-deg oblique & 90-deg profile clay renders so depth volume was not flattened to game front IoU.",
        "resolution": [mw, mh],
        "roi": [ix0, iy0, ix1, iy1],
        "registration": registration_info,
        "silhouette_iou": iou,
        "scanline_median_abs_edge_px": median_scan_err,
        "scanlines": scan_results,
        "checkpoints": checkpoint_metrics,
        "polylines": polyline_metrics,
        "out_board": str(args.out_board),
        "ok": len(violations) == 0,
        "violations": violations,
    }
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[{'PASS' if report['ok'] else 'FAIL'}] IoU={iou} median_scan_err={median_scan_err}px violations={violations}", flush=True)
    if args.strict and not report["ok"]:
        return 1
    return 0


def main() -> int:
    # Support invocation both via `blender -P check_pixel_alignment.py -- extract-lines ...`
    # and `python check_pixel_alignment.py audit ...`
    raw_argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    if not raw_argv or raw_argv[0] in {"-h", "--help"}:
        print(__doc__)
        return 0
    subcmd = raw_argv[0]
    rest = raw_argv[1:]
    if subcmd == "extract-lines":
        return run_extract_lines_blender(rest)
    if subcmd == "audit":
        return run_audit_python(rest)
    raise SystemExit(f"Unknown subcommand {subcmd!r}; expected 'extract-lines' or 'audit'.")


if __name__ == "__main__":
    sys.exit(main())
