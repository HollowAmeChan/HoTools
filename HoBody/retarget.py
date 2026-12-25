"""Retarget canonical hobody.pose v1 frames onto HoTools Humanoid armatures, and bake JSONL to Actions."""
from __future__ import annotations

import json
import math
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

from BoneTools.HumanoidDebug import rig as hd_rig
from Exporter.HumanoidMappingExporter import HumanoidMappingExporter


_IDENTITY_MAT = Matrix.Identity(4)
_IDENTITY_QUAT = Quaternion()
_FINGER_PREFIXES = (
    "Left Thumb", "Left Index", "Left Middle", "Left Ring", "Left Little",
    "Right Thumb", "Right Index", "Right Middle", "Right Ring", "Right Little",
)


def is_finger_slot(unity_name: str) -> bool:
    return unity_name.startswith(_FINGER_PREFIXES)


def unity_humanoid_mapping(armature) -> dict[str, str]:
    """Map canonical Unity HumanTrait.BoneName -> Blender bone name using HoTools metadata."""
    result: dict[str, str] = {}
    if armature is None or armature.type != "ARMATURE":
        return result
    for bone in armature.data.bones:
        props = getattr(bone, "hotools_boneprops", None)
        label = getattr(props, "humanoidMapping", "") if props else ""
        human_name = HumanoidMappingExporter.to_unity_human_name(label)
        if human_name and human_name not in result:
            result[human_name] = bone.name
    return result


def rig_readiness(armature) -> tuple[bool, str, int, int, bool]:
    """Return (ready, message, mapped_count, tpose_cached_count, has_complete_tpose)."""
    if armature is None or armature.type != "ARMATURE":
        return False, "请先选择身体骨架", 0, 0, False
    u_map = unity_humanoid_mapping(armature)
    if not u_map:
        return False, "骨架缺少 HoTools Humanoid 映射（请在骨骼工具 → Humanoid 配置）", 0, 0, False
    for required in ("Hips", "Spine", "Head"):
        if required not in u_map:
            return False, f"Humanoid 映射缺少核心骨骼：{required}", len(u_map), 0, False
    if not ((u_map.get("LeftShoulder") or u_map.get("LeftUpperArm")) and
            (u_map.get("RightShoulder") or u_map.get("RightUpperArm"))):
        return False, "Humanoid 映射需要左右肩或左右上臂以建立朝向坐标系", len(u_map), 0, False
    cached = sum(
        hd_rig.cached_reference_basis(armature.pose.bones[name]) is not None
        for name in u_map.values()
        if name in armature.pose.bones
    )
    complete_tpose = cached == len(u_map)
    return True, "", len(u_map), cached, complete_tpose


def _topological_bones(armature):
    """Return pose bones ordered parent-before-child."""
    ordered = []
    visited = set()

    def visit(pb):
        if pb.name in visited:
            return
        if pb.parent is not None:
            visit(pb.parent)
        visited.add(pb.name)
        ordered.append(pb)

    for pose_bone in armature.pose.bones:
        visit(pose_bone)
    return ordered


def capture_armature_state(armature, mute_inputs: bool = True) -> dict:
    """Snapshot pose, action, NLA, drivers, and constraints so stopping live preview restores cleanly."""
    anim = armature.animation_data
    state = {
        "armature": armature,
        "pose_position": armature.data.pose_position,
        "basis": {pb.name: pb.matrix_basis.copy() for pb in armature.pose.bones},
        "rot_modes": {pb.name: pb.rotation_mode for pb in armature.pose.bones},
        "animation_data": anim,
        "action": getattr(anim, "action", None),
        "action_slot": getattr(anim, "action_slot", None),
        "use_nla": getattr(anim, "use_nla", None),
        "nla_tracks": [(t, bool(t.mute)) for t in getattr(anim, "nla_tracks", ())],
        "drivers": [(d, bool(d.mute)) for d in getattr(anim, "drivers", ())],
        "constraints": [
            (c, bool(c.mute))
            for pb in armature.pose.bones
            for c in pb.constraints
        ],
        "muted": bool(mute_inputs),
    }
    armature.data.pose_position = "POSE"
    if mute_inputs:
        if anim is not None:
            if state["action"] is not None:
                anim.action = None
            if state["use_nla"] is not None:
                anim.use_nla = False
            for track, _ in state["nla_tracks"]:
                track.mute = True
            for driver, _ in state["drivers"]:
                driver.mute = True
        for constraint, _ in state["constraints"]:
            constraint.mute = True
    return state


def restore_armature_state(state: dict | None):
    if not state:
        return
    armature = state.get("armature")
    try:
        if armature is None or armature.type != "ARMATURE":
            return
    except ReferenceError:
        return

    if state.get("muted"):
        anim = state.get("animation_data")
        if anim is not None:
            try:
                anim.action = state["action"]
                slot = state.get("action_slot")
                if slot is not None and hasattr(anim, "action_slot"):
                    try:
                        anim.action_slot = slot
                    except (AttributeError, TypeError, ValueError, RuntimeError):
                        pass
                if state["use_nla"] is not None:
                    anim.use_nla = state["use_nla"]
                for track, muted in state["nla_tracks"]:
                    track.mute = muted
                for driver, muted in state["drivers"]:
                    driver.mute = muted
            except ReferenceError:
                pass
        for constraint, muted in state["constraints"]:
            try:
                constraint.mute = muted
            except ReferenceError:
                pass

    for pb in armature.pose.bones:
        basis = state["basis"].get(pb.name)
        if basis is not None:
            pb.matrix_basis = basis
        mode = state["rot_modes"].get(pb.name)
        if mode is not None:
            pb.rotation_mode = mode
    armature.data.pose_position = state["pose_position"]
    armature.update_tag(refresh={"OBJECT"})


def build_body_reference(armature) -> dict:
    """Build canonical T-Pose retargeting state reusing HoTools HumanoidDebug math."""
    ready, message, _mapped, _cached, complete_tpose = rig_readiness(armature)
    if not ready:
        raise ValueError(message)

    u_map = unity_humanoid_mapping(armature)
    bone_to_unity = {bone_name: u_name for u_name, bone_name in u_map.items()}
    ordered = _topological_bones(armature)

    # Use saved HoTools T-Pose calibration when available; otherwise fall back cleanly to identity rest pose.
    bases = {}
    for pb in ordered:
        cached = hd_rig.cached_reference_basis(pb) if complete_tpose else None
        bases[pb.name] = cached if cached is not None else _IDENTITY_MAT.copy()

    references = {}
    for pb in ordered:
        parent_mat = references.get(pb.parent.name) if pb.parent else None
        references[pb.name] = hd_rig._pose_matrix(pb, bases[pb.name], parent_mat)

    # Temporarily evaluate anatomical axes in the reference T-Pose
    def ref_head(u_name: str):
        bname = u_map.get(u_name)
        return references[bname].translation if bname and bname in references else None

    hips_pt = ref_head("Hips")
    head_pt = ref_head("Head")
    spine_pt = ref_head("Spine")
    left_sh = ref_head("LeftShoulder") or ref_head("LeftUpperArm")
    right_sh = ref_head("RightShoulder") or ref_head("RightUpperArm")
    side = (right_sh - left_sh)
    if side.length < 1e-6:
        raise ValueError("左右肩/上臂位置重合，无法建立人型坐标轴")
    side.normalize()

    pelvis_up = (spine_pt - hips_pt) if (spine_pt is not None and hips_pt is not None) else Vector()
    torso_up = (head_pt - hips_pt) if (head_pt is not None and hips_pt is not None) else Vector((0.0, 0.0, 1.0))
    raw_up = pelvis_up if (pelvis_up.length > 1e-6 and torso_up.length > 1e-6 and
                           pelvis_up.normalized().dot(torso_up.normalized()) > 0.5) else torso_up
    up = raw_up - side * raw_up.dot(side)
    if up.length < 1e-6:
        up = Vector((0.0, 0.0, 1.0))
    up.normalize()
    # Unity left-handed forward = up x right in Blender right-handed space (matches HumanoidDebug/rig.py)
    forward = up.cross(side).normalized()
    conversion = Matrix((side, up, forward))

    # Measure character standing hips height above lowest foot/toe point
    floor_ys = []
    for slot in ("LeftToes", "RightToes", "LeftFoot", "RightFoot"):
        pt = ref_head(slot)
        if pt is not None:
            floor_ys.append((conversion @ pt).y)
    hips_y = (conversion @ hips_pt).y
    floor_y = min(floor_ys) if floor_ys else hips_y - max(0.3, (conversion @ (head_pt - hips_pt)).y * 1.4)
    hips_height = max(0.25, hips_y - floor_y)

    ref_quats = {}
    ref_scales = {}
    for name, mat in references.items():
        _, q, s = mat.decompose()
        ref_quats[name] = q.normalized()
        ref_scales[name] = s

    return {
        "armature": armature,
        "unity_to_bone": u_map,
        "bone_to_unity": bone_to_unity,
        "ordered_names": [pb.name for pb in ordered],
        "bases": bases,
        "references": references,
        "ref_quats": ref_quats,
        "ref_scales": ref_scales,
        "conversion": conversion,
        "hips_height": hips_height,
        "complete_tpose": complete_tpose,
    }


def apply_pose_frame(
    armature,
    ref_state: dict,
    packet: dict,
    *,
    apply_root_pos: bool = True,
    root_scale: float = 1.0,
    apply_fingers: bool = True,
    update_scene: bool = True,
) -> bool:
    """Apply one hobody.pose v1 (or hobody.record frame) onto the armature."""
    tracked = bool(packet.get("tracked", False))
    ordered_names = ref_state["ordered_names"]
    ref_bases = ref_state["bases"]

    if not tracked:
        for name in ordered_names:
            pb = armature.pose.bones.get(name)
            if pb is not None:
                pb.matrix_basis = ref_bases[name]
        if update_scene:
            armature.update_tag(refresh={"OBJECT"})
        return True

    bones_data = packet.get("bones") or {}
    if not isinstance(bones_data, dict):
        return False

    conversion: Matrix = ref_state["conversion"]
    conv_t: Matrix = conversion.transposed()
    bone_to_unity = ref_state["bone_to_unity"]
    references = ref_state["references"]
    ref_quats = ref_state["ref_quats"]
    ref_scales = ref_state["ref_scales"]

    src_hips_h = float(packet.get("hips_height", 0.94) or 0.94)
    if not math.isfinite(src_hips_h) or src_hips_h < 0.25 or src_hips_h > 2.5:
        src_hips_h = 0.94
    raw_hips_pos = packet.get("hips_pos") or (0.0, 0.0, 0.0)
    hips_delta_u = Vector((float(raw_hips_pos[0]), float(raw_hips_pos[1]), float(raw_hips_pos[2])))
    if not all(math.isfinite(v) for v in hips_delta_u):
        hips_delta_u = Vector()
    pos_scale = (ref_state["hips_height"] / src_hips_h) * max(0.0, float(root_scale))
    hips_delta_b = (conv_t @ hips_delta_u) * pos_scale if apply_root_pos else Vector()

    poses: dict[str, Matrix] = {}
    new_bases: dict[str, Matrix] = {}

    for name in ordered_names:
        pb = armature.pose.bones.get(name)
        if pb is None:
            continue
        parent_pose = poses.get(pb.parent.name) if pb.parent else None
        u_name = bone_to_unity.get(name)
        q_raw = bones_data.get(u_name) if u_name else None

        if q_raw is not None and len(q_raw) >= 4 and (apply_fingers or not is_finger_slot(u_name)):
            qx, qy, qz, qw = float(q_raw[0]), float(q_raw[1]), float(q_raw[2]), float(q_raw[3])
            if not all(math.isfinite(v) for v in (qx, qy, qz, qw)):
                q_u = _IDENTITY_QUAT
            else:
                q_u = Quaternion((qw, qx, qy, qz))
                if q_u.magnitude > 1e-7:
                    q_u.normalize()
                else:
                    q_u = _IDENTITY_QUAT

            delta_b = hd_rig._from_unity_rotation(q_u, conversion)
            target_rot = (delta_b @ ref_quats[name]).normalized()

            if u_name == "Hips":
                target_pos = references[name].translation + hips_delta_b
            else:
                target_pos = hd_rig._pose_matrix(pb, ref_bases[name], parent_pose).translation

            target_mat = Matrix.LocRotScale(target_pos, target_rot, ref_scales[name])
            new_bases[name] = hd_rig._basis_matrix(pb, target_mat, parent_pose)
            poses[name] = target_mat
        else:
            basis = ref_bases[name]
            new_bases[name] = basis
            poses[name] = hd_rig._pose_matrix(pb, basis, parent_pose)

    for name, basis in new_bases.items():
        pb = armature.pose.bones.get(name)
        if pb is not None:
            pb.matrix_basis = basis

    if update_scene:
        armature.update_tag(refresh={"OBJECT"})
    return True


def apply_face_weights(scene, weights: dict, tracked: bool):
    """Optionally apply face shape-key weights carried by a body packet onto HoFace targets."""
    if not weights or not hasattr(scene, "ho_face_targets"):
        return
    for item in scene.ho_face_targets:
        obj = item.object
        if not item.enabled or obj is None or obj.type != "MESH":
            continue
        shape_keys = getattr(getattr(obj, "data", None), "shape_keys", None)
        if shape_keys is None:
            continue
        for key_id, raw_val in weights.items():
            kb = shape_keys.key_blocks.get(key_id)
            if kb is None or kb == shape_keys.reference_key:
                continue
            val = float(raw_val) if tracked else 0.0
            if math.isfinite(val):
                kb.value = max(kb.slider_min, min(kb.slider_max, val))


def load_recording_jsonl(filepath: str | Path) -> list[dict]:
    frames = []
    path = Path(filepath)
    with path.open("r", encoding="utf-8-sig") as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("type") != "hobody.record" or obj.get("version") != 1:
                raise ValueError("不支持的录制文件格式（需要 hobody.record v1）")
            if obj.get("kind") == "frame":
                frames.append(obj)
    if not frames:
        raise ValueError("录制文件中没有任何动作帧")
    frames.sort(key=lambda item: float(item.get("time", 0.0)))
    return frames


def bake_jsonl_to_action(
    context,
    armature,
    filepath: str | Path,
    *,
    fps: int = 60,
    apply_root_pos: bool = True,
    root_scale: float = 1.0,
    apply_fingers: bool = True,
    bake_face: bool = True,
) -> tuple[bpy.types.Action, int]:
    """Resample a hobody.record v1 JSONL file and bake keyframes into a clean Blender Action."""
    frames = load_recording_jsonl(filepath)
    ref_state = build_body_reference(armature)
    scene = context.scene

    t0 = float(frames[0].get("time", 0.0))
    t_end = float(frames[-1].get("time", t0))
    duration = max(0.0, t_end - t0)
    fps = max(12, min(120, int(fps)))
    total_frames = max(1, int(math.ceil(duration * fps)) + 1)

    action_name = f"HoBody_{Path(filepath).stem}"
    action = bpy.data.actions.new(name=action_name)
    if armature.animation_data is None:
        armature.animation_data_create()
    armature.animation_data.action = action
    armature.data.pose_position = "POSE"

    mapped_bones = []
    hips_bone_name = ref_state["unity_to_bone"].get("Hips")
    for u_name, b_name in ref_state["unity_to_bone"].items():
        if not apply_fingers and is_finger_slot(u_name):
            continue
        pb = armature.pose.bones.get(b_name)
        if pb is not None:
            pb.rotation_mode = "QUATERNION"
            mapped_bones.append(pb)

    has_any_face = bake_face and any(f.get("weights") for f in frames)
    face_targets = []
    if has_any_face and hasattr(scene, "ho_face_targets"):
        for item in scene.ho_face_targets:
            obj = item.object
            if item.enabled and obj is not None and obj.type == "MESH":
                sk = getattr(getattr(obj, "data", None), "shape_keys", None)
                if sk is not None:
                    if sk.animation_data is None:
                        sk.animation_data_create()
                    sk.animation_data.action = bpy.data.actions.new(name=f"{action_name}_{obj.name}_Shape")
                    face_targets.append(sk)

    src_idx = 0
    for frame_num in range(total_frames):
        target_time = t0 + (frame_num / float(fps))
        while src_idx + 1 < len(frames) and float(frames[src_idx + 1].get("time", 0.0)) <= target_time:
            src_idx += 1
        sample = frames[src_idx]

        apply_pose_frame(
            armature, ref_state, sample,
            apply_root_pos=apply_root_pos,
            root_scale=root_scale,
            apply_fingers=apply_fingers,
            update_scene=False,
        )

        for pb in mapped_bones:
            pb.keyframe_insert(data_path="rotation_quaternion", frame=frame_num)
            if pb.name == hips_bone_name and apply_root_pos:
                pb.keyframe_insert(data_path="location", frame=frame_num)

        if face_targets:
            weights = sample.get("weights") or {}
            tracked = bool(sample.get("tracked", False))
            for sk in face_targets:
                for key_id, raw_val in weights.items():
                    kb = sk.key_blocks.get(key_id)
                    if kb is None or kb == sk.reference_key:
                        continue
                    val = float(raw_val) if tracked else 0.0
                    if math.isfinite(val):
                        kb.value = max(kb.slider_min, min(kb.slider_max, val))
                        kb.keyframe_insert(data_path="value", frame=frame_num)

    scene.render.fps = fps
    scene.render.fps_base = 1.0
    scene.frame_start = 0
    scene.frame_end = max(1, total_frames - 1)
    scene.frame_set(0)
    armature.update_tag(refresh={"OBJECT"})
    return action, total_frames
