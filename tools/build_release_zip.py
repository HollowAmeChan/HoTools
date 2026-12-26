#!/usr/bin/env python3
"""Build one Blender-installable HoTools ZIP for a specific Python ABI."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
from urllib.parse import quote
import sys
import zipfile


SUPPORTED_ABIS = {
    "py311": "cp311-win_amd64",
    "py313": "cp313-win_amd64",
}

PREVIEW_SOURCE = Path("_native/HoFacePreview")
PREVIEW_RUNTIME = PurePosixPath("HoFace/runtime/win-x64")
PREVIEW_FILES = (
    "表情联调.exe", "表情联调.dll", "表情联调.runtimeconfig.json",
    "表情联调.deps.json", "toon.dll",
)


def preview_sources(repo_root: Path) -> list[Path]:
    """Explicit inputs to the standalone, dependency-free WPF build."""
    folder = repo_root / PREVIEW_SOURCE
    files = [
        folder / name for name in
        ("Face.csproj", "app.manifest", "face.ico", "NuGet.Config", "toon.cpp")
    ]
    files.extend(folder.glob("*.cs"))
    files.extend(folder.glob("*.xaml"))
    for path in files:
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Invalid HoFace preview source: {path}")
    return sorted(files, key=lambda path: path.name)


def preview_source_hash(repo_root: Path) -> str:
    # Windows compiles; Ubuntu packages the same commit. Git line endings differ.
    digest = hashlib.sha256()
    for path in [repo_root / "tools/build_hoface_preview.py", *preview_sources(repo_root)]:
        data = path.read_bytes()
        if path.suffix != ".ico":
            data = data.replace(b"\r\n", b"\n")
        digest.update(path.name.encode("utf-8") + b"\0" + hashlib.sha256(data).digest())
    return digest.hexdigest()


def load_preview(repo_root: Path, runtime: Path) -> dict[str, bytes]:
    """Accept a fresh build only. The manifest itself never ships."""
    manifest = runtime.with_name(runtime.name + ".json")
    build_tip = "Run python tools/build_hoface_preview.py on Windows x64."
    if runtime.is_symlink() or manifest.is_symlink() or not manifest.is_file():
        raise ValueError(f"Missing or unsafe HoFace preview build. {build_tip}")
    try:
        stamp = json.loads(manifest.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"Invalid HoFace preview receipt. {build_tip}") from error
    if not isinstance(stamp, dict) or not isinstance(stamp.get("files"), dict):
        raise ValueError(f"Invalid HoFace preview receipt. {build_tip}")
    if stamp.get("source") != preview_source_hash(repo_root):
        raise ValueError(f"Outdated HoFace preview. {build_tip}")
    if set(stamp["files"]) != set(PREVIEW_FILES):
        raise ValueError(f"Invalid HoFace preview file list. {build_tip}")
    payload = {}
    for name in PREVIEW_FILES:
        path = runtime / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or unsafe HoFace preview file: {name}. {build_tip}")
        data = path.read_bytes()
        if not data or hashlib.sha256(data).hexdigest() != stamp["files"][name]:
            raise ValueError(f"HoFace preview checksum mismatch: {name}. {build_tip}")
        payload[(PurePosixPath("HoTools") / PREVIEW_RUNTIME / name).as_posix()] = data
    return payload


class ReleaseIgnore:
    """Small rsync-style matcher for the patterns used by .releaseignore."""

    def __init__(self, ignore_file: Path) -> None:
        self.patterns: list[tuple[str, bool, bool]] = []
        for line_number, raw_line in enumerate(
            ignore_file.read_text(encoding="utf-8").splitlines(), start=1
        ):
            pattern = raw_line.strip()
            if not pattern or pattern.startswith("#"):
                continue
            if pattern.startswith("!"):
                raise ValueError(
                    f"{ignore_file}:{line_number}: negated patterns are not supported"
                )
            anchored = pattern.startswith("/")
            directory_only = pattern.endswith("/")
            pattern = pattern.strip("/")
            self.patterns.append((pattern, anchored, directory_only))

    def matches(self, relative_path: PurePosixPath, is_dir: bool) -> bool:
        parts = relative_path.parts
        path_text = relative_path.as_posix()
        for pattern, anchored, directory_only in self.patterns:
            if anchored:
                if directory_only:
                    if path_text == pattern or path_text.startswith(pattern + "/"):
                        return True
                elif fnmatch.fnmatchcase(path_text, pattern):
                    return True
                continue

            if "/" in pattern:
                candidates = [
                    "/".join(parts[index:]) for index in range(len(parts))
                ]
            else:
                candidates = list(parts if directory_only else parts[-1:])

            if directory_only:
                directory_parts = parts if is_dir else parts[:-1]
                if any(fnmatch.fnmatchcase(part, pattern) for part in directory_parts):
                    return True
            elif any(fnmatch.fnmatchcase(candidate, pattern) for candidate in candidates):
                return True
        return False


def collect_files(repo_root: Path, abi: str) -> list[Path]:
    ignore = ReleaseIgnore(repo_root / ".releaseignore")
    other_abis = set(SUPPORTED_ABIS) - {abi}
    files: list[Path] = []

    def walk_error(error):
        raise error

    # Prune ignored trees before traversing them. Local research checkouts and
    # optional animation libraries can be much larger than the plugin itself.
    for current, directories, names in os.walk(repo_root, onerror=walk_error):
        kept = []
        for name in sorted(directories):
            path = Path(current) / name
            relative = PurePosixPath(path.relative_to(repo_root).as_posix())
            if ignore.matches(relative, True):
                continue
            if relative.parts[0] == "HoFace" and len(relative.parts) > 1:
                continue
            if len(relative.parts) == 2 and relative.parts[0] == "_Lib" and name in other_abis:
                continue
            if path.is_symlink():
                raise ValueError(f"Release input contains a symlink: {relative}")
            kept.append(name)
        directories[:] = kept
        for name in names:
            path = Path(current) / name
            relative = PurePosixPath(path.relative_to(repo_root).as_posix())
            if ignore.matches(relative, False):
                continue
            # Session caches, reference models and capture takes are private.
            if relative.parts[0] == "HoFace" and path.suffix != ".py":
                continue
            if path.is_symlink():
                raise ValueError(f"Release input contains a symlink: {relative}")
            if path.is_file():
                files.append(path)

    return sorted(files)


def validate_inputs(repo_root: Path, abi: str, files: list[Path]) -> None:
    relative_files = {
        PurePosixPath(path.relative_to(repo_root).as_posix()) for path in files
    }
    native_tag = SUPPORTED_ABIS[abi]
    required_files = {
        PurePosixPath("__init__.py"),
        PurePosixPath("version_info.json"),
        PurePosixPath("ShapekeyTools/shapekey_catalog.csv"),
        PurePosixPath(f"_Lib/{abi}/PIL/__init__.py"),
        PurePosixPath(f"_Lib/{abi}/cffi/__init__.py"),
        PurePosixPath(f"_Lib/{abi}/pyoidn/__init__.py"),
        PurePosixPath(f"_Lib/{abi}/_cffi_backend.{native_tag}.pyd"),
        PurePosixPath(
            f"_Lib/{abi}/HotoolsPackage/hotools_native.{native_tag}.pyd"
        ),
        # hotools_jolt / hotools_physics 不再随父仓发布：物理世界的原生模块由
        # HoTools-Omninode-Physics 扩展自持（OmniNode/PhysicsWorld/native/runtime/<abi>/）。
    }
    if (repo_root / PREVIEW_SOURCE).is_dir():
        required_files.add(PurePosixPath("HoFace/__init__.py"))
    missing = sorted(required_files - relative_files)
    if missing:
        raise ValueError(f"Missing target runtime file: {missing[0]}")

    # A checkout without LFS downloads contains small text pointers instead of
    # animation data. Reject these before producing an unusable install ZIP.
    for path in files:
        if path.stat().st_size > 1024:
            continue
        with path.open("rb") as stream:
            if stream.read(128).startswith(b"version https://git-lfs.github.com/spec/v1"):
                relative = path.relative_to(repo_root).as_posix()
                raise ValueError(
                    f"Unresolved Git LFS pointer: {relative}. "
                    "Run 'git lfs pull' before building a release."
                )


def validate_archive(
    output: Path, abi: str, *, preview: dict[str, bytes] | None = None
) -> tuple[int, list[str]]:
    with zipfile.ZipFile(output) as archive:
        members = archive.namelist()
        runtime = [p for p in members if p.startswith("HoTools/HoFace/runtime/")]
        if runtime or preview or "HoTools/HoFace/__init__.py" in members:
            if members.count("HoTools/HoFace/__init__.py") != 1:
                raise ValueError("ZIP must include one HoFace module for the preview runtime")
            expected = [f"HoTools/{PREVIEW_RUNTIME}/{name}" for name in PREVIEW_FILES]
            if sorted(runtime) != sorted(expected):
                raise ValueError("ZIP has missing, duplicate or unexpected HoFace runtime files")
        if preview:
            for key, data in preview.items():
                if archive.read(key) != data:
                    raise ValueError(f"ZIP HoFace preview differs from the verified build: {key}")

    if not members or any(not member.startswith("HoTools/") for member in members):
        raise ValueError("ZIP must contain exactly one HoTools root directory")

    other_abis = set(SUPPORTED_ABIS) - {abi}
    forbidden_roots = {
        ".git", ".github", ".agents", ".claude", ".research",
        "_native", "_research", "tools", "Documentation~", "docs", "AGENTS.md",
    }
    # 发布包只含插件自带的内置模块：物理世界与任何用户安装的扩展都不得出现在包里。
    # 扩展由 HoTools-Omninode-Physics 仓库自己的发布物提供。
    forbidden_paths = (
        "OmniNode/PhysicsWorld",
        "OmniNode/extensions",
        "BoneTools/HumanoidDebug/animations",
    )
    for member in members:
        path = PurePosixPath(member)
        relative_parts = path.parts[1:]
        relative_text = PurePosixPath(*relative_parts).as_posix() if relative_parts else ""
        if relative_parts and relative_parts[0] in forbidden_roots:
            raise ValueError(f"ZIP contains a development path: {member}")
        if relative_parts and relative_parts[0] == "HoFace":
            if member not in runtime and (len(relative_parts) != 2 or path.suffix != ".py"):
                raise ValueError(f"ZIP contains a private HoFace path: {member}")
        if ".git" in relative_parts:
            raise ValueError(f"ZIP contains Git repository metadata: {member}")
        if any(
            relative_text == prefix or relative_text.startswith(prefix + "/")
            for prefix in forbidden_paths
        ):
            raise ValueError(
                f"ZIP contains a separately distributed path: {member}"
            )
        if any(part in {"test", "tests", "__pycache__"} for part in relative_parts):
            raise ValueError(f"ZIP contains a test/cache path: {member}")
        if relative_parts:
            name = relative_parts[-1]
            if any(
                fnmatch.fnmatchcase(name, pattern)
                for pattern in ("test_*.py", "_test_*.py", "*_test.py")
            ):
                raise ValueError(f"ZIP contains a test file: {member}")
        if any(member.startswith(f"HoTools/_Lib/{other}/") for other in other_abis):
            raise ValueError(f"ZIP contains a non-target ABI: {member}")

    return len(members), members


def release_metadata(
    repo_root: Path,
    *,
    version: str | None = None,
    release_tag: str | None = None,
    release_name: str | None = None,
    commit: str | None = None,
) -> bytes:
    source = repo_root / "version_info.json"
    try:
        metadata = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        metadata = {}
    if not isinstance(metadata, dict):
        metadata = {}
    if version is not None:
        metadata["version"] = version
    if release_tag is not None:
        metadata["release_tag"] = release_tag
    if release_name is not None:
        metadata["release_name"] = release_name
    if commit is not None:
        metadata["commit"] = commit
    if release_tag is not None:
        metadata["channel"] = "stable"
    metadata.setdefault("schema", 1)
    metadata.setdefault("repository", "HollowAmeChan/HoTools")
    metadata.setdefault("channel", "stable")
    metadata["animation_pack_schema"] = 1
    metadata["animation_pack_asset"] = (
        f"HoTools-Humanoid-Animations-{metadata.get('version') or 'dev'}.zip"
    )
    return (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def installed_readme(revision: str) -> bytes:
    """Link to the matching revision without bundling the manual's media."""
    base = "https://github.com/HollowAmeChan/HoTools/blob/" + quote(revision, safe="")
    return (
        "# HoTools\n\n"
        f"[功能手册]({base}/Documentation~/index.md) · "
        f"[生态工作流]({base}/Documentation~/13-工作流/index.md) · "
        f"[操作索引]({base}/Documentation~/00-开始使用/操作索引.md)\n\n"
        f"[仓库首页与配套工具]({base}/README.md) · "
        "[发布记录](https://github.com/HollowAmeChan/HoTools/releases)\n"
    ).encode("utf-8")


def build_zip(
    repo_root: Path,
    output: Path,
    abi: str,
    *,
    version: str | None = None,
    release_tag: str | None = None,
    release_name: str | None = None,
    commit: str | None = None,
    preview_runtime: Path | None = None,
) -> None:
    files = collect_files(repo_root, abi)
    validate_inputs(repo_root, abi, files)
    preview = {}
    if preview_runtime or (repo_root / "HoFace/__init__.py").is_file():
        preview = load_preview(repo_root, preview_runtime or repo_root / PREVIEW_RUNTIME)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.unlink(missing_ok=True)
    with zipfile.ZipFile(
        output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        for source in files:
            relative = PurePosixPath(source.relative_to(repo_root).as_posix())
            member = (PurePosixPath("HoTools") / relative).as_posix()
            if relative == PurePosixPath("version_info.json"):
                archive.writestr(
                    member,
                    release_metadata(
                        repo_root,
                        version=version,
                        release_tag=release_tag,
                        release_name=release_name,
                        commit=commit,
                    ),
                )
            elif relative == PurePosixPath("README.md"):
                archive.writestr(member, installed_readme(release_tag or commit or "main"))
            else:
                archive.write(source, member)
        for member, data in preview.items():
            archive.writestr(member, data)

    try:
        member_count, _ = validate_archive(output, abi, preview=preview)
    except Exception:
        output.unlink(missing_ok=True)
        raise

    size_mib = output.stat().st_size / (1024 * 1024)
    print(f"Built {output} ({size_mib:.2f} MiB, {member_count} files, {abi})")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--abi", choices=sorted(SUPPORTED_ABIS), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--version", help="Version stored in version_info.json")
    parser.add_argument("--release-tag", help="GitHub release tag stored in metadata")
    parser.add_argument("--release-name", help="GitHub release title stored in metadata")
    parser.add_argument("--commit", help="Source commit stored in metadata")
    parser.add_argument("--preview-runtime", type=Path,
                        help="Validated Windows build directory (default HoFace/runtime/win-x64)")
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    repo_root = args.repo_root.resolve()
    output = args.output.resolve()
    build_zip(
        repo_root,
        output,
        args.abi,
        version=args.version,
        release_tag=args.release_tag,
        release_name=args.release_name,
        commit=args.commit,
        preview_runtime=args.preview_runtime,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
