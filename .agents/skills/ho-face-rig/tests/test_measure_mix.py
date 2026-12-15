"""Local, synthetic checks. No Blender project, avatar or recording required."""
import csv
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import measure_mix as m


def row(i, **values):
    r = dict.fromkeys(m.KEYS,0.)
    r.update(global_frame0=i, take1=1, row0=13+i, status="OK", kind="test")
    r.update(values)
    return r


class Tests(unittest.TestCase):
    def test_same_side_no_remap(self):
        rows = [row(0,eyeBlinkLeft=.85, eyeSquintLeft=.7, eyeBlinkRight=.96),
                row(1,eyeBlinkRight=.82, eyeSquintRight=.5, status="HOLD+PAIR"),
                row(2,eyeBlinkLeft=.75, eyeSquintLeft=.25, cheekSquintLeft=.99)]
        before = deepcopy(rows)
        report = m.input_report(rows)
        self.assertEqual(rows,before)
        self.assertEqual(report["Left"]["over_one"],1)
        self.assertAlmostEqual(report["Left"]["peak"]["total"],1.55)
        self.assertEqual(report["Right"]["peak"]["frame0"],1)
        self.assertEqual(report["Right"]["over_one_excluding_holds"],0)
        self.assertEqual(report["Right"]["blink_at_least_09"],1)
        self.assertIn("noseSneerRight",report["zero_throughout"])

    def test_landmark_keeps_cheek_and_blink(self):
        r = row(0, eyeBlinkLeft=1, eyeSquintLeft=1, cheekSquintLeft=1, noseSneerLeft=1)
        base = np.array([[0.,0.,10.],[0.,0.,0.]])
        d = {k:np.zeros_like(base) for k in m.KEYS}
        for k,x in zip(("eyeBlinkLeft","eyeSquintLeft","cheekSquintLeft","noseSneerLeft"),(9,3,2,1)):
            d[k][0,2] = -x
        info = m.probe(base,d,0,1,[r])
        self.assertEqual(info["raw"]["min_mm"],-5)
        self.assertEqual(info["simulate_input_off"]["min_mm"],-1)
        self.assertEqual(r["eyeSquintLeft"],1)
        with self.assertRaises(ValueError):
            m.probe(base,d,0,-1,[r])
        del d["mouthClose"]
        with self.assertRaises(ValueError):
            m.probe(base,d,0,1,[r])

    def test_projection_and_rigid_fit(self):
        b = np.eye(3)
        d = {"eyeBlinkLeft":-b, "eyeSquintLeft":-.25*b, "noseSneerLeft":b*0,
             "jawOpen":b@np.array([[0.,1,0],[-1,0,0],[0,0,1]])-b+[3,5,2]}
        info = m.stats(d,.02,True,b)
        self.assertAlmostEqual(info["pairs"]["eyeSquintLeft"]["parallel"],.25)
        self.assertIsNone(info["pairs"]["noseSneerLeft"]["cosine"])
        self.assertLess(info["keys"]["jawOpen"]["rigid_rms_mm"],1e-10)
        self.assertGreater(info["keys"]["eyeSquintLeft"]["rigid_rms_mm"],.1)
        self.assertEqual(info["keys"]["noseSneerLeft"]["moved"],0)
        d["eyeBlinkLeft"][0,1]=np.nan
        with self.assertRaises(ValueError):
            m.stats(d,.02)

    def test_bindings_explicit(self):
        self.assertEqual(m.mapping([("eyeBlinkLeft","EyeClosedLeft")])["eyeBlinkLeft"],"EyeClosedLeft")
        for bad in (("eyeBlinkLeft","eyeBlinkRight"),("eyeBlink","Other"),("eyeSquintLeft","")):
            with self.assertRaises(ValueError):
                m.mapping([bad])
        with self.assertRaises(ValueError):
            m.mapping([("eyeBlinkLeft","eyeBlinkLeft"),("eyeBlinkLeft","EyeClosedLeft")])

    def test_index_join_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            index=base/"index.csv"
            movie=base/"review.mp4"
            movie.write_bytes(b"test sentinel only")
            def sample(one):
                with index.open("w",encoding="utf-8-sig",newline="") as f:
                    writer=csv.DictWriter(f,fieldnames=list(one))
                    writer.writeheader()
                    writer.writerow(one)
                seq = dict(schema="ho.face.sequence/1",frames=1,kind="test",
                           video_sha256=m.fingerprint(movie),index_sha256=m.fingerprint(index))
                (base/"sequence.json").write_text(json.dumps(seq),encoding="utf8")
            sample(row(0,eyeSquintRight=.55))
            self.assertAlmostEqual(m.read_sequence(base)[1][0]["eyeSquintRight"],.55)
            movie.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                m.read_sequence(base)
            for fail in (row(0,eyeSquintRight=float("nan")),row(0,eyeBlinkLeft=1.1),
                         row(3),row(0,kind="unknown")):
                sample(fail)
                with self.assertRaises(ValueError):
                    m.read_sequence(base)


if __name__ == "__main__":
    unittest.main()

