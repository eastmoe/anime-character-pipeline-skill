"""Full-timeline evaluated BVH intersection, accessory clearance, and mesh-lock auditor for Blender.

Run headless (read-only, never saves the .blend):
  blender -b --factory-startup --disable-autoexec character.blend --python-exit-code 1 -P scan_bvh_motion.py -- [options]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from itertools import combinations
from pathlib import Path
from typing import Any

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree


def mesh_uv_fingerprint(obj: bpy.types.Object) -> str:
    mesh: bpy.types.Mesh = obj.data
    h = hashlib.sha256()
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", co)
    h.update(np.round(co, 7).tobytes())
    for layer in mesh.uv_layers:
        h.update(layer.name.encode("utf-8"))
        uv = np.empty(len(layer.data) * 2, dtype=np.float32)
        layer.data.foreach_get("uv", uv)
        h.update(np.round(uv, 7).tobytes())
    return h.hexdigest()


def build_world_bvh(obj: bpy.types.Object, depsgraph: bpy.types.Depsgraph) -> tuple[BVHTree | None, list[Any]]:
    ev = obj.evaluated_get(depsgraph)
    mesh = ev.to_mesh()
    try:
        if not len(mesh.polygons) or not len(mesh.vertices):
            return None, []
        mw = ev.matrix_world
        pts = [mw @ v.co for v in mesh.vertices]
        polys = [p.vertices[:] for p in mesh.polygons]
        return BVHTree.FromPolygons(pts, polys), pts
    finally:
        ev.to_mesh_clear()


def mute_outline_solidifiers(objects: list[bpy.types.Object]) -> list[tuple[bpy.types.Modifier, bool, bool]]:
    """Temporarily mute inverted-hull outline Solidify modifiers during geometric contact checks."""
    saved: list[tuple[bpy.types.Modifier, bool, bool]] = []
    for obj in objects:
        for mod in obj.modifiers:
            is_outline = (
                mod.type == "SOLIDIFY" and getattr(mod, "use_flip_normals", False)
            ) or any(tag in mod.name.lower() for tag in ("ink", "outline"))
            if is_outline and (mod.show_viewport or mod.show_render):
                saved.append((mod, mod.show_viewport, mod.show_render))
                mod.show_viewport = False
                mod.show_render = False
    return saved


def parse_clearances(specs: list[str]) -> list[tuple[str, str, float]]:
    parsed: list[tuple[str, str, float]] = []
    for spec in specs:
        pair_part, max_mm_str = spec.split("=", 1)
        src_name, dst_name = pair_part.split(":", 1)
        parsed.append((src_name.strip(), dst_name.strip(), float(max_mm_str)))
    return parsed


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if "--production" in argv:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from contact_audit import run
        return run(argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, help="Start frame (default: scene.frame_start)")
    parser.add_argument("--end", type=int, help="End frame (default: scene.frame_end)")
    parser.add_argument("--step", type=int, default=1, help="Frame step (default: 1 for full-frame scan)")
    parser.add_argument("--exclude-same-collection", nargs="*", default=[], help="Collection names whose internal pairs are skipped (e.g. Hair)")
    parser.add_argument("--ignore-prefix", nargs="*", default=["NPR •", "Fit •", "Proxy", "ZZ_"], help="Object name prefixes to skip")
    parser.add_argument("--keep-outlines", action="store_true", help="Do not mute inverted-hull outline modifiers")
    parser.add_argument("--baseline-frame", type=int, help="Treat pairs overlapping on this frame as known structural connections")
    parser.add_argument("--baseline-json", type=Path, help="Optional previous JSON file providing known pair keys")
    parser.add_argument("--clearance", nargs="*", default=[], help="Max nearest-surface gap checks in mm: SRC:TARGET=MAX_MM")
    parser.add_argument("--mm-per-unit", type=float, default=1000.0, help="Millimetres per Blender scene unit (default: 1000)")
    parser.add_argument("--dump-locks", type=Path, help="Write mesh+UV SHA-256 fingerprints to JSON")
    parser.add_argument("--verify-locks", type=Path, help="Verify mesh+UV SHA-256 fingerprints against saved JSON")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 on new overlaps, clearance failures, or lock drift")
    parser.add_argument("--out", type=Path, required=True, help="Output JSON report path")
    args = parser.parse_args(argv)

    scene = bpy.context.scene
    f_start = args.start if args.start is not None else scene.frame_start
    f_end = args.end if args.end is not None else scene.frame_end

    backup_objs: set[str] = set()
    for col in bpy.data.collections:
        if col.name.startswith("ZZ_") or col.hide_render:
            for o in col.all_objects:
                backup_objs.add(o.name)

    meshes = sorted(
        [
            o
            for o in scene.objects
            if o.type == "MESH"
            and not o.hide_render
            and o.name not in backup_objs
            and not any(o.name.startswith(pfx) for pfx in args.ignore_prefix)
        ],
        key=lambda o: o.name,
    )
    names = [o.name for o in meshes]

    fingerprints = {o.name: mesh_uv_fingerprint(o) for o in meshes}
    if args.dump_locks:
        args.dump_locks.parent.mkdir(parents=True, exist_ok=True)
        args.dump_locks.write_text(json.dumps(fingerprints, indent=2, ensure_ascii=False), encoding="utf-8")

    lock_drift: list[str] = []
    if args.verify_locks:
        expected = json.loads(args.verify_locks.read_text(encoding="utf-8"))
        for k, exp_hash in expected.items():
            cur_hash = fingerprints.get(k)
            if cur_hash != exp_hash:
                lock_drift.append(k)

    excl_sets: list[set[str]] = []
    for cname in args.exclude_same_collection:
        if cname in bpy.data.collections:
            excl_sets.append({o.name for o in bpy.data.collections[cname].all_objects})

    pairs: list[tuple[str, str]] = []
    for a, b in combinations(names, 2):
        if any(a in s and b in s for s in excl_sets):
            continue
        pairs.append((a, b))

    clearances = parse_clearances(args.clearance)
    saved_mods = [] if args.keep_outlines else mute_outline_solidifiers(meshes)

    known_pairs: set[str] = set()
    baseline_poly_sets: dict[str, set[tuple[int, int]]] = {}
    if args.baseline_json and args.baseline_json.exists():
        raw_base = json.loads(args.baseline_json.read_text(encoding="utf-8"))
        if "known_pairs" in raw_base:
            known_pairs.update(raw_base["known_pairs"])
        elif "1" in raw_base and isinstance(raw_base["1"], dict):
            known_pairs.update(raw_base["1"].keys())

    try:
        if args.baseline_frame is not None:
            scene.frame_set(args.baseline_frame)
            dg = bpy.context.evaluated_depsgraph_get()
            trees = {o.name: build_world_bvh(o, dg)[0] for o in meshes}
            for a, b in pairs:
                ta, tb = trees.get(a), trees.get(b)
                if ta is not None and tb is not None:
                    ov = ta.overlap(tb)
                    if ov:
                        key = f"{a}/{b}"
                        known_pairs.add(key)
                        baseline_poly_sets[key] = set(ov)

        frames_out: dict[str, dict[str, int]] = {}
        new_overlaps_by_frame: dict[str, dict[str, int]] = {}
        baseline_poly_shifts: dict[str, dict[str, dict[str, int]]] = {}
        clearance_failures: list[dict[str, Any]] = []
        clearance_records: dict[str, dict[str, float]] = {}

        for frame in range(f_start, f_end + 1, args.step):
            scene.frame_set(frame)
            dg = bpy.context.evaluated_depsgraph_get()
            built = {o.name: build_world_bvh(o, dg) for o in meshes}

            hit_map: dict[str, int] = {}
            new_map: dict[str, int] = {}
            shift_map: dict[str, dict[str, int]] = {}
            for a, b in pairs:
                ta = built[a][0]
                tb = built[b][0]
                if ta is None or tb is None:
                    continue
                ov = ta.overlap(tb)
                if ov:
                    key = f"{a}/{b}"
                    hit_map[key] = len(ov)
                    if key not in known_pairs:
                        new_map[key] = len(ov)
                    elif key in baseline_poly_sets:
                        cur_set = set(ov)
                        base_set = baseline_poly_sets[key]
                        added = len(cur_set - base_set)
                        removed = len(base_set - cur_set)
                        if added or removed:
                            shift_map[key] = {"total": len(cur_set), "added_poly_pairs": added, "removed_poly_pairs": removed}

            frames_out[str(frame)] = hit_map
            if new_map:
                new_overlaps_by_frame[str(frame)] = new_map
            if shift_map:
                baseline_poly_shifts[str(frame)] = shift_map

            if clearances:
                f_clear: dict[str, float] = {}
                for src_n, dst_n, max_mm in clearances:
                    if src_n not in built or dst_n not in built:
                        raise ValueError(f"Missing clearance object: {src_n}:{dst_n}")
                    src_pts = built[src_n][1]
                    dst_tree = built[dst_n][0]
                    if not src_pts or dst_tree is None:
                        raise ValueError(f"Empty clearance mesh: {src_n}:{dst_n}")
                    min_dist_u = min(
                        (dst_tree.find_nearest(pt)[3] for pt in src_pts if dst_tree.find_nearest(pt)[0] is not None),
                        default=float("inf"),
                    )
                    min_mm = round(float(min_dist_u * args.mm_per_unit), 4)
                    label = f"{src_n}:{dst_n}"
                    f_clear[label] = min_mm
                    if min_mm > max_mm:
                        clearance_failures.append({"frame": frame, "pair": label, "min_gap_mm": min_mm, "limit_mm": max_mm})
                clearance_records[str(frame)] = f_clear

    finally:
        for mod, vp, rd in saved_mods:
            mod.show_viewport = vp
            mod.show_render = rd

    ok = not new_overlaps_by_frame and not clearance_failures and not lock_drift
    report = {
        "blend": bpy.data.filepath,
        "frame_range": [f_start, f_end, args.step],
        "checked_meshes": len(meshes),
        "checked_pairs_per_frame": len(pairs),
        "known_structural_pairs": sorted(known_pairs),
        "new_overlap_frame_count": len(new_overlaps_by_frame),
        "new_overlaps_by_frame": new_overlaps_by_frame,
        "baseline_pair_polygon_shifts": baseline_poly_shifts,
        "clearance_records_mm": clearance_records,
        "clearance_failures": clearance_failures,
        "lock_drift_objects": lock_drift,
        "ok": ok,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[{'PASS' if ok else 'FAIL'}] frames={f_start}..{f_end} meshes={len(meshes)} "
        f"new_overlap_frames={len(new_overlaps_by_frame)} clearance_failures={len(clearance_failures)} lock_drift={len(lock_drift)}",
        flush=True,
    )
    if args.strict and not ok:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
