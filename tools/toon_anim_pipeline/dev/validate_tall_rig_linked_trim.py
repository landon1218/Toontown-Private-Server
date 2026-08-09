"""Validate the production transactional linked Tall-clip trim operation.

Run with Blender 2.92 against the generated Tall rig template::

    blender-2.92.0-windows64/blender.exe --background \
      anim_work/BlendProjects/Tall_Toon_Animation_Rig_Template.blend \
      --python tools/toon_anim_pipeline/dev/validate_tall_rig_linked_trim.py

The production helper/operator keeps the current frame, removes every key strictly after it
from the Tall control action and all three linked support actions, inserts an
exact boundary sample on every animated curve, and changes the linked clip and
scene end frame together.  It also preserves an incoming Bezier segment by
splitting that segment at the boundary instead of changing its shape.

Nothing is saved.
"""

import importlib.util
import math
import sys
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON_PATH = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
SOURCE_MODULE_NAME = "toon_anim_linked_trim_validation"
EPSILON = 0.0001


def load_workspace_addon():
    installed = sys.modules.get("toon_anim_blender_addon")
    if installed is not None:
        installed.unregister()
        sys.modules.pop("toon_anim_blender_addon", None)
    elif hasattr(bpy.types.Scene, "toon_anim_settings"):
        raise AssertionError("Registered Toon properties have no loaded add-on module.")
    spec = importlib.util.spec_from_file_location(SOURCE_MODULE_NAME, str(ADDON_PATH))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[SOURCE_MODULE_NAME] = module
    spec.loader.exec_module(module)
    module.register()
    return module


def operator_finished(result, label):
    assert "FINISHED" in result, "%s returned %r" % (label, result)


def find_walk_asset(scene):
    for index, item in enumerate(scene.toon_anim_assets):
        if (
            item.kind == "animation"
            and item.name == "walk"
            and item.body == "dgl"
            and item.bottom == "shorts"
            and item.part == "legs"
        ):
            return index
    raise AssertionError("Could not find the dgl/shorts/walk Toon Assets row.")


def action_fingerprint(action):
    return tuple(
        (
            curve.data_path,
            int(curve.array_index),
            curve.extrapolation,
            tuple(
                (
                    round(float(point.co.x), 6),
                    round(float(point.co.y), 9),
                    point.type,
                    point.interpolation,
                    point.handle_left_type,
                    point.handle_right_type,
                    tuple(round(float(value), 9) for value in point.handle_left),
                    tuple(round(float(value), 9) for value in point.handle_right),
                )
                for point in curve.keyframe_points
            ),
        )
        for curve in sorted(action.fcurves, key=lambda item: (item.data_path, item.array_index))
    )


def linked_actions(addon, context, rig):
    control = addon._validate_active_tall_control_clip_set(context, rig)
    if not control or not bool(control.get(addon.TALL_TOON_CONTROL_CLIP_TAG)):
        raise RuntimeError("Activate a linked Tall control clip before trimming.")
    support_names = addon._tall_control_clip_support_actions(control)
    support = {part: bpy.data.actions.get(support_names.get(part, "")) for part in addon.PARTS}
    if any(action is None for action in support.values()):
        raise RuntimeError("The linked Tall clip is missing support actions.")
    for part, action in support.items():
        if action.get("toon_tall_support_for", "") != control.name:
            raise RuntimeError("The %s support action is not owned by the active clip." % part)
    return control, support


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


addon = load_workspace_addon()
context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings
if not scene.toon_anim_assets:
    operator_finished(bpy.ops.toon_anim.scan_assets(), "Scan Assets")
rig = addon._find_tall_toon_control_rig(context)
assert rig and not addon._tall_rig_needs_endpoint_upgrade(rig)
parts = addon._tall_rig_parts_from_metadata(context, rig)

settings.auto_switch_animation = False
scene.toon_anim_asset_index = find_walk_asset(scene)
operator_finished(bpy.ops.toon_anim.import_animation_triplet(), "Load Walk Preview")
if addon._tall_rig_stock_preview_active(rig):
    operator_finished(bpy.ops.toon_anim.convert_tall_toon_stock_animation(), "Convert Walk")
control, support = linked_actions(addon, context, rig)
actions = [control] + [support[part] for part in addon.PARTS]
clip_start = int(control["toon_tall_control_frame_start"])
clip_end = int(control["toon_tall_control_frame_end"])
trim_frame = clip_start + max(2, (clip_end - clip_start) // 2)
assert clip_start < trim_frame < clip_end

# Add one deliberately sparse AUTO Bezier curve spanning the boundary.  This
# ensures the operation preserves user-authored easing, not only dense linear
# keys produced by stock conversion.
rig["tt_linked_trim_probe"] = 0.0
probe_path = '["tt_linked_trim_probe"]'
probe = control.fcurves.new(data_path=probe_path, index=0, action_group="Trim Validation")
probe_points = (
    (float(clip_start), 0.25),
    (float(trim_frame - 5), 3.5),
    (float(trim_frame + 4), -2.25),
    (float(clip_end), 1.75),
)
for frame, value in probe_points:
    point = probe.keyframe_points.insert(frame, value)
    point.type = "BREAKDOWN" if frame == float(trim_frame - 5) else "KEYFRAME"
    point.interpolation = "BEZIER"
    point.handle_left_type = "AUTO_CLAMPED"
    point.handle_right_type = "AUTO_CLAMPED"
probe.extrapolation = "CONSTANT"
probe.update()
probe_before = {
    round(clip_start + step * 0.125, 3): float(probe.evaluate(clip_start + step * 0.125))
    for step in range(int((trim_frame - clip_start) / 0.125) + 1)
}

# A second AUTO Bezier probe already has a key exactly on the boundary.  When
# future keys disappear Blender would normally recalculate its automatic
# incoming handles; the trim freezes that incoming segment first.
rig["tt_linked_trim_exact_probe"] = 0.0
exact_probe_path = '["tt_linked_trim_exact_probe"]'
exact_probe = control.fcurves.new(
    data_path=exact_probe_path,
    index=0,
    action_group="Trim Validation",
)
for frame, value in (
    (float(clip_start), -1.0),
    (float(trim_frame - 4), 2.25),
    (float(trim_frame), 0.5),
    (float(trim_frame + 5), 4.0),
    (float(clip_end), -0.75),
):
    point = exact_probe.keyframe_points.insert(frame, value)
    point.interpolation = "BEZIER"
    point.handle_left_type = "AUTO_CLAMPED"
    point.handle_right_type = "AUTO_CLAMPED"
exact_probe.extrapolation = "CONSTANT"
exact_probe.update()
exact_probe_before = {
    round(clip_start + step * 0.125, 3): float(
        exact_probe.evaluate(clip_start + step * 0.125)
    )
    for step in range(int((trim_frame - clip_start) / 0.125) + 1)
}

retained_output = {
    frame: live_output(addon, context, parts, frame)
    for frame in range(clip_start, trim_frame + 1)
}
boundary_output = retained_output[trim_frame]
future_output = live_output(addon, context, parts, trim_frame + 3)
future_motion = maximum_matrix_error(addon, future_output, boundary_output)
assert future_motion[0] > 0.001 or future_motion[1] > 0.1

# Modifier preflight must reject the whole operation before touching any of the
# four actions.  A modifier can continue changing a curve beyond its last key.
modifier = probe.modifiers.new("NOISE")
modifier.strength = 0.1
preflight_fingerprints = {action: action_fingerprint(action) for action in actions}
try:
    addon._trim_active_tall_control_clip_after(context, rig=rig, frame=trim_frame)
    raise AssertionError("Active FCurve modifier was not rejected.")
except RuntimeError as error:
    assert "modifier" in str(error).lower(), error
assert all(action_fingerprint(action) == preflight_fingerprints[action] for action in actions)
probe.modifiers.remove(modifier)

# A failure after the control action mutates must roll every key and timeline
# value back, proving that a linked set can never be half-trimmed.
rollback_fingerprints = {action: action_fingerprint(action) for action in actions}
rollback_range = (scene.frame_start, scene.frame_end, scene.frame_current)
original_apply = addon._tall_control_trim_apply_curve_after
apply_calls = [0]


def fail_during_production_trim(plan, frame):
    result = original_apply(plan, frame)
    apply_calls[0] += 1
    if apply_calls[0] == 5:
        raise RuntimeError("Simulated linked-trim failure")
    return result


addon._tall_control_trim_apply_curve_after = fail_during_production_trim
try:
    addon._trim_active_tall_control_clip_after(context, rig=rig, frame=trim_frame)
    raise AssertionError("Simulated trim failure did not fail.")
except RuntimeError as error:
    assert "Simulated" in str(error), error
finally:
    addon._tall_control_trim_apply_curve_after = original_apply
assert all(action_fingerprint(action) == rollback_fingerprints[action] for action in actions)
assert (scene.frame_start, scene.frame_end, scene.frame_current) == rollback_range
assert int(control["toon_tall_control_frame_end"]) == clip_end

# Commit the real operation.
scene.frame_set(trim_frame)
production_plans = {
    action: [addon._tall_control_trim_plan_curve_after(curve, trim_frame) for curve in action.fcurves]
    for action in actions
}
inserted = sum(
    1
    for plans in production_plans.values()
    for plan in plans
    if not plan.get("empty") and plan.get("exact") is None
)
removed = sum(
    1
    for action in actions
    for curve in action.fcurves
    for point in curve.keyframe_points
    if float(point.co.x) > trim_frame + EPSILON
)
operator_finished(
    bpy.ops.toon_anim.trim_tall_toon_control_clip_after(),
    "Trim Linked Clip After Playhead",
)
trimmed_actions = [control] + [support[part] for part in addon.PARTS]
assert trimmed_actions == actions
assert inserted > 0 and removed > 0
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
    if action.fcurves:
        assert addon._anim_splice_action_range(action)[1] == trim_frame, action.name
    assert all(int(marker.frame) <= trim_frame for marker in action.pose_markers)
    for curve in action.fcurves:
        if not curve.keyframe_points:
            continue
        boundary_keys = [
            point for point in curve.keyframe_points
            if abs(float(point.co.x) - trim_frame) <= EPSILON
        ]
        assert boundary_keys, (action.name, curve.data_path, curve.array_index)
        assert curve.extrapolation == "CONSTANT"
        assert abs(float(curve.evaluate(trim_frame + 100)) - float(curve.evaluate(trim_frame))) < 0.0001

probe_after = control.fcurves.find(probe_path, index=0)
assert probe_after is not None
probe_error = max(
    abs(float(probe_after.evaluate(frame)) - expected)
    for frame, expected in probe_before.items()
)
assert probe_error < 0.0001, probe_error
exact_probe_after = control.fcurves.find(exact_probe_path, index=0)
assert exact_probe_after is not None
exact_probe_error = max(
    abs(float(exact_probe_after.evaluate(frame)) - expected)
    for frame, expected in exact_probe_before.items()
)
assert exact_probe_error < 0.0001, exact_probe_error

retained_maximum = [0.0, 0.0, 0.0]
for frame, expected in retained_output.items():
    error = maximum_matrix_error(addon, live_output(addon, context, parts, frame), expected)
    retained_maximum = [max(retained_maximum[index], error[index]) for index in range(3)]
assert retained_maximum[0] < 0.0001, retained_maximum
assert retained_maximum[1] < 0.001, retained_maximum
assert retained_maximum[2] < 0.0001, retained_maximum

held_output = live_output(addon, context, parts, trim_frame + 20)
hold_error = maximum_matrix_error(addon, held_output, boundary_output)
assert hold_error[0] < 0.0001, hold_error
assert hold_error[1] < 0.001, hold_error
assert hold_error[2] < 0.0001, hold_error

# Visual baking is the first half of Bake + Export Tall Rig.  Its actions must
# contain exactly the trimmed inclusive scene range and then restore controls.
scene.frame_set(trim_frame)
bake_state = addon._begin_tall_rig_visual_bake(context, rig)
try:
    assert len(bake_state["baked_actions"]) == 3
    for baked in bake_state["baked_actions"]:
        assert baked.fcurves, baked.name
        assert addon._anim_splice_action_range(baked) == (clip_start, trim_frame), (
            baked.name,
            addon._anim_splice_action_range(baked),
        )
finally:
    addon._restore_tall_rig_visual_bake(context, bake_state, remove_baked=True)

assert rig.animation_data and rig.animation_data.action is control
for part in addon.PARTS:
    assert parts[part].animation_data and parts[part].animation_data.action is support[part]

# Clear the trimmed clip to a single evaluated pose through the second public
# production operator.  Test its independent modifier preflight and rollback
# before committing the destructive operation.
clear_frame = clip_start + max(1, (trim_frame - clip_start) // 2)
assert clip_start <= clear_frame <= trim_frame
clear_pose_before = live_output(addon, context, parts, clear_frame)
clear_future_before = live_output(addon, context, parts, min(trim_frame, clear_frame + 3))
clear_future_motion = maximum_matrix_error(addon, clear_future_before, clear_pose_before)
for action_index, action in enumerate(actions):
    action.pose_markers.new("TT_Clear_Current_%s" % action_index).frame = clear_frame
    action.pose_markers.new("TT_Clear_Future_%s" % action_index).frame = trim_frame

# Give rollback a non-default key type to prove the shared splice snapshot now
# restores key classification as well as coordinates and handles.
typed_curve = next(curve for action in actions for curve in action.fcurves if curve.keyframe_points)
typed_curve.keyframe_points[0].type = "EXTREME"

clear_preflight_fingerprints = {action: action_fingerprint(action) for action in actions}
clear_preflight_markers = {
    action: [(marker.name, int(marker.frame)) for marker in action.pose_markers]
    for action in actions
}
clear_modifier = typed_curve.modifiers.new("NOISE")
clear_modifier.strength = 0.1
try:
    addon._clear_active_tall_control_clip_to_current_pose(
        context,
        rig=rig,
        frame=clear_frame,
    )
    raise AssertionError("Clear-to-pose did not reject an active FCurve modifier.")
except RuntimeError as error:
    assert "modifier" in str(error).lower(), error
assert all(
    action_fingerprint(action) == clear_preflight_fingerprints[action]
    for action in actions
)
assert all(
    [(marker.name, int(marker.frame)) for marker in action.pose_markers]
    == clear_preflight_markers[action]
    for action in actions
)
typed_curve.modifiers.remove(clear_modifier)

clear_rollback_fingerprints = {action: action_fingerprint(action) for action in actions}
clear_rollback_markers = {
    action: [(marker.name, int(marker.frame)) for marker in action.pose_markers]
    for action in actions
}
clear_rollback_state = (
    scene.frame_start,
    scene.frame_end,
    scene.frame_current,
    int(control["toon_tall_control_frame_start"]),
    int(control["toon_tall_control_frame_end"]),
)
original_clear_apply = addon._tall_control_clear_apply_curve
clear_apply_calls = [0]


def fail_during_production_clear(plan, frame):
    result = original_clear_apply(plan, frame)
    clear_apply_calls[0] += 1
    if clear_apply_calls[0] == 5:
        raise RuntimeError("Simulated linked-clear failure")
    return result


addon._tall_control_clear_apply_curve = fail_during_production_clear
try:
    addon._clear_active_tall_control_clip_to_current_pose(
        context,
        rig=rig,
        frame=clear_frame,
    )
    raise AssertionError("Simulated clear failure did not fail.")
except RuntimeError as error:
    assert "Simulated" in str(error), error
finally:
    addon._tall_control_clear_apply_curve = original_clear_apply
assert all(
    action_fingerprint(action) == clear_rollback_fingerprints[action]
    for action in actions
)
assert all(
    [(marker.name, int(marker.frame)) for marker in action.pose_markers]
    == clear_rollback_markers[action]
    for action in actions
)
assert (
    scene.frame_start,
    scene.frame_end,
    scene.frame_current,
    int(control["toon_tall_control_frame_start"]),
    int(control["toon_tall_control_frame_end"]),
) == clear_rollback_state
assert typed_curve.keyframe_points[0].type == "EXTREME"

clear_inserted = sum(
    1
    for action in actions
    for curve in action.fcurves
    if curve.keyframe_points
)
clear_removed = sum(
    len(curve.keyframe_points)
    for action in actions
    for curve in action.fcurves
)
scene.frame_set(clear_frame)
operator_finished(
    bpy.ops.toon_anim.clear_tall_toon_control_clip_to_current_pose(),
    "Clear Linked Clip to Current Pose",
)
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
        if not curve.keyframe_points:
            continue
        assert len(curve.keyframe_points) == 1, (action.name, curve.data_path)
        point = curve.keyframe_points[0]
        assert abs(float(point.co.x) - clear_frame) <= EPSILON
        assert point.interpolation == "CONSTANT"
        assert curve.extrapolation == "CONSTANT"

clear_pose_after = live_output(addon, context, parts, clear_frame)
clear_pose_error = maximum_matrix_error(addon, clear_pose_after, clear_pose_before)
assert clear_pose_error[0] < 0.0001, clear_pose_error
assert clear_pose_error[1] < 0.001, clear_pose_error
assert clear_pose_error[2] < 0.0001, clear_pose_error
clear_held_output = live_output(addon, context, parts, clear_frame + 20)
clear_hold_error = maximum_matrix_error(addon, clear_held_output, clear_pose_before)
assert clear_hold_error[0] < 0.0001, clear_hold_error
assert clear_hold_error[1] < 0.001, clear_hold_error
assert clear_hold_error[2] < 0.0001, clear_hold_error

scene.frame_set(clear_frame)
clear_bake_state = addon._begin_tall_rig_visual_bake(context, rig)
try:
    assert len(clear_bake_state["baked_actions"]) == 3
    for baked in clear_bake_state["baked_actions"]:
        assert baked.fcurves, baked.name
        assert addon._anim_splice_action_range(baked) == (clear_frame, clear_frame), (
            baked.name,
            addon._anim_splice_action_range(baked),
        )
finally:
    addon._restore_tall_rig_visual_bake(context, clear_bake_state, remove_baked=True)

assert rig.animation_data and rig.animation_data.action is control
for part in addon.PARTS:
    assert parts[part].animation_data and parts[part].animation_data.action is support[part]

print("TT_TALL_RIG_LINKED_TRIM_VALIDATION")
print("clip_range", (clip_start, clip_end), "trimmed_to", trim_frame)
print("inserted_removed", inserted, removed)
print("future_motion_removed", future_motion)
print("retained_output_error", retained_maximum)
print("hold_error", hold_error)
print("bezier_retained_error", probe_error)
print("exact_bezier_retained_error", exact_probe_error)
print("TT_TALL_RIG_LINKED_TRIM_VALIDATION_OK")
print("TT_TALL_RIG_LINKED_CLEAR_VALIDATION")
print("cleared_at", clear_frame, "inserted_removed", clear_inserted, clear_removed)
print("motion_before_clear", clear_future_motion)
print("clear_pose_error", clear_pose_error)
print("clear_hold_error", clear_hold_error)
print("TT_TALL_RIG_LINKED_CLEAR_VALIDATION_OK")
