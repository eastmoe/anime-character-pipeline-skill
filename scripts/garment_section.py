"""Sample ordered, double-sided mesh hits along a line of full-frame pixels in Blender."""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import NamedTuple

import bpy
import numpy as np
from mathutils import Vector
from numpy.typing import NDArray

Float = NDArray[np.float64]
Int = NDArray[np.int32]


class Surface(NamedTuple):
    name: str
    origin: Float
    edge1: Float
    edge2: Float
    face: Int
    material: Int
    slots: tuple[str, ...]
    coords: Float


class Hit(NamedTuple):
    distance_mm: float
    mesh: str
    triangle: int
    polygon: int
    material: str
    uv: tuple[float, float]
    world: tuple[float, float, float]
    facing: float


def surface(ob: bpy.types.Object, layer: str) -> Surface:
    if ob.type != "MESH" or not ob.data.polygons:
        raise ValueError(f"Expected a nonempty evaluated mesh: {ob.name}")
    mesh = ob.data
    if layer not in mesh.uv_layers:
        raise KeyError(f"{ob.name}: missing {layer}, found {list(mesh.uv_layers.keys())}")
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    vertices = np.empty((len(mesh.vertices), 3), np.float32)
    indices = np.empty((count, 3), np.int32)
    loops = np.empty_like(indices)
    faces = np.empty(count, np.int32)
    mats = np.empty(count, np.int32)
    tex = np.empty((len(mesh.loops), 2), np.float32)
    mesh.vertices.foreach_get("co", vertices.ravel())
    mesh.loop_triangles.foreach_get("vertices", indices.ravel())
    mesh.loop_triangles.foreach_get("loops", loops.ravel())
    mesh.loop_triangles.foreach_get("polygon_index", faces)
    mesh.loop_triangles.foreach_get("material_index", mats)
    mesh.uv_layers[layer].data.foreach_get("uv", tex.ravel())
    matrix = np.array(ob.matrix_world, dtype=float)
    pos = vertices @ matrix[:3, :3].T + matrix[:3, 3]
    if not np.isfinite(pos).all() or not np.isfinite(tex).all():
        raise ValueError(f"Nonfinite mesh or UV coordinates: {ob.name}")
    a, b, c = (pos[indices[:, i]] for i in range(3))
    slots = tuple(s.name for s in ob.material_slots) or ("",)
    return Surface(ob.name, a, b - a, c - a, faces, mats, slots, tex[loops].astype(float))


def hits(s: Surface, origin: Float, direction: Float, near: float,
         far: float, scale: float) -> list[Hit]:
    cross = np.cross(direction, s.edge2)
    det = np.einsum("ij,ij->i", s.edge1, cross)
    area = np.linalg.norm(np.cross(s.edge1, s.edge2), axis=1)
    valid = np.abs(det) > 1e-10 * area
    inv = np.divide(1.0, det, out=np.zeros_like(det), where=valid)
    delta = origin - s.origin
    u = np.einsum("ij,ij->i", delta, cross) * inv
    other = np.cross(delta, s.edge1)
    v = np.einsum("j,ij->i", direction, other) * inv
    t = np.einsum("ij,ij->i", s.edge2, other) * inv
    mask = valid & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t >= near) & (t <= far)
    result: list[Hit] = []
    for i in np.flatnonzero(mask):
        uv = np.array([1 - u[i] - v[i], u[i], v[i]]) @ s.coords[i]
        pt = origin + direction * t[i]
        result.append(Hit(float(t[i] * scale), s.name, int(i), int(s.face[i]),
                          s.slots[int(s.material[i])], (float(uv[0]), float(uv[1])),
                          (float(pt[0]), float(pt[1]), float(pt[2])), float(det[i] / area[i])))
    return result


def scan(scene: bpy.types.Scene, camera: str, names: list[str], layer: str,
         line: tuple[int, int, int, int], count: int, scale: float) -> dict[str, object]:
    if not names or len(set(names)) != len(names) or not math.isfinite(scale) or scale <= 0 or count < 2:
        raise ValueError((names, count, scale))
    render = scene.render
    if render.use_border:
        raise ValueError("Disable render border for full-frame pixel coordinates")
    width = render.resolution_x * render.resolution_percentage // 100
    height = render.resolution_y * render.resolution_percentage // 100
    x0, y0, x1, y1 = line
    if not (0 <= min(x0, x1) <= max(x0, x1) < width and 0 <= min(y0, y1) <= max(y0, y1) < height):
        raise ValueError((line, width, height))
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    cam = scene.objects[camera].evaluated_get(graph)
    if cam.type != "CAMERA" or cam.data.type not in ("ORTHO", "PERSP"):
        raise ValueError(f"Expected an orthographic or perspective camera: {camera}")
    surfaces = [surface(scene.objects[n].evaluated_get(graph), layer) for n in names]
    frame = cam.data.view_frame(scene=scene)
    pose = cam.matrix_world.normalized()
    rows: list[dict[str, object]] = []
    for k in range(count):
        f = k / (count - 1)
        x, y = x0 + f * (x1 - x0), y0 + f * (y1 - y0)
        local = frame[3] + (frame[0] - frame[3]) * ((x + .5) / width) + (frame[2] - frame[3]) * ((y + .5) / height)
        axis = local.normalized() if cam.data.type == "PERSP" else Vector((0, 0, -1))
        eye = Vector((0, 0, 0)) if cam.data.type == "PERSP" else Vector((local.x, local.y, 0))
        direction = np.array((pose.to_3x3() @ axis).normalized(), dtype=float)
        origin = np.array(pose @ eye, dtype=float)
        near, far = cam.data.clip_start / -axis.z, cam.data.clip_end / -axis.z
        found = sorted((h for s in surfaces for h in hits(s, origin, direction, near, far, scale)),
                       key=lambda h: h.distance_mm)
        rows.append(dict(pixel=[x, y], hits=[h._asdict() for h in found]))
    return dict(camera=camera, projection=cam.data.type, frame=scene.frame_current, size=[width, height],
                mm_per_unit=scale, uv=layer, meshes=names, line=line, samples=rows)


def main(args: list[str]) -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--camera", required=True)
    cli.add_argument("--mesh", nargs="+", required=True)
    cli.add_argument("--uv", required=True)
    cli.add_argument("--line", nargs=4, type=int, required=True)
    cli.add_argument("--samples", type=int, required=True)
    cli.add_argument("--mm-per-unit", type=float, required=True)
    cli.add_argument("--out", type=Path, required=True)
    opts = cli.parse_args(args)
    if opts.out.exists() or opts.out.suffix.lower() != ".json":
        raise ValueError(f"Provide a fresh .json path: {opts.out}")
    result = scan(bpy.context.scene, opts.camera, opts.mesh, opts.uv, tuple(opts.line), opts.samples, opts.mm_per_unit)
    body = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=1)
    with opts.out.open("x", encoding="utf8") as stream:
        stream.write(body)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])