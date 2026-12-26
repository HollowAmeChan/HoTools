"""Interactive modal & direct baking of evaluated geometry into sculpt brushes."""

import math
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, StringProperty
from mathutils import Vector
import numpy as np

from Utils.hud import (
    begin_hud,
    draw_hud_backdrop,
    draw_hud_lines,
    end_hud,
    measure_hud_lines,
    viewport_safe_rect,
)
from Utils.viewport_draw import draw_3d_lines, draw_3d_polygons

from .brush_bake import (
    BakeFrame,
    auto_bake_frame,
    axis_basis,
    bake_height_frame,
    bake_vdm_frame,
    bake_vdm_height_frame,
    detect_vdm_rest_plane,
    geometry_bounds,
    project_bounds,
    rotate_basis,
)


_TYPES = {"MESH", "CURVE", "SURFACE", "FONT"}

# Since Blender 4.3 brushes survive undo, but their textures do not. Keep only
# session IDs: Python references to texture datablocks go stale across undo.
_baked_textures = {}
_undone_assets = {}
_ACTIVE_DRAWS = bpy.app.driver_namespace.setdefault("hotools_sculpt_brush_draws", {})

_HOLD_KEYS = {"Z", "X", "Y", "S", "H", "R"}

_NAV_KEYS = {
    "MIDDLEMOUSE",
    "TRACKPADPAN",
    "TRACKPADZOOM",
    "NUMPAD_0",
    "NUMPAD_1",
    "NUMPAD_2",
    "NUMPAD_3",
    "NUMPAD_4",
    "NUMPAD_5",
    "NUMPAD_6",
    "NUMPAD_7",
    "NUMPAD_8",
    "NUMPAD_9",
    "NUMPAD_PERIOD",
    "NUMPAD_PLUS",
    "NUMPAD_MINUS",
    "NUMPAD_SLASH",
}

_MODE_ORDER = ("AREA_PLANE", "VIEW_PLANE", "TILED", "STENCIL", "VDM")

_MODE_ITEMS = (
    ("AREA_PLANE", "区域平面 · 高度图", "沿落笔处曲面法线锚定压印，适合徽章/浮雕/花纹印在曲面上"),
    ("VIEW_PLANE", "视图平面 · 高度图", "沿屏幕视角方向正交压印，适合正对视口快速压印与平面浮雕"),
    ("TILED", "平铺 · 高度图", "整张方图无缝连续涂抹，适合鳞片/编织/砖纹等重复纹样"),
    ("STENCIL", "模板 · 高度图", "视口半透明遮罩右键摆位后涂刷，适合局部精准对位压花"),
    ("VDM", "VDM 矢量位移", "区域平面矢量位移：有平面 UV 记录三向悬垂，无平面 UV 按盒体保留真实等比凹凸"),
)

_MODE_INFO = {
    "AREA_PLANE": (
        "区域平面 · 高度图 (AREA_PLANE)",
        "沿落笔曲面法线锚定压印｜适合：徽章/浮雕/花纹印在曲面上（黄圈为圆笔刷区）",
    ),
    "VIEW_PLANE": (
        "视图平面 · 高度图 (VIEW_PLANE)",
        "沿当前视角方向锚定压印｜适合：正对屏幕快速压印/平面浮雕（黄圈为圆笔刷区）",
    ),
    "TILED": (
        "平铺 · 高度图 (TILED)",
        "整张方图无缝重复涂抹｜适合：鳞片/编织/连续花纹大面积刷涂（绿框为无缝平铺区）",
    ),
    "STENCIL": (
        "模板 · 高度图 (STENCIL)",
        "视口半透明遮罩右键摆位后涂刷｜适合：局部精准对位压花（整张绿框均有效）",
    ),
    "VDM": (
        "VDM 矢量位移 (AREA_PLANE)",
        "记录矢量位移按曲面法线压印｜适合：立体浮雕、耳朵/尖角等悬垂结构（黄圈为圆笔刷区）",
    ),
}

_RESOLUTION_ORDER = ("256", "512", "1024", "2048", "4096")

_RESOLUTION_ITEMS = (
    ("256", "256 × 256", ""),
    ("512", "512 × 512", ""),
    ("1024", "1K (1024 × 1024)", ""),
    ("2048", "2K (2048 × 2048)", ""),
    ("4096", "4K (4096 × 4096)", ""),
)

_AXIS_ORDER = ("Z", "-Z", "-Y", "Y", "X", "-X", "VIEW")

_AXIS_ITEMS = (
    ("Z", "+Z 俯视", "从世界 +Z 向下拍摄"),
    ("-Z", "−Z 仰视", "从世界 −Z 向上拍摄"),
    ("-Y", "−Y 前视", "从世界 −Y 拍摄"),
    ("Y", "+Y 后视", "从世界 +Y 拍摄"),
    ("X", "+X 右视", "从世界 +X 拍摄"),
    ("-X", "−X 左视", "从世界 −X 拍摄"),
    ("VIEW", "当前视角", "以当前三维视图方向正交拍摄"),
)

_AXIS_LABELS = {item[0]: item[1] for item in _AXIS_ITEMS}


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


def cleanup_bake_huds():
    """Remove any leftover 3D/HUD draw handlers on reload or disable."""
    for handle, area in list(_ACTIVE_DRAWS.items()):
        try:
            bpy.types.SpaceView3D.draw_handler_remove(handle, "WINDOW")
        except (ReferenceError, RuntimeError, TypeError, ValueError):
            pass
        _ACTIVE_DRAWS.pop(handle, None)
        try:
            if area is not None:
                area.header_text_set(None)
                area.tag_redraw()
        except (ReferenceError, RuntimeError):
            pass


def clear_brush_history():
    cleanup_bake_huds()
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


def _geometry(obj, depsgraph, with_uv=False):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh(preserve_all_data_layers=with_uv, depsgraph=depsgraph)
    try:
        if mesh is None or not mesh.polygons:
            raise ValueError(f"“{obj.name}”没有可烘焙的面")
        mesh.calc_loop_triangles()
        xyz = _read(mesh.vertices, "co", 3, np.float32)
        faces = _read(mesh.loop_triangles, "vertices", 3, np.int32)
        uv = _plane_uv(mesh) if with_uv else None
        # Loose vertices must not shift the camera or the height range.
        used = np.zeros(len(xyz), dtype=bool)
        used[faces] = True
        if not used.all():
            faces = used.cumsum(dtype=np.int32)[faces] - 1
            xyz = xyz[used]
            if with_uv:
                uv = uv[used]
        matrix = np.asarray(evaluated.matrix_world, dtype=np.float64)
        world_xyz = xyz.astype(np.float64, copy=False) @ matrix[:3, :3].T + matrix[:3, 3]
        if with_uv:
            return world_xyz, faces, uv
        return world_xyz, faces
    finally:
        evaluated.to_mesh_clear()


def _detect_single_vdm_source(objects, depsgraph):
    """Return ``(world_xyz, faces, uv, rest_plane, has_displacement)`` or None."""
    if len(objects) != 1 or objects[0].type != "MESH":
        return None
    try:
        world_xyz, faces, uv = _geometry(objects[0], depsgraph, with_uv=True)
        rest_plane = detect_vdm_rest_plane(world_xyz, uv)
    except ValueError:
        return None
    rest_pos = (
        rest_plane.origin
        + uv[:, 0:1] * rest_plane.u_vec
        + uv[:, 1:2] * rest_plane.v_vec
    )
    max_disp = float(np.max(np.abs(world_xyz - rest_pos))) / max(rest_plane.width * 0.5, 1e-8)
    return world_xyz, faces, uv, rest_plane, max_disp > 1e-5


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
        with context.temp_override(
            scene=scene,
            view_layer=layer,
            active_object=obj,
            object=obj,
            selected_objects=[obj],
            selected_editable_objects=[obj],
        ):
            bpy.ops.object.mode_set(mode="SCULPT")
            try:
                brush.texture_slot.map_mode = "AREA_PLANE"
            finally:
                bpy.ops.object.mode_set(mode="OBJECT")
    finally:
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)


def _set_falloff_preset(brush, preset):
    if hasattr(brush, "curve_distance_falloff_preset"):
        brush.curve_distance_falloff_preset = preset
    else:
        brush.curve_preset = preset


def _preview(brush, pixels):
    """Shade the stamp from the upper left for the sculpt asset shelf."""
    side = 256
    k = max(1, len(pixels) // side)
    small = pixels[: side * k, : side * k].reshape(side, k, side, k, -1).mean(axis=(1, 3))
    height = small[:, :, -1]
    amount = np.linalg.norm(small, axis=2)
    peak = max(float(np.abs(height).max()), 1e-5)
    norm_h = height / peak
    dy, dx = np.gradient(norm_h * (side * 0.25))
    light = (0.7 + 0.45 * dx - 0.55 * dy) / np.sqrt(1.0 + dx * dx + dy * dy)
    shade = 0.2 + 0.6 * light.clip(0.0, 1.0) + 0.2 * (amount / peak).clip(0.0, 1.0)
    rgb = np.where((amount > 1e-5)[:, :, None], shade[:, :, None] * [238, 225, 209], [40, 43, 49])
    preview = brush.preview_ensure()
    rgba = np.full((side, side, 4), 255, np.uint8)
    rgba[:, :, :3] = rgb
    preview.image_size = (side, side)
    preview.image_pixels = rgba.view("<i4").ravel().tolist()
    icon = rgba.reshape(32, 8, 32, 8, 4).mean(axis=(1, 3)).astype(np.uint8)
    preview.icon_size = (32, 32)
    preview.icon_pixels = icon.view("<i4").ravel().tolist()


def _create_brush(context, name, pixels, mode, vdm_sublabel=""):
    scene = bpy.data.scenes.new("HoBrush")
    brush = texture = image = None
    vdm = mode == "VDM"
    try:
        brush = bpy.data.brushes.new(name, mode="SCULPT")
        texture = bpy.data.textures.new(brush.name, type="IMAGE")
        image = bpy.data.images.new(
            brush.name,
            width=len(pixels),
            height=len(pixels),
            alpha=False,
            float_buffer=True,
            is_data=True,
        )
        _pack_image(image, pixels, scene)
        texture.image = image
        texture.extension = "REPEAT" if mode == "TILED" else "CLIP"
        texture.use_alpha = False
        texture.use_clamp = False
        brush.texture = texture
        brush.use_pressure_strength = False

        if vdm:
            _set_area_plane(context, scene, brush)
            brush.stroke_method = "ANCHORED"
            brush.use_color_as_displacement = True
            brush.hardness = 0.9
            brush.strength = 1.0
        elif mode == "AREA_PLANE":
            _set_area_plane(context, scene, brush)
            brush.stroke_method = "ANCHORED"
            brush.strength = 0.3
            _set_falloff_preset(brush, "CONSTANT")
        elif mode == "VIEW_PLANE":
            brush.texture_slot.map_mode = "VIEW_PLANE"
            brush.stroke_method = "ANCHORED"
            brush.strength = 0.3
            _set_falloff_preset(brush, "CONSTANT")
        elif mode == "TILED":
            brush.texture_slot.map_mode = "TILED"
            brush.stroke_method = "SPACE"
            brush.strength = 0.25
            _set_falloff_preset(brush, "SMOOTH")
        elif mode == "STENCIL":
            brush.texture_slot.map_mode = "STENCIL"
            brush.stroke_method = "SPACE"
            brush.strength = 0.3
            _set_falloff_preset(brush, "SMOOTH")

        brush.use_fake_user = True
        if bpy.app.version >= (4, 3, 0):
            brush.asset_mark()
            tag = vdm_sublabel if (vdm and vdm_sublabel) else _MODE_INFO[mode][0]
            brush.asset_data.description = f"HoTools · {tag} · {len(pixels)} px"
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


def _box_polygons_and_edges(corners):
    """Build 6 quad faces and 12 edges from 8 ordered box corners.

    Corner order: bottom [0..3] counter-clockwise, top [4..7] matching above.
    """
    c = corners
    faces = [
        [c[0], c[1], c[2], c[3]],  # bottom
        [c[4], c[5], c[6], c[7]],  # top
        [c[0], c[1], c[5], c[4]],
        [c[1], c[2], c[6], c[5]],
        [c[2], c[3], c[7], c[6]],
        [c[3], c[0], c[4], c[7]],
    ]
    edge_pairs = (
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    )
    edges = []
    for a, b in edge_pairs:
        edges.append(c[a])
        edges.append(c[b])
    return faces, edges


def _aabb_corners(min_xyz, max_xyz):
    x0, y0, z0 = (float(v) for v in min_xyz)
    x1, y1, z1 = (float(v) for v in max_xyz)
    return [
        Vector((x0, y0, z0)),
        Vector((x1, y0, z0)),
        Vector((x1, y1, z0)),
        Vector((x0, y1, z0)),
        Vector((x0, y0, z1)),
        Vector((x1, y0, z1)),
        Vector((x1, y1, z1)),
        Vector((x0, y1, z1)),
    ]


def _frame_corners(origin, right, up, normal, half_size, z_bottom, z_top):
    o = Vector(origin)
    r = Vector(right) * half_size
    u = Vector(up) * half_size
    n = Vector(normal)
    b = o + n * z_bottom
    t = o + n * z_top
    return [
        b - r - u,
        b + r - u,
        b + r + u,
        b - r + u,
        t - r - u,
        t + r - u,
        t + r + u,
        t - r + u,
    ]


def _plane_circle_coords(origin, right, up, radius, segments=72):
    o = Vector(origin)
    r = Vector(right) * radius
    u = Vector(up) * radius
    coords = []
    for idx in range(segments):
        a0 = 2.0 * math.pi * idx / segments
        a1 = 2.0 * math.pi * ((idx + 1) % segments) / segments
        coords.append(o + r * math.cos(a0) + u * math.sin(a0))
        coords.append(o + r * math.cos(a1) + u * math.sin(a1))
    return coords


def _fmt_length(value):
    abs_v = abs(value)
    if abs_v < 1e-4:
        return "0.000 m"
    if abs_v < 0.01:
        return f"{value * 1000.0:+.2f} mm"
    return f"{value:+.3f} m"


def _fmt_size(value):
    if value < 0.01:
        return f"{value * 1000.0:.2f} mm"
    return f"{value:.3f} m"


def _view_basis(context):
    rv3d = getattr(context, "region_data", None)
    if rv3d is None and getattr(context, "space_data", None) is not None:
        rv3d = getattr(context.space_data, "region_3d", None)
    if rv3d is None:
        return axis_basis("Z")
    rot = rv3d.view_rotation.to_matrix()
    right = np.asarray(rot @ Vector((1.0, 0.0, 0.0)), dtype=np.float64)
    up = np.asarray(rot @ Vector((0.0, 1.0, 0.0)), dtype=np.float64)
    normal = np.asarray(rot @ Vector((0.0, 0.0, 1.0)), dtype=np.float64)
    return right, up, normal


class HO_OT_BakeSculptBrush(bpy.types.Operator):
    bl_idname = "ho.bake_sculpt_brush"
    bl_label = "快速烘焙雕刻笔刷"
    bl_description = "交互式设定烘焙平面与高度包围盒，把所选物体烘焙成高精度浮点雕刻笔刷"
    bl_options = {"REGISTER", "UNDO"}

    brush_name: StringProperty(name="笔刷名称", options={"SKIP_SAVE"})
    bake_mode: EnumProperty(
        name="映射模式",
        items=_MODE_ITEMS,
        default="AREA_PLANE",
        options={"SKIP_SAVE"},
    )
    # Kept for script / legacy callers (e.g. bake_type='VDM' or 'HEIGHT').
    bake_type: EnumProperty(
        name="兼容类型",
        items=(
            ("AUTO", "跟随映射模式", ""),
            ("HEIGHT", "高度投影", ""),
            ("VDM", "VDM 矢量位移", ""),
        ),
        default="AUTO",
        options={"SKIP_SAVE", "HIDDEN"},
    )
    resolution: EnumProperty(
        name="分辨率",
        items=_RESOLUTION_ITEMS,
        default="2048",
        options={"SKIP_SAVE"},
    )
    axis: EnumProperty(
        name="拍摄方向",
        items=_AXIS_ITEMS,
        default="Z",
        options={"SKIP_SAVE"},
    )
    antialias: BoolProperty(
        name="抗锯齿",
        description="每个像素采样 2 × 2 次，减轻轮廓锯齿",
        default=True,
        options={"SKIP_SAVE"},
    )
    clip_below: BoolProperty(
        name="底面以下裁切归零",
        description="开启时低于基准平面的部分归零；关闭时保留负值用于下凹阴刻",
        default=True,
        options={"SKIP_SAVE"},
    )
    auto_top: BoolProperty(
        name="自动贴合顶面",
        description="开启时烘焙盒顶面自动贴合模型最高点；关闭时按自定义盒高映射或截顶",
        default=True,
        options={"SKIP_SAVE"},
    )
    use_custom_frame: BoolProperty(default=False, options={"SKIP_SAVE", "HIDDEN"})
    frame_origin: FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0), options={"SKIP_SAVE", "HIDDEN"})
    frame_right: FloatVectorProperty(size=3, default=(1.0, 0.0, 0.0), options={"SKIP_SAVE", "HIDDEN"})
    frame_up: FloatVectorProperty(size=3, default=(0.0, 1.0, 0.0), options={"SKIP_SAVE", "HIDDEN"})
    frame_normal: FloatVectorProperty(size=3, default=(0.0, 0.0, 1.0), options={"SKIP_SAVE", "HIDDEN"})
    frame_half_size: FloatProperty(default=1.0, min=1e-5, options={"SKIP_SAVE", "HIDDEN"})
    frame_box_height: FloatProperty(default=1.0, min=1e-5, options={"SKIP_SAVE", "HIDDEN"})
    plane_roll: FloatProperty(name="平面旋转", default=0.0, subtype="ANGLE", options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and any(o.type in _TYPES for o in context.selected_objects)

    @staticmethod
    def _default_name(context):
        obj = context.active_object
        if not obj or obj not in context.selected_objects or obj.type not in _TYPES:
            obj = next(o for o in context.selected_objects if o.type in _TYPES)
        return "Ho_" + obj.name

    def _effective_mode(self):
        if self.bake_type == "VDM":
            return "VDM"
        if self.bake_type == "HEIGHT" and self.bake_mode == "VDM":
            return "VIEW_PLANE"
        return self.bake_mode

    def _effective_basis(self, context):
        if self.axis == "VIEW":
            return _view_basis(context)
        return axis_basis(self.axis)

    def _vdm_uv_aligned(self):
        if self._vdm_source is None:
            return False
        rest_plane = self._vdm_source[3]
        rest_normal = np.cross(rest_plane.u_vec, rest_plane.v_vec)
        length = float(np.linalg.norm(rest_normal))
        if length <= 1e-12:
            return False
        rest_normal = rest_normal / length
        return abs(float(rest_normal @ self._normal)) > 0.99

    def _active_frame(self):
        right, up, normal = rotate_basis(self._base_right, self._base_up, self._base_normal, self.plane_roll)
        origin = self._origin_world.copy()
        if self.auto_top:
            base_n = float(origin @ normal)
            span = max(self._proj_n_max - base_n, 0.0)
            min_vis = max(self._half_size * 0.04, 1e-4)
            box_h = span if span > self._half_size * 1e-5 else min_vis
        else:
            box_h = max(self._custom_box_height, 1e-5)
        return BakeFrame(
            origin=origin,
            right=right,
            up=up,
            normal=normal,
            half_size=max(self._half_size, 1e-5),
            box_height=float(box_h),
        )

    def _frame_offsets(self, frame):
        delta = frame.origin - self._auto_origin
        return (
            float(delta @ frame.right),
            float(delta @ frame.up),
            float(delta @ frame.normal),
        )

    def _sync_frame_props(self):
        frame = self._active_frame()
        self.use_custom_frame = True
        self.frame_origin = tuple(float(v) for v in frame.origin)
        self.frame_right = tuple(float(v) for v in frame.right)
        self.frame_up = tuple(float(v) for v in frame.up)
        self.frame_normal = tuple(float(v) for v in frame.normal)
        self.frame_half_size = float(frame.half_size)
        self.frame_box_height = float(frame.box_height)

    def _reset_frame_for_axis(self, context, use_rest_plane=False):
        mode = self._effective_mode()
        circular_fit = mode in {"AREA_PLANE", "VIEW_PLANE", "VDM"}
        if use_rest_plane and self._vdm_source is not None:
            rest_plane = self._vdm_source[3]
            frame = auto_bake_frame(
                self._geometries,
                None,
                None,
                None,
                circular_fit=False,
                rest_plane=rest_plane,
                roll=0.0,
            )
            self._base_right = frame.right.copy()
            self._base_up = frame.up.copy()
            self._base_normal = frame.normal.copy()
        else:
            right, up, normal = self._effective_basis(context)
            frame = auto_bake_frame(
                self._geometries,
                right,
                up,
                normal,
                circular_fit=circular_fit,
                margin=0.94 if circular_fit else 0.98,
                roll=0.0,
            )
            self._base_right = right.copy()
            self._base_up = up.copy()
            self._base_normal = normal.copy()

        metrics = project_bounds(self._geometries, self._base_right, self._base_up, self._base_normal)
        self._normal = self._base_normal.copy()
        self._auto_origin = frame.origin.copy()
        self._origin_world = frame.origin.copy()
        self._proj_n_min = metrics["n_min"]
        self._proj_n_max = metrics["n_max"]
        self.plane_roll = 0.0
        self._half_size = float(frame.half_size)
        self._initial_half_size = float(frame.half_size)
        self._custom_box_height = float(frame.box_height)
        self._initial_box_height = float(frame.box_height)
        self.auto_top = True
        self._sync_frame_props()

    def _cycle_enum(self, current, order, step):
        idx = order.index(current) if current in order else 0
        return order[(idx + step) % len(order)]

    def _apply_wheel_adjustment(self, direction, event):
        factor = 0.2 if event.shift else (3.0 if event.ctrl else 1.0)
        ref_size = max(self._initial_half_size * 2.0, self._aabb_diag, 1e-4)
        ref_height = max(self._initial_box_height, ref_size * 0.12)
        right, up, normal = rotate_basis(
            self._base_right, self._base_up, self._base_normal, self.plane_roll
        )

        if "Z" in self._held_keys:
            self._origin_world = self._origin_world + normal * (direction * ref_height * 0.05 * factor)
        if "X" in self._held_keys:
            self._origin_world = self._origin_world + right * (direction * max(self._half_size, 1e-4) * 0.05 * factor)
        if "Y" in self._held_keys:
            self._origin_world = self._origin_world + up * (direction * max(self._half_size, 1e-4) * 0.05 * factor)
        if "S" in self._held_keys:
            ratio = 1.015 if event.shift else (1.18 if event.ctrl else 1.06)
            if direction > 0:
                self._half_size *= ratio
            else:
                self._half_size = max(self._half_size / ratio, 1e-4)
        if "H" in self._held_keys:
            if self.auto_top:
                self._custom_box_height = self._active_frame().box_height
                self.auto_top = False
            step_h = max(ref_height * 0.08, self._custom_box_height * 0.06) * factor
            self._custom_box_height = max(self._custom_box_height + direction * step_h, 1e-4)
        if "R" in self._held_keys:
            deg = 5.0 if event.shift else (45.0 if event.ctrl else 15.0)
            self.plane_roll = (self.plane_roll + math.radians(direction * deg)) % (2.0 * math.pi)
        self._sync_frame_props()

    def _live_warning(self, frame):
        base_n = float(frame.origin @ frame.normal)
        eps = frame.half_size * 1e-6
        if self.clip_below and self._proj_n_max < base_n - eps:
            return "提示: 基准平面高于全部模型，请用 Z+滚轮 降低或按 C 保留阴刻"
        if self._effective_mode() == "VDM" and not self._vdm_uv_aligned():
            if self.clip_below and abs(self._proj_n_max - base_n) <= eps and abs(self._proj_n_min - base_n) <= eps:
                return "提示: 模型平贴在基准面上，请用 Z+滚轮 略微降下基准面以产生厚度"
        return ""

    def _update_header(self):
        area = getattr(self, "area", None)
        if area is None:
            return
        mode = self._effective_mode()
        mode_name = _MODE_INFO[mode][0].split(" (")[0]
        area.header_text_set(
            f"烘焙雕刻笔刷 | {mode_name} | {_AXIS_LABELS[self.axis]} | {self.resolution}px"
            " | 按住 Z/X/Y/S/H/R + 滚轮调节 · F 模式 · D 方向 · Q 分辨率 · C 裁切 · Enter 烘焙 · Esc 取消"
        )

    def _tag_redraw(self, context=None):
        area = getattr(self, "area", None)
        if area is None and context is not None:
            area = context.area
        if area is not None:
            try:
                area.tag_redraw()
            except (ReferenceError, RuntimeError):
                pass

    def _draw_context(self):
        context = bpy.context
        if context.area != self.area or context.region != self.region:
            return None
        return context

    def _draw_view3d(self):
        context = self._draw_context()
        if context is None:
            return
        region_size = (context.region.width, context.region.height)
        frame = self._active_frame()
        mode = self._effective_mode()
        held = self._held_keys

        # 1. Object world-space AABB (soft translucent warm amber).
        aabb_faces, aabb_edges = _box_polygons_and_edges(_aabb_corners(self._aabb_min, self._aabb_max))
        draw_3d_polygons(
            aabb_faces,
            fill_color=(1.0, 0.68, 0.25, 0.045),
            depth_test="LESS_EQUAL",
            depth_mask=False,
            region_size=region_size,
        )
        draw_3d_lines(
            aabb_edges,
            color=(1.0, 0.74, 0.30, 0.45),
            width=1.2,
            depth_test="LESS_EQUAL",
            pairs=True,
            region_size=region_size,
        )

        # 2. Optional negative-height extent below zero plane (soft translucent rose).
        base_n = float(frame.origin @ frame.normal)
        below_depth = base_n - self._proj_n_min
        if not self.clip_below and below_depth > frame.half_size * 1e-4:
            neg_corners = _frame_corners(
                frame.origin, frame.right, frame.up, frame.normal,
                frame.half_size, -below_depth, 0.0,
            )
            neg_faces, neg_edges = _box_polygons_and_edges(neg_corners)
            draw_3d_polygons(
                [neg_faces[0]] + neg_faces[2:],
                fill_color=(0.90, 0.42, 0.70, 0.04),
                depth_test="LESS_EQUAL",
                depth_mask=False,
                region_size=region_size,
            )
            draw_3d_lines(
                neg_edges,
                color=(0.92, 0.48, 0.74, 0.42),
                width=1.2,
                depth_test="LESS_EQUAL",
                pairs=True,
                region_size=region_size,
            )

        # 3. Bake bounding box: side walls + ceiling (soft translucent sky blue).
        box_corners = _frame_corners(
            frame.origin, frame.right, frame.up, frame.normal,
            frame.half_size, 0.0, frame.box_height,
        )
        box_faces, _ = _box_polygons_and_edges(box_corners)
        top_active = "H" in held
        side_fill = (0.28, 0.74, 1.0, 0.055)
        top_fill = (0.38, 0.86, 1.0, 0.16) if top_active else (0.28, 0.74, 1.0, 0.075)
        draw_3d_polygons(
            box_faces[2:],
            fill_color=side_fill,
            depth_test="LESS_EQUAL",
            depth_mask=False,
            region_size=region_size,
        )
        draw_3d_polygons(
            [box_faces[1]],
            fill_color=top_fill,
            depth_test="LESS_EQUAL",
            depth_mask=False,
            region_size=region_size,
        )
        vertical_edges = [
            box_corners[0], box_corners[4],
            box_corners[1], box_corners[5],
            box_corners[2], box_corners[6],
            box_corners[3], box_corners[7],
        ]
        top_edges = [
            box_corners[4], box_corners[5],
            box_corners[5], box_corners[6],
            box_corners[6], box_corners[7],
            box_corners[7], box_corners[4],
        ]
        draw_3d_lines(
            vertical_edges,
            color=(0.36, 0.82, 1.0, 0.55),
            width=1.4,
            depth_test="LESS_EQUAL",
            pairs=True,
            region_size=region_size,
        )
        draw_3d_lines(
            top_edges,
            color=(0.56, 0.94, 1.0, 0.95) if top_active else (0.38, 0.84, 1.0, 0.65),
            width=2.5 if top_active else 1.6,
            depth_test="LESS_EQUAL",
            pairs=True,
            region_size=region_size,
        )

        # 4. Bake zero-height reference plane (soft translucent mint green with depth cut).
        z_active = "Z" in held
        frame_active = bool(held & {"S", "X", "Y", "R"})
        plane_fill = (0.22, 0.96, 0.62, 0.22) if z_active else (0.18, 0.88, 0.56, 0.13)
        draw_3d_polygons(
            [box_faces[0]],
            fill_color=plane_fill,
            depth_test="LESS_EQUAL",
            depth_mask=False,
            region_size=region_size,
        )
        plane_edges = [
            box_corners[0], box_corners[1],
            box_corners[1], box_corners[2],
            box_corners[2], box_corners[3],
            box_corners[3], box_corners[0],
        ]
        # Faint x-ray pass + bright depth-tested pass so frame stays legible through mesh.
        draw_3d_lines(
            plane_edges,
            color=(0.28, 0.96, 0.64, 0.25),
            width=1.4,
            depth_test="NONE",
            pairs=True,
            region_size=region_size,
        )
        draw_3d_lines(
            plane_edges,
            color=(0.48, 1.0, 0.74, 1.0) if frame_active else (0.28, 0.96, 0.64, 0.90),
            width=3.0 if frame_active else 2.2,
            depth_test="LESS_EQUAL",
            pairs=True,
            region_size=region_size,
        )

        # 5. Inscribed circular brush footprint + center crosshair + +V & +N indicators.
        circle_coords = _plane_circle_coords(frame.origin, frame.right, frame.up, frame.half_size)
        circular_mode = mode in {"AREA_PLANE", "VIEW_PLANE", "VDM"}
        if circular_mode:
            s_active = "S" in held
            draw_3d_lines(
                circle_coords,
                color=(1.0, 0.95, 0.52, 0.26),
                width=1.3,
                depth_test="NONE",
                pairs=True,
                region_size=region_size,
            )
            draw_3d_lines(
                circle_coords,
                color=(1.0, 0.96, 0.58, 0.95) if s_active else (1.0, 0.94, 0.52, 0.82),
                width=2.8 if s_active else 1.8,
                depth_test="LESS_EQUAL",
                pairs=True,
                region_size=region_size,
            )
        else:
            # Square modes (TILED / STENCIL): faint inner grid hints for full-square mapping.
            o = Vector(frame.origin)
            r = Vector(frame.right) * frame.half_size
            u = Vector(frame.up) * frame.half_size
            grid_lines = [o - r, o + r, o - u, o + u]
            draw_3d_lines(
                grid_lines,
                color=(0.35, 0.98, 0.72, 0.30),
                width=1.1,
                depth_test="LESS_EQUAL",
                pairs=True,
                region_size=region_size,
            )

        o = Vector(frame.origin)
        r_vec = Vector(frame.right)
        u_vec = Vector(frame.up)
        n_vec = Vector(frame.normal)
        cross_x = frame.half_size * (0.35 if "X" in held else 0.10)
        cross_y = frame.half_size * (0.35 if "Y" in held else 0.10)
        draw_3d_lines(
            [o - r_vec * cross_x, o + r_vec * cross_x],
            color=(1.0, 0.42, 0.38, 0.95 if "X" in held else 0.78),
            width=2.6 if "X" in held else 1.6,
            depth_test="NONE",
            pairs=True,
            region_size=region_size,
        )
        draw_3d_lines(
            [o - u_vec * cross_y, o + u_vec * cross_y],
            color=(0.45, 1.0, 0.45, 0.95 if "Y" in held else 0.78),
            width=2.6 if "Y" in held else 1.6,
            depth_test="NONE",
            pairs=True,
            region_size=region_size,
        )

        # +V (image top) chevron outside the top edge of the bake square.
        top_mid = o + u_vec * frame.half_size
        tip = top_mid + u_vec * (frame.half_size * 0.14)
        wing_l = top_mid + u_vec * (frame.half_size * 0.03) - r_vec * (frame.half_size * 0.08)
        wing_r = top_mid + u_vec * (frame.half_size * 0.03) + r_vec * (frame.half_size * 0.08)
        draw_3d_lines(
            [wing_l, tip, wing_r, tip],
            color=(1.0, 0.88, 0.28, 0.95),
            width=2.4 if "R" in held else 2.0,
            depth_test="NONE",
            pairs=True,
            region_size=region_size,
        )

        # +Normal height arrow from center upward.
        arrow_len = max(frame.box_height * 0.55, frame.half_size * 0.22)
        n_tip = o + n_vec * arrow_len
        head_base = o + n_vec * (arrow_len * 0.78)
        head_w = arrow_len * 0.10
        draw_3d_lines(
            [o, n_tip, head_base - r_vec * head_w, n_tip, head_base + r_vec * head_w, n_tip],
            color=(0.45, 0.90, 1.0, 0.92 if z_active else 0.75),
            width=2.2 if z_active else 1.6,
            depth_test="NONE",
            pairs=True,
            region_size=region_size,
        )

    def _mode_hud_text(self):
        mode = self._effective_mode()
        if mode != "VDM":
            return _MODE_INFO[mode]
        if self._vdm_uv_aligned():
            return (
                "VDM 矢量位移 · 三向悬垂（已识别平面 UV）",
                "记录 XYZ 悬垂位移按曲面法线压印｜适合：耳朵/尖角/立体雕刻平面（黄圈为圆笔刷区）",
            )
        return (
            "VDM 矢量位移 · 法向等比（无对齐平面 UV）",
            "按盒体保留真实高宽比与正负凹凸，无侧面悬垂｜适合：等厚硬表面徽章（黄圈为圆笔刷区）",
        )

    def _draw_hud(self):
        context = self._draw_context()
        if context is None:
            return
        frame = self._active_frame()
        held = self._held_keys
        mode_title, mode_usage = self._mode_hud_text()
        warning = self._live_warning(frame)

        cyan = (0.48, 0.88, 1.0, 1.0)
        mint = (0.42, 0.98, 0.68, 1.0)
        gold = (1.0, 0.88, 0.35, 1.0)
        soft = (0.82, 0.87, 0.93, 1.0)
        dim = (0.68, 0.74, 0.82, 1.0)
        warn_col = (1.0, 0.56, 0.30, 1.0)
        white = (1.0, 1.0, 1.0, 1.0)

        roll_deg = math.degrees(self.plane_roll)
        if roll_deg > 180.0:
            roll_deg -= 360.0

        clip_text = "裁切归零 (平面以下归 0)" if self.clip_below else "保留阴刻 (平面以下为负值)"
        top_text = "自动贴合顶面" if self.auto_top else "手动盒高"
        aa_text = "2×2 开" if self.antialias else "关"
        name = self.brush_name.strip() or self._default_name(context)

        off_x, off_y, off_z = self._frame_offsets(frame)

        lines = [
            ("烘焙雕刻笔刷  ", f"{name}  ·  已选 {self._object_count} 个物体", white),
            ("F 映射模式:  ", mode_title, cyan),
            ("   适用/用法:  ", mode_usage, soft),
            ("D 方向 / V 视角:  ", f"{_AXIS_LABELS[self.axis]}    Q 分辨率: {self.resolution}px    A 抗锯齿: {aa_text}", white),
            ("C 底面处理:  ", f"{clip_text}    T 顶面: {top_text}", white),
            ("Z + 滚轮:  ", f"底面高度 {_fmt_length(off_z)}  (相对初始底面)", mint if "Z" in held else white),
            ("X / Y + 滚轮:  ", f"平面偏移 X {_fmt_length(off_x)}   Y {_fmt_length(off_y)}", mint if (held & {"X", "Y"}) else white),
            ("S + 滚轮:  ", f"烘焙范围 {_fmt_size(frame.half_size * 2.0)} × {_fmt_size(frame.half_size * 2.0)}", gold if "S" in held else white),
            ("H + 滚轮:  ", f"盒体高度 {_fmt_size(frame.box_height)} ({'自动' if self.auto_top else '手动'})", cyan if "H" in held else white),
            ("R + 滚轮:  ", f"平面旋转 {roll_deg:+.0f}°", gold if "R" in held else white),
            ("颜色图例:  ", "浅绿=基准面(0) · 浅蓝=烘焙盒 · 浅橙=物体AABB · 黄圈=圆笔刷有效区", dim),
            ("操作提示:  ", "中键/滚轮自由调机位 · Shift 精调 · Ctrl 粗调 · Backspace 重置", dim),
            ("确认执行:  ", "Enter 立即烘焙    Esc / 右键 取消", gold),
        ]
        if warning:
            lines.insert(5, ("注意:  ", warning, warn_col))

        ui_scale = context.preferences.system.ui_scale
        font_size = max(11, min(16, round(12 * ui_scale)))
        line_height = round(font_size * 1.42)
        pad_x = round(12 * ui_scale)
        pad_y = round(9 * ui_scale)

        font_id = begin_hud(size=font_size, shadow=True, shadow_alpha=0.55)
        try:
            text_width = measure_hud_lines(font_id, lines)
            panel_w = text_width + pad_x * 2
            panel_h = len(lines) * line_height + pad_y * 2 - round(font_size * 0.35)
            left, bottom, right, top = viewport_safe_rect(self.area, self.region)
            margin = round(12 * ui_scale)
            x = max(left + margin, min(left + margin, right - panel_w - margin))
            y = max(bottom + margin, min(bottom + margin, top - panel_h - margin))
        finally:
            end_hud(font_id, shadow=True)

        draw_hud_backdrop(
            x, y, panel_w, panel_h,
            color=(0.02, 0.025, 0.038, 0.74),
            radius=round(7 * ui_scale),
        )

        font_id = begin_hud(size=font_size, shadow=True, shadow_alpha=0.65)
        try:
            top_baseline = y + panel_h - pad_y - font_size
            draw_hud_lines(
                font_id,
                x + pad_x,
                top_baseline,
                lines,
                line_height=line_height,
                direction=-1,
                key_color=(1.0, 0.84, 0.24, 1.0),
            )
        finally:
            end_hud(font_id, shadow=True)

    def _finish_modal(self, context=None):
        for attr in ("_draw_3d", "_draw_hud_handle"):
            handle = getattr(self, attr, None)
            if handle is not None:
                try:
                    bpy.types.SpaceView3D.draw_handler_remove(handle, "WINDOW")
                except (ReferenceError, RuntimeError, TypeError, ValueError):
                    pass
                _ACTIVE_DRAWS.pop(handle, None)
                setattr(self, attr, None)
        area = getattr(self, "area", None)
        if area is not None:
            try:
                area.header_text_set(None)
                area.tag_redraw()
            except (ReferenceError, RuntimeError):
                pass
        elif context is not None and context.area is not None:
            context.area.header_text_set(None)
            context.area.tag_redraw()

    def cancel(self, context):
        self._finish_modal(context)

    def invoke(self, context, event):
        if not self.poll(context):
            return {"CANCELLED"}
        if not self.brush_name:
            self.brush_name = self._default_name(context)

        # Fall back cleanly when invoked outside a 3D viewport (e.g. headless/UI panel).
        if context.area is None or context.area.type != "VIEW_3D" or context.region is None:
            return context.window_manager.invoke_props_dialog(self, width=380, confirm_text="烘焙")

        objects = [obj for obj in context.selected_objects if obj.type in _TYPES]
        depsgraph = context.evaluated_depsgraph_get()
        try:
            self._geometries = [_geometry(obj, depsgraph, with_uv=False) for obj in objects]
            self._aabb_min, self._aabb_max = geometry_bounds(self._geometries)
        except Exception as exc:
            self.report({"ERROR"}, f"无法准备烘焙预览：{exc}")
            return {"CANCELLED"}

        self._aabb_diag = float(np.linalg.norm(self._aabb_max - self._aabb_min))
        self._object_count = len(objects)
        self._vdm_source = _detect_single_vdm_source(objects, depsgraph)
        self._held_keys = set()
        self._user_set_clip = False
        self.area = context.area
        self.region = context.region

        # Auto-select the most suitable initial state so Enter bakes immediately.
        use_rest_plane = False
        if self._vdm_source is not None and self._vdm_source[4]:
            self.bake_mode = "VDM"
            self.clip_below = False
            use_rest_plane = True
        else:
            self.bake_mode = "AREA_PLANE"
            self.clip_below = True

        try:
            self._reset_frame_for_axis(context, use_rest_plane=use_rest_plane)
        except Exception as exc:
            self.report({"ERROR"}, f"无法初始化烘焙平面：{exc}")
            return {"CANCELLED"}

        cleanup_bake_huds()
        try:
            self._draw_3d = bpy.types.SpaceView3D.draw_handler_add(
                self._draw_view3d, (), "WINDOW", "POST_VIEW"
            )
            _ACTIVE_DRAWS[self._draw_3d] = self.area
            self._draw_hud_handle = bpy.types.SpaceView3D.draw_handler_add(
                self._draw_hud, (), "WINDOW", "POST_PIXEL"
            )
            _ACTIVE_DRAWS[self._draw_hud_handle] = self.area
            self._update_header()
            context.window_manager.modal_handler_add(self)
        except Exception:
            self._finish_modal(context)
            raise
        self._tag_redraw(context)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if context.area != self.area or self.area is None or self.area.type != "VIEW_3D":
            self._finish_modal(context)
            return {"CANCELLED"}

        etype = event.type
        evalue = event.value

        # Always keep normal viewport navigation untouched.
        if etype in _NAV_KEYS or etype.startswith("NDOF"):
            if etype == "MIDDLEMOUSE" and evalue == "PRESS":
                self._held_keys.clear()
            return {"PASS_THROUGH"}
        if event.alt and etype in {"LEFTMOUSE", "RIGHTMOUSE"}:
            return {"PASS_THROUGH"}

        # Track held adjustment keys for Key + Scroll interaction.
        if etype in _HOLD_KEYS:
            if evalue == "PRESS":
                self._held_keys.add(etype)
                self._tag_redraw(context)
            elif evalue == "RELEASE":
                self._held_keys.discard(etype)
                self._tag_redraw(context)
            return {"RUNNING_MODAL"}

        # Mouse wheel: adjust parameter when an adjustment key is held; otherwise zoom view.
        if etype in {"WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
            if not self._held_keys:
                return {"PASS_THROUGH"}
            direction = 1 if etype == "WHEELUPMOUSE" else -1
            self._apply_wheel_adjustment(direction, event)
            self._update_header()
            self._tag_redraw(context)
            return {"RUNNING_MODAL"}

        # Confirm bake with Enter.
        if etype in {"RET", "NUMPAD_ENTER"} and evalue == "PRESS":
            self._sync_frame_props()
            self._finish_modal(context)
            return self.execute(context)

        # Cancel modal with Esc or Right-click.
        if etype in {"ESC", "RIGHTMOUSE"} and evalue == "PRESS":
            self._finish_modal(context)
            return {"CANCELLED"}

        # Single-press option toggles.
        if evalue == "PRESS":
            step = -1 if event.shift else 1
            if etype == "F":
                self.bake_mode = self._cycle_enum(self.bake_mode, _MODE_ORDER, step)
                self.bake_type = "AUTO"
                if not self._user_set_clip:
                    if self.bake_mode == "VDM" and self._vdm_source is not None and self._vdm_uv_aligned():
                        self.clip_below = False
                    else:
                        self.clip_below = True
                self._update_header()
                self._tag_redraw(context)
                return {"RUNNING_MODAL"}
            if etype == "D":
                self.axis = self._cycle_enum(self.axis, _AXIS_ORDER, step)
                try:
                    self._reset_frame_for_axis(context, use_rest_plane=False)
                except ValueError as exc:
                    self.report({"WARNING"}, str(exc))
                self._update_header()
                self._tag_redraw(context)
                return {"RUNNING_MODAL"}
            if etype == "V":
                self.axis = "VIEW"
                try:
                    self._reset_frame_for_axis(context, use_rest_plane=False)
                except ValueError as exc:
                    self.report({"WARNING"}, str(exc))
                self._update_header()
                self._tag_redraw(context)
                return {"RUNNING_MODAL"}
            if etype == "Q":
                self.resolution = self._cycle_enum(self.resolution, _RESOLUTION_ORDER, step)
                self._update_header()
                self._tag_redraw(context)
                return {"RUNNING_MODAL"}
            if etype == "C":
                self.clip_below = not self.clip_below
                self._user_set_clip = True
                self._update_header()
                self._tag_redraw(context)
                return {"RUNNING_MODAL"}
            if etype == "T":
                if self.auto_top:
                    self._custom_box_height = self._active_frame().box_height
                    self.auto_top = False
                else:
                    self.auto_top = True
                self._sync_frame_props()
                self._update_header()
                self._tag_redraw(context)
                return {"RUNNING_MODAL"}
            if etype == "A":
                self.antialias = not self.antialias
                self._update_header()
                self._tag_redraw(context)
                return {"RUNNING_MODAL"}
            if etype == "BACK_SPACE":
                use_rest = self._effective_mode() == "VDM" and self._vdm_source is not None
                self._reset_frame_for_axis(context, use_rest_plane=use_rest)
                self._update_header()
                self._tag_redraw(context)
                return {"RUNNING_MODAL"}

        return {"RUNNING_MODAL"}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.prop(self, "brush_name")
        layout.prop(self, "bake_mode")
        layout.prop(self, "resolution")
        if self.use_custom_frame:
            layout.prop(self, "frame_half_size", text="烘焙半宽")
            if not self.auto_top:
                layout.prop(self, "frame_box_height", text="盒体高度")
        else:
            layout.prop(self, "axis")
        layout.prop(self, "clip_below")
        layout.prop(self, "auto_top")
        layout.prop(self, "antialias")
        mode = self._effective_mode()
        layout.label(text=_MODE_INFO[mode][1], icon="INFO")

    def _resolve_execute_frame(self, context, geometries, vdm_source, mode):
        if self.use_custom_frame:
            return BakeFrame(
                origin=np.asarray(self.frame_origin, dtype=np.float64),
                right=np.asarray(self.frame_right, dtype=np.float64),
                up=np.asarray(self.frame_up, dtype=np.float64),
                normal=np.asarray(self.frame_normal, dtype=np.float64),
                half_size=float(self.frame_half_size),
                box_height=float(self.frame_box_height),
            )
        if mode == "VDM" and vdm_source is not None:
            return auto_bake_frame(
                geometries,
                None,
                None,
                None,
                circular_fit=False,
                rest_plane=vdm_source[3],
                roll=self.plane_roll,
            )
        right, up, normal = self._effective_basis(context)
        circular_fit = mode in {"AREA_PLANE", "VIEW_PLANE", "VDM"}
        return auto_bake_frame(
            geometries,
            right,
            up,
            normal,
            circular_fit=circular_fit,
            margin=0.96 if circular_fit else 0.98,
            roll=self.plane_roll,
        )

    def execute(self, context):
        objects = [obj for obj in context.selected_objects if obj.type in _TYPES]
        if not objects:
            self.report({"ERROR"}, "请在物体模式下选择可烘焙的物体")
            return {"CANCELLED"}

        mode = self._effective_mode()
        size = int(self.resolution)
        name = self.brush_name.strip() or self._default_name(context)
        depsgraph = context.evaluated_depsgraph_get()
        if context.window:
            context.window.cursor_modal_set("WAIT")
        try:
            geometries = [_geometry(o, depsgraph, with_uv=False) for o in objects]
            vdm_source = _detect_single_vdm_source(objects, depsgraph)
            frame = self._resolve_execute_frame(context, geometries, vdm_source, mode)
            sample_size = size * (2 if self.antialias else 1)
            vdm_sublabel = ""

            if mode == "VDM":
                use_uv_vdm = False
                if vdm_source is not None:
                    rest_plane = vdm_source[3]
                    rest_normal = np.cross(rest_plane.u_vec, rest_plane.v_vec)
                    rest_normal = rest_normal / max(float(np.linalg.norm(rest_normal)), 1e-12)
                    use_uv_vdm = abs(float(rest_normal @ frame.normal)) > 0.99
                if use_uv_vdm:
                    world_xyz, faces, uv, rest_plane, _ = vdm_source
                    # Keep clip_below default off for legacy direct VDM calls without custom frame.
                    clip_vdm = self.clip_below if self.use_custom_frame else False
                    pixels = bake_vdm_frame(
                        world_xyz,
                        faces,
                        uv,
                        frame,
                        sample_size,
                        rest_plane=rest_plane,
                        clip_below=clip_vdm,
                        clamp_top=not self.auto_top,
                    )
                    vdm_sublabel = "VDM 三向悬垂"
                else:
                    pixels = bake_vdm_height_frame(
                        geometries,
                        frame,
                        sample_size,
                        clip_below=self.clip_below,
                        clamp_top=not self.auto_top,
                    )
                    vdm_sublabel = "VDM 法向等比"
                if self.antialias:
                    pixels = pixels.reshape(size, 2, size, 2, 3).mean(axis=(1, 3))
            else:
                pixels = bake_height_frame(
                    geometries,
                    frame,
                    sample_size,
                    clip_below=self.clip_below,
                    auto_height=self.auto_top,
                )
                if self.antialias:
                    pixels = pixels.reshape(size, 2, size, 2, 1).mean(axis=(1, 3))

            brush = _create_brush(context, name, pixels, mode, vdm_sublabel=vdm_sublabel)
        except Exception as exc:
            self.report({"ERROR"}, f"烘焙雕刻笔刷失败：{exc}")
            return {"CANCELLED"}
        finally:
            if context.window:
                context.window.cursor_modal_restore()

        mode_tag = vdm_sublabel or _MODE_INFO[mode][0].split(" (")[0]
        self.report({"INFO"}, f"已创建雕刻笔刷 “{brush.name}” ({mode_tag} · {size} × {size})，可在雕刻模式中选用")
        return {"FINISHED"}
