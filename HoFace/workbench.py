"""Operators in the existing ShapekeyTools > HoFace area."""
import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import Operator, PropertyGroup, UIList
from . import bake, bridge, launch, poses, props, thumbnails


def _cancel(op, exc):
    op.report({'ERROR'}, str(exc))
    return {'CANCELLED'}


class HO_OT_HoFaceStudio(Operator):
    bl_idname = "ho.hoface_studio"
    bl_label = "启动 HoFaceStudio"
    bl_description = "启动本机设置中的 HoFaceStudio，不会修改接收范围、启动监听或执行构建脚本"

    def execute(self, context):
        try:
            launch.start_studio(context)
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


class HO_OT_HoFacePrefs(Operator):
    bl_idname = "ho.hoface_preferences"
    bl_label = "HoFace 本机工具设置"
    bl_description = "编辑 HoTools 偏好设置中的本机工具目录，路径不写入工程"

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=475)

    def draw(self, context):
        self.layout.label(text="HoTools 偏好设置  /  HoFace · 本机工具", icon='PREFERENCES')
        prefs = launch.preferences(context)
        if prefs:
            launch.draw_preferences(self.layout, prefs)

    def execute(self, context):
        return {'FINISHED'}


class HO_OT_HoFacePreview(Operator):
    bl_idname = "ho.hoface_preview"
    bl_label = "表情联调"
    bl_description = "使用已勾选的烘焙网格和当前骨架的姿态清单启动独立预览。试调实时可见，保存和烘焙在 Blender 内完成"
    close: BoolProperty(default=False, options={'SKIP_SAVE'})

    def execute(self, context):
        try:
            if self.close:
                bridge.stop()
            else:
                result = bridge.start(context)
                if result.mesh.get('warning'):
                    self.report({'WARNING'}, result.mesh['warning'])
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


def meshes_for(scene):
    h = poses.rig_of(scene)
    found = [o for o in scene.objects if o.type == 'MESH'
             and any(m.type == 'ARMATURE' and m.object == h for m in o.modifiers)]
    # Old projects describe their original face point order. It is a sort hint only.
    import json
    try:
        order = json.loads(h.get('ho_face_parts', '[]'))
        if isinstance(order, list):
            rank = {k: i for i, k in enumerate(order) if isinstance(k, str)}
            found.sort(key=lambda o: rank.get(o.name, len(order)))
    except (TypeError, ValueError):
        pass
    return found


def collect(scene):
    found = meshes_for(scene)
    if not found:
        raise ValueError("没有找到指向这套表情骨架的网格")
    listed = {r.object for r in scene.ho_face_targets if r.object}
    count = 0
    for o in found:
        if o not in listed:
            row = scene.ho_face_targets.add()
            row.object, row.enabled, row.bake = o, True, True
            count += 1
    return count


class HO_OT_HoFaceCollect(Operator):
    bl_idname = "ho.hoface_collect"
    bl_label = "按骨架添加"
    bl_description = "添加由指定表情骨架变形的网格。已有物体和勾选不变"
    bl_options = {'UNDO'}

    def execute(self, context):
        try:
            count = collect(context.scene)
            self.report({'INFO'}, "添加 %d 个目标" % count)
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


class HO_OT_HoFaceColumn(Operator):
    bl_idname = "ho.hoface_column"
    bl_label = "切换整列"
    bl_description = "全选或取消此列，不改另一列"
    bl_options = {'UNDO'}
    for_bake: BoolProperty(default=False)

    def execute(self, context):
        rows = context.scene.ho_face_targets
        key = 'bake' if self.for_bake else 'enabled'
        value = not all(getattr(r, key) for r in rows)
        for row in rows:
            setattr(row, key, value)
        return {'FINISHED'}


class HO_OT_HoFaceResetLive(Operator):
    bl_idname = "ho.hoface_reset_live"
    bl_label = "面捕归零"
    bl_description = "只归零面捕列中已勾选物体的 52 路权重，保留其他自定义键"
    bl_options = {'UNDO'}

    def execute(self, context):
        keys = {key.casefold() for key in poses.KEYS}
        count = 0
        for row in context.scene.ho_face_targets:
            obj = row.object
            if (not row.enabled or not obj or obj.type != 'MESH' or not obj.data.shape_keys
                    or obj.data.users - int(obj.data.use_fake_user) != 1 or not poses.local(obj.data)
                    or context.scene.objects.get(obj.name) != obj):
                continue
            for key in obj.data.shape_keys.key_blocks:
                if key.name.casefold() in keys and key.value:
                    key.value = 0.
                    count += 1
        self.report({'INFO'}, "已归零 %d 个面捕键" % count)
        return {'FINISHED'}


class HO_OT_HoFaceBook(Operator):
    bl_idname = "ho.hoface_book"
    bl_label = "登记本工程姿态"
    bl_description = "导入只认指定骨架已有的唯一 HoFace 标记和本地单槽资产。新建只登记中性姿态"
    bl_options = {'UNDO'}
    import_marked: BoolProperty(default=True, options={'SKIP_SAVE'})

    def execute(self, context):
        try:
            book = (poses.migrate if self.import_marked else poses.initialize)(context.scene)
            self.report({'INFO'}, "已在当前场景登记 %d 个姿态" % len(book.poses))
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


_SELECTED = -10


def _index(book, token):
    return book.token() if token == _SELECTED else token


def _title(context, token):
    try:
        book = poses.book_for(context.scene)
        return poses.title(_index(book, token), book)
    except (ValueError, AttributeError, ReferenceError):
        return "当前项"


class HO_OT_HoFaceApply(Operator):
    bl_idname = "ho.hoface_apply"
    bl_label = "载入姿态"
    bl_options = {'UNDO'}
    token: IntProperty(default=_SELECTED, options={'HIDDEN', 'SKIP_SAVE'})
    mix: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})
    amount: FloatProperty(name="强度", description="按此比例把来源姿态相对 BP-neutral 的变化加到现有骨姿上",
                          default=1., min=0., max=1., subtype='FACTOR', options={'SKIP_SAVE'})
    uid: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        title = _title(context, properties.token)
        if properties.token == props.DERIVED:
            return "mouthClose 是计算项，按需载入 BP-chew 或 BP-jawOpen"
        if properties.mix:
            return "按比例叠加 " + title + " 到当前骨姿。不切换手调目标，不保存，不烘焙"
        if properties.token == -1:
            return "载入 BP-neutral，替换当前骨姿。已保存的姿态和形态键不变"
        return "载入 " + title + "，替换当前骨姿\nShift 点击可拖动滑块预览叠加，Esc 恢复，不自动写回"

    def invoke(self, context, event):
        try:
            book = poses.book_for(context.scene)
            self.token = _index(book, self.token)
            self.uid = book.uid
            if self.mix or (event.shift and self.token >= 0):
                self.mix = True
                self._trial = poses.MixPreview(context.scene, self.token)
                self._trial.update(context.scene, self.amount)
                return context.window_manager.invoke_props_dialog(
                    self, width=315, title="叠加 " + poses.title(self.token, book), confirm_text="叠加")
        except Exception as exc:
            self.cancel(context)
            return _cancel(self, exc)
        return self.execute(context)

    def draw(self, context):
        self.layout.prop(self, 'amount', slider=True)

    def check(self, context):
        trial = getattr(self, "_trial", None)
        if trial and trial.amount != self.amount:
            try:
                trial.update(context.scene, self.amount)
            except (ValueError, RuntimeError, ReferenceError) as exc:
                self.report({'WARNING'}, str(exc))
        return False

    def cancel(self, context):
        trial = getattr(self, "_trial", None)
        if trial:
            self._trial = None
            try:
                trial.cancel(context.scene)
                book = poses.book_for(context.scene)
                if book.uid == trial.uid and book.current == trial.target:
                    book.select(trial.target)
                poses.redraw()
            except (RuntimeError, ReferenceError, ValueError) as exc:
                self.report({'WARNING'}, str(exc))

    def execute(self, context):
        try:
            book = poses.book_for(context.scene)
            idx = _index(book, self.token)
            if self.uid and book.uid != self.uid:
                raise ValueError("表情骨架已切换，请重新选择")
            if idx == props.DERIVED:
                raise ValueError("mouthClose 是计算结果，请分别编辑 BP-chew 和 BP-jawOpen")
            if self.mix:
                trial = getattr(self, "_trial", None)
                if trial:
                    trial.update(context.scene, self.amount)
                    book.select(trial.target)
                    self._trial = None
                else:
                    poses.mix_pose(context.scene, idx, self.amount)
            else:
                poses.apply_pose(context.scene, idx)
            poses.redraw()
        except Exception as exc:
            self.cancel(context)
            return _cancel(self, exc)
        return {'FINISHED'}


class HO_OT_HoFaceSelectRig(Operator):
    bl_idname = "ho.hoface_select_rig"
    bl_label = "切换至表情架姿态模式"
    bl_description = "使指定的表情骨架成为活动物体并切换为姿态模式"
    bl_options = {'UNDO'}

    def execute(self, context):
        try:
            h = poses.rig_of(context.scene)
            if not h.visible_get() or h.hide_select:
                raise ValueError("请先在当前视图层显示表情骨架并允许选择")
            if context.mode not in {'POSE', 'OBJECT'}:
                raise ValueError("请先退出编辑模式")
            if context.view_layer.objects.active != h or h.mode != 'POSE':
                if context.mode == 'POSE':
                    bpy.ops.object.mode_set(mode='OBJECT')
                for o in context.selected_objects:
                    o.select_set(False)
                context.view_layer.objects.active = h
                h.select_set(True)
                bpy.ops.object.mode_set(mode='POSE')
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


def _saved(op, context, idx, act):
    bridge.mark(context.scene, 'written')
    poses.redraw()
    if act.get("ho_preview_dirty") and bake.targets(context.scene):
        try:
            thumbnails.refresh(context, idx)
        except Exception as error:
            op.report({'WARNING'}, "姿态已保存，缩略图待刷新 · " + str(error))
            return
    op.report({'INFO'}, "已保存 " + act.name)


class HO_OT_HoFaceRecord(Operator):
    bl_idname = "ho.hoface_record"
    bl_label = "保存到此姿态"
    bl_options = {'UNDO'}
    target: IntProperty(default=_SELECTED, options={'HIDDEN', 'SKIP_SAVE'})
    uid: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    revision: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        if properties.target == props.DERIVED:
            return "mouthClose 由咀嚼和张颌计算，单独保存请选 BP-chew 或 BP-jawOpen"
        if properties.target == -1:
            return "BP-neutral 是中性基准，不允许覆盖"
        return "将当前骨姿保存到 " + _title(context, properties.target) + "，更新本工程的资产和缩略图，保留现有形态键"

    @staticmethod
    def _revision(act):
        return str((act.as_pointer(), act.get("ho_link_revision", ""))) if act else ""

    def invoke(self, context, event):
        try:
            book = poses.book_for(context.scene)
            self.target = _index(book, self.target)
            self.uid = book.uid
            act = poses.actions(book).get(self.target)
            if act:
                self.revision = self._revision(act)
                return context.window_manager.invoke_props_dialog(
                    self, width=325, title="覆盖已保存的姿态？", confirm_text="覆盖姿态")
        except Exception as exc:
            return _cancel(self, exc)
        return self.execute(context)

    def draw(self, context):
        self.layout.label(text=_title(context, self.target), icon='ACTION', translate=False)

    def execute(self, context):
        try:
            book = poses.book_for(context.scene)
            idx = _index(book, self.target)
            if self.uid and (book.uid != self.uid or
                             self._revision(poses.actions(book).get(idx)) != self.revision):
                raise ValueError("目标姿态已经变化，请重新确认")
            act = poses.record(context.scene, idx)
            _saved(self, context, idx, act)
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


class HO_OT_HoFaceAddPose(Operator):
    bl_idname = "ho.hoface_add_pose"
    bl_label = "添加姿态"
    bl_description = "新建本工程的 BP- 姿态，或恢复从清单移除的标准项和自定义项。不会读取其他骨架的姿态"
    bl_options = {'UNDO'}
    mode: EnumProperty(items=[('NEW', "新建", "新建自定义姿态和同名输出项"),
                              ('RESTORE', "恢复", "恢复已移出的清单项，保留原来的资产")],
                       options={'SKIP_SAVE'})
    channel: StringProperty(name="名称", description="可省略 BP- 前缀，烘焙键名取前缀之后的部分",
                            options={'SKIP_SAVE'})
    capture: BoolProperty(name="保存当前骨姿", description="关闭时创建空行，待保存后再参与烘焙",
                          default=True, options={'SKIP_SAVE'})
    restore_name: StringProperty(name="恢复", options={'SKIP_SAVE'})
    uid: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        try:
            book = poses.book_for(context.scene)
            self.uid = book.uid
            if book.removed:
                self.restore_name = book.removed[-1].name
            else:
                self.mode = 'NEW'
        except Exception as exc:
            return _cancel(self, exc)
        return context.window_manager.invoke_props_dialog(self, width=335, confirm_text="添加")

    def draw(self, context):
        book = poses.book_for(context.scene)
        if book.removed:
            self.layout.row(align=True).prop(self, 'mode', expand=True)
        if self.mode == 'RESTORE':
            self.layout.prop_search(self, 'restore_name', book, 'removed', text="", icon='RECOVER_LAST')
        else:
            self.layout.prop(self, 'channel', text="BP-")
            self.layout.prop(self, 'capture')

    def execute(self, context):
        try:
            book = poses.book_for(context.scene)
            if self.uid and book.uid != self.uid:
                raise ValueError("表情骨架已切换，请重新添加")
            if self.mode == 'RESTORE':
                poses.restore(context.scene, self.restore_name)
            else:
                idx = poses.append_pose(context.scene, self.channel, self.capture)
                if self.capture:
                    _saved(self, context, idx, poses.actions(book)[idx])
            poses.redraw()
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


class HO_OT_HoFaceRemovePose(Operator):
    bl_idname = "ho.hoface_remove_pose"
    bl_label = "移出姿态清单"
    bl_description = "移出选中行，保留本地资产和已有形态键。可从加号恢复，移出的项不参与烘焙"
    bl_options = {'UNDO'}

    def execute(self, context):
        try:
            poses.unlist(context.scene, poses.book_for(context.scene).token())
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


class HO_OT_HoFaceMovePose(Operator):
    bl_idname = "ho.hoface_move_pose"
    bl_label = "移动清单项"
    bl_description = "只改变排列顺序，保留姿态、键名和绑定关系"
    bl_options = {'UNDO'}
    down: BoolProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        try:
            book = poses.book_for(context.scene)
            dest = book.active + (1 if self.down else -1)
            if not 0 < dest < len(book.rows) or book.active <= 0:
                return {'CANCELLED'}
            book.rows.move(book.active, dest)
            book.active = dest
            poses.redraw()
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


class HO_OT_HoFaceRename(Operator):
    bl_idname = "ho.hoface_rename"
    bl_label = "统一 BP- 资产名称"
    bl_description = "将本清单内的姿态资产和描述改为 BP- 加通道名，保留曲线、缩略图和形态键"
    bl_options = {'UNDO'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        try:
            count = poses.rename_assets(context.scene)
            self.report({'INFO'}, "已整理 %d 个姿态" % count)
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


class HO_OT_HoFaceThumb(Operator):
    bl_idname = "ho.hoface_thumb"
    bl_label = "刷新此姿态缩略图"
    bl_description = "使用已保存姿态与烘焙范围更新姿态货架的小图和大图"
    bl_options = {'UNDO'}

    def execute(self, context):
        try:
            idx = poses.book_for(context.scene).token()
            if idx not in poses.actions(poses.book_for(context.scene)):
                raise ValueError("请选择已保存的姿态")
            thumbnails.refresh(context, idx)
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


class PG_HoFaceConflict(PropertyGroup):
    obj_name: StringProperty()
    key_name: StringProperty()
    previous_name: StringProperty()
    skip: BoolProperty(name="跳过", default=False)


class HO_UL_HoFaceConflicts(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        split = row.split(factor=.35)
        split.label(text=item.obj_name, icon='MESH_DATA')
        display = item.key_name if item.previous_name == item.key_name else item.previous_name + " → " + item.key_name
        split.label(text=display, translate=False)
        row.prop(item, "skip", text="跳过")


def output_index(token):
    if token == props.DERIVED:
        return poses.CLOSE
    if token < 0 or token == poses.CLOSE:
        raise ValueError("BP-neutral 与 BP-chew 是依赖姿态，没有独立输出。闭唇请烘焙 mouthClose 行")
    return token


class HO_OT_HoFaceBake(Operator):
    bl_idname = "ho.hoface_bake"
    bl_label = "烘焙形态键"
    bl_description = "只从当前项目清单中读取已保存的姿态，写入烘焙列中的网格。单键不连带重烘其他键"
    bl_options = {'UNDO'}
    full: BoolProperty(default=False, options={'SKIP_SAVE'})
    token: IntProperty(default=_SELECTED, options={'SKIP_SAVE', 'HIDDEN'})
    skip_existing: BoolProperty(name="跳过全部同名键", default=False, options={'SKIP_SAVE'},
        description="勾选时只创建缺失的键。默认原位更新同名键，保留键顺序和现有值")
    signature: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    conflicts: CollectionProperty(type=PG_HoFaceConflict, options={'SKIP_SAVE'})
    conflict_index: IntProperty(options={'SKIP_SAVE'})
    total: IntProperty(options={'SKIP_SAVE'})
    n_objects: IntProperty(options={'SKIP_SAVE'})
    label: StringProperty(options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        if properties.full:
            return "烘焙清单中已保存且依赖齐全的全部输出，包含自定义键。冲突时可逐项跳过"
        if properties.token == props.DERIVED:
            return "只烘焙 mouthClose，默认使用已保存的 BP-chew 减 BP-jawOpen"
        if properties.token == poses.CLOSE:
            return "BP-chew 只保存咀嚼姿态，需要生成闭唇键时请烘焙 mouthClose 行"
        if properties.token == -1:
            return "BP-neutral 只提供中性基准，没有输出形态键"
        return "只用已保存的 " + _title(context, properties.token) + " 烘焙此键。不会保存手调或重烘其他键"

    def plan(self, scene):
        book = poses.book_for(scene)
        indices = bake.available(book) if self.full else (output_index(_index(book, self.token)),)
        return bake.prepare(scene, indices)

    def inspect(self, scene):
        plan = self.plan(scene)
        self.signature = plan.signature
        self.conflicts.clear()
        for obj, i, label, old in plan.conflicts:
            item = self.conflicts.add()
            item.obj_name, item.key_name, item.previous_name = obj.name, label, old.name
            item.name = obj.name + " · " + label
        self.n_objects = len(plan.objects)
        self.total = len(plan.items)
        self.label = "全部 %d 键" % len(plan.indices) if self.full else poses.name(plan.indices[0], plan.book)
        return plan

    def invoke(self, context, event):
        try:
            if not self.full:
                self.token = _index(poses.book_for(context.scene), self.token)
            plan = self.inspect(context.scene)
            if plan.conflicts:
                return context.window_manager.invoke_props_dialog(self, width=520, confirm_text="确认烘焙")
        except Exception as exc:
            return _cancel(self, exc)
        return self.execute(context)

    def draw(self, context):
        col = self.layout
        count = len(self.conflicts)
        skip = count if self.skip_existing else sum(it.skip for it in self.conflicts)
        col.label(text="%s    ·    %d 个物体    ·    %d 个同名键" %
                       (self.label, self.n_objects, count), icon='ERROR')
        col.prop(self, 'skip_existing')
        area = col.column()
        area.enabled = not self.skip_existing
        area.template_list("HO_UL_HoFaceConflicts", "", self, "conflicts", self,
                           "conflict_index", rows=min(9, max(count, 2)))
        row = col.row()
        row.alert = count > skip
        row.label(text="覆盖 %d    新建 %d    跳过 %d" % (count - skip, self.total - count, skip))

    def execute(self, context):
        try:
            plan = self.plan(context.scene)
            if self.signature and self.signature != plan.signature:
                raise ValueError("确认后列表或范围已经变化，请重新烘焙")
            if plan.conflicts and not self.signature and not self.skip_existing:
                raise ValueError("有同名键，请通过 HoFace 按钮核对冲突，或显式跳过同名键")
            excluded = {(r.obj_name, r.key_name) for r in self.conflicts if r.skip}
            new, updated, skipped = bake.commit(context.scene, plan, self.skip_existing, excluded)
            if not self.full:
                plan.book.select(_index(plan.book, self.token))
            if new + updated:
                bridge.mark(context.scene, 'baked')
            self.report({'INFO'}, "已保存姿态 → 形态键    新建 %d    覆盖 %d    跳过 %d" % (new, updated, skipped))
        except Exception as exc:
            return _cancel(self, exc)
        return {'FINISHED'}


CLASSES = (
    HO_OT_HoFaceStudio, HO_OT_HoFacePrefs, HO_OT_HoFacePreview, HO_OT_HoFaceCollect,
    HO_OT_HoFaceColumn, HO_OT_HoFaceResetLive, HO_OT_HoFaceBook, HO_OT_HoFaceApply,
    HO_OT_HoFaceSelectRig, HO_OT_HoFaceRecord, HO_OT_HoFaceAddPose, HO_OT_HoFaceRemovePose,
    HO_OT_HoFaceMovePose, HO_OT_HoFaceRename, HO_OT_HoFaceThumb, PG_HoFaceConflict, HO_UL_HoFaceConflicts,
    HO_OT_HoFaceBake,
)
