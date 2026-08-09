"""Print mapped and unmapped stock-action channels for a Tall Toon clip."""

import importlib.util
import sys
from collections import Counter
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
MODULE_NAME = "toon_anim_stock_support_inspection"

installed = sys.modules.get("toon_anim_blender_addon")
if installed is not None:
    installed.unregister()
    sys.modules.pop("toon_anim_blender_addon", None)

spec = importlib.util.spec_from_file_location(MODULE_NAME, str(ADDON))
module = importlib.util.module_from_spec(spec)
sys.modules[MODULE_NAME] = module
spec.loader.exec_module(module)
module.register()

scene = bpy.context.scene
settings = scene.toon_anim_settings
settings.auto_switch_animation = False
if not scene.toon_anim_assets:
    assert bpy.ops.toon_anim.scan_assets() == {"FINISHED"}

for index, item in enumerate(scene.toon_anim_assets):
    if (
        item.kind == "animation"
        and item.name == "smooch"
        and item.body == "dgl"
        and item.bottom == "shorts"
        and item.part == "legs"
    ):
        scene.toon_anim_asset_index = index
        break
else:
    raise AssertionError("Could not find dgl/shorts/smooch")

assert bpy.ops.toon_anim.import_animation_triplet() == {"FINISHED"}
rig = module._find_tall_toon_control_rig(bpy.context)
parts = module._tall_rig_parts_from_metadata(bpy.context, rig)
driver_map = module._tall_rig_driver_map(parts)

print("TT_TALL_SUPPORT_AUDIT")
for part in module.PARTS:
    armature = parts[part]
    action = armature.animation_data.action
    counts = Counter()
    bone_curves = Counter()
    other_paths = []
    for curve in action.fcurves:
        bone_name, prop_name = module._parse_pose_bone_data_path(curve.data_path)
        if bone_name:
            bone_curves[bone_name] += 1
            counts[prop_name] += 1
        else:
            other_paths.append((curve.data_path, int(curve.array_index)))
    mapped = set(driver_map.get(part, {}))
    animated = set(bone_curves)
    print("part", part, "pose_bones", len(armature.pose.bones), "curves", len(action.fcurves))
    print("properties", sorted(counts.items()))
    print("mapped_animated", sorted(animated & mapped))
    print("unmapped_animated", sorted(animated - mapped))
    print("unanimated_pose_bones", sorted(set(armature.pose.bones.keys()) - animated))
    print("curve_counts", sorted(bone_curves.items()))
    print("other_paths", other_paths)
print("TT_TALL_SUPPORT_AUDIT_OK")
