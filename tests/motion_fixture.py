"""Run in a factory-startup background Blender. All geometry is synthetic."""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from contact_audit import scan_frame
from motion_contract import analyze


pad = bpy.context.scene.objects["Cube"]
pad.name = "Hand"
pad.scale = (.5, .5, .5)
bpy.ops.mesh.primitive_cube_add(size=2)
target = bpy.context.object
target.name = "Prop"


def patch(obj, name, sign):
    group = obj.vertex_groups.new(name=name)
    group.add([v.index for v in obj.data.vertices if sign*v.co.x > 0], 1., "REPLACE")


patch(pad, "Thumb", 1)
patch(target, "Near", -1)
patch(target, "Far", 1)
contact = dict(id="pad", source="Hand", group="Thumb", target="Prop", target_group="Near",
               kind="grip", frames="all", basis="Thumb on the near side", max_depth_mm=0, max_gap_mm=1.)
plan = dict(items=[dict(object="Prop")], motion=dict(display_frame=1, action=[2, 3],
            contacts=[contact], structural=[]))


def scan(offset):
    target.location.x = 1.5+offset
    return scan_frame(plan, 1, 1000.)


first = scan(.0007)
r, = first["contacts"]
assert r["samples"] == 4 and abs(r["gap_mm"]-.7) < .001 and r["depth_mm"] == 0
rows = [first, scan_frame(plan, 2, 1000.)]
target.location.y += .01
rows.append(scan_frame(plan, 3, 1000.))
report = dict(rows=rows, scene_range=[1, 3], mm_per_unit=1000.)
assert analyze(plan, report) == ([], [])
contact["target_group"] = "Far"
rows[0] = scan(.0007)
assert rows[0]["contacts"][0]["gap_mm"] > 2000 and analyze(plan, report)[0]
contact["target_group"] = "Near"
rows[0] = scan(-.002)
r, = rows[0]["contacts"]
assert abs(r["depth_mm"]-2) < .001 and rows[0]["overlaps"] and analyze(plan, report)[0]
# A fully enclosed patch has no intersecting triangles. Depth still catches it.
rows[0] = scan(-1.5)
assert not rows[0]["overlaps"] and rows[0]["contacts"][0]["depth_mm"] > 480
assert analyze(plan, report)[0]
# A native curve may also appear as its own evaluated mesh. Do not double count it.
bpy.ops.curve.primitive_bezier_curve_add(location=(5, 0, 0))
bpy.context.object.data.bevel_depth = .02
assert len(scan(.0007)["meshes"]) == 3
collection = bpy.data.collections.new("Instanced")
collection.objects.link(target)
bpy.ops.object.empty_add()
empty = bpy.context.object
empty.instance_type = "COLLECTION"
empty.instance_collection = collection
try:
    scan(.0007)
except ValueError as exc:
    assert "Realize geometry instance" in str(exc)
else:
    raise AssertionError("Unrealized geometry was ignored")
print("PASS: local pad, wrong target face, display overlap and enclosed penetration")
