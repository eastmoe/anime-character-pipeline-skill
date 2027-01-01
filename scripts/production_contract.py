"""Bindings used by both the checklist and final approval. No Blender dependencies."""
from detail_contract import local, nonempty, read_unique, require
from texture_contract import digest, verify

KINDS = {"motion", "texture", "anatomy", "physics", "face", "uv", "delivery"}


def validate_production(plan, count):
    from motion_contract import validate_plan
    validate_plan(plan)
    visual = {str(i["criterion"]) for i in plan["items"]}
    kinds = plan.get("evidence", {})
    require(isinstance(kinds, dict) and set(kinds) == {str(i+1) for i in range(count)} - visual
            and set(kinds.values()) <= KINDS and "motion" in kinds.values(),
            "Assign a dedicated motion criterion and type every non-visual criterion in evidence")
    for item in plan["items"]:
        for obs in [item, *item.get("observations", [])]:
            aspects = obs.get("aspects")
            require(isinstance(aspects, dict) and aspects and
                    all(nonempty(k) and nonempty(v) for k, v in aspects.items()),
                    f"{item['id']}: freeze identifiable aspects for each view")
        if item["kind"] == "formed":
            require(nonempty(item.get("section")), f"{item['id']}: describe a diagnostic cross section")


def check_report(root, state, plan, criterion, file, blend=None):
    from motion_contract import validate_motion
    kind = plan["evidence"][str(criterion)]
    require(file.suffix.lower() == ".json", f"Expected {kind} report")
    if kind == "motion":
        motion = validate_motion(root, state, plan, file, blend)
        return {verify(motion["review"])} if motion.get("review") else set()
    data = read_unique(file)
    paths = set()
    if kind == "uv":
        require(data["audit_signature"] == "anime-character-pipeline/uv-v1" and data["all_ok"] is True
                and not data["failed_parts"] and data["parts"]
                and len(data["parts"]) == data["total_parts"] == data["passed_parts"],
                "Incomplete UV audit")
        for key, part in data["parts"].items():
            source = local(root, data["sources"][key])
            require(part["ok"] is True and not part["violations"] and part["sha256"] == digest(source),
                    f"{key}: stale or failed UV audit")
            paths.add(source)
        require(nonempty(data["uv_layer"]), "Identify the audited UV layer")
    elif kind == "delivery":
        require(data["audit_signature"] == "anime-character-pipeline/delivery-v1" and data["files"],
                "Missing delivery manifest")
        for entry in data["files"]:
            path = local(root, entry["path"])
            require(path != file and digest(path) == entry["sha256"], "Delivery file changed")
            paths.add(path)
    else:
        version = "v3" if kind in ("anatomy", "physics") else "v1"
        require(data["audit_signature"] == f"anime-character-pipeline/{kind}-{version}",
                f"Expected {kind} report")
        if kind == "physics":
            require(data["status"] in ("PASS", "WARN") and not data["hard_failures"], "Failed physics")
        else:
            require(data["ok"] is True and not data["violations"] and data["gate"] == "Gate6",
                    f"Failed or non-final {kind}")
        if kind != "texture":
            require(data["inventory_sha256"] == state["inventory_sha256"], "Inventory mismatch")
    if kind in ("anatomy", "physics"):
        scene = local(root, data["blend" if kind == "anatomy" else "blend_file"])
        require(digest(scene) == data["blend_sha256"], "Stale scene")
    else:
        scene = verify(data["blend"])
    require(scene.is_relative_to(root) and scene.suffix.lower() == ".blend"
            and (blend is None or scene == blend), "Wrong production blend")
    return paths


def final_files(root, state, plan, args, blend):
    files = set()
    for key, kind in plan["evidence"].items():
        file = local(root, state["criteria"][int(key)-1]["evidence"])
        if kind not in ("delivery", "uv"):
            require(file == local(root, getattr(args, kind)), f"Criterion {key} must cite final {kind}")
        files.update(check_report(root, state, plan, int(key), file, blend))
        files.add(file)
    return files
