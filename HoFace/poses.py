"""Scene-owned HoFace manifests and a deliberately small, data-only pose format.

No project Python, active asset catalog, current selection, or name search is
involved in evaluating a pose.  Only the explicit migration operator enumerates
existing actions.  A manifest is stored in Scene, not on the armature object.
"""
import json
import uuid

import bpy
import numpy as np
from mathutils import Euler, Quaternion

KEYS = tuple("""
browInnerUp browDownLeft browDownRight browOuterUpLeft browOuterUpRight
eyeLookUpLeft eyeLookUpRight eyeLookDownLeft eyeLookDownRight
eyeLookInLeft eyeLookInRight eyeLookOutLeft eyeLookOutRight
eyeBlinkLeft eyeBlinkRight eyeSquintLeft eyeSquintRight eyeWideLeft eyeWideRight
cheekPuff cheekSquintLeft cheekSquintRight noseSneerLeft noseSneerRight
jawOpen jawForward jawLeft jawRight mouthFunnel mouthPucker mouthLeft mouthRight
mouthRollUpper mouthRollLower mouthShrugUpper mouthShrugLower mouthClose
mouthSmileLeft mouthSmileRight mouthFrownLeft mouthFrownRight
mouthDimpleLeft mouthDimpleRight mouthUpperUpLeft mouthUpperUpRight
mouthLowerDownLeft mouthLowerDownRight mouthPressLeft mouthPressRight
mouthStretchLeft mouthStretchRight tongueOut
""".split())
LABELS = tuple("""
内眉抬起 左眉压低 右眉压低 左眉尾抬起 右眉尾抬起
左眼上看 右眼上看 左眼下看 右眼下看 左眼内看 右眼内看 左眼外看 右眼外看
左眨眼 右眨眼 左挤眼 右挤眼 左眼睁大 右眼睁大 鼓腮 左提颊 右提颊 左鼻翼 右鼻翼
张颌 下颌前伸 下颌左移 下颌右移 拢口 噘唇 左偏嘴 右偏嘴 上唇内卷 下唇内卷
耸上唇 耸下唇 闭唇咀嚼 左微笑 右微笑 左撇嘴 右撇嘴 左酒窝 右酒窝
左抬上唇 右抬上唇 左压下唇 右压下唇 左抿唇 右抿唇 左展唇 右展唇 大口吐舌
""".split())
JAW, CLOSE, TONGUE = (KEYS.index(n) for n in ('jawOpen', 'mouthClose', 'tongueOut'))
ALL = tuple(range(52))
assert len(KEYS) == len(LABELS) == 52
OWNER = "ho_face_book"


# 52 is the computed mouthClose row, never an action. Custom token values
# are monotonically allocated per book, irrespective of their UI positions.
DERIVED, FIRST_CUSTOM = 52, 53


def code(idx):
    # Keep script IDs stable when artists rename the asset in Blender.
    if idx >= FIRST_CUSTOM:
        return "B%03d" % idx
    return "D01" if idx == CLOSE else "A%02d" % (idx + 1)


def name(idx, book=None):
    if idx == -1:
        return "neutral"
    if idx in ALL:
        return KEYS[idx]
    if idx == DERIVED:
        return KEYS[CLOSE]
    if book is not None:
        for row in book.rows:
            if row.token == idx and row.channel:
                return row.channel
    raise ValueError("找不到该清单项的输出名称")


def title(idx, book=None):
    if idx == DERIVED:
        return KEYS[CLOSE]
    return "BP-" + ("chew" if idx == CLOSE else name(idx, book))


def redraw():
    """Force the 3D window as well as its sidebar to repaint, even at rest."""
    wm = bpy.context.window_manager
    for window in wm.windows if wm else ():
        for area in window.screen.areas:
            if area.type in {'VIEW_3D', 'PROPERTIES', 'DOPESHEET_EDITOR', 'FILE_BROWSER'}:
                area.tag_redraw()


def custom_name(text):
    value = text.strip()
    if value[:3].casefold() == 'bp-':
        value = value[3:].strip()
    if not value or value[:3].casefold() == 'bp-' or len(value.encode('utf8')) > 60 or not value.isprintable():
        raise ValueError("名称不能为空或重复带 BP-，请限制在 60 个 UTF-8 字节以内")
    if value.casefold() in ('neutral', 'basis', 'chew', *(k.casefold() for k in KEYS)):
        raise ValueError("标准名称已保留。请直接保存至该行，或从加号恢复")
    return value


def local(datablock):
    return (datablock is not None and not datablock.library and not datablock.override_library
            and getattr(datablock, 'is_editable', True))


def rig_of(scene):
    h = scene.ho_face_rig
    if not h or h.type != 'ARMATURE' or scene.objects.get(h.name) != h:
        raise ValueError("请先指定本场景中的表情骨架")
    if not local(scene) or not local(h) or not local(h.data):
        raise ValueError("请使用工程内的本地场景与本地骨架")
    return h


def guard_sample(h):
    if h.mode not in {'OBJECT', 'POSE'} or bpy.context.mode not in {'OBJECT', 'POSE'}:
        raise ValueError("请先退出编辑或绘制模式")
    if bpy.context.screen and bpy.context.screen.is_animation_playing:
        raise ValueError("请先暂停时间轴")
    if any(c.influence and not c.mute for p in h.pose.bones for c in p.constraints):
        raise ValueError("目前仅支持直接手调的面部骨架，请停用骨骼约束")
    if h.data.pose_position != 'POSE':
        raise ValueError("表情骨架当前处于静置位置，请切回姿态位置")


def guard_edit(h):
    guard_sample(h)
    anim = h.animation_data
    if anim and (anim.action or any(not t.mute for t in anim.nla_tracks) or len(anim.drivers)):
        raise ValueError("表情骨架有活动动画、NLA 或驱动，手调前请先停用")


def find_book(scene, h=None):
    h = h or scene.ho_face_rig
    if not h:
        return None
    found = [book for book in scene.ho_face_books if book.rig == h]
    if len(found) > 1:
        raise ValueError("该骨架在 HoFace 中登记了多次，请先检查清单")
    return found[0] if found else None


def book_for(scene):
    h = rig_of(scene)
    book = find_book(scene, h)
    if book is None:
        raise ValueError("当前骨架没有 HoFace 姿态清单，请初始化或导入本工程的姿态")
    if not book.uid or sum(b.uid == book.uid for s in bpy.data.scenes for b in s.ho_face_books) != 1:
        raise ValueError("场景间存在重复的清单标识，请勿共用或复制已登记的清单")
    return book


def curves(a):
    if not local(a) or not a.asset_data:
        raise ValueError("只允许当前工程中的本地姿态资产")
    if (len(a.slots) != 1 or a.slots[0].target_id_type != 'OBJECT'
            or len(a.layers) != 1 or len(a.layers[0].strips) != 1):
        raise ValueError(a.name + " 必须为单对象槽、单层姿态")
    strip = a.layers[0].strips[0]
    bag = strip.channelbag(a.slots[0]) if strip.type == 'KEYFRAME' else None
    if not bag:
        raise ValueError(a.name + " 缺少姿态曲线")
    return bag.fcurves


def validate_tag(a, idx, book=None):
    if (a.get('ho_code') != code(idx) or a.get('ho_channel') != name(idx, book)
            or a.get('ho_index') != idx):
        raise ValueError(a.name + " 的通道标记与 " + code(idx) + " 不符")


def actions(book):
    """Return only the direct pointers of this scene/rig. Never auto-repair by name."""
    tokens = {r.token for r in book.rows}
    if len(tokens) != len(book.rows) or -1 not in tokens or min(tokens) < -1:
        raise ValueError("清单有重复项或缺少 BP-neutral")
    custom = [custom_name(r.channel).casefold() for r in book.rows if r.token >= FIRST_CUSTOM]
    if len(custom) != len(set(custom)):
        raise ValueError("清单内有同名的自定义键")
    found = {}
    for entry in book.poses:
        i, a = entry.index, entry.action
        if i not in tokens or i == DERIVED or i in found:
            raise ValueError("清单存在重复或无效的姿态编号")
        if not a or a.get(OWNER) != book.uid:
            raise ValueError(code(i) + " 资产丢失或归属不符，不会按名称自动替换")
        validate_tag(a, i, book)
        if not local(a) or not a.asset_data or len(a.slots) != 1 or a.slots[0].handle != entry.handle:
            raise ValueError(code(i) + " 资产已外链、移除或更换槽位")
        found[i] = a
    if -1 not in found:
        raise ValueError("缺少 BP-neutral 中性姿态")
    return found


def _attach(book, i, a):
    if a.get(OWNER):
        raise ValueError(a.name + " 已归属另一份清单")
    entry = book.poses.add()
    entry.index, entry.action, entry.handle = i, a, a.slots[0].handle
    a[OWNER] = book.uid


def _new_book(scene, h):
    if find_book(scene, h):
        raise ValueError("该表情骨架已有清单")
    book = scene.ho_face_books.add()
    book.uid, book.rig = uuid.uuid4().hex, h
    book.tongue_jaw = 0.
    book.make_rows()
    return book


class Layout:
    """Rows in pose-bone order. Only explicit local L/R/S paths can be read."""
    def __init__(self, h):
        self.paths = {}
        self.identity = np.zeros((len(h.pose.bones), 10), np.float32)
        self.identity[:, 3:6] = 1
        self.quats = []
        self.pins = []
        self.modes = tuple(p.rotation_mode for p in h.pose.bones)
        self.names = tuple(p.name for p in h.pose.bones)
        if not self.names:
            raise ValueError("表情骨架没有可用的骨骼")
        attrs = {}
        for row, p in enumerate(h.pose.bones):
            mode = p.rotation_mode
            rot = 'rotation_euler'
            if mode == 'QUATERNION':
                rot = 'rotation_quaternion'
                self.identity[row, 6] = 1
                self.quats.append(row)
            elif mode == 'AXIS_ANGLE':
                rot = 'rotation_axis_angle'
                self.identity[row, 8] = 1
            attrs.setdefault(rot, []).append(row)
            if p.name.startswith("PIN_"):
                self.pins.append(row)
                continue
            for field, offset in (('location', 0), ('scale', 3), (rot, 6)):
                path = p.path_from_id(field)
                for i in range(len(getattr(p, field))):
                    self.paths[(path, i)] = row, offset + i
        self.rotations = {k: np.asarray(v) for k, v in attrs.items()}

    def snapshot(self, h):
        bones = h.pose.bones
        q = self.identity.copy()
        for field, start, length, which in self._fields():
            vec = np.empty((len(bones), length), np.float32)
            bones.foreach_get(field, vec.ravel())
            q[which, start:start+length] = vec[which]
        if not np.isfinite(q).all():
            raise ValueError("姿态中有无效的数值")
        return q

    def _fields(self):
        yield 'location', 0, 3, slice(None)
        yield 'scale', 3, 3, slice(None)
        for field, which in self.rotations.items():
            yield field, 6, 3 if field == 'rotation_euler' else 4, which

    def put(self, h, pose, update=True):
        bones = h.pose.bones
        if pose.shape != (len(bones), 10) or not np.isfinite(pose).all():
            raise ValueError("骨架或姿态数据已变化")
        for field, start, size, which in self._fields():
            if isinstance(which, slice) or len(which) == len(bones):
                vec = np.ascontiguousarray(pose[:, start:start+size], dtype=np.float32)
            else:
                vec = np.empty((len(bones), size), np.float32)
                bones.foreach_get(field, vec.ravel())
                vec[which] = pose[which, start:start+size]
            bones.foreach_set(field, vec.ravel())
        h.update_tag(refresh={'OBJECT', 'DATA'})
        if update:
            bpy.context.view_layer.update()
            redraw()

    def sample(self, a, writable=False):
        pose = self.identity.copy()
        seen = set()
        for fc in curves(a):
            pair = (fc.data_path, fc.array_index)
            if pair not in self.paths or pair in seen:
                raise ValueError(a.name + " 存在重复、非面骨或无效的曲线 " + fc.data_path)
            pts = fc.keyframe_points
            if (len(pts) != 1 or len(fc.modifiers) or len(fc.sampled_points) or fc.mute
                    or (writable and fc.lock) or abs(pts[0].co.x - 1) > 1e-5):
                raise ValueError(a.name + " 需为第 1 帧的可用单帧姿态，不能有曲线修改器")
            seen.add(pair)
            pose[self.paths[pair]] = pts[0].co.y
        if not np.isfinite(pose).all():
            raise ValueError(a.name + " 含无效骨姿")
        if self.quats and np.min(np.linalg.norm(pose[self.quats, 6:10], axis=1)) < 1e-7:
            raise ValueError(a.name + " 含零长度四元数")
        return pose

    def mix(self, base, jaw, t):
        out = base + np.float32(t) * (jaw - base)
        for i in self.quats:
            out[i, 6:10] = Quaternion(base[i, 6:10]).slerp(Quaternion(jaw[i, 6:10]), t)
        return out


def migrate(scene):
    """One-time import, only for unowned, marked, complete local HoFace libraries."""
    h = rig_of(scene)
    if find_book(scene, h):
        raise ValueError("本场景已有该骨架的清单")
    stamp = h.get('ho_pose_set')
    if not stamp or not isinstance(stamp, str) or tuple(json.loads(h.get('ho_capture_channels', '[]'))) != KEYS:
        raise ValueError("骨架没有已知的 HoFace 标记。新骨架请从中性创建清单")
    if sum(o.type == 'ARMATURE' and o.get('ho_pose_set') == stamp for o in bpy.data.objects) != 1:
        raise ValueError("多个骨架使用同一批旧姿态，无法安全判断归属")
    candidates = {}
    layout = Layout(h)
    for a in bpy.data.actions:
        if a.get('ho_pose_set') != stamp or not a.get('ho_code'):
            continue
        i = a.get('ho_index')
        if type(i) is not int or i not in range(-1, 52) or i in candidates:
            raise ValueError(a.name + " 编号重复或无效")
        if a.get(OWNER):
            raise ValueError(a.name + " 已被登记到另一份清单，不能跨项目接管")
        validate_tag(a, i)
        layout.sample(a)
        if a.slots[0].name_display != h.name:
            raise ValueError(a.name + " 的原始槽位与输入骨架不符")
        candidates[i] = a
    if len(candidates) != 53:
        raise ValueError("旧清单不完整，找到 %d/53 个有效姿态，未自动补齐" % len(candidates))
    book = _new_book(scene, h)
    # Only the old complete marked libraries stored a full pose on an open jaw.
    book.tongue_jaw = .89
    try:
        for i in sorted(candidates):
            _attach(book, i, candidates[i])
    except Exception:
        for a in candidates.values():
            if a.get(OWNER) == book.uid:
                del a[OWNER]
        scene.ho_face_books.remove(len(scene.ho_face_books) - 1)
        raise
    return book


def _add_curve(bag, path, axis, value):
    fc = bag.new(path, index=axis)
    pt = fc.keyframe_points.insert(1, float(value), options={'FAST'})
    pt.interpolation = 'CONSTANT'
    return fc


def _create(book, layout, idx, pose):
    a = bpy.data.actions.new(title(idx, book))
    try:
        a['ho_index'], a['ho_code'], a['ho_channel'] = idx, code(idx), name(idx, book)
        a.use_fake_user = True
        slot = a.slots.new('OBJECT', book.rig.name)
        strip = a.layers.new('HoFace').strips.new(type='KEYFRAME')
        bag = strip.channelbag(slot, ensure=True).fcurves
        for (path, axis), pos in layout.paths.items():
            _add_curve(bag, path, axis, pose[pos])
        a.asset_mark()
        a.asset_data.description = title(idx, book)
        a.asset_data.tags.new("HoFace")
        a['ho_preview_dirty'] = True
        _attach(book, idx, a)
        return a
    except Exception:
        bpy.data.actions.remove(a)
        raise


def initialize(scene):
    h = rig_of(scene)
    guard_edit(h)
    layout = Layout(h)
    if not layout.paths:
        raise ValueError("骨架没有可编辑的控制点")
    book = _new_book(scene, h)
    try:
        _create(book, layout, -1, layout.identity)
    except Exception:
        scene.ho_face_books.remove(len(scene.ho_face_books) - 1)
        raise
    return book


def apply_pose(scene, idx):
    book = book_for(scene)
    h = book.rig
    guard_edit(h)
    a = actions(book).get(idx)
    if not a:
        raise ValueError(title(idx, book) + " 尚未登记，请先调整并记录")
    layout = Layout(h)
    layout.put(h, layout.sample(a))
    book.current = idx
    book.select(idx)
    return a


def record(scene, idx):
    book = book_for(scene)
    if idx == -1:
        raise ValueError("BP-neutral 是中性基准，不能直接写回")
    if idx == DERIVED or not any(row.token == idx for row in book.rows):
        raise ValueError("此项没有可保存的骨姿")
    h = book.rig
    guard_edit(h)
    layout = Layout(h)
    pose = layout.snapshot(h)
    if layout.pins and not np.allclose(pose[layout.pins], layout.identity[layout.pins], atol=1e-7):
        raise ValueError("静态 PIN 骨骼发生移动，请先还原")
    a = actions(book).get(idx)
    if a is None:
        a = _create(book, layout, idx, pose)
    else:
        # In-place updates preserve users, asset ID, preview, tags and other poses.
        old = layout.sample(a, writable=True)
        bag = curves(a)
        existing = {(fc.data_path, fc.array_index): fc for fc in bag}
        added, changed = [], []
        try:
            for pair, pos in layout.paths.items():
                if pose[pos] == old[pos]:
                    continue
                fc = existing.get(pair)
                if fc is None:
                    added.append(_add_curve(bag, *pair, pose[pos]))
                else:
                    changed.append((fc, float(old[pos])))
                    fc.keyframe_points[0].co = (1, float(pose[pos]))
                    fc.update()
            if not np.allclose(layout.sample(a), pose, atol=1e-7, rtol=0):
                raise ValueError("写回后与当前骨姿不符")
        except Exception:
            for fc, prev in changed:
                fc.keyframe_points[0].co = (1, prev)
                fc.update()
            for fc in reversed(added):
                bag.remove(fc)
            raise
        if added or changed:
            a['ho_preview_dirty'] = True
            a['ho_link_revision'] = uuid.uuid4().hex
            a.update_tag()
    book.current = idx
    book.select(idx)
    return a


def append_pose(scene, text, capture=True):
    """Create a channel from this rig. Never look up a pose by a global name."""
    book = book_for(scene)
    actions(book)
    value = custom_name(text)
    for rows in (book.rows, book.removed):
        if any(r.channel.casefold() == value.casefold() for r in rows):
            raise ValueError("同名姿态已存在于清单或可恢复列表")
    token = max(book.next_token, 1 + max(r.token for rows in (book.rows, book.removed) for r in rows))
    row = book.rows.add()
    row.channel, row.token, row.name = value, token, "BP-" + value
    try:
        if capture:
            record(scene, token)
        book.select(token)
        book.next_token = token + 1
    except Exception:
        book.rows.remove(len(book.rows) - 1)
        raise
    return token


def unlist(scene, token):
    """Keep the action, slot, owner and existing shape keys, including on reload."""
    book = book_for(scene)
    if token == -1:
        raise ValueError("BP-neutral 是所有姿态的基准，不能移除")
    index = next((n for n, r in enumerate(book.rows) if r.token == token), None)
    if index is None:
        raise ValueError("选中的清单项已经变化")
    row = book.rows[index]
    i = next((n for n, p in enumerate(book.poses) if p.index == token), None)
    old = book.removed.add()
    old.token, old.position, old.channel = token, index, row.channel
    old.name = title(token, book)
    if i is not None:
        entry = book.poses[i]
        old.saved_action, old.saved_handle = entry.action, entry.handle
        book.poses.remove(i)
    book.rows.remove(index)
    if token == book.current:
        book.current = -1
    book.active = min(index, len(book.rows) - 1)
    redraw()


def restore(scene, label):
    book = book_for(scene)
    index = book.removed.find(label)
    if index < 0:
        raise ValueError("请先选择要恢复的项")
    old = book.removed[index]
    token = old.token
    if token < 0 or any(r.token == token for r in book.rows):
        raise ValueError("该项已在当前清单内")
    if old.saved_handle and not old.saved_action:
        raise ValueError("原资产已被删除，无法恢复")
    row = book.rows.add()
    row.token, row.name, row.channel = token, old.name, old.channel
    added = old.saved_action is not None
    try:
        if added:
            entry = book.poses.add()
            entry.index, entry.action, entry.handle = token, old.saved_action, old.saved_handle
        registered = actions(book)
        if added:
            Layout(book.rig).sample(registered[token])
    except Exception:
        if added:
            book.poses.remove(len(book.poses)-1)
        book.rows.remove(len(book.rows)-1)
        raise
    book.rows.move(len(book.rows)-1, min(old.position, len(book.rows)-1))
    book.removed.remove(index)
    book.select(token)
    redraw()
    return token


def rename_assets(scene):
    """Explicit display-name migration, confined to the current whitelist."""
    book = book_for(scene)
    acts = actions(book)
    for r in book.rows:
        r.name = title(r.token, book)
    for idx, action in acts.items():
        label = title(idx, book)
        if action.name != label:
            action.name = label
        action.asset_data.description = label
    redraw()
    return len(acts)


def additive(layout, base, neutral, source, amount):
    """Local pose delta against the book neutral. Leave static pins untouched."""
    if not 0 <= amount <= 1:
        raise ValueError("叠加强度超出范围")
    result = base.copy()
    result[:, :6] += np.float32(amount) * (source[:, :6] - neutral[:, :6])
    # Local rotations compose as rotations, including the quaternion hemisphere.
    def quat(v, mode):
        if mode == 'QUATERNION':
            return Quaternion(v[6:10]).normalized()
        if mode == 'AXIS_ANGLE':
            return Quaternion(v[7:10], v[6])
        return Euler(v[6:9], mode).to_quaternion()

    for i in np.flatnonzero(np.any(source[:, 6:] != neutral[:, 6:], axis=1)):
        mode = layout.modes[i]
        delta = quat(neutral[i], mode).inverted() @ quat(source[i], mode)
        rot = quat(base[i], mode) @ Quaternion().slerp(delta, amount)
        if mode == 'QUATERNION':
            result[i, 6:10] = rot
        elif mode == 'AXIS_ANGLE':
            axis, angle = rot.to_axis_angle()
            result[i, 6:10] = (angle, *axis)
        else:
            result[i, 6:9] = rot.to_euler(mode, Euler(base[i, 6:9], mode))
    return result


class MixPreview:
    """One explicit gesture, always relative to the snapshot taken on entry."""
    def __init__(self, scene, idx):
        book = book_for(scene)
        guard_edit(book.rig)
        acts = actions(book)
        if idx < 0 or idx not in acts:
            raise ValueError("请选择已保存的来源姿态")
        self.layout = Layout(book.rig)
        self.rig = book.rig
        self.uid = book.uid
        self.target = book.current
        self.origin = self.layout.snapshot(self.rig)
        self.neutral = self.layout.sample(acts[-1])
        self.action = acts[idx]
        self.source = self.layout.sample(self.action)
        self.amount = None

    def update(self, scene, amount):
        book = book_for(scene)
        if self.uid != book.uid or book.rig != self.rig or book.current != self.target:
            raise ValueError("表情架或编辑目标已切换，请重新叠加")
        if amount != self.amount:
            guard_edit(self.rig)
            result = additive(self.layout, self.origin, self.neutral, self.source, amount)
            self.layout.put(self.rig, result)
            self.amount = amount

    def cancel(self, scene):
        if self.amount is None:
            return
        book = find_book(scene, self.rig)
        if (book is not None and book.uid == self.uid and book.current == self.target
                and self.layout.names == tuple(pb.name for pb in self.rig.pose.bones)):
            self.layout.put(self.rig, self.origin)
        self.amount = None


def mix_pose(scene, idx, amount):
    trial = MixPreview(scene, idx)
    trial.update(scene, amount)
    return trial.action
