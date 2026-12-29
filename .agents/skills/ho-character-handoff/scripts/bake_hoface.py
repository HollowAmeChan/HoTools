"""Bake explicit keys from a native scene-owned HoFace book, on a new branch only."""
from pathlib import Path
import argparse
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from character_handoff import load, mesh_data
from handoff_contract import names, require, sha, write


def register(root):
    # No receiver, menu, handlers or embedded Text execution.
    sys.path.insert(0, str(root))
    import HoFace
    from HoFace import props
    require(Path(HoFace.__file__).resolve().parent == root/'HoFace', 'Wrong HoFace module')
    props.register()
    bpy.utils.register_class(HoFace.PG_HoFaceTarget)
    bpy.types.Scene.ho_face_targets = bpy.props.CollectionProperty(type=HoFace.PG_HoFaceTarget)


def describe(scene, poses, bake):
    book = poses.book_for(scene)
    return dict(rig=book.rig.name, uid=book.uid, actions={str(i):a.name for i,a in poses.actions(book).items()},
                meshes=[o.name for o in bake.targets(scene)], rules=bake.rule(book),
                available=[poses.name(i,book) for i in bake.available(book)])


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for k in ('hotools','blend','out'):
        p.add_argument('--'+k, type=Path, required=True)
    for k in ('source-sha256','uid'):
        p.add_argument('--'+k)
    p.add_argument('--key', action='append', help='Exact canonical key. Repeat as needed')
    p.add_argument('--mesh', action='append', help='Confirm the exact enabled scope in scene')
    p.add_argument('--replace', action='append', help='Explicit reviewed conflict: Mesh/Key')
    a = p.parse_args(sys.argv[sys.argv.index('--')+1:])
    require(bpy.app.background and '--factory-startup' in sys.argv and '--disable-autoexec' in sys.argv and
            not bpy.context.preferences.filepaths.use_scripts_auto_execute, 'Use a background factory process')
    register(a.hotools.resolve(strict=True))
    from HoFace import poses, bake
    src = a.blend.resolve(strict=True)
    initial = sha(src)
    load(src)
    scene = bpy.context.scene
    info = describe(scene, poses, bake)
    info.update(sourceSha256=initial, blender=bpy.app.version_string)
    out = a.out.absolute()
    out.mkdir(parents=True)
    write(out/'book.json', info)
    print('HO:book',info['uid'],len(info['available']),'outputs',info['meshes'])
    if not a.key:
        require(not any((a.mesh,a.replace,a.source_sha256,a.uid)), 'Specify --key for a bake')
        return
    require(initial==a.source_sha256 and info['uid']==a.uid, 'Review the exact source and book again')
    names(a.mesh)
    names(a.key)
    names(a.replace or [], empty=True)
    require(set(a.mesh)==set(info['meshes']), 'Unexpected bake targets, check the scene list')
    book=poses.book_for(scene)
    lookup={poses.name(i,book): i for i in bake.outputs(book)}
    require(len(lookup)==len(list(bake.outputs(book))) and set(a.key)<=set(info['available']),
            'Missing or ambiguous saved pose dependencies')
    plan=bake.prepare(scene, [lookup[key] for key in a.key])
    conflicts=[o.name+'/'+old.name for o,_,_,old in plan.conflicts]
    require(all('/' not in o.name and '/' not in label for o,_,label,_ in plan.items),
            'Use unambiguous mesh and key names')
    require(sorted(a.replace or [])==sorted(conflicts), f'Expected exact reviewed conflicts: {conflicts}')
    before={o.name:mesh_data(o) for o in plan.objects}
    created, updated, skipped = bake.commit(scene, plan)
    require(not skipped and created+updated==len(plan.items), 'Incomplete bake')
    after={o.name:mesh_data(o) for o in plan.objects}
    for n,mesh in before.items():
        require(after[n]['topology']==mesh['topology'] and
                (not mesh.get('basis') or after[n]['basis']==mesh['basis']), f'Base mesh changed: {n}')
        for k,v in mesh['keys'].items():
            if n+'/'+k not in conflicts:
                require(v==after[n]['keys'][k],f'Unplanned change: {n}/{k}')
    path = out/'Baked.blend'
    require('FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(path),check_existing=False,
            compress=True,relative_remap=True), 'Cannot save derivative')
    load(path)
    current=bpy.context.scene
    require({o.name:mesh_data(o) for o in bake.targets(current)}==after, 'Saved geometry differs')
    require(describe(current,poses,bake)=={k:v for k,v in info.items() if k not in ('sourceSha256','blender')},
            'Reopened book differs')
    require(sha(src)==initial, 'Source changed')
    write(out/'baked.json',dict(sourceSha256=initial,blendSha256=sha(path),uid=a.uid,created=created,
          updated=updated,targets=a.mesh,keys=a.key,replacements=conflicts,before=before,after=after))
    print('HO:baked',created,'new,',updated,'reviewed replacements')


if __name__=='__main__':
    main()
