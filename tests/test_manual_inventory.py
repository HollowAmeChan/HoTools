"""Run with ordinary Python. No Blender installation or generated site needed."""

from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "manual"))
try:
    import check_blender
    from inventory import Entry, FILES, expected_rows, load_inventory, parse_inventory
finally:
    sys.path.pop(0)


OPS = """# 操作索引

## 配置与键位

| 注册名称 | bl_idname | 功能参考 |
| --- | --- | --- |
| <a name="ho.hopie_action"></a>HoPie 操作 · 内部 | `ho.hopie_action` | [HoPie](快捷键与饼菜单.md) |
"""
NODES = """# 内置节点清单

## 自定义 → 示例 → 数学

[相关接口](接口.md)

| 菜单名称 | bl_idname | 作用 |
| :--- | --- | ---: |
| 创建UV层 | `HO_OmniNode_UV` | 创建层 |
| <a name="ho_omninode_uv"></a>创建UV层 | `HO_OmniNode_uv` | 返回引用 |
"""


class InventoryTests(unittest.TestCase):
    def test_operator_label_link_and_optional_anchor(self):
        expected = Entry("ho.hopie_action", "HoPie 操作 · 内部", "配置与键位", "HoPie")
        self.assertEqual(parse_inventory(OPS, "operators"), [expected])
        plain = OPS.replace('<a name="ho.hopie_action"></a>', "")
        self.assertEqual(parse_inventory(plain, "operators"), [expected])

    def test_case_sensitive_keys_same_labels_and_nested_path(self):
        rows = parse_inventory(NODES.replace("返回引用", r"输入 \| 输出"), "nodes")
        self.assertEqual([r.id for r in rows], ["HO_OmniNode_UV", "HO_OmniNode_uv"])
        self.assertEqual(rows[1][1:], ("创建UV层", "自定义 → 示例 → 数学", "输入 | 输出"))

    def test_github_anchor_lowercase_preserves_blender_id(self):
        page = NODES.replace("`HO_OmniNode_uv`", "[`HO_OmniNode_uv`](#ho_omninode_uv)")
        self.assertEqual(parse_inventory(page, "nodes")[1].id, "HO_OmniNode_uv")
        with self.assertRaisesRegex(ValueError, "行链接"):
            parse_inventory(page.replace("#ho_omninode_uv", "#wrong"), "nodes")

    def test_invalid_rows_report_source_and_line(self):
        for bad in (
            OPS.replace("## 配置与键位", ""),
            OPS.replace("ho.hopie_action", "bpy.ops.ho.hopie_action"),
            OPS.replace("ho.hopie_action", "ho.wrong_anchor", 1),
            OPS.replace("[HoPie](快捷键与饼菜单.md)", ""),
            OPS.replace("[HoPie](快捷键与饼菜单.md)", r"[[快捷键与饼菜单\|HoPie]]"),
            OPS.replace("HoPie 操作 · 内部", ""),
            OPS.replace("bl_idname", "ID"),
            OPS.replace("---", "bad"),
            OPS + "## 空分组\n",
            OPS + OPS.splitlines()[-1],
            OPS + OPS.splitlines()[-1][1:],
            OPS + "\n" + "\n".join(OPS.splitlines()[-3:-1]),
        ):
            with self.subTest(text=bad), self.assertRaisesRegex(ValueError, r"ops\.md:\d+:"):
                parse_inventory(bad, "operators", "ops.md")

    def test_duplicate_across_node_lists_is_not_hidden_by_physics_filter(self):
        with tempfile.TemporaryDirectory() as temp:
            for kind, filename in FILES.items():
                path = Path(temp) / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(OPS if kind == "operators" else NODES, encoding="utf-8")
            duplicate = r"物理扩展节点清单\.md:\d+: 重复 bl_idname HO_OmniNode_UV.*内置节点清单\.md:\d+"
            with self.assertRaisesRegex(ValueError, duplicate):
                load_inventory(Path(temp))

    def test_selections_keep_metadata_and_independent_switches(self):
        data = {
            "operators": parse_inventory(OPS, "operators") + [
                Entry("hotools.new", "新操作", "某模块 · 开发版", "开发功能"),
                Entry("ho.extra", "物理操作", "Physics World · 独立扩展", "物理工具"),
            ],
            "nodes": parse_inventory(NODES, "nodes"),
            "physics": [Entry("HO_OmniNode_Ext", "调试", "物理世界调试", "调试快照")],
        }
        for dev, physics in ((False, False), (False, True), (True, False), (True, True)):
            with self.subTest(dev=dev, physics=physics):
                ops, nodes = expected_rows(data, dev=dev, physics=physics)
                self.assertEqual(ops["ho.hopie_action"], ("HoPie 操作 · 内部", "配置与键位"))
                self.assertEqual("hotools.new" in ops, dev)
                self.assertEqual("ho.extra" in ops, physics)
                self.assertEqual("HO_OmniNode_Ext" in nodes, physics)
                self.assertEqual(nodes["HO_OmniNode_uv"], ("创建UV层", "自定义 → 示例 → 数学"))

    def test_repository_inventory(self):
        data = load_inventory(ROOT / "Documentation~")
        ops, nodes = expected_rows(data, dev=True, physics=True)
        self.assertEqual(len(ops), len(data["operators"]))
        self.assertEqual(len(nodes), len(data["nodes"]) + len(data["physics"]))
        self.assertIn("ho.hopie_action", ops)
        self.assertIn("HO_OmniNode_GroupNode", nodes)


class BlenderProbeTests(unittest.TestCase):
    def test_internal_label_and_default_operator_options(self):
        operators = {
            "first": SimpleNamespace(bl_idname="ho.first", bl_label=" 名称 ", bl_options={"INTERNAL"}),
            "second": SimpleNamespace(bl_idname="ho.second", bl_label="名称"),
        }
        for op in operators.values():
            op.__module__ = "HoTools.HoPie"

        class Namespace(dict):
            def __dir__(self):
                return list(self)

            def __getattr__(self, key):
                return SimpleNamespace(get_rna_type=lambda: SimpleNamespace(identifier=key))

        bpy = SimpleNamespace(
            ops=SimpleNamespace(ho=Namespace(operators), hoaux=Namespace(), hotools=Namespace()),
            types=SimpleNamespace(Operator=SimpleNamespace(bl_rna_get_subclass_py=operators.get)),
        )
        self.assertEqual(check_blender.operator_rows(bpy), {
            "ho.first": ("名称 · 内部", "配置与键位"),
            "ho.second": ("名称", "配置与键位"),
        })

    def test_registration_groups(self):
        group = check_blender.operator_group
        self.assertEqual(group("ho.x", "HoTools.BoneTools.auxBone.copyRotation.operations"), "辅助骨与约束")
        self.assertEqual(group("ho.x", "HoTools.BoneTools.boneOperators"), "骨架与姿态")
        self.assertEqual(group("ho.main_pie_separate_loose", "HoTools.HoPie.HoMainPie"), "物体与修改器")

    def test_guard_before_enabling_any_addon(self):
        for background, flags in ((False, ["--factory-startup"]), (True, [])):
            bpy = SimpleNamespace(app=SimpleNamespace(background=background))
            argv = ["blender", *flags, "--", "--addon", str(ROOT)]
            with patch.dict(sys.modules, bpy=bpy, addon_utils=SimpleNamespace()), patch.object(sys, "argv", argv):
                with self.assertRaisesRegex(RuntimeError, "--factory-startup"):
                    check_blender.main()

    def test_reject_addon_parent_directory(self):
        bpy = SimpleNamespace(app=SimpleNamespace(background=True))
        argv = ["blender", "--factory-startup", "--", "--addon", str(ROOT.parent)]
        with patch.dict(sys.modules, bpy=bpy, addon_utils=SimpleNamespace()), patch.object(sys, "argv", argv):
            with self.assertRaisesRegex(RuntimeError, "__init__.py"):
                check_blender.main()


if __name__ == "__main__":
    unittest.main()
