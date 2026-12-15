"""Locate the ho-face-rig review shelf, read a case, or initialize local storage."""
import argparse
import hashlib
import json
import os
from pathlib import Path

SUBDIRS = ("models", "profiles", "results", "cache")
EXTS = {".fbx", ".blend", ".vrm", ".glb", ".unitypackage", ".controller", ".anim", ".prefab"}
ENTRY = Path(__file__).resolve().parents[1] / "references" / "面捕参考库" / "本机"


def outside_repo(folder):
    path = Path(folder).expanduser().resolve()
    if any((a / ".git").exists() for a in (path, *path.parents)):
        raise ValueError("请把私有模型库放在 Git 工作树外")
    return path


def default_shelf():
    # A local junction can attach an existing shelf without copying its contents.
    if os.path.lexists(ENTRY):
        if not ENTRY.is_dir():
            raise ValueError("面捕参考库的本机入口失效，请核对目录链接")
        return outside_repo(ENTRY)
    return outside_repo(Path.home() / ".hotools" / "ho-face-rig" / "面捕参考库")


def checked_root(path):
    root = outside_repo(path)
    for name in SUBDIRS:
        child = root / name
        if outside_repo(child) != child or child.is_symlink():
            raise ValueError("参考库子目录不能重定向")
    return root


def init(path):
    root = checked_root(path)
    for name in SUBDIRS:
        (root / name).mkdir(parents=True, exist_ok=True)
    files = {
        ".gitignore": "*\n",
        "使用说明.txt": (
            "HoTools · ho-face-rig 审查参考库，私有数据只在本机，不加入 Git。一个角色一个子目录。\n"
            "把自己可以使用的模型放在 models/角色/ 里。原始模型不必复制，也可在 profiles/角色.json 引用原件。\n"
            "profiles 放通道和视角设置，cache 放中间文件，results 放报告与预览。\n"
            "原生 52 键、VRCFT 控制器与别名映射分别注明。只有实际验证过的动作才可比较。\n"
            "不执行外部模型自带脚本。不要上传原件、贴图、顶点、补丁、私有录制和派生画面。\n"
        ),
    }
    for filename, text in files.items():
        out = root / filename
        if not os.path.lexists(out):
            with out.open("x", encoding="utf8") as fp:
                fp.write(text)
    return root


def local_file(root, *parts):
    path = root.joinpath(*parts)
    if not path.is_relative_to(root) or ".." in path.parts or path.resolve() != path:
        raise ValueError("参考文件必须位于本机库内")
    return path if path.is_file() else None


def read_index(root, name):
    path = local_file(root, "results", name)
    if not path:
        raise ValueError(f"本机参考库尚无 {name}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def status(path):
    """Read only. Do not create an empty library or import code from the shelf."""
    root = checked_root(path)
    result = {"root": str(root), "initialized": all((root / n).is_dir() for n in SUBDIRS)}
    for key, name in (("viewer", "同帧浏览.html"), ("guide", "对照说明.md"),
                      ("manifest", "对照清单.json"), ("inputs", "同帧52.csv")):
        item = local_file(root, "results", name)
        result[key] = str(item) if item else None
    # Display only optional local comparison pages. Never execute shelf files.
    folder = root / "results"
    if folder.resolve() != folder:
        raise ValueError("结果目录不能重定向")
    result["comparisons"] = [
        str(local_file(root, "results", p.name))
        for p in sorted(folder.glob("*同帧.html")) if p.is_file()
    ]
    result["recorded_comparisons"] = []
    for take in sorted(folder.iterdir()) if folder.is_dir() else ():
        if take.resolve() != take or not take.is_dir():
            continue
        page = local_file(root, "results", take.name, "口型同帧对照.html")
        if page:
            media = local_file(root, "results", take.name, "单帧对照数据.mp4")
            result["recorded_comparisons"].append({
                "viewer": str(page), "media": str(media) if media else None,
            })
    if result["manifest"]:
        report = read_index(root, "对照清单.json")
        result["counts"] = report.get("counts", {})
        result["models"] = {k: v.get("role") for k, v in report.get("models", {}).items()}
    return result


def lookup(path, case):
    root = checked_root(path)
    case = case.strip().upper()
    row = read_index(root, "动作与权重.json").get(case)
    if row is None:
        raise ValueError(f"未收录的合成动作编号 {case}")
    views = read_index(root, "机位索引.json").get(case, [])
    images = {}
    for model, target in row["targets"].items():
        if "weights" not in target:
            continue
        images[model] = {}
        for view in views:
            image = local_file(root, "results", "frames", model, f"{case}_{view}.png")
            if image:
                images[model][view] = str(image)
    return {"case": case, "kind": "synthetic", **row, "images": images}


def inventory(root, hashes=False):
    # No traversal of directory junctions. Track files by relative path only.
    root = outside_repo(root)
    found = []
    modeldir = root / "models"
    if modeldir.resolve() != modeldir:
        raise ValueError("模型目录不应重定向")
    for parent, children, files in os.walk(modeldir, followlinks=False):
        current = Path(parent)
        children[:] = sorted(c for c in children if not c.startswith(".")
                             and (current / c).resolve() == current / c
                             and not (current / c / ".git").exists())
        for name in sorted(files):
            p = current / name
            if p.suffix.lower() not in EXTS or p.resolve() != p or not p.is_file():
                continue
            row = {"file": p.relative_to(root).as_posix(), "bytes": p.stat().st_size}
            if hashes:
                h = hashlib.sha256()
                with p.open("rb") as fp:
                    for buf in iter(lambda: fp.read(1024 * 1024), b""):
                        h.update(buf)
                row["sha256"] = h.hexdigest()
            found.append(row)
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path, nargs="?", help="显式指定库根目录。省略时读取技能的本机库")
    operation = ap.add_mutually_exclusive_group()
    operation.add_argument("--status", action="store_true", help="只读查询本机入口与已验证的对照范围")
    operation.add_argument("--case", help="只读查询一个合成动作及其输入、权重、图片，例如 M03")
    operation.add_argument("--inventory", help="本地 results 子目录中一个新的 JSON 文件名")
    ap.add_argument("--hash", action="store_true")
    a = ap.parse_args()
    if a.hash and not a.inventory:
        ap.error("--hash 需与 --inventory 一起使用")
    try:
        folder = a.folder if a.folder is not None else default_shelf()
        if a.case is not None or a.status or (not a.folder and not a.inventory):
            info = lookup(folder, a.case) if a.case is not None else status(folder)
            print(json.dumps(info, indent=2, ensure_ascii=False))
            return
        root = init(folder)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    if a.inventory:
        name = Path(a.inventory)
        if name.name != a.inventory or name.suffix.lower() != ".json" or ":" in a.inventory:
            ap.error("请给出单独文件名")
        items = inventory(root, a.hash)
        out = root / "results" / name
        with out.open("x", encoding="utf8") as fp:
            json.dump({"schema":"ho.face.local/1", "files":items}, fp, ensure_ascii=False, indent=2)
        print("Files", len(items))
    print("Local shelf", root)


if __name__ == "__main__":
    main()
