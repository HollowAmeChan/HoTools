"""HoFace, in HoTools' existing Shape Key Tools panel."""
import bpy
from Utils.ui_utils import draw_pose_falloff_switch
from . import bake, bridge, controls, launch, poses, props


def _button(row, operator, icon, enabled=True, *, flat=False):
    slot = row.row(align=True)
    slot.enabled = enabled
    slot.ui_units_x = 1.0 if flat else 1.16
    return slot.operator(operator, text="", icon=icon, emboss=not flat)


def _row_title(row, context, text, icon):
    # In narrow N-panels Blender clips the tail of a label. Preserve the
    # left/right distinction. The asset, filter and tooltips keep the full name.
    width = context.region.width / max(context.preferences.system.ui_scale, .5)
    for suffix in ('Left', 'Right'):
        if text.endswith(suffix) and width < 186 + 6.25 * len(text):
            row.label(text=text[:-len(suffix)], icon=icon, translate=False)
            side = row.row(align=True)
            side.ui_units_x = .94
            side.label(text=suffix[0], translate=False)
            return
    row.label(text=text, icon=icon, translate=False)


class HO_UL_HoFacePoses(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        i = item.token
        computed = i == props.DERIVED
        saved = {p.index for p in data.poses if p.action}
        source = poses.CLOSE if computed else i
        ready = i not in (-1, poses.CLOSE) and bake.dependencies((source,), bake.rule(data)) <= saved
        row = layout.row(align=True)
        ico = 'DRIVER' if computed else ('NONE' if i in saved else 'DOT')
        _row_title(row, context, poses.title(i, data), ico)
        actions = row.row(align=True)
        actions.ui_units_x = 3.0
        _button(actions, "ho.hoface_apply", 'PLAY', i in saved, flat=True).token = i
        _button(actions, "ho.hoface_record", 'FILE_TICK', i >= 0 and not computed, flat=True).target = i
        _button(actions, "ho.hoface_bake", 'SHAPEKEY_DATA', ready, flat=True).token = i


def _fold(box, scene, prop, label):
    opened = getattr(scene, prop)
    row = box.row(align=True)
    row.alignment = 'LEFT'
    row.prop(scene, prop, text=label, emboss=False, icon='TRIA_DOWN' if opened else 'TRIA_RIGHT')
    return opened


def _targets(layout, scene):
    targets = scene.ho_face_targets
    box = layout.box()
    nl = sum(bool(r.object) and r.enabled for r in targets)
    nb = sum(bool(r.object) and r.bake for r in targets)
    if not _fold(box, scene, 'ho_face_scope_open', "物体范围    面捕 %d    烘焙 %d" % (nl, nb)):
        return
    col = box.column(align=True)
    for n, item in enumerate(targets):
        row = col.row(align=True)
        if item.object:
            row.label(text=item.object.name, icon='MESH_DATA', translate=False)
        else:
            row.prop(item, 'object', text="")
        for prop in ('enabled', 'bake'):
            cell = row.row(align=True)
            cell.ui_units_x = 2.5
            cell.enabled = bool(item.object)
            cell.prop(item, prop, toggle=True)
        _button(row, "ho.hoface_remove_target", 'X', flat=True).index = n
    row = box.row(align=True)
    row.operator("ho.hoface_add_selected", text="选中", icon='ADD')
    row.operator("ho.hoface_collect", text="按骨架", icon='ARMATURE_DATA')
    if targets:
        for key, label in ((False, "面捕"), (True, "烘焙")):
            cell = row.row(align=True)
            cell.ui_units_x = 2.5
            cell.operator("ho.hoface_column", text=label).for_bake = key
        _button(row, "ho.hoface_clear_targets", 'TRASH', flat=True)


def _book(layout, scene, book):
    i = book.token()
    box = layout.box()
    header = box.row(align=True)
    header.label(text="姿态清单  %d" % len(book.rows), icon='ACTION')
    header.prop(scene, "ho_face_follow_asset", text="跟随资产")
    body = box.row(align=True)
    body.template_list("HO_UL_HoFacePoses", "", book, "rows", book, "active", rows=8, maxrows=12)
    rail = body.column(align=True)
    rail.operator("ho.hoface_add_pose", text="", icon='ADD')
    _button(rail, "ho.hoface_remove_pose", 'REMOVE', i != -1)
    rail.separator(factor=.45)
    _button(rail, "ho.hoface_move_pose", 'TRIA_UP', book.active > 1)
    _button(rail, "ho.hoface_move_pose", 'TRIA_DOWN', 0 < book.active < len(book.rows)-1).down = True
    rail.separator(factor=.45)
    saved = any(p.index == i and p.action for p in book.poses)
    _button(rail, "ho.hoface_apply", 'AUTOMERGE_ON', saved and i >= 0).mix = True
    _button(rail, "ho.hoface_apply", 'LOOP_BACK').token = -1
    _button(rail, "ho.hoface_thumb", 'IMAGE_DATA', saved)
    n = len(bake.available(book))
    row = box.row(align=True)
    row.scale_y = 1.1
    all_keys = row.row(align=True)
    all_keys.enabled = bool(n)
    all_keys.operator("ho.hoface_bake", text="烘焙全部  %d" % n, icon='SHAPEKEY_DATA').full = True
    row.prop(scene, 'ho_face_rule_open', text="", icon='OPTIONS', toggle=True)
    if scene.ho_face_rule_open:
        col = box.column(align=True)
        col.prop(book, 'subtract_close', toggle=True)
        col.operator("ho.hoface_rename", icon='SORTALPHA')
        if book.tongue_jaw:
            col.label(text="旧版吐舌兼容  −%.2f jawOpen" % book.tongue_jaw, icon='INFO')


def draw(layout, context, status, listening, packets, invalid):
    scene = context.scene
    layout.use_property_decorate = False
    row = layout.row(align=True)
    row.scale_y = 1.16
    active = launch.draw_launchers(row)
    row.operator("ho.hoface_preferences", text="", icon='PREFERENCES')
    if bridge.status():
        layout.label(text=bridge.status(), icon='LINKED' if active else 'INFO')
    row = layout.row(align=True)
    row.prop(scene, "ho_face_rig", text="表情架")
    rig = scene.ho_face_rig
    if rig and (context.active_object != rig or context.mode != 'POSE'):
        _button(row, "ho.hoface_select_rig", 'POSE_HLT', context.mode in {'OBJECT', 'POSE'})
    _targets(layout, scene)
    book = None
    if scene.ho_face_rig:
        try:
            book = poses.find_book(scene)
            if book:
                _book(layout, scene, book)
            else:
                row = layout.row(align=True)
                if scene.ho_face_rig.get('ho_pose_set'):
                    row.operator("ho.hoface_book", text="导入已标记姿态", icon='IMPORT').import_marked = True
                row.operator("ho.hoface_book", text="新建清单", icon='ADD').import_marked = False
        except ValueError as exc:
            layout.label(text=str(exc), icon='ERROR')
    box = layout.box()
    if _fold(box, scene, 'ho_face_tools_open', "制作工具"):
        row = box.row(align=True)
        reset = row.row(align=True)
        reset.enabled = bool(book)
        reset.operator("ho.hoface_apply", text="骨姿归零", icon='LOOP_BACK').token = -1
        clear = row.row(align=True)
        clear.enabled = any(obj.type == 'MESH' and obj.data.shape_keys for obj in context.selected_objects)
        clear.operator("ho.hoface_clear_keys", text="物体键归零", icon='KEY_DEHLT')
        if rig and rig.type == 'ARMATURE' and rig.pose:
            row = box.row(align=True)
            draw_pose_falloff_switch(row, context)
            row.prop(rig.pose, 'use_mirror_x', text="X 镜像", toggle=True)
            if rig.pose.use_mirror_x and hasattr(rig.pose, 'use_mirror_relative'):
                row.prop(rig.pose, 'use_mirror_relative', text="相对", toggle=True)
            _button(row, "ho.hoface_check_mirror", 'VIEWZOOM')
        controls.draw(box, context)
    box = layout.box()
    if _fold(box, scene, "ho_face_live_open", "实时接收    " + (status if listening else "已停止")):
        row = box.row(align=True)
        row.prop(scene, "ho_face_port", text="端口")
        row.operator("ho.hoface_stop" if listening else "ho.hoface_start",
                     text="停止" if listening else "开始", icon="PAUSE" if listening else "PLAY")
        row.operator("ho.hoface_reset_live", text="", icon='LOOP_BACK')
        if packets or invalid:
            box.label(text="帧 %d  ·  错误 %d" % (packets, invalid))
        if not listening and status not in {'未启动', '停止'}:
            box.label(text=status, icon="INFO")
