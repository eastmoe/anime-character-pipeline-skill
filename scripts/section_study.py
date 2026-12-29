"""Compare rest-cage facial planes, occipital coverage and skin stations across rigs."""

from __future__ import annotations

import argparse
import json
import sys
from math import atan2, cos, degrees, isfinite, radians, sin
from pathlib import Path
from typing import NamedTuple

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from numpy.typing import NDArray

sys.path.insert(0, str(Path(__file__).resolve().parent))
from socket_seams import Floats, Indices, Part, Sheet, edge_set, loops, main_skin, sheet

Obj = bpy.types.Object
Bool = NDArray[np.bool_]


class Field(NamedTuple):
    v: Floats
    tri: Indices
    e: Indices
    tree: BVHTree


def field(v: Floats, tri: Indices) -> Field:
    if not len(tri):
        raise ValueError("No retained triangles")
    e, _ = edge_set(tri)
    return Field(
        v, tri, e, BVHTree.FromPolygons(v.tolist(), tri.tolist(), all_triangles=True)
    )


def subset(mesh: Sheet, skin: Part, exclude: tuple[str, ...]) -> Field:
    drop: Bool = np.asarray(
        [any(row.get(key, 0) > 0.5 for key in exclude) for row in mesh.weights],
        dtype=np.bool_,
    )
    if exclude and not drop.any():
        raise ValueError(f"Excluded groups are missing or inactive: {exclude}")
    return field(mesh.vertices, skin.faces[~drop[skin.faces].any(axis=1)])


def hair_field(obs: tuple[Obj, ...], scale: float) -> Field | None:
    if not obs:
        return None
    groups: list[Floats] = []
    tris: list[Indices] = []
    offset: int = 0
    for ob in obs:
        if ob.type not in ("MESH", "CURVE"):
            raise ValueError(f"Expected geometry: {ob.name}")
        ev: Obj = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
        me: bpy.types.Mesh = ev.to_mesh()
        try:
            me.calc_loop_triangles()
            pts: Floats = (
                np.array([tuple(ev.matrix_world @ v.co) for v in me.vertices]) * scale
            )
            groups.append(pts)
            tris.append(
                np.array([t.vertices[:] for t in me.loop_triangles], dtype=np.int64)
                + offset
            )
            offset += len(pts)
        finally:
            ev.to_mesh_clear()
    return field(np.concatenate(groups), np.concatenate(tris))


def intersect(model: Field, axis: int, level: float) -> tuple[Floats, Indices, Floats]:
    ends: Floats = model.v[model.e, axis]
    ids: Indices = model.e[(ends[:, 0] <= level) != (ends[:, 1] <= level)]
    a: Floats = model.v[ids[:, 0]]
    b: Floats = model.v[ids[:, 1]]
    fraction: Floats = (level - a[:, axis]) / (b - a)[:, axis]
    return a + (b - a) * fraction[:, None], ids, fraction


def hit(model: Field, x: float, z: float, direction: int) -> float | None:
    if direction not in (-1, 1):
        raise ValueError(f"Direction must be signed: {direction}")
    origin: float = float(
        model.v[:, 1].min() - 5 if direction == 1 else model.v[:, 1].max() + 5
    )
    p = model.tree.ray_cast((x, origin, z), (0, direction, 0))[0]
    return float(p.y) if p is not None else None


def widths(q: Floats) -> dict[str, float]:
    return {
        str(a): round(
            float(np.ptp(q[:, 0] * cos(radians(a)) + q[:, 1] * sin(radians(a)))), 4
        )
        for a in (-90, -60, -45, -30, 0, 30, 45, 60, 90)
    }


def offset(x: float | None, base: float) -> float | None:
    return None if x is None else round(x - base, 4)


def cross(
    front: Field, body: Field, hair: Field | None, z: float, nose: float, eye: float
) -> dict[str, object]:
    row: Floats = intersect(front, 2, z)[0]
    if not len(row):
        return dict(z_mm=round(z, 5), face_cut=False)
    other: Floats = intersect(body, 2, z)[0]
    combined: Floats = np.concatenate([row, other])
    trace: dict[str, float] = {}
    for a in (-60, -45, -30, 30, 45, 60):
        angle: float = radians(abs(a))
        trace[str(a)] = round(
            float(
                np.max(
                    np.sign(a) * row[:, 0] * cos(angle)
                    - (row[:, 1] - nose) * sin(angle)
                )
            )
            / eye,
            6,
        )
    behind: float | None = hit(hair, 0.01, z, -1) if hair is not None else None
    return dict(
        z_mm=round(z, 5),
        face_cut=True,
        face_mm=widths(row),
        face_body_mm=widths(combined),
        forward_support_over_E=trace,
        face_mid_first=offset(hit(front, 0.01, z, 1), nose),
        face_mid_last=offset(hit(front, 0.01, z, -1), nose),
        body_mid_last=offset(hit(body, 0.01, z, -1), nose),
        hair_mid_last=offset(behind, nose),
    )


def normal_stats(
    mesh: Sheet, front: Field, chin: float, nose: float, eye: float
) -> dict[str, object]:
    tri: Indices = front.tri
    xyz: Floats = front.v[tri]
    x, y, z = ((xyz.mean(axis=1) - [0, nose, chin]) / eye).T
    n: Floats = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
    twice: Floats = np.linalg.norm(n, axis=1)
    n = n / np.maximum(twice[:, None], 1e-12)
    smooth: Floats = mesh.normals[tri].mean(axis=1)
    smooth = smooth / np.maximum(np.linalg.norm(smooth, axis=1, keepdims=True), 1e-12)
    angles: Floats = np.degrees(np.arccos(np.clip((n * smooth).sum(axis=1), -1, 1)))
    result: dict[str, object] = {}
    for name, xlo, xhi, zlo, zhi in (
        ("nose", 0.0, 0.14, 0.42, 0.80),
        ("cheek", 0.34, 0.76, 0.34, 0.78),
        ("forehead", 0.15, 0.55, 1.18, 1.48),
    ):
        keep: Bool = (
            (abs(x) > xlo)
            & (abs(x) < xhi)
            & (z > zlo)
            & (z < zhi)
            & (y < 0.85)
            & (n[:, 1] < -0.05)
            & (twice > 1e-9)
        )
        if not keep.any():
            result[name] = None
            continue
        result[name] = dict(
            n=int(keep.sum()),
            area_mm2=round(float(twice[keep].sum()) * 0.5, 4),
            angle_deg=round(float(np.average(angles[keep], weights=twice[keep])), 4),
            toward_camera=round(
                float(np.average(n[keep, 1] - smooth[keep, 1], weights=twice[keep])), 6
            ),
        )
    return result


def seam(
    skin: Part, face: Sheet, body: Field, tolerance: float
) -> dict[str, object] | None:
    outer: list[Indices] = [
        a
        for a in loops(skin)
        if face.vertices[a, 0].min() < 0 < face.vertices[a, 0].max()
    ]
    if not outer:
        return None
    rim: Indices = max(outer, key=lambda arr: float(np.ptp(face.vertices[arr, 0])))
    kd: KDTree = KDTree(len(body.v))
    for j, p in enumerate(body.v):
        kd.insert(tuple(p), j)
    kd.balance()
    dist: Floats = np.array([kd.find(tuple(q))[2] for q in face.vertices[rim]])
    return dict(
        vertices=len(rim),
        paired=int(np.count_nonzero(dist <= tolerance)),
        tolerance_mm=tolerance,
        xyz_mm=face.vertices[rim].round(4).tolist(),
        nearest_body_mm=dist.round(6).tolist(),
    )


def facial_budget(
    front: Field, chin: float, eye: float, nose: float
) -> dict[str, dict[str, int | float] | None]:
    """Measure local triangle allocation without inferring source quad layout."""
    a, b, c = front.v[front.tri].transpose(1, 0, 2)
    area: Floats = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    x, y, h = (((a + b + c) / 3 - np.array([0.0, nose, chin])) / eye).T
    x = np.abs(x)
    live: Bool = (y < 0.8) & (area > 0.0002)
    regions: dict[str, tuple[float, float, float, float]] = {
        "forehead": (0.0, 0.43, 1.32, 1.64),
        "socket": (0.21, 0.71, 0.83, 1.19),
        "nose": (0.0, 0.13, 0.48, 0.80),
        "mouth": (0.0, 0.22, 0.29, 0.48),
        "cheek": (0.36, 0.70, 0.36, 0.71),
    }
    result: dict[str, dict[str, int | float] | None] = {}
    for name, (xmin, xmax, zmin, zmax) in regions.items():
        sample: Floats = area[
            live & (x >= xmin) & (x < xmax) & (h >= zmin) & (h < zmax)
        ]
        result[name] = (
            dict(
                triangles=len(sample),
                surface_mm2=round(float(sample.sum()), 5),
                median_triangle_mm2=round(float(np.median(sample)), 6),
                triangles_per_hundredth_E2=round(
                    float(len(sample) * 0.01 * eye * eye / sample.sum()), 5
                ),
            )
            if len(sample)
            else None
        )
    return result


def lip_boundaries(face: Sheet, skin: Part) -> list[dict[str, object]]:
    """Report lip-weighted source borders only when the named groups exist."""
    items: list[dict[str, object]] = []
    for rim in loops(skin):
        names: set[str] = {
            name
            for index in rim
            for name, value in face.weights[index].items()
            if name.lower().startswith("lip") and value > 0.001
        }
        if not names:
            continue
        xyz: Floats = face.vertices[rim]
        items.append(
            dict(
                vertex_ids=rim.tolist(),
                groups=sorted(names),
                span_xyz_mm=np.ptp(xyz, axis=0).round(5).tolist(),
                center_mm=((xyz.min(0) + xyz.max(0)) * 0.5).round(5).tolist(),
            )
        )
    return items


def chin_height(front: Field) -> float:
    mid: Floats = front.v[np.unique(front.tri)]
    central: Floats = mid[np.abs(mid[:, 0]) < 4.0, 2]
    if not len(central):
        raise ValueError("No face vertex within 4 mm of X=0")
    return float(central.min())


def surveyed_profile(
    face: Sheet,
    front: Field,
    body: Field,
    hair: Field | None,
    eye_z: float,
    threshold: float,
) -> dict[str, object]:
    v: Floats = front.v[np.unique(front.tri)]
    chin: float = chin_height(front)
    eye: float = eye_z - chin
    if not 20 < eye < 300:
        raise ValueError(f"Confirm the axes and scale. Chin to iris center: {eye}")
    tip: Floats = v[
        (np.abs(v[:, 0]) < 0.06 * eye)
        & (v[:, 2] > chin + 0.32 * eye)
        & (v[:, 2] < chin + 0.82 * eye)
    ]
    if not len(tip):
        raise ValueError("Missing nasal region")
    nose: float = float(tip[:, 1].min())
    lines: dict[str, list[float | None]] = {}
    for x in (0.000125, 0.15, 0.3, 0.45, 0.6):
        row: list[float | None] = []
        for j in range(1, 166):
            y: float | None = hit(front, x * eye, chin + eye * j / 100, 1)
            row.append(
                None
                if y is None or y > nose + 1.45 * eye
                else round((y - nose) / eye, 6)
            )
        lines[f"{x:g}"] = row
    stations: dict[str, dict[str, object]] = {
        f"{s:g}": cross(front, body, hair, chin + s * eye, nose, eye)
        for s in (0.04, 0.2, 0.36, 0.55, 0.7, 0.82, 1.0, 1.15, 1.3, 1.5, 1.65, 1.8)
    }
    full: Field = field(face.vertices, face.tris)
    origin: float = float(
        face.vertices[
            (abs(face.vertices[:, 0]) < 4)
            & (face.vertices[:, 2] > chin + 28)
            & (face.vertices[:, 2] < chin + 64),
            1,
        ].min()
    )
    legacy: dict[str, float | None] = {
        n: offset(hit(full, x, chin + z, 1), origin)
        for n, x, z in (
            ("root", 12.0, 74.0),
            ("cheek", 36.0, 44.0),
            ("chin", 0.01, 3.0),
        )
    }
    return dict(
        chin_z_mm=round(chin, 5),
        nose_y_mm=round(nose, 5),
        nose_above_chin_mm=round(float(tip[tip[:, 1].argmin(), 2] - chin), 5),
        eye_z_mm=round(eye_z, 5),
        E_mm=round(eye, 5),
        surface_vs_all_nose_mm=round(nose - origin, 5),
        legacy_mm=legacy,
        front_depth_over_E=lines,
        density=facial_budget(front, chin, eye, nose),
        chin_height_over_E=stations,
        chin_plus_125=cross(front, body, hair, chin + 125, nose, eye),
        normals=normal_stats(face, front, chin, nose, eye),
        face_body_join=seam(main_skin(face), face, body, threshold),
    )


def shoulder(
    model: Field, source: Sheet, pivot: Floats, chin: float
) -> dict[str, object]:
    r: float = abs(float(pivot[0]))
    if r < 1:
        raise ValueError(f"Upper arm center lies on the midline: {pivot}")
    result: dict[str, object] = {}
    for t in (
        0.5,
        0.55,
        0.6,
        0.65,
        0.7,
        0.75,
        0.8,
        0.85,
        0.9,
        0.95,
        1.0,
        1.05,
        1.1,
        1.15,
        1.2,
        1.25,
        1.3,
        1.35,
        1.4,
        1.45,
    ):
        points, idx, frac = intersect(model, 0, t * pivot[0])
        live: Indices = np.flatnonzero(
            (abs(points[:, 1] - pivot[1]) < 0.7 * r)
            & (points[:, 2] > pivot[2] - 0.64 * r)
            & (points[:, 2] < min(chin - 0.05 * r, pivot[2] + 0.85 * r))
        )
        if not len(live):
            result[f"{t:g}"] = None
            continue
        j: int = int(live[points[live, 2].argmax()])
        a, b = source.weights[idx[j, 0]], source.weights[idx[j, 1]]
        weights: dict[str, float] = {
            n: float((1 - frac[j]) * a.get(n, 0.0) + frac[j] * b.get(n, 0.0))
            for n in sorted(a.keys() | b.keys())
        }
        result[f"{t:g}"] = dict(
            xyz_mm=points[j].round(5).tolist(),
            drop_mm=round(float(chin - points[j, 2]), 4),
            edge=idx[j].tolist(),
            weights={n: round(w, 6) for n, w in weights.items() if w > 1e-6},
        )
    return result


def locate(rig: Obj, bone: str, scale: float) -> Floats:
    return (
        np.array(rig.matrix_world @ rig.data.bones[bone].head_local, dtype=np.float64)
        * scale
    )


def study(
    face: Obj,
    body: Obj,
    iris: tuple[Obj, ...],
    hair: tuple[Obj, ...],
    omit: tuple[str, ...],
    rig: Obj,
    arms: tuple[str, str],
    clav: tuple[str, str],
    scale: float,
    tol: float,
) -> dict[str, object]:
    if (
        not isfinite(tol)
        or tol <= 0
        or rig.type != "ARMATURE"
        or face == body
        or not iris
    ):
        raise ValueError(f"Invalid rig, iris or tolerance: {rig.name}, {tol}")
    f: Sheet = sheet(face, scale)
    b: Sheet = sheet(body, scale)
    main: Part = main_skin(f)
    cropped: Field = subset(f, main, omit)
    torso: Field = field(b.vertices, b.tris)
    hair_geometry: Field | None = hair_field(hair, scale)
    pigment: Floats = np.concatenate([sheet(ob, scale).vertices for ob in iris])
    if not pigment[:, 0].min() < 0 < pigment[:, 0].max():
        raise ValueError("Select both irises")
    level: float = float(0.5 * (pigment[:, 2].min() + pigment[:, 2].max()))
    chin: float = chin_height(cropped)
    anatomy: dict[str, object] = {}
    for side, arm, base, sign in zip(
        ("left", "right"), arms, clav, (1, -1), strict=True
    ):
        q: Floats = locate(rig, arm, scale)
        p: Floats = locate(rig, base, scale)
        if sign * q[0] <= 0:
            raise ValueError(f"Wrong side or mirrored arm: {arm} at {q}")
        anatomy[side] = dict(
            arm=arm,
            clavicle=base,
            pivot_mm=q.round(5).tolist(),
            clavicle_mm=p.round(5).tolist(),
            frontal_slope_deg=round(
                degrees(atan2(float(p[2] - q[2]), abs(float(q[0] - p[0])))), 4
            ),
            chin_to_pivot_mm=round(chin - float(q[2]), 4),
            stations=shoulder(torso, b, q, chin),
        )
    return dict(
        model=Path(bpy.data.filepath).name,
        source=dict(
            face=face.name,
            body=body.name,
            iris=[o.name for o in iris],
            hair=[o.name for o in hair],
            exclude=omit,
            armature=rig.name,
            scale_mm=scale,
            frame=bpy.context.scene.frame_current,
        ),
        control=dict(
            raw_face_tris=len(f.tris),
            main_tris=len(main.faces),
            main_indices=len(main.indices),
            main_boundaries=sorted([len(i) for i in loops(main)]),
            lip_weighted_boundaries=lip_boundaries(f, main),
            custom_normals=face.data.has_custom_normals,
        ),
        profile=surveyed_profile(f, cropped, torso, hair_geometry, level, tol),
        shoulder=anatomy,
    )


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    for key in ("face", "body", "armature"):
        parser.add_argument("--" + key, required=True)
    for key in ("arms", "clavicles"):
        parser.add_argument(
            "--" + key, nargs=2, metavar=("LEFT", "RIGHT"), required=True
        )
    for key in ("exclude", "hair"):
        parser.add_argument("--" + key, nargs="*", required=True)
    parser.add_argument("--iris", nargs="+", required=True)
    parser.add_argument("--mm-per-unit", type=float, required=True)
    parser.add_argument("--tolerance-mm", type=float, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args: argparse.Namespace = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    scene: bpy.types.Scene = bpy.context.scene
    r: dict[str, object] = study(
        scene.objects[args.face],
        scene.objects[args.body],
        tuple(scene.objects[n] for n in args.iris),
        tuple(scene.objects[n] for n in args.hair),
        tuple(args.exclude),
        scene.objects[args.armature],
        tuple(args.arms),
        tuple(args.clavicles),
        args.mm_per_unit,
        args.tolerance_mm,
    )
    with args.out.open("x", encoding="utf8") as out:
        json.dump(r, out, allow_nan=False, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
