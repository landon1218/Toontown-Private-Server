"""Blender 2.92 registration and selection regression for the split add-ons."""

import importlib.util
import itertools
import sys
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON_DIR = ROOT / "tools" / "toon_anim_pipeline"


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


core = _load_module("toon_anim_core", ADDON_DIR / "toon_anim_blender_addon.py")
toon = _load_module("toon_ik_animation_addon", ADDON_DIR / "toon_ik_animation_addon.py")
cog = _load_module("toon_cog_animation_addon", ADDON_DIR / "toon_cog_animation_addon.py")
props = _load_module("toon_prop_animation_addon", ADDON_DIR / "toon_prop_animation_addon.py")

MODULES = {
    core.FEATURE_TOON_IK: toon,
    core.FEATURE_COG: cog,
    core.FEATURE_PROPS: props,
}

FEATURE_SENTINELS = {
    core.FEATURE_TOON_IK: (
        core.TOONANIM_OT_build_tall_toon_controls,
        toon.TOONIK_PT_root,
    ),
    core.FEATURE_COG: (
        core.TOONANIM_OT_import_cog_model,
        cog.TOONCOG_PT_root,
    ),
    core.FEATURE_PROPS: (
        core.TOONANIM_OT_import_hand_prop,
        props.TOONPROPS_PT_root,
    ),
}


def _is_registered(cls):
    return bool(getattr(cls, "is_registered", False))


def _assert_features(expected):
    expected = set(expected)
    assert core._ACTIVE_FEATURES == expected, (core._ACTIVE_FEATURES, expected)
    assert bool(expected) == hasattr(bpy.types.Scene, "toon_anim_settings")
    assert bool(expected) == core._COMMON_REGISTERED

    for feature, sentinels in FEATURE_SENTINELS.items():
        for cls in sentinels:
            assert _is_registered(cls) == (feature in expected), (feature, cls.__name__, expected)

    if expected:
        assert _is_registered(core.TOONANIM_OT_scan)
        assert core._CLASS_FEATURE_USERS[core.TOONANIM_OT_scan] == expected
        for feature in expected:
            assert core._FEATURE_REFCOUNTS[feature] == 1
    else:
        assert not _is_registered(core.TOONANIM_OT_scan)
        assert not core._CLASS_FEATURE_USERS
        assert not core._FEATURE_REFCOUNTS


def _register_order(order):
    for feature in order:
        MODULES[feature].register()


def _unregister_order(order):
    for feature in order:
        MODULES[feature].unregister()


features = tuple(MODULES)

# Every singleton must work without registering unrelated operators or panels.
for feature in features:
    MODULES[feature].register()
    _assert_features({feature})
    MODULES[feature].unregister()
    _assert_features(set())

# Exercise all enable orders against all disable orders.  This catches shared
# class teardown bugs that only appear when a different frontend exits first.
for enable_order in itertools.permutations(features):
    for disable_order in itertools.permutations(features):
        _register_order(enable_order)
        _assert_features(features)
        _unregister_order(disable_order)
        _assert_features(set())

# The legacy combined frontend and a split frontend may overlap briefly while
# migrating user preferences.  Its extra lease must keep Props alive until the
# legacy frontend also releases it.
props.register()
core.register()
assert core._FEATURE_REFCOUNTS[core.FEATURE_PROPS] == 2
props.unregister()
assert _is_registered(core.TOONANIM_OT_import_hand_prop)
core.unregister()
_assert_features(set())

# Exact regression for the user's Star Wand traceback: selection must not use
# an Object-mode-only operator while the Toon remains in Pose mode.
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)

armature_data = bpy.data.armatures.new("SplitAddonSelectionRig")
armature = bpy.data.objects.new("SplitAddonSelectionRig", armature_data)
bpy.context.collection.objects.link(armature)
armature.select_set(True)
bpy.context.view_layer.objects.active = armature
bpy.ops.object.mode_set(mode="EDIT")
bone = armature_data.edit_bones.new("def_joint_right_hold")
bone.head = (0.0, 0.0, 0.0)
bone.tail = (0.0, 0.0, 1.0)
bpy.ops.object.mode_set(mode="POSE")
assert not bpy.ops.object.select_all.poll()

control = bpy.data.objects.new("Toon_HandProp_Control", None)
bpy.context.collection.objects.link(control)
selected = core._select_objects(bpy.context, [control], active=control)
assert selected is control
assert bpy.context.view_layer.objects.active is control
assert [obj for obj in bpy.context.view_layer.objects if obj.select_get()] == [control]

print("TT_SPLIT_ADDONS_VALIDATION_OK")
