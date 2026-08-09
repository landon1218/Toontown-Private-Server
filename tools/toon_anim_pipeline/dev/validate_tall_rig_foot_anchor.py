"""Validate solved foot sockets and toe controls for Tall Toon leg IK.

Run against Tall_Toon_Animation_Rig_Template.blend with Blender 2.92.  The
scene is changed only in memory.  Each MCH_foot is connected to a shin tip,
copies world rotation from its free foot IK control, and becomes the parent of
the toe control.  Extreme unreachable targets then verify that ankle and ball
outputs remain attached without stretching while foot and toe rotation work.
"""

import json
import math

import bpy
from mathutils import Matrix, Quaternion, Vector


RIG_TAG = "toon_tall_control_rig"
CONSTRAINT_PREFIX = "TT_TALL_RIG_"
SIDE_DATA = {
    "L": {
        "ankle": "def_left_ankle",
        "ball": "def_left_ball",
        "axis": Vector((-0.30, 0.45, 0.84)),
        "toe_angles": (math.radians(31.0), math.radians(-12.0), math.radians(8.0)),
    },
    "R": {
        "ankle": "def_right_ankle",
        "ball": "def_right_ball",
        "axis": Vector((0.38, -0.25, 0.89)),
        "toe_angles": (math.radians(-27.0), math.radians(15.0), math.radians(-9.0)),
    },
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
legs = bpy.data.objects[part_names["legs"]]
scene.frame_set(int(rig.get("toon_rig_build_frame", 1)))
context.view_layer.update()

initial = {}
for side, names in SIDE_DATA.items():
    initial[side] = {
        "foot_control": world_pose_matrix(rig, "CTRL_foot_ik.%s" % side).copy(),
        "toe_control": world_pose_matrix(rig, "CTRL_toe.%s" % side).copy(),
        "ankle": world_pose_matrix(legs, names["ankle"]).copy(),
        "ball": world_pose_matrix(legs, names["ball"]).copy(),
    }

if context.object and context.object.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")
for obj in scene.objects:
    obj.select_set(False)
rig.select_set(True)
context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for side in ("L", "R"):
    mechanism_name = "MCH_foot.%s" % side
    if mechanism_name in rig.data.edit_bones:
        rig.data.edit_bones.remove(rig.data.edit_bones[mechanism_name])
    parent = rig.data.edit_bones["MCH_shin.%s" % side]
    control_local = rig.matrix_world.inverted_safe() @ initial[side]["foot_control"]
    y_axis = control_local.to_3x3().col[1].normalized()
    z_axis = control_local.to_3x3().col[2].normalized()
    foot = rig.data.edit_bones.new(mechanism_name)
    foot.head = parent.tail
    foot.tail = foot.head + y_axis * 0.50
    foot.align_roll(z_axis)
    foot.parent = parent
    foot.use_connect = True
    foot.layers = tuple(index == 1 for index in range(32))

    # Keep the toe's rest transform exactly where it was, changing only the
    # parent from the unreachable target control to the solved endpoint.
    toe = rig.data.edit_bones["CTRL_toe.%s" % side]
    toe.parent = foot
    toe.use_connect = False
bpy.ops.object.mode_set(mode="POSE")

for side in ("L", "R"):
    mechanism_name = "MCH_foot.%s" % side
    mechanism = rig.pose.bones[mechanism_name]
    mechanism.rotation_mode = "XYZ"
    mechanism.ik_stretch = 0.0
    copy_rotation = mechanism.constraints.new("COPY_ROTATION")
    copy_rotation.name = CONSTRAINT_PREFIX + "FOOT_ROTATION_" + side
    copy_rotation.target = rig
    copy_rotation.subtarget = "CTRL_foot_ik.%s" % side
    copy_rotation.target_space = "WORLD"
    copy_rotation.owner_space = "WORLD"
    copy_rotation.mix_mode = "REPLACE"

context.view_layer.update()

# The ankle output follows the new solved socket.  The ball output continues
# to follow CTRL_toe, whose new parent now keeps its origin at the solved foot.
for side, names in SIDE_DATA.items():
    mechanism_name = "MCH_foot.%s" % side
    ankle_driver = rig.pose.bones["DRV_legs__" + names["ankle"]]
    ankle_delta = next(
        constraint
        for constraint in ankle_driver.constraints
        if constraint.type == "CHILD_OF"
        and constraint.name.startswith(CONSTRAINT_PREFIX + "DELTA_")
    )
    ankle_delta.subtarget = mechanism_name
    ankle_delta.inverse_matrix = world_pose_matrix(
        rig, mechanism_name
    ).inverted_safe()

    # Reapply the toe inverse explicitly after changing its parent.  At build
    # pose its world matrix is preserved, so this is mathematically identical
    # but avoids relying on the old constraint's stored value.
    ball_driver = rig.pose.bones["DRV_legs__" + names["ball"]]
    ball_delta = next(
        constraint
        for constraint in ball_driver.constraints
        if constraint.type == "CHILD_OF"
        and constraint.name.startswith(CONSTRAINT_PREFIX + "DELTA_")
    )
    ball_delta.inverse_matrix = world_pose_matrix(
        rig, "CTRL_toe.%s" % side
    ).inverted_safe()
context.view_layer.update()

initial_maximum = [0.0, 0.0, 0.0]
relative = {}
for side, names in SIDE_DATA.items():
    mechanism_initial = world_pose_matrix(rig, "MCH_foot.%s" % side)
    toe_initial = world_pose_matrix(rig, "CTRL_toe.%s" % side)
    current_ankle = world_pose_matrix(legs, names["ankle"])
    current_ball = world_pose_matrix(legs, names["ball"])
    for current, expected in (
        (current_ankle, initial[side]["ankle"]),
        (current_ball, initial[side]["ball"]),
    ):
        error = matrix_error(current, expected)
        initial_maximum = [
            max(initial_maximum[index], error[index]) for index in range(3)
        ]
    relative[side] = {
        "ankle": mechanism_initial.inverted_safe() @ current_ankle,
        "ball": toe_initial.inverted_safe() @ current_ball,
        "toe_translation": (
            mechanism_initial.inverted_safe() @ toe_initial
        ).translation.copy(),
    }

results = {}
for side, names in SIDE_DATA.items():
    upper_name = "MCH_thigh.%s" % side
    lower_name = "MCH_shin.%s" % side
    control_name = "CTRL_foot_ik.%s" % side
    mechanism_name = "MCH_foot.%s" % side
    toe_name = "CTRL_toe.%s" % side

    hip = world_pose_head(rig, upper_name)
    knee_at_rest = world_pose_head(rig, lower_name)
    ankle_at_rest = world_pose_tail(rig, lower_name)
    upper_length = (knee_at_rest - hip).length
    lower_length = (ankle_at_rest - knee_at_rest).length
    reach = upper_length + lower_length
    outward = (ankle_at_rest - hip).normalized()
    far_target = hip + outward * (reach * 4.25) + names["axis"].normalized() * reach

    base_rotation = initial[side]["foot_control"].to_quaternion()
    turn = Quaternion(names["axis"].normalized(), math.radians(68.0))
    target_rotation = turn @ base_rotation
    target_world = Matrix.Translation(far_target) @ target_rotation.to_matrix().to_4x4()
    rig.pose.bones[control_name].matrix = (
        rig.matrix_world.inverted_safe() @ target_world
    )
    context.view_layer.update()

    # Animate the toe independently after its solved-socket parent updates.
    toe = rig.pose.bones[toe_name]
    toe.rotation_mode = "XYZ"
    toe.rotation_euler = names["toe_angles"]
    context.view_layer.update()

    hip = world_pose_head(rig, upper_name)
    knee = world_pose_head(rig, lower_name)
    solved_ankle = world_pose_tail(rig, lower_name)
    control_world = world_pose_matrix(rig, control_name)
    mechanism_world = world_pose_matrix(rig, mechanism_name)
    toe_world = world_pose_matrix(rig, toe_name)
    ankle_world = world_pose_matrix(legs, names["ankle"])
    ball_world = world_pose_matrix(legs, names["ball"])

    expected_ankle = mechanism_world @ relative[side]["ankle"]
    expected_ball = toe_world @ relative[side]["ball"]
    toe_local_translation = (
        mechanism_world.inverted_safe() @ toe_world
    ).translation

    results[side] = {
        "target_distance": (control_world.translation - hip).length,
        "maximum_reach": reach,
        "target_gap": (control_world.translation - solved_ankle).length,
        "upper_length_error": abs((knee - hip).length - upper_length),
        "lower_length_error": abs((solved_ankle - knee).length - lower_length),
        "anchor_error": (mechanism_world.translation - solved_ankle).length,
        "foot_rotation_error_degrees": rotation_error_degrees(
            mechanism_world.to_quaternion(), control_world.to_quaternion()
        ),
        "toe_offset_error": (
            toe_local_translation - relative[side]["toe_translation"]
        ).length,
        "ankle_output_error": matrix_error(ankle_world, expected_ankle),
        "ball_output_error": matrix_error(ball_world, expected_ball),
        "ankle_offset_from_solved": (
            ankle_world.translation - solved_ankle
        ).length,
        "ball_offset_from_toe": (
            ball_world.translation - toe_world.translation
        ).length,
        "toe_rotation_degrees": tuple(
            math.degrees(value) for value in names["toe_angles"]
        ),
    }

print("TT_TALL_RIG_FOOT_ANCHOR_VALIDATION")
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
    assert result["foot_rotation_error_degrees"] < 0.001
    assert result["toe_offset_error"] < 0.00001
    assert result["ankle_output_error"][0] < 0.00001
    assert result["ankle_output_error"][1] < 0.001
    assert result["ankle_output_error"][2] < 0.00001
    assert result["ball_output_error"][0] < 0.00001
    assert result["ball_output_error"][1] < 0.001
    assert result["ball_output_error"][2] < 0.00001
print("TT_TALL_RIG_FOOT_ANCHOR_VALIDATION_OK")
