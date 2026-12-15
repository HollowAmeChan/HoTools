"""Select measured mouth combinations. Never substitute an averaged face for a real input row."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_capture import KEYS

MOUTH = tuple(k for k in KEYS if k.startswith(("jaw", "mouth")) or k in ("tongueOut", "cheekPuff"))
# These intervals locate useful examples. They are NOT calibration values or pass/fail gates.
DEFAULT = {
    "wide_tongue": {"jawOpen": [.7, 1], "tongueOut": [.9, 1], "mouthClose": [0, .25]},
    "wide_no_tongue": {"jawOpen": [.8, 1], "tongueOut": [0, .04], "mouthClose": [0, .08]},
    "forward_tongue": {"jawForward": [.4, 1], "tongueOut": [.8, 1], "mouthClose": [.10, 1]},
    "small_pout": {"mouthPucker": [.75, 1], "jawOpen": [0, .15], "mouthShrugLower": [.25, 1]},
    "funnel": {"mouthFunnel": [.48, 1], "jawOpen": [.15, .67], "tongueOut": [0, .1]},
    "pressed": {"mouthShrugLower": [.42, 1], "mouthShrugUpper": [.38, 1],
                "mouthPucker": [0, .36], "jawOpen": [0, .16]},
    "closed_smile": {"mouthSmileLeft": [.25, 1], "mouthSmileRight": [.25, 1],
                     "jawOpen": [0, .19], "tongueOut": [0, .08]},
    "chew": {"jawOpen": [.28, 1], "mouthClose": [.25, 1], "tongueOut": [0, .08]},
    "puff": {"cheekPuff": [.5, 1], "jawOpen": [0, .2]},
    "left": {"mouthLeft": [.5, 1], "mouthRight": [0, .15]},
    "right": {"mouthRight": [.5, 1], "mouthLeft": [0, .15]},
}


def ruleset(config):
    if not isinstance(config, dict) or not config:
        raise ValueError("Use a nonempty object of named filters")
    for name, rules in config.items():
        if not re.fullmatch(r"[\w-]{1,64}", name) or name == "anchor" or not isinstance(rules, dict) or not rules:
            raise ValueError(f"Invalid filter name or body {name}")
        for k, bounds in rules.items():
            if (k not in MOUTH or not isinstance(bounds, list) or len(bounds) != 2 or
                    not all(type(x) in (int, float) and math.isfinite(x) for x in bounds)
                    or not 0 <= bounds[0] <= bounds[1] <= 1):
                raise ValueError(f"Invalid interval {name}/{k}")
    return config


def load_table(path):
    bad = Counter()
    good = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        cols = rows.fieldnames or []
        if len(set(cols)) != len(cols) or not set(("elapsed_s", "row0", *KEYS)).issubset(cols):
            raise ValueError("Use samples.csv or timeline.csv from prepare_capture.py")
        index = "frame0" if "frame0" in cols else "row0"
        seen = set()
        for row in rows:
            tick = int(row[index])
            if tick < 0 or tick in seen:
                raise ValueError(f"Duplicate or negative {index} {tick}")
            seen.add(tick)
            status = row.get("status", "") or ""
            reason = next((x for x in ("GAP", "HOLD", "LOST", "EMPTY", "PARTIAL", "CLIP") if x in status), None)
            if reason or str(row.get("tracked", "")).lower() in ("0", "false", "no"):
                bad[reason or "LOST"] += 1
                continue
            try:
                values = {k: float(row[k]) for k in KEYS}
                t = float(row["elapsed_s"])
                src = int(row["row0"])
            except (TypeError, ValueError, OverflowError):
                bad["MISSING"] += 1
                continue
            if not math.isfinite(t) or src < 0 or any(not 0 <= x <= 1 for x in values.values()):
                bad["RANGE"] += 1
                continue
            good[tick] = dict(index=tick, row0=src, elapsed_s=t, values=values)
    if not good:
        raise ValueError("No complete tracked samples in range")
    return index, good, dict(bad)


def pick(good, rules, anchors=()):
    chosen = []
    stats = {}
    # Do not count one device row repeatedly when a video was oversampled.
    unique = {}
    for sample in good.values():
        unique.setdefault(sample["row0"], sample)
    for i in dict.fromkeys(anchors):
        if i not in good:
            raise ValueError(f"Anchor {i} is absent or unavailable. Check tracking and gaps.")
        chosen.append((f"anchor/{i}", good[i]))
    for name, filters in ruleset(rules).items():
        take = [x for x in unique.values() if all(a <= x["values"][k] <= b for k, (a, b) in filters.items())]
        stats[name] = {"source_rows": len(take)}
        if not take:
            continue
        center = {k: median(x["values"][k] for x in take) for k in MOUTH}
        def distance(s):
            return (sum(abs(s["values"][k] - center[k]) for k in MOUTH), s["index"])
        hit = min(take, key=distance)
        stats[name].update(index=hit["index"], row0=hit["row0"], medians_for_search=center)
        chosen.append((f"{name}/{hit['index']}", hit))
    return chosen, stats


def hand_values(values):
    # A nonnegative pose blend cannot represent a negative residual jaw.
    out = {k: values[k] for k in MOUTH if values[k] != 0}
    j, c = out.pop("jawOpen", 0.), out.pop("mouthClose", 0.)
    if j > c:
        out["jawOpen"] = j-c
    if min(c, j):
        out["jawChew"] = min(c, j)
    return out, max(0., c-j)


def write(source, dest, rules=None, anchors=(), disable=()):
    disabled = sorted(set(disable))
    if set(disabled) - set(KEYS):
        raise ValueError("Unknown input mask")
    index, good, bad = load_table(source)
    filters = DEFAULT if rules is None else rules
    selected, stats = pick(good, filters, anchors)
    report = dict(schema="ho.face.measured/1", source_sha256=hashlib.sha256(Path(source).read_bytes()).hexdigest(),
                  index=index, eligible=len(good), unique_sources=len({x["row0"] for x in good.values()}),
                  excluded=bad, disabled=disabled, filters=filters, groups=stats, selected=[])
    capture = []
    rig = []
    for label, row in selected:
        values = dict(row["values"])
        values.update(dict.fromkeys(disabled, 0.))
        pose, excess = hand_values(values)
        meta = {k: row[k] for k in ("index", "row0", "elapsed_s")}
        report["selected"].append(dict(id=label, **meta, raw_mouth={k: row["values"][k] for k in MOUTH},
                                       excess_close_in_hand=excess))
        capture.append({"id": label, **values})
        rig.append({"id": label, "values": pose})
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=False)
    def dump(name, x):
        with (dest/name).open("x", encoding="utf8") as f:
            json.dump(x, f, ensure_ascii=False, allow_nan=False, indent=1)
    dump("selection.json", report)
    if capture:
        dump("hand.json", rig)
        with (dest/"capture.csv").open("x", encoding="utf-8", newline="") as stream:
            out = csv.DictWriter(stream, fieldnames=["id", *KEYS])
            out.writeheader()
            out.writerows(capture)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("table", type=Path)
    p.add_argument("new_folder", type=Path)
    p.add_argument("--rules", type=Path, help="JSON object of {group: {key: [min,max]}}")
    p.add_argument("--anchor", type=int, nargs="+", default=[], help="frame0 on a timeline, otherwise row0")
    p.add_argument("--disable", nargs="+", default=[], choices=KEYS)
    a = p.parse_args()
    config = json.loads(a.rules.read_text("utf-8-sig")) if a.rules is not None else None
    result = write(a.table, a.new_folder, config, a.anchor, a.disable)
    print("MEASURED", result["index"], result["unique_sources"], "source rows",
          len(result["selected"]), "selected", result["excluded"])


if __name__ == "__main__":
    main()
