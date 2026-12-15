"""Extract a reported frame or a slow, row-by-row window of original samples.

F007479 addresses the main movie. 6:1089 addresses take 6, row 1089.
Do not infer a global frame for a source sample omitted from the movie.
"""

import argparse
from collections import Counter
import csv
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_capture import INDEX, KEYS, fingerprint, load, local
from prepare_capture import sample_info, tracking


def locate(folder, take, kind):
    """Allow a single take directory or a local shelf of immutable samples."""
    if (folder / "quality.json").is_file():
        return folder
    matches = []
    for path in folder.glob("*/quality.json"):
        if path.parent.is_symlink() or path.is_symlink():
            continue
        try:
            q = json.loads(path.read_text(encoding="utf8"))
        except (ValueError, OSError):
            continue
        if (
            isinstance(q, dict)
            and q.get("schema") == "ho.face.review/1"
            and q.get("kind") == kind
            and q.get("sha256") == take["source_sha256"]
            and (q.get("preview") or {}).get("sha256") == take["timeline_sha256"]
        ):
            matches.append(path.parent)
    if len(matches) != 1:
        raise ValueError(f"匹配到 {len(matches)} 个采样目录，请直接指定该段预处理目录")
    return matches[0]


def by_sample(samples, center, radius):
    """Use the same status and clipping rules as prepare_capture --row-window."""
    low = max(center - radius, 0)
    high = min(center + radius + 1, len(samples))
    rows = []
    for i in range(low, high):
        r = samples[i]
        if not r["elapsed_s"] or not r["source_s"]:
            raise ValueError("行窗包含缺失时间的记录，请缩小范围")
        row = dict(
            row0=i,
            elapsed=float(r["elapsed_s"]),
            t=float(r["source_s"]),
            tracked=tracking(r["tracked"]),
            values={k: float(r[k]) for k in KEYS if r[k]},
        )
        record = sample_info(i - low, row["elapsed"], row, ordered=True)
        rows.append(dict(zip(INDEX + list(KEYS), map(str, record))))
    return rows, low, high


def window(a):
    seq = json.loads((a.sequence / "sequence.json").read_text(encoding="utf8"))
    if seq.get("schema") != "ho.face.sequence/1":
        raise ValueError("复查版本不符")
    raw = ":" in str(a.frame)
    if raw:
        take1, rownum = map(int, str(a.frame).split(":"))
        if not 1 <= take1 <= len(seq["takes"]) or not 0 <= rownum < seq["takes"][take1 - 1]["rows"]:
            raise ValueError("检查段号和源行，段号从 1 计，源行从 0 计")
        t = seq["takes"][take1 - 1]
        if a.row_fps <= 0:
            raise ValueError("逐行播放速度应大于零")
        global_id = None
        i = None
    else:
        global_id = int(str(a.frame).upper().removeprefix("F"))
        if not 0 <= global_id < seq["frames"]:
            raise ValueError("找不到对应全片帧，请检查版本和帧号")
        t = next(x for x in seq["takes"] if x["frame0"] <= global_id < x["end_exclusive"])
        i = global_id - t["frame0"]
    if (
        fingerprint(a.sequence / "review.mp4") != seq["video_sha256"]
        or fingerprint(a.sequence / "index.csv") != seq["index_sha256"]
    ):
        raise ValueError("成片或索引已改变，请恢复同版资料")
    if a.out is None and a.prepared is None:
        print(
            json.dumps(
                dict(
                    frame0=global_id,
                    row0=rownum if raw else None,
                    model=seq["model"],
                    take1=t["take1"],
                    title=t["title"],
                    source=t["source_file"],
                    source_sha256=t["source_sha256"],
                    timeline_sha256=t["timeline_sha256"],
                    local_frame0=i,
                ),
                ensure_ascii=False,
            )
        )
        return
    if a.out is None or a.prepared is None or a.radius < 0:
        raise ValueError("创建短窗需 --prepared 和 --out，--radius 不能为负")
    if os.path.lexists(a.out):
        raise FileExistsError(a.out)
    folder = locate(a.prepared, t, seq["kind"])
    q, rows = load(SimpleNamespace(prepared=folder))
    for key in ("samples_sha256", "raw_sha256"):
        if t.get(key) and t[key] != q.get(key):
            raise ValueError("原始行摘要与合成视频不一致")
    if (
        q["kind"] != seq["kind"]
        or q["sha256"] != t["source_sha256"]
        or q["preview"]["sha256"] != t["timeline_sha256"]
        or len(rows) != t["end_exclusive"] - t["frame0"]
        or Fraction(seq["fps"]) != Fraction(q["preview"]["fps"])
    ):
        raise ValueError("版本、来源、帧率或窗口不匹配")
    source_csv = folder / "samples.csv"
    if fingerprint(source_csv) != q.get("samples_sha256"):
        raise ValueError("未经校验的原始逐行数据。请用当前版本重新整理")
    with source_csv.open(encoding="utf8", newline="") as f:
        samples = list(csv.DictReader(f))
    if len(samples) != t["rows"] or any(int(row["row0"]) != j for j, row in enumerate(samples)):
        raise ValueError("原始行数量或顺序不符")
    if raw:
        lo, hi = 0, len(rows)
    else:
        lo, hi = max(i - a.radius, 0), min(i + a.radius + 1, len(rows))
    needed = rows[lo:hi]
    base = lo + t["frame0"]
    checked = 0
    with (a.sequence / "index.csv").open(encoding="utf-8-sig", newline="") as f:
        for j, r in enumerate(csv.DictReader(f)):
            if j < base:
                continue
            if j >= base + len(needed):
                break
            if (
                int(r["global_frame0"]) != j
                or int(r["take1"]) != int(t["take1"])
                or r["kind"] != q["kind"]
                or any(r[k] != needed[j - base][k] for k in INDEX + list(KEYS))
            ):
                raise ValueError("帧、源行或系数已偏移")
            checked += 1
    if checked != len(needed):
        raise ValueError("缺少帧索引")
    movie_matches = []
    if raw:
        movie_matches = [j + t["frame0"] for j, v in enumerate(rows) if int(v["row0"]) == rownum]
        rows, first, end = by_sample(samples, rownum, a.radius)
        needed = rows
        base = None
        i = rownum - first
        lo, hi = 0, len(rows)
        q["preview"].update(
            fps=str(a.row_fps),
            row_window=[first, end],
            on_gap="zero",
            gap_threshold_s=None,
            method="one source row per frame, display speed only",
        )
    main = rows[i]
    r0 = int(main["row0"])
    active = {k: float(main[k]) for k in KEYS if float(main[k]) > 0.0}

    def changed(j):
        if j < 0 or j >= len(rows):
            return {}
        delta = {k: float(main[k]) - float(rows[j][k]) for k in KEYS}
        return dict(sorted(delta.items(), key=lambda item: -abs(item[1]))[:6])

    context = dict(
        global_frame0=global_id,
        mode="source_rows" if raw else "movie",
        matching_movie_frames=movie_matches if raw else [global_id],
        take1=t["take1"],
        source=t["source_file"],
        model=seq["model"],
        model_sha256=seq["model_sha256"],
        case_frame0=i - lo,
        first_global_frame0=base,
        total_frames=len(needed),
        row0=r0,
        target_s=float(main["elapsed_s"]),
        source_s=float(main["source_s"]),
        status=main["status"],
        original_timeline_sha256=t["timeline_sha256"],
        active=dict(sorted(active.items(), key=lambda item: -item[1])),
        minus_previous=changed(i - 1),
        minus_next=changed(i + 1),
        cameras=seq["cameras"],
    )
    near = [
        r
        for r in samples[max(0, r0 - 4) : r0 + 5]
        if tracking(r["tracked"]) is not False and r["elapsed_s"]
    ]
    peaks = {}
    for k in KEYS:
        values = [(float(r[k]), int(r["row0"])) for r in near if r[k]]
        if values:
            v, j = max(values, key=lambda pair: pair[0])
            if v - float(main[k]) > 0.05:
                peaks[k] = {"peak": v, "row0": j, "frame_value": float(main[k])}
    context["higher_nearby_samples"] = peaks
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.out.parent) as tmp:
        work = Path(tmp) / "case"
        work.mkdir()
        for filename, digest in (("samples.csv", "samples_sha256"), ("raw.jsonl", "raw_sha256")):
            shutil.copyfile(folder / filename, work / filename)
            if q.get(digest) != fingerprint(work / filename):
                raise ValueError("逐行数据已变化")
        with (work / "timeline.csv").open("x", encoding="utf8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=INDEX + list(KEYS))
            w.writeheader()
            for j, r in enumerate(needed):
                w.writerow({**r, "frame0": j})
        used = [r["row0"] for r in needed if int(r["used"])]
        if not used:
            raise ValueError("该短窗没有有效采样，先排查丢脸或扩大窗口")
        q["preview"].update(
            start_s=float(needed[0]["elapsed_s"]),
            end_exclusive_s=float(rows[hi]["elapsed_s"])
            if hi < len(rows)
            else q["preview"]["end_exclusive_s"],
            status=dict(Counter(r["status"] for r in needed)),
            frames=len(needed),
            frames_with_values=len(used),
            source_rows_used=len(set(used)),
            repeated_samples=len(used) - len(set(used)),
            sha256=fingerprint(work / "timeline.csv"),
        )
        if raw:
            q["preview"].update(start_s=None, end_exclusive_s=None)
        for name, value in (("case", context), ("quality", q)):
            (work / (name + ".json")).write_text(
                json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8"
            )
        load(SimpleNamespace(prepared=work))
        if os.path.lexists(a.out):
            raise FileExistsError(a.out)
        work.rename(a.out)
    origin = str(a.frame) if raw else f"F{global_id:06d}"
    print(f"OK {origin} → {t['source_file']} row {r0} → local F{i - lo:06d}, {hi - lo} frames")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sequence", type=local, help="含 sequence.json 的复查目录")
    p.add_argument("frame", help="全片零基帧号 F007479，或段号:零基源行 6:1089")
    p.add_argument(
        "--row-fps", type=Fraction, default=Fraction(8), help="逐行窗口的查看帧率，不改变源时间"
    )
    p.add_argument("--prepared", type=local, help="预处理目录，或直接包含各段预处理子目录的目录")
    p.add_argument("--out", type=local, help="新建短窗目录。可交给 review_capture.py")
    p.add_argument("--radius", type=int, default=6, help="前后各保留几帧，不跨章节")
    window(p.parse_args())
