"""Diagnose shoulder motion after deleting only visible Tall IK keys.

Run from the repository root with Blender 2.92::

    blender-2.92.0-windows64/blender.exe --background \
      anim_work/BlendProjects/Tall_Toon_Animation_Rig_Template.blend \
      --python tools/toon_anim_pipeline/dev/diagnose_tall_rig_manual_delete_shoulders.py

This intentionally reproduces the misleading Dope Sheet workflow: all
animator-facing control bones are selected, so ``A`` + Delete removes their
visible keys but does not touch the locked, hidden ``DRV_*`` correction curves
in the same linked clip.  It then verifies that the production
``Clear Clip to Current Pose`` operation clears that hidden motion too.

Nothing is saved.
"""

import importlib.util
import math
import re
import sys
from collections import OrderedDict
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON_PATH = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
SOURCE_MODULE_NAME = "toon_anim_manual_delete_shoulder_diagnostic"
POSE_BONE_PATH = re.compile(r'^pose\.bones\["((?:\\.|[^"\\])*)"\]')
SHOULDER_OUTPUTS = (
    "def_left_shoulder",
    "def_left_sleeve_long",
    "def_left_sleeve_short",
    "def_right_shoulder",
    "def_right_sleeve_long",
    "def_right_sleeve_short",
)


def load_workspace_addon():
    installed = sys.modules.get("toon_anim_blender_addon")
    if installed is not None:
        installed.unregister()
        sys.modules.pop("toon_anim_blender_addon", None)
    elif hasattr(bpy.types.Scene, "toon_anim_settings"):
        raise AssertionError("Registered Toon properties have no loaded add-on module.")

    spec = importlib.util.spec_from_file_location(SOURCE_MODULE_NAME, str(ADDON_PATH))
    assert spec and spec.loader, ADDON_PATH
    module = importlib.util.module_from_spec(spec)
    sys.modules[SOURCE_MODULE_NAME] = module
    spec.loader.exec_module(module)
    module.register()
    return module


def operator_finished(result, label):
    assert "FINISHED" in result, "%s returned %r" % (label, result)


def find_smooch_asset(scene):
    for index, item in enumerate(scene.toon_anim_assets):
        if (
            item.kind == "animation"
            and item.name == "smooch"
            and item.body == "dgl"
            and item.bottom == "shorts"
            and item.part == "legs"
        ):
            return index
    raise AssertionError("Could not find the dgl/shorts/smooch Toon Assets row.")


def fcurve_bone_name(curve):
    match = POSE_BONE_PATH.match(curve.data_path)
    if not match:
        return ""
    return match.group(1).replace('\\"', '"').replace('\\\\', '\\')


def delete_visible_control_keys(action, selected_control_names):
    """Model Dope Sheet A + Delete with Only Selected controls enabled."""
    removed = 0
    touched_curves = 0
    for curve in action.fcurves:
        if fcurve_bone_name(curve) not in selected_control_names:
            continue
        touched_curves += 1
        for point in reversed(curve.keyframe_points):
            try:
                curve.keyframe_points.remove(point, fast=True)
            except TypeError:
                curve.keyframe_points.remove(point)
            removed += 1
        curve.update()
    return touched_curves, removed


def pose_output(addon, torso, frame):
    bpy.context.scene.frame_set(int(frame))
    bpy.context.view_layer.update()
    return {
        name: addon._tall_world_pose_matrix(torso, name).copy()
        for name in SHOULDER_OUTPUTS
    }


def matrix_error(addon, actual, expected):
    maximum = [0.0, 0.0, 0.0]
    for name, expected_matrix in expected.items():
        error = addon._tall_matrix_error(actual[name], expected_matrix)
        maximum = [max(maximum[index], error[index]) for index in range(3)]
    return maximum


def output_motion(addon, torso, frames, reference=None):
    frames = list(frames)
    assert frames
    first = pose_output(addon, torso, frames[0])
    reference = reference or first
    max_from_reference = [0.0, 0.0, 0.0]
    max_frame_step = [0.0, 0.0, 0.0]
    previous = first
    worst_reference_frame = frames[0]
    worst_step_frame = frames[0]
    per_bone_rotation = OrderedDict((name, 0.0) for name in SHOULDER_OUTPUTS)
    for frame in frames:
        current = first if frame == frames[0] else pose_output(addon, torso, frame)
        from_reference = matrix_error(addon, current, reference)
        step = matrix_error(addon, current, previous)
        if from_reference[1] > max_from_reference[1]:
            worst_reference_frame = frame
        if step[1] > max_frame_step[1]:
            worst_step_frame = frame
        max_from_reference = [
            max(max_from_reference[index], from_reference[index]) for index in range(3)
        ]
        max_frame_step = [max(max_frame_step[index], step[index]) for index in range(3)]
        for name in SHOULDER_OUTPUTS:
            rotation = math.degrees(
                current[name].to_quaternion().rotation_difference(reference[name].to_quaternion()).angle
            )
            per_bone_rotation[name] = max(per_bone_rotation[name], min(abs(rotation), abs(360.0 - rotation)))
        previous = current
    return {
        "from_reference": max_from_reference,
        "frame_step": max_frame_step,
        "worst_reference_frame": worst_reference_frame,
        "worst_step_frame": worst_step_frame,
        "per_bone_rotation": per_bone_rotation,
    }


def driver_curve_summary(action, bone_names):
    result = OrderedDict()
    for output_name in bone_names:
        driver_name = "DRV_torso__" + output_name
        curves = [curve for curve in action.fcurves if fcurve_bone_name(curve) == driver_name]
        result[driver_name] = {
            "curves": len(curves),
            "keys": sum(len(curve.keyframe_points) for curve in curves),
            "changing_curves": sum(
                1
                for curve in curves
                if curve.keyframe_points
                and max(float(point.co.y) for point in curve.keyframe_points)
                - min(float(point.co.y) for point in curve.keyframe_points)
                > 0.000001
            ),
            "paths": sorted(
                "%s[%s]" % (curve.data_path, curve.array_index)
                for curve in curves
                if curve.keyframe_points
            ),
        }
    return result


addon = load_workspace_addon()
context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings

if not scene.toon_anim_assets:
    operator_finished(bpy.ops.toon_anim.scan_assets(), "Scan Assets")
scene.toon_anim_asset_index = find_smooch_asset(scene)
settings.auto_switch_animation = False
operator_finished(bpy.ops.toon_anim.import_animation_triplet(), "Load as Editable IK")

rig = addon._find_tall_toon_control_rig(context)
assert rig is not None
parts = addon._tall_rig_parts_from_metadata(context, rig)
torso = parts["torso"]
action = addon._validate_active_tall_control_clip_set(context, rig)
assert action is not None and bool(action.get(addon.TALL_TOON_CONTROL_CLIP_TAG))
assert not addon._tall_rig_stock_preview_active(rig)

source_start = int(action["toon_tall_control_frame_start"])
source_end = int(action["toon_tall_control_frame_end"])
delete_frame = source_start + ((source_end - source_start) // 2)
scene.frame_set(delete_frame)
context.view_layer.update()

selected_controls = {
    bone.name
    for bone in rig.data.bones
    if bone.select and bone.name in addon.TALL_TOON_RIG_CONTROL_NAMES
}
assert selected_controls == set(addon.TALL_TOON_RIG_CONTROL_NAMES), sorted(selected_controls)
visible_curves, removed_visible_keys = delete_visible_control_keys(action, selected_controls)
assert removed_visible_keys > 0
context.view_layer.update()

surviving_keyed_curves = [curve for curve in action.fcurves if curve.keyframe_points]
surviving_driver_curves = [
    curve
    for curve in surviving_keyed_curves
    if fcurve_bone_name(curve).startswith(addon.TALL_TOON_RIG_DRIVER_PREFIX)
]
surviving_non_driver_curves = [
    curve
    for curve in surviving_keyed_curves
    if not fcurve_bone_name(curve).startswith(addon.TALL_TOON_RIG_DRIVER_PREFIX)
]
assert surviving_driver_curves
assert not surviving_non_driver_curves, [curve.data_path for curve in surviving_non_driver_curves[:10]]
surviving_driver_curve_count = len(surviving_driver_curves)
surviving_driver_key_count = sum(
    len(curve.keyframe_points) for curve in surviving_driver_curves
)

manual_delete_reference = pose_output(addon, torso, source_start)
manual_delete_motion = output_motion(
    addon,
    torso,
    range(source_start, source_end + 1),
    reference=manual_delete_reference,
)
shoulder_drivers = driver_curve_summary(action, SHOULDER_OUTPUTS)
for driver_name, summary in shoulder_drivers.items():
    assert summary["curves"] == 10, (driver_name, summary)
    assert summary["keys"] > 0, (driver_name, summary)

# The production clear command must include all hidden DRV channels and turn
# the currently visible result into a single held pose.
scene.frame_set(delete_frame)
context.view_layer.update()
clear_pose = pose_output(addon, torso, delete_frame)
operator_finished(
    bpy.ops.toon_anim.clear_tall_toon_control_clip_to_current_pose(),
    "Clear Clip to Current Pose",
)
cleared_motion = output_motion(
    addon,
    torso,
    range(source_start, source_end + 1),
    reference=clear_pose,
)
assert cleared_motion["from_reference"][0] < 0.0001, cleared_motion
assert cleared_motion["from_reference"][1] < 0.001, cleared_motion
assert cleared_motion["from_reference"][2] < 0.0001, cleared_motion

cleared_keyed_curves = [curve for curve in action.fcurves if curve.keyframe_points]
assert all(len(curve.keyframe_points) == 1 for curve in cleared_keyed_curves)
assert all(curve.keyframe_points[0].interpolation == "CONSTANT" for curve in cleared_keyed_curves)

print("TT_TALL_MANUAL_DELETE_SHOULDER_DIAGNOSTIC")
print("source_range", (source_start, source_end), "delete_frame", delete_frame)
print("selected_visible_controls", len(selected_controls), sorted(selected_controls))
print("visible_curves_emptied", visible_curves, "visible_keys_removed", removed_visible_keys)
print(
    "surviving_hidden_driver_curves",
    surviving_driver_curve_count,
    "surviving_hidden_driver_keys",
    surviving_driver_key_count,
)
print("manual_delete_motion", manual_delete_motion)
for driver_name, summary in shoulder_drivers.items():
    print("surviving_shoulder_driver", driver_name, summary)
print("clear_to_current_pose_motion", cleared_motion)
print("cleared_keyed_curves", len(cleared_keyed_curves), "keys_each", 1)
print("TT_TALL_MANUAL_DELETE_SHOULDER_DIAGNOSTIC_OK")
