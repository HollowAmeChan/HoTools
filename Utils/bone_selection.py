"""跨 Blender 版本的骨骼选择兼容工具。

Blender 5.0 将姿态骨骼的选择状态从 ``Bone.select`` 移到了
``PoseBone.select``。context 中的选择集合还会受到模式与区域上下文影响，因此这里只
把它们当作快速读取路径，底层选择状态仍会作为必要的回退来源。

编辑模式下还要处理相连骨（``use_connect``）的共享关节：父级尾端与相连子骨骼的头端是
同一个关节，Blender 点亮一侧时会同时点亮另一侧（见 ``ED_armature_ebone_selectflag_set``
与 ``ED_armature_edit_sync_selection``），所以共享关节不能作为“这根骨骼被选中”的依据。
"""

from __future__ import annotations


def _is_armature(armature) -> bool:
    return armature is not None and getattr(armature, "type", None) == "ARMATURE"


def _append_unique(items, seen_names, bone) -> None:
    name = getattr(bone, "name", None)
    if name and name not in seen_names:
        seen_names.add(name)
        items.append(bone)


def _head_joint_shared_with_parent(bone) -> bool:
    """头端关节是否与父级共享：相连项开启时，头端状态只是父级尾端的副本。"""
    return (
        bool(getattr(bone, "use_connect", False))
        and getattr(bone, "parent", None) is not None
    )


def _tail_joint_shared_with_child(bone) -> bool:
    """尾端关节是否与相连子骨骼共享：选中该子骨骼会同时点亮本骨骼的尾端。"""
    for child in getattr(bone, "children", None) or ():
        if bool(getattr(child, "use_connect", False)):
            return True
    return False


def edit_bone_is_selected(bone) -> bool:
    """判断 EditBone 是否真的被选中，共享关节不计入。

    ``select``（BONE_SELECTED）是 Blender 自己的骨骼级选中状态，优先级最高；
    只有在没有整体选中时，才用“只选了某个端点”作为回退依据，并且排除与相连骨共享的
    关节——否则只选中相连子骨骼会把父级骨一起算进来（反之亦然）。
    """
    if getattr(bone, "select", False):
        return True
    if getattr(bone, "select_head", False) and not _head_joint_shared_with_parent(bone):
        return True
    if getattr(bone, "select_tail", False) and not _tail_joint_shared_with_child(bone):
        return True
    return False


def _belongs_to_armature(bone, armature) -> bool:
    owner = getattr(bone, "id_data", None)
    if owner is None or owner is armature or owner is armature.data:
        return True
    owner_pointer = getattr(owner, "as_pointer", None)
    if not callable(owner_pointer):
        return False
    for target in (armature, armature.data):
        target_pointer = getattr(target, "as_pointer", None)
        if callable(target_pointer) and owner_pointer() == target_pointer():
            return True
    return False


def selected_edit_bones(context, armature) -> list:
    """按稳定顺序返回 ``armature`` 中选中的 EditBone，并去除重复项。"""
    if not _is_armature(armature) or armature.mode != "EDIT":
        return []

    result = []
    seen_names = set()
    edit_bones = armature.data.edit_bones

    for attr in ("selected_editable_bones", "selected_bones"):
        for candidate in getattr(context, attr, None) or []:
            if not _belongs_to_armature(candidate, armature):
                continue
            bone = edit_bones.get(getattr(candidate, "name", ""))
            if bone is not None:
                _append_unique(result, seen_names, bone)

    for bone in edit_bones:
        if edit_bone_is_selected(bone):
            _append_unique(result, seen_names, bone)
    return result


def _pose_bone_is_selected(pose_bone) -> bool:
    # Blender 5.0+ 使用 PoseBone.select，Blender 4.x 使用 Bone.select。
    if hasattr(pose_bone, "select"):
        return bool(pose_bone.select)
    return bool(getattr(getattr(pose_bone, "bone", None), "select", False))


def selectable_pose_bones(context, armature):
    """Visible, selectable pose channels on this armature, keyed by bone name."""
    # Unassigned bones under Solo are shown in 4.5 but hidden in 5.2.
    # Use the actual pose visibility from the active view, scoped to this
    # object even if there are other armatures with identical bone names.
    displayed = getattr(context, "visible_pose_bones", None) if (
        context.mode == 'POSE' and context.active_object == armature) else None
    candidates = armature.pose.bones if displayed is None else (p for p in displayed if p.id_data == armature)
    return {p.name: p for p in candidates
            if not p.bone.hide_select and not p.bone.hide and not getattr(p, "hide", False)
            and (not p.bone.collections or any(c.is_visible_effectively for c in p.bone.collections))}


def selected_pose_bones(context, armature) -> list:
    """返回选中的 PoseBone，并支持读取切到 Object 模式后保留的选择状态。"""
    if not _is_armature(armature) or armature.pose is None:
        return []

    result = []
    seen_names = set()
    pose_bones = armature.pose.bones

    for attr in ("selected_pose_bones_from_active_object", "selected_pose_bones"):
        for candidate in getattr(context, attr, None) or []:
            if not _belongs_to_armature(candidate, armature):
                continue
            bone = pose_bones.get(getattr(candidate, "name", ""))
            if bone is not None:
                _append_unique(result, seen_names, bone)

    for bone in pose_bones:
        if _pose_bone_is_selected(bone):
            _append_unique(result, seen_names, bone)
    return result


def selected_bone_names(context, armature) -> list[str]:
    """返回编辑、姿态或物体模式下选中的骨骼名称。"""
    if not _is_armature(armature):
        return []
    if armature.mode == "EDIT":
        return [bone.name for bone in selected_edit_bones(context, armature)]

    names = [bone.name for bone in selected_pose_bones(context, armature)]
    seen_names = set(names)

    # Blender 4.x 切到 Object 模式后，保留的姿态选择仍存放在 Bone.select。
    for bone in armature.data.bones:
        if getattr(bone, "select", False) and bone.name not in seen_names:
            seen_names.add(bone.name)
            names.append(bone.name)
    return names


def selected_mode_bones(context, armature) -> list:
    """编辑模式返回 EditBone，姿态模式返回 PoseBone。"""
    if not _is_armature(armature):
        return []
    if armature.mode == "EDIT":
        return selected_edit_bones(context, armature)
    if armature.mode == "POSE":
        return selected_pose_bones(context, armature)
    return []


def selected_armature_bones(context, armature) -> list:
    """返回可重命名的 EditBone，或与选择对应的骨架数据 Bone。"""
    if not _is_armature(armature):
        return []
    if armature.mode == "EDIT":
        return selected_edit_bones(context, armature)
    return [
        bone
        for name in selected_bone_names(context, armature)
        if (bone := armature.data.bones.get(name)) is not None
    ]


def _set_pose_bone_selected(pose_bone, selected: bool) -> None:
    if hasattr(pose_bone, "select"):
        pose_bone.select = selected
        return

    bone = pose_bone.bone
    bone.select = selected
    if hasattr(bone, "select_head"):
        bone.select_head = selected
    if hasattr(bone, "select_tail"):
        bone.select_tail = selected


def select_bones(armature, names, *, extend: bool = False) -> None:
    """按名称选择骨骼，并自动使用当前 Blender 版本可用的 API。"""
    if not _is_armature(armature):
        return

    names = [name for name in names if name]
    if armature.mode == "EDIT":
        bones = armature.data.edit_bones
        if not extend:
            for bone in bones:
                bone.select = bone.select_head = bone.select_tail = False
        last = None
        for name in names:
            bone = bones.get(name)
            if bone is not None:
                bone.select = bone.select_head = bone.select_tail = True
                last = bone
        if last is not None:
            bones.active = last
        return

    pose_bones = armature.pose.bones if armature.pose is not None else []
    if not extend:
        for pose_bone in pose_bones:
            _set_pose_bone_selected(pose_bone, False)

    last_name = None
    for name in names:
        pose_bone = pose_bones.get(name) if hasattr(pose_bones, "get") else None
        if pose_bone is not None:
            _set_pose_bone_selected(pose_bone, True)
            last_name = name

    if last_name is not None:
        active = armature.data.bones.get(last_name)
        if active is not None:
            armature.data.bones.active = active


__all__ = [
    "edit_bone_is_selected",
    "select_bones",
    "selected_armature_bones",
    "selected_bone_names",
    "selected_edit_bones",
    "selected_mode_bones",
    "selected_pose_bones",
    "selectable_pose_bones",
]
