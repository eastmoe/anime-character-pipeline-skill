"""Single thin lock with parallel-transported cross sections and a shaped crown."""
import numpy as np
from shaping import array, check, cubic, curve, grid, surface_mesh, unit


def lock(path, across, profile, rows=45, cols=9):
    """Profile samples are [arc fraction, full width, arch height, twist degrees]."""
    check(6 <= cols <= 12, "Use 6–12 columns to describe the rolled section")
    u, v = grid(rows, cols)
    t = v[:,0]
    p = curve(path, t)
    tangent = unit(np.gradient(p, axis=0))
    initial = array(across)
    check(initial.shape == (3,), "Provide a width direction at the root")
    side = [unit(initial-tangent[0]*(initial @ tangent[0]))]
    for i, (a, b) in enumerate(zip(tangent, tangent[1:])):
        check(a @ b >= np.cos(np.radians(18)), f"Sharp path near row {i}. Relax the guide or resample")
        k = np.cross(a, b)
        q = side[-1]
        side.append(unit(q + np.cross(k, q) + np.cross(k, np.cross(k, q))/(1+a @ b)))
    s = array(profile)
    check(s.ndim == 2 and s.shape[1] == 4 and s[0,0] == 0 and s[-1,0] == 1,
          "Profile must span 0 to 1")
    width, arch, angle = cubic(t, s[:,0], s[:,1:]).T
    check((width > 0).all() and (arch > 0).all(), "Add a narrow nonzero tip or adjust arch controls")
    check(np.max(np.abs(np.diff(angle))) <= 18, "Twist jumps more than 18 degrees per row")
    a = np.radians(angle)[:,None]
    side = np.cos(a)*side + np.sin(a)*np.cross(tangent, side)
    normal = np.cross(side, tangent)
    f = 2*u-1
    points = (p[:,None] + side[:,None]*(.5*f*width[:,None])[...,None]
              + normal[:,None]*((1-f**2)*arch[:,None])[...,None])
    result = surface_mesh(points)
    result["sections"] = dict(width=width, arch=arch, twist=angle)
    return result
