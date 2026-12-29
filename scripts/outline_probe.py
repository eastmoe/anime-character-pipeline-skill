"""Locate support points of horizontal triangle sections in orthographic yaw views."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from math import cos, isfinite, radians, sin
from pathlib import Path
from typing import Literal, TypedDict

import bpy
import numpy as np
from numpy.typing import NDArray

Indices = NDArray[np.int32]
Vectors = NDArray[np.float64]
Edge = tuple[int, int]
Kind = Literal["vertex", "edge", "diagonal"]


class Hit(TypedDict):
    xyz_mm: list[float]
    vertices: Edge
    t: float
    kind: Kind
    boundary: bool
    overfull: bool


class View(TypedDict):
    yaw_deg: float
    width_mm: float
    min_mm: float
    max_mm: float
    minimum: list[Hit]
    maximum: list[Hit]


class Section(TypedDict):
    z_mm: float
    samples: int
    views: list[View]


def read_surface(mesh: bpy.types.Mesh, selection: str) -> Indices:
    mesh.calc_loop_triangles()
    faces: Indices = np.empty((len(mesh.loop_triangles), 3), dtype=np.int32)
    if not faces.size:
        raise ValueError(f"No triangles in {mesh.name}")
    mesh.loop_triangles.foreach_get("vertices", faces.ravel())
    if selection == "all":
        return faces
    if not selection.isdecimal():
        raise ValueError(f"Expected 'all' or a vertex index, got {selection!r}")
    seed: int = int(selection)
    incident: defaultdict[int, list[int]] = defaultdict(list)
    for index, tri in enumerate(faces.tolist()):
        for vertex in tri:
            incident[vertex].append(index)
    if seed not in incident:
        raise ValueError(f"Seed {seed} has no triangles in {mesh.name}")
    used: set[int] = set()
    pending: list[int] = [seed]
    face_index: int
    while pending:
        for face_index in incident.pop(pending.pop(), []):
            if face_index not in used:
                used.add(face_index)
                pending.extend(faces[face_index].tolist())
    return faces[sorted(used)]


def triangle_edges(faces: Indices) -> Counter[Edge]:
    counts: Counter[Edge] = Counter()
    for a, b, c in faces.tolist():
        if len({a, b, c}) != 3:
            raise ValueError(f"Repeated index in triangle {(a, b, c)}")
        for i, j in ((a, b), (b, c), (c, a)):
            counts[(min(i, j), max(i, j))] += 1
    return counts


def intersections(
    points: Vectors, edges: Counter[Edge], height: float
) -> tuple[Vectors, list[Edge], list[float]]:
    spans: Indices = np.asarray(list(edges), dtype=np.int32)
    za: Vectors = points[spans[:, 0], 2]
    zb: Vectors = points[spans[:, 1], 2]
    crossing: Indices = spans[
        ((za < height) & (zb > height)) | ((zb < height) & (za > height))
    ]
    # Include exact vertex hits once, including the ends of coplanar edges.
    vertices: Indices = np.unique(spans[points[spans, 2] == height])
    pairs: list[Edge] = [(i, j) for i, j in crossing.tolist()]
    pairs.extend((v, v) for v in vertices.tolist())
    if len(pairs) < 2:
        raise ValueError(f"Insufficient intersections at world Z={height} mm")
    lo: Vectors = points[crossing[:, 0]]
    hi: Vectors = points[crossing[:, 1]]
    t: Vectors = (height - lo[:, 2]) / (hi[:, 2] - lo[:, 2])
    xyz: Vectors = np.vstack((lo + (hi - lo) * t[:, None], points[vertices]))
    return xyz, pairs, t.tolist() + [0.0] * len(vertices)


def section(
    points: Vectors,
    counts: Counter[Edge],
    real: set[Edge],
    height: float,
    angles: tuple[float, ...],
) -> Section:
    xyz, pairs, ratios = intersections(points, counts, height)
    boundary: set[int] = {v for edge, count in counts.items() if count == 1 for v in edge}
    crowded: set[int] = {v for edge, count in counts.items() if count > 2 for v in edge}

    def support(projection: Vectors, limit: float) -> list[Hit]:
        hits: list[Hit] = []
        for index in np.flatnonzero(np.abs(projection - limit) <= 1e-7).tolist():
            edge: Edge = pairs[index]
            a, b = edge
            kind: Kind = "vertex" if a == b else ("edge" if edge in real else "diagonal")
            hits.append(
                Hit(
                    xyz_mm=xyz[index].tolist(),
                    vertices=edge,
                    t=ratios[index],
                    kind=kind,
                    boundary=a in boundary if a == b else counts[edge] == 1,
                    overfull=a in crowded if a == b else counts[edge] > 2,
                )
            )
        return hits

    views: list[View] = []
    for angle in angles:
        turn: float = radians(angle)
        q: Vectors = xyz[:, 0] * cos(turn) + xyz[:, 1] * sin(turn)
        left: float = float(q.min())
        right: float = float(q.max())
        views.append(
            View(
                yaw_deg=angle,
                width_mm=right - left,
                min_mm=left,
                max_mm=right,
                minimum=support(q, left),
                maximum=support(q, right),
            )
        )
    return Section(z_mm=height, samples=len(pairs), views=views)


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mesh", required=True)
    parser.add_argument("--layer", choices=("control", "evaluated"), required=True)
    parser.add_argument("--surface", required=True, help="all or a vertex index in this layer")
    parser.add_argument("--mm-per-unit", type=float, required=True)
    parser.add_argument("--z", type=float, nargs="+", required=True)
    parser.add_argument("--yaw", type=float, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args: argparse.Namespace = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    scale: float = args.mm_per_unit
    angles: tuple[float, ...] = tuple(args.yaw)
    levels: tuple[float, ...] = tuple(args.z)
    if scale <= 0 or not all(isfinite(v) for v in (scale, *angles, *levels)):
        raise ValueError(f"Invalid unit, heights or angles: {scale}, {levels}, {angles}")
    obj: bpy.types.Object = bpy.context.view_layer.objects[args.mesh]
    if obj.type != "MESH" or obj.mode != "OBJECT":
        raise ValueError(f"Expected a mesh in object mode: {args.mesh}, {obj.type}, {obj.mode}")
    if args.layer == "evaluated":
        obj = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh: bpy.types.Mesh = obj.data
    faces: Indices = read_surface(mesh, args.surface)
    counts: Counter[Edge] = triangle_edges(faces)
    points: Vectors = np.array(
        [tuple(obj.matrix_world @ v.co) for v in mesh.vertices], dtype=np.float64
    ) * scale
    if not np.isfinite(points).all():
        raise ValueError(f"Nonfinite coordinates in {obj.name}")
    real: set[Edge] = {edge.key for edge in mesh.edges}
    rows: list[Section] = [section(points, counts, real, z, angles) for z in levels]
    report: dict[str, object] = dict(
        file=bpy.data.filepath,
        scene=bpy.context.scene.name,
        frame=bpy.context.scene.frame_current,
        mesh=args.mesh,
        layer=args.layer,
        surface=args.surface,
        mm_per_unit=scale,
        selected_tris=len(faces),
        total_tris=len(mesh.loop_triangles),
        coordinates="world mm; q = x cos(yaw) + y sin(yaw); support only, no visibility test",
        sections=rows,
    )
    result: str = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(result + "\n")


if __name__ == "__main__":
    main()
