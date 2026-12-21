"""Read-only mirror check for editable face rigs (armature-local X).

Builders can register a topology-checked correspondence for coincident lip,
lash or deliberately asymmetric art. No changes to mesh attributes/exports.
"""
from collections import Counter
import hashlib

import bpy
import numpy as np
from mathutils.kdtree import KDTree
from . import bake, poses


_MAP = '_ho_face_mirror_v1'


def _topology(obj):
    edges = np.empty(len(obj.data.edges) * 2, np.int32)
    obj.data.edges.foreach_get('vertices', edges)
    digest = hashlib.sha256(edges.tobytes()).hexdigest()
    return 'v%d_%s' % (len(obj.data.vertices), digest[:32])


def _valid(pair, n):
    return (len(pair) == n and all(0 <= j < n and pair[j] == i
                                   for i, j in enumerate(pair)))


def remember(rig, obj, pair, note=''):
    """Register *verified*, mesh-local zero-based pairs. Never guess across islands."""
    pair = [int(i) for i in pair]
    if not _valid(pair, len(obj.data.vertices)):
        raise ValueError(obj.name + ' 顶点对应必须覆盖整个网格，且正反向一致')
    if _MAP not in rig.data:
        rig.data[_MAP] = {}
    record = dict(pairs=pair, note=str(note))
    if note:
        # Record just the asymmetric offsets. A gleam exception may not
        # exempt the entire eye object (or a tongue the entire face).
        mat = np.asarray(bake.local_matrices(rig, [obj])[0])
        xyz = bake.basis(obj) @ mat[:3, :3].T + mat[:3, 3]
        diff = xyz * (-1., 1., 1.) - xyz[pair]
        keep = np.flatnonzero(np.linalg.norm(diff, axis=1) > 1.e-6)
        if len(keep):
            record.update(indices=keep.tolist(), offsets=diff[keep].ravel().tolist())
    rig.data[_MAP][_topology(obj)] = record


def _pairs(rig, obj, xyz, eps):
    record = rig.data.get(_MAP, {}).get(_topology(obj))
    if record is not None:
        indices = record['pairs']
        if not _valid(indices, len(xyz)):
            raise ValueError(obj.name + ' 已存镜像对应无效')
        baseline = np.zeros_like(xyz)
        if 'indices' in record:
            keep = np.asarray(record['indices'], dtype=int)
            offsets = np.asarray(record['offsets']).reshape(-1, 3)
            if (len(offsets) != len(keep) or not np.isfinite(offsets).all() or
                    np.any(keep < 0) or np.any(keep >= len(xyz))):
                raise ValueError(obj.name + ' 美术偏移记录无效')
            baseline[keep] = offsets
        return indices, str(record.get('note', '')), baseline
    # A nearest hit alone is insufficient at coincident seams. Mark such
    # vertices unverified instead of claiming a one-to-one mirror.
    tree = KDTree(len(xyz))
    for j, co in enumerate(xyz):
        tree.insert(co, j)
    tree.balance()
    pair = []
    for co in xyz:
        near = tree.find_range(co * (-1, 1, 1), eps)
        pair.append(near[0][1] if len(near) == 1 else -1)
    return [j if j >= 0 and pair[j] == i else -1 for i, j in enumerate(pair)], '', np.zeros_like(xyz)


def _name(name):
    return bpy.utils.flip_name(name)


def _matching_collections(a, b):
    """Shared collections or side-paired branches under matching parents."""
    def paths(bone):
        result = set()
        for c in bone.collections:
            branch = []
            while c is not None:
                branch.append(c.name)
                c = c.parent
            result.add(tuple(branch))
        return result

    left, right = paths(a), paths(b)
    # Keep shared/favorites branches as-is, including names that happen
    # to end with a side. Only compare distinct memberships by reflection.
    return {tuple(map(_name, path)) for path in left - right} == right - left


def audit(rig, objects, *, tolerance=1.e-6, weight_limit=None):
    """Check rest axes, naming, membership, support, and actual weighted response.

    tolerance is in armature units. Only the specified rig's deform groups count.
    Set weight_limit explicitly for a particular delivery target.
    """
    bones = rig.data.bones
    lookup = {b.name: _name(b.name) for b in bones}
    issues = Counter()
    examples = {}
    notes = []
    pairs = center = verified = unverified = max_weights = 0
    head_gap = tail_gap = weight_gap = 0.
    lanes = {}

    def problem(tag, item):
        issues[tag] += 1
        examples.setdefault(tag, str(item))

    reflect = np.array((-1., 1., 1.))
    for b in bones:
        key = b.name
        peer = lookup[key]
        p = bones.get(peer)
        if p is None or lookup.get(peer) != key:
            problem('缺镜像骨', key)
            continue
        lane = b.get('ho_lip_lane')
        if lane:
            src = lanes.setdefault(lane, {})
            i = b.get('ho_lip_order', -1)
            if i in src:
                problem('唇序重复', key)
            src[i] = key
        if key == peer:
            center += 1
        elif key > peer:
            continue
        else:
            pairs += 1
        if ((key.endswith('_L') and b.head_local.x <= 0.) or
                (key.endswith('_R') and b.head_local.x >= 0.)):
            problem('侧别反向', key)
        dh = float(np.linalg.norm(np.asarray(b.head_local)*reflect - p.head_local))
        dt = float(np.linalg.norm(np.asarray(b.tail_local)*reflect - p.tail_local))
        head_gap, tail_gap = max(dh, head_gap), max(dt, tail_gap)
        if max(dh, dt) > tolerance:
            problem('中线偏移' if b == p else '静置不镜像', key)
        rot = np.asarray(b.matrix_local)[:3, :3] * reflect[:, None] * reflect
        if np.max(np.abs(rot - np.asarray(p.matrix_local)[:3, :3])) > 1.e-5:
            problem('局部轴不镜像', key)
        if (b.parent and _name(b.parent.name)) != (p.parent and p.parent.name):
            problem('父骨不对应', key)
        if (b.use_deform != p.use_deform or b.hide_select != p.hide_select or
                not _matching_collections(b, p)):
            problem('集合或属性不一致', key)
    for lane, src in lanes.items():
        n = len(src)
        if n < 4 or n % 2 or set(src) != set(range(n)):
            problem('唇线缺段', lane)
        else:
            for i, key in src.items():
                if src[-i % n] != lookup[key]:
                    problem('唇序不镜像', key)

    support = set()
    moment = Counter()
    anchors = {}
    seam = {name: [] for row in lanes.values() for name in row.values()}
    matrices = bake.local_matrices(rig, objects)
    for obj, mat in zip(objects, matrices):
        bake.armature_modifier(obj, rig)
        group = {g.index: g.name for g in obj.vertex_groups
                 if g.name in lookup and bones[g.name].use_deform}
        mat = np.asarray(mat)
        xyz = bake.basis(obj) @ mat[:3, :3].T + mat[:3, 3]
        mapping, reason, baseline = _pairs(rig, obj, xyz, tolerance)
        deviation = xyz * reflect - baseline
        if reason:
            notes.append(obj.name + ' · ' + reason)
        weights = []
        for v in obj.data.vertices:
            row = {group[g.group]: g.weight for g in v.groups
                   if g.group in group and g.weight > 0.}
            weights.append(row)
            if not row:
                continue
            support.update(row)
            max_weights = max(max_weights, len(row))
            if weight_limit and len(row) > weight_limit:
                problem('权重超限', '%s[%d]' % (obj.name, v.index))
            if abs(sum(row.values())-1.) > 1.e-5:
                problem('权重未归一', '%s[%d]' % (obj.name, v.index))
            for name, value in row.items():
                moment[name] += value * xyz[v.index, 0]
                if name in seam and value >= 1. - 1.e-5:
                    seam[name].append((obj, v.index))
                    anchors[name] = xyz[v.index]
        for i, j in enumerate(mapping):
            if j < 0:
                unverified += 1
                continue
            verified += 1
            if j < i:
                continue
            if np.linalg.norm(deviation[i] - xyz[j]) > tolerance:
                problem('网格镜像偏差', '%s[%d]' % (obj.name, i))
            for a, b in ((i, j), (j, i)):
                gap = max((abs(w - weights[b].get(lookup[k], 0.))
                           for k, w in weights[a].items()), default=0.)
                weight_gap = max(gap, weight_gap)
                if gap > 1.e-5:
                    problem('权重不镜像', '%s[%d↔%d]' % (obj.name, a, b))
                    break

    for b in bones:
        if b.use_deform and b.name not in support:
            problem('无权重的变形骨', b.name)
        elif (b.name in support and b.name.endswith(('_L', '_R')) and
              moment[b.name] * b.head_local.x < -tolerance**2):
            problem('控制点与权重分居两侧', b.name)
    edges = {}
    for lane, src in lanes.items():
        for i, n in src.items():
            verts = seam[n]
            if len(verts) != 1:
                problem('唇线缺少独立支点', n)
                continue
            obj, index = verts[0]
            if np.linalg.norm(anchors[n] - bones[n].head_local) > tolerance:
                problem('唇点偏离支点', n)
            if obj not in edges:
                edges[obj] = {tuple(sorted(e.vertices)) for e in obj.data.edges if e.use_seam}
            nxt = seam.get(src.get((i+1) % len(src)), [])
            if (len(nxt) != 1 or nxt[0][0] != obj or
                    tuple(sorted((index, nxt[0][1]))) not in edges[obj]):
                problem('唇线偏离缝合边', n)
    if not objects or not verified:
        problem('缺少可验证的配对顶点', rig.name)
    if unverified:
        issues['未确认的顶点'] = unverified
    return dict(ok=not issues, pairs=pairs, center=center, head_gap=head_gap,
                tail_gap=tail_gap, weight_gap=weight_gap, max_weights=max_weights,
                vertices=verified, lanes={k: len(src) for k, src in lanes.items()},
                issues=dict(issues), examples=examples, notes=notes)


class HO_OT_HoFaceSymmetry(bpy.types.Operator):
    bl_idname = 'ho.hoface_check_mirror'
    bl_label = "检查表情镜像"
    bl_description = ("只读检查表情架的静置位置、局部轴、集合、唇线与烘焙物体的左右权重"
                      "\n报告最大单点权重数。重合点或特殊美术结构需要绑定时登记顶点配对")

    def execute(self, context):
        try:
            scene = context.scene
            rig = poses.rig_of(scene)
            if rig.mode == 'EDIT':
                raise ValueError("请先退出编辑模式")
            objects = bake.targets(scene)
            bake.validate_objects(scene, rig, objects)
            result = audit(rig, objects)
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        print("HoFace mirror", result)
        if result['ok']:
            self.report({'INFO'}, "镜像通过 · %d 对 · 中线 %d · 最多 %d 权重" %
                        (result['pairs'], result['center'], result['max_weights']))
        else:
            tags = '，'.join('%s %d' % item for item in list(result['issues'].items())[:3])
            first = next(iter(result['examples'].values()), '')
            self.report({'WARNING'}, tags + (' · ' + first if first else ''))
        return {'FINISHED'}
