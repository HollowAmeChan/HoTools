"""Write one evaluated animation take for an existing HoFBX Humanoid Avatar."""

import math

import bpy
from bpy_extras.io_utils import ExportHelper

from .FbxExporter.backend import export_fbx, fbx_parameters
from .FbxExporter.operator import FBXExporter
from .HumanoidMappingExporter import HumanoidMappingExporter


def find_export_rig(context):
    armatures = [ob for ob in context.view_layer.objects if ob.type == 'ARMATURE']
    owners = {}
    for rig in armatures:
        controller = getattr(rig, "ho_arp_controller", None)
        if controller in armatures:
            owners.setdefault(controller, []).append(rig)
    candidates = set()
    for obj in context.selected_objects:
        rig = obj if obj.type == 'ARMATURE' else obj.find_armature() if obj.type == 'MESH' else None
        if rig:
            rig = FBXExporter.export_owner(rig, context.view_layer)
            candidates.update(owners.get(rig, (rig,)))
    if len(candidates) != 1:
        raise ValueError("请选择一个主骨架、对应的 ARP 控制器或蒙皮网格。")
    rig = candidates.pop()
    if not HumanoidMappingExporter.build_armature_dict(rig)["bones"]:
        raise ValueError(f"骨架「{rig.name}」没有 HoTools Humanoid 骨骼映射。")
    if rig.data.pose_position != 'POSE':
        raise ValueError(f"请把骨架「{rig.name}」切到姿态位置后再导出。")
    return rig


def animation_ranges(data):
    anim = data.animation_data
    if anim is None:
        return
    action = anim.action
    if action is not None:
        if getattr(action, "is_action_legacy", True):
            curves = action.fcurves
        else:
            from bpy_extras.anim_utils import action_get_channelbag_for_slot

            bag = action_get_channelbag_for_slot(action, anim.action_slot)
            curves = bag.fcurves if bag else ()
        ranges = [
            tuple(curve.range()) for curve in curves
            if not curve.mute and (curve.keyframe_points or curve.sampled_points)
        ]
        if ranges:
            if getattr(action, "use_frame_range", False):
                yield tuple(action.frame_range)
            else:
                yield min(start for start, _ in ranges), max(end for _, end in ranges)
    if anim.use_nla:
        tracks = [track for track in anim.nla_tracks if not track.mute]
        solo = any(track.is_solo for track in tracks)
        for track in tracks:
            if not solo or track.is_solo:
                yield from ((strip.frame_start, strip.frame_end) for strip in track.strips if not strip.mute)


def shape_meshes(context, rig):
    return [
        ob for ob in context.view_layer.objects
        if ob.type == 'MESH' and ob.find_armature() == rig
        and ob.data.shape_keys is not None and ob.data.shape_keys.use_relative
        and any(animation_ranges(ob.data.shape_keys))
    ]


def action_frame_range(rig, meshes, scene):
    sources = [rig] + [ob.data.shape_keys for ob in meshes]
    controller = getattr(rig, "ho_arp_controller", None)
    if controller:
        if controller.data.pose_position != 'POSE':
            raise ValueError(f"请把 ARP 控制器「{controller.name}」切到姿态位置后再导出。")
        sources.append(controller)
    for child in rig.children:
        if (child != controller and child.name in scene.objects
                and FBXExporter.is_control_rig(child)):
            if child.data.pose_position != 'POSE':
                raise ValueError(f"请把控制架「{child.name}」切到姿态位置后再导出。")
            sources.append(child)
    ranges = [interval for source in sources for interval in animation_ranges(source)]
    if not ranges:
        return scene.frame_start, scene.frame_end
    return math.floor(min(start for start, _ in ranges)), math.ceil(max(end for _, end in ranges))


def set_frame_range(scene, start, end):
    scene.frame_end = max(end, scene.frame_start)
    scene.frame_start = start
    scene.frame_end = end


class HO_OT_export_humanoid_animation(bpy.types.Operator, ExportHelper):
    bl_idname = "ho.export_humanoid_animation"
    bl_label = "HoFBX-Anim-Humannoid"
    bl_description = "烘焙主骨架与形态键权重，供 Unity 使用现有 Humanoid Avatar 导入"
    filename_ext = ".fbx"

    filter_glob: bpy.props.StringProperty(default="*.fbx", options={'HIDDEN'})
    include_shapes: bpy.props.BoolProperty(
        name="导出形态键动画", default=True,
        description="导出同一主骨架上有形态键动作的相对形态键网格",
    )
    rest_at_frame_zero: bpy.props.BoolProperty(
        name="第 0 帧使用静置姿态", default=True,
        description="在导出片段的第 0 帧插入骨架静置姿态，原动作从第 1 帧开始",
    )
    manual_range: bpy.props.BoolProperty(
        name="手动指定帧范围", default=False,
        description="默认取主骨架、ARP、已标记子控制架及已启用形态键动作的帧范围",
    )
    start_frame: bpy.props.IntProperty(name="起始帧", default=0, min=0)
    end_frame: bpy.props.IntProperty(name="结束帧", default=1, min=0)
    export_rig_name: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode in {'OBJECT', 'POSE'} and bool(context.selected_objects)

    def invoke(self, context, event):
        try:
            rig = find_export_rig(context)
            meshes = shape_meshes(context, rig) if self.include_shapes else []
            self.start_frame, self.end_frame = action_frame_range(rig, meshes, context.scene)
            self.export_rig_name = rig.name
        except ValueError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return ExportHelper.invoke(self, context, event)

    def draw(self, context):
        layout = self.layout
        rig = context.view_layer.objects.get(self.export_rig_name)
        if rig:
            target = layout.box()
            target.label(text=f"导出主骨架：{rig.name}", icon='ARMATURE_DATA')
            controller = getattr(rig, "ho_arp_controller", None)
            if controller:
                target.label(text=f"ARP（仅参与采样）：{controller.name}")
            for child in rig.children:
                if child.name in context.scene.objects and FBXExporter.is_control_rig(child):
                    target.label(text=f"控制架（仅参与采样）：{child.name}")
            if not self.manual_range:
                meshes = shape_meshes(context, rig) if self.include_shapes else []
                try:
                    start, end = action_frame_range(rig, meshes, context.scene)
                except ValueError as error:
                    target.label(text=str(error), icon='ERROR')
                else:
                    frames = str(start) if start == end else f"{start}–{end}"
                    target.label(text=f"采样源帧：{frames}")
                    if start == end:
                        target.label(text="动作来源只有一帧", icon='INFO')
        layout.prop(self, "include_shapes")
        layout.prop(self, "rest_at_frame_zero")
        layout.prop(self, "manual_range")
        if self.manual_range:
            layout.prop(self, "start_frame")
            layout.prop(self, "end_frame")

    def execute(self, context):
        try:
            rig = find_export_rig(context)
            meshes = shape_meshes(context, rig) if self.include_shapes else []
            scene = context.scene
            detected = action_frame_range(rig, meshes, scene)
            start, end = (self.start_frame, self.end_frame) if self.manual_range else detected
            max_frame = scene.bl_rna.properties["frame_end"].hard_max
            if not 0 <= start <= end <= max_frame:
                raise ValueError(f"帧范围必须满足 0 ≤ 起始帧 ≤ 结束帧 ≤ {max_frame}。")
            if end == start and not self.rest_at_frame_zero:
                if end == max_frame:
                    raise ValueError("单帧姿势需要留出一帧作为片段终点。")
                end += 1  # A static pose still needs a nonzero-length take for Unity.
            selection = FBXExporter.resolve_export_selection([rig, *meshes], context.view_layer)
            params = fbx_parameters(self.filepath, FBXExporter.EXPORT_OBJECT_TYPES)
            params.update(
                use_mesh_modifiers=False, use_tspace=False, bake_anim=True,
                bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False,
                bake_anim_simplify_factor=0.0, animation_bones_rest=True,
                animation_rest_at_zero=self.rest_at_frame_zero, animation_start_zero=True,
                animation_humanoid_bones={
                    item["boneName"]: item["humanName"]
                    for item in HumanoidMappingExporter.build_armature_dict(rig)["bones"]
                },
            )
            previous_range = (scene.frame_start, scene.frame_end)
            previous_frame = (scene.frame_current, scene.frame_subframe)
            try:
                set_frame_range(scene, start, end)
                scene.frame_set(start)
                with context.temp_override(selected_objects=selection):
                    if export_fbx(self, context, **params) != {'FINISHED'}:
                        return {'CANCELLED'}
            finally:
                set_frame_range(scene, *previous_range)
                scene.frame_set(previous_frame[0], subframe=previous_frame[1])
        except (OSError, RuntimeError, ValueError) as error:
            self.report({'ERROR'}, f"导出人型动画失败：{error}")
            return {'CANCELLED'}
        clip_end = end - start + int(self.rest_at_frame_zero)
        self.report(
            {'INFO'},
            f"已导出「{rig.name}」源帧 {start}–{end}，FBX 帧 0–{clip_end}，含 {len(meshes)} 个表情网格。",
        )
        return {'FINISHED'}


def draw_export(self, context):
    self.layout.operator_context = "INVOKE_DEFAULT"
    self.layout.operator(HO_OT_export_humanoid_animation.bl_idname)


def register():
    bpy.utils.register_class(HO_OT_export_humanoid_animation)
    bpy.types.TOPBAR_MT_file_export.append(draw_export)


def unregister():
    bpy.types.TOPBAR_MT_file_export.remove(draw_export)
    bpy.utils.unregister_class(HO_OT_export_humanoid_animation)
