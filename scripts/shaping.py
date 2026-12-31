"""Numerical building blocks shared by the character shaping tools (NumPy only)."""
import numpy as np


def check(test, message):
    if not test:
        raise ValueError(message)


def array(values):
    data = np.asarray(values, dtype=float)
    check(np.isfinite(data).all(), "Control values must be finite")
    return data


def unit(vector):
    norm = np.linalg.norm(vector, axis=-1, keepdims=True)
    check((norm > 1e-10).all(), "Collapsed direction or surface tangent")
    return vector / norm


def cubic(t, knots, points, neutral_ends=False):
    """Piecewise cubic Hermite interpolation with common tangents at the controls."""
    k, p = array(knots), array(points)
    check(k.ndim == 1 and len(k) == len(p) >= 2 and (np.diff(k) > 0).all(), "Unordered controls")
    t = np.clip(array(t), k[0], k[-1])
    i = np.clip(np.searchsorted(k, t) - 1, 0, len(k)-2)
    d = k[i+1]-k[i]
    a = ((t-k[i])/d)[..., None]
    tangents = np.gradient(p, k, axis=0)
    if neutral_ends:
        tangents[[0,-1]] = 0
    return ((1-a)**2 * ((1+2*a)*p[i] + a*d[..., None]*tangents[i])
            + a**2 * ((3-2*a)*p[i+1] - (1-a)*d[..., None]*tangents[i+1]))


def curve(points, t):
    points = array(points)
    check(points.ndim == 2 and points.shape[1] == 3 and len(points) >= 2, "Use 3D boundary controls")
    length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    check(length[-1] > 0, "Collapsed curve")
    return cubic(t, length / length[-1], points)


def grid(rows, cols):
    check(type(rows) is type(cols) is int and min(rows, cols) >= 3, "Grid needs at least 3 × 3 samples")
    return np.meshgrid(np.linspace(0, 1, cols), np.linspace(0, 1, rows))


def surface_mesh(points, thickness=None):
    """Row-major quad strip. Reject degenerate or locally folded quads before emission."""
    p = array(points)
    rows, cols, _ = p.shape
    ids = np.arange(rows*cols).reshape(rows, cols)
    faces = np.stack([ids[:-1,:-1], ids[:-1,1:], ids[1:,1:], ids[1:,:-1]], axis=-1)
    a, b, c, d = (p.reshape(-1, 3)[faces[..., i]] for i in range(4))
    normals = [unit(np.cross(y-x, z-x)) for x, y, z in
               ((a,b,d), (b,c,a), (c,d,b), (d,a,c))]
    for n in normals[1:]:
        bad = np.argwhere((n*normals[0]).sum(axis=-1) <= 0)
        if len(bad):
            raise ValueError(f"Folded quad at row, column {bad[0].tolist()}. Reduce twist or fold depth")
    return dict(vertices=p.reshape(-1, 3), faces=faces.reshape(-1, 4),
                uv=np.stack(grid(rows, cols), axis=-1).reshape(-1, 2),
                thickness=thickness)


def section_errors(values, targets):
    """Report signed errors at actual sampled rows, ranked in tolerance units."""
    results = []
    for spec in targets:
        name, row = spec["control"], spec["row"]
        samples = array(values[name])
        target, tolerance = array([spec["target"], spec["tolerance"]])
        check(type(row) is int and 0 <= row < len(samples) and tolerance > 0, "Invalid target")
        correction = float(target - samples[row])
        if abs(correction) > tolerance:
            results.append(dict(row=row, control=name, correction=correction,
                                severity=float(abs(correction)/tolerance)))
    return sorted(results, key=lambda r: -r["severity"])
