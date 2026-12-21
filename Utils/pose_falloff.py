"""Pose-mode translation kernel. No pose library or add-on registration required."""
import heapq
import math

import bpy
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

from .bone_selection import selectable_pose_bones


_moving = None


def active(rig=None):
    return _moving is not None and (rig is None or rig == _moving)


def _along_chain(edges, sources):
    # Hidden, connected and locked bones still contribute the length of a path,
    # but their transform channels are never eligible for writes.
    graph = {name: [] for name in edges}
    for name, edge in edges.items():
        if edge:
            parent, length = edge
            graph[name].append((parent, length))
            graph[parent].append((name, length))
    dist = {name: 0. for name in sources}
    queue = [(0., n) for n in sources]
    heapq.heapify(queue)
    while queue:
        d, n = heapq.heappop(queue)
        if d > dist[n]:
            continue
        for name, length in graph[n]:
            cost = d + length
            if cost < dist.get(name, math.inf):
                dist[name] = cost
                heapq.heappush(queue, (cost, name))
    return dist


# t is the fraction of the radius remaining, not the distance travelled.
CURVES = (
    ('SMOOTH', '平滑', lambda t: t*t*(3.-2.*t)),
    ('LINEAR', '线性', lambda t: t),
    ('SHARP', '锐利', lambda t: t*t),
    ('ROOT', '根形', math.sqrt),
    ('SPHERE', '球形', lambda t: math.sqrt(t*(2.-t))),
    ('CONSTANT', '恒定', lambda t: 1.),
)
_CURVE = {key: f for key, _, f in CURVES}
_NAMES = {key: label for key, label, _ in CURVES}


def _selected(pb):
    return pb.select if hasattr(pb, 'select') else pb.bone.select


def _near(coords, sources, target, out):
    if not sources:
        return
    tree = KDTree(len(sources))
    for i, name in enumerate(sources):
        tree.insert(coords[name], i)
    tree.balance()
    for name in target:
        out[name] = tree.find(coords[name])[2]


class Movement:
    """Recompute from a frozen pose. A hidden or locked mirror is never written."""
    def __init__(self, rig, *, seeds=None, active=None, mirror=None, units=1000.):
        self.rig = rig
        self.units = units
        self.mirror = rig.pose.use_mirror_x if mirror is None else mirror
        visible = selectable_pose_bones(bpy.context, rig)
        self.bones = {n: p for n, p in visible.items() if not p.bone.use_connect and not all(p.lock_location)}
        wanted = set(seeds) if seeds is not None else {n for n, p in visible.items() if _selected(p)}
        self.seeds = [n for n in self.bones if n in wanted]
        if not self.seeds:
            if any(p.bone.use_connect for n, p in visible.items() if n in wanted):
                raise ValueError("连接骨只跟随父级。请选中可平移的父骨或控制骨")
            raise ValueError("请先选中可见、未锁定位移的姿态骨")
        if active is None and rig.data.bones.active:
            active = rig.data.bones.active.name
        self.active = active if active in self.seeds else self.seeds[0]
        self.metric = rig.matrix_world.to_3x3()
        self.coords = {}
        self.original = {}
        self.mates = {}
        self.axis = {}
        self.parent = {}
        self.order = []
        # Keep one live ancestor per directly movable bone. Inherited motion
        # counts toward the falloff, so selecting parent + child cannot double G.
        ancestor = {}
        self.edges = {}
        for p in rig.pose.bones:
            n = p.name
            # Freeze links before the first drag, even if C is first pressed
            # after moving. Never measure a chain in the temporary pose.
            self.edges[n] = ((p.parent.name, (self.metric @ (p.head-p.parent.head)).length)
                             if p.parent else None)
            par = ancestor.get(p.parent.name) if p.parent else None
            ancestor[n] = n if n in self.bones else par
            if n not in self.bones:
                continue
            self.order.append(n)
            self.parent[n] = par
            self.original[n] = p.location.copy()
            self.coords[n] = self.metric @ p.head
            mate = bpy.utils.flip_name(n)
            self.mates[n] = mate if mate != n and mate in self.bones else None
        self.touched = set()
        self.weights = {}
        self.distance = {}
        self.distances(False)

    @property
    def label(self):
        return '沿骨链' if self.connected else '空间'

    @property
    def default_radius(self):
        bone = self.bones[self.active]
        length = (self.metric @ (bone.tail - bone.head)).length
        nearby = min((d for d in self.distance.values() if 1.e-7 < d < math.inf), default=0.)
        return max(1.e-4, max(nearby * 1.6, length * 2.) * self.units)

    def distances(self, connected):
        self.connected = connected
        d = {}
        if connected:
            along = _along_chain(self.edges, self.seeds)
            d = {n: along[n] for n in self.bones if n in along}
        else:
            _near(self.coords, self.seeds, self.bones, d)
        self.distance = d

    def influence(self, radius, curve):
        if radius <= 0:
            raise ValueError("衰减半径必须为正")
        f = _CURVE[curve]
        # A pair reached from both sides uses the larger influence, never
        # the sum. Equal distances use the active side as the X origin.
        direct = {n: f(1. - d/radius) for n, d in self.distance.items() if d < radius}
        weights = {}
        side = self.bones[self.active].bone.head_local.x
        for n, w in direct.items():
            if n in weights:
                continue
            other = self.mates[n] if self.mirror else None
            if not other:
                weights[n] = (w, 1)
            else:
                opposite = direct.get(other, 0.)
                sign = 1
                if (opposite > w or (opposite == w and
                        (side or 1.)*self.bones[n].bone.head_local.x < 0.)):
                    sign = -1
                power = max(w, opposite)
                weights[n] = (power, sign)
                weights[other] = (power, -sign)
        self.weights = weights
        return weights

    def _basis(self, n):
        if n not in self.axis:
            pb = self.bones[n]
            rest = pb.bone.matrix_local.to_3x3()
            if pb.parent:
                # Parent-relative basis of a local translation channel.
                transform = pb.bone.convert_local_to_pose(
                    pb.matrix_basis, pb.bone.matrix_local,
                    parent_matrix=pb.parent.matrix, parent_matrix_local=pb.parent.bone.matrix_local)
                axes = []
                for col in Matrix.Identity(3).col:
                    moved = transform.copy()
                    moved.translation += col
                    inv = pb.bone.convert_local_to_pose(
                        moved, pb.bone.matrix_local, parent_matrix=pb.parent.matrix,
                        parent_matrix_local=pb.parent.bone.matrix_local, invert=True)
                    axes.append(inv.translation - pb.location)
                self.axis[n] = Matrix(axes).transposed()
            else:
                self.axis[n] = rest.inverted() if pb.bone.use_local_location else Matrix.Identity(3)
        return self.axis[n]

    def move(self, delta):
        # delta is armature-local. Reflect the change, never the starting pose.
        for n in self.touched.difference(self.weights):
            self.bones[n].location = self.original[n]
        self.touched = set(self.weights)
        moved = {}
        zero = Vector((0., 0., 0.))
        for n in self.order:
            inherited = moved.get(self.parent[n], zero)
            if n not in self.weights:
                if inherited is not zero:
                    moved[n] = inherited
                continue
            w, sign = self.weights[n]
            p = self.bones[n]
            requested = Vector((delta[0]*sign, delta[1], delta[2])) * w
            # A weaker child follows a stronger parent. A stronger child
            # receives only the remainder, including through a connected link.
            extra = requested - inherited
            for i, value in enumerate(requested):
                if value * inherited[i] >= 0. and abs(value) <= abs(inherited[i]):
                    extra[i] = 0.
            inv = self._basis(n)
            change = inv @ extra
            for i, lock in enumerate(p.lock_location):
                if lock:
                    change[i] = 0.
            p.location = self.original[n] + change
            moved[n] = inherited + inv.inverted() @ change
        self.rig.update_tag(refresh={'OBJECT', 'DATA'})

    def restore(self):
        for n in self.touched:
            self.bones[n].location = self.original[n]
        self.touched.clear()
        self.rig.update_tag(refresh={'OBJECT', 'DATA'})
