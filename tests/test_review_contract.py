"""Exercise what is actually rejected by the host, including swapped annotations."""
from pathlib import Path
import sys
import unittest
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from detail_contract import INVENTORY, review_rows, template_matches
from motion_contract import analyze, scan_digest, validate_motion, SIGNATURE
from production_contract import validate_production, check_report
from review_packet import identity, register_return, verify_review, issues
from texture_contract import write, record


def scene():
    items = [dict(id=k, object=k, kind="formed", box=[0,0,1,1], view="face", expect="flared",
                  aspects={"edge":"taper"}, section="at tip", criterion=1) for k in ("band", "hem")]
    motion = dict(display_frame=1, action=[2,3], contacts=[
        dict(id="thumb", kind="grip", frames="display", source="band", group="thumb", target="hem",
             max_gap_mm=1, max_depth_mm=0, basis="pinch")], structural=[])
    return dict(items=items, views={"face":{"frame":1}}, evidence={"2":"motion"}, motion=motion)


def report(root):
    rows = [dict(frame=f, meshes={k:dict(faces=12, vertices=8, ordered_sha256="a"*64)
                             for k in ("band","hem")}, checked_pairs=1, geometry_sha256=str(f)*64,
                 overlaps=[], cross_checks=[], contacts=[]) for f in [1,2,3]]
    rows[0]["contacts"].append(dict(id="thumb", samples=3, intersections=0, gap_mm=.5, p95_mm=.7, depth_mm=0))
    return dict(audit_signature=SIGNATURE, inventory_sha256="f"*64, blend=record(root/"model.blend"),
                rows=rows, scene_range=[1,3], mm_per_unit=1000, errors=[], ok=True, review=None,
                baseline_pair_polygon_shifts=[])


class ReviewContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root/"model.blend").write_bytes(b"fixture")
        self.state = dict(inventory_sha256="f"*64)
        self.plan = scene()

    def test_offset(self):
        items = {i["id"]:i for i in self.plan["items"]}
        rows = {k: dict(item, status="pass", frame=1, section_result="raised", observation={
            "edge":f"[{k}] edge bends {k} outward"}) for k,item in items.items()}
        review_rows(items, {"reviews":rows}, self.plan["views"])
        for change in (dict(observation=rows["hem"]["observation"]), dict(frame=2),
                       dict(object="hem"), dict(view="other"), dict(aspects={}),
                       dict(observation={"edge":"[band] iris bright"}), dict(observation={}),
                       dict(section_result="pass")):
            bad = dict(rows, band=dict(rows["band"], **change))
            with self.assertRaises(ValueError):
                review_rows(items, {"reviews":bad}, self.plan["views"])
        with self.assertRaises(ValueError):
            review_rows(items, {"reviews":list(rows.values())}, self.plan["views"])

    def test_template(self):
        data = [dict(id=k,profile=[.1]*8) for k in ("hem","band")]
        self.assertEqual(template_matches(self.plan, "Gate6", data), {"hem":["band"]})
        data[1]["profile"][1] += .3
        self.assertEqual(template_matches(self.plan, "Gate6", data), {})

    def test_separation(self):
        data = dict(producer="one", reviewer="two", mode="subagent", source="review thread",
                    verdict="pass", issues=[])
        identity(data)
        for change in (dict(reviewer="ONE"), dict(source=""), dict(verdict="fail"),
                       dict(issues=["artifact obscured"]), dict(mode="self")):
            with self.assertRaises(ValueError):
                identity(dict(data, **change))

    def test_return_cannot_be_erased(self):
        root = self.root
        self.state.update(meta=dict(master_ref="model.blend"), criteria=[dict(text="grip")])
        (root/INVENTORY).parent.mkdir()
        write(root/INVENTORY, {})
        bad = dict(self.state, inventory=record(root/INVENTORY), reference=record(root/"model.blend"), gate="Gate6", role="peer", reviewer="review", producer="make",
                   mode="subagent", source="trace", verdict="fail",
                   issues=[dict(target="band", problem="open gap", kind="technical", retest="check thumb")])
        path = root/"reject.json"
        write(path, bad)
        register_return(root, self.state, "Gate6", path)
        from review_packet import TOPICS
        good = dict(bad, verdict="pass", issues=[], resolutions={}, reference=record(root/"model.blend"),
                    criteria=["grip"], inputs={}, findings={k:k+" inspected" for k in TOPICS["Gate6"]})
        with self.assertRaisesRegex(ValueError, "retest"):
            verify_review(root, self.state, good, "Gate6", "peer", {})
        key, = dict(issues(root, self.state, "Gate6", "peer"))
        good["resolutions"][key] = dict(status="pass", observed="thumb is flush")
        for finding in (None, dict(bad["issues"][0], target="skirt")):
            good["resolutions"][key]["finding"] = finding
            with self.assertRaisesRegex(ValueError, "original finding"):
                verify_review(root, self.state, good, "Gate6", "peer", {})
        good["resolutions"][key]["finding"] = bad["issues"][0]
        verify_review(root, self.state, good, "Gate6", "peer", {})
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Changed evidence"):
            verify_review(root, self.state, good, "Gate6", "peer", {})

    def test_failed_and_foreign_motion(self):
        path = self.root/"motion.json"
        def check(r):
            r["scan_sha256"] = scan_digest(r)
            write(path, r)
            check_report(self.root, self.state, self.plan, 2, path)
        validate_production(self.plan, 2)
        check(report(self.root))
        for change in (dict(ok=False), dict(errors=["penetration"]), dict(scene_range=[1,4]),
                       dict(inventory_sha256="other"), dict(audit_signature="old")):
            with self.assertRaises(ValueError):
                check(dict(report(self.root), **change))
        for name, data in (("image.png",b"not a report"), ("legacy.json",b'{"ok":true}')):
            file = self.root/name
            file.write_bytes(data)
            with self.assertRaises(ValueError):
                validate_motion(self.root, self.state, self.plan, file)
        check(report(self.root))
        (self.root/"model.blend").write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "Changed evidence"):
            validate_motion(self.root, self.state, self.plan, path)

    def test_coverage_and_gap(self):
        for change in (dict(contacts=[]), dict(frame=2), dict(checked_pairs=0), dict(meshes={})):
            data = report(self.root)
            data["rows"][0].update(change)
            with self.assertRaises(ValueError):
                analyze(self.plan, data)
        for change in (dict(gap_mm=23.5, p95_mm=30), dict(depth_mm=.1), dict(intersections=1)):
            data = report(self.root)
            data["rows"][0]["contacts"][0].update(change)
            self.assertTrue(analyze(self.plan, data)[0])
        data = report(self.root)
        data["rows"][2]["geometry_sha256"] = "2"*64
        self.assertTrue(analyze(self.plan, data)[0])

    def test_mesh_correspondence(self):
        for change in (dict(faces=3000), dict(vertices=22), dict(ordered_sha256="b"*64)):
            data = report(self.root)
            data["rows"][-1]["meshes"]["band"].update(change)
            with self.assertRaisesRegex(ValueError, "topology"):
                analyze(self.plan, data)

    def test_seam_scope_and_shift(self):
        data = report(self.root)
        hit = dict(objects=["band","hem"], faces=[[1,1]], depth_mm=.1, outside=0)
        data["rows"][0]["overlaps"] = [hit]
        self.assertTrue(analyze(self.plan, data)[0])
        self.plan["motion"]["structural"] = [dict(objects=hit["objects"], groups=["seam1","seam2"],
            max_pairs=1, max_depth_mm=.2, basis="stitched")]
        data["rows"][1]["overlaps"] = [hit]
        errors, changes = analyze(self.plan, data)
        self.assertFalse(errors)
        self.assertEqual(changes[0]["removed"], [[1,1]])
        data["baseline_pair_polygon_shifts"] = changes
        data["scan_sha256"] = scan_digest(data)
        path = self.root/"scan.json"
        write(path, data)
        with self.assertRaisesRegex(ValueError, "independent"):
            validate_motion(self.root, self.state, self.plan, path)
        proof = self.root/"proof.json"
        write(proof, dict(scan_sha256=data["scan_sha256"], reviewer="peer",
                          reviews=[dict(frame=3, objects=hit["objects"], status="pass",
                                        observation="stitch lifts from rim without tearing")]))
        data["review"] = record(proof)
        write(path, data)
        validate_motion(self.root, self.state, self.plan, path)
        proof.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Changed evidence"):
            validate_motion(self.root, self.state, self.plan, path)
        hit["depth_mm"] = .3
        self.assertTrue(analyze(self.plan, data)[0])
        hit.update(depth_mm=.1, outside=1)
        self.assertTrue(analyze(self.plan, data)[0])
