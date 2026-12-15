"""HoFBX control-rig ownership, automatic range and actual take samples.

Run in a disposable process with Blender -b --factory-startup -t 4
--python-exit-code 1 -P tests/test_blender_hofbx_control_rig.py.
"""
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from io_scene_fbx import parse_fbx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from BoneTools import arpAssembly, boneProperty, hoAux
from Exporter import HumanoidAnimationExporter as anim
from Exporter.FbxExporter import FBXExporter, OP_FinalFBXExport


FLAG = "ho_fbx_control_rig"
FPS = 60
KTIME = 46186158000
X_SAMPLES = (.01, .07, -.03)
MAIN_TREE = {"Main": None, "Hips": "Main", "Lip": "Hips"}
PLAIN_TREE = {"Plain": None, "Other": "Plain"}


def select(*objects):
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    for ob in objects:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.context.view_layer.update()


def armature(name, bones, parent=None):
    rig = bpy.data.objects.new(name, bpy.data.armatures.new(name + "Data"))
    bpy.context.collection.objects.link(rig)
    rig.parent = parent
    select(rig)
    bpy.ops.object.mode_set(mode="EDIT")
    previous = None
    for i, bone_name in enumerate(bones):
        bone = rig.data.edit_bones.new(bone_name)
        bone.head, bone.tail = (0, i, 0), (0, i + 1, 0)
        bone.parent = previous
        previous = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return rig


def key(bone, start, values):
    for frame, value in enumerate(values, start):
        bone.location.x = value
        bone.keyframe_insert(data_path="location", index=0, frame=frame)


def setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start, scene.frame_end = 70, 99
    main = armature("Main", ["Hips", "Lip"])
    main.data.bones["Hips"].hotools_boneprops.humanoidMapping = "hips"
    control = armature("Control", ["Slider"], main)
    control[FLAG] = True
    control.data.bones["Slider"].use_deform = False
    copy = main.pose.bones["Lip"].constraints.new("COPY_TRANSFORMS")
    copy.target, copy.subtarget = control, "Slider"
    copy.owner_space = copy.target_space = "LOCAL"
    key(control.pose.bones["Slider"], 41, X_SAMPLES)
    key(main.pose.bones["Hips"], 41, (.2, .4))
    plain = armature("Plain", ["Other"], main)
    plain.data.bones["Other"].hotools_boneprops.humanoidMapping = "hips"
    key(plain.pose.bones["Other"], 2, (.1, .15))
    scene.frame_set(77, subframe=.25)
    return main, control, plain


def scope(main, control, plain):
    view = bpy.context.view_layer
    select(plain)
    assert anim.find_export_rig(bpy.context) == plain
    assert FBXExporter.resolve_export_selection([plain], view) == [plain]
    assert anim.action_frame_range(plain, [], bpy.context.scene) == (2, 3)
    # An ordinary child keeps its own range unless explicitly connected as ARP.
    main.ho_arp_controller = plain
    assert anim.find_export_rig(bpy.context) == main
    assert anim.action_frame_range(main, [], bpy.context.scene) == (2, 43)
    main.ho_arp_controller = None
    select(main, control)
    assert anim.find_export_rig(bpy.context) == main
    assert FBXExporter.resolve_export_selection([control, main], view) == [main]
    assert FBXExporter.resolve_export_selection([control, plain], view) == [main, plain]
    assert anim.action_frame_range(main, [], bpy.context.scene) == (41, 43)
    control[FLAG] = False
    assert FBXExporter.resolve_export_selection([control], view) == [control]
    assert anim.action_frame_range(main, [], bpy.context.scene) == (41, 42)
    control[FLAG] = True
    select(control)
    main.hide_select = True
    main.hide_set(True)
    bpy.ops.object.mode_set(mode="POSE")
    control.data.bones.active = control.data.bones["Slider"]
    control.data.bones["Slider"].select = True
    assert anim.find_export_rig(bpy.context) == main
    assert FBXExporter.preview_armatures() == [main]
    assert bpy.context.mode == "POSE" and bpy.context.selected_objects == [control]
    assert [b.name for b in bpy.context.selected_pose_bones] == ["Slider"]


def snapshot():
    scene = bpy.context.scene
    return (bpy.context.mode, bpy.context.object.name,
            tuple(sorted(o.name for o in bpy.context.selected_objects)),
            tuple(b.name for b in bpy.context.selected_pose_bones or ()),
            bpy.data.objects["Main"].hide_get(), bpy.data.objects["Main"].hide_select, scene.frame_start,
            scene.frame_end, scene.frame_current_final)


def child(node, name):
    return next(o for o in node.elems if o.id == name)


def read(path, expected):
    root, version = parse_fbx.parse(str(path))
    assert version == 7400
    objects = child(root, b"Objects").elems
    links = [c.props for c in child(root, b"Connections").elems if c.id == b"C"]
    models = {o.props[0]: o.props[1].split(b"\0\1")[0].decode() for o in objects if o.id == b"Model"}
    parents = {models[c[1]]: models.get(c[2]) for c in links if c[0] == b"OO" and c[1] in models}
    assert len(models) == len(expected) and parents == expected, (path, models, parents)
    return root, objects, links, models


def animation(path, rest, plain=False):
    before = snapshot()
    assert bpy.ops.ho.export_humanoid_animation(
        "EXEC_DEFAULT", filepath=str(path), include_shapes=False, rest_at_frame_zero=rest,
    ) == {"FINISHED"}
    assert snapshot() == before, (snapshot(), before)
    root, objects, links, models = read(path, PLAIN_TREE if plain else MAIN_TREE)
    assert not any(o.id == b"Geometry" for o in objects)
    expected_count = (2 if plain else 3) + int(rest)
    expected_times = tuple(range(expected_count))

    def frames(ticks):
        return tuple(round(x * FPS / KTIME, 6) for x in ticks)

    stack, = [o for o in objects if o.id == b"AnimationStack"]
    spans = {p.props[0]: p.props[-1] for p in child(stack, b"Properties70").elems}
    take, = [o for o in child(root, b"Takes").elems if o.id == b"Take"]
    for key in (b"Local", b"Reference"):
        assert frames((spans.get(key + b"Start", 0), spans[key + b"Stop"])) == (0, expected_count - 1)
        assert frames(child(take, key + b"Time").props) == (0, expected_count - 1)
    nodes = {c[1]: models[c[2]] for c in links
             if c[0] == b"OP" and c[2] in models and c[3] == b"Lcl Translation"}
    curves = {c[1]: nodes[c[2]] for c in links
              if c[0] == b"OP" and c[2] in nodes and c[3] == b"d|X"}
    values = {}
    for curve in objects:
        if curve.id != b"AnimationCurve" or curve.props[0] not in curves:
            continue
        assert frames(child(curve, b"KeyTime").props[0]) == expected_times
        values[curves[curve.props[0]]] = tuple(round(v, 6) for v in child(curve, b"KeyValueFloat").props[0])
    prefix = (0.,) if rest else ()
    if plain:
        assert values["Other"] == prefix + (.1, .15), values
    else:
        assert values["Lip"] == prefix + X_SAMPLES, values
        assert values["Hips"] == prefix + (.2, .4, .4), values


def asset(path, expected):
    before = snapshot()
    assert bpy.ops.ho.final_fbx_export(
        "EXEC_DEFAULT", filepath=str(path), addLeafBones=False, fixObjectTransform=False,
        exportUnityMetadata=False, exportBoneConstraint=False, exportBoneCollection=False,
        exportHumanoidMapping=False, exportBsCorrective=False,
    ) == {"FINISHED"}
    assert snapshot() == before, (snapshot(), before)
    _, objects, _, _ = read(path, expected)
    assert not any(o.id == b"AnimationStack" for o in objects)


def split_shape_action(directory):
    """Both parts have the same channel name. Their curves extend past the control."""
    main, control, _ = setup()
    scene = bpy.context.scene
    samples = {
        "Face": (.2, .35, .7, .5, .125),
        "Accent": (.03, .61, .78, .44, .06),
    }
    for name, weights in samples.items():
        data = bpy.data.meshes.new(name + "Mesh")
        data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 0, 1)], [], [(0, 1, 2)])
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj.parent = main
        obj.modifiers.new(name="Skin", type="ARMATURE").object = main
        obj.vertex_groups.new(name="Hips").add([0, 1, 2], 1.0, "REPLACE")
        obj.shape_key_add(name="Basis", from_mix=False)
        key_block = obj.shape_key_add(name="jawOpen", from_mix=False)
        key_block.data[2].co.z += .1
        for frame, value in enumerate(weights, 40):
            key_block.value = value
            key_block.keyframe_insert(data_path="value", frame=frame)
        obj.hide_select = (name == "Accent")
    select(control)
    meshes = anim.shape_meshes(bpy.context, main)
    assert {o.name for o in meshes} == set(samples)
    assert anim.action_frame_range(main, [], scene) == (41, 43)
    assert anim.action_frame_range(main, meshes, scene) == (40, 44)
    exports = []
    for rest in (True, False):
        path = directory / f"split_{rest}.fbx"
        before = snapshot()
        assert bpy.ops.ho.export_humanoid_animation(
            "EXEC_DEFAULT", filepath=str(path), include_shapes=True, rest_at_frame_zero=rest,
        ) == {"FINISHED"}
        assert before == snapshot() and bpy.data.objects["Accent"].hide_select
        exports.append((path, rest))
    for path, rest in exports:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.fps = FPS
        assert bpy.ops.import_scene.fbx(filepath=str(path), anim_offset=0.0) == {"FINISHED"}
        assert {o.name for o in scene.objects if o.type == "ARMATURE"} == {"Main"}
        assert {o.name for o in scene.objects if o.type == "MESH"} == set(samples)
        for name, values in samples.items():
            # The optional first sample resets bones only. Other curves hold
            # their first value, so the facial weights need not start at zero.
            expected = values[:1] + values if rest else values
            key_block = scene.objects[name].data.shape_keys.key_blocks["jawOpen"]
            for frame, value in enumerate(expected):
                scene.frame_set(frame)
                assert abs(key_block.value - value) < 1e-5, (rest, name, frame, value, key_block.value)


def locked_collection(path):
    # Only Main belongs to this locked collection. The control remains selectable.
    main = bpy.data.objects["Main"]
    collection = bpy.data.collections.new("Locked")
    bpy.context.scene.collection.children.link(collection)
    collection.objects.link(main)
    bpy.context.scene.collection.objects.unlink(main)
    collection.hide_select = True
    bpy.context.view_layer.update()
    before = snapshot()
    try:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            bpy.ops.ho.final_fbx_export("EXEC_DEFAULT", filepath=str(path))
    except RuntimeError as exc:
        assert "Main" in str(exc) and "集合选择限制" in str(exc), exc
    else:
        raise AssertionError("A locked owner collection must not export an empty FBX")
    assert not path.exists() and not (path.parent / "HoFBX").exists()
    assert bpy.data.collections["Locked"].hide_select and snapshot() == before


assert bpy.app.background and not bpy.data.filepath, "Use a fresh Blender process"
hoAux.register()
boneProperty.register()
arpAssembly.register()
anim.register()
bpy.utils.register_class(OP_FinalFBXExport)
try:
    with TemporaryDirectory(prefix="hotools_control_rig_") as tmp:
        directory = Path(tmp)
        scope(*setup())
        animation(directory / "rest.fbx", True)
        animation(directory / "animated.fbx", False)
        asset(directory / "owner.fbx", MAIN_TREE)
        # Asset undo invalidates prior RNA references. Resolve each rig afresh.
        locked_collection(directory / "blocked.fbx")
        select(bpy.data.objects["Plain"])
        animation(directory / "unmarked.fbx", False, plain=True)
        asset(directory / "plain.fbx", PLAIN_TREE)
        split_shape_action(directory)
finally:
    bpy.utils.unregister_class(OP_FinalFBXExport)
    anim.unregister()
    arpAssembly.unregister()
    boneProperty.unregister()
    hoAux.unregister()

print("HOFBX_CONTROL_RIG_OK", bpy.app.version_string)
