"""Render a wrist-aligned diagnostic sheet and two true cuts of one evaluated hand."""
from __future__ import annotations

import argparse
import json
import sys
from math import isfinite
from pathlib import Path
from xml.sax.saxutils import escape

import bpy
import numpy as np
from numpy.typing import NDArray

Points = NDArray[np.float64]
Faces = NDArray[np.int32]


def unit(v: Points) -> Points:
    length: float = float(np.linalg.norm(v))
    if not isfinite(length) or length < 1e-8:
        raise ValueError(f"Invalid or collinear hand landmarks: {v}")
    return v / length


def axes(wrist: Points, middle: Points, index: Points, little: Points, hint: Points) -> Points:
    down: Points = unit(middle - wrist)
    normal: Points = unit(np.cross(little - index, down))
    alignment: float = float(normal @ unit(hint))
    if abs(alignment) < 0.25:
        raise ValueError(f"Palm hint nearly tangent to the hand: dot={alignment}")
    palm: Points = normal * np.sign(alignment)
    edge: Points = unit(np.cross(-down, palm))
    return np.stack((edge, down, palm))


def extract(name: str, groups: list[str], threshold: float, scale: float) -> tuple[Points, Faces]:
    source: bpy.types.Object = bpy.context.view_layer.objects[name]
    if source.type != "MESH" or not 0 < threshold <= 1 or not isfinite(scale) or scale <= 0:
        raise ValueError(f"Invalid mesh, threshold or unit: {name}, {threshold}, {scale}")
    obj: bpy.types.Object = source.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh: bpy.types.Mesh = obj.data
    ids: set[int] = {obj.vertex_groups[g].index for g in groups}
    present: set[int] = {g.group for v in mesh.vertices for g in v.groups if g.weight >= threshold}
    if not ids <= present:
        raise ValueError(f"No vertices above threshold for group indices {sorted(ids - present)}")
    keep: NDArray[np.bool_] = np.array([
        any(g.group in ids and g.weight >= threshold for g in v.groups) for v in mesh.vertices
    ])
    tri: Faces = np.empty((len(mesh.loop_triangles), 3), dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", tri.ravel())
    faces: Faces = tri[keep[tri].all(axis=1)]
    if not len(faces):
        raise ValueError(f"No complete triangles in {name} for {groups}")
    used, inverse = np.unique(faces.ravel(), return_inverse=True)
    pts: Points = np.array([tuple(obj.matrix_world @ mesh.vertices[int(i)].co) for i in used]) * scale
    if not np.isfinite(pts).all():
        raise ValueError(f"Non-finite evaluated coordinates on {name}")
    return pts, inverse.reshape(-1, 3).astype(np.int32)


def section(points: Points, faces: Faces, at: float) -> Points:
    tri: Points = points[faces]
    above: NDArray[np.bool_] = tri[:, :, 1] > at
    cross: NDArray[np.bool_] = above != np.roll(above, -1, axis=1)
    start: Points = tri[cross]
    delta: Points = np.roll(tri, -1, axis=1)[cross] - start
    if not len(start):
        raise ValueError(f"Empty section at {at} mm from wrist")
    hits: Points = start + delta * ((at - start[:, 1:2]) / delta[:, 1:2])
    return hits[:, [0, 2]].reshape(-1, 2, 2)


def section_svg(points: Points, faces: Faces, levels: list[float], span: float, name: str) -> str:
    cells: list[str] = []
    for row, level in enumerate(levels):
        paths: Points = section(points, faces, level)
        xy: Points = paths * [720 / span, -720 / span] + [320, 180 + row * 320]
        if np.any(np.max(np.abs(xy - [320, 180 + row * 320]), axis=(0, 1)) >= [315, 125]):
            raise ValueError(f"Check span or hand selection at {level} mm")
        d: str = " ".join(f"M{x:.3f},{y:.3f}L{u:.3f},{v:.3f}" for (x, y), (u, v) in xy)
        cells.append(f'<text x="22" y="{row*320+32}" fill="#b9ccdf" font-size="16">{escape(name)}  /  +{level:g} mm  /  palm up</text>'
                     f'<path d="M0,{180+row*320}h640M320,{row*320+50}v254" stroke="#385162"/>'
                     f'<path d="{d}" stroke="#74e9cc" stroke-width="2.5" fill="none" stroke-linecap="round"/>')
    return '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="640"><rect width="640" height="640" fill="#172533"/>' + "".join(cells) + '</svg>'


def sheet(points: Points, faces: Faces, index_side: float, span: float, output: Path) -> None:
    # A separate scene contains only the four diagnostic copies.
    scene: bpy.types.Scene = bpy.data.scenes.new("Hand review")
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = 1728
    scene.render.resolution_y = 576
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    shade: bpy.types.View3DShading = scene.display.shading
    shade.light = "STUDIO"
    shade.color_type = "SINGLE"
    shade.single_color = (0.63, 0.69, 0.76)
    shade.show_object_outline = False
    shade.show_cavity = True
    shade.cavity_type = "WORLD"
    cam: bpy.types.Camera = bpy.data.cameras.new("Wrist frame")
    cam.type = "ORTHO"
    cam.ortho_scale = 3.
    camera: bpy.types.Object = bpy.data.objects.new("Review", cam)
    camera.location = (0., 0., 4.)
    scene.collection.objects.link(camera)
    scene.camera = camera
    for i, angle in enumerate((0., -40.*index_side, 90.*index_side, 180.)):
        a: float = float(np.deg2rad(angle))
        c, s = np.cos(a), np.sin(a)
        xyz: Points = points @ np.array([[c, 0., s], [0., -1., 0.], [-s, 0., c]]) / span
        visible: Points = xyz[xyz[:, 1] <= 0.12]
        if not len(visible) or np.max(np.abs(visible[:, 0])) >= .375 or visible[:, 1].min() <= -.88:
            raise ValueError(f"Hand clipped at {angle} deg. Check landmarks, groups and span {span} mm")
        placed: Points = xyz + [.75 * (i - 1.5), .38, 0.]
        mesh: bpy.types.Mesh = bpy.data.meshes.new(f"Hand {i}")
        mesh.from_pydata(placed.tolist(), [], faces.tolist())
        mesh.update()
        mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), dtype=bool))
        scene.collection.objects.link(bpy.data.objects.new(mesh.name, mesh))
    scene.render.filepath = str(output)
    if bpy.ops.render.render(scene=scene.name, write_still=True) != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"Failed to render {output}")


def main(args: list[str]) -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mesh", required=True)
    parser.add_argument("--groups", nargs="+", required=True)
    for flag in ("wrist-mm", "middle-mm", "index-mm", "little-mm", "palm-hint"):
        parser.add_argument("--" + flag, nargs=3, type=float, required=True)
    for value in ("mm-per-unit", "span-mm", "threshold"):
        parser.add_argument("--" + value, type=float, required=True)
    parser.add_argument("--cuts-mm", nargs=2, type=float, required=True)
    parser.add_argument("--out", type=Path, required=True)
    opt: argparse.Namespace = parser.parse_args(args)
    dest: Path = opt.out.resolve()
    if not bpy.app.background or not bpy.data.filepath or dest.exists() or not dest.parent.is_dir():
        raise ValueError(f"Use a saved blend, background Blender and a new output folder: {dest}")
    if not isfinite(opt.span_mm) or not 0 < opt.cuts_mm[0] < opt.cuts_mm[1] < opt.span_mm:
        raise ValueError(f"Invalid section levels or frame size: {opt.cuts_mm}, {opt.span_mm}")
    wrist, middle, index, little, hint = (np.asarray(v, dtype=float) for v in (
        opt.wrist_mm, opt.middle_mm, opt.index_mm, opt.little_mm, opt.palm_hint))
    basis: Points = axes(wrist, middle, index, little, hint)
    points, faces = extract(opt.mesh, opt.groups, opt.threshold, opt.mm_per_unit)
    local: Points = (points - wrist) @ basis.T
    svg: str = section_svg(local, faces, opt.cuts_mm, opt.span_mm, opt.mesh)
    side: float = float(np.sign((index - little) @ basis[0]))
    record: str = json.dumps({"blend": Path(bpy.data.filepath).name, "frame": bpy.context.scene.frame_current,
        "inputs": args, "basis": basis.tolist(), "triangles": len(faces), "vertices": len(points),
        "views": ["palm", "palm oblique from little-finger side", "thumb edge", "back"],
        "scope": "Viewport evaluated triangles with all vertices selected. No contact or rig verdict."},
        ensure_ascii=False, indent=2, allow_nan=False)
    dest.mkdir()
    sheet(local, faces, side, opt.span_mm, dest / "hand.png")
    (dest / "sections.svg").write_text(svg, encoding="utf8")
    (dest / "view.json").write_text(record, encoding="utf8")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
