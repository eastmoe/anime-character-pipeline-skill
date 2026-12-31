"""Local-space deformation fields for existing, rigged meshes. No topology edits."""
import numpy as np
from shaping import array, check, cubic


def solve_landmark(views):
    """Fit a 3D displacement to calibrated orthographic pixel displacements."""
    fit, test = [], []
    for view in views:
        matrix, delta = array(view["projection"]), array(view["delta"])
        check(matrix.shape == (2, 3) and delta.shape == (2,), "Expected 2×3 projection and 2D delta")
        check(view["use"] in ("fit", "holdout"), "Mark each view fit or holdout")
        (fit if view["use"] == "fit" else test).append((view["name"], matrix, delta))
    check(len({name for name, _, _ in fit+test}) == len(fit)+len(test)
          and not any(np.allclose(m, n) for _, m, _ in fit for _, n, _ in test),
          "Duplicate fit/holdout view")
    check(fit and test, "Need fit and independent holdout projections")
    a = np.vstack([m for _, m, _ in fit])
    b = np.concatenate([d for _, _, d in fit])
    shift, _, rank, singular = np.linalg.lstsq(a, b, rcond=None)
    check(rank == 3 and singular[-1] > singular[0]*1e-4, "Need another independent fit direction")
    residual = {key: float(np.linalg.norm(m @ shift-d)) for key, m, d in test}
    return shift, residual


def offset(points, weights, sections=(), pins=()):
    """Z, center X/Y, negative/positive X and negative/positive Y scale per knot."""
    p, w = array(points), array(weights)
    check(p.ndim == 2 and p.shape[1] == 3 and w.shape == (len(p),)
          and (w >= 0).all() and (w <= 1).all() and w.any(), "Empty or invalid edit mask")
    result = np.zeros_like(p)
    if len(sections):
        s = array(sections)
        check(s.ndim == 2 and s.shape[1] == 7 and (s[:,3:] > 0).all(), "Invalid anatomical sections")
        check((s[[0,-1],3:] == 1).all(), "Use neutral scales at both boundary loops")
        profile = cubic(p[:,2], s[:,0], s[:,1:], neutral_ends=True)
        check((profile[:,2:] > 0).all(), "Interpolated negative scale. Add support sections")
        xy = p[:,:2] - profile[:,:2]
        # Blend both halves near the axis to avoid a derivative jump at the center.
        span = np.maximum(np.ptp(xy[w > 0], axis=0)*.025, 1e-9)
        a = np.clip(.5+.5*xy/span, 0, 1)
        a = a*a*(3-2*a)
        scale = (1-a)*profile[:,[2,4]] + a*profile[:,[3,5]]
        result[:,:2] = xy*(scale-1)
    for pin in pins:
        center, radii, delta = (array(pin[key]) for key in ("center", "radii", "delta"))
        check(center.shape == radii.shape == delta.shape == (3,) and (radii > 0).all(), "Invalid pin")
        r = np.minimum(1., np.linalg.norm((p-center)/radii, axis=1))
        result += ((1-r)**4 * (4*r+1))[:,None]*delta
    return result*w[:,None]


def deform(obj, group, sections=(), pins=()):
    """Apply one masked displacement to Basis and every key. Keep relative deltas intact."""
    check(obj.type == "MESH" and obj.mode == "OBJECT" and obj.data.users == 1,
          "Use a single-user mesh in object mode")
    mesh = obj.data
    index = obj.vertex_groups[group].index
    weights = [next((g.weight for g in v.groups if g.group == index), 0.) for v in mesh.vertices]
    layers = ([k.data for k in mesh.shape_keys.key_blocks] if mesh.shape_keys else [mesh.vertices])
    original = [array([tuple(v.co) for v in layer]) for layer in layers]
    delta = offset(original[0], weights, sections, pins)
    check(np.any(delta), "No vertices moved. Check local axes, pin extent and group")
    edges = np.asarray([e.vertices[:] for e in mesh.edges], dtype=int)
    check(len(edges), "No mesh edges")
    def lengths(p):
        return np.linalg.norm(p[edges[:,0]]-p[edges[:,1]], axis=1)
    affected = np.any(delta[edges] != 0, axis=(1,2))
    for points in original:
        base = lengths(points)[affected]
        moved = lengths(points+delta)[affected]
        check((base > 1e-10).all() and (moved >= .01*base).all(), "Edge collapse. Reduce the deformation")
        check(np.percentile(moved/base, 99) <= 1.10, "P99 edge stretch exceeds 10%. Broaden the falloff")
    for data, points in zip(layers, original):
        data.foreach_set("co", np.ascontiguousarray(points+delta, dtype=np.float32).ravel())
    if mesh.shape_keys:
        mesh.vertices.foreach_set("co", np.ascontiguousarray(original[0]+delta, dtype=np.float32).ravel())
    mesh.update()
    return delta
