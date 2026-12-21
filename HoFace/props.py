"""Scene-owned HoFace manifests. Stable tokens survive deletion and sorting."""
import bpy
from bpy.props import (BoolProperty, CollectionProperty, FloatProperty,
                       IntProperty, PointerProperty, StringProperty)
from bpy.types import PropertyGroup
from . import poses

DERIVED = 52
ORDER = (-1,) + poses.ALL[:poses.CLOSE + 1] + (DERIVED,) + poses.ALL[poses.CLOSE + 1:]


def rig_poll(self, obj):
    return obj.type == 'ARMATURE'


def mesh_poll(self, obj):
    return obj.type == 'MESH'


class PG_HoFacePose(PropertyGroup):
    index: IntProperty()
    action: PointerProperty(type=bpy.types.Action)
    handle: IntProperty()


class PG_HoFaceRow(PropertyGroup):
    token: IntProperty()
    channel: StringProperty()
    # Only populated on removed rows. A removed asset stays local to this
    # exact manifest. It cannot be adopted by a name search in another book.
    saved_action: PointerProperty(type=bpy.types.Action)
    saved_handle: IntProperty()
    position: IntProperty()


class PG_HoFaceBook(PropertyGroup):
    uid: StringProperty()
    rig: PointerProperty(type=bpy.types.Object, poll=rig_poll)
    poses: CollectionProperty(type=PG_HoFacePose)
    rows: CollectionProperty(type=PG_HoFaceRow)
    removed: CollectionProperty(type=PG_HoFaceRow)
    active: IntProperty(default=0, min=0)
    current: IntProperty(default=-1, min=-1)
    next_token: IntProperty(default=53, min=53)
    subtract_close: BoolProperty(name="mouthClose 减去 jawOpen", default=True,
        description="开启时取 BP-chew 减 BP-jawOpen。关闭时取 BP-chew 减 BP-neutral")
    # First-generation books sometimes left the old .89 RNA default unset.
    # Do not reinterpret them when a file is opened. New books explicitly
    # write zero and never link tongueOut to jawOpen.
    tongue_jaw: FloatProperty(default=.89, min=0, max=1, options={'HIDDEN'})

    def token(self):
        if not 0 <= self.active < len(self.rows):
            raise ValueError("请选中清单中的一行")
        return self.rows[self.active].token

    def select(self, token):
        for i, row in enumerate(self.rows):
            if row.token == token:
                self.active = i
                return
        raise ValueError("此项已移出清单，请从右侧加号恢复")

    def make_rows(self):
        if self.rows or self.removed:
            raise ValueError("不能重建已有的姿态清单")
        for token in ORDER:
            row = self.rows.add()
            row.token = token
            row.name = poses.title(token)


CLASSES = (PG_HoFacePose, PG_HoFaceRow, PG_HoFaceBook)
SCENE = {
    'ho_face_books': CollectionProperty(type=PG_HoFaceBook),
    'ho_face_rig': PointerProperty(type=bpy.types.Object, poll=rig_poll, name="表情骨架",
                                    description="只使用当前场景里为该骨架登记的本地姿态"),
    'ho_face_tools_open': BoolProperty(name="制作工具", default=False),
    'ho_face_rule_open': BoolProperty(name="烘焙选项", default=False),
    'ho_face_live_open': BoolProperty(name="实时接收", default=False),
    'ho_face_scope_open': BoolProperty(name="物体范围", default=False, description="逐个切换物体的面捕和烘焙范围，两组开关独立"),
    'ho_face_follow_asset': BoolProperty(name="跟随姿态资产", default=True,
        description="在 Blender 姿态货架选中本清单的资产时定位对应行，不自动写回或烘焙"),
}


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    for key, prop in SCENE.items():
        setattr(bpy.types.Scene, key, prop)


def unregister():
    for key in reversed(SCENE):
        delattr(bpy.types.Scene, key)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
