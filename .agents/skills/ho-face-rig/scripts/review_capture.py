"""仅在 Blender 后台的烘焙副本中直接复查形态键，不打键、不保存场景。"""
import argparse
import csv
import json
import math
import os
import re
import shutil
import subprocess as sp
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_capture import KEYS, fingerprint, local

LABELS = {"test": "TEST / SYNTHETIC", "unknown": "UNVERIFIED", "recorded": "RECORDED"}
INDEX = ["frame0", "elapsed_s", "row0", "source_s", "sample_elapsed_s", "sample_minus_target_s", "status", "used"]


def parse():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("prepared", type=local, help="prepare_capture.py 的输出目录")
    p.add_argument("out", type=local, help="新建输出目录")
    p.add_argument("--linear-preview",action="store_true",help="固定场景抽检线性求值和画面，未通过时自动回退到直接驱动")
    p.add_argument("--mesh", action="append", help="只驱动指定名称的网格。多件时重复此选项")
    p.add_argument("--view", choices=("scene", "yujiu"), default="scene", help="沿用场景相机，或使用羽啾 正交机位")
    p.add_argument("--yaw", default=0., type=float, help="羽啾机位水平转角，单位度")
    p.add_argument("--focus", choices=("face","mouth","eyes"), default="face", help="羽啾的整脸、唇齿或眼部检查机位")
    p.add_argument("--size", default=384, type=int, help="最长边像素")
    p.add_argument("--samples", type=int, default=8, help="Cycles 采样")
    p.add_argument("--crf", type=int, default=16, help="H.264 质量参数，二次合成建议 12")
    p.add_argument("--compute", choices=("CPU","OPTIX","CUDA","HIP","METAL","ONEAPI"), default="CPU",
                   help="仅在本次后台进程中选择 Cycles 设备。不保存偏好")
    p.add_argument("--no-denoise", action="store_true", help="对自发光、平涂材质避免降噪涂掉细线")
    p.add_argument("--height", type=int, help="羽啾眼口横向特写高度，偶数且不大于最长边")
    p.add_argument("--keep-frames", action="store_true", help="保留无字幕 PNG，测试图文件名带 TEST")
    p.add_argument("--ffmpeg-dir", type=local, help="ffmpeg、ffprobe 所在目录")
    a = p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None)
    if a.samples < 1 or a.size < 2 or not math.isfinite(a.yaw):
        p.error("采样与分辨率需为正数，转角需有限")
    if a.view != "yujiu" and (a.yaw or a.focus!="face"):
        p.error("--yaw 与局部检查仅用于 --view yujiu")
    if not 0 <= a.crf <= 51:
        p.error("CRF 应在 0 到 51 之间")
    if a.height is not None and (a.focus=="face" or a.height<2 or a.height%2 or a.height>a.size):
        p.error("--height 仅用于眼口检查，需为不超过 --size 的正偶数")
    if os.path.lexists(a.out):
        p.error("输出路径已存在，请指定新目录")
    return a


def load(a):
    q = json.loads((a.prepared/"quality.json").read_text(encoding="utf-8"))
    if q.get("schema") != "ho.face.review/1" or q.get("keys") != list(KEYS) or q.get("kind") not in LABELS:
        raise ValueError("无法识别报告版本、来源类型或通道表")
    pr = q["preview"]
    if pr["blocked"] or not pr["frames_with_values"]:
        raise ValueError(f"报告不允许回放 {pr['blocked']}")
    src = a.prepared/"timeline.csv"
    if pr["sha256"] != fingerprint(src):
        raise ValueError("时间序列已变动，请重新整理")
    with src.open(encoding="utf-8", newline="") as fp:
        reader = csv.DictReader(fp)
        if reader.fieldnames != INDEX + list(KEYS):
            raise ValueError("时间序列字段不匹配")
        rows = list(reader)
    if len(rows) != pr["frames"]:
        raise ValueError("时间序列长度不符")
    for i, r in enumerate(rows):
        if int(r["frame0"]) != i or not re.fullmatch(r"[A-Z+]+", r["status"]):
            raise ValueError(f"F{i} 序号或标记异常")
        if not all(0 <= float(r[k]) <= 1 for k in KEYS):
            raise ValueError(f"F{i} 存在无效输入")
    return q, rows


def targets(scene, names=None):
    selected = set(names) if names is not None else None
    if names is not None and (not selected or len(selected) != len(names)):
        raise ValueError("指定的输出网格名称必须非空且唯一")
    found = {}
    for obj in scene.objects:
        if selected is not None and obj.name not in selected:
            continue
        if obj.type != "MESH" or not (ks := obj.data.shape_keys):
            continue
        kb = ks.key_blocks
        absent = set(KEYS).difference(kb.keys())
        if len(absent) == len(KEYS):
            continue
        if absent or not ks.use_relative:
            raise ValueError(f"{obj.name} 需要完整 52 个相对键，缺 {sorted(absent)}")
        if obj.show_only_shape_key:
            raise ValueError(f"{obj.name} 仅显示活动键，请使用中性烘焙副本")
        controlled = tuple(kb[k] for k in KEYS)
        for key in controlled:
            if key.mute or key.relative_key != ks.reference_key or key.slider_min > 0 or key.slider_max < 1:
                raise ValueError(f"{obj.name}/{key.name} 需启用、相对基准且支持 0 到 1")
        active = [k.name for k in kb if k.name not in KEYS and not k.mute and abs(k.value) > 1e-6]
        if active:
            raise ValueError(f"{obj.name} 另有活动形态 {active[:5]}，需中性副本")
        found[obj.name] = controlled
    if selected is not None and selected != set(found):
        raise ValueError(f"指定的网格不存在或没有完整的面捕键 {sorted(selected-set(found))}")
    if not found:
        raise ValueError("当前场景没有带 52 个同名 ARKit 形态键的网格")
    return found


def setup(bpy, scene, a):
    r = scene.render
    height = getattr(a,"height",None)
    compute = getattr(a,"compute","CPU")
    if a.view == "yujiu":
        # 仅此显式选项使用羽啾 previews.py 的整脸机位与材质环境。
        from mathutils import Vector
        side = abs(a.yaw) == 90
        omit = {"头发-前侧", "头发-前内", "耳机"} if side or a.focus != "face" else set()
        if a.focus == "eyes":
            omit.add("头发-前")
        for obj in scene.objects:
            if obj.hide_get() or obj.hide_viewport or obj.name in omit:
                obj.hide_render = True
        cam = bpy.data.objects.new("review_camera", bpy.data.cameras.new("review"))
        scene.collection.objects.link(cam)
        scene.camera = cam
        cam.data.type = "ORTHO"
        cam.data.clip_start, cam.data.clip_end = .001, 50.
        cam.data.ortho_scale = .204 if side else .213
        angle = math.radians(a.yaw)
        direction = Vector((math.sin(angle), -math.cos(angle), 0))
        center = (0, -.081 if side else -.089, 1.318 if side else 1.322)
        if a.focus == "mouth":
            cam.data.ortho_scale = .082
            center = (0., -.103, 1.269)
        elif a.focus == "eyes":
            cam.data.ortho_scale = .164
            center = (0., -.067, 1.344)
        if height and a.focus=="eyes":
            cam.data.ortho_scale = .188
            center = (0., -.081, 1.344)
        if height and a.focus=="mouth":
            center = (0., -.111, 1.272)
        cam.location = Vector(center) + direction * .65
        cam.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
        scene.world = bpy.data.worlds.new("review_world")
        scene.world.use_nodes = True
        bg = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
        bg.inputs[0].default_value = (.32, .36, .42, 1.)
        bg.inputs[1].default_value = 1.
        v = scene.view_settings
        v.view_transform, v.look, v.exposure, v.gamma = "Standard", "None", 0., 1.
        scene.cycles.transparent_max_bounces, scene.cycles.max_bounces = 10, 1
        ratio = 1.
    else:
        if not scene.camera:
            raise ValueError("当前场景没有相机")
        ratio = r.resolution_x * r.pixel_aspect_x / (r.resolution_y * r.pixel_aspect_y)
    r.engine = "CYCLES"
    r.threads_mode, r.threads = "FIXED", 4
    scene.cycles.samples, scene.cycles.device = a.samples, "CPU"
    if compute!="CPU":
        pref = bpy.context.preferences.addons["cycles"].preferences
        pref.compute_device_type = compute
        pref.refresh_devices()
        cards = [card for card in pref.devices if card.type==compute]
        if not cards:
            raise RuntimeError(f"未发现可用的 {compute} 设备，请改用 --compute CPU")
        for card in pref.devices:
            card.use = card.type==compute
        scene.cycles.device = "GPU"
        print("REVIEW device",compute, [card.name for card in cards],flush=True)
    scene.cycles.use_denoising = not getattr(a,"no_denoise",False)
    r.use_persistent_data = True
    r.use_border = r.film_transparent = r.use_stamp = r.use_compositing = r.use_sequencer = False
    r.pixel_aspect_x = r.pixel_aspect_y = 1.
    r.resolution_percentage = 100
    r.resolution_x = max(2, round(a.size * min(1., ratio) / 2) * 2)
    r.resolution_y = max(2, round(a.size * min(1., 1 / ratio) / 2) * 2)
    if height:
        r.resolution_y = height
    r.image_settings.file_format, r.image_settings.color_mode, r.image_settings.color_depth = "PNG", "RGB", "8"
    r.use_file_extension = True
    return r.resolution_x, r.resolution_y


def tool(a, name):
    path = (a.ffmpeg_dir / (name + ".exe" if os.name == "nt" else name)) if a.ffmpeg_dir else shutil.which(name)
    if not path or not Path(path).is_file():
        raise ValueError(f"找不到 {name}，请用 --ffmpeg-dir 指定目录")
    return str(Path(path).resolve())


def command(cmd, cwd):
    run = sp.run(cmd, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace")
    if run.returncode:
        raise ValueError(run.stderr[-1000:] or f"{Path(cmd[0]).name} 失败")
    return run.stdout


def labels(work, rows, kind, inferred, w, h):
    # 标签滤镜前暂设每帧一秒，之后还原原定帧率，避免 ASS 厘秒舍入造成相邻帧串号。
    def stamp(i):
        return f"{i//3600}:{(i//60)%60:02d}:{i%60:02d}.00"
    text = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Info,Arial,17,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,1,12,4,8,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    with (work/"labels.ass").open("x", encoding="utf-8") as fp:
        fp.write(text)
        for i, row in enumerate(rows):
            clock = "est." if inferred else "t"
            title = f"{LABELS[kind]}    F{i:06d}    {clock} {float(row['elapsed_s']):.4f} s"
            line = f"row {int(row['row0'])}    {int(row['used'])}/52    {row['status']}"
            color = r"{\c&H93DEFC&}" if kind != "recorded" or row["status"] != "OK" else ""
            fp.write(f"Dialogue: 0,{stamp(i)},{stamp(i+1)},Info,,0,0,0,,{color}{title}\\N{line}\n")


def render(a):
    import bpy
    if not bpy.app.background or not bpy.data.filepath:
        raise ValueError("仅允许 Blender -b 在已加载的烘焙副本中运行")
    q, rows = load(a)
    ff, probe = tool(a, "ffmpeg"), tool(a, "ffprobe")
    filters = command([ff, "-hide_banner", "-filters"], a.prepared)
    if not re.search(r"\sass\s+V->V", filters):
        raise ValueError("此 ffmpeg 缺少 ass 字幕滤镜")
    if " libx264 " not in command([ff, "-hide_banner", "-encoders"], a.prepared):
        raise ValueError("此 ffmpeg 缺少 libx264 编码器")
    scene = bpy.context.scene
    meshes = targets(scene, getattr(a, "mesh", None))
    w, h = setup(bpy, scene, a)
    if not any(not scene.objects[n].hide_render for n in meshes):
        raise ValueError("所有受控网格都已禁止渲染")
    bpy.context.view_layer.update()
    cam = scene.camera
    projection = dict(type=cam.data.type, ortho=cam.data.ortho_scale, lens=cam.data.lens,
                      sensor=[cam.data.sensor_fit, cam.data.sensor_width, cam.data.sensor_height],
                      shift=[cam.data.shift_x, cam.data.shift_y], matrix=[list(x) for x in cam.matrix_world])
    fps, kind = Fraction(q["preview"]["fps"]), q["kind"]
    a.out.mkdir(parents=True)
    print(f"REVIEW {kind} 计 {len(rows)} 帧，网格 {list(meshes)}", flush=True)
    with tempfile.TemporaryDirectory(dir=a.out) as tmp:
        work = Path(tmp)
        frames = work/"frames"
        frames.mkdir()
        cached, mode = None, {"mode": "direct"}
        if getattr(a, "linear_preview", False):
            import linear_preview
            cached, mode = linear_preview.build(bpy, scene, meshes, KEYS, rows, work)
        prev = None
        for i, row in enumerate(rows):
            vals = tuple(float(row[n]) for n in KEYS)
            image = frames/f"{kind.upper()}_{i:06d}.png"
            if prev and vals == prev[0]:
                shutil.copyfile(prev[1], image)
            elif cached is not None:
                cached.apply(vals)
                linear_preview.draw(bpy, cached.scene, image)
                prev = vals, image
            else:
                for group in meshes.values():
                    for k, val in zip(group, vals):
                        k.value = val
                bpy.context.view_layer.update()
                scene.render.filepath = str(image.resolve())
                if "FINISHED" not in bpy.ops.render.render(write_still=True) or not image.exists():
                    raise ValueError(f"F{i} 未写出图像")
                for obj, group in meshes.items():
                    for k, val in zip(group, vals):
                        if abs(k.value - val) > 1e-5:
                            raise ValueError(f"F{i} {obj}/{k.name} 数值被其他动画或驱动覆盖")
                prev = vals, image
        width, height = max(w, 400), h+54
        labels(work, rows, kind, q["inferred_clock"], width, height)
        vf = (f"pad={width}:{height}:(ow-iw)/2:0:color=0x151D2C,setsar=1,"
              f"settb=expr=1/1000,setpts=N*1000,ass=labels.ass,settb=expr={fps.denominator}/{fps.numerator},setpts=N")
        command([ff, "-v", "error", "-n", "-nostdin", "-protocol_whitelist", "file",
                 "-framerate", str(fps), "-start_number", "0", "-i", f"frames/{kind.upper()}_%06d.png",
                 "-vf", vf, "-an", "-c:v", "libx264", "-crf", str(a.crf), "-threads", "4",
                 "-pix_fmt", "yuv420p", "-movflags", "+faststart", "review.mp4"], work)
        video = json.loads(command([probe, "-v", "error", "-protocol_whitelist", "file", "-count_frames",
                                   "-show_entries", "stream=nb_read_frames,avg_frame_rate,width,height",
                                   "-of", "json", "review.mp4"], work))["streams"][0]
        if int(video["nb_read_frames"]) != len(rows) or Fraction(video["avg_frame_rate"]) != fps:
            raise ValueError(f"输出帧率或帧数不符 {video}")
        with (work/"review.csv").open("x", encoding="utf-8", newline="") as fp:
            writer = csv.writer(fp)
            writer.writerow(["kind", "video_s", *INDEX])
            for i, row in enumerate(rows):
                writer.writerow([kind, float(i / fps), *(row[k] for k in INDEX)])
        manifest = dict(kind=kind, source_sha256=q["sha256"], timeline_sha256=q["preview"]["sha256"],
                        inferred_clock=q["inferred_clock"], source_rows_used=q["preview"].get("source_rows_used"),
                        model=Path(bpy.data.filepath).name, model_sha256=fingerprint(Path(bpy.data.filepath)),
                        meshes=list(meshes), evaluation=mode, camera=a.view, yaw=a.yaw, focus=a.focus, projection=projection,
                        rows_sha256=fingerprint(work/"review.csv"), render_size=[w, h], samples=a.samples, compute=a.compute, denoise=not a.no_denoise, crf=a.crf,
                        blender=bpy.app.version_string, fps=str(fps), video=video, video_sha256=fingerprint(work/"review.mp4"))
        (work/"review.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        for name in ("review.mp4", "review.csv", "review.json"):
            (work/name).rename(a.out/name)
        if a.keep_frames:
            frames.rename(a.out/"frames")
    print(f"REVIEW_OK {a.out/'review.mp4'}", flush=True)


if __name__ == "__main__":
    render(parse())
