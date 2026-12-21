"""HoFace: preview endpoint and local, scene-owned pose authoring.

The UDP receiver accepts final shape-key weights only. It does not parse or
evaluate .hoface.value.json / .hoface.ir.json and therefore cannot drift from
the desktop/runtime evaluator.
"""


import json
import math
import socket
from . import props, launch, workbench, panel, bridge, follow, controls, poses, symmetry

import bpy
from bpy.props import BoolProperty, CollectionProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import Operator, PropertyGroup


_SOCKET = None
_RECEIVER_SCOPE = None
_AR_NAMES = {k.casefold() for k in poses.KEYS}
_TIMER_REGISTERED = False
_LAST_STATUS = "未启动"
_LAST_SEQUENCE = -1
_PACKETS = 0
_INVALID = 0


def _targets(scene):
    return scene.ho_face_targets


def _clear_object_keys(obj):
    shape_keys = getattr(getattr(obj, "data", None), "shape_keys", None)
    if shape_keys is None:
        return 0
    count = 0
    for key in shape_keys.key_blocks:
        if getattr(key, 'lock_shape', False) or key == shape_keys.reference_key:
            continue
        key.value = 0.0
        count += 1
    return count


def _apply_packet(scene, packet):
    global _LAST_SEQUENCE, _PACKETS
    if packet.get("type") != "hoface.preview" or packet.get("version") != 2:
        return False
    weights = packet.get("weights") or {}
    tracked = bool(packet.get("tracked", False))
    for item in _targets(scene):
        obj = item.object
        if (not item.enabled or obj is None or obj.type != "MESH" or scene.objects.get(obj.name) != obj
                or obj.data.users - int(obj.data.use_fake_user) != 1 or obj.data.library):
            continue
        shape_keys = getattr(getattr(obj, "data", None), "shape_keys", None)
        if shape_keys is None or not poses.local(shape_keys):
            continue
        for target_id, weight in weights.items():
            key = shape_keys.key_blocks.get(target_id)
            if key is None and target_id.casefold() in _AR_NAMES:
                variants = [k for k in shape_keys.key_blocks if k.name.casefold() == target_id.casefold()]
                key = variants[0] if len(variants) == 1 else None
            if key is None or key == shape_keys.reference_key:
                continue
            value = float(weight) if tracked else 0.0
            if not math.isfinite(value):
                raise ValueError("面捕权重无效")
            key.value = max(key.slider_min, min(key.slider_max, value))
    _LAST_SEQUENCE = int(packet.get("sequence", _LAST_SEQUENCE))
    _PACKETS += 1
    return True


def _scope(scene):
    return scene.session_uid, scene.ho_face_rig.session_uid if scene.ho_face_rig else 0


def _poll_timer():
    global _SOCKET, _LAST_STATUS, _INVALID
    if _SOCKET is None:
        return None
    scene = bpy.context.scene
    if not scene or _scope(scene) != _RECEIVER_SCOPE:
        _SOCKET.close()
        _SOCKET = None
        _LAST_STATUS = "场景或表情骨架已切换，请重新开始接收"
        return None
    try:
        for _ in range(64):
            payload, _address = _SOCKET.recvfrom(1024 * 1024)
            try:
                packet = json.loads(payload.decode("utf-8"))
                if _apply_packet(scene, packet):
                    _LAST_STATUS = "运行中 · 序号 {}".format(_LAST_SEQUENCE)
                else:
                    _INVALID += 1
                    _LAST_STATUS = "收到不支持的预览帧"
            except Exception as error:
                _INVALID += 1
                _LAST_STATUS = "帧错误：" + str(error)
    except BlockingIOError:
        pass
    except OSError:
        _SOCKET = None
        _LAST_STATUS = "监听已断开"
        return None
    return 0.03


def _start(port):
    global _SOCKET, _TIMER_REGISTERED, _LAST_STATUS, _LAST_SEQUENCE, _PACKETS, _INVALID, _RECEIVER_SCOPE
    _stop()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("127.0.0.1", int(port)))
        sock.setblocking(False)
    except Exception:
        sock.close()
        raise
    _SOCKET = sock
    _RECEIVER_SCOPE = _scope(bpy.context.scene)
    _LAST_STATUS = "监听 127.0.0.1:{}".format(port)
    _LAST_SEQUENCE = -1
    _PACKETS = 0
    _INVALID = 0
    if not bpy.app.timers.is_registered(_poll_timer):
        bpy.app.timers.register(_poll_timer, first_interval=0.03, persistent=True)
        _TIMER_REGISTERED = True


def _stop():
    global _SOCKET, _TIMER_REGISTERED, _LAST_STATUS
    if _SOCKET is not None:
        try:
            _SOCKET.close()
        except OSError:
            pass
    _SOCKET = None
    if _TIMER_REGISTERED and bpy.app.timers.is_registered(_poll_timer):
        bpy.app.timers.unregister(_poll_timer)
    _TIMER_REGISTERED = False
    _LAST_STATUS = "未启动"


@bpy.app.handlers.persistent
def _file_change(_):
    _stop()


class PG_HoFaceTarget(PropertyGroup):
    object: PointerProperty(type=bpy.types.Object, name="物体", poll=props.mesh_poll)
    enabled: BoolProperty(name="面捕", default=True, description="接收 HoFaceStudio 的实时权重")
    bake: BoolProperty(name="烘焙", default=False, description="仅为勾选的网格生成和预览形态键")


class HO_OT_HoFaceStart(Operator):
    bl_idname = "ho.hoface_start"
    bl_label = "开始 HoFace"
    bl_options = {"REGISTER"}

    def execute(self, context):
        try:
            _start(context.scene.ho_face_port)
        except Exception as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class HO_OT_HoFaceStop(Operator):
    bl_idname = "ho.hoface_stop"
    bl_label = "停止 HoFace"

    def execute(self, context):
        _stop()
        return {"FINISHED"}


class HO_OT_HoFaceAddSelected(Operator):
    bl_idname = "ho.hoface_add_selected"
    bl_label = "添加选中物体"
    bl_description = "添加选中的网格并启用面捕。受当前表情骨架变形的网格同时启用烘焙，保留原有列表的开关"
    bl_options = {'UNDO'}

    def execute(self, context):
        existing = {item.object for item in _targets(context.scene) if item.object}
        added = 0
        for obj in context.selected_objects:
            if obj.type != "MESH" or obj in existing:
                continue
            item = _targets(context.scene).add()
            item.object = obj
            rig = context.scene.ho_face_rig
            item.bake = bool(rig and any(m.type == 'ARMATURE' and m.object == rig for m in obj.modifiers))
            existing.add(obj)
            added += 1
        if added == 0:
            self.report({"WARNING"}, "没有添加新的网格物体。")
        return {"FINISHED"}


class HO_OT_HoFaceRemoveTarget(Operator):
    bl_idname = "ho.hoface_remove_target"
    bl_label = "移除目标"
    bl_description = "仅从面捕与烘焙范围移除此物体，不删除网格或形态键"
    bl_options = {'UNDO'}
    index: IntProperty(default=-1, options={'SKIP_SAVE'})

    def execute(self, context):
        targets = _targets(context.scene)
        index = self.index if self.index >= 0 else context.scene.ho_face_target_index
        if 0 <= index < len(targets):
            targets.remove(index)
            context.scene.ho_face_target_index = min(index, max(0, len(targets) - 1))
        return {"FINISHED"}


class HO_OT_HoFaceClearTargets(Operator):
    bl_idname = "ho.hoface_clear_targets"
    bl_label = "清空目标列表"
    bl_description = "从面捕与烘焙范围移除所有物体，网格和形态键保持不变"
    bl_options = {'UNDO'}

    def execute(self, context):
        _targets(context.scene).clear()
        context.scene.ho_face_target_index = 0
        return {"FINISHED"}


class HO_OT_HoFaceClearKeys(Operator):
    bl_idname = "ho.hoface_clear_keys"
    bl_label = "选中物体键值归零"
    bl_description = "将选中网格所有未锁定的形态键值归零，包含非 ARKit 键"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        count = sum(_clear_object_keys(obj) for obj in context.selected_objects if obj.type == "MESH")
        self.report({"INFO"}, "已清空 {} 个形态键值。".format(count))
        return {"FINISHED"}


def drawHoFacePanel(layout, context):
    panel.draw(layout, context, _LAST_STATUS, _SOCKET is not None, _PACKETS, _INVALID)


CLASSES = (
    PG_HoFaceTarget, HO_OT_HoFaceStart,
    HO_OT_HoFaceStop, HO_OT_HoFaceAddSelected, HO_OT_HoFaceRemoveTarget,
    HO_OT_HoFaceClearTargets, HO_OT_HoFaceClearKeys, panel.HO_UL_HoFacePoses,
    *workbench.CLASSES, controls.HO_OT_HoFaceControls,
    symmetry.HO_OT_HoFaceSymmetry,
)


def register():
    props.register()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.ho_face_targets = CollectionProperty(type=PG_HoFaceTarget)
    bpy.types.Scene.ho_face_target_index = IntProperty(default=0)
    bpy.types.Scene.ho_face_port = IntProperty(name="HoFace 端口", default=21414, min=1, max=65535)
    bpy.types.Scene.ho_face_base_check = BoolProperty(name="基型检查", default=False)
    bpy.types.Scene.ho_face_pinning_check = BoolProperty(name="钉固检查", default=False)
    bridge.register()
    follow.register()
    bpy.app.handlers.load_pre.append(_file_change)


def unregister():
    if _file_change in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_file_change)
    follow.unregister()
    bridge.unregister()
    _stop()
    for name in ("ho_face_pinning_check", "ho_face_base_check", "ho_face_port",
                 "ho_face_target_index", "ho_face_targets"):
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    props.unregister()
