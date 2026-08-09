"""Prototype a non-destructive control rig on the tall Toon scene.

This is a development harness, not production add-on code.  It builds a left-arm
IK chain in a separate armature, proves the rest-offset transfer used to drive
the malformed Panda/EGG deform bones, moves the hand control, and reports
matrix/length errors.  Nothing is saved unless ``SAVE_PATH`` is set below.

Run with Blender 2.92::

    blender --background WIPHammerAnimationLv1-3.blend \
        --python prototype_tall_toon_control_rig.py
"""

import math

import bpy
from mathutils import Matrix, Vector


RIG_NAME = "Toon_Tall_ControlRig_PROTOTYPE"
TORSO_NAME = "dog-torso-ls"
SAVE_PATH = ""


def world_pose_matrix(armature_object, bone_name):
    """Return an evaluated pose-bone matrix in world space."""
    return armature_object.matrix_world @ armature_object.pose.bones[bone_name].matrix


def world_pose_head(armature_object, bone_name):
    pose_bone = armature_object.pose.bones[bone_name]
    return armature_object.matrix_world @ pose_bone.head


def matrix_error(a, b):
    """Return translation, angular (degrees), and scale-vector errors."""
    translation = (a.translation - b.translation).length
    qa = a.to_quaternion().normalized()
    qb = b.to_quaternion().normalized()
    angle = math.degrees(qa.rotation_difference(qb).angle)
    if angle > 180.0:
        angle = 360.0 - angle
    scale = (a.to_scale() - b.to_scale()).length
    return translation, abs(angle), scale


def activate_object(obj, mode="OBJECT"):
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    if mode != "OBJECT":
        bpy.ops.object.mode_set(mode=mode)


def add_edit_bone(edit_bones, name, head, tail, roll_vector=None, parent=None, connected=False):
    bone = edit_bones.new(name)
    bone.head = head
    bone.tail = tail
    if (bone.tail - bone.head).length < 1.0e-5:
        bone.tail = bone.head + Vector((0.0, 0.1, 0.0))
    if roll_vector is not None and roll_vector.length > 1.0e-6:
        bone.align_roll(roll_vector.normalized())
    bone.parent = parent
    bone.use_connect = bool(parent and connected)
    return bone


def add_edit_bone_from_world_matrix(edit_bones, name, matrix, length=0.25):
    """Create an unparented bone whose edit matrix matches a world pose matrix."""
    head = matrix.translation
    y_axis = matrix.to_3x3().col[1].normalized()
    z_axis = matrix.to_3x3().col[2].normalized()
    return add_edit_bone(edit_bones, name, head, head + y_axis * length, z_axis)


def create_left_arm_prototype(torso):
    # Capture the exact evaluated pose before adding any constraints.
    driven_names = (
        "def_left_shoulder",
        "def_left_elbow",
        "def_left_forearm",
        "def_left_neg_wrist",
        "def_left_wrist",
        "def_left_palm",
        "def_left_sleeve_long",
        "def_left_sleeve_short",
    )
    initial_world = {name: world_pose_matrix(torso, name).copy() for name in driven_names}

    shoulder = world_pose_head(torso, "def_left_shoulder")
    elbow = world_pose_head(torso, "def_left_elbow")
    wrist = world_pose_head(torso, "def_left_wrist")
    upper_direction = elbow - shoulder
    lower_direction = wrist - elbow
    plane_normal = upper_direction.cross(lower_direction)
    if plane_normal.length < 1.0e-5:
        plane_normal = Vector((0.0, -1.0, 0.0))
    else:
        plane_normal.normalize()

    # The pole is placed on the current bend side: project the elbow away from
    # the straight shoulder-to-wrist line, then extend that direction.
    root_to_target = wrist - shoulder
    line_point = shoulder + root_to_target * (
        (elbow - shoulder).dot(root_to_target) / max(root_to_target.length_squared, 1.0e-8)
    )
    bend_direction = elbow - line_point
    if bend_direction.length < 1.0e-5:
        bend_direction = plane_normal.cross(root_to_target)
    bend_direction.normalize()
    pole = elbow + bend_direction * max(upper_direction.length, lower_direction.length) * 1.5

    data = bpy.data.armatures.new(RIG_NAME)
    rig = bpy.data.objects.new(RIG_NAME, data)
    bpy.context.collection.objects.link(rig)
    rig.matrix_world = Matrix.Identity(4)
    rig.show_in_front = True
    rig.data.display_type = "BBONE"
    rig["toon_control_rig"] = True
    rig["prototype"] = True

    activate_object(rig, "EDIT")
    edit_bones = data.edit_bones
    master = add_edit_bone(
        edit_bones,
        "CTRL_master",
        Vector((0.0, 0.0, 0.0)),
        Vector((0.0, 0.0, 0.5)),
    )
    mch_upper = add_edit_bone(
        edit_bones,
        "MCH_arm.L",
        shoulder,
        elbow,
        plane_normal,
        master,
        False,
    )
    add_edit_bone(
        edit_bones,
        "MCH_forearm.L",
        elbow,
        wrist,
        plane_normal,
        mch_upper,
        True,
    )
    add_edit_bone(
        edit_bones,
        "CTRL_hand_ik.L",
        wrist,
        wrist + Vector((0.0, 0.0, 0.35)),
        parent=master,
    )
    add_edit_bone(
        edit_bones,
        "CTRL_elbow_pole.L",
        pole,
        pole + Vector((0.0, 0.0, 0.25)),
        parent=master,
    )

    driver_map = {
        "def_left_shoulder": "MCH_arm.L",
        "def_left_elbow": "MCH_forearm.L",
        "def_left_forearm": "MCH_forearm.L",
        "def_left_neg_wrist": "CTRL_hand_ik.L",
        "def_left_wrist": "CTRL_hand_ik.L",
        "def_left_palm": "CTRL_hand_ik.L",
        "def_left_sleeve_long": "MCH_arm.L",
        "def_left_sleeve_short": "MCH_arm.L",
    }
    for deform_name in driven_names:
        original_length = torso.pose.bones[deform_name].length
        add_edit_bone_from_world_matrix(
            edit_bones,
            "DRV_" + deform_name,
            initial_world[deform_name],
            max(float(original_length), 0.05),
        )

    activate_object(rig, "POSE")
    ik = rig.pose.bones["MCH_forearm.L"].constraints.new("IK")
    ik.name = "TOON_RIG_IK_ARM_L"
    ik.target = rig
    ik.subtarget = "CTRL_hand_ik.L"
    ik.pole_target = rig
    ik.pole_subtarget = "CTRL_elbow_pole.L"
    ik.chain_count = 2
    ik.use_stretch = False
    ik.pole_angle = 0.0

    # Restore the complete captured affine matrices on the unparented drivers.
    # Creating an EditBone preserves position/orientation but cannot encode
    # arbitrary pose scale; assigning PoseBone.matrix preserves that too.
    for deform_name in driven_names:
        rig.pose.bones["DRV_" + deform_name].matrix = (
            rig.matrix_world.inverted() @ initial_world[deform_name]
        )

    # Force evaluation before capturing the Child Of inverse matrices.  The
    # inverse is target_world^-1, so each driver evaluates as:
    # target_world * target_rest_world^-1 * deform_initial_world.
    bpy.context.view_layer.update()
    for deform_name, mechanism_name in driver_map.items():
        driver = rig.pose.bones["DRV_" + deform_name]
        constraint = driver.constraints.new("CHILD_OF")
        constraint.name = "TOON_RIG_DELTA_" + deform_name
        constraint.target = rig
        constraint.subtarget = mechanism_name
        constraint.target_space = "WORLD"
        constraint.owner_space = "WORLD"
        bpy.context.view_layer.update()
        target_world = world_pose_matrix(rig, mechanism_name)
        constraint.inverse_matrix = target_world.inverted()

    activate_object(torso, "POSE")
    for deform_name in driven_names:
        pose_bone = torso.pose.bones[deform_name]
        constraint = pose_bone.constraints.new("COPY_TRANSFORMS")
        constraint.name = "TOON_RIG_COPY_" + deform_name
        constraint.target = rig
        constraint.subtarget = "DRV_" + deform_name
        constraint.target_space = "WORLD"
        constraint.owner_space = "WORLD"
        constraint.mix_mode = "REPLACE"

    bpy.context.view_layer.update()
    return rig, initial_world, (shoulder, elbow, wrist)


torso_object = bpy.data.objects.get(TORSO_NAME)
if torso_object is None or torso_object.type != "ARMATURE":
    raise RuntimeError("Expected tall Toon torso armature {!r}".format(TORSO_NAME))

existing = bpy.data.objects.get(RIG_NAME)
if existing:
    bpy.data.objects.remove(existing, do_unlink=True)

rig_object, initial_matrices, initial_points = create_left_arm_prototype(torso_object)

print("\n=== PROTOTYPE INITIAL-POSE ERRORS ===")
initial_shoulder, initial_elbow, initial_wrist = initial_points
mechanism_elbow = world_pose_head(rig_object, "MCH_forearm.L")
mechanism_wrist = rig_object.matrix_world @ rig_object.pose.bones["MCH_forearm.L"].tail
print("mechanism elbow error=", round((mechanism_elbow - initial_elbow).length, 7))
print("mechanism wrist error=", round((mechanism_wrist - initial_wrist).length, 7))
for bone_name, initial_matrix in initial_matrices.items():
    error = matrix_error(world_pose_matrix(torso_object, bone_name), initial_matrix)
    print(
        bone_name,
        "translation=", round(error[0], 7),
        "rotation_deg=", round(error[1], 5),
        "scale=", round(error[2], 7),
    )

initial_upper_length = (initial_elbow - initial_shoulder).length
initial_lower_length = (initial_wrist - initial_elbow).length

# Pull the hand target toward the shoulder to exercise a comfortably reachable
# IK solve.  Assigning ``pose_bone.matrix`` avoids local-axis ambiguity.
activate_object(rig_object, "POSE")
hand_control = rig_object.pose.bones["CTRL_hand_ik.L"]
hand_matrix = hand_control.matrix.copy()
hand_matrix.translation = initial_wrist + (initial_shoulder - initial_wrist).normalized() * 0.35
hand_control.matrix = hand_matrix
bpy.context.view_layer.update()

solved_shoulder = world_pose_head(rig_object, "MCH_arm.L")
solved_elbow = world_pose_head(rig_object, "MCH_forearm.L")
solved_wrist = rig_object.matrix_world @ rig_object.pose.bones["MCH_forearm.L"].tail
target_wrist = world_pose_head(rig_object, "CTRL_hand_ik.L")

print("\n=== PROTOTYPE MOVED-POSE CHECKS ===")
print("hand target error=", round((solved_wrist - target_wrist).length, 7))
print("root-target distance=", round((target_wrist - solved_shoulder).length, 6))
print(
    "upper/lower lengths=",
    round((solved_elbow - solved_shoulder).length, 6),
    round((solved_wrist - solved_elbow).length, 6),
    "initial=",
    round(initial_upper_length, 6),
    round(initial_lower_length, 6),
)
for bone_name in initial_matrices:
    driver_world = world_pose_matrix(rig_object, "DRV_" + bone_name)
    deform_world = world_pose_matrix(torso_object, bone_name)
    error = matrix_error(deform_world, driver_world)
    print(
        bone_name,
        "driver copy error=",
        round(error[0], 7), round(error[1], 5), round(error[2], 7),
    )

if SAVE_PATH:
    bpy.ops.wm.save_as_mainfile(filepath=SAVE_PATH)
