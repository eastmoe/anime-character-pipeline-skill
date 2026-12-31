"""Boundary-interpolating cloth panel with an authored drape and localized folds."""
import numpy as np
from shaping import array, check, curve, grid, surface_mesh, unit


def panel(top, bottom, left, right, ease, drape, folds=(), thickness=None, rows=41, cols=31):
    """All four boundaries are sewn. Ease and folds vanish on them. Model free hems explicitly."""
    u, v = grid(rows, cols)
    t, b = (curve(edge, u[0]) for edge in (top, bottom))
    l, r = (curve(edge, v[:,0]) for edge in (left, right))
    check(np.allclose([t[0], t[-1], b[0], b[-1]], [l[0], r[0], l[-1], r[-1]], atol=1e-8, rtol=0),
          "Boundary endpoints disagree. Trace each seam in the same direction")
    x, y = u[...,None], v[...,None]
    bilinear = (1-y)*((1-x)*t[0]+x*t[-1]) + y*((1-x)*b[0]+x*b[-1])
    p = (1-y)*t+y*b + (1-x)*l[:,None]+x*r[:,None]-bilinear
    normal = unit(np.cross(np.gradient(p, axis=1), np.gradient(p, axis=0)))
    envelope = (16*u*(1-u)*v*(1-v))**2
    def across(values):
        vals = array(values)
        check(vals.ndim == 1 and len(vals) >= 2, "Provide top-to-bottom samples")
        return np.interp(v, np.linspace(0, 1, len(vals)), vals)
    height = across(ease)
    for fold in folds:
        start, end = array(fold["start"]), array(fold["end"])
        check(start.shape == end.shape == (2,) and (start >= 0).all() and (start <= 1).all()
              and (end >= 0).all() and (end <= 1).all(), "Specify fold endpoints in panel UV")
        path = end-start
        widths = array(fold["width"])
        check(np.dot(path, path) > 0 and widths.shape == (2,) and (widths > 0).all(),
              "Degenerate fold path or width")
        uv = np.stack([u-start[0], v-start[1]], axis=-1)
        along = np.clip((uv @ path)/(path @ path), 0, 1)
        distance = np.linalg.norm(uv-along[...,None]*path, axis=-1)
        width = (1-along)*widths[0] + along*widths[1]
        cross = np.maximum(0, 1-(distance/width)**2)**3
        height += float(fold["depth"])*cross*(4*along*(1-along))**2
    check(array(drape).shape == (3,), "Drape must be a displacement vector")
    points = p + envelope[...,None]*(normal*height[...,None]+array(drape))
    wall = None if thickness is None else across(thickness)
    check(wall is None or (wall > 0).all(), "Thickness must be positive")
    result = surface_mesh(points, wall)
    result["sections"] = dict(width=np.linalg.norm(r-l, axis=1),
                              peak=(envelope*height).max(axis=1), valley=(envelope*height).min(axis=1))
    return result
