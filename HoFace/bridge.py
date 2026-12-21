"""One local viewer session. It can only request applying one whitelisted pose.

Never execute a path or script from the blend or the session. Edits, writes,
overwrites, and baking stay in Blender. Pending view edits have no bake effect.
"""
import json
import os
from pathlib import Path
import secrets
import tempfile
import time

import bpy
from bpy.app.handlers import persistent
import numpy as np

from . import bake, inputs, launch, poses, preview_mesh


_session = None
_notice = ""


def redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _atomic(folder, name, data):
    part = folder / (secrets.token_hex(12) + ".part")
    try:
        with part.open("xb") as out:
            out.write(data)
        os.replace(part, folder / name)
    finally:
        part.unlink(missing_ok=True)


def _request(folder, last):
    path = folder / 'request.json'
    if not path.is_file():
        return None
    if path.is_symlink() or path.stat().st_size > 160:
        raise ValueError("无效联调请求")
    with path.open("rb") as f:
        obj = json.loads(f.read(161))
    if (not isinstance(obj, dict) or set(obj) != {'id', 'key'}
            or type(obj['id']) is not int or type(obj['key']) is not int
            or not 0 < obj['id'] < (1 << 63) or not -1 <= obj['key'] <= 51):
        raise ValueError("仅接受当前会话中的姿态编号")
    return (obj['id'], obj['key']) if obj['id'] > last else None


def changed(x, y):
    return x is None or y is None or x.shape != y.shape or not np.allclose(x, y, atol=5.e-8, rtol=0)


def _revision(book):
    return (tuple((i, a.as_pointer(), a.get("ho_link_revision", "")) for i, a in poses.actions(book).items()),
            frozenset(bake.available(book)))


def _identity(scene, book):
    return (scene.as_pointer(), book.uid, book.rig.as_pointer(), bake.rule(book),
            tuple((o.as_pointer(), o.data.as_pointer(), len(o.data.vertices)) if o else None
                  for o in bake.targets(scene)))


class Session:
    def __init__(self, context, root, reference=None):
        self.root = Path(root)
        self.proc = self.tmp = None
        self.seq = self.baked_seq = self.done = 0
        self.dirty = False
        self.last = self.last_key = None
        self.last_sent = 0.
        self.flags = set()
        self.reload = False
        self.status = ''
        scene = context.scene
        plan = bake.prepare(scene, bake.available(poses.book_for(scene)))
        poses.guard_edit(plan.book.rig)
        if sum(len(o.data.vertices) for o in plan.objects) > 30000:
            raise ValueError("请只勾选面部网格，预览上限为 30000 个顶点")
        book = plan.book
        self.uid = book.uid
        self.token = _identity(scene, book)
        self.object_names = tuple(o.name for o in plan.objects)
        self.revision = _revision(book)
        self.editable = sorted(set(poses.actions(book)).intersection(poses.ALL))
        self.samples = bake.Samples(scene, plan)
        previous = self.samples.previous()
        atlas = inputs.prepare(self.root, scene, book, previous, reference)
        self.mesh = preview_mesh.write_mesh(self.root/'P.bin', plan.objects, self.samples.neutral(),
                                           self.samples.bank(), previous, atlas)
        self.key = book.current
        self.observe(book, force=True)
        self.flush(force=True)

    def flush(self, force=False):
        now = time.monotonic()
        if force or now - self.last_sent > .8:
            data = dict(actor='P', key=self.key if self.key in poses.ALL else -1, seq=self.seq, bakedSeq=self.baked_seq, done=self.done,
                        dirty=self.dirty, status=self.status, tick=time.time(), rig=self.uid,
                        outputs=sorted(self.samples.indices.intersection(poses.ALL)), editable=self.editable)
            _atomic(self.root, "state.json", json.dumps(data, ensure_ascii=False).encode("utf8"))
            self.last_sent = now

    def publish(self, data, baked=False):
        if data is not None:
            _atomic(self.root, "baked.bin" if baked else "bank.bin",
                    np.ascontiguousarray(data, dtype='<f4').tobytes())
            if baked:
                self.baked_seq += 1
            else:
                self.seq += 1

    def observe(self, book, force=False):
        h = book.rig
        live = self.samples.layout.snapshot(h)
        if not force and self.last_key == book.current and not changed(live, self.last):
            return False
        key = book.current
        stored = self.samples.poses.get(key)
        if stored is None:
            action = poses.actions(book).get(key)
            if not action:
                raise ValueError("选中的姿态已经不在当前清单")
            stored = self.samples.layout.sample(action)
        dirty = changed(live, stored)
        scratch = self.samples.draft(key, live) if dirty and key in self.samples.indices and key in poses.ALL else None
        data = self.samples.bank(scratch)
        self.publish(data)
        self.dirty = dirty
        self.last, self.last_key, self.key = live, key, key
        if key >= 0 and (key not in poses.ALL or key not in self.samples.indices):
            self.status = poses.title(key, book) + " · 仅在 Blender 中预览"
        elif dirty and key < 0:
            self.status = "当前为未登记骨姿，请在 HoFace 选择目标并写回"
        elif dirty:
            self.status = poses.title(key, book) + " · 仅试调，烘焙仍读保存稿"
        else:
            self.status = poses.title(key, book) + " · 已同步"
        return True

    def tick(self, context):
        scene = context.scene
        book = poses.book_for(scene)
        if book.uid != self.uid:
            raise ValueError("正在使用另一套姿态清单")
        if self.reload:
            plan = bake.prepare(scene, bake.available(poses.book_for(scene)))
            ident = _identity(scene, book)
            # Undo may remap ID pointers. Do not inherit a different scope.
            if (ident[3] != self.token[3] or tuple(q[2] for q in ident[4]) != tuple(q[2] for q in self.token[4])
                    or tuple(o.name for o in plan.objects) != self.object_names):
                raise ValueError("撤销后网格或烘焙规则已更换")
            self.samples = bake.Samples(scene, plan)
            self.revision = _revision(book)
            self.editable = sorted(set(poses.actions(book)).intersection(poses.ALL))
            self.token = ident
            self.flags.add('baked')
            self.last = None
            self.reload = False
        if _identity(scene, book) != self.token:
            raise ValueError("表情骨架、烘焙目标或规则已更换")
        h = book.rig
        if (context.mode not in {'OBJECT', 'POSE'} or
                (context.screen and context.screen.is_animation_playing)):
            self.status = "请回到物体或姿态模式并暂停时间轴"
            self.last = None
            self.flush()
            return
        poses.guard_edit(h)
        if (self.samples.layout.names != tuple(p.name for p in h.pose.bones)
                or self.samples.layout.modes != tuple(p.rotation_mode for p in h.pose.bones)):
            raise ValueError("表情骨骼或旋转模式已更换")
        dirty_state = bool(self.flags)
        revision = _revision(book)
        if revision != self.revision or 'written' in self.flags:
            self.samples.read(book, bake.available(book), replace=True)
            self.revision = revision
            self.editable = sorted(set(poses.actions(book)).intersection(poses.ALL))
            self.last = None
        if 'baked' in self.flags:
            self.publish(self.samples.previous(), baked=True)
        self.flags.clear()
        dirty_state |= self.observe(book)
        request = _request(self.root, self.done)
        if request:
            self.done, key = request
            from Utils import pose_falloff
            if pose_falloff.active(h):
                self.status = "请先确认或取消衰减移动"
            elif self.dirty:
                self.status = "有未写回的手调，请先写回或还原"
            elif key not in poses.actions(book):
                self.status = poses.title(key) + " · 没有已保存的姿态"
            else:
                # Only a local, registered action can be applied. Never commit
                # or bake in response to an external request.
                poses.apply_pose(scene, key)
                self.observe(book, force=True)
            dirty_state = True
        self.flush(force=dirty_state)
        if dirty_state and self.proc:
            redraw()

    def disconnect(self, reason):
        self.status = "已断开 · " + reason
        try:
            self.flush(True)
        except OSError:
            pass


def mark(scene, kind):
    if _session is not None:
        _session.flags.add(kind)


def active():
    return _session is not None


def status():
    return _session.status if _session else _notice


def _close(reason):
    global _session, _notice
    current, _session = _session, None
    if not current:
        return
    current.disconnect(reason)
    _notice = reason
    # A disconnected viewer can stay open for comparisons. Do not terminate it.
    if current.tmp:
        tmp, proc = current.tmp, current.proc

        def tidy():
            if proc and proc.poll() is None:
                return 2.
            try:
                tmp.cleanup()
            except OSError:
                return None
            return None
        if proc and proc.poll() is None:
            bpy.app.timers.register(tidy, first_interval=2., persistent=True)
        else:
            tidy()
    redraw()


def _tick():
    if not _session:
        return None
    try:
        if _session.proc and _session.proc.poll() is not None:
            code = _session.proc.returncode
            _close("预览器已关闭" if not code else "预览器退出，请检查 .NET Desktop 10 和本地输入")
            return None
        _session.tick(bpy.context)
        return .085
    except Exception as ex:
        _close(str(ex))
        return None


def start(context):
    global _session, _notice
    if _session:
        raise ValueError("已有联调窗口，使用窗口内的独立视图或先断开")
    tmp = tempfile.TemporaryDirectory(prefix='HoFace-', ignore_cleanup_errors=True)
    try:
        work = Path(tmp.name).resolve()
        exe = launch.preview_exe(work)
        data = work / 'session'
        data.mkdir()
        session = Session(context, data, launch.reference(context))
        session.tmp = tmp
        session.proc = launch.start_preview(exe, data)
    except Exception:
        tmp.cleanup()
        raise
    _session = session
    _notice = ""
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=.1)
    return session


def stop():
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    _close("联调已断开")


@persistent
def _unload(_):
    stop()


@persistent
def _recheck(_):
    if _session:
        _session.reload = True


def register():
    for queue, fn in ((bpy.app.handlers.load_pre, _unload), (bpy.app.handlers.undo_post, _recheck),
                      (bpy.app.handlers.redo_post, _recheck)):
        if fn not in queue:
            queue.append(fn)


def unregister():
    stop()
    for queue, fn in ((bpy.app.handlers.load_pre, _unload), (bpy.app.handlers.undo_post, _recheck),
                      (bpy.app.handlers.redo_post, _recheck)):
        if fn in queue:
            queue.remove(fn)
