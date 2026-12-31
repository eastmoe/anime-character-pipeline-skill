"""Shared texture roles, stage requirements and content-addressed QA evidence."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

# Logical role -> image node name and raw components. RGB is a color socket.
LAYOUT = {
    "base": "D.RGB", "paint": "D.A", "normal": "N.RG", "gloss": "N.B",
    "weave_mask": "N.A", "metal": "M.R", "rough": "M.G", "ao": "M.B", "id": "ID.R",
    "weave_normal": "WEAVE.RG", "groove": "WEAVE.B", "weave_rough": "WEAVE.A",
    "ramp": "RAMP.RGB", "cutout": "ALPHA.R", "matcap": "MATCAP.RGB", "shade": "SHADE.RGB",
    "hair_normal": "HN.RG", "hair_wide": "HN.BA", "band": "HM.R", "strand": "HM.A",
    "left": "Face_SDF.R", "right": "Face_SDF.G", "normal_area": "Face_SDF.B",
    "chin": "Face_SDF.A", "nose": "Face_HET.R", "line": "Face_HET.A",
    "rim": "Face_M.A", "lip": "Face_M.B", "blush": "Face_Tint.R", "frown": "Face_Tint.G",
    "eye_shade": "Eye_Shade.A",
}
KINDS = {"face", "eye", "garment", "hair", "other"}
CORE = {
    "face": "left right normal_area chin nose line rim blush",
    "garment": "paint normal metal rough ao gloss id matcap",
    "hair": "hair_normal hair_wide band strand",
}
FEATURES = {"weave": "weave_mask weave_normal groove weave_rough", "cutout": "cutout",
            "multicolor": "shade", "lip": "lip", "frown": "frown"}
STAGES = ["Gray Model", "Base Color", "Ramp + Face Shadow", "Shadow + AO + Weave",
          "Specular + MatCap + Hair", "Rim + Outline + Eyes", "Stage + Post"]


def shader_tier(value):
    tier = value.replace("（", " ").replace("(", " ").split()[0] if value.strip() else ""
    if tier not in ("Tier-Cel", "Tier-Micro"):
        raise ValueError(f"Unknown shader tier: {value}")
    return tier


def requirements(spec, tier):
    kind = spec["kind"]
    if kind not in KINDS:
        raise ValueError(f"Unknown material kind: {kind}")
    required = {"base"}
    if kind == "eye":
        required.add("eye_shade")
    if kind == "garment":
        required.add("ramp")
    if tier == "Tier-Micro":
        required.update(CORE.get(kind, "").split())
    for key in spec.get("features", []):
        required.update(FEATURES[key].split())
    required.update(spec.get("maps", {}))
    required.update(spec.get("equivalent", {}))
    if not required <= LAYOUT.keys():
        raise ValueError(f"Unknown roles: {required - LAYOUT.keys()}")
    return sorted(required)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def record(path):
    p = Path(path).resolve(strict=True)
    return {"path": str(p), "sha256": digest(p)}


def verify(item):
    path = Path(item["path"]).resolve(strict=True)
    if not path.is_file() or digest(path) != item["sha256"]:
        raise ValueError(f"Changed evidence: {path}")
    return path


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
