"""Bake single-frame ARKit assets on a trusted Blender face-rig copy.

Usage: See ../references/bake.md. Blender 4.5 background only, no live tracker.
"""
import argparse
import collections
import hashlib
import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Quaternion

# Order follows the studio's A01..A52 list. D01 supplies the A37 target.
NAMES = tuple("""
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
CLOSE = 'mouthClose'
OPEN = 'jawOpen'
REF = 'neutral'


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def options():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--api-text', required=True, help='Trusted face API text in the input file')
    p.add_argument('--output', type=Path, required=True, help='New .blend file')
    p.add_argument('--report', type=Path, help='New JSON. Default: OUTPUT.bake.json')
    p.add_argument('--samples', type=Path, help='Optional new .npz of source samples for independent checks')
    p.add_argument('--lash-profile',choices=('source','tuck','tuck-tips'),default='source',
                   help='YQ v006 lower lash tuck. tuck-tips also keeps both small lash accents together')
    p.add_argument('--lining-profile',choices=('source','guarded'),default='source',
                   help='YQ v006 hidden oral lining correction for additive open, funnel and tongue mixes')
    p.add_argument('--lower-arch-profile',choices=('source','aligned','rounded'),default='source',
                   help='YQ v006 aligned lower arch. rounded preserves the v006B funnel and pucker translations')
    p.add_argument('--lower-wall-gain', type=float, default=0.,
                   help='Optional YQ v006 mouth liner correction, disabled by default (tested: 0.6)')
    p.add_argument('--tongue-profile',choices=('source','clearance','dorsal'),default='source',
                   help='YQ v006. source keeps the endpoint; clearance changes the tip; dorsal also lifts hidden Basis vertices.')
    p.add_argument('--park-face-rig', action='store_true',
                   help='Hide and lock the disconnected facial rig in the output copy, select the mesh')
    p.add_argument('--head-control', help='Optional upstream armature and pose bone as Object:Bone')
    p.add_argument('--eye-bone', action='append', default=[], help='Optional upstream eye bone on the output armature, repeatable')
    p.add_argument('--tolerance-mm', type=float, default=.003, help='Max endpoint, MMD and replay error')
    p.add_argument('--motion-tolerance-mm', type=float, default=.01,
                   help='Max motion residual on vertices shared by distinct upstream bones')
    a = p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    require(np.isfinite(a.tolerance_mm) and a.tolerance_mm > 0, 'invalid tolerance')
    require(np.isfinite(a.motion_tolerance_mm) and a.motion_tolerance_mm > 0,'invalid motion tolerance')
    require(0.<=a.lower_wall_gain<=.6, 'lower-wall-gain must be in [0,0.6]')
    a.output = a.output.resolve()
    a.report = a.report.resolve() if a.report else a.output.with_suffix('.bake.json')
    if a.samples:
        a.samples = a.samples.resolve()
    for path, ext in [(a.output, '.blend'), (a.report, '.json'), (a.samples, '.npz')]:
        if path:
            require(path.suffix.lower() == ext, f'expected {ext}: {path}')
            if path.exists():
                raise FileExistsError(path)
    return a


def co(seq):
    arr = np.empty((len(seq), 3), dtype=np.float32)
    seq.foreach_get('co', arr.ravel())
    return arr.astype(np.float64)


def put(seq, xyz):
    require(len(seq) == len(xyz) and np.isfinite(xyz).all(), 'invalid coordinates')
    seq.foreach_set('co', np.ascontiguousarray(xyz, dtype=np.float32).ravel())


def update():
    bpy.context.view_layer.update()


def matrix(o):
    return np.asarray(o.matrix_world, dtype=np.float64).copy()


def evaluate(objects, fixed=None):
    update()
    graph = bpy.context.evaluated_depsgraph_get()
    pos = {}
    for ob in objects:
        obj = ob.evaluated_get(graph)
        if fixed is not None:
            require(np.allclose(matrix(obj), fixed[ob.name], atol=1.e-6, rtol=0),
                    'object moved between samples: '+ob.name)
        xyz = co(obj.data.vertices)
        require(len(xyz) == len(ob.data.vertices) and np.isfinite(xyz).all(), 'topology/value: '+ob.name)
        pos[ob.name] = xyz
    return pos


def mix(pos, weights):
    return {n:b+sum((pos[k][n]-b)*v for k,v in weights.items())
            for n,b in pos[REF].items()}


def diff(x, y, mats, mm, skip=None):
    peak, total, count, obj, idx = 0., 0., 0, '', -1
    for n, pts in x.items():
        distances = np.linalg.norm((pts-y[n])@mats[n][:3,:3].T, axis=1)*mm
        if skip and skip[n]:
            distances[skip[n]] = 0.
        j = int(np.argmax(distances))
        if distances[j] > peak:
            peak, obj, idx = float(distances[j]), n, j
        total += float(distances@distances)
        count += len(pts)
    return dict(max_mm=peak, rms_mm=(total/count)**.5, mesh=obj, vertex=idx)


def topology(mesh):
    # Record original mesh indices. Triangulate may change evaluated loops
    # without changing vertex order, so compare original datablocks on reload.
    digest = hashlib.sha256()
    for items, field, width in ((mesh.edges,'vertices',2),(mesh.loops,'vertex_index',1),
                                (mesh.polygons,'loop_total',1)):
        data = np.empty(len(items)*width,dtype=np.int32)
        items.foreach_get(field,data)
        digest.update(data.tobytes())
    return digest.hexdigest()


def discover(host):
    rig = host.parent
    require(rig and rig.type=='ARMATURE', 'face host must have a parent deform armature')
    channels = {b.name for b in rig.pose.bones if any(
        getattr(c, 'target', None) == host for c in b.constraints)}
    require(channels, 'no output bone constrained to the face rig')
    parents = {}
    for b in rig.data.bones:
        # Every driven bone is traced to the first deforming ancestor outside
        # the facial layer. Eye bones retain their own parent space.
        if b.name not in channels or not b.use_deform:
            continue
        up = b.parent
        while up and (up.name in channels or not up.use_deform):
            up = up.parent
        require(up is not None, 'no upstream deform bone: '+b.name)
        parents[b.name] = up.name
    upstream = set(parents.values())
    objects, data = [], {}
    for o in sorted(bpy.data.objects, key=lambda ob:ob.name):
        if o.type != 'MESH':
            continue
        arms = [m for m in o.modifiers if m.type=='ARMATURE' and (m.show_viewport or m.show_render)]
        require(not any(m.object==host for m in arms), 'direct face skin is unsupported: '+o.name)
        if not any(m.object==rig for m in arms):
            continue
        old = {g.index:g.name for g in o.vertex_groups if g.name in parents}
        if not old:
            continue
        keys = o.data.shape_keys
        if keys:
            collision = set(NAMES).intersection(keys.key_blocks.keys())
            require(not collision, f'ARKit key collision: {o.name} {sorted(collision)}')
        remap = {}
        mixed = []
        for v in o.data.vertices:
            if not any(g.group in old and g.weight>0 for g in v.groups):
                continue
            downstream = {parents[old[g.group]] for g in v.groups if g.group in old and g.weight>0}
            others = {o.vertex_groups[g.group].name for g in v.groups if g.group not in old and g.weight>0}
            relevant = {k for k in others if k in rig.data.bones and rig.data.bones[k].use_deform}
            if len(downstream | relevant)>1:
                mixed.append(v.index)
            w = collections.defaultdict(float)
            for g in v.groups:
                key = o.vertex_groups[g.group].name
                if key in parents or key in upstream:
                    w[parents.get(key,key)] += g.weight
            require(all(0<=v<=1.00002 for v in w.values()), 'upstream weight over 1: '+o.name)
            remap[v.index] = dict(w)
        if not remap:
            continue
        require(o.name in bpy.context.view_layer.objects and not o.hide_viewport,
                'mesh unavailable in active view layer: '+o.name)
        require(o.data.users==1 and not (o.library or o.data.library), 'linked or shared mesh: '+o.name)
        require(len(arms)==1 and arms[0].show_viewport and arms[0].show_render, 'ambiguous skin: '+o.name)
        m = arms[0]
        require(m.use_vertex_groups and not (m.use_bone_envelopes or m.use_multi_modifier or
                m.use_deform_preserve_volume or m.vertex_group), 'requires unmasked linear skin: '+o.name)
        require(all(k.type in {'ARMATURE','TRIANGULATE'} for k in o.modifiers if k.show_viewport or k.show_render),
                'unsupported active modifier: '+o.name)
        require(not o.show_only_shape_key, 'disable show-only shape key: '+o.name)
        if keys:
            require(keys.use_relative and all(k.relative_key==keys.reference_key and not k.vertex_group for k in keys.key_blocks),
                    'requires relative unmasked keys with a common Basis: '+o.name)
            require(all(not k.mute and abs(k.value)<1.e-8 and k.slider_min<=0 and k.slider_max>=1 for k in keys.key_blocks),
                    'reset, unmute and check original keys: '+o.name)
            anim = keys.animation_data
            require(not anim or not (anim.drivers or anim.nla_tracks or (anim.action and (anim.action.fcurves or
                any(bag.fcurves for layer in anim.action.layers for strip in layer.strips
                    for bag in getattr(strip,'channelbags',()))))),
                    'animated source keys: '+o.name)
        objects.append(o)
        old_names = list(keys.key_blocks.keys()) if keys else ['Basis']
        data[o.name] = dict(old=old, remap=remap, mixed=mixed, names=old_names, topology=topology(o.data))
    require(objects, 'no meshes weighted to face output bones')
    return rig, parents, objects, data


def reweight(objects, table):
    for ob in objects:
        t = table[ob.name]
        # Retain group names and indices for masks and existing tools.
        affected = list(t['remap'])
        for gi in t['old']:
            ob.vertex_groups[gi].remove(affected)
        for vi, weights in t['remap'].items():
            for name, value in weights.items():
                vg = ob.vertex_groups.get(name) or ob.vertex_groups.new(name=name)
                vg.add([vi], min(1., value), 'REPLACE')
        ob.data.update()
    update()


def keys_on(objects, terms):
    for ob in objects:
        keys = ob.data.shape_keys
        if not keys:
            continue
        for k in keys.key_blocks:
            if k==keys.reference_key:
                continue
            v = terms.get(k.name,0.)
            if abs(k.value-v)>1.e-8:
                k.value = v


def sample_old(objects, mats):
    names = sorted({k.name for ob in objects if ob.data.shape_keys
        for k in ob.data.shape_keys.key_blocks if k!=ob.data.shape_keys.reference_key})
    out = {}
    for n in names:
        keys_on(objects, {n:1.})
        out[n] = evaluate(objects, mats)
    keys_on(objects,{})
    update()
    return out


def invert_skin(objects, mats, coords):
    # Measure the actual affine map after moving weights upstream. This
    # accounts for mesh/bone spaces, non-rest head transforms and mixed weights.
    probe = {}
    for o in objects:
        if not o.data.shape_keys:
            o.shape_key_add(name='Basis', from_mix=False)
        probe[o.name] = o.shape_key_add(name='__HO_probe__', from_mix=False)
    rest = evaluate(objects,mats)
    slopes = {n:np.empty((len(v),3,3)) for n,v in rest.items()}
    for i in range(3):
        for o in objects:
            k = probe[o.name]
            put(k.data, coords[o.name]+np.eye(3)[i])
            k.value = 1.
            o.data.update()
            o.data.shape_keys.update_tag()
        sample = evaluate(objects,mats)
        for n,v in sample.items():
            slopes[n][:,:,i] = v-rest[n]
    for o in objects:
        k = probe[o.name]
        k.value = 0.
        o.shape_key_remove(k)
    inv = {}
    for n,val in slopes.items():
        require(np.all(np.linalg.cond(val)<1.e4), 'singular upstream skin: '+n)
        inv[n] = np.linalg.inv(val)
    return rest, inv


def write_shapes(objects, old, pos, mats):
    coords = {o.name:co(o.data.shape_keys.reference_key.data if o.data.shape_keys else o.data.vertices)
              for o in objects}
    rest, inv = invert_skin(objects, mats, coords)
    for ob in objects:
        n, mesh = ob.name, ob.data
        keys = mesh.shape_keys
        # Convert evaluated deltas to the replacement skin's input space.
        # Rebase MMD coordinates, preserving their evaluated shape at weight 1.
        def local(delta):
            return np.einsum('vij,vj->vi',inv[n],delta)
        base = coords[n]+local(pos[REF][n]-rest[n])
        put(mesh.vertices, base)
        put(keys.reference_key.data, base)
        for k in keys.key_blocks:
            if k!=keys.reference_key:
                put(k.data,base+local(old[k.name][n]-pos[REF][n]))
        for name in NAMES:
            k = ob.shape_key_add(name=name, from_mix=False)
            require(k.name==name, 'shape key renamed: '+name)
            k.relative_key = keys.reference_key
            put(k.data,base+local(pos[name][n]-pos[REF][n]))
            k.value = 0.
        mesh.update()
        keys.update_tag()
    update()


# Linear keys reproduce individual poses. In-between and combined poses of
# the original driver graph can be nonlinear, so report those separately.
MIXES = {
    'chew_half': {OPEN:.5, CLOSE:.5},
    'chew_partial': {OPEN:.7, CLOSE:.3},
    'blink_half': {'eyeBlinkLeft':.5},
    'blink_squint': {'eyeBlinkLeft':1., 'eyeSquintLeft':.75},
    'look_blink': {'eyeLookInLeft':.6, 'eyeLookOutRight':.6, 'eyeBlinkLeft':.7},
    'brow_wide': {'eyeWideRight':.5, 'browOuterUpRight':.75},
    'open_smile': {OPEN:.7, 'mouthSmileLeft':.8, 'mouthSmileRight':.6},
    'open_stretch': {OPEN:.9, 'mouthStretchLeft':.65, 'mouthStretchRight':.65},
    'open_pucker': {OPEN:.65, 'mouthPucker':.6},
    'bare_teeth': {'mouthFunnel':.7, 'mouthDimpleLeft':.5, 'mouthDimpleRight':.5,
                   'mouthUpperUpLeft':.7,'mouthUpperUpRight':.7,
                   'mouthLowerDownLeft':.7,'mouthLowerDownRight':.7},
    'tongue_side': {OPEN:.55,'tongueOut':.85,'mouthLeft':.45},
}


def native_mixes(api, objects, mats):
    out = {}
    for label, weights in MIXES.items():
        terms = weights.copy()
        # D01 is the jaw-open, lips-closed target in the source rig.
        # Interpolate between neutral, A25 and D01 in native parameter space.
        if CLOSE in terms:
            c = terms.pop(CLOSE)
            terms[OPEN] -= c
            terms['D01'] = c
        api.reset(update=False)
        api.std(terms)
        out[label] = evaluate(objects,mats)
    api.reset()
    return out


def geometry_check(objects, rig, api, pos, mats, mm):
    # Optional labels used by the bundled rig. Missing labels are reported,
    # never treated as positive evidence that tooth positions match.
    out = {}
    for ob in objects:
        n = ob.name
        teeth = set()
        for g in ob.vertex_groups:
            bone = rig.pose.bones.get(g.name)
            if not bone:
                continue
            names = [bone.name]+[getattr(c,'subtarget','') for c in bone.constraints]
            if any(any(k in name.lower() for k in ('tooth','teeth','牙')) for name in names):
                teeth.add(g.index)
        ids = [v.index for v in ob.data.vertices if any(g.group in teeth and g.weight>0 for g in v.groups)]
        roots = []
        if n=='Body' and hasattr(api,'index') and 'socket_edges' in api.index():
            sockets = api.index()['socket_edges']
            roots = np.unique(np.asarray([sockets[t] for t in ('Top','Base')])).tolist()
            ids = connected(ob.data,roots)
            require(len(ids)==297 and len(roots)==108,'unexpected YQ tooth components')
        if not ids:
            continue
        def distance(a,b,indices):
            delta = (a[indices]-b[indices])@mats[n][:3,:3].T
            return float(np.linalg.norm(delta,axis=1).max()*mm)
        neutral, jaw, shut = [pos[p][n] for p in (REF,OPEN,'D01')]
        out[n] = dict(tooth_vertices=len(ids), root_vertices=len(roots), jaw_vs_neutral_mm=distance(jaw,neutral,ids),
                      jaw_vs_chew_mm=distance(jaw,shut,ids))
        if n=='Body' and hasattr(api,'index'):
            rows = api.index().get('lip_rows', [])
            out[n]['lip_rows_chew_vs_neutral_mm'] = [distance(shut,neutral,idx) for idx in rows if len(idx)]
    return out


def source_checks(api, objects, mats, pos, mm):
    # Catch accidental pose ID reordering, stale assets and missing channels.
    result = {}
    for name in NAMES:
        api.reset(update=False)
        api.std('D01' if name==CLOSE else name)
        ref = pos['D01'] if name==CLOSE else pos[name]
        result['D01' if name==CLOSE else name] = diff(evaluate(objects,mats),ref,mats,mm)
    api.reset()
    return result


def isolated(api, objects, mats, mm):
    # Driving the original face on top of the baked result must not move
    # any weighted vertex a second time.
    keys_on(objects,{OPEN:.7,'eyeBlinkLeft':.8,'mouthSmileRight':.5})
    base = evaluate(objects,mats)
    api.reset(update=False)
    api.std({OPEN:1.,'eyeBlinkLeft':1.,'eyeLookOutRight':.7,'browDownRight':.6})
    moved = evaluate(objects,mats)
    api.reset()
    keys_on(objects,{})
    update()
    return diff(moved,base,mats,mm)


def connected(mesh, seeds, exclude=()):
    excluded = set(exclude)
    graph = collections.defaultdict(set)
    for e in mesh.edges:
        a,b = e.vertices
        if a not in excluded and b not in excluded:
            graph[a].add(b)
            graph[b].add(a)
    seen = set(seeds)-excluded
    todo = list(seen)
    while todo:
        for v in graph[todo.pop()]-seen:
            seen.add(v)
            todo.append(v)
    return sorted(seen)


def require_yq_space(api,mats,table):
    name = 'Body'
    fingerprint = '6bdd69b7c5f0ac6a9c00ca219defed1a385e87e06645981b37d5b5513865a564'
    require(name in table and table[name]['topology']==fingerprint and
            np.allclose(mats[name],np.eye(4),atol=1.e-6) and 'socket_edges' in api.index(),
            'this profile needs the calibrated YQ v006 mesh in its original space')


def correct_lining(a, api, mats, pos, mm, table):
    """Guard the hidden liner in additive mixes without reshaping the outer lip."""
    if a.lining_profile == 'source':
        return dict(profile='source')
    name = 'Body'
    require_yq_space(api,mats,table)
    require(abs(mm-1000.)<1.e-6, 'unexpected units for YQ v006')
    obj = bpy.data.objects[name]
    outer, inner = api.index()['lip_rows']
    wall = sorted(set(connected(obj.data,inner,outer))-set(inner))
    require(len(wall)==161,'unexpected inner wall')
    api.reset()
    mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    mesh.calc_loop_triangles()
    tris = np.array([tuple(t.vertices) for t in mesh.loop_triangles],dtype=int)
    tris = tris[np.isin(tris,wall+list(inner)).all(1)]
    bands,seen = [],set(outer+inner)
    while set(wall)-seen:
        adjacent = np.isin(tris,list(seen)).any(1)
        band = sorted(set(tris[adjacent].ravel())-seen)
        require(band,'disconnected oral lining')
        seen.update(band)
        bands.append(np.asarray(band))
    require(list(map(len,bands))==[32,32,32,28,28,9],
            f'unexpected oral rings {list(map(len,bands))}')
    rest = pos[REF][name]*mm
    field = np.zeros_like(rest)
    for i,gain in enumerate((1.,.95,.80)):
        ids = bands[i]
        depth = gain*(1.-.95*np.clip((rest[ids,2]-1274.)/(3.5+4.*i),0.,1.))
        field[ids,1] = depth
        field[ids,0] = -.3*np.clip(rest[ids,0]/12.,-1.,1.)*depth
        field[ids,2] = .22*depth
    # Work in the endpoint basis first. D01 stays in place, so subtract
    # the new Open endpoint once when building the relative Close key.
    gains = {'tongueOut':6.4,OPEN:2.,'mouthFunnel':1.8}
    for k,g in gains.items():
        pos[k][name] += field*(g/mm)
    pos[CLOSE][name] = pos[REF][name]+(pos['D01'][name]-pos[OPEN][name])
    magnitudes = np.linalg.norm(field,axis=1)
    return dict(profile='guarded',mesh=name,wall_ids=wall,affected=np.flatnonzero(magnitudes).tolist(),
                depth_mm={**gains,CLOSE:-gains[OPEN]},
                lip_displacement_mm=float(magnitudes[outer+inner].max())*max(gains.values()))


def correct_lower_arch(a, api, mats, pos, old, mm, table):
    """Calibrate *one* lower dental arch for the entire additive ARKit space.

    The tip of the front incisor follows the original pose translations. All
    other crown vertices use the same frame at every endpoint. This prevents
    a rear molar from forming a white spike in low-jaw, high-smile captures.
    """
    if a.lower_arch_profile == 'source':
        return dict(profile='source')
    require_yq_space(api,mats,table)
    name = 'Body'
    mesh = bpy.data.objects[name].data
    roots = np.asarray(api.index()['socket_edges']['Base'],dtype=int).reshape(-1)
    ids = np.asarray(connected(mesh,roots.tolist()),dtype=int)
    pivot = 2790
    require(len(set(roots))==54 and len(ids)==162 and pivot in ids and pivot not in roots,
            'unexpected lower arch segmentation')
    require(abs(mm-1000.)<1.e-6, 'unexpected units for YQ v006')
    rest = pos[REF][name].copy()
    require(np.linalg.norm(rest[pivot]*mm-np.array([-.018,-103.165,1272.36]))<.05,
            'lower incisor calibration changed')
    require(np.abs(pos[OPEN][name][ids]-pos['D01'][name][ids]).max()*mm<.003,
            'jawOpen and D01 use different lower teeth')
    follow = {OPEN,'jawLeft','jawRight','jawForward','tongueOut'}
    extra = {}
    if a.lower_arch_profile == 'rounded':
        require(api.host().get('ho_face_round_v1') and api.index().get('round_trial',{}).get('label')=='006B',
                'rounded requires the YQ 006B calibration. For the unmodified v006 choose aligned.')
        # Preserve both arch translations from the calibrated poses. The
        # lower crown and its socket must share a single rigid transform.
        for key, target in (('mouthFunnel',(0.,.31,-1.75)),('mouthPucker',(0.,.185,-1.05))):
            move = (pos[key][name][ids]-rest[ids])*mm
            require(np.max(np.abs(move-target))<.002, 'unexpected lower arch translation in '+key)
            follow.add(key)
            extra[key] = ((pos[key][name][pivot]-rest[pivot])*mm).tolist()
    angle,seat = .36,6.3
    c,s = np.cos(-angle),np.sin(-angle)
    rotation = np.array(((1.,0.,0.),(0.,c,-s),(0.,s,c)))
    aligned = (rest-rest[pivot])@rotation.T
    aligned[roots] += rotation@np.array((0.,seat/mm,0.))
    crown = np.setdiff1d(ids,roots)
    def distances(points):
        v = points[crown]
        return np.linalg.norm(v[None]-v[:,None],axis=-1)
    target = distances(aligned)
    peak, rigid = 0.,0.
    for k,sample in pos.items():
        p = sample[name].copy()
        # Ignore submicron sampling noise on stationary controls.
        point = p[pivot] if k in follow else rest[pivot]
        if k=='D01':
            point = pos[OPEN][name][pivot]
        rigid = max(rigid,float(np.abs(distances(p)-target).max()*mm))
        delta = aligned[ids]+point-p[ids]
        peak = max(peak,float(np.linalg.norm(delta,axis=1).max()*mm))
        p[ids] = aligned[ids]+point
        sample[name] = p
    require(rigid<.001,'non-rigid crown in the input samples')
    lips = np.asarray(api.index()['lip_rows']).ravel()
    fixed = []
    for k,sample in old.items():
        # Some existing eye targets contain tiny incisor-axis cleanup (<0.02 mm).
        # Preserve those offsets relative to the new neutral, otherwise an
        # innocuous blink would restore the full, differently angled lower arch.
        inc = sample[name][ids]-rest[ids]
        if (np.abs(sample[name][lips]-rest[lips]).max()*mm>.001 or
                np.linalg.norm(inc,axis=1).max()*mm>.05):
            fixed.append(k)
        else:
            sample[name] = sample[name].copy()
            sample[name][ids] = pos[REF][name][ids]+inc
    # Rebuild closure as a true difference, never as an extra jaw pose.
    pos[CLOSE][name][ids] = pos[REF][name][ids]+(pos['D01'][name][ids]-pos[OPEN][name][ids])
    require(np.abs(pos[CLOSE][name][ids]-pos[REF][name][ids]).max()*mm<.0001,
            'mouthClose moved lower teeth')
    return dict(profile=a.lower_arch_profile,mesh=name,vertices=len(ids),root_vertices=len(roots),incisor=pivot,
                extra_follow_mm=extra,
                pitch_rad=-angle,seat_mm=seat,legacy_oral_fixed=sorted(fixed),
                max_source_crown_distance_error_mm=rigid,peak_adjustment_mm=peak)


def correct_lower_wall(a, api, objects, mats, pos, mm, table):
    """Optional YQ v006 liner correction, measured in evaluated mesh space."""
    if a.lower_wall_gain == 0:
        return {'gain':0.}
    name = 'Body'
    require_yq_space(api,mats,table)
    mesh = bpy.data.objects[name].data
    outer,inner = api.index()['lip_rows']
    wall = sorted(set(connected(mesh,inner,outer))-set(inner))
    require(len(wall)==161 and not set(wall).intersection(outer+inner),'unexpected inner wall')
    left,right = 'mouthLowerDownLeft','mouthLowerDownRight'
    recipe = {OPEN:1.,left:1.,right:1.}
    api.reset(update=False)
    api.std(recipe)
    native = evaluate(objects,mats)[name]
    api.reset()
    linear = mix(pos,recipe)[name]
    # Only take the positive inward part of the original nonlinear residual.
    # Fade before the two mouth corners to avoid pinching the closed liner.
    depth = np.zeros(len(mesh.vertices))
    depth[wall] = (native[wall,1]-linear[wall,1])*mm
    t = np.clip((depth-.8)/1.2,0.,1.)
    depth *= t*t*(3.-2.*t)*a.lower_wall_gain
    active = np.flatnonzero(depth>0).tolist()
    require(len(active)==13 and max(depth)<=1.60,'lower wall sample differs from the calibrated rig')
    # Broad overlap is intentional. A single side also moves the inner liner
    # on the opposite side. Full L+R recovers exactly one correction.
    u = np.clip(.5+linear[:,0]*mm/24.,0.,1.)
    left_share = .5+.1*(2.*u*u*(3.-2.*u)-1.)
    stats = dict(gain=a.lower_wall_gain, mesh=name, axis='local +Y', affected=active,
                 together_mm=float(np.max(depth)), per_key_mm={})
    for key, weight in [(left,left_share),(right,1.-left_share)]:
        offset = weight*depth
        pos[key][name] = pos[key][name].copy()
        pos[key][name][:,1] += offset/mm
        stats['per_key_mm'][key] = [float(offset[i]) for i in active]
    return stats


def correct_lashes(a, api, mats, pos, mm, table):
    """Stow the two lower lash strips during the *same side* blink only."""
    if a.lash_profile == 'source':
        return dict(profile='source')
    name = '睫毛下'
    require_yq_space(api,mats,table)
    require(name in table and
            table[name]['topology']=='c032a98351df13ed0a32afa5a76c87268dbe094a989d4568c0b699cf075eebdb'
            and np.allclose(mats[name],np.eye(4),atol=1.e-6) and abs(mm-1000.)<1.e-6,
            'lower lash calibration changed')
    rest = pos[REF][name]
    result = {}
    for side,sign in [('Left',1.),('Right',-1.)]:
        ids = np.flatnonzero(sign*rest[:,0]>.03)
        k = 'eyeBlink'+side
        require(len(ids)==66 and np.max(np.abs(pos[k][name][ids]-rest[ids]))*mm>1.,
                'wrong lower lash side')
        pos[k][name] = pos[k][name].copy()
        pos[k][name][ids,1] += 1.30/mm
        if a.lash_profile == 'tuck-tips':
            accents = ids[46:]
            expected = (46 if side=='Left' else 112) + np.arange(20)
            require(np.array_equal(accents,expected), 'lower lash component order changed')
            mesh = bpy.data.objects[name].data
            for piece in np.split(accents,2):
                require(set(connected(mesh,[int(piece[0])]))==set(piece),'lower lash accent is no longer separate')
            # Slide the two whole islands upward into the closing lash.
            # Keeping their tips slightly forward avoids a break across the socket.
            pos[k][name][accents,1] -= .16/mm
            pos[k][name][accents,2] += .85/mm
        result[k] = len(ids)
    metadata = {'tip_count_per_side':20,'tip_offset_from_tuck_mm':[0.,-.16,.85]} if a.lash_profile=='tuck-tips' else {}
    return dict(profile=a.lash_profile,mesh=name,changed=result,axis='local +Y',depth_mm=1.30,**metadata)


def park_pose_assets(host, objects):
    """Archive only this controller's Actions in the shape-key copy."""
    archived = []
    for action in bpy.data.actions:
        if (action.asset_data and action.library is None and len(action.slots)==1 and
                action.slots[0].identifier=='OB'+host.name):
            action.asset_clear()
            action.use_fake_user = True
            archived.append(action.name)
    guide = bpy.data.texts.get('YQ · 控制索引')
    if guide and host.name=='YQ_FaceRig':
        source = guide.as_string()
        guide.clear()
        guide.write('''羽啾面捕形态键 v006  |  Blender 4.5
这是 52 通道面捕副本。要用姿态资产或手调骨骼，请打开羽啾_面部骨骼Rig_v006.blend。
此副本中原表情动作已保留为普通动作，原控制骨架停用。请勿同时给它打键。
面部的 11 个网格各有 52 个同名键。单独改 Body 滑块只能看到 Body 的变化。
在 Blender 的 Python 控制台先执行以下两行，再任选一个 face 示例。
import bpy
face = bpy.data.texts['YQ_Review.py'].as_module().apply
face(jawOpen=.45, mouthSmileLeft=.35, mouthSmileRight=.30, eyeBlinkLeft=.82)
face(jawOpen=1, mouthClose=1)   # 验证咀嚼目标。下颌打开，唇线闭合
face()                            # 清除 52 路预览值

mouthClose 是咀嚼目标减去张颌，仅作为闭唇差量。输入端正常应与 jawOpen 配合。
实时回放不要混入原有 MMD 口型或镜头层。原始 MMD 键仍保留供对照。
下面仅存档骨骼工程的说明。

'''+source)
        guide.current_line_index = 0
        require('YQ_Review.py' not in bpy.data.texts,'duplicate review helper')
        helper = bpy.data.texts.new('YQ_Review.py')
        helper.write('''"""一次性对照 52 路形态键。不注册驱动、处理器或实时输入。"""
import bpy
NAMES = '''+repr(NAMES)+'''
OBJECTS = '''+repr(tuple(o.name for o in objects))+'''

def apply(**weights):
    if set(weights)-set(NAMES) or not all(0. <= float(i) <= 1. for i in weights.values()):
        raise ValueError("请使用已烘焙的 ARKit 名称及 0–1 数值")
    groups = [bpy.data.objects[n].data.shape_keys.key_blocks for n in OBJECTS]
    targets = [(g[k],float(weights.get(k,0.))) for g in groups for k in NAMES]
    for target,value in targets:
        target.value = value
    bpy.context.view_layer.update()
''')
        helper.use_module = False
        helper.current_line_index = 0
    return archived


def park_face(host, objects):
    # Preserve the original rig for inspection while avoiding accidental
    # posing of a now-disconnected facial control object in the saved copy.
    obj = next((o for o in objects if o.name=='Body'),objects[0])
    for ob in bpy.context.selected_objects:
        ob.select_set(False)
    host.hide_set(True)
    host.hide_select = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    obj.active_shape_key_index = obj.data.shape_keys.key_blocks.find(OPEN)
    update()
    return obj.name


def dorsal_tongue(api, pos, old, mm, idx, baseline, source, cy, cz):
    """YQ single-key approximation. Keep O, C and legacy oral targets fixed."""
    name = 'Body'
    ids = np.asarray(idx,dtype=np.intp)
    rest = baseline[ids]
    x,y,z = rest.T

    def smooth(t):
        s = np.clip(t,0.,1.)
        return s*s*(3.-2.*s)

    # Change only an occluded patch. The low original tip remains inside.
    lift = 3.35*smooth((1.4-np.hypot(x/14.,(y+81.)/10.))/1.01)
    def rebase(sample):
        sample[name] = sample[name].copy()
        sample[name][ids,2] += lift/mm

    # Keep the jawOpen and D01 endpoints. Their difference stays unchanged.
    # The other 50 keys move with Basis so eye/brow controls never move the
    # tongue. The absolute tongueOut endpoint is replaced separately below.
    for key,sample in pos.items():
        if key not in (OPEN,'D01','tongueOut'):
            rebase(sample)
    oral = np.union1d(ids, np.asarray(api.index()['lip_rows']).ravel())
    fixed = []
    for key,sample in old.items():
        if np.abs(sample[name][oral]*mm-baseline[oral]).max() > .001:
            fixed.append(key)
        else:
            rebase(sample)

    # The raised dorsal surface rolls into a rounded tip. Coordinates refer
    # to this character in neutral head space, millimetres.
    offset = z-np.interp(y,cy,cz)
    weight = smooth((14.-np.abs(x))/8.45)*(np.abs(offset)<1.5)*(y>=cy[0])*(y<=cy[-1])
    ty = [cy[0],-95.,-104.,-115.,-122.4,-127.7,-128.62,-124.5,-97.,cy[-1]-.85*14.]
    tz = [cz[0],1266.6,1268.5,1268.65,1267.78,1266.18,1268.95,1272.7,1275.65,cz[-1]]
    arch = np.interp(y,cy,[0.,0.,.15,.5,.8,1.,.96,.4,.1,0.])
    depth = np.interp(y,cy,ty)+5.*arch*(x/8.25)**2
    height = np.interp(y,cy,tz)+offset*.32+.45*arch*(x/6.)**2+.1*np.clip(np.abs(x)/6.,0.,1.)
    target = source[ids].copy()
    target[:,0] *= .9
    target[:,1] = y+weight*(depth-y)+(1.-weight)*.85*np.clip((y+88.)/19.,0.,1.)*(target[:,1]-y)
    target[:,2] = z+weight*(height-z)+(1.-weight)*np.minimum(0.,1274.-z)*.8

    # Distribute the sagittal stretch onto neighbouring triangles. Use the
    # evaluated neutral triangulation, not whichever pose was sampled last.
    api.reset()
    body = bpy.data.objects[name].evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    tri = np.empty(len(body.loop_triangles)*3,dtype=np.int32)
    body.loop_triangles.foreach_get('vertices',tri)
    tri = tri.reshape(-1,3)
    tri = np.searchsorted(ids,tri[np.isin(tri,ids).all(axis=1)])
    require(len(tri)>0 and len(np.unique(tri))==len(ids),'incomplete tongue triangles')
    i,j = tri.ravel(),np.roll(tri,axis=1,shift=1).ravel()
    i,j = np.r_[i,j],np.r_[j,i]
    length = np.linalg.norm(rest[i]-rest[j],axis=1)
    require(length.min()>.0001,'collapsed tongue edge')
    def distribute(limit):
        d = target[i]-target[j]
        allowance = np.sqrt(np.maximum(0.,(length*limit)**2-d[:,0]**2-d[:,2]**2))
        for _ in range(len(ids)):
            previous = target[:,1].copy()
            np.minimum.at(target[:,1], i, previous[j]+allowance)
            if np.array_equal(previous,target[:,1]):
                return
        raise RuntimeError('tongue depth did not converge')
    distribute(7.)
    lateral = smooth((-target[:,1]-108.)/13.)*np.minimum(2.,(target[:,0]/3.5)**2)
    target[:,1] -= 2.55*lateral
    distribute(3.95)
    target[:,2] = np.minimum(target[:,2],1275.35)
    ratio = np.linalg.norm(target[i]-target[j],axis=1)/length
    return target, dict(legacy_oral_fixed=sorted(fixed), neutral_indices=ids[lift>0.].tolist(),
        neutral_lift_mm=lift[lift>0.].tolist(), neutral_max_mm=float(lift.max()),
        max_edge_ratio_to_source_neutral=float(ratio.max()), absolute_fixed=[OPEN,'D01'],
        changed_relative=[OPEN,'tongueOut'])


def correct_tongue(a, api, mats, pos, old, mm, table):
    """Optional new endpoint for a single linear tongue key on the YQ mesh."""
    if a.tongue_profile == 'source':
        return {'profile':'source'}
    name = 'Body'
    require_yq_space(api, mats, table)
    mesh = bpy.data.objects[name].data
    idx = connected(mesh,[2445])
    require(len(idx)==354, 'unexpected tongue surface')
    baseline = pos[REF][name]*mm
    source = pos['tongueOut'][name]*mm
    # A straight interpolation of the original low, curled tip intersects
    # the lower dental arch. Use a higher dorsal patch at the new endpoint.
    # The dorsal variant also rebases the hidden tongue at rest.
    anchors = np.array([[0.,-95.85,1259.95],[0.,-80.87,1272.19],[0.,-72.49,1276.47]])
    require(np.max(np.abs(baseline[[2445,2255,2557]]-anchors))<.03,
            'the neutral tongue differs from the calibrated YQ mesh')
    x,y,z = baseline[idx].T
    # Head-space sagittal profiles in mm from the neutral tongue to the
    # protruding surface. The widths retain the original tongueOut shape.
    cy = [-92.59,-89.9,-86.76,-83.75,-80.87,-78.08,-75.31,-72.49,-69.78,-67.31]
    cz = [1263.31,1265.69,1268.26,1270.4,1272.19,1273.75,1275.16,1276.47,1277.66,1278.74]
    extra = {}
    if a.tongue_profile=='dorsal':
        target, extra = dorsal_tongue(api,pos,old,mm,idx,baseline,source,cy,cz)
    else:
        ty = [cy[0],-94.,-102.5,-117.,-122.,-121.1,-117.,-104.,-92.,cy[-1]-.85*14.]
        tz = [cz[0],1266.6,1268.9,1269.8,1268.35,1271.7,1274.,1275.55,1277.5,cz[-1]]
        offset = z-np.interp(y,cy,cz)
        s = np.clip((14.-np.abs(x))/11.,0.,1.)
        weight = s*s*(3.-2.*s)*(np.abs(offset)<1.5)*(y>=cy[0])*(y<=cy[-1])
        depth = np.interp(y,cy,ty)+(x/8.25)**2*np.interp(y,cy,[0.,0.,1.,2.5,4.,3.,1.,0.,0.,0.])
        target = source[idx].copy()
        target[:,1] = y+weight*(depth-y)+(1.-weight)*.85*np.clip((y+88.)/19.,0.,1.)*(target[:,1]-y)
        target[:,2] = z+weight*(np.interp(y,cy,tz)+offset*.65-z)+(1.-weight)*np.minimum(0.,1274.-z)*.8
    pos['tongueOut'][name] = pos['tongueOut'][name].copy()
    pos['tongueOut'][name][idx] = target/mm
    rim = np.asarray(api.index()['lip_rows']).ravel()
    lip_y = source[rim,1].min()
    return dict(profile=a.tongue_profile, mesh=name, component_vertices=len(idx), **extra,
        original_protrusion_mm=float(lip_y-source[idx,1].min()),
        new_protrusion_mm=float(lip_y-target[:,1].min()),
        endpoint_change_mm=float(np.linalg.norm(target-source[idx],axis=1).max()))


def endpoints(api, objects, mats):
    api.reset()
    pos = {REF:evaluate(objects,mats)}
    for i,n in enumerate(NAMES,1):
        api.reset(update=False)
        code = 'D01' if n==CLOSE else f'A{i:02d}'
        if hasattr(api,'find_pose'):
            entry = api.find_pose(code)
            if n!=CLOSE and entry.get('channel'):
                require(entry['channel']==n, f'unexpected source at {code}: {entry["channel"]}')
        api.use(code)
        sample = evaluate(objects,mats)
        if n==CLOSE:
            pos['D01'] = sample
            sample = {m:pos[REF][m]+(v-pos[OPEN][m]) for m,v in sample.items()}
        pos[n] = sample
    api.reset()
    return pos


def transport_motion(uncorrected_motion_body, pos, motion, mm, lining=()):
    """Bring intentional Body corrections into the independent upstream test.

    Fit each corrected island to its unmodified head/eye samples.  A nonrigid
    sample cannot serve as a reference.  The native pose samples stay intact.
    """
    result = {}
    if not uncorrected_motion_body or not motion:
        return result
    mesh = bpy.data.objects['Body'].data
    for name, raw in uncorrected_motion_body.items():
        delta = pos[name]['Body'] - raw
        changed = set(np.flatnonzero(np.linalg.norm(delta,axis=1)*mm>1.e-6).tolist())
        while changed:
            seed = min(changed)
            # The mouth liner is connected to the neck but rigid to the head.
            # Fit the whole liner, including the untouched stationary bands.
            ids = list(lining) if seed in lining else connected(mesh,[seed])
            changed.difference_update(ids)
            x = raw[ids]
            x0 = x-x.mean(axis=0)
            require(len(ids)>=3 and np.linalg.matrix_rank(x0)>=2, 'not enough points for upstream fit')
            for key, sample in motion.items():
                if key.split('/',1)[0]!=name:
                    continue
                y = sample['Body'][ids]
                y0 = y-y.mean(axis=0)
                u,_,vt = np.linalg.svd(x0.T@y0)
                r = u@vt
                if np.linalg.det(r)<0:
                    u[:,-1] *= -1.
                    r = u@vt
                error = float(np.max(np.linalg.norm(x0@r-y0,axis=1))*mm)
                require(error<.001, f'nonrigid upstream sample on {name} island {ids[0]}: {error} mm')
                sample['Body'][ids] = y + delta[ids]@r
                result.setdefault(key,[]).append(dict(first_vertex=ids[0], component_vertices=len(ids),
                    residual_mm=error, max_correction_mm=float(np.linalg.norm(delta[ids],axis=1).max()*mm)))
    return result


def motion_samples(a, rig, objects):
    poses = []
    if a.head_control:
        arm, bone = a.head_control.split(':',1)
        poses.append((arm,bone,.2,(0,0,1)))
    poses.extend((rig.name,n,.15,(0,1,0)) for n in a.eye_bone)
    out = {}
    for arm, name, angle, axis in poses:
        obj = bpy.data.objects[arm]
        bone = obj.pose.bones[name]
        original = bone.matrix_basis.copy()
        try:
            bone.matrix_basis = original@Quaternion(axis,angle).to_matrix().to_4x4()
            update()
            out[arm+':'+name] = evaluate(objects)
        finally:
            bone.matrix_basis = original
            update()
    return out


def moving(a, rig, objects, api=None):
    if not a.eye_bone and not a.head_control:
        return {}
    states = {}
    for k in (REF,OPEN,'eyeLookOutLeft'):
        if api is None:
            keys_on(objects, {} if k==REF else {k:1.})
        else:
            api.reset()
            if k!=REF:
                api.use(f'A{NAMES.index(k)+1:02d}')
        update()
        states.update({k+'/'+ctrl:x for ctrl,x in motion_samples(a,rig,objects).items()})
    if api is None:
        keys_on(objects,{})
    else:
        api.reset()
    update()
    return states


def verify(a, objects, old, pos, mats, mm, rig, expected_motion, native, table):
    for o in objects:
        keys = o.data.shape_keys.key_blocks
        t = table[o.name]
        require(list(keys.keys())==t['names']+list(NAMES),'incorrect shape key list: '+o.name)
        require(all(not k.mute and abs(k.value)<1.e-8 for k in keys), 'non-neutral saved keys: '+o.name)
        require(topology(o.data)==t['topology'], 'changed original mesh topology: '+o.name)
        require(not any(g.group in t['old'] and g.weight>0 for v in o.data.vertices for g in v.groups),
                'residual face weight: '+o.name)
    results = {}
    err = lambda x,y:diff(x,y,mats,mm)
    def compare(terms, expected):
        keys_on(objects, terms)
        return err(evaluate(objects,mats),expected)
    results['neutral'] = compare({},pos[REF])
    results['endpoints'] = {n:compare({n:1.},pos[n]) for n in NAMES}
    results['original_keys'] = {n:compare({n:1.},target) for n,target in old.items()}
    results['linear'] = {}
    results['rig_difference'] = {}
    for label, terms in MIXES.items():
        keys_on(objects,terms)
        actual = evaluate(objects,mats)
        results['linear'][label] = err(actual,mix(pos,terms))
        results['rig_difference'][label] = err(actual,native[label])
    for key, terms in [('まばたき',{OPEN:.45}), ('あ',{'browDownLeft':.65})]:
        if key in old:
            expected = mix(pos,terms)
            for n in expected:
                expected[n] += old[key][n]-pos[REF][n]
            results['linear']['original_'+key] = compare({**terms,key:1.}, expected)
    results['chew'] = {}
    for jaw, close in [(0.,0.),(.25,0.),(.25,.25),(.5,.2),(.75,.7),(1.,0.),(1.,1.)]:
        expected = mix(pos,{OPEN:jaw-close,'D01':close})
        results['chew'][f'{jaw}/{close}'] = compare({OPEN:jaw,CLOSE:close},expected)
    keys_on(objects,{})
    update()
    motion = moving(a,rig,objects)
    results['motion'] = {n:err(actual,expected_motion[n])for n,actual in motion.items()}
    # A facial delta occurs before skinning in a shape key and after skinning
    # in the original rig. They can differ at a neck/head blend during motion.
    mixed = {n:t['mixed'] for n,t in table.items()}
    results['unmixed_motion_max_mm'] = max(
        (diff(v,expected_motion[n],mats,mm,mixed)['max_mm'] for n,v in motion.items()), default=0.)
    results['motion_max_mm'] = max((v['max_mm'] for v in results['motion'].values()), default=0.)
    results['core_max_mm'] = max([results['neutral']['max_mm'], results['unmixed_motion_max_mm']]+[
        item['max_mm'] for cat in ['endpoints','original_keys','chew','linear'] for item in results[cat].values()])
    results['max_mm'] = max(results['core_max_mm'], results['motion_max_mm'])
    return results


def main(a):
    require(bpy.app.background and bpy.data.filepath, 'run in a separate background Blender process')
    src = Path(bpy.data.filepath)
    if bpy.context.mode=='POSE':
        bpy.ops.object.mode_set(mode='OBJECT')
    require(bpy.context.mode=='OBJECT', 'requires object or pose mode')
    api = bpy.data.texts[a.api_text].as_module()
    require(set(api.ARKIT)|{CLOSE}==set(NAMES), 'unsupported ARKit channel list')
    host = api.host()
    anim = host.animation_data
    require(not anim or not (anim.nla_tracks or anim.action), 'clear the active facial action and NLA first')
    api.reset()
    rig, parents, objects, table = discover(host)
    names = [o.name for o in objects]
    mm = 1000.*bpy.context.scene.unit_settings.scale_length
    mats = {o.name:matrix(o) for o in objects}
    report = dict(source=str(src), output=str(a.output), blender=bpy.app.version_string, mm_per_unit=mm,
        source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(), frame=bpy.context.scene.frame_current,
        api_text=a.api_text, names=NAMES, host=host.name, rig=rig.name, upstream=dict(collections.Counter(parents.values())),
        meshes={o.name:dict(vertices=len(o.data.vertices), transferred=len(table[o.name]['remap']),
                    old_keys=len(o.data.shape_keys.key_blocks)-1 if o.data.shape_keys else 0,
                    mixed_vertices=table[o.name]['mixed'], topology_sha256=table[o.name]['topology'], local_to_world=mats[o.name].tolist()) for o in objects})
    print('BAKE collect',names,flush=True)
    pos = endpoints(api,objects,mats)
    report['source_asset_vs_std'] = source_checks(api,objects,mats,pos,mm)
    report['geometry'] = geometry_check(objects,rig,api,pos,mats,mm)
    report['mixes'] = MIXES
    native = native_mixes(api,objects,mats)
    old = sample_old(objects,mats)
    uncorrected_motion_body = {k:pos[k]['Body'].copy() for k in (REF,OPEN,'eyeLookOutLeft')} if 'Body' in names else {}
    raw_lower = {}
    if a.lower_wall_gain:
        raw_lower = {k:pos[k]['Body'].copy() for k in ('mouthLowerDownLeft','mouthLowerDownRight')}
    report['lower_wall'] = correct_lower_wall(a,api,objects,mats,pos,mm,table)
    raw_tongue = pos['tongueOut']['Body'].copy() if a.tongue_profile!='source' else np.empty((0,3))
    report['tongue'] = correct_tongue(a,api,mats,pos,old,mm,table)
    raw_arch = pos[OPEN]['Body'].copy() if a.lower_arch_profile!='source' else np.empty((0,3))
    report['lower_arch'] = correct_lower_arch(a,api,mats,pos,old,mm,table)
    raw_lining = {k:pos[k]['Body'].copy() for k in (OPEN,'mouthFunnel','tongueOut',CLOSE)} if a.lining_profile!='source' else {}
    report['lining'] = correct_lining(a,api,mats,pos,mm,table)
    raw_lashes = [pos['eyeBlink'+s]['睫毛下'].copy() for s in ('Left','Right')] if a.lash_profile!='source' else []
    report['lashes'] = correct_lashes(a,api,mats,pos,mm,table)
    report['baked_geometry'] = geometry_check(objects,rig,api,pos,mats,mm)
    motion = moving(a,rig,objects,api)
    report['motion_corrections'] = transport_motion(uncorrected_motion_body,pos,motion,mm,report['lining'].get('wall_ids',()))
    report['amplitudes'] = {n:diff(pos[n],pos[REF],mats,mm) for n in NAMES}
    report['original_nonzero'] = [k for k,v in old.items() if diff(v,pos[REF],mats,mm)['max_mm']>1.e-4]
    for n in names:
        report['meshes'][n]['moving'] = [k for k in NAMES
            if diff({n:pos[k][n]},pos[REF],mats,mm)['max_mm']>1.e-4]
    report['motion_source'] = {n:diff(x,pos[n.split('/',1)[0]],mats,mm) for n,x in motion.items()}
    print('BAKE collected', len(pos), 'states',len(old),'original names',flush=True)
    reweight(objects,table)
    write_shapes(objects,old,pos,mats)
    report['isolation'] = isolated(api,objects,mats,mm)
    report['memory'] = verify(a,objects,old,pos,mats,mm,rig,motion,native,table)
    print('BAKE in-memory',report['memory']['max_mm'],'mm',flush=True)
    if a.samples:
        a.samples.parent.mkdir(parents=True, exist_ok=True)
        with a.samples.open('xb') as f:
            np.savez_compressed(f,objects=names,channels=list(pos),legacy=list(old),
                coords=np.array([np.concatenate([x[n] for n in names]) for x in pos.values()]),
                legacy_coords=np.array([np.concatenate([x[n] for n in names]) for x in old.values()]),
                sizes=[len(pos[REF][n]) for n in names],
                original_lower_names=list(raw_lower), original_lower_body=list(raw_lower.values()),
                original_lining_names=list(raw_lining), original_lining_body=list(raw_lining.values()),
                original_blink_lower_lash=raw_lashes,
                original_lower_arch_body=raw_arch, original_tongue_body=raw_tongue,
                original_neutral_body=uncorrected_motion_body.get(REF,np.empty((0,3))))
    report['tolerance_mm'] = a.tolerance_mm
    report['motion_tolerance_mm'] = a.motion_tolerance_mm
    report['failed_checks'] = []
    def check(ok, reason):
        if not ok:
            report['failed_checks'].append(reason)
    check(report['memory']['core_max_mm']<=a.tolerance_mm,'pre-save mesh error')
    check(report['memory']['motion_max_mm']<=a.motion_tolerance_mm,'pre-save upstream motion error')
    check(report['isolation']['max_mm']<=a.tolerance_mm,'facial bone double deformation')
    for n,stat in report['amplitudes'].items():
        check(stat['max_mm']>1.e-4,'inert global key: '+n)
    for n,stat in report['baked_geometry'].items():
        check(stat['jaw_vs_chew_mm']<=a.tolerance_mm,'D01 teeth differ from jawOpen: '+n)
    for n,stat in report['motion_source'].items():
        check(stat['max_mm']>1.e-4,'upstream control inactive: '+n)
    if not report['failed_checks']:
        a.output.parent.mkdir(parents=True, exist_ok=True)
        if a.output.exists():
            raise FileExistsError(a.output)
        if a.park_face_rig:
            report['parked_on'] = park_face(host,objects)
            report['archived_pose_assets'] = park_pose_assets(host,objects)
        result = bpy.ops.wm.save_as_mainfile(filepath=str(a.output),copy=True,relative_remap=True,compress=True)
        require(result=={'FINISHED'} and a.output.is_file(), 'output not saved')
        bpy.ops.wm.open_mainfile(filepath=str(a.output), load_ui=False, use_scripts=False)
        objects = [bpy.data.objects[n] for n in names]
        rig = bpy.data.objects[report['rig']]
        if a.park_face_rig:
            saved_host = bpy.data.objects[report['host']]
            check(all(n in bpy.data.actions and bpy.data.actions[n].use_fake_user and
                      not bpy.data.actions[n].asset_data for n in report['archived_pose_assets']),
                  'reopened pose archive')
            check(saved_host.hide_get() and saved_host.hide_select and
                  bpy.context.view_layer.objects.active==bpy.data.objects[report['parked_on']],
                  'reopened face rig parking state')
        report['reopened'] = verify(a,objects,old,pos,mats,mm,rig,motion,native,table)
        report['output_sha256'] = hashlib.sha256(a.output.read_bytes()).hexdigest()
        check(report['reopened']['core_max_mm']<=a.tolerance_mm,'reopened mesh error')
        check(report['reopened']['motion_max_mm']<=a.motion_tolerance_mm,'reopened upstream motion error')
        print('BAKE reopened',report['reopened']['max_mm'],'mm',flush=True)
    report['passed'] = 'reopened' in report and not report['failed_checks']
    a.report.parent.mkdir(parents=True, exist_ok=True)
    with a.report.open('x',encoding='utf-8') as f:
        json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
    require(report['passed'], f"check failed: {report['failed_checks']} ({a.report})")
    print('BAKE OK',len(objects),'meshes x',len(NAMES),'keys',a.output,flush=True)


if __name__=='__main__':
    main(options())

