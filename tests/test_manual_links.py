"""Coverage for the GitHub Markdown graph and offline lookup."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "manual"))
try:
    from check import DOCS, inspect
    from lookup import search
finally:
    sys.path.pop(0)


class ManualLinks(unittest.TestCase):
    def test_encoded_paths_and_explicit_fragments(self):
        pages = {
            DOCS + "index.md": "# 首页\n[查表](表%20A.md#ho.mesh_flatten)\n[跳转](#首页)",
            DOCS + "表 A.md": '# 表\n<a name="ho.mesh_flatten"></a>平化\n'
                             '[![图](images/x.gif)](images/x.gif?raw=true)',
        }
        self.assertEqual(inspect(set(pages) | {DOCS + "images/x.gif"}, pages), ([], 4))

    def test_finds_broken_links_case_mismatch_and_orphans(self):
        pages = {
            DOCS + "index.md": "# 目录\n[误](#空)\n[缺](abc.md)\n`[样例](ignored.md)`",
            DOCS + "ABC.md": "# 孤页",
        }
        issues, count = inspect(set(pages), pages)
        self.assertEqual(count, 2)
        self.assertEqual(len(issues), 3)
        self.assertIn("missing anchor", issues[0])
        self.assertIn("missing destination", issues[1])
        self.assertIn("not reachable", issues[2])

    def test_old_site_links_and_wiki_syntax_fail(self):
        pages = {DOCS + "index.md": "# 首页\n[[目录]]\n[旧地址](https://hollowamechan.github.io/HotoolsDoc-Quartz/)"}
        self.assertEqual(len(inspect(set(pages), pages)[0]), 2)


class ManualLookup(unittest.TestCase):
    def test_registered_ids_resolve_to_rows(self):
        for term in ("bpy.ops.ho.mesh_flatten()", "HO_OmniNode_GroupNode", "HO_OmniNode_physicsObjectScope"):
            with self.subTest(term=term):
                key = term.removeprefix("bpy.ops.").removesuffix("()")
                result = search(term, 1)[0]
                self.assertTrue(result["path"].endswith("#" + key.lower()))
                self.assertEqual(result["id"], key)

    def test_user_terms_find_reference_not_search_instructions(self):
        self.assertIn("形态键镜像", search("Shape Key 镜像", 1)[0]["title"])
        self.assertIn("填充选择", search("Ctrl + Shift + RMB", 1)[0]["text"])

    def test_blank_or_unknown_term(self):
        self.assertFalse(search("   "))
        self.assertFalse(search("ho.not_an_operator_123456()"))


if __name__ == "__main__":
    unittest.main()
