"""Measure evaluated mesh sections in a symmetric, upright, front-facing rest pose."""

from __future__ import annotations

import argparse
import json
import sys
from math import cos, isfinite, radians, sin
from pathlib import Path
from typing import NamedTuple

import bpy
import numpy as np
from numpy.typing import NDArray

Points = NDArray[np.float64]
Mask = NDArray[np.bool_]
Indices = NDArray[np.int32]
Obj = bpy.types.Object


class EdgeCloud(NamedTuple):
    points: Points
    starts: Points
    ends: Points


def cloud(ob: Obj, without: tuple[str, ...], scale: float) -> EdgeCloud:
    if ob.type != "MESH" or not isfinite(scale) or scale <= 0:
        raise ValueError(f"Expected a mesh with positive mm/unit: {ob.name}, {scale}")
    ev: Obj = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh: bpy.types.Mesh = ev.data
    drop: frozenset[int] = frozenset(ev.vertex_groups[name].index for name in without)
    pts: Points = (
        np.asarray(
            [tuple(ev.matrix_world @ v.co) for v in mesh.vertices], dtype=np.float64
        )
        * scale
    )
    if pts.size == 0 or not np.isfinite(pts).all():
        raise ValueError(f"Check coordinates of {ob.name}")
    keep: Mask = np.ones(len(pts), dtype=bool)
    if drop:
        keep = np.asarray(
            [
                all(g.group not in drop or g.weight <= 0.5 for g in v.groups)
                for v in mesh.vertices
            ],
            dtype=bool,
        )
        if keep.all():
            raise ValueError(
                f"Excluded groups have no weights above 0.5 on {ob.name}: {without}"
            )
    edges: Indices = np.empty(2 * len(mesh.edges), dtype=np.int32)
    mesh.edges.foreach_get("vertices", edges)
    a, b = edges[::2], edges[1::2]
    mask: Mask = keep[a] & keep[b]
    if not mask.any():
        raise ValueError(f"No remaining edges on {ob.name} after excluding {without}")
    return EdgeCloud(pts[keep], pts[a[mask]], pts[b[mask]])


def cut(edges: EdgeCloud, axis: int, value: float) -> Points:
    a, b = edges.starts, edges.ends
    use: Mask = (a[:, axis] <= value) != (b[:, axis] <= value)
    start: Points = a[use]
    change: Points = b[use] - start
    return start + change * (
        (value - start[:, axis : axis + 1]) / change[:, axis : axis + 1]
    )


def widths(
    edges: EdgeCloud, level: float, angles: tuple[float, ...]
) -> dict[str, object]:
    row: Points = cut(edges, 2, level)
    if len(row) < 2 or not all(isfinite(x) for x in angles):
        raise ValueError(
            f"Missing section or invalid angles at Z={level} mm, yaw={angles}"
        )
    support: dict[str, float] = {}
    for angle in angles:
        r: float = radians(angle)
        projected: Points = row[:, 0] * cos(r) + row[:, 1] * sin(r)
        support[f"{angle:g}"] = round(float(np.ptp(projected)), 3)
    return dict(
        front=round(float(row[:, 1].min()), 3),
        rear=round(float(row[:, 1].max()), 3),
        width_by_yaw=support,
    )


def station(edges: EdgeCloud, x: float) -> float:
    row: Points = cut(edges, 0, x)
    if not row.size:
        raise ValueError(f"No shoulder section at X={x} mm")
    return round(float(row[:, 2].max()), 3)


def main() -> None:
    ap: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    for key in ("head", "body"):
        ap.add_argument("--" + key, required=True)
    ap.add_argument("--exclude", nargs="*", required=True)
    for name in ("height", "yaw", "station"):
        ap.add_argument("--" + name, nargs="+", type=float, required=True)
    ap.add_argument("--mm-per-unit", type=float, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args: argparse.Namespace = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    scene: bpy.types.Scene = bpy.context.scene
    if (
        args.head == args.body
        or not all(isfinite(q) for q in (*args.height, *args.yaw, *args.station))
        or min(args.height) <= 0
        or min(args.station) <= 0
    ):
        raise ValueError(
            f"Use distinct meshes, finite angles and positive chin heights and lateral stations: {args}"
        )
    head: EdgeCloud = cloud(
        scene.objects[args.head], tuple(args.exclude), args.mm_per_unit
    )
    body: EdgeCloud = cloud(scene.objects[args.body], (), args.mm_per_unit)
    chin: float = float(head.points[:, 2].min())
    result: dict[str, object] = dict(
        model=Path(bpy.data.filepath).name,
        frame=scene.frame_current,
        head=args.head,
        body=args.body,
        exclude=args.exclude,
        mm_per_unit=args.mm_per_unit,
        chin_z_mm=round(chin, 4),
        width_mm=round(float(np.ptp(head.points[:, 0])), 4),
        sections_at_chin_plus_mm={
            f"{h:g}": widths(head, chin + h, tuple(args.yaw)) for h in args.height
        },
        body_top_z_at_x_mm={
            f"{x:g}": station(body, x) for u in args.station for x in (-u, u)
        },
    )
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, indent=2)


if __name__ == "__main__":
    main()
