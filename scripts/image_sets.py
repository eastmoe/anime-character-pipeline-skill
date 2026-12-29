"""Inventory local images and separate fitting and withheld drawing families."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple


class Sheet(NamedTuple):
    file: str
    sha256: str
    family: str
    role: str
    source: str
    outfit: str
    mirror: str
    pose: str
    scope: str


IMAGES = frozenset({".png", ".jpeg", ".jpg", ".webp", ".avif", ".bmp", ".tif", ".tiff", ".heic", ".gif"})
ROLES = frozenset({"fit", "support", "holdout", "skip"})


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        state = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            state.update(chunk)
        return state.hexdigest()


def image_path(root: Path, name: str) -> Path:
    if Path(name).is_absolute():
        raise ValueError(f"Expected a relative image path: {name!r}")
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or path.suffix.lower() not in IMAGES or not path.is_file():
        raise ValueError(f"Not a supported image within {root}: {name!r}")
    return path


def scan(root: Path) -> tuple[Sheet, ...]:
    files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                   if p.is_file() and p.suffix.lower() in IMAGES)
    if not files:
        raise ValueError(f"No candidate images found in {root}")
    result: list[Sheet] = []
    seen: dict[str, str] = {}
    for name in files:
        key = digest(image_path(root, name))
        role = "skip" if key in seen else "review"
        family = seen.setdefault(key, f"F{len(seen) + 1:04}")
        result.append(Sheet(name, key, family, role, "", "", "?", "", ""))
    return tuple(result)


def inventory(root: Path, path: Path) -> None:
    records = scan(root)
    with path.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(Sheet._fields)
        writer.writerows(records)
    print(json.dumps({"files": len(records), "distinct_bytes": len({r.sha256 for r in records})}))


def selected(root: Path, path: Path) -> tuple[Sheet, ...]:
    rows: list[Sheet] = []
    families: dict[str, str] = {}
    hashes: dict[str, str] = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if tuple(next(reader, ())) != Sheet._fields:
            raise ValueError(f"{path}: expected columns {Sheet._fields}")
        for values in reader:
            if len(values) != len(Sheet._fields):
                raise ValueError(f"{path}:{reader.line_num}: wrong column count")
            row = Sheet(*values)
            if row.role == "skip":
                continue
            if row.role not in ROLES or not row.family.strip() or not row.scope.strip():
                raise ValueError(f"{row.file}: choose {sorted(ROLES)} and supply family and scope")
            content = digest(image_path(root, row.file))
            if content != row.sha256:
                raise ValueError(f"{row.file}: bytes changed, review the source again")
            if content in hashes:
                raise ValueError(f"{row.file}: identical to {hashes[content]}, keep only one copy")
            hashes[content] = row.file
            family = row.family.strip().casefold()
            group = "check" if row.role == "holdout" else "work"
            if families.setdefault(family, group) != group:
                raise ValueError(f"{row.file}: drawing family {row.family!r} crosses the holdout boundary")
            rows.append(row)
    if not any(row.role == "fit" for row in rows):
        raise ValueError(f"{path}: missing a fit image")
    return tuple(rows)


def stage(root: Path, plan: Path, folder: Path) -> None:
    if folder.resolve().is_relative_to(root):
        raise ValueError(f"Keep output outside the source directory: {folder}")
    rows = selected(root, plan)
    folder.mkdir(exist_ok=False)
    for key, roles in (("work", {"fit", "support"}), ("check", {"holdout"})):
        subset = tuple(row for row in rows if row.role in roles)
        if not subset:
            continue
        target = folder / key
        target.mkdir()
        with (target / "views.csv").open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("file", "family", "role", "outfit", "mirror", "pose", "scope"))
            for i, row in enumerate(subset, 1):
                src = image_path(root, row.file)
                dest = target / f"V{i:04}{src.suffix.lower()}"
                shutil.copyfile(src, dest)
                if digest(dest) != row.sha256:
                    raise ValueError(f"{row.file}: copy verification failed at {dest}")
                writer.writerow((dest.name, row.family.strip().casefold(), row.role, *row[5:]))
    print(json.dumps({"counts": Counter(r.role for r in rows),
                      "families": len({r.family.strip().casefold() for r in rows})}))


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("scan", "stage"):
        sub = commands.add_parser(name)
        sub.add_argument("root", type=Path)
        sub.add_argument("plan", type=Path)
        if name == "stage":
            sub.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    root: Path = args.root.resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(root)
    if args.command == "scan":
        inventory(root, args.plan)
    else:
        stage(root, args.plan, args.output)


if __name__ == "__main__":
    main(sys.argv[1:])
