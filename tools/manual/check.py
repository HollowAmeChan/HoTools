"""Check the native Markdown manual, entry points and Blender reference tables."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

from inventory import FILES, load_inventory


ROOT = Path(__file__).resolve().parents[2]
DOCS = "Documentation~/"
LINKS = re.compile(r'\]\(([^)\n]+)\)|^\[[^\]\n]+\]:\s+(\S+)|\b(?:srcset|src|href)="([^"]+)"', re.M)
MARK = re.compile(r'<a\s+name="([^"]+)"></a>')
HEADING = re.compile(r"^#{1,6}\s+(.+)$", re.M)


def heading_id(text: str) -> str:
    """Fragment for plain manual headings, including Chinese and repeated spaces."""
    return "".join(c for c in text.strip().lower() if c.isalnum() or c in " _-").replace(" ", "-")


def destinations(text: str):
    text = re.sub(r"(?ms)^(```|~~~).*?^\1\s*$", "", text)
    text = re.sub(r"`+[^`\n]+`+", "code", text)
    for match in LINKS.finditer(text):
        yield next(g for g in match.groups() if g).strip("<>")


def inspect(files: set[str], pages: dict[str, str]) -> tuple[list[str], int]:
    problems = []
    edges = defaultdict(set)
    anchors = {}
    count = 0
    folders = {str(p) for f in files for p in PurePosixPath(f).parents}
    for name, text in pages.items():
        marks = [value.lower() for value in MARK.findall(text)]
        anchors[name] = {heading_id(t) for t in HEADING.findall(text)} | set(marks)
        if len(marks) != len(set(marks)):
            problems.append(f"{name}: duplicate explicit anchor")
        if name.startswith(DOCS):
            if not text.startswith("# ") or re.search(r"!?\[\[[^\n]+?\]\]", text):
                problems.append(f"{name}: expected a heading and standard Markdown links")
            if re.search(r"^> \[!(?!NOTE\]$|TIP\]$|IMPORTANT\]$|WARNING\]$|CAUTION\]$)", text, re.M):
                problems.append(f"{name}: unsupported GitHub alert")
    targets = files | folders
    for name, text in pages.items():
        for raw in destinations(text):
            parsed = urlsplit(raw)
            if parsed.scheme in {"https", "http", "mailto"}:
                if parsed.hostname == "hollowamechan.github.io" and "/HotoolsDoc-Quartz/" in parsed.path:
                    problems.append(f"{name}: retired site {raw}")
                continue
            target = name
            if parsed.path:
                target = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(parsed.path)))
            if parsed.scheme or parsed.netloc or target not in targets:
                problems.append(f"{name}: missing destination {raw}")
            elif target in anchors and parsed.fragment and unquote(parsed.fragment) not in anchors[target]:
                problems.append(f"{name}: missing anchor {raw}")
            edges[name].add(target)
            count += 1
    pending = [DOCS + "index.md"]
    reached = set()
    while pending:
        page = pending.pop()
        if page in reached or not page.startswith(DOCS):
            continue
        reached.add(page)
        pending.extend(edges[page] - reached)
    for f in sorted(files - reached):
        if f.startswith(DOCS) and (f.endswith(".md") or f.startswith((DOCS + "images/", DOCS + "samples/"))):
            problems.append(f"{f}: not reachable from the manual index")
    return problems, count


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    tracked = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z"]).decode("utf-8")
    files = set(tracked.rstrip("\0").split("\0"))
    required = {"README.md", "AGENTS.md", "docs/README.md", DOCS + "index.md"}
    required.update(DOCS + f for f in FILES.values())
    if not required.issubset(files):
        print("Missing tracked entry points:", sorted(required - files))
        return 1
    names = required | {f for f in files if f.endswith(".md") and f.startswith(DOCS)}
    names.update(f for f in files if f.startswith(".agents/skills/") and f.endswith("/SKILL.md"))
    pages = {f: (ROOT / f).read_text(encoding="utf-8-sig") for f in sorted(names)}
    problems, count = inspect(files, pages)
    tables = load_inventory(ROOT / DOCS)
    for kind, entries in tables.items():
        table = pages[DOCS + FILES[kind]]
        anchors = MARK.findall(table)
        for entry in entries:
            if f"[`{entry.id}`](#{entry.id.lower()})" not in table:
                problems.append(f"{FILES[kind]}: missing row link for {entry.id}")
        if anchors != [e.id.lower() for e in entries]:
            problems.append(f"{FILES[kind]}: expected a matching anchor for each inventory ID in order")
    for f in sorted(files):
        if f.startswith(".agents/skills/") and f.endswith("/SKILL.md") and f not in pages["AGENTS.md"]:
            problems.append(f"{f}: missing from AGENTS.md")
    for problem in problems:
        print(problem)
    print(f"{sum(n.startswith(DOCS) for n in pages)} pages, {count} local references, "
          f"{sum(map(len, tables.values()))} inventory IDs, {len(problems)} issues")
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())
