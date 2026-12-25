"""External launcher for HoBodyStudio, mirroring HoFace/launch.py."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

import bpy


RUNTIME = Path(__file__).resolve().parent / "runtime" / "win-x64"
REPO_NATIVE = Path(__file__).resolve().parent.parent / "_native" / "HoBodyStudio"
EXE_NAME = "HoBodyStudio.exe"


def local_folder(value):
    if not value or str(value).startswith(("//", "\\\\")) or not Path(value).is_absolute():
        raise ValueError("请在 HoTools 偏好设置里选择本机绝对目录")
    folder = Path(value).resolve()
    if not folder.is_dir() or str(folder).startswith(("//", "\\\\")):
        raise ValueError("本机目录不存在")
    return folder


def default_path():
    config = Path(bpy.utils.user_resource('CONFIG')) / 'HoTools' / 'HoBody.local.json'
    try:
        if config.is_file() and config.stat().st_size < 16384:
            path = json.loads(config.read_text(encoding='utf-8-sig')).get("studio")
            if isinstance(path, str) and path.strip():
                return str(local_folder(path))
    except (OSError, ValueError, AttributeError):
        pass
    return ""


def preferences(context):
    addon = context.preferences.addons.get(__package__.rsplit('.', 1)[0])
    return addon.preferences if addon else None


def _find_in_root(root: Path) -> Path | None:
    candidates = [root, root / "publish", root / "runtime" / "win-x64"]
    release = root / "bin" / "Release"
    if release.is_dir():
        for version in sorted(release.glob("net*-windows*"), reverse=True):
            candidates.extend((version, version / "win-x64" / "publish", version / "win-x64", version / "publish"))
    for loc in candidates:
        exe = loc / EXE_NAME
        if exe.is_file() and exe.resolve().is_relative_to(root):
            return exe
    return None


def studio_exe(override_dir: str = "") -> Path:
    if override_dir and override_dir.strip():
        root = local_folder(override_dir)
        found = _find_in_root(root)
        if found is not None:
            return found
        raise ValueError("在自定义目录中找不到 HoBodyStudio.exe，请检查偏好设置")

    bundled = RUNTIME / EXE_NAME
    if bundled.is_file():
        return bundled

    if REPO_NATIVE.is_dir():
        dev = _find_in_root(REPO_NATIVE.resolve())
        if dev is not None:
            return dev

    raise ValueError("找不到 HoBodyStudio.exe，请运行 tools/build_hobody_studio.py 编译或在偏好设置中指定目录")


def start_studio(context):
    prefs = preferences(context)
    override = getattr(prefs, "hoTools_hobody_studio_dir", "") if prefs else ""
    exe = studio_exe(override)
    return subprocess.Popen([str(exe)], cwd=str(exe.parent), shell=False, close_fds=True)


def default_recordings_dir() -> str:
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        folder = Path(local_app) / "HoBodyStudio" / "Recordings"
        if folder.is_dir():
            return str(folder)
    return ""


def draw_launchers(row):
    row.operator("ho.hobody_studio", text="HoBodyStudio", icon='ARMATURE_DATA')


def draw_preferences(layout, prefs):
    layout.prop(prefs, 'hoTools_hobody_studio_dir', text="HoBodyStudio")
    bundled = (RUNTIME / EXE_NAME).is_file()
    layout.label(
        text="已检测内置运行版（留空即默认启动内置版）" if bundled else "未检测到内置运行版，可运行 tools/build_hobody_studio.py 编译",
        icon='CHECKMARK' if bundled else 'INFO',
    )
    row = layout.row(align=True)
    draw_launchers(row)
