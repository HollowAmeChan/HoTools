"""Visible pose controls on the active armature. One undoable modal translation."""
import math

import bpy
from bpy.app.handlers import persistent
from bpy_extras import view3d_utils as view
from mathutils import Vector

from Utils import pose_falloff as movement
from Utils.hud import draw_mouse_hud
from Utils.viewport_draw import draw_circle
from Utils.pose_falloff import Movement, _CURVE, _NAMES


_HOTKEYS = []
_enabled = False
_LIVE = None
_LAST = {}


def _plots(points):
    """Two small GPU batches. Highlight the actual influenced points."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    if not points:
        return
    shader = gpu.shader.from_builtin('SMOOTH_COLOR')
    pos = [(co.x, co.y, 0.) for co, w in points]
    colors = [(1., .18 + w*.67, .05, .42 + w*.54) for co, w in points]
    prev = gpu.state.blend_get()
    try:
        gpu.state.blend_set('ALPHA')
        shader.bind()
        for size, cols in ((8., [(0., 0., 0., .56)] * len(pos)), (5., colors)):
            gpu.state.point_size_set(size)
            batch_for_shader(shader, 'POINTS', {'pos': pos, 'color': cols}).draw(shader)
    finally:
        gpu.state.point_size_set(1.)
        gpu.state.blend_set(prev)


def _viewport(op):
    # Overlays can cover a large part of the WINDOW region at high DPI.
    r = op.region
    left, bottom, right, top = 0, 0, r.width, r.height
    for item in op.area.regions:
        if item.width <= 1 or item.height <= 1:
            continue
        if item.type == 'UI':
            right = min(right, item.x-r.x)
        elif item.type == 'TOOLS':
            left = max(left, item.x+item.width-r.x)
        elif item.type in {'HEADER', 'TOOL_HEADER', 'ASSET_SHELF', 'ASSET_SHELF_HEADER'}:
            if item.y + item.height/2 > r.y + r.height/2:
                top = min(top, item.y-r.y)
            else:
                bottom = max(bottom, item.y+item.height-r.y)
    return left, bottom, right, top


def _backdrop(x, y, width, height):
    import gpu
    from gpu_extras.batch import batch_for_shader
    corners = [(x+6, y+6), (x+width-6, y+6), (x+width-6, y+height-6), (x+6, y+height-6)]
    verts = []
    for i, (a, b) in enumerate(corners):
        for j in range(5):
            theta = math.pi * (i*.5 + j*.125 + 1.)
            verts.append((a + 6*math.cos(theta), b + 6*math.sin(theta), 0.))
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    prev = gpu.state.blend_get()
    try:
        gpu.state.blend_set('ALPHA')
        shader.bind()
        shader.uniform_float("color", (.015, .02, .031, .88))
        batch_for_shader(shader, 'TRIS', {'pos': verts},
                         indices=[(0, i, i+1) for i in range(1, len(verts)-1)]).draw(shader)
    finally:
        gpu.state.blend_set(prev)


def _ring(op):
    """Project the world-space radius at the depth of the active pose head."""
    rig = op.flow.rig
    origin = rig.matrix_world @ op.flow.bones[op.flow.active].head
    center = view.location_3d_to_region_2d(op.region, op.rv, origin)
    right = op.rv.view_rotation @ Vector((op.radius / op.flow.units, 0., 0.))
    edge = view.location_3d_to_region_2d(op.region, op.rv, origin + right)
    if center is None or edge is None:
        return None
    px = (edge-center).length
    return (center, px) if math.isfinite(px) and px > 0. else None


def _draw_radius(center, px):
    import gpu
    depth, blend = gpu.state.depth_test_get(), gpu.state.blend_get()
    try:
        # Contrast on both a pale mesh and a dark background.
        segments = min(256, max(64, int(math.sqrt(px)*9)))
        draw_circle(center, px, color=(.01, .012, .02), alpha=.75, width=3., segments=segments)
        draw_circle(center, px, color=(1., 1., 1.), alpha=.92, width=1.3, segments=segments)
    finally:
        gpu.state.depth_test_set(depth)
        gpu.state.blend_set(blend)


def _draw(op):
    ctx = bpy.context
    if _LIVE != op or ctx.area != op.area or ctx.region != op.region:
        return
    flow = op.flow
    points = []
    world = flow.rig.matrix_world
    for n, (w, _) in flow.weights.items():
        co = view.location_3d_to_region_2d(op.region, op.rv, world @ flow.bones[n].head)
        if co is not None:
            points.append((co, w))
    ring = _ring(op)
    if ring is not None:
        _draw_radius(*ring)
    _plots(points)
    mode = flow.label
    if flow.mirror:
        mode += ' · 镜像'
    if op.axis:
        mode += ' · ' + op.axis
    distance = ('%.3g m' % (op.radius/1000.) if op.radius >= 1000. else '%.3g mm' % op.radius)
    lines = [('滚轮  ', distance),
             ('F  ', _NAMES[op.curve] + '  ·  %d 点' % len(flow.weights)),
             ('C  ', mode)]
    if op.waiting:
        lines = [('移入视图  ', '开始移动')]
    left, bottom, right, top = _viewport(op)
    import blf
    size = max(12, min(20, round(12 * ctx.preferences.system.ui_scale)))
    blf.size(0, size)
    line = size + 6
    width = 22 + max(blf.dimensions(0, k + v)[0] for k, v in lines)
    height = 14 + line * len(lines)
    x = max(left + 4, min(op.mouse.x + 22, right-width-6))
    # Keep the text clear of the points and the near side of the ring.
    y = op.mouse.y - height - 58
    occupied = [co.y for co, _ in points if x-10 < co.x < x+width+10]
    if ring is not None:
        center, radius = ring
        if radius < (top-bottom)*.35 and x-radius-8 < center.x < x+width+radius+8:
            occupied.extend((center.y-radius, center.y+radius))
    if occupied:
        y = min(y, min(occupied)-height-32)
    if y < bottom+6:
        y = max(op.mouse.y+52, max(occupied, default=0)+26)
    y = max(bottom+6, min(y, top-height-6))
    _backdrop(x, y, width, height)
    draw_mouse_hud((x+11, y+height-line+1), lines, offset=0, size=size,
                   direction=-1, shadow=False, line_height=line)


class HO_OT_PoseFalloffMove(bpy.types.Operator):
    bl_idname = 'ho.pose_falloff_move'
    bl_label = "衰减移动"
    bl_description = ("仅移动活动骨架的可见、可平移骨骼，连接骨跟随父级"
                      "\n下滚放大范围，上滚缩小，F 换曲线，C 切换空间 / 骨链距离"
                      "\nX / Y / Z 限轴，Shift 慢移，左键确认，右键或 Esc 还原")
    bl_options = {'UNDO', 'BLOCKING'}

    from_keymap: bpy.props.BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        h = context.active_object
        return (h is not None and h.type == 'ARMATURE' and context.mode == 'POSE' and h.is_editable
                and context.area is not None and context.area.type == 'VIEW_3D')

    def invoke(self, context, event):
        global _LIVE
        # Only the Pose keymap has this property. Menu / F3 invocation is
        # one-shot even with the session switch off.
        if self.from_keymap and not context.window_manager.ho_pose_falloff_enabled:
            return {'PASS_THROUGH'}
        if _LIVE is not None:
            return {'CANCELLED'}
        self.handle = None
        self.area = context.area
        self.window = context.window
        self.workspace = context.workspace
        self.waiting = context.region.type != 'WINDOW'
        self.region = (next((r for r in self.area.regions if r.type == 'WINDOW'), None)
                       if self.waiting else context.region)
        if self.region is None:
            return {'CANCELLED'}
        try:
            with context.temp_override(region=self.region):
                self.rv = context.region_data
            if not self.rv:
                raise ValueError("请在三维视图中使用")
            h = context.active_object
            if h.data.pose_position != 'POSE' or not h.visible_get() or h.hide_select:
                raise ValueError("请显示活动骨架并使用姿态位置")
            if context.screen.is_animation_playing:
                raise ValueError("请先暂停播放")
            self.flow = Movement(h, units=context.scene.unit_settings.scale_length * 1000.)
            self.preset = (h.session_uid, self.flow.label)
            self.radius, self.curve = _LAST.get(self.preset, (self.flow.default_radius, 'SMOOTH'))
            self.anchor = h.matrix_world @ self.flow.bones[self.flow.active].head
            self.inverse = h.matrix_world.to_3x3().inverted()
            self.mouse = self._mouse(event)
            self.drag = Vector((0., 0.))
            self.axis = ''
            self.flow.influence(self.radius/self.flow.units, self.curve)
            _LIVE = self
            movement._moving = h
            self.handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (self,), 'WINDOW', 'POST_PIXEL')
            self.workspace.status_text_set(
                "左键 确认    Esc 取消    滚轮 范围    F 曲线    C 距离    X / Y / Z 限轴    Shift 慢移")
            context.window_manager.modal_handler_add(self)
            self.area.tag_redraw()
            return {'RUNNING_MODAL'}
        except Exception as exc:
            if _LIVE == self:
                self._end(False)
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}

    def _mouse(self, event):
        return Vector((event.mouse_x-self.region.x, event.mouse_y-self.region.y))

    def _inside(self, pos):
        left, bottom, right, top = _viewport(self)
        return left <= pos.x < right and bottom <= pos.y < top

    def _move(self):
        # Orthographic or perspective: unproject at the original active depth.
        start = view.location_3d_to_region_2d(self.region, self.rv, self.anchor)
        if start is None:
            raise ValueError("活动骨位于视图背面")
        a = view.region_2d_to_location_3d(self.region, self.rv, start, self.anchor)
        b = view.region_2d_to_location_3d(self.region, self.rv, start+self.drag, self.anchor)
        delta = self.inverse @ (b-a)
        if self.axis:
            i = 'XYZ'.index(self.axis)
            direction = self.flow.rig.matrix_world.to_3x3().col[i]
            # Project the mouse onto the screen-space axis. An end-on axis
            # uses horizontal motion, so depth edits work even in front view.
            aim = view.location_3d_to_region_2d(self.region, self.rv,
                                                self.anchor+direction*.001)
            if aim is not None and (aim-start).length > .01:
                scale = self.drag.dot(aim-start)/(aim-start).length_squared*.001
            else:
                dx = view.region_2d_to_location_3d(self.region, self.rv, start+Vector((1., 0.)), self.anchor)
                scale = self.drag.x * (dx-a).length / direction.length
            delta.zero()
            delta[i] = scale
        self.flow.move(delta)

    def modal(self, context, event):
        if _LIVE != self:
            return {'CANCELLED'}
        try:
            if (event.type in {'RIGHTMOUSE', 'ESC', 'WINDOW_DEACTIVATE'} or
                    context.active_object != self.flow.rig or context.mode != 'POSE' or
                    context.area != self.area or context.screen.is_animation_playing):
                return self._end(False)
            if event.type in {'LEFTMOUSE', 'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value == 'PRESS':
                return self._end(not self.waiting)
            if event.type == 'MOUSEMOVE':
                mouse = self._mouse(event)
                if self.waiting:
                    self.waiting = not self._inside(mouse)
                else:
                    self.drag += (mouse-self.mouse)*(.1 if event.shift else 1.)
                self.mouse = mouse
            elif event.value == 'PRESS':
                if event.type in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'}:
                    factor = 1.05 if event.shift else 1.16
                    self.radius = max(.0001, min(1.e8, self.radius * (
                        factor if event.type == 'WHEELDOWNMOUSE' else 1./factor)))
                elif event.type == 'F':
                    keys = list(_CURVE)
                    self.curve = keys[(keys.index(self.curve) + (-1 if event.shift else 1)) % len(keys)]
                elif event.type == 'C':
                    self.flow.distances(not self.flow.connected)
                elif event.type in {'X', 'Y', 'Z'}:
                    self.axis = '' if event.type == self.axis else event.type
                else:
                    return {'RUNNING_MODAL'}
                self.flow.influence(self.radius/self.flow.units, self.curve)
            else:
                return {'RUNNING_MODAL'}
            if not self.waiting:
                self._move()
            self.area.tag_redraw()
            return {'RUNNING_MODAL'}
        except Exception as exc:
            self.report({'WARNING'}, str(exc))
            return self._end(False)

    def _end(self, confirm):
        global _LIVE, _LAST
        if _LIVE != self:
            return {'CANCELLED'}
        _LIVE = None
        movement._moving = None
        if self.handle is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self.handle, 'WINDOW')
            self.handle = None
        try:
            if confirm:
                _LAST[self.preset] = (self.radius, self.curve)
            else:
                self.flow.restore()
            self.workspace.status_text_set(None)
            bpy.context.view_layer.update()
            for window in bpy.context.window_manager.windows:
                for area in window.screen.areas:
                    if area.type == 'VIEW_3D':
                        area.tag_redraw()
        except ReferenceError:
            return {'CANCELLED'}
        return {'FINISHED'} if confirm else {'CANCELLED'}

    def cancel(self, context):
        self._end(False)


@persistent
def _cancel(_):
    if _LIVE is not None:
        _LIVE._end(False)
    _LAST.clear()


def _get_enabled(_wm):
    return _enabled


def _set_enabled(_wm, value):
    global _enabled
    _enabled = value


def preference_keymaps():
    return _HOTKEYS


def register():
    bpy.utils.register_class(HO_OT_PoseFalloffMove)
    bpy.types.WindowManager.ho_pose_falloff_enabled = bpy.props.BoolProperty(
        name="衰减移动", default=False, options={'SKIP_SAVE'},
        description="仅在本次 Blender 会话中，让姿态模式的移动键使用衰减。关闭时按原键位操作"
                    "\n右键或 F3 可单次使用。移动时下滚放大范围，上滚缩小，F 切换衰减曲线",
        get=_get_enabled, set=_set_enabled)
    config = bpy.context.window_manager.keyconfigs.addon
    if config:
        km = config.keymaps.new(name='Pose', space_type='EMPTY')
        item = km.keymap_items.new(HO_OT_PoseFalloffMove.bl_idname, 'G', 'PRESS', head=True)
        item.properties.from_keymap = True
        _HOTKEYS.append((km, item))
    bpy.app.handlers.load_pre.append(_cancel)


def unregister():
    global _enabled
    _enabled = False
    _cancel(None)
    if _cancel in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_cancel)
    for km, item in _HOTKEYS:
        km.keymap_items.remove(item)
    _HOTKEYS.clear()
    del bpy.types.WindowManager.ho_pose_falloff_enabled
    bpy.utils.unregister_class(HO_OT_PoseFalloffMove)
