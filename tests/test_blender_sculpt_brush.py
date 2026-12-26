"""Run with Blender --background --factory-startup --python-exit-code 1."""

import math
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
from ObjectTools.brush_bake import (
    BakeFrame,
    axis_basis,
    bake_height,
    bake_height_frame,
    bake_vdm_frame,
    bake_vdm_height_frame,
)


def read_sculpt_map_mode(brush):
    bpy.ops.object.mode_set(mode="SCULPT")
    try:
        return brush.texture_slot.map_mode
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")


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


def fake_event(etype, value="PRESS", shift=False, ctrl=False, alt=False):
    return SimpleNamespace(type=etype, value=value, shift=shift, ctrl=ctrl, alt=alt)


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
        self.assertEqual(layout.operator_context, "INVOKE_REGION_WIN")
        props = op.get_rna_type().properties
        self.assertEqual(props["resolution"].default, "2048")
        self.assertEqual(props["axis"].default, "Z")
        self.assertEqual(props["bake_mode"].default, "AREA_PLANE")
        self.assertIn("4096", props["resolution"].enum_items.keys())
        self.assertEqual(
            tuple(props["bake_mode"].enum_items.keys()),
            ("AREA_PLANE", "VIEW_PLANE", "TILED", "STENCIL", "VDM"),
        )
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
        self.assertEqual(read_sculpt_map_mode(brush), "AREA_PLANE")
        self.assertEqual(brush.stroke_method, "ANCHORED")
        self.assertAlmostEqual(brush.strength, 0.3)
        self.assertEqual(tuple(brush.texture.image.size), (2048, 2048))
        self.assertAlmostEqual(sample(brush, -0.5, 0)[0], 2 / 3, places=5)
        self.assertAlmostEqual(sample(brush, 0.5, 0)[0], 1, places=5)
        self.assertEqual(sample(brush, 0, 0), (0, 0, 0))
        self.assertEqual(sample(brush, 0.9, 0.9), (0, 0, 0))
        below = self.bake("仰视", axis="-Z", resolution="256", antialias=False)
        self.assertGreater(sample(below, -0.5, 0)[0], sample(below, 0.5, 0)[0])

    def test_all_mapping_modes_configure_brush_correctly(self):
        bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
        expected = {
            "AREA_PLANE": ("AREA_PLANE", "ANCHORED", "CLIP", False),
            "VIEW_PLANE": ("VIEW_PLANE", "ANCHORED", "CLIP", False),
            "TILED": ("TILED", "SPACE", "REPEAT", False),
            "STENCIL": ("STENCIL", "SPACE", "CLIP", False),
            "VDM": ("AREA_PLANE", "ANCHORED", "CLIP", True),
        }
        for mode, (map_mode, stroke, ext, vdm_flag) in expected.items():
            brush = self.bake(f"模式_{mode}", bake_mode=mode, resolution="256", antialias=False)
            self.assertEqual(read_sculpt_map_mode(brush), map_mode)
            self.assertEqual(brush.stroke_method, stroke)
            self.assertEqual(brush.texture.extension, ext)
            self.assertEqual(brush.use_color_as_displacement, vdm_flag)
            center = sample(brush, 0, 0)
            if vdm_flag:
                # Freeform mesh in VDM mode encodes proportional normal height in B channel.
                self.assertAlmostEqual(center[0], 0.0, places=4)
                self.assertAlmostEqual(center[1], 0.0, places=4)
                self.assertGreater(center[2], 0.5)
            else:
                self.assertAlmostEqual(center[0], 1.0, places=4)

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

    def test_bake_frame_height_plane_offset_clip_and_signed(self):
        # Stepped relief: base slab at z=0..1, raised central disc at z=0..2.
        quad = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], dtype=float)
        faces = np.array([(0, 1, 2), (2, 3, 0)], dtype=np.int32)
        low_tier = (quad + (0, 0, 1.0), faces)
        high_tier = (quad * 0.5 + (0, 0, 2.0), faces)
        r, u, n = axis_basis("Z")

        # Zero plane at z=1.5 with clip_below=True slices away the lower tier completely.
        frame_cut = BakeFrame(
            origin=np.array([0.0, 0.0, 1.5]),
            right=r, up=u, normal=n, half_size=1.0, box_height=1.0,
        )
        clipped = bake_height_frame([low_tier, high_tier], frame_cut, 64, clip_below=True, auto_height=False)
        self.assertAlmostEqual(float(clipped[32, 32, 0]), 0.5, places=4)
        self.assertAlmostEqual(float(clipped[8, 8, 0]), 0.0, places=4)

        # Same zero plane with clip_below=False keeps negative height (-0.5) on lower tier.
        signed = bake_height_frame([low_tier, high_tier], frame_cut, 64, clip_below=False, auto_height=False)
        self.assertAlmostEqual(float(signed[32, 32, 0]), 0.5, places=4)
        self.assertAlmostEqual(float(signed[8, 8, 0]), -0.5, places=4)

        # Shifting bake frame origin in +X shifts the pattern toward -U in the image.
        frame_shift = BakeFrame(
            origin=np.array([0.5, 0.0, 0.0]),
            right=r, up=u, normal=n, half_size=1.0, box_height=2.0,
        )
        shifted = bake_height_frame([high_tier], frame_shift, 64, clip_below=True, auto_height=False)
        # high_tier spans x in [-0.5, 0.5], relative to origin x=0.5 -> [-1.0, 0.0] -> u in [0.0, 0.5].
        self.assertAlmostEqual(float(shifted[32, 16, 0]), 1.0, places=4)
        self.assertAlmostEqual(float(shifted[32, 48, 0]), 0.0, places=4)

        # Freeform VDM respects the exact same BakeFrame zero plane and scale.
        vdm_free = bake_vdm_height_frame([low_tier, high_tier], frame_cut, 64, clip_below=True)
        self.assertAlmostEqual(float(vdm_free[32, 32, 2]), 0.5, places=4)
        self.assertAlmostEqual(float(vdm_free[8, 8, 2]), 0.0, places=4)

    def test_vdm_plane_respects_custom_frame_scale_offset_and_base_height(self):
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=8, y_subdivisions=8, size=2)
        obj = bpy.context.object
        obj.data.vertices[40].co = (-0.25, 0.125, 1.0)
        obj.data.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        xyz, faces, uv = sculpt_brush._geometry(obj, depsgraph, with_uv=True)
        r, u, n = axis_basis("Z")
        # Enlarge bake frame to half_size=2.0 and raise zero plane to z=0.2.
        frame = BakeFrame(
            origin=np.array([0.0, 0.0, 0.2]),
            right=r, up=u, normal=n, half_size=2.0, box_height=1.0,
        )
        pixels = bake_vdm_frame(xyz, faces, uv, frame, 512, clip_below=True)
        # Center pixel near UV (0.5, 0.5): dx=-0.25/2, dy=0.125/2, dz=(1.0-0.2)/2=0.4.
        center = pixels[256, 256]
        np.testing.assert_allclose(center, (-0.125, 0.0625, 0.4), atol=0.015)
        # Outer border outside the original 2x2 plane (at u=0.95) is clean zero.
        np.testing.assert_allclose(pixels[256, 488], (0.0, 0.0, 0.0), atol=1e-5)

    def test_modal_navigation_passthrough_and_key_wheel_controls(self):
        bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
        obj = bpy.context.active_object
        depsgraph = bpy.context.evaluated_depsgraph_get()

        # Use a lightweight state wrapper to test modal dispatch cleanly.
        harness = SimpleNamespace(
            area=SimpleNamespace(type="VIEW_3D", header_text_set=Mock(), tag_redraw=Mock()),
            region=SimpleNamespace(width=1280, height=720),
            brush_name="模态测试",
            bake_mode="AREA_PLANE",
            bake_type="AUTO",
            resolution="256",
            axis="Z",
            antialias=False,
            clip_below=True,
            auto_top=True,
            use_custom_frame=False,
            frame_origin=(0.0, 0.0, 0.0),
            frame_right=(1.0, 0.0, 0.0),
            frame_up=(0.0, 1.0, 0.0),
            frame_normal=(0.0, 0.0, 1.0),
            frame_half_size=1.0,
            frame_box_height=1.0,
            plane_roll=0.0,
            _geometries=[sculpt_brush._geometry(obj, depsgraph, with_uv=False)],
            _vdm_source=None,
            _held_keys=set(),
            _user_set_clip=False,
            _object_count=1,
            _draw_3d=None,
            _draw_hud_handle=None,
            report=Mock(),
        )
        harness._aabb_min, harness._aabb_max = sculpt_brush.geometry_bounds(harness._geometries)
        harness._aabb_diag = float(np.linalg.norm(harness._aabb_max - harness._aabb_min))

        # Bind class methods onto harness.
        for name in (
            "_effective_mode", "_effective_basis", "_vdm_uv_aligned", "_active_frame",
            "_frame_offsets", "_sync_frame_props", "_reset_frame_for_axis", "_cycle_enum",
            "_apply_wheel_adjustment", "_live_warning", "_update_header", "_tag_redraw",
            "_finish_modal", "modal",
        ):
            setattr(harness, name, getattr(sculpt_brush.HO_OT_BakeSculptBrush, name).__get__(harness))
        harness.execute = Mock(return_value={"FINISHED"})

        ctx = SimpleNamespace(area=harness.area, region=harness.region, region_data=None)
        harness._reset_frame_for_axis(ctx)
        init_frame = harness._active_frame()

        # Unmodified viewport navigation MUST pass through.
        self.assertEqual(harness.modal(ctx, fake_event("MIDDLEMOUSE", "PRESS")), {"PASS_THROUGH"})
        self.assertEqual(harness.modal(ctx, fake_event("WHEELUPMOUSE", "PRESS")), {"PASS_THROUGH"})
        self.assertEqual(harness.modal(ctx, fake_event("WHEELDOWNMOUSE", "PRESS")), {"PASS_THROUGH"})
        self.assertEqual(harness.modal(ctx, fake_event("NUMPAD_1", "PRESS")), {"PASS_THROUGH"})
        self.assertEqual(harness.modal(ctx, fake_event("LEFTMOUSE", "PRESS", alt=True)), {"PASS_THROUGH"})

        # Z + Wheel moves zero plane along +normal.
        self.assertEqual(harness.modal(ctx, fake_event("Z", "PRESS")), {"RUNNING_MODAL"})
        self.assertEqual(harness.modal(ctx, fake_event("WHEELUPMOUSE", "PRESS")), {"RUNNING_MODAL"})
        self.assertEqual(harness.modal(ctx, fake_event("Z", "RELEASE")), {"RUNNING_MODAL"})
        self.assertGreater(harness._active_frame().origin[2], init_frame.origin[2])

        # X + Wheel and Y + Wheel shift plane center in X and Y.
        z_after = harness._active_frame().origin[2]
        harness.modal(ctx, fake_event("X", "PRESS"))
        harness.modal(ctx, fake_event("WHEELUPMOUSE", "PRESS"))
        harness.modal(ctx, fake_event("X", "RELEASE"))
        harness.modal(ctx, fake_event("Y", "PRESS"))
        harness.modal(ctx, fake_event("WHEELDOWNMOUSE", "PRESS"))
        harness.modal(ctx, fake_event("Y", "RELEASE"))
        shifted = harness._active_frame().origin
        self.assertGreater(shifted[0], init_frame.origin[0])
        self.assertLess(shifted[1], init_frame.origin[1])
        self.assertAlmostEqual(shifted[2], z_after, places=6)

        # R + Wheel rotates in-place without orbiting the shifted center.
        center_before_rot = harness._active_frame().origin.copy()
        harness.modal(ctx, fake_event("R", "PRESS"))
        harness.modal(ctx, fake_event("WHEELUPMOUSE", "PRESS"))
        harness.modal(ctx, fake_event("R", "RELEASE"))
        np.testing.assert_allclose(harness._active_frame().origin, center_before_rot, atol=1e-7)
        self.assertAlmostEqual(harness.plane_roll, math.radians(15.0), places=5)

        # S + Wheel scales half_size.
        size_before = harness._active_frame().half_size
        harness.modal(ctx, fake_event("S", "PRESS"))
        harness.modal(ctx, fake_event("WHEELUPMOUSE", "PRESS"))
        harness.modal(ctx, fake_event("S", "RELEASE"))
        self.assertGreater(harness._active_frame().half_size, size_before)

        # H + Wheel switches to manual box height.
        harness.modal(ctx, fake_event("H", "PRESS"))
        harness.modal(ctx, fake_event("WHEELUPMOUSE", "PRESS"))
        harness.modal(ctx, fake_event("H", "RELEASE"))
        self.assertFalse(harness.auto_top)

        # F cycles through all 5 brush mapping modes including VDM.
        seen_modes = [harness.bake_mode]
        for _ in range(5):
            harness.modal(ctx, fake_event("F", "PRESS"))
            seen_modes.append(harness.bake_mode)
        self.assertEqual(seen_modes, ["AREA_PLANE", "VIEW_PLANE", "TILED", "STENCIL", "VDM", "AREA_PLANE"])

        # Releasing keys returns wheel to normal viewport zoom.
        self.assertEqual(harness.modal(ctx, fake_event("WHEELUPMOUSE", "PRESS")), {"PASS_THROUGH"})

        # Enter finishes modal and triggers execute().
        self.assertEqual(harness.modal(ctx, fake_event("RET", "PRESS")), {"FINISHED"})
        harness.execute.assert_called_once_with(ctx)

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
        self.bake("三向", bake_mode="VDM", resolution="512")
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
        with self.assertRaisesRegex(RuntimeError, "拍摄方向"):
            op(axis="Y", resolution="256")
        with self.assertRaisesRegex(RuntimeError, "基准平面"):
            op(bake_mode="VDM", resolution="256")
        with patch.object(sculpt_brush, "_pack_image", side_effect=OSError("test pack failure")):
            with self.assertRaisesRegex(RuntimeError, "test pack failure"):
                op(resolution="256")
        self.assertEqual(before, state())
        self.assertEqual(assets, (set(bpy.data.images), set(bpy.data.textures), set(bpy.data.brushes)))


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SculptBrushTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
