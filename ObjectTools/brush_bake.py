"""Orthographic relief and UV-based vector displacement for sculpt stamps."""

import numpy as np


# Screen right, screen up and camera position, in signed world axes.
_CAMERAS = {
    "Z": (1, 2, 3), "-Z": (1, -2, -3),
    "X": (2, 3, 1), "-X": (-2, 3, -1),
    "Y": (-1, 3, 2), "-Y": (1, 3, -2),
}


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


def bake_height(geometries, axis, size):
    """Frame all selected surfaces inside the circular footprint of one brush."""
    basis = np.asarray(_CAMERAS[axis])
    vertices, triangles = [], []
    offset = 0
    for xyz, faces in geometries:
        camera = xyz[:, np.abs(basis) - 1].astype(np.float64, copy=False)
        camera *= np.sign(basis)
        vertices.append(camera)
        triangles.append(faces + offset if offset else faces)
        offset += len(xyz)
    if not triangles:
        raise ValueError("所选物体没有可烘焙的面")
    xyz = vertices[0] if len(vertices) == 1 else np.concatenate(vertices)
    faces = triangles[0] if len(triangles) == 1 else np.concatenate(triangles)
    del vertices, triangles
    if not np.isfinite(xyz).all():
        raise ValueError("所选物体含有无效坐标")
    xy = xyz[:, :2]
    xy -= (xy.min(axis=0) + xy.max(axis=0)) * 0.5
    radius = np.hypot(xy[:, 0], xy[:, 1]).max()
    if radius <= 0:
        raise ValueError("投影尺寸无效，请检查模型或切换拍摄方向")
    xy *= 0.48 / radius
    xy += 0.5
    # Measure from the back of the geometry. Using the lowest *visible* sample
    # as zero would erase the whole lower tier of a stepped relief.
    depth = xyz[:, 2:]
    depth -= depth.min()
    pixels = _rasterize(xy, faces, depth, size)
    high = pixels.max()
    if not np.isfinite(high):
        raise ValueError("当前方向未拍到可见的面，请切换拍摄方向")
    if high > radius * 1e-7:
        pixels /= high
        np.maximum(pixels, 0.0, out=pixels)
    else:
        # A face-on plane is a silhouette stamp.
        pixels[:] = np.isfinite(pixels)
    return pixels


def bake_vdm(xyz, faces, uv, size):
    """Recover a sculpt plane's rest frame from its undisturbed UV corners."""
    if not np.isfinite(uv).all() or uv.min() < -1e-5 or uv.max() > 1.00001:
        raise ValueError("VDM 需要 0 到 1 范围内的完整平面 UV")
    corners = []
    for target in ((0, 0), (1, 0), (0, 1), (1, 1)):
        match = np.flatnonzero(np.max(np.abs(uv - target), axis=1) < 1e-5)
        if len(match) != 1:
            raise ValueError("VDM 需要保留四角的方形 UV 雕刻平面，普通模型请选高度投影")
        corners.append(xyz[match[0]])
    origin, right, up, opposite = corners
    u, v = right - origin, up - origin
    width, height = np.linalg.norm(u), np.linalg.norm(v)
    if (not np.isfinite(xyz).all() or min(width, height) <= 0
            or abs(width - height) > 0.01 * width
            or abs(u @ v) > 0.01 * width * height
            or np.linalg.norm(origin + u + v - opposite) > 0.01 * width):
        raise ValueError("VDM 需要四角未变形的正方形雕刻平面")
    # Blender's Area Plane mapping spans [-1, 1] in brush-radius units.
    basis = np.stack((u / width, v / height, np.cross(u, v) / (width * height)))
    delta = (xyz - origin) @ basis.T
    delta[:, :2] -= uv * (width, height)
    delta *= 2.0 / width
    # Evaluated multires coordinates and UVs can differ by a few float ULPs.
    delta[np.abs(delta) < 1e-6] = 0
    if not delta.any():
        raise ValueError("平面还没有雕刻位移，请先雕刻或改用高度投影")
    pixels = _rasterize(uv, faces, delta, size)
    if not np.isfinite(pixels).all():
        raise ValueError("VDM 平面 UV 存在空洞，请使用完整的方形 UV")
    return pixels
