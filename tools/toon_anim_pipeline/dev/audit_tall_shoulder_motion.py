"""Audit how stock Tall Toon shoulder/sleeve motion relates to the IK solve.

Run with Blender 2.92 and the production Tall Toon template.  This is a
diagnostic only; it does not modify the addon.
"""

import importlib.util
import math
import sys
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
MODULE_NAME = "toon_anim_shoulder_audit"

installed = sys.modules.get("toon_anim_blender_addon")
if installed is not None:
    try:
        installed.unregister()
    except Exception:
        pass
    sys.modules.pop("toon_anim_blender_addon", None)

spec = importlib.util.spec_from_file_location(MODULE_NAME, str(ADDON))
addon = importlib.util.module_from_spec(spec)
sys.modules[MODULE_NAME] = addon
spec.loader.exec_module(addon)
addon.register()


def error(actual, expected):
    translation = (actual.translation - expected.translation).length
    rotation = math.degrees(actual.to_quaternion().rotation_difference(expected.to_quaternion()).angle)
    rotation = min(abs(rotation), abs(360.0 - rotation))
    scale = (actual.to_scale() - expected.to_scale()).length
    return translation, rotation, scale


context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings
settings.auto_switch_animation = False
if not scene.toon_anim_assets:
    assert bpy.ops.toon_anim.scan_assets() == {"FINISHED"}

script_args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
clip_name = script_args[0] if script_args else "smooch"

asset = next(
    item
    for item in scene.toon_anim_assets
    if item.kind == "animation"
    and item.name == clip_name
    and item.body == "dgl"
    and item.bottom == "shorts"
    and item.part == "legs"
)

rig = addon._find_tall_toon_control_rig(context)
assert rig
addon._bind_animation_triplet_with_tall_preview(context, asset)
parts = addon._tall_rig_parts_from_metadata(context, rig)
driver_map = addon._tall_rig_driver_map(parts)
baselines = addon._tall_rig_driver_baselines(context, rig, parts)

driver_data = {}
for part, mapping in driver_map.items():
    for deform_name, mechanism_name in mapping.items():
        delta = addon._tall_rig_driver_delta(rig, part, deform_name)
        driver_data[(part, deform_name)] = {
            "base": baselines[(part, deform_name)].copy(),
            "initial": delta.inverse_matrix.inverted_safe(),
            "mechanism": mechanism_name,
        }


def desired_mechanism(source, part, deform_name):
    data = driver_data[(part, deform_name)]
    return source @ data["base"].inverted_safe() @ data["initial"]


source_actions = {part: parts[part].animation_data.action for part in addon.PARTS}
start = min(addon._action_frame_start(action) for action in source_actions.values())
end = max(addon._action_frame_end(action) for action in source_actions.values())

print("TT_SHOULDER_AUDIT", clip_name, start, end)
scene.frame_set(start)
for side, source_side in (("L", "left"), ("R", "right")):
    print("rest_positions", side)
    for name in (
        "def_%s_shoulder" % source_side,
        "def_%s_sleeve_long" % source_side,
        "def_%s_sleeve_short" % source_side,
    ):
        matrix = addon._tall_world_pose_matrix(parts["torso"], name)
        print(" ", name, tuple(round(float(value), 5) for value in matrix.translation))
for side, source_side in (("L", "left"), ("R", "right")):
    names = (
        "def_%s_shoulder" % source_side,
        "def_%s_sleeve_long" % source_side,
        "def_%s_sleeve_short" % source_side,
    )
    relative_max = {name: [0.0, 0.0, 0.0] for name in names[1:]}
    sleeve_pair_max = [0.0, 0.0, 0.0]
    source_variation = {name: [0.0, 0.0, 0.0] for name in names}
    initial_desired = None
    initial_by_name = {}
    for frame in range(start, end + 1):
        scene.frame_set(frame)
        context.view_layer.update()
        desired = {
            name: desired_mechanism(
                addon._tall_world_pose_matrix(parts["torso"], name),
                "torso",
                name,
            )
            for name in names
        }
        if initial_desired is None:
            initial_desired = desired[names[0]].copy()
            initial_by_name = {name: matrix.copy() for name, matrix in desired.items()}
        for name in names:
            values = error(desired[name], initial_by_name[name])
            source_variation[name] = [
                max(source_variation[name][index], values[index]) for index in range(3)
            ]
        shoulder_delta = initial_desired.inverted_safe() @ desired[names[0]]
        for name in names[1:]:
            piece_delta = initial_by_name[name].inverted_safe() @ desired[name]
            values = error(piece_delta, shoulder_delta)
            relative_max[name] = [
                max(relative_max[name][index], values[index]) for index in range(3)
            ]
        long_delta = initial_by_name[names[1]].inverted_safe() @ desired[names[1]]
        short_delta = initial_by_name[names[2]].inverted_safe() @ desired[names[2]]
        values = error(short_delta, long_delta)
        sleeve_pair_max = [max(sleeve_pair_max[index], values[index]) for index in range(3)]
    print("side", side)
    for name in names:
        print(" variation", name, source_variation[name])
    for name in names[1:]:
        print(" sleeve_vs_shoulder_delta", name, relative_max[name])
    print(" sleeve_short_vs_long_delta", sleeve_pair_max)

addon._retarget_tall_rig_stock_preview(context, rig)
action = rig.animation_data.action
for side, source_side in (("L", "left"), ("R", "right")):
    print("converted", side)
    for deform_name in (
        "def_%s_shoulder" % source_side,
        "def_%s_sleeve_long" % source_side,
        "def_%s_sleeve_short" % source_side,
    ):
        group_name = addon.TALL_TOON_RIG_DRIVER_PREFIX + "torso__" + deform_name
        curves = [curve for curve in action.fcurves if curve.group and curve.group.name == group_name]
        spans = []
        for curve in curves:
            values = [float(key.co.y) for key in curve.keyframe_points]
            spans.append((curve.data_path.rsplit(".", 1)[-1], curve.array_index, max(values) - min(values)))
        print(" correction_spans", deform_name, spans)

print("TT_SHOULDER_AUDIT_OK")
