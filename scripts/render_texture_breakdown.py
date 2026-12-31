"""Render prepared NPR_STAGE switches in an isolated Blender process; assemble a PNG board with Pillow."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from texture_contract import STAGES, read, record, verify, write


def render(folder, report):
    import bpy
    from texture_graph import surface, used_materials

    scene = bpy.context.scene
    if (scene.name != report["scene"] or scene.render.engine != report["engine"]
            or not scene.camera or record(bpy.data.filepath) != report["blend"]):
        raise RuntimeError("Audit and render must use the same saved scene, engine and camera")
    mats = used_materials(scene)
    switches = set()
    transitions = set()
    for name in report["materials"]:
        controls = {s.node for s, _ in surface(mats[name].node_tree, scene)
                    if s.node.type == "VALUE" and s.node.label == "NPR_STAGE"}
        if not controls:
            raise ValueError(f"{name}: missing live NPR_STAGE Value")
        switches.update(controls)
        active = {s.node for s, _ in surface(mats[name].node_tree, scene)}
        for control in controls:
            for link in control.outputs[0].links:
                node = link.to_node
                if (node in active and node.type == "MATH" and node.operation == "GREATER_THAN"
                        and link.to_socket == node.inputs[0] and not node.inputs[1].is_linked
                        and not link.is_muted and link.is_valid):
                    transitions.add(node.inputs[1].default_value)
    notes = read(verify(report["manifest"])).get("unchanged", {})
    required = {i - 0.5 for i in range(2, 7) if i not in (4, 5) or not notes.get(str(i))}
    if not required <= transitions:
        raise ValueError(f"Missing active NPR_STAGE > threshold switches: {required - transitions}")
    if not switches or any(n.outputs[0].default_value != 7 for n in switches):
        raise ValueError("Save the production state at NPR_STAGE = 7")
    settings = scene.render
    settings.image_settings.file_format = "PNG"
    settings.image_settings.color_mode = "RGBA"
    settings.image_settings.color_depth = "8"
    settings.use_file_extension = True
    settings.use_sequencer = False
    post = settings.use_compositing
    stage = bpy.data.collections.get("NPR_Stage")
    if stage and stage.hide_render:
        raise ValueError("NPR_Stage must be enabled in the saved scene")
    if settings.engine == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.use_animated_seed = False
    for i in range(1, 8):
        for node in switches:
            node.outputs[0].default_value = i
        if stage:
            stage.hide_render = i < 7
        settings.use_compositing = post and i == 7
        settings.filepath = str(folder / f"{i:02}.png")
        bpy.context.view_layer.update()
        if any(n.outputs[0].default_value != i for n in switches):
            raise RuntimeError("NPR_STAGE overwritten by animation")
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError(f"Render failed at step {i}")


def assemble(folder, plan):
    from PIL import Image, ImageDraw, ImageFont

    frames, notes = [], plan.get("unchanged", {})
    width = 480
    for i, title in enumerate(STAGES, 1):
        path = folder / f"{i:02}.png"
        with Image.open(path) as im:
            if im.format != "PNG":
                raise ValueError(f"Not a PNG: {path}")
            frame = im.convert("RGBA")
        if i == 1:
            size = frame.size
            height = max(1, round(width * frame.height / frame.width))
            board = Image.new("RGB", (width * 4, (height + 50) * 2), "#171b24")
            draw = ImageDraw.Draw(board)
            font = ImageFont.load_default(size=19)
        if frame.size != size:
            raise ValueError("Render size changed")
        if i > 1 and previous.tobytes() == frame.tobytes():
            if i not in (4, 5, 7) or not str(notes.get(str(i), "")).strip():
                raise ValueError(f"No visible change at stage {i}")
        previous = frame
        x, y = ((i-1) % 4)*width, ((i-1)//4)*(height+50)
        small = frame.resize((width, height), Image.Resampling.LANCZOS)
        board.paste(small, (x, y), small)
        draw.text((x+16, y+height+11), f"{i:02}   {title}", fill="#efece5", font=font)
        frames.append(record(path))
    draw.text((3*width+18, height+80), "NPR  /  TEXTURE BREAKDOWN", fill="#a3d5e0", font=font)
    draw.text((3*width+18, height+118), plan["tier"], fill="#efece5", font=font)
    board.save(folder / "board.png")
    return frames


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blender", required=True)
    p.add_argument("--audit", type=Path, required=True)
    p.add_argument("--dir", type=Path, required=True)
    args = p.parse_args()
    report = read(args.audit)
    if (report.get("ok") is not True or report.get("gate") != "Gate5"
            or report.get("audit_signature") != "anime-character-pipeline/texture-v1"):
        raise ValueError("A passing Gate5 channel audit is required")
    blend = verify(report["blend"])
    plan = read(verify(report["manifest"]))
    for item in report["external"]:
        verify(item)
    folder = args.dir.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    subprocess.run([args.blender, "-b", "--factory-startup", "--disable-autoexec", str(blend),
                    "--python-exit-code", "1", "-P", str(Path(__file__).resolve()), "--",
                    "--worker", str(folder), str(args.audit.resolve())], check=True)
    frames = assemble(folder, plan)
    write(folder / "breakdown.json", {
        "audit_signature": "anime-character-pipeline/breakdown-v1", "ok": True,
        "audit": record(args.audit), "frames": frames, "board": record(folder / "board.png"),
        "stages": STAGES,
    })


if __name__ == "__main__":
    if "--worker" in sys.argv:
        directory, audit = sys.argv[sys.argv.index("--worker")+1:]
        render(Path(directory), read(audit))
    else:
        main()
