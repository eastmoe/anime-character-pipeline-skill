"""Hard-gate anatomy continuity & anti-clay-doll auditor for Blender character scenes.

Run headless (read-only, never saves the .blend):
  blender -b --factory-startup --disable-autoexec character.blend --python-exit-code 1 -P audit_anatomy_aesthetics.py -- --strict --out QA/anatomy_gate.json

Blocks five common procedural-shortcut failure modes that ruin anime 3D assets:
1. Lat-Long Cylinder / UV-Sphere Gaussian Heightfield Fake Face ('经纬柱高斯假脸'):
   Flags Head/Face meshes built from closed regular latitude-longitude grids or high-valence
   spiderweb poles (>= 24) lacking concentric eye-socket / mouth / neck boundary loops.
2. Disjoint primitive limbs ('sausage fingers / marshmallow toes / peg-leg ankle'):
   Flags scenes where palm, thenar, fingers, leg/shin, foot, or toes are built as separate
   unwelded mesh objects instead of a continuous manifold body/limb skin mesh.
3. Missing fingernail / toenail structures:
   Requires explicit nail geometry, nail material slots, nail vertex groups, or integrated high-res body.
4. Vertex-Color Albedo Cheat & Missing Standard UVs:
   Flags major character meshes without UV layers or materials painting RGB vertex colors in place
   of unwrapped UV textures, and enforces the 1,000,000 evaluated triangle first-edition high-poly cap.
5. Waxy clay-doll render configuration:
   Flags Cycles low-sample (< 32) heavy-denoising setups and skin materials wired directly to
   raw PBR Principled BSDF without NPR toon/ramp/SDF/emission flat-lit protection.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from texture_graph import surface, data_image, render_meshes
from detail_contract import legacy_match, read_unique
from audit_details import visible_objects
from texture_contract import digest
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

LIMB_FRAGMENT_PATTERNS = [
    r"^(palm|thenar|wrist)([._][lr])?$",
    r"^(index|middle|little|pinky|thumb)\d*([._][lr])?$",
    r"^ring\d*[._][lr]$",
    r"^(leg|shin|thigh|calf)([._][lr])?$",
    r"^(foot|feet|heel|toes?)([._][lr])?$",
]

NAIL_KEYWORDS = ("nail", "claw", "unguis", "甲")
SKIN_KEYWORDS = ("skin", "face", "body", "porcelain", "肤", "脸", "体")
ENV_RX = re.compile(
    r"(backdrop|background|cyclorama|studio|stage|turntable|floor|ground|horizon|skydome|^sky($|[._])|^bg($|[._])|^env($|[._]))",
    re.IGNORECASE,
)


def is_env_mesh(obj: bpy.types.Object) -> bool:
    if ENV_RX.search(obj.name):
        return True
    if any(ENV_RX.search(c.name) for c in obj.users_collection):
        return True
    if any(s.material and ENV_RX.search(s.material.name) for s in obj.material_slots):
        return True
    return False


def detect_latlong_gaussian_fake_head(meshes: list[bpy.types.Object]) -> list[dict[str, Any]]:
    """Detect Head/Face meshes forged by displacing a closed lat-long UV-sphere or cylinder loft."""
    fake_heads: list[dict[str, Any]] = []
    for obj in meshes:
        low = obj.name.lower()
        if not any(k in low for k in ("face", "head", "skull")):
            continue
        if any(skip in low for skip in ("brow", "lash", "mouth", "eye", "shadow", "line", "outline", "cap", "hair", "wear", "band")):
            continue
        mesh: bpy.types.Mesh = obj.data
        if len(mesh.vertices) < 500 or len(mesh.polygons) < 400:
            continue

        edge_counts: Counter[tuple[int, int]] = Counter()
        for poly in mesh.polygons:
            vs = poly.vertices
            n_v = len(vs)
            for i in range(n_v):
                a, b = vs[i], vs[(i + 1) % n_v]
                edge_counts[(a, b) if a < b else (b, a)] += 1

        deg: Counter[int] = Counter()
        for a, b in edge_counts:
            deg[a] += 1
            deg[b] += 1

        boundary_edges = sum(1 for c in edge_counts.values() if c == 1)
        high_poles = sorted([d for d in deg.values() if d >= 24], reverse=True)
        val4_ratio = round(sum(1 for d in deg.values() if d == 4) / max(1, len(deg)), 4)

        if high_poles or (boundary_edges == 0 and val4_ratio >= 0.90):
            fake_heads.append(
                {
                    "object": obj.name,
                    "vertices": len(mesh.vertices),
                    "polygons": len(mesh.polygons),
                    "boundary_edges": boundary_edges,
                    "valence4_ratio": val4_ratio,
                    "high_degree_poles": high_poles[:6],
                }
            )
    return fake_heads


def audit_uv_vertex_color_and_poly_budget(
    scene: bpy.types.Scene, meshes: list[bpy.types.Object]
) -> dict[str, Any]:
    """Audit UV presence, Vertex-Color albedo cheats, live Subsurf decoupling, and evaluated tri count."""
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()

    char_meshes = [o for o in meshes if not is_env_mesh(o) and "outline" not in o.name.lower()]
    missing_uv_major: list[str] = []
    vcol_cheat_mats: set[str] = set()
    live_subsurf_objs: list[str] = []
    base_polygons = 0
    evaluated_tris = 0

    for obj in char_meshes:
        mesh: bpy.types.Mesh = obj.data
        n_polys = len(mesh.polygons)
        base_polygons += n_polys

        if any(m.type == "SUBSURF" and m.show_render for m in obj.modifiers):
            live_subsurf_objs.append(obj.name)

        eval_obj = obj.evaluated_get(depsgraph)
        eval_mesh = eval_obj.to_mesh()
        if eval_mesh is not None:
            try:
                eval_mesh.calc_loop_triangles()
                evaluated_tris += len(eval_mesh.loop_triangles)
            finally:
                eval_obj.to_mesh_clear()

        color_attrs = {
            ca.name
            for ca in getattr(mesh, "color_attributes", [])
            if getattr(ca, "data_type", "") in {"FLOAT_COLOR", "BYTE_COLOR"}
            and not any(tag in ca.name.lower() for tag in ("outline", "edge", "mask", "ao", "rim", "shadow", "weight"))
        }

        if len(mesh.uv_layers) == 0 and (n_polys >= 500 or bool(color_attrs)):
            missing_uv_major.append(f"{obj.name}({n_polys}f)")

        if color_attrs:
            for slot in obj.material_slots:
                mat = slot.material
                if mat is None or mat.node_tree is None:
                    continue
                if any(skip in mat.name.lower() for skip in ("ink", "outline", "line", "shadow")):
                    continue
                nodes = [sock.node for sock, _ in surface(mat.node_tree, bpy.context.scene)]
                has_tex_image = any(n.type == "TEX_IMAGE" and getattr(n, "image", None) is not None for n in nodes)
                uses_vcol = any(
                    n.type == "VERTEX_COLOR"
                    or (n.type == "ATTRIBUTE" and getattr(n, "attribute_name", "") in color_attrs)
                    for n in nodes
                )
                if uses_vcol and not has_tex_image:
                    vcol_cheat_mats.add(f"{obj.name}:{mat.name}")

    return {
        "character_mesh_count": len(char_meshes),
        "base_cage_polygons": base_polygons,
        "evaluated_render_triangles": evaluated_tris,
        "live_subsurf_objects_count": len(live_subsurf_objs),
        "missing_uv_major_meshes": sorted(missing_uv_major),
        "vertex_color_albedo_cheat_materials": sorted(vcol_cheat_mats),
    }


def inventory_path(blend_path: str) -> Path | None:
    if not blend_path:
        return None
    for cur in Path(blend_path).resolve().parents:
        cand = cur / "00_Acceptance" / "part_inventory.json"
        if cand.is_file():
            return cand
    return None


def audit_hair_garment_and_attachment_integrity(
    scene: bpy.types.Scene,
    meshes: list[bpy.types.Object],
    required_parts: list[str],
    max_float_gap_m: float = 0.045,
    max_skirt_flare_deg: float = 42.0,
    bindings: dict | None = None,
) -> dict[str, Any]:
    """Catch mid-skull cliff hair, raw unsmoothed origami hair strips, AddShader white-blob hair,
    >42-deg flying-saucer skirts, detached mid-air subparts (>45mm), and deleted canonical parts.
    """
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    char_meshes = [o for o in meshes if not is_env_mesh(o) and "outline" not in o.name.lower()]

    # 1. Hair structural & shader checks
    hair_all = [
        o
        for o in char_meshes
        if any(k in o.name.lower() for k in ("hair", "bang", "lock", "wave", "sideburn", "wisp", "cascade", "ahoge"))
        or any("hair" in c.name.lower() for c in o.users_collection)
    ]
    outer_strands = [
        o
        for o in hair_all
        if not any(skip in o.name.lower() for skip in ("ahoge", "scalp", "cap", "underlayer", "lining", "shadow"))
    ]

    z_bounds: dict[str, tuple[float, float]] = {}
    for o in outer_strands:
        ev = o.evaluated_get(depsgraph)
        me = ev.to_mesh()
        if me is not None and len(me.vertices) > 0:
            zs = [(ev.matrix_world @ v.co).z for v in me.vertices]
            z_bounds[o.name] = (min(zs), max(zs))
        if me is not None:
            ev.to_mesh_clear()

    z_crown = max((zb[1] for zb in z_bounds.values()), default=0.0)
    cliff_back_locks: list[str] = []
    unsmoothed_strands: list[str] = []
    add_shader_hair_mats: set[str] = set()

    for o in outer_strands:
        low = o.name.lower()
        if o.name in z_bounds:
            zmin, zmax = z_bounds[o.name]
            # Primary back/wave/shoulder locks reaching down >35cm from crown must originate near crown (<=32mm drop)
            if (
                any(k in low for k in ("back", "wave", "cascade", "shoulder"))
                and (z_crown - zmin) > 0.35
                and (z_crown - zmax) > 0.032
            ):
                cliff_back_locks.append(f"{o.name}(drop={round((z_crown - zmax) * 1000.0, 1)}mm)")

        has_smooth_mod = any(
            m.type in {"DATA_TRANSFER", "NORMAL_EDIT", "SUBSURF", "WEIGHTED_NORMAL"} and m.show_render
            for m in o.modifiers
        )
        if not has_smooth_mod:
            unsmoothed_strands.append(o.name)

        for slot in o.material_slots:
            mat = slot.material
            if mat and mat.node_tree and not any(s in mat.name.lower() for s in ("ink", "outline", "line")):
                active_types = {sock.node.type for sock, _ in surface(mat.node_tree, scene)}
                if "ADD_SHADER" in active_types and "EMISSION" in active_types:
                    add_shader_hair_mats.add(mat.name)

    # 2. Outer skirt flying-saucer flare check
    saucer_skirts: list[str] = []
    for o in char_meshes:
        low = o.name.lower()
        if any(k in low for k in ("c02", "outerskirt", "outer_skirt", "mainskirt", "main_skirt")):
            ev = o.evaluated_get(depsgraph)
            me = ev.to_mesh()
            if me is not None and len(me.vertices) >= 16:
                pts = np.asarray([(ev.matrix_world @ v.co)[:] for v in me.vertices], dtype=np.float64)
                zmin_s, zmax_s = float(pts[:, 2].min()), float(pts[:, 2].max())
                h_s = zmax_s - zmin_s
                if h_s > 0.08:
                    top_pts = pts[pts[:, 2] >= zmax_s - 0.02]
                    bot_pts = pts[pts[:, 2] <= zmin_s + 0.03]
                    if len(top_pts) >= 4 and len(bot_pts) >= 4:
                        r_top = float(np.median(np.hypot(top_pts[:, 0], top_pts[:, 1])))
                        r_bot = float(np.percentile(np.hypot(bot_pts[:, 0], bot_pts[:, 1]), 90))
                        flare_deg = math.degrees(math.atan2(max(0.0, r_bot - r_top), h_s))
                        if flare_deg > max_skirt_flare_deg:
                            saucer_skirts.append(f"{o.name}(flare={round(flare_deg, 1)}deg,H={round(h_s, 3)}m)")
            if me is not None:
                ev.to_mesh_clear()

    # 3. Detached floating mid-air mesh check (nearest surface distance to rest of character/props > 45mm)
    bvhs: dict[str, BVHTree] = {}
    samples: dict[str, list[Vector]] = {}
    for o in char_meshes:
        if any(fx in o.name.lower() for fx in ("particle", "fx_", "halo", "vfx")):
            continue
        ev = o.evaluated_get(depsgraph)
        me = ev.to_mesh()
        if me is not None and len(me.polygons) > 0:
            vs = [ev.matrix_world @ v.co for v in me.vertices]
            fs = [list(p.vertices) for p in me.polygons]
            bvhs[o.name] = BVHTree.FromPolygons(vs, fs)
            step = max(1, len(vs) // 72)
            samples[o.name] = vs[::step]
        if me is not None:
            ev.to_mesh_clear()

    floating_meshes: list[str] = []
    if len(bvhs) >= 2:
        for name, pts in samples.items():
            best_d = 999.0
            for other_name, tree in bvhs.items():
                if other_name == name:
                    continue
                for pt in pts:
                    _, _, _, dist = tree.find_nearest(pt)
                    if dist is not None and dist < best_d:
                        best_d = dist
                        if best_d <= max_float_gap_m:
                            break
                if best_d <= max_float_gap_m:
                    break
            if best_d > max_float_gap_m:
                floating_meshes.append(f"{name}(gap={round(best_d * 1000.0, 1)}mm)")

    # 4. Canonical part inventory anti-deletion check
    names = {o.name for o in char_meshes if o.visible_camera and len(o.data.polygons)}
    names.update(o.name for o in visible_objects(bpy.context.view_layer.layer_collection)
                 if o.type != "MESH" and not is_env_mesh(o))
    missing_parts = []
    for token in required_parts:
        targets = (bindings or {}).get(token)
        if targets:
            missing_parts.extend(sorted(targets - names))
        elif not any(legacy_match(token, name) for name in names):
            missing_parts.append(token)

    return {
        "z_crown_m": round(z_crown, 4),
        "outer_hair_strand_count": len(outer_strands),
        "mid_skull_cliff_hair_locks": sorted(cliff_back_locks),
        "unsmoothed_raw_hair_strands": sorted(unsmoothed_strands),
        "overexposed_add_shader_hair_materials": sorted(add_shader_hair_mats),
        "overflared_saucer_skirts": sorted(saucer_skirts),
        "detached_floating_meshes": sorted(floating_meshes),
        "checked_required_parts": required_parts,
        "deleted_or_missing_canonical_parts": sorted(missing_parts),
    }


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

    used_mats = {
        obj.material_slots[i].material for obj in meshes for i in {p.material_index for p in obj.data.polygons}
        if i < len(obj.material_slots) and obj.material_slots[i].material is not None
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
        active = list(surface(tree, scene))
        node_types = {sock.node.type for sock, _ in active}
        # A disconnected node or an arbitrary group name cannot protect a raw skin shader.
        has_toon = bool(node_types & {"SHADER_TO_RGB", "VALTORGB", "EMISSION"}) or any(
            sock.node.type == "REROUTE" and sock.node.label in {"TX.left", "TX.right", "TX.ramp"}
            for sock, _ in active
        ) or any(
            tag in group.node_tree.name.lower()
            for _, parents in active for group in parents for tag in ("mtoon", "npr", "toon", "anime")
        )
        if not has_toon:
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


def inspect_commercial_game_gaps(meshes: list[bpy.types.Object], check_micro=True) -> dict[str, Any]:
    """Diagnose commercial anime game quality gaps (Genshin / NTE / WuWa / Nyxie benchmark):
    1. Flat-shaded faceted meshes ('disco-ball bell / crumpled foil ornament' where polygons lack smooth shading).
    2. Main garments relying on a single sRGB albedo texture without Normal/Roughness/ID/MatCap data channels.
    3. Uniform untapered / untinted outlines (Solidify outline modifiers missing vertex_group tapering, or
       flat single-color outline materials without albedo texture color-tinting).
    """
    char_meshes = [o for o in meshes if not is_env_mesh(o) and "outline" not in o.name.lower()]
    flat_faceted_meshes: list[str] = []
    single_d_only_garments: list[str] = []
    untapered_outline_mods: list[str] = []
    untinted_outline_mats: set[str] = set()

    for obj in char_meshes:
        mesh: bpy.types.Mesh = obj.data
        n_polys = len(mesh.polygons)
        if n_polys >= 24:
            smooth_flags = [bool(p.use_smooth) for p in mesh.polygons]
            flat_ratio = 1.0 - (sum(smooth_flags) / n_polys)
            if flat_ratio > 0.50:
                flat_faceted_meshes.append(f"{obj.name}(flat={round(flat_ratio * 100)}%/{n_polys}f)")

        for mod in obj.modifiers:
            if mod.type == "SOLIDIFY" and (mod.use_flip_normals or "outline" in mod.name.lower() or "ink" in mod.name.lower()):
                if not getattr(mod, "vertex_group", ""):
                    untapered_outline_mods.append(f"{obj.name}:{mod.name}")

        low = obj.name.lower()
        is_main_garment = any(k in low for k in ("c01", "c02", "c03", "bodice", "skirt", "dress", "coat", "jacket", "corset"))
        used = {p.material_index for p in mesh.polygons}
        for index, slot in enumerate(obj.material_slots):
            if index not in used:
                continue
            mat = slot.material
            if mat is None or mat.node_tree is None:
                if is_main_garment and check_micro:
                    single_d_only_garments.append(f"{obj.name}:empty_{index}")
                continue
            mlow = mat.name.lower()
            nodes = [sock.node for sock, _ in surface(mat.node_tree, bpy.context.scene)]
            tex_nodes = [n for n in nodes if n.type == "TEX_IMAGE" and getattr(n, "image", None) is not None]

            if any(k in mlow for k in ("ink", "outline")):
                if len(tex_nodes) == 0:
                    untinted_outline_mats.add(mat.name)
                continue

            if is_main_garment and check_micro:
                # Diagnostic only. Gate 3+ proves each role separately.
                has_color = any(n.image.colorspace_settings.name == "sRGB" for n in tex_nodes)
                if not has_color or not any(data_image(n) for n in tex_nodes):
                    single_d_only_garments.append(f"{obj.name}:{mat.name}")

    return {
        "flat_shaded_disco_faceted_meshes": sorted(flat_faceted_meshes),
        "single_d_map_garments_missing_normal_or_p_data": sorted(set(single_d_only_garments)),
        "untapered_outline_modifiers_without_vertex_group": sorted(untapered_outline_mods),
        "untinted_solid_color_outline_materials": sorted(untinted_outline_mats),
        "front_bangs_and_dome_audit": inspect_front_bangs_and_dome_shape(char_meshes),
        "silhouette_trim_and_pose_audit": inspect_silhouette_trim_and_showcase_pose(char_meshes),
    }


def inspect_silhouette_trim_and_showcase_pose(char_meshes: list[bpy.types.Object]) -> dict[str, Any]:
    """Audit the 4 subtle silhouette/pose fidelity traps discovered in the 4th test post-mortem:
    1. Forehead tiara/diadem (A01) proportion vs face width & aspect ratio (preventing tiny round rings).
    2. Front shoulder straps parallel/overwide 'overalls' look (splay < 4.5 deg & width > 10 mm).
    3. Sheer chiffon/tulle streamers framed with opaque solid tube piping ('surfboard paddle veils').
    4. Showcase pose rigidity & local-vs-world bone axis bug (0.0 deg Hips/Spine/Legs soldier stance,
       or Head rotated in Yaw instead of true frontal World Roll tilt).
    """
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    issues: list[str] = []

    # Face width reference
    face_w = 0.25
    face_objs = [o for o in char_meshes if any(k in o.name.lower() for k in ("face", "head_skin", "脸"))]
    if face_objs:
        fe = max(face_objs, key=lambda o: len(o.data.vertices)).evaluated_get(deps)
        fme = fe.to_mesh()
        if fme and len(fme.vertices) > 0:
            fxs = [(fe.matrix_world @ v.co).x for v in fme.vertices]
            face_w = max(0.12, max(fxs) - min(fxs))
        if fme:
            fe.to_mesh_clear()

    # 1. Forehead Tiara / Crescent aspect & face-width ratio check
    tiara_crescents = [
        o
        for o in char_meshes
        if any(k in o.name.lower() for k in ("a01", "tiara", "diadem", "额冠", "月冠"))
        and any(k in o.name.lower() for k in ("crescent", "moon", "arc", "circlet", "main", "月"))
        and "little" not in o.name.lower()
    ]
    tiara_metrics: dict[str, Any] = {}
    if tiara_crescents:
        c_pts: list[Vector] = []
        for o in tiara_crescents:
            oe = o.evaluated_get(deps)
            me = oe.to_mesh()
            if me:
                c_pts.extend([oe.matrix_world @ v.co for v in me.vertices])
                oe.to_mesh_clear()
        if c_pts:
            cw = max(p.x for p in c_pts) - min(p.x for p in c_pts)
            ch = max(1e-4, max(p.z for p in c_pts) - min(p.z for p in c_pts))
            w_to_face = round(cw / face_w, 3)
            aspect_wh = round(cw / ch, 3)
            tiara_metrics = {"width_to_face_ratio": w_to_face, "frontal_aspect_w_over_h": aspect_wh}
            if w_to_face < 0.42 or aspect_wh < 1.65:
                issues.append(
                    f"undersized_or_circular_tiara_arc(W/FaceW={w_to_face}<0.42_or_W/H={aspect_wh}<1.65)"
                )

    # 2. Front Shoulder Straps parallel 'overalls' check
    strap_objs = [
        o
        for o in char_meshes
        if ("strap" in o.name.lower() or "肩带" in o.name.lower())
        and not any(k in o.name.lower() for k in ("滚边", "piping", "edge", "buckle", "shoe", "ankle"))
    ]
    strap_metrics: list[dict[str, Any]] = []
    for o in strap_objs:
        oe = o.evaluated_get(deps)
        me = oe.to_mesh()
        if not me or len(me.vertices) < 8:
            if me:
                oe.to_mesh_clear()
            continue
        pts = [oe.matrix_world @ v.co for v in me.vertices]
        oe.to_mesh_clear()
        # Isolate front chest-to-clavicle segment (front half of Y)
        y_mid = 0.5 * (min(p.y for p in pts) + max(p.y for p in pts))
        f_pts = [p for p in pts if p.y <= y_mid]
        if len(f_pts) >= 6:
            z_lo, z_hi = min(p.z for p in f_pts), max(p.z for p in f_pts)
            dz = z_hi - z_lo
            if dz >= 0.05:
                bot_band = [p for p in f_pts if p.z <= z_lo + 0.18 * dz]
                top_band = [p for p in f_pts if p.z >= z_hi - 0.18 * dz]
                mid_band = [p for p in f_pts if (z_lo + 0.40 * dz) <= p.z <= (z_lo + 0.60 * dz)]
                if bot_band and top_band and mid_band:
                    x_bot = sum(abs(p.x) for p in bot_band) / len(bot_band)
                    x_top = sum(abs(p.x) for p in top_band) / len(top_band)
                    splay_deg = round(math.degrees(math.atan2(abs(x_top - x_bot), dz)), 2)
                    width_mm = round((max(abs(p.x) for p in mid_band) - min(abs(p.x) for p in mid_band)) * 1000.0, 1)
                    strap_metrics.append({"name": o.name, "front_splay_deg": splay_deg, "width_mm": width_mm})
                    if splay_deg < 4.5 and width_mm > 9.5:
                        issues.append(
                            f"parallel_overwide_overalls_strap({o.name}:splay={splay_deg}deg<4.5,width={width_mm}mm>9.5)"
                        )

    # 3. Opaque solid tube piping welded onto sheer chiffon/tulle streamers
    piped_sheer_hits: list[str] = []
    for o in char_meshes:
        low = o.name.lower()
        if any(k in low for k in ("veil", "streamer", "tulle", "chiffon", "流纱", "飘纱", "透纱")) and any(
            p in low for p in ("滚边", "piping", "selvedge", "rim", "border")
        ):
            piped_sheer_hits.append(o.name)
    if piped_sheer_hits:
        issues.append(f"opaque_tube_piped_sheer_streamers({piped_sheer_hits[:6]})")

    # 4. World-space Showcase Pose contrapposto & true Head Roll vs Yaw check
    pose_metrics: dict[str, Any] = {}
    arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    if arms:
        arm = max(arms, key=lambda a: len(a.data.bones))
        if arm.data.pose_position == "POSE":
            def bone_world_vec(candidates: tuple[str, ...]) -> tuple[Vector | None, Vector | None]:
                for b in arm.data.bones:
                    blow = b.name.lower()
                    if any(blow == c or blow.endswith(c) for c in candidates):
                        pb = arm.pose.bones[b.name]
                        rest_v = (arm.matrix_world.to_3x3() @ (b.tail_local - b.head_local)).normalized()
                        pose_v = (arm.matrix_world @ pb.tail - arm.matrix_world @ pb.head).normalized()
                        return rest_v, pose_v
                return None, None

            _, head_pose_v = bone_world_vec(("j_bip_c_head", "head"))
            hips_rest_v, hips_pose_v = bone_world_vec(("j_bip_c_hips", "hips", "pelvis"))
            spine_rest_v, spine_pose_v = bone_world_vec(("j_bip_c_spine", "spine"))
            leg_l_rest, leg_l_pose = bone_world_vec(("j_bip_l_upperleg", "upperleg.l", "thigh.l", "upper_leg.l"))
            leg_r_rest, leg_r_pose = bone_world_vec(("j_bip_r_upperleg", "upperleg.r", "thigh.r", "upper_leg.r"))

            if head_pose_v is not None:
                # Frontal tilt (World Roll in X-Z plane)
                world_head_roll_deg = round(math.degrees(math.atan2(head_pose_v.x, max(1e-4, abs(head_pose_v.z)))), 2)
                pose_metrics["world_head_roll_deg"] = world_head_roll_deg
                # Also check Head pose bone local rotation magnitude to catch local-Y yaw vs world roll bug!
                for b in arm.data.bones:
                    if b.name.lower() in ("j_bip_c_head", "head"):
                        pb = arm.pose.bones[b.name]
                        rot_mag_deg = round(math.degrees(pb.rotation_quaternion.angle), 2)
                        pose_metrics["head_bone_local_rot_deg"] = rot_mag_deg
                        if rot_mag_deg >= 3.0 and abs(world_head_roll_deg) < 1.2:
                            issues.append(
                                f"head_tilt_local_axis_bug(local_rot={rot_mag_deg}deg_became_yaw,world_frontal_roll={world_head_roll_deg}deg)"
                            )

            deviations: list[float] = []
            for rv, pv in ((hips_rest_v, hips_pose_v), (spine_rest_v, spine_pose_v), (leg_l_rest, leg_l_pose), (leg_r_rest, leg_r_pose)):
                if rv is not None and pv is not None:
                    deviations.append(math.degrees(rv.angle(pv)))
            if len(deviations) >= 3:
                max_body_dev = round(max(deviations), 2)
                pose_metrics["max_torso_leg_contrapposto_deg"] = max_body_dev
                if max_body_dev < 0.8:
                    issues.append(
                        f"rigid_zero_contrapposto_soldier_pose(hips_spine_legs_max_angle={max_body_dev}deg<0.8)"
                    )

    return {
        "tiara_metrics": tiara_metrics,
        "strap_metrics": strap_metrics,
        "piped_sheer_streamers": piped_sheer_hits,
        "pose_metrics": pose_metrics,
        "issues": issues,
    }


def inspect_front_bangs_and_dome_shape(char_meshes: list[bpy.types.Object]) -> dict[str, Any]:
    """Quantitatively audit front bang tip height vs upper eyelash, front-to-back multi-layer ΔY
    overlap ('layer-over-layer'), and upper-dome vs mid-cheek width ratio (preventing square
    helmet heads and high-cropped rectangular bare foreheads).
    """
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()

    face_candidates = [o for o in char_meshes if any(k in o.name.lower() for k in ("face", "head_skin", "头", "脸"))]
    if not face_candidates:
        return {"evaluated": False}
    face = max(face_candidates, key=lambda o: len(o.data.vertices))
    fe = face.evaluated_get(deps)
    fme = fe.to_mesh()
    if fme is None or len(fme.vertices) == 0:
        return {"evaluated": False}

    f_pts = [fe.matrix_world @ v.co for v in fme.vertices]
    f_zmin, f_zmax = min(p.z for p in f_pts), max(p.z for p in f_pts)
    f_xmin, f_xmax = min(p.x for p in f_pts), max(p.x for p in f_pts)
    f_ymin, f_ymax = min(p.y for p in f_pts), max(p.y for p in f_pts)
    face_h = max(0.12, f_zmax - f_zmin)
    face_w = max(0.12, f_xmax - f_xmin)
    face_mid_y = 0.5 * (f_ymin + f_ymax)

    lash_zs: list[float] = []
    brow_zs: list[float] = []
    for idx, slot in enumerate(fe.material_slots):
        mlow = (slot.material.name.lower() if slot.material else "")
        if any(k in mlow for k in ("lash", "eyeline", "cilia", "iris", "eye")):
            for poly in fme.polygons:
                if poly.material_index == idx:
                    lash_zs.append((fe.matrix_world @ poly.center).z)
        elif "brow" in mlow:
            for poly in fme.polygons:
                if poly.material_index == idx:
                    brow_zs.append((fe.matrix_world @ poly.center).z)
    fe.to_mesh_clear()

    z_lash_top = max(lash_zs) if lash_zs else (f_zmin + 0.48 * face_h)
    z_brow_top = max(brow_zs) if brow_zs else (z_lash_top + 0.14 * face_h)

    hair_meshes = [
        o
        for o in char_meshes
        if (
            any(k in o.name.lower() for k in ("hair", "bang", "sweep", "sideburn", "split", "petal", "lock"))
            or any("hair" in c.name.lower() for c in o.users_collection)
        )
        and not any(
            s in o.name.lower()
            for s in ("a01", "a02", "tiara", "silver", "prism", "ahoge", "呆毛", "scalp", "lining", "underlay", "shadow", "back", "wind", "feather", "wave", "lilt")
        )
    ]
    if not hair_meshes:
        return {"evaluated": False}

    # Measure front-facing hair locks (in front of face_mid_y and within |X| <= 0.75 * face_w)
    bang_tip_zs: list[tuple[str, float, float]] = []  # (name, min_z, front_y_at_forehead)
    upper_dome_xs: list[float] = []
    mid_cheek_xs: list[float] = []

    z_upper_band_lo = z_lash_top + 0.32 * face_h
    z_upper_band_hi = z_lash_top + 0.50 * face_h
    z_mid_band_lo = z_lash_top - 0.12 * face_h
    z_mid_band_hi = z_lash_top + 0.16 * face_h
    z_forehead_lo = z_lash_top + 0.02 * face_h
    z_forehead_hi = z_lash_top + 0.28 * face_h

    for o in hair_meshes:
        oe = o.evaluated_get(deps)
        me = oe.to_mesh()
        if me is None or len(me.vertices) == 0:
            if me is not None:
                oe.to_mesh_clear()
            continue
        pts = [oe.matrix_world @ v.co for v in me.vertices]
        oe.to_mesh_clear()

        for p in pts:
            if p.y <= face_mid_y + 0.03 * face_h:
                if z_upper_band_lo <= p.z <= z_upper_band_hi:
                    upper_dome_xs.append(abs(p.x))
                if z_mid_band_lo <= p.z <= z_mid_band_hi:
                    mid_cheek_xs.append(abs(p.x))

        # Check if this mesh is a genuine front bang (overall lowest tip terminates above chin/mouth, not a long sideburn)
        overall_min_z = min(p.z for p in pts)
        fringe_pts = [
            p
            for p in pts
            if abs(p.x) <= 0.36 * face_w and p.y <= f_ymin + 0.32 * face_h and p.z >= f_zmin + 0.25 * face_h
        ]
        if len(fringe_pts) >= 6 and overall_min_z >= z_lash_top - 0.18 * face_h:
            min_z = min(p.z for p in fringe_pts)
            fore_ys = [p.y for p in fringe_pts if z_forehead_lo <= p.z <= z_forehead_hi]
            front_y = min(fore_ys) if fore_ys else min(p.y for p in fringe_pts)
            bang_tip_zs.append((o.name, min_z, front_y))

    issues: list[str] = []
    upper_w = float(np.percentile(upper_dome_xs, 95)) if len(upper_dome_xs) >= 8 else 0.0
    mid_w = float(np.percentile(mid_cheek_xs, 95)) if len(mid_cheek_xs) >= 8 else 0.0
    dome_squareness_ratio = round(upper_w / max(1e-4, mid_w), 3) if (upper_w > 0 and mid_w > 0) else 0.0

    # 1. Square helmet dome detection (upper temple width > 0.88 of mid-cheek hair width)
    if dome_squareness_ratio > 0.88:
        issues.append(
            f"boxy_square_helmet_dome(upper_to_mid_width_ratio={dome_squareness_ratio}>0.88)"
        )

    # 2. High-cropped bangs exposing bare rectangular forehead (any inner forehead bang stopping above lash_top, or central tip failing to drop >=18mm into eye zone)
    central_drops = [z_lash_top - mz for (_, mz, _) in bang_tip_zs]
    max_central_drop_mm = round(max(central_drops) * 1000.0, 1) if central_drops else 0.0
    high_cropped_locks = [f"{n}(Δlash=+{round((mz - z_lash_top)*1000, 1)}mm)" for (n, mz, _) in bang_tip_zs if mz > z_lash_top + 0.003 * face_h]
    if bang_tip_zs and (len(high_cropped_locks) >= 1 or max_central_drop_mm < 18.0):
        issues.append(
            f"high_cropped_forehead_bangs(above_lash={high_cropped_locks[:5]},max_center_drop_mm={max_central_drop_mm})"
        )

    # 3. Single-shell / weak front-to-back ΔY layering check across central bang locks
    layer_depth_span_mm = 0.0
    if len(bang_tip_zs) >= 2:
        ys = [fy for (_, _, fy) in bang_tip_zs]
        layer_depth_span_mm = round((max(ys) - min(ys)) * 1000.0, 2)
    elif len(bang_tip_zs) == 1:
        issues.append(f"single_monolithic_bang_slab_without_overlapping_layers({bang_tip_zs[0][0]})")

    return {
        "evaluated": True,
        "z_lash_top_m": round(z_lash_top, 4),
        "z_brow_top_m": round(z_brow_top, 4),
        "dome_upper_to_mid_width_ratio": dome_squareness_ratio,
        "front_bang_locks": [
            {"name": n, "tip_z_m": round(mz, 4), "above_lash_mm": round((mz - z_lash_top) * 1000.0, 1), "front_y_m": round(fy, 4)}
            for (n, mz, fy) in bang_tip_zs
        ],
        "bang_layer_depth_span_mm": layer_depth_span_mm,
        "issues": issues,
    }


def audit_proportion_bust_and_visor_gap(meshes: list[bpy.types.Object], blend_path: str) -> dict[str, Any]:
    """Catch 5th-test failure modes:
    1. Chibi/short-proportioned character (<= 4.9 heads) retaining unflattened adult VRoid F00 bust
       while squashing torso Z, producing grotesque horizontal shelf-breasts (bust_vs_rib > 18 mm).
    2. Visor-detached bangs or tiara pushed > 54 mm forward in front of actual forehead skin
       (escaping generic floating-mesh checks because subparts touch each other or crown root).
    3. Cross-workspace plagiarism clues in sibling build scripts (re-indexing coordinates from prior tests).
    """
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    char_meshes = [o for o in meshes if not is_env_mesh(o) and "outline" not in o.name.lower()]

    face_objs = [o for o in char_meshes if any(k in o.name.lower() for k in ("face", "head_skin", "脸"))]
    body_objs = [o for o in char_meshes if o.name.lower() in ("body", "素体") or "body" in o.name.lower()]
    if not face_objs or not body_objs:
        return {"evaluated": False, "hard_violations": [], "plagiarism_clues": []}

    fe = max(face_objs, key=lambda o: len(o.data.vertices)).evaluated_get(deps)
    be = max(body_objs, key=lambda o: len(o.data.vertices)).evaluated_get(deps)
    fme = fe.to_mesh()
    bme = be.to_mesh()
    if not fme or not bme or len(fme.vertices) == 0 or len(bme.vertices) == 0:
        if fme:
            fe.to_mesh_clear()
        if bme:
            be.to_mesh_clear()
        return {"evaluated": False, "hard_violations": [], "plagiarism_clues": []}

    fpts = [fe.matrix_world @ v.co for v in fme.vertices]
    bpts = [be.matrix_world @ v.co for v in bme.vertices]
    fe.to_mesh_clear()
    be.to_mesh_clear()

    fz0, fz1 = min(p.z for p in fpts), max(p.z for p in fpts)
    fh = max(0.12, fz1 - fz0)
    ch = max(fz1, max(p.z for p in bpts)) - min(p.z for p in bpts)
    heads_ratio = round(ch / fh, 2)

    hard_violations: list[str] = []

    # 1. Unflattened adult shelf-bust on <= 4.9-head character
    rib_ys = [p.y for p in bpts if (fz0 - 0.28 * ch) <= p.z <= (fz0 - 0.22 * ch) and abs(p.x) <= 0.08]
    bust_ys = [p.y for p in bpts if (fz0 - 0.16 * ch) <= p.z <= (fz0 - 0.05 * ch) and abs(p.x) <= 0.085]
    bust_vs_rib_mm = round((min(rib_ys) - min(bust_ys)) * 1000.0, 1) if (rib_ys and bust_ys) else 0.0
    if heads_ratio <= 4.9 and bust_vs_rib_mm > 18.0:
        hard_violations.append(
            f"unflattened_adult_shelf_bust_on_short_proportion_body(heads={heads_ratio}<=4.9,bust_overhang={bust_vs_rib_mm}mm>18.0mm)"
        )

    # 2. Forehead skin vs front bangs / tiara visor overhang gap
    fore_skin_ys = [p.y for p in fpts if (fz0 + 0.52 * fh) <= p.z <= (fz0 + 0.78 * fh) and abs(p.x) <= 0.045]
    y_skin = min(fore_skin_ys) if fore_skin_ys else 0.0
    tiara_max_gap_mm = 0.0
    if fore_skin_ys:
        for o in char_meshes:
            low = o.name.lower()
            if any(k in low for k in ("a01", "tiara", "diadem", "额冠", "月冠")) and any(
                k in low for k in ("crescent", "prism", "polar", "moon", "star")
            ):
                oe = o.evaluated_get(deps)
                me = oe.to_mesh()
                if me:
                    ays = [
                        (oe.matrix_world @ v.co).y
                        for v in me.vertices
                        if abs((oe.matrix_world @ v.co).x) <= 0.045
                    ]
                    oe.to_mesh_clear()
                    if ays:
                        tiara_max_gap_mm = max(tiara_max_gap_mm, round((y_skin - min(ays)) * 1000.0, 1))
        if tiara_max_gap_mm > 56.0:
            hard_violations.append(
                f"visor_detached_forehead_tiara_or_bangs(tiara_front_overhang_from_forehead_skin={tiara_max_gap_mm}mm>56.0mm)"
            )

    # 3. Cross-workspace plagiarism clue scan in local src/*.py
    plagiarism_clues: list[str] = []
    if blend_path:
        proj_root = Path(blend_path).resolve().parent.parent
        src_dir = proj_root / "src"
        if src_dir.is_dir():
            for pyf in sorted(src_dir.glob("*.py")):
                try:
                    txt = pyf.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                for pat in ("第四版", "第四次模型测试", "旧头包围盒", "../星月-", "..\\星月-"):
                    if pat in txt:
                        plagiarism_clues.append(f"{pyf.name}:contains('{pat}')")

    return {
        "evaluated": True,
        "heads_ratio": heads_ratio,
        "bust_vs_rib_overhang_mm": bust_vs_rib_mm,
        "tiara_forehead_overhang_mm": tiara_max_gap_mm,
        "hard_violations": hard_violations,
        "plagiarism_clues": plagiarism_clues,
    }


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-no-nails", action="store_true", help="Exempt character wearing full gloves and closed shoes")
    parser.add_argument("--min-cycles-samples", type=int, default=32, help="Minimum allowed Cycles sample count")
    parser.add_argument(
        "--max-tris",
        type=int,
        default=1_000_000,
        help="Maximum evaluated character triangles for first-edition high-poly budget (default: 1,000,000)",
    )
    parser.add_argument(
        "--require-parts",
        nargs="*",
        default=[],
        help="Canonical part tokens/prefixes that must exist in visible meshes (merged with 00_Acceptance/part_inventory.json)",
    )
    parser.add_argument("--max-float-gap-mm", type=float, default=45.0, help="Max allowed gap (mm) before a mesh is flagged as floating in mid-air")
    parser.add_argument("--max-skirt-flare-deg", type=float, default=42.0, help="Max allowed outer skirt flare half-angle in degrees")
    parser.add_argument(
        "--commercial-audit",
        action="store_true",
        help="Include commercial anime game benchmark gap diagnostics (flat-faceted ornaments, D-only garments, untinted/untapered outlines)",
    )
    parser.add_argument(
        "--strict-commercial",
        action="store_true",
        help="Treat commercial anime game benchmark gaps as strict exit-1 violations",
    )
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any anatomy or clay-look violation is found")
    parser.add_argument("--out", "--output", dest="out", type=Path, help="Optional JSON report path")
    parser.add_argument("--gate", choices=["Gate1", "Gate1.5", "Gate2", "Gate3", "Gate4", "Gate5", "Gate6"], default="Gate6")
    parser.add_argument("--shader-tier", choices=["Tier-Cel", "Tier-Micro"], default="Tier-Micro")
    args = parser.parse_args(argv)

    scene = bpy.context.scene
    meshes = [o for o in render_meshes(scene) if not all(c.name.startswith("ZZ_") for c in o.users_collection)]
    lock = inventory_path(bpy.data.filepath)
    inventory = read_unique(lock) if lock else {}
    auto_parts = inventory["required_parts"] if lock else []
    early = args.gate in ("Gate1", "Gate1.5", "Gate2", "Gate3")
    bindings = {}
    for item in inventory.get("plan", {}).get("items", []):
        if not early or item["due"] == "Gate2":
            bindings.setdefault(item["part"], set()).add(item["object"])
    if auto_parts and early:
        if not any(token.strip() for token in args.require_parts):
            parser.error("Use --require-parts for components due at this stage")
        auto_parts = []
    req_parts = sorted({*(p.strip() for p in args.require_parts if p.strip()), *auto_parts})

    fake_heads = detect_latlong_gaussian_fake_head(meshes)
    disjoint_limbs = detect_disjoint_limb_objects(meshes)
    nail_info = detect_nail_evidence(meshes)
    uv_poly_info = audit_uv_vertex_color_and_poly_budget(scene, meshes)
    integrity_info = audit_hair_garment_and_attachment_integrity(
        scene,
        meshes,
        required_parts=req_parts,
        max_float_gap_m=args.max_float_gap_mm / 1000.0,
        max_skirt_flare_deg=args.max_skirt_flare_deg,
        bindings=bindings,
    )
    shader_info = inspect_render_and_skin_shaders(scene, meshes)
    bust_visor_info = audit_proportion_bust_and_visor_gap(meshes, bpy.data.filepath)
    check_micro = args.shader_tier == "Tier-Micro" and args.gate not in ("Gate1", "Gate1.5", "Gate2")
    commercial_gaps = inspect_commercial_game_gaps(meshes, check_micro) if (args.commercial_audit or args.strict_commercial) else None

    violations: list[str] = []
    if fake_heads:
        summary = [
            f"{h['object']}(V={h['vertices']},b_edges={h['boundary_edges']},val4={h['valence4_ratio']},poles={h['high_degree_poles']})"
            for h in fake_heads
        ]
        violations.append(f"latlong_gaussian_fake_head({summary})")

    if len(disjoint_limbs) >= 2:
        violations.append(f"disjoint_primitive_limb_objects({len(disjoint_limbs)}:{disjoint_limbs[:10]})")

    has_nails = any(bool(v) for v in nail_info.values())
    if not has_nails and not args.allow_no_nails:
        violations.append("missing_fingernail_and_toenail_structures")

    if uv_poly_info["missing_uv_major_meshes"]:
        violations.append(f"missing_uv_layers_on_major_meshes({uv_poly_info['missing_uv_major_meshes'][:8]})")

    if uv_poly_info["vertex_color_albedo_cheat_materials"]:
        violations.append(f"vertex_color_albedo_cheat_without_uv_texture({uv_poly_info['vertex_color_albedo_cheat_materials'][:8]})")

    if uv_poly_info["evaluated_render_triangles"] > args.max_tris:
        violations.append(
            f"evaluated_triangle_budget_exceeded({uv_poly_info['evaluated_render_triangles']}>{args.max_tris})"
        )

    if integrity_info["mid_skull_cliff_hair_locks"]:
        violations.append(
            f"mid_skull_horizontal_cliff_hair({len(integrity_info['mid_skull_cliff_hair_locks'])}:{integrity_info['mid_skull_cliff_hair_locks'][:6]})"
        )

    n_strands = integrity_info["outer_hair_strand_count"]
    n_unsmoothed = len(integrity_info["unsmoothed_raw_hair_strands"])
    if n_unsmoothed:
        violations.append(
            f"unsmoothed_raw_polygon_hair_without_normal_proxy_or_subsurf({n_unsmoothed}/{n_strands}:{integrity_info['unsmoothed_raw_hair_strands'][:6]})"
        )

    if integrity_info["overexposed_add_shader_hair_materials"]:
        violations.append(
            f"overexposed_add_shader_hair_white_blob({integrity_info['overexposed_add_shader_hair_materials']})"
        )

    if integrity_info["overflared_saucer_skirts"]:
        violations.append(f"overflared_flying_saucer_skirt({integrity_info['overflared_saucer_skirts']})")

    if integrity_info["detached_floating_meshes"]:
        violations.append(f"detached_floating_mesh_in_midair({integrity_info['detached_floating_meshes']})")

    if integrity_info["deleted_or_missing_canonical_parts"]:
        violations.append(f"deleted_canonical_parts({integrity_info['deleted_or_missing_canonical_parts']})")

    if shader_info["engine"] == "CYCLES" and (shader_info["cycles_samples"] or 0) < args.min_cycles_samples:
        violations.append(f"low_sample_cycles_clay_blur(samples={shader_info['cycles_samples']}<{args.min_cycles_samples})")

    if shader_info["raw_pbr_clay_skin_materials"]:
        violations.append(f"raw_pbr_clay_skin_shader_without_npr_toon({shader_info['raw_pbr_clay_skin_materials']})")

    for hv in bust_visor_info.get("hard_violations") or []:
        violations.append(hv)
    if bust_visor_info.get("plagiarism_clues"):
        violations.append(f"cross_workspace_prior_model_plagiarism({bust_visor_info['plagiarism_clues'][:6]})")

    commercial_warnings: list[str] = []
    if commercial_gaps is not None:
        if commercial_gaps["flat_shaded_disco_faceted_meshes"]:
            commercial_warnings.append(f"flat_shaded_disco_faceted_meshes({commercial_gaps['flat_shaded_disco_faceted_meshes'][:8]})")
        if commercial_gaps["single_d_map_garments_missing_normal_or_p_data"]:
            commercial_warnings.append(
                f"single_d_map_garments_missing_normal_or_p_data({commercial_gaps['single_d_map_garments_missing_normal_or_p_data'][:8]})"
            )
        if commercial_gaps["untapered_outline_modifiers_without_vertex_group"]:
            commercial_warnings.append(
                f"untapered_outline_modifiers({len(commercial_gaps['untapered_outline_modifiers_without_vertex_group'])})"
            )
        if commercial_gaps["untinted_solid_color_outline_materials"]:
            commercial_warnings.append(
                f"untinted_solid_color_outline_materials({commercial_gaps['untinted_solid_color_outline_materials']})"
            )
        bang_audit = commercial_gaps.get("front_bangs_and_dome_audit") or {}
        for b_issue in bang_audit.get("issues") or []:
            commercial_warnings.append(b_issue)
        sil_pose_audit = commercial_gaps.get("silhouette_trim_and_pose_audit") or {}
        for sp_issue in sil_pose_audit.get("issues") or []:
            commercial_warnings.append(sp_issue)
        if args.strict_commercial:
            violations.extend(commercial_warnings)

    body_island_counts = {
        o.name: count_disconnected_skin_islands_in_object(o)
        for o in meshes
        if any(k in o.name.lower() for k in ("body", "hand", "foot", "toes"))
    }

    report = {
        "audit_signature": "anime-character-pipeline/anatomy-v2",
        "blend": bpy.data.filepath,
        "blend_sha256": digest(bpy.data.filepath) if bpy.data.filepath else None,
        "gate": args.gate, "tier": args.shader_tier, "required_parts": req_parts,
        "inventory_sha256": digest(lock) if lock else None,
        "visible_mesh_count": len(meshes),
        "max_evaluated_triangles_budget": args.max_tris,
        "latlong_gaussian_fake_heads": fake_heads,
        "disjoint_limb_objects": disjoint_limbs,
        "body_mesh_island_counts": body_island_counts,
        "nail_evidence": nail_info,
        "topology_uv_and_poly_budget": uv_poly_info,
        "hair_garment_and_attachment_audit": integrity_info,
        "proportion_bust_and_visor_audit": bust_visor_info,
        "render_and_skin_audit": shader_info,
        "commercial_game_benchmark_gaps": commercial_gaps,
        "commercial_warnings": commercial_warnings,
        "ok": len(violations) == 0,
        "violations": violations,
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[{'PASS' if report['ok'] else 'FAIL'}] {json.dumps(report, ensure_ascii=False)}", flush=True)
    if (args.strict or args.strict_commercial) and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
