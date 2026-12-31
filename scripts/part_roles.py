"""Shared part semantics. Name fallback is for unclassified legacy assets only."""
import ast
import math
import re
from pathlib import Path

ROLES = {"hair", "hair_back", "bangs", "hair_cap", "accessory", "ribbon",
         "skirt", "garment", "face", "body", "forehead", "strap", "other"}
STYLES = {"tapered_dome", "layered_bangs", "lash_length", "wide_arc",
          "splayed_strap", "thin_edge", "head_roll", "contrapposto"}


def inventory_path(blend_path):
    if blend_path:
        for parent in Path(blend_path).resolve().parents:
            path = parent / "00_Acceptance/part_inventory.json"
            if path.is_file():
                return path


def role(obj, roles=None):
    if roles and obj.name in roles:
        return roles[obj.name]
    # Never inherit a collection name. Multiple roles commonly share a collection.
    name = re.sub(r"([a-z])([A-Z])", r"\1_\2", obj.name).lower()
    words = set(re.findall("[a-z]+", name))
    if words & {"petal", "pollen", "flower", "leaf", "clip", "pin", "band", "jewel", "ornament", "bow"} or re.search("发饰|发夹|发箍|花冠", name):
        return "accessory"
    if words & {"ribbon", "veil", "streamer", "sash", "tassel"} or re.search("飘带|流纱|长纱", name):
        return "ribbon"
    if words & {"bang", "bangs"} or ("hair" in words and "fringe" in words) or "刘海" in name:
        return "bangs"
    if words & {"hair", "lock", "locks", "sideburn", "ahoge", "wisp", "ponytail"} or re.search("头发|鬓|呆毛|后发|发束", name):
        if words & {"scalp", "cap", "underlayer", "lining", "shadow", "ahoge", "underlay"}:
            return "hair_cap"
        return "hair_back" if words & {"back", "cascade", "wave", "shoulder"} or "后发" in name else "hair"
    if words & {"skirt", "petticoat", "outerskirt", "mainskirt"} or "裙" in name:
        return "skirt"
    if words & {"dress", "coat", "corset", "jacket", "bodice"}:
        return "garment"
    if "face" in words or "head_skin" in name or "脸" in name:
        return "face"
    if "body" in words or "素体" in name:
        return "body"
    if words & {"tiara", "diadem"} or "额冠" in name:
        return "forehead"
    return "other"


def validate_roles(plan, names):
    roles = plan.get("roles", {})
    if not isinstance(roles, dict) or not roles.keys() <= names or not set(roles.values()) <= ROLES:
        raise ValueError("Map exact registered object names to known roles")
    style = plan.get("style", {})
    if not isinstance(style, dict) or not style.keys() <= STYLES or any(
            not isinstance(v, str) or not v.strip() for v in style.values()):
        raise ValueError("Give a reference basis for each selected style diagnostic")
    if "skirt_flare" in plan:
        spec = plan["skirt_flare"]
        if not (type(spec["degrees"]) in (int, float) and 0 < spec["degrees"] < 90 and isinstance(spec["basis"], str) and spec["basis"].strip()):
            raise ValueError("Specify measured skirt flare and reference basis")
    limits = plan.get("proportions", {})
    if limits:
        if not (limits.keys() <= {"basis", "forehead_mm", "torso_mm", "short_heads"}
                and isinstance(limits.get("basis"), str) and limits["basis"].strip()
                and all(type(v) in (int, float) and math.isfinite(v) and v > 0
                        for k, v in limits.items() if k != "basis")):
            raise ValueError("Expected positive proportion limits with a design basis")
    if "covered_nails" in plan and not (isinstance(plan["covered_nails"], str) and plan["covered_nails"].strip()):
        raise ValueError("Explain complete nail coverage")
    for item in plan["items"]:
        if "nail" in item and (item["nail"] is not True or not ("faces" in item or "material" in item)
                               or item["due"] != "Gate2"):
            raise ValueError("Bind nails to a real face or material region due by Gate2")


def external_model_sources(root):
    """Flag literal model imports escaping this project, independent of project names."""
    clues = []
    root = Path(root).resolve()
    for src in sorted((root / "src").rglob("*.py")):
        try:
            code = ast.parse(src.read_text(encoding="utf-8-sig"))
        except (SyntaxError, UnicodeError, OSError):
            continue
        for node in ast.walk(code):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            value = node.value.replace(chr(92), "/")
            if not value.lower().endswith((".blend", ".vrm", ".pmx", ".fbx", ".glb", ".obj", ".gltf")):
                continue
            if not (value.startswith(("/", "../")) or re.match(r"^[a-zA-Z]:/", value)):
                continue
            if not (root / value).resolve().is_relative_to(root):
                clues.append(f"{src.name}:{node.lineno} external model {value}")
    return clues
