"""Scene-owned HoBody properties for live UDP retargeting and JSONL baking."""
import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, PointerProperty


def rig_poll(self, obj):
    return obj.type == 'ARMATURE'


SCENE = {
    'ho_body_rig': PointerProperty(
        type=bpy.types.Object, poll=rig_poll, name="身体骨架",
        description="需要接收 HoBodyStudio 全身动捕或烘焙动作的人型骨架（需在骨骼工具配置 Humanoid 映射）",
    ),
    'ho_body_port': IntProperty(
        name="HoBody 端口", default=21416, min=1, max=65535,
        description="接收 HoBodyStudio 回环 UDP 姿态帧的端口（默认 21416）",
    ),
    'ho_body_apply_root_pos': BoolProperty(
        name="骨盆位移", default=True,
        description="应用来自 HoBodyStudio 的 Hips 空间位移（按角色骨盆高度自动缩放）",
    ),
    'ho_body_root_scale': FloatProperty(
        name="位移倍率", default=1.0, min=0.0, max=3.0, soft_min=0.2, soft_max=2.0,
        description="在自动身高比例基础上额外微调 Hips 位移幅度",
    ),
    'ho_body_apply_fingers': BoolProperty(
        name="驱动手指", default=True,
        description="如果输入帧包含手指骨骼旋转，则同步驱动映射的手指骨骼",
    ),
    'ho_body_apply_face_weights': BoolProperty(
        name="同步面部权重", default=False,
        description="如果身体帧附带形态键权重（如 VMC 同时输出表情），同步写入 HoFace 已勾选物体",
    ),
    'ho_body_mute_constraints': BoolProperty(
        name="实时期间静音动作与约束", default=True,
        description="启动实时接收时临时静音骨架原有动作、NLA、驱动与骨约束，停止后原样恢复",
    ),
    'ho_body_bake_fps': IntProperty(
        name="烘焙帧率", default=60, min=12, max=120,
        description="导入 .jsonl 录制并烘焙为 Blender Action 时的采样帧率",
    ),
    'ho_body_bake_face': BoolProperty(
        name="同时烘焙面部权重", default=True,
        description="如果 .jsonl 中包含面部权重，同时为 HoFace 已勾选物体写入形态键关键帧",
    ),
    'ho_body_live_open': BoolProperty(name="实时接收", default=True),
    'ho_body_bake_open': BoolProperty(name="录制与烘焙", default=True),
}


def register():
    for key, prop in SCENE.items():
        setattr(bpy.types.Scene, key, prop)


def unregister():
    for key in reversed(SCENE):
        if hasattr(bpy.types.Scene, key):
            delattr(bpy.types.Scene, key)
