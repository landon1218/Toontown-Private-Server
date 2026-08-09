"""Validate a practical elbow-bend helper for the Tall Toon IK rig.

Run against ``Tall_Toon_Animation_Rig_Template.blend`` with Blender 2.92::

    blender-2.92.0-windows64/blender.exe --background \
      anim_work/BlendProjects/Tall_Toon_Animation_Rig_Template.blend \
      --python tools/toon_anim_pipeline/dev/validate_tall_rig_elbow_bend.py

The existing elbow pole chooses the arm's bend *direction*, but an ordinary
two-bone IK chain cannot change bend magnitude while both shoulder and wrist
positions remain fixed.  The production rig adds a keyed ``Elbow Bend`` property
to each pole and a hidden IK target.  The hidden target starts at the hand
control, then moves toward the shoulder as Elbow Bend increases.  Consequently
the wrist shifts (as geometry requires), while wrist orientation, upper/lower
arm lengths, and the solved hand socket remain intact.

Nothing is saved.  The script modifies only the in-memory test scene.
"""

import json
import math
from pathlib import Path

import bpy
from mathutils import Vector


RIG_TAG = "toon_tall_control_rig"
CONSTRAINT_PREFIX = "TT_TALL_RIG_"
BEND_PROPERTY = "elbow_bend"
ROOT = Path(__file__).resolve().parents[3]
ADDON = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
SIDES = {
    "L": {
        "source": "left",
        "test_offset": Vector((-0.35, -0.55, 0.20)),
    },
    "R": {
        "source": "right",
        "test_offset": Vector((0.40, -0.45, 0.25)),
    },
}


def world_matrix(obj, bone_name):
    return obj.matrix_world @ obj.pose.bones[bone_name].matrix


def world_head(obj, bone_name):
    return world_matrix(obj, bone_name).translation.copy()


def world_tail(obj, bone_name):
    return obj.matrix_world @ obj.pose.bones[bone_name].tail


def rotation_error_degrees(actual, expected):
    error = math.degrees(actual.rotation_difference(expected).angle)
    return min(abs(error), abs(360.0 - error))


def matrix_error(actual, expected):
    translation = (actual.translation - expected.translation).length
    rotation = rotation_error_degrees(actual.to_quaternion(), expected.to_quaternion())
    scale = (actual.to_scale() - expected.to_scale()).length
    return translation, rotation, scale


def max_error(left, right):
    return tuple(max(left[index], right[index]) for index in range(3))


def action_signature(action):
    if not action:
        return None
    return tuple(
        (
            curve.data_path,
            int(curve.array_index),
            tuple((float(point.co.x), float(point.co.y), point.interpolation) for point in curve.keyframe_points),
        )
        for curve in action.fcurves
    )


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

# Exercise the checked-in production implementation.  This also upgrades an
# older template in memory, which verifies the compatibility path used by the
# Upgrade Tall Toon Rig button.
namespace = {"__file__": str(ADDON), "__name__": "toon_anim_elbow_bend_validation"}
exec(compile(ADDON.read_text(encoding="utf-8"), str(ADDON), "exec"), namespace)
original_action = rig.animation_data.action if rig.animation_data else None
original_action_signature = action_signature(original_action)
original_version = int(rig.get("toon_tall_control_rig_version", 0))
if namespace["_tall_rig_needs_endpoint_upgrade"](rig):
    created, retargeted = namespace["_upgrade_tall_toon_control_rig"](context, rig)
    if original_version == 2:
        assert created == 4, created
        assert retargeted == 8, retargeted
assert int(rig.get("toon_tall_control_rig_version", 0)) == namespace["TALL_TOON_RIG_VERSION"]
assert not namespace["_tall_rig_needs_endpoint_upgrade"](rig)
assert (rig.animation_data.action if rig.animation_data else None) == original_action
assert action_signature(original_action) == original_action_signature
context.view_layer.update()

# Preserve the initial wrist/palm relationship to the solved hand socket.  It
# lets the test prove that the deform output remains connected after bending.
attached_offsets = {}
for side, settings in SIDES.items():
    source = settings["source"]
    socket = world_matrix(rig, "MCH_hand.%s" % side)
    attached_offsets[side] = {}
    for deform_name in (
        "def_%s_neg_wrist" % source,
        "def_%s_wrist" % source,
        "def_%s_palm" % source,
    ):
        attached_offsets[side][deform_name] = (
            socket.inverted_safe() @ world_matrix(torso, deform_name)
        )

geometry = {}
for side in SIDES:
    pole = rig.pose.bones["CTRL_elbow_pole.%s" % side]
    pole[BEND_PROPERTY] = 0.0

    upper = rig.pose.bones["MCH_arm.%s" % side]
    lower = rig.pose.bones["MCH_forearm.%s" % side]
    upper_length = float(upper.bone.length)
    lower_length = float(lower.bone.length)
    maximum_reach = upper_length + lower_length
    minimum_reach = abs(upper_length - lower_length)
    margin = max(maximum_reach * 0.0001, 0.00001)
    geometry[side] = {
        "upper_length": upper_length,
        "lower_length": lower_length,
        "maximum_reach": maximum_reach,
        "minimum_reach": minimum_reach,
        "margin": margin,
    }

context.view_layer.update()

# Give each hand a reachable, non-degenerate test goal.  This exercises the
# driver's live goal-distance input rather than only validating the rest pose.
for side, settings in SIDES.items():
    shoulder = world_head(rig, "MCH_shoulder_anchor.%s" % side)
    current = world_matrix(rig, "CTRL_hand_ik.%s" % side)
    direction = (current.translation - shoulder).normalized()
    reach = geometry[side]["maximum_reach"]
    desired = shoulder + direction * (reach * 0.76) + settings["test_offset"] * (reach * 0.12)
    transformed = current.copy()
    transformed.translation = desired
    rig.pose.bones["CTRL_hand_ik.%s" % side].matrix = (
        rig.matrix_world.inverted_safe() @ transformed
    )
    rig.pose.bones["CTRL_hand_ik.%s" % side].keyframe_insert(
        data_path="location",
        frame=scene.frame_current,
        group="CTRL_hand_ik.%s" % side,
    )
rig.update_tag(refresh={"OBJECT"})
scene.frame_set(scene.frame_current)
context.view_layer.update()

results = {}
for side in SIDES:
    info = geometry[side]
    upper_length = info["upper_length"]
    lower_length = info["lower_length"]
    maximum_reach = info["maximum_reach"]
    minimum_reach = info["minimum_reach"]
    margin = info["margin"]

    hand_goal = world_matrix(rig, "CTRL_hand_ik.%s" % side)
    shoulder = world_head(rig, "MCH_shoulder_anchor.%s" % side)
    goal_distance = (hand_goal.translation - shoulder).length
    previous_flex = -1.0
    samples = []
    for bend_value in (0.0, 0.15, 0.35, 0.65, 1.0):
        pole = rig.pose.bones["CTRL_elbow_pole.%s" % side]
        pole[BEND_PROPERTY] = bend_value
        rig.update_tag(refresh={"OBJECT"})
        context.view_layer.update()

        shoulder = world_head(rig, "MCH_arm.%s" % side)
        elbow = world_head(rig, "MCH_forearm.%s" % side)
        wrist = world_tail(rig, "MCH_forearm.%s" % side)
        effective = world_matrix(rig, "MCH_hand_target.%s" % side)
        socket = world_matrix(rig, "MCH_hand.%s" % side)

        upper_error = abs((elbow - shoulder).length - upper_length)
        lower_error = abs((wrist - elbow).length - lower_length)
        target_error = (wrist - effective.translation).length
        socket_error = (socket.translation - wrist).length
        rotation_error = rotation_error_degrees(
            socket.to_quaternion(), hand_goal.to_quaternion()
        )
        joint_angle = math.degrees((shoulder - elbow).angle(wrist - elbow))
        flex = 180.0 - joint_angle
        expected_distance = max(
            minimum_reach + margin,
            min(goal_distance, maximum_reach - margin)
            - bend_value * bend_value * 0.5
            * (
                min(goal_distance, maximum_reach - margin)
                - (minimum_reach + margin)
            ),
        )
        distance_error = abs((effective.translation - shoulder).length - expected_distance)

        output_error = (0.0, 0.0, 0.0)
        for deform_name, offset in attached_offsets[side].items():
            expected = socket @ offset
            output_error = max_error(
                output_error,
                matrix_error(world_matrix(torso, deform_name), expected),
            )

        sample = {
            "bend": bend_value,
            "flex_degrees": flex,
            "goal_shift": (hand_goal.translation - wrist).length,
            "upper_length_error": upper_error,
            "lower_length_error": lower_error,
            "effective_target_error": target_error,
            "distance_driver_error": distance_error,
            "socket_error": socket_error,
            "wrist_rotation_error_degrees": rotation_error,
            "deform_output_error": output_error,
            "goal_distance_live": (hand_goal.translation - shoulder).length,
            "effective_distance_live": (effective.translation - shoulder).length,
            "limit_distance": rig.pose.bones["MCH_hand_target.%s" % side].constraints[
                CONSTRAINT_PREFIX + "ELBOW_BEND_DISTANCE_" + side
            ].distance,
            "property_value": float(pole[BEND_PROPERTY]),
        }
        samples.append(sample)

        assert flex + 0.001 >= previous_flex
        assert upper_error < 0.00001
        assert lower_error < 0.00001
        assert target_error < 0.00025
        assert distance_error < 0.00005
        assert socket_error < 0.00001
        assert rotation_error < 0.001
        assert output_error[0] < 0.00005
        assert output_error[1] < 0.001
        assert output_error[2] < 0.00005
        previous_flex = flex

    assert samples[0]["goal_shift"] < 0.00025
    assert samples[-1]["goal_shift"] > maximum_reach * 0.25
    assert samples[-1]["flex_degrees"] > samples[0]["flex_degrees"] + 20.0
    results[side] = {
        "upper_length": upper_length,
        "lower_length": lower_length,
        "goal_distance": goal_distance,
        "samples": samples,
    }

print("TT_TALL_RIG_ELBOW_BEND_VALIDATION")
for side in ("L", "R"):
    side_result = results[side]
    samples = side_result["samples"]
    print(
        "side",
        side,
        "flex_range_degrees",
        (samples[0]["flex_degrees"], samples[-1]["flex_degrees"]),
        "max_length_error",
        max(
            max(sample["upper_length_error"], sample["lower_length_error"])
            for sample in samples
        ),
        "max_ik_target_error",
        max(sample["effective_target_error"] for sample in samples),
        "max_socket_error",
        max(sample["socket_error"] for sample in samples),
        "max_rotation_error_degrees",
        max(sample["wrist_rotation_error_degrees"] for sample in samples),
        "max_deform_error",
        tuple(
            max(sample["deform_output_error"][index] for sample in samples)
            for index in range(3)
        ),
    )
print("TT_TALL_RIG_ELBOW_BEND_VALIDATION_OK")
