"""Run with Blender --background --factory-startup --python-exit-code 1."""

import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ObjectTools
from ObjectTools import sculpt_brush
from ObjectTools.brush_bake import bake_height


def sample(brush, x, y):
    return tuple(brush.texture.evaluate((x, y, 0)))[:3]


def state():
    scene = bpy.context.scene
    return (
        bpy.context.mode, bpy.context.active_object, set(bpy.context.selected_objects),
        scene, scene.camera, scene.render.engine, scene.render.resolution_x,
        scene.render.image_settings.file_format, scene.view_settings.view_transform,
        set(bpy.data.scenes), set(bpy.data.objects), set(bpy.data.meshes),
    )


class SculptBrushTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ObjectTools.register()

    @classmethod
    def tearDownClass(cls):
        ObjectTools.unregister()
        assert sculpt_brush._sync_assets not in bpy.app.handlers.undo_post
        assert sculpt_brush._sync_assets not in bpy.app.handlers.redo_post

    def setUp(self):
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.object.delete()

    def bake(self, name, **kwargs):
        before = state()
        result = bpy.ops.ho.bake_sculpt_brush(brush_name=name, **kwargs)
        self.assertEqual(result, {"FINISHED"})
        self.assertEqual(state(), before)
        return bpy.data.brushes[name]

    def test_menu_and_defaults(self):
        op = bpy.ops.ho.bake_sculpt_brush
        self.assertFalse(op.poll())
        bpy.ops.mesh.primitive_cube_add()
        self.assertTrue(op.poll())
        layout = Mock()
        ObjectTools.HO_MT_HoObjectTools.draw(SimpleNamespace(layout=layout), bpy.context)
        layout.operator.assert_any_call("ho.bake_sculpt_brush", icon="BRUSH_DATA")
        self.assertEqual(layout.operator_context, "INVOKE_DEFAULT")
        props = op.get_rna_type().properties
        self.assertEqual(props["resolution"].default, "2048")
        self.assertEqual(props["axis"].default, "Z")
        self.assertEqual(props["bake_type"].default, "HEIGHT")
        self.assertIn("4096", props["resolution"].enum_items.keys())
        bpy.ops.object.mode_set(mode="EDIT")
        self.assertFalse(op.poll())
        layout = Mock()
        ObjectTools.HO_MT_HoObjectTools.draw(SimpleNamespace(layout=layout), bpy.context)
        self.assertNotIn("ho.bake_sculpt_brush", [c.args[0] for c in layout.operator.call_args_list])
        bpy.ops.object.mode_set(mode="OBJECT")

    def test_default_projection_merges_selection_and_ignores_other_objects(self):
        bpy.ops.object.camera_add()
        bpy.context.scene.camera = bpy.context.object
        bpy.ops.mesh.primitive_cube_add(size=8, location=(0, 0, 5))  # Unselected occluder.
        bpy.ops.mesh.primitive_cube_add(location=(-1.5, 0, 0), calc_uvs=False)
        left = bpy.context.object
        bpy.ops.mesh.primitive_cube_add(location=(1.5, 0, 1))
        left.select_set(True)
        brush = self.bake("双台阶")
        self.assertTrue(brush.use_paint_sculpt)
        self.assertFalse(brush.use_color_as_displacement)
        self.assertEqual(brush.texture_slot.map_mode, "VIEW_PLANE")
        self.assertEqual(brush.stroke_method, "ANCHORED")
        self.assertAlmostEqual(brush.strength, 0.3)
        self.assertEqual(tuple(brush.texture.image.size), (2048, 2048))
        self.assertAlmostEqual(sample(brush, -0.5, 0)[0], 2 / 3, places=5)
        self.assertAlmostEqual(sample(brush, 0.5, 0)[0], 1, places=5)
        self.assertEqual(sample(brush, 0, 0), (0, 0, 0))
        self.assertEqual(sample(brush, 0.9, 0.9), (0, 0, 0))
        below = self.bake("仰视", axis="-Z", resolution="256", antialias=False)
        self.assertGreater(sample(below, -0.5, 0)[0], sample(below, 0.5, 0)[0])

    def test_height_occlusion_and_view_axes(self):
        xyz = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], dtype=float)
        faces = np.array([(0, 1, 2), (2, 3, 0)])
        top = (xyz * 0.5 + (0, 0, 1), faces)
        for meshes in ([(xyz, faces), top], [top, (xyz, faces)]):
            stamp = bake_height(meshes, "Z", 128)
            self.assertEqual(stamp[32, 32, 0], 0)
            self.assertTrue(np.all(stamp[48:80, 48:80] == 1))
        for axis in ("X", "-X", "Y", "-Y", "Z", "-Z"):
            plane = np.roll(xyz, "ZXY".index(axis[-1]), axis=1)
            self.assertEqual(bake_height([(plane, faces)], axis, 128)[64, 64, 0], 1)

    def test_modifiers_name_collisions_and_geometry_preserved(self):
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.object
        mod = obj.modifiers.new("两份", "ARRAY")
        mod.relative_offset_displace = (1.5, 0, 0)
        mat = bpy.data.materials.new("保留材质")
        obj.data.materials.append(mat)
        brush = self.bake("重复名称", resolution="512")
        self.assertEqual(sample(brush, 0, 0), (0, 0, 0))
        self.assertEqual(sample(brush, 0.5, 0), (1, 1, 1))
        self.assertEqual(len(obj.data.vertices), 8)
        self.assertEqual(obj.modifiers[0], mod)
        self.assertEqual(obj.data.materials[0], mat)
        self.bake("重复名称", resolution="256")
        self.assertEqual(bpy.data.brushes["重复名称"], brush)
        self.assertEqual(tuple(brush.texture.image.size), (512, 512))
        self.assertEqual(tuple(bpy.data.brushes["重复名称.001"].texture.image.size), (256, 256))

    def test_undo_redo_restores_only_the_baked_brush(self):
        bpy.ops.mesh.primitive_cube_add()
        other = bpy.data.brushes.new("其他笔刷", mode="SCULPT")
        other.use_fake_user = True
        if bpy.app.version >= (4, 3, 0):
            other.asset_mark()
        bpy.ops.ed.undo_push(message="Before bake")
        self.bake("撤销重做", resolution="256")
        bpy.ops.ed.undo_push(message="After bake")
        self.assertEqual(bpy.ops.ed.undo(), {"FINISHED"})
        self.assertNotIn("撤销重做", bpy.data.brushes)
        self.assertNotIn("撤销重做", bpy.data.textures)
        self.assertIn("其他笔刷", bpy.data.brushes)
        self.assertEqual(bpy.ops.ed.redo(), {"FINISHED"})
        restored = bpy.data.brushes["撤销重做"]
        self.assertEqual(sample(restored, 0, 0), (1, 1, 1))
        if bpy.app.version >= (4, 3, 0):
            self.assertTrue(restored.asset_data)
            self.assertTrue(restored.preview.is_image_custom)
            self.assertTrue(bpy.data.brushes["其他笔刷"].asset_data)

    def test_vdm_and_height_survive_save_reopen_and_activate(self):
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=8, y_subdivisions=8, size=2)
        obj = bpy.context.object
        obj.data.vertices[40].co = (-0.25, 0.125, 1.25)
        obj.data.update()
        self.bake("高度", resolution="256")
        self.bake("三向", bake_type="VDM", resolution="512")
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "test.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path, relative_remap=False)
            bpy.ops.wm.open_mainfile(filepath=path)
            bpy.ops.object.mode_set(mode="SCULPT")
            try:
                for name in ("高度", "三向"):
                    brush = bpy.data.brushes[name]
                    image = brush.texture.image
                    self.assertTrue(image.packed_file)
                    self.assertEqual(image.file_format, "OPEN_EXR")
                    self.assertTrue(image.is_float)
                    self.assertTrue(image.colorspace_settings.is_data)
                    self.assertFalse(brush.texture.use_clamp)
                    if bpy.app.version >= (4, 3, 0):
                        self.assertTrue(brush.asset_data)
                        self.assertTrue(brush.preview.is_image_custom)
                        self.assertEqual(tuple(brush.preview.image_size), (256, 256))
                        bpy.ops.brush.asset_activate(
                            asset_library_type="LOCAL", relative_asset_identifier=os.path.join("Brush", name)
                        )
                        self.assertEqual(bpy.context.tool_settings.sculpt.brush, brush)
                self.assertEqual(brush.texture_slot.map_mode, "AREA_PLANE")
                self.assertTrue(brush.use_color_as_displacement)
                np.testing.assert_allclose(sample(brush, 0, 0), (-0.25, 0.125, 1.25), atol=0.025)
                self.assertEqual(sample(brush, 0.8, 0.8), (0, 0, 0))
            finally:
                bpy.ops.object.mode_set(mode="OBJECT")

    def test_invalid_input_and_pack_failure_leave_no_partial_assets(self):
        bpy.ops.mesh.primitive_plane_add(calc_uvs=False)
        before = state()
        assets = (set(bpy.data.images), set(bpy.data.textures), set(bpy.data.brushes))
        op = bpy.ops.ho.bake_sculpt_brush
        with self.assertRaisesRegex(RuntimeError, "UV"):
            op(bake_type="VDM", resolution="256")
        with self.assertRaisesRegex(RuntimeError, "拍摄方向"):
            op(axis="Y", resolution="256")
        with patch.object(sculpt_brush, "_pack_image", side_effect=OSError("test pack failure")):
            with self.assertRaisesRegex(RuntimeError, "test pack failure"):
                op(resolution="256")
        self.assertEqual(before, state())
        self.assertEqual(assets, (set(bpy.data.images), set(bpy.data.textures), set(bpy.data.brushes)))


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SculptBrushTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
