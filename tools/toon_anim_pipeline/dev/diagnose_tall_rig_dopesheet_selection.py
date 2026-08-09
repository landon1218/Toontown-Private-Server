"""Inspect real Blender 2.92 Action Editor selection for a Tall IK clip.

This uses an actual ``DOPESHEET_EDITOR`` WINDOW-region context override with
Only Selected enabled.  It reports which points Blender's own
``bpy.ops.action.select_all`` selects and the native DEL/X keymap entries.

Nothing is saved and no production keymaps are changed.
"""

import importlib.util
import re
import sys
from collections import Counter
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON_PATH = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
MODULE_NAME = "toon_anim_dopesheet_selection_diagnostic"
POSE_BONE_PATH = re.compile(r'^pose\.bones\["((?:\\.|[^"\\])*)"\]')


def load_addon():
    installed = sys.modules.get("toon_anim_blender_addon")
    if installed is not None:
        installed.unregister()
        sys.modules.pop("toon_anim_blender_addon", None)
    spec = importlib.util.spec_from_file_location(MODULE_NAME, str(ADDON_PATH))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = module
    spec.loader.exec_module(module)
    module.register()
    return module


def find_smooch(scene):
    for index, item in enumerate(scene.toon_anim_assets):
        if (
            item.kind == "animation"
            and item.name == "smooch"
            and item.body == "dgl"
            and item.bottom == "shorts"
            and item.part == "legs"
        ):
            return index
    raise AssertionError("dgl/shorts/smooch was not found")


def bone_name(curve):
    match = POSE_BONE_PATH.match(curve.data_path)
    return match.group(1) if match else ""


def selected_count(curves):
    return sum(
        1
        for curve in curves
        for point in curve.keyframe_points
        if point.select_control_point
    )


def keymap_entries(keyconfig, keymap_name):
    keymap = keyconfig.keymaps.get(keymap_name) if keyconfig else None
    if not keymap:
        return []
    return [
        (
            item.idname,
            item.type,
            item.value,
            bool(item.ctrl),
            bool(item.shift),
            bool(item.alt),
            bool(item.active),
        )
        for item in keymap.keymap_items
        if item.type in {"X", "DEL"}
    ]


addon = load_addon()
context = bpy.context
scene = context.scene
if not scene.toon_anim_assets:
    assert "FINISHED" in bpy.ops.toon_anim.scan_assets()
scene.toon_anim_asset_index = find_smooch(scene)
scene.toon_anim_settings.auto_switch_animation = False
assert "FINISHED" in bpy.ops.toon_anim.import_animation_triplet()

rig = addon._find_tall_toon_control_rig(context)
assert rig and context.view_layer.objects.active is rig and context.mode == "POSE"
action = rig.animation_data.action
assert action and bool(action.get(addon.TALL_TOON_CONTROL_CLIP_TAG))

area = next(area for area in context.screen.areas if area.type == "DOPESHEET_EDITOR")
region = next(region for region in area.regions if region.type == "WINDOW")
space = area.spaces.active
space.ui_mode = "ACTION"
space.dopesheet.show_only_selected = True
override = context.copy()
override.update(area=area, region=region, space_data=space)

# Match the add-on's animator focus state exactly.
addon._select_tall_rig_controls(context, "ALL", False)
for curve in action.fcurves:
    for point in curve.keyframe_points:
        point.select_control_point = False
        point.select_left_handle = False
        point.select_right_handle = False

control_curves = [curve for curve in action.fcurves if bone_name(curve) in addon.TALL_TOON_RIG_CONTROL_NAMES]
driver_curves = [curve for curve in action.fcurves if bone_name(curve).startswith(addon.TALL_TOON_RIG_DRIVER_PREFIX)]
other_curves = [curve for curve in action.fcurves if curve not in control_curves and curve not in driver_curves]
assert control_curves and driver_curves and not other_curves

assert bpy.ops.action.select_all.poll(override)
result = bpy.ops.action.select_all(override, action="SELECT")
assert "FINISHED" in result, result
control_selected = selected_count(control_curves)
driver_selected = selected_count(driver_curves)
assert control_selected == sum(len(curve.keyframe_points) for curve in control_curves)
assert driver_selected == 0

driver_lock_counts = Counter(
    "locked" if curve.group and curve.group.lock else "unlocked"
    for curve in driver_curves
)
wm = context.window_manager
keyconfigs = wm.keyconfigs
keymaps = {
    name: keymap_entries(getattr(keyconfigs, name, None), "Dopesheet")
    for name in ("default", "active", "user", "addon")
}

print("TT_TALL_DOPESHEET_SELECTION")
print("area", area.type, "ui_mode", space.ui_mode, "only_selected", space.dopesheet.show_only_selected)
print("selected_bones", sum(1 for bone in rig.data.bones if bone.select))
print(
    "control_curves",
    len(control_curves),
    "control_points",
    sum(len(curve.keyframe_points) for curve in control_curves),
    "selected",
    control_selected,
)
print(
    "driver_curves",
    len(driver_curves),
    "driver_points",
    sum(len(curve.keyframe_points) for curve in driver_curves),
    "selected",
    driver_selected,
    "group_locks",
    dict(driver_lock_counts),
)
print("action_select_all_poll", bpy.ops.action.select_all.poll(override))
print("action_delete_poll", bpy.ops.action.delete.poll(override))
for keyconfig_name, entries in keymaps.items():
    print("keymap", keyconfig_name, entries)
print("TT_TALL_DOPESHEET_SELECTION_OK")
