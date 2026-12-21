"""Observe native asset selection without replacing Blender's pose operators."""
import bpy
from bpy.app.handlers import persistent

from . import poses

_last = {}
_pending = None
_op = None
_scope = None


def _local_action(context):
    asset = getattr(context, 'asset', None)
    a = getattr(asset, 'local_id', None)
    return a.as_pointer() if isinstance(a, bpy.types.Action) and not a.library else None


def select_local(scene, pointer):
    """List focus follows an exact local ID. Never apply, write, change rigs or look up a name."""
    book = poses.book_for(scene)
    matches = [(i, a) for i, a in poses.actions(book).items() if a.as_pointer() == pointer]
    if len(matches) != 1:
        return False
    i, action = matches[0]
    if book.token() != i:
        book.select(i)
    # A browser highlight is not necessarily an applied pose. Recognise a
    # native application only if the actual complete pose agrees.
    if book.current != i:
        layout = poses.Layout(book.rig)
        if abs(layout.snapshot(book.rig) - layout.sample(action)).max(initial=0.) < 1.e-6:
            book.current = i
    return True


@persistent
def _capture(scene, depsgraph):
    global _pending
    if not getattr(scene, 'ho_face_rig', None) or not scene.ho_face_follow_asset:
        return
    context = bpy.context
    try:
        if context.scene == scene and context.area and context.area.type in {'VIEW_3D', 'FILE_BROWSER'}:
            action = _local_action(context)
            if action and depsgraph.id_type_updated('OBJECT'):
                _pending = (scene.as_pointer(), scene.ho_face_rig.as_pointer(), action)
    except (AttributeError, RuntimeError, ReferenceError):
        pass


def _areas(window):
    for area in window.screen.areas:
        if area.type == 'VIEW_3D':
            kind = 'ASSET_SHELF'
        elif area.type == 'FILE_BROWSER' and area.ui_type == 'ASSETS':
            kind = 'WINDOW'
        else:
            continue
        for region in area.regions:
            if region.type == kind and region.width > 1 and region.height > 1:
                yield area, region


def _scan():
    global _pending, _last, _op, _scope
    context = bpy.context
    scene = context.scene
    window = context.window
    if not window or not scene or not scene.ho_face_rig or not scene.ho_face_follow_asset:
        _last, _pending, _scope = {}, None, None
        return
    scope = (scene.as_pointer(), scene.ho_face_rig.as_pointer())
    if not poses.find_book(scene):
        _last, _pending, _scope = {}, None, None
        return
    ops = context.window_manager.operators
    op = ops[-1] if ops else None
    fresh = (op and op.as_pointer() != _op
             and op.bl_idname in {'POSELIB_OT_apply_pose_asset', 'POSELIB_OT_blend_pose_asset'})
    _op = op.as_pointer() if op else None
    seen, candidates = {}, set()
    if _pending and _pending[:2] == scope:
        candidates.add(_pending[2])
    _pending = None
    for area, region in _areas(window):
        key = region.as_pointer()
        with context.temp_override(window=window, area=area, region=region):
            pointer = _local_action(context)
        seen[key] = pointer
        if pointer and (_scope == scope and pointer != _last.get(key) or fresh and area.type == 'VIEW_3D'):
            candidates.add(pointer)
    _scope, _last = scope, seen
    if len(candidates) == 1 and select_local(scene, candidates.pop()):
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _poll():
    try:
        _scan()
    except (RuntimeError, ReferenceError, TypeError, ValueError, AttributeError):
        # File loads, closed areas and assets outside the whitelist are inert.
        pass
    return .20 if getattr(bpy.context.scene, 'ho_face_rig', None) else .65


def register():
    if not bpy.app.background and not bpy.app.timers.is_registered(_poll):
        bpy.app.handlers.depsgraph_update_post.append(_capture)
        bpy.app.timers.register(_poll, first_interval=.5, persistent=True)


def unregister():
    global _pending, _scope, _op
    if bpy.app.timers.is_registered(_poll):
        bpy.app.timers.unregister(_poll)
    if _capture in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_capture)
    _last.clear()
    _pending = _scope = _op = None
