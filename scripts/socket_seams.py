"""Inspect a split eye aperture and its mating surface before any position weld."""

from __future__ import annotations

import argparse
import json
import sys
from math import isfinite
from pathlib import Path
from typing import NamedTuple, TypeAlias

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from numpy.typing import NDArray

Floats: TypeAlias = NDArray[np.float64]
Indices: TypeAlias = NDArray[np.int64]
Obj = bpy.types.Object
Mesh = bpy.types.Mesh


class Sheet(NamedTuple):
    name: str
    vertices: Floats
    tris: Indices
    normals: Floats
    weights: tuple[dict[str, float], ...]
    uv: Floats | None


class Part(NamedTuple):
    faces: Indices
    indices: Indices
    border: Indices


def sheet(ob: Obj, scale: float) -> Sheet:
    """Read source indices, not evaluated modifier topology."""
    if ob.type != "MESH" or not isfinite(scale) or scale <= 0:
        raise ValueError(
            f"Expected a source mesh and positive mm per unit: {ob.name}, {scale}"
        )
    mesh: Mesh = ob.data
    mesh.calc_loop_triangles()
    if not mesh.loop_triangles:
        raise ValueError(f"No triangles: {ob.name}")
    v: Floats = (
        np.array(
            [tuple(ob.matrix_world @ q.co) for q in mesh.vertices], dtype=np.float64
        )
        * scale
    )
    if not np.isfinite(v).all():
        raise ValueError(f"Nonfinite vertices: {ob.name}")
    f: Indices = np.array([t.vertices[:] for t in mesh.loop_triangles], dtype=np.int64)
    vi: Indices = np.array([a.vertex_index for a in mesh.loops], dtype=np.int64)
    normal_matrix: Floats = np.linalg.inv(
        np.asarray(ob.matrix_world, dtype=np.float64)[:3, :3]
    ).T
    normals: Floats = (
        np.asarray([q.vector[:] for q in mesh.corner_normals], dtype=np.float64)
        @ normal_matrix.T
    )
    vn: Floats = np.zeros_like(v)
    np.add.at(
        vn,
        vi,
        normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12),
    )
    vn = vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)
    weights: tuple[dict[str, float], ...] = tuple(
        {
            ob.vertex_groups[g.group].name: float(g.weight)
            for g in av.groups
            if g.weight > 0
        }
        for av in mesh.vertices
    )
    uv: Floats | None = None
    if mesh.uv_layers:
        coords: Floats = np.array(
            [pt.uv[:] for pt in mesh.uv_layers[0].data], dtype=np.float64
        )
        uv = np.zeros((len(v), 2), dtype=np.float64)
        np.add.at(uv, vi, coords)
        uv = uv / np.maximum(np.bincount(vi, minlength=len(v))[:, None], 1)
        ambiguous: Indices = np.unique(
            vi[np.linalg.norm(uv[vi] - coords, axis=1) > 1e-6]
        )
        uv[ambiguous] = np.nan
    return Sheet(ob.name, v, f, vn, weights, uv)


def edge_set(f: Indices) -> tuple[Indices, Indices]:
    ends: Indices = np.stack((f.ravel(), np.roll(f, -1, axis=1).ravel()), axis=1)
    return np.unique(np.sort(ends, axis=1), axis=0, return_counts=True)


def adjacency(e: Indices) -> dict[int, set[int]]:
    edges: dict[int, set[int]] = {}
    for a, b in e.tolist():
        edges.setdefault(a, set()).add(b)
        edges.setdefault(b, set()).add(a)
    return edges


def pieces(mesh: Sheet) -> tuple[Part, ...]:
    edges, counts = edge_set(mesh.tris)
    graph: dict[int, set[int]] = adjacency(edges)
    labels: Indices = np.full(len(mesh.vertices), -1, dtype=np.int64)
    label: int = 0
    for a in sorted(graph):
        if labels[a] >= 0:
            continue
        labels[a] = label
        todo: list[int] = [a]
        while todo:
            point: int = todo.pop()
            for q in graph[point]:
                if labels[q] < 0:
                    labels[q] = label
                    todo.append(q)
        label += 1
    if not label:
        raise ValueError(f"Missing face components: {mesh.name}")
    rims: Indices = edges[counts == 1]
    group: Indices = labels[mesh.tris[:, 0]]
    return tuple(
        Part(
            mesh.tris[group == i],
            np.flatnonzero(labels == i),
            rims[labels[rims[:, 0]] == i],
        )
        for i in range(label)
    )


def main_skin(mesh: Sheet) -> Part:
    """Select a broad bilateral skin sheet instead of an inset disk."""
    candidates: list[Part] = [
        p
        for p in pieces(mesh)
        if mesh.vertices[p.indices, 0].min() < 0 < mesh.vertices[p.indices, 0].max()
    ]
    if not candidates:
        raise ValueError(f"No bilateral face component: {mesh.name}")
    return max(
        candidates,
        key=lambda p: float(
            np.prod(np.ptp(mesh.vertices[p.indices][:, (0, 2)], axis=0))
        ),
    )


def loops(part: Part) -> tuple[Indices, ...]:
    graph: dict[int, set[int]] = adjacency(part.border)
    remaining: set[int] = set(graph)
    result: list[Indices] = []
    while remaining:
        seed: int = min(remaining)
        component: set[int] = {seed}
        pending: list[int] = [seed]
        while pending:
            a: int = pending.pop()
            for b in graph[a] - component:
                pending.append(b)
                component.add(b)
        remaining.difference_update(component)
        if any(len(graph[i]) != 2 for i in component):
            raise ValueError(
                f"Branched border, inspect UV splits or nonmanifold vertices near {seed}"
            )
        path: list[int] = [seed, min(graph[seed])]
        while True:
            (nxt,) = graph[path[-1]] - {path[-2]}
            if nxt == seed:
                break
            path.append(nxt)
        result.append(np.array(path, dtype=np.int64))
    return tuple(result)


def intersects(ring: Floats, axis: int, at: float) -> Floats:
    following: Floats = np.roll(ring, -1, axis=0)
    keep: NDArray[np.bool_] = (ring[:, axis] <= at) != (following[:, axis] <= at)
    a: Floats = ring[keep]
    delta: Floats = following[keep] - a
    return a + delta * (at - a[:, axis : axis + 1]) / delta[:, axis : axis + 1]


def iris_patch(iris: Sheet, sign: int) -> Part:
    candidates: list[Part] = [
        p for p in pieces(iris) if (sign * iris.vertices[p.indices, 0]).mean() > 0
    ]
    if not candidates:
        raise ValueError(f"No iris on X side {sign}: {iris.name}")
    return max(
        candidates,
        key=lambda p: float(
            np.prod(np.ptp(iris.vertices[p.indices][:, (0, 2)], axis=0))
        ),
    )


def first_y(mesh: Sheet, part: Part, x: float, z: float) -> float | None:
    tree: BVHTree = BVHTree.FromPolygons(
        mesh.vertices.tolist(), part.faces.tolist(), all_triangles=True
    )
    p = tree.ray_cast((x, float(mesh.vertices[:, 1].min()) - 1, z), (0, 1, 0))[0]
    return round(p.y, 5) if p is not None else None


def distance(a: dict[str, float], b: dict[str, float]) -> float:
    return sum(abs(a.get(key, 0.0) - b.get(key, 0.0)) for key in a.keys() | b.keys())


def comparison(
    skin: Sheet, ring: Indices, other: Sheet, matched: Indices
) -> dict[str, object]:
    uv: Floats | None = None
    if skin.uv is not None and other.uv is not None and skin.name == other.name:
        uv = np.linalg.norm(skin.uv[ring] - other.uv[matched], axis=1)
        uv = uv[np.isfinite(uv)]
    angle: Floats = np.degrees(
        np.arccos(
            np.clip(np.sum(skin.normals[ring] * other.normals[matched], axis=1), -1, 1)
        )
    )
    weight_error: list[float] = [
        distance(skin.weights[a], other.weights[b])
        for a, b in zip(ring, matched, strict=True)
        if skin.name == other.name and (skin.weights[a] or other.weights[b])
    ]
    return dict(
        max_weight_l1=round(max(weight_error), 7) if weight_error else None,
        weighted_pairs=len(weight_error),
        normal_angle_p10_p50_p90_deg=np.round(
            np.percentile(angle, [10, 50, 90]), 3
        ).tolist(),
        uv0_valid_pairs=0 if uv is None else len(uv),
        uv0_median_gap=round(float(np.median(uv)), 7)
        if uv is not None and len(uv)
        else None,
    )


def matching_points(
    other: Sheet, patch: Part, rim: Floats, tol: float
) -> tuple[Indices, float] | None:
    if len(patch.indices) < len(rim):
        return None
    points: Floats = other.vertices[patch.indices]
    if (points.min(0) > rim.min(0) + tol).any() or (
        points.max(0) < rim.max(0) - tol
    ).any():
        return None
    tree: KDTree = KDTree(len(points))
    for v, i in zip(points, patch.indices, strict=True):
        tree.insert(tuple(v), int(i))
    tree.balance()
    hits: list[tuple[int, float]] = []
    for vertex in rim:
        options = tree.find_range(tuple(vertex), tol)
        if not options:
            return None
        if len(options) > 1:
            raise ValueError(
                f"Multiple receiver vertices within {tol} mm of {vertex} in {other.name}"
            )
        hits.append((options[0][1], options[0][2]))
    matched: Indices = np.array([i for i, _ in hits], dtype=np.int64)
    if len(np.unique(matched)) != len(rim):
        raise ValueError(
            f"Non-injective vertex mapping at tolerance {tol} in {other.name}"
        )
    return matched, max(delta for _, delta in hits)


def describe(
    face: Sheet, iris: Sheet, receiver: Sheet, sign: int, tol: float
) -> dict[str, object]:
    if not isfinite(tol) or tol <= 0 or sign not in (-1, 1):
        raise ValueError(f"Invalid sign {sign} or tolerance {tol}")
    skin: Part = main_skin(face)
    disc: Part = iris_patch(iris, sign)
    pigment: Floats = iris.vertices[disc.indices]
    centre: Floats = (pigment.min(0) + pigment.max(0)) * 0.5
    x: float = float(centre[0] + np.ptp(pigment[:, 0]) * 0.0017)
    z: float = float(centre[2])
    candidates: list[Indices] = []
    for zone in loops(skin):
        line: Floats = face.vertices[zone]
        count: int = int((intersects(line, 2, z)[:, 0] > x).sum())
        if np.all(line[:, 0] * sign > 0) and count % 2 == 1:
            candidates.append(zone)
    iris_y: float | None = first_y(iris, disc, x, z)
    if iris_y is None:
        raise ValueError(f"Missing iris center ray in {iris.name} at {x}, {z}")
    common: dict[str, object] = dict(
        side="right" if sign < 0 else "left",
        skin_triangles=len(skin.faces),
        pigment_triangles=len(disc.faces),
        iris_center_mm=centre.round(5).tolist(),
        iris_span_xz_mm=np.ptp(pigment[:, (0, 2)], axis=0).round(5).tolist(),
        probe_xz_mm=[round(x, 5), round(z, 5)],
        skin_y_mm=first_y(face, skin, x, z),
        iris_y_mm=iris_y,
        aperture_candidates=len(candidates),
    )
    if len(candidates) != 1:
        return dict(**common, relation="no_unique_rim")
    ring: Indices = candidates[0]
    rim: Floats = face.vertices[ring]
    nearest: Floats = rim[np.argmin(np.abs(rim[:, 0]))]
    outer: Floats = rim[np.argmax(np.abs(rim[:, 0]))]
    vertical: Floats = intersects(rim, 0, x)
    lateral: Floats = intersects(rim, 2, z)
    if len(vertical) != 2 or len(lateral) != 2:
        raise ValueError(f"Ambiguous ring projection at {x}, {z}")
    common.update(
        rim_vertex_ids=ring.tolist(),
        rim_points_mm=rim.round(5).tolist(),
        rim_count=len(ring),
        rim_chord_xz_mm=[
            round(float(np.ptp(lateral[:, 0])), 4),
            round(float(np.ptp(vertical[:, 2])), 4),
        ],
        inner_mm=nearest.round(5).tolist(),
        outer_mm=outer.round(5).tolist(),
        outer_minus_inner_mm=[
            round(float(q), 5)
            for q in [
                abs(outer[0]) - abs(nearest[0]),
                outer[1] - nearest[1],
                outer[2] - nearest[2],
            ]
        ],
    )
    matches: list[dict[str, object]] = []
    for patch in pieces(receiver):
        if receiver.name == face.name and np.intersect1d(patch.indices, ring).size:
            continue
        mapping = matching_points(receiver, patch, rim, tol)
        if mapping is None:
            continue
        matched, error = mapping
        all_edges, counts = edge_set(patch.faces)
        edge_counts: dict[tuple[int, int], int] = {
            tuple(e): int(n) for e, n in zip(all_edges.tolist(), counts, strict=True)
        }
        cycle: list[int] = matched.tolist()
        adjacent: list[int] = [
            edge_counts.get(tuple(sorted((q, cycle[i - 1]))), 0)
            for i, q in enumerate(cycle)
        ]
        receiver_y: float | None = first_y(receiver, patch, x, z)
        matches.append(
            dict(
                receiver_triangles=len(patch.faces),
                receiver_vertices=len(patch.indices),
                receiver_border_edges=len(patch.border),
                receiver_vertex_ids=cycle,
                max_pair_mm=round(error, 7),
                paired_cycle_adjacency=sorted(set(adjacent)),
                receiver_y_mm=receiver_y,
                iris_front_gap_mm=round(receiver_y - iris_y, 5)
                if receiver_y is not None
                else None,
                **comparison(face, ring, receiver, matched),
            )
        )
    if len(matches) != 1:
        return dict(
            **common, relation="unresolved_receiver", matched_components=len(matches)
        )
    target: dict[str, object] = matches[0]
    kind: str = "coincident_vertices_only"
    if target["paired_cycle_adjacency"] == [1] and target[
        "receiver_border_edges"
    ] == len(ring):
        kind = "boundary_patch"
    if target["paired_cycle_adjacency"] == [2] and target["receiver_border_edges"] == 0:
        kind = "closed_cup"
    return dict(**common, relation=kind, **target)


def main() -> None:
    ap: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    for key in ("face", "iris", "receiver"):
        ap.add_argument("--" + key, required=True)
    ap.add_argument("--side", choices=["left", "right"], required=True)
    ap.add_argument("--mm-per-unit", type=float, required=True)
    ap.add_argument("--tolerance-mm", type=float, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args: argparse.Namespace = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    refs: tuple[str, ...] = (args.face, args.iris, args.receiver)
    if args.iris in (args.face, args.receiver):
        raise ValueError(f"Expected an independent iris layer: {refs}")
    sources: dict[str, Sheet] = {
        name: sheet(bpy.context.scene.objects[name], args.mm_per_unit)
        for name in dict.fromkeys(refs)
    }
    report: dict[str, object] = describe(
        *(sources[k] for k in refs),
        -1 if args.side == "right" else 1,
        args.tolerance_mm,
    )
    meta: dict[str, object] = dict(
        model=Path(bpy.data.filepath).name,
        frame=bpy.context.scene.frame_current,
        inputs=refs,
        mm_per_unit=args.mm_per_unit,
        tolerance_mm=args.tolerance_mm,
        space="Source mesh in world mm before modifier evaluation. Indices refer to the face and receiver mesh, not the evaluated scene.",
        data=report,
    )
    with args.out.open("x", encoding="utf8") as out:
        json.dump(meta, out, ensure_ascii=False, allow_nan=False, indent=2)


if __name__ == "__main__":
    main()
