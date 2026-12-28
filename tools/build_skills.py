"""Create the independently installable HoTools skills archive for one release."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import sys
from urllib.parse import quote, unquote, urlsplit
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "manual"))
try:
    from check import LINKS
finally:
    sys.path.pop(0)

PREFIX = ".agents/skills/"
LOOKUP = "hotools-reference"
OFFLINE = {"Documentation~/LICENSE", "tools/manual/lookup.py", "tools/manual/check.py", "tools/manual/inventory.py"}
SHELF = "ho-face-rig/references/面捕参考库/"
TEXT = {".md", ".py", ".html", ".css", ".js", ".yaml", ".yml", ".txt", ".svg"}
PRIVATE = re.compile(r"(?i)(?<![\w/])[a-z]:[/\\]|/Users/[^/]+/|/home/[^/]+/|file://|-----BEGIN [\w ]*PRIVATE KEY-----")


def destination(path: str) -> str | None:
    if path in OFFLINE or (path.startswith("Documentation~/") and path.endswith(".md")):
        return f"{LOOKUP}/{path}"
    if not path.startswith(PREFIX):
        return None
    name = path[len(PREFIX):]
    parts = PurePosixPath(name).parts
    if len(parts) < 2 or parts[1] not in {"SKILL.md", "agents", "scripts", "references", "assets"}:
        return None
    if name.startswith(SHELF) and name not in {SHELF + ".gitignore", SHELF + "README.md"}:
        return None
    if name == SHELF + ".gitignore":
        return name
    if any(part.startswith(".") or part in {"__pycache__", "tests", "cache", "本机"} for part in parts):
        return None
    return name if PurePosixPath(name).suffix.lower() in TEXT else None


def skill_meta(name: str, data: str) -> dict:
    header = re.match(r"\A---\n(.*?)\n---(?:\n|$)", data, re.S)
    fields = dict(re.findall(r"^(name|description):[ \t]*(.+)$", header[1], re.M)) if header else {}
    description = fields.get("description", "").strip().strip("\"'")
    if (not re.fullmatch("[a-z0-9]+(?:-[a-z0-9]+)*", name)
            or fields.get("name", "").strip().strip("\"'") != name or not description or description[0] in ">|"):
        raise ValueError(f"{name}/SKILL.md needs a matching name and one-line description")
    return {"name": name, "path": f"{name}/SKILL.md", "description": description}


def portable_page(source: str, data: str, mapping: dict[str, str], tracked: dict[str, str], repo: str, commit: str) -> str:
    """Keep links inside each skill, pin unbundled media and other repo references."""
    path = mapping[source]
    if path == SHELF + "README.md":
        # Links into the optional private junction cannot resolve in a public download.
        data = re.sub(r"\[([^]\n]+)\]\((本机/[^)\n]+)\)", r"\1（本地 `\2`）", data)

    def relocate(match):
        index = match.lastindex
        url = urlsplit(match[index].strip("<>"))
        if url.scheme in {"https", "http", "mailto"} or not url.path:
            return match[0]
        target = posixpath.normpath(posixpath.join(posixpath.dirname(source), unquote(url.path)))
        if url.scheme or url.netloc or target not in tracked:
            raise ValueError(f"Missing repository reference in {source}: {target}")
        local = mapping.get(target, "")
        if local.startswith(path.split("/")[0] + "/"):
            href = posixpath.relpath(local, posixpath.dirname(path))
        else:
            kind = "raw" if target.endswith((".png", ".gif", ".jpg", ".blend")) else "blob"
            href = f"https://github.com/{repo}/{kind}/{commit}/{quote(target)}"
        replacement = href + url._replace(path="").geturl()
        i, j = match.span(index)
        return match[0][:i - match.start()] + replacement + match[0][j - match.start():]

    return LINKS.sub(relocate, data)


def readme(meta: dict) -> str:
    rows = "\n".join(f"- [{s['name']}]({s['path']})　{s['description']}" for s in meta["skills"])
    if meta.get("preview"):
        rows += "\n\n本地预览含工作区的修改，源码链接指向打包时的基线提交。"
    return f"""# HoTools 技能 · {meta['tag']}

1. 解压后，将需要的技能文件夹整个复制到项目的 `.agents/skills/`，保留原目录名。例如 `.agents/skills/hotools-reference/SKILL.md`。
2. 在支持技能的客户端重新打开项目，按技能名调用。升级时先备份自己的修改，保留单独存放的面捕参考库。
3. 功能查询自带离线文字手册，在 `hotools-reference` 目录运行 `python -B -X utf8 tools/manual/lookup.py "ho.mesh_flatten" -n 1` 即可自检。图片和样例按需联网查看。

{rows}

Blender 的「从磁盘安装」只选同版插件 ZIP。面部技能里调用 HoFace 或 HoFBX 的脚本需要已安装 HoTools，个别视频工具还需 FFmpeg。个人模型、录制和本机库未随包提供。

[发布仓库](https://github.com/{meta['repository']}/releases) · [源码 {meta['commit'][:12]}](https://github.com/{meta['repository']}/tree/{meta['commit']}) · [版本清单](manifest.json)
"""


def build_skills(root: Path, output: Path, repository: str, tag: str, commit: str) -> None:
    root = root.resolve()
    index = subprocess.check_output(["git", "-C", str(root), "ls-files", "--stage", "-z"]).decode()
    tracked = {}
    for record in index.rstrip("\0").split("\0"):
        details, name = record.split("\t", 1)
        tracked[name] = details.split()[0]
    mapping = {s: dest for s in tracked if (dest := destination(s))}
    if not OFFLINE.issubset(mapping) or "Documentation~/index.md" not in mapping:
        raise ValueError("Incomplete offline reference manual")
    files = {}
    for source, target in mapping.items():
        path = root / source
        if tracked[source] not in {"100644", "100755"} or path.resolve(strict=True) != path:
            raise ValueError(f"Unsafe skill input: {source}")
        if path.stat().st_size > 2_000_000:
            raise ValueError(f"Oversized skill resource: {source}")
        data = path.read_text(encoding="utf-8-sig")
        if PRIVATE.search(data) or data.startswith("version https://git-lfs.github.com/spec/"):
            raise ValueError(f"Private path, key or LFS pointer in {source}")
        if source.endswith(".md"):
            data = portable_page(source, data, mapping, tracked, repository, commit)
        files[target] = data
    names = sorted({f.split("/")[0] for f in files})
    skills = [skill_meta(name, files.get(f"{name}/SKILL.md", "")) for name in names]
    meta = {"schemaVersion": 1, "repository": repository, "tag": tag, "commit": commit, "skills": skills}
    if tag == "local" or tag.endswith("-preview"):
        meta["preview"] = True
    files["README.md"] = readme(meta)
    files["manifest.json"] = json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w") as archive:
        for name, text in sorted(files.items()):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, text.encode("utf-8"), compress_type=ZIP_DEFLATED)
    print(f"{len(skills)} skills, {len(files)} files, {output.name}  SHA256 {hashlib.sha256(output.read_bytes()).hexdigest()}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--tag", required=True)
    cli.add_argument("--repository", default="HollowAmeChan/HoTools")
    args = cli.parse_args()
    commit = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    build_skills(ROOT, args.output, args.repository, args.tag, commit)


if __name__ == "__main__":
    main()
