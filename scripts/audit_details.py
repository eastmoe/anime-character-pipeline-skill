"""Blender background probe. Evaluate a saved scene, never save or alter the .blend."""
from __future__ import annotations

import argparse
import math
from bisect import bisect_right
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from detail_contract import (INVENTORY, SIGNATURE, STAGES, due, load_lock, read_unique,
                             require, review_roles, violations, template_matches)
from texture_contract import digest, record, write


def primitive(points):
    """Conservative boundary fits on the actual vertices in local and principal axes."""
    p = np.asarray(points, dtype=float)
    p -= p.mean(axis=0)
    if np.linalg.matrix_rank(p) < 3:
        return "flat"
    for q in (p, p @ np.linalg.eigh(p.T @ p)[1]):
        radius = np.ptp(q, axis=0) / 2
        q = (q - q.min(axis=0)) / radius - 1
        if (np.abs(q).max(axis=1) > .999).all() and len(q) >= 8:
            # Rings and octahedra can also lie on a box. Require all eight corners.
            corners = q[(np.abs(q) > .999).all(axis=1)]
            if len(np.unique(np.sign(corners), axis=0)) == 8:
                return "box"
        if len(q) >= 12 and np.max(np.abs(np.linalg.norm(q, axis=1) - 1)) < .018:
            return "ellipsoid"
        for axis in range(3):
            ring = np.linalg.norm(np.delete(q, axis, axis=1), axis=1)
            ends = np.abs(q[:, axis]) > .999
            if len(q) >= 12 and ((np.abs(ring - 1) < .012) | (ends & (ring < .001))).all():
                return "cylinder"
    return None


def require_saved_scene():
    """Blender can mark a freshly loaded older file dirty during version migration."""
    path = bpy.data.filepath
    require(path and Path(path).is_file(), "Open a saved blend in a fresh process")
    if bpy.data.is_dirty:
        require("--" in sys.argv and bpy.app.background
                and "--disable-autoexec" in sys.argv[:sys.argv.index("--")],
                "Unsaved edits: reopen the saved file in a fresh process")
        # Never attest to an unsaved session. Explicitly load only the on-disk snapshot.
        result = bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
        require("FINISHED" in result and bpy.data.filepath == path, "Cannot reload the saved snapshot")


def visible_objects(layer):
    if layer.exclude or layer.collection.hide_render:
        return
    for obj in layer.collection.objects:
        if obj.type in {"MESH", "CURVE", "SURFACE", "FONT"} and not obj.hide_render and obj.visible_camera:
            yield obj
    for child in layer.children:
        yield from visible_objects(child)


def geometry():
    layer = bpy.context.view_layer
    require(layer.use, "Active view layer is disabled")
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    for instance in dg.object_instances:
        if not instance.is_instance or instance.object.type not in {"MESH", "CURVE", "SURFACE", "FONT"}:
            continue
        parent = instance.parent
        # Blender 5 also exposes the evaluated mesh of a beveled curve as its own instance.
        # It is already included by to_mesh() below at exactly the same transform.
        if (parent and parent.type in {"CURVE", "SURFACE", "FONT"} and instance.object.type == "MESH"
                and not parent.is_instancer and instance.object.original == parent.original
                and instance.matrix_world == parent.matrix_world):
            continue
        raise ValueError(f"Realize geometry instance before auditing: {instance.object.name}")
    result = {}
    for original in set(visible_objects(layer.layer_collection)):
        require(original.name not in result, f"Ambiguous object name: {original.name}")
        obj = original.evaluated_get(dg)
        require(obj.is_evaluated, f"Cannot evaluate {original.name} in active view layer")
        if obj.type == "MESH":
            mesh = obj.data
        else:
            mesh = obj.to_mesh()
        verts = [obj.matrix_world @ v.co for v in mesh.vertices]
        faces = [tuple(f.vertices) for f in mesh.polygons]
        result[obj.name] = obj, mesh, verts, faces
    return result


def select(item, objects):
    name = item["object"]
    require(name in objects, f"Missing or hidden: {name}")
    obj, mesh, vs, fs = objects[name]
    if "material" in item:
        slots = {i for i, s in enumerate(obj.material_slots)
                 if s.material and s.material.name == item["material"]}
        indices = [f.index for f in mesh.polygons if f.material_index in slots]
    elif "faces" in item:
        attr = mesh.attributes.get(item["faces"])
        require(attr and attr.domain == "FACE" and attr.data_type == "BOOLEAN",
                f"Missing boolean face attribute: {item['faces']}")
        indices = [i for i, x in enumerate(attr.data) if x.value]
    else:
        indices = list(range(len(fs)))
    indices = [i for i in indices if mesh.polygons[i].area > 0]
    require(indices and abs(obj.matrix_world.determinant()) > 0, f"Empty region: {name}")
    ids = sorted({v for i in indices for v in fs[i]})
    remap = {v: j for j, v in enumerate(ids)}
    return indices, [vs[v] for v in ids], [tuple(remap[v] for v in fs[i]) for i in indices]


def scene_tree(objects):
    vertices, faces, offsets = [], [], {}
    for name, (_, _, vs, fs) in objects.items():
        if not fs:
            continue
        offsets[name] = len(faces)
        offset = len(vertices)
        faces.extend(tuple(offset + i for i in face) for face in fs)
        vertices.extend(vs)
    return BVHTree.FromPolygons(vertices, faces), offsets


def projection(scene, camera, tree, owners, vertices, faces, offsets):
    cam = camera.data
    require(cam.type in ("ORTHO", "PERSP") and not scene.render.use_border,
            "Use an uncropped orthographic or perspective audit camera")
    frame = cam.view_frame(scene=scene)
    x0, y0 = min(v.x for v in frame), min(v.y for v in frame)
    width = max(v.x for v in frame) - x0
    height = max(v.y for v in frame) - y0
    z = frame[0].z
    matrix = camera.matrix_world.normalized()
    inv = matrix.inverted()
    local = [inv @ v for v in vertices]
    persp = cam.type == "PERSP"
    require(all(v.z < -cam.clip_start for v in local), "Feature crosses camera near plane")
    coords = [(v * (z / v.z) if persp else v) for v in local]
    xs = [(v.x - x0) / width for v in coords]
    ys = [(v.y - y0) / height for v in coords]
    left, bottom, right, top = min(xs), min(ys), max(xs), max(ys)
    center = [(left + right) / 2, 1 - (bottom + top) / 2]
    require(all(0 <= c <= 1 for c in center), "Feature center outside camera")
    r = scene.render
    w, h = [int(n*r.resolution_percentage/100) for n in (r.resolution_x, r.resolution_y)]
    solo = BVHTree.FromPolygons(vertices, faces)
    total = seen = 0
    blockers = {}
    starts = sorted((start, name) for name, start in offsets.items())
    first_faces = [start for start, name in starts]
    # Sample at pixel centers, bounding work on large features. Count cropped pixels as lost.
    def samples(a, b, n):
        low, high = int(np.floor(a*n)), int(np.ceil(b*n))
        step = max(1, (high-low+255)//256)
        return [(i+.5)/n for i in range(low + step//2, high, step)]
    us, vs = samples(left, right, w), samples(bottom, top, h)
    rotation = matrix.to_3x3()
    for v in vs:
        for u in us:
            p = Vector((x0+width*u, y0+height*v, z))
            direction = p / -z if persp else Vector((0, 0, -1))
            start = direction * cam.clip_start
            if not persp:
                start.x, start.y = p.x, p.y
            origin = matrix @ start
            ray = rotation @ direction
            dist = (cam.clip_end - cam.clip_start)*ray.length
            if solo.ray_cast(origin, ray, dist)[2] is not None:
                total += 1
                if 0 <= u < 1 and 0 <= v < 1:
                    hit = tree.ray_cast(origin, ray, dist)[2]
                    if hit in owners:
                        seen += 1
                    elif hit is not None:
                        start, name = starts[bisect_right(first_faces, hit)-1]
                        entry = blockers.setdefault(name, dict(object=name, hits=0,
                            face=hit-start, pixel=[int(u*w), h-1-int(v*h)]))
                        entry["hits"] += 1
    bbox = [math.floor(left*w), math.floor((1-top)*h), math.ceil(right*w), math.ceil((1-bottom)*h)]
    return dict(center=center, projected=total, visible=seen, resolution=[w, h], bbox=bbox,
                blockers=sorted(blockers.values(), key=lambda e: -e["hits"]))


def section_profile(points):
    """Scale-free radial distribution and principal spans. Diagnostic, never proof of a duplicate."""
    p = np.asarray(points, dtype=float)
    p -= p.mean(axis=0)
    radii = np.linalg.norm(p, axis=1)
    scale = float(np.sqrt(np.mean(radii**2)))
    require(scale > 0, "Collapsed region")
    p /= scale
    axes = np.linalg.eigh(p.T @ p)[1]
    return np.round(np.r_[np.ptp(p @ axes, axis=0),
                          np.percentile(radii/scale, [10, 25, 50, 75, 90])], 5).tolist()


def measure(scene, plan, gate):
    rows = []
    late = gate in ("Gate5", "Gate6")
    regions = {}
    cameras = {}
    items = due(plan, gate)
    for view, spec in plan["views"].items():
        group = [item for item in items.values() if item["view"] == view]
        if not group:
            continue
        scene.frame_set(spec["frame"])
        if late:
            camera = scene.objects.get(spec["camera"])
            require(camera and camera.type == "CAMERA", f"Missing audit camera: {view}")
            camera = camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
            # Renaming or panning an orthographic camera is not a new viewing angle.
            pose = camera.matrix_world.normalized()
            direction = tuple(round(v, 6) for v in pose.col[2].xyz)
            origin = tuple(round(v, 6) for v in pose.translation) if camera.data.type == "PERSP" else ()
            key = (spec["frame"], direction, origin)
            purpose = spec.get("use", "fit")
            require(cameras.setdefault(key, purpose) == purpose, f"{view}: holdout repeats fit direction")
        objects = geometry()
        if late:
            tree, offsets = scene_tree(objects)
        for item in group:
            name = item["object"]
            row = dict(id=item["id"], object=name)
            rows.append(row)
            try:
                indices, vs, fs = select(item, objects)
                region = set(indices)
                previous = regions.setdefault((scene.frame_current, name), [])
                for other, prior in previous:
                    if item.get("feature", item["id"]) == other.get("feature", other["id"]):
                        require(region == prior, "Observation binding changed")
                        continue
                    require(region != prior, f"Repeated evaluated region: {other['id']}")
                    if "surface" not in (other["kind"], item["kind"]):
                        require(region.isdisjoint(prior), f"Overlapping geometry: {other['id']}")
                previous.append((item, region))
                # Test object coordinates as well so rotating a cube cannot evade the fit.
                inv = objects[name][0].matrix_world.inverted()
                shape = primitive([tuple(inv @ v) for v in vs]) or primitive([tuple(v) for v in vs])
                row.update(face_count=len(fs), primitive=shape, view=view, frame=spec["frame"],
                           use=spec.get("use", "fit"))
                if item["kind"] == "formed":
                    row["profile"] = section_profile(vs)
                if late:
                    owners = {offsets[name] + i for i in indices}
                    row.update(projection(scene, camera, tree, owners, vs, fs, offsets))
            except ValueError as exc:
                row["error"] = str(exc)
        for obj, _, _, _ in objects.values():
            if obj.type != "MESH":
                obj.to_mesh_clear()
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-dir", type=Path, default=Path.cwd())
    parser.add_argument("--gate", required=True, choices=STAGES)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--draft", type=Path, help="New review JSON to fill after looking at crops")
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    root = args.project_dir.resolve()
    require_saved_scene()
    require(not args.draft or (not args.draft.exists() and args.out.resolve() != args.draft.resolve()),
            "Choose a new review draft path")
    require(args.out.suffix.lower() == ".json", "Expected JSON report")
    state = read_unique(root/"00_Acceptance/project_state.json")
    plan = load_lock(root, state)
    rows = measure(bpy.context.scene, plan, args.gate)
    errors = violations(plan, args.gate, rows)
    write(args.out, dict(audit_signature=SIGNATURE, inventory_sha256=digest(root/INVENTORY),
                         blend=record(bpy.data.filepath), gate=args.gate, rows=rows,
                         errors=errors, ok=not errors))
    if errors:
        raise ValueError(errors)
    if args.draft:
        similar = template_matches(plan, args.gate, rows)
        reviews = {}
        measurements = {row["id"]: row for row in rows}
        for key, item in due(plan, args.gate).items():
            spec = plan["views"][item["view"]]
            reviews[key] = dict(object=item["object"], view=item["view"], frame=spec["frame"],
                                expect=item["expect"], aspects=item["aspects"], box=item["box"],
                                status="pending", observation={k: "" for k in item["aspects"]},
                                **{k: "" for k in review_roles(item, args.gate)})
            if args.gate in ("Gate5", "Gate6"):
                reviews[key].update({k: measurements[key][k] for k in ("bbox", "resolution")})
            if "mask_reason" in item:
                reviews[key]["mask_reason"] = item["mask_reason"]
            if item["kind"] == "formed":
                reviews[key].update(section=item["section"], section_result="")
            if key in similar:
                reviews[key]["compare"] = {other: "" for other in similar[key]}
        write(args.draft, dict(probe=record(args.out), probe_sha256=digest(args.out), gate=args.gate,
                               inventory_sha256=state["inventory_sha256"], reviews=reviews))
    print(f"Measured {len(rows)} features. Visual review still required.")


if __name__ == "__main__":
    main()
