"""Prototype visible Tall Toon sleeve/shoulder controls without addon edits.

The prototype adds CTRL_shoulder.L/R as children of the solved upper-arm
mechanisms, retargets the two sleeve driver deltas per side, then measures a
stock smooch solve with no hidden driver correction keys.
"""

import importlib.util
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix


ROOT = Path(__file__).resolve().parents[3]
ADDON = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
MODULE_NAME = "toon_anim_shoulder_prototype"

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


def matrix_error(actual, expected):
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

asset = next(
    item
    for item in scene.toon_anim_assets
    if item.kind == "animation"
    and item.name == "smooch"
    and item.body == "dgl"
    and item.bottom == "shorts"
    and item.part == "legs"
)

rig = addon._find_tall_toon_control_rig(context)
assert rig
parts = addon._tall_rig_parts_from_metadata(context, rig)

# Add one visible additive sleeve control per solved upper arm.  Its rest world
# matrix exactly matches MCH_arm, so the old delta inverse remains valid.
addon._tall_rig_activate_object(rig, "EDIT")
for side in ("L", "R"):
    upper = rig.data.edit_bones["MCH_arm.%s" % side]
    addon._tall_add_edit_bone_from_matrix(
        rig.data.edit_bones,
        "CTRL_shoulder.%s" % side,
        upper.matrix.copy(),
        length=float(upper.length),
        parent=upper,
        layer=addon.TALL_TOON_RIG_CONTROL_LAYER,
    )
addon._tall_rig_activate_object(rig, "POSE")
for side in ("L", "R"):
    pose_bone = rig.pose.bones["CTRL_shoulder.%s" % side]
    pose_bone.rotation_mode = "XYZ"
    pose_bone.lock_location = (True, True, True)
    pose_bone.lock_scale = (True, True, True)

addon.TALL_TOON_RIG_CONTROL_NAMES = addon.TALL_TOON_RIG_CONTROL_NAMES + (
    "CTRL_shoulder.L",
    "CTRL_shoulder.R",
)

original_driver_map = addon._tall_rig_driver_map


def shoulder_driver_map(parts_arg, full_coverage=None):
    mapping = original_driver_map(parts_arg, full_coverage=full_coverage)
    mapping["torso"]["def_left_sleeve_long"] = "CTRL_shoulder.L"
    mapping["torso"]["def_left_sleeve_short"] = "CTRL_shoulder.L"
    mapping["torso"]["def_right_sleeve_long"] = "CTRL_shoulder.R"
    mapping["torso"]["def_right_sleeve_short"] = "CTRL_shoulder.R"
    return mapping


addon._tall_rig_driver_map = shoulder_driver_map
driver_map = shoulder_driver_map(parts)
for side, source_side in (("L", "left"), ("R", "right")):
    for sleeve in ("long", "short"):
        delta = addon._tall_rig_driver_delta(
            rig,
            "torso",
            "def_%s_sleeve_%s" % (source_side, sleeve),
        )
        delta.subtarget = "CTRL_shoulder.%s" % side
        delta.inverse_matrix = addon._tall_world_pose_matrix(
            rig, "CTRL_shoulder.%s" % side
        ).inverted_safe()

addon._bind_animation_triplet_with_tall_preview(context, asset)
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
source_frames = {}
for frame in range(start, end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    source_frames[frame] = {
        (part, deform_name): addon._tall_world_pose_matrix(parts[part], deform_name).copy()
        for part, mapping in driver_map.items()
        for deform_name in mapping
    }

if rig.animation_data:
    rig.animation_data.action = None
build_control = {
    name: rig.matrix_world @ rig.data.bones[name].matrix_local
    for name in addon.TALL_TOON_RIG_CONTROL_NAMES
}
direct_controls = (
    ("CTRL_hips", "legs", "joint_hips"),
    ("CTRL_body", "torso", "root"),
    ("CTRL_spine", "torso", "def_spineB"),
    ("CTRL_chest", "torso", "def_cageA"),
    ("CTRL_neck", "torso", "def_neck"),
    ("CTRL_head", "torso", "def_head"),
)

maximum = {}
identity_follow_max = {"L": [0.0, 0.0, 0.0], "R": [0.0, 0.0, 0.0]}
for frame in range(start, end + 1):
    scene.frame_set(frame)
    for control_name in addon.TALL_TOON_RIG_CONTROL_NAMES:
        rig.pose.bones[control_name].matrix_basis = Matrix.Identity(4)
    context.view_layer.update()
    desired = source_frames[frame]

    hips_world = desired_mechanism(desired[("legs", "joint_hips")], "legs", "joint_hips")
    hips_initial = driver_data[("legs", "joint_hips")]["initial"]
    master_world = hips_world @ hips_initial.inverted_safe() @ build_control["CTRL_master"]
    addon._tall_set_control_world(context, rig, "CTRL_master", master_world)
    for control_name, part, deform_name in direct_controls:
        addon._tall_set_control_world(
            context,
            rig,
            control_name,
            desired_mechanism(desired[(part, deform_name)], part, deform_name),
        )

    for side, source_side in (("L", "left"), ("R", "right")):
        shoulder_name = "def_%s_shoulder" % source_side
        wrist_name = "def_%s_wrist" % source_side
        shoulder = desired_mechanism(desired[("torso", shoulder_name)], "torso", shoulder_name)
        wrist = desired_mechanism(desired[("torso", wrist_name)], "torso", wrist_name)
        addon._tall_set_control_world(context, rig, "CTRL_hand_ik.%s" % side, wrist)
        pole_name = "CTRL_elbow_pole.%s" % side
        shoulder_initial = driver_data[("torso", shoulder_name)]["initial"]
        pole = shoulder @ (shoulder_initial.inverted_safe() @ build_control[pole_name].translation)
        addon._tall_set_pole_world(context, rig, pole_name, pole)

        values = matrix_error(
            addon._tall_world_pose_matrix(rig, "CTRL_shoulder.%s" % side),
            addon._tall_world_pose_matrix(rig, "MCH_arm.%s" % side),
        )
        identity_follow_max[side] = [
            max(identity_follow_max[side][index], values[index]) for index in range(3)
        ]

        # Long and short sleeves have identical stock rotation.  Use long as
        # the canonical solve; short retains only a tiny positional residual.
        sleeve_name = "def_%s_sleeve_long" % source_side
        addon._tall_set_control_world(
            context,
            rig,
            "CTRL_shoulder.%s" % side,
            desired_mechanism(desired[("torso", sleeve_name)], "torso", sleeve_name),
        )

    context.view_layer.update()
    for side, source_side in (("L", "left"), ("R", "right")):
        for deform_name in (
            "def_%s_shoulder" % source_side,
            "def_%s_sleeve_long" % source_side,
            "def_%s_sleeve_short" % source_side,
        ):
            driver_name = addon.TALL_TOON_RIG_DRIVER_PREFIX + "torso__" + deform_name
            values = matrix_error(
                addon._tall_world_pose_matrix(rig, driver_name),
                desired[("torso", deform_name)],
            )
            maximum[deform_name] = [
                max(maximum.get(deform_name, [0.0, 0.0, 0.0])[index], values[index])
                for index in range(3)
            ]

print("TT_SHOULDER_CONTROL_PROTOTYPE")
print("identity_follow", identity_follow_max)
for name in sorted(maximum):
    print(name, maximum[name])
print("TT_SHOULDER_CONTROL_PROTOTYPE_OK")
