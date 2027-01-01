"""Gate 6 motion evidence. Pure Python, shared by Blender and the progress site."""
from __future__ import annotations

import hashlib
import json
import re
from itertools import combinations

from detail_contract import index, local, nonempty, number, read_unique, require
from texture_contract import verify

SIGNATURE = "anime-character-pipeline/motion-v1"


def count(x):
    return type(x) is int and x >= 0


def distance(x):
    return number(x) and x >= 0


def validate_plan(plan):
    try:
        m = plan["motion"]
        require(m.keys() <= {"display_frame", "action", "contacts", "structural", "no_contacts_reason"},
                "Unexpected motion option. Exclusions are diagnostic only")
        show = m["display_frame"]
        a, b = m["action"]
        require(isinstance(m["action"], list) and all(type(f) is int and -1048574 <= f <= 1048574
                for f in (show, a, b)) and a < b and not a <= show <= b,
                "Need a separate display frame and a multi-frame action")
        contacts = index(m["contacts"])
        require(("no_contacts_reason" not in m if contacts else nonempty(m.get("no_contacts_reason"))),
                "Specify local contacts or explain no_contacts_reason")
        bindings = set()
        for name, c in contacts.items():
            require(c.keys() <= {"id", "source", "group", "target", "target_group", "basis",
                                 "min_gap_mm", "max_gap_mm", "max_p95_mm", "max_depth_mm", "frames", "kind"}
                    and all(nonempty(c[k]) for k in ("source", "target", "group", "basis"))
                    and ("target_group" not in c or nonempty(c["target_group"]))
                    and c["source"] != c["target"], f"{name}: invalid local contact binding")
            require(c["kind"] in ("grip", "pinch", "wrap", "fit", "support", "other")
                    and c["frames"] in ("display", "action", "all"), f"{name}: specify kind and frames")
            if c["kind"] in ("wrap", "fit", "support"):
                require("max_p95_mm" in c, f"{name}: specify max_p95_mm for surface contact")
            key = c["source"], c["group"], c["target"], c.get("target_group")
            require(key not in bindings, f"{name}: duplicate contact")
            bindings.add(key)
            lo, hi = c.get("min_gap_mm", 0), c["max_gap_mm"]
            require(all(distance(x) for x in (lo, hi, c["max_depth_mm"], c.get("max_p95_mm", hi)))
                    and lo <= hi <= c.get("max_p95_mm", hi), f"{name}: invalid millimetre limits")
        require(isinstance(m["structural"], list), "Specify structural connections or []")
        seen = set()
        for s in m["structural"]:
            require(s.keys() == {"objects", "groups", "basis", "max_pairs", "max_depth_mm"}
                    and all(isinstance(s[k], list) and len(s[k]) == 2 and all(map(nonempty, s[k]))
                            for k in ("objects", "groups"))
                    and nonempty(s["basis"]) and count(s["max_pairs"]) and s["max_pairs"] > 0
                    and distance(s["max_depth_mm"]), "Specify both seam groups, basis and limits")
            key = tuple(sorted(s["objects"]))
            require(key[0] != key[1] and key not in seen, "Repeated or invalid structural pair")
            seen.add(key)
        return m
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError(f"Invalid motion plan: {exc}") from exc


def scan_digest(report):
    fields = ("audit_signature", "inventory_sha256", "blend", "scene_range", "mm_per_unit", "rows")
    payload = {k: report[k] for k in fields}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


def active(m, frame):
    phase = "display" if frame == m["display_frame"] else "action"
    return [c for c in m["contacts"] if c["frames"] in ("all", phase)]


def cross_checks(contacts):
    """Distinct patches of a single mesh also need local checks against one another."""
    return [(a["id"], b["id"]) for a, b in combinations(contacts, 2)
            if a["source"] == b["source"] and a["group"] != b["group"]]


def analyze(plan, report):
    """Independently derive every verdict and the exact face-pair changes from measurements."""
    m = validate_plan(plan)
    show = m["display_frame"]
    start, end = m["action"]
    scene = report["scene_range"]
    require(isinstance(scene, list) and all(type(f) is int for f in scene)
            and scene in ([start, end], [min(start, show), max(end, show)])
            and scene[1]-scene[0] <= end-start+1, "Unscanned scene frames")
    require(distance(report["mm_per_unit"]) and report["mm_per_unit"] > 0, "Invalid unit scale")
    rows = report["rows"]
    require(isinstance(rows, list) and len(rows) == end-start+2, "Incomplete frame coverage")
    contacts = index(m["contacts"])
    seams = {tuple(sorted(s["objects"])): s for s in m["structural"]}
    expected = {item["object"] for item in plan["items"]}
    for c in contacts.values():
        expected.update((c["source"], c["target"]))
    for pair in seams:
        expected.update(pair)
    errors, shifts, baseline = [], [], {}
    names = rows[0]["meshes"]
    require(isinstance(names, dict) and len(names) >= 2 and expected <= names.keys()
            and all(map(nonempty, names)), "Missing or empty scan objects")
    for mesh in names.values():
        require(all(count(mesh[k]) and mesh[k] > 0 for k in ("vertices", "faces"))
                and re.fullmatch("[0-9a-f]{64}", mesh["ordered_sha256"]), "Missing mesh topology")
    for i, row in enumerate(rows):
        frame = show if not i else start+i-1
        require(type(row["frame"]) is int and row["frame"] == frame, "Missing, duplicate or reordered frame")
        require(row["meshes"] == names
                and count(row["checked_pairs"]) and row["checked_pairs"] == len(names)*(len(names)-1)//2,
                f"{frame}: changed topology or missing object pairs")
        require(re.fullmatch("[0-9a-f]{64}", row["geometry_sha256"]), "Missing evaluated geometry")
        current = {}
        require(isinstance(row["overlaps"], list), "Missing BVH results")
        for hit in row["overlaps"]:
            pair = tuple(hit["objects"])
            a, b = pair
            faces = hit["faces"]
            require(a < b and pair not in current and a in names and b in names
                    and isinstance(faces, list) and faces and all(count(u) and u < names[a]["faces"]
                    and count(v) and v < names[b]["faces"] for u, v in faces), "Invalid parent faces")
            current[pair] = set(map(tuple, faces))
            require(len(current[pair]) == len(faces), "Duplicate parent faces")
            s = seams.get(pair)
            if s is None or (i > 1 and pair not in baseline):
                errors.append(f"{frame} {pair}: unapproved or new overlap")
            else:
                require(distance(hit["depth_mm"]) and count(hit["outside"]), "Invalid seam measurements")
                if hit["outside"] or len(faces) > s["max_pairs"] or hit["depth_mm"] > s["max_depth_mm"]:
                    errors.append(f"{frame} {pair}: seam outside approved patch or limits")
        if i == 1:
            baseline = current
        else:
            for pair in sorted(seams.keys() & baseline.keys()):
                before, after = baseline[pair], current.get(pair, set())
                if before != after:
                    shifts.append(dict(frame=frame, objects=list(pair),
                                       added=[list(p) for p in sorted(after-before)],
                                       removed=[list(p) for p in sorted(before-after)]))
        contacts = index(active(m, frame))
        measured = index(row["contacts"])
        require(measured.keys() == contacts.keys(), f"{frame}: missing local contacts")
        for key, c in contacts.items():
            r = measured[key]
            require(count(r["samples"]) and r["samples"] > 0 and count(r["intersections"])
                    and all(distance(r[k]) for k in ("gap_mm", "p95_mm", "depth_mm"))
                    and r["gap_mm"] <= r["p95_mm"], f"{frame} {key}: invalid local measurements")
            pair = tuple(sorted((c["source"], c["target"])))
            if r["intersections"] > len(current.get(pair, ())):
                errors.append(f"{frame} {key}: unaccounted local intersections")
            if not c.get("min_gap_mm", 0) <= r["gap_mm"] <= c["max_gap_mm"] or (
                    "max_p95_mm" in c and r["p95_mm"] > c["max_p95_mm"]):
                errors.append(f"{frame} {key}: gap outside limits")
            if r["intersections"] or r["depth_mm"] > c["max_depth_mm"]:
                errors.append(f"{frame} {key}: penetration above limit")
        checks = row["cross_checks"]
        require([tuple(c["ids"]) for c in checks] == cross_checks(contacts.values()), "Missing intra-mesh contact tests")
        for check in checks:
            require(count(check["intersections"]), "Invalid cross-check")
            if check["intersections"]:
                errors.append(f"{frame} {check['ids']}: local self-intersection")
    if len({r["geometry_sha256"] for r in rows[1:]}) < 2:
        errors.append("No evaluated character movement in action")
    return errors, shifts


def review_changes(root, report):
    changes = report["baseline_pair_polygon_shifts"]
    if not changes:
        require(report["review"] is None, "Unexpected review")
        return
    require(isinstance(report["review"], dict), "Parent face changes need independent --review")
    file = verify(report["review"])
    require(file.is_relative_to(root), "External motion review")
    notes = read_unique(file)
    require(notes["scan_sha256"] == report["scan_sha256"] and nonempty(notes["reviewer"]),
            "Stale or anonymous motion review")
    expected = {(s["frame"], tuple(s["objects"])) for s in changes}
    observations = set()
    for note in notes["reviews"]:
        key = note["frame"], tuple(note["objects"])
        text = note["observation"]
        require(type(key[0]) is int and key in expected and note["status"] == "pass" and nonempty(text)
                and text.casefold() not in {"pass", "ok", "通过", "合格", "无", "一致"}
                and text not in observations, f"Unverified polygon shift: {key}")
        observations.add(text)
        expected.remove(key)
    require(not expected, "Incomplete motion review")


def validate_motion(root, state, plan, path, blend=None):
    try:
        report = read_unique(local(root, str(path)))
        require(report["audit_signature"] == SIGNATURE
                and report["inventory_sha256"] == state["inventory_sha256"], "Stale motion evidence")
        source = verify(report["blend"])
        require(source.is_relative_to(root) and source.suffix.lower() == ".blend"
                and (blend is None or source == blend.resolve(strict=True)), "Wrong motion blend")
        errors, shifts = analyze(plan, report)
        require(not errors and report["errors"] == [] and report["ok"] is True,
                f"Failed motion scan: {errors[:3]}")
        require(shifts == report["baseline_pair_polygon_shifts"]
                and report["scan_sha256"] == scan_digest(report), "Changed motion measurements")
        review_changes(root, report)
        return report
    except (KeyError, IndexError, TypeError, AttributeError, OSError, OverflowError) as exc:
        raise ValueError(f"Invalid motion evidence: {exc}") from exc
