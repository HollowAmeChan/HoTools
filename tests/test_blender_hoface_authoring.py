"""Blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python this_file"""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import bpy
import numpy as np

if not bpy.app.background or "--factory-startup" not in sys.argv:
    raise RuntimeError("Run only in a background factory test process")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import HoFace
from HoFace import bake, bridge, follow, launch, poses, props, workbench


def fails(func, text):
    try:
        func()
    except ValueError as exc:
        assert text in str(exc), str(exc)
    else:
        raise AssertionError("Expected rejection: " + text)


def rig(label):
    bpy.ops.object.armature_add()
    h = bpy.context.object
    h.name = label
    h.pose.bones[0].rotation_mode = 'XYZ'
    return h


def mesh(h, label):
    data = bpy.data.meshes.new(label)
    data.from_pydata([(-.01, 0, 0), (.01, 0, 0), (0, 0, .01)], [], [(0, 1, 2)])
    ob = bpy.data.objects.new(label, data)
    scene.collection.objects.link(ob)
    ob.vertex_groups.new(name=h.pose.bones[0].name).add([0, 1, 2], 1., 'REPLACE')
    m = ob.modifiers.new("Face", 'ARMATURE')
    m.object = h
    return ob


def stamp(o, i):
    return bake.coords(o.data.shape_keys.key_blocks[bake.key_name(o, i)].data).tobytes()


def test_collection_shortcuts():
    from HoFace import controls
    h = rig('Picker')
    scene.ho_face_rig = h
    # Names intentionally disagree with membership. Only the native
    # collection tree can define selection or visibility.
    names = ("Tongue_01", "spare", "Tooth_Upper_01", "handle")
    bpy.ops.object.mode_set(mode='EDIT')
    for i, name in enumerate(names):
        b = h.data.edit_bones.new(name)
        b.head, b.tail = (0, -i, 0), (0, -i, .1)
    bpy.ops.object.mode_set(mode='OBJECT')
    groups = h.data.collections
    fav, root = groups.new('A'), groups.new('B')
    one = groups.new('first', parent=root)
    two = groups.new('second', parent=root)
    three = groups.new('nested', parent=two)
    for b in h.data.bones:
        for c in list(b.collections):
            c.unassign(b)
    for name, c in zip(names, (one, one, two, three)):
        c.assign(h.data.bones[name])
    fav.assign(h.data.bones[names[0]])
    op = bpy.ops.ho.hoface_controls

    def selected():
        return {p.name for p in h.pose.bones if (p.select if hasattr(p, "select") else p.bone.select)}

    root.is_visible = False
    assert op(collection=fav.name) == {'FINISHED'} and selected() == {names[0]}
    assert op(collection=one.name) == {'CANCELLED'} and selected() == {names[0]}
    root.is_visible = True
    root.is_expanded = False
    assert one not in {c for c, d in controls.tree(groups, expanded_only=True)}
    assert op(collection=root.name) == {'FINISHED'} and selected() == set(names)
    assert not root.is_expanded
    root.is_expanded = True
    two.is_expanded = True
    assert (three, 2) in list(controls.tree(groups, expanded_only=True))
    assert op(collection=one.name) == {'FINISHED'} and selected() == set(names[:2])
    three.is_visible = False
    assert op(collection=two.name) == {'FINISHED'} and selected() == {names[2]}
    one.name = 'renamed'
    assert op(collection=one.name, extend=True) == {'FINISHED'}
    assert selected() == set(names[:3])
    assert op(collection=one.name) == {'FINISHED'} and selected() == set(names[:2])
    root.is_visible = False
    one.is_solo = three.is_solo = True
    assert op(collection=one.name) == {'FINISHED'} and selected() == set(names[:2])
    assert op(collection=three.name, extend=True) == {'FINISHED'}
    assert selected() == {names[0], names[1], names[3]}
    assert op(collection=fav.name) == {'CANCELLED'}
    assert not root.is_visible and not three.is_visible and one.is_solo and three.is_solo
    h.data.bones[names[0]].hide_select = True
    p = h.pose.bones[names[1]]
    hide = p if hasattr(p, 'hide') else p.bone
    hide.hide = True
    old = selected()
    assert op(collection=one.name) == {'CANCELLED'}
    assert selected() == old and hide.hide and h.data.bones[names[0]].hide_select
    one.is_solo = three.is_solo = False
    bpy.ops.object.mode_set(mode='OBJECT')
    print("PASS native hierarchy, visible-only selection, rename, hidden, shared, lock and multi-Solo")


def test_mirror_and_falloff():
    from mathutils import Vector
    from HoFace import symmetry
    from Utils import pose_falloff as falloff
    # Lip metadata belongs only to the mirror audit, never to translation.
    h = rig('Mouth')
    scene.ho_face_rig = h
    names = ('Top', 'Upper_L', 'Corner_L', 'Lower_L', 'Bottom', 'Lower_R', 'Corner_R', 'Upper_R')
    points = [(0, 0, 1), (2, 0, 1), (5, 0, .9), (2, 0, .8),
              (0, 0, .8), (-2, 0, .8), (-5, 0, .9), (-2, 0, 1)]
    bpy.ops.object.mode_set(mode='EDIT')
    h.data.edit_bones.remove(h.data.edit_bones[0])
    for n, co in zip(names, points):
        b = h.data.edit_bones.new(n)
        b.head = co
        b.tail = Vector(co) + Vector((0., .5, 0.))
    bpy.ops.object.mode_set(mode='OBJECT')
    data = bpy.data.meshes.new("seam")
    data.from_pydata(points, [(i, (i+1) % len(points)) for i in range(len(points))], [])
    for e in data.edges:
        e.use_seam = True
    ob = bpy.data.objects.new("lip", data)
    scene.collection.objects.link(ob)
    ob.modifiers.new('Face', 'ARMATURE').object = h
    for i, n in enumerate(names):
        b = h.data.bones[n]
        b['ho_lip_lane'] = 'outer'
        b['ho_lip_order'] = i
        ob.vertex_groups.new(name=n).add([i], 1., 'REPLACE')
    bpy.context.view_layer.update()
    assert symmetry.audit(h, [ob])['ok']
    # Side-specific branches are native collections too. Verify ancestors.
    root = h.data.collections.new('controls')
    side_l = h.data.collections.new('eye_L', parent=root)
    side_r = h.data.collections.new('eye_R', parent=root)
    leaf_l = h.data.collections.new('spark_L', parent=side_l)
    leaf_r = h.data.collections.new('spark_R', parent=side_r)
    leaf_l.assign(h.data.bones['Upper_L'])
    leaf_r.assign(h.data.bones['Upper_R'])
    assert symmetry.audit(h, [ob])['ok']
    side_r.name = 'other'
    assert symmetry.audit(h, [ob])['issues']['集合或属性不一致']
    side_r.name = 'eye_R'
    mapping = [(-i) % len(names) for i in range(len(names))]
    fails(lambda: symmetry.remember(h, ob, mapping[:-1]), '覆盖')
    symmetry.remember(h, ob, mapping)
    report = symmetry.audit(h, [ob], weight_limit=4)
    assert report['ok'] and report['pairs'] == 3 and report['max_weights'] == 1, report
    up, down = ob.vertex_groups['Upper_R'], ob.vertex_groups['Lower_R']
    up.remove([7])
    down.remove([5])
    up.add([5], 1., 'REPLACE')
    down.add([7], 1., 'REPLACE')
    report = symmetry.audit(h, [ob])
    assert report['issues']['权重不镜像'] and report['issues']['唇线偏离缝合边']
    h.data.bones['Upper_R']['ho_lip_order'] = 5
    assert symmetry.audit(h, [ob])['issues']['唇序重复']
    h.data.bones['Upper_R']['ho_lip_order'] = 7
    h.pose.use_mirror_x = True
    p = h.pose.bones
    p['Upper_R'].location.y = .45
    p['Corner_L'].lock_location[2] = True
    lay = poses.Layout(h)
    start = lay.snapshot(h)
    f = falloff.Movement(h, seeds=['Upper_L'])
    assert f.label == '空间'
    weights = f.influence(3., 'SMOOTH')
    assert set(weights) == {'Top', 'Upper_L', 'Upper_R', 'Lower_L', 'Lower_R', 'Bottom'}
    assert weights['Lower_L'][0] > weights['Top'][0] > 0.
    f.move((.1, .2, .3))
    assert abs(p['Upper_R'].location.x+.1) < 1e-6 and abs(p['Upper_R'].location.y-.65) < 1e-6
    assert 0 < p['Top'].location.y < .2
    for k, _, _ in falloff.CURVES:
        full = f.influence(5., k)
        assert full['Upper_L'][0] == 1. and 0. < full['Corner_L'][0] <= 1.
        f.move((.2, .3, .1))
        assert abs(p['Corner_L'].location.z) < 1e-6
    f.influence(.5, 'LINEAR')
    f.move((.4, 0., 0.))
    assert p['Top'].location.length == 0. and p['Corner_L'].location.length == 0.
    assert 'Lower_L' in f.weights
    f.move((.2, .4, .6))
    assert p['Lower_L'].location.length > 0.
    f.restore()
    assert np.array_equal(lay.snapshot(h), start)
    hide = p['Upper_R'] if hasattr(p['Upper_R'], 'hide') else p['Upper_R'].bone
    hide.hide = True
    f = falloff.Movement(h, seeds=['Upper_L'])
    assert 'Upper_R' not in f.influence(20., 'CONSTANT')
    f.move((.1, .1, .1))
    assert abs(p['Upper_R'].location.y-.45) < 1.e-6
    f.restore()
    assert np.array_equal(lay.snapshot(h), start)
    print("PASS geometry-only falloff, all curves, visibility, lock, relative X, radius rollback and mirror audit")


def test():
    first, second = rig('A'), rig('B')
    a, b, extra = mesh(first, 'Face'), mesh(second, 'Face'), mesh(first, 'Highlights')
    assert first.pose.bones[0].name == second.pose.bones[0].name
    scene.ho_face_rig = first
    assert bpy.ops.ho.hoface_book(import_marked=False) == {'FINISHED'}
    assert bpy.ops.ho.hoface_collect() == {'FINISHED'}
    rows = scene.ho_face_targets
    assert [e.object for e in rows] == [a, extra]
    book = poses.book_for(scene)
    assert len(book.rows) == 54
    assert workbench.output_index(props.DERIVED) == poses.CLOSE
    fails(lambda: workbench.output_index(poses.CLOSE), '依赖')
    fails(lambda: bake.prepare(scene, poses.ALL), '保存')
    for i in poses.ALL:
        first.pose.bones[0].location.x = (i + 1) * .0001
        book.select(i)
        if i == 29:
            assert bpy.ops.ho.hoface_record() == {'FINISHED'}
        else:
            poses.record(scene, i)
    original = poses.actions(book)
    assert len(original) == 53 and not first.get('ho_pose_set') and not first.get(poses.OWNER)
    # Same bone names on a different rig really do accept the other action.
    second.pose.blend_pose_from_action(original[29], blend_factor=1., evaluation_time=1.)
    assert abs(second.pose.bones[0].location.x - .003) < 1e-7
    print("PASS Blender accepted a foreign single-slot pose on an identically named bone")
    scene.ho_face_rig = second
    fails(lambda: poses.book_for(scene), '没有')
    poses.initialize(scene)
    second.pose.bones[0].location.x = .009
    foreign = poses.record(scene, 29)
    fails(lambda: bake.prepare(scene, [29]), '修改器')
    scene.ho_face_rig = first
    assert not follow.select_local(scene, foreign.as_pointer())
    old = original[29]
    old.name = "Edited display name"
    first.name = "Renamed Face Rig"
    assert follow.select_local(scene, old.as_pointer()) and book.token() == 29
    assert not follow.select_local(scene, foreign.as_pointer()) and book.token() == 29
    row = next(r for r in book.poses if r.index == 29)
    row.action = foreign
    fails(lambda: bake.prepare(scene, [29]), '归属')
    row.action = old
    # Unlisted local actions never affect recorded sampling.
    clone = old.copy()
    clone.asset_mark() if not clone.asset_data else None
    assert poses.actions(book)[29] == old
    wrong = next(iter(poses.curves(clone)))
    wrong.data_path = 'location'
    row.action = clone
    fails(lambda: bake.commit(scene, bake.prepare(scene, [29])), "无效")
    assert not a.data.shape_keys and not extra.data.shape_keys
    row.action = old
    bpy.data.actions.remove(clone)
    poses.apply_pose(scene, 29)
    first.pose.bones[0].location.x = .013  # Unsaved hand edit must never enter any bake.
    rows[0].enabled = False
    rows[1].bake = False
    book['naming'] = 1  # Stale setting from an old file.
    assert bpy.ops.ho.hoface_bake(full=True) == {'FINISHED'}
    assert not extra.data.shape_keys and not b.data.shape_keys
    assert len(a.data.shape_keys.key_blocks) == 53
    # Legacy project settings can never introduce a second ARKit convention.
    assert not hasattr(book, "naming")
    assert all(k[0].islower() for k in poses.KEYS)
    assert [b.name for b in a.data.shape_keys.key_blocks][1:] == list(poses.KEYS)
    blocks = a.data.shape_keys.key_blocks
    blocks['jawOpen'].name = 'JawOpen'
    legacy = bake.prepare(scene, (poses.JAW,))
    assert legacy.conflicts[0][2] == 'jawOpen' and legacy.conflicts[0][3].name == 'JawOpen'
    assert bake.commit(scene, legacy, excluded={(a.name, 'jawOpen')}) == (0, 0, 1)
    assert bake.commit(scene, legacy, skip=True) == (0, 0, 1)
    assert 'JawOpen' in blocks and 'jawOpen' not in blocks
    blocks['JawOpen'].name = 'JAWOPEN'
    fails(lambda: bake.commit(scene, legacy), '变化')
    blocks['JAWOPEN'].name = 'JawOpen'
    assert bake.commit(scene, legacy) == (0, 1, 0)
    assert 'jawOpen' in blocks and 'JawOpen' not in blocks and len(blocks) == 53
    assert all(b.name[0].islower() for b in list(blocks)[1:])
    sample = lambda i: a.data.shape_keys.key_blocks[poses.KEYS[i]].data[2].co.x
    assert abs(sample(29)-.003) < 1e-7 and abs(first.pose.bones[0].location.x-.013) < 1e-7
    assert abs(sample(36)-(.0037-.0025)) < 1e-7
    assert book.tongue_jaw == 0. and abs(sample(51)-.0052) < 1e-7
    # A v1 book that omitted the RNA default must still decode its stored poses correctly.
    book.property_unset("tongue_jaw")
    assert abs(book.tongue_jaw - .89) < 1e-6
    assert bake.commit(scene, bake.prepare(scene, (51,))) == (0, 1, 0)
    assert abs(sample(51)-(.0052-.0025*.89)) < 1e-7
    book.tongue_jaw = 0.
    assert bake.commit(scene, bake.prepare(scene, (51,))) == (0, 1, 0)
    assert abs(sample(51)-.0052) < 1e-7
    packet = dict(type='hoface.preview', version=2, tracked=True, weights={'mouthPucker':.75})
    assert HoFace._apply_packet(scene, packet)
    assert a.data.shape_keys.key_blocks['mouthPucker'].value == 0
    rows[0].enabled = True
    HoFace._apply_packet(scene, packet)
    assert a.data.shape_keys.key_blocks['mouthPucker'].value == .75
    assert HoFace._apply_packet(scene, dict(packet, weights={'MouthPucker':.5, 'Basis':.8}))
    assert a.data.shape_keys.key_blocks['mouthPucker'].value == .5
    assert a.data.shape_keys.reference_key.value == 0.
    HoFace._apply_packet(scene, packet)
    # The active action can animate the visible rig. It must not enter a
    # single-key bake. Hand editing is still guarded while the action is set.
    first.animation_data_create().action = original[51]
    bpy.context.view_layer.update()
    fails(lambda: poses.guard_edit(first), '活动动画')
    assert bake.commit(scene, bake.prepare(scene, (29,))) == (0, 1, 0)
    assert abs(sample(29)-.003) < 1e-7
    first.animation_data_clear()
    first.pose.bones[0].location.x = .013
    rows[0].bake = False
    fails(lambda: bake.prepare(scene, [29]), '烘焙')
    rows[0].bake = True
    same = bake.prepare(scene, (29,))
    assert len(same.conflicts) == 1
    poses.record(scene, 29)
    fails(lambda: bake.commit(scene, same), '变化')
    assert abs(sample(29)-.003) < 1e-7
    assert bake.commit(scene, bake.prepare(scene, (29,)), skip=True) == (0, 0, 1)
    assert abs(sample(29)-.003) < 1e-7
    assert bake.commit(scene, bake.prepare(scene, (29,))) == (0, 1, 0)
    assert abs(sample(29)-.013) < 1e-7
    assert a.data.shape_keys.key_blocks['mouthPucker'].value == .75
    # Only the selected output changes, even for jaw-dependent keys.
    deps = [stamp(a, k) for k in (36, 51)]
    poses.apply_pose(scene, 24)
    first.pose.bones[0].location.x = .0035
    poses.record(scene, 24)
    plan = bake.prepare(scene, [24])
    assert bpy.ops.ho.hoface_bake(signature=plan.signature) == {'FINISHED'}
    assert abs(sample(24)-.0035) < 1e-7 and [stamp(a, k) for k in (36, 51)] == deps
    book.select(props.DERIVED)
    plan = bake.prepare(scene, [36])
    assert bpy.ops.ho.hoface_bake(signature=plan.signature) == {'FINISHED'}
    assert abs(sample(36)-.0002) < 1e-7 and stamp(a, 51) == deps[1]
    # A failed write must roll back existing values and remove a newly added Basis.
    rows[1].bake = True
    before = stamp(a, 29)
    first.pose.bones[0].location.x = .005
    poses.record(scene, 29)
    real = bake._put
    hits = []
    def injected(*args):
        hits.append(1)
        if len(hits) == 2:
            raise ValueError("injected")
        real(*args)
    a.data.shape_keys.key_blocks['mouthPucker'].name = 'MouthPucker'
    with patch.object(bake, '_put', injected):
        fails(lambda: bake.commit(scene, bake.prepare(scene, [29])), "injected")
    assert 'MouthPucker' in a.data.shape_keys.key_blocks
    assert before == stamp(a, 29) and not extra.data.shape_keys
    a.data.shape_keys.key_blocks['MouthPucker'].name = 'mouthPucker'
    assert not any(s.name.startswith('.HoFace.Eval') for s in bpy.data.scenes)
    plan = bake.prepare(scene, (29,))
    assert bake.commit(scene, plan, excluded={(a.name, 'mouthPucker')}) == (1, 0, 1)
    assert stamp(a, 29) == before and abs(extra.data.shape_keys.key_blocks[1].data[2].co.x-.005) < 1e-7
    # Sharing a mesh with any out-of-scope object is not isolation.
    duplicate = a.copy()
    scene.collection.objects.link(duplicate)
    fails(lambda: bake.prepare(scene, (29,)), '单用户')
    bpy.data.objects.remove(duplicate, do_unlink=True)
    # Cross-file armature append contains no manifest. A foreign Action cannot
    # be looked up via a coincidentally matching slot, key or bone name.
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        lib = str(root / 'private.blend')
        bpy.data.libraries.write(lib, {first, old}, fake_user=True)
        with bpy.data.libraries.load(lib, link=False) as (src, dst):
            dst.objects = [first.name]
            dst.actions = [old.name]
        assert dst.objects[0] != first
        other = dst.objects[0]
        scene.collection.objects.link(other)
        scene.ho_face_rig = other
        fails(lambda: poses.book_for(scene), '没有')
        assert not follow_test(scene, dst.actions[0])
        scene.ho_face_rig = first
        assert not follow.select_local(scene, dst.actions[0].as_pointer())
        with bpy.data.libraries.load(lib, link=True) as (src, dst):
            dst.actions = [old.name]
        row.action = dst.actions[0]
        fails(lambda: poses.actions(book), '外链')
        row.action = old
        assert not follow.select_local(scene, dst.actions[0].as_pointer())
        # No commands or file names from a preview session are accepted.
        request = root / 'request.json'
        request.write_text('{"id":1,"key":29,"path":"ignore"}', encoding='utf8')
        fails(lambda: bridge._request(root, 0), '姿态编号')
        request.write_text('{"id":1,"key":29}', encoding='utf8')
        assert bridge._request(root, 0) == (1, 29) and bridge._request(root, 1) is None
        (root/'HoFaceStudio.exe').touch()
        assert launch.studio_exe(str(root)) == root/'HoFaceStudio.exe'
        fails(lambda: launch.studio_exe('//file'), '绝对目录')
    # Every icon has its own target. A click on another row must never
    # silently save into the row selected before that click.
    assert poses.title(24) == "BP-jawOpen" and poses.title(36) == "BP-chew"
    assert poses.title(props.DERIVED) == "mouthClose"
    assert poses.title(-1) == "BP-neutral"
    assert poses.title(51) == "BP-tongueOut"
    for name in ("", "BP-", "BP-BP-Smile", "basis", "JawOpen", "BP-mouthClose", "你" * 21):
        fails(lambda: poses.append_pose(scene, name), "")
    layer = poses.Layout(first)
    read = lambda i: layer.sample(poses.actions(book)[i])
    assert bpy.ops.ho.hoface_apply(token=51) == {'FINISHED'}
    jaw, tongue = read(24), read(51)
    assert bpy.ops.ho.hoface_apply(mix=True, token=24, amount=.4) == {'FINISHED'}
    assert book.token() == book.current == 51
    assert np.allclose(layer.snapshot(first), poses.additive(layer, tongue, read(-1), jaw, .4))
    assert np.array_equal(tongue, read(51))
    origin = layer.snapshot(first)
    preview = poses.MixPreview(scene, 24)
    for amount in (.3, 1., .2, .2, 0., .9):
        preview.update(scene, amount)
        assert np.allclose(layer.snapshot(first), poses.additive(layer, origin, read(-1), jaw, amount))
    preview.cancel(scene)
    assert np.array_equal(layer.snapshot(first), origin)
    assert book.token() == book.current == 51 and np.array_equal(tongue, read(51))
    assert bpy.ops.ho.hoface_add_pose(channel="BP-softSmirk", capture=False) == {'FINISHED'}
    custom = book.token()
    assert custom >= poses.FIRST_CUSTOM and custom not in bake.available(book)
    assert len(bake.available(book)) == 52
    book.select(13)
    other = read(13)
    assert bpy.ops.ho.hoface_record(target=custom) == {'FINISHED'}
    assert book.token() == book.current == custom and np.array_equal(other, read(13))
    assert np.array_equal(layer.snapshot(first), read(custom))
    ours = poses.actions(book)[custom]
    assert ours.name == "BP-softSmirk" and poses.title(custom, book) == ours.name
    assert len(bake.available(book)) == 53
    assert bpy.ops.ho.hoface_move_pose(down=False) == {'FINISHED'} and book.token() == custom
    book.select(24)
    first.pose.bones[0].location.x = .12
    assert bpy.ops.ho.hoface_bake(token=custom) == {'FINISHED'}
    assert book.token() == custom
    saved_key = a.data.shape_keys.key_blocks["softSmirk"]
    assert abs(saved_key.data[2].co.x - read(custom)[0, 0]) < 1e-7
    assert abs(layer.snapshot(first)[0, 0] - .12) < 1e-7
    assert 'SoftSmirk' not in a.data.shape_keys.key_blocks
    assert bpy.ops.ho.hoface_remove_pose() == {'FINISHED'}
    assert custom not in poses.actions(book) and not follow.select_local(scene, ours.as_pointer())
    assert a.data.shape_keys.key_blocks['softSmirk'] == saved_key
    fails(lambda: poses.append_pose(scene, 'SOFTSMIRK'), '同名')
    fails(lambda: bake.prepare(scene, [custom]), '选择')
    assert bpy.ops.ho.hoface_add_pose(mode='RESTORE', restore_name="BP-softSmirk") == {'FINISHED'}
    assert book.token() == custom and poses.actions(book)[custom] == ours
    assert follow.select_local(scene, ours.as_pointer())
    assert bpy.ops.ho.hoface_add_pose(channel="SecondPass") == {'FINISHED'}
    assert book.token() > custom and len(bake.available(book)) == 54
    poses.unlist(scene, book.token())
    poses.unlist(scene, 24)
    assert 24 not in bake.available(book) and 36 not in bake.available(book)
    assert 51 in bake.available(book) and len(bake.available(book)) == 51
    fails(lambda: bake.prepare(scene, (36,)), "BP-jawOpen")
    assert bpy.ops.ho.hoface_bake(full=True, skip_existing=True) == {'FINISHED'}
    assert a.data.shape_keys.key_blocks['softSmirk'] == saved_key
    assert poses.restore(scene, 'BP-jawOpen') == 24 and poses.actions(book)[24] == original[24]
    poses.unlist(scene, props.DERIVED)
    assert 36 not in bake.available(book) and 36 in poses.actions(book)
    assert poses.restore(scene, 'mouthClose') == props.DERIVED
    poses.unlist(scene, 36)
    assert 36 not in bake.available(book)
    assert poses.restore(scene, 'BP-chew') == 36 and 36 in bake.available(book)
    fails(lambda: poses.unlist(scene, -1), '基准')
    # Bake, tracking and removal operate on separate switches and exact row indices.
    assert bpy.ops.ho.hoface_column(for_bake=True) == {'FINISHED'}
    assert all(not r.bake and r.enabled for r in rows)
    assert bpy.ops.ho.hoface_column(for_bake=True) == {'FINISHED'}
    assert bpy.ops.ho.hoface_remove_target(index=1) == {'FINISHED'}
    assert len(rows) == 1 and rows[0].object == a
    # Display and solo are native Blender properties. Neither kind of
    # shortcut may touch those flags, including when a button went stale.
    assert not hasattr(scene, "ho_face_groups")
    root = first.data.collections.new("Controls any name")
    leaf = first.data.collections.new("任意叶子", parent=root)
    bone = first.data.bones[0]
    leaf.assign(bone)
    previous = bpy.context.active_object
    state = lambda: [(c.is_visible, c.is_solo) for c in first.data.collections_all]
    root.is_visible = False
    leaf.is_visible = True
    before = state()
    assert bpy.ops.ho.hoface_controls(collection=root.name) == {'CANCELLED'}
    assert bpy.ops.ho.hoface_controls(collection=leaf.name) == {'CANCELLED'}
    assert state() == before and bpy.context.active_object == previous and bpy.context.mode == 'OBJECT'
    root.is_visible = True
    leaf.is_visible = False
    before = state()
    assert bpy.ops.ho.hoface_controls(collection=root.name) == {'CANCELLED'}
    assert state() == before
    leaf.is_visible = True
    assert bpy.ops.ho.hoface_controls(collection=root.name) == {'FINISHED'}
    assert bpy.context.active_object == first and bpy.context.mode == 'POSE' and first.data.bones.active == bone
    leaf.is_visible = False
    leaf.is_solo = True
    before = state()
    assert bpy.ops.ho.hoface_controls(collection=root.name) == {'CANCELLED'}
    assert bpy.ops.ho.hoface_controls(collection=leaf.name) == {'FINISHED'}
    assert state() == before
    for prop in ('hide', 'hide_select'):
        setattr(bone, prop, True)
        assert bpy.ops.ho.hoface_controls(collection=leaf.name) == {'CANCELLED'}
        assert getattr(bone, prop) and state() == before
        setattr(bone, prop, False)
    leaf.is_solo = False
    bpy.ops.object.mode_set(mode='OBJECT')
    # Euler and quaternion mix must compose rotations, never add quaternion components.
    for mode in ('XYZ', 'QUATERNION', 'AXIS_ANGLE'):
        first.pose.bones[0].rotation_mode = mode
        temp = poses.Layout(first)
        a0 = temp.identity.copy()
        a1 = a0.copy()
        if mode == 'XYZ':
            a1[0, 8] = np.pi/2
        elif mode == 'QUATERNION':
            a1[0, 6:10] = np.sqrt(.5), 0, 0, np.sqrt(.5)
        else:
            a1[0, 6:10] = np.pi/2, 0, 0, 1
        half = poses.additive(temp, a0, a0, a1, .5)
        assert np.allclose(poses.additive(temp, half, a0, a1, .5), a1, atol=2e-6)
    first.pose.bones[0].rotation_mode = 'XYZ'
    print("PASS BP rows, saved-only bake, explicit mix, scope toggles, restore, groups and rotations")
    # No packet can follow a rig switch or file load.
    HoFace._start(0)
    assert HoFace._poll_timer() == .03
    scene.ho_face_rig = second
    assert HoFace._poll_timer() is None and HoFace._SOCKET is None
    HoFace._stop()
    scene.ho_face_rig = first
    HoFace._start(0)
    HoFace._file_change(None)
    assert HoFace._SOCKET is None and not bpy.app.timers.is_registered(HoFace._poll_timer)
    print("PASS HoFace local ownership, explicit single/all, conflict policy, transaction, foreign data")


def follow_test(scene, action):
    try:
        return follow.select_local(scene, action.as_pointer())
    except ValueError:
        return False


HoFace.register()
scene = bpy.context.scene
try:
    test()
    test_collection_shortcuts()
    test_mirror_and_falloff()
finally:
    HoFace.unregister()
assert not hasattr(bpy.types.Scene, 'ho_face_books')
