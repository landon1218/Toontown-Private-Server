"""Validate the Tall Toon Bake + Export operator's non-mutating preflight guards.

Run from the repository root with Blender 2.92::

    blender-2.92.0-windows64/blender.exe --background \
      anim_work/BlendProjects/Tall_Toon_Animation_Rig_Template.blend \
      --python tools/toon_anim_pipeline/dev/validate_tall_rig_export_guards.py

The test never reaches YABEE or writes an export.  It proves that a mismatched
linked four-action set and an already-baked rig both cancel before visual bake.
"""

import importlib.util
import sys
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON_PATH = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
SOURCE_MODULE_NAME = "toon_anim_blender_addon_export_guard_validation"


def _load_and_register_workspace_addon():
    installed = sys.modules.get("toon_anim_blender_addon")
    if installed is not None:
        installed.unregister()
        sys.modules.pop("toon_anim_blender_addon", None)
    elif hasattr(bpy.types.Scene, "toon_anim_settings"):
        raise AssertionError(
            "Scene Toon properties are registered, but their add-on module could not be found."
        )

    spec = importlib.util.spec_from_file_location(SOURCE_MODULE_NAME, str(ADDON_PATH))
    assert spec and spec.loader, ADDON_PATH
    module = importlib.util.module_from_spec(spec)
    sys.modules[SOURCE_MODULE_NAME] = module
    spec.loader.exec_module(module)
    module.register()
    return module


def _operator_cancelled(call, label):
    try:
        result = call()
    except RuntimeError as error:
        assert str(error).strip(), "%s raised an empty RuntimeError" % label
        return
    assert "CANCELLED" in result, "%s returned %r" % (label, result)


def _constraint_state(addon, parts):
    return {
        (armature.name, pose_bone.name, constraint.name): bool(constraint.mute)
        for _part, armature, pose_bone, constraint in addon._tall_rig_output_constraints(parts)
    }


def _editing_state(context, rig, parts):
    return {
        "mode": context.mode,
        "active": context.view_layer.objects.active,
        "selected": {obj.name for obj in context.selected_objects},
        "rig_hide_select": bool(rig.hide_select),
        "part_hide_select": {
            part: bool(armature.hide_select) for part, armature in parts.items()
        },
    }


addon = _load_and_register_workspace_addon()
context = bpy.context
scene = context.scene
settings = scene.toon_anim_settings
rig = addon._find_tall_toon_control_rig(context)
assert rig is not None, "The Tall rig template has no Tall Toon control rig."
parts = addon._tall_rig_parts_from_metadata(context, rig)
assert set(parts) == set(addon.PARTS)

snapshots = {"rig": addon._tall_animation_data_snapshot(rig)}
snapshots.update({part: addon._tall_animation_data_snapshot(parts[part]) for part in addon.PARTS})
old_status = settings.last_status
old_export_root = settings.export_root
had_baked_property = "toon_rig_baked_mode" in rig
old_baked_value = rig.get("toon_rig_baked_mode")
created_actions = []

try:
    # Leave no usable destination even if a regression lets the operator get
    # beyond these guards.  The exact status assertions below prevent a later
    # Export Folder error from masquerading as a successful guard test.
    settings.export_root = ""
    rig["toon_rig_baked_mode"] = False

    control = bpy.data.actions.new("TT_Export_Guard_Control")
    supports = {
        part: bpy.data.actions.new("TT_Export_Guard_%s" % part)
        for part in addon.PARTS
    }
    wrong_head = bpy.data.actions.new("TT_Export_Guard_Wrong_Head")
    created_actions.extend([control, wrong_head] + list(supports.values()))
    addon._tag_tall_control_clip(control, supports, "export-guard", 0, 1)
    addon._tall_configure_active_action(rig, control)
    for part in addon.PARTS:
        addon._tall_configure_active_action(parts[part], supports[part], reset_pose=True)

    constraints_before = _constraint_state(addon, parts)
    editing_before = _editing_state(context, rig, parts)
    actions_before = set(bpy.data.actions)
    parts["head"].animation_data.action = wrong_head
    _operator_cancelled(
        lambda: bpy.ops.toon_anim.export_tall_toon_controls(),
        "Mismatched linked-set export",
    )
    assert "do not match" in settings.last_status
    assert "Activate Tall Control Clip" in settings.last_status
    assert rig.animation_data.action is control
    assert parts["head"].animation_data.action is wrong_head
    assert set(bpy.data.actions) == actions_before
    assert _constraint_state(addon, parts) == constraints_before
    assert _editing_state(context, rig, parts) == editing_before

    parts["head"].animation_data.action = supports["head"]
    rig["toon_rig_baked_mode"] = True
    actions_before = set(bpy.data.actions)
    _operator_cancelled(
        lambda: bpy.ops.toon_anim.export_tall_toon_controls(),
        "Already-baked export",
    )
    assert "already baked" in settings.last_status
    assert "Resume Controls" in settings.last_status
    assert set(bpy.data.actions) == actions_before
    assert _constraint_state(addon, parts) == constraints_before
    assert _editing_state(context, rig, parts) == editing_before

    print("TT_TALL_EXPORT_GUARDS")
    print("mismatch_status", "The active linked action set was rejected before bake.")
    print("baked_status", settings.last_status)
    print("TT_TALL_EXPORT_GUARDS_OK")
finally:
    addon._tall_restore_animation_data(rig, snapshots["rig"])
    for part in addon.PARTS:
        addon._tall_restore_animation_data(parts[part], snapshots[part], reset_pose=True)
    if had_baked_property:
        rig["toon_rig_baked_mode"] = old_baked_value
    else:
        try:
            del rig["toon_rig_baked_mode"]
        except Exception:
            pass
    settings.last_status = old_status
    settings.export_root = old_export_root
    for action in created_actions:
        if action and action.name in bpy.data.actions:
            action.use_fake_user = False
            try:
                bpy.data.actions.remove(action, do_unlink=True)
            except TypeError:
                if action.users == 0:
                    bpy.data.actions.remove(action)
