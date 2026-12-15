"""Offline tests for the face review skill. All signals here are artificial."""

from contextlib import redirect_stdout
import csv
from fractions import Fraction
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

# These tests are self-contained and do not import Blender or a tracking app.
sys.dont_write_bytecode = True
saved_path = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import prepare_capture as pre
    import review_capture as rv
    import feedback_window as feedback
finally:
    sys.path[:] = saved_path


class Timelines(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def write(self, value, filename="source.json"):
        target = self.work / filename
        target.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf8")
        return target

    def prepare(self, source, *args, name="ready", kind="test"):
        out = self.work / name
        cfg = pre.parse([str(source), str(out), "--kind", kind, *args])
        with redirect_stdout(io.StringIO()):
            pre.prepare(cfg)
        q, rows = rv.load(SimpleNamespace(prepared=out))
        self.assertEqual(q["sha256"], pre.fingerprint(source))
        self.assertEqual(q["samples_sha256"], pre.fingerprint(out / "samples.csv"))
        self.assertEqual(q["raw_sha256"], pre.fingerprint(out / "raw.jsonl"))
        return q, rows

    def test_regular_sample_and_aliases(self):
        source = self.write("Time_ms;Jaw_Open;smile\n1000;20;60\n1033;30;70\n1067;70;90\n", "input.csv")
        rules = self.write({"smile": "mouthSmileLeft"}, "map.json")
        q, rows = self.prepare(source, "--scale", "0.01", "--mapping", str(rules))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["status"], "PARTIAL")
        self.assertAlmostEqual(float(rows[-1]["mouthSmileLeft"]), 0.9)
        self.assertAlmostEqual(float(rows[0]["jawOpen"]), 0.2)
        self.assertEqual(q["first_source_s"], 1.0)
        self.assertEqual(q["kind"], "test")
        self.assertEqual(len(q["absent_channels"]), 50)

    def test_all_keys_and_embedded_array(self):
        self.assertEqual(len(set(pre.KEYS)), 52)
        names = list(reversed(pre.KEYS))
        data = {
            "metadata": {"names": names, "fps": "30000/1001"},
            "frames": [{"frame": k + 900, "weights": [k * 0.1] * 52} for k in range(6)],
        }
        q, rows = self.prepare(self.write(data), "--fps", "30000/1001")
        self.assertTrue(q["inferred_clock"])
        self.assertEqual(len(rows), 6)
        self.assertAlmostEqual(q["first_source_s"], 30.03)
        self.assertTrue(all(r["status"] == "OK" and int(r["used"]) == 52 for r in rows))
        self.assertEqual(float(rows[5]["mouthClose"]), 0.5)

    def test_source_header_and_clipped_pair(self):
        data = [
            {"kind": "header", "type": "hoface.record", "version": 1, "private": "ignored", "test": True},
            {
                "time": 102.125,
                "tracked": True,
                "kind": "frame",
                "values": {"JawOpen": 0.2, "MouthClose": 0.3, "TongueOut": 1.3, "Timestamp": 0},
            },
        ]
        q, rows = self.prepare(self.write("\n".join(json.dumps(r) for r in data), "capture.jsonl"))
        self.assertNotIn("ignored", json.dumps(q))
        self.assertEqual(q["software"], "HoFaceStudio")
        self.assertEqual(q["first_source_s"], 102.125)
        self.assertEqual(q["mouthClose_gt_jawOpen_rows"], [0])
        self.assertEqual(q["channels"]["tongueOut"]["max"], 1.3)
        self.assertEqual(rows[0]["status"], "PARTIAL+CLIP+PAIR")
        self.assertEqual(float(rows[0]["tongueOut"]), 1.0)
        self.assertEqual(float(rows[0]["mouthClose"]), 0.3)

    def test_hold_never_skips_explicit_lost_or_empty(self):
        data = [
            {"time_ms": 0, "jawOpen": 0.5},
            {"time_ms": 300, "tracked": False, "jawOpen": 0.7},
            {"time_ms": 600, "values": {}},
            {"time_ms": 900, "jawOpen": 1.0},
        ]
        path = self.write(data)
        args = ("--max-distance-ms", "33", "--fps", "10")
        _, rows = self.prepare(path, *args, "--on-gap", "hold")
        self.assertEqual(
            [r["status"] for r in rows],
            [
                "PARTIAL",
                "HOLD+PARTIAL",
                "HOLD+PARTIAL",
                "LOST",
                "LOST",
                "LOST",
                "EMPTY",
                "EMPTY",
                "EMPTY",
                "PARTIAL",
            ],
        )
        self.assertTrue(all(float(r["jawOpen"]) == 0 for r in rows[3:9]))
        self.assertEqual(rows[2]["row0"], "0")
        _, default = self.prepare(path, *args, name="other")
        self.assertEqual(default[2]["status"], "GAP")
        self.assertEqual(default[2]["used"], "0")

    def test_clustered_clock(self):
        data = []
        for n in range(30):
            for dt in (0, 1, 15):
                data.append({"time_ms": n * 50 + dt, "cheekPuff": 0.8})
        q, rows = self.prepare(self.write(data), "--fps", "60")
        self.assertTrue(q["bursty_clock"])
        self.assertIsNone(q["estimated_drops"])
        self.assertTrue(all(float(r["cheekPuff"]) == 0.8 for r in rows))

    def test_duplicate_last_earlier_tie_and_short_window(self):
        path = self.write([{"time_ms": t, "jawOpen": k / 10} for k, t in enumerate((0, 0, 100, 200))])
        q, rows = self.prepare(path, "--fps", "20", "--end", ".2")
        self.assertEqual(q["duplicate_time_rows"], [1])
        self.assertEqual([int(r["row0"]) for r in rows], [1, 1, 2, 2])
        self.assertEqual([float(r["jawOpen"]) for r in rows], [0.1, 0.1, 0.2, 0.2])

    def test_row_window_keeps_unsampled_peak(self):
        path = self.write(
            [
                {"time_ms": t, "parameters": [{"name": "tongueOut", "value": v}]}
                for t, v in [(0, 0.1), (1, 0.94), (2, 0.4), (33, 0.2), (100, 0.5)]
            ]
        )
        _, main = self.prepare(path)
        self.assertLess(max(float(r["tongueOut"]) for r in main), 0.94)
        q, cut = self.prepare(path, "--row-window", "0", "3", "--fps", "8", name="cut")
        self.assertEqual(q["preview"]["row_window"], [0, 3])
        self.assertEqual(float(cut[1]["tongueOut"]), 0.94)
        self.assertAlmostEqual(float(cut[1]["elapsed_s"]), 0.001)
        self.assertIn("ROW", cut[1]["status"])
        with (self.work / "ready" / "samples.csv").open(encoding="utf8", newline="") as fp:
            extracted, lo, hi = feedback.by_sample(list(csv.DictReader(fp)), 1, 1)
        self.assertEqual((lo, hi), (0, 3))
        self.assertEqual(extracted, cut)

    def test_reversed_clock_keeps_raw_and_blocks_review(self):
        p = self.write([{"time": 1, "jawOpen": 0.2}, {"time": 0.9, "jawOpen": 0.1}])
        with self.assertRaises(ValueError):
            self.prepare(p)
        q = json.loads((self.work / "ready" / "quality.json").read_text(encoding="utf8"))
        self.assertEqual(q["reversed_time_rows"], [1])
        self.assertTrue((self.work / "ready" / "raw.jsonl").is_file())
        self.assertFalse((self.work / "ready" / "timeline.csv").exists())

    def test_irrelevant_channels_no_face_or_ambiguous_names(self):
        for i, row in enumerate(
            [{"yaw": 5}, {"tracked": False, "jawOpen": 0.2}, {"JawOpen": 0.3, "jaw_Open": 0.4}]
        ):
            with self.subTest(i=i), self.assertRaises(ValueError):
                self.prepare(self.write([dict(time=0, **row)]), name="x" + str(i))

    def test_test_data_cannot_be_relabelled(self):
        src = self.write(
            {"metadata": {"capture_kind": "synthetic"}, "frames": [{"time": 0, "jawOpen": 0.3}]}
        )
        with self.assertRaises(ValueError):
            self.prepare(src, kind="recorded")

    def test_timecodes_need_real_metadata(self):
        self.assertEqual(pre.seconds("01:02:03:12", "s", Fraction(24)), Fraction(7447, 2))
        self.assertEqual(
            pre.seconds("2000-01-01T08:00:00+08:00", "s", 0), pre.seconds("2000-01-01T00:00:00Z", "s", 0)
        )
        for token in ("2000-01-01T00:00:00", "01:02:03:12"):
            with self.assertRaises(ValueError):
                pre.seconds(token, "s", 0)

    def test_no_overwrite_and_no_changed_timeline(self):
        p = self.write([{"time": 0, "eyeBlinkLeft": 0.8}])
        self.prepare(p)
        with self.assertRaises(ValueError):
            self.prepare(p)
        target = self.work / "ready" / "timeline.csv"
        target.write_bytes(target.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            rv.load(SimpleNamespace(prepared=target.parent))


if __name__ == "__main__":
    unittest.main()
