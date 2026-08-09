"""Prototype a context-scoped safe Delete hotkey for Tall IK clips.

This is deliberately separate from the production add-on.  It verifies that
Blender 2.92 can intercept Delete/X only in the Dope Sheet while an editable
Tall IK clip is active, recognize the user's ``A`` (select all visible IK
keys) workflow, and route that operation through the linked clear helper so
locked ``DRV_*`` shoulder curves cannot survive.

Run from the repository root::

    blender-2.92.0-windows64/blender.exe --background \
      anim_work/BlendProjects/Tall_Toon_Animation_Rig_Template.blend \
      --python tools/toon_anim_pipeline/dev/prototype_tall_rig_safe_delete_hotkey.py

Nothing is saved and the prototype operator/keymaps are unregistered before
Blender exits.
"""

import importlib.util
import sys
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON_PATH = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
MODULE_NAME = "toon_anim_safe_delete_hotkey_prototype"


def load_workspace_addon():
    installed = sys.modules.get("toon_anim_blender_addon")
    if installed is not None:
        installed.unregister()
        sys.modules.pop("toon_anim_blender_addon", None)
    elif hasattr(bpy.types.Scene, "toon_anim_settings"):
        raise AssertionError("Registered Toon properties have no loaded add-on module.")
    spec = importlib.util.spec_from_file_location(MODULE_NAME, str(ADDON_PATH))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = module
    spec.loader.exec_module(module)
    module.register()
    return module


def finished(result, label):
    assert "FINISHED" in result, "%s returned %r" % (label, result)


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
    raise AssertionError("Could not find dgl/shorts/smooch.")


addon = load_workspace_addon()
context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings
if not scene.toon_anim_assets:
    finished(bpy.ops.toon_anim.scan_assets(), "Scan Assets")
settings.auto_switch_animation = False
scene.toon_anim_asset_index = find_smooch(scene)
finished(bpy.ops.toon_anim.import_animation_triplet(), "Load as Editable IK")

rig = addon._find_tall_toon_control_rig(context)
parts = addon._tall_rig_parts_from_metadata(context, rig)
action = addon._validate_active_tall_control_clip_set(context, rig)
assert action and bool(action.get(addon.TALL_TOON_CONTROL_CLIP_TAG))
addon._focus_tall_rig_for_animation(context, rig, select_all=True)


def animator_curves(active_action):
    result = []
    for curve in active_action.fcurves:
        bone_name, _property_name = addon._parse_pose_bone_data_path(curve.data_path)
        if bone_name in addon.TALL_TOON_RIG_CONTROL_NAMES:
            result.append(curve)
    return result


def output_pose(frame):
    scene.frame_set(int(frame))
    context.view_layer.update()
    return {
        (part, bone): addon._tall_world_pose_matrix(parts[part], bone).copy()
        for part, mapping in addon._tall_rig_driver_map(parts).items()
        for bone in mapping
    }


def maximum_error(actual, expected):
    maximum = [0.0, 0.0, 0.0]
    for key, expected_matrix in expected.items():
        error = addon._tall_matrix_error(actual[key], expected_matrix)
        maximum = [max(maximum[index], error[index]) for index in range(3)]
    return maximum


class TT_OT_safe_full_clip_delete_prototype(bpy.types.Operator):
    bl_idname = "toon_anim.safe_full_clip_delete_prototype"
    bl_label = "Safe Tall IK Delete Prototype"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, poll_context):
        if not poll_context.area or poll_context.area.type != "DOPESHEET_EDITOR":
            return False
        poll_rig = addon._find_tall_toon_control_rig(poll_context)
        if not poll_rig or poll_context.active_object is not poll_rig:
            return False
        poll_action = poll_rig.animation_data.action if poll_rig.animation_data else None
        return bool(
            poll_action
            and poll_action.get(addon.TALL_TOON_CONTROL_CLIP_TAG)
            and not addon._tall_rig_stock_preview_active(poll_rig)
            and not poll_rig.get("toon_rig_baked_mode")
        )

    def execute(self, execute_context):
        execute_rig = addon._find_tall_toon_control_rig(execute_context)
        execute_action = addon._validate_active_tall_control_clip_set(
            execute_context,
            execute_rig,
        )
        curves = animator_curves(execute_action)
        points = [point for curve in curves for point in curve.keyframe_points]
        selected = [point for point in points if point.select_control_point]
        if not points or len(selected) != len(points):
            self.report(
                {"WARNING"},
                "Only a complete A-selected Tall IK clip is handled by this prototype.",
            )
            return {"CANCELLED"}
        addon._clear_active_tall_control_clip_to_current_pose(
            execute_context,
            rig=execute_rig,
            frame=int(execute_context.scene.frame_current),
        )
        return {"FINISHED"}


bpy.utils.register_class(TT_OT_safe_full_clip_delete_prototype)
prototype_keymaps = []
try:
    dopesheet_area = next(area for area in context.screen.areas if area.type == "DOPESHEET_EDITOR")
    dopesheet_region = next(region for region in dopesheet_area.regions if region.type == "WINDOW")
    override = context.copy()
    override["area"] = dopesheet_area
    override["region"] = dopesheet_region
    override["space_data"] = dopesheet_area.spaces.active

    # Start from no selection, then use Blender's actual Dope Sheet selection
    # operator.  Locked DRV groups must remain outside the user's A-selection.
    for curve in action.fcurves:
        for point in curve.keyframe_points:
            point.select_control_point = False
            point.select_left_handle = False
            point.select_right_handle = False
    finished(bpy.ops.action.select_all(override, action="SELECT"), "Dope Sheet A")

    controls = animator_curves(action)
    control_points = [point for curve in controls for point in curve.keyframe_points]
    driver_curves = []
    for curve in action.fcurves:
        bone_name, _property_name = addon._parse_pose_bone_data_path(curve.data_path)
        if bone_name and bone_name.startswith(addon.TALL_TOON_RIG_DRIVER_PREFIX):
            driver_curves.append(curve)
    driver_points = [point for curve in driver_curves for point in curve.keyframe_points]
    selected_control_points = sum(point.select_control_point for point in control_points)
    selected_driver_points = sum(point.select_control_point for point in driver_points)
    assert control_points and selected_control_points == len(control_points)
    assert driver_points and selected_driver_points == 0

    keyconfig = context.window_manager.keyconfigs.addon
    keymap = keyconfig.keymaps.new(
        name="Dopesheet",
        space_type="DOPESHEET_EDITOR",
        region_type="WINDOW",
    )
    for key_type in ("DEL", "X"):
        item = keymap.keymap_items.new(
            TT_OT_safe_full_clip_delete_prototype.bl_idname,
            key_type,
            "PRESS",
        )
        prototype_keymaps.append((keymap, item))
    assert all(
        item.idname == TT_OT_safe_full_clip_delete_prototype.bl_idname
        for _keymap, item in prototype_keymaps
    )

    start = int(action["toon_tall_control_frame_start"])
    end = int(action["toon_tall_control_frame_end"])
    clear_frame = start + ((end - start) // 2)
    scene.frame_set(clear_frame)
    context.view_layer.update()
    expected = output_pose(clear_frame)
    finished(
        bpy.ops.toon_anim.safe_full_clip_delete_prototype(override),
        "Safe A + Delete",
    )
    assert int(action["toon_tall_control_frame_start"]) == clear_frame
    assert int(action["toon_tall_control_frame_end"]) == clear_frame
    for probe in (start, clear_frame, end, end + 25):
        error = maximum_error(output_pose(probe), expected)
        assert error[0] < 0.0001 and error[1] < 0.001 and error[2] < 0.0001, (
            probe,
            error,
        )

    print("TT_TALL_SAFE_DELETE_HOTKEY_PROTOTYPE")
    print("selected_control_points", selected_control_points)
    print("selected_locked_driver_points", selected_driver_points)
    print("registered_keys", [item.type for _keymap, item in prototype_keymaps])
    print("cleared_at", clear_frame, "held_output_error", maximum_error(output_pose(end), expected))
    print("TT_TALL_SAFE_DELETE_HOTKEY_PROTOTYPE_OK")
finally:
    for keymap, item in prototype_keymaps:
        try:
            keymap.keymap_items.remove(item)
        except Exception:
            pass
    bpy.utils.unregister_class(TT_OT_safe_full_clip_delete_prototype)
