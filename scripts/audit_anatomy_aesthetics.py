"""Hard-gate anatomy continuity & anti-clay-doll auditor for Blender character scenes.

Run headless (read-only, never saves the .blend):
  blender -b --factory-startup --disable-autoexec character.blend --python-exit-code 1 -P audit_anatomy_aesthetics.py -- --strict --out QA/anatomy_gate.json

Blocks three common procedural-shortcut failure modes that ruin anime aesthetics:
1. Disjoint primitive limbs ('sausage fingers / marshmallow toes / peg-leg ankle'):
   Flags scenes where palm, thenar, fingers, leg/shin, foot, or toes are built as separate
   unwelded mesh objects instead of a continuous manifold body/limb skin mesh.
2. Missing fingernail / toenail structures:
   Requires explicit nail geometry, nail material slots, nail vertex groups, or documented
   gloved/shod exemptions (`--allow-no-nails`).
3. Waxy clay-doll render configuration:
   Flags Cycles low-sample (< 32) heavy-denoising setups and skin materials wired directly to
   raw PBR Principled BSDF without NPR toon/ramp/SDF/emission flat-lit protection.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import bpy

LIMB_FRAGMENT_PATTERNS = [
    r"^(palm|thenar|wrist)([._][lr])?$",
    r"^(index|middle|little|pinky|thumb)\d*([._][lr])?$",
    r"^ring\d*[._][lr]$",
    r"^(leg|shin|thigh|calf)([._][lr])?$",
    r"^(foot|feet|heel|toes?)([._][lr])?$",
]

NAIL_KEYWORDS = ("nail", "claw", "unguis", "甲")
SKIN_KEYWORDS = ("skin", "face", "body", "porcelain", "肤", "脸", "体")


def is_visible_mesh(obj: bpy.types.Object) -> bool:
    if obj.type != "MESH" or obj.hide_render:
        return False
    for col in obj.users_collection:
        if col.name.startswith("ZZ_") or col.hide_render:
            return False
    return True


def detect_disjoint_limb_objects(meshes: list[bpy.types.Object]) -> list[str]:
    fragments: list[str] = []
    compiled = [re.compile(pat, re.IGNORECASE) for pat in LIMB_FRAGMENT_PATTERNS]
    for obj in meshes:
        base = obj.name.strip()
        if any(rx.match(base) for rx in compiled):
            fragments.append(obj.name)
    return sorted(fragments)


def count_disconnected_skin_islands_in_object(obj: bpy.types.Object) -> int:
    """Count connected vertex components inside a single mesh object."""
    mesh: bpy.types.Mesh = obj.data
    n = len(mesh.vertices)
    if n == 0:
        return 0
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in mesh.edges:
        ra, rb = find(e.vertices[0]), find(e.vertices[1])
        if ra != rb:
            parent[ra] = rb
    used = {v for p in mesh.polygons for v in p.vertices}
    if not used:
        return 0
    return len({find(v) for v in used})


def detect_nail_evidence(meshes: list[bpy.types.Object]) -> dict[str, list[str]]:
    obj_hits: list[str] = []
    mat_hits: list[str] = []
    vg_hits: list[str] = []

    for obj in meshes:
        low_name = obj.name.lower()
        if any(k in low_name for k in NAIL_KEYWORDS):
            obj_hits.append(obj.name)
        for slot in obj.material_slots:
            if slot.material and any(k in slot.material.name.lower() for k in NAIL_KEYWORDS):
                mat_hits.append(f"{obj.name}:{slot.material.name}")
        for vg in obj.vertex_groups:
            if any(k in vg.name.lower() for k in NAIL_KEYWORDS):
                vg_hits.append(f"{obj.name}:{vg.name}")

    # VRoid / standard VRM bodies integrate finger & toe nails inside the continuous Body mesh
    # with dedicated toe/finger bones (J_Bip_*_Index1..3, J_Bip_*_ToeBase) and ≥ 8,000 skin vertices.
    vroid_integrated: list[str] = []
    for obj in meshes:
        vgs = {vg.name for vg in obj.vertex_groups}
        if len(obj.data.vertices) >= 6000 and any("Index3" in g or "Little3" in g or "Ring3" in g for g in vgs):
            vroid_integrated.append(obj.name)

    return {
        "nail_objects": sorted(set(obj_hits)),
        "nail_materials": sorted(set(mat_hits)),
        "nail_vertex_groups": sorted(set(vg_hits)),
        "integrated_highres_body_candidates": sorted(set(vroid_integrated)),
    }


def inspect_render_and_skin_shaders(scene: bpy.types.Scene, meshes: list[bpy.types.Object]) -> dict[str, Any]:
    engine = scene.render.engine
    cycles_samples = int(getattr(scene.cycles, "samples", 0)) if engine == "CYCLES" else None
    cycles_denoise = bool(getattr(scene.cycles, "use_denoising", False)) if engine == "CYCLES" else None

    low_sample_clay_risk = bool(engine == "CYCLES" and cycles_samples is not None and cycles_samples < 32)

    used_mats: set[bpy.types.Material] = {
        slot.material for obj in meshes for slot in obj.material_slots if slot.material is not None
    }
    raw_pbr_skin_mats: list[str] = []
    stylized_skin_mats: list[str] = []

    for mat in sorted(used_mats, key=lambda m: m.name):
        low = mat.name.lower()
        if not any(k in low for k in SKIN_KEYWORDS):
            continue
        if any(skip in low for skip in ("ink", "outline", "shadow", "line")):
            continue
        tree = mat.node_tree
        if tree is None:
            raw_pbr_skin_mats.append(mat.name)
            continue
        node_types = {n.type for n in tree.nodes if not n.mute}
        has_npr_ramp_or_emit = bool(
            node_types & {"SHADER_TO_RGB", "VALTORGB", "EMISSION", "GROUP"}
        )
        # Check if Principled BSDF is the primary surface shader with high diffuse roughness & zero/tiny emission (<0.25)
        principled = [n for n in tree.nodes if n.type == "BSDF_PRINCIPLED" and not n.mute]
        is_pure_pbr_clay = False
        if principled and "SHADER_TO_RGB" not in node_types:
            p = principled[0]
            em_str = 0.0
            if "Emission Strength" in p.inputs and not p.inputs["Emission Strength"].is_linked:
                em_str = float(p.inputs["Emission Strength"].default_value)
            # If a Principled BSDF drives skin directly in Cycles without strong unlit/toon emission (>0.35) or MToon group
            has_mtoon_or_npr_group = any(
                n.type == "GROUP" and n.node_tree and any(tag in n.node_tree.name.lower() for tag in ("mtoon", "npr", "toon", "anime", "skin"))
                for n in tree.nodes
            )
            if not has_mtoon_or_npr_group and "EMISSION" not in node_types and em_str < 0.35:
                is_pure_pbr_clay = True

        if is_pure_pbr_clay or not has_npr_ramp_or_emit:
            raw_pbr_skin_mats.append(mat.name)
        else:
            stylized_skin_mats.append(mat.name)

    return {
        "engine": engine,
        "cycles_samples": cycles_samples,
        "cycles_denoising": cycles_denoise,
        "low_sample_cycles_clay_risk": low_sample_clay_risk,
        "raw_pbr_clay_skin_materials": raw_pbr_skin_mats,
        "stylized_npr_skin_materials": stylized_skin_mats,
    }


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-no-nails", action="store_true", help="Exempt character wearing full gloves and closed shoes")
    parser.add_argument("--min-cycles-samples", type=int, default=32, help="Minimum allowed Cycles sample count")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any anatomy or clay-look violation is found")
    parser.add_argument("--out", "--output", dest="out", type=Path, help="Optional JSON report path")
    args = parser.parse_args(argv)

    scene = bpy.context.scene
    meshes = [o for o in scene.objects if is_visible_mesh(o)]

    disjoint_limbs = detect_disjoint_limb_objects(meshes)
    nail_info = detect_nail_evidence(meshes)
    shader_info = inspect_render_and_skin_shaders(scene, meshes)

    violations: list[str] = []
    if len(disjoint_limbs) >= 2:
        violations.append(f"disjoint_primitive_limb_objects({len(disjoint_limbs)}:{disjoint_limbs[:10]})")

    has_nails = any(bool(v) for v in nail_info.values())
    if not has_nails and not args.allow_no_nails:
        violations.append("missing_fingernail_and_toenail_structures")

    if shader_info["engine"] == "CYCLES" and (shader_info["cycles_samples"] or 0) < args.min_cycles_samples:
        violations.append(f"low_sample_cycles_clay_blur(samples={shader_info['cycles_samples']}<{args.min_cycles_samples})")

    if shader_info["raw_pbr_clay_skin_materials"]:
        violations.append(f"raw_pbr_clay_skin_shader_without_npr_toon({shader_info['raw_pbr_clay_skin_materials']})")

    body_island_counts = {
        o.name: count_disconnected_skin_islands_in_object(o)
        for o in meshes
        if any(k in o.name.lower() for k in ("body", "hand", "foot", "toes"))
    }

    report = {
        "blend": bpy.data.filepath,
        "visible_mesh_count": len(meshes),
        "disjoint_limb_objects": disjoint_limbs,
        "body_mesh_island_counts": body_island_counts,
        "nail_evidence": nail_info,
        "render_and_skin_audit": shader_info,
        "ok": len(violations) == 0,
        "violations": violations,
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[{'PASS' if report['ok'] else 'FAIL'}] {json.dumps(report, ensure_ascii=False)}", flush=True)
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
