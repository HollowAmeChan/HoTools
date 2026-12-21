import bpy
from Utils.ui_utils import draw_pose_falloff_switch
from bpy.types import Panel,Menu
from . import boneHumanoid,boneOperators,boneProperty,boneRename,boneSplit,boneDissolve,auxBone,hoAux,boneTPose
from . import HumanoidDebug as humanoidDebug
from . import pose_falloff


# region 变量
def reg_props():
    # 功能区开关
    enum_items = [
        ('PANEL_BONE_HUMANOID', "Humanoid", ""),
        ('PANEL_BONE_OPERATORS', "操作", ""),
        ('PANEL_BONE_AUX', "辅助骨", ""),
        ('PANEL_BONE_HOAUX', "HoAux", ""),
        ('PANEL_BONE_RENAME', "命名", ""),
    ]
    bpy.types.Scene.ho_BoneToolsPanel_Mod = bpy.props.EnumProperty(
        name="BoneToolsPanelMod", items=enum_items)
    return


def ureg_props():
    del bpy.types.Scene.ho_BoneToolsPanel_Mod
    return
# endregion


class PL_BoneTools(Panel):
    bl_idname = "VIEW_PT_Hollow_BoneTools"
    bl_label = "骨骼工具"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "HoTools"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        row = layout.row(align=True)
        row.prop(context.scene, "ho_BoneToolsPanel_Mod", expand=True,)
        panel_mode = context.scene.ho_BoneToolsPanel_Mod
        if panel_mode == "PANEL_BONE_HUMANOID":
            boneHumanoid.drawBoneHumanoidPanel(self.layout, context)
        elif panel_mode == "PANEL_BONE_OPERATORS":
            if context.mode == 'POSE':
                row = layout.row(align=True)
                draw_pose_falloff_switch(row, context)
                row.prop(context.active_object.pose, "use_mirror_x", text="X 镜像", toggle=True)
            boneOperators.drawBoneOperatorsPanel(self.layout, context)
        elif panel_mode == "PANEL_BONE_AUX":
            auxBone.draw_panel(self.layout, context)
        elif panel_mode == "PANEL_BONE_HOAUX":
            hoAux.draw_panel(self.layout, context)
        elif panel_mode == "PANEL_BONE_RENAME":
            boneRename.drawBoneRenamePanel(self.layout, context)


class VIEW3D_MT_armature_context_menu_hotools(Menu):
    """骨骼编辑模式下的右键菜单"""
    bl_label = "Hotools"

    def draw(self, context):
        layout = self.layout
        layout.operator(boneOperators.OP_AddSelectMirroredBones.bl_idname)
        layout.operator(boneOperators.OP_SelectAllChildBones.bl_idname)
        layout.operator(boneOperators.OP_RelaxBoneChain.bl_idname)
        layout.operator(boneOperators.OP_AddEndBone.bl_idname)
        layout.operator(boneOperators.OP_ForceClearBoneRotation.bl_idname)
        layout.operator(boneOperators.OP_Fix_EmptyRotate_Bone.bl_idname)
        layout.operator("armature.symmetrize", text="生成镜像骨骼", icon='MOD_MIRROR')
        layout.operator(boneSplit.OP_SplitBoneWithWeight.bl_idname,text="细分骨骼", icon='CURVE_PATH')
        layout.operator(boneDissolve.OP_SimpleDissolveBone.bl_idname,text="融并骨骼", icon='DRIVER_DISTANCE')

def drawIn_VIEW3D_MT_armature_context_menu(self, context):
    self.layout.menu("VIEW3D_MT_armature_context_menu_hotools") 

class VIEW3D_MT_pose_context_menu_hotools(Menu):
    """骨骼姿态模式下的右键菜单"""
    bl_label = "Hotools"

    def draw(self, context):
        layout = self.layout
        layout.operator("ho.pose_falloff_move", icon='PROP_ON')
        layout.separator()
        layout.operator(boneOperators.OP_AddSelectMirroredBones.bl_idname)
        layout.operator(boneOperators.OP_SelectTransformedPoseBones.bl_idname)
        layout.operator(boneOperators.OP_SelectAllChildBones.bl_idname)
        layout.operator(boneOperators.OP_SelectBoneBy_by_GenerateMCH.bl_idname)
        layout.operator(boneOperators.OP_SelectBone_by_Nochild.bl_idname)
        layout.operator(boneOperators.OP_SelectBone_by_endBone.bl_idname)
        layout.separator()
        row = layout.row(align=True)
        row.operator("pose.copy", text="复制姿态", icon='COPYDOWN')
        row.operator("pose.paste", text="粘贴姿态", icon='PASTEDOWN')
        layout.operator(
            boneOperators.OP_DeleteSelectedBoneCurrentFrameKeyframes.bl_idname,
            icon='KEY_DEHLT',
        )
        layout.separator()
        if context.active_object and context.active_object.type == 'ARMATURE':
            layout.operator(boneOperators.OP_ApplyRestPose.bl_idname)
        layout.operator(boneOperators.OP_FastCreatPoseAsset.bl_idname)

def drawIn_VIEW3D_MT_pose_context_menu(self, context):
    self.layout.menu("VIEW3D_MT_pose_context_menu_hotools") 


def drawIn_ARMATURE_MT_collection_context_menu(self, context):
    self.layout.operator(boneOperators.OP_RemoveEmptyBoneCollections.bl_idname)



cls = [
    PL_BoneTools,
    VIEW3D_MT_armature_context_menu_hotools,
    VIEW3D_MT_pose_context_menu_hotools,
    ]


def preference_keymaps():
    return pose_falloff.preference_keymaps()


def register():
    hoAux.register()
    boneProperty.register()
    from RigConstraints.blender import review_ui
    review_ui.register()
    boneOperators.register()
    pose_falloff.register()
    boneRename.register()
    boneSplit.register()
    boneDissolve.register()
    auxBone.register()
    boneHumanoid.register()
    boneTPose.register()
    humanoidDebug.register()

    for i in cls:
        bpy.utils.register_class(i)

    bpy.types.VIEW3D_MT_armature_context_menu.append(drawIn_VIEW3D_MT_armature_context_menu)
    bpy.types.VIEW3D_MT_pose_context_menu.append(drawIn_VIEW3D_MT_pose_context_menu)
    bpy.types.ARMATURE_MT_collection_context_menu.append(
        drawIn_ARMATURE_MT_collection_context_menu
    )
    reg_props()


def unregister():
    humanoidDebug.unregister()
    boneTPose.unregister()
    pose_falloff.unregister()
    boneOperators.unregister()
    boneRename.unregister()
    boneSplit.unregister()
    boneDissolve.unregister()
    auxBone.unregister()
    boneHumanoid.unregister()
    from RigConstraints.blender import review_ui
    review_ui.unregister()
    boneProperty.unregister()
    hoAux.unregister()

    for i in cls:
        bpy.utils.unregister_class(i)

    bpy.types.VIEW3D_MT_armature_context_menu.remove(drawIn_VIEW3D_MT_armature_context_menu)
    bpy.types.VIEW3D_MT_pose_context_menu.remove(drawIn_VIEW3D_MT_pose_context_menu)
    bpy.types.ARMATURE_MT_collection_context_menu.remove(
        drawIn_ARMATURE_MT_collection_context_menu
    )
    ureg_props()
