"""Strict, background-only QA for an editable face armature. Does not save the file."""
import argparse
import json
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Vector


def native_test(h):
    """Encode every left bone into independent translation trials.

    A single perturbed selection could conceal a permutation. A distinct bit
    pattern for each pair shows which counterpart moved in O(log n) trials.
    Only run inside a throwaway process. Never call save on the tested data.
    """
    from HoFace import poses
    ctx = bpy.context
    ctx.scene.tool_settings.use_keyframe_insert_auto = False
    poses.guard_edit(h)
    if ctx.mode == 'POSE':
        bpy.ops.object.mode_set(mode='OBJECT')
    for obj in list(ctx.selected_objects):
        obj.select_set(False)
    h.hide_select = h.hide_viewport = False
    h.hide_set(False)
    ctx.view_layer.objects.active = h
    h.select_set(True)
    bpy.ops.object.mode_set(mode='POSE')
    for col in h.data.collections_all:
        col.is_solo = False
        col.is_visible = True
    h.pose.use_mirror_x = True
    if hasattr(h.pose, 'use_mirror_relative'):
        h.pose.use_mirror_relative = True
    rows = list(h.pose.bones)
    index = {p.name: i for i, p in enumerate(rows)}
    pairs = []
    for i, p in enumerate(rows):
        p.bone.hide = False
        if hasattr(p, 'hide'):
            p.hide = False
        other = bpy.utils.flip_name(p.name)
        if p.name == other or p.bone.head_local.x <= 0:
            continue
        if other not in index:
            raise ValueError('Missing counterpart of ' + p.name)
        j = index[other]
        if any(rows[q].bone.hide_select or rows[q].bone.use_connect or
               any(rows[q].lock_location) for q in (i, j)):
            continue
        pairs.append((i, j))
    if not pairs:
        raise ValueError('No translatable mirror pairs')
    lay = poses.Layout(h)
    zero = lay.identity
    offset = Vector((.00023, .00034, -.00057)) / ctx.scene.unit_settings.scale_length
    delta = h.matrix_world.to_3x3() @ offset
    wanted = np.asarray(offset)
    epsilon = max(offset.length*.002, 1.e-7)
    tries = len(pairs).bit_length()
    for bit in range(tries):
        lay.put(h, zero)
        subset = [(i, j) for code, (i, j) in enumerate(pairs, 1) if code & (1 << bit)]
        selected = {i for i, j in subset}
        for i, p in enumerate(rows):
            (p if hasattr(p, 'select') else p.bone).select = i in selected
        h.data.bones.active = rows[subset[0][0]].bone
        result = bpy.ops.transform.translate(value=tuple(delta), orient_type='GLOBAL',
                                             use_proportional_edit=False)
        if 'FINISHED' not in result:
            raise RuntimeError('Could not perform native pose translation')
        ctx.view_layer.update()
        moved = lay.snapshot(h)[:, :3]
        changed = set(np.flatnonzero(np.linalg.norm(moved, axis=1) > epsilon))
        wrong = changed.symmetric_difference({n for pair in subset for n in pair})
        if wrong:
            raise ValueError('X mirror selected unexpected bones at bit %d: %s' %
                             (bit, ', '.join(rows[n].name for n in sorted(wrong)[:4])))
        for i, j in subset:
            a, b = rows[i], rows[j]
            if a.parent or b.parent:
                # Check channel reflection for hierarchies, head reflection for flat rigs.
                if np.max(np.abs(moved[i] * [-1., 1., 1.] - moved[j])) > epsilon:
                    raise ValueError('Channel mirror mismatch ' + a.name)
            else:
                for p, sign in ((a, 1.), (b, -1.)):
                    applied = np.asarray(p.head - p.bone.head_local)
                    if np.max(np.abs(applied - wanted*[sign, 1., 1.])) > epsilon:
                        raise ValueError('Native translation mismatch ' + p.name)
    return dict(movable_pairs=len(pairs), trials=tries)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rig', help="defaults to the HoFace rig of the active scene")
    ap.add_argument('--mesh', action='append', help="repeat for each mesh; default is HoFace bake scope")
    ap.add_argument('--max-influences', type=int, help="optional limit, checked on this armature alone")
    ap.add_argument('--static-only', action='store_true', help="skip Blender's interactive X mirror trials")
    ap.add_argument('--out', type=Path, help="optional local JSON (new file)")
    opts = ap.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    if not bpy.app.background or '--factory-startup' not in sys.argv:
        raise RuntimeError('Only run in an isolated Blender --background --factory-startup process')
    # A standalone copy of the skill uses the matching installed Blender add-on.
    root = next((p.parent for p in Path(__file__).resolve().parents if p.name == '.agents'), None)
    if not root or not (root / 'HoFace/__init__.py').is_file():
        root = Path(bpy.utils.user_resource('SCRIPTS', path='addons')) / 'HoTools'
    if not (root / 'HoFace/__init__.py').is_file():
        raise RuntimeError('Install HoTools for this Blender version before checking mirror poses.')
    sys.path.insert(0, str(root))
    import HoFace
    from HoFace import bake, poses, symmetry
    HoFace.register()
    try:
        s = bpy.context.scene
        h = s.objects[opts.rig] if opts.rig else poses.rig_of(s)
        obs = [s.objects[n] for n in opts.mesh] if opts.mesh else bake.targets(s)
        if h.mode == 'EDIT' or not obs or any(not o for o in obs):
            raise ValueError('Need an armature in object/pose mode with an explicit mesh scope')
        info = symmetry.audit(h, obs, weight_limit=opts.max_influences)
        info['armature'] = h.name
        if info['ok'] and not opts.static_only:
            try:
                info['native'] = native_test(h)
            except Exception as exc:
                info.update(ok=False, native_error=str(exc))
        output = json.dumps(info, indent=2, ensure_ascii=False, allow_nan=False)
        print(output)
        if opts.out:
            with opts.out.open('x', encoding='utf8') as f:
                f.write(output + '\n')
        if not info['ok']:
            raise RuntimeError('Mirror QA failed or incomplete. See issues and examples.')
        print('PASS HoFace mirror', h.name, info['pairs'], info.get('native', 'static only'))
    finally:
        HoFace.unregister()


if __name__ == '__main__':
    main()
