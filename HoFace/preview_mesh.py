"""Private, local preview mesh writer. No file paths or scripts are read from the blend."""
import math
import os
from pathlib import Path
import stat
import struct
import tempfile

import numpy as np

_HEADER = struct.Struct("<5if")
_MAX_POINTS = 30000
_MAX_FACES = 120000


def _finite(a, limit, what):
    if not np.isfinite(a).all() or np.max(np.abs(a), initial=0) > limit:
        raise ValueError(f"{what}含有无效数值或超出范围")


def _array(data, shape, limit, what):
    a = np.asarray(data)
    if a.shape != shape or a.dtype.kind not in "fiu":
        raise ValueError(f"{what}维数有误，需要 {shape}")
    a = np.ascontiguousarray(a, dtype=np.float64 if len(shape) == 2 else "<f4")
    _finite(a, limit, what)
    return a


def _get(items, attr, components, dtype="<i4"):
    result = np.empty((len(items), components), dtype=dtype)
    items.foreach_get(attr, result.ravel())
    return result


def _geometry(objects):
    # Request tessellation only. The pose sampler owns the vertex order.
    total = start = 0
    triangles, texcoords, groups = [], [], []
    for obj in objects:
        mesh = obj.data
        if len(mesh.loops) > _MAX_FACES * 3:
            raise ValueError("预览三角面超过 120000，请缩小范围")
        mesh.calc_loop_triangles()
        tris = mesh.loop_triangles
        total += len(tris)
        if total > _MAX_FACES:
            raise ValueError("预览三角面超过 120000，请缩小范围")
        count = len(mesh.vertices)
        if tris:
            tri = _get(tris, "vertices", 3)
            if tri.min() < 0 or tri.max() >= count:
                raise ValueError("预览三角面索引无效")
            triangles.append(tri + start)
            layer = mesh.uv_layers.active
            if layer:
                corners = _get(tris, "loops", 3)
                data = _get(layer.data, "uv", 2, "<f4")
                if corners.min() < 0 or corners.max() >= len(data):
                    raise ValueError("预览角点索引无效")
                texcoords.append(data[corners])
            else:
                texcoords.append(np.zeros((len(tris), 3, 2), dtype="<f4"))
            slots = _get(tris, "material_index", 1).ravel()
            order = np.argsort(slots)
            cuts = np.flatnonzero(np.diff(slots[order])) + 1
            for subset in np.split(order, cuts):
                index = int(slots[subset[0]])
                mat = obj.material_slots[index].material if 0 <= index < len(obj.material_slots) else None
                groups.append((total - len(tris) + subset, mat, layer is not None))
        start += count
    if not triangles:
        raise ValueError("预览范围内没有三角面")
    uv = np.concatenate(texcoords)
    _finite(uv, 200, "UV")
    return np.concatenate(triangles), uv, groups


def _signature(tri, uv):
    """Canonical cyclic (not mirrored) order with UV seams and multiplicity."""
    rows = np.arange(len(tri))[:, None]
    cols = (tri.argmin(axis=1)[:, None] + np.arange(3)) % 3
    ordered = np.empty((len(tri), 9), dtype="<i4")
    ordered[:, :3] = tri[rows, cols]
    ordered[:, 3:] = np.rint(uv[rows, cols].reshape(-1, 6) * 1e6)
    return ordered.view('V36').reshape(-1)


def _read_reference(path, basis, tri, uv):
    # Review meshes may omit overlays. A cached face must be a sub-multiset
    # of the current oriented triangles, including UV corners.
    path = Path(path).absolute()
    if str(path).startswith(("//", "\\\\")) or path.suffix.lower() != ".bin":
        raise ValueError("仅接受本地预览缓存")
    if path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("预览缓存不能为链接或特殊文件")
    with path.open("rb") as f:
        n, count, width, height, extra, scale = _HEADER.unpack(f.read(_HEADER.size))
        if (n != len(basis) or not 1 <= count <= len(tri) or extra or
                not 1 <= width <= 4096 or not 1 <= height <= 4096 or not 15 <= scale <= 400):
            raise ValueError("预览缓存尺寸与当前网格不匹配")
        pixels = height * (width + 1)
        expected = _HEADER.size + count * 36 + pixels * 4 + n * 12 * 158
        if os.fstat(f.fileno()).st_size != expected:
            raise ValueError("预览缓存长度有误")
        faces = np.fromfile(f, "<i4", count * 3).reshape(count, 3)
        coords = np.fromfile(f, "<f4", count * 6).reshape(count, 3, 2)
        if faces.min() < 0 or faces.max() >= n:
            raise ValueError("预览缓存三角面索引无效")
        _finite(coords, 200, "缓存 UV")
        ids, freq = np.unique(_signature(tri, uv), return_counts=True)
        requested, times = np.unique(_signature(faces, coords), return_counts=True)
        pos = np.searchsorted(ids, requested)
        if np.any(pos >= len(ids)) or np.any(ids[pos] != requested) or np.any(times > freq[pos]):
            raise ValueError("预览缓存的拓扑、绕序或 UV 不匹配")
        image = np.fromfile(f, "u1", pixels * 4).reshape(height, width + 1, 4)
        if not np.array_equal(image[:, 0], image[:, -1]) or image[:, :, 3].max() < 93:
            raise ValueError("预览缓存贴图无效")
        old = np.fromfile(f, "<f4", n * 3).reshape(n, 3)
        _finite(old, 5000, "缓存中性坐标")
        offsets = basis - old
        center = offsets.mean(axis=0)
        if np.max(np.abs(offsets - center)) > .01:
            raise ValueError("预览缓存的点序或中性坐标不匹配")
        # Never read cached deltas. Only the active armature can supply poses.
        return faces, coords, image, scale, center


def _camera(basis, deltas):
    """Find the mouth center and approximate interocular scale in face space."""
    span = np.ptp(basis, axis=0)
    scale = max(span[0] / 1.95, span[1] / 1.95, 15.0)
    # The current 52-channel order uses A30 for pucker and A25 for jaw.
    for index in (29, 24):
        weights = np.linalg.norm(deltas[index], axis=1)
        peak = weights.max()
        if peak > .01 and np.count_nonzero(weights > .15 * peak) >= 3:
            points = basis[weights > .15 * peak]
            center = np.median(points, axis=0)
            center[2] = np.percentile(points[:, 2], 93)
            scale = max(scale, np.ptp(points[:, 0]) / .73)
            break
    else:
        center = (basis.min(axis=0) + basis.max(axis=0)) * .5
        scale = max(scale, span[0] / .73, span[1] / .38)
        center[1] += .049 * min(scale, 400.)
    return float(np.clip(scale, 15, 400)), center


def _material(mat, has_uv):
    """Prefer base-color inputs. Never open, reload or enumerate texture files."""
    color = mat.diffuse_color[:3] if mat else (.68, .63, .58)
    image = None
    if mat and mat.node_tree:
        for node in mat.node_tree.nodes:
            if node.type == 'BSDF_PRINCIPLED':
                color = node.inputs["Base Color"].default_value[:3]
            if node.type != 'TEX_IMAGE' or not has_uv or node.image is None:
                continue
            im = node.image
            if im.source not in {"FILE", "GENERATED"} or not im.has_data:
                continue
            if any(link.to_socket.name in {"Base Color", "Color", "Albedo"}
                   for link in node.outputs[0].links):
                image = im
    return color, image


def _srgb(a):
    a = np.clip(a, 0, 1)
    return np.rint(255 * np.where(a < .0031308, a * 12.92, 1.055 * a ** (1 / 2.4) - .055)).astype("u1")


def _sample(image, length):
    width, height = image.size
    if not 1 <= width <= 4096 or not 1 <= height <= 4096 or len(image.pixels) != 4 * width * height:
        return None
    data = np.empty(width * height * 4, dtype="<f4")
    image.pixels.foreach_get(data)
    data = data.reshape(height, width, 4)
    # Blender orders rows from bottom to top. The software rasterizer flips V.
    k = (np.arange(length) + .5) / length
    out = np.empty((length, length, 4), dtype="u1")
    cols, rows = (k * width).astype(int), (k[::-1] * height).astype(int)
    for i in range(0, length, 64):
        block = data[rows[i:i+64, None], cols]
        if not np.isfinite(block).all():
            return None
        out[i:i+64, :, :3] = _srgb(block[:, :, :3])
        out[i:i+64, :, 3] = np.rint(np.clip(block[:, :, 3], 0, 1) * 255)
    return out if out[:, :, 3].max() >= 93 else None


def _atlas(basis, tri, uv, groups):
    # A bounded atlas plus a shaded ramp per solid color keeps an untextured
    # head legible, without needing Blender's viewport renderer or a GPU.
    colors, images, specs = {}, {}, []
    for items, mat, has_uv in groups:
        color, image = _material(mat, has_uv)
        if not np.isfinite(color).all():
            color = (.68, .63, .58)
        color = tuple(color)
        row = colors.setdefault(color, len(colors))
        if image and len(images) < 16:
            images.setdefault(image, len(images))
        specs.append((items, row, image))
    if len(colors) > 2048:
        raise ValueError("预览范围内的材质颜色超过 2048")
    grid = math.ceil(math.sqrt(len(images)))
    pixels = max((max(im.size) for im in images), default=0)
    width = min(2048, max(256, grid * (pixels + 2)))
    side = width // grid if grid else 0
    height = side * grid + len(colors)
    tex = np.empty((height, width + 1, 4), dtype="u1")
    tex[:] = (200, 193, 187, 255)
    offsets = {}
    for image, idx in images.items():
        rgba = _sample(image, side - 2)
        if rgba is None:
            continue
        x, y = idx % grid * side, idx // grid * side
        tex[y:y + side, x:x + side] = np.pad(rgba, ((1, 1), (1, 1), (0, 0)), mode='wrap')
        offsets[image] = (x + 1, y + 1)
    for color, row in colors.items():
        tex[-1-row, :width, :3] = _srgb(np.linspace(.22, 1., width)[:, None] * color)
    tex[:, -1] = tex[:, 0]
    # Shared vertex normals for a continuous ramp across neighboring triangles.
    p = basis[tri]
    normal = np.cross(p[:, 1]-p[:, 0], p[:, 2]-p[:, 0])
    normals = np.zeros_like(basis)
    for corner in range(3):
        np.add.at(normals, tri[:, corner], normal)
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    shade = np.clip(normals @ [-.25, .38, .88], 0., 1.)
    coords = np.empty_like(uv)
    for items, row, image in specs:
        if image in offsets:
            x, y = offsets[image]
            part = uv[items]
            part = np.clip(part - np.floor(part.min(axis=1, keepdims=True)), 0., 1.)
            coords[items, :, 0] = (x + (side - 2) * part[:, :, 0]) / width
            coords[items, :, 1] = 1 - (y + (side - 2) * (1 - part[:, :, 1])) / height
        else:
            coords[items, :, 0] = (.5 + (width - 1) * shade[tri[items]]) / width
            coords[items, :, 1] = (row + .5) / height
    return coords, tex, len(offsets)


def surface(objects, basis, deltas, reference=None):
    """Verified in-memory geometry shared by the viewer and pose asset icons."""
    if not 3 <= len(basis) <= _MAX_POINTS:
        raise ValueError("请选择不超过 30000 点的面部区域")
    tri, uv, groups = _geometry(objects)
    warning = ""
    ref = None
    if reference is not None:
        try:
            ref = _read_reference(reference, basis, tri, uv)
        except (ValueError, OSError, struct.error, RuntimeError) as exc:
            warning = "已改用当前网格材质：" + str(exc)
    if ref is not None:
        tri, uv, tex, scale, center = ref
        textures = 1
    else:
        scale, center = _camera(basis, deltas)
        # Single-sided sheets sometimes face away from the camera. Only
        # reverse the temporary copy when every projected face is culled.
        points = basis[tri]
        z = np.cross(points[:, 1]-points[:, 0], points[:, 2]-points[:, 0])[:, 2]
        if not np.any(z > 0) and np.any(z < 0):
            tri, uv = tri[:, ::-1].copy(), uv[:, ::-1].copy()
        uv, tex, textures = _atlas(basis, tri, uv, groups)
    return tri, uv, tex, scale, center, textures, warning, ref is not None


def write_mesh(path, objects, basis, deltas, previous=None, reference=None):
    """Write a P.bin snapshot in the active rig's ordered, millimetre face space.

    previous is the optional last bake relative to the same neutral. An
    optional local P-format reference contributes only a verified atlas,
    triangle subset and camera. The caller owns its private session directory.
    """
    path = Path(path)
    objects = list(objects)
    if not objects or any(not o or o.type != "MESH" for o in objects) or len(set(objects)) != len(objects):
        raise ValueError("预览需要一组互不重复的网格物体")
    n = sum(len(o.data.vertices) for o in objects)
    if not 3 <= n <= _MAX_POINTS:
        raise ValueError("预览物体的总点数须为 3 至 30000")
    basis = _array(basis, (n, 3), 5e6, "中性坐标")
    deltas = _array(deltas, (52, n, 3), 500, "姿态差量")
    old = deltas if previous is None else _array(previous, deltas.shape, 5000, "上次烘焙")
    if reference is not None and os.path.abspath(path) == os.path.abspath(reference):
        raise ValueError("不能覆盖预览参考")
    tri, uv, tex, scale, center, textures, warning, matched = surface(objects, basis, deltas, reference)
    b = np.ascontiguousarray(basis - center, dtype="<f4")
    _finite(b, 5000, "预览坐标")
    height, columns = tex.shape[:2]
    header = _HEADER.pack(n, len(tri), columns - 1, height, 0, scale)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix='.part') as file:
            tmp = Path(file.name)
            file.write(header)
            for chunk in (tri, uv, tex, b, deltas, deltas, b, old):
                chunk.tofile(file)
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return dict(source="reference" if matched else "materials", vertices=n,
                triangles=len(tri), scale=scale, center=center.tolist(),
                textures=textures, warning=warning)
