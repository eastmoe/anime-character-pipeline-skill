"""Import native Sculta OBJ geometry into a new metric Blender file."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from math import isclose, isfinite
from pathlib import Path
from typing import NamedTuple

import bpy

Point = tuple[float, float, float]


class Part(NamedTuple):
    name: str
    vertices: int
    sizes: Counter[int]
    low: Point
    high: Point


def summarize(name: str, points: list[Point], sizes: Counter[int]) -> Part:
    if not points or not sizes:
        raise ValueError(f"Empty OBJ part: {name!r}")
    x, y, z = zip(*points)
    return Part(name, len(points), sizes, (min(x), min(y), min(z)), (max(x), max(y), max(z)))


def read_parts(path: Path, scale: float) -> list[Part]:
    """Read the ordered geometry-only dialect emitted by Sculta."""
    parts: list[Part] = []
    points: list[Point] = []
    sizes: Counter[int] = Counter()
    name: str = path.stem
    offset: int = 0
    with path.open(encoding="utf-8-sig") as source:
        for number, line in enumerate(source, 1):
            fields: list[str] = line.split("#", 1)[0].split()
            if not fields:
                continue
            token, *values = fields
            if token == "o" and len(values) == 1:
                if points or sizes:
                    parts.append(summarize(name, points, sizes))
                    offset += len(points)
                name, points, sizes = values[0], [], Counter()
            elif token == "v" and len(values) == 3:
                x, y, z = (float(item) * scale for item in values)
                if not all(isfinite(v) for v in (x, y, z)):
                    raise ValueError(f"{path}:{number}: non-finite vertex")
                points.append((x, y, z))
            elif token == "f" and len(values) >= 3:
                face: list[int] = [int(item) for item in values]
                if len(set(face)) != len(face) or min(face) <= offset or max(face) > offset + len(points):
                    raise ValueError(f"{path}:{number}: invalid local face {face}")
                sizes[len(face)] += 1
            else:
                raise ValueError(f"{path}:{number}: expected Sculta OBJ records, got {fields[:4]}")
    parts.append(summarize(name, points, sizes))
    if len({p.name for p in parts}) != len(parts):
        raise ValueError(f"Duplicate names in {path}: {[p.name for p in parts]}")
    return parts


def inspect_object(obj: bpy.types.Object) -> Part:
    if obj.type != "MESH":
        raise TypeError(f"Unexpected object: {obj.name} ({obj.type})")
    points: list[Point] = []
    for vertex in obj.data.vertices:
        x, y, z = obj.matrix_world @ vertex.co
        points.append((x, y, z))
    sizes: Counter[int] = Counter(len(p.vertices) for p in obj.data.polygons)
    return summarize(obj.name, points, sizes)


def check_transfer(expected: Part, actual: Part) -> None:
    bounds_ok: bool = all(
        isclose(a, b, rel_tol=2e-6, abs_tol=1e-7)
        for a, b in zip(expected.low + expected.high, actual.low + actual.high, strict=True)
    )
    if expected.vertices != actual.vertices or expected.sizes != actual.sizes or not bounds_ok:
        raise ValueError(f"Transfer mismatch: expected {expected!r}, got {actual!r}")


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--obj", type=Path, required=True)
    parser.add_argument("--unit", choices=("mm", "cm", "m"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args: argparse.Namespace = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    src: Path = args.obj.resolve(strict=True)
    dst: Path = args.out.resolve()
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("Use a fresh background Blender process with --factory-startup and no input blend")
    if src.suffix.lower() != ".obj" or dst.suffix.lower() != ".blend":
        raise ValueError(f"Expected .obj input and .blend output: {src}, {dst}")
    if dst.exists():
        raise FileExistsError(dst)
    if not dst.parent.is_dir():
        raise NotADirectoryError(dst.parent)
    scale: float = {"mm": 0.001, "cm": 0.01, "m": 1.0}[args.unit]
    expected: list[Part] = read_parts(src, scale)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    result: set[str] = bpy.ops.wm.obj_import(
        filepath=str(src), forward_axis="Y", up_axis="Z", global_scale=scale,
        use_split_objects=True, use_split_groups=False, validate_meshes=True,
    )
    if "FINISHED" not in result or len(bpy.context.selected_objects) != len(expected):
        raise RuntimeError(f"OBJ import {result}: expected {[p.name for p in expected]}, got {list(bpy.data.objects.keys())}")
    applied: set[str] = bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    if "FINISHED" not in applied:
        raise RuntimeError(f"Failed to apply import transforms: {applied}")
    for part in expected:
        actual: Part = inspect_object(bpy.context.scene.objects[part.name])
        check_transfer(part, actual)
        print(json.dumps(dict(
            part=part.name, vertices=actual.vertices, faces_by_size=actual.sizes,
            low_m=actual.low, high_m=actual.high,
        ), ensure_ascii=True, allow_nan=False))
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(dst), check_existing=True):
        raise OSError(f"Could not save {dst}")


if __name__ == "__main__":
    main()
