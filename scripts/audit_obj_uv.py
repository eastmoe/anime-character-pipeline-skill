"""Hard-gate geometry and UV auditor for quad/tri OBJ assets before texture baking.

Checks:
1. Optional vertex & face index zero-drift against source *_quad.obj files.
2. Non-finite coordinates, loose vertices, boundary/non-manifold/inconsistent-winding edges,
   zero-area triangles, and negative signed volume on closed 3D shells (inward normals).
3. Native-resolution UV flips (across both quad triangulation diagonals), sub-pixel triangles
   (< 1 px^2), triangles missing all pixel centers, exact polygon interior overlaps (intra- and
   inter-island via Shapely STRtree), multi-hit rasterized texels, border margin, and minimum
   inter-island pixel spacing (>= 2 * dilation + 4).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import shapely as sh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def read_obj(path: Path) -> tuple[np.ndarray, np.ndarray, list[list[int]], list[list[int]]]:
    verts: list[list[float]] = []
    uvs: list[list[float]] = []
    faces: list[list[int]] = []
    face_uvs: list[list[int]] = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = raw.split()
        if not parts or parts[0].startswith("#"):
            continue
        tag = parts[0]
        if tag == "v":
            verts.append([float(parts[1]), float(parts[2]), float(parts[3])])
        elif tag == "vt":
            uvs.append([float(parts[1]), float(parts[2])])
        elif tag == "f":
            tokens = parts[1:]
            if len(tokens) < 3:
                raise ValueError(f"{path.name}: degenerate face with <3 vertices: {raw}")
            v_idx: list[int] = []
            vt_idx: list[int] = []
            for tok in tokens:
                 chunks = tok.split("/")
                 v_idx.append(int(chunks[0]) - 1)
                 if len(chunks) > 1 and chunks[1]:
                     vt_idx.append(int(chunks[1]) - 1)
            faces.append(v_idx)
            if vt_idx:
                if len(vt_idx) != len(v_idx):
                    raise ValueError(f"{path.name}: partial vt indices in face: {raw}")
                face_uvs.append(vt_idx)
    return (
        np.asarray(verts, dtype=np.float64),
        np.asarray(uvs, dtype=np.float64),
        faces,
        face_uvs,
    )


def triangulate_faces(faces: list[list[int]], alt_quad_diag: bool = False) -> np.ndarray:
    tris: list[list[int]] = []
    for f in faces:
        n = len(f)
        if n == 3:
            tris.append(f)
        elif n == 4:
            if not alt_quad_diag:
                tris.append([f[0], f[1], f[2]])
                tris.append([f[0], f[2], f[3]])
            else:
                tris.append([f[1], f[2], f[3]])
                tris.append([f[1], f[3], f[0]])
        else:
            for k in range(1, n - 1):
                tris.append([f[0], f[k], f[k + 1]])
    return np.asarray(tris, dtype=np.int64)


def component_labels(faces: list[list[int]], num_nodes: int) -> np.ndarray:
    if num_nodes == 0 or not faces:
        return np.zeros(num_nodes, dtype=np.int64)
    rows: list[int] = []
    cols: list[int] = []
    for f in faces:
        m = len(f)
        for i in range(m):
            rows.append(f[i])
            cols.append(f[(i + 1) % m])
    mat = coo_matrix(
        (np.ones(len(rows), dtype=np.int8), (rows, cols)),
        shape=(num_nodes, num_nodes),
    )
    return connected_components(mat, directed=False)[1]


def rasterize_uv_hits(uv_tris: np.ndarray, size: int) -> tuple[np.ndarray, int]:
    """Rasterize pixel-center hits (i+0.5, j+0.5) at native resolution using tight bboxes."""
    hits = np.zeros((size, size), dtype=np.int32)
    empty_tris = 0
    for tri in uv_tris:
        (x0, y0), (x1, y1), (x2, y2) = tri
        det = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(det) <= 1e-12:
            empty_tris += 1
            continue
        ix0 = max(0, int(min(x0, x1, x2)))
        ix1 = min(size, int(max(x0, x1, x2)) + 1)
        iy0 = max(0, int(min(y0, y1, y2)))
        iy1 = min(size, int(max(y0, y1, y2)) + 1)
        if ix0 >= ix1 or iy0 >= iy1:
            empty_tris += 1
            continue
        xs = (np.arange(ix0, ix1, dtype=np.float64) + 0.5 - x0)[None, :]
        ys = (np.arange(iy0, iy1, dtype=np.float64) + 0.5 - y0)[:, None]
        inv_det = 1.0 / det
        u = (xs * (y2 - y0) - ys * (x2 - x0)) * inv_det
        w = (ys * (x1 - x0) - xs * (y1 - y0)) * inv_det
        inside = (u > 1e-9) & (w > 1e-9) & ((1.0 - u - w) > 1e-9)
        if not inside.any():
            empty_tris += 1
        else:
            hits[iy0:iy1, ix0:ix1] += inside
    return hits, empty_tris


def signed_area_2d(tris_xy: np.ndarray) -> np.ndarray:
    a = tris_xy[:, 0]
    b = tris_xy[:, 1]
    c = tris_xy[:, 2]
    return 0.5 * ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))


def audit_part(
    uv_path: Path,
    quad_path: Path | None,
    size: int,
    dilation: int,
    allow_open_shells: bool,
) -> dict[str, Any]:
    sha = hashlib.sha256(uv_path.read_bytes()).hexdigest()
    v, vt, f, ft = read_obj(uv_path)
    violations: list[str] = []

    if not len(v) or not len(f):
        raise ValueError(f"{uv_path.name}: empty mesh")
    if not np.isfinite(v).all():
        violations.append("nonfinite_3d_vertices")
    if len(ft) != len(f) or not len(vt) or not np.isfinite(vt).all():
        violations.append("missing_or_nonfinite_uvs")

    quad_drift = False
    if quad_path is not None and quad_path.exists():
        v0, _, f0, _ = read_obj(quad_path)
        if v.shape != v0.shape or not np.allclose(v, v0, atol=0.0, rtol=0.0) or f != f0:
            quad_drift = True
            violations.append("geometry_or_index_drift_from_quad_obj")

    non_quads = sum(1 for poly in f if len(poly) != 4)
    used_verts = {idx for poly in f for idx in poly}
    loose_verts = len(v) - len(used_verts)
    if loose_verts > 0:
        violations.append(f"loose_vertices={loose_verts}")

    directed_edges: list[tuple[int, int]] = []
    for poly in f:
        m = len(poly)
        for i in range(m):
            directed_edges.append((poly[i], poly[(i + 1) % m]))
    dir_arr = np.asarray(directed_edges, dtype=np.int64)
    inconsistent_winding = len(dir_arr) - len(np.unique(dir_arr, axis=0))
    undir_arr = np.sort(dir_arr, axis=1)
    unique_edges, edge_counts = np.unique(undir_arr, axis=0, return_counts=True)
    boundary_edges = int((edge_counts == 1).sum())
    nonmanifold_edges = int((edge_counts > 2).sum())

    if inconsistent_winding > 0:
        violations.append(f"inconsistent_winding_edges={inconsistent_winding}")
    if nonmanifold_edges > 0:
        violations.append(f"nonmanifold_edges={nonmanifold_edges}")
    if boundary_edges > 0 and not allow_open_shells:
        violations.append(f"boundary_edges={boundary_edges}")

    pos_tris = triangulate_faces(f, alt_quad_diag=False)
    xyz = v[pos_tris]
    cross_vec = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0]) * 0.5
    tri_areas_3d = np.linalg.norm(cross_vec, axis=1)
    zero_area_3d = int((tri_areas_3d < 1e-14).sum())
    if zero_area_3d > 0:
        violations.append(f"zero_area_3d_tris={zero_area_3d}")

    comp_v = component_labels(f, len(v))
    comp_tri = comp_v[pos_tris[:, 0]]
    comp_has_boundary = set(comp_v[unique_edges[edge_counts == 1].ravel()].tolist()) if boundary_edges else set()
    signed_vols = np.bincount(comp_tri, (cross_vec * xyz[:, 0]).sum(axis=1) / 3.0)
    negative_closed_shells = [
        int(cid)
        for cid, vol in enumerate(signed_vols.tolist())
        if cid not in comp_has_boundary and vol < -1e-12
    ]
    if negative_closed_shells:
        violations.append(f"inward_normal_closed_shells={negative_closed_shells}")

    rec: dict[str, Any] = {
        "file": uv_path.name,
        "sha256": sha,
        "size": size,
        "vertices": len(v),
        "faces": len(f),
        "non_quad_faces": non_quads,
        "loose_vertices": loose_verts,
        "boundary_edges": boundary_edges,
        "nonmanifold_edges": nonmanifold_edges,
        "inconsistent_winding_edges": inconsistent_winding,
        "zero_area_3d_tris": zero_area_3d,
        "negative_closed_shells": negative_closed_shells,
        "quad_drift": quad_drift,
    }

    if len(ft) == len(f) and len(vt):
        uv_tris_idx = triangulate_faces(ft, alt_quad_diag=False)
        uv_tris_alt_idx = triangulate_faces(ft, alt_quad_diag=True)
        uv_px = vt[uv_tris_idx] * float(size)
        uv_alt_px = vt[uv_tris_alt_idx] * float(size)

        a2 = signed_area_2d(uv_px)
        a2_alt = signed_area_2d(uv_alt_px)
        flips_primary = int((a2 <= 0.0).sum())
        flips_alt = int((a2_alt <= 0.0).sum())
        sub1_tris = int((np.abs(a2) < 1.0).sum())
        min_border_px = float(min(vt.min(), 1.0 - vt.max()) * size)

        island_v = component_labels(ft, len(vt))
        island_tri = island_v[uv_tris_idx[:, 0]]
        num_islands = int(len(np.unique(island_tri)))

        polys = sh.polygons(uv_px)
        ii, jj = sh.STRtree(polys).query(polys)
        mask = ii < jj
        ii, jj = ii[mask], jj[mask]
        if len(ii):
            rel = sh.relate_pattern(polys[ii], polys[jj], "2********")
            ii, jj = ii[rel], jj[rel]
        if len(ii):
            ov_areas = sh.area(sh.intersection(polys[ii], polys[jj]))
            sig = ov_areas > 1e-7
            ii, jj = ii[sig], jj[sig]
        overlap_pairs = int(len(ii))
        same_island_pairs = int((island_tri[ii] == island_tri[jj]).sum()) if overlap_pairs else 0
        cross_island_pairs = overlap_pairs - same_island_pairs

        hits, empty_tris = rasterize_uv_hits(uv_px, size)
        occupied_px = int((hits > 0).sum())
        overlap_px = int((hits > 1).sum())

        uv_dir_edges: list[tuple[int, int]] = []
        for poly in ft:
            m = len(poly)
            for k in range(m):
                uv_dir_edges.append((poly[k], poly[(k + 1) % m]))
        uv_undir = np.sort(np.asarray(uv_dir_edges, dtype=np.int64), axis=1)
        uv_ue, uv_ct = np.unique(uv_undir, axis=0, return_counts=True)
        bnd_uv_edges = uv_ue[uv_ct == 1]
        min_gap_px = float("inf")
        required_gap = float(2 * dilation + 4)
        if len(bnd_uv_edges) and num_islands > 1:
            bnd_islands = island_v[bnd_uv_edges[:, 0]]
            segs = sh.linestrings(vt[bnd_uv_edges] * float(size))
            search_dist = max(128.0, required_gap * 2.0)
            si, qi = sh.STRtree(segs).query(segs, predicate="dwithin", distance=search_dist)
            diff_isl = (si < qi) & (bnd_islands[si] != bnd_islands[qi])
            si, qi = si[diff_isl], qi[diff_isl]
            if len(si):
                min_gap_px = float(sh.distance(segs[si], segs[qi]).min())

        if flips_primary > 0 or flips_alt > 0:
            violations.append(f"uv_flipped_tris={flips_primary}/{flips_alt}")
        if sub1_tris > 0:
            violations.append(f"subpixel_uv_tris={sub1_tris}")
        if empty_tris > 0:
            violations.append(f"pixel_center_miss_tris={empty_tris}")
        if overlap_pairs > 0 or overlap_px > 0:
            violations.append(f"uv_overlaps(pairs={overlap_pairs},px={overlap_px})")
        if min_gap_px < required_gap:
            violations.append(f"min_island_gap_px={min_gap_px:.3f}<{required_gap:.1f}")
        if min_border_px < float(dilation):
            violations.append(f"min_border_px={min_border_px:.3f}<{dilation}")

        rec.update(
            {
                "islands": num_islands,
                "min_tri_area_px2": round(float(a2.min()), 4),
                "min_alt_tri_area_px2": round(float(a2_alt.min()), 4),
                "flips_primary": flips_primary,
                "flips_alt": flips_alt,
                "sub1_tris": sub1_tris,
                "empty_tris": empty_tris,
                "overlap_pairs": overlap_pairs,
                "same_island_overlap_pairs": same_island_pairs,
                "cross_island_overlap_pairs": cross_island_pairs,
                "overlap_pixels": overlap_px,
                "occupied_pixels": occupied_px,
                "fill_pct": round(100.0 * occupied_px / float(size * size), 3),
                "min_gap_px": None if min_gap_px == float("inf") else round(min_gap_px, 3),
                "required_gap_px": required_gap,
                "min_border_px": round(min_border_px, 3),
            }
        )

    rec["ok"] = len(violations) == 0
    rec["violations"] = violations
    return rec


def parse_overrides(items: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"Expected PART=SIZE override, got {item!r}")
        k, val = item.split("=", 1)
        mapping[k.strip()] = int(val.strip())
    return mapping


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uv-dir", type=Path, help="Directory containing *_uv.obj files")
    parser.add_argument("--uv-obj", type=Path, nargs="*", help="Explicit *_uv.obj file(s) to audit")
    parser.add_argument("--quad-dir", type=Path, help="Optional directory containing source *_quad.obj files")
    parser.add_argument("--default-size", type=int, default=2048, help="Default UV texture resolution")
    parser.add_argument("--size-override", nargs="*", default=[], help="Per-part overrides like C01=4096")
    parser.add_argument("--dilation", type=int, default=8, help="Bake dilation in pixels (enforces gap >= 2*d+4)")
    parser.add_argument("--allow-open-shells", action="store_true", help="Allow open boundary edges (e.g. single-sided hair sheets)")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any violation is detected")
    parser.add_argument("--blend", type=Path, help="Saved snapshot for production evidence")
    parser.add_argument("--uv-layer", help="Audited UV layer and purpose")
    parser.add_argument("--out", type=Path, help="Optional JSON report output path")
    args = parser.parse_args()

    targets: list[Path] = []
    if args.uv_obj:
        targets.extend(p.resolve() for p in args.uv_obj)
    if args.uv_dir:
        targets.extend(sorted(args.uv_dir.resolve().glob("*_uv.obj")))
    if not targets:
        raise SystemExit("Provide --uv-dir or --uv-obj")

    overrides = parse_overrides(args.size_override)
    results: dict[str, Any] = {}
    failed: list[str] = []

    for uv_path in targets:
        stem = uv_path.stem[:-3] if uv_path.stem.endswith("_uv") else uv_path.stem
        size = overrides.get(stem, args.default_size)
        quad_path = (args.quad_dir.resolve() / f"{stem}_quad.obj") if args.quad_dir else None
        report = audit_part(uv_path, quad_path, size, args.dilation, args.allow_open_shells)
        if stem in results:
            raise ValueError(f"Duplicate UV part: {stem}")
        results[stem] = report
        status = "PASS" if report["ok"] else f"FAIL {report['violations']}"
        print(f"[{status}] {stem}: faces={report['faces']} islands={report.get('islands')} gap={report.get('min_gap_px')}px", flush=True)
        if not report["ok"]:
            failed.append(stem)

    summary = {
        "total_parts": len(results),
        "passed_parts": len(results) - len(failed),
        "failed_parts": failed,
        "all_ok": len(failed) == 0,
        "parts": results,
    }
    if args.blend:
        from texture_contract import record
        if not args.uv_layer or args.dilation < 0 or not args.uv_layer.strip():
            raise ValueError("Specify --uv-layer and a non-negative dilation")
        summary.update(audit_signature="anime-character-pipeline/uv-v1", blend=record(args.blend),
                       uv_layer=args.uv_layer, sources={k: str(p) for k, p in zip(results, targets)})
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.strict and failed:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
