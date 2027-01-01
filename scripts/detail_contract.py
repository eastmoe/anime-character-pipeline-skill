"""Frozen reference features and independent validation of Blender measurements."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from part_roles import validate_roles
from texture_contract import digest, record, verify

STAGES = ("Gate2", "Gate4", "Gate5", "Gate6")
SIGNATURE = "anime-character-pipeline/details-v2"
INVENTORY = "00_Acceptance/part_inventory.json"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def nonempty(value):
    return isinstance(value, str) and value.strip() == value and bool(value)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def read_unique(path):
    def unique(pairs):
        obj = {}
        for key, val in pairs:
            require(key not in obj, f"Duplicate key: {key}")
            obj[key] = val
        return obj
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def local(root, name):
    require(nonempty(name), "Missing evidence path")
    file = (root / name).resolve(strict=True)
    require(file.is_relative_to(root) and file.is_file(), f"Outside project or missing: {name}")
    return file


def legacy_match(token, name):
    # Legacy part family, never an arbitrary substring or internal word.
    return bool(re.match(re.escape(token) + r"(?=$|[\s._:/•-])", name, re.I))


def index(rows):
    require(isinstance(rows, list), "Expected a list of features")
    out = {}
    for row in rows:
        key = row["id"]
        require(nonempty(key) and key not in out, f"Missing or duplicate feature: {key}")
        out[key] = row
    return out


def observations(item):
    """Expand only measurements. Inventory counts and geometry bindings stay unique."""
    yield item
    for row in item.get("observations", []):
        entry = {k: v for k, v in item.items() if k not in ("mask_reason", "observations")}
        entry.update(row, id=item["id"]+"#"+row["view"], feature=item["id"])
        yield entry


def validate_observations(item, views):
    require("#" not in item["id"] and "feature" not in item, "Reserved observation ID")
    extra = item.get("observations", [])
    require(isinstance(extra, list), "Expected observation list")
    for row in extra:
        require(row.keys() <= {"view", "box", "min_visible", "expect", "mask_reason", "aspects"}
                and all(k in row for k in ("view", "box", "min_visible", "expect")),
                "Specify view, box, min_visible and expect per observation")
    used = set()
    for obs in observations(item):
        key, name = obs["id"], obs["view"]
        require(name in views and nonempty(obs["expect"]), f"{key}: unknown view or empty observation")
        spec = views[name]
        camera = (spec["camera"], spec["frame"])
        require(camera not in used, f"{key}: repeated camera and frame")
        used.add(camera)
        box = obs["box"]
        require(isinstance(box, list) and len(box) == 4 and all(map(number, box))
                and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1,
                f"{key}: expected normalized reference box [left, top, right, bottom]")
        limit = obs["min_visible"]
        require(number(limit) and 0 < limit <= 1, f"{key}: invalid minimum visible fraction")
        if "mask_reason" in obs:
            require(nonempty(obs["mask_reason"]), f"{key}: explain render mask requirement")
    require(views[item["view"]].get("use", "fit") == "fit", "Primary view must be fit")


def validate_plan(plan, parts, criterion_count):
    views = plan["views"]
    require(isinstance(views, dict) and views, "Missing reference views")
    for name, view in views.items():
        require(nonempty(name) and nonempty(view["camera"]) and type(view["frame"]) is int,
                f"Invalid camera/frame: {name}")
        require("#" not in name and view.get("use", "fit") in ("fit", "holdout"),
                f"{name}: invalid view name or use")
        tolerance = view.get("tolerance")
        require((number(tolerance) and 0 <= tolerance < 1 and "unregistered" not in view)
                or ("tolerance" not in view and nonempty(view.get("unregistered"))),
                f"{name}: set normalized center tolerance or explain unregistered projection")
    items = index(plan["items"])
    require(items and {i["part"] for i in items.values()} == set(parts),
            "Every locked part must have reference features and vice versa")
    validate_roles(plan, {item["object"] for item in items.values()})
    used = set()
    for key, item in items.items():
        require(all(nonempty(item[k]) for k in ("part", "object", "expect", "basis")),
                f"{key}: specify exact binding, expected appearance and design basis")
        require(item["kind"] in ("formed", "regular", "surface") and item["view"] in views,
                f"{key}: bad kind/view")
        if "shape" in item:
            require(item["kind"] == "regular" and item["shape"] in ("box", "ellipsoid", "cylinder", "flat"),
                    f"{key}: invalid regular shape")
        require(item["due"] in ("Gate2", "Gate4"), f"{key}: invalid geometry deadline")
        require(type(item["criterion"]) is int and 1 <= item["criterion"] <= criterion_count,
                f"{key}: unknown final criterion")
        validate_observations(item, views)
        selectors = [k for k in ("material", "faces") if k in item]
        require(len(selectors) <= 1 and all(nonempty(item[k]) for k in selectors),
                f"{key}: ambiguous face selector")
        binding = (item["object"], item.get("material"), item.get("faces"))
        require(binding not in used, f"{key}: repeated binding, split instances into face regions")
        used.add(binding)
    measured = due(plan, "Gate6")
    for name, spec in views.items():
        if spec.get("use") == "holdout":
            require(any(obs["view"] == name for obs in measured.values()), f"{name}: unused holdout")
            require(all((v["camera"], v["frame"]) != (spec["camera"], spec["frame"])
                        for v in views.values() if v.get("use", "fit") == "fit"),
                    f"{name}: holdout duplicates fitting view")
    require(isinstance(plan["order"], list), "Specify order relationships or []")
    for link in plan["order"]:
        a, b = link["before"], link["after"]
        axis = link["axis"]
        require(a != b and axis in ("x", "y") and measured[a]["view"] == measured[b]["view"],
                f"Invalid reference order: {link}")
        j = 0 if axis == "x" else 1
        require(sum(measured[a]["box"][j::2]) < sum(measured[b]["box"][j::2]),
                f"Order contradicts reference boxes: {link}")
    return items


def due(plan, gate):
    items = index(plan["items"])
    if gate in ("Gate5", "Gate6"):
        return index([obs for item in items.values() for obs in observations(item)])
    return {k: v for k, v in items.items() if gate != "Gate2" or v["due"] == "Gate2"}


def violations(plan, gate, rows):
    """Recompute verdicts at ingestion, including the direction of asymmetric runs."""
    items = due(plan, gate)
    data = index(rows)
    require(items.keys() == data.keys(), f"{gate}: measured IDs differ from frozen features")
    errors = []
    for key, item in items.items():
        row = data[key]
        if row.get("error"):
            errors.append(f"{key}: {row['error']}")
            continue
        require(row["object"] == item["object"] and type(row["face_count"]) is int
                and row["face_count"] > 0, f"{key}: wrong or empty binding")
        if item["kind"] == "formed" and row["primitive"] is not None:
            errors.append(f"{key}: unresolved primitive {row['primitive']}")
        if "shape" in item and row["primitive"] != item["shape"]:
            errors.append(f"{key}: expected {item['shape']}, found {row['primitive']}")
        if gate in ("Gate5", "Gate6"):
            if "feature" in item or item.get("observations"):
                spec = plan["views"][item["view"]]
                require((row["view"], row["frame"], row["use"]) ==
                        (item["view"], spec["frame"], spec.get("use", "fit")),
                        f"{key}: unexpected observation view")
            center = row["center"]
            require(len(center) == 2 and all(number(v) and 0 <= v <= 1 for v in center),
                    f"{key}: invalid projection")
            view = plan["views"][item["view"]]
            if "tolerance" in view:
                expected = [sum(item["box"][j::2])/2 for j in range(2)]
                if max(abs(x-y) for x, y in zip(center, expected)) > view["tolerance"]:
                    errors.append(f"{key}: projected center outside reference tolerance")
            total, seen = row["projected"], row["visible"]
            require(type(total) is int and type(seen) is int and 0 <= seen <= total,
                    f"{key}: invalid visibility")
            if not total or ("mask_reason" not in item and seen / total < item["min_visible"]):
                errors.append(f"{key}: visible {seen}/{total}, need {item['min_visible']}, "
                              f"inspect {row.get('blockers', [])[:3]}")
    if gate in ("Gate5", "Gate6"):
        for link in plan.get("order", []):
            a, b = link["before"], link["after"]
            if data[a].get("error") or data[b].get("error"):
                continue
            axis = 0 if link["axis"] == "x" else 1
            if data[a]["center"][axis] >= data[b]["center"][axis]:
                errors.append(f"Reversed or collapsed order: {a}, {b}")
    return errors


def image_info(path, mask=False):
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        require(im.width > 1 and im.height > 1, f"Empty image: {path}")
        if mask:
            require(im.mode in ("1", "L"), f"Expected grayscale mask: {path}")
            binary = im.convert("L")
            require(not any(binary.histogram()[1:255]), f"Expected binary ID mask: {path}")
            return binary
        rgba = im.convert("RGBA")
        require(rgba.getchannel("A").getbbox() and any(lo != hi for lo, hi in rgba.getextrema()),
                f"Blank image: {path}")
        import hashlib
        return hashlib.sha256(rgba.tobytes()).digest()


def check_masks(paths, minimum, measurement):
    from PIL import ImageChops
    require(paths[0] != paths[1], "Supply separate isolated and visible masks")
    solo, scene = [image_info(p, True) for p in paths]
    require(solo.size == scene.size == tuple(measurement["resolution"]),
            "Mask resolution differs from audit view")
    require(not ImageChops.subtract(scene, solo).getbbox(),
            "Visible mask must be a subset of isolated mask")
    bounds = solo.getbbox()
    require(bounds and solo.histogram()[0], "Empty or solid mask")
    l, t, r, b = measurement["bbox"]
    require(bounds[0] >= l-1 and bounds[1] >= t-1 and bounds[2] <= r+1 and bounds[3] <= b+1,
            "Mask outside projected region")
    total = solo.histogram()[255]
    require(total and scene.histogram()[255] / total >= minimum, "Insufficient mask visibility")


def load_lock(root, state):
    lock = local(root, INVENTORY)
    require(digest(lock) == state.get("inventory_sha256"), "Missing/changed lock, run lock-parts")
    frozen = read_unique(lock)
    require(frozen["required_parts"] == state["required_parts"], "Different part inventory")
    ref = local(root, state["meta"]["master_ref"])
    require(digest(ref) == frozen["reference_sha256"], "Reference changed since lock")
    require(digest(local(root, frozen["plan"]["face"]["reference"])) == frozen.get("face_sha256"),
            "Face reference changed since lock")
    validate_plan(frozen["plan"], frozen["required_parts"], len(state["criteria"]))
    from production_contract import validate_production
    validate_production(frozen["plan"], len(state["criteria"]))
    return frozen["plan"]


def review_roles(item, gate):
    roles = ["clay", "angle"] if gate in ("Gate2", "Gate4", "Gate6") else []
    if gate in ("Gate5", "Gate6"):
        roles.append("beauty")
        if "mask_reason" in item:
            roles.extend(["solo_mask", "scene_mask"])
    return roles


def template_matches(plan, gate, rows):
    """Only prompt inspection. Symmetry and repeated design motifs are legitimate."""
    from itertools import combinations
    data = index(rows)
    items = due(plan, gate)
    profiles = {}
    for key, item in items.items():
        if item["kind"] == "formed" and "feature" not in item:
            profile = data[key].get("profile")
            require(isinstance(profile, list) and len(profile) == 8 and all(map(number, profile)),
                    f"{key}: missing evaluated shape measurements")
            profiles[key] = profile
    matches = {}
    for a, b in combinations(sorted(profiles), 2):
        if max(abs(x-y) for x, y in zip(profiles[a], profiles[b])) <= .025:
            matches.setdefault(b, []).append(a)
    return matches


def specific(value):
    return nonempty(value) and value.casefold() not in {"pass", "ok", "通过", "合格", "一致", "无", "符合"}


def review_rows(items, notes, views):
    reviews = notes["reviews"]
    require(isinstance(reviews, dict) and items.keys() == reviews.keys(),
            "Expected keyed review per feature, never positional notes")
    seen = set()
    for key, row in reviews.items():
        item = items[key]
        require(row["status"] == "pass", f"{key}: unverified feature")
        require(all(row[k] == item[k] for k in ("object", "expect", "view", "box", "aspects"))
                and row["frame"] == views[item["view"]]["frame"], f"{key}: review binding changed")
        require(row.get("mask_reason") == item.get("mask_reason"), f"{key}: wrong mask requirement")
        obs = row["observation"]
        require(isinstance(obs, dict) and obs.keys() == item["aspects"].keys(), f"{key}: missing aspect")
        for aspect, note in obs.items():
            tag = f"[{key}]"
            require(nonempty(note) and note.startswith(tag) and aspect in note[len(tag):],
                    f"{key}: observation must identify {tag} and {aspect}")
            text = "".join(note[len(tag):].replace(aspect, "", 1).casefold().split()).strip(".,，。:：-")
            require(specific(text) and text not in seen and note[len(tag):].strip() != item["aspects"][aspect],
                    f"{key}: generic or duplicated observation")
            seen.add(text)
        if item["kind"] == "formed":
            require(row["section"] == item["section"] and specific(row["section_result"]),
                    f"{key}: inspect the specified cross section")
    return reviews


def check_criterion(root, state, criterion, path):
    plan = load_lock(root, state)
    items = due(plan, "Gate6")
    file = local(root, path)
    if str(criterion) in plan["evidence"]:
        from production_contract import check_report
        check_report(root, state, plan, criterion, file)
        return
    notes = read_unique(file)
    require(notes.get("gate") == "Gate6" and notes.get("inventory_sha256") == state["inventory_sha256"],
            "Criterion must cite the Gate6 detail review for this inventory")
    reviews = review_rows(items, notes, plan["views"])
    from review_packet import verify_review
    verify_review(root, state, notes, "Gate6", "art")
    for key, item in items.items():
        if item["criterion"] == criterion:
            for role in review_roles(item, "Gate6"):
                local(root, reviews[key][role])


def validate_detail(root, state, args, plan):
    gate = args.gate
    items = due(plan, gate)
    if not items:
        return []
    require(args.details and args.review, f"{gate} requires --details and --review")
    probe, review = local(root, args.details), local(root, args.review)
    data, notes = read_unique(probe), read_unique(review)
    require(data["audit_signature"] == SIGNATURE and data["gate"] == gate
            and data["inventory_sha256"] == state["inventory_sha256"], "Wrong gate or stale inventory")
    blend = verify(data["blend"])
    require(blend.is_relative_to(root) and blend.suffix.lower() == ".blend", "Invalid detail blend")
    if gate != "Gate2":
        require(data["blend"] == read_unique(local(root, args.texture))["blend"],
                "Detail and texture audits must use the same blend")
    errors = violations(plan, gate, data["rows"])
    require(not errors and data["ok"] is True, f"Detail audit failed: {errors}")
    require(notes["probe_sha256"] == digest(probe) and notes["gate"] == gate
            and notes["inventory_sha256"] == state["inventory_sha256"], "Review belongs to another probe")
    reviews = review_rows(items, notes, plan["views"])
    matches = template_matches(plan, gate, data["rows"])
    evidence = {probe, review, blend}
    images = {image_info(local(root, state["meta"]["master_ref"]))}
    measured = index(data["rows"])
    for key, item in items.items():
        row = reviews[key]
        require((measured[key]["view"], measured[key]["frame"], measured[key]["use"]) ==
                (item["view"], plan["views"][item["view"]]["frame"],
                 plan["views"][item["view"]].get("use", "fit")), f"{key}: wrong probe view")
        if key in matches:
            compare = row.get("compare", {})
            require(set(compare) == set(matches[key]) and all(specific(v) for v in compare.values()),
                    f"{key}: compare similar templates {matches[key]}")
        paths = {}
        for role in review_roles(item, gate):
            file = paths[role] = local(root, row[role])
            if not role.endswith("_mask"):
                fingerprint = image_info(file)
                require(fingerprint not in images, f"{key}: reused reference or detail image")
                images.add(fingerprint)
            evidence.add(file)
        if "solo_mask" in paths:
            check_masks([paths["solo_mask"], paths["scene_mask"]], item["min_visible"], measured[key])
    from review_packet import verify_review
    evidence.update(verify_review(root, state, notes, gate, "art"))
    if gate == "Gate6":
        from production_contract import final_files
        evidence.update(final_files(root, state, plan, args, blend))
        for i in {item["criterion"] for item in items.values()}:
            require(local(root, state["criteria"][i-1]["evidence"]) == review,
                    f"Criterion {i} must cite this detail review")
        evidence.update(local(root, c["evidence"]) for c in state["criteria"])
    state.setdefault("detail_approvals", {})[gate] = [record(p) for p in sorted(evidence)]
    return [f"details={args.details}", f"review={args.review}"]
