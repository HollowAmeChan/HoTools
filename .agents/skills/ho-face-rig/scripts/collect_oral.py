"""Sample a trusted face rig, baked facial keys, or evaluated keyframe rows.

The JSON region map belongs with the project. Never save the open .blend.
World space must face -Y with Z up, or supply the fixed face_from_world matrix.
"""
import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch_oral as oral

require = oral.require


def valid_csv(path, names, disabled):
    """Read already prepared numeric input. No interpolation, clamping or normalization."""
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        header = rows.fieldnames
        require(header and len(header) == len(set(header)) and set(names) <= set(header), "missing/duplicate channels")
        labels, values = [], []
        for i, row in enumerate(rows):
            require(None not in row, "extra CSV field")
            parts = [f"{path.parent.name}/{path.stem}/{i}"]
            parts.extend(f"{k}={row[k]}" for k in ("id", "frame0", "row0", "elapsed_s", "status") if row.get(k))
            labels.append("/".join(parts))
            values.append([float(row[k]) for k in names])
    w = np.array(values, dtype=float)
    require(len(w) and np.isfinite(w).all() and w.min() >= 0 and w.max() <= 1, "expected 0..1")
    require(set(disabled) <= set(names), "unknown disabled channel")
    for k in disabled:
        w[:, list(names).index(k)] = 0.
    return labels, w


def geometry(bpy, spec):
    names = spec["objects"]
    require(isinstance(names, list) and names and len(set(names)) == len(names), "mesh order")
    objects = [bpy.context.scene.objects[n] for n in names]
    sizes = [len(o.data.vertices) for o in objects]
    require(all(o.type == "MESH" for o in objects) and sizes == spec["counts"], "vertex counts changed")
    # Work only with index-preserving evaluated meshes. Rebuild the map after a topology change.
    def topology(mesh):
        e = np.empty(2*len(mesh.edges), dtype=np.int32)
        mesh.edges.foreach_get("vertices", e)
        return e
    order = [topology(o.data) for o in objects]
    def pairs(e):
        a, b = np.sort(e.astype(np.int64).reshape(-1, 2), axis=1).T
        return np.sort((a << 32) | b)
    def overlay(mesh):
        # Triangulate can add or reorder diagonals without changing indices.
        base = pairs(topology(mesh))
        diag = set()
        for f in mesh.polygons:
            poly = sorted(f.vertices)
            for j, i in enumerate(poly):
                diag.update((int(i)<<32) | int(k) for k in poly[j+1:])
        return base, np.asarray(sorted(diag), dtype=np.int64)
    overlays = [None]*len(objects)
    def compatible(index, mesh, raw):
        evaluated = topology(mesh)
        if np.array_equal(evaluated, raw):
            return True
        if overlays[index] is None:
            overlays[index] = overlay(objects[index].data)
        base, allowed = overlays[index]
        test = pairs(evaluated)
        return (np.isin(base, test, assume_unique=True).all() and
                np.isin(test, allowed, assume_unique=True).all())
    matrix = np.asarray(spec.get("face_from_world", np.eye(4)), dtype=float)
    require(matrix.shape == (4, 4) and np.isfinite(matrix).all() and
            abs(np.linalg.det(matrix[:3, :3])) > 1.e-12 and np.allclose(matrix[3], [0, 0, 0, 1]), "matrix")
    units = float(spec.get("mm_per_unit", bpy.context.scene.unit_settings.scale_length*1000.))
    require(0 < units and np.isfinite(units), "millimetre scale")
    def read():
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        coords = []
        for index, (obj, n, topo) in enumerate(zip(objects, sizes, order)):
            ev = obj.evaluated_get(graph)
            mesh = ev.data
            require(len(mesh.vertices) == n and compatible(index, mesh, topo),
                    f"{obj.name} evaluated topology changed")
            p = np.empty(n*3, dtype=np.float32)
            mesh.vertices.foreach_get("co", p)
            m = matrix @ np.asarray(ev.matrix_world)
            coords.append((p.reshape(-1,3) @ m[:3,:3].T + m[:3,3])*units)
        points = np.concatenate(coords)
        require(np.isfinite(points).all(), "nonfinite geometry")
        return points
    return read


def from_rig(bpy, a, read):
    api = bpy.data.texts[a.api_text].as_module()
    obj = api.host()
    ad = obj.animation_data
    require(not ad or (not ad.action and not (ad.use_nla and ad.nla_tracks)), "animated control rig")
    library = api.index()["library"]["items"]
    rows = json.loads(a.cases.read_text("utf-8-sig")) if a.cases else [
        {"id": x["category"]+"/"+x["id"], "use": [x["id"]]} for x in library]
    require(isinstance(rows, list) and rows, "no poses")
    api.reset()
    basis = read()
    result, ids = [], []
    for row in rows:
        require(not set(row)-{"id", "use", "values", "points_mm", "shot"}, "unknown pose field")
        require(isinstance(row.get("use", []), list), "use expects a list")
        require(isinstance(row["id"], str) and row["id"], "pose label")
        if not a.sequential:
            api.reset(update=False)
        for k in row.get("use", []):
            api.use(k, update=False)
        if "values" in row:
            api.set_values(row["values"], update=False)
        for name, xyz in row.get("points_mm", {}).items():
            api.point(name, xyz, update=False)
        if "shot" in row:
            api.shot(row["shot"], update=False)
        obj.update_tag()
        result.append(read())
        ids.append(row["id"])
    return dict(basis=basis, poses=np.stack(result), labels=ids)


def from_capture(bpy, a, read, names):
    from review_capture import targets, KEYS
    blocks = targets(bpy.context.scene, names)
    inputs = [valid_csv(path, KEYS, a.disable) for path in a.csv]
    labels = [name for names, _ in inputs for name in names]
    w = np.concatenate([values for _, values in inputs])
    def apply(row):
        for ks in blocks.values():
            for block, value in zip(ks, row):
                if block.value != float(value):
                    block.value = float(value)
        p = read()
        require(all(abs(block.value-value) < 2.e-6 for ks in blocks.values()
                    for block, value in zip(ks, row)), "a driver or action changed the input")
        return p
    basis = apply(np.zeros(len(KEYS)))
    if a.exact:
        return dict(basis=basis, poses=np.stack([apply(row) for row in w]), labels=labels)
    delta = np.stack([apply(row)-basis for row in np.eye(len(KEYS))])
    probes = np.unique(np.r_[np.linspace(0, len(w)-1, min(len(w), 8), dtype=int),
                             np.argmax(w, axis=0), np.argmax(w.sum(axis=1))])
    peak = 0.
    for i in probes:
        guess = basis + np.tensordot(w[i], delta, axes=1)
        err = np.linalg.norm(guess-apply(w[i]), axis=1)
        peak = max(peak, float(err.max()))
    require(peak <= a.tolerance_mm, f"nonlinear output {peak:.6g} mm; use --exact")
    print("CHECKED", len(probes), "mixed rows", peak, "mm")
    return dict(basis=basis, labels=labels, deltas=delta, weights=w,
                channels=KEYS, probe_mm=peak, probe_rows=probes)


def run(a):
    import bpy
    require(bpy.app.background and bpy.data.filepath, "use a background .blend copy")
    require(not a.out.is_symlink() and a.out.suffix.lower() == ".npz" and not a.out.exists(), "new .npz path")
    require(not any((p/".git").exists() for p in a.out.resolve().parents), "keep data outside Git")
    require((a.api_text or not (a.sequential or a.cases)) and (a.csv or not (a.disable or a.exact)), "input mode")
    require(np.isfinite(a.tolerance_mm) and a.tolerance_mm > 0, "tolerance")
    spec = json.loads(a.map.read_text("utf-8-sig"))
    mapping = {k: np.asarray(spec[k]) for k in (*oral.ZONES, "root_upper", "root_lower")}
    read = geometry(bpy, spec)
    oral.OralGuard(read(), mapping, {k:mapping["root_"+k] for k in ("upper", "lower")})
    samples = from_rig(bpy, a, read) if a.api_text else from_capture(bpy, a, read, spec.get("drive", spec["objects"]))
    labels = samples["labels"]
    require(len(set(labels)) == len(labels), "duplicate row labels")
    meta = {"tool": oral.digest(__file__), "map": oral.digest(a.map), "blend": oral.digest(bpy.data.filepath),
            "blender": bpy.app.version_string, "api": a.api_text, "disabled": a.disable, "sequence": a.sequential,
            "cases": oral.digest(a.cases) if a.cases else None, "csv": [oral.digest(p) for p in a.csv or []]}
    with a.out.open("xb") as f:
        np.savez(f, schema=oral.VERSION, meta=json.dumps(meta), **mapping, **samples)
    print("SAMPLED", len(labels), "rows", a.out.name)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--map", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--api-text", help="trusted rig API in the opened file")
    mode.add_argument("--csv", type=Path, nargs="+", help="prepared CSV files with all 52 columns")
    p.add_argument("--cases", type=Path)
    p.add_argument("--sequential", action="store_true")
    p.add_argument("--exact", action="store_true", help="evaluate each capture row inside Blender")
    p.add_argument("--disable", nargs="+", default=[])
    p.add_argument("--tolerance-mm", type=float, default=.003)
    run(p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None))


if __name__ == "__main__":
    main()
