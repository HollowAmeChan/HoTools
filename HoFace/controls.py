"""Mirror the armature's native bone collections in the HoFace panel."""
import bpy
from bpy.props import BoolProperty, StringProperty

from Utils.bone_selection import selectable_pose_bones
from . import poses


def tree(cols, depth=0, *, expanded_only=False):
    """Use the rig's display order. Children need not have globally unique prefixes."""
    for col in cols:
        yield col, depth
        if not expanded_only or col.is_expanded:
            yield from tree(col.children, depth + 1, expanded_only=expanded_only)


def _visible(col):
    """An invisible branch must not leak bones shared with other collections."""
    if not col.is_visible_effectively:
        return set()
    return {b.name for c, _ in tree([col]) if c.is_visible_effectively for b in c.bones}


class HO_OT_HoFaceControls(bpy.types.Operator):
    bl_idname = 'ho.hoface_controls'
    bl_label = "选择集合中的控制点"
    bl_options = {'UNDO'}

    collection: StringProperty(options={'SKIP_SAVE'})
    extend: BoolProperty(default=False, options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        return (f"选择「{properties.collection}」及其可见子集合中的可选骨骼"
                "\nShift 点击追加选择")

    def invoke(self, context, event):
        self.extend = event.shift
        return self.execute(context)

    def execute(self, context):
        try:
            h = poses.rig_of(context.scene)
            col = h.data.collections_all.get(self.collection)
            if col is None:
                raise ValueError("此骨骼集合已改名或移除")
            if not col.is_visible_effectively:
                return {'CANCELLED'}
            selectable = selectable_pose_bones(context, h)
            wanted = _visible(col).intersection(selectable)
            # A stale button, a hidden group or locked bones must not change
            # mode, the active rig, selection, visibility or Solo state.
            if not wanted:
                return {'CANCELLED'}
            if bpy.ops.ho.hoface_select_rig() != {'FINISHED'}:
                return {'CANCELLED'}
            active = None
            for name, pb in selectable.items():
                selected = name in wanted
                if not selected and self.extend:
                    continue
                if selected and active is None:
                    active = pb.bone
                if hasattr(pb, 'select'):
                    pb.select = selected
                else:
                    pb.bone.select = selected
            h.data.bones.active = active
            context.view_layer.update()
            poses.redraw()
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw(box, context):
    h = context.scene.ho_face_rig
    if not h or h.type != 'ARMATURE' or not h.data.collections:
        return
    roots = h.data.collections
    can_select = (h.visible_get() and not h.hide_select and h.mode in {'OBJECT', 'POSE'}
                  and context.mode in {'OBJECT', 'POSE'})
    selectable = selectable_pose_bones(context, h).keys() if can_select else set()
    groups = box.column()
    for c, depth in tree(roots, expanded_only=True):
        split = groups.split(factor=.8, align=True)
        row = split.row(align=True)
        if depth:
            row.separator(factor=min(depth, 4) * .8)
        if c.children:
            row.prop(c, "is_expanded", text="", emboss=False,
                     icon='TRIA_DOWN' if c.is_expanded else 'TRIA_RIGHT')
        else:
            row.label(text="", icon='BLANK1')
        row.prop(c, "is_solo", text="", icon='SOLO_ON' if c.is_solo else 'SOLO_OFF', emboss=False)
        prop = 'is_visible_effectively' if roots.is_solo_active or not c.is_visible_ancestors else 'is_visible'
        row.prop(c, prop, text=c.name, translate=False, toggle=True)
        pick = split.row(align=True)
        pick.enabled = not _visible(c).isdisjoint(selectable)
        pick.operator("ho.hoface_controls", text="全选").collection = c.name
