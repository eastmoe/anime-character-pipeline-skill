"""Read-only screen-pixel ray penetration probe for headless Blender scenes.

Given one or more render pixel coordinates (x, y) measured from the top-left (0, 0)
of a camera render, fires an exact camera ray through each pixel center and lists
ALL front- and back-facing evaluated mesh triangles intersected from near to far,
including object name, polygon index, material slot, interpolated UVs, and nearest
texel RGBA samples from directly referenced image textures.

Usage (read-only, never modifies or saves the .blend):
  blender -b --factory-startup --disable-autoexec character.blend --python-exit-code 1 \
    -P pixel_ray_probe.py -- --pixel 512,384 520,384 --out QA/pixel_hits.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import bpy
import numpy as np
from mathutils import Vector


def is_renderable_instance(inst: bpy.types.DepsgraphObjectInstance) -> bool:
    obj = inst.object
    if obj.type != "MESH" or obj.hide_render or not inst.show_self:
        return False
    src = obj.original if hasattr(obj, "original") and obj.original else obj
    for col in src.users_collection:
        if col.name.startswith("ZZ_") or col.hide_render:
            return False
    return True


def build_camera_ray(
    scene: bpy.types.Scene,
    cam_eval: bpy.types.Object,
    px: float,
    py: float,
    width: int,
    height: int,
) -> tuple[np.ndarray, np.ndarray, float, float]:
    cam_data: bpy.types.Camera = cam_eval.data
    if cam_data.type not in {"PERSP", "ORTHO"}:
        raise ValueError(f"Unsupported camera type: {cam_data.type}")

    corners = np.asarray([v[:] for v in cam_data.view_frame(scene=scene)], dtype=np.float64)
    is_persp = cam_data.type == "PERSP"
    if is_persp:
        corners = corners / (-corners[:, 2:3])

    min_xy = corners[:, :2].min(axis=0)
    span_xy = corners[:, :2].max(axis=0) - min_xy
    u = (px + 0.5) / float(width)
    v = 1.0 - (py + 0.5) / float(height)
    cx = float(min_xy[0] + u * span_xy[0])
    cy = float(min_xy[1] + v * span_xy[1])

    cam_mat = cam_eval.matrix_world.normalized()
    rot = cam_mat.to_3x3()
    if is_persp:
        local_dir = Vector((cx, cy, -1.0))
        ray_scale = float(local_dir.length)
        world_origin = np.asarray(cam_mat @ Vector((0.0, 0.0, 0.0)), dtype=np.float64)
        world_dir = np.asarray((rot @ local_dir).normalized(), dtype=np.float64)
    else:
        ray_scale = 1.0
        world_origin = np.asarray(cam_mat @ Vector((cx, cy, 0.0)), dtype=np.float64)
        world_dir = np.asarray((rot @ Vector((0.0, 0.0, -1.0))).normalized(), dtype=np.float64)

    t_near = float(cam_data.clip_start) * ray_scale
    t_far = float(cam_data.clip_end) * ray_scale
    return world_origin, world_dir, t_near, t_far


def ray_intersect_triangles(
    v0: np.ndarray,
    e1: np.ndarray,
    e2: np.ndarray,
    origin: np.ndarray,
    direction: np.ndarray,
    t_near: float,
    t_far: float,
) -> list[tuple[int, float, np.ndarray, bool]]:
    """Vectorized double-sided Moller-Trumbore ray-triangle test."""
    pvec = np.cross(direction, e2)
    det = np.einsum("ij,ij->i", e1, pvec)
    edge_scale = np.linalg.norm(e1, axis=1) * np.linalg.norm(e2, axis=1)
    valid = np.abs(det) > (1e-11 * edge_scale)
    if not np.any(valid):
        return []

    idx_valid = np.flatnonzero(valid)
    inv_det = 1.0 / det[idx_valid]
    tvec = origin - v0[idx_valid]
    u = np.einsum("ij,ij->i", tvec, pvec[idx_valid]) * inv_det
    keep_u = (u >= -1e-7) & (u <= 1.0 + 1e-7)
    if not np.any(keep_u):
        return []

    idx_u = idx_valid[keep_u]
    inv_det_u = inv_det[keep_u]
    u_u = u[keep_u]
    tvec_u = tvec[keep_u]
    qvec = np.cross(tvec_u, e1[idx_u])
    v = (qvec @ direction) * inv_det_u
    t = np.einsum("ij,ij->i", e2[idx_u], qvec) * inv_det_u

    keep_all = (v >= -1e-7) & (u_u + v <= 1.0 + 1e-7) & (t >= t_near) & (t <= t_far)
    if not np.any(keep_all):
        return []

    final_idx = idx_u[keep_all]
    final_t = t[keep_all]
    final_u = u_u[keep_all]
    final_v = v[keep_all]
    final_det = det[final_idx]

    results: list[tuple[int, float, np.ndarray, bool]] = []
    for tri_i, dist_val, bu, bv, d_sign in zip(final_idx, final_t, final_u, final_v, final_det):
        bary = np.array([1.0 - bu - bv, bu, bv], dtype=np.float64)
        results.append((int(tri_i), float(dist_val), bary, bool(d_sign > 0.0)))
    return results


def sample_material_images(
    mat: bpy.types.Material | None,
    uv_map: dict[str, list[float] | None],
    img_cache: dict[str, tuple[int, int, np.ndarray]],
) -> list[dict[str, Any]]:
    if mat is None or mat.node_tree is None or not uv_map:
        return []
    default_uv = next((coords for coords in uv_map.values() if coords is not None), None)
    if default_uv is None:
        return []

    samples: list[dict[str, Any]] = []
    seen_imgs: set[str] = set()
    for node in mat.node_tree.nodes:
        if node.mute or node.type != "TEX_IMAGE" or getattr(node, "image", None) is None:
            continue
        img: bpy.types.Image = node.image
        if img.name in seen_imgs:
            continue
        seen_imgs.add(img.name)

        uv_coords = default_uv
        for link in node.inputs["Vector"].links if "Vector" in node.inputs else []:
            if link.from_node.type == "UVMAP":
                layer_name = getattr(link.from_node, "uv_map", "")
                if layer_name in uv_map and uv_map[layer_name] is not None:
                    uv_coords = uv_map[layer_name]

        if img.name not in img_cache:
            w, h = int(img.size[0]), int(img.size[1])
            if w > 0 and h > 0 and len(img.pixels) == w * h * 4:
                buf = np.empty(w * h * 4, dtype=np.float32)
                img.pixels.foreach_get(buf)
                img_cache[img.name] = (w, h, buf.reshape(h, w, 4))
            else:
                img_cache[img.name] = (0, 0, np.empty((0, 0, 4), dtype=np.float32))

        w, h, arr = img_cache[img.name]
        rgba = None
        if w > 0 and h > 0 and uv_coords is not None:
            uu = float(uv_coords[0]) % 1.0
            vv = float(uv_coords[1]) % 1.0
            ix = min(w - 1, max(0, int(uu * w)))
            iy = min(h - 1, max(0, int(vv * h)))
            rgba = [round(float(c), 4) for c in arr[iy, ix]]

        samples.append(
            {
                "node": node.name,
                "image": img.name,
                "size": [w, h],
                "colorspace": getattr(img.colorspace_settings, "name", ""),
                "rgba": rgba,
            }
        )
    return samples


def parse_pixel_arg(raw: str) -> tuple[int, int]:
    parts = raw.split(",")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"Expected X,Y pixel coordinates, got {raw!r}")
    return int(parts[0].strip()), int(parts[1].strip())


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pixel", nargs="+", required=True, type=parse_pixel_arg, help="One or more X,Y pixel coords")
    parser.add_argument("--camera", default="", help="Optional camera object name (defaults to scene.camera)")
    parser.add_argument("--frame", type=int, help="Optional frame number to evaluate")
    parser.add_argument("--width", type=int, help="Override render width (defaults to scene resolution * percentage)")
    parser.add_argument("--height", type=int, help="Override render height (defaults to scene resolution * percentage)")
    parser.add_argument("--out", "--output", dest="out", type=Path, help="Optional JSON output path")
    args = parser.parse_args(argv)

    scene = bpy.context.scene
    if args.frame is not None:
        scene.frame_set(args.frame)
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()

    cam_obj = bpy.data.objects.get(args.camera) if args.camera else scene.camera
    if cam_obj is None or cam_obj.type != "CAMERA":
        raise SystemExit("No valid camera found in scene; pass --camera NAME.")
    cam_eval = cam_obj.evaluated_get(depsgraph)

    pct = scene.render.resolution_percentage / 100.0
    width = args.width or max(1, round(scene.render.resolution_x * pct))
    height = args.height or max(1, round(scene.render.resolution_y * pct))

    # Pre-extract evaluated mesh geometry once so multi-pixel queries run in milliseconds.
    prepared_meshes: list[dict[str, Any]] = []
    for inst in depsgraph.object_instances:
        if not is_renderable_instance(inst):
            continue
        obj = inst.object
        mesh = obj.to_mesh()
        if mesh is None:
            continue
        mesh.calc_loop_triangles()
        n_tris = len(mesh.loop_triangles)
        if n_tris == 0:
            obj.to_mesh_clear()
            continue

        verts = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
        mesh.vertices.foreach_get("co", verts)
        verts = verts.reshape(-1, 3)
        mat_w = np.asarray(inst.matrix_world, dtype=np.float64)
        world_verts = verts @ mat_w[:3, :3].T + mat_w[:3, 3]

        tri_v = np.empty(n_tris * 3, dtype=np.int32)
        tri_loops = np.empty(n_tris * 3, dtype=np.int32)
        tri_polys = np.empty(n_tris, dtype=np.int32)
        mesh.loop_triangles.foreach_get("vertices", tri_v)
        mesh.loop_triangles.foreach_get("loops", tri_loops)
        mesh.loop_triangles.foreach_get("polygon_index", tri_polys)
        tri_v = tri_v.reshape(-1, 3)
        tri_loops = tri_loops.reshape(-1, 3)

        poly_mat = np.empty(len(mesh.polygons), dtype=np.int32)
        mesh.polygons.foreach_get("material_index", poly_mat)

        uv_layers_data: dict[str, np.ndarray] = {}
        for layer in mesh.uv_layers:
            uv_buf = np.empty(len(mesh.loops) * 2, dtype=np.float64)
            layer.uv.foreach_get("vector", uv_buf)
            uv_layers_data[layer.name] = uv_buf.reshape(-1, 2)

        v0 = world_verts[tri_v[:, 0]]
        e1 = world_verts[tri_v[:, 1]] - v0
        e2 = world_verts[tri_v[:, 2]] - v0

        src_obj = obj.original if hasattr(obj, "original") and obj.original else obj
        cols = [c.name for c in src_obj.users_collection]
        mats = [s.material for s in obj.material_slots]

        prepared_meshes.append(
            {
                "name": obj.name,
                "collections": cols,
                "v0": v0,
                "e1": e1,
                "e2": e2,
                "tri_loops": tri_loops,
                "tri_polys": tri_polys,
                "poly_mat": poly_mat,
                "materials": mats,
                "uv_layers": uv_layers_data,
            }
        )
        obj.to_mesh_clear()

    img_cache: dict[str, tuple[int, int, np.ndarray]] = {}
    queries_out: list[dict[str, Any]] = []

    for px, py in args.pixel:
        if not (0 <= px < width and 0 <= py < height):
            raise SystemExit(f"Pixel ({px},{py}) out of bounds for resolution {width}x{height}")
        origin, direction, t_near, t_far = build_camera_ray(scene, cam_eval, px, py, width, height)
        hits: list[dict[str, Any]] = []

        for item in prepared_meshes:
            raw_hits = ray_intersect_triangles(
                item["v0"], item["e1"], item["e2"], origin, direction, t_near, t_far
            )
            seen_polys: set[int] = set()
            for tri_i, dist_m, bary, is_front in raw_hits:
                poly_i = int(item["tri_polys"][tri_i])
                if poly_i in seen_polys:
                    continue
                seen_polys.add(poly_i)
                mat_slot = int(item["poly_mat"][poly_i])
                mat = item["materials"][mat_slot] if 0 <= mat_slot < len(item["materials"]) else None
                loops = item["tri_loops"][tri_i]
                uv_map: dict[str, list[float] | None] = {}
                for lname, larr in item["uv_layers"].items():
                    uv_val = bary @ larr[loops]
                    uv_map[lname] = [round(float(uv_val[0]), 5), round(float(uv_val[1]), 5)] if np.isfinite(uv_val).all() else None

                world_pt = origin + dist_m * direction
                hits.append(
                    {
                        "distance_m": round(dist_m, 6),
                        "object": item["name"],
                        "collections": item["collections"],
                        "polygon_index": poly_i,
                        "front_facing": is_front,
                        "world_xyz": [round(float(c), 5) for c in world_pt],
                        "material": mat.name if mat else None,
                        "uv": uv_map,
                        "textures": sample_material_images(mat, uv_map, img_cache),
                    }
                )

        hits.sort(key=lambda h: h["distance_m"])
        for rank, h in enumerate(hits, start=1):
            h["hit_rank"] = rank

        queries_out.append(
            {
                "pixel": [px, py],
                "ray_origin": [round(float(c), 5) for c in origin],
                "ray_direction": [round(float(c), 5) for c in direction],
                "hit_count": len(hits),
                "hits": hits,
            }
        )

    report = {
        "blend": bpy.data.filepath,
        "camera": cam_obj.name,
        "camera_type": cam_eval.data.type,
        "frame": scene.frame_current,
        "resolution": [width, height],
        "queries": queries_out,
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    for q in queries_out:
        summary = ", ".join(
            f"#{h['hit_rank']} {h['object']}[poly={h['polygon_index']},{'F' if h['front_facing'] else 'B'},d={h['distance_m']:.4f}m,mat={h['material']}]"
            for h in q["hits"][:6]
        )
        print(f"[PIXEL {q['pixel'][0]},{q['pixel'][1]}] hits={q['hit_count']} -> {summary or 'MISS'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
