"""Compare Documentation~ with an explicitly selected HoTools in a fresh Blender.

blender --background --factory-startup --disable-autoexec --offline-mode
    --python-exit-code 1 --python tools/manual/check_blender.py -- --addon PATH

The optional --dev and --physics switches select the corresponding reference rows.
Nothing is saved to disk. Operators and node graphs are never executed by the probe.
"""

import argparse
from importlib.util import find_spec
from pathlib import Path
import sys
from types import SimpleNamespace


# The manual groups related tools by task. Start with the most specific module
# and fall back to a parent package, except where one module serves two topics.
_MODULE_GROUPS = {
    "HoTools": "配置与键位",
    "updater": "配置与键位",
    "exIcon": "配置与键位",
    "HoPie": "配置与键位",
    "HoTab": "配置与键位",
    "ProjectTools.application": "配置与键位",
    "ProjectTools.visibility": "物体与修改器",
    "ObjectTools": "物体与修改器",
    "ModifierTools": "物体与修改器",
    "MeshTools.view": "物体与修改器",
    "HoPie.HoMainPie": "网格与曲线",
    "MeshTools": "网格与曲线",
    "CurveTools": "网格与曲线",
    "VertexColorTools": "颜色与属性",
    "AttributeTools": "颜色与属性",
    "UvTools": "UV 与图像",
    "UvTools.baker": "烘焙与贴图",
    "UvTools.RTbaker": "烘焙与贴图",
    "VertexGroupTools": "顶点组与权重",
    "ShapekeyTools": "形态键与变基",
    "BoneTools": "骨架与姿态",
    "BoneTools.HumanoidDebug": "人型与动画调试",
    "BoneTools.boneHumanoid": "人型与动画调试",
    "BoneTools.boneTPose": "人型与动画调试",
    "BoneTools.arpAssembly": "人型与动画调试",
    "BoneTools.boneProperty": "辅助骨与约束",
    "BoneTools.hoAux": "辅助骨与约束",
    "BoneTools.auxBone": "辅助骨与约束",
    "RigConstraints": "辅助骨与约束",
    "BoneTools.boneRename": "命名与映射",
    "NameMapping": "命名与映射",
    "Rbf": "RBF 与修型",
    "HoFace": "表情与面捕",
    "HoBody": "全身动捕 · HoBody",
    "AnimationTools": "动作与刚体",
    "ModTools": "Mod 与资源",
    "Checker": "检查与调试",
    "Exporter": "导出与交付",
    "OmniNode": "OmniNode 与扩展管理",
    "OmniNode.PhysicsWorld": "Physics World · 独立扩展",
}
_OPERATOR_GROUPS = {
    "ho.main_pie_separate_loose": "物体与修改器",
    "ho.apply_showing_modifiers_keepshapekeys": "物体与修改器",
    "ho.apply_armature_modifiers_keepshapekeys": "物体与修改器",
    "ho.omninode_toggle_extension": "OmniNode 与扩展管理",
}


def operator_group(key, module):
    if key in _OPERATOR_GROUPS:
        return _OPERATOR_GROUPS[key]
    path = module.removeprefix("HoTools.")
    while path:
        if path in _MODULE_GROUPS:
            return _MODULE_GROUPS[path]
        path = path.rpartition(".")[0]
    return f"未知模块 {module}"


def operator_rows(bpy):
    rows = {}
    for namespace in ("ho", "hoaux", "hotools"):
        module = getattr(bpy.ops, namespace)
        for name in dir(module):
            key = f"{namespace}.{name}"
            rna = getattr(module, name).get_rna_type()
            cls = bpy.types.Operator.bl_rna_get_subclass_py(rna.identifier)
            if cls is None or cls.bl_idname != key or key in rows:
                raise RuntimeError(f"操作注册异常 {key} ({rna.identifier})")
            label = cls.bl_label.strip()
            if "INTERNAL" in getattr(cls, "bl_options", ()):
                label += " · 内部"
            rows[key] = (label, operator_group(key, cls.__module__))
    return rows


def node_rows(bpy, registry):
    import nodeitems_utils

    categories = nodeitems_utils._node_categories[registry.TREE_ID][0]
    menus = {c.bl_idname: c for c in registry._registered_menu_classes}
    classes = registry.iter_registered_node_classes()
    registered = {c.bl_idname for c in classes}
    if len(registered) != len(classes):
        raise RuntimeError("节点注册表存在重复 bl_idname")
    items = []

    class MenuProbe:
        """Run menu draw callbacks to recover their actual labels and nested paths."""

        def __init__(self, trail):
            self.trail = trail

        def column(self, **_):
            return self

        def menu(self, identifier, **_):
            menu = menus[identifier]
            layout = MenuProbe((*self.trail, menu.bl_label))
            menu.draw(SimpleNamespace(layout=layout), bpy.context)

        def operator(self, operator, **options):
            if operator != "node.add_node":
                raise RuntimeError(f"需检查新的菜单操作 {operator}")
            entry = SimpleNamespace(path=" → ".join(self.trail), name=options["text"])
            items.append(entry)
            return entry

    for category in categories:
        if category.poll(bpy.context):
            for entry in category.items(bpy.context):
                entry.draw(entry, MenuProbe((category.name,)), bpy.context)
    rows = {}
    for item in items:
        if item.type in rows:
            raise RuntimeError(f"添加菜单重复列出 {item.type}")
        rows[item.type] = (item.name, item.path)
    if registered != rows.keys():
        raise RuntimeError(
            f"节点注册表与菜单不一致。仅注册 {sorted(registered - rows.keys())}，"
            f"仅菜单 {sorted(rows.keys() - registered)}"
        )
    for key in rows:
        tree = bpy.data.node_groups.new("HoTools reference probe", "OmniNodeTree")
        try:
            node = tree.nodes.new(key)
            if node.bl_idname != key:
                raise RuntimeError(f"节点类型异常 {key} → {node.bl_idname}")
        finally:
            bpy.data.node_groups.remove(tree)
    return rows


def diff(title, expected, actual):
    problems = []
    for key in sorted(actual.keys() - expected.keys()):
        problems.append(f"+ {key}  {actual[key]}")
    for key in sorted(expected.keys() - actual.keys()):
        problems.append(f"- {key}  {expected[key]}")
    for key in sorted(actual.keys() & expected.keys()):
        if expected[key] != actual[key]:
            problems.append(f"~ {key}  {expected[key]} → {actual[key]}")
    print(f"{title}  文档 {len(expected)} / Blender {len(actual)} / 差异 {len(problems)}")
    for problem in problems:
        print(problem)
    return len(problems)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--addon", type=Path, required=True, help="含 __init__.py 的 HoTools 包目录")
    parser.add_argument("--dev", action="store_true", help="纳入开发版操作")
    parser.add_argument("--physics", action="store_true", help="核对已安装的独立物理世界扩展")
    separator = sys.argv.index("--") if "--" in sys.argv else len(sys.argv)
    args = parser.parse_args(sys.argv[separator + 1:])

    import addon_utils
    import bpy

    if not bpy.app.background or "--factory-startup" not in sys.argv[:separator]:
        raise RuntimeError("请使用单独的 Blender 后台进程并传入 --factory-startup")
    root = args.addon.resolve()
    if root.name != "HoTools" or not (root / "__init__.py").is_file():
        raise RuntimeError(f"需要指向含 __init__.py 的 HoTools 目录，当前为 {root}")

    sys.dont_write_bytecode = True
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))
    from inventory import expected_rows, load_inventory

    inventory = load_inventory(here.parents[1] / "Documentation~")
    ops, nodes = expected_rows(inventory, dev=args.dev, physics=args.physics)
    sys.path.insert(0, str(root.parent))
    spec = find_spec("HoTools")
    if not spec or not spec.origin or Path(spec.origin).resolve().parent != root:
        raise RuntimeError("HoTools 导入路径不匹配，请核对插件目录")
    plugin = addon_utils.enable("HoTools", default_set=True, persistent=False)
    if not plugin:
        raise RuntimeError("HoTools 启用失败，请检查 Blender 版本与插件依赖")
    try:
        if Path(plugin.__file__).resolve().parent != root:
            raise RuntimeError("加载了另一份 HoTools，请核对插件目录")
        print(f"Blender {bpy.app.version_string} / {root}")
        prefs = bpy.context.preferences.addons["HoTools"].preferences
        prefs.hoTools_enableObjectModePie = True
        # Set extension selection before startup registration. The UI toggle alone
        # defers a menu refresh and does not initialize a fresh node tree.
        if not args.physics:
            prefs.hoTools_omninode_disabled_extensions = "PhysicsWorld"
        plugin._sync_omninode_registration(bpy.context, True)
        registry = plugin.OmniNode.OmniNodeRegister
        changes = diff("操作", ops, operator_rows(bpy))
        changes += diff("节点", nodes, node_rows(bpy, registry))
    finally:
        addon_utils.disable("HoTools", default_set=True)
    if changes:
        raise RuntimeError(f"检测到 {changes} 项差异，请核对插件、扩展与文档")
    print("HoTools 操作标识、分组、内部状态、标签、菜单路径和节点创建均一致。")


if __name__ == "__main__":
    main()
