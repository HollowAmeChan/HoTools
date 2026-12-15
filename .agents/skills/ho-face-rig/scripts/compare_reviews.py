"""把两次同输入复查并排显示。默认核对版本迭代，可显式选择同模型双机位。"""
import argparse
import csv
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_capture import INDEX, KEYS, command, fingerprint, load, local, tool


def label(value):
    if not 0 < len(value.strip()) <= 24 or re.search(r"[\x00-\x1f{}\\]", value):
        raise argparse.ArgumentTypeError("标题用 1–24 字，勿含控制字符、反斜线或花括号")
    return value.strip()


def read_side(directory, q, rows, fps, probe):
    doc = json.loads((directory / "review.json").read_text(encoding="utf8"))
    for field, target in (("kind", q["kind"]), ("source_sha256", q["sha256"]),
                          ("timeline_sha256", q["preview"]["sha256"])):
        if doc[field] != target:
            raise ValueError(f"{directory.name} 的 {field} 不同，禁止错位对比")
    if Fraction(doc["fps"]) != fps:
        raise ValueError("两侧帧率必须与时间轴一致")
    movie, lines = directory / "review.mp4", directory / "review.csv"
    if doc["video_sha256"] != fingerprint(movie) or doc.get("rows_sha256") != fingerprint(lines):
        raise ValueError("视频或帧索引已变动，或旧版没有索引哈希。请用当前复查脚本重渲")
    with lines.open(encoding="utf8", newline="") as f:
        data = list(csv.DictReader(f))
    if len(rows) != len(data):
        raise ValueError("索引长度不符")
    for i, (raw, saved) in enumerate(zip(rows, data)):
        if any(saved[k] != raw[k] for k in INDEX) or saved["kind"] != q["kind"]:
            raise ValueError(f"{directory.name} 和时间轴在 F{i} 的输入帧信息不同")
        if abs(float(saved["video_s"])-float(i/fps)) > 1e-7:
            raise ValueError(f"F{i} 显示时间不符")
    actual = probe_video(probe, movie)
    if actual != doc["video"] or int(actual["nb_read_frames"]) != len(rows) or Fraction(actual["avg_frame_rate"]) != fps:
        raise ValueError("视频实际帧数、帧率或尺寸与记录不符")
    return doc


def probe_video(probe, path):
    r = command([probe, "-v", "error", "-protocol_whitelist", "file", "-count_frames",
                 "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames,avg_frame_rate,width,height",
                 "-of", "json", str(path.resolve())], path.parent)
    return json.loads(r)["streams"][0]


def write_overlay(dst, rows, w, h, titles):
    def clock(i):
        return f"{i//3600}:{(i//60)%60:02d}:{i%60:02d}.00"
    contents = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Head,Microsoft YaHei,22,&H00FDFCFD,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
Style: Data,Arial,18,&H00E6EE95,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    with dst.open("x", encoding="utf8") as f:
        f.write(contents)
        for j, txt in enumerate(titles):
            col = r"\c&HFFDAB9&" if j == 0 else r"\c&HE2F59D&"
            size = min(22, int((w//2-25)/max(len(txt)+3,1)))
            pos = fr"{{\pos({(2*j+1)*w//4},20)\fs{size}{col}}}"
            f.write(f"Dialogue: 0,{clock(0)},{clock(len(rows))},Head,,0,0,0,,{pos}{'AB'[j]}   {txt}\n")
        for i, row in enumerate(rows):
            active = sorted(((float(row[k]), k) for k in KEYS if float(row[k]) >= .005), reverse=True)
            limit = 3 if w < 960 else 4
            line = "      ".join(f"{k}  {v:.2f}" for v,k in active[:limit])
            if not line:
                line = "Neutral" if int(row["used"]) else "No valid sample"
            pos = fr"{{\pos({w//2},{h-18})}}"
            f.write(f"Dialogue: 0,{clock(i)},{clock(i+1)},Data,,0,0,0,,{pos}{line}\n")


def compare(a):
    if os.path.lexists(a.out):
        raise FileExistsError(a.out)
    ff, probe = tool(a, "ffmpeg"), tool(a, "ffprobe")
    q, rows = load(a)
    fps = Fraction(q["preview"]["fps"])
    if len(rows) >= 36000:
        raise ValueError("请分段比较，单段少于 36000 帧")
    sides = (a.first, a.second)
    docs = [read_side(s, q, rows, fps, probe) for s in sides]
    A, B = docs
    if A["render_size"] != B["render_size"] or A["video"] != B["video"]:
        raise ValueError("渲染尺寸和编码参数不一致，请统一设置")
    if a.views:
        if A["model_sha256"] != B["model_sha256"]:
            raise ValueError("双机位需同一份模型")
    else:
        for key in ("camera","focus","projection","yaw","samples","blender","compute","denoise","crf"):
            if A.get(key) != B.get(key):
                raise ValueError(f"迭代对比的 {key} 不同，请固定机位和采样")
    w = A["video"]["width"] * 2
    h = A["video"]["height"] + 76
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.out.parent) as temp:
        work = Path(temp)
        output = work / "compare.mp4"
        write_overlay(work / "compare.ass", rows, w, h, (a.left,a.right))
        vf = (f"[0:v][1:v]hstack=inputs=2,pad={w}:{h}:0:40:color=0x0F1725,setsar=1,"
              f"settb=expr=1/1000,setpts=N*1000,ass=compare.ass,settb=expr={fps.denominator}/{fps.numerator},setpts=N")
        cmd = [ff, "-v", "error", "-nostdin", "-n"]
        for s in sides:
            cmd += ["-protocol_whitelist", "file", "-i", str((s/"review.mp4").resolve())]
        command(cmd+["-filter_complex", vf, "-an", "-c:v", "libx264", "-threads", "4",
                     "-pix_fmt", "yuv420p", "-crf", "15", "-movflags", "+faststart", output.name], work)
        actual = probe_video(probe, output)
        if ((actual["width"],actual["height"]) != (w,h) or Fraction(actual["avg_frame_rate"]) != fps
                or int(actual["nb_read_frames"]) != len(rows)):
            raise ValueError(f"并排视频核对未通过 {actual}")
        result = dict(mode="views" if a.views else "revisions", labels=[a.left,a.right], kind=q["kind"],
                      source_sha256=q["sha256"], timeline_sha256=q["preview"]["sha256"], inputs=docs,
                      video=actual, video_sha256=fingerprint(output))
        (work/"compare.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),encoding="utf8")
        shutil.copyfile(a.prepared/"timeline.csv",work/"compare.csv")
        a.out.mkdir()
        for filename in ("compare.mp4","compare.json","compare.csv"):
            (work/filename).rename(a.out/filename)
    print("COMPARE OK", q["kind"], len(rows), fps, a.out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("prepared", "first", "second", "out"):
        parser.add_argument(arg, type=local)
    parser.add_argument("--views", action="store_true", help="同一模型，允许机位不同")
    parser.add_argument("--left", type=label, default="调整前")
    parser.add_argument("--right", type=label, default="调整后")
    parser.add_argument("--ffmpeg-dir", type=local)
    try:
        compare(parser.parse_args())
    except (ValueError, KeyError, TypeError, csv.Error, OSError, IndexError, ZeroDivisionError) as exc:
        raise SystemExit(f"无法比较。{exc}")
