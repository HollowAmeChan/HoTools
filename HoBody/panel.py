"""HoBody panel drawn right alongside HoFace in ShapekeyTools."""
import bpy
from . import launch, retarget


def _fold(box, scene, prop, label):
    opened = getattr(scene, prop)
    row = box.row(align=True)
    row.alignment = 'LEFT'
    row.prop(scene, prop, text=label, emboss=False, icon='TRIA_DOWN' if opened else 'TRIA_RIGHT')
    return opened


def draw(layout, context, status, listening, packets, invalid, source_name):
    scene = context.scene
    layout.use_property_decorate = False

    # Top launcher row (mirrors HoFace)
    row = layout.row(align=True)
    row.scale_y = 1.16
    launch.draw_launchers(row)
    row.operator("ho.hobody_preferences", text="", icon='PREFERENCES')

    # Armature selector + readiness status
    row = layout.row(align=True)
    row.prop(scene, "ho_body_rig", text="身体架")
    pick = row.row(align=True)
    pick.ui_units_x = 1.2
    pick.operator("ho.hobody_pick_active_rig", text="", icon='EYEDROPPER')

    rig = scene.ho_body_rig
    if rig:
        ready, msg, mapped, cached, complete_tpose = retarget.rig_readiness(rig)
        if not ready:
            layout.label(text=msg, icon='ERROR')
        elif complete_tpose:
            layout.label(text=f"就绪 · 已映射 {mapped} 骨 · T-Pose 已标定", icon='CHECKMARK')
        else:
            layout.label(text=f"可用 · 已映射 {mapped} 骨（未保存完整 T-Pose，暂用静置姿态）", icon='INFO')
    else:
        layout.label(text="请选择配置了 HoTools Humanoid 映射的骨架", icon='INFO')

    # Live UDP receiver box
    box = layout.box()
    header_status = status if listening else "已停止"
    if _fold(box, scene, "ho_body_live_open", "实时接收    " + header_status):
        row = box.row(align=True)
        row.prop(scene, "ho_body_port", text="端口")
        row.operator(
            "ho.hobody_stop" if listening else "ho.hobody_start",
            text="停止" if listening else "开始",
            icon="PAUSE" if listening else "PLAY",
        )
        row.operator("ho.hobody_reset_tpose", text="", icon='LOOP_BACK')

        col = box.column(align=True)
        row = col.row(align=True)
        row.prop(scene, "ho_body_apply_root_pos", toggle=True)
        row.prop(scene, "ho_body_apply_fingers", toggle=True)
        row = col.row(align=True)
        row.prop(scene, "ho_body_root_scale", slider=True)
        col.prop(scene, "ho_body_mute_constraints")
        col.prop(scene, "ho_body_apply_face_weights")

        if packets or invalid:
            src_hint = f" · {source_name}" if source_name else ""
            box.label(text=f"帧 {packets}  ·  错误 {invalid}{src_hint}")
        if not listening and status not in {"未启动", "已停止"}:
            box.label(text=status, icon='INFO')

    # Recording & Action Baking box
    box = layout.box()
    if _fold(box, scene, "ho_body_bake_open", "录制与烘焙 (.jsonl → Action)"):
        row = box.row(align=True)
        row.prop(scene, "ho_body_bake_fps", text="帧率")
        row.prop(scene, "ho_body_bake_face", toggle=True)
        row = box.row(align=True)
        row.scale_y = 1.15
        row.operator("ho.hobody_bake_jsonl", text="导入 .jsonl 烘焙为 Action", icon='ACTION')
        box.label(text="烘焙后可直接用 HoFBX-Anim-Humannoid 导出", icon='INFO')
