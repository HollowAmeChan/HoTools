"""Estimate a four-influence approximation on a trusted pose library.

Blender 4.5, background only. Writes a JSON proposal, never a scene or an
FBX. Does not change HoFBX's weight-cleaning method or any preferences.
"""

import argparse
import hashlib
import itertools
import json
import sys
from pathlib import Path

import bpy
import numpy as np


def require(ok, message):
    if not ok:
        raise ValueError(message)


def options():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api-text", required=True, help="Trusted in-file facial pose API")
    p.add_argument("--mesh", required=True)
    p.add_argument("--report", required=True, type=Path)
    p.add_argument(
        "--max-weight-delta",
        type=float,
        default=0.125,
        help="Maximum change of any single influence, including omitted groups",
    )
    p.add_argument("--max-drop", type=float, default=0.18, help="Maximum sum of omitted weights")
    p.add_argument(
        "--test-angles", action="store_true", help="Use held-out camera corrections via api.shot"
    )
    args = p.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    require(
        args.report.suffix.lower() == ".json" and not args.report.exists(), "specify a new JSON report"
    )
    require(0 < args.max_weight_delta <= 1 and 0 < args.max_drop <= 1, "invalid weight limits")
    return args


def mirrored_core(weights, cols, bones, coords):
    # Pair by rest position first, never by closest screen-space location.
    mirror = lambda n: n[:-2] + "_R" if n.endswith("_L") else n[:-2] + "_L" if n.endswith("_R") else n
    done = set()
    for v, pos in enumerate(coords):
        if v in done:
            continue
        done.add(v)
        n = (weights[v] > 0).sum()
        pairs = [(v, np.arange(n))]
        target = pos * [-1.0, 1.0, 1.0]
        matches = np.flatnonzero(np.linalg.norm(coords - target, axis=1) < 0.0005)
        if len(matches) == 1 and int(matches[0]) not in done:
            idx = int(matches[0])
            m = (weights[idx] > 0).sum()
            src = [str(bones[j]) for j in cols[v, :n]]
            dst = [str(bones[j]) for j in cols[idx, :m]]
            if n == m and {mirror(g) for g in src} == set(dst):
                reorder = np.array([dst.index(mirror(g)) for g in src])
                if max(abs(weights[v, :n] - weights[idx, reorder])) < 0.01:
                    pairs.append((idx, reorder))
                    done.add(idx)
        yield pairs


def fit_pair(q, weights, cap=0.125, budget=0.18):
    """Worst-pose selection with a box-constrained simplex refit."""
    # Four existing groups. Cap weight changes to limit lost manual control.
    mean = weights.mean(0)
    n = len(mean)
    options = []
    for chosen in itertools.combinations(range(n), 4):
        keep = np.array(chosen)
        miss = np.delete(weights, keep, axis=1)
        if miss.max() > cap or miss.sum(axis=1).max() > budget:
            continue
        lower = np.maximum(0.00015, weights[:, keep].max(0) - min(cap, 0.003))
        upper = weights[:, keep].min(0) + cap
        if lower.sum() > 1.0 or upper.sum() < 1.0 or (upper < lower).any():
            continue
        active = q[:, keep, :]
        moments = np.einsum("ski,sli->skl", active, active)
        normal = moments.mean(axis=0)
        regular = 0.075
        target = mean[keep]

        def simplex(matrix):
            # 4 unknown weights, 1 sum constraint, clamp the worst violation.
            free = np.ones(4, bool)
            r = np.zeros(4)
            for _ in range(4):
                idx = np.flatnonzero(free)
                M = matrix[np.ix_(idx, idx)]
                rhs = regular * target[idx] - matrix[idx] @ r
                a, b = np.linalg.solve(M, np.stack([rhs, np.ones(len(idx))], axis=1)).T
                guess = a + b * ((1 - r.sum() - a.sum()) / b.sum())
                delta = guess - np.clip(guess, lower[idx], upper[idx])
                if abs(delta).max() < 1.0e-8:
                    r[idx] = guess
                    return r
                k = np.argmax(np.abs(delta))
                j = idx[k]
                r[j] = lower[j] if delta[k] < 0 else upper[j]
                free[j] = False
            return None

        dual = np.zeros_like(normal)
        extra = np.sum(mean**2) - np.sum(target**2)
        for i in range(14):
            r = simplex(dual + 0.4 * normal + regular * np.eye(4))
            if r is None:
                break
            loss = np.einsum("i,kij,j->k", r, moments, r)
            ix = int(loss.argmax())
            val = loss[ix] + 0.4 * loss.mean() + regular * (extra + np.sum((r - target) ** 2))
            sol = np.zeros(n)
            sol[keep] = r
            options.append((val, sol))
            if i and abs(loss[ix] - r @ dual @ r) < 1e-8:
                break
            dual += (moments[ix] - dual) * (2 / (i + 2))
    return min(options, key=lambda pair: pair[0])[1] if options else None


def fit_all(A, w, I, C, G, P, cap=0.125, budget=0.18):
    result = np.zeros_like(w)
    fallback = []
    pairs_count = 0
    for pairs in mirrored_core(w, C, G, P):
        pairs_count += int(len(pairs) > 1)
        q = np.concatenate([A[:, i][:, perm, :] for i, perm in pairs])
        y = np.array([w[i, perm] for i, perm in pairs])
        q -= np.einsum("kij,ki->kj", q, np.repeat(y, len(A), axis=0))[:, None, :]
        chosen = fit_pair(q, y, cap, budget)
        if chosen is None:
            fallback.extend(int(I[i]) for i, _ in pairs)
            continue
        for v, perm in pairs:
            result[v, perm] = chosen
    return result, pairs_count, fallback


def positions(mesh):
    a = np.empty(3 * len(mesh.vertices), np.float32)
    mesh.vertices.foreach_get("co", a)
    return a.reshape(-1, 3).astype(float)


def run(a):
    require(
        bpy.app.background and bpy.data.filepath, "use a new background Blender with a loaded .blend"
    )
    src = Path(bpy.data.filepath)
    api = bpy.data.texts[a.api_text].as_module()
    api.reset()
    obj = bpy.data.objects[a.mesh]
    require(
        obj.type == "MESH" and not obj.library and obj.data.users == 1, "expected local single-user mesh"
    )
    mods = [m for m in obj.modifiers if m.show_viewport]
    require(
        len([m for m in mods if m.type == "ARMATURE"]) == 1
        and all(m.type in {"ARMATURE", "TRIANGULATE"} for m in mods),
        "requires one linear skin, optional triangulation",
    )
    mod = next(m for m in mods if m.type == "ARMATURE")
    arm = mod.object
    require(
        arm
        and not mod.vertex_group
        and not mod.use_deform_preserve_volume
        and mod.use_vertex_groups
        and not mod.use_bone_envelopes,
        "unsupported skin mode",
    )
    require(
        all(b.bbone_segments == 1 for b in arm.data.bones if obj.vertex_groups.get(b.name)),
        "segmented B-Bones need a different sampler",
    )
    items = api.index()["library"]["items"]
    labels = [r["id"] for r in items]
    require(labels and len(set(labels)) == len(labels), "empty/duplicate pose identifier")
    names = {g.index: g.name for g in obj.vertex_groups if arm.data.bones.get(g.name)}
    painted = [
        {names[g.group]: float(g.weight) for g in v.groups if g.group in names and g.weight > 0}
        for v in obj.data.vertices
    ]
    ids = np.array([i for i, row in enumerate(painted) if len(row) > 4], dtype=int)
    result = dict(
        schema="ho.face.four/1",
        source=src.name,
        sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
        mesh=obj.name,
        vertices=len(painted),
        over_limit=len(ids),
        calibration=len(labels),
        max_weight_delta=a.max_weight_delta,
        max_drop=a.max_drop,
        apply=False,
        blender=bpy.app.version_string,
        api=a.api_text,
        calibration_ids=labels,
    )
    if len(ids) == 0:
        result.update(proposals=[], unresolved=[], reason="no over-limit vertices")
        return result
    groups = sorted({name for i in ids for name in painted[i]})
    require(
        all(arm.data.bones[n].use_deform and not obj.vertex_groups[n].lock_weight for n in groups),
        "there are locked or non-skinning groups, inspect these first",
    )
    size = max(len(painted[i]) for i in ids)
    columns = np.full((len(ids), size), -1, dtype=int)
    weights = np.zeros(columns.shape)
    for j, i in enumerate(ids):
        for k, (name, w) in enumerate(sorted(painted[i].items(), key=lambda r: (-r[1], r[0]))):
            columns[j, k] = groups.index(name)
            weights[j, k] = w
    require(np.max(np.abs(weights.sum(1) - 1.0)) < 1.0e-5, "normalize source weights before fitting")
    weights /= weights.sum(1)[:, None]
    mm = bpy.context.scene.unit_settings.scale_length * 1000.0
    basis = positions(obj.data)
    points = np.c_[basis[ids], np.ones(len(ids))]
    inverse = np.array([np.linalg.inv(np.array(arm.data.bones[n].matrix_local)) for n in groups])
    obj.data.calc_loop_triangles()
    tri = np.array([tuple(t.vertices) for t in obj.data.loop_triangles], dtype=int).reshape(-1, 3)
    tri = tri[np.isin(tri, ids).any(1)]
    region = np.unique(np.r_[tri.ravel(), ids])
    tri = np.searchsorted(region, tri)
    scope = np.searchsorted(region, ids)
    cases = []
    samples = []
    maximum = 0.0
    metric = np.array(obj.matrix_world)[:3, :3]
    require(np.linalg.matrix_rank(metric) == 3, "degenerate object transform")

    def evaluate():
        bpy.context.view_layer.update()
        current = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = current.data
        require(
            np.allclose(np.array(current.matrix_world)[:3, :3], metric, atol=1.0e-5),
            "a pose also moves the evaluated mesh object. Sample in a fixed local frame.",
        )
        require(len(mesh.vertices) == len(basis), "topology changed during sampling")
        return positions(mesh)[region] * mm

    def pose(code, half):
        api.reset(update=False)
        if code is not None:
            api.use(code, amount=0.57 if half else 1.0, update=False)
            if half and a.test_angles and labels.index(code) % 3 == 0:
                api.shot((42, -52, 84, -79)[labels.index(code) % 4], update=False)
        return evaluate()

    for code in [None] + labels:
        measured = pose(code, False)
        cases.append(measured)
        transform = np.linalg.inv(np.array(arm.matrix_world)) @ np.array(obj.matrix_world)
        skin = np.array([np.array(arm.pose.bones[n].matrix) for n in groups]) @ inverse
        palette = np.linalg.inv(transform) @ skin @ transform
        dirs = (
            np.einsum("gnij,gj->gni", palette[columns], points)[:, :, :3] * mm - measured[scope, None, :]
        )
        drift = float(np.linalg.norm(np.sum(weights[:, :, None] * dirs, axis=1), axis=-1).max())
        maximum = max(maximum, drift)
        require(
            drift < 0.003, f"{code} linear skin model drift {drift} mm. Check other keys or modifiers."
        )
        samples.append(dirs @ metric.T)
    print("Calibration complete", len(ids), "vertices", maximum, "mm", flush=True)
    fitted, pairs, missing = fit_all(
        np.array(samples), weights, ids, columns, groups, basis[ids] * mm, a.max_weight_delta, a.max_drop
    )
    del samples
    result.update(matched_pairs=pairs, unresolved=missing, linear_residual_mm=maximum)
    report = []
    for i, j in enumerate(ids):
        if int(j) in missing:
            continue
        require(
            abs(fitted[i].sum() - 1) < 1.0e-6
            and np.count_nonzero(fitted[i]) == 4
            and np.all(fitted[i] >= 0.0),
            f"invalid weights on {j}",
        )
        require(
            np.max(np.abs(fitted[i] - weights[i])) <= a.max_weight_delta + 1.0e-7
            and weights[i][fitted[i] == 0].sum() <= a.max_drop + 1.0e-7,
            "bounds exceeded",
        )
        after = {groups[columns[i, k]]: float(value) for k, value in enumerate(fitted[i]) if value > 0}
        report.append(dict(vertex=int(j), before=painted[j], after=after))
    result["proposals"] = report
    if missing:
        result["reason"] = "some points exceed permitted manual-control change, no full in-memory trial"
        return result

    # Always measure in the actual dependency graph. These edits disappear
    # with this independent process and never reach the saved file.
    cases.extend(pose(code, True) for code in labels)
    api.reset()
    old = np.array(cases)

    def apply(method):
        for item in report:
            j = item["vertex"]
            for name in item["before"]:
                obj.vertex_groups[name].remove([j])
            for name, value in method(item).items():
                obj.vertex_groups[name].add([j], float(value), "REPLACE")
        obj.data.update()
        bpy.context.view_layer.update()

    def rank(item):
        q = sorted(item["before"].items(), key=lambda r: (-r[1], r[0]))[:4]
        return {n: w / sum(v for _, v in q) for n, w in q}

    def normals(x):
        u = x[:, tri]
        return np.cross(u[:, :, 1] - u[:, :, 0], u[:, :, 2] - u[:, :, 0])

    def check(which):
        new = np.array([pose(None, False)] + [pose(code, h) for h in (False, True) for code in labels])
        e = np.linalg.norm((new[:, scope] - old[:, scope]) @ metric.T, axis=-1)
        n0, n1 = normals(old @ metric.T), normals(new @ metric.T)
        a0, a1 = np.linalg.norm(n0, axis=-1), np.linalg.norm(n1, axis=-1)
        flipped = ((n0 * n1).sum(-1) < 0) & (a0 > 0.0001)

        def metrics(start):
            part = e[start : start + len(labels)]
            i, j = np.unravel_index(part.argmax(), part.shape)
            ratios = (a1 / np.maximum(a0, 1.0e-10))[start : start + len(labels)]
            mask = a0[start : start + len(labels)] > 0.0001
            return dict(
                peak_mm=float(part[i, j]),
                pose=labels[i],
                vertex=int(ids[j]),
                rms_mm=float(np.sqrt(np.mean(part**2))),
                above_one_mm=int((part.max(1) > 1.0).sum()),
                above_point_three_mm=int((part.max(1) > 0.3).sum()),
                normal_reversal_count=int(flipped[start : start + len(labels)].sum()),
                min_area_ratio=float(np.min(ratios[mask])) if np.any(mask) else None,
                maxima_mm=dict(zip(labels, part.max(1).tolist())),
            )

        result[which] = dict(
            neutral_mm=float(e[0].max()), assets=metrics(1), validation=metrics(1 + len(labels))
        )
        print(
            which, result[which]["assets"]["peak_mm"], result[which]["validation"]["peak_mm"], flush=True
        )

    try:
        apply(rank)
        check("keep_largest")
        apply(lambda row: row["after"])
        check("fit")
    finally:
        apply(lambda row: row["before"])
        api.reset()
    for item in report:
        v = obj.data.vertices[item["vertex"]]
        restored = {
            names[g.group]: float(g.weight) for g in v.groups if g.group in names and g.weight > 0
        }
        require(restored == item["before"], f"failed to restore weights at {v.index}")
    test = evaluate()
    require(np.linalg.norm(test - old[0], axis=1).max() < 0.001, "neutral restore failed")
    result["validation_mode"] = "0.57 values" + (
        " plus alternating shot adjustments" if a.test_angles else ""
    )
    result["restored"] = True
    return result


if __name__ == "__main__":
    opt = options()
    data = run(opt)
    opt.report.parent.mkdir(parents=True, exist_ok=True)
    with opt.report.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
    print("FOUR_REPORT", data["over_limit"], "over", len(data["unresolved"]), "unresolved", opt.report)
