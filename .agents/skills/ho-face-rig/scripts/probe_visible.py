"""Trace a rendered pixel back to a sampled oral surface, in an orthographic crop."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from batch_oral import ZONES, frames, index_rows, require


def project(v, center, width, height, span, yaw=0., pitch=0.):
    """Pixel centers have integer coordinates. Depth increases toward the camera."""
    v = np.asarray(v, dtype=float)
    c = np.asarray(center, dtype=float)
    require(v.ndim == 2 and v.shape[1] == 3 and len(v) and np.isfinite(v).all(), "mesh XYZ")
    require(c.shape == (3,) and np.isfinite(c).all(), "center XYZ")
    require(width > 0 and height > 0 and math.isfinite(span) and span > 0, "frame size")
    require(abs(yaw) <= 180 and abs(pitch) < 90, "camera orientation")
    a, b = map(math.radians, (yaw, pitch))
    right = np.array([math.cos(a), math.sin(a), 0.])
    view = np.array([math.sin(a)*math.cos(b), -math.cos(a)*math.cos(b), math.sin(b)])
    up = np.cross(view, right)
    scale = width / span
    q = (v-c) @ np.stack((right*scale, -up*scale, view), axis=1)
    q[:, :2] += [(width-1)/2, (height-1)/2]
    return q


def trace(points, zones, xy):
    samples = np.asarray(xy, dtype=float)
    require(samples.ndim == 2 and samples.shape[1] == 2 and
            0 < len(samples) <= 65536 and np.isfinite(samples).all(), "pixel queries")
    parts = [index_rows(zones[k], 3, len(points), k) for k in ZONES]
    group = np.repeat(np.arange(len(parts)), [len(t) for t in parts])
    indices = np.concatenate(parts)
    pix = points[indices]
    # Cull outside the crop before intersecting. No culling by surface normal.
    lo, hi = samples.min(axis=0), samples.max(axis=0)
    cand = np.flatnonzero(((pix[:, :, :2].min(axis=1) <= hi) &
                           (pix[:, :, :2].max(axis=1) >= lo)).all(axis=1))
    if not len(cand):
        return [None] * len(samples)
    origin = pix[cand, 0]
    a, b = pix[cand, 1]-origin, pix[cand, 2]-origin
    det = a[:, 0]*b[:, 1]-a[:, 1]*b[:, 0]
    valid = np.abs(det) > 1.e-10
    inv = np.divide(1., det, where=valid, out=np.zeros_like(det))
    step = max(1, 200000 // len(cand))
    answers = []
    for m in range(0, len(samples), step):
        uv = samples[m:m+step]
        x = uv[:, 0, None]-origin[:, 0]
        y = uv[:, 1, None]-origin[:, 1]
        u = (x*b[:, 1]-y*b[:, 0])*inv
        v = (y*a[:, 0]-x*a[:, 1])*inv
        hit = valid & (u >= -1.e-8) & (v >= -1.e-8) & (u+v <= 1+1.e-8)
        depth = np.where(hit, origin[:, 2]+u*a[:, 2]+v*b[:, 2], -np.inf)
        for i, j in enumerate(depth.argmax(axis=1)):
            if not hit[i, j]:
                answers.append(None)
                continue
            tri = cand[j]
            answers.append(dict(zone=ZONES[group[tri]], vertices=indices[tri].tolist(),
                                depth_mm=float(depth[i, j]),
                                barycentric=[float(1-u[i, j]-v[i, j]), float(u[i, j]), float(v[i, j])]))
    return answers


def run(args):
    w, h = args.size
    if args.box:
        x, y, nx, ny = args.box
        require(nx > 0 and ny > 0 and nx*ny <= 65536, "positive box up to 65536 pixels")
        xy = [(i, j) for j in range(y, y+ny) for i in range(x, x+nx)]
    else:
        xy = args.point
    require(all(0 <= x < w and 0 <= y < h for x, y in xy), "out of frame")
    with np.load(args.samples, allow_pickle=False) as z:
        labels = z["labels"].tolist()
        if args.label is not None:
            require(args.label in labels, "unknown row label")
            row = labels.index(args.label)
        else:
            row = args.row
        require(0 <= row < len(labels), "row out of range")
        # Index a single verified linear input without iterating a whole recording.
        compact = {"basis": z["basis"], "labels": np.array([labels[row]])}
        if "poses" in z:
            require("deltas" not in z and "weights" not in z, "ambiguous sample input")
            compact["poses"] = z["poses"][row:row+1]
        else:
            compact.update(deltas=z["deltas"], weights=z["weights"][row:row+1])
        name, xyz = next(frames(compact))
        q = project(xyz, args.center, w, h, args.span, args.yaw, args.pitch)
        hits = trace(q, z, xy)
    counts = Counter(t["zone"] if t else "unmapped" for t in hits)
    result = dict(label=name, row=row, pixels=len(xy), counts=counts)
    if not args.box:
        result["points"] = [dict(pixel=p, visible=hit) for p, hit in zip(xy, hits)]
    else:
        triangles = Counter((v["zone"], *v["vertices"]) for v in hits if v)
        result["triangles"] = [dict(zone=t[0], vertices=t[1:], pixels=n)
                               for t, n in triangles.most_common(12)]
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("samples", type=Path)
    row = p.add_mutually_exclusive_group(required=True)
    row.add_argument("--label")
    row.add_argument("--row", type=int, help="Zero-based sample number")
    p.add_argument("--size", nargs=2, type=int, required=True, metavar=("W", "H"))
    p.add_argument("--center", nargs=3, type=float, required=True, metavar=("X", "Y", "Z"))
    p.add_argument("--span", type=float, required=True, help="Entire frame width in mm")
    p.add_argument("--yaw", type=float, default=0.)
    p.add_argument("--pitch", type=float, default=0.)
    query = p.add_mutually_exclusive_group(required=True)
    query.add_argument("--point", type=int, nargs=2, action="append", metavar=("U", "V"))
    query.add_argument("--box", type=int, nargs=4, metavar=("U", "V", "W", "H"))
    print(json.dumps(run(p.parse_args()), ensure_ascii=False, indent=1, allow_nan=False))


if __name__ == "__main__":
    main()
