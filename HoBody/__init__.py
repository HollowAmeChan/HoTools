"""HoBody: thin Blender receiver & Action baker for HoBodyStudio (hobody.pose v1)."""
from __future__ import annotations

import json
from pathlib import Path
import socket

import bpy
from bpy.props import StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ImportHelper

from . import launch, panel, props, retarget


_SOCKET = None
_RECEIVER_SCOPE = None
_REF_STATE = None
_SAVED_ARMATURE_STATE = None
_TIMER_REGISTERED = False
_LAST_STATUS = "未启动"
_LAST_SOURCE = ""
_LAST_SEQUENCE = -1
_PACKETS = 0
_INVALID = 0


def _scope(scene):
    rig = getattr(scene, "ho_body_rig", None)
    return scene.session_uid, (rig.session_uid if rig else 0)


def _apply_packet(scene, packet: dict) -> bool:
    global _LAST_SEQUENCE, _PACKETS, _LAST_SOURCE
    if packet.get("type") != "hobody.pose" or packet.get("version") != 1:
        return False
    rig = scene.ho_body_rig
    if rig is None or _REF_STATE is None:
        return False
    ok = retarget.apply_pose_frame(
        rig,
        _REF_STATE,
        packet,
        apply_root_pos=scene.ho_body_apply_root_pos,
        root_scale=scene.ho_body_root_scale,
        apply_fingers=scene.ho_body_apply_fingers,
        update_scene=True,
    )
    if not ok:
        return False
    if scene.ho_body_apply_face_weights and packet.get("weights"):
        retarget.apply_face_weights(scene, packet["weights"], bool(packet.get("tracked", False)))
    _LAST_SEQUENCE = int(packet.get("sequence", _LAST_SEQUENCE))
    _LAST_SOURCE = str(packet.get("source", ""))
    _PACKETS += 1
    return True


def _tag_redraw():
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None:
        return
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _poll_timer():
    global _SOCKET, _LAST_STATUS, _INVALID
    if _SOCKET is None:
        return None
    scene = bpy.context.scene
    if not scene or _scope(scene) != _RECEIVER_SCOPE:
        _stop(restore=True, reason="场景或身体骨架已切换，请重新开始接收")
        return None

    latest_packet = None
    try:
        for _ in range(64):
            payload, _addr = _SOCKET.recvfrom(1024 * 1024)
            try:
                latest_packet = json.loads(payload.decode("utf-8"))
            except Exception as exc:
                _INVALID += 1
                _LAST_STATUS = "帧解析错误：" + str(exc)
    except BlockingIOError:
        pass
    except OSError:
        _stop(restore=True, reason="监听已断开")
        return None

    if latest_packet is not None:
        try:
            if _apply_packet(scene, latest_packet):
                _LAST_STATUS = f"运行中 · 序号 {_LAST_SEQUENCE}"
                _tag_redraw()
            else:
                _INVALID += 1
                _LAST_STATUS = "收到不支持的身体帧"
        except Exception as exc:
            _INVALID += 1
            _LAST_STATUS = "应用姿态错误：" + str(exc)

    return 0.016


def _start(scene):
    global _SOCKET, _RECEIVER_SCOPE, _REF_STATE, _SAVED_ARMATURE_STATE
    global _TIMER_REGISTERED, _LAST_STATUS, _LAST_SOURCE, _LAST_SEQUENCE, _PACKETS, _INVALID

    _stop(restore=True)
    rig = scene.ho_body_rig
    if rig is None or rig.type != "ARMATURE":
        raise ValueError("请先在 HoBody 面板选择一个身体骨架")

    ref_state = retarget.build_body_reference(rig)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("127.0.0.1", int(scene.ho_body_port)))
        sock.setblocking(False)
    except Exception:
        sock.close()
        raise

    _SAVED_ARMATURE_STATE = retarget.capture_armature_state(rig, mute_inputs=scene.ho_body_mute_constraints)
    _REF_STATE = ref_state
    _SOCKET = sock
    _RECEIVER_SCOPE = _scope(scene)
    _LAST_STATUS = f"监听 127.0.0.1:{int(scene.ho_body_port)}"
    _LAST_SOURCE = ""
    _LAST_SEQUENCE = -1
    _PACKETS = 0
    _INVALID = 0
    if not bpy.app.timers.is_registered(_poll_timer):
        bpy.app.timers.register(_poll_timer, first_interval=0.016, persistent=True)
        _TIMER_REGISTERED = True


def _stop(*, restore: bool = True, reason: str = "已停止"):
    global _SOCKET, _RECEIVER_SCOPE, _REF_STATE, _SAVED_ARMATURE_STATE
    global _TIMER_REGISTERED, _LAST_STATUS

    if _SOCKET is not None:
        try:
            _SOCKET.close()
        except OSError:
            pass
    _SOCKET = None
    _RECEIVER_SCOPE = None
    _REF_STATE = None

    if _TIMER_REGISTERED and bpy.app.timers.is_registered(_poll_timer):
        bpy.app.timers.unregister(_poll_timer)
    _TIMER_REGISTERED = False

    if restore and _SAVED_ARMATURE_STATE is not None:
        retarget.restore_armature_state(_SAVED_ARMATURE_STATE)
    _SAVED_ARMATURE_STATE = None
    _LAST_STATUS = reason
    _tag_redraw()


@bpy.app.handlers.persistent
def _file_change(_):
    _stop(restore=False, reason="未启动")


class HO_OT_HoBodyStudio(Operator):
    bl_idname = "ho.hobody_studio"
    bl_label = "启动 HoBodyStudio"
    bl_description = "启动独立全身动捕接收与录制软件 HoBodyStudio"

    def execute(self, context):
        try:
            launch.start_studio(context)
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class HO_OT_HoBodyPrefs(Operator):
    bl_idname = "ho.hobody_preferences"
    bl_label = "HoBody 本机工具设置"
    bl_description = "编辑 HoTools 偏好设置中的 HoBodyStudio 目录"

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=475)

    def draw(self, context):
        self.layout.label(text="HoTools 偏好设置  /  HoBody · 本机工具", icon='PREFERENCES')
        prefs = launch.preferences(context)
        if prefs:
            launch.draw_preferences(self.layout, prefs)

    def execute(self, context):
        return {'FINISHED'}


class HO_OT_HoBodyPickActiveRig(Operator):
    bl_idname = "ho.hobody_pick_active_rig"
    bl_label = "拾取当前骨架"
    bl_description = "将当前选中的骨架（或其蒙皮网格关联的主骨架）设为 HoBody 目标骨架"
    bl_options = {'UNDO'}

    def execute(self, context):
        obj = context.active_object
        rig = obj if (obj and obj.type == 'ARMATURE') else (obj.find_armature() if obj and obj.type == 'MESH' else None)
        if rig is None:
            self.report({'WARNING'}, "当前未选中骨架或蒙皮网格")
            return {'CANCELLED'}
        context.scene.ho_body_rig = rig
        return {'FINISHED'}


class HO_OT_HoBodyStart(Operator):
    bl_idname = "ho.hobody_start"
    bl_label = "开始 HoBody 接收"
    bl_description = "开始监听本机 UDP 端口并实时驱动目标人型骨架"

    def execute(self, context):
        try:
            _start(context.scene)
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class HO_OT_HoBodyStop(Operator):
    bl_idname = "ho.hobody_stop"
    bl_label = "停止 HoBody 接收"
    bl_description = "停止实时监听并恢复骨架原有姿势与约束"

    def execute(self, context):
        _stop(restore=True, reason="已停止")
        return {'FINISHED'}


class HO_OT_HoBodyResetTPose(Operator):
    bl_idname = "ho.hobody_reset_tpose"
    bl_label = "归零回 T-Pose"
    bl_description = "将身体骨架恢复到 HoTools 标定的标准 T-Pose（或静置姿态）"
    bl_options = {'UNDO'}

    def execute(self, context):
        rig = context.scene.ho_body_rig
        if rig is None or rig.type != "ARMATURE":
            self.report({'ERROR'}, "请先选择身体骨架")
            return {'CANCELLED'}
        try:
            ref_state = _REF_STATE if (_REF_STATE and _REF_STATE.get("armature") == rig) else retarget.build_body_reference(rig)
            retarget.apply_pose_frame(rig, ref_state, {"tracked": False}, update_scene=True)
            _tag_redraw()
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class HO_OT_HoBodyBakeJsonl(Operator, ImportHelper):
    bl_idname = "ho.hobody_bake_jsonl"
    bl_label = "烘焙 .jsonl 为 Action"
    bl_description = "从 HoBodyStudio 录制的 .jsonl 文件采样并烘焙为 Blender Action"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".jsonl"
    filter_glob: StringProperty(default="*.jsonl", options={'HIDDEN'})

    def invoke(self, context, event):
        if not self.filepath:
            rec_dir = launch.default_recordings_dir()
            if rec_dir:
                self.filepath = str(Path(rec_dir) / "")
        return super().invoke(context, event)

    def execute(self, context):
        scene = context.scene
        rig = scene.ho_body_rig
        if rig is None or rig.type != "ARMATURE":
            self.report({'ERROR'}, "请先在 HoBody 面板选择目标身体骨架")
            return {'CANCELLED'}
        if _SOCKET is not None:
            _stop(restore=True, reason="烘焙前已自动停止实时接收")
        try:
            action, count = retarget.bake_jsonl_to_action(
                context,
                rig,
                self.filepath,
                fps=scene.ho_body_bake_fps,
                apply_root_pos=scene.ho_body_apply_root_pos,
                root_scale=scene.ho_body_root_scale,
                apply_fingers=scene.ho_body_apply_fingers,
                bake_face=scene.ho_body_bake_face,
            )
            self.report({'INFO'}, f"已烘焙 Action「{action.name}」（{count} 帧 @ {scene.ho_body_bake_fps} FPS）")
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def drawHoBodyPanel(layout, context):
    panel.draw(layout, context, _LAST_STATUS, _SOCKET is not None, _PACKETS, _INVALID, _LAST_SOURCE)


CLASSES = (
    HO_OT_HoBodyStudio,
    HO_OT_HoBodyPrefs,
    HO_OT_HoBodyPickActiveRig,
    HO_OT_HoBodyStart,
    HO_OT_HoBodyStop,
    HO_OT_HoBodyResetTPose,
    HO_OT_HoBodyBakeJsonl,
)


def register():
    props.register()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.app.handlers.load_pre.append(_file_change)


def unregister():
    if _file_change in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_file_change)
    _stop(restore=True, reason="未启动")
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    props.unregister()
