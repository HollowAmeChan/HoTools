import math
import os
import textwrap

import bpy


ROOT = os.path.dirname(os.path.abspath(__file__))
MN_BLEND = os.path.join(ROOT, "MN.blend")
OUT_BLEND = os.path.join(ROOT, "hoshader.blend")
OUT_PREVIEW = os.path.join(ROOT, "hoshader_preview.png")
OUT_ARCH = os.path.join(ROOT, "hoshader_node_architecture.md")


def set_input(node, name, value):
    socket = node.inputs.get(name)
    if socket is None:
        raise KeyError(f"{node.bl_idname} has no input {name}")
    try:
        socket.default_value = value
    except (TypeError, ValueError):
        if hasattr(value, "__iter__") and not isinstance(value, str):
            socket.default_value = tuple(value)
        else:
            socket.default_value = value
    return socket


def link(tree, output_socket, input_socket):
    tree.links.new(output_socket, input_socket)


def iface(tree, name, direction, socket_type, default=None, description=""):
    socket = tree.interface.new_socket(name=name, in_out=direction, socket_type=socket_type)
    if description:
        socket.description = description
    if default is not None:
        try:
            socket.default_value = default
        except (TypeError, ValueError):
            pass
    return socket


def group_io(tree):
    return tree.nodes.new("NodeGroupInput"), tree.nodes.new("NodeGroupOutput")


def node(tree, bl_idname, name, x, y, label=None):
    item = tree.nodes.new(bl_idname)
    item.name = name
    item.label = label or ""
    item.location = (x, y)
    return item


def frame(tree, name, label, x, y, color=(0.16, 0.22, 0.28)):
    item = node(tree, "NodeFrame", name, x, y, label)
    item.label_size = 22
    item.use_custom_color = True
    item.color = color
    return item


def math_node(tree, operation, name, x, y):
    item = node(tree, "ShaderNodeMath", name, x, y)
    item.operation = operation
    return item


def vector_node(tree, operation, name, x, y):
    item = node(tree, "ShaderNodeVectorMath", name, x, y)
    item.operation = operation
    return item


def color_mix(tree, blend_type, name, x, y):
    item = node(tree, "ShaderNodeMixRGB", name, x, y)
    item.blend_type = blend_type
    item.use_clamp = False
    return item


def scalar_clamp(tree, source, name, x, y, lower=0.0, upper=1.0):
    low = math_node(tree, "MAXIMUM", name + " Min", x, y)
    set_input(low, "Value_001", lower)
    link(tree, source, low.inputs["Value"])
    high = math_node(tree, "MINIMUM", name + " Max", x + 120, y)
    set_input(high, "Value_001", upper)
    link(tree, low.outputs["Value"], high.inputs["Value"])
    return high.outputs["Value"]


def scalar_mul(tree, a, b, name, x, y):
    item = math_node(tree, "MULTIPLY", name, x, y)
    if hasattr(a, "bl_idname"):
        link(tree, a, item.inputs[0])
    else:
        set_input(item, "Value", a)
    if hasattr(b, "bl_idname"):
        link(tree, b, item.inputs[1])
    else:
        set_input(item, "Value_001", b)
    return item.outputs["Value"]


def scalar_add(tree, a, b, name, x, y):
    item = math_node(tree, "ADD", name, x, y)
    if hasattr(a, "bl_idname"):
        link(tree, a, item.inputs[0])
    else:
        set_input(item, "Value", a)
    if hasattr(b, "bl_idname"):
        link(tree, b, item.inputs[1])
    else:
        set_input(item, "Value_001", b)
    return item.outputs["Value"]


def scalar_sub(tree, a, b, name, x, y):
    item = math_node(tree, "SUBTRACT", name, x, y)
    if hasattr(a, "bl_idname"):
        link(tree, a, item.inputs[0])
    else:
        set_input(item, "Value", a)
    if hasattr(b, "bl_idname"):
        link(tree, b, item.inputs[1])
    else:
        set_input(item, "Value_001", b)
    return item.outputs["Value"]


def scalar_div(tree, a, b, name, x, y):
    item = math_node(tree, "DIVIDE", name, x, y)
    if hasattr(a, "bl_idname"):
        link(tree, a, item.inputs[0])
    else:
        set_input(item, "Value", a)
    if hasattr(b, "bl_idname"):
        link(tree, b, item.inputs[1])
    else:
        set_input(item, "Value_001", b)
    return item.outputs["Value"]


def scalar_pow(tree, a, b, name, x, y):
    item = math_node(tree, "POWER", name, x, y)
    if hasattr(a, "bl_idname"):
        link(tree, a, item.inputs[0])
    else:
        set_input(item, "Value", a)
    if hasattr(b, "bl_idname"):
        link(tree, b, item.inputs[1])
    else:
        set_input(item, "Value_001", b)
    return item.outputs["Value"]


def vector_scale(tree, vector, scale, name, x, y):
    item = vector_node(tree, "SCALE", name, x, y)
    link(tree, vector, item.inputs["Vector"])
    if hasattr(scale, "bl_idname"):
        link(tree, scale, item.inputs["Scale"])
    else:
        set_input(item, "Scale", scale)
    return item.outputs["Vector"]


def vector_add(tree, a, b, name, x, y):
    item = vector_node(tree, "ADD", name, x, y)
    link(tree, a, item.inputs[0])
    link(tree, b, item.inputs[1])
    return item.outputs["Vector"]


def vector_sub(tree, a, b, name, x, y):
    item = vector_node(tree, "SUBTRACT", name, x, y)
    link(tree, a, item.inputs[0])
    link(tree, b, item.inputs[1])
    return item.outputs["Vector"]


def vector_dot(tree, a, b, name, x, y):
    item = vector_node(tree, "DOT_PRODUCT", name, x, y)
    link(tree, a, item.inputs[0])
    link(tree, b, item.inputs[1])
    return item.outputs["Value"]


def normalize_vector(tree, value, name, x, y):
    item = vector_node(tree, "NORMALIZE", name, x, y)
    link(tree, value, item.inputs["Vector"])
    return item.outputs["Vector"]


def vector_lerp(tree, a, b, factor, name, x, y):
    delta = vector_sub(tree, b, a, name + " Delta", x, y)
    scaled = vector_scale(tree, delta, factor, name + " Scale", x + 120, y)
    return vector_add(tree, a, scaled, name + " Result", x + 240, y)


def mark_asset(tree, description, tags):
    try:
        tree.asset_mark()
        tree.asset_data.description = description
        tree.asset_data.author = "HoTools / HoShader bridge"
        for tag in tags:
            try:
                tree.asset_data.tags.new(tag)
            except Exception:
                pass
    except Exception:
        pass
    tree.use_fake_user = True
    tree["ho_source"] = "D:/Unity_Fork/HoShader"
    tree["ho_bridge"] = "Blender 4.5 node asset"


def mark_material_asset(material, description, tags=("HoShader", "Material")):
    try:
        material.asset_mark()
        material.asset_data.description = description
        material.asset_data.author = "HoTools / HoShader bridge"
        for tag in tags:
            try:
                material.asset_data.tags.new(tag)
            except Exception:
                pass
    except Exception:
        pass
    material.use_fake_user = True
    material["ho_source"] = "D:/Unity_Fork/HoShader"
    material["ho_bridge"] = "Blender 4.5 material asset"


def new_shader_group(name, description, tags=("HoShader",)):
    old = bpy.data.node_groups.get(name)
    if old:
        bpy.data.node_groups.remove(old, do_unlink=True)
    tree = bpy.data.node_groups.new(name, "ShaderNodeTree")
    tree["description"] = description
    mark_asset(tree, description, tags)
    return tree


def build_smoothstep():
    tree = new_shader_group(
        "HS-MATH-SmoothStep",
        "HoShader smoothstep primitive. x is clamped between edge1 and edge2.",
        ("Math", "SmoothStep"),
    )
    iface(tree, "Edge 1", "INPUT", "NodeSocketFloat", 0.0)
    iface(tree, "Edge 2", "INPUT", "NodeSocketFloat", 1.0)
    iface(tree, "X", "INPUT", "NodeSocketFloat", 0.5)
    iface(tree, "Value", "OUTPUT", "NodeSocketFloat")
    gi, go = group_io(tree)
    sub = scalar_sub(tree, gi.outputs["Edge 2"], gi.outputs["Edge 1"], "Edge Range", -440, 40)
    x = scalar_sub(tree, gi.outputs["X"], gi.outputs["Edge 1"], "X Offset", -440, -100)
    ratio = scalar_div(tree, x, sub, "Normalize X", -260, -100)
    ratio = scalar_clamp(tree, ratio, "Clamp", -80, -100)
    square = scalar_mul(tree, ratio, ratio, "x2", 100, -100)
    three_minus = scalar_sub(tree, 3.0, ratio, "3 - x", 100, 40)
    result = scalar_mul(tree, square, three_minus, "SmoothStep", 300, -40)
    link(tree, result, go.inputs["Value"])
    return tree


def build_half_lambert():
    tree = new_shader_group(
        "HS-LM-HalfLambert",
        "HoShader half-Lambert response used by the three-band shadow coordinates.",
        ("Lighting", "Lambert"),
    )
    iface(tree, "Light Direction", "INPUT", "NodeSocketVector", (0.0, 0.0, 1.0))
    iface(tree, "Normal", "INPUT", "NodeSocketVector", (0.0, 0.0, 1.0))
    iface(tree, "Power", "INPUT", "NodeSocketFloat", 1.0)
    iface(tree, "Value", "OUTPUT", "NodeSocketFloat")
    gi, go = group_io(tree)
    dot = vector_dot(tree, gi.outputs["Light Direction"], gi.outputs["Normal"], "NdotL", -240, 0)
    half = scalar_add(tree, scalar_mul(tree, dot, 0.5, "Half", -60, 0), 0.5, "Bias", 80, 0)
    result = scalar_pow(tree, scalar_clamp(tree, half, "Saturate", 260, 0), gi.outputs["Power"], "Power", 420, 0)
    link(tree, result, go.inputs["Value"])
    return tree


def build_three_band_weights():
    tree = new_shader_group(
        "HS-LC-ThreeBandWeights",
        "HoShader three-band shadow coordinates and band weights. It mirrors HoThreeBandCoordinates and HoThreeBandToon while exposing the intermediate values for parallel Blender branches.",
        ("Lighting", "Shadow", "ThreeBand"),
    )
    for name, default, st in (
        ("Geometric Normal", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Shading Normal", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Light Direction", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Cast Visibility", 1.0, "NodeSocketFloat"),
        ("AO Visibility", 1.0, "NodeSocketFloat"),
        ("Normal 1 Strength", 1.0, "NodeSocketFloat"),
        ("Normal 2 Strength", 1.0, "NodeSocketFloat"),
        ("Normal 3 Strength", 1.0, "NodeSocketFloat"),
        ("Shadow AO Influence", 1.0, "NodeSocketFloat"),
        ("Receive 1", 1.0, "NodeSocketFloat"),
        ("Receive 2", 1.0, "NodeSocketFloat"),
        ("Receive 3", 0.0, "NodeSocketFloat"),
        ("Border 1", 0.50, "NodeSocketFloat"),
        ("Blur 1", 0.10, "NodeSocketFloat"),
        ("Border 2", 0.15, "NodeSocketFloat"),
        ("Blur 2", 0.10, "NodeSocketFloat"),
        ("Border 3", 0.25, "NodeSocketFloat"),
        ("Blur 3", 0.10, "NodeSocketFloat"),
    ):
        iface(tree, name, "INPUT", st, default)
    for name in ("Coordinate 1", "Coordinate 2", "Coordinate 3", "Band 1", "Band 2", "Band 3", "Border"):
        iface(tree, name, "OUTPUT", "NodeSocketFloat")
    gi, go = group_io(tree)

    normal_strengths = ("Normal 1 Strength", "Normal 2 Strength", "Normal 3 Strength")
    borders = (("Border 1", "Blur 1"), ("Border 2", "Blur 2"), ("Border 3", "Blur 3"))
    receives = ("Receive 1", "Receive 2", "Receive 3")
    coords = []
    bands = []
    for idx, (strength_name, (border_name, blur_name), receive_name) in enumerate(
        zip(normal_strengths, borders, receives), start=1
    ):
        blended = vector_lerp(
            tree,
            gi.outputs["Geometric Normal"],
            gi.outputs["Shading Normal"],
            gi.outputs[strength_name],
            f"N{idx} Mix",
            -760,
            300 - idx * 190,
        )
        dot = vector_dot(
            tree,
            gi.outputs["Light Direction"],
            blended,
            f"N{idx} Dot L",
            -420,
            300 - idx * 190,
        )
        coord = scalar_clamp(
            tree,
            scalar_add(tree, scalar_mul(tree, dot, 0.5, f"N{idx} Half", -220, 300 - idx * 190), 0.5, f"N{idx} Bias", -40, 300 - idx * 190),
            f"Coordinate {idx}",
            140,
            300 - idx * 190,
        )
        receive_mix = scalar_add(
            tree,
            scalar_mul(tree, scalar_sub(tree, 1.0, gi.outputs[receive_name], f"Recv {idx} One Minus", 300, 240 - idx * 190), 1.0, f"Recv {idx} Base", 420, 240 - idx * 190),
            scalar_mul(tree, gi.outputs[receive_name], gi.outputs["Cast Visibility"], f"Recv {idx} Cast", 420, 140 - idx * 190),
            f"Recv {idx} Mix",
            580,
            200 - idx * 190,
        )
        coord_cast = scalar_mul(tree, coord, receive_mix, f"Coord {idx} Cast", 760, 300 - idx * 190)
        ao_mix = scalar_add(
            tree,
            scalar_sub(tree, 1.0, gi.outputs["Shadow AO Influence"], f"AO {idx} One Minus", 760, 160 - idx * 190),
            scalar_mul(tree, gi.outputs["Shadow AO Influence"], gi.outputs["AO Visibility"], f"AO {idx} Influence", 920, 100 - idx * 190),
            f"AO {idx} Mix",
            1080,
            140 - idx * 190,
        )
        final_coord = scalar_clamp(tree, scalar_mul(tree, coord_cast, ao_mix, f"Coordinate {idx} AO", 1260, 300 - idx * 190), f"Final Coordinate {idx}", 1420, 300 - idx * 190)
        lower = scalar_sub(
            tree,
            gi.outputs[border_name],
            scalar_mul(tree, gi.outputs[blur_name], 0.5, f"Band {idx} Blur Half", 1440, 230 - idx * 190),
            f"Band {idx} Lower",
            1600,
            230 - idx * 190,
        )
        upper = scalar_add(
            tree,
            gi.outputs[border_name],
            scalar_mul(tree, gi.outputs[blur_name], 0.5, f"Band {idx} Blur Half Upper", 1440, 120 - idx * 190),
            f"Band {idx} Upper",
            1600,
            120 - idx * 190,
        )
        smooth = tree.nodes.new("ShaderNodeGroup")
        smooth.node_tree = bpy.data.node_groups["HS-MATH-SmoothStep"]
        smooth.name = f"Band {idx} SmoothStep"
        smooth.label = f"HoThreeBandToon {idx}"
        smooth.location = (1810, 260 - idx * 190)
        link(tree, lower, smooth.inputs["Edge 1"])
        link(tree, upper, smooth.inputs["Edge 2"])
        link(tree, final_coord, smooth.inputs["X"])
        coords.append(final_coord)
        bands.append(smooth.outputs["Value"])
    border = tree.nodes.new("ShaderNodeGroup")
    border.node_tree = bpy.data.node_groups["HS-MATH-SmoothStep"]
    border.name = "Border Range"
    border.location = (1810, -420)
    border.label = "Border Range"
    link(tree, scalar_sub(tree, gi.outputs["Border 1"], gi.outputs["Blur 1"], "Border Range Edge1", 1600, -430), border.inputs["Edge 1"])
    link(tree, gi.outputs["Border 1"], border.inputs["Edge 2"])
    link(tree, coords[0], border.inputs["X"])
    for output_name, value in zip(("Coordinate 1", "Coordinate 2", "Coordinate 3", "Band 1", "Band 2", "Band 3"), coords + bands):
        link(tree, value, go.inputs[output_name])
    link(tree, border.outputs["Value"], go.inputs["Border"])
    return tree


def build_ao():
    tree = new_shader_group(
        "HS-LC-AO",
        "HoShader AO source composition. Off, Baked, Realtime and Mixed follow HoAmbientOcclusion.hlsl, with a separate optional darkening output.",
        ("Lighting", "AO"),
    )
    for name, default, st in (
        ("Source", 0.0, "NodeSocketFloat"),
        ("Baked", 1.0, "NodeSocketFloat"),
        ("Realtime", 1.0, "NodeSocketFloat"),
        ("Tint", (0.0, 0.0, 0.0, 1.0), "NodeSocketColor"),
        ("Strength", 0.0, "NodeSocketFloat"),
        ("Enabled", 0.0, "NodeSocketFloat"),
    ):
        iface(tree, name, "INPUT", st, default)
    iface(tree, "Visibility", "OUTPUT", "NodeSocketFloat")
    iface(tree, "Darkening", "OUTPUT", "NodeSocketColor")
    gi, go = group_io(tree)
    baked_active = math_node(tree, "MULTIPLY", "Baked Active", -420, 80)
    gt = math_node(tree, "GREATER_THAN", "Source > 0.5", -620, 120)
    lt = math_node(tree, "LESS_THAN", "Source < 1.5", -620, 40)
    link(tree, gi.outputs["Source"], gt.inputs[0])
    set_input(gt, "Value_001", 0.5)
    link(tree, gi.outputs["Source"], lt.inputs[0])
    set_input(lt, "Value_001", 1.5)
    link(tree, gt.outputs["Value"], baked_active.inputs[0])
    link(tree, lt.outputs["Value"], baked_active.inputs[1])
    baked_mix = color_mix(tree, "MIX", "Baked Visibility", -180, 80)
    link(tree, scalar_sub(tree, 1.0, baked_active.outputs["Value"], "Baked Invert", -180, 160), baked_mix.inputs[0])
    set_input(baked_mix, "Color1", (1.0, 1.0, 1.0, 1.0))
    link(tree, gi.outputs["Baked"], baked_mix.inputs["Color2"])
    realtime_active = math_node(tree, "GREATER_THAN", "Source > 1.5", -620, -100)
    link(tree, gi.outputs["Source"], realtime_active.inputs[0])
    set_input(realtime_active, "Value_001", 1.5)
    realtime_mix = color_mix(tree, "MIX", "Realtime Visibility", -180, -100)
    link(tree, scalar_sub(tree, 1.0, realtime_active.outputs["Value"], "Realtime Invert", -180, -20), realtime_mix.inputs[0])
    set_input(realtime_mix, "Color1", (1.0, 1.0, 1.0, 1.0))
    link(tree, gi.outputs["Realtime"], realtime_mix.inputs["Color2"])
    minimum = color_mix(tree, "DARKEN", "Mixed Min", 80, 0)
    link(tree, realtime_active.outputs["Value"], minimum.inputs[0])
    link(tree, baked_mix.outputs["Color"], minimum.inputs[1])
    link(tree, realtime_mix.outputs["Color"], minimum.inputs[2])
    vis = minimum.outputs["Color"]
    sep = node(tree, "ShaderNodeSeparateRGB", "AO Separate", 260, 0)
    link(tree, vis, sep.inputs["Image"])
    link(tree, sep.outputs["R"], go.inputs["Visibility"])
    inv = scalar_sub(tree, 1.0, sep.outputs["R"], "AO Inverse", 460, -120)
    weight = scalar_mul(tree, inv, gi.outputs["Strength"], "AO Dark Weight", 620, -120)
    enabled = math_node(tree, "GREATER_THAN", "AO Enabled", 620, -20)
    link(tree, gi.outputs["Enabled"], enabled.inputs[0])
    set_input(enabled, "Value_001", 0.5)
    final_weight = scalar_mul(tree, weight, enabled.outputs["Value"], "AO Final Weight", 800, -120)
    dark = color_mix(tree, "MIX", "AO Darkening", 1000, -80)
    link(tree, final_weight, dark.inputs[0])
    set_input(dark, "Color1", (1.0, 1.0, 1.0, 1.0))
    link(tree, gi.outputs["Tint"], dark.inputs[2])
    link(tree, dark.outputs["Color"], go.inputs["Darkening"])
    return tree


def build_three_band_color():
    tree = new_shader_group(
        "HS-LC-ThreeBand",
        "HoShader three-band color composition. This is the material-side adapter around HS-LC-ThreeBandWeights and leaves the intermediate bands available for parallel variants.",
        ("Lighting", "Shadow", "ThreeBand"),
    )
    inputs = [
        ("Geometric Normal", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Shading Normal", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Light Direction", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Cast Visibility", 1.0, "NodeSocketFloat"),
        ("AO Visibility", 1.0, "NodeSocketFloat"),
        ("Base Color", (0.8, 0.65, 0.75, 1.0), "NodeSocketColor"),
        ("Light Color", (1.0, 1.0, 1.0, 1.0), "NodeSocketColor"),
        ("Indirect Color", (0.0, 0.0, 0.0, 1.0), "NodeSocketColor"),
        ("Shadow Color 1", (0.82, 0.76, 0.85, 1.0), "NodeSocketColor"),
        ("Shadow Color 2", (0.68, 0.66, 0.79, 1.0), "NodeSocketColor"),
        ("Shadow Color 3", (0.06, 0.05, 0.09, 1.0), "NodeSocketColor"),
        ("Shadow Color 1 Strength", 1.0, "NodeSocketFloat"),
        ("Shadow Color 2 Strength", 1.0, "NodeSocketFloat"),
        ("Shadow Color 3 Strength", 0.0, "NodeSocketFloat"),
        ("Shadow Main Strength", 1.0, "NodeSocketFloat"),
        ("Shadow Env Strength", 0.0, "NodeSocketFloat"),
        ("Border Color", (1.0, 0.1, 0.0, 1.0), "NodeSocketColor"),
        ("Border Strength", 0.0, "NodeSocketFloat"),
        ("Normal 1 Strength", 1.0, "NodeSocketFloat"),
        ("Normal 2 Strength", 1.0, "NodeSocketFloat"),
        ("Normal 3 Strength", 1.0, "NodeSocketFloat"),
        ("Shadow AO Influence", 1.0, "NodeSocketFloat"),
        ("Receive 1", 1.0, "NodeSocketFloat"),
        ("Receive 2", 1.0, "NodeSocketFloat"),
        ("Receive 3", 0.0, "NodeSocketFloat"),
        ("Border 1", 0.50, "NodeSocketFloat"),
        ("Blur 1", 0.10, "NodeSocketFloat"),
        ("Border 2", 0.15, "NodeSocketFloat"),
        ("Blur 2", 0.10, "NodeSocketFloat"),
        ("Border 3", 0.25, "NodeSocketFloat"),
        ("Blur 3", 0.10, "NodeSocketFloat"),
    ]
    for name, default, st in inputs:
        iface(tree, name, "INPUT", st, default)
    iface(tree, "Color", "OUTPUT", "NodeSocketColor")
    iface(tree, "Band 1", "OUTPUT", "NodeSocketFloat")
    iface(tree, "Band 2", "OUTPUT", "NodeSocketFloat")
    iface(tree, "Band 3", "OUTPUT", "NodeSocketFloat")
    gi, go = group_io(tree)

    weights = node(tree, "ShaderNodeGroup", "HoThreeBandWeights", -900, 200, "HoThreeBandCoordinates / HoThreeBandToon")
    weights.node_tree = bpy.data.node_groups["HS-LC-ThreeBandWeights"]
    for name in (
        "Geometric Normal",
        "Shading Normal",
        "Light Direction",
        "Cast Visibility",
        "AO Visibility",
    ):
        link(tree, gi.outputs[name], weights.inputs[name])
    for name in (
        "Normal 1 Strength",
        "Normal 2 Strength",
        "Normal 3 Strength",
        "Shadow AO Influence",
        "Receive 1",
        "Receive 2",
        "Receive 3",
        "Border 1",
        "Blur 1",
        "Border 2",
        "Blur 2",
        "Border 3",
        "Blur 3",
    ):
        link(tree, gi.outputs[name], weights.inputs[name])

    shade1 = color_mix(tree, "MIX", "Shade 1", -500, 100)
    link(tree, gi.outputs["Shadow Color 1 Strength"], shade1.inputs[0])
    link(tree, gi.outputs["Base Color"], shade1.inputs[1])
    link(tree, gi.outputs["Shadow Color 1"], shade1.inputs[2])
    shade2 = color_mix(tree, "MIX", "Shade 2", -500, -40)
    link(tree, scalar_mul(tree, gi.outputs["Shadow Color 2 Strength"], scalar_sub(tree, 1.0, weights.outputs["Band 2"], "Band 2 Invert", -520, -180), "Shade 2 Weight", -360, -100), shade2.inputs[0])
    link(tree, shade1.outputs["Color"], shade2.inputs[1])
    link(tree, gi.outputs["Shadow Color 2"], shade2.inputs[2])
    shade3 = color_mix(tree, "MIX", "Shade 3", -500, -180)
    link(tree, scalar_mul(tree, gi.outputs["Shadow Color 3 Strength"], scalar_sub(tree, 1.0, weights.outputs["Band 3"], "Band 3 Invert", -520, -260), "Shade 3 Weight", -360, -220), shade3.inputs[0])
    link(tree, shade2.outputs["Color"], shade3.inputs[1])
    link(tree, gi.outputs["Shadow Color 3"], shade3.inputs[2])

    direct = color_mix(tree, "MULTIPLY", "Direct Color", -120, 260)
    set_input(direct, "Fac", 1.0)
    link(tree, shade3.outputs["Color"], direct.inputs[1])
    link(tree, gi.outputs["Light Color"], direct.inputs[2])
    base_mul = color_mix(tree, "MULTIPLY", "Base Modulation", -120, 80)
    set_input(base_mul, "Fac", 1.0)
    link(tree, shade3.outputs["Color"], base_mul.inputs[1])
    link(tree, gi.outputs["Base Color"], base_mul.inputs[2])
    main_mix = color_mix(tree, "MIX", "Main Strength", 120, 140)
    link(tree, gi.outputs["Shadow Main Strength"], main_mix.inputs[0])
    link(tree, direct.outputs["Color"], main_mix.inputs[1])
    link(tree, base_mul.outputs["Color"], main_mix.inputs[2])
    env_mix = color_mix(tree, "MIX", "Environment Strength", 320, 140)
    env_factor = scalar_clamp(tree, scalar_mul(tree, gi.outputs["Shadow Env Strength"], 0.333, "Indirect Factor", 160, 0), "Environment Factor", 320, 0)
    link(tree, env_factor, env_mix.inputs[0])
    link(tree, main_mix.outputs["Color"], env_mix.inputs[1])
    link(tree, gi.outputs["Indirect Color"], env_mix.inputs[2])
    lit_mix = color_mix(tree, "MIX", "Lit Band", 520, 140)
    link(tree, weights.outputs["Band 1"], lit_mix.inputs[0])
    link(tree, env_mix.outputs["Color"], lit_mix.inputs[1])
    link(tree, direct.outputs["Color"], lit_mix.inputs[2])
    border = color_mix(tree, "ADD", "Border", 700, 100)
    border_strength = scalar_mul(tree, weights.outputs["Border"], gi.outputs["Border Strength"], "Border Weight", 540, -40)
    link(tree, border_strength, border.inputs[0])
    link(tree, lit_mix.outputs["Color"], border.inputs[1])
    link(tree, gi.outputs["Border Color"], border.inputs[2])
    link(tree, border.outputs["Color"], go.inputs["Color"])
    link(tree, weights.outputs["Band 1"], go.inputs["Band 1"])
    link(tree, weights.outputs["Band 2"], go.inputs["Band 2"])
    link(tree, weights.outputs["Band 3"], go.inputs["Band 3"])
    return tree


def build_rim():
    tree = new_shader_group(
        "HS-LC-Rim",
        "HoShader view rim. The edge is 1 - abs(NdotV), with optional main-light direction modulation.",
        ("Lighting", "Rim"),
    )
    for name, default, st in (
        ("Normal", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("View Direction", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Light Direction", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Rim Color", (1.0, 0.35, 0.8, 1.0), "NodeSocketColor"),
        ("Strength", 0.0, "NodeSocketFloat"),
        ("Width", 0.35, "NodeSocketFloat"),
        ("Softness", 0.15, "NodeSocketFloat"),
        ("Direction Strength", 0.0, "NodeSocketFloat"),
    ):
        iface(tree, name, "INPUT", st, default)
    iface(tree, "Color", "OUTPUT", "NodeSocketColor")
    iface(tree, "Mask", "OUTPUT", "NodeSocketFloat")
    gi, go = group_io(tree)
    ndv = scalar_clamp(tree, vector_dot(tree, gi.outputs["Normal"], gi.outputs["View Direction"], "NdotV", -480, 80), "NdotV Saturate", -300, 80)
    abs_ndv = math_node(tree, "ABSOLUTE", "Abs NdotV", -120, 80)
    link(tree, ndv, abs_ndv.inputs[0])
    edge = scalar_sub(tree, 1.0, abs_ndv.outputs["Value"], "Edge", 60, 80)
    width = scalar_clamp(tree, gi.outputs["Width"], "Width", 60, -80, 0.001, 1.0)
    feather = scalar_add(tree, scalar_mul(tree, gi.outputs["Softness"], width, "Softness Width", 240, -80), 0.001, "Feather", 400, -80)
    edge1 = scalar_sub(tree, scalar_sub(tree, 1.0, width, "One Minus Width", 240, 20), feather, "Rim Edge 1", 520, 40)
    edge2 = scalar_add(tree, scalar_sub(tree, 1.0, width, "One Minus Width 2", 240, -20), feather, "Rim Edge 2", 520, -20)
    smooth = node(tree, "ShaderNodeGroup", "Rim SmoothStep", 720, 40, "Rim Band")
    smooth.node_tree = bpy.data.node_groups["HS-MATH-SmoothStep"]
    link(tree, edge1, smooth.inputs["Edge 1"])
    link(tree, edge2, smooth.inputs["Edge 2"])
    link(tree, edge, smooth.inputs["X"])
    light_dot = scalar_clamp(tree, vector_dot(tree, gi.outputs["Normal"], gi.outputs["Light Direction"], "Rim Light NdotL", -120, -180), "Rim Light Clamp", 60, -180)
    direction = color_mix(tree, "MIX", "Rim Direction", 320, -180)
    link(tree, gi.outputs["Direction Strength"], direction.inputs[0])
    set_input(direction, "Color1", (1.0, 1.0, 1.0, 1.0))
    link(tree, light_dot, direction.inputs[2])
    mask = scalar_mul(tree, smooth.outputs["Value"], scalar_clamp(tree, direction.outputs["Color"], "Direction Scalar", 520, -180), "Rim Mask", 900, 20)
    final = color_mix(tree, "MULTIPLY", "Rim Color", 1080, 20)
    link(tree, scalar_mul(tree, gi.outputs["Strength"], mask, "Rim Strength", 900, -40), final.inputs[0])
    link(tree, gi.outputs["Rim Color"], final.inputs[1])
    set_input(final, "Color2", (1.0, 1.0, 1.0, 1.0))
    link(tree, final.outputs["Color"], go.inputs["Color"])
    link(tree, mask, go.inputs["Mask"])
    return tree


def build_matcap():
    tree = new_shader_group(
        "HS-LC-MatCap",
        "HoShader MatCap blend. Mask is always applied to the blend weight, preserving the black-mask neutral behavior.",
        ("Lighting", "MatCap"),
    )
    for name, default, st in (
        ("Original", (0.5, 0.5, 0.5, 1.0), "NodeSocketColor"),
        ("MatCap", (0.8, 0.8, 0.8, 1.0), "NodeSocketColor"),
        ("Mask", 1.0, "NodeSocketFloat"),
        ("Strength", 0.0, "NodeSocketFloat"),
        ("Multiply", 0.0, "NodeSocketFloat"),
    ):
        iface(tree, name, "INPUT", st, default)
    iface(tree, "Color", "OUTPUT", "NodeSocketColor")
    gi, go = group_io(tree)
    mult = color_mix(tree, "MULTIPLY", "MatCap Multiply", -140, 100)
    set_input(mult, "Fac", 1.0)
    link(tree, gi.outputs["Original"], mult.inputs[1])
    link(tree, gi.outputs["MatCap"], mult.inputs[2])
    add = color_mix(tree, "ADD", "MatCap Add", -140, -80)
    set_input(add, "Fac", 1.0)
    link(tree, gi.outputs["Original"], add.inputs[1])
    scaled = color_mix(tree, "MULTIPLY", "MatCap Scale", -340, -160)
    set_input(scaled, "Fac", 1.0)
    link(tree, gi.outputs["MatCap"], scaled.inputs[1])
    strength_color = node(tree, "ShaderNodeCombineColor", "MatCap Strength Color", -560, -160)
    strength_color.mode = "RGB"
    link(tree, gi.outputs["Strength"], strength_color.inputs["Red"])
    link(tree, gi.outputs["Strength"], strength_color.inputs["Green"])
    link(tree, gi.outputs["Strength"], strength_color.inputs["Blue"])
    link(tree, strength_color.outputs["Color"], scaled.inputs[2])
    link(tree, scaled.outputs["Color"], add.inputs[2])
    mode = color_mix(tree, "MIX", "MatCap Mode", 100, 40)
    link(tree, gi.outputs["Multiply"], mode.inputs[0])
    link(tree, add.outputs["Color"], mode.inputs[1])
    link(tree, mult.outputs["Color"], mode.inputs[2])
    final_weight = scalar_mul(tree, gi.outputs["Mask"], 1.0, "Mask Weight", 100, -120)
    final_weight = scalar_mul(tree, final_weight, gi.outputs["Strength"], "Masked Strength", 280, -120)
    result = color_mix(tree, "MIX", "Masked MatCap", 500, 40)
    link(tree, final_weight, result.inputs[0])
    link(tree, gi.outputs["Original"], result.inputs[1])
    link(tree, mode.outputs["Color"], result.inputs[2])
    link(tree, result.outputs["Color"], go.inputs["Color"])
    return tree


def build_ggx():
    tree = new_shader_group(
        "HS-LC-GGX",
        "HoShader FP32 GGX-inspired direct specular. This keeps the material-side N/V/L/F0 contract and exposes a color result for Blender branches.",
        ("Lighting", "Specular", "GGX"),
    )
    for name, default, st in (
        ("Normal", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("View Direction", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Light Direction", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Alpha", 0.35, "NodeSocketFloat"),
        ("F0", (0.04, 0.04, 0.04, 1.0), "NodeSocketColor"),
        ("Light Color", (1.0, 1.0, 1.0, 1.0), "NodeSocketColor"),
        ("Strength", 1.0, "NodeSocketFloat"),
    ):
        iface(tree, name, "INPUT", st, default)
    iface(tree, "Color", "OUTPUT", "NodeSocketColor")
    iface(tree, "NdotL", "OUTPUT", "NodeSocketFloat")
    gi, go = group_io(tree)
    n = normalize_vector(tree, gi.outputs["Normal"], "Safe N", -920, 300)
    v = normalize_vector(tree, gi.outputs["View Direction"], "Safe V", -920, 120)
    l = normalize_vector(tree, gi.outputs["Light Direction"], "Safe L", -920, -60)
    nv = scalar_clamp(tree, vector_dot(tree, n, v, "NdotV", -700, 180), "NdotV", -520, 180)
    nl = scalar_clamp(tree, vector_dot(tree, n, l, "NdotL", -700, 0), "NdotL", -520, 0)
    h = normalize_vector(tree, vector_add(tree, v, l, "V plus L", -700, -180), "Half Vector", -500, -180)
    nh = scalar_clamp(tree, vector_dot(tree, n, h, "NdotH", -300, -120), "NdotH", -100, -120)
    lh = scalar_clamp(tree, vector_dot(tree, l, h, "LdotH", -300, -300), "LdotH", -100, -300)
    alpha = scalar_clamp(tree, gi.outputs["Alpha"], "Alpha", -300, 300, 0.002, 1.0)
    a2 = scalar_mul(tree, alpha, alpha, "Alpha Squared", -100, 300)
    cross = vector_node(tree, "CROSS_PRODUCT", "Cross N H", -80, -40)
    link(tree, n, cross.inputs[0])
    link(tree, h, cross.inputs[1])
    cross_len2 = vector_dot(tree, cross.outputs["Vector"], cross.outputs["Vector"], "Cross Length", 100, -40)
    nh2 = scalar_mul(tree, nh, nh, "NdotH Squared", 100, -120)
    den0 = scalar_add(tree, cross_len2, scalar_mul(tree, a2, nh2, "A2 NH2", 260, -120), "D Denominator", 420, -40)
    den2 = scalar_mul(tree, den0, den0, "D Denominator Squared", 600, -40)
    distribution = scalar_div(tree, a2, den2, "Distribution Pi", 760, -40)
    one_minus_a2 = scalar_sub(tree, 1.0, a2, "One Minus A2", -80, 300)
    nv2 = scalar_mul(tree, nv, nv, "NV2", 100, 180)
    nl2 = scalar_mul(tree, nl, nl, "NL2", 100, 0)
    lambda_v_arg = scalar_add(tree, a2, scalar_mul(tree, one_minus_a2, nv2, "Lambda V Arg", 280, 240), "Lambda V Arg Sum", 420, 240)
    lambda_v_root = math_node(tree, "SQRT", "Lambda V Root", 600, 240)
    link(tree, lambda_v_arg, lambda_v_root.inputs[0])
    lambda_v = scalar_mul(tree, nl, lambda_v_root.outputs["Value"], "Lambda V", 760, 180)
    lambda_l_arg = scalar_add(tree, a2, scalar_mul(tree, one_minus_a2, nl2, "Lambda L Arg", 280, -80), "Lambda L Arg Sum", 420, -80)
    lambda_l_root = math_node(tree, "SQRT", "Lambda L Root", 600, -80)
    link(tree, lambda_l_arg, lambda_l_root.inputs[0])
    lambda_l = scalar_mul(tree, nv, lambda_l_root.outputs["Value"], "Lambda L", 760, 0)
    vis = scalar_div(tree, 0.5, scalar_add(tree, lambda_v, lambda_l, "Lambda Sum", 700, 100), "Visibility", 860, 100)
    one_minus_lh = scalar_sub(tree, 1.0, lh, "One Minus LH", 300, -300)
    fresnel_pow = scalar_pow(tree, one_minus_lh, 5.0, "Fresnel Pow", 480, -300)
    f0_mix = color_mix(tree, "MIX", "Schlick F", 680, -260)
    link(tree, fresnel_pow, f0_mix.inputs[0])
    link(tree, gi.outputs["F0"], f0_mix.inputs[1])
    set_input(f0_mix, "Color2", (1.0, 1.0, 1.0, 1.0))
    spec = color_mix(tree, "MULTIPLY", "GGX Color", 1040, 80)
    set_input(spec, "Fac", 1.0)
    scalar_color = node(tree, "ShaderNodeCombineColor", "GGX Scalar Color", 860, -80)
    scalar_color.mode = "RGB"
    factor = scalar_mul(tree, scalar_mul(tree, distribution, vis, "D V", 900, 160), nl, "D V NdotL", 1020, 160)
    factor = scalar_mul(tree, factor, gi.outputs["Strength"], "GGX Strength", 1200, 160)
    for channel in ("Red", "Green", "Blue"):
        link(tree, factor, scalar_color.inputs[channel])
    link(tree, f0_mix.outputs["Color"], spec.inputs[1])
    link(tree, scalar_color.outputs["Color"], spec.inputs[2])
    final = color_mix(tree, "MULTIPLY", "Light Modulated GGX", 1420, 80)
    set_input(final, "Fac", 1.0)
    link(tree, spec.outputs["Color"], final.inputs[1])
    link(tree, gi.outputs["Light Color"], final.inputs[2])
    link(tree, final.outputs["Color"], go.inputs["Color"])
    link(tree, nl, go.inputs["NdotL"])
    return tree


def build_hair_lobe():
    tree = new_shader_group(
        "HS-LC-HairLobe",
        "HoShader hair lobe primitive from HairLighting.hlsl. Direction and normal are shifted before evaluating the strand/half-vector alignment.",
        ("Lighting", "Hair", "Specular"),
    )
    for name, default, st in (
        ("Direction", (1.0, 0.0, 0.0), "NodeSocketVector"),
        ("Normal", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Half Direction", (0.0, 1.0, 0.0), "NodeSocketVector"),
        ("Shift", 0.0, "NodeSocketFloat"),
        ("Width", 0.20, "NodeSocketFloat"),
    ):
        iface(tree, name, "INPUT", st, default)
    iface(tree, "Value", "OUTPUT", "NodeSocketFloat")
    gi, go = group_io(tree)
    shifted = normalize_vector(tree, vector_add(tree, gi.outputs["Direction"], vector_scale(tree, gi.outputs["Normal"], gi.outputs["Shift"], "Shift Normal", -380, 80), "Shifted Direction", -180, 80), "Shifted Normalized", 0, 80)
    aligned = scalar_clamp(tree, vector_dot(tree, shifted, gi.outputs["Half Direction"], "Aligned", 200, 80), "Aligned", 380, 80)
    aligned2 = scalar_mul(tree, aligned, aligned, "Aligned Squared", 560, 80)
    one_minus = scalar_sub(tree, 1.0, aligned2, "One Minus Aligned Squared", 740, 80)
    width = scalar_clamp(tree, gi.outputs["Width"], "Width", 200, -80, 0.02, 0.60)
    width2 = scalar_mul(tree, width, width, "Width Squared", 380, -80)
    one_minus_width2 = scalar_sub(tree, 1.0, width2, "One Minus Width Squared", 560, -80)
    log2 = math_node(tree, "LOGARITHM", "Log2 One Minus Width", 740, -80)
    set_input(log2, "Value_001", 2.0)
    link(tree, one_minus_width2, log2.inputs[0])
    neg = scalar_mul(tree, log2.outputs["Value"], -1.0, "Negative Log", 900, -80)
    exponent = scalar_div(tree, 1.0, neg, "Lobe Exponent", 1060, -80)
    result = scalar_pow(tree, scalar_clamp(tree, one_minus, "Lobe Base", 900, 80), exponent, "Hair Lobe", 1240, 80)
    link(tree, result, go.inputs["Value"])
    return tree


def build_dual_hair():
    tree = new_shader_group(
        "HS-LC-HairDualHighlight",
        "HoShader dual-banded hair highlight adapter. It reuses HS-LC-HairLobe and keeps primary/secondary paths independent.",
        ("Lighting", "Hair", "Specular"),
    )
    inputs = [
        ("Strand Direction", (1.0, 0.0, 0.0), "NodeSocketVector"),
        ("Normal", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Half Direction", (0.0, 1.0, 0.0), "NodeSocketVector"),
        ("Shift", 0.0, "NodeSocketFloat"),
        ("Primary Shift", 0.0, "NodeSocketFloat"),
        ("Secondary Shift", 0.25, "NodeSocketFloat"),
        ("Primary Width", 0.18, "NodeSocketFloat"),
        ("Secondary Width", 0.30, "NodeSocketFloat"),
        ("Primary Strength", 1.0, "NodeSocketFloat"),
        ("Secondary Strength", 0.5, "NodeSocketFloat"),
        ("Primary Mask", 1.0, "NodeSocketFloat"),
        ("Secondary Weight", 1.0, "NodeSocketFloat"),
        ("Primary Color", (1.0, 0.8, 0.5, 1.0), "NodeSocketColor"),
        ("Secondary Color", (0.5, 0.7, 1.0, 1.0), "NodeSocketColor"),
        ("Light Color", (1.0, 1.0, 1.0, 1.0), "NodeSocketColor"),
        ("Strength", 1.0, "NodeSocketFloat"),
    ]
    for name, default, st in inputs:
        iface(tree, name, "INPUT", st, default)
    iface(tree, "Color", "OUTPUT", "NodeSocketColor")
    gi, go = group_io(tree)
    primary = node(tree, "ShaderNodeGroup", "Primary Lobe", -580, 140, "Primary")
    primary.node_tree = bpy.data.node_groups["HS-LC-HairLobe"]
    secondary = node(tree, "ShaderNodeGroup", "Secondary Lobe", -580, -120, "Secondary")
    secondary.node_tree = bpy.data.node_groups["HS-LC-HairLobe"]
    for group, shift_name, width_name in ((primary, "Primary Shift", "Primary Width"), (secondary, "Secondary Shift", "Secondary Width")):
        link(tree, gi.outputs["Strand Direction"], group.inputs["Direction"])
        link(tree, gi.outputs["Normal"], group.inputs["Normal"])
        link(tree, gi.outputs["Half Direction"], group.inputs["Half Direction"])
        link(tree, scalar_add(tree, gi.outputs["Shift"], gi.outputs[shift_name], f"{shift_name} Total", -820, 40 if group is primary else -220), group.inputs["Shift"])
        link(tree, gi.outputs[width_name], group.inputs["Width"])
    pweight = scalar_mul(tree, scalar_mul(tree, primary.outputs["Value"], gi.outputs["Primary Strength"], "Primary Strength", -320, 140), gi.outputs["Primary Mask"], "Primary Masked", -140, 140)
    one_minus_p = scalar_sub(tree, 1.0, scalar_clamp(tree, pweight, "Primary Clamp", -140, 20), "One Minus Primary", 40, 20)
    sweight = scalar_mul(tree, scalar_mul(tree, secondary.outputs["Value"], gi.outputs["Secondary Strength"], "Secondary Strength", -320, -120), gi.outputs["Secondary Weight"], "Secondary Masked", -140, -120)
    sweight = scalar_mul(tree, sweight, one_minus_p, "Secondary Occluded", 220, -120)
    pcolor = color_mix(tree, "MULTIPLY", "Primary Color", 220, 140)
    set_input(pcolor, "Fac", 1.0)
    link(tree, gi.outputs["Primary Color"], pcolor.inputs[1])
    pscalar = node(tree, "ShaderNodeCombineColor", "Primary Weight Color", 40, 240)
    pscalar.mode = "RGB"
    for channel in ("Red", "Green", "Blue"):
        link(tree, pweight, pscalar.inputs[channel])
    link(tree, pscalar.outputs["Color"], pcolor.inputs[2])
    scolor = color_mix(tree, "MULTIPLY", "Secondary Color", 220, -40)
    set_input(scolor, "Fac", 1.0)
    link(tree, gi.outputs["Secondary Color"], scolor.inputs[1])
    sscalar = node(tree, "ShaderNodeCombineColor", "Secondary Weight Color", 40, -220)
    sscalar.mode = "RGB"
    for channel in ("Red", "Green", "Blue"):
        link(tree, sweight, sscalar.inputs[channel])
    link(tree, sscalar.outputs["Color"], scolor.inputs[2])
    add = color_mix(tree, "ADD", "Dual Highlight", 480, 80)
    set_input(add, "Fac", 1.0)
    link(tree, pcolor.outputs["Color"], add.inputs[1])
    link(tree, scolor.outputs["Color"], add.inputs[2])
    result = color_mix(tree, "MULTIPLY", "Light Modulated Hair", 700, 80)
    set_input(result, "Fac", 1.0)
    link(tree, add.outputs["Color"], result.inputs[1])
    link(tree, gi.outputs["Light Color"], result.inputs[2])
    strength = color_mix(tree, "MULTIPLY", "Hair Strength", 920, 80)
    set_input(strength, "Fac", 1.0)
    link(tree, result.outputs["Color"], strength.inputs[1])
    scalar = node(tree, "ShaderNodeCombineColor", "Hair Scalar", 700, -100)
    scalar.mode = "RGB"
    for channel in ("Red", "Green", "Blue"):
        link(tree, gi.outputs["Strength"], scalar.inputs[channel])
    link(tree, scalar.outputs["Color"], strength.inputs[2])
    link(tree, strength.outputs["Color"], go.inputs["Color"])
    return tree


def build_shader_wrapper(name, description, mode="toon"):
    tree = new_shader_group(name, description, ("Material", mode.title()))
    common = [
        ("Base Color", (0.75, 0.42, 0.60, 1.0), "NodeSocketColor"),
        ("Alpha", 1.0, "NodeSocketFloat"),
        ("Geometric Normal", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Shading Normal", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("View Direction", (0.0, 0.0, 1.0), "NodeSocketVector"),
        ("Light Direction", (0.35, -0.45, 0.85), "NodeSocketVector"),
        ("Light Color", (1.0, 1.0, 1.0, 1.0), "NodeSocketColor"),
        ("Cast Visibility", 1.0, "NodeSocketFloat"),
        ("AO Visibility", 1.0, "NodeSocketFloat"),
        ("Shadow Color 1", (0.82, 0.76, 0.85, 1.0), "NodeSocketColor"),
        ("Shadow Color 2", (0.68, 0.66, 0.79, 1.0), "NodeSocketColor"),
        ("Shadow Color 3", (0.08, 0.05, 0.12, 1.0), "NodeSocketColor"),
        ("Rim Color", (1.0, 0.30, 0.75, 1.0), "NodeSocketColor"),
        ("Rim Strength", 0.0, "NodeSocketFloat"),
        ("Rim Width", 0.35, "NodeSocketFloat"),
        ("Rim Softness", 0.15, "NodeSocketFloat"),
        ("Rim Direction Strength", 0.0, "NodeSocketFloat"),
        ("MatCap Color", (0.25, 0.30, 0.40, 1.0), "NodeSocketColor"),
        ("MatCap Mask", 0.0, "NodeSocketFloat"),
        ("MatCap Strength", 0.0, "NodeSocketFloat"),
        ("MatCap Multiply", 0.0, "NodeSocketFloat"),
    ]
    for name_, default, st in common:
        iface(tree, name_, "INPUT", st, default)
    if mode in ("cloth", "skin"):
        iface(tree, "Roughness", "INPUT", "NodeSocketFloat", 0.35)
        iface(tree, "F0", "INPUT", "NodeSocketColor", (0.04, 0.04, 0.04, 1.0))
        iface(tree, "Specular Strength", "INPUT", "NodeSocketFloat", 0.0)
    if mode == "cloth":
        iface(tree, "Tangent", "INPUT", "NodeSocketVector", (1.0, 0.0, 0.0))
        iface(tree, "Bitangent", "INPUT", "NodeSocketVector", (0.0, 1.0, 0.0))
        iface(tree, "Silk Color", "INPUT", "NodeSocketColor", (1.0, 0.70, 0.45, 1.0))
        iface(tree, "Silk Strength", "INPUT", "NodeSocketFloat", 0.0)
    if mode == "hair":
        iface(tree, "Strand Direction", "INPUT", "NodeSocketVector", (1.0, 0.0, 0.0))
        iface(tree, "Primary Color", "INPUT", "NodeSocketColor", (1.0, 0.7, 0.4, 1.0))
        iface(tree, "Secondary Color", "INPUT", "NodeSocketColor", (0.4, 0.6, 1.0, 1.0))
        iface(tree, "Hair Strength", "INPUT", "NodeSocketFloat", 0.0)
    if mode == "skin":
        iface(tree, "SSS Color", "INPUT", "NodeSocketColor", (1.0, 0.15, 0.10, 1.0))
        iface(tree, "SSS Strength", "INPUT", "NodeSocketFloat", 0.0)
        iface(tree, "RimShade Color", "INPUT", "NodeSocketColor", (0.08, 0.02, 0.03, 1.0))
        iface(tree, "RimShade Strength", "INPUT", "NodeSocketFloat", 0.0)
    if mode == "effect":
        iface(tree, "Layer 2 Color", "INPUT", "NodeSocketColor", (0.10, 0.25, 1.0, 1.0))
        iface(tree, "Layer 2 Mask", "INPUT", "NodeSocketFloat", 0.0)
        iface(tree, "Layer 3 Color", "INPUT", "NodeSocketColor", (1.0, 0.15, 0.05, 1.0))
        iface(tree, "Layer 3 Mask", "INPUT", "NodeSocketFloat", 0.0)
    iface(tree, "Shader", "OUTPUT", "NodeSocketShader")
    gi, go = group_io(tree)

    color_source = gi.outputs["Base Color"]
    if mode == "effect":
        layer2 = color_mix(tree, "MIX", "Effect Layer 2", -980, 420)
        link(tree, gi.outputs["Layer 2 Mask"], layer2.inputs[0])
        link(tree, color_source, layer2.inputs[1])
        link(tree, gi.outputs["Layer 2 Color"], layer2.inputs[2])
        layer3 = color_mix(tree, "MIX", "Effect Layer 3", -760, 420)
        link(tree, gi.outputs["Layer 3 Mask"], layer3.inputs[0])
        link(tree, layer2.outputs["Color"], layer3.inputs[1])
        link(tree, gi.outputs["Layer 3 Color"], layer3.inputs[2])
        color_source = layer3.outputs["Color"]

    three = node(tree, "ShaderNodeGroup", "HoThreeBand", -760, 180, "HoThreeBand")
    three.node_tree = bpy.data.node_groups["HS-LC-ThreeBand"]
    for name_ in (
        "Geometric Normal",
        "Shading Normal",
        "Light Direction",
        "Cast Visibility",
        "AO Visibility",
        "Light Color",
        "Shadow Color 1",
        "Shadow Color 2",
        "Shadow Color 3",
    ):
        link(tree, gi.outputs[name_], three.inputs[name_])
    link(tree, color_source, three.inputs["Base Color"])
    set_input(three, "Shadow Main Strength", 1.0)
    set_input(three, "Shadow Env Strength", 0.0)
    set_input(three, "Border Strength", 0.0)

    rim = node(tree, "ShaderNodeGroup", "HoRim", -480, -80, "Rim")
    rim.node_tree = bpy.data.node_groups["HS-LC-Rim"]
    for name_ in ("Shading Normal", "View Direction", "Light Direction"):
        link(tree, gi.outputs[name_], rim.inputs[{"Shading Normal": "Normal"}.get(name_, name_)])
    for src, dst in (("Rim Color", "Rim Color"), ("Rim Strength", "Strength"), ("Rim Width", "Width"), ("Rim Softness", "Softness"), ("Rim Direction Strength", "Direction Strength")):
        link(tree, gi.outputs[src], rim.inputs[dst])

    matcap = node(tree, "ShaderNodeGroup", "HoMatCap", -220, 180, "MatCap")
    matcap.node_tree = bpy.data.node_groups["HS-LC-MatCap"]
    link(tree, three.outputs["Color"], matcap.inputs["Original"])
    for src, dst in (("MatCap Color", "MatCap"), ("MatCap Mask", "Mask"), ("MatCap Strength", "Strength"), ("MatCap Multiply", "Multiply")):
        link(tree, gi.outputs[src], matcap.inputs[dst])

    add_rim = color_mix(tree, "ADD", "Add Rim", 40, 160)
    set_input(add_rim, "Fac", 1.0)
    link(tree, matcap.outputs["Color"], add_rim.inputs[1])
    link(tree, rim.outputs["Color"], add_rim.inputs[2])

    final_color = add_rim.outputs["Color"]
    if mode in ("cloth", "skin"):
        ggx = node(tree, "ShaderNodeGroup", "HoGGX", -20, -100, "GGX")
        ggx.node_tree = bpy.data.node_groups["HS-LC-GGX"]
        for src, dst in (
            ("Shading Normal", "Normal"),
            ("View Direction", "View Direction"),
            ("Light Direction", "Light Direction"),
            ("Light Color", "Light Color"),
            ("F0", "F0"),
        ):
            link(tree, gi.outputs[src], ggx.inputs[dst])
        alpha = scalar_sub(tree, 1.0, gi.outputs["Roughness"], "Roughness to Alpha", -240, -300)
        link(tree, alpha, ggx.inputs["Alpha"])
        link(tree, gi.outputs["Specular Strength"], ggx.inputs["Strength"])
        spec_add = color_mix(tree, "ADD", "Add Specular", 260, 160)
        set_input(spec_add, "Fac", 1.0)
        link(tree, final_color, spec_add.inputs[1])
        link(tree, ggx.outputs["Color"], spec_add.inputs[2])
        final_color = spec_add.outputs["Color"]
    if mode == "cloth":
        hair = node(tree, "ShaderNodeGroup", "HoSilk", 0, -300, "Silk")
        hair.node_tree = bpy.data.node_groups["HS-LC-HairDualHighlight"]
        silk_half = normalize_vector(
            tree,
            vector_add(tree, gi.outputs["View Direction"], gi.outputs["Light Direction"], "Silk V plus L", -280, -520),
            "Silk Half Direction",
            -80,
            -520,
        )
        for src, dst in (
            ("Tangent", "Strand Direction"),
            ("Shading Normal", "Normal"),
            ("Silk Color", "Primary Color"),
            ("Silk Color", "Secondary Color"),
            ("Light Color", "Light Color"),
            ("Silk Strength", "Strength"),
        ):
            link(tree, gi.outputs[src], hair.inputs[dst])
        link(tree, silk_half, hair.inputs["Half Direction"])
        set_input(hair, "Primary Strength", 1.0)
        set_input(hair, "Secondary Strength", 0.5)
        set_input(hair, "Primary Mask", 1.0)
        set_input(hair, "Secondary Weight", 1.0)
        silk_add = color_mix(tree, "ADD", "Add Silk", 480, 160)
        set_input(silk_add, "Fac", 1.0)
        link(tree, final_color, silk_add.inputs[1])
        link(tree, hair.outputs["Color"], silk_add.inputs[2])
        final_color = silk_add.outputs["Color"]
    if mode == "hair":
        dual = node(tree, "ShaderNodeGroup", "HoHairHighlights", -20, -280, "Hair Highlights")
        dual.node_tree = bpy.data.node_groups["HS-LC-HairDualHighlight"]
        hair_half = normalize_vector(
            tree,
            vector_add(tree, gi.outputs["View Direction"], gi.outputs["Light Direction"], "Hair V plus L", -300, -520),
            "Hair Half Direction",
            -100,
            -520,
        )
        for src, dst in (
            ("Strand Direction", "Strand Direction"),
            ("Shading Normal", "Normal"),
            ("Primary Color", "Primary Color"),
            ("Secondary Color", "Secondary Color"),
            ("Light Color", "Light Color"),
            ("Hair Strength", "Strength"),
        ):
            link(tree, gi.outputs[src], dual.inputs[dst])
        link(tree, hair_half, dual.inputs["Half Direction"])
        highlights = color_mix(tree, "ADD", "Add Hair", 260, 160)
        set_input(highlights, "Fac", 1.0)
        link(tree, final_color, highlights.inputs[1])
        link(tree, dual.outputs["Color"], highlights.inputs[2])
        final_color = highlights.outputs["Color"]
    if mode == "skin":
        sss = color_mix(tree, "MIX", "Skin SSS", -40, -320)
        link(tree, gi.outputs["SSS Strength"], sss.inputs[0])
        link(tree, final_color, sss.inputs[1])
        sss_color = color_mix(tree, "MULTIPLY", "SSS Color", -240, -420)
        set_input(sss_color, "Fac", 1.0)
        link(tree, gi.outputs["SSS Color"], sss_color.inputs[1])
        link(tree, color_source, sss_color.inputs[2])
        link(tree, sss_color.outputs["Color"], sss.inputs[2])
        final_color = sss.outputs["Color"]
        shade = color_mix(tree, "MULTIPLY", "RimShade", 240, -280)
        link(tree, gi.outputs["RimShade Strength"], shade.inputs[0])
        link(tree, final_color, shade.inputs[1])
        link(tree, gi.outputs["RimShade Color"], shade.inputs[2])
        final_color = shade.outputs["Color"]

    emission = node(tree, "ShaderNodeEmission", "HoShader Emission", 760, 180, "HoShader Material Output")
    link(tree, final_color, emission.inputs["Color"])
    set_input(emission, "Strength", 1.0)
    transparent = node(tree, "ShaderNodeBsdfTransparent", "HoShader Transparent", 760, -40, "Alpha")
    alpha_invert = scalar_sub(tree, 1.0, gi.outputs["Alpha"], "Alpha Invert", 520, -80)
    mix_shader = node(tree, "ShaderNodeMixShader", "HoShader Alpha Mix", 980, 120, "Shader Output")
    link(tree, alpha_invert, mix_shader.inputs[0])
    link(tree, transparent.outputs["BSDF"], mix_shader.inputs[1])
    link(tree, emission.outputs["Emission"], mix_shader.inputs[2])
    link(tree, mix_shader.outputs["Shader"], go.inputs["Shader"])
    return tree


def build_architecture_material():
    mat = bpy.data.materials.new("HoShader_NodeArchitecture")
    mat.use_nodes = True
    mark_material_asset(mat, "HoShader node architecture map showing provider, shared math, composition and family adapter layers.", ("HoShader", "Architecture"))
    tree = mat.node_tree
    tree.nodes.clear()
    output = node(tree, "ShaderNodeOutputMaterial", "Architecture Output", 1100, 0)
    output.hide = True
    source = node(tree, "ShaderNodeGroup", "01 Surface Input", -1000, 360, "01 · Surface Input / Provider Adapter")
    source.node_tree = bpy.data.node_groups["HS-BSDF-Toon"]
    core = node(tree, "ShaderNodeGroup", "02 Three Band", -700, 360, "02 · HoThreeBand / parallel coordinates")
    core.node_tree = bpy.data.node_groups["HS-LC-ThreeBand"]
    ao = node(tree, "ShaderNodeGroup", "03 AO", -700, 80, "03 · AO source composition")
    ao.node_tree = bpy.data.node_groups["HS-LC-AO"]
    spec = node(tree, "ShaderNodeGroup", "04 Specular", -360, 360, "04 · GGX / silk / hair lobes")
    spec.node_tree = bpy.data.node_groups["HS-LC-GGX"]
    rim = node(tree, "ShaderNodeGroup", "05 Rim", -360, 80, "05 · Rim / RimShade")
    rim.node_tree = bpy.data.node_groups["HS-LC-Rim"]
    matcap = node(tree, "ShaderNodeGroup", "06 MatCap", -40, 80, "06 · MatCap masked blend")
    matcap.node_tree = bpy.data.node_groups["HS-LC-MatCap"]
    family = node(tree, "ShaderNodeGroup", "07 Family Adapters", 280, 360, "07 · Toon / Cloth / Hair / Skin / Effect")
    family.node_tree = bpy.data.node_groups["HS-BSDF-Cloth"]
    frame(tree, "FRAME_INPUT", "01  输入与 Provider Adapter", -1100, 520, (0.15, 0.22, 0.30))
    frame(tree, "FRAME_CORE", "02  公共 HoShader 数学底座", -760, 520, (0.19, 0.28, 0.20))
    frame(tree, "FRAME_COMPONENTS", "03  可选组分与并行路径", -400, 220, (0.28, 0.20, 0.32))
    text = bpy.data.texts.new("HoShader_NodeArchitecture")
    text.write(textwrap.dedent(
        """
        HoShader Blender bridge

        Data layer
          Surface / light / shadow / AO / UV / tangent data are explicit inputs.
          Blender can provide them from Geometry, Texture Coordinate, Light Provider,
          baked textures, or custom attributes without changing the math groups.

        Math layer
          HS-MATH-SmoothStep
          HS-LM-HalfLambert
          HS-LC-ThreeBandWeights
          HS-LC-AO
          HS-LC-GGX
          HS-LC-HairLobe

        Composition layer
          HS-LC-ThreeBand
          HS-LC-Rim
          HS-LC-MatCap
          HS-LC-HairDualHighlight

        Family adapters
          HS-BSDF-Toon
          HS-BSDF-Cloth
          HS-BSDF-Hair
          HS-BSDF-Skin
          HS-BSDF-Effect

        Asset inventory
          All 15 HS-* node groups are marked as Blender assets.
          The legacy MN shader node groups are retained for comparison.

        Parallel policy
          The three-band group exposes Band 1/2/3 and the normalized coordinates.
          Families can add GGX, silk, dual hair lobes, SSS approximation, Rim and
          MatCap without duplicating the shadow math. A provider adapter can replace
          static light inputs with Geometry/attribute values when the Blender scene
          has a custom light evaluation path.

        Bridge boundary
          HoURP screen-shadow buffers, clustered light loops, RTGI, renderer features
          and per-material GPU ABI are represented as explicit provider sockets.
          HS-BSDF-Skin is an art-directed SSS/RimShade adapter, not exact HoURP
          skin transport parity.

        Source mapping
          HoThreeBandShadow.hlsl -> HS-LC-ThreeBandWeights / HS-LC-ThreeBand
          HoAmbientOcclusion.hlsl -> HS-LC-AO
          HoSpecular.hlsl -> HS-LC-GGX
          HoMatCap.hlsl -> HS-LC-MatCap
          HairLighting.hlsl -> HS-LC-HairLobe / HS-LC-HairDualHighlight
          Skin URP docs -> HS-BSDF-Skin SSS/RimShade adapter
        """
    ).strip() + "\n")
    return mat


def make_material(name, group_name, values):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    mark_material_asset(material, f"HoShader Blender demo material using {group_name}.", ("HoShader", "Demo"))
    tree = material.node_tree
    tree.nodes.clear()
    out = node(tree, "ShaderNodeOutputMaterial", "Material Output", 520, 0)
    group = node(tree, "ShaderNodeGroup", group_name, -320, 0, group_name)
    group.node_tree = bpy.data.node_groups[group_name]
    for key, value in values.items():
        if group.inputs.get(key) is not None:
            set_input(group, key, value)
    link(tree, group.outputs["Shader"], out.inputs["Surface"])
    return material


def add_demo_object(name, location, material, scale=1.0):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=1.0, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = (scale, scale, scale)
    obj.data.materials.append(material)
    bpy.ops.object.shade_smooth()
    return obj


def setup_demo_scene():
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x = 720
    scene.render.resolution_y = 420
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = OUT_PREVIEW
    scene.world = bpy.data.worlds.new("HoShader_Demo_World")
    scene.world.color = (0.025, 0.03, 0.045)

    mats = {}
    base = {
        "Base Color": (0.28, 0.56, 0.92, 1.0),
        "Shadow Color 1": (0.10, 0.16, 0.34, 1.0),
        "Shadow Color 2": (0.04, 0.08, 0.18, 1.0),
        "Shadow Color 3": (0.01, 0.02, 0.05, 1.0),
        "Rim Color": (0.20, 0.70, 1.0, 1.0),
        "Rim Strength": 0.20,
        "Rim Width": 0.28,
        "Rim Softness": 0.22,
        "MatCap Color": (0.20, 0.25, 0.34, 1.0),
        "MatCap Mask": 0.25,
        "MatCap Strength": 0.25,
    }
    mats["toon"] = make_material("HoShader_Demo_Toon", "HS-BSDF-Toon", base)
    cloth = dict(base)
    cloth.update({"Base Color": (0.70, 0.26, 0.13, 1.0), "Specular Strength": 0.45, "Roughness": 0.30, "Silk Strength": 0.35, "Rim Strength": 0.08})
    mats["cloth"] = make_material("HoShader_Demo_Cloth", "HS-BSDF-Cloth", cloth)
    hair = dict(base)
    hair.update({"Base Color": (0.15, 0.05, 0.025, 1.0), "Hair Strength": 0.65, "Primary Color": (1.0, 0.30, 0.05, 1.0), "Secondary Color": (0.12, 0.35, 1.0, 1.0), "Rim Strength": 0.18})
    mats["hair"] = make_material("HoShader_Demo_Hair", "HS-BSDF-Hair", hair)
    skin = dict(base)
    skin.update({"Base Color": (0.80, 0.30, 0.22, 1.0), "SSS Strength": 0.20, "RimShade Strength": 0.15, "RimShade Color": (0.15, 0.02, 0.025, 1.0), "Specular Strength": 0.18, "Roughness": 0.44, "Rim Strength": 0.10})
    mats["skin"] = make_material("HoShader_Demo_Skin", "HS-BSDF-Skin", skin)
    effect = dict(base)
    effect.update({"Base Color": (0.12, 0.50, 0.28, 1.0), "Layer 2 Color": (0.05, 0.30, 1.0, 1.0), "Layer 2 Mask": 0.45, "Layer 3 Color": (1.0, 0.12, 0.03, 1.0), "Layer 3 Mask": 0.22, "Rim Strength": 0.35})
    mats["effect"] = make_material("HoShader_Demo_Effect", "HS-BSDF-Effect", effect)

    add_demo_object("HoShader_Toon", (-4.0, 0.0, 0.0), mats["toon"], 1.05)
    add_demo_object("HoShader_Cloth", (-2.0, 0.0, 0.0), mats["cloth"], 1.05)
    add_demo_object("HoShader_Hair", (0.0, 0.0, 0.0), mats["hair"], 1.05)
    add_demo_object("HoShader_Skin", (2.0, 0.0, 0.0), mats["skin"], 1.05)
    add_demo_object("HoShader_Effect", (4.0, 0.0, 0.0), mats["effect"], 1.05)

    bpy.ops.mesh.primitive_plane_add(size=20, location=(0.0, 0.0, -1.2))
    plane = bpy.context.object
    plane.name = "HoShader_Demo_Ground"
    ground = bpy.data.materials.new("HoShader_Demo_Ground_Material")
    ground.diffuse_color = (0.015, 0.02, 0.03, 1.0)
    plane.data.materials.append(ground)

    bpy.ops.object.camera_add(location=(0.0, -15.0, 4.4))
    camera = bpy.context.object
    scene.camera = camera
    camera.data.lens = 52
    target = (0.0, 0.0, 0.0)
    direction = (target[0] - camera.location.x, target[1] - camera.location.y, target[2] - camera.location.z)
    camera.rotation_euler = direction_to_euler(direction)

    bpy.ops.object.light_add(type="AREA", location=(0.0, -4.0, 7.0))
    key = bpy.context.object
    key.name = "HoShader_Key"
    key.data.energy = 1200
    key.data.shape = "DISK"
    key.data.size = 6.0
    key.rotation_euler = direction_to_euler((0.0, 3.0, -6.0))
    bpy.ops.object.light_add(type="AREA", location=(0.0, 3.0, 2.5))
    fill = bpy.context.object
    fill.name = "HoShader_Fill"
    fill.data.energy = 450
    fill.data.size = 5.0
    fill.rotation_euler = direction_to_euler((0.0, -3.0, -2.0))
    bpy.context.view_layer.objects.active = bpy.data.objects.get("HoShader_Toon")
    if bpy.context.view_layer.objects.active:
        bpy.context.view_layer.objects.active.select_set(True)
    scene["hoshader_architecture"] = "Explicit provider -> shared Ho math -> family adapter -> emission/BSDF"
    scene["hoshader_source"] = "D:/Unity_Fork/HoShader"


def direction_to_euler(vector):
    from mathutils import Vector

    return Vector(vector).to_track_quat("-Z", "Y").to_euler()


def import_legacy_mn_groups():
    if not os.path.exists(MN_BLEND):
        return
    try:
        with bpy.data.libraries.load(MN_BLEND, link=False) as (data_from, data_to):
            data_to.node_groups = list(data_from.node_groups)
        for tree in bpy.data.node_groups:
            if tree.name.startswith(("HS-", "HoShader_")):
                continue
            if tree.bl_idname == "ShaderNodeTree":
                mark_asset(tree, "Legacy HoTools MN node group retained for comparison and migration.", ("Legacy", "MN"))
    except Exception as exc:
        print("Legacy MN append skipped:", exc)


def write_architecture_file():
    architecture = textwrap.dedent(
        """
        # HoShader Blender Node Architecture

        This asset file mirrors the public HoShader material contracts in Blender while
        keeping provider-specific values explicit. The design is intentionally modular so
        a Blender scene can use Geometry, baked textures, attributes, or a custom light
        provider without rewriting the shared math groups.

        ## Layers

        1. **Provider / surface data**. Base color, alpha, geometric and shading normals,
           view direction, light direction/color, cast visibility, AO visibility, UV and
           tangent frame are explicit sockets.
        2. **Shared math**. SmoothStep, Half-Lambert, ThreeBand coordinates and weights,
           AO source composition, GGX, and hair lobe primitives.
        3. **Composition**. Three-band color, rim, MatCap, and dual hair highlights.
        4. **Family adapters**. Toon, Cloth, Hair, Skin, and Effect wrappers output a
           Shader socket and keep optional components parallel.

        ## HoShader source mapping

        | HoShader source | Blender asset |
        | --- | --- |
        | `HoThreeBandShadow.hlsl` | `HS-LC-ThreeBandWeights`, `HS-LC-ThreeBand` |
        | `HoAmbientOcclusion.hlsl` | `HS-LC-AO` |
        | `HoSpecular.hlsl` | `HS-LC-GGX` |
        | `HoMatCap.hlsl` | `HS-LC-MatCap` |
        | `HairLighting.hlsl` | `HS-LC-HairLobe`, `HS-LC-HairDualHighlight` |
        | Skin URP Rim / SSS plan | `HS-BSDF-Skin` adapter |

        ## Parallel algorithm policy

        `HS-LC-ThreeBandWeights` exposes all three coordinates and bands. A family adapter
        can add GGX, silk, hair lobes, SSS approximation, Rim, RimShade, or MatCap without
        duplicating the shadow math. If a Blender scene does not have a per-light provider,
        the wrappers remain usable with the static Light Direction and Light Color defaults.
        """
    ).strip() + "\n"
    with open(OUT_ARCH, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(architecture)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import_legacy_mn_groups()
    build_smoothstep()
    build_half_lambert()
    build_three_band_weights()
    build_ao()
    build_three_band_color()
    build_rim()
    build_matcap()
    build_ggx()
    build_hair_lobe()
    build_dual_hair()
    build_shader_wrapper("HS-BSDF-Toon", "HoShader common toon material adapter with ThreeBand, Rim and MatCap.", "toon")
    build_shader_wrapper("HS-BSDF-Cloth", "HoShader cloth adapter with ThreeBand, GGX and optional silk dual-lobe.", "cloth")
    build_shader_wrapper("HS-BSDF-Hair", "HoShader hair adapter with ThreeBand and dual strand highlights.", "hair")
    build_shader_wrapper("HS-BSDF-Skin", "HoShader stylized skin adapter with ThreeBand, GGX, SSS approximation and RimShade.", "skin")
    build_shader_wrapper("HS-BSDF-Effect", "HoShader effect adapter with layered color masks, ThreeBand, Rim and MatCap.", "effect")
    architecture_material = build_architecture_material()
    setup_demo_scene()
    # Make the architecture material available as a regular material asset.
    architecture_material.use_fake_user = True
    bpy.context.scene["hoshader_material_asset"] = "HoShader_NodeArchitecture"
    write_architecture_file()
    bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND)
    bpy.context.scene.render.filepath = OUT_PREVIEW
    try:
        bpy.ops.render.render(write_still=True)
    except Exception as exc:
        print("Preview render skipped:", exc)
    bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND)
    print("Saved", OUT_BLEND)
    print("Node groups:", len(bpy.data.node_groups))
    print("Materials:", len(bpy.data.materials))


if __name__ == "__main__":
    main()
