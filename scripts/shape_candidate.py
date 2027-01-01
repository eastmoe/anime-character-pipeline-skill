"""Blender background entry point. Write a new editable candidate, never overwrite a baseline."""
import argparse
import json
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_details import require_saved_scene
from anatomical_deform import deform, solve_landmark
from detail_contract import read_unique
from garment_surface import panel
from hair_lock import lock
from shaping import check, section_errors
from texture_contract import record, write


def emit(name, data):
    check(name not in bpy.data.objects, f"Object already exists: {name}")
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(data["vertices"].tolist(), [], data["faces"].tolist())
    mesh.update()
    check(not mesh.validate(), "Invalid generated mesh")
    uv = mesh.uv_layers.new(name="UVMap")
    for i, loop in enumerate(mesh.loops):
        uv.data[i].uv = data["uv"][loop.vertex_index]
    for poly in mesh.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    smooth = obj.modifiers.new("Surface", "SUBSURF")
    smooth.levels = smooth.render_levels = 1
    wall = data.get("thickness")
    if wall is not None:
        group = obj.vertex_groups.new(name="Thickness")
        maximum = float(wall.max())
        for index, value in enumerate(wall.ravel()):
            group.add([index], float(value)/maximum, "REPLACE")
        mod = obj.modifiers.new("Panel thickness", "SOLIDIFY")
        mod.thickness, mod.vertex_group, mod.offset = maximum, group.name, -1
        mod.thickness_vertex_group = 0
    return obj


def build(spec):
    kind = spec["kind"]
    name = spec["object"]
    args = dict(spec["controls"])
    if kind == "deform":
        pins, residuals = [], []
        for pin in args.get("pins", []):
            pin = dict(pin)
            if "views" in pin:
                check("delta" not in pin, "Supply views or delta")
                pin["delta"], errors = solve_landmark(pin.pop("views"))
                residuals.append(errors)
            pins.append(pin)
        args["pins"] = pins
        delta = deform(bpy.data.objects[name], **args)
        return dict(object=name, max_displacement=float(np.linalg.norm(delta, axis=1).max()),
                    holdout_px=residuals)
    check(kind in ("panel", "lock"), "Unknown tool")
    if kind == "lock" and "anchor" in spec:
        anchor = spec["anchor"]
        scalp = bpy.data.objects[anchor["object"]]
        check(scalp.type == "MESH", "Use a scalp mesh")
        dg = bpy.context.evaluated_depsgraph_get()
        obj = scalp.evaluated_get(dg)
        tree = BVHTree.FromPolygons([obj.matrix_world @ v.co for v in obj.data.vertices],
                                    [tuple(f.vertices) for f in obj.data.polygons])
        point, normal, _, distance = tree.find_nearest(Vector(args["path"][0]))
        check(point is not None and distance <= anchor["max_distance"], "Root missed scalp. Check coordinates")
        args["path"] = [tuple(point + normal*anchor["offset"]), *args["path"][1:]]
    data = (panel if kind == "panel" else lock)(**args)
    errors = section_errors(data["sections"], spec.get("targets", []))
    emit(name, data)
    return dict(object=name, vertices=len(data["vertices"]), quads=len(data["faces"]),
                adjust=errors, sections={k: v.tolist() for k, v in data["sections"].items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    out = args.out.resolve()
    require_saved_scene()
    check(out.suffix.lower() == ".blend" and not out.exists(), "Choose a new .blend path")
    receipt = out.with_suffix(".candidate.json")
    check(not receipt.exists(), "Choose a new candidate receipt path")
    parent = record(bpy.data.filepath)
    spec = read_unique(args.spec)
    check(spec.get("basis", "").strip(), "Describe the reference-driven change in basis")
    result = build(spec)
    out.parent.mkdir(parents=True, exist_ok=True)
    status = bpy.ops.wm.save_as_mainfile(filepath=str(out), copy=True, relative_remap=True)
    check("FINISHED" in status, "Could not write the candidate")
    write(receipt, dict(audit_signature="anime-character-pipeline/candidate-v1",
                        parent=parent, spec=record(args.spec), candidate=record(out),
                        kind=spec["kind"], feature=spec.get("feature"), result=result))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
