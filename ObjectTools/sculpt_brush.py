"""Bake selected evaluated geometry into a self-contained sculpt brush."""

from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
import numpy as np

from .brush_bake import bake_height, bake_vdm


_TYPES = {"MESH", "CURVE", "SURFACE", "FONT"}

# Since Blender 4.3 brushes survive undo, but their textures do not. Keep only
# session IDs: Python references to texture datablocks go stale across undo.
_baked_textures = {}
_undone_assets = {}


def _sync_assets(_scene):
    textures = {t.session_uid: t for t in bpy.data.textures}
    for brush in list(bpy.data.brushes):
        uid = brush.session_uid
        if uid not in _baked_textures or brush.texture is not None:
            continue
        texture = textures.get(_baked_textures[uid])
        if texture is None and brush.asset_data:
            # Keep the brush settings and preview available for redo, without
            # leaving an empty asset on the shelf or reserving its old name.
            _undone_assets[uid] = (brush.name, brush.asset_data.description)
            brush.asset_clear()
            brush.use_fake_user = False
            brush.name = f".HoBrush.{uid}"
        elif texture is not None and uid in _undone_assets:
            name, description = _undone_assets.pop(uid)
            brush.name = name
            brush.texture = texture
            brush.asset_mark()
            brush.asset_data.description = description


def _track_asset(brush):
    # Non-persistent handlers expire when another file is opened.
    handlers = bpy.app.handlers
    if _sync_assets not in handlers.undo_post:
        _baked_textures.clear()
        _undone_assets.clear()
        handlers.undo_post.append(_sync_assets)
        handlers.redo_post.append(_sync_assets)
    _baked_textures[brush.session_uid] = brush.texture.session_uid


def clear_brush_history():
    for callbacks in (bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        if _sync_assets in callbacks:
            callbacks.remove(_sync_assets)
    _baked_textures.clear()
    _undone_assets.clear()


def _read(items, field, width, dtype):
    values = np.empty((len(items), width), dtype=dtype)
    items.foreach_get(field, values.ravel())
    return values


def _plane_uv(mesh):
    layer = mesh.uv_layers.active
    if layer is None:
        raise ValueError("VDM 需要雕刻平面的原始 UV，普通模型请选高度投影")
    corners = _read(layer.uv, "vector", 2, np.float32)
    indices = _read(mesh.loops, "vertex_index", 1, np.int32).ravel()
    uv = np.empty((len(mesh.vertices), 2), np.float32)
    uv[indices] = corners
    if not np.allclose(uv[indices], corners, rtol=0, atol=1e-5):
        raise ValueError("VDM 需要连续无接缝的平面 UV，普通模型请选高度投影")
    return uv


def _geometry(obj, depsgraph, vdm):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh(preserve_all_data_layers=vdm, depsgraph=depsgraph)
    try:
        if mesh is None or not mesh.polygons:
            raise ValueError(f"“{obj.name}”没有可烘焙的面")
        mesh.calc_loop_triangles()
        xyz = _read(mesh.vertices, "co", 3, np.float32)
        faces = _read(mesh.loop_triangles, "vertices", 3, np.int32)
        uv = _plane_uv(mesh) if vdm else None
        # Loose vertices must not shift the camera or the height range.
        used = np.zeros(len(xyz), dtype=bool)
        used[faces] = True
        if not used.all():
            faces = used.cumsum(dtype=np.int32)[faces] - 1
            xyz = xyz[used]
            if vdm:
                uv = uv[used]
        if vdm:
            return xyz, faces, uv
        matrix = np.asarray(evaluated.matrix_world)
        return xyz @ matrix[:3, :3].T + matrix[:3, 3], faces
    finally:
        evaluated.to_mesh_clear()


def _pack_image(image, pixels, scene):
    size = len(pixels)
    rgba = np.ones((size, size, 4), np.float32)
    rgba[:, :, :3] = pixels
    image.use_half_precision = False
    image.file_format = "OPEN_EXR"
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    del rgba

    # Use a private scene for lossless EXR compression. Blender's direct pack()
    # of a generated float buffer otherwise stores ~48 MiB per 2K brush.
    settings = scene.render.image_settings
    settings.file_format = "OPEN_EXR"
    settings.color_mode = "RGB"
    settings.color_depth = "32"
    settings.exr_codec = "ZIP"
    with TemporaryDirectory(prefix="HoBrush-") as folder:
        path = Path(folder) / "stamp.exr"
        image.save_render(str(path), scene=scene)
        data = path.read_bytes()
    image.filepath_raw = f"//textures/{bpy.path.clean_name(image.name)}.exr"
    image.pack(data=data, data_len=len(data))
    image.source = "FILE"


def _set_area_plane(context, scene, brush):
    # Blender only exposes AREA_PLANE in sculpt mode. Enter it on a disposable
    # triangle so the user's selection, active object and sculpt data stay intact.
    mesh = bpy.data.meshes.new("HoBrush")
    obj = bpy.data.objects.new("HoBrush", mesh)
    try:
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        scene.collection.objects.link(obj)
        layer = scene.view_layers[0]
        layer.objects.active = obj
        with context.temp_override(scene=scene, view_layer=layer, active_object=obj,
                                   object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
            bpy.ops.object.mode_set(mode="SCULPT")
            try:
                brush.texture_slot.map_mode = "AREA_PLANE"
            finally:
                bpy.ops.object.mode_set(mode="OBJECT")
    finally:
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)


def _preview(brush, pixels):
    """Shade the stamp from the upper left for the sculpt asset shelf."""
    side = 256
    k = len(pixels) // side
    small = pixels.reshape(side, k, side, k, -1).mean(axis=(1, 3))
    height = small[:, :, -1]
    amount = np.linalg.norm(small, axis=2)
    dy, dx = np.gradient(height * (side * 0.25))
    light = (0.7 + 0.45 * dx - 0.55 * dy) / np.sqrt(1 + dx * dx + dy * dy)
    shade = 0.2 + 0.6 * light.clip(0, 1) + 0.2 * amount.clip(0, 1)
    rgb = np.where((amount > 1e-5)[:, :, None], shade[:, :, None] * [238, 225, 209], [40, 43, 49])
    preview = brush.preview_ensure()
    rgba = np.full((side, side, 4), 255, np.uint8)
    rgba[:, :, :3] = rgb
    preview.image_size = (side, side)
    preview.image_pixels = rgba.view("<i4").ravel().tolist()
    icon = rgba.reshape(32, 8, 32, 8, 4).mean(axis=(1, 3)).astype(np.uint8)
    preview.icon_size = (32, 32)
    preview.icon_pixels = icon.view("<i4").ravel().tolist()


def _create_brush(context, name, pixels, vdm):
    scene = bpy.data.scenes.new("HoBrush")
    brush = texture = image = None
    try:
        brush = bpy.data.brushes.new(name, mode="SCULPT")
        texture = bpy.data.textures.new(brush.name, type="IMAGE")
        image = bpy.data.images.new(brush.name, width=len(pixels), height=len(pixels),
                                    alpha=False, float_buffer=True, is_data=True)
        _pack_image(image, pixels, scene)
        texture.image = image
        texture.extension = "CLIP"
        texture.use_alpha = False
        texture.use_clamp = False
        brush.texture = texture
        brush.stroke_method = "ANCHORED"
        brush.use_pressure_strength = False
        brush.strength = 1.0 if vdm else 0.3
        if vdm:
            _set_area_plane(context, scene, brush)
            brush.use_color_as_displacement = True
            brush.hardness = 0.9
        else:
            brush.texture_slot.map_mode = "VIEW_PLANE"
            if hasattr(brush, "curve_distance_falloff_preset"):
                brush.curve_distance_falloff_preset = "CONSTANT"
            else:
                brush.curve_preset = "CONSTANT"
        brush.use_fake_user = True
        if bpy.app.version >= (4, 3, 0):
            brush.asset_mark()
            brush.asset_data.description = f"HoTools · {'VDM 矢量位移' if vdm else '高度投影'} · {len(pixels)} px"
            _preview(brush, pixels)
            _track_asset(brush)
        return brush
    except Exception:
        if brush is not None:
            bpy.data.brushes.remove(brush)
        if texture is not None:
            bpy.data.textures.remove(texture)
        if image is not None:
            bpy.data.images.remove(image)
        raise
    finally:
        bpy.data.scenes.remove(scene)


class HO_OT_BakeSculptBrush(bpy.types.Operator):
    bl_idname = "ho.bake_sculpt_brush"
    bl_label = "快速烘焙雕刻笔刷"
    bl_description = "把所选物体合成一支锚定式雕刻笔刷，浮点贴图随当前文件保存"
    bl_options = {"REGISTER", "UNDO"}

    brush_name: StringProperty(name="笔刷名称", options={"SKIP_SAVE"})
    bake_type: EnumProperty(
        name="类型",
        items=(
            ("HEIGHT", "高度投影", "从指定方向正交拍摄全部选中物体的可见表面，无需 UV"),
            ("VDM", "VDM 矢量位移", "从单个雕刻平面的原始 UV 和未移动的四角还原三向位移"),
        ),
        default="HEIGHT", options={"SKIP_SAVE"},
    )
    resolution: EnumProperty(
        name="分辨率",
        items=(
            ("256", "256 × 256", ""),
            ("512", "512 × 512", ""),
            ("1024", "1K  (1024 × 1024)", ""),
            ("2048", "2K  (2048 × 2048)", ""),
            ("4096", "4K  (4096 × 4096)", ""),
        ),
        default="2048", options={"SKIP_SAVE"},
    )
    axis: EnumProperty(
        name="拍摄方向",
        items=(
            ("Z", "+Z  俯视", "从世界 +Z 向下拍摄"),
            ("-Z", "−Z  仰视", "从世界 −Z 向上拍摄"),
            ("-Y", "−Y  前视", "从世界 −Y 拍摄"),
            ("Y", "+Y  后视", "从世界 +Y 拍摄"),
            ("X", "+X  右视", "从世界 +X 拍摄"),
            ("-X", "−X  左视", "从世界 −X 拍摄"),
        ),
        default="Z", options={"SKIP_SAVE"},
    )
    antialias: BoolProperty(
        name="抗锯齿", description="每个像素采样 2 × 2 次，减轻轮廓锯齿，增加烘焙时间",
        default=True, options={"SKIP_SAVE"},
    )

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and any(o.type in _TYPES for o in context.selected_objects)

    def invoke(self, context, event):
        if not self.brush_name:
            self.brush_name = self._default_name(context)
        return context.window_manager.invoke_props_dialog(self, width=360, confirm_text="烘焙")

    @staticmethod
    def _default_name(context):
        obj = context.active_object
        if not obj or obj not in context.selected_objects or obj.type not in _TYPES:
            obj = next(o for o in context.selected_objects if o.type in _TYPES)
        return "Ho_" + obj.name

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.prop(self, "brush_name")
        layout.prop(self, "bake_type")
        layout.prop(self, "resolution")
        if self.bake_type == "HEIGHT":
            layout.prop(self, "axis")
            layout.prop(self, "antialias")
            layout.label(text="合并拍摄所选物体，只保留最近的表面", icon="INFO")
        else:
            layout.label(text="请选择一个保留原始 UV 和四角的雕刻平面", icon="INFO")

    def execute(self, context):
        objects = [obj for obj in context.selected_objects if obj.type in _TYPES]
        vdm = self.bake_type == "VDM"
        if vdm and (len(objects) != 1 or objects[0].type != "MESH"):
            self.report({"ERROR"}, "VDM 仅支持单个雕刻平面，多选请使用高度投影")
            return {"CANCELLED"}
        size = int(self.resolution)
        name = self.brush_name.strip() or self._default_name(context)
        depsgraph = context.evaluated_depsgraph_get()
        if context.window:
            context.window.cursor_modal_set("WAIT")
        try:
            if vdm:
                pixels = bake_vdm(*_geometry(objects[0], depsgraph, True), size)
            else:
                meshes = (_geometry(o, depsgraph, False) for o in objects)
                pixels = bake_height(meshes, self.axis, size * (2 if self.antialias else 1))
                if self.antialias:
                    pixels = pixels.reshape(size, 2, size, 2, 1).mean(axis=(1, 3))
            brush = _create_brush(context, name, pixels, vdm)
        except Exception as exc:
            self.report({"ERROR"}, f"烘焙雕刻笔刷失败：{exc}")
            return {"CANCELLED"}
        finally:
            if context.window:
                context.window.cursor_modal_restore()
        self.report({"INFO"}, f"已创建雕刻笔刷 “{brush.name}” ({size} × {size})，可在雕刻模式中选用")
        return {"FINISHED"}
