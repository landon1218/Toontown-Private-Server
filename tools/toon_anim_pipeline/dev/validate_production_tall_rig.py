"""Headless validation for the production Tall Toon control-rig helpers.

Run from the repository root with Blender 2.92 and an assembled tall Toon file.
The script loads the workspace add-on source into an isolated namespace, builds
the animator rig without saving the blend, moves controls, and verifies visual
baking against the live constrained pose.
"""

import math
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"

namespace = {"__file__": str(ADDON), "__name__": "toon_anim_blender_addon_validation"}
exec(compile(ADDON.read_text(encoding="utf-8"), str(ADDON), "exec"), namespace)


def matrix_error(a, b):
    translation = (a.translation - b.translation).length
    rotation = math.degrees(a.to_quaternion().rotation_difference(b.to_quaternion()).angle)
    if rotation > 180.0:
        rotation = 360.0 - rotation
    scale = (a.to_scale() - b.to_scale()).length
    return translation, abs(rotation), scale


context = bpy.context
scene = context.scene
scene.frame_set(1)
scene.frame_start = 1
scene.frame_end = 3

parts = namespace["_tall_toon_part_armatures"](context, require_head=True)
mapping = namespace["_tall_rig_driver_map"](parts)
for part, armature in parts.items():
    assert set(mapping[part]) == {bone.name for bone in armature.pose.bones}, (
        part,
        sorted(set(bone.name for bone in armature.pose.bones) - set(mapping[part])),
    )
before = {
    (part, bone): namespace["_tall_world_pose_matrix"](parts[part], bone).copy()
    for part, part_mapping in mapping.items()
    for bone in part_mapping
}

rig, built_parts, driven = namespace["_build_tall_toon_control_rig"](context)
assert built_parts["legs"] == parts["legs"]
assert built_parts["torso"] == parts["torso"]
assert driven == sum(len(value) for value in mapping.values())
assert bool(rig.get(namespace["TALL_TOON_RIG_FULL_COVERAGE_PROP"]))

maximum_initial = [0.0, 0.0, 0.0]
for key, matrix in before.items():
    part, bone = key
    error = matrix_error(namespace["_tall_world_pose_matrix"](parts[part], bone), matrix)
    maximum_initial = [max(maximum_initial[index], error[index]) for index in range(3)]

# Create a reachable moved pose through animator-facing controls.
scene.frame_set(2)
hand = rig.pose.bones["CTRL_hand_ik.L"]
hand_matrix = hand.matrix.copy()
hand_matrix.translation += namespace["Vector"]((0.15, -0.20, 0.25))
hand.matrix = hand_matrix

foot = rig.pose.bones["CTRL_foot_ik.R"]
foot_matrix = foot.matrix.copy()
foot_matrix.translation += namespace["Vector"]((0.10, 0.12, 0.18))
foot.matrix = foot_matrix

head = rig.pose.bones["CTRL_head"]
head.rotation_euler.z += math.radians(18.0)
hips = rig.pose.bones["CTRL_hips"]
hips_matrix = hips.matrix.copy()
hips_matrix.translation += namespace["Vector"]((0.04, -0.06, 0.12))
hips.matrix = hips_matrix
chest = rig.pose.bones["CTRL_chest"]
chest.rotation_euler.y += math.radians(-10.0)
rig.pose.bones["CTRL_elbow_pole.L"][namespace["TALL_TOON_ELBOW_BEND_PROP"]] = 0.65
namespace["_tall_rig_insert_control_keys"](rig, 2, selected_only=False)
context.view_layer.update()

maximum_driver = [0.0, 0.0, 0.0]
for part, part_mapping in mapping.items():
    for bone in part_mapping:
        deform = namespace["_tall_world_pose_matrix"](parts[part], bone)
        driver_name = namespace["TALL_TOON_RIG_DRIVER_PREFIX"] + part + "__" + bone
        driver = namespace["_tall_world_pose_matrix"](rig, driver_name)
        error = matrix_error(deform, driver)
        maximum_driver = [max(maximum_driver[index], error[index]) for index in range(3)]

for name in ("MCH_arm.L", "MCH_forearm.L", "MCH_arm.R", "MCH_forearm.R", "MCH_thigh.L", "MCH_shin.L", "MCH_thigh.R", "MCH_shin.R"):
    scale = rig.pose.bones[name].matrix.to_scale()
    assert (scale - namespace["Vector"]((1.0, 1.0, 1.0))).length < 0.00001, (name, tuple(scale))

live_pose = {}
for frame in range(scene.frame_start, scene.frame_end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    for part, armature in parts.items():
        for pose_bone in armature.pose.bones:
            live_pose[(frame, part, pose_bone.name)] = pose_bone.matrix.copy()

state = namespace["_begin_tall_rig_visual_bake"](context, rig)
maximum_bake = [0.0, 0.0, 0.0]
for frame in range(scene.frame_start, scene.frame_end + 1):
    scene.frame_set(frame)
    context.view_layer.update()
    for part, armature in parts.items():
        for pose_bone in armature.pose.bones:
            error = matrix_error(pose_bone.matrix, live_pose[(frame, part, pose_bone.name)])
            maximum_bake = [max(maximum_bake[index], error[index]) for index in range(3)]

namespace["_restore_tall_rig_visual_bake"](context, state, remove_baked=True)

print("TT_TALL_RIG_VALIDATION")
print("initial_max_translation_rotation_scale", maximum_initial)
print("driver_max_translation_rotation_scale", maximum_driver)
print("bake_max_translation_rotation_scale", maximum_bake)

assert maximum_initial[0] < 0.00001 and maximum_initial[1] < 0.001 and maximum_initial[2] < 0.00001
assert maximum_driver[0] < 0.00001 and maximum_driver[1] < 0.001 and maximum_driver[2] < 0.00001
assert maximum_bake[0] < 0.00001 and maximum_bake[1] < 0.001 and maximum_bake[2] < 0.00001
print("TT_TALL_RIG_VALIDATION_OK")
