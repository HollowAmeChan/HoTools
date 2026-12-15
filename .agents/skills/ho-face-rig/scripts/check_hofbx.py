"""Round-trip one three-frame HoFBX bone animation in disposable Blender 4.5.
Use with a trusted rig copy and its embedded face API. See ../references/hofbx.md.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from io_scene_fbx import parse_fbx
from mathutils import Matrix, Euler, Vector

KTIME = 46186158000  # FBX 7400 ticks per second
FLAG = 'ho_fbx_control_rig'
DEFAULTS = dict(jawOpen=.68, eyeBlinkLeft=.85, mouthSmileRight=.42,
                cheekPuff=.70, browDownLeft=.55)


def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--blend', type=Path, required=True, help='Trusted .blend copy')
    p.add_argument('--api-text', required=True, help='Trusted face API text name')
    p.add_argument('--output', type=Path, required=True, help='New .fbx path')
    p.add_argument('--report', type=Path, help='Optional new .json metrics path')
    p.add_argument('--head-control', help='Optional head pose bone on the registered ARP controller')
    p.add_argument('--param', action='append', help='Replace presets with repeatable NAME=VALUE')
    p.add_argument('--no-rest', action='store_true', help='First authored sample must be frame 0')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--legacy-main', action='store_true', help='Select main rig and set 41..43 manually')
    mode.add_argument('--simulate-marker', action='store_true', help='Set the control flag only in memory')
    a = p.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    a.blend = a.blend.resolve(strict=True)
    require(a.blend.suffix.lower() == '.blend', 'Expected .blend')
    for path, suffix in ((a.output, '.fbx'), (a.report, '.json')):
        if path:
            require(path.suffix.lower() == suffix, 'Expected '+suffix)
            if path.exists():
                raise FileExistsError(path)
    a.values = {} if a.param else DEFAULTS.copy()
    for s in a.param or ():
        key, val = s.split('=', 1)
        require(key and key not in a.values and math.isfinite(float(val)), 'Invalid parameter '+s)
        a.values[key] = float(val)
    return a


def start(a):
    require(bpy.app.background and not bpy.data.filepath,
            'Run on a fresh background startup with --blend after --')
    sys.dont_write_bytecode = True
    repo = next((d for d in Path(__file__).resolve().parents if d.name == 'HoTools'), None)
    addon_dir = repo.parent if repo else Path(bpy.utils.user_resource('SCRIPTS', path='addons'))
    sys.path.insert(0, str(addon_dir))
    from HoTools.Rbf import bs_corrective
    from HoTools.BoneTools.hoAux import properties
    from HoTools.BoneTools import boneProperty, arpAssembly
    from HoTools.Exporter import HumanoidAnimationExporter as anim
    from HoTools.Exporter.HumanoidMappingExporter import HumanoidMappingExporter

    if not bpy.app.driver_namespace.get('hotools_bs_rbf'):
        bs_corrective.register()
    for cls in properties.CLASSES:
        bpy.utils.register_class(cls)
    properties.register_rna()
    boneProperty.register()
    arpAssembly.register()
    anim.register()
    bpy.ops.wm.open_mainfile(filepath=str(a.blend), load_ui=False, use_scripts=False)
    api = bpy.data.texts[a.api_text].as_module()
    host = api.host()
    rig = host.parent
    require(host.type == 'ARMATURE' and rig and rig.type == 'ARMATURE', 'Expected control and main rigs')
    require(host.get(FLAG) is True or a.simulate_marker or a.legacy_main, 'Missing control marker')
    if a.simulate_marker:
        host[FLAG] = True
    face = {b.name for b in rig.pose.bones if any(
        getattr(c, 'target', None) == host and not c.mute for c in b.constraints)}
    require(face, 'No face output bones driven by the control armature')
    mapping = {r['humanName']: r['boneName'] for r in HumanoidMappingExporter.build_armature_dict(rig)['bones']}
    require(mapping and not face.intersection(mapping.values()), 'Missing mapping or face outputs mapped as Humanoid')
    return api, host, rig, face, mapping.get('Head'), anim


def select(obj):
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='DESELECT')
    obj.hide_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    require(bpy.context.selected_objects == [obj], 'Could not select '+obj.name)


def seed(a, api, rig, host, anim):
    arp = rig.ho_arp_controller
    # Disconnect actions and NLA only in the unsaved process. Keep drivers live.
    for obj in (host, rig, arp):
        if obj and obj.animation_data:
            obj.animation_data.action = None
            obj.animation_data.use_nla = False
    select(host)
    api.reset()
    scene = bpy.context.scene
    for frame, factor in ((41, 0.), (42, 1.), (43, .15)):
        scene.frame_set(frame)
        api.set_values({k: v*factor for k, v in a.values.items()})
        api.key(list(a.values), frame=frame)
    if a.head_control:
        require(arp and a.head_control in arp.pose.bones, 'ARP head control missing')
        ctl = arp.pose.bones[a.head_control]
        ctl.rotation_mode = 'XYZ'
        for frame, angle in ((41, 0.), (42, .09)):
            ctl.rotation_euler.z = angle
            ctl.keyframe_insert(data_path='rotation_euler', index=2, frame=frame)
    select(rig if a.legacy_main else host)
    require(anim.find_export_rig(bpy.context) == rig, 'Incorrect owner')
    detected = anim.action_frame_range(rig, [], scene)
    if not a.legacy_main:
        require(detected == (41, 43), f'Expected 41..43, got {detected}')
    return detected


def sample(rig, watched, frame):
    bpy.context.scene.frame_set(frame)
    bpy.context.view_layer.update()
    poses = rig.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones
    return {n: (poses[n].parent.matrix.inverted() @ poses[n].matrix
                if poses[n].parent else poses[n].matrix.copy()) for n in watched}


def compare(expected, actual, face, mm):
    pos, linear = 0., 0.
    worst_pos = worst_linear = None
    for sample, (source, replay) in enumerate(zip(expected, actual, strict=True)):
        for name, mat in source.items():
            other = replay[name]
            if name in face:  # Humanoid Head does not have translation keys.
                delta = (mat.translation - other.translation).length * mm
                if delta > pos:
                    pos, worst_pos = delta, (name, sample)
            err = np.asarray(mat.to_3x3()) - np.asarray(other.to_3x3())
            require(np.isfinite(err).all() and all(map(math.isfinite, other.translation)), name)
            delta = float(np.abs(err).max())
            if delta > linear:
                linear, worst_linear = delta, (name, sample, mat)
    if pos >= .002 or linear >= .0001:
        # A rotated child of a nonuniformly scaled parent may carry shear into the
        # deformation rig. FBX component channels cannot preserve a sheared basis.
        detail = f"Local mismatch: {pos} mm at {worst_pos}, 3x3={linear}"
        if worst_linear:
            name, sample, mat = worst_linear
            trs = Matrix.LocRotScale(*mat.decompose())
            residual = float(np.max(np.abs(np.asarray(mat.to_3x3()) - np.asarray(trs.to_3x3()))))
            detail += f" at {(name, sample)}, source TRS residual={residual}"
        raise RuntimeError(detail)
    return dict(max_local_mm=pos, max_matrix_3x3=linear)


def read_fbx(path, rig_name, parents, face, watched, fps, count):
    root, version = parse_fbx.parse(str(path))
    require(version == 7400, 'Unexpected FBX version')
    def child(node, key):
        return next(c for c in node.elems if c.id == key)
    objects = child(root, b'Objects').elems
    links = [c.props for c in child(root, b'Connections').elems if c.id == b'C']
    models = {o.props[0]: o.props[1].split(b'\0\1')[0].decode() for o in objects if o.id == b'Model'}
    require(set(models.values()) == set(parents) | {rig_name} and len(models) == len(parents)+1,
            'Unexpected or missing FBX objects')
    require(not any(o.id == b'Geometry' for o in objects), 'Unexpected mesh')
    hierarchy = {models[c[1]]: models.get(c[2]) for c in links if c[0] == b'OO' and c[1] in models}
    require(all(hierarchy.get(n) == v for n, v in parents.items()), 'Changed bone hierarchy')
    def times(ticks, expected):
        actual = np.array(ticks, dtype=np.float64) * fps / KTIME
        require(len(actual) == len(expected) and np.allclose(actual, expected, atol=1e-5, rtol=0),
                f'Expected frames {expected}, got {actual.tolist()}')
    stack, = [o for o in objects if o.id == b'AnimationStack']
    take, = [o for o in child(root, b'Takes').elems if o.id == b'Take']
    spans = {p.props[0]: p.props[-1] for p in child(stack, b'Properties70').elems}
    for key in (b'Local', b'Reference'):
        times(child(take, key+b'Time').props, (0, count-1))
        times((spans.get(key+b'Start', 0), spans[key+b'Stop']), (0, count-1))
    nodes = {c[1]: (models[c[2]], c[3]) for c in links if c[0] == b'OP' and c[2] in models}
    axes = {c[1]: (*nodes[c[2]], c[3]) for c in links if c[0] == b'OP' and c[2] in nodes}
    tracks = {}
    for curve in objects:
        if curve.id != b'AnimationCurve':
            continue
        name, key, axis = axes[curve.props[0]]
        if name not in watched:
            continue
        times(child(curve, b'KeyTime').props[0], range(count))
        tracks[name, key, axis] = child(curve, b'KeyValueFloat').props[0]
    def at(name, frame):
        def xyz(key):
            return Vector(tuple(tracks[name, key, ax][frame] for ax in (b'd|X', b'd|Y', b'd|Z')))
        loc = xyz(b'Lcl Translation') if name in face else Vector()
        rot = Euler(tuple(map(math.radians, xyz(b'Lcl Rotation'))), 'XYZ')
        return Matrix.LocRotScale(loc, rot, xyz(b'Lcl Scaling'))
    return [{n: at(n, frame) for n in watched} for frame in range(count)]


def replay(path, rig_name, parents, watched, count, fps):
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True, load_ui=False)
    result = bpy.ops.import_scene.fbx(filepath=str(path), use_anim=True, anim_offset=0.,
                                      use_image_search=False, use_custom_props=False,
                                      ignore_leaf_bones=False, automatic_bone_orientation=False)
    require(result == {'FINISHED'} and len(bpy.data.objects) == 1, 'FBX reimport failed')
    rig = bpy.data.objects[rig_name]
    require(rig.type == 'ARMATURE' and set(rig.data.bones.keys()) == set(parents), 'Restored skeleton mismatch')
    scene = bpy.context.scene
    require(abs(scene.render.fps / scene.render.fps_base - fps) < .001, 'Reimport FPS mismatch')
    span = rig.animation_data.action.frame_range[:]
    require(np.allclose(span, (0., count-1), rtol=0, atol=.001), f'Restored frame range {span}')
    return [sample(rig, watched, i) for i in range(count)]


def main(a):
    api, host, rig, face, head, anim = start(a)
    require(not rig.parent, 'Use a top-level output armature for this test')
    name = rig.name
    parents = {b.name: b.parent.name if b.parent else name for b in rig.data.bones}
    detected = seed(a, api, rig, host, anim)
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    mm = scene.unit_settings.scale_length * 1000.
    watched = face | ({head} if head else set())
    poses = [sample(rig, watched, i) for i in (41, 42, 43)]
    def change(n):
        return float(np.max(np.abs(np.asarray(poses[1][n]) - np.asarray(poses[0][n]))))
    moved = sum(change(n) > 1e-5 for n in face)
    require(moved > 0, 'No face motion detected')
    if a.head_control:
        require(head and change(head) > .001, 'No evaluated head movement')
    if not a.no_rest:
        bones = rig.data.bones
        poses.insert(0, {n: (bones[n].parent.matrix_local.inverted() @ bones[n].matrix_local
                              if bones[n].parent else bones[n].matrix_local.copy()) for n in watched})

    def current():
        return (scene.frame_current_final, scene.frame_start, scene.frame_end,
                bpy.context.object.name, sorted(o.name for o in bpy.context.selected_objects))
    before = current()
    a.output = a.output.resolve()
    a.output.parent.mkdir(parents=True, exist_ok=True)
    if a.output.exists():
        raise FileExistsError(a.output)
    result = bpy.ops.ho.export_humanoid_animation(
        'EXEC_DEFAULT', filepath=str(a.output), include_shapes=False, manual_range=a.legacy_main,
        start_frame=41, end_frame=43, rest_at_frame_zero=not a.no_rest)
    require(result == {'FINISHED'} and current() == before, 'Export failed or changed selection/time')
    report = dict(source=str(a.blend), rig=name, control=host.name, bones=len(parents), output_bones=len(face),
                  moved_outputs=moved, fps=fps, detected_range=detected, source_range=[41, 43],
                  fbx_range=[0, len(poses)-1], inserted_rest=not a.no_rest,
                  manual_range=a.legacy_main, simulated_marker=a.simulate_marker, input_values=a.values,
                  head_control=a.head_control, file=str(a.output))
    decoded = read_fbx(a.output, name, parents, face, watched, fps, len(poses))
    report['raw'] = compare(poses, decoded, face, mm)
    imported = replay(a.output, name, parents, watched, len(poses), fps)
    report['reimport'] = compare(poses, imported, face, mm)
    if a.report:
        a.report.parent.mkdir(parents=True, exist_ok=True)
        with a.report.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
    print('HoFBX OK', json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main(args())
