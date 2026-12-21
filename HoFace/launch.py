"""External tools. Executables come only from add-on preferences or the installed add-on."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import bpy


RUNTIME = Path(__file__).resolve().parent / 'runtime' / 'win-x64'
FILES = ('表情联调.exe', '表情联调.dll', '表情联调.deps.json',
         '表情联调.runtimeconfig.json', 'toon.dll')


def local_folder(value):
    if not value or str(value).startswith(('//', '\\\\')) or not Path(value).is_absolute():
        raise ValueError("请在 HoTools 偏好设置里选择本机绝对目录")
    folder = Path(value).resolve()
    if not folder.is_dir() or str(folder).startswith(('//', '\\\\')):
        raise ValueError("本机目录不存在")
    return folder


def default_path(name):
    # Optional per-user bootstrap for development machines. A preference set
    # by the user always takes precedence, including an explicitly empty path.
    config = Path(bpy.utils.user_resource('CONFIG')) / 'HoTools' / 'HoFace.local.json'
    try:
        if config.is_file() and config.stat().st_size < 16384:
            path = json.loads(config.read_text(encoding='utf-8-sig')).get(name)
            if isinstance(path, str):
                return str(local_folder(path))
    except (OSError, ValueError, AttributeError):
        pass
    return ''


def preferences(context):
    addon = context.preferences.addons.get(__package__.rsplit('.', 1)[0])
    return addon.preferences if addon else None


def studio_exe(folder):
    root = local_folder(folder)
    app = 'HoFaceStudio.exe'
    locations = [root, root / "publish"]
    release = root / "src" / "HoFace.Studio" / "bin" / "Release"
    if release.is_dir():
        for version in sorted(release.glob("net*-windows*"), reverse=True):
            locations.extend((version, version / 'win-x64' / 'publish', version / 'win-x64', version / 'publish'))
    for location in locations:
        path = location / app
        if path.is_file() and path.resolve().is_relative_to(root):
            return path
    raise ValueError("找不到 HoFaceStudio.exe，请指定安装目录，或已有 Release 构建的仓库目录")


def start_studio(context):
    prefs = preferences(context)
    exe = studio_exe(prefs.hoTools_hoface_studio_dir if prefs else '')
    # Never run an arbitrary build script from a project or launch through a shell.
    return subprocess.Popen([str(exe)], cwd=str(exe.parent), shell=False, close_fds=True)


def reference(context):
    prefs = preferences(context)
    path = prefs.hoTools_hoface_reference_dir if prefs else ''
    return local_folder(path) if path else None


def preview_exe(work):
    """Do not keep the installed DLLs locked while Blender updates the add-on."""
    if sys.platform != 'win32':
        raise ValueError("独立联调目前支持 Windows x64，姿态和烘焙可单独使用")
    if not all((RUNTIME / n).is_file() for n in FILES):
        raise ValueError("未安装预编译的预览器。请安装完整发布包，或运行 tools/build_hoface_preview.py")
    target = work / 'viewer'
    target.mkdir()
    for n in FILES:
        shutil.copyfile(RUNTIME / n, target / n)
    return target / FILES[0]


def start_preview(exe, directory, *, smoke=False):
    return subprocess.Popen([str(exe), '--smoke' if smoke else '--session', str(directory)],
                            cwd=str(exe.parent), shell=False, close_fds=True,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def draw_launchers(row):
    from . import bridge
    row.operator("ho.hoface_studio", text="HoFaceStudio")
    active = bridge.active()
    row.operator("ho.hoface_preview", text="断开联调" if active else "表情联调",
                 icon='UNLINKED' if active else 'WINDOW').close = active
    return active


def draw_preferences(layout, prefs):
    layout.prop(prefs, 'hoTools_hoface_studio_dir', text="HoFaceStudio")
    layout.prop(prefs, 'hoTools_hoface_reference_dir', text="联调参考")
    draw_launchers(layout.row(align=True))
