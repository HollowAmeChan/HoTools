"""Local synthetic tests for the review shelf. No installed models are needed."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import reference_shelf as shelf


class ShelfTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "面捕参考库"

    def test_status_does_not_create_data(self):
        with patch.object(shelf, "ENTRY", self.home / "missing"), patch.object(Path, "home", return_value=self.home):
            local = shelf.default_shelf()
            self.assertEqual(local, self.home / ".hotools" / "ho-face-rig" / "面捕参考库")
            self.assertFalse(shelf.status(local)["initialized"])
            self.assertFalse(local.exists())
            with self.assertRaises(ValueError):
                shelf.lookup(local, "M03")
            self.assertFalse(local.exists())

    def test_optional_comparison_pages_are_local(self):
        root = shelf.init(self.root)
        self.assertEqual(shelf.status(root)["comparisons"], [])
        one = root / "results" / "对比同帧.html"
        one.write_text("<html></html>", encoding="utf-8")
        (one.parent / "临时页.html").write_text("ignored", encoding="utf-8")
        self.assertEqual(shelf.status(root)["comparisons"], [str(one)])

    def test_recordings_are_separate_and_report_missing_media(self):
        root = shelf.init(self.root)
        folder = root / "results" / "一段口部"
        folder.mkdir()
        page = folder / "口型同帧对照.html"
        page.write_text("viewer", encoding="utf-8")
        self.assertEqual(shelf.status(root)["recorded_comparisons"],
                         [{"viewer": str(page), "media": None}])
        clip = folder / "单帧对照数据.mp4"
        clip.write_bytes(b"placeholder")
        self.assertEqual(shelf.status(root)["recorded_comparisons"],
                         [{"viewer": str(page), "media": str(clip)}])
        self.assertEqual(shelf.status(root)["comparisons"], [])

    def test_inventory_and_no_overwrite(self):
        path = shelf.init(self.root)
        note = path / "使用说明.txt"
        note.write_text("用户内容", encoding="utf-8")
        sample = path / "models" / "测试" / "head.fbx"
        sample.parent.mkdir()
        sample.write_bytes(b"synthetic")
        sample.with_suffix(".py").write_bytes(b"ignored")
        self.assertEqual(shelf.init(path), path)
        self.assertEqual(note.read_text(encoding="utf-8"), "用户内容")
        self.assertEqual(shelf.inventory(path, True), [{
            "file": "models/测试/head.fbx", "bytes": 9,
            "sha256": hashlib.sha256(b"synthetic").hexdigest(),
        }])

    def test_repository_and_nested_redirect_are_rejected(self):
        repo = self.home / "repo"
        repo.mkdir()
        (repo / ".git").write_text("gitdir: elsewhere", encoding="utf-8")
        with self.assertRaises(ValueError):
            shelf.init(repo / "data")
        root = shelf.init(self.root)
        (root / "profiles" / ".git").mkdir()
        with self.assertRaises(ValueError):
            shelf.status(root)
        with self.assertRaises(ValueError):
            shelf.local_file(root, "results", "..", "使用说明.txt")

    def test_read_case_including_missing_mapping(self):
        root = shelf.init(self.root)
        results = root / "results"
        data = {
            "M03": {"label": "等量闭唇", "intent": {"mouthClose": .65},
                    "targets": {"A": {"weights": {"mouthClose": .65}},
                                "B": {"mode": "unsupported", "reason": "缺失"}}},
        }
        for name, payload in (("动作与权重", data), ("机位索引", {"M03": ["mouth"]}),
                              ("对照清单", {"models": {"A": {"role": "原生键"}}})):
            (results / (name + ".json")).write_text(json.dumps(payload), encoding="utf-8")
        img = results / "frames" / "A" / "M03_mouth.png"
        img.parent.mkdir(parents=True)
        img.touch()
        with patch.object(shelf, "ENTRY", root):
            self.assertEqual(shelf.default_shelf(), root)
            self.assertEqual(shelf.status(root)["models"], {"A": "原生键"})
            case = shelf.lookup(root, "m03")
        self.assertEqual(case["kind"], "synthetic")
        self.assertEqual(case["images"], {"A": {"mouth": str(img)}})
        self.assertEqual(case["targets"]["B"]["mode"], "unsupported")
        with self.assertRaises(ValueError):
            shelf.lookup(root, "F123456")


if __name__ == "__main__":
    unittest.main()
