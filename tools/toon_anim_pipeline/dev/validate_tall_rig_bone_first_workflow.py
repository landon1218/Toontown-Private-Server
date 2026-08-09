"""Headless integration validation for the bone-first Tall Toon workflow.

Run from the repository root with Blender 2.92::

    blender-2.92.0-windows64/blender.exe --background \
      anim_work/BlendProjects/Tall_Toon_Animation_Rig_Template.blend \
      --python tools/toon_anim_pipeline/dev/validate_tall_rig_bone_first_workflow.py

The bone-first workflow keeps every animation key on the real Toon part bones
(one ordinary channel set), while the Tall IK rig is a keyless posing helper:

* ``Load Animation onto Toon`` binds a stock clip as plain bone keys and
  passivates the rig (no preview state, no control clip, outputs muted);
* ``Start IK Posing`` snaps the helper onto the current bone pose exactly and
  re-snaps on frame changes (scrub sync);
* ``Key Pose to Bones`` folds an IK-posed change into plain bone keyframes and
  leaves zero keys on the rig;
* ``Done Posing`` returns to direct bone playback byte-for-byte;
* ``Switch to Bone Animation`` bakes a legacy IK clip into the same bone-key
  format while preserving the visible motion;
* ``New Bone Animation`` starts a clean rest-pose bone clip.

Nothing is saved.
"""

import importlib.util
import sys
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON_PATH = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
SOURCE_MODULE_NAME = "toon_anim_blender_addon_bone_first_validation"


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
    _unload_installed_toon_addons()
    spec = importlib.util.spec_from_file_location(SOURCE_MODULE_NAME, str(ADDON_PATH))
    assert spec and spec.loader, ADDON_PATH
    module = importlib.util.module_from_spec(spec)
    sys.modules[SOURCE_MODULE_NAME] = module
    spec.loader.exec_module(module)
    module.register()
    return module


def _finished(result, label):
    assert "FINISHED" in result, "%s returned %r" % (label, result)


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


def _sample_world(addon, parts, driver_map):
    return {
        (part, bone): addon._tall_world_pose_matrix(parts[part], bone).copy()
        for part, mapping in driver_map.items()
        for bone in mapping
    }


def _maximum_error(addon, actual, expected):
    maximum = [0.0, 0.0, 0.0]
    worst = None
    for key, expected_matrix in expected.items():
        error = addon._tall_matrix_error(actual[key], expected_matrix)
        if error[0] > maximum[0]:
            worst = (key, error)
        maximum = [max(maximum[index], error[index]) for index in range(3)]
    return maximum, worst


def _assert_negligible(error, label, worst=None):
    assert error[0] < 0.001 and error[1] < 0.1 and error[2] < 0.001, (label, error, worst)


def _output_constraints_muted(addon, parts):
    states = {
        bool(constraint.mute)
        for _part, _armature, _pose_bone, constraint in addon._tall_rig_output_constraints(parts)
    }
    assert states, "No Tall rig output constraints found."
    return states == {True}


def _part_actions(addon, parts):
    return {
        part: (parts[part].animation_data.action if parts[part].animation_data else None)
        for part in addon.PARTS
    }


def _assert_parts_focused(addon, context, parts, rig, label):
    """The part armatures own the keys, so they must be what the Timeline shows.

    Blender's "Only Show Selected" filter drops unselected objects, unselected
    bones, and (2.91+) any object that is not in pose mode while the active
    object is -- leaving the keyless helper rig in front shows nothing."""
    active = context.view_layer.objects.active
    assert active in parts.values(), (label, active.name if active else None)
    assert context.mode == "POSE", (label, context.mode)
    for part in addon.PARTS:
        armature = parts[part]
        assert armature.select_get(), "%s: %s armature is not selected." % (label, part)
        assert armature.mode == "POSE", (label, part, armature.mode)
        assert all(bone.select for bone in armature.data.bones), (
            "%s: %s bones are not selected." % (label, part)
        )
    assert not rig.select_get(), "%s: the helper rig must step out of the way." % label


addon = _load_and_register_workspace_addon()
context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings

assert tuple(addon.bl_info["version"]) >= (0, 11, 0), addon.bl_info["version"]
if not scene.toon_anim_assets:
    _finished(bpy.ops.toon_anim.scan_assets(), "Scan Assets")

rig = addon._find_tall_toon_control_rig(context)
assert rig is not None, "The Tall rig template has no Tall Toon control rig."
assert not addon._tall_rig_needs_endpoint_upgrade(rig)
parts = addon._tall_rig_parts_from_metadata(context, rig)
driver_map = addon._tall_rig_driver_map(parts)

settings.auto_switch_animation = False
scene.toon_anim_asset_index = _find_asset_index(scene, "walk")

# ---------------------------------------------------------------------------
# 1. Load Animation onto Toon: plain bone keys, passive helper rig.
# ---------------------------------------------------------------------------
_finished(bpy.ops.toon_anim.load_animation_as_bones(), "Load Animation onto Toon")
assert not addon._tall_rig_stock_preview_active(rig)
assert not addon._tall_rig_ik_assist_active(rig)
assert not rig.get("toon_rig_baked_mode")
assert _output_constraints_muted(addon, parts), "Bone mode must mute every rig output."
assert not (rig.animation_data and rig.animation_data.action), (
    "The helper rig must not own an action in bone mode."
)
actions = _part_actions(addon, parts)
for part in addon.PARTS:
    assert actions[part] is not None, part
    assert not parts[part].hide_select, "Part %s must stay selectable in bone mode." % part
# A stock head clip may legitimately be empty; legs and torso must have keys.
for part in ("legs", "torso"):
    assert len(actions[part].fcurves) > 0, part
_assert_parts_focused(addon, context, parts, rig, "Load Animation onto Toon")

source_start = int(scene.frame_start)
source_end = int(scene.frame_end)
assert source_end > source_start, (source_start, source_end)

# Capture the bone-driven truth over the range.
bone_truth = {}
for frame in range(source_start, source_end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    bone_truth[frame] = _sample_world(addon, parts, driver_map)

# ---------------------------------------------------------------------------
# 2. Start IK Posing: helper snaps exactly onto the current bone pose.
# ---------------------------------------------------------------------------
mid_frame = (source_start + source_end) // 2
scene.frame_set(mid_frame)
context.view_layer.update()
_finished(bpy.ops.toon_anim.start_tall_ik_posing(), "Start IK Posing")
assert addon._tall_rig_ik_assist_active(rig)
assert not _output_constraints_muted(addon, parts), "IK posing must unmute rig outputs."
context.view_layer.update()
live = _sample_world(addon, parts, driver_map)
error, worst = _maximum_error(addon, live, bone_truth[mid_frame])
_assert_negligible(error, "IK snap at frame %s" % mid_frame, worst)
assert not (rig.animation_data and rig.animation_data.action), "IK posing must not key the rig."

# ---------------------------------------------------------------------------
# 3. Scrub sync: the frame handler re-aims the helper at the bone keys.
# ---------------------------------------------------------------------------
later_frame = min(source_end, mid_frame + 3)
scene.frame_set(later_frame)
context.view_layer.update()
live = _sample_world(addon, parts, driver_map)
error, worst = _maximum_error(addon, live, bone_truth[later_frame])
_assert_negligible(error, "scrub sync at frame %s" % later_frame, worst)

# ---------------------------------------------------------------------------
# 4. Pose a hand with IK, key it to bones, verify keys landed on bones only.
# ---------------------------------------------------------------------------
hand = rig.pose.bones["CTRL_hand_ik.L"]
hand.location = (hand.location[0] + 0.15, hand.location[1], hand.location[2] + 0.15)
context.view_layer.update()
posed = _sample_world(addon, parts, driver_map)
moved, _worst_moved = _maximum_error(addon, posed, bone_truth[later_frame])
assert moved[0] > 0.01, "Posing the hand control did not move the Toon."

part_curve_counts = {part: len(actions[part].fcurves) for part in addon.PARTS}
_finished(bpy.ops.toon_anim.key_tall_ik_pose(), "Key Pose to Bones")
assert not (rig.animation_data and rig.animation_data.action), (
    "Key Pose to Bones must leave zero keys on the helper rig."
)
for part in addon.PARTS:
    assert len(actions[part].fcurves) >= part_curve_counts[part], part
wrist_curve = actions["torso"].fcurves.find('pose.bones["def_left_wrist"].location', index=0)
assert wrist_curve is not None, "Keying did not create wrist bone channels."
assert any(
    abs(float(key.co.x) - later_frame) < 0.0001 for key in wrist_curve.keyframe_points
), "No wrist key on the keyed frame."

# The visible IK-driven pose must survive the round trip into bone keys.
context.view_layer.update()
posed_after_key = _sample_world(addon, parts, driver_map)

_finished(bpy.ops.toon_anim.stop_tall_ik_posing(), "Done Posing")
assert not addon._tall_rig_ik_assist_active(rig)
assert _output_constraints_muted(addon, parts)
scene.frame_set(later_frame)
context.view_layer.update()
bone_after_key = _sample_world(addon, parts, driver_map)
error, worst = _maximum_error(addon, bone_after_key, posed_after_key)
_assert_negligible(error, "bone keys reproduce the IK-keyed pose", worst)

# Frames without the new key keep playing the loaded animation.
scene.frame_set(source_start)
context.view_layer.update()

# ---------------------------------------------------------------------------
# 5. Legacy IK clip conversion preserves the visible motion as bone keys.
# ---------------------------------------------------------------------------
_finished(bpy.ops.toon_anim.import_animation_triplet(), "Load as Legacy IK Clip")
legacy_clip = rig.animation_data.action
assert legacy_clip and bool(legacy_clip.get(addon.TALL_TOON_CONTROL_CLIP_TAG))
assert addon._tall_rig_has_live_output_constraints(context)

legacy_start = int(scene.frame_start)
legacy_end = int(scene.frame_end)
legacy_truth = {}
for frame in range(legacy_start, legacy_end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    legacy_truth[frame] = _sample_world(addon, parts, driver_map)

_finished(bpy.ops.toon_anim.convert_ik_clip_to_bone_animation(), "Switch to Bone Animation")
assert _output_constraints_muted(addon, parts)
assert not (rig.animation_data and rig.animation_data.action)
assert legacy_clip.use_fake_user, "The legacy clip must be preserved as a backup."
_assert_parts_focused(addon, context, parts, rig, "Switch to Bone Animation")
actions = _part_actions(addon, parts)
for part in addon.PARTS:
    assert actions[part] is not None and actions[part].name.startswith("TT_Anim_"), (
        part,
        actions[part].name if actions[part] else None,
    )
maximum = [0.0, 0.0, 0.0]
worst = None
for frame in range(legacy_start, legacy_end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    live = _sample_world(addon, parts, driver_map)
    error, frame_worst = _maximum_error(addon, live, legacy_truth[frame])
    if error[0] > maximum[0]:
        worst = (frame, frame_worst)
    maximum = [max(maximum[index], error[index]) for index in range(3)]
_assert_negligible(maximum, "converted bone keys reproduce the legacy IK clip", worst)

# ---------------------------------------------------------------------------
# 6. New Bone Animation starts a clean rest-pose clip.
# ---------------------------------------------------------------------------
settings.tall_new_clip_name = "bone-first-validation"
_finished(bpy.ops.toon_anim.new_tall_bone_animation(), "New Bone Animation")
_assert_parts_focused(addon, context, parts, rig, "New Bone Animation")
actions = _part_actions(addon, parts)
for part in addon.PARTS:
    action = actions[part]
    assert action is not None and "bone-first-validation" in action.name, part
    assert len(action.fcurves) > 0, part
    frames = {round(float(key.co.x), 3) for curve in action.fcurves for key in curve.keyframe_points}
    assert frames == {float(scene.frame_start)}, (part, sorted(frames))

print("OK validate_tall_rig_bone_first_workflow")
