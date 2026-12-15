"""Check paired lip loops and nose-to-lip profiles in local evaluated geometry.

Run with NumPy or in background Blender. The camera faces +Y, Z is up. All
dimensions are millimetres. Scores locate images to review, not aesthetic
verdicts. Only project the skin triangles supplied in the input archive.
"""
import argparse
from itertools import islice
import json
import math
from pathlib import Path
import sys
import time

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch_oral as oral

VERSION = "ho.face.contour/1"


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def norm(a):
    return np.linalg.norm(a, axis=-1)


def cross(a, b):
    return a[..., 0]*b[..., 1] - a[..., 1]*b[..., 0]


def turn(a, b):
    return np.degrees(np.arctan2(abs(cross(a, b)), np.sum(a*b, axis=-1)))


def edges(t):
    half = t[:, (0, 1, 1, 2, 2, 0)].reshape(-1, 2)
    return np.unique(np.sort(half, axis=1), axis=0)


def indices(x, n, rows, width, name):
    a = np.asarray(x)
    need(a.ndim == 2 and len(a) >= rows and a.shape[1] >= width, name + " shape")
    return oral.index_rows(a, a.shape[1], n, name)


class Contours:
    def __init__(self, base, skin, config, steps=24):
        b = np.asarray(base, dtype=float)
        need(b.ndim == 2 and b.shape[-1] == 3 and np.isfinite(b).all(), "invalid basis")
        self.shape = b.shape
        self.e = edges(oral.index_rows(skin, 3, len(b), "skin"))
        rings = self.r = indices(config["rings"], len(b), 2, 8, "lip loops")
        need(len(rings) == 2 and len(np.unique(rings)) == rings.size, "two disjoint lip loops")
        self.v = indices(config["rails"], len(b), 1, 3, "nose rails")
        need(4 <= steps <= 128, "invalid sampling density")
        self.steps = steps
        need(np.all(np.isin(self.v, self.e)), "rails must be on skin")
        need(np.all(np.diff(b[self.v, 2]) < 0), "neutral rails ordered from nose to upper lip")
        size = rings.shape[1]
        corners = config["corners"]
        need(len(corners) == 2 and all(type(x) is int and 0 <= x < size for x in corners)
             and len(set(corners)) == 2, "two distinct corner offsets")
        skip = config.get("skip", 1)
        need(type(skip) is int and 0 <= skip < size//4, "invalid corner buffer")
        near = np.abs(np.arange(size)[None, :] - np.array(corners)[:, None])
        self.keep = np.minimum(near, size-near).min(axis=0) > skip
        need(self.keep.sum() >= 4, "need interior lip samples")
        self.yaws = [float(x) for x in config.get("yaws", [90])]
        need(0 < len(self.yaws) <= 16 and all(45 <= abs(a) <= 90 for a in self.yaws), "profile angles")
        i, j = np.triu_indices(size, k=2)
        use = (j-i < size-1)
        self.pairs = i[use], j[use]
        q = b[rings]
        self.width = norm(q[1]-q[0])
        self.length = norm(np.roll(q, -1, axis=1)-q)
        need(min(self.width.min(), self.length.min()) > 1.e-8, "collapsed neutral lip loop")
        self.sign = 1 if np.median(self.ribbon(q[None])[0, self.keep]) >= 0 else -1
        self.f = np.linspace(0., 1., steps+1)[None, :]
        self.probe = self.measure(b[None])
        need(not self.probe["missing_slices"][0], "incomplete neutral profile")

    @staticmethod
    def ribbon(q):
        outer = q[:, 0, :, ::2]
        t = np.roll(outer, -1, axis=1)-np.roll(outer, 1, axis=1)
        return cross(t, q[:, 1, :, ::2]-outer) / np.maximum(norm(t), 1.e-10)

    def crossings(self, p):
        # Strict projected crossings only. Tangencies, collinear contacts and
        # a closed inner ring do not by themselves indicate a 3-D collision.
        i, j = self.pairs
        a = p[:, i]
        b = p[:, (i+1) % p.shape[1]]
        c = p[:, j]
        d = p[:, (j+1) % p.shape[1]]
        return ((cross(b-a, c-a)*cross(b-a, d-a) < -1.e-10) &
                (cross(d-c, a-c)*cross(d-c, b-c) < -1.e-10)).sum(axis=1)

    def profile(self, p, rail):
        count = len(p)
        hi, lo = rail[:, 0, 0, 2], rail[:, 0, -1, 2]
        z = hi[:, None] + (lo-hi)[:, None]*self.f
        # Intersect all supplied triangles with each horizontal plane. The
        # frontmost projected point lies on one of the crossed edges.
        zz = p[..., 2]
        x, y = zz[:, self.e[:, 0]], zz[:, self.e[:, 1]]
        use = ((x.max(0) >= lo.min()) | (y.max(0) >= lo.min())) & (
            (x.min(0) <= hi.max()) | (y.min(0) <= hi.max()))
        e = self.e[use]
        need(len(e), "no surface in profile band")
        a, b = x[:, use], y[:, use]
        floor, ceil = np.minimum(a, b), np.maximum(a, b)
        # Sparse crossings avoid a dense B x samples x E x 3 allocation.
        g, k, t = np.nonzero((floor[:, None, :] <= z[..., None]+1.e-7) &
                             (ceil[:, None, :] >= z[..., None]-1.e-7))
        dz = b[g, t]-a[g, t]
        w = np.divide(z[g, k]-a[g, t], dz, where=abs(dz)>1.e-9,
                      out=np.zeros_like(dz)).clip(0., 1.)
        l = p[g, e[t, 0], :2]
        r = p[g, e[t, 1], :2]
        xy = l + (r-l)*w[:, None]
        flat = abs(dz) <= 1.e-9
        reversal = np.zeros(count)
        angle = np.zeros(count)
        worst = np.zeros(count)
        gap = np.zeros(count, dtype=int)
        for yaw in self.yaws:
            beta = math.radians(abs(yaw))
            axis = (math.copysign(math.cos(beta), yaw), math.sin(beta))
            data = np.full(z.shape, np.inf)
            np.minimum.at(data, (g, k), xy @ axis)
            np.minimum.at(data, (g[flat], k[flat]), r[flat] @ axis)
            missing = ~np.isfinite(data)
            gap = np.maximum(gap, missing.sum(axis=1))
            data[missing] = 0.
            back = (np.maximum.accumulate(data, axis=1)-data).max(axis=1)
            delta = np.diff(np.arctan2(np.diff(data, axis=1),
                                      np.maximum((hi-lo)[:, None]/self.steps, 1.e-9)), axis=1)
            spike = np.degrees(np.abs(delta).max(axis=1))
            bad = missing.any(axis=1) | (hi <= lo)
            back[bad] = 0.
            spike[bad] = 0.
            worst = np.where(back > reversal, yaw, worst)
            reversal = np.maximum(reversal, back)
            angle = np.maximum(angle, spike)
        return dict(profile_back_mm=reversal, profile_turn_deg=angle,
                    missing_slices=gap+(hi <= lo), back_yaw=worst)

    def measure(self, p):
        need(p.ndim == 3 and p.shape[1:] == self.shape and np.isfinite(p).all(), "invalid samples")
        q = p[:, self.r]
        front = q[:, 0, :, ::2]
        width = norm(q[:, 0]-q[:, 1])
        ratio = norm(np.roll(q, -1, axis=2)-q)/self.length
        cut = self.ribbon(q)*self.sign
        tangent = np.roll(front, -1, axis=1)-front
        angles = turn(np.roll(tangent, 1, axis=1), tangent)
        rail = p[:, self.v]
        delta = np.diff(rail[..., 1:], axis=2)
        return dict(
            seam_min_ratio=(width/self.width).min(1),
            seam_max_ratio=(width/self.width).max(1),
            edge_min_ratio=ratio.min((1, 2)),
            edge_max_ratio=ratio.max((1, 2)),
            front_inverted_mm=np.maximum(0., -cut[:, self.keep].min(1)),
            front_thick_mm=abs(cut[:, self.keep]).max(1),
            lip_turn_deg=angles[:, self.keep].max(1),
            lip_crossings=self.crossings(front),
            nose_min_drop_mm=(-delta[..., 1]).min((1, 2)),
            nose_rise_mm=np.maximum(0., delta[..., 1].max((1, 2))),
            nose_turn_deg=turn(delta[..., :-1, :], delta[..., 1:, :]).max((1, 2)),
            **self.profile(p, rail))

def summarize(labels, metrics, thresholds, limit):
    summary = {}
    bad = {}
    need(set(thresholds) <= set(metrics), "unknown metric in limits")
    for key, data in metrics.items():
        need(np.isfinite(data).all(), "invalid metric "+key)
        mini, maxi = thresholds.get(key, [None, None])
        for v in (mini, maxi):
            need(v is None or (type(v) in (int, float) and math.isfinite(v)), "invalid threshold")
        need(mini is None or maxi is None or mini <= maxi, "reversed limits")
        ids = np.argsort(data, kind="stable")
        ref = data[ids]
        fail = (data < (-np.inf if mini is None else mini)) | (data > (np.inf if maxi is None else maxi))
        for j in np.flatnonzero(fail):
            bad.setdefault(labels[j], {})[key] = round(float(data[j]), 7)
        summary[key] = dict(min=float(ref[0]), median=float(np.median(data)),
                            max=float(ref[-1]), low=[labels[j] for j in ids[:limit]],
                            high=[labels[j] for j in ids[::-1][:limit]], count=int(fail.sum()))
    return summary, bad


def run(a):
    out = a.out.resolve()
    need(not a.out.is_symlink() and out.suffix.lower() == ".json" and out.parent.is_dir(),
         "local .json path expected")
    need(not any((q/".git").exists() for q in out.parents), "report outside Git only")
    need(1 <= a.keep <= 100 and 1 <= a.chunk <= 128, "invalid chunk or count")
    sig = dict(schema=VERSION, sha256=oral.digest(a.samples), tool=oral.digest(__file__),
               loader=oral.digest(oral.__file__), numpy=np.__version__, map_sha256=oral.digest(a.map),
               steps=a.steps, keep=a.keep)
    if out.exists():
        need(a.reuse and json.loads(out.read_text("utf8"))["inputs"] == sig, "existing report or invalid cache")
        print("CACHED", out.name)
        return
    config = json.loads(a.map.read_text("utf-8-sig"))
    need(set(config) <= {"rings", "rails", "corners", "skip", "yaws", "limits"}, "unknown map key")
    start = time.perf_counter()
    labels, batches = [], []
    with np.load(a.samples, allow_pickle=False) as z:
        need(z["schema"].item() == oral.VERSION, "wrong schema")
        guard = Contours(z["basis"], z["skin"], config, a.steps)
        it = oral.frames(z)
        while True:
            rows = list(islice(it, a.chunk))
            if not rows:
                break
            labels.extend(s for s, _ in rows)
            batches.append(guard.measure(np.stack([v for _, v in rows])))
    metrics = {k: np.concatenate([m[k] for m in batches]) for k in guard.probe}
    limits = {"missing_slices": [None, 0], **config.get("limits", {})}
    summary, suspects = summarize(labels, metrics, limits, a.keep)
    report = dict(inputs=sig, rows=len(labels), seconds=round(time.perf_counter()-start, 4),
                  neutral={k: float(v[0]) for k,v in guard.probe.items()}, limits=limits,
                  summary=summary, flagged=suspects)
    with out.open("x", encoding="utf8") as f:
        json.dump(report, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    print("CONTOUR_SCAN", len(labels), "rows", len(suspects), "flagged", report["seconds"], "s")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("samples", type=Path)
    p.add_argument("--map", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--steps", type=int, default=24)
    p.add_argument("--keep", type=int, default=6)
    p.add_argument("--chunk", type=int, default=32)
    p.add_argument("--reuse", action="store_true")
    run(p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None))


if __name__ == "__main__":
    main()
