"""Find a HoTools function, operator or node in the checked-out Markdown manual."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import unicodedata

from check import DOCS, ROOT, MARK, heading_id


def normal(text: str) -> str:
    s = unicodedata.normalize("NFKC", text).casefold()
    s = re.sub(r"\bshape[\s_-]*keys?\b", "形态键", s)
    s = re.sub(r"(?<![a-z])([rlm])mb(?![a-z])", lambda m: {"r": "右键", "l": "左键", "m": "中键"}[m[1]], s)
    return re.sub(r"[\s`*+·/]+", "", s)


def visible(line: str) -> str:
    line = MARK.sub("", line)
    line = re.sub(r'<img [^>]*alt="(.*?)"[^>]*>', r"\1", line)
    line = re.sub(r"\]\([^)]+\)", "", line)
    return line.strip("| ").replace("[", "").replace("!", "").replace("**", "").replace("`", "")


def search(query: str, limit: int = 8) -> list[dict]:
    # A full bpy.ops call is data. Never import or execute user input.
    call = re.fullmatch(r"(?:bpy\.ops\.)?((?:ho|hoaux|hotools)\.\w+)\s*(?:\(.*\))?", query.strip(), re.I)
    text = call[1] if call else query.strip()
    needle = normal(text)
    if not needle:
        return []
    parts = [normal(w) for w in re.split(r"\s+", re.sub(r"(?i)shape\s+keys?", "形态键", text)) if normal(w)]
    book = ROOT / DOCS
    hits = {}
    for path in sorted(book.rglob("*.md")):
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        if not lines:
            continue
        title = lines[0].lstrip("# ")
        heading, anchor = "", ""
        for line_no, source in enumerate(lines, 1):
            if not source or "tools/manual/lookup.py" in source or source.startswith(("[HoTools](", "| ---", "```")):
                continue
            head = re.match(r"^#{2,6}\s+(.+)$", source)
            if head:
                heading = head[1]
                anchor = heading_id(heading)
            mark = MARK.search(source)
            textline = visible(source).lstrip("# ")
            content = normal(textline)
            if not content:
                continue
            exact_id = mark and mark[1] == text.lower()
            if exact_id:
                score = 1000
            elif needle in content:
                score = 100 + (50 if mark else 0) + (80 if head else 0)
            elif parts and all(word in content + normal(title + heading) for word in parts) and any(
                word in content for word in parts
            ):
                score = 30 + sum(word in content for word in parts)
            else:
                continue
            if line_no == 1:
                score += 200
            if mark and normal(mark[1]) == needle:
                score += 200
            href = path.relative_to(ROOT).as_posix()
            key = mark[1] if mark else anchor
            if key:
                href += "#" + key
            hit = dict(path=href, line=line_no, title=title, section=heading, text=textline[:200])
            if mark and (identifier := re.search(r"\[`([^`]+)`\]\(#", source)):
                hit["id"] = identifier[1]
            if href not in hits or score > hits[href][0]:
                hits[href] = (score, hit)
    return [item for _, item in sorted(hits.values(), key=lambda h: -h[0])[:limit]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="中文名称、操作调用、节点 ID 或快捷键")
    parser.add_argument("--json", action="store_true", help="只输出结构化结果")
    parser.add_argument("-n", "--limit", type=int, default=8)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit 必须大于 0")
    sys.stdout.reconfigure(encoding="utf-8")
    results = search(args.query, args.limit)
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for item in results:
            print(f"{item['title']}  {item['section']}\n  {item['path']}  L{item['line']}\n  {item['text']}")
        if not results:
            print("没有匹配结果。可按功能名或完整 ID 重试。")
    sys.exit(0 if results else 1)
