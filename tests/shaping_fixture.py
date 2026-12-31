"""Background Blender test. Use only with factory startup."""
from pathlib import Path
import json
import re
import sys

import bpy
import numpy as np

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base/"scripts"))
from shape_candidate import build
from anatomical_deform import deform

controls = (base/"references/09_shaping.md").read_text(encoding="utf8")
leg, cheek, panel, lock = [json.loads(s) for s in re.findall(r"```json\s*(.*?)\s*```", controls, re.S)]
obj = bpy.context.scene.objects["Cube"]
obj.name = "Body"
mesh = obj.data
for v in mesh.vertices:
    v.co.x = .09 + .04*v.co.x
    v.co.y *= .04
    v.co.z = .255 + .035*v.co.z
mesh.update()
group = obj.vertex_groups.new(name="Calf.L")
group.add([v.index for v in mesh.vertices if v.index != 0], 1., "REPLACE")
bone = obj.vertex_groups.new(name="Shin")
bone.add([v.index for v in mesh.vertices], .73, "REPLACE")
arm = bpy.data.objects.new("Rig", bpy.data.armatures.new("Rig"))
bpy.context.collection.objects.link(arm)
obj.modifiers.new("Rig", "ARMATURE").object = arm
basis = obj.shape_key_add(name="Basis")
key = obj.shape_key_add(name="Corrective")
key.data[3].co.z += .002
key.value = .42


def state():
    return (tuple(tuple(p.vertices) for p in mesh.polygons), tuple(tuple(e.vertices) for e in mesh.edges),
            tuple(tuple(loop.uv) for loop in mesh.uv_layers.active.data),
            tuple(tuple((g.group,g.weight) for g in v.groups) for v in mesh.vertices),
            key.value, obj.modifiers["Rig"].object)


def positions(layer):
    return np.array([v.co[:] for v in layer])


before = state()
old = positions(basis.data)
difference = positions(key.data) - old
metrics = build(leg)
assert metrics["max_displacement"] > 0
assert before == state()
after = positions(mesh.vertices)
assert not np.allclose(after, old)
np.testing.assert_array_equal(after[0], old[0])
np.testing.assert_array_equal(after, positions(basis.data))
np.testing.assert_allclose(positions(key.data) - after, difference, atol=1e-7)
try:
    deform(obj, "Calf.L", pins=[dict(center=after[3], radii=[.01]*3, delta=[1,0,0])])
except ValueError as exc:
    assert "stretch" in str(exc)
else:
    raise AssertionError("Excessive edge stretch accepted")
np.testing.assert_array_equal(after, positions(mesh.vertices))

obj.name = "Face"
group.name = "Cheek"
cheek["controls"]["pins"][0]["center"] = after[2].tolist()
result = build(cheek)
assert abs(result["holdout_px"][0]["turn"]-.02) < 1e-6
for spec in (panel, lock):
    metrics = build(spec)
    candidate = bpy.data.objects[spec["object"]]
    assert len(candidate.data.polygons) == metrics["quads"]
    assert all(len(p.vertices) == 4 and p.area > 0 for p in candidate.data.polygons)
    assert candidate.data.uv_layers.active
    assert bool(candidate.modifiers.get("Panel thickness")) == (spec is panel)
    bpy.context.view_layer.update()
    final = candidate.evaluated_get(bpy.context.evaluated_depsgraph_get())
    assert all(p.area > 0 for p in final.data.polygons)
    try:
        build(spec)
    except ValueError as exc:
        assert "already exists" in str(exc)
    else:
        raise AssertionError("Existing object not protected")

lock.update(object="Pinned", anchor=dict(object="Face", offset=.0005, max_distance=.005))
lock["controls"]["path"][0] = positions(mesh.vertices)[1].tolist()
lock["controls"]["path"] = [lock["controls"]["path"][0], [.06,-.05,.18], [.03,-.05,.07]]
build(lock)
print("PASS: shape keys, UVs, rig, masks, candidate surfaces and anchored lock")
