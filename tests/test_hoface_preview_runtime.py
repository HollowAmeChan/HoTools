"""Exercise the compiled preview offscreen with a synthetic rig and no local models."""
import ast
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
try:
    from build_release_zip import PREVIEW_FILES
finally:
    sys.path.pop(0)


def pose_labels():
    # Read the Blender-side protocol without importing bpy or evaluating addon code.
    module = ast.parse((ROOT / "HoFace/poses.py").read_text(encoding="utf-8"))
    values = {}
    for item in module.body:
        if isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name):
            name = item.targets[0].id
            if name in ("KEYS", "LABELS"):
                literal, = (n.value for n in ast.walk(item.value)
                            if isinstance(n, ast.Constant) and isinstance(n.value, str))
                values[name] = literal.split()
    return values["KEYS"], values["LABELS"]


def fixture(directory: Path, rig: str) -> None:
    keys, labels = pose_labels()
    smile, jaw = keys.index("mouthSmileLeft"), keys.index("jawOpen")
    tags = [dict(id=f"t{i}", title=labels[k], group="测试", take="DEMO", frame=i, row=i)
            for i, k in enumerate((smile, jaw), 1)]
    data = dict(keys=keys, names=labels, mute=[], takes=[dict(id="DEMO", count=3)],
                tags=tags, component={"P": "三角形"}, version={"P": "v1"},
                rig={"P": rig}, hasBaked=True)
    (directory / "bank.json").write_text(json.dumps(data), encoding="utf-8")
    with (directory / "samples.bin").open("wb") as stream:
        for i, channel in enumerate((-1, smile, jaw)):
            stream.write(struct.pack("<ii52f", i, 1, *(float(j == channel) for j in range(52))))

    header = struct.pack("<5if3i6f", 3, 1, 1, 1, 0, 80, 0, 1, 2, 0, 0, 1, 0, .5, 1)
    texture = bytes((80, 152, 237, 255)) * 2
    base = struct.pack("<9f", -6, -4, 0, 6, -4, 0, 0, 6, 0)
    poses = [0.] * (52 * 9)
    poses[smile * 9 + 1] = 2.
    poses[jaw * 9 + 4] = -2.
    delta = struct.pack("<468f", *poses)
    (directory / "P.bin").write_bytes(header + texture + base + delta * 2 + base + delta)
    (directory / "baked.bin").write_bytes(delta)
    poses[smile * 9 + 1] += 1.
    (directory / "bank.bin").write_bytes(struct.pack("<468f", *poses))


def smoke(executable: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="hoface-") as temp:
        session = Path(temp).resolve()
        # Mirror HoFace.launch.preview_exe. The installed files must stay unlocked.
        viewer = session / "viewer"
        viewer.mkdir()
        for name in PREVIEW_FILES:
            shutil.copyfile(executable.parent / name, viewer / name)
        executable = viewer / executable.name
        fixture(session, "fixture")
        for rig in ("fixture", "foreign"):
            state = dict(actor="P", rig=rig, key=37, seq=1, done=0, dirty=True,
                         status="测试", tick=time.time(), bakedSeq=3)
            (session / "state.json").write_text(json.dumps(state), encoding="utf-8")
            log = session / "smoke.log"
            log.unlink(missing_ok=True)
            result = subprocess.run([str(executable), "--smoke", str(session)],
                                    cwd=viewer, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW,
                                    capture_output=True, encoding="utf-8", errors="replace")
            details = (f"returncode={result.returncode} stdout={result.stdout!r} "
                       f"stderr={result.stderr!r}")
            if not log.is_file():
                raise AssertionError(f"No smoke.log produced. {details}")
            message = log.read_text(encoding="utf-8").strip()
            if rig == "fixture":
                if result.returncode or not message.startswith("PASS ") or (
                    "changed=1" not in message or "bakedSeq=3" not in message
                ):
                    raise AssertionError(f"{message} {details}")
                if not (session / "smoke.png").read_bytes().startswith(b"\x89PNG"):
                    raise AssertionError("Preview did not render a PNG")
            elif not result.returncode or "骨架" not in message:
                raise AssertionError(f"Foreign pose bank was not rejected: {message} {details}")
            if (session / "request.json").exists():
                raise AssertionError("Offscreen preview sent an editing request")
            print(message if rig == "fixture" else "PASS foreign rig rejected")


if __name__ == "__main__":
    smoke(Path(sys.argv[1]).resolve())
