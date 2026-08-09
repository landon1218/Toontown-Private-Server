"""Prototype frame-by-frame stock Toon animation retargeting to Tall controls.

Run with Blender 2.92 and Tall_Toon_Animation_Rig_Template.blend.  This binds
the stock tall/shorts walk, samples the original three game armatures while
Tall Rig output constraints are muted, solves animator controls per frame, and
reports how closely the live rig reproduces the source clip.
"""

import math

import bpy
from mathutils import Matrix, Vector

import toon_anim_blender_addon as addon


def world_matrix(obj, bone_name):
    return obj.matrix_world @ obj.pose.bones[bone_name].matrix


def rigid_matrix(matrix):
    return Matrix.Translation(matrix.translation) @ matrix.to_quaternion().to_matrix().to_4x4()


def matrix_error(actual, expected):
    translation = (actual.translation - expected.translation).length
    rotation = math.degrees(actual.to_quaternion().rotation_difference(expected.to_quaternion()).angle)
    rotation = min(abs(rotation), abs(360.0 - rotation))
    scale = (actual.to_scale() - expected.to_scale()).length
    return translation, rotation, scale


context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings
rig = addon._find_tall_toon_control_rig(context)
assert rig and not addon._tall_rig_needs_endpoint_upgrade(rig)
parts = addon._tall_rig_parts_from_metadata(context, rig)

asset = next(
    item
    for item in scene.toon_anim_assets
    if item.kind == "animation"
    and item.name == "walk"
    and item.body == "dgl"
    and item.bottom == "shorts"
    and item.part == "legs"
)
addon._bind_animation_triplet(context, asset)
source_actions = {
    part: parts[part].animation_data.action
    for part in addon.PARTS
}
source_start = min(int(action.frame_range[0]) for action in source_actions.values())
source_end = max(int(action.frame_range[1]) for action in source_actions.values())
scene.frame_start = source_start
scene.frame_end = source_end

driver_map = addon._tall_rig_driver_map(parts)
driver_data = {}
delta_states = []
for part, mapping in driver_map.items():
    for deform_name, mechanism_name in mapping.items():
        delta = addon._tall_rig_driver_delta(rig, part, deform_name)
        delta_states.append((delta, bool(delta.mute)))
        delta.mute = True
context.view_layer.update()
for part, mapping in driver_map.items():
    for deform_name, mechanism_name in mapping.items():
        driver_name = addon.TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
        driver_data[(part, deform_name)] = {
            "base": world_matrix(rig, driver_name).copy(),
            "initial_mechanism": addon._tall_rig_driver_delta(
                rig, part, deform_name
            ).inverse_matrix.inverted_safe(),
            "mechanism": mechanism_name,
        }
for constraint, old_mute in delta_states:
    constraint.mute = old_mute
context.view_layer.update()


def desired_mechanism(source, part, deform_name):
    data = driver_data[(part, deform_name)]
    return source @ data["base"].inverted_safe() @ data["initial_mechanism"]


# Mute only Tall Rig output constraints and capture the genuine game action.
output_states = []
for part, mapping in driver_map.items():
    for deform_name in mapping:
        pose_bone = parts[part].pose.bones[deform_name]
        constraint = next(
            constraint
            for constraint in pose_bone.constraints
            if constraint.name.startswith(addon.TALL_TOON_RIG_CONSTRAINT_PREFIX + "COPY_")
        )
        output_states.append((constraint, bool(constraint.mute)))
        constraint.mute = True

source_frames = {}
for frame in range(source_start, source_end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    source_frames[frame] = {
        (part, deform_name): world_matrix(parts[part], deform_name).copy()
        for part, mapping in driver_map.items()
        for deform_name in mapping
    }
for constraint, old_mute in output_states:
    constraint.mute = old_mute
context.view_layer.update()

# Build a separate editable action.  The part actions remain bound so fingers,
# expression/detail bones, and any joints outside the control map still play.
action = bpy.data.actions.new("TT_Stock_walk_controls")
action.use_fake_user = True
rig.animation_data.action = action


def set_control_world(name, matrix):
    rig.pose.bones[name].matrix = rig.matrix_world.inverted_safe() @ rigid_matrix(matrix)
    context.view_layer.update()


def set_pole_world(name, location):
    pose_bone = rig.pose.bones[name]
    matrix = world_matrix(rig, name)
    matrix.translation = Vector(location)
    pose_bone.matrix = rig.matrix_world.inverted_safe() @ rigid_matrix(matrix)
    context.view_layer.update()


direct_controls = (
    ("CTRL_hips", "legs", "joint_hips"),
    ("CTRL_body", "torso", "root"),
    ("CTRL_spine", "torso", "def_spineB"),
    ("CTRL_chest", "torso", "def_cageA"),
    ("CTRL_neck", "torso", "def_neck"),
    ("CTRL_head", "torso", "def_head"),
)

for frame in range(source_start, source_end + 1):
    scene.frame_set(frame)
    for name in addon.TALL_TOON_RIG_CONTROL_NAMES:
        rig.pose.bones[name].matrix_basis = Matrix.Identity(4)
    context.view_layer.update()

    desired = source_frames[frame]
    for control_name, part, deform_name in direct_controls:
        set_control_world(
            control_name,
            desired_mechanism(desired[(part, deform_name)], part, deform_name),
        )

    for side, source_side in (("L", "left"), ("R", "right")):
        shoulder = desired_mechanism(
            desired[("torso", "def_%s_shoulder" % source_side)],
            "torso",
            "def_%s_shoulder" % source_side,
        )
        elbow = desired_mechanism(
            desired[("torso", "def_%s_elbow" % source_side)],
            "torso",
            "def_%s_elbow" % source_side,
        )
        wrist = desired_mechanism(
            desired[("torso", "def_%s_wrist" % source_side)],
            "torso",
            "def_%s_wrist" % source_side,
        )
        _normal, pole = addon._tall_chain_geometry(
            shoulder.translation,
            elbow.translation,
            wrist.translation,
            (0.0, -1.0, 0.0),
        )
        set_control_world("CTRL_hand_ik.%s" % side, wrist)
        set_pole_world("CTRL_elbow_pole.%s" % side, pole)

        hip = desired_mechanism(
            desired[("legs", "def_%s_hip" % source_side)],
            "legs",
            "def_%s_hip" % source_side,
        )
        knee = desired_mechanism(
            desired[("legs", "def_%s_knee" % source_side)],
            "legs",
            "def_%s_knee" % source_side,
        )
        ankle = desired_mechanism(
            desired[("legs", "def_%s_ankle" % source_side)],
            "legs",
            "def_%s_ankle" % source_side,
        )
        _normal, pole = addon._tall_chain_geometry(
            hip.translation,
            knee.translation,
            ankle.translation,
            (0.0, 1.0, 0.0),
        )
        set_control_world("CTRL_foot_ik.%s" % side, ankle)
        set_pole_world("CTRL_knee_pole.%s" % side, pole)

        ball_name = "def_%s_ball" % source_side
        set_control_world(
            "CTRL_toe.%s" % side,
            desired_mechanism(desired[("legs", ball_name)], "legs", ball_name),
        )

    addon._tall_rig_insert_control_keys(rig, frame, selected_only=False)

    # The friendly rig intentionally compresses several original joints onto
    # one mechanism (forearm details, sleeves, pants, etc.).  Preserve those
    # stock degrees of freedom as hidden keyed driver-bone corrections.  They
    # remain relative to the friendly controls, so later IK edits still layer
    # on top of the captured source detail.
    mechanism_world = {
        (part, deform_name): world_matrix(rig, data["mechanism"]).copy()
        for (part, deform_name), data in driver_data.items()
    }
    for constraint, old_mute in delta_states:
        constraint.mute = True
    context.view_layer.update()
    for (part, deform_name), data in driver_data.items():
        desired_driver_base = (
            data["initial_mechanism"]
            @ mechanism_world[(part, deform_name)].inverted_safe()
            @ desired[(part, deform_name)]
        )
        driver_name = addon.TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
        driver = rig.pose.bones[driver_name]
        driver.rotation_mode = "QUATERNION"
        driver.matrix = rig.matrix_world.inverted_safe() @ desired_driver_base
        driver.keyframe_insert(data_path="location", frame=frame, group=driver_name)
        driver.keyframe_insert(data_path="rotation_quaternion", frame=frame, group=driver_name)
        driver.keyframe_insert(data_path="scale", frame=frame, group=driver_name)
    for constraint, old_mute in delta_states:
        constraint.mute = old_mute
    context.view_layer.update()

for curve in action.fcurves:
    for key in curve.keyframe_points:
        key.interpolation = "LINEAR"

maximum = [0.0, 0.0, 0.0]
worst = [None, None, None]
per_bone = {}
for frame in range(source_start, source_end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    for key, expected in source_frames[frame].items():
        part, deform_name = key
        error = matrix_error(world_matrix(parts[part], deform_name), expected)
        old = per_bone.get(key, [0.0, 0.0, 0.0])
        per_bone[key] = [max(old[index], error[index]) for index in range(3)]
        for index in range(3):
            if error[index] > maximum[index]:
                maximum[index] = error[index]
                worst[index] = (frame, key, error)

print("TT_STOCK_RETARGET")
print("source", asset.name, source_start, source_end, "frames", source_end - source_start + 1)
print("maximum_translation_rotation_scale", maximum)
print("worst_translation_rotation_scale", worst)
for key in sorted(per_bone):
    if per_bone[key][0] > 0.001 or per_bone[key][1] > 0.1:
        print("bone_error", key, per_bone[key])
print("TT_STOCK_RETARGET_DONE")
