"""Validate explicitly selected evidence before mutating progress state."""
from pathlib import Path

from detail_contract import image_info, local, nonempty, read_unique
from texture_contract import STAGES, read, record, requirements, shader_tier, verify


def require(condition, message):
    if not condition:
        raise ValueError(message)


def review_warnings(project, review_path, anatomy, physics):
    pending = [("anatomy", m) for m in anatomy["commercial_warnings"]]
    pending += [("physics", m) for m in physics["warnings"]]
    require(physics["status"] != "WARN" or physics["warnings"], "Missing physics warning details")
    if not pending:
        return []
    reviews = read_unique(local(project, review_path)).get("warnings", [])
    require(sorted((row["source"], row["message"]) for row in reviews) == sorted(pending),
            f"Resolve or provide a visual disposition for each warning: {pending}")
    evidence = []
    for row in reviews:
        require(row["status"] in ("by_design", "false_positive") and nonempty(row["basis"]),
                "Unresolved warning")
        picture = local(project, row["image"])
        image_info(picture)
        evidence.append(record(picture))
    return evidence


def validate(project, state, args):
    gate = args.gate
    prior = "Gate" + str(int(gate[-1]) - 1)
    require(any(g["id"] == prior and g["status"] == "done" for g in state["gates"]),
            f"{prior} must be done first")
    files = []
    media = []
    artifacts = []

    def report(label, path, signature):
        require(path, f"Missing --{label}")
        file = (project / path).resolve(strict=True)
        data = read(file)
        require(data["audit_signature"] == "anime-character-pipeline/" + signature,
                f"Wrong {label} report type")
        files.append(f"{label}={file.relative_to(project).as_posix()}")
        return data

    tex = report("texture", args.texture, "texture-v1")
    require(tex["ok"] is True and tex["gate"] == gate and not tex["violations"]
            and tex["materials"] and all(tex["materials"].values()), "Failed or incomplete channel audit")
    require(tex["tier"] == shader_tier(state["meta"]["shader_tier"])
            and tex["runtime"] == state["meta"]["target_runtime"], "Contract tier/runtime mismatch")
    blend = verify(tex["blend"])
    require(blend.is_relative_to(project) and blend.suffix.lower() == ".blend", "Wrong project blend")
    manifest = verify(tex["manifest"])
    require(manifest.is_relative_to(project), "Wrong project texture plan")
    plan = read(manifest)
    require(shader_tier(plan["tier"]) == tex["tier"] and plan["runtime"] == tex["runtime"],
            "Manifest disagrees with channel audit")
    expected = {name: requirements(spec, tex["tier"]) for name, spec in plan["materials"].items()
                if gate != "Gate3" or spec["kind"] != "hair"}
    require(tex.get("graphs") and tex["graphs"].keys() == tex["materials"].keys(),
            "Re-run the texture audit to capture surface fingerprints")
    roles = {name: sorted(rows) for name, rows in tex["materials"].items()}
    require(roles == expected, "Missing or unexpected channel evidence")
    if gate != "Gate3":
        previous = state.get("texture_approvals", {}).get(prior)
        require(previous, f"Revalidate {prior} with the current texture workflow")
        for name, previous_roles in previous["roles"].items():
            require(set(previous_roles) <= set(roles.get(name, [])),
                    f"Lost approved material/roles: {name}. Reopen the affected gate.")
        if gate == "Gate6":
            require(previous["manifest"] == tex["manifest"]["sha256"],
                    "The approved texture plan changed after Gate5")
            for entry in previous["reports"] + previous["artifacts"]:
                verify(entry)
            selected = read(verify(previous["texture"]))
            require(selected["graphs"] == tex["graphs"] and selected["materials"] == tex["materials"]
                    and selected["engine"] == tex["engine"],
                    "Material or render engine changed since Gate5. Reopen Gate5 and re-render.")
    for item in tex["external"]:
        verify(item)
    if gate == "Gate5":
        board = report("breakdown", args.breakdown, "breakdown-v1")
        require(board["ok"] is True and board["stages"] == STAGES and len(board["frames"]) == 7
                and board["audit"] == record(project / args.texture), "Stale or incomplete breakdown")
        require(len({verify(f) for f in board["frames"]}) == 7, "Missing render stages")
        media.append("七阶段展板=" + verify(board["board"]).relative_to(project).as_posix())
        grades = report("grades", args.grades, "grades-v1")
        parity = report("parity", args.parity, "grades-v1")
        require(grades["ok"] is True and len(grades["grades_files"]) == 3
                and grades["grades"]["monotonic"], "A/B/C validation failed")
        require(parity["ok"] is True and parity["parity"]["max_rgba_diff"] == 0,
                "Pixel Parity failed")
        artifacts = [*board["frames"], board["board"], *grades["grades_files"]]
        candidates = [verify(e) for e in grades["grades_files"]]
        ref, driven = [verify(e) for e in parity["parity_files"]]
        require(ref in candidates and driven not in candidates and driven == verify(board["frames"][-1]),
                "Compare the selected grade directly with the final driven breakdown/07.png")
    if gate == "Gate6":
        anat = report("anatomy", args.anatomy, "anatomy-v3")
        phys = report("physics", args.physics, "physics-v3")
        require(phys["inventory_sha256"] == state["inventory_sha256"], "Stale physics part roles")
        require(anat["ok"] is True and anat["gate"] == gate and anat["tier"] == tex["tier"]
                and anat["commercial_game_benchmark_gaps"] is not None
                and not anat["violations"] and anat["visible_mesh_count"] > 0, "Anatomy audit failed")
        require(state.get("required_parts") and set(state["required_parts"]) <= set(anat["required_parts"])
                and anat.get("inventory_sha256") == state["inventory_sha256"],
                "Missing or stale part inventory")
        require(phys["status"] in ("PASS", "WARN") and not phys["hard_failures"], "Physics audit failed")
        require(Path(anat["blend"]).resolve() == blend == Path(phys["blend_file"]).resolve()
                and anat["blend_sha256"] == tex["blend"]["sha256"] == phys["blend_sha256"],
                "Different final blend versions")
        artifacts.extend(review_warnings(project, args.review, anat, phys))
        for item in state["criteria"]:
            require(item["status"] == "pass" and item["evidence"] and (project / item["evidence"]).is_file(),
                    f"Unverified acceptance criterion: {item['text']}")
    artifacts.extend([tex["manifest"], tex["blend"], *tex["external"]])
    state.setdefault("texture_approvals", {})[gate] = {
        "texture": record(project / args.texture), "roles": roles, "manifest": tex["manifest"]["sha256"], "artifacts": artifacts,
        "reports": [record(project / entry.split("=", 1)[1]) for entry in files],
    }
    return files, media
