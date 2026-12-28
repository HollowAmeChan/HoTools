"""A release skill must still work when its folder is copied out on its own."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools" / "manual")]
try:
    import build_skills as builder
    from check import inspect
finally:
    del sys.path[:2]


class SkillsReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.work = Path(work.name)
        cls.output = cls.work / "HoTools-Skills-v123.zip"
        builder.build_skills(ROOT, cls.output, "example/HoTools", "v123", "a" * 40)

    def test_links_metadata_and_no_private_resources(self):
        with ZipFile(self.output) as archive:
            self.assertIsNone(archive.testzip())
            names = set(archive.namelist())
            meta = json.loads(archive.read("manifest.json"))
            self.assertEqual(meta["schemaVersion"], 1)
            self.assertEqual(meta["tag"], "v123")
            self.assertEqual(meta["commit"], "a" * 40)
            self.assertEqual(meta["repository"], "example/HoTools")
            self.assertIn("hotools-reference/Documentation~/LICENSE", names)
            self.assertIn("ho-face-rig/assets/review.html", names)
            self.assertIn("ho-face-rig/references/面捕参考库/README.md", names)
            self.assertFalse(any("/本机/" in n or "/tests/" in n or "/images/" in n for n in names))
            for item in meta["skills"]:
                self.assertEqual(item["path"], item["name"] + "/SKILL.md")
                self.assertIn(item["path"], names)
                self.assertTrue(item["description"])
            pages = {n: archive.read(n).decode() for n in names if n.endswith(".md")}
            issues, _ = inspect(names, pages)
            self.assertEqual(issues, [])
            for item in meta["skills"]:
                prefix = item["name"] + "/"
                own = {n for n in names if n.startswith(prefix)}
                issues, _ = inspect(own, {n: pages[n] for n in own if n in pages})
                self.assertEqual(issues, [], item["name"])
            self.assertIn("https://github.com/example/HoTools/blob/" + "a" * 40, pages["hotools-reference/SKILL.md"])
            for path in names:
                if path.endswith(".py"):
                    compile(archive.read(path), path, "exec")

    def installed(self, skill):
        project = self.work / skill / ".agents" / "skills"
        with ZipFile(self.output) as archive:
            archive.extractall(project, [p for p in archive.namelist() if p.startswith(skill + "/")])
        return project / skill

    def test_lookup_in_project_without_checkout(self):
        folder = self.installed("hotools-reference")
        data = subprocess.check_output(
            [sys.executable, "-B", "-X", "utf8", "tools/manual/lookup.py", "bpy.ops.ho.mesh_flatten()", "--json", "-n", "1"],
            cwd=folder,
        )
        hit = json.loads(data)[0]
        self.assertEqual(hit["id"], "ho.mesh_flatten")
        self.assertTrue((folder / hit["path"].split("#")[0]).is_file())

    def test_face_capture_in_project_without_checkout(self):
        folder = self.installed("ho-face-rig")
        source = self.work / "sample.csv"
        source.write_text("time,jawOpen\n0,0\n0.033333,0.7\n", encoding="utf-8")
        dest = self.work / "take"
        subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(folder / "scripts/prepare_capture.py"), str(source),
             str(dest), "--kind", "test", "--fps", "30"], check=True, cwd=self.work, stdout=subprocess.PIPE,
        )
        self.assertTrue((dest / "quality.json").is_file())
        self.assertEqual(len((dest / "timeline.csv").read_text(encoding="utf-8-sig").splitlines()), 3)

    def test_exclusions_apply_even_to_tracked_files(self):
        for path in ("references/面捕参考库/本机/index.md", "references/面捕参考库/user.md", "references/hidden.blend",
                     "assets/recording.csv", "scripts/__pycache__/test.py", "scripts/.env", "tests/test.py"):
            self.assertIsNone(builder.destination(".agents/skills/ho-face-rig/" + path))
        self.assertTrue(builder.PRIVATE.search(r"C:\Users\name\local"))
        with self.assertRaises(ValueError):
            builder.skill_meta("sample", "---\nname: other\ndescription: sample\n---\n")


if __name__ == "__main__":
    unittest.main()
