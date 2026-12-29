"""Blender 4.5 background only. Inventory or build a new single-armature HoFBX handoff."""
import argparse
import hashlib
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from handoff_contract import check_mapping, check_plan, read, receipt, require, sha, write


def bootstrap(root):
    require(bpy.app.background and '--factory-startup' in sys.argv and '--disable-autoexec' in sys.argv
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            'Start Blender with --background --factory-startup --disable-autoexec')
    root = root.resolve(strict=True)
    require(root.name == 'HoTools', 'Specify the trusted HoTools package folder')
    sys.path.insert(0, str(root.parent))
    import HoTools
    require(Path(HoTools.__file__).resolve().parent == root, 'Wrong HoTools module')
    from HoTools.Rbf import bs_corrective
    from HoTools.BoneTools.hoAux import properties
    from HoTools.BoneTools import boneProperty, arpAssembly
    from HoTools.Exporter import FbxExporter
    from HoTools.Exporter.HumanoidMappingExporter import HumanoidMappingExporter
    if not bpy.app.driver_namespace.get('hotools_bs_rbf'):
        bs_corrective.register()
    for cls in properties.CLASSES:
        bpy.utils.register_class(cls)
    properties.register_rna()
    boneProperty.register()
    arpAssembly.register()
    FbxExporter.register()
    return HumanoidMappingExporter


def load(path):
    require(path.suffix.lower() == '.blend' and path.is_file(), 'Use a local .blend working copy')
    require('FINISHED' in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False),
            'Cannot open copy')
    require(bpy.context.mode == 'OBJECT', 'Save the source copy in Object Mode')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def array(rows, field, width=1, dtype=np.int32):
    result = np.empty(len(rows)*width, dtype=dtype)
    rows.foreach_get(field, result)
    return result


def coordinates(key):
    xyz = array(key.data, 'co', 3, np.float32)
    require(xyz.size and np.all(np.isfinite(xyz)), f'Invalid key geometry {key.name}')
    return xyz


def topology(mesh):
    h = hashlib.sha256(str((len(mesh.vertices), len(mesh.edges), len(mesh.polygons), len(mesh.loops))).encode())
    for buf in (array(mesh.edges, 'vertices', 2), array(mesh.polygons, 'loop_total'),
                array(mesh.loops, 'vertex_index')):
        h.update(buf)
    return h.hexdigest()


def mesh_data(obj):
    mesh = obj.data
    result = dict(vertices=len(mesh.vertices), topology=topology(mesh),
                  skin=[m.object.name if m.object else '' for m in obj.modifiers if m.type == 'ARMATURE'],
                  materials=[s.name for s in obj.material_slots], keys={}, linked=bool(obj.library or mesh.library))
    sk = mesh.shape_keys
    if sk:
        base = coordinates(sk.reference_key)
        result['basis'] = digest(base)
        drivers = {f.data_path for f in sk.animation_data.drivers} if sk.animation_data else set()
        for key in sk.key_blocks:
            xyz = coordinates(key)
            result['keys'][key.name] = dict(sha256=digest(xyz), relative=key.relative_key.name,
                                            locked=getattr(key,'lock_shape',False),
                                            driven=key.path_from_id('value') in drivers,
                                            value=key.value, vertexGroup=key.vertex_group,
                                            maxDelta=float(np.linalg.norm((xyz-base).reshape(-1,3),axis=1).max()))
    return result


def corrective_drivers(rig):
    """Report persisted HoTools markers, including copies absent from the rule's mesh list."""
    from HoTools.Rbf import bs_corrective as bs
    output = []
    rules = {r.id:r for _,r in bs._selected_rules(rig) if r.id}
    if not rules:
        return output
    for obj in bpy.context.scene.objects:
        sk = obj.data.shape_keys if obj.type=='MESH' else None
        if not sk or not sk.animation_data:
            continue
        paths = {k.path_from_id('value'): k.name for k in sk.key_blocks}
        for curve in sk.animation_data.drivers:
            if curve.data_path not in paths or not bs._owned_driver(curve, rig, rules):
                continue
            for rid, rule in rules.items():
                if not bs._owned_driver(curve,rig,[rid]):
                    continue
                hits=[p for p in bs._authored_points(rule) if bs._driver_owns_pose(curve,p.id)]
                key=paths[curve.data_path]
                exact=(len(hits)==1 and hits[0].bs_name.strip()==key
                       and curve.driver.expression==bs._rbf_namespace_expression(rule,hits[0])
                       and all(t.id==rig and t.bone_target==rule.bone for v in curve.driver.variables
                               for t in v.targets))
                output.append(dict(mesh=obj.name, key=key, ruleId=rid, bone=rule.bone, exact=exact,
                                   listed=obj in bs._rule_meshes(rule), enabled=bool(rule.enabled and
                                   not curve.mute and (len(hits)!=1 or hits[0].enabled))))
    return sorted(output,key=lambda x:(x['mesh'],x['key'],x['ruleId']))


def extend_scope(rig, rows):
    if not rows:
        return
    from HoTools.Rbf import bs_corrective as bs
    observed = corrective_drivers(rig)
    for row in rows:
        o = get(row['mesh'],'MESH')
        rules = [r for _,r in bs._selected_rules(rig) if r.id==row['ruleId']]
        require(len(rules)==1 and o not in bs._rule_meshes(rules[0]), 'Expected one existing, unlisted rule')
        rule=rules[0]
        expected=sorted(p.bs_name.strip() for p in bs._authored_points(rule))
        found=[d for d in observed if d['mesh']==o.name and d['ruleId']==rule.id]
        require(len(found)==row['count'] and sorted(d['key'] for d in found)==expected and
                all(d['enabled'] and d['exact'] for d in found),
                f'Expected existing, active and matching HoTools drivers for every output: {o.name}/{rule.bone}')
        rule.influence_objects.add().mesh=o


def rig_data(rig, exporter):
    bones = rig.data.bones
    out = dict(name=rig.name, bones=[], marks=[], auxiliary=[], constraints=[], modules=[],
               correctiveDrivers=corrective_drivers(rig),
               linked=bool(rig.library or rig.data.library), collections=[
                   dict(name=c.name, parent=c.parent.name if c.parent else '', bones=sorted(b.name for b in c.bones))
                   for c in rig.data.collections_all])
    for bone in bones:
        p = bone.hotools_boneprops
        out['bones'].append(dict(name=bone.name, parent=bone.parent.name if bone.parent else '',
                                 deform=bone.use_deform, mch=p.generateMCH, calibration=p.humanoidTPoseCached))
        if p.humanoidMapping:
            out['marks'].append(dict(bone=bone.name, source=p.humanoidMapping,
                                     humanName=exporter.to_unity_human_name(p.humanoidMapping)))
        if p.auxBone.isAuxBone or p.constraintGroups:
            out['auxiliary'].append(dict(bone=bone.name, kind=p.auxBone.auxType,
                sources=[ref.name for ref in p.auxBone.sourceBones],
                groups=[dict(id=g.groupId, semantic=g.semanticType, generator=g.generatorId,
                    ownsBone=g.ownsBone, members=[dict(name=m.constraintName, role=m.role,
                    type=m.constraintType) for m in g.members]) for g in p.constraintGroups]))
        if p.hoAux.isHoAuxBone:
            m = p.hoAux
            out['modules'].append(dict(bone=bone.name, pipeline=m.pipelineId, module=m.moduleId,
                                       kind=m.moduleType, side=m.side, role=m.roleTag))
        for c in rig.pose.bones[bone.name].constraints:
            out['constraints'].append(dict(bone=bone.name, name=c.name, type=c.type,
                                           target=getattr(getattr(c,'target',None),'name',''),
                                           subtarget=getattr(c,'subtarget',''),
                                           influence=c.influence, muted=c.mute))
    return out


def inspect(exporter):
    objects = bpy.context.scene.objects
    return dict(rigs=[rig_data(o, exporter) for o in objects if o.type=='ARMATURE'],
                meshes={o.name:mesh_data(o) for o in objects if o.type=='MESH'},
                texts=[t.name for t in bpy.data.texts], actions=[a.name for a in bpy.data.actions],
                libraries=[l.name for l in bpy.data.libraries],
                missingFiles=sorted({Path(f).name for f in bpy.utils.blend_paths(absolute=True, packed=False)
                                     if f and not Path(f).exists()}))


def get(name, kind):
    o = bpy.context.view_layer.objects.get(name)
    require(o and o.type == kind and not (o.library or o.data.library or o.override_library),
            f'Expected an editable local {kind} in this view layer: {name}')
    require(o.data.users == 1, f'Multi-user object data: {name}')
    return o


def key_data(obj, name):
    sk = obj.data.shape_keys
    require(sk and sk.use_relative and name in sk.key_blocks, f'Expected relative shape {obj.name}/{name}')
    k = sk.key_blocks[name]
    require(k != sk.reference_key and k.relative_key == sk.reference_key and not k.vertex_group,
            f'Expected ungated, Basis-relative delta for {obj.name}/{name}')
    return k, coordinates(sk.reference_key)


def candidates():
    rows = {}
    for obj in bpy.context.scene.objects:
        if obj.type!='MESH':
            continue
        sk = obj.data.shape_keys
        editable = (obj.name in bpy.context.view_layer.objects and not
                    (obj.library or obj.data.library or obj.override_library) and obj.data.users==1)
        rows[obj.name] = dict(topology=topology(obj.data), vertices=len(obj.data.vertices), editable=editable,
                              matrix=np.array(obj.matrix_world), keys=list(sk.key_blocks.keys()) if sk else [],
                              base=coordinates(sk.reference_key) if sk and sk.use_relative else None,
                              plain=[k.name for k in sk.key_blocks if k!=sk.reference_key and
                                     k.relative_key==sk.reference_key and not k.vertex_group] if sk else [])
    return rows


def compatible(recipient, donor):
    rows = {}
    for name in sorted(donor.keys() | recipient.keys()):
        a,b = recipient.get(name),donor.get(name)
        if a is None or b is None:
            rows[name] = dict(status='donorOnly' if b else 'recipientOnly')
            continue
        basis = float(np.abs(a['base']-b['base']).max()) if (
            a['base'] is not None and b['base'] is not None and a['vertices']==b['vertices']) else None
        matrix = float(np.abs(a['matrix']-b['matrix']).max())
        why=[]
        if not a['editable'] or not b['editable']:
            why.append('notSingleLocalObjectInViewLayer')
        if a['topology']!=b['topology']:
            why.append('topology')
        if basis is None or basis>1e-6:
            why.append('relativeBasis')
        if matrix>1e-6:
            why.append('transform')
        rows[name] = dict(status='blocked' if why else 'geometryMatches', issues=why,
                          recipientVertices=a['vertices'], donorVertices=b['vertices'],
                          basisMaxAbs=basis, matrixMaxAbs=matrix,
                          newKeys=[] if why else sorted(set(b['plain'])-set(a['keys'])),
                          conflicts=sorted(set(b['plain']) & set(a['keys'])))
    return rows


def collect_copies(plan, donor):
    require(bool(donor) == bool(plan.get('copies')), 'Expected donor exactly when copying keys')
    result = []
    if donor:
        require(sha(donor) == plan['donorSha256'], 'Donor hash mismatch')
        load(donor)
        for row in plan['copies']:
            o = get(row['mesh'], 'MESH')
            shapes = []
            for name in row['keys']:
                key, basis = key_data(o, name)
                shapes.append((name, coordinates(key)-basis, key.slider_min, key.slider_max))
            result.append((o.name, topology(o.data), np.array(o.matrix_world), basis, shapes))
    return result


def edit(plan, donors, exporter):
    rig = get(plan['armature'], 'ARMATURE')
    extend_scope(rig,plan.get('correctiveScope',[]))
    bones = rig.data.bones
    for row in plan.get('marks', []):
        p = bones[row['bone']].hotools_boneprops
        require(p.humanoidMapping == row['from'], f"Mapping changed: {row['bone']}")
        p.humanoidMapping = row['to']
    folders = rig.data.collections_all
    for row in plan.get('collections', []):
        name = row['name']
        if 'createUnder' in row:
            require(name not in folders, f'Collection already exists: {name}')
            parent = folders[row['createUnder']] if row['createUnder'] else None
            c = rig.data.collections.new(name, parent=parent)
            require(c.name == name, 'Name truncated or changed')
        else:
            c = folders[name]
        for n in row['add']:
            require(n not in c.bones and c.assign(bones[n]), f'Cannot add new member: {name}/{n}')
    for row in plan.get('auxInfluences', []):
        n, key = row['bone'], row['constraint']
        c = rig.pose.bones[n].constraints[key]
        groups = bones[n].hotools_boneprops.constraintGroups
        owners = [g.groupId for g in groups for m in g.members
                  if m.constraintName == key and m.constraintType == c.type]
        require(owners == [row['groupId']] and c.type == 'COPY_ROTATION' and not c.mute and c.enabled,
                f'Expected one registered active copy rotation: {n}/{key}')
        require(abs(c.influence-row['from']) < 1e-6, f'Influence changed: {n}/{key}')
        anim = rig.animation_data
        if anim:
            require(not (anim.action or anim.nla_tracks or
                         any(f.data_path == c.path_from_id('influence') for f in anim.drivers)),
                    'Check animation and drivers before editing auxiliary influences')
        c.influence = row['to']
    for name, topology_id, matrix, basis, shapes in donors:
        o = get(name, 'MESH')
        sk = o.data.shape_keys
        require(topology(o.data) == topology_id, f'Topology or vertex order changed on {name}')
        require(sk and sk.use_relative, f'Expected an existing relative basis: {name}')
        rest = coordinates(sk.reference_key)
        require(np.allclose(rest,basis,atol=1e-6,rtol=0) and
                np.allclose(matrix,np.array(o.matrix_world),atol=1e-6,rtol=0), f'Rest or transform changed: {name}')
        for label, delta, lo, hi in shapes:
            require(label not in sk.key_blocks, f'Would replace an existing key: {name}/{label}')
            key = o.shape_key_add(name=label, from_mix=False)
            require(key.name == label, 'Key name truncated or changed')
            key.slider_min, key.slider_max = lo, hi
            key.data.foreach_set('co', rest+delta)
    for row in plan.get('gains', []):
        obj = get(row['mesh'], 'MESH')
        for name in row['keys']:
            key, base = key_data(obj, name)
            require(not getattr(key,'lock_shape',False), f'Locked key: {obj.name}/{name}')
            require(not any(k.relative_key == key for k in obj.data.shape_keys.key_blocks),
                    f'{name} has dependent keys')
            key.data.foreach_set('co', base+(coordinates(key)-base)*row['scale'])
    bpy.context.view_layer.update()
    info = rig_data(rig, exporter)
    check_mapping(info['marks'])
    exporter.capture_reference_poses([rig])
    return info


def subjects(plan):
    result = {}
    for name in plan['meshes']:
        o = get(name, 'MESH')
        info = mesh_data(o)
        require(info['skin'] == [plan['armature']], f'Expected exactly the selected skin on {name}')
        result[name] = info
    return result


def detach_controls(plan):
    """Explicit static export only. The archived .blend is already closed and verified."""
    rig = get(plan['armature'], 'ARMATURE')
    removed = []
    for rule in plan.get('exportOnlyOmit', []):
        control = get(rule['controlRig'], 'ARMATURE')
        matched = []
        for bone in rig.pose.bones:
            c = bone.constraints.get(rule['name'])
            if not c or c.type != rule['type'] or c.target != control:
                continue
            props = bone.bone.hotools_boneprops
            owned = any(m.constraintName==c.name for g in props.constraintGroups for m in g.members)
            require(not owned and not props.hoAux.isHoAuxBone and not props.auxBone.isAuxBone
                    and c.subtarget in control.data.bones, f'Unsafe external constraint: {bone.name}/{c.name}')
            matched.append((bone,c))
        require(len(matched) == rule['count'], f'External control count changed: {rule["name"]}')
        for bone,c in matched:
            removed.append(dict(bone=bone.name, name=c.name, type=c.type,
                                target=c.target.name, subtarget=c.subtarget))
            bone.constraints.remove(c)
    bpy.context.view_layer.update()
    return removed


def export(plan, out):
    for obj in bpy.context.view_layer.objects:
        obj.select_set(False)
    for name in [plan['armature'], *plan['meshes']]:
        o = bpy.context.view_layer.objects[name]
        o.hide_viewport = o.hide_select = False
        o.hide_set(False)
        o.select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects[plan['armature']]
    bpy.context.view_layer.update()
    require({o.name for o in bpy.context.selected_objects} == {plan['armature'], *plan['meshes']},
            'Selection mismatch. Check collection visibility on a working copy')
    out.mkdir()
    result = bpy.ops.ho.final_fbx_export('EXEC_DEFAULT', filepath=str(out/'Character.fbx'),
        exportUnityMetadata=True, applyArmaturePose=False, applyExportConstraints=False,
        generateMCHBones=False, addLeafBones=False, allowNativeConstraintApproximation=False)
    require('FINISHED' in result, 'HoTools export failed')


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--hotools', type=Path, required=True)
    p.add_argument('--blend', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True, help='New directory, never reused')
    p.add_argument('--plan', type=Path, help='Omit for inspection only')
    p.add_argument('--donor', type=Path, help='Optional compatible baked working copy')
    p.add_argument('--compare', action='store_true', help='Read-only donor comparison instead of a build')
    a = p.parse_args(sys.argv[sys.argv.index('--')+1:])
    root, src = a.out.absolute(), a.blend.resolve(strict=True)
    require(not root.exists() and not root.is_symlink(), 'Choose a new output directory')
    source_hash = sha(src)
    plan = read(a.plan) if a.plan else None
    if a.plan:
        check_plan(plan)
        require(source_hash == plan['sourceSha256'], 'Wrong source version')
    require(not a.compare or (a.donor and not plan), 'Use --compare with --donor and without --plan')
    require(not a.donor or plan or a.compare, 'Donor requires --compare or an explicit plan')
    exp = bootstrap(a.hotools)
    donor = a.donor.resolve(strict=True) if a.donor else None
    if a.compare:
        donor_sha = sha(donor)
        load(donor)
        compare_from = candidates()
    deltas = collect_copies(plan, donor) if plan else []
    load(src)
    initial = inspect(exp)
    initial.update(sourceSha256=source_hash, blender=bpy.app.version_string)
    root.mkdir(parents=True)
    write(root/'inventory.json', initial)
    if a.compare:
        match = compatible(candidates(),compare_from)
        require(sha(src)==source_hash and sha(donor)==donor_sha, 'Input changed during inspection')
        write(root/'compatibility.json',dict(sourceSha256=source_hash,donorSha256=donor_sha,meshes=match))
    print('HO:inventory', len(initial['rigs']), 'rigs,', len(initial['meshes']), 'meshes', source_hash)
    if not plan:
        return
    write(root/'plan.json', plan)
    rig = edit(plan, deltas, exp)
    meshes = subjects(plan)
    draft = root/'Character.blend'
    require('FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(draft), check_existing=False,
            compress=True, relative_remap=True), 'Could not save derivative')
    load(draft)
    check = inspect(exp)
    require(rig == rig_data(get(plan['armature'], 'ARMATURE'), exp) and subjects(plan) == meshes,
            'Round-trip changed edited data')
    for name, data in initial['meshes'].items():
        other = check['meshes'][name]
        changed = {k for op in plan.get('gains', []) + plan.get('copies', []) if op['mesh']==name for k in op['keys']}
        require(data['topology'] == other['topology'] and data.get('basis') == other.get('basis')
                and data['materials'] == other['materials']
                and all(other['keys'].get(k)==v for k,v in data['keys'].items() if k not in changed),
                f'Unplanned mesh or key change: {name}')
    write(root/'reopened.json', check)
    model = root/'model'
    detached = detach_controls(plan)
    write(root/'export-only.json', detached)
    export(plan, model)
    report = receipt(model, rig, meshes, plan.get('face'))
    report.update(sourceSha256=source_hash, blendSha256=sha(draft), planSha256=sha(root/'plan.json'),
                  blender=bpy.app.version_string, missingFiles=check['missingFiles'],
                  omittedExternalControls=len(detached), omissionsSha256=sha(root/'export-only.json'))
    require(report['sources'] + len(detached) == len(rig['constraints']),
            'Unexpected additional or missing constraint sources. Inspect the IR before delivery.')
    require(sha(src)==source_hash and (not donor or sha(donor)==plan['donorSha256']), 'Input changed during export')
    write(model/'handoff.json', report)
    print('HO:handoff', report['mappings'], 'mappings,', report['collectionCount'], 'collections,',
          report['sources'], 'constraints,',len(report['unlistedCorrectives']),'unlisted drivers,',report['diagnostics'][:4])


if __name__ == '__main__':
    main()
