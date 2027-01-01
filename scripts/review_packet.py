"""Prepare review packets without writing a verdict. Reviewers work on separate files."""
import argparse
from pathlib import Path

from detail_contract import (INVENTORY, SIGNATURE, image_info, index, load_lock, local, nonempty, read_unique,
                             require, review_roles, specific)
from texture_contract import digest, record, verify, write

TOPICS = {
    "Gate0": ("coverage", "design", "contacts", "holdout"),
    "Gate1.5": ("gaze", "silhouette", "expression", "topology", "hands", "ankles"),
    "Gate6": ("coverage", "display", "contact", "seams", "motion", "rig", "uv", "delivery"),
}
FILES = {
    "Gate0": (),
    "Gate1.5": ("anatomy", "face", "wire", "hand", "ankle"),
    "Gate6": ("anatomy", "physics", "motion", "texture", "details", "face"),
}


def peer_inputs(root, state, args):
    files = {name: local(root, getattr(args, name)) for name in FILES[args.gate]}
    if args.gate == "Gate6":
        evidence = read_unique(root/INVENTORY)["plan"]["evidence"]
        for n, item in enumerate(state["criteria"], 1):
            if str(n) in evidence:
                files[f"criterion-{n}"] = local(root, item["evidence"])
    if "face" in files:
        for name, entry in read_unique(files["face"])["images"].items():
            files["face-"+name] = local(root, str(verify(entry)))
    return {k: record(v) for k, v in files.items()}


def images(root, notes):
    bindings = {}
    for key, row in notes["reviews"].items():
        roles = review_roles(row, notes["gate"])
        bindings[key] = {role: record(local(root, row[role])) for role in roles}
    return bindings


def identity(notes, approved=True):
    producer, reviewer = notes["producer"], notes["reviewer"]
    require(all(nonempty(i) and i.casefold() not in {"self", "pending", "none", "unknown", "主agent"}
                for i in (producer, reviewer, notes["source"])), "Missing producer, reviewer or review source")
    require(producer.casefold() != reviewer.casefold(), "Reviewer cannot be the producer")
    require(notes["mode"] in ("subagent", "human"), "Require independent review")
    if approved:
        require(notes["verdict"] == "pass" and notes["issues"] == [], "Outstanding independent review")


def project_file(root, entry):
    path = verify(entry)
    require(path.is_relative_to(root), "External review evidence")
    return path


def art_files(root, notes):
    from PIL import Image
    require(notes["images"] == images(root, notes), "Review images changed or exchanged")
    probe = project_file(root, notes["probe"])
    data = read_unique(probe)
    require(data["audit_signature"] == SIGNATURE and data["ok"] is True
            and data["gate"] == notes["gate"] and notes["probe_sha256"] == digest(probe)
            and data["inventory_sha256"] == notes["inventory_sha256"], "Wrong review probe")
    measured = index(data["rows"])
    files = {probe}
    require(notes["reviews"].keys() == measured.keys(), "Incomplete review scope")
    views = {}
    for key, row in notes["reviews"].items():
        for entry in notes["images"][key].values():
            files.add(project_file(root, entry))
        if notes["gate"] in ("Gate5", "Gate6"):
            require(all(row[k] == measured[key][k] for k in ("view", "frame", "object", "resolution", "bbox")),
                    f"{key}: wrong full-view measurement")
            views[row["view"]] = tuple(row["resolution"])
    require(notes["full"].keys() == views.keys(), "Supply --full view=path for each measured view")
    fingerprints = {image_info(project_file(root, notes["reference"]))}
    for view, size in views.items():
        path = project_file(root, notes["full"][view])
        fingerprint = image_info(path)
        require(fingerprint not in fingerprints, f"{view}: duplicated full view")
        fingerprints.add(fingerprint)
        with Image.open(path) as im:
            require(im.size == size, f"{view}: wrong full-view resolution")
        files.add(path)
    for entry in notes["supporting_images"]:
        path = project_file(root, entry)
        image_info(path)
        files.add(path)
    return files


def candidate(root, fix, target):
    receipt = local(root, fix["receipt"])
    data = read_unique(receipt)
    require(data["audit_signature"] == "anime-character-pipeline/candidate-v1"
            and data["kind"] in ("panel", "lock", "deform"), "Missing tool-generated candidate")
    parent, trial, spec = [project_file(root, data[k]) for k in ("parent", "candidate", "spec")]
    config = read_unique(spec)
    require(parent.suffix.lower() == trial.suffix.lower() == ".blend" and digest(parent) != digest(trial)
            and config["feature"] == data["feature"] == target
            and config["kind"] == data["kind"] and data["result"]["object"] == config["object"]
            and nonempty(config["basis"]), "Invalid or unchanged shape trial")
    if data["kind"] == "deform":
        require(data["result"]["max_displacement"] > 0, "Unchanged deformation")
    else:
        require(data["result"]["quads"] > 0 and data["result"]["sections"], "Empty candidate")
    require(fix["decision"] in ("keep", "replace") and specific(fix["reason"]),
            "Explain why the trial was kept or replaced")
    return {receipt, parent, trial, spec}


def returned(state, gate, role):
    return state.get("review_returns", {}).get(gate, {}).get(role, [])


def issues(root, state, gate, role):
    for entry in returned(state, gate, role):
        report = read_unique(project_file(root, entry))
        for n, issue in enumerate(report["issues"], 1):
            yield f"{entry['sha256'][:16]}-{n}", issue


def register_return(root, state, gate, file):
    """Keep findings separate from approvals so re-logging a gate cannot erase them."""
    packet = read_unique(file)
    identity(packet, approved=False)
    role = packet["role"]
    require((role == "art" and gate in ("Gate2", "Gate4", "Gate5", "Gate6"))
            or (role == "peer" and gate in TOPICS), "Wrong reviewer for gate")
    require(packet["gate"] == gate and packet["inventory_sha256"] == state["inventory_sha256"]
            and role in ("art", "peer") and packet["verdict"] == "fail" and packet["issues"],
            "Expected failed review for this gate")
    require(packet["reference"] == record(local(root, state["meta"]["master_ref"]))
            and packet["inventory"] == record(root/INVENTORY), "Stale rejection")
    saved = [record(p) for p in sorted(art_files(root, packet))] if role == "art" else []
    for finding in packet["issues"]:
        require(finding["kind"] in ("shape", "visual", "technical")
                and all(specific(finding[k]) for k in ("target", "problem", "retest")),
                "Describe target, failure and retest")
        if role == "art":
            require(finding["target"] in packet["reviews"], "Unknown failed feature")
        if finding["kind"] == "shape":
            picture = local(root, finding["before"])
            image_info(picture)
            saved.append(record(picture))
    returns = state.setdefault("review_returns", {}).setdefault(gate, {}).setdefault(role, [])
    require(record(file) not in returns, "Already returned")
    returns.append(record(file))
    state.setdefault("review_baselines", {}).setdefault(gate, []).extend(saved)


def verify_review(root, state, notes, gate, role, inputs=None):
    identity(notes)
    require(notes["gate"] == gate and notes["role"] == role
            and notes["inventory_sha256"] == state["inventory_sha256"]
            and notes["inventory"] == record(root/INVENTORY)
            and notes["reference"] == record(local(root, state["meta"]["master_ref"])),
            "Wrong review purpose, reference or inventory")
    files = set()
    if role == "art":
        files.update(art_files(root, notes))
    else:
        require(notes["criteria"] == [item["text"] for item in state["criteria"]]
                and notes["inputs"] == inputs and set(notes["findings"]) == set(TOPICS[gate])
                and all(specific(v) for v in notes["findings"].values())
                and len(set(notes["findings"].values())) == len(TOPICS[gate]),
                "Stale or incomplete independent findings")
        files.update(project_file(root, r) for r in inputs.values())
    expected = dict(issues(root, state, gate, role))
    require(notes["resolutions"].keys() == expected.keys(), "Missing or stale retest")
    for r in returned(state, gate, role) + state.get("review_baselines", {}).get(gate, []):
        files.add(project_file(root, r))
    seen = set()
    for key, issue in expected.items():
        fix = notes["resolutions"][key]
        require(fix.get("finding") == issue, f"{key}: changed original finding")
        require(fix["status"] == "pass" and specific(fix["observed"]), f"{key}: unresolved finding")
        require(fix["observed"] not in seen, f"{key}: repeated retest observation")
        seen.add(fix["observed"])
        if issue["kind"] == "shape":
            files.update(candidate(root, fix, issue["target"]))
            captures = [local(root, issue["before"]), local(root, fix["trial"]), local(root, fix["after"])]
            before, trial, after = map(image_info, captures)
            require(before != trial, "Identical candidate image")
            require(before != after, "Unchanged defect image")
            require(fix["decision"] == "keep" or trial != after, "Missing replacement image")
            files.update(captures)
    return files


def validate_peer(root, state, args):
    file = local(root, args.peer)
    notes = read_unique(file)
    files = verify_review(root, state, notes, args.gate, "peer", peer_inputs(root, state, args))
    if args.gate == "Gate6":
        art = read_unique(local(root, args.review))
        require(notes["producer"] == art["producer"] and notes["reviewer"].casefold() != art["reviewer"].casefold(),
                "Use separate art and technical reviewers")
        motion = read_unique(local(root, args.motion))
        if motion["review"]:
            require(read_unique(project_file(root, motion["review"]))["reviewer"] == notes["reviewer"],
                    "Technical reviewer must check changed seams")
    state.setdefault("peer_approvals", {})[args.gate] = [record(f) for f in sorted(files | {file})]
    args.file.append("peer="+args.peer)


def prepare(root, state, args):
    load_lock(root, state)
    role = "art" if args.draft else "peer"
    if args.draft:
        packet = read_unique(local(root, args.draft))
        require(packet["gate"] == args.gate and packet["inventory_sha256"] == state["inventory_sha256"]
                and all(row["status"] == "pending" and not any(row["observation"].values())
                        for row in packet["reviews"].values()), "Start from an unanswered draft")
        packet["images"] = images(root, packet)
        packet["full"] = {}
        for binding in args.full:
            name, path = binding.split("=", 1)
            require(name not in packet["full"], "Duplicate full view")
            packet["full"][name] = record(local(root, path))
        packet["supporting_images"] = [record(local(root, path)) for path in args.support]
    else:
        packet = dict(gate=args.gate, inventory_sha256=state["inventory_sha256"],
                      criteria=[item["text"] for item in state["criteria"]],
                      inputs=peer_inputs(root, state, args), findings={k: "" for k in TOPICS[args.gate]})
    packet.update(inventory=record(root/INVENTORY), producer=args.producer, reviewer="", source="", role=role, mode="subagent",
                  reference=record(local(root, state["meta"]["master_ref"])), issues=[], verdict="pending",
                  resolutions={k: dict(status="pending", observed="", finding=v)
                               for k, v in issues(root, state, args.gate, role)})
    if args.draft:
        art_files(root, packet)
    return packet


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project-dir", type=Path, default=Path.cwd())
    for name in ("gate", "producer", "out"):
        p.add_argument("--"+name, required=True)
    for name in ("draft", "anatomy", "face", "hand", "ankle", "wire", "physics", "motion", "texture", "details"):
        p.add_argument("--"+name)
    p.add_argument("--full", nargs="+", default=[], metavar="VIEW=PATH")
    p.add_argument("--support", nargs="+", default=[], metavar="IMAGE")
    args = p.parse_args()
    root = args.project_dir.resolve()
    out = (root/args.out).resolve()
    require(not out.exists() and out.is_relative_to(root) and out.suffix == ".json", "Choose a new JSON packet")
    require(args.draft or args.gate in TOPICS, "Supply --draft for visual review")
    state = read_unique(root/"00_Acceptance/project_state.json")
    write(out, prepare(root, state, args))
    print("Awaiting independent review:", out)


if __name__ == "__main__":
    main()
