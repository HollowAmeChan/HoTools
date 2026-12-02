"""Batch keyframing for the shape key animation panel."""

import bpy


def selected_shape_keys(context):
    seen = set()
    for ob in context.selected_objects:
        if ob.type != 'MESH' or not ob.data.shape_keys:
            continue
        keys = ob.data.shape_keys
        if not keys.is_editable or keys in seen:
            continue
        seen.add(keys)
        yield ob, keys


def value_paths(keys):
    return {key.path_from_id("value") for key in keys.key_blocks if key != keys.reference_key}


def active_curves(animation):
    action = animation.action
    if action.is_action_legacy:
        yield action.fcurves
        return
    slot = animation.action_slot
    if slot is None:
        return
    for layer in action.layers:
        for strip in layer.strips:
            if strip.type != 'KEYFRAME':
                continue
            bag = strip.channelbag(slot)
            if bag is not None:
                yield bag.fcurves


def make_action_local(animation):
    """Keep edits to an Action from affecting other users or NLA strips."""
    if animation is None or animation.action is None:
        return
    action = animation.action
    if action.users - int(action.use_fake_user) <= 1:
        return
    slot = animation.action_slot
    slot_name = slot.identifier if slot is not None else None
    animation.action = action.copy()
    if slot_name:
        animation.action_slot = next(slot for slot in animation.action.slots if slot.identifier == slot_name)


class HO_OT_key_shape_values(bpy.types.Operator):
    bl_idname = "ho.key_shape_values"
    bl_label = "插入形态键关键帧"
    bl_description = "在当前帧给选中网格的形态键权重插入关键帧"
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(
        items=(('ACTIVE', "活动键", "每个选中物体当前激活的形态键"),
               ('NONZERO', "非零键", "选中物体上当前权重非零的形态键")),
        options={'HIDDEN', 'SKIP_SAVE'},
    )

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and bool(context.selected_objects)

    def execute(self, context):
        inserted = skipped = 0
        for ob, keys in selected_shape_keys(context):
            if keys.animation_data and keys.animation_data.use_tweak_mode:
                skipped += 1
                continue
            if not keys.use_relative:
                skipped += 1
                continue
            if self.mode == 'ACTIVE':
                candidates = [ob.active_shape_key] if ob.active_shape_key else []
            else:
                candidates = [key for key in keys.key_blocks if abs(key.value) > 1e-6]
            animation = keys.animation_data
            driven = {curve.data_path for curve in animation.drivers if not curve.mute} if animation else set()
            targets = []
            for key in candidates:
                if key == keys.reference_key or key.path_from_id("value") in driven:
                    skipped += 1
                    continue
                targets.append(key)
            if not targets:
                continue
            make_action_local(animation)
            for key in targets:
                inserted += int(key.keyframe_insert(data_path="value"))
        if not inserted:
            self.report({'WARNING'}, "没有可插入关键帧的形态键。")
            return {'CANCELLED'}
        self.report({'INFO'}, f"已插入 {inserted} 个关键帧" + (f"，跳过 {skipped} 项" if skipped else ""))
        return {'FINISHED'}


class HO_OT_clear_shape_keyframes(bpy.types.Operator):
    bl_idname = "ho.clear_shape_keyframes"
    bl_label = "清除当前帧关键帧"
    bl_description = "删除选中网格上当前帧的形态键关键帧"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and bool(context.selected_objects)

    def execute(self, context):
        frame = context.scene.frame_current
        selected = set(context.selected_objects)
        unselected_meshes = {ob.data for ob in bpy.data.objects if ob.type == 'MESH' and ob not in selected}
        removed = shared = 0

        def keys_at_frame(curve):
            return [key for key in curve.keyframe_points if abs(key.co.x - frame) <= 1e-4]

        for ob, keys in selected_shape_keys(context):
            animation = keys.animation_data
            if not animation or not animation.action or animation.use_tweak_mode:
                continue
            paths = value_paths(keys) if keys.use_relative else {"eval_time"}
            if not any(
                curve.data_path in paths and keys_at_frame(curve)
                for curves in active_curves(animation) for curve in curves
            ):
                continue
            if ob.data in unselected_meshes:
                shared += 1
                continue
            make_action_local(animation)
            for curves in active_curves(animation):
                for curve in list(curves):
                    if curve.data_path not in paths:
                        continue
                    frame_keys = keys_at_frame(curve)
                    if not frame_keys:
                        continue
                    for key in frame_keys:
                        curve.keyframe_points.remove(key, fast=True)
                    removed += len(frame_keys)
                    if not (curve.keyframe_points or curve.sampled_points or curve.modifiers):
                        curves.remove(curve)
                    else:
                        curve.update()
            animation.action.update_tag()
        if shared:
            self.report({'WARNING'}, f"已跳过 {shared} 份与未选中物体共用的网格数据。")
        if not removed:
            if not shared:
                self.report({'INFO'}, "选中网格在当前帧没有形态键关键帧。")
            return {'CANCELLED'}
        self.report({'INFO'}, f"已清除当前帧的 {removed} 个形态键关键帧。")
        return {'FINISHED'}


def draw(layout):
    row = layout.row(align=True)
    row.operator(HO_OT_key_shape_values.bl_idname, text="给活动键插帧", icon='KEY_HLT').mode = 'ACTIVE'
    row.operator(HO_OT_key_shape_values.bl_idname, text="给非零键插帧", icon='KEYFRAME_HLT').mode = 'NONZERO'
    layout.operator(HO_OT_clear_shape_keyframes.bl_idname, icon='X')


classes = (HO_OT_key_shape_values, HO_OT_clear_shape_keyframes)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
