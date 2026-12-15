"""Synthetic inputs only. Do not put any capture or avatar in this directory."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import measured_cases as measured
import oral_cases


class TestMeasured(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.root = Path(box.name)

    def make(self, rows, timeline=True):
        path = self.root/("timeline.csv" if timeline else "samples.csv")
        cols = ["frame0", "status"] if timeline else ["tracked"]
        with path.open("w", encoding="utf8", newline="") as out:
            w = csv.DictWriter(out, fieldnames=[*cols, "row0", "elapsed_s", *measured.KEYS])
            w.writeheader()
            for i, patch in enumerate(rows):
                x = dict.fromkeys(measured.KEYS, 0.)
                x.update(dict(row0=i, elapsed_s=i/30))
                if timeline:
                    x.update(frame0=i, status="OK")
                else:
                    x.update(tracked=1)
                x.update(patch)
                w.writerow(x)
        return path

    def test_selected_row_is_real_and_anchor_is_distinct(self):
        rows = [dict(row0=11, jawOpen=.80, tongueOut=1., mouthLeft=.10),
                dict(row0=11, jawOpen=.80, tongueOut=1., mouthLeft=.10),
                dict(row0=13, jawOpen=.90, tongueOut=.97, mouthLeft=.11, eyeSquintRight=.6),
                dict(row0=14, jawOpen=.98, tongueOut=.95, mouthLeft=.15),
                dict(status="GAP"), dict(status="HOLD"), dict(status="LOST"), dict(status="PARTIAL")]
        source = self.make(rows)
        dest = self.root/"new"
        r = measured.write(source, dest, anchors=[2, 2], disable=["eyeSquintRight"])
        self.assertEqual((r["index"], r["eligible"], r["unique_sources"]), ("frame0", 4, 3))
        self.assertEqual(len(r["excluded"]), 4)
        self.assertEqual(r["groups"]["wide_tongue"]["source_rows"], 3)
        self.assertEqual(r["groups"]["wide_tongue"]["index"], 2)
        with (dest/"capture.csv").open(encoding="utf8") as stream:
            out = list(csv.DictReader(stream))
        self.assertEqual(len(out), 2)
        self.assertEqual(out[1]["id"], "wide_tongue/2")
        self.assertEqual(float(out[0]["eyeSquintRight"]), 0.)
        self.assertAlmostEqual(float(out[1]["mouthLeft"]), .11)
        self.assertEqual(r["selected"][0]["row0"], 13)
        with self.assertRaises(FileExistsError):
            measured.write(source, dest)
        with self.assertRaises(ValueError):
            measured.write(source, self.root/"bad", anchors=[4])

    def test_excess_close_is_kept_for_capture(self):
        src = self.make([dict(row0=81, jawOpen=.15, mouthClose=.37, tracked=1),
                         dict(row0=82, jawOpen=.7, mouthClose=.2),
                         dict(tracked=0), dict(tongueOut="nan"), dict(mouthFunnel=1.01),
                         dict(jawOpen="")], timeline=False)
        out = self.root/"review"
        r = measured.write(src, out, anchors=[81, 82])
        self.assertEqual((r["eligible"], r["index"]), (2, "row0"))
        self.assertAlmostEqual(r["selected"][0]["excess_close_in_hand"], .22)
        self.assertAlmostEqual(r["selected"][0]["raw_mouth"]["mouthClose"], .37)
        hand = json.loads((out/"hand.json").read_text(encoding="utf8"))
        self.assertEqual(hand[0]["values"], {"jawChew": .15})
        self.assertAlmostEqual(hand[1]["values"]["jawOpen"], .5)
        self.assertAlmostEqual(hand[1]["values"]["jawChew"], .2)
        self.assertNotIn("mouthClose", hand[1]["values"])
        with (out/"capture.csv").open(encoding="utf8") as f:
            self.assertAlmostEqual(float(next(csv.DictReader(f))["mouthClose"]), .37)

    def test_missing_or_invalid(self):
        p = self.make([dict(jawOpen=.1)])
        for cfg in [{}, {"tag": {"noSuchKey": [0, 1]}}, {"tag": {"jawOpen": [2, .1]}},
                    {"tag": {"jawOpen": [False, 1]}}, {"anchor": {"jawOpen": [0, 1]}}]:
            with self.assertRaises(ValueError):
                measured.write(p, self.root/"bad", cfg)
        r = measured.write(p, self.root/"none")
        self.assertEqual(r["selected"], [])
        self.assertFalse((self.root/"none"/"hand.json").exists())
        with self.assertRaises(ValueError):
            measured.load_table(self.make([{"row0": 2}, {"row0": 2}], False))

    def test_wide_is_affine_and_independent(self):
        for destination in ["rig", "capture"]:
            rows = list(oral_cases.cases(destination, wide=True))
            self.assertEqual(len(rows), 123)
            for j, jaw in enumerate((.72, .85, 1.)):
                block = rows[j*41:(j+1)*41]
                for i, item in enumerate(block):
                    self.assertEqual(item["values"]["jawOpen"], jaw)
                    self.assertAlmostEqual(item["values"].get("tongueOut", 0.), i/40)
        with self.assertRaises(ValueError):
            list(oral_cases.cases("rig", wide=True, dense=True))


if __name__ == "__main__":
    unittest.main()
