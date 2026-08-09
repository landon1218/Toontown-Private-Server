"""Headless integration validation for the Tall Toon stock-edit workflow.

Run from the repository root with Blender 2.92::

    blender-2.92.0-windows64/blender.exe --background \
      anim_work/BlendProjects/Tall_Toon_Animation_Rig_Template.blend \
      --python tools/toon_anim_pipeline/dev/validate_tall_rig_stock_workflow.py

The test deliberately replaces the installed add-on registration with the
workspace source.  It exercises the public one-click workflow plus its lower-
level recovery path:

* bind ``walk`` directly into lossless Stock Preview and return without
  changing the previous control/support actions;
* use public ``Load as Editable IK`` and verify it immediately produces one
  linked Tall control clip (with no persistent preview step);
* verify a fresh full-coverage rig leaves all internal support actions empty;
* activate linked clips as complete four-action sets;
* verify linked-set preflight prevents partial copy/paste mutations;
* copy the converted four-slot set in TOON splicer mode, create a new splice
  clip, and paste every available control/support curve at a later frame.

Nothing is saved.  Assertion failures are intended to expose integration or
state-management regressions rather than merely report visual statistics.
"""

import importlib.util
import json
import math
import sys
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON_PATH = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
SOURCE_MODULE_NAME = "toon_anim_blender_addon_stock_workflow_validation"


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


def _load_and_register_workspace_addon():
    """Replace the enabled installed add-on with this checkout's source."""
    _unload_installed_toon_addons()
    spec = importlib.util.spec_from_file_location(SOURCE_MODULE_NAME, str(ADDON_PATH))
    assert spec and spec.loader, ADDON_PATH
    module = importlib.util.module_from_spec(spec)
    sys.modules[SOURCE_MODULE_NAME] = module
    spec.loader.exec_module(module)
    module.register()
    return module


def _operator_finished(result, label):
    assert "FINISHED" in result, "%s returned %r" % (label, result)


def _operator_cancelled(call, label):
    """Blender may raise on an operator's ERROR report before returning CANCELLED."""
    try:
        result = call()
    except RuntimeError as error:
        assert str(error).strip(), "%s raised an empty RuntimeError" % label
        return str(error)
    assert "CANCELLED" in result, "%s returned %r" % (label, result)
    return result


def _action_fingerprint(action):
    if action is None:
        return None
    return tuple(
        (
            curve.data_path,
            int(curve.array_index),
            tuple(
                (
                    round(float(key.co.x), 6),
                    round(float(key.co.y), 9),
                    key.interpolation,
                )
                for key in curve.keyframe_points
            ),
        )
        for curve in sorted(action.fcurves, key=lambda item: (item.data_path, item.array_index))
    )


def _action_set_fingerprints(actions):
    return {action.name: _action_fingerprint(action) for action in actions if action}


def _output_constraint_state(addon, parts):
    return {
        (armature.name, pose_bone.name, constraint.name): bool(constraint.mute)
        for _part, armature, pose_bone, constraint in addon._tall_rig_output_constraints(parts)
    }


def _active_part_actions(addon, parts):
    return {
        part: (parts[part].animation_data.action if parts[part].animation_data else None)
        for part in addon.PARTS
    }


def _assert_active_action_set(addon, rig, parts, control_action):
    assert rig.animation_data and rig.animation_data.action is control_action
    support_names = addon._tall_control_clip_support_actions(control_action)
    assert set(support_names) == set(addon.PARTS), support_names
    for part in addon.PARTS:
        support = bpy.data.actions.get(support_names[part])
        assert support is not None, (part, support_names[part])
        assert parts[part].animation_data and parts[part].animation_data.action is support
    return {part: bpy.data.actions[support_names[part]] for part in addon.PARTS}


def _capture_source_frames(addon, context, parts):
    actions = _active_part_actions(addon, parts)
    assert all(actions.values()), actions
    start = min(addon._action_frame_start(action) for action in actions.values())
    end = max(addon._action_frame_end(action) for action in actions.values())
    mapping = addon._tall_rig_driver_map(parts)
    frames = {}
    for frame in range(start, end + 1):
        context.scene.frame_set(frame)
        context.view_layer.update()
        frames[frame] = {
            (part, bone): addon._tall_world_pose_matrix(parts[part], bone).copy()
            for part, part_mapping in mapping.items()
            for bone in part_mapping
        }
    return start, end, frames


def _assert_source_has_motion(addon, source_frames):
    ordered = sorted(source_frames)
    first = source_frames[ordered[0]]
    maximum_translation = 0.0
    maximum_rotation = 0.0
    for frame in ordered[1:]:
        for key, initial in first.items():
            error = addon._tall_matrix_error(source_frames[frame][key], initial)
            maximum_translation = max(maximum_translation, error[0])
            maximum_rotation = max(maximum_rotation, error[1])
    assert maximum_translation > 0.01 or maximum_rotation > 1.0, (
        maximum_translation,
        maximum_rotation,
    )
    return maximum_translation, maximum_rotation


def _maximum_live_error(addon, context, parts, source_frames):
    maximum = [0.0, 0.0, 0.0]
    worst = [None, None, None]
    for frame, expected_by_bone in source_frames.items():
        context.scene.frame_set(frame)
        context.view_layer.update()
        for (part, bone), expected in expected_by_bone.items():
            error = addon._tall_matrix_error(
                addon._tall_world_pose_matrix(parts[part], bone), expected
            )
            for index, value in enumerate(error):
                if value > maximum[index]:
                    maximum[index] = value
                    worst[index] = (frame, part, bone, value)
    return maximum, worst


def _find_asset_index(scene, name="walk"):
    for index, item in enumerate(scene.toon_anim_assets):
        if (
            item.kind == "animation"
            and item.name == name
            and item.body == "dgl"
            and item.bottom == "shorts"
            and item.part == "legs"
        ):
            return index
    raise AssertionError("Could not find the dgl/shorts/%s Toon Assets row." % name)


def _find_curve(action, data_path, array_index):
    return action.fcurves.find(data_path, index=int(array_index))


def _assert_payload_was_pasted(addon, context, payload, paste_start):
    targets = addon._anim_splice_target_armatures(context)
    checked_curves = 0
    checked_keys = 0
    for item in payload["items"]:
        target = addon._anim_splice_find_target_for_item(
            context, item, targets, item_count=len(payload["items"])
        )
        assert target is not None, item.get("object_name")
        assert target.animation_data and target.animation_data.action
        action = target.animation_data.action
        for curve_data in item["curves"]:
            curve = _find_curve(action, curve_data["data_path"], curve_data["array_index"])
            assert curve is not None, (action.name, curve_data["data_path"], curve_data["array_index"])
            checked_curves += 1
            for expected in curve_data["keys"]:
                expected_frame = float(paste_start) + float(expected["frame"])
                matches = [
                    key
                    for key in curve.keyframe_points
                    if abs(float(key.co.x) - expected_frame) < 0.0001
                ]
                assert matches, (action.name, curve.data_path, curve.array_index, expected_frame)
                assert math.isclose(
                    float(matches[-1].co.y),
                    float(expected["value"]),
                    rel_tol=1.0e-5,
                    abs_tol=1.0e-5,
                ), (
                    action.name,
                    curve.data_path,
                    curve.array_index,
                    expected_frame,
                    float(matches[-1].co.y),
                    float(expected["value"]),
                )
                checked_keys += 1
    assert checked_curves and checked_keys
    return checked_curves, checked_keys


addon = _load_and_register_workspace_addon()
context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings

assert tuple(addon.bl_info["version"]) >= (0, 9, 0), addon.bl_info["version"]
if not scene.toon_anim_assets:
    _operator_finished(bpy.ops.toon_anim.scan_assets(), "Scan Assets")

rig = addon._find_tall_toon_control_rig(context)
assert rig is not None, "The Tall rig template has no Tall Toon control rig."
assert not addon._tall_rig_needs_endpoint_upgrade(rig)
parts = addon._tall_rig_parts_from_metadata(context, rig)
assert set(parts) == set(addon.PARTS)
assert bool(rig.get(addon.TALL_TOON_RIG_FULL_COVERAGE_PROP)), (
    "The v0.9 Tall rig template is missing full driver coverage."
)
driver_map = addon._tall_rig_driver_map(parts)
for part in addon.PARTS:
    expected_bones = {pose_bone.name for pose_bone in parts[part].pose.bones}
    mapped_bones = set(driver_map[part])
    assert mapped_bones == expected_bones, (
        part,
        sorted(expected_bones - mapped_bones),
        sorted(mapped_bones - expected_bones),
    )

# Selecting the exact row should not trigger an extra automatic bind in this
# validation; the explicit preview helper and public Load as Editable IK
# operator are the state transitions under test.
settings.auto_switch_animation = False
scene.toon_anim_asset_index = _find_asset_index(scene, "walk")
selected_asset = scene.toon_anim_assets[scene.toon_anim_asset_index]

original_rig_action = rig.animation_data.action if rig.animation_data else None
original_rig_fingerprint = _action_fingerprint(original_rig_action)
original_part_actions = _active_part_actions(addon, parts)
original_part_fingerprints = {
    part: _action_fingerprint(action) for part, action in original_part_actions.items()
}
original_constraints = _output_constraint_state(addon, parts)
assert original_constraints, "The template has no Tall rig output constraints."
original_range = (scene.frame_start, scene.frame_end, scene.frame_current)

# 1. The lower-level Stock Preview recovery path must expose real game actions
# while protecting the existing linked control set.  The normal public load no
# longer stops in this state, so call the helper directly.
preview_result = addon._bind_animation_triplet_with_tall_preview(context, selected_asset)
assert preview_result[0] == 3, preview_result
assert addon._tall_rig_stock_preview_active(rig)
preview_constraints = _output_constraint_state(addon, parts)
assert all(preview_constraints.values()), "Stock Preview did not mute every Tall output constraint."
assert rig.animation_data.action is original_rig_action
assert _action_fingerprint(original_rig_action) == original_rig_fingerprint
preview_actions = _active_part_actions(addon, parts)
assert all(preview_actions.values())
assert any(preview_actions[part] is not original_part_actions[part] for part in addon.PARTS)
preview_start, preview_end, first_preview_frames = _capture_source_frames(addon, context, parts)
source_motion = _assert_source_has_motion(addon, first_preview_frames)

# 2. Return must restore every action, scene range, and pre-preview constraint
# mute state byte-for-byte.
_operator_finished(
    bpy.ops.toon_anim.return_from_tall_toon_stock_preview(), "Return to Controls"
)
assert not addon._tall_rig_stock_preview_active(rig)
assert rig.animation_data.action is original_rig_action
assert _action_fingerprint(original_rig_action) == original_rig_fingerprint
for part in addon.PARTS:
    restored = parts[part].animation_data.action if parts[part].animation_data else None
    assert restored is original_part_actions[part], (part, restored, original_part_actions[part])
    assert _action_fingerprint(restored) == original_part_fingerprints[part]
assert _output_constraint_state(addon, parts) == original_constraints
assert (scene.frame_start, scene.frame_end, scene.frame_current) == original_range

# 3. Public Load as Editable IK must bind and convert in one operation.  The
# direct preview capture above is the source-of-truth pose for validating the
# resulting constrained Tall rig.
source_start, source_end = preview_start, preview_end
source_frames = first_preview_frames
_operator_finished(bpy.ops.toon_anim.import_animation_triplet(), "Load as Editable IK")
assert not addon._tall_rig_stock_preview_active(rig)
converted_action = rig.animation_data.action
assert converted_action and bool(converted_action.get(addon.TALL_TOON_CONTROL_CLIP_TAG))
assert converted_action is not original_rig_action
converted_support = _assert_active_action_set(addon, rig, parts, converted_action)
assert int(converted_action.get("toon_tall_internal_support_curve_count", -1)) == 0
for part, support_action in converted_support.items():
    assert bool(support_action.get("toon_tall_internal_support")), (
        part,
        support_action.name,
    )
    assert len(support_action.fcurves) == 0, (
        part,
        support_action.name,
        len(support_action.fcurves),
    )
assert int(converted_action["toon_tall_control_frame_start"]) == source_start
assert int(converted_action["toon_tall_control_frame_end"]) == source_end
assert _output_constraint_state(addon, parts) == original_constraints
assert _action_fingerprint(original_rig_action) == original_rig_fingerprint
for side in ("L", "R"):
    bend_path = 'pose.bones["CTRL_elbow_pole.%s"]["%s"]' % (
        side,
        addon.TALL_TOON_ELBOW_BEND_PROP,
    )
    bend_curve = converted_action.fcurves.find(bend_path, index=0)
    assert bend_curve is not None, bend_path
    assert all(abs(float(key.co.y)) < 1.0e-9 for key in bend_curve.keyframe_points)

maximum_error, worst_error = _maximum_live_error(addon, context, parts, source_frames)
assert maximum_error[0] < 0.001, (maximum_error, worst_error)
assert maximum_error[1] < 0.1, (maximum_error, worst_error)
assert maximum_error[2] < 0.001, (maximum_error, worst_error)

# 4. Linked activation must swap all four actions together.  Creating a blank
# clip first also exercises the driver-baseline reset that prevents correction
# values from leaking from the converted clip.
scene.frame_set(source_start)
settings.tall_new_clip_name = "integration_activation_target"
_operator_finished(bpy.ops.toon_anim.new_tall_toon_control_clip(), "New Clean IK Clip")
activation_target = rig.animation_data.action
assert activation_target is not converted_action
_assert_active_action_set(addon, rig, parts, activation_target)

settings.tall_control_clip_action = converted_action.name
_operator_finished(
    bpy.ops.toon_anim.activate_tall_toon_control_clip(), "Activate Converted Clip"
)
_assert_active_action_set(addon, rig, parts, converted_action)
assert _action_fingerprint(original_rig_action) == original_rig_fingerprint

# 5. The Animation Splicer's TOON mode must reject a mixed linked set before
# touching the clipboard.  This guards against silently combining one clip's
# Tall controls with another clip's part action.
settings.anim_splice_target_mode = "TOON"
settings.anim_splice_selected_bones_only = False
settings.anim_splice_insert_gap = False
copy_probe = bpy.data.actions.new("TT_Integration_Copy_Mismatch")
copy_probe.use_fake_user = True
parts["head"].animation_data.action = copy_probe
clipboard_before_preflight = settings.anim_splice_clipboard
copy_preflight_fingerprints = _action_set_fingerprints(
    [converted_action] + list(converted_support.values()) + [copy_probe]
)
_operator_cancelled(
    lambda: bpy.ops.toon_anim.copy_animation_section(use_action_range=True),
    "Mixed-set Copy Preflight",
)
assert settings.anim_splice_clipboard == clipboard_before_preflight
assert _action_set_fingerprints(
    [converted_action] + list(converted_support.values()) + [copy_probe]
) == copy_preflight_fingerprints

settings.tall_control_clip_action = converted_action.name
_operator_finished(
    bpy.ops.toon_anim.activate_tall_toon_control_clip(), "Restore Converted Set After Copy Preflight"
)
_assert_active_action_set(addon, rig, parts, converted_action)

# A linked payload always carries exactly four semantic slots.  In this clip
# the stock dog-head action has no fcurves; retaining an explicit empty head
# item is still essential so a target cannot mistake it for "leave old head
# motion in place."
_operator_finished(
    bpy.ops.toon_anim.copy_animation_section(use_action_range=True), "Copy Whole Animation Set"
)
payload = addon._anim_splice_read_clipboard(context)
assert payload["kind"] == addon.ANIM_SPLICE_CLIPBOARD_KIND
assert len(payload["items"]) == 4, [
    (item.get("part"), item.get("object_name"), item.get("tall_control_rig"))
    for item in payload["items"]
]
assert sum(bool(item.get("tall_control_rig")) for item in payload["items"]) == 1
assert {
    item.get("part") for item in payload["items"] if not item.get("tall_control_rig")
} == set(addon.PARTS)
assert {int(item["frame_count"]) for item in payload["items"]} == {
    source_end - source_start + 1
}
head_item = next(item for item in payload["items"] if item.get("part") == "head")
assert not converted_support["head"].fcurves
assert head_item["curves"] == []
assert (head_item["source_start"], head_item["source_end"]) == (source_start, source_end)

# Simulate a clip created before Elbow Bend existed.  Its missing custom
# property curves must reset a bent target segment to zero instead of leaking
# the prior pose through the pasted animation.
control_item = next(item for item in payload["items"] if item.get("tall_control_rig"))
assert control_item.get("reset_missing_pose_curves")
legacy_bend_curves = [
    curve
    for curve in control_item["curves"]
    if curve.get("data_path", "").endswith('["%s"]' % addon.TALL_TOON_ELBOW_BEND_PROP)
]
assert len(legacy_bend_curves) == 2, [curve.get("data_path") for curve in legacy_bend_curves]
control_item["curves"] = [curve for curve in control_item["curves"] if curve not in legacy_bend_curves]
addon._anim_splice_write_clipboard(context, payload)

scene.frame_set(source_start)
settings.tall_new_clip_name = "integration_spliced_result"
_operator_finished(bpy.ops.toon_anim.new_tall_toon_control_clip(), "New Clean IK Splice Target")
spliced_action = rig.animation_data.action
spliced_support = _assert_active_action_set(addon, rig, parts, spliced_action)

paste_start = source_end + 10
expected_paste_end = max(
    paste_start + int(item["source_end"]) - int(item["source_start"])
    for item in payload["items"]
)
scene.frame_set(paste_start)

# Give the linked target head action synthetic HOLD-like motion.  Pasting the
# explicit empty stock head slot must neutralize target-only channels inside
# the pasted segment; simply skipping the empty item would leak this motion
# through the walk.
stale_head_bone = parts["head"].pose.bones[0]
stale_head_path = stale_head_bone.path_from_id("location")
stale_head_baseline = float(stale_head_bone.location.x)
stale_head_curve = spliced_support["head"].fcurves.new(
    stale_head_path,
    index=0,
    action_group=stale_head_bone.name,
)
stale_head_curve.keyframe_points.insert(
    source_start,
    stale_head_baseline + 0.75,
    options={"FAST"},
)
stale_head_curve.keyframe_points.insert(
    expected_paste_end + 10,
    stale_head_baseline + 0.75,
    options={"FAST"},
)
stale_head_curve.update()

stale_bend_path = 'pose.bones["CTRL_elbow_pole.L"]["%s"]' % addon.TALL_TOON_ELBOW_BEND_PROP
stale_bend_curve = spliced_action.fcurves.find(stale_bend_path, index=0)
if stale_bend_curve is None:
    stale_bend_curve = spliced_action.fcurves.new(
        stale_bend_path,
        index=0,
        action_group="CTRL_elbow_pole.L",
    )
for point in list(stale_bend_curve.keyframe_points):
    stale_bend_curve.keyframe_points.remove(point)
stale_bend_curve.keyframe_points.insert(source_start, 0.8, options={"FAST"})
stale_bend_curve.keyframe_points.insert(expected_paste_end + 10, 0.8, options={"FAST"})
stale_bend_curve.update()
scene.frame_set(paste_start)
context.view_layer.update()
assert abs(float(stale_head_bone.location.x) - stale_head_baseline) > 0.5
assert float(rig.pose.bones["CTRL_elbow_pole.L"][addon.TALL_TOON_ELBOW_BEND_PROP]) > 0.5

# Mismatching even the empty head slot must cancel before legs, torso, or rig
# keys are touched.  The old loop pasted early items and only skipped a missing
# later target, leaving a half-mutated four-action set.
paste_probe = bpy.data.actions.new("TT_Integration_Paste_Mismatch")
paste_probe.use_fake_user = True
parts["head"].animation_data.action = paste_probe
paste_preflight_actions = [spliced_action] + list(spliced_support.values()) + [paste_probe]
paste_preflight_fingerprints = _action_set_fingerprints(paste_preflight_actions)
_operator_cancelled(
    lambda: bpy.ops.toon_anim.paste_animation_section(),
    "Mixed-set Paste Preflight",
)
assert _action_set_fingerprints(paste_preflight_actions) == paste_preflight_fingerprints

settings.tall_control_clip_action = spliced_action.name
_operator_finished(
    bpy.ops.toon_anim.activate_tall_toon_control_clip(), "Restore Splice Set After Paste Preflight"
)
_assert_active_action_set(addon, rig, parts, spliced_action)
scene.frame_set(paste_start)
_operator_finished(bpy.ops.toon_anim.paste_animation_section(), "Paste Animation Set")
_assert_active_action_set(addon, rig, parts, spliced_action)
checked_curves, checked_keys = _assert_payload_was_pasted(
    addon, context, payload, paste_start
)
neutral_probe_frame = paste_start + ((expected_paste_end - paste_start) // 2)
scene.frame_set(neutral_probe_frame)
context.view_layer.update()
assert math.isclose(
    float(stale_head_bone.location.x),
    stale_head_baseline,
    rel_tol=1.0e-5,
    abs_tol=1.0e-5,
), (neutral_probe_frame, stale_head_bone.name, stale_head_bone.location.x, stale_head_baseline)
assert math.isclose(
    float(rig.pose.bones["CTRL_elbow_pole.L"][addon.TALL_TOON_ELBOW_BEND_PROP]),
    0.0,
    rel_tol=1.0e-5,
    abs_tol=1.0e-5,
)
assert scene.frame_end >= expected_paste_end
assert int(spliced_action["toon_tall_control_frame_end"]) >= expected_paste_end, (
    spliced_action["toon_tall_control_frame_end"],
    expected_paste_end,
)
for part in addon.PARTS:
    if converted_support[part].fcurves:
        assert spliced_support[part].fcurves, part

# Activate away and back again to prove metadata still identifies the pasted
# four-action set and that its expanded frame range survives activation.
settings.tall_control_clip_action = converted_action.name
_operator_finished(
    bpy.ops.toon_anim.activate_tall_toon_control_clip(), "Reactivate Converted Clip"
)
_assert_active_action_set(addon, rig, parts, converted_action)
settings.tall_control_clip_action = spliced_action.name
_operator_finished(bpy.ops.toon_anim.activate_tall_toon_control_clip(), "Activate Spliced Clip")
_assert_active_action_set(addon, rig, parts, spliced_action)
assert scene.frame_end >= expected_paste_end

print("TT_TALL_STOCK_WORKFLOW")
print("addon_version", addon.bl_info["version"])
print("assets", len(scene.toon_anim_assets))
print("preview_frames", preview_start, preview_end, "source_motion", source_motion)
print("converted_action", converted_action.name)
print("converted_support", json.dumps({part: action.name for part, action in converted_support.items()}, sort_keys=True))
print("maximum_translation_rotation_scale", maximum_error)
print("splicer_items_curves_keys", len(payload["items"]), checked_curves, checked_keys)
print("spliced_action", spliced_action.name, "frame_end", spliced_action["toon_tall_control_frame_end"])
print("TT_TALL_STOCK_WORKFLOW_OK")
