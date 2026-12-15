"""Synthetic tests. Run normally and once with Blender -b --factory-startup -P."""
import contextlib
import io
import json
from pathlib import Path
import struct
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import zlib

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import batch_contour as bc
import batch_oral as bo
import batch_preview as bp
import collect_oral as collect
import linear_preview as lp
try:
    import bpy
    from mathutils.bvhtree import BVHTree
    if not getattr(bpy.app, "background", False):
        bpy = None
except ImportError:
    bpy = None


def example():
    p = np.array([
        (-4,-2,-4),(4,-2,-4),(0,-2,5),
        (6,0,1),(7,0,1),(6,0,2),
        (9,0,1),(10,0,1),(9,0,2),
        (-.3,0,.5),(.3,0,.5),(0,0,.2),
        (-.3,0,-.5),(.3,0,-.5),(0,0,-.2),
        (12,0,1),(13,0,1),(12,0,2)
    ], float)
    triangles = {k: np.arange(3*i, 3*i+3)[None, :] for i,k in enumerate(bo.ZONES)}
    return dict(schema=bo.VERSION, basis=p, labels=np.array(["idle/0", "idle/1"]),
                poses=np.stack([p, p]), root_upper=[[9,10]], root_lower=[[12,13]], **triangles)


def loops():
    phi = np.arange(12)*np.pi/6.
    outer = np.array([2.*np.sin(phi), np.zeros(12), np.cos(phi)]).T
    strip = np.array([(x, y, z) for z,y in [(6,-3),(5,-2),(4,-1),(3,0)] for x in (-.5,.5)])
    points = np.vstack([outer, outer*.8, strip])
    t = np.array([(24,25,26),(25,27,26),(26,27,28),(27,29,28),(28,29,30),(29,31,30)])
    spec = dict(rings=np.arange(24).reshape(2,-1).tolist(), corners=[3,9],
                rails=[[24,26,28,30],[25,27,29,31]], yaws=[90], skip=0)
    return points, t, spec


class Geometry(unittest.TestCase):
    def test_frame_modes_and_precision(self):
        d = example()
        full = list(bo.frames(d))
        del d["poses"]
        d.update(deltas=np.ones((1,18,3)), weights=np.array([[0.],[-1.25]]))
        pairs = list(bo.frames(d))
        np.testing.assert_allclose(full[0][1], pairs[0][1])
        np.testing.assert_allclose(full[1][1]-1.25, pairs[1][1])
        d["weights"][0] = np.nan
        with self.assertRaises(ValueError):
            list(bo.frames(d))

    def test_invalid_ids_and_topology(self):
        for value in (["x","x"], ["", "y"], [0,1]):
            with self.assertRaises(ValueError):
                list(bo.frames(dict(example(), labels=np.asarray(value))))
        for a in ([[0,0]], [[0,-1]], [[0,3]], [[0,.2]]):
            with self.assertRaises(ValueError):
                bo.index_rows(a, 2, 3, "synthetic")
        with self.assertRaises(ValueError):
            bo.directions([0],[float("nan")])

    def test_front_and_profile_are_independent(self):
        b,t,m = loops()
        guard = bc.Contours(b,t,m,steps=12)
        q = np.stack([b]*4)
        q[1,[26,27],1] = 0.             # a depth reversal without vertex reordering
        q[2,[26,27],2] = 3.5            # recovery fold, height order reversed
        q[3,[2,7]] = q[3,[7,2]]         # open-loop crossing, clear at the nose
        r = guard.measure(q)
        self.assertAlmostEqual(r["profile_back_mm"][0],0.)
        self.assertAlmostEqual(r["profile_back_mm"][1],1.)
        self.assertEqual(r["nose_rise_mm"][1],0.)
        self.assertEqual(r["nose_rise_mm"][2],.5)
        self.assertGreater(r["lip_crossings"][3],0)
        self.assertEqual(r["lip_crossings"][0],0)
        self.assertAlmostEqual(r["seam_min_ratio"][0],1.)
        stats, ids = bc.summarize(list("abcd"),r,{"lip_crossings":[None,0]},2)
        self.assertEqual(list(ids), ["d"])
        self.assertEqual(stats["lip_crossings"]["count"],1)

    def test_malformed_rails(self):
        b,t,m = loops()
        for v in (dict(rails=[[24,30,26]]),dict(corners=[3,3]),dict(corners=[-1,5]),
                  dict(rings=[m["rings"][0]]*2),dict(yaws=[20])):
            with self.assertRaises(ValueError):
                bc.Contours(b,t,dict(m,**v))

    def test_disabled_only_on_request(self):
        with TemporaryDirectory() as folder:
            p = Path(folder)/"data.csv"
            names = ["eyeBlinkLeft","eyeSquintLeft","cheekSquintLeft"]
            p.write_text(",".join(names)+"\n.8,.6,.4\n",encoding="utf8")
            ids,w = collect.valid_csv(p, names, ["eyeSquintLeft"])
            self.assertEqual(len(ids),1)
            np.testing.assert_allclose(w[0], [.8,0.,.4])
            np.testing.assert_allclose(collect.valid_csv(p,names,[])[1][0],[.8,.6,.4])
            with self.assertRaises(ValueError):
                collect.valid_csv(p,names,["not_a_key"])

    def test_contour_cli_cache(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            b,t,m = loops()
            np.savez(root/"case.npz",schema=bo.VERSION,labels=["case/0"],basis=b,skin=t,poses=b[None])
            path = root/"map.json"
            path.write_text(json.dumps(m),encoding="utf8")
            a = SimpleNamespace(map=path,samples=root/"case.npz",out=root/"out.json",
                                keep=2,chunk=4,steps=8,reuse=True)
            with contextlib.redirect_stdout(io.StringIO()) as log:
                bc.run(a)
                bc.run(a)
            self.assertIn("CACHED",log.getvalue())
            a.steps += 2
            with self.assertRaises(ValueError):
                bc.run(a)


@unittest.skipIf(bpy is None, "Blender mathutils needed")
class Mouth(unittest.TestCase):
    def test_hidden_visible_and_contact(self):
        d = example()
        g = bo.OralGuard(d["basis"],d,{"upper":d["root_upper"], "lower":d["root_lower"]},
                         yaws=[0,180], divisions=6)
        initial = g.scan(d["basis"])
        self.assertEqual(initial["contacts"],{})
        self.assertNotIn("0/0",initial["roots"]["lower"])
        self.assertAlmostEqual(initial["roots"]["upper"]["180/0"]["mm"],.6)
        p = d["basis"].copy()
        p[9:12,1] -= 3.
        self.assertIn("0/0",g.scan(p)["roots"]["upper"])
        p[11,1] = -.5
        self.assertIn("upper/skin",g.scan(p)["contacts"])
        p[15:18] = [[-1,-1,-.4],[1,-1,-.4],[0,1,-.4]]
        self.assertIn("lower/tongue",g.scan(p)["contacts"])

    def test_self_and_shared(self):
        d = example()
        p = np.vstack([d["basis"],[[12.25,-1,1.3],[12.25,1,1.3],[12.7,0,1.4]]])
        d["tongue"] = np.array([[15,16,17],[18,19,20]])
        d["wall"] = np.array([[0,1,6]])
        g = bo.OralGuard(p,d,{"upper":d["root_upper"], "lower":d["root_lower"]},self_zones=["tongue"])
        r = g.scan(p,roots=False)
        self.assertEqual(r["contacts"]["tongue/tongue"]["count"],1)
        self.assertNotIn("wall/skin",r["contacts"])
        with self.assertRaises(ValueError):
            bo.OralGuard(p,d,{"upper":[[9,12]], "lower":d["root_lower"]})

    def test_batch_cache(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            a = SimpleNamespace(samples=base/"sample.npz",out=base/"report.json",yaws=[0],pitches=[0],
                limit_mm=0.,divisions=4,bias_mm=.01,self_zones=["tongue"],reuse=True)
            np.savez(a.samples,**example())
            bo.run(a)
            bo.run(a)
            result = json.loads(a.out.read_text("utf8"))
            self.assertEqual(result["unique_meshes"],1)
            self.assertEqual(result["rows"],2)
            self.assertFalse(result["flagged"])
            a.pitches = [0,10]
            with self.assertRaises(ValueError):
                bo.run(a)


def png2(c):
    def record(kind, data):
        return struct.pack(">I", len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data))
    return (b"\x89PNG\r\n\x1a\n"+record(b"IHDR",struct.pack(">2I5B",2,2,8,2,0,0,0))+
            record(b"IDAT",zlib.compress(b"\0"+bytes(c)*2+b"\0"+bytes(reversed(c))*2))+record(b"IEND",b""))


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg needed for packing")
class Preview(unittest.TestCase):
    def test_pack_orientation_and_stale_cache(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root/"test.json"
            out = root/"images.npz"
            path.write_text('[{"name":"one","preview":"a.png"}]',encoding="utf8")
            im = root/"a.png"
            im.write_bytes(png2([255,0,0]))
            bp.pack(path,out)
            bank = bp.Bank(out,path)
            rgba = bank.data["one"].view(np.uint8).reshape(256,256,4)
            self.assertGreater(rgba[0,0,2],240)
            self.assertGreater(rgba[-1,0,0],240)
            action = SimpleNamespace(name="one",preview=SimpleNamespace())
            action.preview_ensure = lambda: action.preview
            bank.set(action)
            action.preview.image_pixels[4] = 0
            with self.assertRaises(ValueError):
                bank.verify(action)
            im.write_bytes(png2([0,0,255]))
            with self.assertRaises(ValueError):
                bp.Bank(out,path)


class TestSurfaceProbe(unittest.TestCase):
    def test_orientation_and_occlusion(self):
        import probe_visible as pv
        verts = np.array([[-1., 0., -1.], [1., 0., -1.], [0., 0., 1.]])
        groups = {name: np.array([[3*i, 3*i+2, 3*i+1]]) for i, name in enumerate(bo.ZONES)}
        xyz = np.vstack([verts+[0, -i, 0] for i in range(len(bo.ZONES))])
        q = pv.project(xyz, [0, 0, 0], 101, 101, 10.1)
        self.assertTrue(np.allclose(q[0], [40, 60, 0]))
        hit, empty = pv.trace(q, groups, [[50, 50], [5, 5]])
        self.assertIsNone(empty)
        self.assertEqual(hit["zone"], bo.ZONES[-1])
        self.assertAlmostEqual(sum(hit["barycentric"]), 1.)
        self.assertAlmostEqual(hit["depth_mm"], len(bo.ZONES)-1)
        side = pv.project([[1, 2, 3]], [0, 0, 0], 101, 81, 10.1, yaw=90)
        self.assertTrue(np.allclose(side[0], [70, 10, 1]))
        self.assertEqual(pv.trace(q, groups, [[0, 0]]), [None])
        with self.assertRaises(ValueError):
            pv.project(xyz, [0, 0, 0], 400, 400, -1)

    def test_probe_pose_and_linear_agree(self):
        import probe_visible as pv
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.npz"
            data = example()
            np.savez(path, **data)
            args = SimpleNamespace(size=(51, 51), box=(24, 24, 3, 3), samples=path,
                                    row=1, label=None, center=(0, 0, 0), span=10.2, yaw=0, pitch=0)
            first = pv.run(args)
            self.assertEqual(sum(first["counts"].values()), 9)
            data.pop("poses")
            np.savez(path, **data, weights=np.zeros((2, 1)), deltas=data["basis"][None])
            self.assertEqual(first, pv.run(args))
            args.box = (50, 50, 2, 2)
            with self.assertRaises(ValueError):
                pv.run(args)


class TestOralCases(unittest.TestCase):
    def test_corner_pairs(self):
        import oral_cases as oc
        rig = list(oc.cases("rig", corners=True))
        self.assertEqual(rig, list(oc.cases("capture", corners=True)))
        self.assertEqual(len(rig), 576)
        self.assertEqual(len({v["id"] for v in rig}), len(rig))
        self.assertEqual(len({tuple(sorted(v["values"].items())) for v in rig}), len(rig))
        for a, b in zip(rig[::2], rig[1::2]):
            left, right = a["values"].copy(), b["values"].copy()
            self.assertEqual(left.pop("mouthLeft"), right.pop("mouthRight"))
            self.assertEqual(left, right)
            self.assertIn("tongueOut", left)
            self.assertIn("mouthPucker", left)
        with self.assertRaises(ValueError):
            list(oc.cases("rig", dense=True, corners=True))
        with self.assertRaises(ValueError):
            list(oc.cases("capture", negative=True, corners=True))

    def test_parallel_inputs(self):
        import oral_cases as oc
        capture, rig = list(oc.cases("capture")), list(oc.cases("rig"))
        self.assertEqual(len(capture), 60)
        self.assertEqual([r["id"] for r in rig], [r["id"] for r in capture])
        self.assertEqual(len(set(r["id"] for r in rig)), len(rig))
        self.assertEqual(rig[0]["values"], {})
        for c, r in zip(capture, rig):
            v = r["values"].copy()
            self.assertNotIn("mouthClose", v)
            if "jawChew" in v:
                v["mouthClose"] = v.pop("jawChew")
                v["jawOpen"] = v.get("jawOpen", 0) + v["mouthClose"]
            self.assertEqual(set(v), set(c["values"]))
            for name in v:
                self.assertAlmostEqual(v[name], c["values"][name])

    def test_files_and_counterexample(self):
        import oral_cases as oc
        with self.assertRaises(ValueError):
            list(oc.cases("rig", negative=True))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.csv"
            size = oc.write(path, "capture", dense=True)
            self.assertEqual(size, 1107)
            labels, w = collect.valid_csv(path, oc.KEYS, [])
            self.assertEqual(len(set(labels)), size)
            self.assertEqual(w.shape, (size, 52))
            self.assertTrue(np.all(w[:, oc.KEYS.index("mouthClose")] <= w[:, oc.KEYS.index("jawOpen")]))
            with self.assertRaises(FileExistsError):
                oc.write(path, "capture")
            inverse = list(oc.cases("capture", negative=True))
            self.assertEqual([r["values"] for r in inverse], [{"mouthClose": .65}])


class TestLinearPreview(unittest.TestCase):
    def test_probe_keeps_extremes_and_rare_pose(self):
        w = np.zeros((600, 4))
        w[12, 3] = .7
        w[347, 1] = 1.
        w[521, 2] = .97
        w[582, :] = .9
        samples, pictures = lp.probe_indices(w)
        self.assertTrue({0,12,347,521,582,599} <= set(samples))
        self.assertEqual(set(pictures), {0,12,347,521,582})
        self.assertEqual(lp.probe_indices(w[:3])[1], [0])
        for invalid in ([], [[]], [[np.nan]], [[np.inf]]):
            with self.assertRaises(ValueError):
                lp.probe_indices(invalid)

    def test_review_raster_limits(self):
        a = np.zeros((10000, 3), dtype=np.uint8)
        b = a.copy()
        b[0, 0] = 64
        self.assertTrue(lp.accept(lp.image_error(a, b)))
        b[0, 0] = 65
        self.assertFalse(lp.accept(lp.image_error(a, b)))
        b[:3, 0] = 5
        self.assertFalse(lp.accept(lp.image_error(a, b)))
        b[:] = 1
        self.assertFalse(lp.accept(lp.image_error(a, b)))
        self.assertEqual(lp.image_error(a, b), lp.image_error(b, a))
        with self.assertRaises(ValueError):
            lp.image_error(a, b[:-1])

    def test_rejected_preview_resets_before_direct_render(self):
        from unittest.mock import patch
        redraw = []
        stub = SimpleNamespace(context=SimpleNamespace(
            view_layer=SimpleNamespace(update=lambda: redraw.append(True))))
        keys = ["jawOpen", "tongueOut"]
        blocks = {"Face": [SimpleNamespace(name=k, value=.8) for k in keys]}
        with patch.object(lp, "Preview", side_effect=ValueError("mismatch")), \
                contextlib.redirect_stdout(io.StringIO()):
            result, report = lp.build(stub, None, blocks, keys, [], None)
        self.assertIsNone(result)
        self.assertEqual(report, {"mode": "direct", "reason": "mismatch"})
        self.assertEqual([x.value for x in blocks["Face"]], [0, 0])
        self.assertTrue(redraw)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise RuntimeError("synthetic validation failed")
