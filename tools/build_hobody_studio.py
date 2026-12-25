#!/usr/bin/env python3
"""Compile HoBodyStudio (.NET 10 WPF x64) into HoBody/runtime/win-x64 and run self-tests."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys


def build(repo_root: Path, output_dir: Path) -> None:
    if sys.platform != "win32":
        raise RuntimeError("HoBodyStudio requires Windows x64 with .NET 10 Desktop SDK.")
    project_dir = repo_root / "_native" / "HoBodyStudio"
    csproj = project_dir / "HoBodyStudio.csproj"
    nuget = project_dir / "NuGet.Config"
    if not csproj.is_file():
        raise FileNotFoundError(f"Missing project: {csproj}")

    output_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "dotnet", "build", str(csproj),
        "-c", "Release",
        "--nologo",
        "--configfile", str(nuget),
        "-p:UseSharedCompilation=false",
        "-p:SelfContained=false",
        "-o", str(output_dir),
    ]
    subprocess.run(cmd, check=True, cwd=project_dir)

    exe = output_dir / "HoBodyStudio.exe"
    dll = output_dir / "HoBodyStudio.dll"
    if not exe.is_file() or not dll.is_file():
        raise RuntimeError(f"Expected binaries missing after build: {exe}")

    result = subprocess.run(
        ["dotnet", str(dll), "--self-test"],
        cwd=output_dir,
        timeout=30,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"HoBodyStudio self-test failed (rc={result.returncode}): {result.stdout} {result.stderr}"
        )
    print(f"HoBodyStudio built & verified in {output_dir}: {result.stdout.strip()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    repo = Path(__file__).resolve().parents[1]
    parser.add_argument("--output-dir", type=Path, default=repo / "HoBody" / "runtime" / "win-x64")
    args = parser.parse_args()
    build(repo, args.output_dir.resolve())
