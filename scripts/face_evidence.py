"""Validate face registration, stage-specific images and anatomy evidence."""
from detail_contract import image_info, local, nonempty, number, read_unique, require
from texture_contract import digest, record, shader_tier, verify

SIGNATURE = "anime-character-pipeline/face-v1"
EARLY = ("Gate1", "Gate1.5")
ROIS = ("eyes", "skin", "blush", "eyeliner")
DEFAULTS = dict(min_iou=.25, min_flat_ratio=.84, max_blush_delta_sat=.15, min_eyeliner_val=.1)


def profile(root, plan):
    spec = plan.get("face", {})
    require(nonempty(spec.get("reference")), "Freeze face.reference and normalized ROIs in the detail plan")
    ref = local(root, spec["reference"])
    image_info(ref)
    for key in ROIS:
        box = spec[key]
        require(isinstance(box, list) and len(box) == 4 and all(number(x) for x in box)
                and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1, f"Invalid {key} ROI")
    limits = spec.get("limits", {})
    require(limits.keys() <= DEFAULTS.keys() and all(number(x) and 0 < x < 1 for x in limits.values())
            and (not limits or nonempty(spec.get("basis"))), "Explain reference-specific face limits")
    return ref, {**DEFAULTS, **limits}


def validate_portrait(root, state, args, plan):
    gate = args.gate
    require(args.anatomy, f"{gate} requires --anatomy")
    path = local(root, args.anatomy)
    anat = read_unique(path)
    blend = local(root, anat["blend"])
    require(anat["audit_signature"] == "anime-character-pipeline/anatomy-v3"
            and anat["gate"] == gate and anat["tier"] == shader_tier(state["meta"]["shader_tier"])
            and anat["inventory_sha256"] == state["inventory_sha256"]
            and blend.suffix.lower() == ".blend" and digest(blend) == anat["blend_sha256"]
            and anat["visible_mesh_count"] > 0 and anat["required_parts"]
            and anat["ok"] is True and not anat["violations"], "Failed or stale anatomy evidence")
    evidence = {path, blend}
    render_hash = None
    if gate in EARLY:
        args.file.append("anatomy=" + args.anatomy)
    if gate != "Gate1":
        require(args.face, f"{gate} requires --face")
        report = local(root, args.face)
        data = read_unique(report)
        ref, limits = profile(root, plan)
        require(data["audit_signature"] == SIGNATURE and data["gate"] == gate
                and data["inventory_sha256"] == state["inventory_sha256"]
                and data["blend"] == record(blend) and data["limits"] == limits
                and data["ok"] is True and data["status"] == "pass" and not data["violations"]
                and data["dilated_contour_iou"] >= limits["min_iou"]
                and data["eyes_iou"] >= limits["min_iou"]
                and data["skin_flatness"]["p10_p90_ratio"] >= limits["min_flat_ratio"]
                and data["blush"]["delta_sat_over_skin"] <= limits["max_blush_delta_sat"]
                and data["eyeliner"]["render_darkest_p10_val"] >= data["eyeliner"]["min_limit"],
                "Failed, incomplete or stale face evidence")
        files = [verify(data["images"][k]) for k in ("reference", "render", "board")]
        require(files[0] == ref and all(p.is_relative_to(root) for p in files)
                and len({image_info(p) for p in files}) == 3, "Invalid or repeated face images")
        if gate == "Gate1.5":
            require(args.wire and args.hand and args.ankle, "Attach --wire --hand --ankle")
            for label in ("wire", "hand", "ankle"):
                name = getattr(args, label)
                files.append(local(root, name))
                args.media.append(label+"="+name)
            require(len({image_info(p) for p in files}) == len(files), "Repeated close-up")
        else:
            preview = state["portrait_approvals"]["Gate1.5"]["render"]
            require(preview != image_info(files[1]).hex(), "Re-render the assembled final head")
        require(nonempty(args.summary) and args.summary.casefold() not in ("pass", "ok", "通过"),
                "Record the face comparison in --summary")
        args.file.append("face=" + args.face)
        args.media.append("面部对照=" + files[2].relative_to(root).as_posix())
        evidence.update([report, *files])
        render_hash = image_info(files[1]).hex()
    state.setdefault("portrait_approvals", {})[gate] = {
        "files": [record(p) for p in sorted(evidence)],
        "render": render_hash,
    }
