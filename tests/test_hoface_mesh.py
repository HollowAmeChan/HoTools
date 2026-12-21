"""Run with blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P this_file."""
import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest

import bpy
import numpy as np

spec = importlib.util.spec_from_file_location(
    "preview_mesh", Path(__file__).resolve().parents[1] / "HoFace/preview_mesh.py")
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class MeshSnapshotTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "P.bin"
        self.ref = self.path.with_name("reference.bin")
        self.basis = np.array([(-7., 4., 0.), (4., 4., 0.), (-7., 13., 0.)])
        self.delta = np.zeros((52, 3, 3), "f4")
        self.delta[29, 1, 1] = -2.25
        self.mesh = bpy.data.meshes.new("preview-test")
        self.mesh.from_pydata(self.basis, [], [(0, 1, 2)])
        self.obj = bpy.data.objects.new("preview-test", self.mesh)
        self.addCleanup(bpy.data.meshes.remove, self.mesh)
        self.addCleanup(bpy.data.objects.remove, self.obj)

    def read(self):
        with self.path.open("rb") as stream:
            n, t, w, h, extra, scale = struct.unpack("<5if", stream.read(24))
            self.assertEqual((n, t, extra), (3, 1, 0))
            self.assertTrue(15 <= scale <= 400)
            triangles = np.fromfile(stream, "<i4", t * 3)
            self.assertEqual(triangles.tolist(), [0, 1, 2])
            uv = np.fromfile(stream, "<f4", t * 6).reshape(3, 2)
            atlas = np.fromfile(stream, "u1", h * (w+1) * 4).reshape(h, w+1, 4)
            self.assertTrue(np.array_equal(atlas[:, 0], atlas[:, -1]))
            poses = np.fromfile(stream, "<f4", 158 * n * 3).reshape(158, n, 3)
            self.assertFalse(stream.read(1))
            return uv, atlas, poses

    def test_solid_and_atomic_errors(self):
        meta = preview.write_mesh(self.path, [self.obj], self.basis, self.delta, previous=self.delta / 2)
        self.assertEqual((meta["source"], meta["textures"]), ("materials", 0))
        _uv, atlas, poses = self.read()
        self.assertTrue(np.all(atlas[:, :, 3] == 255))
        np.testing.assert_allclose(poses[0]+meta["center"], self.basis, atol=1.e-5)
        np.testing.assert_equal(poses[1:53], self.delta)
        np.testing.assert_equal(poses[53:105], self.delta)
        np.testing.assert_equal(poses[105], poses[0])
        np.testing.assert_equal(poses[106:], self.delta / 2)
        retained = self.path.read_bytes()
        for invalid in (self.delta[1:], self.delta * 999, np.full_like(self.delta, np.nan)):
            with self.assertRaises(ValueError):
                preview.write_mesh(self.path, [self.obj], self.basis, invalid)
            self.assertEqual(self.path.read_bytes(), retained)

    def test_single_sided_mirrored_fixture(self):
        mirrored = self.basis * [-1., 1., 1.]
        preview.write_mesh(self.path, [self.obj], mirrored, self.delta)
        ids = np.frombuffer(self.path.read_bytes(), "<i4", count=3, offset=24)
        a, b, c = mirrored[ids]
        self.assertGreater(np.cross(b-a, c-a)[2], 0)
        self.assertEqual(list(self.mesh.polygons[0].vertices), [0, 1, 2])

    def test_in_memory_texture(self):
        image = bpy.data.images.new("generated-image", 2, 2, alpha=True)
        mat = bpy.data.materials.new("flat")
        if bpy.app.version < (5, 0, 0):
            mat.use_nodes = True
        self.addCleanup(bpy.data.images.remove, image)
        self.addCleanup(bpy.data.materials.remove, mat)
        self.mesh.materials.append(mat)
        image.pixels[:] = [1., 0., 0., 1.] * 2 + [0., 0., 1., 1.] * 2
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = image
        bsdf = next(x for x in mat.node_tree.nodes if x.type == 'BSDF_PRINCIPLED')
        mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
        layer = self.mesh.uv_layers.new()
        uv0 = np.array([[.25, .25], [.75, .25], [.25, .75]], "f4")
        layer.data.foreach_set("uv", uv0.ravel())
        meta = preview.write_mesh(self.path, [self.obj], self.basis, self.delta)
        self.assertEqual(meta["textures"], 1)
        uv, atlas, _ = self.read()
        colors = atlas[((1-uv[:, 1])*len(atlas)).astype(int), (uv[:, 0]*(atlas.shape[1]-1)).astype(int)]
        self.assertEqual(colors[:, 0].tolist(), [255, 255, 0])
        self.assertEqual(colors[:, 2].tolist(), [0, 0, 255])

    def test_verified_subset_and_bad_cache(self):
        # No cached key data is allowed into the active preview geometry.
        header = struct.pack("<5if", 3, 1, 1, 1, 0, 66.)
        valid = (header + struct.pack("<3i", 1, 2, 0) + bytes(24) + bytes([255])*8 +
                 (self.basis - [1., 4., 3.]).astype("<f4").tobytes() +
                 bytes([99]) * (12*3*157))
        self.ref.write_bytes(valid)

        def write(b):
            return preview.write_mesh(self.path, [self.obj], b, self.delta, reference=self.ref)
        meta = write(self.basis)
        self.assertEqual(meta["source"], "reference")
        self.assertEqual(meta["center"], [1., 4., 3.])
        verts = np.frombuffer(self.path.read_bytes(), "<f4", offset=68).reshape(158, 3, 3)
        np.testing.assert_equal(verts[1:53], self.delta)
        self.assertEqual(write(self.basis[::-1])["source"], "materials")
        for bad in (valid[:-1], valid + b"x", header + struct.pack("<3i", 2, 1, 0) + valid[36:],
                    header + struct.pack("<3i", 1, 2, 3) + valid[36:],
                    valid[:36] + struct.pack("<f", .5) + valid[40:]):
            self.ref.write_bytes(bad)
            fallback = write(self.basis)
            self.assertEqual(fallback["source"], "materials")
            self.assertTrue(fallback["warning"])


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(MeshSnapshotTest)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise RuntimeError("HoFace preview mesh tests failed")
