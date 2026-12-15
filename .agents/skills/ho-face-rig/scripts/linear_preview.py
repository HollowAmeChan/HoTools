"""Opt-in fixed-camera replay cache for review_capture.

All objects are evaluated in the original background scene. Rendering uses
a temporary second scene. Refuse dynamic topology or inaccurate probes.
"""
import numpy as np


def require(value, reason):
    if not value:
        raise ValueError(reason)


def probe_indices(values):
    w = np.asarray(values, dtype=float)
    require(w.ndim == 2 and min(w.shape) > 0 and np.all(np.isfinite(w)), "无效的预览采样")
    # Check the first and last frame plus peaks of each input for geometry.
    geometry = np.unique(np.r_[0, len(w)-1, w.argmax(axis=0), w.sum(axis=1).argmax(),
                               np.linspace(0, len(w)-1, min(len(w), 8), dtype=int)])
    # Render, in particular, the frames most different from the starting pose.
    photos = [0]
    nearest = np.square(w-w[0]).sum(axis=1)
    for _ in range(4):
        i = int(nearest.argmax())
        if nearest[i] <= 1.e-14:
            break
        photos.append(i)
        nearest = np.minimum(nearest, np.square(w-w[i]).sum(axis=1))
    return np.union1d(geometry, photos), photos


def image_error(oracle, preview):
    a, b = np.asarray(oracle), np.asarray(preview)
    require(a.shape == b.shape and a.ndim == 2 and a.shape[1] == 3 and len(a), "复核图片尺寸不符")
    d = np.abs(a.astype(np.float64)-b)
    require(np.isfinite(d).all(), "非有限像素")
    return dict(mean=float(d.mean()), peak=float(d.max()), changed=float(np.mean(d.max(axis=1) > 4)))


def accept(d):
    return d["mean"] <= .02 and d["peak"] <= 64 and d["changed"] <= .0002


def read_png(bpy, path):
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        image.colorspace_settings.name = 'Non-Color'
        flat = np.empty(len(image.pixels), dtype=np.float32)
        image.pixels.foreach_get(flat)
        return np.rint(flat.reshape(-1, 4)[:, :3]*255.).astype(np.int16)
    finally:
        bpy.data.images.remove(image)


def draw(bpy, scene, path):
    scene.render.filepath = str(path.resolve())
    require("FINISHED" in bpy.ops.render.render(scene=scene.name, write_still=True) and path.is_file(),
            "后台渲染未写出 " + path.name)


def put(bpy, blocks, row):
    for group in blocks.values():
        for block, value in zip(group, row):
            if abs(block.value - value) > 1.e-8:
                block.value = float(value)
    bpy.context.view_layer.update()
    for obj, group in blocks.items():
        for block, value in zip(group, row):
            require(abs(block.value-value) <= 1.e-5, f"{obj}/{block.name} 被其他动画或驱动覆盖")


class Preview:
    def __init__(self, bpy, source, blockset, keys, rows, work):
        require(bpy.app.background and bpy.context.scene == source, "仅限当前后台场景")
        require(not source.render.use_motion_blur and not source.render.use_compositing and
                not source.render.use_sequencer and not source.render.use_multiview, "需要固定单机位")
        require(not source.camera.data.dof.use_dof, "请关闭景深或直接求值")
        self.stats = {"mode": "fixed_linear", "pictures": {}}
        weights = np.array([[float(r[k]) for k in keys] for r in rows])
        geos, photos = probe_indices(weights)
        self.stats["geometry_probes"] = [int(v) for v in geos]
        layer = bpy.context.view_layer
        put(bpy, blockset, np.zeros(len(keys)))
        base_objects = [o for o in layer.objects if not o.hide_render]
        require(not any(o.is_instancer for o in base_objects), "实例依赖场景需要直接渲染")
        require(not any(o.type not in {'EMPTY', 'ARMATURE', 'CAMERA', 'LIGHT', 'MESH', 'LATTICE',
                                       'SPEAKER', 'LIGHT_PROBE'} for o in base_objects), "存在未支持的渲染物件")
        dynamic = [o for o in base_objects if o.name in blockset]
        require(dynamic, "没有可见的 52 键物件")
        for o in dynamic:
            require(all(m.type in {'ARMATURE','TRIANGULATE','NORMAL_EDIT','WEIGHTED_NORMAL',
                                    'DATA_TRANSFER'} for m in o.modifiers if m.show_viewport or m.show_render),
                    o.name+" 含动态修改器")
            require(all(m.show_render==m.show_viewport for m in o.modifiers),o.name+" 视图和渲染修改器不同")
        graph = bpy.context.evaluated_depsgraph_get()
        # Work in evaluated local space. Object transform changes are checked
        # separately. Check every source edge and point count before packing.
        matrices = {o.name: np.asarray(o.evaluated_get(graph).matrix_world) for o in dynamic}
        from collect_oral import geometry
        mm = source.unit_settings.scale_length*1000.
        names = [o.name for o in dynamic]
        sizes = [len(o.data.vertices) for o in dynamic]
        sample = geometry(bpy, dict(objects=names, counts=sizes, mm_per_unit=mm))
        split = np.cumsum(sizes)[:-1]
        inv = [np.linalg.inv(matrices[n]) for n in names]
        base = sample()
        def get(row):
            put(bpy, blockset, row)
            points = sample()
            for o in dynamic:
                require(np.max(abs(np.asarray(o.evaluated_get(graph).matrix_world)-matrices[o.name])) < 1.e-7,
                        o.name+" 物体变换不是常量")
            return points
        changes = np.stack([get(w)-base for w in np.eye(len(keys))])
        delta = changes.reshape(len(keys), -1)
        def solve(w):
            return base+np.einsum('i,ij->j', w, delta).reshape(base.shape)
        peak = 0.
        for i in geos:
            diff = np.linalg.norm(solve(weights[i])-get(weights[i]),axis=1)
            peak = max(peak, float(diff.max()))
        require(peak <= .003, f"非线性误差 {peak:.6f} mm")
        self.stats["geometry_mm"] = peak
        put(bpy, blockset, np.zeros(len(keys)))
        # Scene.copy preserves render, colour, light-path and film settings.
        # Unlink only from the private scene's own master collection.
        target = source.copy()
        self.scene = target
        require(target != source and target.collection != source.collection, "无法创建独立场景")
        target.animation_data_clear()
        for sub in list(target.collection.children):
            target.collection.children.unlink(sub)
        for o in list(target.collection.objects):
            target.collection.objects.unlink(o)
        require(not list(target.objects), "临时场景未清空")
        graph = bpy.context.evaluated_depsgraph_get()
        targets = {}
        for o in [source.camera]+[o for o in base_objects if o.type in {'LIGHT','MESH'}]:
            ev = o.evaluated_get(graph)
            if o.type == 'MESH':
                if not len(ev.data.polygons) and o.name not in blockset:
                    continue
                data = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=graph)
            else:
                data = ev.data.copy()
            item = bpy.data.objects.new("Preview_"+o.name, data)
            item.matrix_world = ev.matrix_world.copy()
            target.collection.objects.link(item)
            if o == source.camera:
                target.camera = item
            if o.name in blockset:
                targets[o.name] = data
        require(set(targets)==set(names), "复查场景缺少面部网格")
        def apply(row):
            for n, m, block in zip(names, inv, np.split(solve(row), split)):
                mesh = targets[n]
                q = (block/mm) @ m[:3,:3].T+m[:3,3]
                mesh.vertices.foreach_set("co", np.ascontiguousarray(q, dtype='f').ravel())
                mesh.update()
        self.apply = apply
        for i in photos:
            w = weights[i]
            put(bpy, blockset, w)
            p, q = work/f"direct{i}.png", work/f"linear{i}.png"
            draw(bpy, source, p)
            apply(w)
            draw(bpy, target, q)
            err = image_error(read_png(bpy,p),read_png(bpy,q))
            self.stats["pictures"][str(i)] = err
            require(accept(err), f"第 {i} 帧渲染抽检超限 {err}")
        put(bpy, blockset, np.zeros(len(keys)))
        self.stats["meshes"] = names


def build(bpy, scene, blocks, keys, rows, work):
    """Fall back within this invocation. Never reuse approximations on mismatch."""
    try:
        obj = Preview(bpy, scene, blocks, keys, rows, work)
        print("LINEAR_PREVIEW", obj.stats, flush=True)
        return obj, obj.stats
    except (ValueError, RuntimeError, np.linalg.LinAlgError) as exc:
        put(bpy, blocks, np.zeros(len(keys)))
        print("LINEAR_FALLBACK", str(exc), flush=True)
        return None, {"mode":"direct", "reason":str(exc)}
