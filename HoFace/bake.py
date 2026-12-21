"""Read a HoFace manifest into an isolated evaluation scene, then commit locally.

Shape keys are in object space.  Only the designated face armature is
evaluated, at the target's Basis.  The user's posed character, body rig, current
shape-key values and selections are not used as capture input.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib

import bpy
import numpy as np
from mathutils import Matrix

from . import poses

ALL = poses.ALL
JAW, CLOSE, TONGUE = poses.JAW, poses.CLOSE, poses.TONGUE
PARTIAL = -2


def targets(scene):
    return [row.object for row in scene.ho_face_targets if row.bake]


def armature_modifier(obj, rig):
    hits = [m for m in obj.modifiers if m.type == 'ARMATURE' and m.object == rig]
    if len(hits) != 1 or hits[0].use_multi_modifier:
        raise ValueError(obj.name + " 必须且只能有一个指向该表情骨架的独立骨架修改器")
    return hits[0]


def validate_objects(scene, rig, objects):
    if not objects:
        raise ValueError("请在物体范围中开启网格的烘焙开关")
    seen = set()
    for o in objects:
        if not o or o.type != 'MESH' or scene.objects.get(o.name) != o:
            raise ValueError("有烘焙目标丢失、不是网格或不在当前场景")
        if o in seen:
            raise ValueError("烘焙列表有重复目标 " + o.name)
        seen.add(o)
        if o.mode != 'OBJECT' or not poses.local(o) or not poses.local(o.data):
            raise ValueError(o.name + " 必须是本地可编辑网格物体，请退出编辑模式")
        if o.data.users - int(o.data.use_fake_user) != 1:
            raise ValueError(o.name + " 共用网格数据，请先转为单用户，防止写入范围外的物体")
        if not len(o.data.vertices) or abs(o.matrix_world.to_3x3().determinant()) < 1e-12:
            raise ValueError(o.name + " 网格为空或变换不可逆")
        key = o.data.shape_keys
        if key and (not poses.local(key) or not key.use_relative or not key.reference_key):
            raise ValueError(o.name + " 需要可编辑的相对形态键")
        armature_modifier(o, rig)


def coords(vertices):
    data = np.empty((len(vertices), 3), dtype=np.float32)
    vertices.foreach_get('co', data.ravel())
    if not np.isfinite(data).all():
        raise ValueError("网格中有无效坐标")
    return data


def basis(o):
    key = o.data.shape_keys
    return coords(key.reference_key.data if key else o.data.vertices)


def rule(book):
    return float(book.tongue_jaw), bool(book.subtract_close)


def sources(i, rules):
    amount, close = rules
    if i == CLOSE and close:
        return i, JAW
    if i == TONGUE and amount:
        return i, PARTIAL
    return i, -1


def dependencies(indices, rules):
    needed = {-1}
    for i in indices:
        needed.update(sources(i, rules))
    if PARTIAL in needed:
        needed.remove(PARTIAL)
        needed.add(JAW)
    return needed


def ensure_sources(acts, indices, rules, book=None):
    absent = dependencies(indices, rules).difference(acts)
    if absent:
        raise ValueError("请先保存所需姿态 " + "、".join(poses.title(i, book) for i in sorted(absent)))


def outputs(book):
    """Return requested BS tokens in the actual row order, never dependency rows."""
    for row in book.rows:
        if row.token not in {-1, CLOSE}:
            yield CLOSE if row.token == poses.DERIVED else row.token


def available(book):
    saved = {p.index for p in book.poses if p.action}
    rules = rule(book)
    return tuple(i for i in outputs(book) if dependencies((i,), rules) <= saved)


def key_name(obj, i, book=None):
    """Find any legacy spelling for reads and conflict checks. New keys use the canonical spelling."""
    canonical = poses.name(i, book)
    keys = obj.data.shape_keys
    if keys:
        matches = [b.name for b in keys.key_blocks if b.name.casefold() == canonical.casefold()]
        if len(matches) > 1:
            raise ValueError(obj.name + " 同时含有多个大小写版本的 " + canonical)
        if matches:
            return matches[0]
    return canonical


def check_existing(obj, key):
    if key == obj.data.shape_keys.reference_key or key.relative_key != obj.data.shape_keys.reference_key:
        raise ValueError(obj.name + " · " + key.name + " 不是相对 Basis 的普通键，请勾选跳过")
    if getattr(key, 'lock_shape', False) or key.vertex_group:
        raise ValueError(obj.name + " · " + key.name + " 存在锁定或顶点组遮罩，请勾选跳过")
    if any(k != key and k.relative_key == key for k in obj.data.shape_keys.key_blocks):
        raise ValueError(obj.name + " · " + key.name + " 被其他键用作基准，请勾选跳过")


@dataclass
class Plan:
    book: object
    objects: list
    indices: tuple
    rules: tuple
    items: list
    conflicts: list
    signature: str


def prepare(scene, indices):
    book = poses.book_for(scene)
    rig = book.rig
    poses.guard_sample(rig)
    entries = poses.actions(book)
    rules = rule(book)
    objects = targets(scene)
    validate_objects(scene, rig, objects)
    indices = tuple(indices)
    if not indices or len(indices) != len(set(indices)) or not set(indices).issubset(outputs(book)):
        raise ValueError("请在清单中选择有输出的已保存姿态")
    ensure_sources(entries, indices, rules, book)
    items, conflicts = [], []
    checks = [scene.as_pointer(), book.uid, rig.as_pointer(), indices, rules]
    for i in sorted(dependencies(indices, rules)):
        checks.append((i, entries[i].as_pointer(), entries[i].get('ho_link_revision', '')))
    for o in objects:
        checks.append((o.as_pointer(), o.name, o.data.as_pointer(), len(o.data.vertices)))
        key = o.data.shape_keys
        for i in indices:
            existing = key_name(o, i, book)
            label = poses.KEYS[i] if i in ALL else existing
            old = key.key_blocks.get(existing) if key else None
            item = (o, i, label, old)
            items.append(item)
            checks.append((label, existing, old.as_pointer() if old else 0))
            if old:
                conflicts.append(item)
    signature = hashlib.sha256(repr(checks).encode('utf8')).hexdigest()
    return Plan(book, objects, indices, rules, items, conflicts, signature)


def local_matrices(h, objects):
    # The face editor is often attached to the head. Resolve its bind transform
    # without baking a head animation into the local mesh.
    world = h.matrix_world.copy()
    if h.parent_type == 'BONE' and h.parent and h.parent.type == 'ARMATURE':
        p = h.parent.pose.bones.get(h.parent_bone)
        if p is None:
            raise ValueError("找不到表情骨架的父骨")
        if not h.parent.data.bones[h.parent_bone].use_relative_parent:
            rest = p.bone.matrix_local @ Matrix.Translation((0., p.bone.length, 0.))
            world = h.parent.matrix_world @ rest @ h.matrix_parent_inverse @ h.matrix_basis
        else:
            world = h.parent.matrix_world @ h.matrix_parent_inverse @ h.matrix_basis
    inv = world.inverted()
    return [inv @ o.matrix_world for o in objects]


@contextmanager
def sandbox(h, objects, matrices, layout):
    """No editing the source, no operators, no changes to its modifier stack."""
    scratch = bpy.data.scenes.new(".HoFace.Eval")
    tmp = []
    try:
        host = h.copy()
        tmp.append(host)
        host.animation_data_clear()
        host.constraints.clear()
        host.parent = None
        host.matrix_world = Matrix.Identity(4)
        scratch.collection.objects.link(host)
        for o, mat in zip(objects, matrices):
            obj = o.copy()
            tmp.append(obj)
            obj.animation_data_clear()
            obj.constraints.clear()
            obj.parent = None
            obj.matrix_world = mat
            obj.active_shape_key_index = 0
            obj.show_only_shape_key = True
            obj.hide_viewport = False
            obj.hide_select = False
            for md in list(obj.modifiers):
                if md.type == 'ARMATURE' and md.object == h:
                    md.object, md.show_viewport = host, True
                else:
                    obj.modifiers.remove(md)
            scratch.collection.objects.link(obj)
        layer = scratch.view_layers[0]
        layer.update()
        graph = layer.depsgraph

        def evaluate(pose):
            layout.put(host, pose, update=False)
            layer.update()
            result = []
            for obj in tmp[1:]:
                evaluated = obj.evaluated_get(graph)
                if len(evaluated.data.vertices) != len(obj.data.vertices):
                    raise ValueError("求值改变了网格点数，已中止")
                result.append(coords(evaluated.data.vertices))
            return np.concatenate(result)

        yield evaluate
    finally:
        for obj in reversed(tmp):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.scenes.remove(scratch)


class Samples:
    """Immutable source selection. read() always reads stored poses, never the UI pose."""
    def __init__(self, scene, plan):
        self.uid = plan.book.uid
        self.rig = plan.book.rig
        self.objects = list(plan.objects)
        self.rules = plan.rules
        self.indices = set(plan.indices)
        self.layout = poses.Layout(self.rig)
        self.matrices = local_matrices(self.rig, self.objects)
        self.parts = {}
        start = 0
        for o in self.objects:
            self.parts[o] = slice(start, start + len(o.data.vertices))
            start += len(o.data.vertices)
        self.units = 1000.0 * scene.unit_settings.scale_length
        self.poses = {}
        self.geometry = {}
        self.read(plan.book, plan.indices)

    def read(self, book, indices, *, replace=False):
        acts = poses.actions(book)
        ensure_sources(acts, indices, self.rules, book)
        needed = dependencies(indices, self.rules)
        saved = {i: self.layout.sample(acts[i]) for i in needed}
        if self.rules[0] and TONGUE in indices:
            saved[PARTIAL] = self.layout.mix(saved[-1], saved[JAW], self.rules[0])
        with sandbox(self.rig, self.objects, self.matrices, self.layout) as evaluate:
            geometry = {i: evaluate(pose) for i, pose in saved.items()}
        if replace:
            self.indices.clear()
            self.poses.clear()
            self.geometry.clear()
        self.indices.update(indices)
        self.poses.update(saved)
        self.geometry.update(geometry)

    def delta(self, i, draft=None):
        a, b = sources(i, self.rules)
        values = draft or {}
        return values.get(a, self.geometry[a]) - values.get(b, self.geometry[b])

    def to_face(self, xyz, points=False):
        out = np.empty_like(xyz, dtype=np.float64)
        for o, mat in zip(self.objects, self.matrices):
            sl = self.parts[o]
            m = np.asarray(mat)
            out[..., sl, :] = xyz[..., sl, :] @ m[:3, :3].T
            if points:
                out[..., sl, :] += m[:3, 3]
        return out[..., [0, 2, 1]] * (self.units, self.units, -self.units)

    def neutral(self):
        return self.to_face(self.geometry[-1], True)

    def bank(self, draft=None):
        # Preview protocol is always ARKit 52. No custom poses or removed
        # channels may fill another slot just because the UI order changed.
        zero = np.zeros_like(self.geometry[-1])
        data = [self.delta(i, draft) if i in self.indices else zero for i in ALL]
        return np.asarray(self.to_face(np.stack(data)), dtype='<f4')

    def draft(self, idx, pose):
        # Read-only UI audition, separate from the saved-pose baking path.
        with sandbox(self.rig, self.objects, self.matrices, self.layout) as evaluate:
            values = {idx: evaluate(pose)}
            if idx == JAW and self.rules[0]:
                values[PARTIAL] = evaluate(self.layout.mix(self.poses[-1], pose, self.rules[0]))
        return values

    def previous(self):
        chunks = []
        for o in self.objects:
            keys = o.data.shape_keys
            if not keys:
                return None
            blocks = [keys.key_blocks.get(key_name(o, i)) for i in ALL]
            if any(k is None or k.relative_key != keys.reference_key or k.vertex_group for k in blocks):
                return None
            chunks.append(np.stack([coords(k.data) for k in blocks]) - basis(o))
        return np.asarray(self.to_face(np.concatenate(chunks, axis=1)), dtype='<f4')


def _put(block, data):
    block.data.foreach_set('co', np.ascontiguousarray(data, dtype=np.float32).ravel())


def commit(scene, plan, skip=False, excluded=()):
    """Preflight all pairs first. Roll back any partial writes, including new Basis."""
    current = prepare(scene, plan.indices)
    if current.signature != plan.signature:
        raise ValueError("烘焙范围、清单或同名键已变化，请重新检查")
    plan = current
    write = [r for r in plan.items if r[3] is None or not (skip or (r[0].name, r[2]) in excluded)]
    if not write:
        return 0, 0, len(plan.conflicts)
    for o, i, label, old in write:
        if old:
            check_existing(o, old)
    samples = Samples(scene, plan)
    neutral = {o: basis(o) for o in plan.objects}
    changes = {i: samples.delta(i) for i in plan.indices}
    for i, values in changes.items():
        if not np.isfinite(values).all():
            raise ValueError(poses.name(i, plan.book) + " 差量无效")
    active = [(o, o.active_shape_key_index, o.show_only_shape_key) for o in plan.objects]
    created, before = [], []
    try:
        for o, i, label, old in write:
            if old:
                block = old
                before.append((o, block, block.name, coords(block.data)))
                # Only an explicitly confirmed overwrite can normalize a
                # legacy ARKit name. Skips and inspection remain read-only.
                if block.name != label:
                    block.name = label
                    if block.name != label:
                        raise ValueError(o.name + " 无法写入标准键名 " + label)
            else:
                if not o.data.shape_keys:
                    base = o.shape_key_add(name="Basis", from_mix=False)
                    created.append((o, base.name))
                    base.value = 0.0
                block = o.shape_key_add(name=label, from_mix=False)
                created.append((o, block.name))
                # Newly created keys can default to full strength on Blender 5.2.
                block.value = 0.0
                block.relative_key = o.data.shape_keys.reference_key
                if block.name != label:
                    raise ValueError(o.name + " 出现意外的键名冲突")
            target = neutral[o] + changes[i][samples.parts[o]]
            _put(block, target)
            if not np.array_equal(coords(block.data), target):
                raise ValueError(o.name + " · " + label + " 写入复核不符")
        for o in plan.objects:
            o.data.shape_keys.update_tag()
            o.data.update()
    except Exception:
        for o, label in reversed(created):
            o.shape_key_remove(o.data.shape_keys.key_blocks[label])
        for o, block, original, data in before:
            if block.name != original:
                block.name = original
            _put(block, data)
            o.data.shape_keys.update_tag()
            o.data.update()
        raise
    finally:
        for o, idx, pin in active:
            o.active_shape_key_index, o.show_only_shape_key = idx, pin
        bpy.context.view_layer.update()
    poses.redraw()
    return len(write) - len(before), len(before), len(plan.items) - len(write)
