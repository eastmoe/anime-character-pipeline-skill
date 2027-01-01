"""Blender production scan. Compare restricted surfaces and inspect every visible pair."""
import argparse
import hashlib
from itertools import combinations
from pathlib import Path

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from audit_details import geometry, require_saved_scene
from detail_contract import load_lock, local, read_unique, require
from motion_contract import SIGNATURE, active, analyze, cross_checks, review_changes, scan_digest
from texture_contract import record, write


class Surface:
    def __init__(self, obj, mesh, points, faces):
        require(points and faces and mesh, f"Empty mesh: {obj.name}")
        self.obj, self.mesh, self.points, self.faces = obj, mesh, points, faces
        self.tree = BVHTree.FromPolygons(points, faces)
        self.groups = {}

    def patch(self, name):
        if name not in self.groups:
            group = self.obj.vertex_groups.get(name)
            require(group is not None, f"{self.obj.name}: missing group {name}")
            ids = {v.index for v in self.mesh.vertices
                   if any(g.group == group.index and g.weight >= .5 for g in v.groups)}
            faces = {i for i, face in enumerate(self.faces) if ids.issuperset(face)}
            require(faces and len(faces) < len(self.faces), f"{self.obj.name}/{name}: empty or global patch")
            # A stray weighted vertex must not manufacture a smaller clearance.
            ids = {v for i in faces for v in self.faces[i]}
            self.groups[name] = ids, faces, BVHTree.FromPolygons(self.points, [self.faces[i] for i in faces])
        return self.groups[name]


def topology(surface):
    # Include polygon boundaries so a re-partition of the same loops also changes the digest.
    h = hashlib.sha256()
    for collection, prop in ((surface.mesh.polygons, "loop_start"), (surface.mesh.loops, "vertex_index")):
        values = np.empty(len(collection), dtype="<i4")
        collection.foreach_get(prop, values)
        h.update(values.tobytes())
    return dict(vertices=len(surface.points), faces=len(surface.faces), ordered_sha256=h.hexdigest())


def penetration(points, tree):
    # A point inside an outward-facing solid sees back faces in both directions.
    # Open sheets have no well-defined interior. Their intersections are counted independently.
    depth = 0.
    directions = ((1, .013, .021), (-1, -.013, -.021), (.02, 1, .03),
                  (-.02, -1, -.03), (.02, .01, 1), (-.02, -.01, -1))
    for p in points:
        q, normal, _, distance = tree.find_nearest(p)
        if distance <= depth or (p-q).dot(normal) >= 0:
            continue
        for ray in directions:
            _, n, _, _ = tree.ray_cast(p, ray)
            if n is None or n.dot(ray) <= 0:
                break
        else:
            depth = distance
    return depth


def scan_frame(plan, frame, scale):
    m = plan["motion"]
    bpy.context.scene.frame_set(frame)
    objects = geometry()
    try:
        surfaces = {k: Surface(*objects[k]) for k in sorted(objects)}
        h = hashlib.sha256()
        for name in sorted({i["object"] for i in plan["items"]}):
            h.update(np.asarray(surfaces[name].points, dtype="<f4").tobytes())
        pairs = 0
        overlaps = []
        seams = {tuple(sorted(s["objects"])): s for s in m["structural"]}
        for s in seams.values():
            for name, group in zip(s["objects"], s["groups"]):
                surfaces[name].patch(group)
        for a, b in combinations(surfaces, 2):
            A, B = surfaces[a], surfaces[b]
            pairs += 1
            hits = sorted(set(A.tree.overlap(B.tree)))
            if not hits:
                continue
            entry = dict(objects=[a, b], faces=[list(p) for p in hits])
            overlaps.append(entry)
            seam = seams.get((a, b))
            if seam:
                groups = dict(zip(seam["objects"], seam["groups"]))
                fa, fb = A.patch(groups[a])[1], B.patch(groups[b])[1]
                entry["outside"] = sum(i not in fa or j not in fb for i, j in hits)
                depths = []
                for src, dst, ix in ((A, B, 0), (B, A, 1)):
                    vertices = {v for hit in hits for v in src.faces[hit[ix]]}
                    depths.append(penetration((src.points[v] for v in vertices), dst.tree))
                entry["depth_mm"] = max(depths)*scale
        measured, patches = [], {}
        contacts = active(m, frame)
        for c in contacts:
            src, dst = surfaces[c["source"]], surfaces[c["target"]]
            ids, _, tree = src.patch(c["group"])
            target = dst.patch(c["target_group"])[2] if "target_group" in c else dst.tree
            points = [src.points[i] for i in sorted(ids)]
            gaps = np.array([target.find_nearest(p)[3] for p in points])*scale
            patches[c["id"]] = ids, tree
            measured.append(dict(id=c["id"], samples=len(points), gap_mm=float(gaps.min()),
                                 p95_mm=float(np.percentile(gaps, 95)),
                                 depth_mm=penetration(points, dst.tree)*scale,
                                 intersections=len(tree.overlap(dst.tree))))
        checks = []
        for a, b in cross_checks(contacts):
            ia, ta = patches[a]
            ib, tb = patches[b]
            require(ia.isdisjoint(ib), f"Overlapping source patches: {a}, {b}")
            checks.append(dict(ids=[a, b], intersections=len(ta.overlap(tb))))
        return dict(frame=frame, meshes={n: topology(o) for n, o in surfaces.items()},
                    geometry_sha256=h.hexdigest(), checked_pairs=pairs,
                    overlaps=overlaps, contacts=measured, cross_checks=checks)
    finally:
        for obj, *_ in objects.values():
            if obj.type != "MESH":
                obj.to_mesh_clear()


def run(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--production", action="store_true")
    parser.add_argument("--strict", action="store_true", help="Production is always strict")
    parser.add_argument("--project-dir", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args(argv)
    root = args.project_dir.resolve()
    require_saved_scene()
    out = (root/args.out).resolve()
    require(out.is_relative_to(root) and not out.exists() and out.suffix == ".json", "Use a new report path")
    scene = bpy.context.scene
    state = read_unique(root/"00_Acceptance/project_state.json")
    plan = load_lock(root, state)
    m = plan["motion"]
    report = dict(audit_signature=SIGNATURE, inventory_sha256=state["inventory_sha256"],
                  blend=record(bpy.data.filepath), scene_range=[scene.frame_start, scene.frame_end],
                  mm_per_unit=scene.unit_settings.scale_length*1000., rows=[], ok=False,
                  review=record(local(root, str(args.review))) if args.review else None)
    start, end = m["action"]
    # Only omit inverted outline shells. Names and collection prefixes are not exemptions.
    for obj in scene.objects:
        if not obj.hide_render:
            for mod in obj.modifiers:
                if (mod.type == "SOLIDIFY" and mod.use_flip_normals and mod.material_offset != 0
                        and any(tag in mod.name.casefold() for tag in ("outline", "描边", "ink"))):
                    mod.show_viewport = False
                    continue
                require(mod.show_render == mod.show_viewport and
                        (mod.type != "SUBSURF" or mod.levels == mod.render_levels),
                        f"{obj.name}/{mod.name}: viewport and render differ")
    for frame in [m["display_frame"], *range(start, end+1)]:
        report["rows"].append(scan_frame(plan, frame, report["mm_per_unit"]))
    report["errors"], report["baseline_pair_polygon_shifts"] = analyze(plan, report)
    report["scan_sha256"] = scan_digest(report)
    if not report["errors"]:
        try:
            review_changes(root, report)
        except ValueError as exc:
            report["errors"].append(str(exc))
    report["ok"] = not report["errors"]
    write(out, report)
    print(f"{out}: {len(report['rows'])} frames, {len(report['errors'])} failures", report["errors"][:5])
    return 0 if report["ok"] else 1
