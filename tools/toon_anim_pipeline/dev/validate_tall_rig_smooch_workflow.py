"""Validate the user's exact stock-smooch-to-new-IK-animation workflow.

Run from the repository root with Blender 2.92::

    blender-2.92.0-windows64/blender.exe --background \
      anim_work/BlendProjects/Tall_Toon_Animation_Rig_Template.blend \
      --python tools/toon_anim_pipeline/dev/validate_tall_rig_smooch_workflow.py

The public ``Load as Editable IK`` operation must produce one animator-facing
full-coverage clip without leaving Stock Preview active.  Trimming and clearing
then operate on the complete linked set, so hidden game skeleton channels cannot
keep moving after the visible IK keys have been removed.

Nothing is saved.
"""

import importlib.util
import sys
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON_PATH = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
SOURCE_MODULE_NAME = "toon_anim_smooch_workflow_validation"
EPSILON = 0.0001


def _unload_installed_toon_addons():
    """Release the installed legacy or split Toon add-ons before loading source."""
    for name in (
        "toon_ik_animation_addon",
        "toon_cog_animation_addon",
        "toon_prop_animation_addon",
        "toon_anim_blender_addon",
    ):
        module = sys.modules.get(name)
        if module is not None:
            try:
                module.unregister()
            except Exception:
                pass
            sys.modules.pop(name, None)
    core = sys.modules.get("toon_anim_core")
    if core is not None:
        for feature in ("PROPS", "COG", "TOON_IK"):
            try:
                while feature in core._ACTIVE_FEATURES:
                    core.unregister_feature(feature)
            except Exception:
                break
        sys.modules.pop("toon_anim_core", None)
    assert not hasattr(bpy.types.Scene, "toon_anim_settings"), (
        "Toon settings are still registered after unloading the installed add-ons."
    )


def load_workspace_addon():
    _unload_installed_toon_addons()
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


def linked_actions(addon, context, rig, parts):
    control = addon._validate_active_tall_control_clip_set(context, rig)
    assert control and bool(control.get(addon.TALL_TOON_CONTROL_CLIP_TAG))
    support_names = addon._tall_control_clip_support_actions(control)
    assert set(support_names) == set(addon.PARTS), support_names
    support = {}
    for part in addon.PARTS:
        action = bpy.data.actions.get(support_names[part])
        assert action is not None, (part, support_names[part])
        assert parts[part].animation_data
        assert parts[part].animation_data.action is action
        assert action.get("toon_tall_support_for", "") == control.name
        support[part] = action
    return control, support


def assert_empty_internal_support(addon, support):
    for part in addon.PARTS:
        action = support[part]
        assert bool(action.get("toon_tall_internal_support")), (part, action.name)
        assert len(action.fcurves) == 0, (part, action.name, len(action.fcurves))


def live_output(addon, context, parts, frame):
    context.scene.frame_set(int(frame))
    context.view_layer.update()
    return {
        (part, bone): addon._tall_world_pose_matrix(parts[part], bone).copy()
        for part, mapping in addon._tall_rig_driver_map(parts).items()
        for bone in mapping
    }


def maximum_matrix_error(addon, actual, expected):
    maximum = [0.0, 0.0, 0.0]
    for key, expected_matrix in expected.items():
        error = addon._tall_matrix_error(actual[key], expected_matrix)
        maximum = [max(maximum[index], error[index]) for index in range(3)]
    return maximum


def assert_negligible(error, label):
    assert error[0] < 0.0001, (label, error)
    assert error[1] < 0.001, (label, error)
    assert error[2] < 0.0001, (label, error)


addon = load_workspace_addon()
context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings

assert tuple(addon.bl_info["version"]) >= (0, 9, 0), addon.bl_info["version"]
if not scene.toon_anim_assets:
    operator_finished(bpy.ops.toon_anim.scan_assets(), "Scan Assets")

rig = addon._find_tall_toon_control_rig(context)
assert rig is not None, "The v0.9 template has no Tall Toon IK rig."
assert not addon._tall_rig_needs_endpoint_upgrade(rig)
parts = addon._tall_rig_parts_from_metadata(context, rig)
assert set(parts) == set(addon.PARTS)

# Select smooch in Toon Assets and use the same public button exposed as
# "Load as Editable IK".  Merely selecting the row is intentionally inert.
settings.auto_switch_animation = False
scene.toon_anim_asset_index = find_smooch_asset(scene)
operator_finished(bpy.ops.toon_anim.import_animation_triplet(), "Load as Editable IK")

assert not addon._tall_rig_stock_preview_active(rig)
assert context.view_layer.objects.active is rig
assert context.mode == "POSE"
assert all(parts[part].hide_select for part in addon.PARTS)
assert bool(rig.get(addon.TALL_TOON_RIG_FULL_COVERAGE_PROP))

driver_map = addon._tall_rig_driver_map(parts)
for part in addon.PARTS:
    expected = {bone.name for bone in parts[part].pose.bones}
    assert set(driver_map[part]) == expected, (
        part,
        sorted(expected - set(driver_map[part])),
    )
driver_count = sum(len(mapping) for mapping in driver_map.values())
assert driver_count == sum(len(parts[part].pose.bones) for part in addon.PARTS)

control, support = linked_actions(addon, context, rig, parts)
actions = [control] + [support[part] for part in addon.PARTS]
assert control.get("toon_tall_control_source", "").lower() == "smooch"
assert int(control.get("toon_tall_internal_support_curve_count", -1)) == 0
assert control.fcurves, "The converted smooch control clip has no IK animation."
assert_empty_internal_support(addon, support)

clip_start = int(control["toon_tall_control_frame_start"])
clip_end = int(control["toon_tall_control_frame_end"])
assert clip_end - clip_start + 1 == 153, (clip_start, clip_end)
assert (scene.frame_start, scene.frame_end) == (clip_start, clip_end)

# Frame 80 in the 153-frame stock clip is well inside the editable animation
# and leaves enough future motion to prove that trimming really stops it.
trim_frame = clip_start + 80
assert clip_start < trim_frame < clip_end
boundary_before = live_output(addon, context, parts, trim_frame)
future_probe_frame = min(clip_end, trim_frame + 18)
future_before = live_output(addon, context, parts, future_probe_frame)
future_motion_before = maximum_matrix_error(addon, future_before, boundary_before)
assert future_motion_before[0] > 0.001 or future_motion_before[1] > 0.1, (
    "The selected smooch trim point has no meaningful future motion.",
    future_motion_before,
)
future_keys_before = sum(
    1
    for action in actions
    for curve in action.fcurves
    for point in curve.keyframe_points
    if float(point.co.x) > trim_frame + EPSILON
)
assert future_keys_before > 0

scene.frame_set(trim_frame)
operator_finished(
    bpy.ops.toon_anim.trim_tall_toon_control_clip_after(),
    "Trim Clip After Playhead",
)
assert not addon._tall_rig_stock_preview_active(rig)
assert int(control["toon_tall_control_frame_start"]) == clip_start
assert int(control["toon_tall_control_frame_end"]) == trim_frame
assert (scene.frame_start, scene.frame_end, scene.frame_current) == (
    clip_start,
    trim_frame,
    trim_frame,
)
for action in actions:
    assert all(
        float(point.co.x) <= trim_frame + EPSILON
        for curve in action.fcurves
        for point in curve.keyframe_points
    ), action.name
    assert all(int(marker.frame) <= trim_frame for marker in action.pose_markers)
assert_empty_internal_support(addon, support)

boundary_after = live_output(addon, context, parts, trim_frame)
boundary_error = maximum_matrix_error(addon, boundary_after, boundary_before)
assert_negligible(boundary_error, "trim boundary")
trim_held = live_output(addon, context, parts, trim_frame + 25)
trim_hold_error = maximum_matrix_error(addon, trim_held, boundary_before)
assert_negligible(trim_hold_error, "trim hold")

# Clear the trimmed animation at a current pose, matching the user's workflow
# of keeping an earlier pose and rebuilding the rest as a wand cast.
clear_frame = trim_frame - 16
assert clip_start < clear_frame < trim_frame
clear_pose_before = live_output(addon, context, parts, clear_frame)
scene.frame_set(clear_frame)
operator_finished(
    bpy.ops.toon_anim.clear_tall_toon_control_clip_to_current_pose(),
    "Clear Clip to Current Pose",
)
assert not addon._tall_rig_stock_preview_active(rig)
assert int(control["toon_tall_control_frame_start"]) == clear_frame
assert int(control["toon_tall_control_frame_end"]) == clear_frame
assert (scene.frame_start, scene.frame_end, scene.frame_current) == (
    clear_frame,
    clear_frame,
    clear_frame,
)
assert settings.anim_splice_start == clear_frame
assert settings.anim_splice_end == clear_frame
for action in actions:
    assert not action.pose_markers, action.name
    for curve in action.fcurves:
        assert len(curve.keyframe_points) == 1, (action.name, curve.data_path)
        point = curve.keyframe_points[0]
        assert abs(float(point.co.x) - clear_frame) <= EPSILON
        assert point.interpolation == "CONSTANT"
        assert curve.extrapolation == "CONSTANT"
assert_empty_internal_support(addon, support)

clear_pose_after = live_output(addon, context, parts, clear_frame)
clear_pose_error = maximum_matrix_error(addon, clear_pose_after, clear_pose_before)
assert_negligible(clear_pose_error, "clear pose")
clear_held = live_output(addon, context, parts, clear_frame + 30)
clear_hold_error = maximum_matrix_error(addon, clear_held, clear_pose_before)
assert_negligible(clear_hold_error, "clear hold")

assert rig.animation_data and rig.animation_data.action is control
for part in addon.PARTS:
    assert parts[part].animation_data
    assert parts[part].animation_data.action is support[part]

print("TT_TALL_SMOOCH_WORKFLOW")
print("source_range", (clip_start, clip_end), "trimmed_to", trim_frame)
print("full_coverage_drivers", driver_count, "support_curves", 0)
print("future_keys_removed", future_keys_before, "future_motion_before", future_motion_before)
print("trim_boundary_error", boundary_error, "trim_hold_error", trim_hold_error)
print("cleared_at", clear_frame, "clear_pose_error", clear_pose_error)
print("clear_hold_error", clear_hold_error)
print("TT_TALL_SMOOCH_WORKFLOW_OK")
