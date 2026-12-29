"""Inspect topology and Blender tessellation in one mesh state without saving the scene."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple, TypeAlias

import bmesh
import bpy
import numpy as np
from numpy.typing import NDArray

Real: TypeAlias = NDArray[np.float64]
Ids: TypeAlias = NDArray[np.int64]
Vertex = bmesh.types.BMVert
Edge = bmesh.types.BMEdge
Mesh = bpy.types.Mesh
Route: TypeAlias = dict[str, str | int | list[int] | bool]
Metric: TypeAlias = int | float | None | list[int] | list[float]


class MeshData(NamedTuple):
    xyz: Real
    counts: Ids
    quad_ids: Ids
    quads: Ids
    triangles: Ids
    parents: Ids


def read_mesh(obj: bpy.types.Object, mm: float) -> MeshData:
    mesh: Mesh = obj.data
    if not mesh.polygons:
        raise ValueError(f"No surface faces on {obj.name}")
    mesh.calc_loop_triangles()
    local = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    matrix = np.asarray(obj.matrix_world, dtype=np.float64)
    xyz = (local @ matrix[:3, :3].T + matrix[:3, 3]) * mm
    if not np.isfinite(xyz).all():
        raise ValueError(f"Non-finite mesh coordinates on {obj.name}")
    counts = np.array([p.loop_total for p in mesh.polygons], dtype=np.int64)
    quad_ids = np.flatnonzero(counts == 4)
    quads = np.array(
        [mesh.polygons[int(i)].vertices[:] for i in quad_ids], dtype=np.int64
    ).reshape(-1, 4)
    tri = np.empty((len(mesh.loop_triangles), 3), dtype=np.int32)
    parents = np.empty(len(tri), dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", tri.ravel())
    mesh.loop_triangles.foreach_get("polygon_index", parents)
    return MeshData(
        xyz, counts, quad_ids, quads, tri.astype(np.int64), parents.astype(np.int64)
    )


def corner_scores(points: Real) -> Real:
    """Use a local origin to limit cancellation in tiny faces far from the origin."""
    centered = points - points.mean(axis=1, keepdims=True)
    forward = np.roll(centered, -1, axis=1)
    normal = np.cross(centered, forward).sum(axis=1)
    a = forward - centered
    b = np.roll(centered, 1, axis=1) - centered
    height = np.linalg.norm(normal, axis=1)[:, None]
    denom = height * np.linalg.norm(a, axis=2) * np.linalg.norm(b, axis=2)
    numer = np.einsum("ijk,ik->ij", np.cross(a, b), normal)
    return np.divide(numer, denom, out=np.zeros_like(numer), where=denom > 0).min(
        axis=1
    )


def measure(data: MeshData) -> tuple[dict[str, Metric], list[dict[str, Metric]]]:
    """Compare each loop triangle with the area normal of its own parent."""
    p = data.xyz[data.triangles]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    normals = np.zeros((len(data.counts), 3), dtype=np.float64)
    np.add.at(normals, data.parents, n)
    norm = np.linalg.norm(n, axis=1)
    area = np.bincount(data.parents, weights=norm / 2, minlength=len(data.counts))
    dots = np.einsum("ij,ij->i", n, normals[data.parents])
    uncertain = (norm == 0) | (np.linalg.norm(normals, axis=1)[data.parents] == 0)
    suspect = np.flatnonzero((dots <= 0) & ~uncertain)
    corners = corner_scores(data.xyz[data.quads])
    negative = data.quad_ids[corners < 0]
    zero = data.quad_ids[corners == 0]
    risks: dict[str, Metric] = {
        "min_sj": float(corners.min()) if len(corners) else None,
        "sj_p05": float(np.percentile(corners, 5)) if len(corners) else None,
        "negative_sj_faces": len(negative),
        "negative_sj_area_mm2": float(area[negative].sum()),
        "zero_sj_faces": len(zero),
        "nonpositive_dot_triangles": len(suspect),
        "nonpositive_dot_parents": len(np.unique(data.parents[suspect])),
        "undefined_dot_triangles": int(uncertain.sum()),
        "zero_area_triangles": int((norm == 0).sum()),
        "total_area_mm2": float(area.sum()),
    }
    scores = np.full(len(area), np.nan)
    scores[data.quad_ids] = corners
    flagged: dict[int, list[int]] = {}
    for tid in np.union1d(suspect, np.flatnonzero(uncertain)).tolist():
        flagged.setdefault(int(data.parents[tid]), []).append(tid)
    ids = set(np.flatnonzero((scores <= 0) | (data.counts > 4)).tolist()) | set(flagged)
    if len(corners):
        ids.add(int(data.quad_ids[corners.argmin()]))
    out: list[dict[str, Metric]] = []
    if ids:
        face_vertices: dict[int, set[int]] = {i: set() for i in ids}
        for tid in np.flatnonzero(np.isin(data.parents, list(ids))).tolist():
            face_vertices[int(data.parents[tid])].update(data.triangles[tid].tolist())
        for i in sorted(ids):
            points = data.xyz[sorted(face_vertices[i])]
            out.append(
                dict(
                    face=i,
                    edges=int(data.counts[i]),
                    sj=float(scores[i]) if data.counts[i] == 4 else None,
                    center_mm=points.mean(axis=0).round(6).tolist(),
                    area_mm2=float(area[i]),
                    inspect_triangle_ids=flagged.get(i, []),
                )
            )
    return risks, out


def next_edge(v: Vertex, incoming: Edge) -> tuple[Edge | None, str]:
    """Continue only along a simple border or through a regular quad vertex."""
    if not v.is_manifold:
        return None, "nonmanifold"
    if incoming.is_boundary:
        choices = [e for e in v.link_edges if e != incoming and e.is_boundary]
    elif v.is_boundary:
        return None, "border"
    elif len(v.link_edges) != 4:
        return None, "pole"
    elif len(v.link_faces) != 4 or any(len(f.verts) != 4 for f in v.link_faces):
        return None, "mixed"
    else:
        neighbors = {e for f in incoming.link_faces for e in f.edges}
        choices = [e for e in v.link_edges if e not in neighbors]
    if len(choices) != 1:
        return None, "ambiguous"
    return choices[0], "ok"


def walk(start: Vertex, edge: Edge) -> tuple[list[int], str]:
    current = start
    used = {current.index}
    path = [current.index]
    incoming = edge
    while True:
        v = incoming.other_vert(current)
        outgoing, reason = next_edge(v, incoming)
        if v.index in used:
            return path, "closed" if v == start and outgoing == edge else "revisit"
        used.add(v.index)
        path.append(v.index)
        if outgoing is None:
            return path, reason
        current, incoming = v, outgoing


def trace(bm: bmesh.types.BMesh, u: int, v: int) -> Route:
    if min(u, v) < 0 or max(u, v) >= len(bm.verts) or u == v:
        raise ValueError(f"Invalid seed ({u}, {v}) for {len(bm.verts)} vertices")
    edge = bm.edges.get((bm.verts[u], bm.verts[v]))
    if edge is None or len(edge.link_faces) not in (1, 2):
        raise ValueError(f"Expected a surface edge at ({u}, {v})")
    ids, end = walk(bm.verts[u], edge)
    begin = end
    if end != "closed":
        reverse, begin = walk(bm.verts[v], edge)
        ids = reverse[:1:-1] + ids
    return dict(
        seed=[u, v],
        kind="boundary" if edge.is_boundary else "interior",
        vertices=ids,
        edges=len(ids) - int(end != "closed"),
        start_reason=begin,
        end_reason=end,
        closed=end == "closed",
    )


def group_path(ob: bpy.types.Object, bm: bmesh.types.BMesh, name: str) -> Route:
    """Validate the induced chain and the local continuation at every through vertex."""
    group = ob.vertex_groups.get(name)
    if group is None or not name.startswith(("LOOP_", "ARC_")):
        raise ValueError(
            f"Expected an existing LOOP_ or ARC_ group on {ob.name}: {name}"
        )
    ids = {
        v.index
        for v in ob.data.vertices
        if any(g.group == group.index and g.weight > 0 for g in v.groups)
    }
    if not ids:
        raise ValueError(f"Empty group {name}")
    ends: list[int] = []
    bad: list[int] = []
    neighbors: dict[int, list[int]] = {}
    for i in sorted(ids):
        v = bm.verts[i]
        edges = [e for e in v.link_edges if e.other_vert(v).index in ids]
        neighbors[i] = [e.other_vert(v).index for e in edges]
        if any(len(e.link_faces) not in (1, 2) for e in edges):
            bad.append(i)
        elif len(edges) == 1:
            ends.append(i)
        elif (
            len(edges) != 2
            or next_edge(v, edges[0])[0] != edges[1]
            or next_edge(v, edges[1])[0] != edges[0]
        ):
            bad.append(i)
    start = min(ids)
    stack = [start]
    seen = {start}
    while stack:
        for j in neighbors[stack.pop()]:
            if j not in seen:
                stack.append(j)
                seen.add(j)
    expected = 0 if name.startswith("LOOP_") else 2
    return dict(
        group=name,
        points=len(ids),
        ends=ends,
        unreached=len(ids - seen),
        breaks=bad,
        valid=not bad and len(ends) == expected and seen == ids,
    )


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mesh", required=True)
    cli.add_argument("--state", choices=("source", "evaluated"), required=True)
    cli.add_argument("--mm-per-unit", type=float, required=True)
    cli.add_argument("--seed", nargs=2, type=int, action="append", metavar=("U", "V"))
    cli.add_argument("--path", action="append", metavar="GROUP")
    cli.add_argument("--out", required=True, type=Path)
    a = cli.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    scene = bpy.context.scene
    source = scene.objects.get(a.mesh)
    if source is None or source.type != "MESH" or source.mode != "OBJECT":
        cli.error(f"Expected a mesh in object mode in {scene.name}: {a.mesh}")
    if not math.isfinite(a.mm_per_unit) or a.mm_per_unit <= 0:
        cli.error(f"Invalid millimeters per unit: {a.mm_per_unit}")
    if a.out.suffix.lower() != ".json" or a.out.exists() or not a.out.parent.is_dir():
        cli.error(f"Expected a new JSON file under an existing directory: {a.out}")
    if a.path and a.state != "source":
        cli.error(
            "Group checks require source indices. Do not reuse them after subdivision"
        )
    bpy.context.view_layer.update()
    ob = (
        source
        if a.state == "source"
        else source.evaluated_get(bpy.context.evaluated_depsgraph_get())
    )
    data = read_mesh(ob, a.mm_per_unit)
    metrics, focus = measure(data)
    me: Mesh = ob.data
    edge_ids = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("edge_index", edge_ids)
    incidence = np.bincount(edge_ids, minlength=len(me.edges))
    traces: list[Route] = []
    groups: list[Route] = []
    if a.seed or a.path:
        bm = bmesh.new()
        try:
            bm.from_mesh(me)
            bm.verts.ensure_lookup_table()
            traces = [trace(bm, u, v) for u, v in a.seed or []]
            groups = [group_path(source, bm, g) for g in a.path or []]
        finally:
            bm.free()
    result = dict(
        file=Path(bpy.data.filepath).name,
        blender=bpy.app.version_string,
        scene=scene.name,
        frame=scene.frame_current,
        mesh=a.mesh,
        state=a.state,
        mm_per_unit=a.mm_per_unit,
        viewport_modifiers=[m.type for m in source.modifiers if m.show_viewport],
        vertices=len(data.xyz),
        faces=len(data.counts),
        face_arities=dict(Counter(data.counts.tolist())),
        boundary_edges=int((incidence == 1).sum()),
        loose_edges=int((incidence == 0).sum()),
        edges_over_two_faces=int((incidence > 2).sum()),
        metrics=metrics,
        inspect=focus,
        traces=traces,
        paths=groups,
    )
    payload = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    with a.out.open("x", encoding="utf8") as f:
        f.write(payload + "\n")
    print(
        json.dumps(
            dict(report=str(a.out), mesh=a.mesh, state=a.state, metrics=metrics),
            ensure_ascii=False,
        )
    )
    errors = [g["group"] for g in groups if not g["valid"]]
    if errors:
        raise ValueError(f"Invalid requested paths on {a.mesh}: {errors}. See {a.out}")


if __name__ == "__main__":
    main()
