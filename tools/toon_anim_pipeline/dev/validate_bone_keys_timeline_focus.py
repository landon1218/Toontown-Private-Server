"""Prove loaded bone keys actually show up in the Timeline / Dope Sheet.

Run from the repository root with Blender 2.92::

    blender-2.92.0-windows64/blender.exe --background \
      anim_work/BlendProjects/Tall_Toon_Animation_Rig_Template.blend \
      --python tools/toon_anim_pipeline/dev/validate_bone_keys_timeline_focus.py

Bone-first animation keys live on the legs/torso/head part actions, but
``Load Animation onto Toon`` used to leave the keyless IK rig selected and
active.  Blender's "Only Show Selected" filter then hides every channel:
unselected objects, unselected bones, and (2.91+) any object that is not in
pose mode while the active object is -- so the Timeline looked empty even
though the animation had loaded fine.

This drives a real ``DOPESHEET_EDITOR`` region and uses Blender's own
``action.select_all`` to count the keyframes the editor is willing to show,
first with the focus step disabled (the old, blank result) and then with it
enabled.  Nothing is saved.
"""

import importlib.util
import sys
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON_PATH = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
SOURCE_MODULE_NAME = "toon_anim_blender_addon_timeline_focus_validation"


def _unload_installed_toon_addons():
    """Release the installed legacy or split Toon add-ons before loading source."""
    for name in (
        "toon_ik_animation_addon",
        "toon_cog_animation_addon",
        "toon_prop_animation_addon",
        "toon_anim_blender_addon",
    ):
        module = sys.modules.get(name)
        if module is not None:
            try:
                module.unregister()
            except Exception:
                pass
            sys.modules.pop(name, None)
    core = sys.modules.get("toon_anim_core")
    if core is not None:
        for feature in ("PROPS", "COG", "TOON_IK"):
            try:
                while feature in core._ACTIVE_FEATURES:
                    core.unregister_feature(feature)
            except Exception:
                break
        sys.modules.pop("toon_anim_core", None)
    assert not hasattr(bpy.types.Scene, "toon_anim_settings"), (
        "Toon settings are still registered after unloading the installed add-ons."
    )


def _load_and_register_workspace_addon():
    _unload_installed_toon_addons()
    spec = importlib.util.spec_from_file_location(SOURCE_MODULE_NAME, str(ADDON_PATH))
    assert spec and spec.loader, ADDON_PATH
    module = importlib.util.module_from_spec(spec)
    sys.modules[SOURCE_MODULE_NAME] = module
    spec.loader.exec_module(module)
    module.register()
    return module


def _finished(result, label):
    assert "FINISHED" in result, "%s returned %r" % (label, result)


def _find_asset_index(scene, name="walk"):
    for index, item in enumerate(scene.toon_anim_assets):
        if (
            item.kind == "animation"
            and item.name == name
            and item.body == "dgl"
            and item.bottom == "shorts"
            and item.part == "legs"
        ):
            return index
    raise AssertionError("Could not find the dgl/shorts/%s Toon Assets row." % name)


def _part_curves(addon, parts):
    curves = []
    for part in addon.PARTS:
        animation_data = parts[part].animation_data
        action = animation_data.action if animation_data else None
        if action:
            curves.extend(action.fcurves)
    return curves


def _deselect_points(curves):
    for curve in curves:
        for point in curve.keyframe_points:
            point.select_control_point = False
            point.select_left_handle = False
            point.select_right_handle = False


def _selected_points(curves):
    return sum(
        1 for curve in curves for point in curve.keyframe_points if point.select_control_point
    )


def _total_points(curves):
    return sum(len(curve.keyframe_points) for curve in curves)


def _visible_key_count(context, override, addon, parts):
    """How many part-bone keys the Dope Sheet is willing to touch right now."""
    curves = _part_curves(addon, parts)
    _deselect_points(curves)
    if not bpy.ops.action.select_all.poll(override):
        return 0, _total_points(curves)
    result = bpy.ops.action.select_all(override, action="SELECT")
    assert "FINISHED" in result, result
    return _selected_points(curves), _total_points(curves)


addon = _load_and_register_workspace_addon()
context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings

assert tuple(addon.bl_info["version"]) >= (0, 11, 1), addon.bl_info["version"]
if not scene.toon_anim_assets:
    _finished(bpy.ops.toon_anim.scan_assets(), "Scan Assets")

rig = addon._find_tall_toon_control_rig(context)
assert rig is not None, "The Tall rig template has no Tall Toon control rig."
parts = addon._tall_rig_parts_from_metadata(context, rig)

settings.auto_switch_animation = False
scene.toon_anim_asset_index = _find_asset_index(scene, "walk")

area = next(area for area in context.screen.areas if area.type == "DOPESHEET_EDITOR")
region = next(region for region in area.regions if region.type == "WINDOW")
space = area.spaces.active
space.ui_mode = "DOPESHEET"
space.dopesheet.show_only_selected = True
override = context.copy()
override.update(area=area, region=region, space_data=space)

# ---------------------------------------------------------------------------
# 1. Old behaviour: the keyless helper rig keeps the selection -> empty editor.
# ---------------------------------------------------------------------------
addon._focus_tall_rig_for_animation(context)
assert context.view_layer.objects.active is rig and context.mode == "POSE"

focus = addon._focus_part_armatures_for_bone_keys
addon._focus_part_armatures_for_bone_keys = lambda *args, **kwargs: None
try:
    _finished(bpy.ops.toon_anim.load_animation_as_bones(), "Load Animation onto Toon")
    assert context.view_layer.objects.active is rig, "The unfocused load moved the selection."
    unfocused_visible, total = _visible_key_count(context, override, addon, parts)
finally:
    addon._focus_part_armatures_for_bone_keys = focus

assert total > 0, "The stock walk clip bound no keyframes at all."
assert unfocused_visible == 0, (
    "Expected the old blank Timeline, but %s of %s keys were listed." % (unfocused_visible, total)
)

# ---------------------------------------------------------------------------
# 2. Fixed behaviour: the parts take the selection -> every key is listed.
# ---------------------------------------------------------------------------
addon._focus_tall_rig_for_animation(context)
_finished(bpy.ops.toon_anim.load_animation_as_bones(), "Load Animation onto Toon")
assert context.view_layer.objects.active in parts.values()
assert context.mode == "POSE"
focused_visible, total = _visible_key_count(context, override, addon, parts)
assert total > 0
assert focused_visible == total, (
    "Only %s of %s bone keys reached the Dope Sheet." % (focused_visible, total)
)

# The rig stays available as a helper; it just is not in front any more.
assert not rig.select_get()
assert not addon._tall_rig_ik_assist_active(rig)
_finished(bpy.ops.toon_anim.start_tall_ik_posing(), "Start IK Posing")
assert addon._tall_rig_ik_assist_active(rig)
assert context.view_layer.objects.active is rig and context.mode == "POSE"
_finished(bpy.ops.toon_anim.stop_tall_ik_posing(), "Done Posing")

print(
    "OK validate_bone_keys_timeline_focus (unfocused %s / focused %s of %s keys)"
    % (unfocused_visible, focused_visible, total)
)
