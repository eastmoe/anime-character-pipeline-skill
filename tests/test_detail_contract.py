"""Run with host Python and Pillow. Blender checks live in detail_fixture.py."""
from pathlib import Path
import sys
import tempfile
import unittest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from detail_contract import check_masks, due, legacy_match, read_unique, validate_plan, violations


def plan():
    def feature(key, x):
        return dict(id=key, object="Merged", faces=key, part="Accessory", criterion=1,
                    view="hero", box=[x-.05, .15, x+.05, .25], min_visible=.3, due="Gate2",
                    kind="formed", basis="flared outer edge", expect="irregular folded outline")
    return dict(views={"hero": dict(camera="角色", frame=1, tolerance=.05)},
                items=[feature("outer", .25), feature("inner", .4)],
                order=[dict(before="outer", after="inner", axis="x")])


def measurements():
    return [dict(id=key, object="Merged", face_count=40, primitive=None,
                 center=[x, .2], projected=45, visible=35) for key, x in (("outer", .25), ("inner", .4))]


class DetailContractTests(unittest.TestCase):
    def test_legacy_families(self):
        for token, name in [("Ear", "Pearl"), ("Ear", "A02 • Pearl"), ("Tail", "Hair • Tail arch"),
                            ("C01", "C010"), ("A01", "Hat.A01"), ("C.1", "C21")]:
            self.assertFalse(legacy_match(token, name))
        for token, name in [("C01", "C01_Coat"), ("A01", "A01 • Blossom"), ("Body", "body"),
                            ("飘带", "飘带.L"), ("C.1", "C.1-金属")]:
            self.assertTrue(legacy_match(token, name))

    def test_ambiguous_inputs(self):
        for data in (dict(id="outer"), dict(faces="outer"), dict(box=[0, 0, 0, 1]),
                     dict(material="another"), dict(criterion=0), dict(kind="unknown"),
                     dict(min_visible=0), dict(min_visible=True), dict(min_visible=float("nan"))):
            p = plan()
            p["items"][1].update(data)
            with self.assertRaises(ValueError):
                validate_plan(p, ["Accessory"], 1)
        with self.assertRaises(ValueError):
            validate_plan(plan(), ["Accessory", "Forgotten"], 1)
        with tempfile.TemporaryDirectory() as path:
            f = Path(path)/"x.json"
            f.write_text('{"a":1,"a":2}')
            with self.assertRaises(ValueError):
                read_unique(f)

    def test_coverage_and_schedule(self):
        p = plan()
        p["items"][1]["due"] = "Gate4"
        self.assertEqual(list(due(p, "Gate2")), ["outer"])
        for gate in ("Gate4", "Gate5", "Gate6"):
            self.assertEqual(len(due(p, gate)), 2)
            rows = measurements()
            for bad in (rows[:1], rows+[rows[0]], rows+[dict(id="foreign")]):
                with self.assertRaises(ValueError):
                    violations(p, gate, bad)

    def test_independent_defects(self):
        p = plan()
        rows = measurements()
        self.assertEqual(violations(p, "Gate6", rows), [])
        rows[0].update(visible=1, center=[.58, .6], primitive="ellipsoid")
        errors = violations(p, "Gate6", rows)
        for reason in ("ellipsoid", "visible", "Reversed", "outside reference"):
            self.assertIn(reason, str(errors))
        p["items"][0].update(kind="regular", shape="ellipsoid", mask_reason="translucent veil")
        rows[0].update(center=[.25, .2])
        self.assertEqual(violations(p, "Gate6", rows), [])
        rows[0].update(projected=0, visible=0)
        self.assertIn("visible", str(violations(p, "Gate6", rows)))

    def test_binary_masks(self):
        row = dict(resolution=[48, 32], bbox=[4, 4, 24, 24])
        with tempfile.TemporaryDirectory() as path:
            solo, scene = [Path(path)/name for name in ("solo.png", "scene.png")]
            im = Image.new("L", (48, 32))
            im.paste(255, (4, 4, 24, 24))
            im.save(solo)
            im.save(scene)
            check_masks([solo, scene], 1, row)
            im.paste(0, (14, 4, 24, 24))
            im.save(scene)
            check_masks([solo, scene], .5, row)
            with self.assertRaises(ValueError):
                check_masks([solo, scene], .51, row)
            with self.assertRaises(ValueError):
                check_masks([solo, scene], .5, dict(row, bbox=[20, 20, 40, 30]))
            with self.assertRaises(ValueError):
                check_masks([solo, solo], .5, row)
            im.putpixel((0, 0), 255)
            im.save(scene)
            with self.assertRaises(ValueError):
                check_masks([solo, scene], .5, row)
            for size, value in [((2, 2), 255), ((48, 32), 255), ((48, 32), 127)]:
                for f in (solo, scene):
                    Image.new("L", size, value).save(f)
                with self.assertRaises(ValueError):
                    check_masks([solo, scene], .5, row)


if __name__ == "__main__":
    unittest.main()
