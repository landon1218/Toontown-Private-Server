import os
import shutil

import bpy
from mathutils import Matrix


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
BLEND_PATH = os.path.join(PROJECT_ROOT, "anim_work", "BlendProjects", "building_buster.blend")
RESOURCES_ROOT = os.path.join(PROJECT_ROOT, "resources")
MODEL_DIR = os.path.join(RESOURCES_ROOT, "phase_5", "models", "props")
TEXTURE_DIR = os.path.join(RESOURCES_ROOT, "phase_5", "maps", "building_buster")
SOURCE_TEXTURE_DIR = r"C:\Users\seagram\Desktop\Toontown Stuff\ToontownGags\jack-pump\textures"

TEXTURE_FILES = (
    "OilPumpBaseDiffuseMap.jpeg",
    "OilPumpBaseNormalsMap.jpeg",
    "OilPumpHeadDiffuseMap.jpeg",
    "OilPumpHeadNormalsMap.jpeg",
    "TexturesCom_MetalBeams0015_Seamless.jpeg",
    "TexturesCom_MetalBeams0015_Seamless_normal.jpeg",
    "TexturesCom_Rusted Plates_albedo_S.png",
)

IMAGE_PATHS = {
    "Map #171": "OilPumpBaseDiffuseMap.jpeg",
    "Map #172": "OilPumpBaseNormalsMap.jpeg",
    "Map #174": "OilPumpHeadDiffuseMap.jpeg",
    "Map #175": "OilPumpHeadNormalsMap.jpeg",
    "Map #70": "TexturesCom_Rusted Plates_albedo_S.png",
    "Map #79": "TexturesCom_MetalBeams0015_Seamless.jpeg",
}

NORMAL_IMAGES = {"Map #172", "Map #175"}
REQUIRED_IMAGES = {"Map #171", "Map #172", "Map #174", "Map #175"}


def copy_and_repath_textures():
    os.makedirs(TEXTURE_DIR, exist_ok=True)
    bpy.data.use_autopack = False
    for filename in TEXTURE_FILES:
        source = os.path.join(SOURCE_TEXTURE_DIR, filename)
        destination = os.path.join(TEXTURE_DIR, filename)
        if not os.path.isfile(source):
            raise RuntimeError("Missing supplied texture: %s" % source)
        shutil.copy2(source, destination)

    for image_name, filename in IMAGE_PATHS.items():
        image = bpy.data.images.get(image_name)
        if image is None:
            if image_name in REQUIRED_IMAGES:
                raise RuntimeError("The Blender image datablock is missing: %s" % image_name)
            continue
        destination = os.path.join(TEXTURE_DIR, filename)
        image.filepath = bpy.path.relpath(destination)
        try:
            image.colorspace_settings.name = "Non-Color" if image_name in NORMAL_IMAGES else "sRGB"
        except TypeError:
            pass


def unscaled_world_matrix(obj):
    location, rotation, _scale = obj.matrix_world.decompose()
    return Matrix.Translation(location) @ rotation.to_matrix().to_4x4()


def ensure_export_root():
    export_root = bpy.data.objects.get("building_buster_ROOT")
    scale_root = bpy.data.objects.get("OilRig_SCALE")
    if scale_root is None:
        raise RuntimeError("The OilRig_SCALE object is missing.")

    if export_root is None:
        scale_root_world = scale_root.matrix_world.copy()
        export_root = bpy.data.objects.new("building_buster_ROOT", None)
        bpy.context.scene.collection.objects.link(export_root)
        export_root.empty_display_type = "PLAIN_AXES"
        export_root.empty_display_size = 2.0
        export_root.matrix_world = unscaled_world_matrix(scale_root)

        # Keep the artist-authored transform unchanged while moving the scale
        # below a unit-scale export root.  The BAM exporter rebases at the
        # active root, so this preserves OilRig_SCALE in the exported Actor.
        scale_root.parent = export_root
        scale_root.matrix_parent_inverse = Matrix.Identity(4)
        scale_root.matrix_world = scale_root_world

    export_root["tt_prop_export_root"] = True
    export_root["toon_battle_prop_root"] = True
    export_root["tt_prop_actor_name"] = "building_buster"
    return export_root


def ensure_export_joints():
    oil_rig = bpy.data.objects.get("joint_oil_rig") or bpy.data.objects.get("OilRig")
    head = bpy.data.objects.get("OilPumpHead001")
    base = bpy.data.objects.get("OilPumpBase001")
    if oil_rig is None or head is None or base is None:
        raise RuntimeError("The expected oil-pump objects are missing.")

    oil_rig.name = "joint_oil_rig"
    oil_rig["tt_fx_locator"] = True
    oil_rig["tt_prop_part_joint"] = True

    head_joint = bpy.data.objects.get("joint_pump_head")
    if head_joint is None:
        old_parent = head.parent
        old_parent_inverse = head.matrix_parent_inverse.copy()
        old_basis = head.matrix_basis.copy()
        old_rotation_mode = head.rotation_mode
        old_action = head.animation_data.action if head.animation_data else None

        head_joint = bpy.data.objects.new("joint_pump_head", None)
        bpy.context.scene.collection.objects.link(head_joint)
        head_joint.empty_display_type = "PLAIN_AXES"
        head_joint.empty_display_size = 1.0
        head_joint.parent = old_parent
        head_joint.matrix_parent_inverse = old_parent_inverse
        head_joint.rotation_mode = old_rotation_mode
        head_joint.matrix_basis = old_basis
        if old_action is not None:
            head_joint.animation_data_create()
            head_joint.animation_data.action = old_action

        head.animation_data_clear()
        head.parent = head_joint
        head.matrix_parent_inverse = Matrix.Identity(4)
        head.location = (0.0, 0.0, 0.0)
        head.rotation_mode = "XYZ"
        head.rotation_euler = (0.0, 0.0, 0.0)
        head.scale = (1.0, 1.0, 1.0)

    head_joint["tt_fx_locator"] = True
    head_joint["tt_prop_part_joint"] = True
    return oil_rig, head_joint


def restore_texture_filename_case(egg_path):
    # The Blender 2.92 exporter uses os.path.normcase as an internal texture
    # key.  On Windows that lowercases the path, which breaks when the project
    # is later run from a case-sensitive filesystem.  Keep the supplied file
    # names exactly as they appear in resources.
    with open(egg_path, "r", encoding="utf-8") as egg_file:
        egg_text = egg_file.read()
    for filename in TEXTURE_FILES:
        lowercase_path = "phase_5/maps/building_buster/%s" % filename.lower()
        correct_path = "phase_5/maps/building_buster/%s" % filename
        egg_text = egg_text.replace(lowercase_path, correct_path)
    with open(egg_path, "w", encoding="utf-8", newline="\n") as egg_file:
        egg_file.write(egg_text)


def export_actor_pair(export_root):
    import blender_bam_exporter as exporter

    bpy.ops.object.select_all(action="DESELECT")
    export_root.select_set(True)
    bpy.context.view_layer.objects.active = export_root

    objects = exporter._collect_mesh_objects(bpy.context, True)
    mesh_objects, locator_objects = exporter._split_export_objects(objects)
    if len(mesh_objects) != 2:
        raise RuntimeError("Expected 2 visible pump meshes, found %d." % len(mesh_objects))
    if len(locator_objects) < 2:
        raise RuntimeError("Expected at least 2 animated pump joints, found %d." % len(locator_objects))

    scene = bpy.context.scene
    frames = exporter._frame_range(scene, True, scene.frame_start, scene.frame_end, 1)
    actor_name = "building_buster"
    root_joint_name = exporter._actor_root_joint_name(export_root, actor_name)
    model_bam = os.path.join(MODEL_DIR, "building_buster-mod.bam")
    anim_bam = os.path.join(MODEL_DIR, "building_buster-chan.bam")
    model_egg = os.path.splitext(model_bam)[0] + ".egg"
    anim_egg = os.path.splitext(anim_bam)[0] + ".egg"
    os.makedirs(MODEL_DIR, exist_ok=True)

    original_frame = scene.frame_current
    try:
        scene.frame_set(frames[0])
        warnings = exporter._export_actor_model_egg(
            bpy.context,
            model_egg,
            objects,
            export_root,
            actor_name,
            root_joint_name,
            RESOURCES_ROOT,
            True,
        )
        restore_texture_filename_case(model_egg)
        exporter._export_actor_anim_egg(
            bpy.context,
            anim_egg,
            export_root,
            actor_name,
            root_joint_name,
            frames,
            scene.render.fps / scene.render.fps_base,
            locator_objects=locator_objects,
            mesh_objects=mesh_objects,
            prevent_floor_penetration=False,
        )

        egg2bam_path = exporter._find_egg2bam("")
        if not egg2bam_path:
            raise RuntimeError("egg2bam.exe could not be found.")
        model_ok, model_output = exporter._run_egg2bam(
            egg2bam_path, model_egg, model_bam, RESOURCES_ROOT
        )
        anim_ok, anim_output = exporter._run_egg2bam(
            egg2bam_path, anim_egg, anim_bam, RESOURCES_ROOT
        )
        if not model_ok or not anim_ok:
            raise RuntimeError(
                "egg2bam failed.\nMODEL:\n%s\nANIMATION:\n%s" %
                (model_output, anim_output)
            )
        for warning in warnings:
            print("BUILDING_BUSTER_WARNING=" + warning)
    finally:
        scene.frame_set(original_frame)

    print("BUILDING_BUSTER_MODEL=" + model_bam)
    print("BUILDING_BUSTER_ANIMATION=" + anim_bam)
    print("BUILDING_BUSTER_TEXTURES=" + TEXTURE_DIR)


def main():
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 65
    scene.render.fps = 30
    scene.render.fps_base = 1.0

    copy_and_repath_textures()
    export_root = ensure_export_root()
    ensure_export_joints()
    scene.frame_set(scene.frame_start)
    bpy.context.view_layer.update()

    # Save the repaired hierarchy and portable project-relative texture paths.
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
    export_actor_pair(export_root)


if __name__ == "__main__":
    main()
