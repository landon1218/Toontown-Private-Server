"""Validate the in-place Tall Toon rig v1 -> v3 compatibility upgrade.

Run this with Blender 2.92 and the version-1 template before regenerating it.
The test adds reachable and unreachable control keys in memory, upgrades the
saved rig, verifies that the action/key data is unchanged, and checks visual
bake fidelity at the extreme pose.
"""

import math
from pathlib import Path

import bpy
from mathutils import Vector


ROOT = Path(__file__).resolve().parents[3]
ADDON = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
namespace = {"__file__": str(ADDON), "__name__": "toon_anim_upgrade_validation"}
exec(compile(ADDON.read_text(encoding="utf-8"), str(ADDON), "exec"), namespace)


def world_matrix(obj, bone_name):
    return obj.matrix_world @ obj.pose.bones[bone_name].matrix


def matrix_error(actual, expected):
    translation = (actual.translation - expected.translation).length
    rotation = math.degrees(actual.to_quaternion().rotation_difference(expected.to_quaternion()).angle)
    rotation = min(abs(rotation), abs(360.0 - rotation))
    scale = (actual.to_scale() - expected.to_scale()).length
    return translation, rotation, scale


def action_signature(action):
    return tuple(
        (
            curve.data_path,
            curve.array_index,
            tuple(
                (
                    float(point.co.x),
                    float(point.co.y),
                    point.interpolation,
                    float(point.handle_left.x),
                    float(point.handle_left.y),
                    float(point.handle_right.x),
                    float(point.handle_right.y),
                )
                for point in curve.keyframe_points
            ),
        )
        for curve in action.fcurves
    )


context = bpy.context
scene = context.scene
rig = namespace["_find_tall_toon_control_rig"](context)
assert rig is not None
assert int(rig.get("toon_tall_control_rig_version", 0)) == 1
assert "MCH_hand.L" not in rig.data.bones
assert "MCH_foot.L" not in rig.data.bones
parts = namespace["_tall_rig_parts_from_metadata"](context, rig)

# Add a reachable keyed pose that must be visually identical after migration.
scene.frame_set(5)
for name, offset in (
    ("CTRL_hand_ik.L", Vector((0.12, -0.08, 0.10))),
    ("CTRL_hand_ik.R", Vector((-0.10, 0.06, 0.09))),
    ("CTRL_foot_ik.L", Vector((0.07, 0.05, 0.08))),
    ("CTRL_foot_ik.R", Vector((-0.06, -0.04, 0.07))),
):
    pose_bone = rig.pose.bones[name]
    matrix = pose_bone.matrix.copy()
    matrix.translation += offset
    pose_bone.matrix = matrix
namespace["_tall_rig_insert_control_keys"](rig, 5, selected_only=False)
context.view_layer.update()

# Add extreme keyed targets.  Version 1 separates here; version 3 must attach.
scene.frame_set(10)
for name, offset in (
    ("CTRL_hand_ik.L", Vector((8.0, 0.4, 0.6))),
    ("CTRL_hand_ik.R", Vector((-8.0, -0.3, 0.5))),
    ("CTRL_foot_ik.L", Vector((8.0, 0.2, 0.4))),
    ("CTRL_foot_ik.R", Vector((-8.0, -0.2, 0.3))),
):
    pose_bone = rig.pose.bones[name]
    matrix = pose_bone.matrix.copy()
    matrix.translation += offset
    pose_bone.matrix = matrix
rig.pose.bones["CTRL_toe.L"].rotation_euler.x += math.radians(24.0)
rig.pose.bones["CTRL_toe.R"].rotation_euler.x += math.radians(-19.0)
namespace["_tall_rig_insert_control_keys"](rig, 10, selected_only=False)
context.view_layer.update()

action = rig.animation_data.action
signature_before = action_signature(action)
scene.frame_set(5)
context.view_layer.update()
mapping = namespace["_tall_rig_driver_map"](parts)
reachable_before = {
    (part, bone): world_matrix(parts[part], bone).copy()
    for part, part_mapping in mapping.items()
    for bone in part_mapping
}

created, retargeted = namespace["_upgrade_tall_toon_control_rig"](context, rig)
assert created == 8
assert retargeted == 8
assert int(rig.get("toon_tall_control_rig_version", 0)) == namespace["TALL_TOON_RIG_VERSION"]
assert rig.animation_data.action == action
assert action_signature(action) == signature_before
for side in ("L", "R"):
    assert rig.data.bones["MCH_hand.%s" % side].parent.name == "MCH_forearm.%s" % side
    assert rig.data.bones["MCH_hand.%s" % side].use_connect
    assert rig.data.bones["MCH_foot.%s" % side].parent.name == "MCH_shin.%s" % side
    assert rig.data.bones["MCH_foot.%s" % side].use_connect
    assert rig.data.bones["CTRL_toe.%s" % side].parent.name == "MCH_foot.%s" % side
    assert "MCH_shoulder_anchor.%s" % side in rig.data.bones
    assert "MCH_hand_target.%s" % side in rig.data.bones
    assert namespace["TALL_TOON_ELBOW_BEND_PROP"] in rig.pose.bones["CTRL_elbow_pole.%s" % side]

context.view_layer.update()
reachable_maximum = [0.0, 0.0, 0.0]
reachable_worst = None
for key, expected in reachable_before.items():
    part, bone = key
    error = matrix_error(world_matrix(parts[part], bone), expected)
    if reachable_worst is None or error[0] > reachable_worst[1][0]:
        reachable_worst = (key, error)
    reachable_maximum = [max(reachable_maximum[index], error[index]) for index in range(3)]

# Capture build-pose relative offsets so palm/toe offsets are tested exactly.
scene.frame_set(int(rig.get("toon_rig_build_frame", 1)))
context.view_layer.update()
relative = {}
for side, source_side in (("L", "left"), ("R", "right")):
    relative[(side, "wrist")] = world_matrix(rig, "MCH_hand.%s" % side).inverted_safe() @ world_matrix(
        parts["torso"], "def_%s_wrist" % source_side
    )
    relative[(side, "palm")] = world_matrix(rig, "MCH_hand.%s" % side).inverted_safe() @ world_matrix(
        parts["torso"], "def_%s_palm" % source_side
    )
    relative[(side, "ankle")] = world_matrix(rig, "MCH_foot.%s" % side).inverted_safe() @ world_matrix(
        parts["legs"], "def_%s_ankle" % source_side
    )
    relative[(side, "ball")] = world_matrix(rig, "CTRL_toe.%s" % side).inverted_safe() @ world_matrix(
        parts["legs"], "def_%s_ball" % source_side
    )

scene.frame_set(10)
context.view_layer.update()
endpoint_maximum = [0.0, 0.0, 0.0]
target_gaps = []
for side, source_side in (("L", "left"), ("R", "right")):
    hand = world_matrix(rig, "MCH_hand.%s" % side)
    foot = world_matrix(rig, "MCH_foot.%s" % side)
    toe = world_matrix(rig, "CTRL_toe.%s" % side)
    forearm_tail = rig.matrix_world @ rig.pose.bones["MCH_forearm.%s" % side].tail
    shin_tail = rig.matrix_world @ rig.pose.bones["MCH_shin.%s" % side].tail
    endpoint_maximum[0] = max(
        endpoint_maximum[0],
        (hand.translation - forearm_tail).length,
        (foot.translation - shin_tail).length,
    )
    hand_rotation = math.degrees(
        hand.to_quaternion().rotation_difference(
            world_matrix(rig, "CTRL_hand_ik.%s" % side).to_quaternion()
        ).angle
    )
    foot_rotation = math.degrees(
        foot.to_quaternion().rotation_difference(
            world_matrix(rig, "CTRL_foot_ik.%s" % side).to_quaternion()
        ).angle
    )
    endpoint_maximum[1] = max(endpoint_maximum[1], hand_rotation, foot_rotation)
    for actual, expected in (
        (world_matrix(parts["torso"], "def_%s_wrist" % source_side), hand @ relative[(side, "wrist")]),
        (world_matrix(parts["torso"], "def_%s_palm" % source_side), hand @ relative[(side, "palm")]),
        (world_matrix(parts["legs"], "def_%s_ankle" % source_side), foot @ relative[(side, "ankle")]),
        (world_matrix(parts["legs"], "def_%s_ball" % source_side), toe @ relative[(side, "ball")]),
    ):
        error = matrix_error(actual, expected)
        endpoint_maximum = [max(endpoint_maximum[index], error[index]) for index in range(3)]
    target_gaps.extend(
        (
            (world_matrix(rig, "CTRL_hand_ik.%s" % side).translation - forearm_tail).length,
            (world_matrix(rig, "CTRL_foot_ik.%s" % side).translation - shin_tail).length,
        )
    )

# Extreme poses must survive the existing visual-bake/export preparation path.
live = {
    (part, bone): world_matrix(parts[part], bone).copy()
    for part, part_mapping in mapping.items()
    for bone in part_mapping
}
scene.frame_start = 1
scene.frame_end = 10
state = namespace["_begin_tall_rig_visual_bake"](context, rig)
scene.frame_set(10)
context.view_layer.update()
bake_maximum = [0.0, 0.0, 0.0]
for key, expected in live.items():
    part, bone = key
    error = matrix_error(world_matrix(parts[part], bone), expected)
    bake_maximum = [max(bake_maximum[index], error[index]) for index in range(3)]
namespace["_restore_tall_rig_visual_bake"](context, state, remove_baked=True)

print("TT_TALL_RIG_V1_UPGRADE")
print("reachable_max_translation_rotation_scale", reachable_maximum)
print("reachable_worst", reachable_worst)
print("endpoint_max_translation_rotation_scale", endpoint_maximum)
print("minimum_unreachable_target_gap", min(target_gaps))
print("bake_max_translation_rotation_scale", bake_maximum)
# Adding a connected child makes Blender reevaluate the two-bone IK chain;
# the solved tip can shift by a few ten-thousandths from floating-point
# convergence even for an otherwise reachable target.
assert reachable_maximum[0] < 0.0001
assert reachable_maximum[1] < 0.001
assert reachable_maximum[2] < 0.00001
assert endpoint_maximum[0] < 0.00001
assert endpoint_maximum[1] < 0.001
assert endpoint_maximum[2] < 0.00001
assert min(target_gaps) > 1.0
assert bake_maximum[0] < 0.00001
assert bake_maximum[1] < 0.001
assert bake_maximum[2] < 0.00001
print("TT_TALL_RIG_V1_UPGRADE_OK")
