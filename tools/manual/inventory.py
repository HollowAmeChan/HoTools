"""Read the three native Markdown reference tables without importing Blender."""

from html import unescape
from pathlib import Path
import re
from typing import NamedTuple


FILES = {
    "operators": "00-开始使用/操作索引.md",
    "nodes": "20-OmniNode/节点参考/内置节点清单.md",
    "physics": "20-OmniNode/节点参考/物理扩展节点清单.md",
}
_OPERATOR_ID = re.compile(r"(?:ho|hoaux|hotools)\.[a-zA-Z0-9_]+")
_NODE_ID = re.compile(r"HO_OmniNode_[a-zA-Z0-9_]+")
_ANCHOR = re.compile(r"""<a\s+name=(["'])([^"']+)\1\s*>\s*</a>\s*""")
_SEPARATOR = re.compile(r":?-{3,}:?")
_LINK = re.compile(r"\[([^\[\]]+)\]\((.+)\)")


class Entry(NamedTuple):
    id: str
    label: str
    group: str
    detail: str


def parse_inventory(text: str, kind: str, source="<markdown>", *, seen=None) -> list[Entry]:
    """Read a row's authored H2 group, visible name, case-sensitive ID and detail."""
    if kind not in FILES:
        raise ValueError(f"未知清单类型 {kind!r}")
    operators = kind == "operators"
    header = ["注册名称", "bl_idname", "功能参考"] if operators else ["菜单名称", "bl_idname", "作用"]
    identifier = _OPERATOR_ID if operators else _NODE_ID
    entries = []
    groups = {}
    if seen is None:
        seen = {}
    group = ""
    state = None

    def fail(message):
        raise ValueError(f"{source}:{number}: {message}")

    def check_group():
        if state == "header":
            fail("表头后缺少分隔行")
        if state == "separator":
            fail("清单表格缺少数据行")
        if group and (not entries or entries[-1].group != group):
            fail(f"分组「{group}」没有数据行")

    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line.startswith("## "):
            check_group()
            group = line[3:].strip()
            if group in groups:
                fail(f"重复分组「{group}」，首次出现于第 {groups[group]} 行")
            groups[group] = number
            state = None
            continue
        if not line.startswith("|"):
            if state in ("header", "separator"):
                check_group()
            if state == "body":
                if "|" in line and identifier.search(line):
                    fail("清单行缺少开头的 |")
                state = None
            continue
        if not group:
            fail("清单表格前缺少二级标题")
        if not line.endswith("|"):
            fail("清单行缺少末尾的 |")
        cells = [cell.replace(r"\|", "|").strip() for cell in re.split(r"(?<!\\)\|", line[1:-1])]
        if len(cells) != 3 or not all(cells):
            fail("清单需要三个非空单元格")
        if state is None:
            if cells != header:
                fail(f"需要表头 {' | '.join(header)}")
            state = "header"
            continue
        if state == "header":
            if not all(_SEPARATOR.fullmatch(cell) for cell in cells):
                fail("表头后缺少有效分隔行")
            state = "separator"
            continue

        label, key, detail = cells
        anchor = _ANCHOR.match(label)
        if anchor:
            label = label[anchor.end():].strip()
        permalink = _LINK.fullmatch(key)
        if permalink:
            key = permalink.group(1)
        if key.startswith("`") and key.endswith("`"):
            key = key[1:-1]
        if not identifier.fullmatch(key):
            fail(f"无效 bl_idname {key!r}")
        if key in seen:
            fail(f"重复 bl_idname {key}，首次出现于 {seen[key]}")
        if permalink and permalink.group(2) != "#" + key.lower():
            fail(f"{key} 的行链接应指向小写锚点")
        if anchor and anchor.group(2) != key.lower():
            fail(f"行锚点 {anchor.group(2)!r} 与 {key} 不一致")
        if not label or "<a " in label or "</a>" in label:
            fail(f"{key} 的名称或锚点无效")
        if operators:
            link = _LINK.fullmatch(detail)
            if not link or not link.group(1).strip() or not link.group(2).strip():
                fail(f"{key} 缺少功能参考 Markdown 链接")
            detail = link.group(1).strip()
        seen[key] = f"{source}:{number}"
        entries.append(Entry(key, unescape(label), group, unescape(detail)))
        state = "body"

    check_group()
    if not entries:
        raise ValueError(f"{source}: 没有清单数据")
    return entries


def load_inventory(docs: Path) -> dict[str, list[Entry]]:
    """Load all three files first so filters cannot hide duplicate IDs."""
    result = {}
    seen = {}
    for kind, relative in FILES.items():
        path = Path(docs) / relative
        result[kind] = parse_inventory(path.read_text(encoding="utf-8-sig"), kind, path, seen=seen)
    return result


def expected_rows(inventory, *, dev=False, physics=False):
    """Build comparable ID -> (label, module or menu path) maps for this run."""
    operators = {}
    for row in inventory["operators"]:
        if not dev and "开发版" in row.group:
            continue
        if not physics and "独立扩展" in row.group:
            continue
        operators[row.id] = (row.label, row.group.removesuffix(" · 开发版"))
    nodes = {row.id: (row.label, row.group) for row in inventory["nodes"]}
    if physics:
        nodes.update((row.id, (row.label, row.group)) for row in inventory["physics"])
    return operators, nodes
