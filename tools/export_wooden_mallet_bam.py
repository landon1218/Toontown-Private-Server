import os
import shutil
import subprocess
import sys
import tempfile

import bpy


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EXPORTER_DIR = os.path.join(ROOT, "tools", "blender_bam_exporter")
RESOURCES_ROOT = os.path.join(ROOT, "resources")
TEXTURE_PATH = os.path.join(RESOURCES_ROOT, "phase_5", "maps", "wooden_mallet_texture.png")
BAM_PATH = os.path.join(RESOURCES_ROOT, "phase_5", "models", "props", "wooden_mallet.bam")
EGG2BAM_PATH = r"B:\Panda3D-1.11.0-x64\bin\egg2bam.exe"


sys.path.insert(0, EXPORTER_DIR)
import blender_bam_exporter as bam_exporter


def _ensure_mallet_texture(objects):
    image = bpy.data.images.load(TEXTURE_PATH, check_existing=True)
    for obj in objects:
        if obj.type != "MESH":
            continue
        if not obj.data.materials:
            obj.data.materials.append(bpy.data.materials.new("%s_material" % obj.name))
        for material in obj.data.materials:
            if material is None:
                continue
            material.use_nodes = True
            nodes = material.node_tree.nodes
            bsdf = next((node for node in nodes if node.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
            tex = nodes.new(type="ShaderNodeTexImage")
            tex.image = image
            material.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])


def _run_egg2bam_keep_paths(egg_path):
    command = [
        EGG2BAM_PATH,
        "-ps", "keep",
        "-pp", RESOURCES_ROOT,
        "-o", BAM_PATH,
        egg_path,
    ]
    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        shell=False,
    )
    return result.returncode == 0 and os.path.exists(BAM_PATH), "> %s\n%s" % (" ".join(command), result.stdout)


def main():
    objects = [
        obj for obj in bpy.context.scene.objects
        if obj.type == "MESH" and obj.visible_get()
    ]
    if not objects:
        raise RuntimeError("No visible mesh objects found in wooden_mallet.blend")

    _ensure_mallet_texture(objects)
    os.makedirs(os.path.dirname(BAM_PATH), exist_ok=True)
    temp_dir = tempfile.mkdtemp(prefix="wooden_mallet_export_")
    try:
        egg_path = os.path.join(temp_dir, "wooden_mallet.egg")
        warnings = bam_exporter._export_egg(
            bpy.context,
            egg_path,
            objects,
            RESOURCES_ROOT,
            apply_modifiers=True,
        )
        ok, output = _run_egg2bam_keep_paths(egg_path)
        print(output)
        for warning in warnings:
            print("BAM export warning:", warning)
        if not ok:
            raise RuntimeError("egg2bam failed for %s" % egg_path)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    print("Exported BAM:", BAM_PATH)


if __name__ == "__main__":
    main()
