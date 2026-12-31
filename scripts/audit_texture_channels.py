"""Read-only Blender channel audit. See references/07_texture_production.md."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from texture_contract import KINDS, LAYOUT, read, record, requirements, shader_tier, write
from texture_graph import surface_digest, source, surface, used_materials, render_meshes


def pixel_ranges(img, external):
    if img.source != "FILE" or img.is_dirty:
        raise ValueError(f"{img.name}: save or pack a single image before audit")
    if not img.packed_files:
        path = Path(bpy.path.abspath(img.filepath, library=img.library)).resolve()
        if not path.is_file():
            raise ValueError(f"missing image: {path}")
        external[str(path)] = record(path)
    w, h = img.size
    if min(w, h) < 1 or len(img.pixels) != 4*w*h:
        raise ValueError(f"unreadable image: {img.name}")
    data = np.empty(4*w*h, dtype=np.float32)
    img.pixels.foreach_get(data)
    data.shape = (-1, 4)
    if not np.isfinite(data).all():
        raise ValueError(f"{img.name}: NaN/Inf")
    return list(zip(data.min(0).tolist(), data.max(0).tolist())), hashlib.sha256(data).hexdigest()


def inspect_material(mat, spec, tier, scene, cache, external, errors):
    rows = {}
    if not mat or not mat.node_tree:
        raise ValueError("no material node tree")
    active = list(surface(mat.node_tree, scene))
    if not active:
        raise ValueError("no active Surface")
    ports = {}
    for sock, path in active:
        n = sock.node
        if n.type == "REROUTE" and n.label.startswith("TX."):
            ports.setdefault(n.label, []).append((n, path))
    seen = {}
    for role in requirements(spec, tier):
        try:
            alt = spec.get("equivalent", {}).get(role)
            if alt is not None:
                if role in spec.get("maps", {}) or not isinstance(alt, str) or not alt.strip():
                    raise ValueError("ambiguous or empty equivalent")
                if (role == "ramp" and tier == "Tier-Cel" and alt == "ColorRamp"
                        and any(s.node.type == "VALTORGB" and s.node.inputs[0].is_linked for s, _ in active)):
                    rows[role] = {"equivalent": alt, "node": "ColorRamp"}
                    continue
                if role == "eye_shade" and alt.startswith("mesh:"):
                    obj = scene.objects.get(alt[5:])
                    if (obj and obj in render_meshes(scene) and any(
                            obj.material_slots[i].material and obj.material_slots[i].material != mat
                            for i in {p.material_index for p in obj.data.polygons} if i < len(obj.material_slots))):
                        rows[role] = {"equivalent": alt}
                        continue
                raise ValueError("unsupported or inactive equivalent")
            binding = spec.get("maps", {}).get(role, LAYOUT[role])
            name, mask = binding.rsplit(".", 1)
            expected = LAYOUT[role].split(".")[-1]
            if (not name or len(mask) != len(expected) or len(set(mask)) != len(mask)
                    or set(mask) - set("RGBA") or (expected == "RGB" and mask != "RGB")):
                raise ValueError(f"invalid binding {binding}")
            tags = [("TX." + role, mask)] if len(mask) != 2 else [
                ("TX." + role + "." + axis, c) for axis, c in zip("xy", mask)]
            results = []
            for tag, component in tags:
                if len(ports.get(tag, [])) != 1:
                    raise ValueError(f"expected one active {tag}")
                node, actual = source(*ports[tag][0])
                img = node.image
                if node.name != name or actual != component:
                    raise ValueError(f"{tag}: {node.name}.{actual} != {name}.{component}")
                if results and results[0]["image"] != img.name:
                    raise ValueError("split XY images")
                space = img.colorspace_settings
                if (mask == "RGB" and space.name != "sRGB") or (
                    mask != "RGB" and not space.is_data and not (
                        component == "A" and space.name == "sRGB"
                        and any(row.get("image") == img.name and row.get("component") == "RGB"
                                for group in rows.values() if isinstance(group, list) for row in group)
                    )
                ):
                    raise ValueError(f"wrong color space {space.name}")
                if component == "A" and img.alpha_mode != "CHANNEL_PACKED":
                    raise ValueError("data Alpha requires CHANNEL_PACKED")
                if img not in cache:
                    cache[img] = pixel_ranges(img, external)
                ranges = [cache[img][0]["RGBA".index(c)] for c in component]
                for c in component:
                    key = (img.name, c)
                    if key in seen:
                        raise ValueError(f"channel already assigned to {seen[key]}")
                    seen[key] = role
                if mask != "RGB" and any(lo < -1e-5 or hi > 1.00001 for lo, hi in ranges):
                    raise ValueError(f"non-normalized data {ranges}")
                results.append({"image": img.name, "pixels_sha256": cache[img][1], "component": component, "ranges": ranges,
                                "space": space.name, "size": list(img.size), "packed": bool(img.packed_files)})
            flat = all(hi - lo < 1e-6 for row in results for lo, hi in row["ranges"])
            if flat and not (role in {"metal", "rough", "id", "base", "gloss", "ao", "shade"}
                             and isinstance(spec.get("constant", {}).get(role), str)
                             and spec["constant"][role].strip()):
                raise ValueError("constant channel, check fallback/empty masks")
            rows[role] = results
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            errors.append(f"{mat.name}/{role}: {exc}")
    return rows


def audit(scene, plan, tier, gate):
    unexpected = set(plan) - {"tier", "runtime", "materials", "exclude", "absent", "unchanged"}
    if unexpected:
        raise ValueError(f"Unsupported plan fields: {unexpected}")
    mats = used_materials(scene)
    specs = plan["materials"]
    excluded = plan.get("exclude", {})
    absent = plan.get("absent", {})
    errors, cache, external, rows = [], {}, {}, {}
    needed = {"face", "eye", "garment"}
    if gate != "Gate3":
        needed.add("hair")
    for name in sorted(mats.keys() - specs.keys()):
        if not isinstance(excluded.get(name), str) or not excluded[name].strip():
            errors.append(f"unclassified live material: {name}")
    kinds = set()
    for name, spec in specs.items():
        kind = spec["kind"]
        extra = set(spec) - {"kind", "features", "maps", "equivalent", "constant"}
        if extra:
            errors.append(f"{name}: unsupported material fields {extra}")
        if name in excluded or kind not in KINDS or kind in absent:
            errors.append(f"inconsistent classification: {name}")
        if gate == "Gate3" and kind == "hair":
            continue
        if name not in mats:
            errors.append(f"unused or missing material: {name}")
            continue
        kinds.add(kind)
        try:
            rows[name] = inspect_material(mats[name], spec, tier, scene, cache, external, errors)
        except (ValueError, KeyError, TypeError) as exc:
            errors.append(f"{name}: {exc}")
    for kind in sorted(needed - kinds):
        if not isinstance(absent.get(kind), str) or not absent[kind].strip():
            errors.append(f"missing category: {kind}")
    if not rows or not kinds.intersection(needed):
        errors.append("empty character audit")
    graphs = {name: surface_digest(mats[name].node_tree, scene) for name in rows}
    return {"materials": rows, "graphs": graphs, "external": list(external.values()), "violations": errors, "ok": not errors}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--gate", choices=["Gate3", "Gate4", "Gate5", "Gate6"], required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--strict", action="store_true")
    args = p.parse_args(sys.argv[sys.argv.index("--")+1:])
    report = {"audit_signature": "anime-character-pipeline/texture-v1", "gate": args.gate, "ok": False}
    try:
        plan = read(args.manifest)
        scene = bpy.context.scene
        report.update(blend=record(bpy.data.filepath), manifest=record(args.manifest),
                      tier=shader_tier(plan["tier"]), runtime=plan["runtime"], scene=scene.name,
                      engine=scene.render.engine)
        report.update(audit(scene, plan, report["tier"], args.gate))
    except Exception as exc:
        report["violations"] = [f"{type(exc).__name__}: {exc}"]
    write(args.out, report)
    print("Texture audit:", report["ok"], report["violations"])
    if args.strict and not report["ok"]:
        raise RuntimeError("Texture audit failed")


if __name__ == "__main__":
    main()
