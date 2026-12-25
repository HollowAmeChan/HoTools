"""Headless Blender regression test for HoTools/HoBody live UDP retargeting and JSONL baking.

Run with:
  blender --background --factory-startup --python tests/test_hobody_blender.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import socket
import sys
import tempfile

import addon_utils
import bpy
from mathutils import Matrix, Quaternion, Vector


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))


def assert_true(cond: bool, msg: str):
    if not cond:
        raise AssertionError(msg)


def build_test_rig():
    """Create a synthetic Humanoid armature facing -Y (standard Blender front) with +Z up."""
    arm_data = bpy.data.armatures.new("TestHumanoidData")
    arm_obj = bpy.data.objects.new("TestHumanoid", arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)

    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def add_bone(name, head, tail, parent_name=None, roll=0.0):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        b.roll = roll
        if parent_name:
            b.parent = eb[parent_name]
        return b

    # Blender standard front = -Y, right = -X (character's right!), up = +Z
    # Wait: let's match standard Blender front = -Y:
    # Character faces -Y -> character's LEFT is +X, character's RIGHT is -X!
    add_bone("Hips", (0.0, 0.0, 0.94), (0.0, 0.0, 1.06), None, roll=0.15)
    add_bone("PelvisHelper", (0.0, 0.0, 1.06), (0.0, 0.0, 1.09), "Hips", roll=-0.2)
    add_bone("Spine", (0.0, 0.0, 1.09), (0.0, 0.0, 1.24), "PelvisHelper", roll=0.1)
    add_bone("Chest", (0.0, 0.0, 1.24), (0.0, 0.0, 1.42), "Spine", roll=0.0)
    add_bone("Neck", (0.0, 0.0, 1.42), (0.0, 0.0, 1.52), "Chest", roll=0.0)
    add_bone("Head", (0.0, 0.0, 1.52), (0.0, 0.0, 1.68), "Neck", roll=0.0)

    # Character LEFT (+X) and RIGHT (-X)
    add_bone("Shoulder.L", (0.06, 0.0, 1.38), (0.16, 0.0, 1.38), "Chest", roll=0.3)
    add_bone("UpperArm.L", (0.16, 0.0, 1.38), (0.44, 0.0, 1.38), "Shoulder.L", roll=0.4)
    add_bone("LowerArm.L", (0.44, 0.0, 1.38), (0.70, 0.0, 1.38), "UpperArm.L", roll=-0.3)
    add_bone("Hand.L", (0.70, 0.0, 1.38), (0.80, 0.0, 1.38), "LowerArm.L", roll=0.0)

    add_bone("Shoulder.R", (-0.06, 0.0, 1.38), (-0.16, 0.0, 1.38), "Chest", roll=-0.3)
    add_bone("UpperArm.R", (-0.16, 0.0, 1.38), (-0.44, 0.0, 1.38), "Shoulder.R", roll=-0.4)
    add_bone("LowerArm.R", (-0.44, 0.0, 1.38), (-0.70, 0.0, 1.38), "UpperArm.R", roll=0.3)
    add_bone("Hand.R", (-0.70, 0.0, 1.38), (-0.80, 0.0, 1.38), "LowerArm.R", roll=0.0)

    add_bone("UpperLeg.L", (0.10, 0.0, 0.90), (0.10, 0.0, 0.48), "Hips", roll=0.2)
    add_bone("LowerLeg.L", (0.10, 0.0, 0.48), (0.10, 0.0, 0.07), "UpperLeg.L", roll=0.0)
    add_bone("Foot.L", (0.10, 0.0, 0.07), (0.10, -0.14, 0.0), "LowerLeg.L", roll=0.0)

    add_bone("UpperLeg.R", (-0.10, 0.0, 0.90), (-0.10, 0.0, 0.48), "Hips", roll=-0.2)
    add_bone("LowerLeg.R", (-0.10, 0.0, 0.48), (-0.10, 0.0, 0.07), "UpperLeg.R", roll=0.0)
    add_bone("Foot.R", (-0.10, 0.0, 0.07), (-0.10, -0.14, 0.0), "LowerLeg.R", roll=0.0)

    bpy.ops.object.mode_set(mode="OBJECT")

    mapping = {
        "Hips": "hips",
        "Spine": "spine",
        "Chest": "chest",
        "Neck": "neck",
        "Head": "head",
        "Shoulder.L": "shoulder.L",
        "UpperArm.L": "upper_arm.L",
        "LowerArm.L": "lower_arm.L",
        "Hand.L": "hand.L",
        "Shoulder.R": "shoulder.R",
        "UpperArm.R": "upper_arm.R",
        "LowerArm.R": "lower_arm.R",
        "Hand.R": "hand.R",
        "UpperLeg.L": "upper_leg.L",
        "LowerLeg.L": "lower_leg.L",
        "Foot.L": "foot.L",
        "UpperLeg.R": "upper_leg.R",
        "LowerLeg.R": "lower_leg.R",
        "Foot.R": "foot.R",
    }
    for bname, label in mapping.items():
        arm_data.bones[bname].hotools_boneprops.humanoidMapping = label

    return arm_obj


def build_face_mesh():
    mesh = bpy.data.meshes.new("FaceMesh")
    mesh.from_pydata([(0, 0, 0), (0.1, 0, 0), (0, 0.1, 0)], [], [(0, 1, 2)])
    obj = bpy.data.objects.new("FaceMesh", mesh)
    bpy.context.collection.objects.link(obj)
    obj.shape_key_add(name="Basis")
    obj.shape_key_add(name="jawOpen")
    obj.shape_key_add(name="mouthSmileLeft")
    return obj


def main():
    addon_utils.enable("HoTools", default_set=True, persistent=False)
    try:
        from HoTools import HoBody
        from HoTools.BoneTools import boneTPose

        prefs = bpy.context.preferences.addons["HoTools"].preferences
        assert_true(hasattr(prefs, "hoTools_hobody_studio_dir"), "AddonPreference missing hoTools_hobody_studio_dir")
        enum_ids = [item.identifier for item in bpy.types.Scene.bl_rna.properties["ho_ShapekeyToolsPanel_Mod"].enum_items]
        assert_true("PANEL_SHAPEKEYTOOLS_HOBODY" in enum_ids, f"HoBody tab missing from ShapekeyTools: {enum_ids}")
        print("PASS addon_register_and_ui_slots")

        # 1. Verify bundled HoBodyStudio.exe discovery
        exe = HoBody.launch.studio_exe()
        assert_true(exe.is_file() and exe.name == "HoBodyStudio.exe", f"Unexpected studio exe: {exe}")
        print("PASS studio_exe_discovery:", exe)

        # 2. Build test rig + save HoTools T-Pose
        rig = build_test_rig()
        face = build_face_mesh()
        boneTPose._save_current_pose(rig)

        ready, msg, mapped, cached, complete = HoBody.retarget.rig_readiness(rig)
        assert_true(ready and complete and mapped == 19 and cached == 19,
                    f"Rig readiness failed: ready={ready}, msg={msg}, mapped={mapped}, cached={cached}")
        print("PASS rig_readiness:", mapped, cached)

        scene = bpy.context.scene
        scene.ho_body_rig = rig
        # Pick an ephemeral free UDP port
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        scene.ho_body_port = port

        # Put a distinct pre-live rotation on Head to verify clean restore on Stop
        rig.pose.bones["Head"].rotation_mode = "QUATERNION"
        pre_head_q = Quaternion((0.9238795, 0.0, 0.0, 0.3826834))
        rig.pose.bones["Head"].rotation_quaternion = pre_head_q.copy()
        bpy.context.view_layer.update()

        # 3. Start live UDP receiver
        assert_true(bpy.ops.ho.hobody_start() == {"FINISHED"}, "ho.hobody_start failed")

        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # 3a. Identity T-Pose check
            tpose_pkt = {
                "type": "hobody.pose",
                "version": 1,
                "sequence": 1,
                "time": 0.1,
                "tracked": True,
                "source": "test",
                "space": "unity_tpose_world_delta",
                "hips_height": 0.94,
                "hips_pos": [0.0, 0.0, 0.0],
                "bones": {name: [0.0, 0.0, 0.0, 1.0] for name in ("Hips", "Spine", "Head", "LeftUpperLeg", "RightUpperArm")},
            }
            tx.sendto(json.dumps(tpose_pkt).encode("utf-8"), ("127.0.0.1", port))
            HoBody._poll_timer()
            bpy.context.view_layer.update()
            err = max(
                max(abs(a - b) for row_a, row_b in zip(pb.matrix_basis, Matrix.Identity(4)) for a, b in zip(row_a, row_b))
                for pb in rig.pose.bones
            )
            assert_true(err < 1e-4, f"T-Pose identity error too high: {err}")
            print(f"PASS tpose_identity (max_err={err:.2e})")

            # 3b. Motion check: Hips +0.10m Y (up), LeftUpperLeg -45deg X (swing leg forward toward -Y in Blender!)
            s225 = math.sin(math.radians(-22.5))
            c225 = math.cos(math.radians(-22.5))
            motion_pkt = {
                "type": "hobody.pose",
                "version": 1,
                "sequence": 2,
                "time": 0.2,
                "tracked": True,
                "source": "test",
                "space": "unity_tpose_world_delta",
                "hips_height": 0.94,
                "hips_pos": [0.0, 0.10, 0.0],
                "bones": {
                    "Hips": [0.0, 0.0, 0.0, 1.0],
                    "LeftUpperLeg": [s225, 0.0, 0.0, c225],
                },
            }
            tx.sendto(json.dumps(motion_pkt).encode("utf-8"), ("127.0.0.1", port))
            HoBody._poll_timer()
            bpy.context.view_layer.update()

            hips_z = rig.pose.bones["Hips"].head.z
            assert_true(abs(hips_z - 1.04) < 0.02, f"Expected Hips Z ~ 1.04, got {hips_z}")
            # LeftLowerLeg head (knee) should now have moved forward (-Y in Blender!)
            knee_y = rig.pose.bones["LowerLeg.L"].head.y
            assert_true(knee_y < -0.20, f"Expected left knee swung forward (-Y < -0.20), got {knee_y}")
            print(f"PASS live_udp_motion (hips_z={hips_z:.3f}, left_knee_y={knee_y:.3f})")

            # 3c. Invalid packet rejected cleanly
            tx.sendto(json.dumps({"type": "hobody.pose", "version": 99}).encode("utf-8"), ("127.0.0.1", port))
            HoBody._poll_timer()
            assert_true(HoBody._INVALID == 1, f"Expected 1 invalid packet, got {HoBody._INVALID}")
            print("PASS invalid_packet_rejected")
        finally:
            tx.close()

        # 4. Stop and verify pre-live pose restore
        assert_true(bpy.ops.ho.hobody_stop() == {"FINISHED"}, "ho.hobody_stop failed")
        bpy.context.view_layer.update()
        restored_q = rig.pose.bones["Head"].rotation_quaternion
        assert_true(abs(restored_q.dot(pre_head_q)) > 0.9999, f"Pre-live Head pose not restored: {restored_q}")
        print("PASS stop_and_restore")

        # 5. Bake JSONL recording (with synced face shape-key weight!) into Blender Action
        target = scene.ho_face_targets.add()
        target.object = face
        target.enabled = True
        with tempfile.TemporaryDirectory(prefix="hobody-bake-") as tmp:
            rec_path = Path(tmp) / "take01.jsonl"
            lines = [
                json.dumps({"type": "hobody.record", "version": 1, "kind": "header", "source": "test"}),
                json.dumps({
                    "type": "hobody.record", "version": 1, "kind": "frame",
                    "time": 0.0, "tracked": True, "hips_height": 0.94, "hips_pos": [0.0, 0.0, 0.0],
                    "bones": {"Hips": [0.0, 0.0, 0.0, 1.0], "LeftUpperLeg": [0.0, 0.0, 0.0, 1.0]},
                    "weights": {"jawOpen": 0.1},
                }),
                json.dumps({
                    "type": "hobody.record", "version": 1, "kind": "frame",
                    "time": 0.5, "tracked": True, "hips_height": 0.94, "hips_pos": [0.0, 0.12, 0.0],
                    "bones": {"Hips": [0.0, 0.0, 0.0, 1.0], "LeftUpperLeg": [s225, 0.0, 0.0, c225]},
                    "weights": {"jawOpen": 0.8},
                }),
            ]
            rec_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            action, total_frames = HoBody.retarget.bake_jsonl_to_action(
                bpy.context, rig, rec_path, fps=30, bake_face=True
            )
            assert_true(action is not None and total_frames == 16, f"Unexpected bake frames: {total_frames}")
            assert_true(rig.animation_data and rig.animation_data.action == action, "Action not assigned to rig")
            scene.frame_set(15)
            bpy.context.view_layer.update()
            baked_hips_z = rig.pose.bones["Hips"].head.z
            baked_knee_y = rig.pose.bones["LowerLeg.L"].head.y
            baked_jaw = face.data.shape_keys.key_blocks["jawOpen"].value
            assert_true(abs(baked_hips_z - 1.06) < 0.02, f"Baked Hips Z mismatch: {baked_hips_z}")
            assert_true(baked_knee_y < -0.20, f"Baked knee Y mismatch: {baked_knee_y}")
            assert_true(abs(baked_jaw - 0.8) < 0.01, f"Baked jawOpen mismatch: {baked_jaw}")
            print(f"PASS jsonl_bake_action (frames={total_frames}, hips_z={baked_hips_z:.3f}, jaw={baked_jaw:.2f})")

        print("ALL HOBODY BLENDER TESTS PASSED")
    finally:
        addon_utils.disable("HoTools", default_set=True)


if __name__ == "__main__":
    main()
