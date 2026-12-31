"""Blender integration tests. Run in factory-startup background Blender only."""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_details import measure
from detail_contract import violations, validate_plan

scene = bpy.context.scene
scene.render.resolution_x = scene.render.resolution_y = 256
scene.render.resolution_percentage = 100
cam = scene.camera
cam.location, cam.rotation_euler = (0, 0, 10), (0, 0, 0)
cam.data.type = "ORTHO"
cam.data.ortho_scale = 8
cube = scene.objects["Cube"]
cube.name = "金属扣"
cube.scale = (.5, .5, .5)
cube.location.x = -2
cube.rotation_euler.z = .32
bpy.ops.mesh.primitive_uv_sphere_add(radius=.5, location=(2, 0, 0))
bead = bpy.context.object
bead.name = "Pearl"
bpy.ops.mesh.primitive_cylinder_add(radius=.4, depth=.6)
rod = bpy.context.object
rod.name = "Stem"
bpy.context.view_layer.update()


def feature(obj, k, x, shape):
    return dict(id=k, object=obj.name, part="crown", kind="regular", shape=shape,
                view="hero", criterion=1, expect="unit contour", basis="geometric ornament",
                due="Gate2", min_visible=.4, box=[x-.08, .4, x+.08, .6])


a, b, c = feature(cube, "clip", .25, "box"), feature(bead, "orb", .75, "ellipsoid"), feature(rod, "rod", .5, "cylinder")
plan = dict(items=[a, b, c], views={"hero":dict(camera=cam.name, frame=1, tolerance=.07)},
            order=[dict(before="clip", after="orb", axis="x")])


def check(*expected, gate="Gate6"):
    bpy.context.view_layer.update()
    validate_plan(plan, ["crown"], 1)
    rows = measure(scene, plan, gate)
    errors = violations(plan, gate, rows)
    if expected:
        for reason in expected:
            assert reason in str(errors), (reason, errors, rows)
    else:
        assert not errors, (errors, rows)
    return rows


check()
cam.data.type = "PERSP"
check()
cam.data.type = "ORTHO"
cube.location.x, bead.location.x = 2, -2
check("Reversed", "outside reference")
cube.location.x, bead.location.x = -2, 2
for item in (a, b, c):
    item["kind"] = "formed"
    del item["shape"]
check("primitive box", "primitive ellipsoid", "primitive cylinder", gate="Gate2")
for item in (a, b, c):
    item["kind"] = "regular"

# A real user-shaped surface must pass even when it started as a sphere.
bead.data.vertices[7].co.x += .22
bead.data.update()
b["kind"] = "formed"
check()
cube.hide_render = True
check("Missing or hidden")
cube.hide_render = False
b["object"] = "Ear"
check("Missing or hidden")
b["object"] = bead.name
bpy.ops.mesh.primitive_cube_add(size=1.4, location=(2, 0, 2))
block = bpy.context.object
check("visible 0/")
block.location.x = 2.65
rows = check()
assert 0 < rows[1]["visible"] < rows[1]["projected"]
block.hide_render = True
check()
# Nested collection hiding, and a second visible path.
parent = bpy.data.collections.new("Parent")
scene.collection.children.link(parent)
sub = bpy.data.collections.new("Child")
parent.children.link(sub)
sub.objects.link(cube)
parent.hide_render = True
check()
for col in list(cube.users_collection):
    if col != sub:
        col.objects.unlink(cube)
check("Missing or hidden")
parent.hide_render = False
check()

# Separate real material and boolean FACE selectors on one merged object.
plan.update(order=[], items=[a])
cube.data.materials.clear()
for name in ("Gold", "Silver"):
    cube.data.materials.append(bpy.data.materials.new(name))
for face in cube.data.polygons:
    face.material_index = int(face.normal.z > .9)
a["material"] = "Silver"
a["shape"] = "flat"
check()
a["material"] = "Missing"
check("Empty region")
a["material"] = "Silver"
attr = cube.data.attributes.new("侧边", "BOOLEAN", "FACE")
for f in cube.data.polygons:
    attr.data[f.index].value = f.normal.z < .1
d = {**a, "id":"edge", "view":"second", "faces":"侧边"}
del d["material"], d["shape"]
plan["items"].append(d)
plan["views"]["second"] = dict(plan["views"]["hero"])
check(gate="Gate4")
for f in cube.data.polygons:
    attr.data[f.index].value = True
check("Overlapping geometry", gate="Gate4")
for f in cube.data.polygons:
    attr.data[f.index].value = f.normal.z > .9
check("Repeated evaluated region", gate="Gate4")
print("PASS: cameras, curved and regular forms, reversed order, visibility, hidden collections and face regions")
