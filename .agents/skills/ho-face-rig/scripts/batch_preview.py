"""Pack square PNG pose renders and install exact Blender asset previews.

Python + NumPy + FFmpeg for packing. Installation and verification work in
Blender without FFmpeg. No project paths, model data, catalog IDs or live UI.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

import numpy as np

SIZE = 256
SCHEMA = "ho.face.preview/1"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def png(file):
    data = Path(file).read_bytes()
    require(data[:16] == b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" and
            data[-8:] == b"IEND\xaeB\x60\x82", "expected complete PNG")
    width, height = struct.unpack(">II", data[16:24])
    require(width == height and 1 <= width <= 8192, "square preview required")
    require(data[24] == 8 and data[25] in (2, 6), "expected 8-bit RGB or RGBA")
    require(b"acTL" not in data[:data.index(b"IDAT")], "animated PNG")
    return data, (width, data[25])


def convert(items, ffmpeg):
    # A single stream stays in one pixel format. Restart on size/format change.
    chunks = []
    first = 0
    while first < len(items):
        end = first+1
        while end < len(items) and items[end][1] == items[first][1]:
            end += 1
        cmd = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
               "-threads", "2", "-f", "image2pipe", "-c:v", "png", "-i", "pipe:0",
               "-vf", f"scale={SIZE}:{SIZE}:flags=lanczos,vflip", "-pix_fmt", "rgba",
               "-threads", "1", "-c:v", "rawvideo", "-f", "rawvideo", "pipe:1"]
        raw = subprocess.run(cmd, input=b"".join(x[0] for x in items[first:end]),
                             stdout=subprocess.PIPE, check=True).stdout
        require(len(raw) == 4*SIZE*SIZE*(end-first), "preview count mismatch")
        chunks.append(np.frombuffer(raw, dtype="<i4").reshape(-1, SIZE*SIZE))
        first = end
    return np.concatenate(chunks)


def pack(manifest, path, ffmpeg="ffmpeg", chunk=24):
    exe = shutil.which(ffmpeg)
    require(exe, "FFmpeg required for preview packing")
    require(sys.byteorder == "little" and 1 <= chunk <= 128, "packing configuration")
    path = Path(path)
    manifest = Path(manifest)
    require(path.suffix.lower() == ".npz" and not path.exists() and not path.is_symlink(),
            "new local .npz path required")
    require(not any((p/".git").exists() for p in path.resolve().parents), "keep previews outside Git")
    raw = manifest.read_bytes()
    rows = json.loads(raw.decode("utf-8-sig"))
    require(isinstance(rows, list) and rows, "nonempty manifest array")
    names = [r["name"] for r in rows]
    require(all(isinstance(s, str) and s.strip() for s in names) and
            len(set(names)) == len(names), "unique asset names")
    pixels = np.empty((len(rows), SIZE*SIZE), dtype="<i4")
    digests = []
    for i in range(0, len(rows), chunk):
        imgs = [png(manifest.parent/r["preview"]) for r in rows[i:i+chunk]]
        digests.extend(hashlib.sha256(data).hexdigest() for data, _ in imgs)
        pixels[i:i+len(imgs)] = convert(imgs, exe)
    with path.open("xb") as f:
        np.savez(f, schema=SCHEMA, names=np.asarray(names), pixels=pixels,
                 images=digests, manifest=hashlib.sha256(raw).hexdigest(),
                 packed=hashlib.sha256(pixels).hexdigest())
    return len(names)


class Bank:
    """Preflight exact PNGs and action names before touching a Blender object."""
    def __init__(self, path, manifest):
        manifest = Path(manifest)
        source = manifest.read_bytes()
        rows = json.loads(source.decode("utf-8-sig"))
        with np.load(path, allow_pickle=False) as f:
            require(sys.byteorder == "little" and f["schema"].item() == SCHEMA, "wrong archive")
            require(f["manifest"].item() == hashlib.sha256(source).hexdigest(), "manifest changed")
            names = f["names"].tolist()
            require(len(set(names)) == len(rows) and names == [r["name"] for r in rows],
                    "action order changed")
            require(f["images"].tolist() == [sha(manifest.parent/r["preview"]) for r in rows],
                    "source PNG changed")
            values = f["pixels"]
            require(values.dtype == np.dtype("<i4") and values.shape == (len(rows), SIZE*SIZE)
                    and hashlib.sha256(values).hexdigest() == f["packed"].item(), "pixel data mismatch")
        self.data = dict(zip(names, values))

    def set(self, action):
        raw = self.data[action.name]
        p = action.preview_ensure()
        p.image_size = (SIZE, SIZE)
        p.image_pixels = raw.tolist()
        self.verify(action)

    def verify(self, action):
        p = action.preview
        require(p and tuple(p.image_size) == (SIZE, SIZE) and
                np.array_equal(np.asarray(p.image_pixels, dtype=np.int32), self.data[action.name]),
                "preview mismatch for " + action.name)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--chunk", type=int, default=24)
    a = p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None)
    print("PREVIEWS", pack(a.manifest, a.out, a.ffmpeg, a.chunk))


if __name__ == "__main__":
    main()
