"""Read an open eye from evaluated mesh layers in an axis-aligned Blender scene."""

from __future__ import annotations

import argparse
import json
import sys
from math import inf, isfinite
from pathlib import Path
from typing import NamedTuple

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

Obj = bpy.types.Object
Triplet = tuple[float, float, float]


class Surface(NamedTuple):
    points: tuple[Triplet, ...]
    tree: BVHTree


class Layers(NamedTuple):
    face: Surface
    white: Surface
    pigment: Surface
    lens: Surface
    edges: tuple[Surface, ...]


def surface(ob: Obj, scale: float) -> Surface:
    if ob.type not in {"MESH", "CURVE"} or scale <= 0 or not isfinite(scale):
        raise ValueError(
            f"Expected geometry and a positive millimetre scale: {ob.name}, {scale}"
        )
    ev: Obj = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh: bpy.types.Mesh = ev.to_mesh()
    try:
        pts: tuple[Triplet, ...] = tuple(
            (p.x * scale, p.y * scale, p.z * scale)
            for p in (ev.matrix_world @ v.co for v in mesh.vertices)
        )
        faces: tuple[tuple[int, ...], ...] = tuple(
            tuple(p.vertices) for p in mesh.polygons
        )
        if not pts or not faces:
            raise ValueError(f"No evaluated faces: {ob.name}")
        return Surface(pts, BVHTree.FromPolygons(pts, faces))
    finally:
        ev.to_mesh_clear()


def socket_profile(ob: Obj, pigment: Surface, scale: float) -> dict[str, object]:
    """Locate simple boundary loops enclosing the iris in the XZ projection."""
    xs: tuple[float, ...] = tuple(p[0] for p in pigment.points)
    zs: tuple[float, ...] = tuple(p[2] for p in pigment.points)
    x: float = (min(xs) + max(xs)) / 2
    z: float = (min(zs) + max(zs)) / 2
    ev: Obj = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    if ev.type != "MESH":
        raise ValueError(f"Socket detection requires a face mesh: {ob.name}")
    bm: bmesh.types.BMesh = bmesh.new()
    matches: list[dict[str, object]] = []
    broken: int = 0
    boundaries: int = 0
    try:
        bm.from_mesh(ev.data)
        bm.transform(ev.matrix_world)
        free: set[bmesh.types.BMVert] = {
            v for e in bm.edges if e.is_boundary for v in e.verts
        }
        while free:
            path: list[bmesh.types.BMVert] = [free.pop()]
            simple: bool = True
            count: int = 0
            for v in path:
                edges: tuple[bmesh.types.BMEdge, ...] = tuple(
                    e for e in v.link_edges if e.is_boundary
                )
                if len(edges) != 2:
                    simple = False
                for edge in edges:
                    other: bmesh.types.BMVert = edge.other_vert(v)
                    if other in free:
                        free.remove(other)
                        path.append(other)
                    a: Vector = v.co * scale
                    b: Vector = other.co * scale
                    # Count upward crossings only. Every edge is visited in both directions.
                    if a.z <= z < b.z and x < a.x + (b.x - a.x) * (z - a.z) / (
                        b.z - a.z
                    ):
                        count += 1
            if not simple:
                broken += 1
                continue
            boundaries += 1
            if count % 2:
                points: tuple[Triplet, ...] = tuple(
                    (v.co.x * scale, v.co.y * scale, v.co.z * scale) for v in path
                )
                matches.append(
                    dict(
                        vertices=len(path),
                        bounds_xyz_mm=[
                            [round(min(axis), 4), round(max(axis), 4)]
                            for axis in zip(*points, strict=True)
                        ],
                    )
                )
    finally:
        bm.free()
    return dict(
        simple_loops=boundaries,
        non_simple_components=broken,
        around_iris=sorted(matches, key=lambda p: str(p["bounds_xyz_mm"])),
    )


def depth(layer: Surface, x: float, z: float, origin: float) -> float:
    hit: Vector | None = layer.tree.ray_cast((x, origin, z), (0, 1, 0))[0]
    return inf if hit is None else hit.y


def read_line(layers: Layers, x: float, z: float, y0: float) -> str:
    lid: float = min(depth(layer, x, z, y0) for layer in (layers.face, *layers.edges))
    iris: float = depth(layers.pigment, x, z, y0)
    white: float = depth(layers.white, x, z, y0)
    if min(lid, iris, white) == inf:
        return "gap"
    if lid <= min(iris, white):
        return "blocker"
    return "iris" if iris < white else "white"


def segments(
    samples: list[tuple[float, str]], step: float
) -> list[tuple[str, float, float]]:
    runs: list[tuple[str, float, float]] = []
    for h, label in samples:
        lo: float = h - step * 0.5
        if runs and runs[-1][0] == label:
            _, lo, _ = runs.pop()
        runs.append((label, lo, h + step * 0.5))
    return runs


def measure(layers: Layers, step: float) -> dict[str, object]:
    if not layers.edges or step <= 0 or not isfinite(step):
        raise ValueError(f"Expected opaque eyelid geometry and a positive step: {step}")
    iris: tuple[Triplet, ...] = layers.pigment.points
    x0, x1 = min(p[0] for p in iris), max(p[0] for p in iris)
    z0, z1 = min(p[2] for p in iris), max(p[2] for p in iris)
    diameter: float = z1 - z0
    if diameter <= 0 or x1 <= x0 or not 32 <= diameter / step <= 20000:
        raise ValueError(
            f"Choose 32 to 20000 steps across the iris. Diameter {diameter}, step {step}"
        )
    # Offset from the polar singularity of radial triangle fans.
    cx: float = (x0 + x1) / 2
    x: float = cx + (x1 - x0) * 0.0017
    cz: float = (z0 + z1) / 2
    y0: float = (
        min(
            p[1]
            for layer in (
                layers.face,
                layers.white,
                layers.pigment,
                layers.lens,
                *layers.edges,
            )
            for p in layer.points
        )
        - 2 * diameter
    )
    heights: list[float] = [
        cz + step * k for k in range(-int(diameter / step), int(diameter / step) + 1)
    ]
    runs: list[tuple[str, float, float]] = segments(
        [(z, read_line(layers, x, z, y0)) for z in heights], step
    )
    visible: list[tuple[float, float]] = [
        (a, b) for label, a, b in runs if label == "iris"
    ]
    if len(visible) != 1 or not visible[0][0] < cz < visible[0][1]:
        raise ValueError(
            f"Expected one visible open iris centered on {x},{cz}. Check blink, occlusion, layer order and polar holes: {runs}"
        )
    lo, hi = visible[0]
    k: int = next(j for j, r in enumerate(runs) if r[0] == "iris")
    if k == 0 or k == len(runs) - 1:
        raise ValueError(f"Scan ended in the iris: {runs}")
    margin_lo: float = runs[k - 1][1] if runs[k - 1][0] == "white" else lo
    margin_hi: float = runs[k + 1][2] if runs[k + 1][0] == "white" else hi
    coords: list[float] = [
        x + step * j
        for j in range(-int(1.5 * (x1 - x0) / step), int(1.5 * (x1 - x0) / step) + 1)
    ]
    line: list[tuple[str, float, float]] = segments(
        [(u, read_line(layers, u, cz, y0)) for u in coords], step
    )
    starts: list[float] = [b for name, a, b in line if name == "blocker" and b < x]
    ends: list[float] = [a for name, a, b in line if name == "blocker" and a > x]
    if not starts or not ends or runs[0][0] != "blocker" or runs[-1][0] != "blocker":
        raise ValueError(f"Unbounded eye slit at ({x},{cz}): {line}, {runs}")
    left: float = max(starts)
    right: float = min(ends)
    if any(k == "gap" and left < b and a < right for k, a, b in line) or any(
        k == "gap" and margin_lo - step < b and a < margin_hi + step for k, a, b in runs
    ):
        raise ValueError(
            f"Missing geometry inside the eye slit at ({x},{cz}): {line}, {runs}"
        )
    stations: dict[str, float] = {
        name: depth(obj, x, cz, y0)
        for name, obj in zip(("face", "white", "iris", "lens"), layers[:4], strict=True)
    }
    if not all(isfinite(v) for n, v in stations.items() if n != "face"):
        raise ValueError(f"Missing central hit at ({x},{cz}): {stations}")
    return dict(
        step_mm=step,
        center_xz_mm=[round(cx, 4), round(cz, 4)],
        probe_x_mm=round(x, 4),
        iris_xz_diameter_mm=[round(x1 - x0, 4), round(diameter, 4)],
        open_width_mm=round(right - left, 4),
        open_height_mm=round(margin_hi - margin_lo, 4),
        iris_visible_mm=round(hi - lo, 4),
        upper_coverage=round(max(0, (z1 - hi) / diameter), 5),
        lower_coverage=round(max(0, (lo - z0) / diameter), 5),
        white_above_mm=round(margin_hi - hi, 4),
        white_below_mm=round(lo - margin_lo, 4),
        central_y_mm={
            n: round(v, 4) if isfinite(v) else None for n, v in stations.items()
        },
        vertical_runs=[[label, round(a, 4), round(b, 4)] for label, a, b in runs],
    )


def main() -> None:
    ap: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    for key in ("face", "sclera", "iris", "cornea"):
        ap.add_argument("--" + key, required=True)
    ap.add_argument("--lid", action="append", required=True)
    ap.add_argument("--mm-per-unit", type=float, required=True)
    ap.add_argument("--step-mm", type=float, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args: argparse.Namespace = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    names: tuple[str, ...] = (args.face, args.sclera, args.iris, args.cornea, *args.lid)
    if len(set(names)) != len(names):
        raise ValueError(f"Layer names must be distinct: {names}")
    parts: tuple[Surface, ...] = tuple(
        surface(bpy.context.scene.objects[n], args.mm_per_unit) for n in names
    )
    result: dict[str, object] = measure(Layers(*parts[:4], parts[4:]), args.step_mm)
    topology: dict[str, object] = socket_profile(
        bpy.context.scene.objects[args.face], parts[2], args.mm_per_unit
    )
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(
            dict(
                model=Path(bpy.data.filepath).name,
                objects=names,
                frame=bpy.context.scene.frame_current,
                socket=topology,
                mm_per_unit=args.mm_per_unit,
                measurement=result,
            ),
            stream,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )


if __name__ == "__main__":
    main()
