#!/usr/bin/env python3
"""Compile HoFace's Windows preview with .NET 10 Desktop and MSVC x64.

Run from a checkout before build_release_zip.py. Only the five runtime files
are shipped. The sibling build receipt is for the release job and local builds.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

if __package__:
    from . import build_release_zip as release
else:
    import build_release_zip as release


def msvc_env() -> dict[str, str]:
    """Use an x64 developer shell if present, otherwise discover Visual Studio."""
    env = dict(os.environ)
    if env.get("VSCMD_ARG_TGT_ARCH") == "x64" and shutil.which("cl.exe"):
        return env
    where = Path(env["PROGRAMFILES(X86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    install = subprocess.check_output([
        str(where), "-latest", "-products", "*", "-requires",
        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property",
        "installationPath", "-utf8",
    ], encoding="utf-8-sig").strip()
    if not install:
        raise RuntimeError("Install the Visual Studio C++ x64 build tools and Windows SDK.")
    # No user-provided path is interpolated into the cmd command.
    output = subprocess.check_output([
        env["COMSPEC"], "/d", "/u", "/s", "/c",
        "call VsDevCmd.bat -no_logo -arch=x64 -host_arch=x64 >nul && set",
    ], cwd=Path(install) / "Common7/Tools", encoding="utf-16-le")
    for line in output.splitlines():
        key, sep, value = line.partition("=")
        if sep and key:
            env[key.upper()] = value
    return env


def compile_runtime(root: Path, build: Path, runtime: Path) -> None:
    """Build from clean inputs, independent of existing bin/obj or installed files."""
    for path in release.preview_sources(root):
        shutil.copyfile(path, build / path.name)
    env = msvc_env()
    compiler = shutil.which("cl.exe", path=env["PATH"])
    if not compiler:
        raise RuntimeError("MSVC x64 cl.exe was not found")
    subprocess.run([
        compiler, "/nologo", "/std:c++17", "/utf-8", "/O2", "/MT", "/EHsc", "/LD",
        "toon.cpp", "/Fetoon.dll", "/link", "/INCREMENTAL:NO",
    ], check=True, env=env, cwd=build)
    # Keep the offline WPF build on the matching SDK if a newer major is installed.
    (build / "global.json").write_text(json.dumps({"sdk": {
        "version": "10.0.100", "rollForward": "latestFeature", "allowPrerelease": False
    }}), encoding="utf-8")
    subprocess.run([
        "dotnet", "build", "Face.csproj", "-c", "Release", "--nologo",
        "--configfile", "NuGet.Config", "-m:1", "-p:UseSharedCompilation=false",
        "-p:SelfContained=false", "-o", str(runtime),
    ], check=True, cwd=build)
    shutil.copyfile(build / "toon.dll", runtime / "toon.dll")
    # Load in a child so no DLL handle survives until the replacement step.
    subprocess.run([
        sys.executable, "-I", "-c",
        "import ctypes, sys; ctypes.CDLL(sys.argv[1]).paint_hoface_v1",
        str(runtime / "toon.dll"),
    ], check=True, cwd=build)
    built = {p.name for p in runtime.iterdir()}
    if built != set(release.PREVIEW_FILES):
        raise ValueError(f"Unexpected preview build outputs: {sorted(built)}")
    for name in ("表情联调.exe", "toon.dll"):
        binary = (runtime / name).read_bytes()
        pos = int.from_bytes(binary[60:64], "little")
        if binary[:2] != b"MZ" or binary[pos:pos + 6] != b"PE\0\0\x64\x86":
            raise ValueError(f"Expected an AMD64 Windows file: {name}")


def install(staged: Path, destination: Path) -> None:
    """Replace only owned files. Roll back if a running app has locked a DLL."""
    destination.mkdir(exist_ok=True)
    if destination.is_symlink() or not destination.is_dir():
        raise ValueError("Choose a real directory for the HoFace preview")
    backup = staged.parent / "backup"
    backup.mkdir()
    pairs = [(staged / name, destination / name) for name in release.PREVIEW_FILES]
    pairs.append((staged.with_name(staged.name + ".json"),
                  destination.with_name(destination.name + ".json")))
    changed = []
    try:
        for source, target in pairs:
            if target.is_symlink():
                raise ValueError(f"Refusing to replace a symlink: {target}")
            previous = backup / target.name
            if target.exists():
                shutil.copy2(target, previous)
            os.replace(source, target)
            changed.append((target, previous))
    except Exception:
        for target, previous in reversed(changed):
            if previous.is_file():
                os.replace(previous, target)
            else:
                target.unlink()
        raise


def build(root: Path, destination: Path) -> None:
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        raise RuntimeError("Use 64-bit Python on Windows with .NET 10 Desktop and MSVC x64.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    source_hash = release.preview_source_hash(root)
    with tempfile.TemporaryDirectory(prefix="hoface-", dir=destination.parent) as work:
        path = Path(work)
        runtime = path / "runtime"
        compile_runtime(root, path, runtime)
        stamp = {
            "source": source_hash,
            "files": {
                name: hashlib.sha256((runtime / name).read_bytes()).hexdigest()
                for name in release.PREVIEW_FILES
            },
        }
        (path / "runtime.json").write_text(
            json.dumps(stamp, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        release.load_preview(root, runtime)
        install(runtime, destination)
    print(f"HoFace preview ready in {destination} ({source_hash[:12]})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    repo = Path(__file__).resolve().parents[1]
    parser.add_argument("--output-dir", type=Path, default=repo / release.PREVIEW_RUNTIME)
    args = parser.parse_args()
    build(repo, args.output_dir.absolute())
