"""Read-only inspection of captured eye channels and relative mesh deltas.

Plain Python accepts a final review directory. Blender background mode also
accepts the loaded scene or a separate FBX. Does not write animation or assets.
"""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_capture import KEYS, fingerprint, local

SIDES = ("Left", "Right")
OFF = tuple(k+s for k in ("eyeSquint", "noseSneer") for s in SIDES)


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def read_sequence(base):
    seq = json.loads((base / "sequence.json").read_text(encoding="utf8"))
    need(seq.get("schema") == "ho.face.sequence/1", "需要合成复查目录")
    index = base / "index.csv"
    need(fingerprint(index) == seq["index_sha256"] and
         fingerprint(base / "review.mp4") == seq["video_sha256"], "索引或视频与记录不符")
    with index.open(encoding="utf-8-sig", newline="") as f:
        src = csv.DictReader(f)
        fields = src.fieldnames or []
        required = set(KEYS) | {"global_frame0","take1","row0","kind","status"}
        need(len(fields) == len(set(fields)) and required <= set(fields), "缺通道或表头重复")
        rows = list(src)
    need(len(rows) == seq["frames"] and rows, "空序列或总帧数不符")
    for j,r in enumerate(rows):
        need(None not in r and None not in r.values() and int(r["global_frame0"]) == j
             and r["kind"] == seq["kind"], f"第 {j} 帧字段或来源异常")
        for k in KEYS:
            x = float(r[k])
            need(0 <= x <= 1, f"第 {j} 帧 {k} 超出预处理范围")
            r[k] = x
    return seq, rows


def input_report(rows):
    report = dict(frames=len(rows), hold_frames=sum("HOLD" in r["status"] for r in rows),
                  zero_throughout=[k for k in KEYS if all(r[k] == 0 for r in rows)])
    for side in SIDES:
        blink, squint = "eyeBlink"+side, "eyeSquint"+side
        sums = [r[blink]+r[squint] for r in rows]
        j = max(range(len(rows)), key=sums.__getitem__)
        r = rows[j]
        over = [i for i,x in enumerate(sums) if x > 1.]
        report[side] = dict(
            over_one=len(over), over_one_excluding_holds=sum("HOLD" not in rows[i]["status"] for i in over),
            blink_at_least_09=sum(row[blink] >= .9 for row in rows),
            peak=dict(frame0=j, take1=int(r["take1"]), row0=int(r["row0"]), status=r["status"],
                      blink=r[blink], squint=r[squint], total=sums[j],
                      cheek=r["cheekSquint"+side], nose=r["noseSneer"+side]))
    return report


def mapping(aliases):
    names = dict(zip(KEYS, KEYS))
    seen = set()
    for field, actual in aliases:
        need(field in names and actual and field not in seen, "未知通道或重复映射")
        seen.add(field)
        names[field] = actual
    need(len(set(names.values())) == len(names), "同一键不能被两个输入重复计数")
    return names


def stats(deltas, epsilon, region=False, basis=None):
    """All arrays are world-space millimetres from the relative reference."""
    import numpy as np
    out = {"keys":{}, "pairs":{}}
    for k,delta in deltas.items():
        need(np.isfinite(delta).all(), f"{k} 含无效坐标")
        mag = np.linalg.norm(delta, axis=1)
        item = dict(moved=int((mag > epsilon).sum()), max_mm=float(mag.max()))
        if region and len(delta) >= 3:
            p = basis-basis.mean(0)
            q = basis+delta
            q -= q.mean(0)
            u,_,vt = np.linalg.svd(p.T @ q)
            if np.linalg.det(u @ vt) < 0:
                u[:,-1] *= -1
            item["rigid_rms_mm"] = float(np.sqrt(np.sum((p @ u @ vt-q)**2)/len(delta)))
        out["keys"][k] = item
    for side in SIDES:
        anchor = "eyeBlink"+side
        if anchor not in deltas or not out["keys"][anchor]["moved"]:
            continue
        a = deltas[anchor]
        aa = float((a*a).sum())
        for k in ("eyeSquint", "eyeWide", "eyeLookDown", "cheekSquint", "noseSneer"):
            key = k+side
            if key not in deltas:
                continue
            b = deltas[key]
            dot = float((a*b).sum())
            bb = float((b*b).sum())
            out["pairs"][key] = dict(
                vs=anchor, parallel=dot/aa, cosine=dot/(aa*bb)**.5 if bb else None,
                shared=int(((np.linalg.norm(a,axis=1)>epsilon) & (np.linalg.norm(b,axis=1)>epsilon)).sum()))
    return out


def island(mesh, seed):
    import numpy as np
    need(0 <= seed < len(mesh.vertices), "连通块种子序号越界")
    links = [[] for _ in mesh.vertices]
    for edge in mesh.edges:
        a,b = edge.vertices
        links[a].append(b)
        links[b].append(a)
    seen = {seed}
    stack = [seed]
    while stack:
        for v in links[stack.pop()]:
            if v not in seen:
                seen.add(v)
                stack.append(v)
    return np.array(sorted(seen), dtype=int)


def probe(basis, deltas, upper, lower, rows):
    """Vertical point separation is signed. It is not an optical aperture."""
    need(upper != lower and 0 <= min(upper,lower) <= max(upper,lower) < len(basis), "测点无效")
    gap = float(basis[upper,2]-basis[lower,2])
    effects = {k:float(d[upper,2]-d[lower,2]) for k,d in deltas.items()}
    out = dict(upper=upper, lower=lower, basis_gap_mm=gap, delta_gap_mm=effects)
    if rows:
        need(set(effects) == set(KEYS), "测点回放需要该网格具备完整 52 键")
        for label, drop in (("raw", ()), ("simulate_input_off", OFF)):
            val = [gap+sum(r[k]*effects[k] for k in KEYS if k not in drop) for r in rows]
            j = min(range(len(rows)),key=val.__getitem__)
            out[label] = dict(omit=list(drop), min_mm=val[j], frame0=j, below_zero=sum(x<0 for x in val))
    return out


def meshes(a, rows):
    import bpy
    import numpy as np
    need(bpy.app.background, "请用独立后台 Blender")
    names = mapping(a.alias)
    if a.fbx:
        need(not bpy.data.filepath and a.fbx.suffix.lower() == ".fbx", "检查 FBX 时请从空白启动场景运行")
        before = {o.as_pointer() for o in bpy.data.objects}
        ok = bpy.ops.import_scene.fbx(filepath=str(a.fbx.resolve()), use_anim=False, use_image_search=False)
        need("FINISHED" in ok, "FBX 导入未完成")
        objs = [o for o in bpy.data.objects if o.as_pointer() not in before]
        src = a.fbx
    else:
        need(bpy.data.filepath, "需要已打开的模型文件")
        src = Path(bpy.data.filepath)
        objs = list(bpy.context.scene.objects)
    bpy.context.view_layer.update()
    scale = bpy.context.scene.unit_settings.scale_length*1000.
    report = dict(file=src.name, sha256=fingerprint(src), mm_per_unit=scale, epsilon_mm=a.epsilon_mm,
                  aliases=a.alias, meshes={}, islands={}, probes={})
    selected = set(a.mesh)
    chosen = {o.name:o for o in objs if o.type == "MESH" and (not selected or o.name in selected)}
    need(selected <= set(chosen), "找不到指定网格")
    if rows:
        need(not a.alias, "带别名的参考键须另行分析，不能直接回放实录")
    for name,o in sorted(chosen.items()):
        sk = o.data.shape_keys
        if not sk:
            continue
        active = {k:sk.key_blocks.get(n) for k,n in names.items() if n in sk.key_blocks}
        if not active:
            continue
        need(sk.use_relative, f"{name} 使用绝对形态键")
        axis = np.array(o.matrix_world.to_3x3(),dtype=float).T*scale
        base = sk.reference_key
        def points(key):
            arr = np.empty(len(key.data)*3,np.float32)
            key.data.foreach_get("co",arr)
            return arr.reshape(-1,3) @ axis
        orig = points(base)
        need(len(orig)>0 and np.isfinite(orig).all(), "空网格或参考坐标无效")
        deltas = {}
        unusual = {}
        for k,key in active.items():
            parent = key.relative_key
            need(key != base and parent is not None, f"{name} 的 {k} 没有相对参考")
            ref = orig if parent == base else points(parent)
            deltas[k] = points(key)-ref
            if key.mute or key.vertex_group or parent != base:
                unusual[k] = dict(mute=key.mute, group=key.vertex_group, relative=parent.name)
        record = stats(deltas,a.epsilon_mm)
        report["meshes"][name] = dict(vertices=len(orig), raw_only=unusual, **record)
        for mesh,seed,label in a.island:
            if mesh == name:
                need(label not in report["islands"], "连通块标签重复")
                ii = island(o.data,int(seed))
                result = stats({k:d[ii] for k,d in deltas.items()},a.epsilon_mm,True,orig[ii])
                report["islands"][label] = dict(mesh=name, seed=int(seed), vertices=len(ii), **result)
        for mesh,up,lo,label in a.probe:
            if mesh == name:
                need(label not in report["probes"], "测点标签重复")
                need(not rows or not unusual, f"{name} 上含遮罩、静音或非基形参考，不能直接叠加")
                report["probes"][label] = dict(mesh=name,**probe(orig,deltas,int(up),int(lo),rows))
    need(len(a.probe)==len(report["probes"]) and len(a.island)==len(report["islands"]), "测点或连通块所在网格无匹配键")
    records = list(report["meshes"].values())
    report["missing"] = [k for k in KEYS if all(k not in r["keys"] for r in records)]
    report["flat"] = [k for k in KEYS if k not in report["missing"] and
                      not any(r["keys"].get(k,{}).get("moved",0) for r in records)]
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sequence", type=local, help="成片目录，保留同眼原值和全片帧号")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--scene", action="store_true", help="后台 Blender 读取当前文件")
    g.add_argument("--fbx", type=local, help="后台 Blender 临时导入一个本地 FBX")
    p.add_argument("--mesh", action="append", default=[])
    p.add_argument("--alias", nargs=2, action="append", metavar=("STANDARD","ACTUAL"), default=[])
    p.add_argument("--island", nargs=3, action="append", metavar=("MESH","SEED","LABEL"), default=[])
    p.add_argument("--probe", nargs=4, action="append", metavar=("MESH","UP","DOWN","LABEL"), default=[])
    p.add_argument("--epsilon-mm", type=float, default=.02)
    p.add_argument("--out", type=local, required=True, help="新建 JSON 文件")
    a = p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None)
    need(not os.path.lexists(a.out) and a.out.parent.is_dir(), "输出已存在或目录不可用")
    need(math.isfinite(a.epsilon_mm) and a.epsilon_mm>=0, "位移阈值无效")
    geometry = a.scene or a.fbx
    need(geometry or a.sequence, "至少选择一个输入")
    need(geometry or not (a.mesh or a.probe or a.alias or a.island), "几何参数需要模型")
    out = dict(schema="ho.face.measure/1")
    rows = None
    if a.sequence:
        seq, rows = read_sequence(a.sequence)
        out["input"] = dict(kind=seq["kind"], index_sha256=seq["index_sha256"],
                            model_sha256=seq["model_sha256"], **input_report(rows))
    if geometry:
        out["geometry"] = meshes(a, rows)
        if rows:
            out["same_model"] = seq["model_sha256"] == out["geometry"]["sha256"]
            need(out["same_model"] or not a.probe, "同帧测点复查要使用原成片对应的模型")
    payload = json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False)
    with a.out.open("x",encoding="utf8") as dst:
        dst.write(payload+"\n")
    print("MEASURE OK", a.out.name)


if __name__ == "__main__":
    main()

