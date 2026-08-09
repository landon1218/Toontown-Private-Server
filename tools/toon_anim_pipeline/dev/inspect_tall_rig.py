"""Headless inspection helper for the tall Toon Blender scene.

Run with Blender 2.92, for example::

    blender --background WIPHammerAnimationLv1-3.blend --python inspect_tall_rig.py

This file is intentionally independent from the production add-on.
"""

import bpy


def _v(vector):
    return tuple(round(float(component), 5) for component in vector)


print("\n=== OBJECTS ===")
for obj in bpy.data.objects:
    action = None
    if obj.animation_data and obj.animation_data.action:
        action = obj.animation_data.action.name
    print(
        obj.name,
        obj.type,
        "parent=", obj.parent.name if obj.parent else None,
        "parent_type=", obj.parent_type,
        "parent_bone=", obj.parent_bone,
        "loc=", _v(obj.location),
        "scale=", _v(obj.scale),
        "action=", action,
    )

print("\n=== ARMATURES ===")
for obj in bpy.data.objects:
    if obj.type != "ARMATURE":
        continue
    print("\nARMATURE", obj.name, "matrix_world_translation=", _v(obj.matrix_world.translation))
    print("  parent_inverse_translation=", _v(obj.matrix_parent_inverse.translation))
    print("  matrix_local_translation=", _v(obj.matrix_local.translation))
    for bone in obj.data.bones:
        print(
            bone.name,
            "parent=", bone.parent.name if bone.parent else None,
            "connected=", bone.use_connect,
            "head=", _v(bone.head_local),
            "tail=", _v(bone.tail_local),
            "len=", round(float(bone.length), 5),
            "inherit_scale=", bone.inherit_scale,
        )

    print("  POSE AT FRAME", bpy.context.scene.frame_current)
    for pose_bone in obj.pose.bones:
        if pose_bone.name.startswith(("def_left_shoulder", "def_left_elbow", "def_left_forearm",
                                      "def_right_shoulder", "def_right_elbow", "def_right_forearm",
                                      "def_left_hip", "def_left_knee", "def_left_ankle",
                                      "def_right_hip", "def_right_knee", "def_right_ankle",
                                      "def_spine", "def_cage", "def_neck", "def_head", "root")):
            print(
                "   ", pose_bone.name,
                "matrix_translation=", _v(pose_bone.matrix.translation),
                "basis_translation=", _v(pose_bone.matrix_basis.translation),
                "basis_quaternion=", _v(pose_bone.matrix_basis.to_quaternion()),
            )

print("\n=== MESH ARMATURE MODIFIERS ===")
for obj in bpy.data.objects:
    if obj.type != "MESH":
        continue
    armatures = [
        modifier.object.name if modifier.object else None
        for modifier in obj.modifiers
        if modifier.type == "ARMATURE"
    ]
    if armatures:
        print(obj.name, armatures)
