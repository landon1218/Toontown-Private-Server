"""Validate clean two-bone IK chains for all tall-Toon limbs in Blender 2.92."""

import bpy
from mathutils import Matrix, Vector


def world_head(obj, name):
    return obj.matrix_world @ obj.pose.bones[name].head


def make_bone(edit_bones, name, head, tail, roll=None, parent=None, connected=False):
    bone = edit_bones.new(name)
    bone.head = head
    bone.tail = tail
    if roll is not None:
        bone.align_roll(roll)
    bone.parent = parent
    bone.use_connect = bool(parent and connected)
    bone.use_deform = False
    return bone


specs = (
    ("arm.L", "dog-torso-ls", "def_left_shoulder", "def_left_elbow", "def_left_wrist"),
    ("arm.R", "dog-torso-ls", "def_right_shoulder", "def_right_elbow", "def_right_wrist"),
    ("leg.L", "dog-legs-l", "def_left_hip", "def_left_knee", "def_left_ankle"),
    ("leg.R", "dog-legs-l", "def_right_hip", "def_right_knee", "def_right_ankle"),
)

points = {}
for label, object_name, root_name, joint_name, end_name in specs:
    obj = bpy.data.objects[object_name]
    root = world_head(obj, root_name)
    joint = world_head(obj, joint_name)
    end = world_head(obj, end_name)
    line = end - root
    line_point = root + line * ((joint - root).dot(line) / line.length_squared)
    bend = joint - line_point
    normal = (joint - root).cross(end - joint)
    if bend.length < 1.0e-5:
        bend = Vector((0.0, -1.0, 0.0))
    if normal.length < 1.0e-5:
        normal = (joint - root).cross(bend)
    bend.normalize()
    normal.normalize()
    pole = joint + bend * max((joint - root).length, (end - joint).length) * 1.5
    points[label] = (root, joint, end, pole, normal)

data = bpy.data.armatures.new("Toon_AllIK_Validation")
rig = bpy.data.objects.new("Toon_AllIK_Validation", data)
bpy.context.collection.objects.link(rig)
rig.matrix_world = Matrix.Identity(4)

if bpy.context.object and bpy.context.object.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.select_all(action="DESELECT")
rig.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
master = make_bone(data.edit_bones, "CTRL_master", Vector((0, 0, 0)), Vector((0, 0, 0.5)))

for label, _object_name, _root_name, _joint_name, _end_name in specs:
    root, joint, end, pole, normal = points[label]
    upper = make_bone(data.edit_bones, "MCH_upper." + label, root, joint, normal, master)
    make_bone(data.edit_bones, "MCH_lower." + label, joint, end, normal, upper, True)
    make_bone(data.edit_bones, "CTRL_target." + label, end, end + Vector((0, 0, 0.25)), parent=master)
    make_bone(data.edit_bones, "CTRL_pole." + label, pole, pole + Vector((0, 0, 0.25)), parent=master)

bpy.ops.object.mode_set(mode="POSE")
for label, _object_name, _root_name, _joint_name, _end_name in specs:
    ik = rig.pose.bones["MCH_lower." + label].constraints.new("IK")
    ik.target = rig
    ik.subtarget = "CTRL_target." + label
    ik.pole_target = rig
    ik.pole_subtarget = "CTRL_pole." + label
    ik.chain_count = 2
    ik.use_stretch = False
    ik.pole_angle = 0.0

bpy.context.view_layer.update()
print("\n=== ALL TALL-TOON IK REST ERRORS ===")
for label, _object_name, _root_name, _joint_name, _end_name in specs:
    _root, expected_joint, expected_end, _pole, _normal = points[label]
    solved_joint = rig.matrix_world @ rig.pose.bones["MCH_lower." + label].head
    solved_end = rig.matrix_world @ rig.pose.bones["MCH_lower." + label].tail
    print(
        label,
        "joint=", round((solved_joint - expected_joint).length, 8),
        "end=", round((solved_end - expected_end).length, 8),
        "upper_scale=", tuple(round(v, 6) for v in rig.pose.bones["MCH_upper." + label].scale),
        "lower_scale=", tuple(round(v, 6) for v in rig.pose.bones["MCH_lower." + label].scale),
    )
