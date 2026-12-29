"""Measure UV charts and pixel coverage of one declared texture set. Read only."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple, TypeAlias

import numpy as np
from numpy.typing import NDArray

Real: TypeAlias = NDArray[np.float64]
Index: TypeAlias = NDArray[np.int64]
Record: TypeAlias = dict[str, int | float | str | list[float] | None]


class Sheet(NamedTuple):
    name: str
    xyz: Real
    tri: Index
    uv: Real


class Source(NamedTuple):
    sheet: Sheet
    material: str | None
    triangle_ids: Index
    polygons: Index


class Fields(NamedTuple):
    area: Real
    density: Real
    stretch: Real
    signed: Real


class Footprint(NamedTuple):
    hits: Index
    positive: Index
    right: Index
    maximum_stretch: Real
    summed_density: Real
    objects: Index


def fields(sheet: Sheet, width: int, height: int) -> Fields:
    """Derive area density and the ratio of principal scales from each triangle."""
    p = sheet.xyz[sheet.tri]
    a, b = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    double = np.linalg.norm(np.cross(a, b), axis=1)
    q = sheet.uv * (width, height)
    u, v = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
    signed = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    good = (double > 1e-12) & (np.abs(signed) > 1e-10)
    density = np.zeros_like(double)
    density[good] = np.sqrt(np.abs(signed[good]) / double[good])
    norm2 = (
        np.sum(u * u, 1) * np.sum(b * b, 1)
        + np.sum(v * v, 1) * np.sum(a * a, 1)
        - 2 * np.sum(u * v, 1) * np.sum(a * b, 1)
    )
    r = np.ones_like(double)
    r[good] = np.maximum(1, norm2[good] / (2 * double[good] * np.abs(signed[good])))
    stretch = np.where(good, r + np.sqrt(r * r - 1), 0.0)
    return Fields(double / 2, density, stretch, signed)


def charts(sheet: Sheet) -> Index:
    """Join matching indexed edges only when UVs agree at both ends."""
    parent = np.arange(len(sheet.tri), dtype=np.int64)

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = int(parent[i])
        return i

    found: dict[tuple[int, int], list[tuple[int, float, float, float, float]]] = {}
    for i, (tri, coords) in enumerate(
        zip(sheet.tri.tolist(), sheet.uv.tolist(), strict=True)
    ):
        for a, b in ((0, 1), (1, 2), (2, 0)):
            if tri[a] == tri[b]:
                continue
            if tri[a] > tri[b]:
                a, b = b, a
            x, y = coords[a]
            z, w = coords[b]
            records = found.setdefault((tri[a], tri[b]), [])
            for j, jx, jy, jz, jw in records:
                if max(abs(x - jx), abs(y - jy), abs(z - jz), abs(w - jw)) <= 1e-6:
                    parent[root(i)] = root(j)
                    break
            else:
                records.append((i, x, y, z, w))
    return np.unique([root(i) for i in range(len(parent))], return_inverse=True)[
        1
    ].reshape(-1)


def quantiles(data: Real, area: Real) -> list[float] | None:
    valid = (area > 0) & (data > 0)
    if not valid.any():
        return None
    order = np.argsort(data[valid])
    cumulative = np.cumsum(area[valid][order])
    chosen = np.searchsorted(cumulative, np.array([0.1, 0.5, 0.9]) * cumulative[-1])
    return [round(float(v), 4) for v in data[valid][order[chosen]]]


def describe(sheet: Sheet, values: Fields, groups: Index) -> Record:
    uv = sheet.uv
    valid = values.density > 0
    if not np.isfinite(uv).all() or not np.isfinite(sheet.xyz).all():
        raise ValueError(f"Nonfinite data in {sheet.name}")
    return dict(
        name=sheet.name,
        triangles=len(uv),
        indexed_charts=len(np.unique(groups)),
        min_uv=uv.min(axis=(0, 1)).round(6).tolist(),
        max_uv=uv.max(axis=(0, 1)).round(6).tolist(),
        outside=int(np.any((uv < -1e-6) | (uv > 1.000001), axis=(1, 2)).sum()),
        all_u_ge_1=int((uv[:, :, 0].min(axis=1) >= 1.0).sum()),
        negative=int((valid & (values.signed < 0)).sum()),
        collapsed_uv=int((np.abs(values.signed) <= 1e-10).sum()),
        collapsed_xyz=int((values.area <= 5e-13).sum()),
        excluded_area_cm2=round(float(values.area[~valid].sum()), 6),
        cm2=round(float(values.area.sum()), 5),
        px_per_cm=quantiles(values.density, values.area),
        anisotropy=quantiles(values.stretch, values.area),
    )


def spans(uv: Real, start: int, size: int) -> tuple[Index, Index, Index]:
    """Use half-open scanlines and pixel centers. Never wrap individual corners."""
    lo = np.ceil(uv[:, :, 1].min(1) - 0.5).astype(np.int64)
    hi = np.ceil(uv[:, :, 1].max(1) - 0.5).astype(np.int64)
    count = hi - lo
    if count.sum() > 4_000_000:
        raise ValueError("UV strip spans too many tiles for this grid")
    row = np.repeat(np.arange(len(uv)), count)
    y = np.arange(len(row)) + np.repeat(lo - count.cumsum() + count, count)
    q = uv[row]
    other = q[:, [1, 2, 0]]
    dy = other[:, :, 1] - q[:, :, 1]
    mask = (q[:, :, 1] > y[:, None] + 0.5) != (other[:, :, 1] > y[:, None] + 0.5)
    offset = (y[:, None] + 0.5 - q[:, :, 1]) / np.where(mask, dy, 1)
    xs = q[:, :, 0] + offset * (other[:, :, 0] - q[:, :, 0])
    left = np.ceil(np.where(mask, xs, np.inf).min(1) - 0.5).astype(np.int64)
    right = np.ceil(np.where(mask, xs, -np.inf).max(1) - 0.5).astype(np.int64)
    span = right - left
    if span.sum() > 12_000_000:
        raise ValueError("UV sampling budget exceeded. Reduce grid or inspect tiling")
    x = np.arange(int(span.sum())) + np.repeat(left - span.cumsum() + span, span)
    return np.repeat(row + start, span), x, np.repeat(y, span)


def covered_cells(
    uv: Real, stats: Fields, size: int, wrap: str
) -> Iterator[tuple[Index, Index, Index, Index]]:
    """Yield triangle ids, unwrapped pixel coordinates and sampled cell ids."""
    for begin in range(0, len(uv), 256):
        t, x, y = spans(uv[begin : begin + 256], begin, size)
        keep = stats.density[t] > 0
        if wrap == "tile":
            keep &= (x >= 0) & (x < size) & (y >= 0) & (y < size)
        t, x, y = t[keep], x[keep], y[keep]
        if not len(t):
            continue
        key = (y % size) * size + (x % size)
        yield t, x, y, key


def footprint(
    sheets: list[Sheet], fields_by_sheet: list[Fields], size: int, wrap: str
) -> Footprint:
    """Count center hits and resolve geometric side by barycentric interpolation."""
    length = size * size
    hits, positive, right, owners = (np.zeros(length, dtype=np.int64) for _ in range(4))
    distortion, density = (np.zeros(length, dtype=np.float64) for _ in range(2))
    for sheet, stats in zip(sheets, fields_by_sheet, strict=True):
        seen = np.zeros(length, dtype=np.bool_)
        uv = sheet.uv * size
        if not np.isfinite(uv).all() or np.abs(uv).max() > 1e8:
            raise ValueError(f"Unusable UV coordinate range in {sheet.name}")
        side = sheet.xyz[sheet.tri, 0]
        for t, x, y, key in covered_cells(uv, stats, size, wrap):
            a, b, c = (uv[t, i] for i in range(3))
            d, e = b - a, c - a
            px, py = x + 0.5 - a[:, 0], y + 0.5 - a[:, 1]
            det = d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]
            s = (px * e[:, 1] - py * e[:, 0]) / det
            r = (py * d[:, 0] - px * d[:, 1]) / det
            signed_x = (1 - s - r) * side[t, 0] + s * side[t, 1] + r * side[t, 2]
            np.add.at(hits, key, 1)
            np.add.at(positive, key, stats.signed[t] > 0)
            np.add.at(right, key, signed_x >= 0)
            np.add.at(density, key, stats.density[t])
            np.maximum.at(distortion, key, stats.stretch[t])
            seen[key] = True
        owners += seen
    return Footprint(
        *(
            a.reshape(size, size)
            for a in (hits, positive, right, distortion, density, owners)
        )
    )


def coverage(fp: Footprint) -> Record:
    h = fp.hits
    used = int((h > 0).sum())

    def pct(count: int) -> float | None:
        return round(count * 100 / used, 4) if used else None

    return dict(
        used=used,
        occupancy_pct=round(100 * used / h.size, 4),
        multiple_pct=pct(int((h > 1).sum())),
        opposite_winding_pct=pct(int(((fp.positive > 0) & (fp.positive < h)).sum())),
        both_sides_pct=pct(int(((fp.right > 0) & (fp.right < h)).sum())),
        different_objects_pct=pct(int((fp.objects > 1).sum())),
        max_hits=int(h.max()),
    )


def read_mesh(
    name: str, layer: str, cm_per_unit: float, state: str, slot: int | None
) -> Source:
    import bpy

    ob = bpy.context.scene.objects.get(name)
    if ob is None or ob.type != "MESH":
        raise ValueError(f"Expected named mesh in current scene: {name}")
    if state == "evaluated":
        ob = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = ob.data
    mesh.calc_loop_triangles()
    if layer not in mesh.uv_layers:
        raise ValueError(f"Missing {layer} on {name}: {list(mesh.uv_layers.keys())}")
    if slot is None and len(ob.material_slots) > 1:
        raise ValueError(
            f"Multiple materials on {name}. Specify --slot after checking its sampler"
        )
    index = 0 if slot is None else slot
    if index >= len(ob.material_slots) and (ob.material_slots or slot is not None):
        raise ValueError(f"No material slot {index} on {name}")
    material = ob.material_slots[index].material if ob.material_slots else None
    ids = np.array([t.material_index for t in mesh.loop_triangles], dtype=np.int64)
    select = np.ones(len(ids), dtype=np.bool_) if slot is None else ids == slot
    if not select.any():
        raise ValueError(f"No triangles on {name} for material index {slot}")
    xyz = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", xyz)
    world = np.array(ob.matrix_world, dtype=np.float64)
    points = (xyz.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]) * cm_per_unit
    indices = np.empty(len(mesh.loops), dtype=np.int32)
    coords = np.empty(len(mesh.loops) * 2, dtype=np.float32)
    loops = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", indices)
    mesh.uv_layers[layer].data.foreach_get("uv", coords)
    mesh.loop_triangles.foreach_get("loops", loops)
    selected = loops.reshape(-1, 3)[select]
    uv = coords.reshape(-1, 2)[selected].astype(np.float64)
    if not np.isfinite(uv).all() or not np.isfinite(points).all():
        raise ValueError(f"Invalid coordinates in {name}")
    sheet = Sheet(name, points, indices[selected].astype(np.int64), uv)
    polygons = np.empty(len(mesh.loop_triangles), dtype=np.int32)
    mesh.loop_triangles.foreach_get("polygon_index", polygons)
    return Source(
        sheet,
        material.name if material else None,
        np.flatnonzero(select),
        polygons[select].astype(np.int64),
    )


def trace_cell(
    source: Source, stats: Fields, groups: Index, size: int, wrap: str, target: int
) -> Iterator[Record]:
    """Trace a grid cell to mesh indices and world geometric normals."""
    sheet = source.sheet
    for t, x, y, key in covered_cells(sheet.uv * size, stats, size, wrap):
        for row in np.flatnonzero(key == target):
            i = t[row]
            a, b, c = sheet.xyz[sheet.tri[i]]
            normal = np.cross(b - a, c - a) / (2 * stats.area[i])
            yield dict(
                name=sheet.name,
                material=source.material,
                chart=int(groups[i]),
                triangle=int(source.triangle_ids[i]),
                polygon=int(source.polygons[i]),
                raw_uv=[(int(x[row]) + 0.5) / size, (int(y[row]) + 0.5) / size],
                geometric_normal_world=normal.round(6).tolist(),
            )


def main() -> None:
    import bpy

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mesh",
        required=True,
        nargs="+",
        help="Objects sharing a single texture and mapping",
    )
    parser.add_argument("--layer", required=True)
    parser.add_argument(
        "--slot", type=int, help="Use this zero-based material index on every object"
    )
    parser.add_argument(
        "--size", type=int, required=True, nargs=2, metavar=("WIDTH", "HEIGHT")
    )
    parser.add_argument("--grid", type=int, required=True)
    parser.add_argument(
        "--trace",
        type=int,
        nargs=2,
        metavar=("X", "Y"),
        help="Zero-based grid cell, origin at lower left",
    )
    parser.add_argument("--mm-per-unit", type=float, required=True)
    parser.add_argument("--state", choices=("source", "evaluated"), required=True)
    parser.add_argument("--sampling", choices=("tile", "repeat"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    if len(set(args.mesh)) != len(args.mesh) or not args.layer.strip():
        parser.error("Supply each object once and a non-empty UV layer")
    if args.slot is not None and args.slot < 0:
        parser.error("Slot must be non-negative")
    if not (
        math.isfinite(args.mm_per_unit)
        and args.mm_per_unit > 0
        and 16 <= args.grid <= 2048
        and min(args.size) > 0
    ):
        parser.error("Specify positive units and dimensions, grid 16..2048")
    if (
        args.out.suffix.lower() != ".json"
        or args.out.exists()
        or not args.out.parent.is_dir()
    ):
        parser.error(f"Expected unused .json path in an existing directory: {args.out}")
    if args.trace is not None and not all(0 <= i < args.grid for i in args.trace):
        parser.error(f"Trace cell {args.trace} must lie inside grid {args.grid}")
    sources = [
        read_mesh(name, args.layer, args.mm_per_unit / 10, args.state, args.slot)
        for name in args.mesh
    ]
    sheets = [source.sheet for source in sources]
    groups = [charts(s) for s in sheets]
    stats = [fields(s, *args.size) for s in sheets]
    sample = footprint(sheets, stats, args.grid, args.sampling)
    trace: list[Record] = []
    if args.trace is not None:
        x, y = args.trace
        trace = [
            hit
            for source, f, g in zip(sources, stats, groups, strict=True)
            for hit in trace_cell(
                source, f, g, args.grid, args.sampling, y * args.grid + x
            )
        ]
        if len(trace) != sample.hits[y, x]:
            raise ArithmeticError(f"Coverage and trace disagree at {args.trace}")
    report = dict(
        blender=bpy.app.version_string,
        scene=bpy.context.scene.name,
        frame=bpy.context.scene.frame_current,
        file=Path(bpy.data.filepath).name,
        layer=args.layer,
        slot=args.slot,
        state=args.state,
        texture_px=args.size,
        grid=args.grid,
        mm_per_unit=args.mm_per_unit,
        sampling=args.sampling,
        mapping="Raw UV, identity scale/offset. Side split at world X=0.",
        statistic="Area weighted p10,p50,p90 on nondegenerate triangles. Overlap percentages use covered cells.",
        objects=[
            dict(describe(source.sheet, f, g), material=source.material)
            for source, f, g in zip(sources, stats, groups, strict=True)
        ],
        trace_cell=args.trace,
        trace_hits=trace,
        coverage=coverage(sample),
    )
    payload = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    with args.out.open("x", encoding="utf8") as out:
        out.write(payload + "\n")
    print(payload)


if __name__ == "__main__":
    main()
