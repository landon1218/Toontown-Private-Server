"""Validate a solved-hand anchor for overextended Tall Toon arm IK.

Run against Tall_Toon_Animation_Rig_Template.blend with Blender 2.92.  This
script modifies only the in-memory test scene: it adds MCH_hand bones at the
forearm tips, makes them copy hand-control rotation, retargets the existing
wrist/palm delta drivers, and exercises both hand controls far beyond reach.
"""

import json
import math

import bpy
from mathutils import Matrix, Quaternion, Vector


RIG_TAG = "toon_tall_control_rig"
CONSTRAINT_PREFIX = "TT_TALL_RIG_"
ATTACHED_BONES = {
    "L": ("def_left_neg_wrist", "def_left_wrist", "def_left_palm"),
    "R": ("def_right_neg_wrist", "def_right_wrist", "def_right_palm"),
}


def world_pose_matrix(obj, bone_name):
    return obj.matrix_world @ obj.pose.bones[bone_name].matrix


def world_pose_head(obj, bone_name):
    return world_pose_matrix(obj, bone_name).translation.copy()


def world_pose_tail(obj, bone_name):
    return obj.matrix_world @ obj.pose.bones[bone_name].tail


def matrix_error(actual, expected):
    translation = (actual.translation - expected.translation).length
    rotation = math.degrees(
        actual.to_quaternion().rotation_difference(expected.to_quaternion()).angle
    )
    if rotation > 180.0:
        rotation = 360.0 - rotation
    scale = (actual.to_scale() - expected.to_scale()).length
    return translation, abs(rotation), scale


def rotation_error_degrees(actual, expected):
    error = math.degrees(actual.rotation_difference(expected).angle)
    return min(abs(error), abs(360.0 - error))


context = bpy.context
scene = context.scene
rig = next(
    obj
    for obj in scene.objects
    if obj.type == "ARMATURE" and bool(obj.get(RIG_TAG))
)
part_names = json.loads(rig["toon_rig_part_objects"])
torso = bpy.data.objects[part_names["torso"]]
scene.frame_set(int(rig.get("toon_rig_build_frame", 1)))
context.view_layer.update()

initial = {}
for side in ("L", "R"):
    initial[side] = {
        "control": world_pose_matrix(rig, "CTRL_hand_ik.%s" % side).copy(),
        "deform": {
            name: world_pose_matrix(torso, name).copy()
            for name in ATTACHED_BONES[side]
        },
    }

# Add a connected child at each forearm tip.  Its head must remain at the IK
# chain's solved endpoint; only its world rotation is allowed to follow the
# animator-facing hand control.
if context.object and context.object.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")
for obj in scene.objects:
    obj.select_set(False)
rig.select_set(True)
context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for side in ("L", "R"):
    name = "MCH_hand.%s" % side
    if name in rig.data.edit_bones:
        rig.data.edit_bones.remove(rig.data.edit_bones[name])
    parent = rig.data.edit_bones["MCH_forearm.%s" % side]
    control_local = rig.matrix_world.inverted_safe() @ initial[side]["control"]
    y_axis = control_local.to_3x3().col[1].normalized()
    z_axis = control_local.to_3x3().col[2].normalized()
    hand = rig.data.edit_bones.new(name)
    hand.head = parent.tail
    hand.tail = hand.head + y_axis * 0.45
    hand.align_roll(z_axis)
    hand.parent = parent
    hand.use_connect = True
    hand.layers = tuple(index == 1 for index in range(32))
bpy.ops.object.mode_set(mode="POSE")

for side in ("L", "R"):
    mechanism_name = "MCH_hand.%s" % side
    mechanism = rig.pose.bones[mechanism_name]
    mechanism.rotation_mode = "XYZ"
    mechanism.ik_stretch = 0.0
    copy_rotation = mechanism.constraints.new("COPY_ROTATION")
    copy_rotation.name = CONSTRAINT_PREFIX + "HAND_ROTATION_" + side
    copy_rotation.target = rig
    copy_rotation.subtarget = "CTRL_hand_ik.%s" % side
    copy_rotation.target_space = "WORLD"
    copy_rotation.owner_space = "WORLD"
    copy_rotation.mix_mode = "REPLACE"

context.view_layer.update()

# Repoint only the three hand-attached output drivers.  Each Child Of inverse
# is the new mechanism's build-pose world matrix inverse, preserving the
# original wrist/palm offsets and scales exactly.
for side in ("L", "R"):
    mechanism_name = "MCH_hand.%s" % side
    inverse = world_pose_matrix(rig, mechanism_name).inverted_safe()
    for deform_name in ATTACHED_BONES[side]:
        driver_name = "DRV_torso__" + deform_name
        driver = rig.pose.bones[driver_name]
        delta = next(
            constraint
            for constraint in driver.constraints
            if constraint.type == "CHILD_OF"
            and constraint.name.startswith(CONSTRAINT_PREFIX + "DELTA_")
        )
        delta.subtarget = mechanism_name
        delta.inverse_matrix = inverse
context.view_layer.update()

initial_maximum = [0.0, 0.0, 0.0]
relative_offsets = {}
for side in ("L", "R"):
    mechanism_initial = world_pose_matrix(rig, "MCH_hand.%s" % side)
    relative_offsets[side] = {}
    for deform_name in ATTACHED_BONES[side]:
        current = world_pose_matrix(torso, deform_name)
        error = matrix_error(current, initial[side]["deform"][deform_name])
        initial_maximum = [
            max(initial_maximum[index], error[index]) for index in range(3)
        ]
        relative_offsets[side][deform_name] = (
            mechanism_initial.inverted_safe() @ current
        )

results = {}
for side, axis in (("L", Vector((-0.20, -0.45, 0.87))), ("R", Vector((0.35, 0.25, 0.90)))):
    upper_name = "MCH_arm.%s" % side
    lower_name = "MCH_forearm.%s" % side
    control_name = "CTRL_hand_ik.%s" % side
    mechanism_name = "MCH_hand.%s" % side

    shoulder = world_pose_head(rig, upper_name)
    elbow_at_rest = world_pose_head(rig, lower_name)
    wrist_at_rest = world_pose_tail(rig, lower_name)
    upper_length = (elbow_at_rest - shoulder).length
    lower_length = (wrist_at_rest - elbow_at_rest).length
    reach = upper_length + lower_length
    outward = (wrist_at_rest - shoulder).normalized()
    far_target = shoulder + outward * (reach * 4.0) + axis.normalized() * reach

    base_rotation = initial[side]["control"].to_quaternion()
    turn = Quaternion(axis.normalized(), math.radians(73.0))
    target_rotation = turn @ base_rotation
    target_world = Matrix.Translation(far_target) @ target_rotation.to_matrix().to_4x4()
    rig.pose.bones[control_name].matrix = (
        rig.matrix_world.inverted_safe() @ target_world
    )
    context.view_layer.update()

    shoulder = world_pose_head(rig, upper_name)
    elbow = world_pose_head(rig, lower_name)
    solved_wrist = world_pose_tail(rig, lower_name)
    control_world = world_pose_matrix(rig, control_name)
    mechanism_world = world_pose_matrix(rig, mechanism_name)

    output_maximum = [0.0, 0.0, 0.0]
    wrist_offsets = {}
    for deform_name in ATTACHED_BONES[side]:
        actual = world_pose_matrix(torso, deform_name)
        expected = mechanism_world @ relative_offsets[side][deform_name]
        error = matrix_error(actual, expected)
        output_maximum = [
            max(output_maximum[index], error[index]) for index in range(3)
        ]
        wrist_offsets[deform_name] = (actual.translation - solved_wrist).length

    results[side] = {
        "target_distance": (control_world.translation - shoulder).length,
        "maximum_reach": reach,
        "target_gap": (control_world.translation - solved_wrist).length,
        "upper_length_error": abs((elbow - shoulder).length - upper_length),
        "lower_length_error": abs((solved_wrist - elbow).length - lower_length),
        "anchor_error": (mechanism_world.translation - solved_wrist).length,
        "rotation_error_degrees": rotation_error_degrees(
            mechanism_world.to_quaternion(), control_world.to_quaternion()
        ),
        "output_maximum": output_maximum,
        "deform_offsets_from_solved_wrist": wrist_offsets,
    }

print("TT_TALL_RIG_HAND_ANCHOR_VALIDATION")
print("initial_max_translation_rotation_scale", initial_maximum)
for side in ("L", "R"):
    print("side", side, results[side])

assert initial_maximum[0] < 0.00001
assert initial_maximum[1] < 0.001
assert initial_maximum[2] < 0.00001
for side in ("L", "R"):
    result = results[side]
    assert result["target_distance"] > result["maximum_reach"] * 3.0
    assert result["target_gap"] > result["maximum_reach"] * 2.0
    assert result["upper_length_error"] < 0.00001
    assert result["lower_length_error"] < 0.00001
    assert result["anchor_error"] < 0.00001
    assert result["rotation_error_degrees"] < 0.001
    assert result["output_maximum"][0] < 0.00001
    assert result["output_maximum"][1] < 0.001
    assert result["output_maximum"][2] < 0.00001
print("TT_TALL_RIG_HAND_ANCHOR_VALIDATION_OK")
