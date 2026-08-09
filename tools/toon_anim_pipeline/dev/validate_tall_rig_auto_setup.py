"""Validate the one-click Tall Toon IK authoring setup in Blender 2.92.

Run from the repository root with the configured Blender profile (the EGG
importer must be enabled).  This imports the default tall Toon through the public operator, verifies the
animator-facing linked-clip state, then replaces it with a genuinely short
Toon to exercise the non-strict unsupported-body path.
"""

import json
import runpy
from pathlib import Path

import addon_utils
import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"


def _rig_objects(namespace):
    tag = namespace["TALL_TOON_RIG_TAG"]
    return [
        obj
        for obj in bpy.context.scene.objects
        if obj.type == "ARMATURE" and bool(obj.get(tag))
    ]


def _assert_linked_clean_clip(namespace, rig, expected_name=None):
    assert rig.animation_data, "Tall IK rig has no animation data"
    action = rig.animation_data.action
    assert action, "Tall IK rig has no active action"
    if expected_name is not None:
        assert action.name == expected_name, (action.name, expected_name)
    assert bool(action.get(namespace["TALL_TOON_CONTROL_CLIP_TAG"])), action.name

    support_names = namespace["_tall_control_clip_support_actions"](action)
    assert set(support_names) == set(namespace["PARTS"]), support_names
    parts = namespace["_tall_rig_parts_from_metadata"](bpy.context, rig)
    supports = {}
    for part in namespace["PARTS"]:
        support = bpy.data.actions.get(support_names[part])
        assert support, (part, support_names[part])
        assert bool(support.get("toon_tall_internal_support")), support.name
        assert support.get("toon_tall_support_for") == action.name, (
            support.name,
            support.get("toon_tall_support_for"),
            action.name,
        )
        assert len(support.fcurves) == 0, (support.name, len(support.fcurves))
        assert parts[part].animation_data, part
        assert parts[part].animation_data.action == support, (
            part,
            parts[part].animation_data.action,
            support,
        )
        supports[part] = support
    return action, supports


def _assert_rig_only_focus(namespace, rig, parts):
    selected_objects = list(bpy.context.selected_objects)
    assert selected_objects == [rig], [obj.name for obj in selected_objects]
    assert bpy.context.view_layer.objects.active == rig
    assert bpy.context.object == rig
    assert rig.mode == "POSE", rig.mode
    selected_controls = {
        bone.name for bone in rig.data.bones if bone.select
    }
    assert selected_controls == set(namespace["TALL_TOON_RIG_CONTROL_NAMES"]), (
        selected_controls,
        set(namespace["TALL_TOON_RIG_CONTROL_NAMES"]),
    )
    for armature in parts.values():
        assert armature not in selected_objects
        assert armature.hide_select, armature.name
        assert bool(armature.get("toon_tall_internal_output")), armature.name


def _assert_full_driver_coverage(namespace, rig, parts):
    assert bool(rig.get(namespace["TALL_TOON_RIG_FULL_COVERAGE_PROP"])), rig.name
    driver_map = namespace["_tall_rig_driver_map"](parts)
    driver_count = 0
    for part, armature in parts.items():
        pose_names = {pose_bone.name for pose_bone in armature.pose.bones}
        assert set(driver_map[part]) == pose_names, (
            part,
            sorted(pose_names - set(driver_map[part])),
            sorted(set(driver_map[part]) - pose_names),
        )
        for deform_name in pose_names:
            driver_name = (
                namespace["TALL_TOON_RIG_DRIVER_PREFIX"]
                + part
                + "__"
                + deform_name
            )
            assert driver_name in rig.pose.bones, (part, deform_name, driver_name)
            constraint_name = (
                namespace["TALL_TOON_RIG_CONSTRAINT_PREFIX"]
                + "COPY_"
                + part
                + "_"
                + deform_name
            )
            constraint = armature.pose.bones[deform_name].constraints.get(constraint_name)
            assert constraint and constraint.type == "COPY_TRANSFORMS", (
                part,
                deform_name,
                constraint_name,
            )
            assert not constraint.mute
            assert constraint.target == rig
            assert constraint.subtarget == driver_name
            driver_count += 1
    return driver_count


# Use the workspace source even if another copy of the add-on was enabled in
# the user preferences used by this Blender process.
addon_utils.disable("toon_anim_blender_addon", default_set=False)
namespace = runpy.run_path(str(ADDON), run_name="toon_anim_auto_setup_validation")
namespace["register"]()

scene = bpy.context.scene

# The configured profile can use a custom startup .blend (including an older
# Tall Toon template).  Preserve its enabled EGG importer but clear every
# scene/action datablock that could make this test pass or fail on stale state.
if bpy.context.object and bpy.context.object.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
for collection in list(bpy.data.collections):
    bpy.data.collections.remove(collection)
for action in list(bpy.data.actions):
    bpy.data.actions.remove(action, do_unlink=True)
scene.toon_anim_assets.clear()
scene.toon_anim_asset_index = 0
scene.frame_start = 1
scene.frame_end = 120
scene.frame_set(1)
scene.render.fps = 24
scene.render.fps_base = 1.0

# The public default-import command is the normal authoring entry point.  It
# must assemble the three parts, build one rig, create one linked clean clip,
# and focus the controls without a separate Build/Attach command.
result = bpy.ops.toon_anim.import_default_toon()
assert result == {"FINISHED"}, result

rigs = _rig_objects(namespace)
assert len(rigs) == 1, [obj.name for obj in rigs]
rig = rigs[0]
initial_rig_name = rig.name
assert bool(rig.get(namespace["TALL_TOON_RIG_FULL_COVERAGE_PROP"])), rig.name
assert int(rig.get("toon_tall_control_rig_version", 0)) == namespace["TALL_TOON_RIG_VERSION"]
assert not namespace["_tall_rig_needs_endpoint_upgrade"](rig)
assert not bool(rig.get("toon_rig_baked_mode"))
assert not namespace["_tall_rig_stock_preview_active"](rig)

parts = namespace["_tall_rig_parts_from_metadata"](bpy.context, rig)
assert set(parts) == set(namespace["PARTS"]), parts
assert parts["torso"].parent == parts["legs"]
assert parts["torso"].parent_type == "BONE"
assert parts["torso"].parent_bone == "joint_hips"
assert parts["head"].parent == parts["torso"]
assert parts["head"].parent_type == "BONE"
assert parts["head"].parent_bone in {"def_head", "joint_head"}

# Full coverage means every imported pose bone has both a corresponding rig
# driver and a verified live output constraint.  There should be no hidden
# part-bone motion that needs support curves in a fresh v0.9 clip.
driver_count = _assert_full_driver_coverage(namespace, rig, parts)

auto_action, auto_supports = _assert_linked_clean_clip(namespace, rig)
seed_actions = [
    action for action in bpy.data.actions if action.name.startswith("TT_Tall_Toon_Controls")
]
seed_owners = {}
for seed in seed_actions:
    owners = []
    id_collections = (
        ("object", bpy.data.objects),
        ("scene", bpy.data.scenes),
        ("armature", bpy.data.armatures),
        ("mesh", bpy.data.meshes),
        ("camera", bpy.data.cameras),
        ("light", bpy.data.lights),
        ("material", bpy.data.materials),
        ("world", bpy.data.worlds),
        ("shape-key", bpy.data.shape_keys),
    )
    for owner_kind, datablocks in id_collections:
        for datablock in datablocks:
            animation_data = getattr(datablock, "animation_data", None)
            if animation_data and animation_data.action == seed:
                owners.append("%s-action:%s" % (owner_kind, datablock.name))
            if animation_data:
                for track in animation_data.nla_tracks:
                    for strip in track.strips:
                        if strip.action == seed:
                            owners.append(
                                "%s-nla:%s/%s/%s"
                                % (owner_kind, datablock.name, track.name, strip.name)
                            )
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if getattr(space, "action", None) == seed:
                    owners.append("screen:%s/%s" % (screen.name, area.type))
    seed_owners[seed.name] = owners
assert not seed_actions, [
    (action.name, action.users, action.use_fake_user, seed_owners[action.name])
    for action in seed_actions
]
_assert_rig_only_focus(namespace, rig, parts)

# Preparing an already prepared Toon must be completely idempotent: the rig,
# its data, current action, support actions, and action inventory all survive.
rig_pointer = rig.as_pointer()
rig_data_pointer = rig.data.as_pointer()
action_pointer = auto_action.as_pointer()
support_pointers = {part: action.as_pointer() for part, action in auto_supports.items()}
action_inventory = {action.name: action.as_pointer() for action in bpy.data.actions}
for _iteration in range(2):
    ensured = namespace["_ensure_tall_toon_control_rig"](
        bpy.context,
        strict=True,
        focus=True,
    )
    assert ensured.as_pointer() == rig_pointer
    assert ensured.data.as_pointer() == rig_data_pointer
    assert ensured.animation_data.action.as_pointer() == action_pointer
    linked = namespace["_tall_control_clip_support_actions"](ensured.animation_data.action)
    assert {
        part: bpy.data.actions[linked[part]].as_pointer() for part in namespace["PARTS"]
    } == support_pointers
    assert {action.name: action.as_pointer() for action in bpy.data.actions} == action_inventory
    assert len(_rig_objects(namespace)) == 1
    _assert_rig_only_focus(namespace, ensured, parts)

# The public blank-clip command must create the same clean four-action set and
# leave the animator focused only on the Tall IK rig.
settings = scene.toon_anim_settings
settings.tall_new_clip_name = "auto-setup-validation"
result = bpy.ops.toon_anim.new_tall_toon_control_clip()
assert result == {"FINISHED"}, result
new_action, new_supports = _assert_linked_clean_clip(namespace, rig)
assert new_action != auto_action
assert new_action.name.startswith("TT_Clip_auto-setup-validation"), new_action.name
_assert_rig_only_focus(namespace, rig, parts)

# Replace the tall model with an actual small-legs/small-torso Toon.  The same
# public import path calls ensure(strict=False); it must assemble the body but
# decline to build Tall IK controls without surfacing an error.
namespace["_TOON_SHAPE_UPDATE_RUNNING"] = True
try:
    settings.species = "r"
    settings.sex = "m"
    settings.head_style = "rsl"
    settings.torso_style = "ss"
    settings.leg_style = "s"
    settings.lod = "1000"
    namespace["_sync_legacy_body_bottom"](settings)
finally:
    namespace["_TOON_SHAPE_UPDATE_RUNNING"] = False

result = bpy.ops.toon_anim.import_full_model()
assert result == {"FINISHED"}, (result, settings.last_status)
assert not _rig_objects(namespace), [obj.name for obj in _rig_objects(namespace)]
assert namespace["_ensure_tall_toon_control_rig"](
    bpy.context,
    strict=False,
    focus=True,
) is None
assert not _rig_objects(namespace)

small_parts = {}
for part in namespace["PARTS"]:
    candidates = [
        obj
        for obj in scene.objects
        if obj.type == "ARMATURE"
        and obj.get("toon_managed_body_part")
        and obj.get("toon_part") == part
    ]
    assert len(candidates) == 1, (part, [obj.name for obj in candidates])
    small_parts[part] = candidates[0]
assert small_parts["legs"].get("toon_body") == "dgs"
assert small_parts["torso"].get("toon_body") == "dgs"
assert small_parts["torso"].parent == small_parts["legs"]
assert small_parts["torso"].parent_bone == "joint_hips"
assert small_parts["head"].parent == small_parts["torso"]
for armature in small_parts.values():
    assert not armature.hide_select, armature.name
    assert not bool(armature.get("toon_tall_internal_output")), armature.name

# The streamlined public Tall import is intentionally shape-preserving for the
# character identity while forcing only the two supported body proportions.
# Begin with a medium female cat to cover the skirt (ld) branch.
namespace["_TOON_SHAPE_UPDATE_RUNNING"] = True
try:
    settings.species = "c"
    settings.sex = "f"
    settings.head_style = "csl"
    settings.torso_style = "md"
    settings.leg_style = "m"
    settings.lod = "1000"
    namespace["_sync_legacy_body_bottom"](settings)
finally:
    namespace["_TOON_SHAPE_UPDATE_RUNNING"] = False
chosen_species = settings.species
chosen_head_style = settings.head_style

result = bpy.ops.toon_anim.import_tall_model()
assert result == {"FINISHED"}, (result, settings.last_status)
assert settings.species == chosen_species == "c"
assert settings.head_style == chosen_head_style == "csl"
assert settings.sex == "f"
assert settings.torso_style == "ld"
assert settings.leg_style == "l"

tall_import_rigs = _rig_objects(namespace)
assert len(tall_import_rigs) == 1, [obj.name for obj in tall_import_rigs]
tall_import_rig = tall_import_rigs[0]
assert int(tall_import_rig.get("toon_tall_control_rig_version", 0)) == namespace[
    "TALL_TOON_RIG_VERSION"
]
assert not namespace["_tall_rig_needs_endpoint_upgrade"](tall_import_rig)
tall_import_parts = namespace["_tall_rig_parts_from_metadata"](
    bpy.context,
    tall_import_rig,
)
assert tall_import_parts["torso"].parent == tall_import_parts["legs"]
assert tall_import_parts["torso"].parent_bone == "joint_hips"
assert tall_import_parts["head"].parent == tall_import_parts["torso"]
tall_import_driver_count = _assert_full_driver_coverage(
    namespace,
    tall_import_rig,
    tall_import_parts,
)
tall_import_action, tall_import_supports = _assert_linked_clean_clip(
    namespace,
    tall_import_rig,
)
assert not any(
    action.name.startswith("TT_Tall_Toon_Controls") for action in bpy.data.actions
)
_assert_rig_only_focus(namespace, tall_import_rig, tall_import_parts)

print("TT_TALL_RIG_AUTO_SETUP")
print("rig", initial_rig_name)
print("full_coverage_drivers", driver_count)
print("auto_clip", auto_action.name)
print("auto_support_curves", sum(len(action.fcurves) for action in auto_supports.values()))
print("new_clip", new_action.name)
print("new_support_curves", sum(len(action.fcurves) for action in new_supports.values()))
print("idempotent_ensure_calls", 2)
print("non_tall_ensure_created_rig", False)
print("tall_import_identity", settings.species, settings.head_style, settings.torso_style, settings.leg_style)
print("tall_import_full_coverage_drivers", tall_import_driver_count)
print("tall_import_clip", tall_import_action.name)
print("tall_import_support_curves", sum(len(action.fcurves) for action in tall_import_supports.values()))
print("TT_TALL_RIG_AUTO_SETUP_OK")
