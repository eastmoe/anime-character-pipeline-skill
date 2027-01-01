"""Run with external Python (Pillow + NumPy): python tests/test_texture_pipeline.py <blender.exe>."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

BASE = Path(__file__).resolve().parents[1]
S = BASE / "scripts"


def exercise(root, blender):
    def run(*cmd, fail=None):
        result = subprocess.run(cmd, cwd=root, capture_output=True, encoding="utf-8", errors="replace",
                                env=dict(os.environ, PYTHONUTF8="1", CUDA_VISIBLE_DEVICES="-1"))
        output = result.stdout + result.stderr
        if (result.returncode == 0) != (fail is None) or (fail and fail not in output):
            raise AssertionError(output[-2500:])

    def site(*args, **kwargs):
        run(sys.executable, S / "update_progress_site.py", *args, **kwargs)

    def packet(gate, *args, draft=None):
        file = root/(gate+("-review.json" if draft else "-peer.json"))
        run(sys.executable, S/"review_packet.py", "--gate", gate, "--producer", "creator",
            "--out", file, *args, *(["--draft", draft] if draft else []))
        data = json.loads(file.read_text(encoding="utf-8"))
        data.update(verdict="pass", reviewer="art" if draft else "technical", source="synthetic-test")
        if draft:
            data["reviews"]["coat"].update(status="pass", observation={"corners":"[coat] corners remain sharp"})
        else:
            data["findings"] = {k:k+" synthetic check" for k in data["findings"]}
        file.write_text(json.dumps(data), encoding="utf8")

    def log(gate, *args, **kwargs):
        extra = (["--details", gate+"-probe.json", "--review", gate+"-review.json"]
                 if gate in ("Gate2", "Gate4", "Gate5", "Gate6") else [])
        if gate in ("Gate0", "Gate1.5", "Gate6") and (root/(gate+"-peer.json")).exists():
            extra += ["--peer",gate+"-peer.json"]
        site("log", "--gate", gate, "--gate-status", "done", "--title", "test", *extra, *args, **kwargs)

    def grade(*args, **kwargs):
        run(sys.executable, S / "check_render_grades.py", "--strict", *args, **kwargs)

    def audit(script, *args, **kwargs):
        run(blender, "-b", "--factory-startup", "--disable-autoexec", "fixture.blend",
            "--python-exit-code", "1", "-P", S / script, "--", "--strict", *args, **kwargs)

    def picture(name, seed, size=(16, 16)):
        img = Image.new("RGB", size, "white")
        img.putpixel((1, 1), (seed, 0, 0))
        img.save(root / name)

    picture("master.png", 1)
    spec = dict(id="coat", part="C01", object="C01_Coat", criterion=1, box=[0, 0, 1, 1],
                expect="Square test block", basis="Fixture is a cube", kind="regular",
                view="hero", due="Gate2", min_visible=.25)
    details = dict(items=[spec], views={"hero":dict(camera="Camera", frame=1, tolerance=.08)}, order=[])
    spec.update(aspects={"corners":"sharp square corners"})
    details.update(evidence={"2":"motion"}, motion=dict(display_frame=1, action=[2,3], contacts=[],
                   structural=[], no_contacts_reason="isolated test cubes"))
    details.update(covered_nails="Synthetic non-human fixture", roles={"C01_Coat":"garment"},
                   face=dict(reference="face.png", eyes=[.1,.2,.9,.55], skin=[.1,.65,.25,.78],
                             blush=[.3,.65,.4,.78], eyeliner=[.2,.3,.4,.5]))
    for i, name in enumerate(("face", "preview", "final", "wide")):
        img = Image.new("RGB", (128,128), (245-i,210,190))
        draw = ImageDraw.Draw(img)
        for x in ((24,104) if name=="wide" else (34,94)):
            draw.ellipse((x-8,40,x+8,60), fill=(55,34,52))
        img.save(root/(name+".png"))
    for i, label in enumerate(("wire", "hand", "ankle")):
        picture(label+".png", 71+i)
    (root/"details.json").write_text(json.dumps(details))
    site("init", "--title", "Test", "--proportion", "test", "--shader-tier", "Tier-Micro (test)",
         "--target-runtime", "Cycles", "--criteria", "test", "motion", "--master-ref", "master.png")
    log("Gate0", fail="BLOCKED")
    site("lock-parts", "--parts", "C01", "--details", "details.json")
    log("Gate0", fail="requires --peer")
    packet("Gate0")
    peer = root/"Gate0-peer.json"
    rejection = json.loads(peer.read_bytes())
    rejection.update(verdict="fail", issues=[dict(kind="technical", target="contact plan",
                      problem="check that the cubes do not touch", retest="confirm their separation")])
    (root/"returned.json").write_text(json.dumps(rejection))
    site("return-review", "--gate", "Gate0", "--review", "returned.json")
    log("Gate0", fail="stale retest")
    peer.rename(root/"superseded.json")
    packet("Gate0")
    repeat = json.loads(peer.read_bytes())
    resolution, = repeat["resolutions"].values()
    assert resolution["finding"] == rejection["issues"][0] and resolution["status"] == "pending"
    resolution.update(status="pass", observed="two isolated cubes, no planned contact")
    peer.write_text(json.dumps(repeat))
    log("Gate0")
    log("Gate1", fail="requires --anatomy")
    log("Gate1.5", fail="Gate1 must be done")
    run(blender, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
        "-P", BASE / "tests/texture_fixture.py", "--", root)
    for gate in ("Gate1", "Gate1.5"):
        audit("audit_anatomy_aesthetics.py", "--gate", gate, "--require-parts", "C01",
              "--allow-no-nails", "--min-cycles-samples", "2", "--out", gate+"-anat.json")
    log("Gate1", "--anatomy", "Gate1-anat.json")
    log("Gate1.5", "--anatomy", "Gate1-anat.json", fail="stale anatomy")
    log("Gate1.5", "--anatomy", "Gate1.5-anat.json", fail="requires --face")

    def face(gate, name, **kwargs):
        run(sys.executable, S/"check_face_likeness.py", "--gate", gate, "--blend", "fixture.blend",
            "--render-crop", name+".png", "--out-board", gate+"-board.png", "--out-json",
            gate+"-face.json", **kwargs)

    run(sys.executable, S/"check_face_likeness.py", "--ref-crop", "face.png",
        "--render-crop", "preview.png", "--out-board", "incomplete.png", "--strict", fail="UNTESTED")
    face("Gate1.5", "wide", fail="eyes_iou")
    face("Gate1.5", "preview")
    portrait = ["--anatomy", "Gate1.5-anat.json", "--face", "Gate1.5-face.json",
                "--summary", "Eye centers align on the original crop"]
    log("Gate1.5", *portrait, fail="Attach --wire")
    packet("Gate1.5", "--anatomy", "Gate1.5-anat.json", "--face", "Gate1.5-face.json",
           "--wire", "wire.png", "--hand", "hand.png", "--ankle", "ankle.png")
    log("Gate1.5", *portrait, "--wire", "wire.png", "--hand", "hand.png", "--ankle", "ankle.png")
    for gate in ("Gate3", "Gate4", "Gate5", "Gate6"):
        audit("audit_texture_channels.py", "--gate", gate, "--manifest", "plan.json", "--out", gate+".json")
    for gate in ("Gate2", "Gate4", "Gate5", "Gate6"):
        review = root / (gate+"-draft.json")
        run(blender, "-b", "--factory-startup", "--disable-autoexec", "fixture.blend",
            "--python-exit-code", "1", "-P", S/"audit_details.py", "--", "--gate", gate,
            "--out", gate+"-probe.json", "--draft", review)
        draft = json.loads(review.read_text(encoding="utf-8"))
        item = draft["reviews"]["coat"]
        for i, role in enumerate(("clay", "angle", "beauty")):
            if role in item:
                item[role] = gate+"-"+role+".png"
                picture(item[role], i+10*int(gate[-1]))
        review.write_text(json.dumps(draft))
        extra = []
        if "resolution" in item:
            picture(gate+"-full.png", 200, tuple(item["resolution"]))
            extra = ["--full", "hero="+gate+"-full.png", "--support", "wide.png"]
        packet(gate, *extra, draft=review)
    log("Gate3", "--texture", "Gate3.json", fail="Gate2 must be done")
    log("Gate2")
    log("Gate3", fail="Missing --texture")
    log("Gate3", "--texture", "Gate4.json", fail="incomplete channel audit")
    plan = root / "plan.json"
    saved = plan.read_bytes()
    plan.write_bytes(saved + b" ")
    log("Gate3", "--texture", "Gate3.json", fail="Changed evidence")
    plan.write_bytes(saved)
    log("Gate3", "--texture", "Gate3.json")
    log("Gate4", "--texture", "Gate4.json")
    run(sys.executable, S / "render_texture_breakdown.py", "--blender", blender,
        "--audit", "Gate5.json", "--dir", "layers")
    # Test-only grade inputs from the fixture. Production grades are separate single-variable renders.
    for src, dst in zip(("02", "04", "07"), ("A", "B", "C")):
        shutil.copyfile(root / f"layers/{src}.png", root / f"{dst}.png")
    grade("--grades", "A.png", "B.png", "C.png", "--min-step", "15", "--out", "grades.json")
    grade("--parity", "C.png", "layers/07.png", "--out", "parity.json")
    with Image.open(root / "C.png") as img:
        img.putalpha(0)
        img.save(root / "bad.png")
    grade("--parity", "C.png", "bad.png", fail="parity_max_diff")
    shutil.copyfile(root / "C.png", root / "unrelated.png")
    grade("--parity", "C.png", "unrelated.png", "--out", "unrelated.json")
    args = ["--texture", "Gate5.json", "--breakdown", "layers/breakdown.json", "--grades", "grades.json"]
    log("Gate5", *args, "--parity", "unrelated.json", fail="final driven")
    log("Gate5", *args, "--parity", "parity.json")
    audit("audit_anatomy_aesthetics.py", "--commercial-audit", "--allow-no-nails",
          "--min-cycles-samples", "2", "--out", "anat.json")
    audit("audit_physics_readiness.py", "--out", "phys.json")
    final = ["--texture", "Gate6.json", "--anatomy", "anat.json", "--physics", "phys.json"]
    tex = root / "Gate6.json"
    approved = tex.read_bytes()
    for key in ("graphs", "materials"):
        snapshot = json.loads(approved)
        if key == "graphs":
            snapshot[key]["TestCoat"] = "changed"
        else:
            snapshot[key]["TestCoat"]["base"][0]["pixels_sha256"] = "changed"
        tex.write_text(json.dumps(snapshot))
        log("Gate6", *final, fail="changed since Gate5")
    tex.write_bytes(approved)
    log("Gate6", *final, fail="Unverified acceptance")
    site("check-item", "--index", "1", "--status", "pass", "--evidence", "phys.json", fail="must cite")
    site("check-item", "--index", "1", "--status", "pass", "--evidence", "Gate5-review.json", fail="must cite")
    image = root / "layers/01.png"
    before = image.read_bytes()
    image.write_bytes(before + b"changed")
    log("Gate6", *final, fail="Changed evidence")
    image.write_bytes(before)
    site("check-item", "--index", "1", "--status", "pass", "--evidence", "Gate6-review.json")
    run(blender, "-b", "--factory-startup", "--disable-autoexec", "fixture.blend",
        "--python-exit-code", "1", "-P", S/"scan_bvh_motion.py", "--", "--production", "--out", "motion.json")
    final.extend(["--motion", "motion.json"])
    for invalid in ("master.png", "phys.json"):
        site("check-item", "--index", "2", "--status", "pass", "--evidence", invalid, fail="BLOCKED")
    site("check-item", "--index", "2", "--status", "pass", "--evidence", "motion.json")
    log("Gate6", *final, fail="requires --face")
    final.extend(["--face", "Gate6-face.json", "--summary", "Final eye spacing matches in costume"])
    face("Gate6", "preview")
    log("Gate6", *final, fail="Re-render")
    face("Gate6", "final")
    packet("Gate6", *final[:-2], "--details", "Gate6-probe.json")
    peer = root/"Gate6-peer.json"
    approved_peer = peer.read_bytes()
    same = json.loads(approved_peer)
    same["reviewer"] = "art"
    peer.write_text(json.dumps(same))
    log("Gate6", *final, fail="separate art and technical")
    peer.write_bytes(approved_peer)
    review = root/"Gate6-review.json"
    clean = review.read_bytes()
    for changes, reason in [
        ({"bbox":[1,1,3,3]}, "wrong full-view measurement"),
        ({"status": "pending"}, "unverified feature"),
        ({"observation": {"corners":"[coat] corners ok"}}, "generic or duplicated"),
        ({"clay": "Gate6-angle.png"}, "reused reference or detail image"),
        ({"beauty": "master.png"}, "reused reference or detail image"),
    ]:
        draft = json.loads(clean)
        draft["reviews"]["coat"].update(changes)
        review.write_text(json.dumps(draft))
        log("Gate6", *final, fail=reason)
    review.write_bytes(clean)
    for name in ("master.png", "face.png", "hand.png", "preview.png", "final.png", "Gate5-beauty.png", "00_Acceptance/part_inventory.json",
                 "Gate3.json", "Gate4.json", "Gate6-full.png", "wide.png", "Gate6-probe.json", "Gate1.5-peer.json", "motion.json", "fixture.blend"):
        file = root/name
        original = file.read_bytes()
        file.write_bytes(original + b" ")
        log("Gate6", *final, fail="BLOCKED")
        file.write_bytes(original)
    log("Gate6", *final)
    site("build")
    review.write_bytes(clean+b" ")
    site("build", fail="stale evidence")
    review.write_bytes(clean)
    log("Gate6", *final, fail="Unverified acceptance")
    site("check-item", "--index", "1", "--status", "pass", "--evidence", "Gate6-review.json")
    log("Gate6", *final)
    log("Gate4", "--texture", "Gate4.json")
    state = json.loads((root / "00_Acceptance/project_state.json").read_text(encoding="utf-8"))
    assert [g["status"] for g in state["gates"][-2:]] == ["pending", "pending"]
    site("lock-parts", "--parts", "C01", "--details", "details.json", fail="requires --reason")
    site("lock-parts", "--parts", "C01", "--details", "details.json", "--reason", "recheck")
    state = json.loads((root / "00_Acceptance/project_state.json").read_text(encoding="utf-8"))
    assert not state["portrait_approvals"]
    assert not state["detail_approvals"] and not state["texture_approvals"]
    assert all(g["status"] == "pending" for g in state["gates"][1:])
    print("PASS: texture contracts, activity, rendering, grades, evidence and rollback")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        exercise(Path(directory), sys.argv[1])
