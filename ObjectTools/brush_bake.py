"""Orthographic relief and vector displacement baking for sculpt stamps."""

from dataclasses import dataclass
import math

import numpy as np


# Screen right, screen up and camera position, in signed world axes.
_CAMERAS = {
    "Z": (1, 2, 3), "-Z": (1, -2, -3),
    "X": (2, 3, 1), "-X": (-2, 3, -1),
    "Y": (-1, 3, 2), "-Y": (1, 3, -2),
}


@dataclass(frozen=True)
class BakeFrame:
    """World-space orthographic bake plane and height bounding box."""

    origin: np.ndarray      # (3,) center of the zero-height bake plane
    right: np.ndarray       # (3,) unit +U vector (texture X)
    up: np.ndarray          # (3,) unit +V vector (texture Y)
    normal: np.ndarray      # (3,) unit +Height vector (right x up)
    half_size: float        # half width/height of the square bake plane
    box_height: float       # height from zero plane (0) to box ceiling (1)


@dataclass(frozen=True)
class VdmRestPlane:
    """Undisturbed square rest plane recovered from a sculpted mesh's UV."""

    origin: np.ndarray      # (3,) UV (0, 0) corner in world space
    u_vec: np.ndarray       # (3,) vector from (0, 0) to (1, 0)
    v_vec: np.ndarray       # (3,) vector from (0, 0) to (0, 1)
    width: float
    height: float


def _unit(vector):
    arr = np.asarray(vector, dtype=np.float64)
    length = float(np.linalg.norm(arr))
    if not np.isfinite(length) or length <= 1e-12:
        raise ValueError("无效的投影方向向量")
    return arr / length


def axis_basis(axis):
    """Return orthonormal ``(right, up, normal)`` vectors for a named world axis."""
    basis = _CAMERAS[axis]
    vectors = []
    for code in basis:
        vec = np.zeros(3, dtype=np.float64)
        vec[abs(code) - 1] = 1.0 if code > 0 else -1.0
        vectors.append(vec)
    return vectors[0], vectors[1], vectors[2]


def rotate_basis(right, up, normal, angle_rad):
    """Rotate ``(right, up)`` in-plane around ``normal`` by ``angle_rad``."""
    right = _unit(right)
    normal = _unit(normal)
    up = _unit(np.cross(normal, right))
    if abs(angle_rad) <= 1e-12:
        return right, up, normal
    cos_a = math.cos(angle_rad)
    sin_a = math.sin(angle_rad)
    new_right = _unit(right * cos_a + up * sin_a)
    new_up = _unit(np.cross(normal, new_right))
    return new_right, new_up, normal


def geometry_bounds(geometries):
    """Return world-space AABB ``(min_xyz, max_xyz)`` across evaluated meshes."""
    mins, maxs = [], []
    for item in geometries:
        xyz = np.asarray(item[0], dtype=np.float64)
        if len(xyz) == 0:
            continue
        if not np.isfinite(xyz).all():
            raise ValueError("所选物体含有无效坐标")
        mins.append(xyz.min(axis=0))
        maxs.append(xyz.max(axis=0))
    if not mins:
        raise ValueError("所选物体没有可烘焙的面")
    return np.min(mins, axis=0), np.max(maxs, axis=0)


def project_bounds(geometries, right, up, normal):
    """Project all vertices onto ``(right, up, normal)`` and return range metrics."""
    right = _unit(right)
    up = _unit(up)
    normal = _unit(normal)
    basis = np.stack((right, up, normal), axis=0)
    projected = []
    for item in geometries:
        xyz = np.asarray(item[0], dtype=np.float64)
        if len(xyz) == 0:
            continue
        if not np.isfinite(xyz).all():
            raise ValueError("所选物体含有无效坐标")
        projected.append(xyz @ basis.T)
    if not projected:
        raise ValueError("所选物体没有可烘焙的面")
    pts = projected[0] if len(projected) == 1 else np.concatenate(projected)
    u_min, v_min, n_min = pts.min(axis=0)
    u_max, v_max, n_max = pts.max(axis=0)
    u_center = 0.5 * (u_min + u_max)
    v_center = 0.5 * (v_min + v_max)
    radial = float(np.hypot(pts[:, 0] - u_center, pts[:, 1] - v_center).max())
    square_half = float(max(u_max - u_min, v_max - v_min) * 0.5)
    return {
        "u_min": float(u_min),
        "u_max": float(u_max),
        "v_min": float(v_min),
        "v_max": float(v_max),
        "n_min": float(n_min),
        "n_max": float(n_max),
        "u_center": float(u_center),
        "v_center": float(v_center),
        "radial": radial,
        "square_half": square_half,
    }


def detect_vdm_rest_plane(xyz, uv):
    """Recover a sculpt plane's undisturbed square rest frame, or raise ValueError."""
    xyz = np.asarray(xyz, dtype=np.float64)
    uv = np.asarray(uv, dtype=np.float64)
    if len(xyz) == 0 or not np.isfinite(uv).all() or uv.min() < -1e-5 or uv.max() > 1.00001:
        raise ValueError("VDM 需要 0 到 1 范围内的完整平面 UV")
    corners = []
    for target in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)):
        match = np.flatnonzero(np.max(np.abs(uv - target), axis=1) < 1e-5)
        if len(match) != 1:
            raise ValueError("VDM 需要保留四角的方形 UV 雕刻平面，普通模型请选高度投影")
        corners.append(xyz[match[0]])
    origin, right_corner, up_corner, opposite = corners
    u_vec = right_corner - origin
    v_vec = up_corner - origin
    width = float(np.linalg.norm(u_vec))
    height = float(np.linalg.norm(v_vec))
    if (
        not np.isfinite(xyz).all()
        or min(width, height) <= 0.0
        or abs(width - height) > 0.01 * width
        or abs(float(u_vec @ v_vec)) > 0.01 * width * height
        or float(np.linalg.norm(origin + u_vec + v_vec - opposite)) > 0.01 * width
    ):
        raise ValueError("VDM 需要四角未变形的正方形雕刻平面")
    return VdmRestPlane(
        origin=origin,
        u_vec=u_vec,
        v_vec=v_vec,
        width=width,
        height=height,
    )


def auto_bake_frame(
    geometries,
    right,
    up,
    normal,
    *,
    circular_fit=True,
    margin=0.96,
    rest_plane=None,
    roll=0.0,
):
    """Build a ready-to-bake ``BakeFrame`` neatly framing the selected geometry."""
    if rest_plane is not None:
        base_right = _unit(rest_plane.u_vec)
        base_normal = _unit(np.cross(rest_plane.u_vec, rest_plane.v_vec))
        base_up = _unit(np.cross(base_normal, base_right))
        right, up, normal = rotate_basis(base_right, base_up, base_normal, roll)
        metrics = project_bounds(geometries, right, up, normal)
        center = rest_plane.origin + 0.5 * rest_plane.u_vec + 0.5 * rest_plane.v_vec
        base_n = float(center @ normal)
        half_size = 0.5 * rest_plane.width
        height_span = max(metrics["n_max"] - base_n, 0.0)
        box_height = height_span if height_span > half_size * 1e-5 else max(half_size * 0.25, 1e-3)
        return BakeFrame(
            origin=center,
            right=right,
            up=up,
            normal=normal,
            half_size=max(half_size, 1e-5),
            box_height=float(box_height),
        )

    right, up, normal = rotate_basis(right, up, normal, roll)
    metrics = project_bounds(geometries, right, up, normal)
    radius = metrics["radial"] if circular_fit else metrics["square_half"]
    if radius <= 0.0:
        raise ValueError("投影尺寸无效，请检查模型或切换拍摄方向")
    half_size = radius / max(margin, 0.1)
    origin = (
        right * metrics["u_center"]
        + up * metrics["v_center"]
        + normal * metrics["n_min"]
    )
    height_span = max(metrics["n_max"] - metrics["n_min"], 0.0)
    box_height = height_span if height_span > half_size * 1e-5 else max(half_size * 0.25, 1e-3)
    return BakeFrame(
        origin=origin,
        right=right,
        up=up,
        normal=normal,
        half_size=float(half_size),
        box_height=float(box_height),
    )


def _runs(first, end):
    """Batch (index, sample) for each half-open interval [first[i], end[i])."""
    counts = end - first
    stops = np.cumsum(counts, dtype=np.int64)
    start = 0
    while start < len(first):
        # A triangle may cover the entire image. Bound scratch space even at 4K.
        offset = stops[start] - counts[start]
        stop = np.searchsorted(stops, offset + 262144, side="right")
        indices = np.repeat(np.arange(start, stop, dtype=np.int32), counts[start:stop])
        if len(indices):
            samples = np.arange(len(indices), dtype=np.int32)
            samples += end[indices] - (stops[indices] - offset)
            yield indices, samples
        start = stop


def _intersect(a, b, y):
    t = (y - a[:, 1]) / (b[:, 1] - a[:, 1])
    return a + (b - a) * t[:, None]


def _rasterize(uv, triangles, values, size):
    """Scan-convert at texel centers, interpolating depth or signed XYZ."""
    depth = values.shape[1] == 1
    result = np.full((size, size, values.shape[1]), -np.inf if depth else np.nan, np.float32)
    points = np.column_stack((uv * size - 0.5, values)).astype(np.float64, copy=False)

    def first_pixel(x):
        return np.ceil(x).clip(0, size).astype(np.int32)

    # Evaluate shared edges in the same direction to avoid cracks between faces.
    for start in range(0, len(triangles), 65536):
        faces = triangles[start:start + 65536]
        order = np.argsort(points[faces, 1], axis=1)
        a, b, c = np.take_along_axis(faces, order, axis=1).T
        for face, y in _runs(first_pixel(points[a, 1]), first_pixel(points[c, 1])):
            bottom, mid, top = points[a[face]], points[b[face]], points[c[face]]
            lower = (y < mid[:, 1])[:, None]
            p = _intersect(bottom, top, y)
            q = _intersect(np.where(lower, bottom, mid), np.where(lower, mid, top), y)
            left = first_pixel(np.minimum(p[:, 0], q[:, 0]))
            right = first_pixel(np.maximum(p[:, 0], q[:, 0]))
            for row, x in _runs(left, right):
                t = (x - p[row, 0]) / (q[row, 0] - p[row, 0])
                if depth:
                    z = p[row, 2] + t * (q[row, 2] - p[row, 2])
                    np.maximum.at(result[:, :, 0], (y[row], x), z)
                else:
                    result[y[row], x] = p[row, 2:] + t[:, None] * (q[row, 2:] - p[row, 2:])
    return result


def _merge_geometries(geometries):
    vertices, triangles = [], []
    offset = 0
    for item in geometries:
        xyz = np.asarray(item[0], dtype=np.float64)
        faces = np.asarray(item[1], dtype=np.int32)
        if len(faces) == 0:
            continue
        vertices.append(xyz)
        triangles.append(faces + offset if offset else faces)
        offset += len(xyz)
    if not triangles:
        raise ValueError("所选物体没有可烘焙的面")
    xyz = vertices[0] if len(vertices) == 1 else np.concatenate(vertices)
    faces = triangles[0] if len(triangles) == 1 else np.concatenate(triangles)
    if not np.isfinite(xyz).all():
        raise ValueError("所选物体含有无效坐标")
    return xyz, faces


def bake_height_frame(
    geometries,
    frame,
    size,
    *,
    clip_below=True,
    auto_height=True,
):
    """Project selected surfaces into ``frame`` as a normalized float height stamp."""
    if frame.half_size <= 0.0:
        raise ValueError("烘焙范围大小必须大于 0")
    xyz, faces = _merge_geometries(geometries)
    basis = np.stack((_unit(frame.right), _unit(frame.up), _unit(frame.normal)), axis=0)
    local = (xyz - np.asarray(frame.origin, dtype=np.float64)) @ basis.T
    uv = local[:, :2] / (2.0 * frame.half_size) + 0.5
    depth = local[:, 2:3]

    pixels = _rasterize(uv, faces, depth, size)
    hit = np.isfinite(pixels)
    if not hit.any():
        raise ValueError("当前烘焙框内未拍到可见的面，请调整位置、范围或切换拍摄方向")

    max_hit = float(pixels[hit].max())
    min_hit = float(pixels[hit].min())
    eps = frame.half_size * 1e-7

    if auto_height:
        scale = max_hit if max_hit > eps else 0.0
    else:
        scale = float(frame.box_height) if frame.box_height > eps else 0.0

    if clip_below:
        if max_hit <= eps:
            if abs(max_hit - min_hit) <= eps and abs(max_hit) <= eps:
                # A face-on flat surface sitting right on the bake plane acts as a silhouette stamp.
                out = np.zeros_like(pixels)
                out[hit] = 1.0
                return out
            raise ValueError("基准平面高于当前可见模型，请降低基准面高度或关闭底面裁切")
        if scale <= eps:
            scale = max_hit
        out = np.where(hit, pixels / scale, 0.0).astype(np.float32, copy=False)
        np.clip(out, 0.0, 1.0, out=out)
        return out

    # Signed height mode: preserve negative values below the zero plane.
    if scale <= eps:
        scale = max(abs(max_hit), abs(min_hit))
    if scale <= eps:
        out = np.zeros_like(pixels)
        out[hit] = 1.0
        return out
    out = np.where(hit, pixels / scale, 0.0).astype(np.float32, copy=False)
    np.minimum(out, 1.0, out=out)
    return out


def bake_vdm_height_frame(
    geometries,
    frame,
    size,
    *,
    clip_below=True,
    clamp_top=False,
):
    """Bake freeform geometry into a proportional normal-only VDM ``(0, 0, dz)``."""
    if frame.half_size <= 0.0:
        raise ValueError("烘焙范围大小必须大于 0")
    xyz, faces = _merge_geometries(geometries)
    basis = np.stack((_unit(frame.right), _unit(frame.up), _unit(frame.normal)), axis=0)
    local = (xyz - np.asarray(frame.origin, dtype=np.float64)) @ basis.T
    uv = local[:, :2] / (2.0 * frame.half_size) + 0.5
    depth = local[:, 2:3]

    pixels = _rasterize(uv, faces, depth, size)
    z_plane = pixels[:, :, 0]
    hit = np.isfinite(z_plane)
    if not hit.any():
        raise ValueError("当前烘焙框内未拍到可见的面，请调整位置、范围或切换拍摄方向")

    dz = np.where(hit, z_plane / frame.half_size, 0.0).astype(np.float32, copy=False)
    if clip_below:
        if float(z_plane[hit].max()) <= frame.half_size * 1e-7:
            raise ValueError("基准平面高于当前可见模型，请降低基准面高度或关闭底面裁切")
        np.maximum(dz, 0.0, out=dz)
    if clamp_top and frame.box_height > frame.half_size * 1e-7:
        np.minimum(dz, float(frame.box_height / frame.half_size), out=dz)
    dz[np.abs(dz) < 1e-6] = 0.0

    result = np.zeros((size, size, 3), dtype=np.float32)
    result[:, :, 2] = dz
    return result


def bake_vdm_frame(
    xyz,
    faces,
    uv,
    frame,
    size,
    *,
    rest_plane=None,
    clip_below=False,
    clamp_top=False,
):
    """Bake 3-axis VDM displacement from a UV sculpt plane framed by ``frame``."""
    if frame.half_size <= 0.0:
        raise ValueError("烘焙范围大小必须大于 0")
    xyz = np.asarray(xyz, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int32)
    uv = np.asarray(uv, dtype=np.float64)
    if rest_plane is None:
        rest_plane = detect_vdm_rest_plane(xyz, uv)

    right = _unit(frame.right)
    up = _unit(frame.up)
    normal = _unit(frame.normal)
    origin = np.asarray(frame.origin, dtype=np.float64)
    basis = np.stack((right, up, normal), axis=0)

    rest_pos = (
        rest_plane.origin
        + uv[:, 0:1] * rest_plane.u_vec
        + uv[:, 1:2] * rest_plane.v_vec
    )
    rel_rest = (rest_pos - origin) @ basis.T
    box_uv = rel_rest[:, :2] / (2.0 * frame.half_size) + 0.5

    # Horizontal displacement preserves overhangs relative to each vertex's rest
    # point; vertical displacement is measured against the user's zero plane.
    disp_xy = ((xyz - rest_pos) @ basis[:2].T) / frame.half_size
    disp_z = ((xyz - origin) @ normal)[:, None] / frame.half_size
    delta = np.concatenate((disp_xy, disp_z), axis=1)
    delta[np.abs(delta) < 1e-6] = 0.0

    if not np.any(delta):
        raise ValueError("平面还没有雕刻位移，请先雕刻或改用高度投影")

    pixels = _rasterize(box_uv, faces, delta, size)
    hit = np.isfinite(pixels).all(axis=2)
    if not hit.any():
        raise ValueError("当前烘焙框内未覆盖雕刻平面，请调整偏移或范围")

    pixels = np.where(hit[:, :, None], pixels, 0.0).astype(np.float32, copy=False)
    if clip_below:
        below = pixels[:, :, 2] <= 0.0
        pixels[below] = 0.0
    if clamp_top and frame.box_height > frame.half_size * 1e-7:
        max_dz = float(frame.box_height / frame.half_size)
        np.minimum(pixels[:, :, 2], max_dz, out=pixels[:, :, 2])
    if not np.any(pixels):
        raise ValueError("基准平面高于当前雕刻位移，请降低基准面高度或关闭底面裁切")
    return pixels


def bake_height(geometries, axis, size):
    """Frame all selected surfaces inside the circular footprint of one brush."""
    geoms = [(np.asarray(xyz, dtype=np.float64), np.asarray(faces, dtype=np.int32))
             for xyz, faces in geometries]
    right, up, normal = axis_basis(axis)
    frame = auto_bake_frame(geoms, right, up, normal, circular_fit=True, margin=0.96)
    return bake_height_frame(geoms, frame, size, clip_below=True, auto_height=True)


def bake_vdm(xyz, faces, uv, size):
    """Recover a sculpt plane's rest frame from its undisturbed UV corners."""
    rest_plane = detect_vdm_rest_plane(xyz, uv)
    right = _unit(rest_plane.u_vec)
    normal = _unit(np.cross(rest_plane.u_vec, rest_plane.v_vec))
    up = _unit(np.cross(normal, right))
    frame = auto_bake_frame(
        [(xyz, faces)],
        right,
        up,
        normal,
        circular_fit=False,
        rest_plane=rest_plane,
    )
    pixels = bake_vdm_frame(
        xyz,
        faces,
        uv,
        frame,
        size,
        rest_plane=rest_plane,
        clip_below=False,
        clamp_top=False,
    )
    # Preserve strict full-plane UV hole check for legacy direct calls.
    rest_uv = np.asarray(uv, dtype=np.float64)
    check = _rasterize(rest_uv, np.asarray(faces, dtype=np.int32), np.ones((len(rest_uv), 1)), min(size, 64))
    if not np.isfinite(check).all():
        raise ValueError("VDM 平面 UV 存在空洞，请使用完整的方形 UV")
    return pixels
