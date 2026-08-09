bl_info = {
    "name": "Toontown Cog Animation",
    "author": "OpenAI / project-local tooling",
    "version": (1, 0, 0),
    "blender": (2, 92, 0),
    "location": "View3D > Sidebar > Cog Anim",
    "description": "Import, edit, splice, and export classic Toontown Cog animations.",
    "category": "Animation",
}

import bpy
from bpy.types import Panel

try:
    import toon_anim_core as core
except ImportError:
    import toon_anim_blender_addon as core


class ToonCogPanelBase:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Cog Anim"


class TOONCOG_PT_root(ToonCogPanelBase, Panel):
    bl_label = "Cog Animation"
    bl_idname = "TOONCOG_PT_root"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.toon_anim_settings

        layout.label(text="Classic Cog animation workflow", icon="ARMATURE_DATA")
        if settings.last_status:
            layout.label(text=settings.last_status[:120], icon="INFO")


class TOONCOG_PT_setup(ToonCogPanelBase, Panel):
    bl_label = "Setup"
    bl_idname = "TOONCOG_PT_setup"
    bl_parent_id = "TOONCOG_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_setup.draw(self, context)


class TOONCOG_PT_cogs(ToonCogPanelBase, Panel):
    bl_label = "Cogs"
    bl_idname = "TOONCOG_PT_cogs"
    bl_parent_id = "TOONCOG_PT_root"

    def draw(self, context):
        core.TOONANIM_PT_cog_assets.draw(self, context)


class TOONCOG_PT_animation_splicer(ToonCogPanelBase, Panel):
    bl_label = "Animation Splicer"
    bl_idname = "TOONCOG_PT_animation_splicer"
    bl_parent_id = "TOONCOG_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_animation_splicer.draw(self, context)


class TOONCOG_PT_export(ToonCogPanelBase, Panel):
    bl_label = "Export"
    bl_idname = "TOONCOG_PT_export"
    bl_parent_id = "TOONCOG_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.toon_anim_settings

        layout.use_property_split = True
        layout.prop(settings, "export_phase")
        layout.prop(settings, "export_anim_name")
        layout.prop(settings, "clean_cog_export")
        layout.prop(settings, "convert_export_to_bam")
        layout.operator("toon_anim.export_cog_animation", icon="ARMATURE_DATA")


classes = (
    TOONCOG_PT_root,
    TOONCOG_PT_setup,
    TOONCOG_PT_cogs,
    TOONCOG_PT_animation_splicer,
    TOONCOG_PT_export,
)


def register():
    core.register_feature(core.FEATURE_COG)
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
        core.unregister_feature(core.FEATURE_COG)
        raise


def unregister():
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
    core.unregister_feature(core.FEATURE_COG)


if __name__ == "__main__":
    register()
