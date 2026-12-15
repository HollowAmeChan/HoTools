"""Build synthetic oral tests for collect_oral. No recording or model required."""
import argparse
import csv
import itertools
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_capture import KEYS


def scenarios(dense=False):
    yield "rest", {}
    for n in ("jawOpen", "mouthPucker", "mouthFunnel", "mouthLeft", "mouthRight",
              "tongueOut", "mouthShrugUpper", "cheekPuff"):
        yield "single", {n: 1.}
    for jaw, close in ((.65, .35), (.65, .65), (1., 1.)):
        yield "chew", {"jawOpen": jaw, "mouthClose": close}
    # Let the same points travel through the two nearest transitions.
    amounts = (.2, .25, .32, .35, .42, .5, .55, .6, .64, .68, .72, .75, .8,
               .82, .85, .9, .93, .96, 1.) if dense else (.25, .35, .5, .68, .85, 1.)
    jaws = (0., .12, .45, .8, 1.) if dense else (0., .45)
    strengths = (.5, .8, 1.) if dense else (.9,)
    for motion in ("mouthLeft", "mouthRight", "mouthPucker"):
        for strength, jaw, amount in itertools.product(strengths, jaws, amounts):
            yield motion, {motion: strength, "jawOpen": jaw, "tongueOut": amount}
    # Bilateral, one-sided, then jaw overlap. Read the head profile on both sides.
    for jaw, amount in itertools.product((0., .55), (.5, 1.)):
        for side in ("Left", "Right", "Both"):
            v = {"jawOpen": jaw}
            for s in ("Left", "Right"):
                if side in (s, "Both"):
                    v["mouthUpperUp"+s] = amount
            yield "nasolabial", v
    if dense:
        for side, jaw, pucker, amount in itertools.product(
                ("Left", "Right"), (0., .45, 1.), (.5, 1.), amounts):
            yield "overlap", {"mouth"+side: .9, "jawOpen": jaw,
                              "mouthPucker": pucker, "tongueOut": amount}


def corner_cases():
    # Adjacent rows mirror one another. Sample the transition into a narrow lip opening.
    for shift, pucker, amount, jaw in itertools.product(
            (.22, .57, .78, 1.), (.7, .87, 1.), (.66, .735, .778, .826, .93, 1.),
            (0., .32, .65, 1.)):
        for side in ("Left", "Right"):
            yield "edge", {"mouth"+side: shift, "mouthPucker": pucker,
                           "tongueOut": amount, "jawOpen": jaw}


def wide_cases():
    # Scenario controls for a wide opening. Actual recorded combinations belong in measured_cases.
    for jaw in (.72, .85, 1.):
        for i in range(41):
            yield "wide"+str(round(100*jaw)), {"jawOpen": jaw, "tongueOut": i/40}


def cases(target, dense=False, negative=False, corners=False, wide=False):
    if sum(map(bool, (dense, negative, corners, wide))) > 1:
        raise ValueError("一次只能选择一种测试组")
    if target not in ("rig", "capture") or (negative and target != "capture"):
        raise ValueError("单推闭唇的反例仅适用于面捕副本")
    samples = wide_cases() if wide else corner_cases() if corners else scenarios(dense)
    if negative:
        samples = [("negative", {"mouthClose": .65})]
    for i, (group, weights) in enumerate(samples):
        v = {n: x for n, x in weights.items() if x}
        if set(v)-set(KEYS) or any(not 0 < x <= 1 for x in v.values()):
            raise ValueError(v)
        ident = f"{group}/{i:04d}"
        if target == "rig" and "mouthClose" in v:
            # Preserve the net opening even for a partly closed mouth.
            chew = v.pop("mouthClose")
            opened = v.pop("jawOpen") - chew
            if opened < 0:
                raise ValueError("闭唇量大于张颌量")
            v["jawChew"] = chew
            if opened:
                v["jawOpen"] = round(opened, 9)
        yield {"id": ident, "values": v}


def write(path, target, dense=False, negative=False, corners=False, wide=False):
    extension = ".json" if target == "rig" else ".csv"
    if path.suffix.lower() != extension:
        raise ValueError("输出文件应以 " + extension + " 结尾")
    rows = list(cases(target, dense, negative, corners, wide))
    with path.open("x", newline="", encoding="utf-8") as stream:
        if target == "rig":
            json.dump(rows, stream, ensure_ascii=False, indent=1)
        else:
            w = csv.DictWriter(stream, fieldnames=["id", *KEYS], restval=0)
            w.writeheader()
            for row in rows:
                w.writerow({"id": row["id"], **row["values"]})
    return len(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("target", choices=("rig", "capture"))
    p.add_argument("out", type=Path, help="A new .json (rig) or .csv (capture)")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--wide", action="store_true", help="Single tongue channel, three wide jaw sweeps")
    group.add_argument("--dense", action="store_true", help="Include extra overlap samples")
    group.add_argument("--corners", action="store_true",
                       help="Only mirrored lateral shift, pucker, tongue and jaw sweeps")
    group.add_argument("--negative", action="store_true", help="Only isolated mouthClose, capture only")
    args = p.parse_args()
    print("SYNTHETIC", args.target, write(args.out, args.target, args.dense, args.negative, args.corners, args.wide))


if __name__ == "__main__":
    main()
