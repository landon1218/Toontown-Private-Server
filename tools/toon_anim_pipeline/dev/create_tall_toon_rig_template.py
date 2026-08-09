"""Create the ready-to-animate tall Toon control-rig template blend."""

import runpy
from pathlib import Path

import addon_utils
import bpy


ROOT = Path(__file__).resolve().parents[3]
ADDON = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
OUTPUT = ROOT / "anim_work" / "BlendProjects" / "Tall_Toon_Animation_Rig_Template.blend"

addon_utils.disable("toon_anim_blender_addon", default_set=False)
namespace = runpy.run_path(str(ADDON), run_name="toon_anim_workspace_template")
namespace["register"]()

scene = bpy.context.scene
scene.frame_start = 1
scene.frame_end = 120
scene.frame_set(1)
scene.render.fps = 24
scene.render.fps_base = 1.0

result = bpy.ops.toon_anim.import_default_toon()
if result != {"FINISHED"}:
    raise RuntimeError("Default tall Toon import failed: %s" % result)

rig = namespace["_find_tall_toon_control_rig"](bpy.context)
if not rig:
    raise RuntimeError("Default tall Toon import did not prepare the Tall IK rig automatically.")

settings = scene.toon_anim_settings
settings.export_anim_name = "my-tall-toon-animation"

readme = bpy.data.texts.get("TALL_TOON_RIG_README") or bpy.data.texts.new("TALL_TOON_RIG_README")
readme.clear()
readme.write(
    "Tall Toon Animation Rig Template - v0.9\n"
    "=======================================\n\n"
    "Open the 3D View sidebar (N), then Toon Anim > Animating Models > Tall Toon Controls.\n"
    "Importing/replacing a tall Toon prepares and attaches the IK rig automatically.\n"
    "Choose a stock animation and click Load as Editable IK; no separate Convert step is needed.\n"
    "Animate and key only the colored Tall IK controls, never the original Toon part armatures.\n"
    "Move hand/foot controls with G and rotate them with R.\n"
    "Move elbow/knee pole controls to choose bend direction.\n"
    "Use the Left/Right Elbow Bend sliders to fold an arm farther without stretching.\n"
    "Higher Elbow Bend moves the solved hand inward; the wrist and hand stay attached.\n"
    "Select the elbow pole before Key Selected, or use Key Whole Pose, to record its bend value.\n"
    "Use Hips, Body, Spine, Chest, Neck, and Head for the full-body pose.\n"
    "Enable Auto Key IK Controls or use Key Selected / Key Whole Pose.\n"
    "To shorten a source animation, move to the last wanted frame and use Trim Clip After Playhead.\n"
    "To erase its motion but keep the current pose, use Clear Clip to Current Pose.\n"
    "Those tools update all internal game-output channels; do not delete body-part keys manually.\n"
    "For a blank animation, use New Clean IK Clip.\n"
    "To export: set the inclusive timeline Start/End (normally 24 FPS).\n"
    "In Setup choose Export Folder and optionally Use phase folder tree.\n"
    "In Export set Export Phase, Export Anim Name, cleanup, and Convert EGG to BAM.\n"
    "Click Bake + Export Editable IK; no separate manual bake is needed.\n"
    "Outputs are legs_<name>.egg, body_<name>.egg, and head_<name>.egg, plus matching BAMs when enabled.\n"
    "The registry is <Export Folder>/custom_toon_anims.json.\n"
)

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(OUTPUT), check_existing=False)
print("TT_TALL_RIG_TEMPLATE_OK", OUTPUT)
