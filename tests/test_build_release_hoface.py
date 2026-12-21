"""HoFace payloads are built once, verified per ABI and kept separate from local data."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
try:
    import build_hoface_preview as builder
    import build_release_zip as release
finally:
    sys.path.pop(0)


class HoFaceReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        self.zip = Path(tmp.name) / "install.zip"
        self.runtime = self.root / release.PREVIEW_RUNTIME
        self.receipt = self.runtime.with_suffix(".json")
        for name in [
            "__init__.py", "HoFace/__init__.py", "HoFace/poses.py",
            "version_info.json", "ShapekeyTools/shapekey_catalog.csv",
            "tools/build_hoface_preview.py",
        ]:
            self.write(name)
        self.write(".releaseignore", (ROOT / ".releaseignore").read_bytes())
        for path in release.preview_sources(ROOT):
            self.write(release.PREVIEW_SOURCE / path.name)
        self.source = self.write(release.PREVIEW_SOURCE / "UI.cs", b"line\n")
        for abi, tag in release.SUPPORTED_ABIS.items():
            for dep in [
                "PIL/__init__.py", "cffi/__init__.py", "pyoidn/__init__.py",
                f"_cffi_backend.{tag}.pyd", f"HotoolsPackage/hotools_native.{tag}.pyd",
            ]:
                self.write(f"_Lib/{abi}/{dep}")
        self.files = {name: name.encode("utf-8") for name in release.PREVIEW_FILES}
        for name, data in self.files.items():
            self.write(self.runtime / name, data)
        self.receipt.write_text(json.dumps({
            "source": release.preview_source_hash(self.root),
            "files": {k: hashlib.sha256(v).hexdigest() for k, v in self.files.items()},
        }), encoding="utf-8")

    def write(self, name, data=b"fixture"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_same_verified_payload_for_both_abis(self):
        self.source.write_bytes(b"line\r\n")
        for name in [
            "HoFace/capture.jsonl", "HoFace/private.pyc", "HoFace/face.blend",
            "HoFace/sessions/data.bin", "HoFace/local/code.py", "HoFace/refs/test.py",
            "HoFace/runtime/other/more.dll", "HoFace/runtime/win-x64/other.dll",
            "_native/HoFacePreview/bin/extra.exe",
        ]:
            self.write(name)
        prefix = "HoTools/HoFace/"
        for abi in release.SUPPORTED_ABIS:
            with self.subTest(abi=abi):
                release.build_zip(self.root, self.zip, abi)
                with zipfile.ZipFile(self.zip) as archive:
                    names = {s[len(prefix):] for s in archive.namelist() if s.startswith(prefix)}
                    self.assertEqual(names, {"__init__.py", "poses.py"} |
                                     {"runtime/win-x64/" + k for k in self.files})
                    for k, data in self.files.items():
                        self.assertEqual(archive.read(prefix + "runtime/win-x64/" + k), data)

    def test_stale_or_missing_build_is_rejected(self):
        self.source.write_bytes(b"different\n")
        with self.assertRaisesRegex(ValueError, "Outdated HoFace"):
            release.build_zip(self.root, self.zip, "py311")
        self.receipt.unlink()
        with self.assertRaisesRegex(ValueError, "Missing or unsafe"):
            release.build_zip(self.root, self.zip, "py313")
        self.assertFalse(self.zip.exists())

    def test_changed_or_missing_runtime_is_rejected(self):
        file = self.runtime / "toon.dll"
        file.write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            release.build_zip(self.root, self.zip, "py313")
        file.unlink()
        with self.assertRaisesRegex(ValueError, "Missing or unsafe"):
            release.build_zip(self.root, self.zip, "py311")
        self.assertFalse(self.zip.exists())

    def test_malformed_receipt_and_missing_module_do_not_bypass_checks(self):
        for value in ("null", "{", '{"files": []}'):
            self.receipt.write_text(value, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid HoFace preview receipt"):
                release.build_zip(self.root, self.zip, "py311")
        (self.root / "HoFace/__init__.py").unlink()
        with self.assertRaisesRegex(ValueError, "Missing target runtime file: HoFace"):
            release.build_zip(self.root, self.zip, "py311")
        self.assertFalse(self.zip.exists())

    def test_archive_rejects_extra_files(self):
        release.build_zip(self.root, self.zip, "py311")
        with zipfile.ZipFile(self.zip, "a") as archive:
            archive.writestr("HoTools/HoFace/runtime/win-x64/session.bin", b"local")
        with self.assertRaisesRegex(ValueError, "unexpected HoFace runtime"):
            release.validate_archive(self.zip, "py311")

    def test_locked_dll_does_not_leave_a_mixed_install(self):
        replacement = self.root / "fresh"
        for name in self.files:
            self.write(replacement / name, b"new")
        self.write("fresh.json", b"new receipt")
        move = os.replace

        def with_lock(src, dst):
            if Path(dst).name == "toon.dll":
                raise PermissionError("DLL is locked")
            move(src, dst)

        with patch.object(os, "replace", with_lock):
            with self.assertRaises(PermissionError):
                builder.install(replacement, self.runtime)
        release.load_preview(self.root, self.runtime)


if __name__ == "__main__":
    unittest.main()
