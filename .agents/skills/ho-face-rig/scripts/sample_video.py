"""离线按显示帧号或实际 PTS 取小窗。仅需 Python 3 和 ffprobe、ffmpeg。"""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import tempfile
from fractions import Fraction
from pathlib import Path

LIMIT = 120
LOCAL = ["-protocol_whitelist", "file", "-format_whitelist",
         "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,asf,mpeg,mpegts,flv,ogg"]


def numbers(text):
    values = [int(v) for v in text.split(",")]
    if min(values) < 0:
        raise argparse.ArgumentTypeError("需要非负整数，用英文逗号分隔")
    return values


def parse():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video", type=Path, help="本机已有的单个视频文件")
    p.add_argument("out", type=Path, help="新建目录，已存在时拒绝写入")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--frames", type=numbers, help="从 0 计的显示帧号，如 6,9,12")
    mode.add_argument("--start", type=Fraction, help="从首帧起的秒数，含起点")
    p.add_argument("--end", type=Fraction, help="终点秒数，不含终点")
    p.add_argument("--step", type=Fraction, help="间隔秒数，取各时刻起首个可见帧")
    p.add_argument("--crop", type=numbers, help="原画幅左上角起 x,y,w,h，先裁后缩")
    p.add_argument("--width", type=int, help="输出宽度，保持比例，默认不缩放")
    p.add_argument("--sheet", action="store_true", help="附加顺序接触表 contact.jpg")
    p.add_argument("--ffmpeg-dir", type=Path, help="ffmpeg 和 ffprobe 所在目录，默认用 PATH")
    a = p.parse_args()
    if a.frames:
        if a.end is not None or a.step is not None:
            p.error("--frames 不能与时间参数混用")
        a.frames = sorted(set(a.frames))
        count = len(a.frames)
    else:
        if a.end is None or a.step is None or not (0 <= a.start < a.end and a.step > 0):
            p.error("时间模式需要 0 ≤ --start < --end 且 --step > 0")
        count = (a.end - a.start) / a.step
    if count > LIMIT:
        p.error(f"单次最多 {LIMIT} 个采样点，请缩小窗口或加大间隔")
    if a.width is not None and a.width < 1:
        p.error("--width 需要正整数")
    for path in (a.video, a.out, a.ffmpeg_dir):
        if path and (str(path).startswith(("\\\\", "//")) or "://" in str(path)):
            p.error("只接受本机路径")
    if not a.video.is_file():
        p.error("找不到本地视频文件")
    if os.path.lexists(a.out):
        p.error("输出路径已存在，请指定一个新目录")
    return a


def run(cmd, cwd=None):
    r = sp.run(cmd, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise ValueError(r.stderr.strip()[-600:] or f"{Path(cmd[0]).name} 运行失败")
    return r


def select_frames(probe, a, base):
    # 从首帧按显示顺序计数，避免用平均帧率或关键帧跳转推算帧号。
    cmd = probe + ["-show_frames", "-show_entries", "frame=pts,pkt_pts",
                   "-of", "compact=p=1:nk=0", str(a.video)]
    wanted = set(a.frames or [])
    rows, target, first, prev = [], a.start, None, None
    with sp.Popen(cmd, stdout=sp.PIPE, stderr=sp.STDOUT) as proc:
        try:
            frames = (line for line in proc.stdout if line.startswith(b"frame|"))
            for n, line in enumerate(frames):
                match = re.search(rb"\|(?:pkt_)?pts=(-?\d+)", line)
                if not match:
                    raise ValueError(f"F{n} 缺少原始 PTS，无法可靠取样")
                pts = int(match[1])
                if first is None:
                    first = pts
                if prev is not None and pts < prev:
                    raise ValueError(f"F{n} 时间戳倒退，请先核查片源")
                prev = pts
                t = (pts - first) * base
                if a.frames:
                    if n not in wanted:
                        continue
                    wanted.remove(n)
                    done = not wanted
                else:
                    if t >= a.end:
                        break
                    if t < target:
                        continue
                    while target <= t:
                        target += a.step
                    done = target >= a.end
                rows.append((n, pts, t))
                if done:
                    break
            else:
                if proc.wait():
                    raise ValueError("ffprobe 解码失败，请检查片源")
        finally:
            if proc.poll() is None:
                proc.terminate()
    if wanted:
        raise ValueError(f"帧号超出片源范围 {sorted(wanted)}")
    if not rows:
        raise ValueError("窗口内没有可用画面，请核查秒数和片源")
    return first, rows


def main(a):
    def tool(name):
        if a.ffmpeg_dir:
            exe = a.ffmpeg_dir / (name + ".exe" if os.name == "nt" else name)
        else:
            exe = shutil.which(name)
        if not exe or not Path(exe).is_file():
            raise ValueError(f"找不到 {name}，请设置 --ffmpeg-dir")
        return str(Path(exe).resolve())

    probe = [tool("ffprobe"), "-v", "error", *LOCAL, "-select_streams", "V:0"]
    ff = [tool("ffmpeg"), "-n", "-nostdin", "-hide_banner", "-nostats", "-xerror"]
    info = run(probe + ["-show_entries", "stream=index,width,height,time_base",
                        "-of", "json", str(a.video)])
    streams = json.loads(info.stdout).get("streams")
    if not streams:
        raise ValueError("没有视频流")
    stream = streams[0]
    base = Fraction(stream["time_base"])
    w, h = stream["width"], stream["height"]
    crop = a.crop or [0, 0, w, h]
    if len(crop) != 4 or not min(crop[2:]) or crop[0] + crop[2] > w or crop[1] + crop[3] > h:
        raise ValueError(f"裁框应在原始 {w}×{h} 画幅内，格式为 x,y,w,h")
    x, y, cw, ch = crop
    first, rows = select_frames(probe, a, base)
    select = "+".join(f"eq(n,{n})" for n, _, _ in rows)
    filters = [f"select='{select}'", "showinfo=checksum=0"]
    if x % 2 or y % 2:  # 防止 4:2:0 的奇数裁切原点引入色度偏移。
        filters.append("format=rgb24")
    filters.append(f"crop={cw}:{ch}:{x}:{y}:exact=1")
    if a.width:
        filters.append(f"scale={a.width}:-1:flags=lanczos")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.out.parent) as temp:
        work = Path(temp)
        result = run(ff + [*LOCAL, "-copyts", "-noautorotate", "-i", str(a.video.resolve()),
                           "-map", "0:V:0", "-vf", ",".join(filters), "-vsync", "0",
                           "-frames:v", str(len(rows)), "-threads:v", "1", "%03d.png"], work)
        pts = re.findall(r"Parsed_showinfo_\d+.*?\bn:\s*\d+\s+pts:\s*(-?\d+)", result.stderr)
        if list(map(int, pts)) != [p for _, p, _ in rows] or len(list(work.glob("*.png"))) != len(rows):
            raise ValueError("提取画面与源 PTS 不匹配，已停止")
        cols = min(4, len(rows))
        if a.sheet:
            sheet = ("scale=240:200:force_original_aspect_ratio=decrease,"
                     "pad=240:200:(ow-iw)/2:(oh-ih)/2,setsar=1,"
                     f"tile={cols}x{(len(rows)+cols-1)//cols}:padding=4:margin=4")
            run(ff + ["-protocol_whitelist", "file", "-start_number", "1", "-i", "%03d.png",
                      "-vf", sheet, "-frames:v", "1", "-q:v", "2", "contact.jpg"], work)
        with (work/"index.csv").open("w", encoding="utf-8", newline="") as fp:
            writer = csv.writer(fp)
            writer.writerow(["order", "file", "frame0", "PTS", "source_time_s", "time_s"])
            for i, (n, p, t) in enumerate(rows, 1):
                name = f"F{n:06d}.png"
                (work/f"{i:03d}.png").rename(work/name)
                writer.writerow([i, name, n, p, f"{float(p*base):.9f}", f"{float(t):.9f}"])
        source = hashlib.sha256()
        with a.video.open("rb") as fp:
            for chunk in iter(lambda: fp.read(1 << 20), b""):
                source.update(chunk)
        with (work / name).open("rb") as fp:
            header = fp.read(24)
        size = [int.from_bytes(header[k:k+4], "big") for k in (16, 20)]
        request = {"frames": a.frames} if a.frames else {
            "start": float(a.start), "end": float(a.end), "step": float(a.step)}
        meta = dict(source=a.video.name, sha256=source.hexdigest(), stream=stream,
                    first_pts=first, request=request, crop_xywh=crop, autorotate=False,
                    output_wh=size, samples=len(rows), sheet_columns=cols if a.sheet else None)
        (work/"metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        a.out.mkdir()
        for item in list(work.iterdir()):
            item.rename(a.out/item.name)
    print(f"已取 {len(rows)} 帧，输出 {size[0]}×{size[1]}，索引 {a.out/'index.csv'}")


if __name__ == "__main__":
    try:
        main(parse())
    except (OSError, ValueError, ZeroDivisionError) as exc:
        raise SystemExit(f"无法采样。{exc}")
