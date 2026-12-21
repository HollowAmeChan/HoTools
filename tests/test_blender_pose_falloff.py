"""Blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python this_file"""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

if not bpy.app.background or "--factory-startup" not in sys.argv:
    raise RuntimeError("Run only in an isolated background factory process")

# Deliberately never enable or import HoFace.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Utils import pose_falloff as tool
from Utils.bone_selection import selectable_pose_bones


def close(a, b):
    assert (a-b).length < 2.e-6, (a, b)


def test():
    bpy.ops.object.armature_add()
    h = bpy.context.object
    bpy.ops.object.mode_set(mode='EDIT')
    e = h.data.edit_bones
    e.remove(e[0])

    def place(name, head, parent=None, connect=False):
        b = e.new(name)
        b.head = head
        b.tail = Vector(head) + Vector((0., 1., 0.))
        b.roll = .34
        if parent:
            b.parent = e[parent]
            b.use_connect = connect

    for side, x in (('.L', 1.), ('.R', -1.)):
        place('base'+side, (x, 0., 0.))
        place('connected'+side, (x, 1., 0.), 'base'+side, True)
        place('tip'+side, (x, 2.05, 0.), 'connected'+side)
    place('near', (1., 0., .1))
    place('independent', (4., 0., 0.))
    bpy.ops.object.mode_set(mode='POSE')
    p = h.pose.bones
    h.scale = (1., 2., 1.)
    p['base.L'].rotation_mode = 'XYZ'
    p['base.L'].rotation_euler.z = .24
    p['tip.L'].bone.use_local_location = False
    bpy.context.view_layer.update()
    dt = Vector((.2, .035, -.14))
    old = {b.name: b.head.copy() for b in p}
    alone = tool.Movement(h, seeds=['base.L'])
    assert alone.label == '空间' and alone.default_radius > 0.
    assert 'near' in alone.influence(.5, 'LINEAR')
    alone.distances(True)
    assert alone.label == '沿骨链'
    assert set(alone.influence(10., 'SMOOTH')) == {'base.L', 'tip.L'}
    alone.move(dt)
    bpy.context.view_layer.update()
    for n in ['base.L', 'connected.L', 'tip.L']:
        close(p[n].head, old[n]+dt)
    close(p['near'].head, old['near'])
    assert p['connected.L'].location.length == 0
    alone.restore()
    bpy.context.view_layer.update()
    for n in old:
        close(p[n].head, old[n])
    try:
        tool.Movement(h, seeds=['connected.L'])
    except ValueError as exc:
        assert '连接骨' in str(exc)
    else:
        raise AssertionError("Connected bone was directly moved")
    # A partially moving ancestor must not amplify its descendant's drag.
    child = tool.Movement(h, seeds=['tip.L', 'connected.L'], mirror=True)
    child.distances(True)
    weights = child.influence(8., 'LINEAR')
    k = weights['base.L'][0]
    assert .4 < k < .6 and weights['tip.R'] == (1., -1)
    for i in range(20):
        child.move(dt)
    bpy.context.view_layer.update()
    close(p['tip.L'].head, old['tip.L']+dt)
    close(p['base.L'].head, old['base.L']+dt*k)
    close(p['connected.L'].head, old['connected.L']+dt*k)
    close(p['tip.R'].head, old['tip.R']+Vector((-dt.x, dt.y, dt.z)))
    close(p['independent'].head, old['independent'])
    # Switching modes after an edit must never change the original distances.
    chain = child.distance.copy()
    child.distances(False)
    child.distances(True)
    assert chain == child.distance and child.influence(8., 'LINEAR') == weights
    assert p['connected.L'].location.length == p['connected.R'].location.length == 0.
    child.restore()
    bpy.context.view_layer.update()
    for n in old:
        close(p[n].head, old[n])
    p['tip.R'].bone.hide_select = True
    p['base.R'].lock_location = (True, True, True)
    f = tool.Movement(h, seeds=['base.L', 'tip.L'], mirror=True)
    f.distances(True)
    assert sorted(f.influence(10., 'CONSTANT')) == ['base.L', 'tip.L']
    f.move(dt)
    bpy.context.view_layer.update()
    close(p['tip.L'].head, old['tip.L']+dt)
    close(p['tip.R'].head, old['tip.R'])
    f.restore()
    bpy.context.view_layer.update()
    # Unassigned bones and Solo differ between Blender versions. Never
    # apply a transform to a control not visible in this specific version.
    focus = h.data.collections.new('Primary')
    for bone in h.data.bones:
        for c in list(bone.collections):
            c.unassign(bone)
        if bone.name != 'near':
            focus.assign(bone)
    focus.is_solo = True
    bpy.context.view_layer.update()
    shown = {pb.name for pb in bpy.context.visible_pose_bones}
    assert ('near' in selectable_pose_bones(bpy.context, h)) == ('near' in shown)
    g = tool.Movement(h, seeds=['base.L'])
    assert set(g.influence(30., 'CONSTANT')) <= shown
    assert 'tip.R' not in g.weights
    print("PASS standalone pose move, posed chain, spatial neighbor, hierarchy, locks, rollback, X, Solo")


test()
