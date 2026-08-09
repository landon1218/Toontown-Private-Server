"""Validate inverse retargeting of stock Toon motion onto Tall Toon controls.

Run with Blender 2.92 and Tall_Toon_Animation_Rig_Template.blend.  Pass an
optional stock animation name after ``--`` (default: ``walk``).  This script
does not save.  It binds the real three-part action, samples it with rig output
constraints muted, inverse-solves every animator control on every integer
frame, and reports canonical versus shared-helper fidelity.
"""

import math
import sys

import bpy
from mathutils import Matrix, Vector

import toon_anim_blender_addon as addon


ANIMATION = (
    sys.argv[sys.argv.index("--") + 1]
    if "--" in sys.argv and sys.argv.index("--") + 1 < len(sys.argv)
    else "walk"
)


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


def merge_maximum(maximum, error):
    return [max(maximum[index], error[index]) for index in range(3)]


def action_bones(action):
    result = set()
    if not action:
        return result
    prefix = 'pose.bones["'
    for curve in action.fcurves:
        if curve.data_path.startswith(prefix) and '"]' in curve.data_path[len(prefix):]:
            result.add(curve.data_path[len(prefix):].split('"]', 1)[0])
    return result


context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings
rig = addon._find_tall_toon_control_rig(context)
assert rig and not addon._tall_rig_needs_endpoint_upgrade(rig)
parts = addon._tall_rig_parts_from_metadata(context, rig)
driver_map = addon._tall_rig_driver_map(parts)

asset = next(
    item
    for item in scene.toon_anim_assets
    if item.kind == "animation"
    and item.name == ANIMATION
    and item.body == "dgl"
    and item.bottom == "shorts"
    and item.part == "legs"
)
addon._bind_animation_triplet(context, asset)
source_actions = {
    part: parts[part].animation_data.action
    for part in addon.PARTS
}
source_channels = {
    part: action_bones(action)
    for part, action in source_actions.items()
}
source_interpolation = {
    part: sorted({
        key.interpolation
        for curve in action.fcurves
        for key in curve.keyframe_points
    })
    for part, action in source_actions.items()
}
source_start = min(int(action.frame_range[0]) for action in source_actions.values())
source_end = max(int(action.frame_range[1]) for action in source_actions.values())
scene.frame_start = source_start
scene.frame_end = source_end

# Recover D0 and M0 from the already-built driver constraints.  With each
# delta muted, its driver world matrix is D0; inverse_matrix^-1 is M0.
driver_data = {}
delta_states = []
for part, mapping in driver_map.items():
    for deform_name in mapping:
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


def desired_mechanism(source_matrix, part, deform_name):
    data = driver_data[(part, deform_name)]
    # D = M M0^-1 D0  ->  M = D D0^-1 M0
    return source_matrix @ data["base"].inverted_safe() @ data["initial_mechanism"]


# Capture the source clip independently from its eventual constrained result.
output_states = []
for part, mapping in driver_map.items():
    for deform_name in mapping:
        pose_bone = parts[part].pose.bones[deform_name]
        constraint = next(
            item
            for item in pose_bone.constraints
            if item.name.startswith(addon.TALL_TOON_RIG_CONSTRAINT_PREFIX + "COPY_")
        )
        output_states.append((constraint, bool(constraint.mute)))
        constraint.mute = True
context.view_layer.update()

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

# Build-pose control matrices and pole references.  Mapping the original pole
# through the desired upper-bone delta preserves the chain's roll reference;
# using only the elbow/knee position produced correct endpoints but arbitrary
# 80-150 degree roll errors on stock arm motion.
build_frame = int(rig.get("toon_rig_build_frame", 1))
scene.frame_set(build_frame)
context.view_layer.update()
build_control = {
    name: world_matrix(rig, name).copy()
    for name in addon.TALL_TOON_RIG_CONTROL_NAMES
}

previous_rig_action = rig.animation_data.action
action = bpy.data.actions.new("TT_Stock_%s_inverse_controls" % ANIMATION)
action.use_fake_user = True
rig.animation_data.action = action
previous_eulers = {}
previous_driver_quaternions = {}
requested_scale_delta = 0.0


def set_control_world(name, requested):
    global requested_scale_delta
    pose_bone = rig.pose.bones[name]
    pose_bone.matrix = rig.matrix_world.inverted_safe() @ rigid_matrix(requested)
    basis = pose_bone.matrix_basis.copy()
    location, rotation, scale = basis.decompose()
    requested_scale_delta = max(
        requested_scale_delta,
        (scale - Vector((1.0, 1.0, 1.0))).length,
    )
    previous = previous_eulers.get(name)
    euler = rotation.to_euler("XYZ", previous) if previous is not None else rotation.to_euler("XYZ")
    pose_bone.location = location
    pose_bone.rotation_mode = "XYZ"
    pose_bone.rotation_euler = euler
    pose_bone.scale = (1.0, 1.0, 1.0)
    previous_eulers[name] = euler.copy()
    context.view_layer.update()


def set_pole_world(name, location):
    matrix = world_matrix(rig, name)
    matrix.translation = Vector(location)
    set_control_world(name, matrix)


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
    desired = source_frames[frame]

    # Decompose global/root motion onto master, then set hips to its exact
    # world request.  The hips local residual is therefore normally identity.
    hips_world = desired_mechanism(desired[("legs", "joint_hips")], "legs", "joint_hips")
    hips_initial = driver_data[("legs", "joint_hips")]["initial_mechanism"]
    master_world = hips_world @ hips_initial.inverted_safe() @ build_control["CTRL_master"]
    set_control_world("CTRL_master", master_world)

    for control_name, part, deform_name in direct_controls:
        set_control_world(
            control_name,
            desired_mechanism(desired[(part, deform_name)], part, deform_name),
        )

    for side, source_side in (("L", "left"), ("R", "right")):
        shoulder_name = "def_%s_shoulder" % source_side
        elbow_name = "def_%s_elbow" % source_side
        wrist_name = "def_%s_wrist" % source_side
        upper = desired_mechanism(desired[("torso", shoulder_name)], "torso", shoulder_name)
        wrist = desired_mechanism(desired[("torso", wrist_name)], "torso", wrist_name)
        set_control_world("CTRL_hand_ik.%s" % side, wrist)
        pole_name = "CTRL_elbow_pole.%s" % side
        upper_initial = driver_data[("torso", shoulder_name)]["initial_mechanism"]
        pole = upper @ (upper_initial.inverted_safe() @ build_control[pole_name].translation)
        set_pole_world(pole_name, pole)

        hip_name = "def_%s_hip" % source_side
        knee_name = "def_%s_knee" % source_side
        ankle_name = "def_%s_ankle" % source_side
        thigh = desired_mechanism(desired[("legs", hip_name)], "legs", hip_name)
        ankle = desired_mechanism(desired[("legs", ankle_name)], "legs", ankle_name)
        set_control_world("CTRL_foot_ik.%s" % side, ankle)
        pole_name = "CTRL_knee_pole.%s" % side
        thigh_initial = driver_data[("legs", hip_name)]["initial_mechanism"]
        pole = thigh @ (thigh_initial.inverted_safe() @ build_control[pole_name].translation)
        set_pole_world(pole_name, pole)

        # Toe is solved after the foot because it is parented to MCH_foot.
        ball_name = "def_%s_ball" % source_side
        set_control_world(
            "CTRL_toe.%s" % side,
            desired_mechanism(desired[("legs", ball_name)], "legs", ball_name),
        )

    addon._tall_rig_insert_control_keys(rig, frame, selected_only=False)

    # Exact stock-detail residual.  Friendly controls deliberately collapse
    # several game joints and prohibit stretch.  With the delta constraint
    # written as D = M M0^-1 B, solve its hidden, unconstrained driver base as
    # B = M0 M^-1 D and key that correction in the same rig action.
    mechanism_world = {
        key: world_matrix(rig, data["mechanism"]).copy()
        for key, data in driver_data.items()
    }
    for constraint, _old_mute in delta_states:
        constraint.mute = True
    context.view_layer.update()
    for key, data in driver_data.items():
        part, deform_name = key
        desired_base = (
            data["initial_mechanism"]
            @ mechanism_world[key].inverted_safe()
            @ desired[key]
        )
        driver_name = addon.TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
        driver = rig.pose.bones[driver_name]
        driver.rotation_mode = "QUATERNION"
        driver.matrix = rig.matrix_world.inverted_safe() @ desired_base
        quaternion = driver.rotation_quaternion.copy()
        previous_quaternion = previous_driver_quaternions.get(driver_name)
        if previous_quaternion is not None and quaternion.dot(previous_quaternion) < 0.0:
            quaternion.negate()
            driver.rotation_quaternion = quaternion
        previous_driver_quaternions[driver_name] = quaternion.copy()
        driver.keyframe_insert(data_path="location", frame=frame, group=driver_name)
        driver.keyframe_insert(data_path="rotation_quaternion", frame=frame, group=driver_name)
        driver.keyframe_insert(data_path="scale", frame=frame, group=driver_name)
    for constraint, old_mute in delta_states:
        constraint.mute = old_mute
    context.view_layer.update()

retarget_interpolation = (
    source_interpolation["legs"][0]
    if len(source_interpolation["legs"]) == 1
    and source_interpolation["legs"] == source_interpolation["torso"]
    else "LINEAR"
)
for curve in action.fcurves:
    for key in curve.keyframe_points:
        key.interpolation = retarget_interpolation

# Canonical bones have one meaningful degree-of-freedom target each.  The
# other map entries intentionally share a control (sleeves with shoulder,
# forearm with elbow, palm with wrist, pants with thigh) or are utilities that
# cannot all be represented by one master.
canonical = {
    ("legs", "joint_hips"),
    ("legs", "def_left_hip"), ("legs", "def_left_knee"),
    ("legs", "def_left_ankle"), ("legs", "def_left_ball"),
    ("legs", "def_right_hip"), ("legs", "def_right_knee"),
    ("legs", "def_right_ankle"), ("legs", "def_right_ball"),
    ("torso", "root"), ("torso", "def_spineB"),
    ("torso", "def_cageA"), ("torso", "def_neck"), ("torso", "def_head"),
    ("torso", "def_left_shoulder"), ("torso", "def_left_elbow"),
    ("torso", "def_left_wrist"),
    ("torso", "def_right_shoulder"), ("torso", "def_right_elbow"),
    ("torso", "def_right_wrist"),
}
utility = {("legs", "joint_nameTag"), ("legs", "joint_shadow")}

maximum = {
    "canonical": [0.0, 0.0, 0.0],
    "shared": [0.0, 0.0, 0.0],
    "utility": [0.0, 0.0, 0.0],
}
per_bone = {}
canonical_translation_squared = 0.0
canonical_samples = 0
worst = {key: (0.0, None) for key in maximum}
for frame in range(source_start, source_end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    for key, expected in source_frames[frame].items():
        part, deform_name = key
        error = matrix_error(world_matrix(parts[part], deform_name), expected)
        category = "canonical" if key in canonical else "utility" if key in utility else "shared"
        maximum[category] = merge_maximum(maximum[category], error)
        per_bone[key] = merge_maximum(per_bone.get(key, [0.0, 0.0, 0.0]), error)
        if error[0] > worst[category][0]:
            worst[category] = (error[0], (frame, key, error))
        if category == "canonical":
            canonical_translation_squared += error[0] * error[0]
            canonical_samples += 1

# Integer keys are the export contract, but preview interpolation is useful to
# quantify.  Compare retarget output with the still-bound original actions at
# every half frame.  Matrix products and IK are nonlinear, so linear control
# and residual keys are not expected to be mathematically identical here.
subframe_maximum = [0.0, 0.0, 0.0]
subframe_squared_translation = 0.0
subframe_samples = 0
for frame in range(source_start, source_end):
    scene.frame_set(frame, subframe=0.5)
    context.view_layer.update()
    retarget_pose = {
        (part, deform_name): world_matrix(parts[part], deform_name).copy()
        for part, mapping in driver_map.items()
        for deform_name in mapping
    }
    for constraint, _old_mute in output_states:
        constraint.mute = True
    context.view_layer.update()
    for key, actual in retarget_pose.items():
        expected = world_matrix(parts[key[0]], key[1])
        error = matrix_error(actual, expected)
        subframe_maximum = merge_maximum(subframe_maximum, error)
        subframe_squared_translation += error[0] * error[0]
        subframe_samples += 1
    for constraint, old_mute in output_states:
        constraint.mute = old_mute
    context.view_layer.update()
scene.frame_set(source_start)
context.view_layer.update()

# Diagnose whether the source chain asks a no-stretch IK chain to change its
# segment lengths.  Ratios away from 1 predict irreducible endpoint/joint error.
chain_ratios = {}
for kind, part, side, source_side, upper_name, lower_name, end_name, upper_bone, lower_bone, end_bone in (
    ("arm", "torso", "L", "left", "MCH_arm.L", "MCH_forearm.L", "MCH_hand.L", "def_left_shoulder", "def_left_elbow", "def_left_wrist"),
    ("arm", "torso", "R", "right", "MCH_arm.R", "MCH_forearm.R", "MCH_hand.R", "def_right_shoulder", "def_right_elbow", "def_right_wrist"),
    ("leg", "legs", "L", "left", "MCH_thigh.L", "MCH_shin.L", "MCH_foot.L", "def_left_hip", "def_left_knee", "def_left_ankle"),
    ("leg", "legs", "R", "right", "MCH_thigh.R", "MCH_shin.R", "MCH_foot.R", "def_right_hip", "def_right_knee", "def_right_ankle"),
):
    upper_length = float(rig.pose.bones[upper_name].length)
    lower_length = float(rig.pose.bones[lower_name].length)
    upper_values = []
    lower_values = []
    reach_values = []
    for frame in range(source_start, source_end + 1):
        desired = source_frames[frame]
        upper = desired_mechanism(desired[(part, upper_bone)], part, upper_bone).translation
        lower = desired_mechanism(desired[(part, lower_bone)], part, lower_bone).translation
        end = desired_mechanism(desired[(part, end_bone)], part, end_bone).translation
        upper_values.append((lower - upper).length / max(upper_length, 0.000001))
        lower_values.append((end - lower).length / max(lower_length, 0.000001))
        reach_values.append((end - upper).length / max(upper_length + lower_length, 0.000001))
    chain_ratios["%s.%s" % (kind, side)] = {
        "upper": (min(upper_values), max(upper_values)),
        "lower": (min(lower_values), max(lower_values)),
        "reach": (min(reach_values), max(reach_values)),
    }

# Verify the residual stays relative to animator controls.  Perturb three
# friendly controls on a sampled frame and check every game output against the
# expected mechanism delta applied on top of the captured stock pose.
test_frame = (source_start + source_end) // 2
scene.frame_set(test_frame)
context.view_layer.update()
edit_before = {
    key: {
        "mechanism": world_matrix(rig, data["mechanism"]).copy(),
        "output": world_matrix(parts[key[0]], key[1]).copy(),
    }
    for key, data in driver_data.items()
}
chest = rig.pose.bones["CTRL_chest"]
chest.rotation_euler.y += math.radians(7.0)
hand = rig.pose.bones["CTRL_hand_ik.L"]
hand_world = world_matrix(rig, "CTRL_hand_ik.L")
hand_world.translation += Vector((0.08, -0.06, 0.05))
hand.matrix = rig.matrix_world.inverted_safe() @ rigid_matrix(hand_world)
foot = rig.pose.bones["CTRL_foot_ik.R"]
foot_world = world_matrix(rig, "CTRL_foot_ik.R")
foot_world.translation += Vector((0.05, 0.04, 0.03))
foot.matrix = rig.matrix_world.inverted_safe() @ rigid_matrix(foot_world)
context.view_layer.update()

edit_layer_maximum = [0.0, 0.0, 0.0]
edit_visible_motion = 0.0
for key, data in driver_data.items():
    after_mechanism = world_matrix(rig, data["mechanism"])
    expected = (
        after_mechanism
        @ edit_before[key]["mechanism"].inverted_safe()
        @ edit_before[key]["output"]
    )
    actual = world_matrix(parts[key[0]], key[1])
    edit_layer_maximum = merge_maximum(edit_layer_maximum, matrix_error(actual, expected))
    edit_visible_motion = max(
        edit_visible_motion,
        (actual.translation - edit_before[key]["output"].translation).length,
    )

# Commit the animator edit at this frame.  The subsequent production bake is
# therefore validating the stock residual and friendly-control edit together.
addon._tall_rig_insert_control_keys(rig, test_frame, selected_only=False)
context.view_layer.update()

# Exercise the production visual bake across all three armatures.  Capture all
# bones, not only the rig map, because retained source actions can animate head
# or detail joints outside the friendly controls.
live_pose = {}
for frame in range(source_start, source_end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    for part, part_obj in parts.items():
        for pose_bone in part_obj.pose.bones:
            live_pose[(frame, part, pose_bone.name)] = pose_bone.matrix.copy()

bake_state = addon._begin_tall_rig_visual_bake(context, rig)
bake_maximum = [0.0, 0.0, 0.0]
bake_mapped_maximum = [0.0, 0.0, 0.0]
bake_worst = [None, None, None]
for frame in range(source_start, source_end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    for part, part_obj in parts.items():
        for pose_bone in part_obj.pose.bones:
            error = matrix_error(
                pose_bone.matrix,
                live_pose[(frame, part, pose_bone.name)],
            )
            for index in range(3):
                if error[index] > bake_maximum[index]:
                    bake_maximum[index] = error[index]
                    bake_worst[index] = (frame, part, pose_bone.name, error)
            if pose_bone.name in driver_map.get(part, {}):
                bake_mapped_maximum = merge_maximum(bake_mapped_maximum, error)
addon._restore_tall_rig_visual_bake(context, bake_state, remove_baked=True)

# Action-switch hazard audit.  A different control action has no DRV curves;
# Blender retains the last evaluated pose values on those hidden bones.  The
# existing Reset Controls helper touches CTRL bones only, so production import
# must explicitly restore each DRV base when leaving a retarget action.
scene.frame_set(source_end)
context.view_layer.update()
rig.animation_data.action = previous_rig_action
scene.frame_set(build_frame)
for constraint, _old_mute in delta_states:
    constraint.mute = True
context.view_layer.update()
stale_driver_maximum = [0.0, 0.0, 0.0]
for (part, deform_name), data in driver_data.items():
    driver_name = addon.TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
    stale_driver_maximum = merge_maximum(
        stale_driver_maximum,
        matrix_error(world_matrix(rig, driver_name), data["base"]),
    )
addon._reset_tall_rig_controls(context, selected_only=False)
reset_controls_driver_maximum = [0.0, 0.0, 0.0]
for (part, deform_name), data in driver_data.items():
    driver_name = addon.TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
    reset_controls_driver_maximum = merge_maximum(
        reset_controls_driver_maximum,
        matrix_error(world_matrix(rig, driver_name), data["base"]),
    )
for (part, deform_name), data in driver_data.items():
    driver_name = addon.TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
    rig.pose.bones[driver_name].matrix = rig.matrix_world.inverted_safe() @ data["base"]
context.view_layer.update()
explicit_driver_reset_maximum = [0.0, 0.0, 0.0]
for (part, deform_name), data in driver_data.items():
    driver_name = addon.TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
    explicit_driver_reset_maximum = merge_maximum(
        explicit_driver_reset_maximum,
        matrix_error(world_matrix(rig, driver_name), data["base"]),
    )
for constraint, old_mute in delta_states:
    constraint.mute = old_mute
rig.animation_data.action = action
scene.frame_set(source_start)
context.view_layer.update()

print("TT_STOCK_CONTROL_INVERSE")
print("source", asset.name, source_start, source_end, "frames", source_end - source_start + 1)
print("source_channels", {part: len(channels) for part, channels in source_channels.items()})
print("source_interpolation", source_interpolation)
print("retarget_interpolation", retarget_interpolation)
print("control_action", action.name, "fcurves", len(action.fcurves), "keys", sum(len(c.keyframe_points) for c in action.fcurves))
print("requested_control_scale_delta", requested_scale_delta)
print("maximum_by_category", maximum)
print("canonical_rms_translation", math.sqrt(canonical_translation_squared / max(canonical_samples, 1)))
print("half_frame_max", subframe_maximum)
print("half_frame_rms_translation", math.sqrt(subframe_squared_translation / max(subframe_samples, 1)))
print("worst_by_category", worst)
print("chain_length_ratios", chain_ratios)
print("post_edit_relative_layer_max", edit_layer_maximum, "visible_motion", edit_visible_motion)
print("visual_bake_max", bake_maximum)
print("visual_bake_mapped_max", bake_mapped_maximum)
print("visual_bake_worst", bake_worst)
print("action_switch_stale_driver_max", stale_driver_maximum)
print("reset_controls_driver_max", reset_controls_driver_maximum)
print("explicit_driver_reset_max", explicit_driver_reset_maximum)
for key in sorted(per_bone):
    if per_bone[key][0] > 0.001 or per_bone[key][1] > 0.5:
        print("bone_error", key, per_bone[key])
print("head_auxiliary_action", source_actions["head"].name, "channels", len(source_channels["head"]))
assert action.fcurves and canonical_samples
assert edit_visible_motion > 0.01
assert edit_layer_maximum[0] < 0.0001 and edit_layer_maximum[1] < 0.01
assert all(math.isfinite(value) for value in bake_maximum)
print("TT_STOCK_CONTROL_INVERSE_OK")
