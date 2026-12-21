"""Refresh the two native asset icon sizes from the *saved* full pose."""
from pathlib import Path
import ctypes
import shutil
import tempfile

import numpy as np

from . import bake, inputs, launch, poses, preview_mesh


def _draw(xyz, triangles, uv, tex, side=512):
    pt = np.ascontiguousarray(xyz, dtype='<f4')
    tri = np.ascontiguousarray(triangles, dtype='<i4')
    corners = np.ascontiguousarray(uv, dtype='<f4')
    atlas = np.ascontiguousarray(tex, dtype=np.uint8)
    if (pt.shape != (len(pt), 3) or tri.shape != (len(tri), 3) or corners.shape != (len(tri), 3, 2)
            or atlas.ndim != 3 or atlas.shape[2] != 4 or not 2 <= atlas.shape[1] <= 4097
            or not 1 <= atlas.shape[0] <= 4096 or not np.isfinite(pt).all()):
        raise ValueError("预览图数据不完整")
    pix = np.full((side, side, 3), [181, 198, 209], dtype=np.uint8)
    z = np.full((side, side), -1.e6, dtype='<f4')
    mask = np.full((side, side), -1, dtype='<i4')
    # This DLL is built from the add-on's renderer. Never load native code
    # from a scene, a session, or a user-supplied reference directory.
    with tempfile.TemporaryDirectory(prefix='HoFaceIcon-') as folder:
        dll = Path(folder) / 'toon.dll'
        shutil.copyfile(launch.RUNTIME / 'toon.dll', dll)
        lib = ctypes.CDLL(str(dll), winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
        try:
            paint = lib.paint_hoface_v1
            paint.argtypes = [ctypes.c_int]*6 + [ctypes.c_void_p]*7 + [ctypes.c_int]
            paint.restype = None
            paint(side, side, len(pt), len(tri), atlas.shape[1]-1, atlas.shape[0],
                  *(a.ctypes.data for a in (pt, tri, corners, atlas, pix, z, mask)), 1)
        finally:
            import _ctypes
            _ctypes.FreeLibrary(lib._handle)
    if np.count_nonzero(mask >= 0) < 128:
        raise ValueError("预览超出画面")
    return pix


def _pixels(pix, size):
    k = len(pix) // size
    reduced = pix.reshape(size, k, size, k, 3).sum(axis=(1, 3), dtype=np.uint32)
    rgba = np.full((size, size, 4), 255, np.uint8)
    rgba[:, :, :3] = ((reduced + k*k//2) // (k*k))[::-1]
    return rgba.view('<i4').ravel().tolist()


def refresh(context, idx):
    scene = context.scene
    book = poses.book_for(scene)
    h = book.rig
    entries = poses.actions(book)
    act = entries[idx]
    objects = bake.targets(scene)
    bake.validate_objects(scene, h, objects)
    if sum(len(o.data.vertices) for o in objects) > 30000:
        raise ValueError("缩略图要求不超过 30000 个预览顶点")
    # A thumbnail is the standalone pose, including dependency-only rows.
    # A missing jaw or a removed mouthClose output must not block BP-chew.
    poses.guard_sample(h)
    plan = bake.Plan(book, objects, (idx,), (0., False), [], [], "")
    samples = bake.Samples(scene, plan)
    base = samples.neutral()
    points = samples.to_face(samples.geometry[idx], True)
    ref = inputs.atlas_for(launch.reference(context), h)
    # The atlas path uses its calibrated framing. For an unknown rig frame
    # the full head; never crop it around a guessed character-specific point.
    zero = np.zeros_like(base)
    tri, uv, tex, scale, center, _, _, match = preview_mesh.surface(
        objects, base, {24: zero, 29: zero}, ref)
    if match and idx in poses.ALL:
        crop, aim = ((2.17, (0., .458, -.25)) if 19 <= idx < 28 else
                     (1.95, (0., .762, -.152)) if idx < 19 else (.93, (0., -.05, -.027)))
        origin, width = np.asarray(center) + scale*np.asarray(aim), crop*scale
    else:
        # Include large custom transforms without reducing ordinary facial
        # motion to a tiny icon or cropping the entire translated mesh.
        origin = (np.min(points, axis=0) + np.max(points, axis=0)) * .5
        width = max(float(np.ptp(arr, axis=0)[:2].max()) * 1.13 for arr in (base, points))
        width = max(width, .01)
    face = (points-origin) * (512/width, -512/width, 1.) + (255.5, 255.5, 0.)
    pixels = _draw(face, tri, uv, tex)
    icon = act.preview_ensure()
    old = {}
    for attr in ('image', 'icon'):
        if getattr(icon, 'is_'+attr+'_custom'):
            old[attr] = (tuple(getattr(icon, attr+'_size')), list(getattr(icon, attr+'_pixels')[:]))
    try:
        for attr, size in (('image', 256), ('icon', 32)):
            raw = _pixels(pixels, size)
            setattr(icon, attr+'_size', (size, size))
            setattr(icon, attr+'_pixels', raw)
            if list(getattr(icon, attr+'_pixels')[:]) != raw:
                raise ValueError("缩略图回读不一致")
    except Exception:
        for attr in ('image', 'icon'):
            if attr in old:
                setattr(icon, attr+'_size', old[attr][0])
                setattr(icon, attr+'_pixels', old[attr][1])
            else:
                setattr(icon, 'is_'+attr+'_custom', False)
        raise
    act['ho_preview_dirty'] = False
    act.update_tag()
