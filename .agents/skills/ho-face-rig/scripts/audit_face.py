"""Read-only face inventory for Blender 4.5. Never executes project text or saves a blend."""
from collections import Counter
from pathlib import Path
import argparse, json, sys
import bpy, numpy as np

def args():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--parent',help='Include mesh descendants of this object')
    p.add_argument('--mesh',action='append',default=[],help='Include a named mesh, repeatable')
    p.add_argument('--rig',action='append',default=[],help='Report pose assets targeting these armatures')
    p.add_argument('--epsilon-mm',type=float,default=.0001)
    p.add_argument('--max-influences',type=int,help='Advisory cap on matching positive bone groups per vertex. Never removes weights.')
    p.add_argument('--weight-epsilon',type=float,default=0.,help='Ignore weights at or below this value for the inventory.')
    p.add_argument('--out',type=Path,required=True)
    return p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])

def coords(block):
    a=np.empty(3*len(block.data),np.float32)
    block.data.foreach_get('co',a)
    return a.reshape(-1,3).astype(np.float64)

def components(mesh):
    # Connected-component counts help spot disconnected iris, highlights,
    # teeth, mouth lining or floating expression cards. They do not label parts.
    parents=list(range(len(mesh.vertices)))
    def root(k):
        while parents[k]!=k:
            parents[k]=parents[parents[k]]
            k=parents[k]
        return k
    for edge in mesh.edges:
        a,b=edge.vertices
        ra,rb=root(a),root(b)
        if ra!=rb:parents[rb]=ra
    counts=Counter(root(i) for i in range(len(parents)))
    return sorted(counts.values(),reverse=True)

def scan_mesh(obj,epsilon,seen,active,cap,cutoff):
    m=obj.data
    skins=[x.object for x in obj.modifiers if x.type=='ARMATURE' and x.object]
    bone_names={b.name for a in skins for b in a.data.bones}
    groups={g.index:g.name for g in obj.vertex_groups if g.name in bone_names}
    counts=Counter()
    used=Counter()
    over=[]
    for v in m.vertices:
        weights=sorted(((float(w.weight),groups[w.group]) for w in v.groups
                        if w.group in groups and w.weight>cutoff),key=lambda pair:(-pair[0],pair[1]))
        counts[len(weights)]+=1
        used.update(n for w,n in weights)
        if cap is not None and len(weights)>cap:
            over.append(dict(vertex=v.index,count=len(weights),sum=sum(w for w,n in weights),
                             tail_weight=sum(w for w,n in weights[cap:]),groups={n:w for w,n in weights}))
    check=dict(limit=cap,weight_epsilon=cutoff,peak=max(counts,default=0),
               over_count=len(over) if cap is not None else None,
               max_tail_weight=max((v['tail_weight'] for v in over),default=0.) if cap is not None else None,
               exceeding=over)
    rows=[]
    if m.shape_keys:
        ref=m.shape_keys.reference_key
        rel=m.shape_keys.use_relative
        cache={}
        linear=np.array(obj.matrix_world.to_3x3(),dtype=float)*1000*bpy.context.scene.unit_settings.scale_length
        for k in m.shape_keys.key_blocks:
            if k==ref:continue
            base=k.relative_key if rel else ref
            if base.name not in cache:cache[base.name]=coords(base)
            d=(coords(k)-cache[base.name])@linear.T
            dist=np.linalg.norm(d,axis=1)
            if not np.isfinite(dist).all():raise ValueError(obj.name+'/'+k.name)
            mask=dist>epsilon
            seen.setdefault(k.name,None)
            if mask.any():active.setdefault(k.name,[]).append(obj.name)
            rows.append(dict(name=k.name,base=base.name,moved=int(mask.sum()),
                             max_mm=float(dist.max(initial=0)),value=k.value,muted=bool(k.mute),mask=k.vertex_group))
    return dict(vertices=len(m.vertices),edges=len(m.edges),faces=len(m.polygons),
                component_sizes=components(m),armature_modifiers=[a.name for a in skins],
                weights_per_vertex=dict(sorted(counts.items())),used_bones=dict(used),influence_check=check,
                modifiers=[(x.name,x.type,bool(x.show_viewport))for x in obj.modifiers],
                keys_mode=('relative' if m.shape_keys.use_relative else 'absolute') if m.shape_keys else None,
                keys=rows)

def scan_rig(o):
    if o.type!='ARMATURE':raise TypeError(o.name)
    anim=o.animation_data
    drivers=list(anim.drivers) if anim else []
    items=[]
    for a in bpy.data.actions:
        if not a.asset_data:continue
        for slot in a.slots:
            if slot.identifier!='OB'+o.name:continue
            paths=set();n=0;frames=set()
            for layer in a.layers:
                for strip in layer.strips:
                    bag=strip.channelbag(slot) if strip.type=='KEYFRAME' else None
                    if bag:
                        for c in bag.fcurves:
                            paths.add(c.data_path);n+=1
                            frames.update(float(k.co[0]) for k in c.keyframe_points)
            missing=[]
            for q in sorted(paths):
                try:o.path_resolve(q)
                except (ValueError,TypeError):missing.append(q)
            items.append(dict(name=a.name,slot=slot.identifier,curves=n,frame_count=len(frames),
                      single=bool(a.asset_data.get('is_single_frame')),missing=missing,
                      non_pose_paths=sorted(x for x in paths if not x.startswith('pose.bones["')),
                      preview=list(a.preview.image_size) if a.preview else [0,0],catalog=a.asset_data.catalog_id))
    return dict(bone_count=len(o.data.bones),bone_prefixes=dict(Counter(b.name.partition('_')[0].partition('.')[0] for b in o.data.bones)),
                ho_fbx_control_rig=o.get('ho_fbx_control_rig') is True,
                parent=o.parent.name if o.parent else None,driver_count=len(drivers),invalid_drivers=[c.data_path for c in drivers if not c.is_valid or not c.driver.is_valid],
                non_simple_drivers=[c.data_path for c in drivers if c.driver.type=='SCRIPTED' and not c.driver.is_simple_expression],
                active_action=anim.action.name if anim and anim.action else None,pose_assets=items)

def main(a):
    if not bpy.app.background or not bpy.data.filepath:raise RuntimeError('需要打开文件的独立 Blender 后台。')
    if a.out.exists():raise FileExistsError(a.out)
    if not np.isfinite(a.epsilon_mm) or a.epsilon_mm<0:raise ValueError('epsilon-mm')
    if a.max_influences is not None and a.max_influences<1:raise ValueError('max-influences must be positive')
    if not 0<=a.weight_epsilon<1:raise ValueError('weight-epsilon must be >=0 and <1')
    bpy.context.view_layer.update()
    d=bpy.data
    objects=[d.objects[k]for k in a.mesh]
    if a.parent:objects+=[o for o in d.objects[a.parent].children_recursive if o.type=='MESH']
    if not objects or any(o.type!='MESH' for o in objects):raise ValueError('用 --mesh 或 --parent 指定面部网格。')
    seen={};active={}
    report=dict(source=Path(d.filepath).name,blender=bpy.app.version_string,epsilon_mm=a.epsilon_mm,
                unit_scale=bpy.context.scene.unit_settings.scale_length,objects={},rigs={})
    for o in dict.fromkeys(objects):
        r=report['objects'][o.name]=scan_mesh(o,a.epsilon_mm,seen,active,a.max_influences,a.weight_epsilon)
        t=r['influence_check']
        if t['limit'] is not None:
            print('WEIGHTS',o.name,'peak',t['peak'],'over',t['limit'],t['over_count'],'max tail',round(t['max_tail_weight'],6))
    report['active_names']=[k for k in seen if k in active]
    report['zero_names']=[k for k in seen if k not in active]
    report['changes_on']=active
    for n in a.rig:report['rigs'][n]=scan_rig(d.objects[n])
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open('x',encoding='utf8') as f:json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
    print('FACE AUDIT',len(report['objects']),'meshes',len(active),'nonzero names',len(report['zero_names']),'static',a.out)

if __name__=='__main__':main(args())
