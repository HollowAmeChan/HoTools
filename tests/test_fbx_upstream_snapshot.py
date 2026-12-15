"""Keep upgrades reviewable: unchanged dependencies and explicit scoped patches."""

import ast
import hashlib
import json
from pathlib import Path
import unittest


PACKAGE = Path(__file__).resolve().parents[1] / "Exporter" / "FbxExporter"
HOOK = (
    "    # HoTools: always normalize the completed tree before encoding (see ../UPSTREAM.md).\n"
    "    from ..cleanup import optimize_fbx_tree\n"
    "    optimize_fbx_tree(root)\n\n"
)
EMPTY_PARENT_HOOK = (
    "\n        # HoTools: exported Empty grouping parents keep a real local transform (see ../UPSTREAM.md).\n"
    "        if ob_obj.parent and ob_obj.parent.type == 'EMPTY' and ob_obj.has_valid_parent(objects):\n"
    "            ob_obj.parented_to_armature = False\n"
)
REST_MODEL_HOOK = (
    "    # Humanoid animation FBXs keep the armature's model hierarchy at its rest\n"
    "    # transforms. The animation curves below still sample the evaluated pose.\n"
    "    use_rest_pose = ob_obj.is_bone and scene_data.settings.animation_bones_rest\n"
    "    loc, rot, scale, matrix, matrix_rot = ob_obj.fbx_object_tx(scene_data, rest=use_rest_pose)\n"
)
REST_SAMPLE_HOOK = (
    "    # HoTools: add a frame-zero rest sample while keeping all authored samples.\n"
    "    rest_at_zero = scene_data.settings.animation_rest_at_zero\n"
    "    if rest_at_zero:\n"
    "        rest_values = all_values[:, 0].copy()\n"
    "        for index, ob_obj in enumerate(animdata_ob):\n"
    "            if ob_obj.is_bone:\n"
    "                loc, rot, scale, _m, _mr = ob_obj.fbx_object_tx(\n"
    "                    scene_data, rest=True, rot_euler_compat=p_rots.get(ob_obj)\n"
    "                )\n"
    "                rest_values[index * 9:(index + 1) * 9] = (*loc, *rot, *scale)\n"
    "        all_values = np.column_stack((rest_values, all_values))\n"
    "        authored_times = ((currframes - f_start + 1.0) / fps * FBX_KTIME).astype(np.int64)\n"
    "        real_currframes = np.concatenate(([0], authored_times))\n"
)
HUMANOID_LOCATION_HOOK = (
    "    for (ob_obj, anims), ob_values in zip(animdata_ob.items(), per_ob_values):\n"
    "        # Split again into equal sized views of the location, rotation and scaling arrays.\n"
    "        loc_xyz, rot_xyz, sca_xyz = np.split(ob_values, 3)\n"
    "        # In-place convert from Blender rotation to FBX rotation.\n"
    "        np.rad2deg(rot_xyz, out=rot_xyz)\n"
    "\n"
    "        anim_loc, anim_rot, anim_scale = anims\n"
    "        human_bone = (\n"
    "            scene_data.settings.animation_humanoid_bones.get(ob_obj.bdata.name)\n"
    "            if ob_obj.is_bone else None\n"
    "        )\n"
    "        # Unity Humanoid carries Hips translation by default. Other mapped-bone\n"
    "        # position curves are discarded and can invalidate a copied Avatar.\n"
    "        if human_bone in (None, \"Hips\"):\n"
    "            anim_loc.set_keyframes(real_currframes, loc_xyz)\n"
    "            all_anims.append(anim_loc)\n"
    "        anim_rot.set_keyframes(real_currframes, rot_xyz)\n"
    "        anim_scale.set_keyframes(real_currframes, sca_xyz)\n"
    "        all_anims.extend((anim_rot, anim_scale))\n"
)
REST_RANGE_HOOK = (
    "    if rest_at_zero:\n"
    "        f_end = f_end - f_start + 1.0\n"
    "        f_start = 0.0\n"
    "    elif start_zero:\n"
)
GLOBAL_TAKE_HOOK = (
    "        add_anim(animations, animated, fbx_animations_do(\n"
    "            scene_data, None, scene.frame_start, scene.frame_end, scene_data.settings.animation_start_zero))\n"
)
ANIMATION_SETTINGS_HOOK = (
    "                bake_anim_force_startend_keying=True,\n"
    "                animation_bones_rest=False,\n"
    "                animation_rest_at_zero=False, animation_start_zero=False,\n"
    "                animation_humanoid_bones=None,\n"
)
SETTINGS_CONSTRUCTOR_HOOK = (
    "        bake_anim_step, bake_anim_simplify_factor, bake_anim_force_startend_keying, animation_bones_rest,\n"
    "        animation_rest_at_zero, animation_start_zero, dict(animation_humanoid_bones or {}),\n"
)
SETTINGS_FIELDS_HOOK = (
    "    \"animation_bones_rest\", \"animation_rest_at_zero\", \"animation_start_zero\", \"animation_humanoid_bones\",\n"
)


def restore_upstream_patches(source, patches):
    for modified, original in patches:
        if source.count(modified) != 1:
            raise AssertionError("A registered HoTools FBX patch is missing or duplicated")
        source = source.replace(modified, original)
    return source


class UpstreamSnapshotTests(unittest.TestCase):
    def test_dependencies_match_recorded_upstream_text(self):
        manifest = json.loads((PACKAGE / "upstream.json").read_text(encoding="utf-8"))
        for name, expected in manifest["upstream_lf_sha256"].items():
            if name in {"export_fbx_bin.py", "fbx_utils.py"}:
                continue
            with self.subTest(name=name):
                source = (PACKAGE / "_vendor" / name).read_text(encoding="utf-8")
                self.assertEqual(hashlib.sha256(source.encode("utf-8")).hexdigest(), expected)

    def test_exporter_diff_is_only_the_registered_patches(self):
        manifest = json.loads((PACKAGE / "upstream.json").read_text(encoding="utf-8"))
        source = (PACKAGE / "_vendor" / "export_fbx_bin.py").read_text(encoding="utf-8")
        self.assertEqual(source.count(HOOK), 1)
        self.assertEqual(source.count(EMPTY_PARENT_HOOK), 1)
        self.assertEqual(source.count(REST_MODEL_HOOK), 1)
        self.assertEqual(source.count(REST_SAMPLE_HOOK), 1)
        self.assertEqual(source.count(HUMANOID_LOCATION_HOOK), 1)
        self.assertEqual(source.count(REST_RANGE_HOOK), 1)
        self.assertEqual(source.count(ANIMATION_SETTINGS_HOOK), 1)
        self.assertEqual(source.count(SETTINGS_CONSTRUCTOR_HOOK), 1)
        restored = restore_upstream_patches(source, (
            (HOOK, ""),
            (EMPTY_PARENT_HOOK, ""),
            (REST_MODEL_HOOK, "    # Object transform info.\n    loc, rot, scale, matrix, matrix_rot = ob_obj.fbx_object_tx(scene_data)\n"),
            (REST_SAMPLE_HOOK, ""),
            (GLOBAL_TAKE_HOOK,
             "        add_anim(animations, animated, fbx_animations_do(scene_data, None, scene.frame_start, scene.frame_end, False))\n"),
            (HUMANOID_LOCATION_HOOK,
             "    for anims, ob_values in zip(animdata_ob.values(), per_ob_values):\n"
             "        # Split again into equal sized views of the location, rotation and scaling arrays.\n"
             "        loc_xyz, rot_xyz, sca_xyz = np.split(ob_values, 3)\n"
             "        # In-place convert from Blender rotation to FBX rotation.\n"
             "        np.rad2deg(rot_xyz, out=rot_xyz)\n\n"
             "        anim_loc, anim_rot, anim_scale = anims\n"
             "        anim_loc.set_keyframes(real_currframes, loc_xyz)\n"
             "        anim_rot.set_keyframes(real_currframes, rot_xyz)\n"
             "        anim_scale.set_keyframes(real_currframes, sca_xyz)\n"
             "        all_anims.extend(anims)\n"),
            (REST_RANGE_HOOK, "    if start_zero:\n"),
            (ANIMATION_SETTINGS_HOOK, "                bake_anim_force_startend_keying=True,\n"),
            (SETTINGS_CONSTRUCTOR_HOOK,
             "        bake_anim_step, bake_anim_simplify_factor, bake_anim_force_startend_keying,\n"),
        ))
        self.assertEqual(hashlib.sha256(restored.encode("utf-8")).hexdigest(),
                         manifest["upstream_lf_sha256"]["export_fbx_bin.py"])
        self.assertLess(source.index(HOOK), source.index("    encode_bin.write(filepath, root, FBX_VERSION)"))

    def test_fbx_settings_diff_is_only_the_registered_animation_options(self):
        manifest = json.loads((PACKAGE / "upstream.json").read_text(encoding="utf-8"))
        source = (PACKAGE / "_vendor" / "fbx_utils.py").read_text(encoding="utf-8")
        self.assertEqual(source.count(SETTINGS_FIELDS_HOOK), 1)
        restored = source.replace(SETTINGS_FIELDS_HOOK, "")
        self.assertEqual(hashlib.sha256(restored.encode("utf-8")).hexdigest(),
                         manifest["upstream_lf_sha256"]["fbx_utils.py"])

    def test_metadata_package_does_not_register_another_operator(self):
        tree = ast.parse((PACKAGE / "_vendor" / "__init__.py").read_text(encoding="utf-8"))
        self.assertFalse(any(isinstance(n, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.ClassDef)) for n in tree.body))
        info = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign))
        self.assertEqual(info["version"], (5, 13, 1))
        self.assertTrue((PACKAGE / "_vendor" / "LICENSE.txt").is_file())


if __name__ == "__main__":
    unittest.main()
