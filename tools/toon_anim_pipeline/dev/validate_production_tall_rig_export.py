"""Exercise the registered Tall Toon Bake + Export operator in Blender 2.92."""

import math
import runpy
import tempfile
from pathlib import Path

import addon_utils
import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"

# The user's preferences enable the installed add-on and YABEE.  Replace only
# the installed Toon pipeline with this workspace source, leaving YABEE active.
addon_utils.disable("toon_anim_blender_addon", default_set=False)
namespace = runpy.run_path(str(ADDON), run_name="toon_anim_workspace_export_validation")
namespace["register"]()

scene = bpy.context.scene
settings = scene.toon_anim_settings
namespace["_TOON_SHAPE_UPDATE_RUNNING"] = True
try:
    settings.species = "r"
    settings.sex = "m"
    settings.head_style = "rsl"
    settings.torso_style = "ls"
    settings.leg_style = "l"
    settings.body = "dgl"
    settings.bottom = "shorts"
    settings.lod = "1000"
finally:
    namespace["_TOON_SHAPE_UPDATE_RUNNING"] = False

output = Path(tempfile.mkdtemp(prefix="tt_tall_rig_export_", dir=str(ROOT / "anim_work")))
settings.export_root = str(output)
settings.export_to_phase_tree = False
settings.export_anim_name = "validation-rig"
settings.convert_export_to_bam = True
settings.clean_export = True
scene.frame_start = 1
scene.frame_end = 3
scene.frame_set(1)

template_rig = namespace["_find_tall_toon_control_rig"](bpy.context)
assert template_rig is not None
assert bpy.ops.toon_anim.build_tall_toon_controls() == {"FINISHED"}
rig = namespace["_find_tall_toon_control_rig"](bpy.context)
assert rig is template_rig, "Preparing an existing v0.9 rig must be idempotent."
assert bool(rig.get(namespace["TALL_TOON_RIG_FULL_COVERAGE_PROP"]))
parts = namespace["_tall_rig_parts_from_metadata"](bpy.context, rig)
mapping = namespace["_tall_rig_driver_map"](parts)
for part, armature in parts.items():
    assert set(mapping[part]) == {bone.name for bone in armature.pose.bones}
    assert armature.hide_select
    support = armature.animation_data.action if armature.animation_data else None
    assert support is not None
    assert len(support.fcurves) == 0, (part, support.name, len(support.fcurves))
scene.frame_set(2)
hand = rig.pose.bones["CTRL_hand_ik.R"]
matrix = hand.matrix.copy()
matrix.translation += namespace["Vector"]((-0.15, 0.10, 0.20))
hand.matrix = matrix
hand.rotation_euler.y += math.radians(12.0)
namespace["_tall_rig_insert_control_keys"](rig, 2, selected_only=False)

old_mode = bpy.context.mode
old_active = bpy.context.view_layer.objects.active
old_selected = {obj.name for obj in bpy.context.selected_objects}
old_hide_select = {part: armature.hide_select for part, armature in parts.items()}
old_action = rig.animation_data.action
result = bpy.ops.toon_anim.export_tall_toon_controls()
print("TT_TALL_RIG_EXPORT_RESULT", result)
print("TT_TALL_RIG_EXPORT_DIR", output)
files = sorted(path.name for path in output.iterdir())
print("TT_TALL_RIG_EXPORT_FILES", files)
assert result == {"FINISHED"}
assert len([name for name in files if name.endswith(".egg")]) == 3
assert len([name for name in files if name.endswith(".bam")]) == 3
assert "custom_toon_anims.json" in files
assert not rig.get("toon_rig_baked_mode")
assert rig.animation_data and rig.animation_data.action is old_action
assert bpy.context.mode == old_mode
assert bpy.context.view_layer.objects.active is old_active
assert {obj.name for obj in bpy.context.selected_objects} == old_selected
assert {part: armature.hide_select for part, armature in parts.items()} == old_hide_select
print("TT_TALL_RIG_EXPORT_OK")
