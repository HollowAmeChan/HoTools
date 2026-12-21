"""Install and enable a release ZIP inside an isolated Blender user directory."""

from __future__ import annotations

import argparse
import csv
import os
from pathlib import Path
import sys
import traceback

import bpy


def parse_args() -> argparse.Namespace:
    arguments = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip_path", type=Path)
    parser.add_argument("abi", choices=("py311", "py313"))
    return parser.parse_args(arguments)


def verify(zip_path: Path, abi: str) -> None:
    expected_version = {"py311": (3, 11), "py313": (3, 13)}[abi]
    if sys.version_info[:2] != expected_version:
        raise RuntimeError(
            f"Expected Python {expected_version}, found {sys.version_info[:2]}"
        )

    result = bpy.ops.preferences.addon_install(filepath=str(zip_path), overwrite=True)
    if "FINISHED" not in result:
        raise RuntimeError(f"Addon installation failed: {result}")
    result = bpy.ops.preferences.addon_enable(module="HoTools")
    if "FINISHED" not in result:
        raise RuntimeError(f"Addon enable failed: {result}")

    import HoTools
    from HoTools.ShapekeyTools import shapekey_catalog
    import cffi
    from PIL import Image
    import hotools_native
    import pyoidn

    # hotools_native 必须是“本体瘦身版”：只提供 PropertyCurve 采样内核，
    # 不含物理世界符号（物理模块已拆分为 hotools_physics，由扩展自持）。
    for symbol in (
        "sample_property_float_curve",
        "sample_property_color_curve",
    ):
        if not callable(getattr(hotools_native, symbol, None)):
            raise RuntimeError(f"hotools_native missing core symbol: {symbol}")
    for physics_only in ("mc2_domain_cpu_v1_create", "mesh_xpbd_create_context_v1"):
        if hasattr(hotools_native, physics_only):
            raise RuntimeError(
                f"release hotools_native must not ship physics symbol: {physics_only}"
            )

    addon_root = Path(HoTools.__file__).resolve().parent
    from HoTools.BoneTools import HumanoidDebug
    if HumanoidDebug._clip_list():
        raise RuntimeError("Main plugin ZIP must not include optional animations")
    for operator in (
        "humanoid_pack_download", "humanoid_pack_import",
        "humanoid_pack_remove", "humanoid_pack_cancel",
    ):
        getattr(bpy.ops.ho, operator).get_rna_type()
    metadata = HoTools.updater.read_version_info()
    if not str(metadata.get("animation_pack_asset", "")).startswith(
        "HoTools-Humanoid-Animations-"
    ):
        raise RuntimeError("Release metadata must identify the optional animation ZIP")
    other_abi = "py313" if abi == "py311" else "py311"
    if (addon_root / "_Lib" / other_abi).exists():
        raise RuntimeError(f"Installed ZIP leaked {other_abi}")

    catalog_count = sum(
        len(shapekey_catalog.get_standard_specs(info.identifier))
        for info in shapekey_catalog.list_standards()
    )
    # MMD is a curated list. Compare the installed rows (including aliases,
    # metadata and order) with the release checkout, independent of line endings.
    source = Path(__file__).resolve().parents[1] / "ShapekeyTools" / "shapekey_catalog.csv"
    installed = Path(shapekey_catalog.get_catalog_path()).resolve()
    if not installed.is_relative_to(addon_root):
        raise RuntimeError("The loaded shape key catalog is outside the installed add-on")
    with source.open(encoding="utf-8-sig") as original, installed.open(encoding="utf-8-sig") as copy:
        expected_rows = list(csv.reader(original, strict=True))
        if list(csv.reader(copy, strict=True)) != expected_rows:
            raise RuntimeError("Installed shape key catalog differs from the release source")
    if catalog_count != len(expected_rows) - 1:
        raise RuntimeError(
            f"Installed catalog indexed {catalog_count} rows, expected {len(expected_rows)-1}"
        )

    from HoTools.HoFace import launch, poses
    arkit_names = {spec.name for spec in shapekey_catalog.get_standard_specs("ARKIT")}
    if len(arkit_names) != 52 or arkit_names != set(poses.KEYS):
        raise RuntimeError("Installed HoFace outputs do not match the ARKit catalog")
    for operator in (
        "hoface_studio", "hoface_preview", "hoface_book", "hoface_record", "hoface_bake",
        "hoface_apply", "hoface_add_pose", "hoface_remove_pose", "hoface_move_pose",
        "hoface_rename", "hoface_controls", "hoface_remove_target",
    ):
        getattr(bpy.ops.ho, operator).get_rna_type()
    runtime_files = {p.name for p in launch.RUNTIME.iterdir() if p.is_file()}
    if runtime_files != set(launch.FILES):
        raise RuntimeError(f"Incomplete or unexpected HoFace preview runtime: {runtime_files}")

    device = pyoidn.Device()
    device.commit()
    print(
        "HOTOOLS_RELEASE_INSTALL_OK",
        bpy.app.version_string,
        abi,
        Image.__version__,
        cffi.__version__,
        type(device).__name__,
        hotools_native.__name__,
        catalog_count,
    )
    bpy.ops.wm.quit_blender()


def main() -> None:
    args = parse_args()
    verify(args.zip_path.resolve(), args.abi)


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        traceback.print_exc()
        os._exit(1)
