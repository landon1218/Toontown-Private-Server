bl_info = {
    "name": "Toontown Prop Animation",
    "author": "OpenAI / project-local tooling",
    "version": (1, 0, 1),
    "blender": (2, 92, 0),
    "location": "View3D > Sidebar > Props",
    "description": "Place hand props and stage animated gag props for classic Toontown.",
    "category": "Animation",
}

import bpy
from bpy.types import Panel

try:
    import toon_anim_core as core
except ImportError:
    import toon_anim_blender_addon as core


class ToonPropsPanelBase:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Props"


class TOONPROPS_PT_root(ToonPropsPanelBase, Panel):
    bl_label = "Prop Animation"
    bl_idname = "TOONPROPS_PT_root"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.toon_anim_settings

        layout.label(text="Hand prop placement and animated gag workflow", icon="HAND")
        if settings.last_status:
            layout.label(text=settings.last_status[:120], icon="INFO")


class TOONPROPS_PT_setup(ToonPropsPanelBase, Panel):
    bl_label = "Setup"
    bl_idname = "TOONPROPS_PT_setup"
    bl_parent_id = "TOONPROPS_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_setup.draw(self, context)


class TOONPROPS_PT_help_workflows(ToonPropsPanelBase, Panel):
    bl_label = "Help / Workflows"
    bl_idname = "TOONPROPS_PT_help_workflows"
    bl_parent_id = "TOONPROPS_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_help_workflows.draw(self, context)


class TOONPROPS_PT_static_gag_props_section(ToonPropsPanelBase, Panel):
    bl_label = "Static Gag Hand Props"
    bl_idname = "TOONPROPS_PT_static_gag_props_section"
    bl_parent_id = "TOONPROPS_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        self.layout.label(text="Held prop setup", icon="HAND")


class TOONPROPS_PT_hand_props(ToonPropsPanelBase, Panel):
    bl_label = "Hand Props"
    bl_idname = "TOONPROPS_PT_hand_props"
    bl_parent_id = "TOONPROPS_PT_static_gag_props_section"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_hand_props.draw(self, context)


class TOONPROPS_PT_animated_gag_props_section(ToonPropsPanelBase, Panel):
    bl_label = "Animated Gag Props"
    bl_idname = "TOONPROPS_PT_animated_gag_props_section"
    bl_parent_id = "TOONPROPS_PT_root"

    def draw(self, context):
        self.layout.label(text="Movie and actor props", icon="ACTION")


class TOONPROPS_PT_battle_movie_preview(ToonPropsPanelBase, Panel):
    bl_label = "Movie Gag Scene"
    bl_idname = "TOONPROPS_PT_battle_movie_preview"
    bl_parent_id = "TOONPROPS_PT_animated_gag_props_section"

    def draw(self, context):
        core.TOONANIM_PT_battle_movie_preview.draw(self, context)


class TOONPROPS_PT_battle_props(ToonPropsPanelBase, Panel):
    bl_label = "Battle Prop Staging"
    bl_idname = "TOONPROPS_PT_battle_props"
    bl_parent_id = "TOONPROPS_PT_animated_gag_props_section"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_battle_props.draw(self, context)


classes = (
    TOONPROPS_PT_root,
    TOONPROPS_PT_setup,
    TOONPROPS_PT_help_workflows,
    TOONPROPS_PT_static_gag_props_section,
    TOONPROPS_PT_hand_props,
    TOONPROPS_PT_animated_gag_props_section,
    TOONPROPS_PT_battle_movie_preview,
    TOONPROPS_PT_battle_props,
)


def register():
    core.register_feature(core.FEATURE_PROPS)
    registered = []
    try:
        for cls in classes:
            bpy.utils.register_class(cls)
            registered.append(cls)
    except Exception:
        for cls in reversed(registered):
            try:
                bpy.utils.unregister_class(cls)
            except Exception:
                pass
        core.unregister_feature(core.FEATURE_PROPS)
        raise


def unregister():
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
    core.unregister_feature(core.FEATURE_PROPS)


if __name__ == "__main__":
    register()
