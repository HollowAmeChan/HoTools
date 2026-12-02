"""Adapt HoTools' operator parameters to the pinned FBX backend."""


def export_fbx(operator, context, **parameters):
    from bpy_extras.io_utils import axis_conversion
    from mathutils import Matrix
    from ._vendor import export_fbx_bin

    if not parameters.get("filepath"):
        raise ValueError("FBX filepath is not set")

    # Match the official ExportFBX.execute boundary, including its axis matrix.
    # Keep the existing HoTools operator, selection and undo transaction.
    keywords = dict(parameters)
    for name in ("check_existing", "filter_glob", "ui_tab"):
        keywords.pop(name, None)
    keywords["global_matrix"] = (
        axis_conversion(
            to_forward=keywords.get("axis_forward", "-Z"),
            to_up=keywords.get("axis_up", "Y"),
        ).to_4x4()
        if keywords.get("use_space_transform", True)
        else Matrix()
    )
    return export_fbx_bin.save(operator, context, **keywords)


def fbx_parameters(filepath, object_types):
    """Common units, axes, bone and FBX writer settings for HoFBX."""
    return {
        "filepath": filepath,
        # 范围：所选内容及其必要 Empty 分组祖先；不导出相机/灯光。
        "use_selection": True,
        "use_visible": False,
        "use_active_collection": False,
        "object_types": set(object_types),
        # 单位/变换：单位全部应用
        "global_scale": 1.0,
        "apply_unit_scale": True,
        "apply_scale_options": 'FBX_SCALE_ALL',
        "use_space_transform": True,
        "bake_space_transform": False,
        # 网格
        "use_mesh_modifiers": True,
        "use_mesh_modifiers_render": True,
        "mesh_smooth_type": 'OFF',
        "colors_type": 'SRGB',
        "prioritize_active_color": False,
        "use_subsurf": False,
        "use_mesh_edges": False,
        # 隐式操作：按最终法线与 UV 生成并导出切线，不提供单独开关。
        "use_tspace": True,
        "use_triangles": False,
        "use_custom_props": False,
        # 骨架
        # 叶骨改由 HoTools 自己实现（build_leaf_bones），关闭 Blender 自带
        "add_leaf_bones": False,
        "primary_bone_axis": 'Y',
        "secondary_bone_axis": 'X',
        "use_armature_deform_only": False,
        "armature_nodetype": 'NULL',
        # 动画烘焙
        "bake_anim": False,
        "bake_anim_use_all_bones": True,
        "bake_anim_use_nla_strips": True,
        "bake_anim_use_all_actions": True,
        "bake_anim_force_startend_keying": True,
        "bake_anim_step": 1.0,
        "bake_anim_simplify_factor": 1.0,
        # 输出
        "path_mode": 'AUTO',
        "embed_textures": False,
        "batch_mode": 'OFF',
        "use_batch_own_dir": True,
        "axis_forward": '-Z',
        "axis_up": 'Y',
    }
