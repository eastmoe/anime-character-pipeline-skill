"""Estimate separate square-pixel orthographic cameras from labelled 3D/2D pairs."""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple, TypedDict

import numpy as np
from numpy.typing import NDArray

Real = NDArray[np.float64]


class Pin(NamedTuple):
    view: str
    width: int
    height: int
    name: str
    role: str
    x: float
    y: float
    z: float
    u: float
    v: float


class ErrorAtPin(TypedDict):
    name: str
    role: str
    projected_uv: list[float]
    delta_uv: list[float]


class Calibration(TypedDict):
    pixels: list[int]
    ortho_scale: float
    matrix_world: list[list[float]]
    fit_rms_px: float
    check_rms_px: float | None
    depth_spread_ratio: float
    residuals: list[ErrorAtPin]


def parse(row: list[str], line: int) -> Pin:
    if len(row) != len(Pin._fields):
        raise ValueError(f"Line {line}: expected {Pin._fields}")
    view, w, h, name, role, *numbers = (value.strip() for value in row)
    pin = Pin(view, int(w), int(h), name, role, *map(float, numbers))
    if not view or not name or role not in {"align", "check"}:
        raise ValueError(f"Line {line}: provide view, name and align/check role")
    if not all(math.isfinite(value) for value in pin[5:]):
        raise ValueError(f"Line {line}: nonfinite coordinates")
    if not (0 <= pin.u <= pin.width and 0 <= pin.v <= pin.height and min(pin.width, pin.height) > 0):
        raise ValueError(f"Line {line}: point outside image bounds")
    return pin


def grouped(path: Path) -> dict[str, list[Pin]]:
    groups: dict[str, list[Pin]] = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if tuple(next(reader, ())) != Pin._fields:
            raise ValueError(f"{path}: expected {Pin._fields}")
        for row in reader:
            pin = parse(row, reader.line_num)
            groups[pin.view].append(pin)
    if not groups:
        raise ValueError(f"{path}: no observations")
    return dict(groups)


def rotation(rows: Real) -> Real:
    left, _, right = np.linalg.svd(rows, full_matrices=False)
    basis = left @ right
    return np.vstack((basis, np.cross(basis[0], basis[1])))


def solve(x: Real, y: Real, view: str) -> tuple[Real, float, float]:
    # Solve only the two visible axes, then refine on orthonormal frames.
    affine, _, rank, singular = np.linalg.lstsq(x, y, rcond=None)
    if rank != 3 or np.linalg.matrix_rank(affine) != 2:
        raise ValueError(f"{view}: use noncoplanar 3D points and noncollinear 2D points")
    r = rotation(affine.T)
    for _ in range(60):
        q = x @ r.T
        uv = q[:, :2]
        scale = float(np.sum(uv * y) / np.sum(uv * uv))
        if scale <= 0:
            raise ValueError(f"{view}: invalid scale, check mirror and pin labels")
        error = y - scale * uv
        deriv = np.stack([np.cross(axis, q)[:, :2] for axis in np.eye(3)] + [uv], axis=2)
        delta, _, dim, _ = np.linalg.lstsq(scale * deriv.reshape(-1, 4), error.ravel(), rcond=None)
        if dim < 4:
            raise ValueError(f"{view}: camera is underconstrained")
        if np.linalg.norm(delta[:3]) < 1e-9:
            break
        a, b, c = delta[:3]
        skew = np.array([[0., -c, b], [c, 0., -a], [-b, a, 0.]])
        for step in range(14):
            trial = rotation(((np.eye(3) + skew / (2 ** step)) @ r)[:2])
            if np.linalg.norm(y - scale * (x @ trial[:2].T)) < np.linalg.norm(error):
                r = trial
                break
        else:
            if np.linalg.norm(delta[:3]) < 1e-6:
                break
            raise ArithmeticError(f"{view}: no improvement, revisit pose and perspective")
    else:
        raise ArithmeticError(f"{view}: camera did not converge")
    return r, scale, float(singular[-1] / singular[0])


def rms(residuals: Real) -> float:
    return float(np.sqrt(np.mean(np.sum(residuals ** 2, axis=1))))


def calibrate(pins: list[Pin]) -> Calibration:
    head = pins[0]
    view, w, h = head.view, head.width, head.height
    if len({p.name for p in pins}) != len(pins) or any((p.width, p.height) != (w, h) for p in pins):
        raise ValueError(f"{view}: duplicate names or inconsistent image size")
    align = np.asarray([p.role == "align" for p in pins])
    if np.count_nonzero(align) < 4:
        raise ValueError(f"{view}: need at least four independent alignment points")
    xyz = np.asarray([p[5:8] for p in pins], dtype=np.float64)
    ij = np.asarray([p[8:] for p in pins], dtype=np.float64)
    flip = np.array([1., -1.])
    origin = np.array([w, h]) * 0.5
    xy = (ij - origin) * flip
    center = xyz[align].mean(axis=0)
    offset = xy[align].mean(axis=0)
    x = xyz[align] - center
    r, scale, ratio = solve(x, xy[align] - offset, view)
    extent = max(w, h) / scale
    camera = np.eye(4)
    camera[:3, :3] = r.T
    camera[:3, 3] = center - (offset @ r[:2]) / scale + r[2] * (2 * extent + np.linalg.norm(x, axis=1).max())
    predicted = ((xyz - center) @ r[:2].T * scale + offset) * flip + origin
    delta = predicted - ij
    errors = [ErrorAtPin(name=p.name, role=p.role, projected_uv=predicted[i].tolist(),
                         delta_uv=delta[i].tolist()) for i, p in enumerate(pins)]
    return Calibration(pixels=[w, h], ortho_scale=extent, matrix_world=camera.tolist(),
                       fit_rms_px=rms(delta[align]), check_rms_px=rms(delta[~align]) if (~align).any() else None,
                       depth_spread_ratio=ratio, residuals=errors)


def main(args: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("points", type=Path)
    parser.add_argument("out", type=Path)
    options = parser.parse_args(args)
    result = {view: calibrate(pins) for view, pins in grouped(options.points).items()}
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
    with options.out.open("x", encoding="utf-8") as output:
        output.write(encoded + "\n")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
