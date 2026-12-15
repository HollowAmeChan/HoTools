"""Create regional Blender pose assets from a trusted rig and a JSON manifest.
No external Python dependencies. The input .blend is never saved over.
"""
from pathlib import Path
import argparse, json, tempfile, sys, math, bpy

def read_args():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--preview-bank',type=Path,help='Verified PNG bank prepared by batch_preview.py')
    p.add_argument('--api-text',required=True,help='Trusted in-file Blender Text with the face API')
    dest=p.add_mutually_exclusive_group(required=True)
    dest.add_argument('--output',type=Path)
    dest.add_argument('--check',action='store_true',help='Build, render and replay without saving')
    p.add_argument('--size',type=int,default=320)
    p.add_argument('--samples',type=int,default=12)
    return p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])

def hand_name(api,name):
    # Accept old manifest names only if they map to the rig's actual hand controls.
    idx=api.index()
    aliases=idx.get('control_alias',{})
    raw=name if name.startswith('C.') else 'C.'+name
    if raw in aliases:candidate=aliases[raw]
    elif name.startswith(('C.','C_')):candidate=name
    else:candidate=('C_' if 'control_alias' in idx else 'C.')+name
    if candidate[2:] not in idx['controls'] or candidate not in api.host().pose.bones:raise KeyError(name)
    return candidate

def validate_manifest(api,rows,source):
    if not isinstance(rows,list) or not rows:raise ValueError('JSON 顶层应是非空数组')
    regions=api.index()['library']['regions']
    used=set(bpy.data.actions.keys())
    for i,r in enumerate(rows):
        unknown=set(r)-{'name','region','std','mmd','use','pose','vrm','live','polish','values','points_mm','preview','view','hand'}
        if unknown:raise KeyError(sorted(unknown))
        name=r['name']
        if not isinstance(name,str) or not name.strip() or len(name.encode('utf8'))>62 or name in used:raise ValueError(('name',name))
        used.add(name)
        if r['region'] not in regions:raise KeyError(r['region'])
        if sum(k in r for k in ['std','mmd','use','pose','vrm','live'])>1:raise ValueError('每项只能选一个起始配方')
        if 'use' in r and not isinstance(r['use'],list):raise TypeError('use 须为姿态编号数组')
        if 'polish' in r:
            if 'mmd' not in r or type(r['polish'])!=bool:raise ValueError('polish 只用于 MMD，值应为布尔值')
            import inspect
            if 'polish' not in inspect.signature(api.mmd).parameters:raise RuntimeError('当前文件不支持 MMD 的牙舌修正参数')
        if 'vrm' in r:
            if not hasattr(api,'vrm'):raise RuntimeError('当前文件没有 VRM 姿态接口')
            api.vrm_id(r['vrm'])
        if 'live' in r:
            if not hasattr(api,'live'):raise RuntimeError('当前文件没有 Live2D 参考姿态')
            label=str(r['live'])
            if label.isdigit():label='L%02d'%int(label)
            if not label.startswith('L') or api.find_pose(label).get('category')!='Live2D':raise KeyError(label)
        if 'hand' in r and type(r['hand'])!=bool:raise TypeError('hand')
        if not r.get('hand',True) and r.get('points_mm'):raise ValueError('points_mm 需要保留手调层')
        if 'preview' in r:
            if 'view' in r:raise ValueError('已有缩略图时省略 view')
            p=(source.parent/r['preview']).resolve(strict=True)
            if not p.is_file() or p.suffix.lower() not in ('.jpg','.jpeg','.png'):raise ValueError(p)
        view=r.get('view',{})
        if set(view)-{'yaw','pitch','width_mm','center_mm','hide'}:raise ValueError(view)
        if 'width_mm' in view and not float(view['width_mm'])>0:raise ValueError(view)
        if 'center_mm' in view and len(view['center_mm'])!=3:raise ValueError(view)
        for n in view.get('hide',[]):bpy.data.objects[n]
        if 'std' in r and not hasattr(api,'std'):raise RuntimeError('当前文件没有标准通道接口')
        if 'use' in r and not hasattr(api,'use'):raise RuntimeError('当前文件没有姿态编号接口')
        names=set()
        for n,xyz in r.get('points_mm',{}).items():
            key=hand_name(api,n)
            if key in names:raise ValueError(('同一只手调骨出现多个写法',n,key))
            names.add(key)
            if not isinstance(xyz,list) or len(xyz)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) for x in xyz):
                raise ValueError(('三维毫米位移',n,xyz))

def set_pose(api,row):
    api.reset(update=False)
    if 'std' in row:api.std(row['std'],update=False)
    if 'mmd' in row:
        opts={'polish':row['polish']} if 'polish' in row else {}
        api.mmd(row['mmd'],update=False,**opts)
    if 'vrm' in row:api.vrm(row['vrm'],update=False)
    if 'live' in row:
        token=str(row['live'])
        api.live('L%02d'%int(token) if token.isdigit() else token,update=False)
    if 'pose' in row:api.pose(row['pose'],update=False)
    for code in row.get('use',[]):api.use(code,update=False)
    api.set_values(row.get('values',{}),update=False)
    for name,xyz in row.get('points_mm',{}).items():
        api.point(hand_name(api,name),xyz,update=False)
    api.host().update_tag();bpy.context.view_layer.update()

def snapshot(api):
    obj=api.host()
    return (api.values(),{b.name:(tuple(b.location),tuple(b.rotation_euler),tuple(b.scale))
           for b in obj.pose.bones if b.name.startswith(('C.','K.','C_','COR_'))})
def restore(api,snap):
    p,bones=snap
    obj=api.host()
    api.set_values(p,update=False)
    for name,(l,r,s) in bones.items():
        b=obj.pose.bones[name];b.location=l;b.rotation_euler=r;b.scale=s
    obj.update_tag();bpy.context.view_layer.update()

def different(a,b):
    issues=[k for k,v in a[0].items() if abs(v-b[0][k])>1.e-6]
    for k,val in a[1].items():
        if any(abs(p-q)>1.e-6 for x,y in zip(val,b[1][k]) for p,q in zip(x,y)):issues.append(k)
    return issues

def render(api,dst,view,args):
    # All render settings live on a temporary scene. Restore object flags and
    # delete temporary datablocks before the output copy is written.
    d=bpy.data
    src=bpy.context.scene
    hidden=set(view.get('hide',[]))
    flags={o:o.hide_render for o in src.objects if o.name in hidden or o.hide_viewport or o.hide_get()}
    camera=api.camera(float(view.get('yaw',0)),pitch=float(view.get('pitch',0)),
        width=float(view.get('width_mm',235))*.001,center=tuple(float(x)*.001 for x in view.get('center_mm',[0,-90,1320])))
    camdata=camera.data
    stage=src.copy()
    world=d.worlds.new('Pose preview');world.use_nodes=True
    try:
        stage.world=world
        bg=next(n for n in world.node_tree.nodes if n.type=='BACKGROUND')
        bg.inputs[0].default_value=(.32,.36,.42,1);bg.inputs[1].default_value=1.
        stage.camera=camera
        for o in flags:o.hide_render=True
        r=stage.render;r.engine='CYCLES';r.film_transparent=False
        r.resolution_x=r.resolution_y=args.size;r.resolution_percentage=100
        r.use_border=False;r.use_compositing=False;r.use_sequencer=False
        r.image_settings.file_format='PNG';r.image_settings.color_mode='RGB'
        stage.view_settings.view_transform='Standard';stage.view_settings.look='None'
        stage.view_settings.exposure=0.;stage.view_settings.gamma=1.
        stage.cycles.samples=args.samples;stage.cycles.use_denoising=False
        stage.cycles.device='CPU';stage.cycles.max_bounces=1;stage.cycles.transparent_max_bounces=10
        r.filepath=str(dst)
        if bpy.ops.render.render(scene=stage.name,write_still=True)!={'FINISHED'} or not dst.exists():raise RuntimeError(dst)
    finally:
        for o,v in flags.items():o.hide_render=v
        bpy.context.window.scene=src
        d.scenes.remove(stage)
        d.objects.remove(camera,do_unlink=True)
        if not camdata.users:d.cameras.remove(camdata)
        if not world.users:d.worlds.remove(world)
        bpy.context.view_layer.update()

def main(a):
    if not bpy.app.background or not bpy.data.filepath:raise RuntimeError('需要独立 Blender 后台进程。')
    if a.output:
        a.output=a.output.resolve()
        if a.output.suffix.lower()!='.blend' or a.output.exists():raise FileExistsError(a.output)
    if a.size<1 or a.samples<1:raise ValueError('size / samples')
    rows=json.loads(a.manifest.read_text(encoding='utf-8-sig'))
    api=bpy.data.texts[a.api_text].as_module()
    validate_manifest(api,rows,a.manifest)
    bank=None
    if a.preview_bank:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from batch_preview import Bank
        bank=Bank(a.preview_bank,a.manifest)
    obj=api.host()
    if obj.animation_data and obj.animation_data.action:
        raise RuntimeError('面部骨架正在播放工作动作。请在独立副本内暂时解除动作后建库。')
    start=snapshot(api)
    try:
        with tempfile.TemporaryDirectory(prefix='ho_face_') as folder:
            for i,row in enumerate(rows):
                set_pose(api,row)
                before=snapshot(api)
                if 'preview' in row:preview=(a.manifest.parent/row['preview']).resolve()
                else:
                    preview=Path(folder)/('%03d.png'%i)
                    render(api,preview,row.get('view',{}),a)
                    restore(api,before)
                act=api.store_pose(row['name'],region=row['region'],hand=row.get('hand',True),preview=None if bank else preview)
                if bank:bank.set(act)
                if not act.preview or min(act.preview.image_size)<1:raise RuntimeError('缩略图写入失败')
                api.reset(update=False);api.apply_asset(act.name)
                bad=different(before,snapshot(api))
                if bad:raise ValueError(('选择的分区漏记了通道',row['name'],bad[:16]))
                print('POSE OK',act.name,len(act.fcurves),list(act.preview.image_size),flush=True)
    finally:restore(api,start)
    if different(start,snapshot(api)):raise RuntimeError('姿态恢复失败')
    if a.output:
        a.output.parent.mkdir(parents=True,exist_ok=True)
        if a.output.exists():raise FileExistsError(a.output)
        r=bpy.ops.wm.save_as_mainfile(filepath=str(a.output),copy=True,relative_remap=True,compress=True)
        if r!={'FINISHED'} or not a.output.is_file():raise RuntimeError('保存副本失败')
    print('POSE BATCH OK',len(rows),a.output or 'in memory only')

if __name__=='__main__':main(read_args())
