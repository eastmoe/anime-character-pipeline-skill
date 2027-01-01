"""Run with factory-startup Blender, -- <temporary directory>. Synthetic wiring tests only."""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_texture_channels import audit
from audit_anatomy_aesthetics import inspect_commercial_game_gaps
from texture_contract import LAYOUT, requirements, write

root = Path(sys.argv[-1])
scene = bpy.context.scene
scene.frame_end = 3
scene.render.engine = "CYCLES"
scene.cycles.samples = 2
scene.cycles.use_denoising = False
scene.render.resolution_x = 160
scene.render.resolution_y = 120
scene.render.resolution_percentage = 100
obj = bpy.data.objects["Cube"]
obj.name = "C01_Coat"
mat = bpy.data.materials.new("TestCoat")
obj.data.materials.clear()
obj.data.materials.append(mat)
mat.use_nodes = True
tree = mat.node_tree
tree.nodes.clear()
add = tree.nodes.new
link = tree.links.new
out = add("ShaderNodeOutputMaterial")
em = add("ShaderNodeEmission")
link(em.outputs[0], out.inputs[0])
stage = add("ShaderNodeValue")
stage.label = "NPR_STAGE"
stage.outputs[0].default_value = 7
em.inputs["Strength"].default_value = 1.0
spec = {"kind": "garment", "features": ["weave", "cutout", "multicolor"]}
plan = {"tier": "Tier-Micro", "runtime": "Cycles", "materials": {mat.name: spec},
        "absent": {k: "synthetic garment fixture" for k in ("face", "eye", "hair")}}
tex, ports = {}, {}
prev = None
for role in sorted(LAYOUT):
    name, mask = LAYOUT[role].split(".")
    if name not in tex:
        img = bpy.data.images.new(name, width=4, height=4, alpha=True)
        img.colorspace_settings.name = "sRGB" if mask == "RGB" else "Non-Color"
        img.alpha_mode = "CHANNEL_PACKED"
        img.pixels[:] = [.25, .4, .5, .6, .75, .8, .95, 1.] * 8
        img.filepath_raw = str(root / (name + ".png"))
        img.file_format = "PNG"
        img.save()
        img.pack()
        n = add("ShaderNodeTexImage")
        n.name = name
        n.image = img
        sep = add("ShaderNodeSeparateColor")
        link(n.outputs[0], sep.inputs[0])
        tex[name] = (n, sep)
    n, sep = tex[name]
    for i, c in enumerate(mask if len(mask) == 2 else [mask]):
        reroute = add("NodeReroute")
        reroute.label = "TX." + role + ((".x", ".y")[i] if len(mask) == 2 else "")
        ports[reroute.label] = reroute
        src = n.outputs[0] if c == "RGB" else n.outputs[1] if c == "A" else sep.outputs["RGB".index(c)]
        link(src, reroute.inputs[0])
        mix = add("ShaderNodeMixRGB")
        mix.inputs[0].default_value = .1
        if prev:
            link(prev, mix.inputs[1])
        link(reroute.outputs[0], mix.inputs[2])
        prev = mix.outputs[0]
# Real instance boundary between the texture graph and output.
group = bpy.data.node_groups.new("Passthrough", "ShaderNodeTree")
for direction in ("INPUT", "OUTPUT"):
    group.interface.new_socket(name="Color", in_out=direction, socket_type="NodeSocketColor")
gi = group.nodes.new("NodeGroupInput")
go = group.nodes.new("NodeGroupOutput")
group.links.new(gi.outputs[0], go.inputs[0])
inst = add("ShaderNodeGroup")
inst.node_tree = group
link(prev, inst.inputs[0])
current = inst.outputs[0]
for k in range(2, 8):
    switch = add("ShaderNodeMath")
    switch.operation = "GREATER_THAN"
    switch.inputs[1].default_value = k - .5
    link(stage.outputs[0], switch.inputs[0])
    layer = add("ShaderNodeMixRGB")
    link(switch.outputs[0], layer.inputs[0])
    link(current, layer.inputs[1])
    layer.inputs[2].default_value = (k/8, k/8, .2, 1.)
    current = layer.outputs[0]
link(current, em.inputs[0])
# Separate moving production evidence from the fixed showcase pose.
obj.keyframe_insert(data_path="location", frame=2)
obj.location.z += .01
obj.keyframe_insert(data_path="location", frame=3)
scene.frame_set(1)
bpy.ops.mesh.primitive_cube_add(size=.1, location=(.97, 1.051, .97))
bpy.context.object.name = "Other"
bpy.context.object.data.materials.append(mat)
bpy.ops.wm.save_as_mainfile(filepath=str(root / "fixture.blend"))
write(root / "plan.json", plan)


def check(reason=None):
    result = audit(scene, plan, plan["tier"], "Gate5")
    assert result["ok"] == (reason is None), result["violations"]
    if reason:
        assert reason in str(result["violations"]), result["violations"]


check()
approved = audit(scene, plan, plan["tier"], "Gate5")
em.inputs["Strength"].default_value = .8
changed = audit(scene, plan, plan["tier"], "Gate6")
assert changed["materials"] == approved["materials"] and changed["graphs"] != approved["graphs"]
em.inputs["Strength"].default_value = 1
for kind in ("face", "eye", "hair"):
    spec.update(kind=kind, features=["lip", "frown"] if kind == "face" else [])
    plan["absent"] = {k: "unit test" for k in ("face", "eye", "garment", "hair") if k != kind}
    check()
spec.update(kind="garment", features=["weave", "cutout", "multicolor"])
plan["absent"] = {k: "unit test" for k in ("face", "eye", "hair")}
mix.inputs[0].default_value = 1.0
check("expected one active")
mix.inputs[0].default_value = .1
check()
link(tex["M"][1].outputs[0], ports["TX.rough"].inputs[0])
check("M.R != M.G")
link(tex["M"][1].outputs[1], ports["TX.rough"].inputs[0])
tex["N"][0].image.colorspace_settings.name = "sRGB"
check("wrong color space")
tex["N"][0].image.colorspace_settings.name = "Non-Color"
original = tex["ID"][0].image
flat = original.copy()
flat.pixels[:] = [0.0, 0.0, 0.0, 1.0] * 16
flat.filepath_raw = str(root / "empty.png")
flat.save()
flat.pack()
tex["ID"][0].image = flat
check("constant channel")
tex["ID"][0].image = original
tex["M"][0].mute = True
check("TX.rough")
tex["M"][0].mute = False
check()
link(ports["TX.base"].outputs[0], em.inputs[0])
add("ShaderNodeNormalMap")
check("TX.normal")
assert inspect_commercial_game_gaps([obj])["single_d_map_garments_missing_normal_or_p_data"]
assert not inspect_commercial_game_gaps([obj], False)["single_d_map_garments_missing_normal_or_p_data"]
ramp = add("ShaderNodeValToRGB")
link(ports["TX.base"].outputs[0], ramp.inputs[0])
link(ramp.outputs[0], em.inputs[0])
plan["tier"] = "Tier-Cel"
spec.update(features=[], equivalent={"ramp": "ColorRamp"})
check()
spec["tier"] = "Tier-Micro"
check("unsupported material fields")
del spec["tier"]
spec["equivalent"]["ramp"] = "oops"
check("unsupported or inactive")
spec["equivalent"]["ramp"] = "ColorRamp"
plan["tier"] = "Tier-Micro"
check("unsupported or inactive")
plan["tier"] = "Tier-Cel"
coll = bpy.data.collections.new("extra")
scene.collection.children.link(coll)
other = obj.copy()
other.data = obj.data.copy()
other.data.materials[0] = bpy.data.materials.new("Unclassified")
coll.objects.link(other)
other.hide_viewport = True
bpy.context.view_layer.update()
check("unclassified live material")
coll.hide_render = True
check()
print("PASS: synthetic channel graph and Cel/Micro separation")
