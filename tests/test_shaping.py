"""Pure NumPy shape regressions plus executable control examples."""
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
from anatomical_deform import offset, solve_landmark
from detail_contract import validate_plan
from garment_surface import panel
from hair_lock import lock
from part_roles import external_model_sources, role
from shaping import section_errors
from texture_evidence import review_warnings


def examples(page):
    source = next((ROOT/"references").glob(page+"*")).read_text(encoding="utf8")
    return [json.loads(s) for s in re.findall(r"```json\s*(.*?)\s*```", source, re.S)]


class ShapeTests(unittest.TestCase):
    def test_panel_boundaries_and_fold(self):
        args = examples("09")[2]["controls"]
        data = panel(**args)
        p = data["vertices"].reshape(41, 31, 3)
        args["folds"] = []
        q = panel(**args)["vertices"].reshape(p.shape)
        np.testing.assert_allclose(p[[0,-1]], q[[0,-1]])
        np.testing.assert_allclose(p[:,[0,-1]], q[:,[0,-1]])
        self.assertGreater(np.max(np.abs(p-q)), .002)
        self.assertEqual(data["faces"].shape, (1200,4))
        self.assertGreater(data["thickness"][0,0], data["thickness"][-1,0])
        args["left"][0][1] += .01
        with self.assertRaisesRegex(ValueError, "endpoints"):
            panel(**args)

    def test_lock_and_target_corrections(self):
        args = examples("09")[3]["controls"]
        data = lock(**args)
        p = data["vertices"].reshape(45,9,3)
        span = np.linalg.norm(p[:,0]-p[:,-1], axis=1)
        np.testing.assert_allclose(span, data["sections"]["width"])
        self.assertLess(span[-1], span[0])
        errors = section_errors(data["sections"], [dict(row=0, control="width", target=.018, tolerance=.001)])
        self.assertAlmostEqual(errors[0]["correction"], .006)
        with self.assertRaises(ValueError):
            lock(**dict(args, across=[0,0,0]))
        with self.assertRaises(ValueError):
            lock(**dict(args, profile=[[0,1,0,0],[1,0,0,20]]))

    def test_asymmetric_extrema_and_mask(self):
        points = np.array([[.08,0,.22],[.1,0,.22],[.1,0,.29],[.08,0,.1],[.05,0,.22]])
        delta = offset(points, [1,1,1,1,0], examples("09")[0]["controls"]["sections"])
        self.assertLess(delta[0,0], 0)
        self.assertGreater(delta[2,0], 0)
        np.testing.assert_array_equal(delta[[1,3,4]], 0)

    def test_holdout_is_not_fit(self):
        views = examples("09")[1]["controls"]["pins"][0]["views"]
        shift, residual = solve_landmark(views)
        np.testing.assert_allclose(shift, [-.0005,.0003,0])
        self.assertAlmostEqual(residual["turn"], .02)
        views[-1]["delta"][0] += 100
        np.testing.assert_array_equal(solve_landmark(views)[0], shift)
        with self.assertRaises(ValueError):
            solve_landmark(views[1:])

    def test_inventory_and_holdout(self):
        plan, = examples("08")
        validate_plan(plan, ["Pin"], 1)
        plan["views"]["turn"]["camera"] = "Showcase"
        with self.assertRaisesRegex(ValueError, "repeated camera"):
            validate_plan(plan, ["Pin"], 1)

    def test_semantic_roles(self):
        from types import SimpleNamespace
        for name, expected in [("Hair_Fringe.005", "bangs"), ("Hair_Petal", "accessory"),
                               ("CrownPollen", "accessory"), ("发夹", "accessory"),
                               ("Hair_Back", "hair_back"), ("Clock", "other"), ("C02", "other")]:
            obj = SimpleNamespace(name=name, users_collection=[SimpleNamespace(name="Hair")])
            self.assertEqual(role(obj), expected)
            self.assertEqual(role(obj, {name:"ribbon"}), "ribbon")

    def test_warning_disposition_and_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root/"src").mkdir()
            (root/"src/test.py").write_text('# prior version\npath="../elsewhere/character.blend"')
            self.assertEqual(len(external_model_sources(root)), 1)
            args = (root, "notes.json", dict(commercial_warnings=["flat"]), dict(status="PASS", warnings=[]))
            (root/"notes.json").write_text("{}")
            with self.assertRaises(ValueError):
                review_warnings(*args)
            pic = Image.new("RGB", (6,6))
            pic.putpixel((1,1), (1,2,3))
            pic.save(root/"facets.png")
            note = dict(source="anatomy", message="flat", status="by_design",
                        basis="cut stone faces", image="facets.png")
            (root/"notes.json").write_text(json.dumps(dict(warnings=[note])))
            self.assertEqual(len(review_warnings(*args)), 1)


if __name__ == "__main__":
    unittest.main()
