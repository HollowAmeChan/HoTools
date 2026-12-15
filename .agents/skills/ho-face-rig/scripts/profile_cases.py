"""Render short, matched Yujiu profile views for selected frames of a review.

Runs in background Blender on the baked copy, not the animation master.
Uses the same frozen, constant-rate timelines as compose_review.py.
"""

import argparse
import hashlib
import json
import os
from fractions import Fraction
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_capture as cap
from compare_reviews import probe_video

YAW = (-90, -42, 90)
HIDE = ("头发-前", "头发-前内", "头发-前侧", "耳机")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def row_hash(rows):
    # Bind every encoded view to its exact movie row, including zeroed channels.
    fields = cap.INDEX + list(cap.KEYS)
    return hashlib.sha256(
        json.dumps([[r[k] for k in fields] for r in rows], separators=(",", ":")).encode()
    ).hexdigest()


def encode(ff, probe, work, dest, fps, size, n):
    args = [ff, "-v", "error", "-nostdin", "-n", "-filter_complex_threads", "2"]
    for i in range(len(YAW)):
        args += ["-threads", "2", "-framerate", str(fps), "-start_number", "0", "-i", f"v{i}_%05d.png"]
    args += [
        "-filter_complex",
        "[0:v][1:v][2:v]hstack=inputs=3,format=yuv420p[out]",
        "-map",
        "[out]",
        "-an",
        "-threads",
        "4",
        "-c:v",
        "libx264",
        "-crf",
        "14",
        "-bf",
        "0",
        "-preset",
        "veryfast",
        "-g",
        str(min(n, 12)),
        "-movflags",
        "+faststart",
        str(dest.resolve()),
    ]
    cap.command(args, work)
    info = probe_video(probe, dest)
    require(
        int(info["nb_read_frames"]) == n
        and Fraction(info["avg_frame_rate"]) == fps
        and (int(info["width"]), int(info["height"])) == (size * 3, size),
        "转面时长或画幅不符",
    )


def inputs(folders):
    seq = []
    takes = []
    fps = kind = None
    for p in folders:
        q, rows = cap.load(SimpleNamespace(prepared=p))
        pr = q["preview"]
        require(not pr.get("row_window"), "请按恒帧率主片时间轴取窗")
        speed = Fraction(pr["fps"])
        if fps is None:
            fps = speed
            kind = q["kind"]
        require(q["kind"] == kind and speed == fps, "不得混合不同来源或播放速率")
        takes.append(
            dict(
                source_sha256=q["sha256"],
                timeline_sha256=pr["sha256"],
                frame0=len(seq),
                end_exclusive=len(seq) + len(rows),
            )
        )
        seq.extend(rows)
    return seq, takes, kind, fps


def render(a):
    import bpy

    require(bpy.app.background and bpy.data.filepath, "请在新的 Blender 后台进程中打开烘焙副本")
    require(not os.path.lexists(a.out), "请用新目录")
    source = Path(bpy.data.filepath)
    model = cap.fingerprint(source)
    scene = bpy.context.scene
    require(a.view == "yujiu" and bpy.data.texts.get("YQ_Review.py"), "本机位仅用于羽啾烘焙副本")
    require(
        a.size > 32 and not a.size % 2 and a.samples > 0 and a.radius >= 0, "尺寸应取正偶数，半径不小于零"
    )
    seq, takes, kind, fps = inputs(a.prepared)
    require(
        all(0 <= n < len(seq) for n in a.frame) and len(set(a.frame)) == len(a.frame), "复查帧超限或重复"
    )
    ff, probe = cap.tool(a, "ffmpeg"), cap.tool(a, "ffprobe")
    targets = cap.targets(scene)
    a.focus = "face"
    a.yaw = 90
    wh = cap.setup(bpy, scene, a)
    require(wh == (a.size, a.size), "预期方形机位")
    for name in HIDE:
        o = scene.objects.get(name)
        if o:
            o.hide_render = True
    camera = scene.camera
    from mathutils import Vector
    import math

    report = dict(
        schema="ho.face.profiles/1",
        kind=kind,
        model_sha256=model,
        fps=str(fps),
        takes=takes,
        yaw=list(YAW),
        size=a.size,
        objects=list(targets.keys()),
        hidden=list(HIDE),
        blender=bpy.app.version_string,
        compute=a.compute,
        samples=a.samples,
        denoise=not a.no_denoise,
        radius=a.radius,
        clips=[],
    )
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.out.parent) as tmp:
        folder = Path(tmp) / "views"
        folder.mkdir()
        for center in sorted(a.frame):
            take = next(t for t in takes if t["frame0"] <= center < t["end_exclusive"])
            lo = max(take["frame0"], center - a.radius)
            hi = min(take["end_exclusive"], center + 1 + a.radius)
            clip = seq[lo:hi]
            with tempfile.TemporaryDirectory(dir=tmp) as stage:
                work = Path(stage)
                for i, yaw in enumerate(YAW):
                    m = math.radians(yaw)
                    axis = Vector((math.sin(m), -math.cos(m), 0.0))
                    point = (0.0, -0.081, 1.318) if abs(yaw) == 90 else (0.0, -0.089, 1.322)
                    camera.data.ortho_scale = 0.204 if abs(yaw) == 90 else 0.213
                    camera.location = Vector(point) + axis * 0.65
                    camera.rotation_euler = (-axis).to_track_quat("-Z", "Y").to_euler()
                    for j, row in enumerate(clip):
                        for keys in targets.values():
                            for k in keys:
                                k.value = float(row[k.name])
                        bpy.context.view_layer.update()
                        scene.render.filepath = str(work / f"v{i}_{j:05d}.png")
                        bpy.ops.render.render(write_still=True)
                video = folder / f"F{center:06d}.mp4"
                encode(ff, probe, work, video, fps, a.size, len(clip))
                report["clips"].append(
                    dict(
                        frame0=lo,
                        end_exclusive=hi,
                        center=center,
                        rows_sha256=row_hash(clip),
                        video_sha256=cap.fingerprint(video),
                    )
                )
            print("ANGLE_CASE", center, lo, hi, video.stat().st_size, flush=True)
        require(model == cap.fingerprint(source), "渲染时模型文件已变化")
        (folder / "profiles.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
        )
        require(not os.path.lexists(a.out), "输出路径被占用")
        folder.rename(a.out)
    print("PROFILES_OK", len(report["clips"]), a.out, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=cap.local)
    p.add_argument("--view", choices=("yujiu",), required=True)
    p.add_argument("--prepared", action="append", type=cap.local, required=True)
    p.add_argument("--frame", action="append", type=int, required=True, help="主片全局帧号，从 0 计")
    p.add_argument("--radius", type=int, default=12)
    p.add_argument("--size", type=int, default=576)
    p.add_argument("--compute", choices=("CPU", "CUDA", "OPTIX", "HIP", "METAL", "ONEAPI"), default="CPU")
    p.add_argument("--samples", type=int, default=14)
    p.add_argument("--no-denoise", action="store_true")
    p.add_argument("--ffmpeg-dir", type=cap.local)
    render(p.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else None))
