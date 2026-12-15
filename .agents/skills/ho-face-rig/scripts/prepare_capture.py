"""离线整理面捕参数。保留原始行及时间，另做可审计的恒帧率复查序列。"""
import argparse
import bisect
import csv
import hashlib
import json
import math
import os
import re
import statistics
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

KEYS = tuple("""
browInnerUp browDownLeft browDownRight browOuterUpLeft browOuterUpRight
eyeLookUpLeft eyeLookUpRight eyeLookDownLeft eyeLookDownRight
eyeLookInLeft eyeLookInRight eyeLookOutLeft eyeLookOutRight
eyeBlinkLeft eyeBlinkRight eyeSquintLeft eyeSquintRight eyeWideLeft eyeWideRight
cheekPuff cheekSquintLeft cheekSquintRight noseSneerLeft noseSneerRight
jawOpen jawForward jawLeft jawRight mouthFunnel mouthPucker mouthLeft mouthRight
mouthRollUpper mouthRollLower mouthShrugUpper mouthShrugLower mouthClose
mouthSmileLeft mouthSmileRight mouthFrownLeft mouthFrownRight mouthDimpleLeft mouthDimpleRight
mouthUpperUpLeft mouthUpperUpRight mouthLowerDownLeft mouthLowerDownRight
mouthPressLeft mouthPressRight mouthStretchLeft mouthStretchRight tongueOut
""".split())
TIME_NAMES = ("time_s", "elapsed_s", "timestamp_s", "source_s", "time_ms", "timestamp_ms",
              "time_us", "timestamp_us", "time_ns", "timestamp_ns", "time", "timestamp",
              "seconds", "elapsed", "t", "timecode")
UNITS = {"s": 1, "ms": 1000, "us": 1000000, "ns": 1000000000}
META = ("device", "software", "app", "fps", "source_fps", "time_unit", "startedUtc",
        "capture_kind", "test", "synthetic", "names", "channels")


def local(path):
    if str(path).startswith(("\\\\", "//")) or "://" in str(path):
        raise ValueError("只接受本地文件路径")
    return Path(path)


def fingerprint(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def clean(key):
    return re.sub(r"[\s_-]", "", key).casefold()


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError(f"重复字段 {k}")
        result[k] = v
    return result


def read_source(path):
    """仅提取允许的头信息。HoFace 的作品路径不进入复查包。"""
    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8-sig")
    meta = {}
    if suffix == ".csv":
        import io
        sep = max(",;\t", key=text.splitlines()[0].count) if text else ","
        reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=sep)
        names = reader.fieldnames or []
        if len(set(names)) != len(names) or "" in names:
            raise ValueError("CSV 有重复或空列名")
        rows = list(reader)
        if any(None in r for r in rows):
            raise ValueError("CSV 有多余字段，请检查分隔符")
    elif suffix in (".json", ".jsonl", ".ndjson"):
        if suffix == ".json":
            obj = json.loads(text, object_pairs_hook=unique, parse_constant=str)
            if isinstance(obj, dict) and any(n in obj for n in ("frames", "samples", "records")):
                meta.update(obj.get("metadata") or obj.get("meta") or {})
                meta.update({k: obj[k] for k in META if k in obj})
                rows = next(obj[n] for n in ("frames", "samples", "records") if n in obj)
            else:
                rows = obj if isinstance(obj, list) else [obj]
        else:
            rows = [json.loads(s, object_pairs_hook=unique, parse_constant=str)
                    for s in text.splitlines() if s.strip()]
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValueError("帧必须是对象组成的数组或 JSONL")
        if rows and rows[0].get("kind") in ("header", "metadata"):
            header = rows.pop(0)
            meta.update(header.get("metadata") or {})
            meta.update({k: header[k] for k in META if k in header})
            if header.get("type") == "hoface.record":
                if header.get("version") != 1:
                    raise ValueError("未知 HoFace 录制版本")
                meta.setdefault("software", "HoFaceStudio")
    else:
        raise ValueError("需要 UTF-8 CSV、JSON 或 JSONL")
    if not rows:
        raise ValueError("没有帧。若正在录制，请先停止录制以刷新文件")
    meta.update({k: rows[0][k] for k in META if k in rows[0] and k not in meta})
    return rows, {k: meta[k] for k in META if k in meta}


def channels(row, meta):
    for k, obj in row.items():
        if clean(k) in ("values", "blendshapes", "weights", "coefficients", "channels", "parameters"):
            if isinstance(obj, dict):
                return obj
            if isinstance(obj, list):
                if not obj:
                    return {}
                if all(isinstance(v, dict) for v in obj):
                    return unique((v.get("k", v.get("name")), v.get("v", v.get("value"))) for v in obj)
                names = meta.get("names") or meta.get("channels")
                if not isinstance(names, list) or len(names) != len(obj):
                    raise ValueError("数值数组需要等长的 names 通道名数组")
                return unique(zip(names, obj))
            if obj is None:
                return {}
    return row


def field(row, choices):
    lookup = {clean(k): k for k in row}
    for name in choices:
        if clean(name) in lookup:
            k = lookup[clean(name)]
            return k, row[k]
    return None, None


def tracking(flag):
    if flag is None or str(flag).strip() == "":
        return None
    string = str(flag).strip().casefold()
    if string in ("1", "1.0", "true", "yes"):
        return True
    if string in ("0", "0.0", "false", "no"):
        return False
    raise ValueError(f"无法识别追踪状态 {flag!r}")


def seconds(raw, unit, rate):
    if raw in (None, ""):
        return None
    s = str(raw).strip()
    if re.match(r"^\d{4}-\d\d-\d\d[T ]", s):
        stamp = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("ISO 时间戳需标明时区")
        delta = stamp - datetime(1970, 1, 1, tzinfo=timezone.utc)
        return Fraction(delta // delta.resolution, 1000000)
    if ":" in s:
        parts = s.split(":")
        if len(parts) not in (3, 4):
            raise ValueError("时间码需 HH:MM:SS 或 HH:MM:SS:FF")
        t = 3600 * Fraction(parts[0]) + 60 * Fraction(parts[1]) + Fraction(parts[2])
        if len(parts) == 4:
            if not rate:
                raise ValueError("含帧的时间码需 --source-fps")
            t += Fraction(parts[3]) / rate
        return t
    t = Decimal(s)
    if not t.is_finite():
        raise ValueError("无效时间")
    return Fraction(t) / UNITS[unit]


def normalize(rows, meta, a, rate):
    aliases = {clean(n): n for n in KEYS}
    rules = json.loads(a.mapping.read_text(encoding="utf-8-sig"), object_pairs_hook=unique) if a.mapping else {}
    if not isinstance(rules, dict) or any(v not in (*KEYS, None) for v in rules.values()):
        raise ValueError("映射表应为源字段名到标准形态键名的对象，null 表示忽略")
    names, result, clocks = {}, [], set()
    synthetic_clock = not any(field(r, [a.time_key] if a.time_key else TIME_NAMES)[0] for r in rows)
    if a.time_key and synthetic_clock:
        raise ValueError(f"未找到时间列 {a.time_key}")
    for i, row in enumerate(rows):
        src = channels(row, meta)
        if any(not isinstance(k, str) or not k for k in src):
            raise ValueError(f"第 {i} 帧通道名无效")
        _, index = field(row, ("frame0", "frame", "source_frame", "frame_index", "index"))
        _, flag = field(row, ("tracked", "faceFound", "isTracked"))
        if flag is None:
            _, flag = field(src, ("tracked", "faceFound"))
        col, raw = field(row, [a.time_key] if a.time_key else TIME_NAMES)
        unit = a.time_unit or meta.get("time_unit")
        if not unit:
            unit = next((k for k in ("ms", "us", "ns") if clean(col or "").endswith(k)), "s")
        if unit not in UNITS:
            raise ValueError("时间单位应为 s、ms、us 或 ns")
        if synthetic_clock:
            clocks.add("source frame / fps" if index not in (None, "") else "row / fps")
        else:
            clocks.add(f"{col} ({unit})")
        try:
            if synthetic_clock:
                frame = i if index in (None, "") else index
                t = Fraction(str(frame)) / rate if rate else None
            else:
                t = seconds(raw, unit, rate)
        except (InvalidOperation, ZeroDivisionError, ValueError) as exc:
            if "ISO 时间戳" in str(exc):
                raise ValueError(f"第 {i} 帧{exc}") from exc
            if str(raw).count(":") == 3 and not rate and not re.match(r"^\d{4}-", str(raw)):
                raise ValueError(f"第 {i} 帧时间码需 --source-fps") from exc
            t = None
        values, invalid, seen = {}, [], set()
        for k, v in src.items():
            dest = rules.get(k, aliases.get(clean(k)))
            names[k] = dest
            if not dest:
                continue
            if dest in seen:
                raise ValueError(f"第 {i} 帧有两项映射到 {dest}，请用 --mapping 排除重复项")
            seen.add(dest)
            if v is None or v == "":
                continue
            try:
                val = float(v) * a.scale
                if isinstance(v, bool) or not math.isfinite(val):
                    raise ValueError
            except (ValueError, TypeError, OverflowError):
                invalid.append(dest)
                continue
            values[dest] = val
        result.append(dict(row0=i, frame=index, timestamp=raw, t=t, tracked=tracking(flag),
                           values=values, invalid=invalid, raw=src))
    first = next((r["t"] for r in result if r["t"] is not None), None)
    for r in result:
        r["elapsed"] = r["t"] - first if r["t"] is not None else None
    return result, names, sorted(clocks), synthetic_clock


def quality(rows, rate):
    timed = [r for r in rows if r["elapsed"] is not None]
    invalid_time = [r["row0"] for r in rows if r["elapsed"] is None]
    dt = [b["t"] - a["t"] for a, b in zip(timed, timed[1:])]
    positive = [d for d in dt if d > 0]
    observed = statistics.median(positive) if positive else None
    period = 1 / rate if rate else observed
    # 有些设备把数帧一起送达。到达时间呈簇状时，不能从中位间隔反推丢帧。
    ordered = sorted(positive)
    bursty = False
    distance = period*Fraction(3, 4) if period else None
    if len(ordered) >= 16:
        small, large = ordered[len(ordered)//10], ordered[19*len(ordered)//20]
        bursty = small < observed/3 and large > observed*Fraction(7, 4)
        if bursty:
            distance = max(distance, large*Fraction(3, 5))
    gaps, dup, back = [], [], []
    for i, d in enumerate(dt):
        right = timed[i+1]["row0"]
        if d == 0:
            dup.append(right)
        elif d < 0:
            back.append(right)
        elif distance and d > 2*distance:
            gaps.append(dict(before_row0=right, delta_s=float(d), estimated_missing=None if bursty else round(d / period)-1))
    tracked = [r for r in rows if r["tracked"] is not False]
    stats = {}
    for name in KEYS:
        valid = [r["values"][name] for r in tracked if name in r["values"]]
        bad = sum(name in r["invalid"] for r in tracked)
        stats[name] = dict(valid=len(valid), invalid=bad, missing=len(tracked)-len(valid)-bad,
                           below_zero=sum(v < 0 for v in valid), above_one=sum(v > 1 for v in valid),
                           min=min(valid, default=None), max=max(valid, default=None))
    pairs = [r["row0"] for r in tracked if "jawOpen" in r["values"] and
             r["values"].get("mouthClose", 0) > r["values"]["jawOpen"]]
    report = dict(rows=len(rows), untracked_rows=[r["row0"] for r in rows if r["tracked"] is False],
                  tracking_unspecified=sum(r["tracked"] is None for r in rows),
                  missing_time_rows=invalid_time, duplicate_time_rows=dup, reversed_time_rows=back,
                  first_source_s=float(timed[0]["t"]) if timed else None,
                  last_source_s=float(timed[-1]["t"]) if timed else None,
                  nominal_fps=float(rate) if rate else None,
                  median_fps=float(1 / observed) if observed else None,
                  bursty_clock=bursty, automatic_distance_s=float(distance) if distance else None,
                  gaps=gaps, estimated_drops=None if bursty else sum(g["estimated_missing"] for g in gaps),
                  mouthClose_gt_jawOpen_rows=pairs, channels=stats,
                  absent_channels=[k for k, v in stats.items() if not v["valid"]],
                  flat_channels=[k for k, v in stats.items() if v["valid"] and v["min"] == v["max"]])
    return report, timed, distance


def sample_info(i, t, row, gap=False, hold=False, ordered=False):
    best = row["elapsed"]
    flags = []
    if gap and not hold:
        flags.append("GAP")
    elif row["tracked"] is False:
        flags.append("LOST")
    elif not row["values"]:
        flags.append("EMPTY")
    vals = row["values"] if not flags else {}
    if vals:
        if hold:
            flags.append("HOLD")
        if len(vals) < len(KEYS):
            flags.append("PARTIAL")
        if any(v < 0 or v > 1 for v in vals.values()):
            flags.append("CLIP")
        if "jawOpen" in vals and vals.get("mouthClose", 0) > vals["jawOpen"]:
            flags.append("PAIR")
    if ordered:
        flags.insert(0, "ROW")
    return [i, float(t), row["row0"], float(row["t"]), float(best), float(best-t),
           "+".join(flags) or "OK", len(vals),
           *(max(0., min(1., vals.get(k, 0.))) for k in KEYS)]


def resample(timed, distance, a):
    if getattr(a,"row_window",None):
        first, end = a.row_window
        picked = [row for row in timed if first <= row["row0"] < end]
        if len(picked)!=end-first:
            raise ValueError("行窗超出源记录范围或包含无时间行")
        for i,row in enumerate(picked):
            yield sample_info(i,row["elapsed"],row,ordered=True)
        return
    # 不插值。相同时刻采用最后到达的记录。延展到上一有效样本需显式选择。
    index = {r["elapsed"]: r for r in timed}
    times = list(index)
    # 数字导出常把 1/30 写作 0.033。末帧只容忍一毫秒以内的舍入误差。
    tolerance = min(Fraction(1, 1000), 1 / (10 * a.fps))
    count = math.floor((times[-1] - a.start + tolerance) * a.fps) + 1
    if a.end is not None:
        count = min(count, math.ceil((a.end - a.start) * a.fps))
    if count > 2000000:
        raise ValueError("预览超过两百万帧，请检查 --time-unit 或用 --start、--end 选短窗")
    for i in range(count):
        t = a.start + i / a.fps
        pos = bisect.bisect_left(times, t)
        best = min(times[max(0, pos-1):pos+1], key=lambda v: abs(t-v))
        gap = distance is not None and abs(t-best) > distance
        hold = gap and getattr(a,"on_gap","zero") == "hold" and pos > 0
        if hold:
            best = times[pos-1]
        row = index[best]
        yield sample_info(i,t,row,gap,hold)


def prepare(a):
    if os.path.lexists(a.out):
        raise ValueError("拒绝覆盖已有输出路径")
    source_hash = fingerprint(a.source)
    raw, meta = read_source(a.source)
    if a.kind != "test" and (str(meta.get("capture_kind")).casefold() in ("test", "synthetic") or
                             any(str(meta.get(k)).lower() in ("true", "1") for k in ("test", "synthetic"))):
        raise ValueError("测试信号只能用 --kind test")
    rate = a.source_fps or Fraction(str(meta.get("source_fps") or meta.get("fps") or 0))
    if rate < 0 or a.source_fps == 0:
        raise ValueError("源帧率必须为正")
    rows, mapping, clocks, inferred = normalize(raw, meta, a, rate)
    q, timed, distance = quality(rows, rate)
    if a.max_distance_ms is not None:
        distance = a.max_distance_ms / 1000
    if source_hash != fingerprint(a.source):
        raise ValueError("读取期间源文件有变化，请停止录制后重试")
    q.update(schema="ho.face.review/1", source=a.source.name, sha256=source_hash,
             kind=a.kind, device=a.device or meta.get("device"), software=a.software or meta.get("software") or meta.get("app"),
             started_utc=meta.get("startedUtc"), scale=a.scale, mapping=mapping,
             clock_fields=clocks, inferred_clock=inferred, keys=list(KEYS))
    blocked = []
    if not timed:
        blocked.append("没有可用时间戳。仅在已知帧率且无时间列时指定 --source-fps")
    if q["reversed_time_rows"]:
        blocked.append("时间倒退，请按会话分开处理，禁止跨段排序")
    if not any(r["values"] and r["tracked"] is not False for r in timed):
        blocked.append("未发现可用的已映射通道，请核对追踪状态和映射")
    if not a.time_unit and not meta.get("time_unit") and not inferred and q["median_fps"]:
        if any(clean(c.split(" (")[0]) in ("time", "timestamp", "t") for c in clocks):
            if q["median_fps"] <= 0.2 or (rate and q["median_fps"] < float(rate) / 100):
                blocked.append("采样间距过大，请明确 --time-unit s、ms、us 或 ns")
    a.out.mkdir(parents=True)
    with (a.out/"raw.jsonl").open("x", encoding="utf-8") as fp, \
            (a.out/"samples.csv").open("x", encoding="utf-8", newline="") as csv_fp:
        w = csv.writer(csv_fp)
        w.writerow(["row0", "source_s", "elapsed_s", "tracked", *KEYS])
        for r in rows:
            obj = {k: r[k] for k in ("row0", "frame", "timestamp", "tracked", "raw", "invalid")}
            fp.write(json.dumps(obj, ensure_ascii=False, allow_nan=False) + "\n")
            w.writerow([r["row0"], float(r["t"]) if r["t"] is not None else None,
                        float(r["elapsed"]) if r["elapsed"] is not None else None,
                        r["tracked"], *(r["values"].get(k) for k in KEYS)])
    q["samples_sha256"] = fingerprint(a.out/"samples.csv")
    q["raw_sha256"] = fingerprint(a.out/"raw.jsonl")
    timeline = a.out/"timeline.csv"
    status, valid, count, sampled = {}, 0, 0, set()
    if not blocked:
        with timeline.open("x", encoding="utf-8", newline="") as fp:
            w = csv.writer(fp)
            w.writerow(["frame0", "elapsed_s", "row0", "source_s", "sample_elapsed_s",
                        "sample_minus_target_s", "status", "used", *KEYS])
            for record in resample(timed, distance, a):
                w.writerow(record)
                count += 1
                valid += int(record[7] > 0)
                if record[7]:
                    sampled.add(record[2])
                status[record[6]] = status.get(record[6], 0) + 1
        if not valid:
            blocked.append("所选时间窗无可用追踪数据")
    q["preview"] = dict(fps=str(a.fps), row_window=a.row_window,
                        start_s=None if a.row_window else float(a.start), end_exclusive_s=float(a.end) if a.end else None,
                        frames=count, frames_with_values=valid, source_rows_used=len(sampled),
                        repeated_samples=valid-len(sampled), status=status, blocked=blocked,
                        method="one source row per frame, display speed only" if a.row_window else "nearest; ties earlier; last duplicate; absent or lost=0; clip [0,1]; jaw pair unchanged",
                        on_gap=a.on_gap, gap_threshold_s=float(distance) if distance and not a.row_window else None,
                        sha256=fingerprint(timeline) if timeline.exists() else None)
    (a.out/"quality.json").write_text(json.dumps(q, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    drop_note = "时间成批到达，无法估算丢帧" if q["bursty_clock"] else f"估计丢 {q['estimated_drops']} 帧"
    print(f"{a.kind} 原始 {len(rows)} 行，未检出脸 {len(q['untracked_rows'])}，"
          f"全缺 {len(q['absent_channels'])} 项，{drop_note}，复查 {count} 帧")
    if blocked:
        raise ValueError("已保留原值和报告，无法生成有效预览。" + "。".join(blocked))


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=local, help="本地 CSV、JSON 或 JSONL")
    p.add_argument("out", type=local, help="新建输出目录")
    p.add_argument("--kind", required=True, choices=("recorded", "test", "unknown"), help="实录、测试或来源不明")
    p.add_argument("--device", help="设备型号，勿填序列号或地址")
    p.add_argument("--software", help="录制程序及版本")
    p.add_argument("--mapping", type=local, help="源字段到标准通道的 JSON 映射")
    p.add_argument("--scale", type=float, default=1., help="仅用于标准化，百分数可用 0.01")
    p.add_argument("--time-key", help="指定顶层时间列")
    p.add_argument("--time-unit", choices=UNITS, help="无后缀默认秒")
    p.add_argument("--source-fps", type=Fraction, help="已知源帧率，供估计掉帧和解析无时间戳文件")
    p.add_argument("--fps", type=Fraction, default=Fraction(30), help="复查帧率，可用 30000/1001")
    p.add_argument("--max-distance-ms", type=Fraction, help="允许取最近帧的最大距离，毫秒，覆盖自动阈值")
    p.add_argument("--on-gap", choices=("zero","hold"),default="zero",
                   help="时间断档归零，或保留紧邻的上一条有效记录并标 HOLD。追踪丢失仍归零")
    p.add_argument("--row-window",type=int,nargs=2,metavar=("FIRST","END"),
                   help="仅分析指定行段 [FIRST,END)，一行一帧，保留源时间。--fps 仅指定查看速度")
    p.add_argument("--start", type=Fraction, default=Fraction(0), help="相对首个有效时间的秒数")
    p.add_argument("--end", type=Fraction, help="截止秒数，不含终点")
    a = p.parse_args(argv)
    if a.start < 0 or (a.end is not None and a.end <= a.start) or a.fps <= 0:
        p.error("需 0 ≤ start < end，fps > 0")
    if a.row_window and (not 0 <= a.row_window[0] < a.row_window[1] or a.start or a.end is not None or
                         a.max_distance_ms is not None or a.on_gap!="zero"):
        p.error("逐行窗口使用非负零基行号，不能和时窗或丢帧策略并用")
    if a.max_distance_ms is not None and a.max_distance_ms <= 0:
        p.error("--max-distance-ms 必须为正数")
    if not math.isfinite(a.scale) or a.scale <= 0:
        p.error("比例应为有限正数")
    return a


if __name__ == "__main__":
    try:
        prepare(parse())
    except (ValueError, OSError, TypeError, ZeroDivisionError, OverflowError, csv.Error) as exc:
        raise SystemExit(f"无法整理。{exc}")
