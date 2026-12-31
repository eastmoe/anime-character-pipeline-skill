"""Read-only Late-Stage Hair & Garment Physics Readiness & Dual-State Auditor (Blender headless).

Audits four critical production physics dimensions at Gate 6:
  1. Dual-State Hair Separation (Gravity-Settled Rest Master vs Splash Showcase Pose):
     - Detects long outer hair locks whose REST bind geometry is permanently frozen in an
       anti-gravity horizontal wind-blown splay (>40 deg sideways), which causes SpringBone,
       Blender Cloth, or Neural solvers (e.g., NeDO) to treat sideways flying hair as stiff wire.
     - Detects split-rigging defects where half of the long outer hair has dynamic bone chains
       while sibling outer hair locks are 100% rigidly welded to Head (tearing apart on motion).
  2. Skirt & Trailing Ribbon Secondary Physics Coverage:
     - Verifies multi-layer skirts/petticoats have multi-sector dynamic chains (>=6 sectors,
       >=3 segments recommended) or a unified Cloth Proxy + Surface Deform cage.
     - Flags long trailing ribbons/silks/veils (>14 cm) left 100% rigid on Head/Hand/Weapon.
  3. Skinning & Realtime Export Hygiene (VRM 1.0 / Unity / UE):
     - Checks zero-length degenerate bones, unnormalized vertex weights, >4 bone influences
       per vertex, Head->Spine/Chest anti-sweep long-hair parenting, and collider coverage.
  4. Offline Cloth Proxy & Neural Solver (NeDO) Manifold / Anti-Double-Drive Guard:
     - Blocks direct Cloth/SoftBody on high-poly/Solidify/Outline render meshes.
     - Blocks double-driving the same degree of freedom with both dynamic bone chains and Cloth.
     - Validates Cloth Proxy manifold quality (zero-area slivers, loose verts, Pin group,
       and Surface Deform binding) required by Blender Cloth and NeDO (zhojyu/nedo).

Usage:
  blender -b --factory-startup --disable-autoexec character.blend --python-exit-code 1 \
    -P scripts/audit_physics_readiness.py -- --strict --strict-game --out checks/physics_audit.json
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from texture_contract import digest, read
from part_roles import inventory_path, role
from mathutils import Vector

CORE_HUMANOID_RE = re.compile(
    r"(^root$|hips|pelvis|spine|chest|upper_?chest|neck|^head$|j_bip_c_|j_bip_[lr]_(shoulder|upperarm|lowerarm|hand|upperleg|lowerleg|foot|toe)|"
    r"shoulder|upper_?arm|forearm|lower_?arm|^hand|thigh|upper_?leg|shin|calf|lower_?leg|^foot|^toe|"
    r"thumb|index|middle|ring|little|pinky|eye|jaw|tongue|tooth|teeth|weapon|staff|wand_root)",
    re.IGNORECASE,
)
HEAD_ONLY_RE = re.compile(r"(^head$|j_bip_c_head|j_bip_c_neck|^neck$|头|颈)", re.IGNORECASE)
RIGID_PROP_BONE_RE = re.compile(
    r"(^head$|j_bip_c_head|hand|wrist|weapon|staff|wand_root|arm|hips|spine|chest)",
    re.IGNORECASE,
)

HAIR_SKIP_SHORT_RE = re.compile(
    r"(scalp|cap|lining|underlay|crown\s*lining|base|ahoge|呆毛|brow|lash|shadow|outline|ink)",
    re.IGNORECASE,
)
RIBBON_NAME_RE = re.compile(
    r"(ribbon|silk|veil|sash|streamer|tassel|tail_ribbon|trailing|飘带|丝带|纱带|长纱|垂带|绶带)",
    re.IGNORECASE,
)
RIBBON_RIGID_PART_RE = re.compile(
    r"(knot|bow_center|pin|clip|star|ring|buckle|gem|滚边|小滚边|结心|底座|卡扣)",
    re.IGNORECASE,
)
PROXY_NAME_RE = re.compile(
    r"(proxy|cage|collider|envelope|normal_cage|fit\s*•|backup|zz_|shadow|floor|backdrop|horizon)",
    re.IGNORECASE,
)


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=None, help="Optional JSON output report path")
    ap.add_argument(
        "--max-rest-splay-deg",
        type=float,
        default=40.0,
        help="Maximum allowed rest-pose horizontal splay angle (deg) for long dynamic hair in game/physics master",
    )
    ap.add_argument(
        "--min-long-hair-drop",
        type=float,
        default=0.18,
        help="Minimum 3D span (m) to classify an outer hair sheet as a long/medium lock requiring physics audit",
    )
    ap.add_argument(
        "--min-ribbon-span",
        type=float,
        default=0.14,
        help="Minimum 3D span (m) to classify a trailing ribbon/veil mesh as requiring secondary physics",
    )
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero on structural physics defects (split hair rig, direct high-poly cloth, double drive, degenerate bones)",
    )
    ap.add_argument(
        "--strict-game",
        action="store_true",
        help="Also enforce game/VRM rest-pose gravity settlement (fail if rest hair splays > max-rest-splay-deg or >4 bone weights exceed 2%%)",
    )
    return ap.parse_args(argv)


def is_render_visible_mesh(obj: bpy.types.Object) -> bool:
    if obj.type != "MESH" or obj.hide_render:
        return False
    if PROXY_NAME_RE.search(obj.name):
        return False
    for col in obj.users_collection:
        if col.hide_render or PROXY_NAME_RE.search(col.name):
            return False
    return len(obj.data.vertices) > 0


def is_secondary_dynamic_bone(bone_name: str) -> bool:
    if CORE_HUMANOID_RE.search(bone_name):
        return False
    return True


def mesh_world_rest_vertices(obj: bpy.types.Object) -> list[Vector]:
    mw = obj.matrix_world
    return [mw @ v.co for v in obj.data.vertices]


def active_deforming_vertex_groups(obj: bpy.types.Object, arm_bones: set[str]) -> dict[str, float]:
    totals: dict[str, float] = {}
    idx_to_name = {g.index: g.name for g in obj.vertex_groups if g.name in arm_bones}
    if not idx_to_name:
        return totals
    for v in obj.data.vertices:
        for g in v.groups:
            bname = idx_to_name.get(g.group)
            if bname and g.weight > 1e-4:
                totals[bname] = totals.get(bname, 0.0) + g.weight
    return totals


def has_proxy_physics_driver(obj: bpy.types.Object) -> bool:
    for m in obj.modifiers:
        if m.type in {"CLOTH", "SOFT_BODY", "SURFACE_DEFORM", "MESH_DEFORM"} and m.show_render:
            return True
    return False


def main() -> int:
    args = parse_args()
    lock = inventory_path(bpy.data.filepath)
    roles = read(lock).get("plan", {}).get("roles", {}) if lock else {}
    hard_failures: list[str] = []
    warnings: list[str] = []

    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    primary_arm = max(armatures, key=lambda a: len(a.data.bones)) if armatures else None
    arm_bones: set[str] = {b.name for b in primary_arm.data.bones} if primary_arm else set()

    # Estimate character height for proportional thresholds
    vis_meshes = [o for o in bpy.data.objects if is_render_visible_mesh(o)]
    all_z: list[float] = []
    for o in vis_meshes:
        for co in mesh_world_rest_vertices(o):
            all_z.append(co.z)
    char_height = (max(all_z) - min(all_z)) if all_z else 1.4
    scale_ratio = max(0.65, min(1.5, char_height / 1.35))
    long_hair_span_thresh = args.min_long_hair_drop * scale_ratio
    ribbon_span_thresh = args.min_ribbon_span * scale_ratio

    # 1. Dual-State Hair Audit (Rest Splay vs Dynamic Rigging Consistency)
    long_hair_records: list[dict[str, Any]] = []
    rigged_long_hair: list[str] = []
    rigid_long_hair: list[str] = []
    splayed_rest_hair: list[dict[str, Any]] = []

    for obj in sorted(vis_meshes, key=lambda x: x.name):
        if role(obj, roles) not in {"hair", "hair_back", "bangs"} or (
                obj.name not in roles and HAIR_SKIP_SHORT_RE.search(obj.name)):
            continue
        pts = mesh_world_rest_vertices(obj)
        if len(pts) < 12:
            continue
        zs = [p.z for p in pts]
        xs = [p.x for p in pts]
        ys = [p.y for p in pts]
        z_max, z_min = max(zs), min(zs)
        drop_z = z_max - z_min
        span_x = max(xs) - min(xs)
        span_y = max(ys) - min(ys)
        diag_3d = math.sqrt(drop_z * drop_z + span_x * span_x + span_y * span_y)
        max_abs_x = max(abs(min(xs)), abs(max(xs)))

        # Distinguish genuine long/outer locks from compact bangs encircling the forehead
        if diag_3d < long_hair_span_thresh or (drop_z < 0.24 * scale_ratio and max_abs_x < 0.17 * scale_ratio):
            continue

        # Root centroid (top 10% Z) vs Tip centroid (bottom 15% Z or outer 15% radial)
        top_cut = z_max - 0.12 * max(drop_z, 0.05)
        root_pts = [p for p in pts if p.z >= top_cut]
        root_c = sum(root_pts, Vector((0.0, 0.0, 0.0))) / max(1, len(root_pts))
        dist_sorted = sorted(pts, key=lambda p: (p - root_c).length, reverse=True)
        tip_pts = dist_sorted[: max(3, len(pts) // 8)]
        tip_c = sum(tip_pts, Vector((0.0, 0.0, 0.0))) / len(tip_pts)

        vec = tip_c - root_c
        horiz_out = abs(vec.x)  # lateral anti-gravity splay
        vert_down = max(1e-4, -vec.z) if vec.z < 0 else 1e-4
        lateral_splay_deg = round(math.degrees(math.atan2(horiz_out, vert_down)), 2)

        vg_weights = active_deforming_vertex_groups(obj, arm_bones)
        sec_bones = sorted([b for b in vg_weights if is_secondary_dynamic_bone(b)])
        proxy_driven = has_proxy_physics_driver(obj)
        is_dynamic = bool(sec_bones or proxy_driven)

        has_showcase_sk = bool(
            obj.data.shape_keys
            and len(obj.data.shape_keys.key_blocks) > 1
        )
        rec = {
            "name": obj.name,
            "verts": len(pts),
            "drop_z_m": round(drop_z, 3),
            "max_abs_x_m": round(max_abs_x, 3),
            "lateral_splay_deg": lateral_splay_deg,
            "is_dynamic": is_dynamic,
            "secondary_bones": sec_bones[:6],
            "proxy_driven": proxy_driven,
            "has_shape_keys": has_showcase_sk,
        }
        long_hair_records.append(rec)

        if is_dynamic:
            rigged_long_hair.append(obj.name)
        else:
            # Short cheek-framing bangs/sideburns/ringlets (<0.32m drop & <0.24m reach) legitimately
            # stay on Head to protect eyes/cheeks; genuinely long over-shoulder or wide-splayed locks
            # (>=0.32m drop or >=0.24m lateral reach) MUST NOT be left 100% rigid alongside dynamic locks!
            if drop_z >= 0.32 * scale_ratio or max_abs_x >= 0.24 * scale_ratio:
                rigid_long_hair.append(f"{obj.name}(drop={drop_z:.2f}m,|X|={max_abs_x:.2f}m)")

        if lateral_splay_deg > args.max_rest_splay_deg and max_abs_x > 0.24 * scale_ratio:
            splayed_rest_hair.append(rec)

    if rigged_long_hair and rigid_long_hair:
        msg = (
            f"split_rigged_vs_rigid_long_hair: {len(rigged_long_hair)} long hair locks have physics chains "
            f"while {len(rigid_long_hair)} sibling outer long locks ({rigid_long_hair[:6]}) are 100% rigid on Head "
            f"— hair will tear apart into frozen vs falling halves during motion!"
        )
        hard_failures.append(msg)
    elif not rigged_long_hair and len(rigid_long_hair) >= 2:
        warnings.append(
            f"all_long_hair_unrigged: {len(rigid_long_hair)} long hair meshes ({rigid_long_hair[:6]}) have zero secondary physics bones or cloth proxies."
        )

    has_multiple_actions = len(bpy.data.actions) >= 2
    if splayed_rest_hair:
        splay_names = [f"{r['name']}({r['lateral_splay_deg']}°)" for r in splayed_rest_hair[:6]]
        splay_msg = (
            f"frozen_antigravity_rest_hair: {len(splayed_rest_hair)} long hair meshes have REST bind geometry "
            f"splayed >{args.max_rest_splay_deg}° sideways ({splay_names}). Physics solvers treat REST as zero-strain "
            f"equilibrium; relax REST to gravity-settled drape and store wind-blown splash pose in a Showcase Action/ShapeKey."
        )
        if args.strict_game:
            hard_failures.append(splay_msg)
        else:
            warnings.append(splay_msg)

    # 2. Trailing Ribbons & Multi-Layer Skirt Physics Coverage
    rigid_ribbons: list[str] = []
    dynamic_ribbons: list[str] = []
    skirt_records: list[dict[str, Any]] = []

    for obj in sorted(vis_meshes, key=lambda x: x.name):
        if (roles.get(obj.name) == "ribbon" or (obj.name not in roles and RIBBON_NAME_RE.search(obj.name)
                                                and not RIBBON_RIGID_PART_RE.search(obj.name))):
            pts = mesh_world_rest_vertices(obj)
            zs = [p.z for p in pts]
            xs = [p.x for p in pts]
            ys = [p.y for p in pts]
            diag = math.sqrt((max(xs) - min(xs)) ** 2 + (max(ys) - min(ys)) ** 2 + (max(zs) - min(zs)) ** 2)
            if diag >= ribbon_span_thresh:
                vg_weights = active_deforming_vertex_groups(obj, arm_bones)
                sec_bones = [b for b in vg_weights if is_secondary_dynamic_bone(b)]
                if sec_bones or has_proxy_physics_driver(obj):
                    dynamic_ribbons.append(obj.name)
                else:
                    rigid_ribbons.append(f"{obj.name}(span={diag:.2f}m)")

        if role(obj, roles) == "skirt":
            pts = mesh_world_rest_vertices(obj)
            zs = [p.z for p in pts]
            drop = max(zs) - min(zs)
            if drop >= 0.14 * scale_ratio:
                vg_weights = active_deforming_vertex_groups(obj, arm_bones)
                sec_bones = sorted([b for b in vg_weights if is_secondary_dynamic_bone(b)])
                skirt_records.append(
                    {
                        "name": obj.name,
                        "verts": len(pts),
                        "drop_z_m": round(drop, 3),
                        "secondary_bone_count": len(sec_bones),
                        "proxy_driven": has_proxy_physics_driver(obj),
                        "sample_bones": sec_bones[:8],
                    }
                )

    if rigid_ribbons:
        rib_msg = (
            f"unrigged_trailing_ribbons: {len(rigid_ribbons)} long trailing ribbons/silks lack secondary physics "
            f"chains or cloth deformers ({rigid_ribbons[:6]})."
        )
        if args.strict_game:
            hard_failures.append(rib_msg)
        else:
            warnings.append(rib_msg)

    for sk in skirt_records:
        if not sk["proxy_driven"] and sk["secondary_bone_count"] < 16:
            warnings.append(
                f"under_segmented_skirt_rig: '{sk['name']}' has only {sk['secondary_bone_count']} secondary skirt bones "
                f"and no Cloth/SurfaceDeform proxy (recommend >=8 radial chains x 3-4 segments [24-32 bones] or unified Cloth/NeDO Proxy Cage)."
            )

    # 3. Armature Chain Topology, Weights Hygiene & Head->Spine Anti-Sweep Check
    zero_len_bones: list[str] = []
    head_parented_long_hair_chains = 0
    spine_parented_long_hair_chains = 0
    vrm_spring_info: dict[str, Any] = {"present": False, "spring_chains": 0, "colliders": 0}

    if primary_arm:
        for b in primary_arm.data.bones:
            blen = (b.tail_local - b.head_local).length
            if blen < 1e-4:
                zero_len_bones.append(b.name)
            if is_secondary_dynamic_bone(b.name) and b.parent and not is_secondary_dynamic_bone(b.parent.name):
                # Root of a secondary chain: check if it's a long hair chain
                chain_len = blen
                cur = b
                while cur.children:
                    cur = cur.children[0]
                    chain_len += (cur.tail_local - cur.head_local).length
                if chain_len >= 0.28 * scale_ratio and (
                    "hair" in b.name.lower() or "lock" in b.name.lower() or "wind" in b.name.lower()
                ):
                    if HEAD_ONLY_RE.search(b.parent.name):
                        head_parented_long_hair_chains += 1
                    else:
                        spine_parented_long_hair_chains += 1

        if hasattr(primary_arm.data, "vrm_addon_extension"):
            sb1 = getattr(primary_arm.data.vrm_addon_extension, "spring_bone1", None)
            if sb1 is not None:
                vrm_spring_info = {
                    "present": True,
                    "spring_chains": len(sb1.springs),
                    "colliders": len(sb1.colliders),
                    "collider_groups": len(sb1.collider_groups),
                }

    if zero_len_bones:
        hard_failures.append(f"degenerate_zero_length_bones: {zero_len_bones[:10]}")

    if head_parented_long_hair_chains > 0 and spine_parented_long_hair_chains == 0:
        warnings.append(
            f"long_hair_100pct_head_parented: all {head_parented_long_hair_chains} over-shoulder hair chains parent directly "
            f"to Head instead of Chest/Spine with neck-shoulder gradient weights (increases arm/wand sweeping on 45° head turn)."
        )

    total_skinned_verts = 0
    over4_verts = 0
    unnorm_verts = 0
    for obj in vis_meshes:
        has_arm_mod = any(m.type == "ARMATURE" and m.object == primary_arm for m in obj.modifiers)
        if not has_arm_mod or not arm_bones:
            continue
        valid_g = {g.index for g in obj.vertex_groups if g.name in arm_bones}
        for v in obj.data.vertices:
            ws = [g.weight for g in v.groups if g.group in valid_g and g.weight > 1e-4]
            if not ws:
                continue
            total_skinned_verts += 1
            if len(ws) > 4:
                over4_verts += 1
            if abs(sum(ws) - 1.0) > 0.025:
                unnorm_verts += 1

    over4_ratio = round(over4_verts / max(1, total_skinned_verts), 5)
    unnorm_ratio = round(unnorm_verts / max(1, total_skinned_verts), 5)
    if over4_ratio > 0.02:
        msg = f"over_4_bone_influences: {over4_verts}/{total_skinned_verts} ({over4_ratio*100:.2f}%) vertices exceed 4 bone weights (VRM/Unity/UE truncation risk)."
        if args.strict_game:
            hard_failures.append(msg)
        else:
            warnings.append(msg)
    if unnorm_ratio > 0.05:
        warnings.append(
            f"unnormalized_skin_weights: {unnorm_verts}/{total_skinned_verts} ({unnorm_ratio*100:.2f}%) vertices have weight sum != 1.0."
        )

    # 4. Cloth Proxy & Neural Solver (NeDO) Manifold / Anti-Double-Drive Audit
    cloth_proxy_reports: list[dict[str, Any]] = []
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        mod_types = [m.type for m in obj.modifiers]
        has_cloth = "CLOTH" in mod_types or "SOFT_BODY" in mod_types
        has_sdef = "SURFACE_DEFORM" in mod_types or "MESH_DEFORM" in mod_types

        if has_cloth:
            v_count = len(obj.data.vertices)
            has_solidify = "SOLIDIFY" in mod_types
            pin_vg = ""
            for m in obj.modifiers:
                if m.type == "CLOTH":
                    pin_vg = m.settings.vertex_group_mass or ""
            # Check zero-area degenerate polygons & loose vertices
            zero_area_polys = sum(1 for p in obj.data.polygons if p.area < 1e-9)
            used_v: set[int] = set()
            for e in obj.data.edges:
                used_v.add(e.vertices[0])
                used_v.add(e.vertices[1])
            loose_verts = v_count - len(used_v)

            if is_render_visible_mesh(obj) and (v_count > 25000 or has_solidify):
                hard_failures.append(
                    f"raw_highpoly_direct_cloth: '{obj.name}' (V={v_count}, solidify={has_solidify}) runs CLOTH/SOFT_BODY "
                    f"directly on a render mesh instead of a clean single-layer manifold Cloth Proxy + Surface Deform!"
                )
            if not pin_vg:
                hard_failures.append(
                    f"cloth_missing_pin_group: '{obj.name}' has CLOTH/SOFT_BODY without a Pin vertex group (will fall off body under gravity)."
                )
            if zero_area_polys > 0 or loose_verts > 0:
                warnings.append(
                    f"cloth_proxy_mesh_hygiene: '{obj.name}' has zero_area_polys={zero_area_polys}, loose_verts={loose_verts} "
                    f"(clean manifold triangulation required for stable Blender Cloth / NeDO DAT collision truncation)."
                )
            cloth_proxy_reports.append(
                {
                    "name": obj.name,
                    "verts": v_count,
                    "pin_group": pin_vg,
                    "zero_area_polys": zero_area_polys,
                    "loose_verts": loose_verts,
                }
            )

        if has_sdef:
            for m in obj.modifiers:
                if m.type == "SURFACE_DEFORM" and not m.is_bound:
                    hard_failures.append(f"unbound_surface_deform: '{obj.name}' modifier '{m.name}' is NOT bound!")
            vg_weights = active_deforming_vertex_groups(obj, arm_bones)
            sec_bones = [b for b in vg_weights if is_secondary_dynamic_bone(b)]
            if sec_bones:
                hard_failures.append(
                    f"double_driven_freedom_conflict: '{obj.name}' is driven by BOTH Surface/Mesh Deform AND secondary "
                    f"dynamic bones ({sec_bones[:5]}), causing double displacement!"
                )

    report = {
        "audit_signature": "anime-character-pipeline/physics-v3",
        "inventory_sha256": digest(lock) if lock else None,
        "blend_file": bpy.data.filepath,
        "blend_sha256": digest(bpy.data.filepath) if bpy.data.filepath else None,
        "character_height_m": round(char_height, 3),
        "actions_in_file": [a.name for a in bpy.data.actions],
        "dual_state_action_ready": has_multiple_actions,
        "armature": primary_arm.name if primary_arm else None,
        "vrm_spring_bone": vrm_spring_info,
        "hair_physics": {
            "total_long_hair_meshes": len(long_hair_records),
            "dynamically_rigged_count": len(rigged_long_hair),
            "rigid_head_only_count": len(rigid_long_hair),
            "rigid_head_only_names": rigid_long_hair,
            "splayed_rest_count": len(splayed_rest_hair),
            "splayed_rest_meshes": [
                {"name": r["name"], "lateral_splay_deg": r["lateral_splay_deg"], "max_abs_x_m": r["max_abs_x_m"]}
                for r in splayed_rest_hair
            ],
            "head_parented_long_chains": head_parented_long_hair_chains,
            "spine_parented_long_chains": spine_parented_long_hair_chains,
        },
        "garment_and_ribbon_physics": {
            "dynamic_ribbons": dynamic_ribbons,
            "unrigged_trailing_ribbons": rigid_ribbons,
            "skirts": skirt_records,
            "cloth_proxies": cloth_proxy_reports,
        },
        "skin_weight_hygiene": {
            "total_skinned_vertices": total_skinned_verts,
            "over_4_influences_ratio": over4_ratio,
            "unnormalized_ratio": unnorm_ratio,
            "zero_length_bones": zero_len_bones,
        },
        "hard_failures": hard_failures,
        "warnings": warnings,
        "status": "FAIL" if hard_failures else ("WARN" if warnings else "PASS"),
    }

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(report, indent=2, ensure_ascii=False))

    if hard_failures and (args.strict or args.strict_game):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
