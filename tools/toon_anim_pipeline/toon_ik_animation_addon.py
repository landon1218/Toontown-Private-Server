bl_info = {
    "name": "Toontown Toon IK Animation",
    "author": "OpenAI / project-local tooling",
    "version": (1, 1, 0),
    "blender": (2, 92, 0),
    "location": "View3D > Sidebar > Toon IK",
    "description": "Import, edit, and export Toontown Toon animation with the Tall Toon IK workflow.",
    "category": "Animation",
}

import bpy
from bpy.types import Panel

try:
    from . import toon_anim_core as core
except (ImportError, ValueError):
    try:
        import toon_anim_core as core
    except ImportError:
        try:
            from . import toon_anim_blender_addon as core
        except (ImportError, ValueError):
            import toon_anim_blender_addon as core


class ToonIKPanelBase:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Toon IK"


class TOONIK_PT_root(ToonIKPanelBase, Panel):
    bl_label = "Toon IK Animation"
    bl_idname = "TOONIK_PT_root"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.toon_anim_settings
        layout.label(text="Tall Toon IK animation workflow", icon="ARMATURE_DATA")
        if settings.last_status:
            layout.label(text=settings.last_status[:120], icon="INFO")


class TOONIK_PT_setup(ToonIKPanelBase, Panel):
    bl_label = "Setup"
    bl_idname = "TOONIK_PT_setup"
    bl_parent_id = "TOONIK_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_setup.draw(self, context)


class TOONIK_PT_toon_model(ToonIKPanelBase, Panel):
    bl_label = "Toon Model"
    bl_idname = "TOONIK_PT_toon_model"
    bl_parent_id = "TOONIK_PT_root"

    def draw(self, context):
        core.TOONANIM_PT_toon_model.draw(self, context)


class TOONIK_PT_tall_controls(ToonIKPanelBase, Panel):
    bl_label = "Tall Toon Controls"
    bl_idname = "TOONIK_PT_tall_controls"
    bl_parent_id = "TOONIK_PT_root"

    def draw(self, context):
        core.TOONANIM_PT_tall_toon_controls.draw(self, context)


class TOONIK_PT_tall_advanced(ToonIKPanelBase, Panel):
    bl_label = "Advanced / Recovery"
    bl_idname = "TOONIK_PT_tall_advanced"
    bl_parent_id = "TOONIK_PT_tall_controls"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_tall_toon_advanced.draw(self, context)


class TOONIK_PT_stock_animations(ToonIKPanelBase, Panel):
    bl_label = "Stock Toon Animations"
    bl_idname = "TOONIK_PT_stock_animations"
    bl_parent_id = "TOONIK_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_toon_assets.draw(self, context)


class TOONIK_PT_custom_animation(ToonIKPanelBase, Panel):
    bl_label = "Custom Animation Files"
    bl_idname = "TOONIK_PT_custom_animation"
    bl_parent_id = "TOONIK_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_custom_animation.draw(self, context)


class TOONIK_PT_animation_splicer(ToonIKPanelBase, Panel):
    bl_label = "Animation Splicer"
    bl_idname = "TOONIK_PT_animation_splicer"
    bl_parent_id = "TOONIK_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_animation_splicer.draw(self, context)


class TOONIK_PT_bone_shortcuts(ToonIKPanelBase, Panel):
    bl_label = "Bone Shortcuts"
    bl_idname = "TOONIK_PT_bone_shortcuts"
    bl_parent_id = "TOONIK_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        core.TOONANIM_PT_bone_shortcuts.draw(self, context)


class TOONIK_PT_export(ToonIKPanelBase, Panel):
    bl_label = "Export"
    bl_idname = "TOONIK_PT_export"
    bl_parent_id = "TOONIK_PT_root"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        settings = context.scene.toon_anim_settings

        layout.prop(settings, "export_phase")
        layout.prop(settings, "export_anim_name")
        layout.prop(settings, "clean_export")
        layout.prop(settings, "convert_export_to_bam")
        rig = core._find_tall_toon_control_rig(context)
        legacy_live = (
            rig
            and not core._tall_rig_ik_assist_active(rig)
            and core._tall_rig_has_live_output_constraints(context)
            and not core._tall_rig_bone_mode_pending(context, rig)
        )
        if rig and not legacy_live:
            layout.operator(
                "toon_anim.export_bone_animation",
                text="Export Toon Animation",
                icon="EXPORT",
            )
            layout.label(
                text="Exports the bone keys into split legs/body/head files.",
                icon="INFO",
            )
        elif rig:
            layout.operator(
                "toon_anim.export_tall_toon_controls",
                text="Bake + Export Editable IK",
                icon="EXPORT",
            )
            layout.label(
                text="The game skeleton is baked temporarily; your IK clip stays editable.",
                icon="INFO",
            )
        else:
            layout.operator("toon_anim.export_selected_parts", icon="EXPORT")


classes = (
    TOONIK_PT_root,
    TOONIK_PT_setup,
    TOONIK_PT_toon_model,
    TOONIK_PT_tall_controls,
    TOONIK_PT_tall_advanced,
    TOONIK_PT_stock_animations,
    TOONIK_PT_custom_animation,
    TOONIK_PT_animation_splicer,
    TOONIK_PT_bone_shortcuts,
    TOONIK_PT_export,
)


def register():
    core.register_feature(core.FEATURE_TOON_IK)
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
        core.unregister_feature(core.FEATURE_TOON_IK)
        raise


def unregister():
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
    core.unregister_feature(core.FEATURE_TOON_IK)


if __name__ == "__main__":
    register()
