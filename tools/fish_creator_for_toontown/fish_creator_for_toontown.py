bl_info = {
    "name": "Fish Creator For Toontown",
    "author": "Open Toontown local tools",
    "version": (1, 0, 0),
    "blender": (2, 92, 0),
    "location": "View3D > Sidebar > Toontown Fish",
    "description": "Create and export simple Panda3D Actor fish for Open Toontown.",
    "category": "Import-Export",
}

import math
import os
import re
import shutil
import subprocess
import tempfile

import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import AddonPreferences, Operator, Panel
from mathutils import Matrix, Vector


_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_ADDON_DIR, "..", ".."))
_DEFAULT_RESOURCES_ROOT = os.path.join(_REPO_ROOT, "resources")
_DEFAULT_EGG2BAM = r"B:\Panda3D-1.11.0-x64\bin\egg2bam.exe"


def _addon_preferences(context):
    addon = context.preferences.addons.get(__name__)
    if addon:
        return addon.preferences
    return None


def _strip_blender_suffix(name):
    return re.sub(r"\.\d{3}$", "", name or "")


def _clean_name(value, fallback):
    value = value or fallback
    value = _strip_blender_suffix(value)
    value = re.sub(r"[^A-Za-z0-9_]+", "_", value)
    value = value.strip("_")
    return value or fallback


def _quote_path(path):
    return path.replace("\\", "/").replace('"', '\\"')


def _fmt(value):
    if abs(value) < 0.0000005:
        value = 0.0
    return "%.6f" % value


def _fmt_list(values):
    return " ".join(_fmt(value) for value in values)


def _matrix4_lines(indent, matrix):
    out = ["%s<Matrix4> {" % indent]
    for i in range(4):
        row = (matrix[0][i], matrix[1][i], matrix[2][i], matrix[3][i])
        out.append("%s  %s" % (indent, _fmt_list(row)))
    out.append("%s}" % indent)
    return out


def _identity_matrix4_lines(indent):
    return [
        "%s<Matrix4> {" % indent,
        "%s  1 0 0 0" % indent,
        "%s  0 1 0 0" % indent,
        "%s  0 0 1 0" % indent,
        "%s  0 0 0 1" % indent,
        "%s}" % indent,
    ]


def _append_anim_values(lines, indent, channel, values):
    lines.append("%s<S$Anim> %s {" % (indent, channel))
    lines.append("%s  <V> {" % indent)
    row = []
    for value in values:
        row.append(_fmt(value))
        if len(row) == 6:
            lines.append("%s    %s" % (indent, " ".join(row)))
            row = []
    if row:
        lines.append("%s    %s" % (indent, " ".join(row)))
    lines.append("%s  }" % indent)
    lines.append("%s}" % indent)


def _append_vertex_ref_block(lines, indent, indices, pool_name):
    if not indices:
        return
    lines.append("%s<VertexRef> {" % indent)
    row = []
    for index in indices:
        row.append(str(index))
        if len(row) == 16:
            lines.append("%s  %s" % (indent, " ".join(row)))
            row = []
    if row:
        lines.append("%s  %s" % (indent, " ".join(row)))
    lines.append("%s  <Ref> { %s }" % (indent, pool_name))
    lines.append("%s}" % indent)


def _phase_folder(phase_text):
    phase = (phase_text or "4").strip()
    if phase.startswith("phase_"):
        return phase
    return "phase_%s" % phase


def _phase_literal(phase_text):
    phase = (phase_text or "4").strip()
    if phase.startswith("phase_"):
        phase = phase[6:]
    return phase


def _safe_scene_key(context):
    return _clean_name(getattr(context.scene, "tt_fish_key", ""), "customFish")


def _find_egg2bam(explicit_path):
    if explicit_path:
        explicit_path = bpy.path.abspath(explicit_path)
        if os.path.exists(explicit_path):
            return explicit_path
    found = shutil.which("egg2bam") or shutil.which("egg2bam.exe")
    if found:
        return found
    if os.path.exists(_DEFAULT_EGG2BAM):
        return _DEFAULT_EGG2BAM
    return None


def _run_egg2bam(egg2bam, egg_path, bam_path):
    commands = [
        [egg2bam, "-o", bam_path, egg_path],
        [egg2bam, egg_path, bam_path],
    ]
    outputs = []
    for command in commands:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            shell=False,
        )
        outputs.append("> %s\n%s" % (" ".join(command), result.stdout))
        if result.returncode == 0 and os.path.exists(bam_path):
            return True, "\n".join(outputs)
    return False, "\n".join(outputs)


def _path_for_egg(path, resources_root):
    path = bpy.path.abspath(path)
    if not path:
        return None
    path = os.path.abspath(path)
    resources_root = os.path.abspath(bpy.path.abspath(resources_root or _DEFAULT_RESOURCES_ROOT))
    try:
        path_cmp = os.path.normcase(path)
        root_cmp = os.path.normcase(resources_root)
        if os.path.commonpath([path_cmp, root_cmp]) == root_cmp:
            return os.path.relpath(path, resources_root).replace("\\", "/")
    except ValueError:
        pass
    return path.replace("\\", "/")


def _image_from_material(material):
    if not material:
        return None
    if material.use_nodes and material.node_tree:
        principled = None
        for node in material.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                principled = node
                break
        if principled:
            base_color = principled.inputs.get("Base Color")
            if base_color:
                for link in base_color.links:
                    node = link.from_node
                    if node and node.type == "TEX_IMAGE" and node.image:
                        return node.image
        for node in material.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image:
                return node.image
    return None


def _texture_key_from_image(image):
    if not image or not image.filepath:
        return None
    return os.path.normcase(os.path.abspath(bpy.path.abspath(image.filepath)))


def _material_color(material):
    if material:
        color = material.diffuse_color
        return (color[0], color[1], color[2], color[3])
    return (1.0, 1.0, 1.0, 1.0)


def _write_materials_and_textures(lines, objects, resources_root):
    material_refs = {}
    texture_refs = {}
    warnings = []
    for obj in objects:
        for material in obj.data.materials:
            if material is None:
                continue
            mat_key = material.name
            if mat_key not in material_refs:
                mat_ref = _clean_name("mat_%s" % material.name, "mat")
                material_refs[mat_key] = mat_ref
                r, g, b, a = _material_color(material)
                lines.append("<Material> %s {" % mat_ref)
                lines.append("  <Scalar> diffr { %s }" % _fmt(r))
                lines.append("  <Scalar> diffg { %s }" % _fmt(g))
                lines.append("  <Scalar> diffb { %s }" % _fmt(b))
                lines.append("  <Scalar> diffa { %s }" % _fmt(a))
                lines.append("}")
            image = _image_from_material(material)
            if image and image.filepath:
                image_path = _texture_key_from_image(image)
                if os.path.exists(image_path):
                    if image_path not in texture_refs:
                        tex_ref = _clean_name("tex_%s" % os.path.splitext(os.path.basename(image_path))[0], "tex")
                        texture_refs[image_path] = tex_ref
                        egg_path = _path_for_egg(image_path, resources_root)
                        lines.append("<Texture> %s { \"%s\" }" % (tex_ref, _quote_path(egg_path)))
                else:
                    warnings.append("%s material %s uses missing image: %s" % (obj.name, material.name, image_path))
            elif image:
                warnings.append("%s material %s uses an unsaved or packed image; save it as a PNG first." % (obj.name, material.name))
    return material_refs, texture_refs, warnings


def _mesh_objects_under(root):
    objects = []

    def visit(obj):
        for child in obj.children:
            if child.type == "MESH" and child.visible_get():
                objects.append(child)
            visit(child)

    visit(root)
    return objects


def _active_fish_root(context):
    active = context.view_layer.objects.active
    obj = active
    while obj:
        if obj.get("tt_fish_export_root"):
            return obj
        obj = obj.parent
    for obj in context.scene.objects:
        if obj.get("tt_fish_export_root"):
            return obj
    return None


def _nearest_export_parent(obj, root, export_set):
    parent = obj.parent
    while parent and parent is not root:
        if parent in export_set:
            return parent
        parent = parent.parent
    return None


def _joint_name(obj):
    return _clean_name("joint_%s" % _strip_blender_suffix(obj.name), "joint_part")


def _matrix_without_scale(matrix):
    loc, rot, scale = matrix.decompose()
    return Matrix.Translation(loc) @ rot.to_matrix().to_4x4()


def _scale_matrix_from_local(matrix):
    _loc, _rot, scale = matrix.decompose()
    return Matrix.Diagonal((scale.x, scale.y, scale.z, 1.0))


def _matrix_channels(matrix):
    loc, rot, _scale = matrix.decompose()
    euler = rot.to_euler("XYZ")
    return {
        "h": math.degrees(euler.z),
        "p": math.degrees(euler.y),
        "r": math.degrees(euler.x),
        "x": loc.x,
        "y": loc.y,
        "z": loc.z,
    }


def _write_mesh_pool_and_polygons(context, lines, obj, pool_name, joint_matrix, resources_root, material_refs, texture_refs, apply_modifiers):
    depsgraph = context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(depsgraph) if apply_modifiers else obj
    mesh = eval_obj.to_mesh()
    mesh.calc_loop_triangles()
    try:
        uv_layer = mesh.uv_layers.active.data if mesh.uv_layers.active else None
        vcol_layer = mesh.vertex_colors.active.data if mesh.vertex_colors.active else None
        scale_matrix = _scale_matrix_from_local(joint_matrix)
        normal_matrix = scale_matrix.to_3x3().inverted_safe().transposed()
        default_mat = "mat_default"
        vertex_lines = []
        polygon_lines = []
        vertex_index = 0
        for tri in mesh.loop_triangles:
            material = None
            if 0 <= tri.material_index < len(mesh.materials):
                material = mesh.materials[tri.material_index]
            mat_ref = default_mat
            tex_ref = None
            if material:
                mat_ref = material_refs.get(material.name, default_mat)
                image = _image_from_material(material)
                if image and image.filepath:
                    tex_ref = texture_refs.get(_texture_key_from_image(image))
            tri_indices = []
            for loop_index in tri.loops:
                loop = mesh.loops[loop_index]
                vertex = mesh.vertices[loop.vertex_index]
                co = scale_matrix @ vertex.co
                normal = normal_matrix @ loop.normal
                if normal.length > 0.0001:
                    normal.normalize()
                tri_indices.append(vertex_index)
                vertex_lines.append("  <Vertex> %d {" % vertex_index)
                vertex_lines.append("    %s %s %s" % (_fmt(co.x), _fmt(co.y), _fmt(co.z)))
                vertex_lines.append("    <Normal> { %s %s %s }" % (_fmt(normal.x), _fmt(normal.y), _fmt(normal.z)))
                if uv_layer:
                    uv = uv_layer[loop_index].uv
                    vertex_lines.append("    <UV> { %s %s }" % (_fmt(uv.x), _fmt(uv.y)))
                if vcol_layer:
                    col = vcol_layer[loop_index].color
                    vertex_lines.append("    <RGBA> { %s %s %s %s }" % (_fmt(col[0]), _fmt(col[1]), _fmt(col[2]), _fmt(col[3])))
                vertex_lines.append("  }")
                vertex_index += 1
            polygon_lines.append("  <Polygon> {")
            polygon_lines.append("    <MRef> { %s }" % mat_ref)
            if tex_ref:
                polygon_lines.append("    <TRef> { %s }" % tex_ref)
            polygon_lines.append("    <VertexRef> { %s <Ref> { %s } }" % (" ".join(str(index) for index in tri_indices), pool_name))
            polygon_lines.append("  }")
        lines.append("<VertexPool> %s {" % pool_name)
        lines.extend(vertex_lines)
        lines.append("}")
        lines.append("")
        return list(range(vertex_index)), polygon_lines
    finally:
        eval_obj.to_mesh_clear()


def _append_joint_tree(lines, indent, obj, children_by_parent, joint_matrices, mesh_refs):
    name = _joint_name(obj)
    matrix = _matrix_without_scale(joint_matrices[obj])
    matrix_lines = _matrix4_lines(indent + "    ", matrix)
    lines.append("%s<Joint> %s {" % (indent, name))
    lines.append("%s  <Transform> {" % indent)
    lines.extend(matrix_lines)
    lines.append("%s  }" % indent)
    lines.append("%s  <DefaultPose> {" % indent)
    lines.extend(matrix_lines)
    lines.append("%s  }" % indent)
    if obj in mesh_refs:
        pool_name, indices = mesh_refs[obj]
        _append_vertex_ref_block(lines, indent + "  ", indices, pool_name)
    for child in children_by_parent.get(obj, []):
        _append_joint_tree(lines, indent + "  ", child, children_by_parent, joint_matrices, mesh_refs)
    lines.append("%s}" % indent)


def _export_actor_model_egg(context, egg_path, root, objects, actor_name, root_joint_name, resources_root, apply_modifiers):
    scene = context.scene
    original_frame = scene.frame_current
    scene.frame_set(scene.frame_start)
    export_set = set(objects)
    children_by_parent = {None: []}
    joint_matrices = {}
    root_inv = root.matrix_world.inverted_safe()
    for obj in objects:
        parent = _nearest_export_parent(obj, root, export_set)
        children_by_parent.setdefault(parent, []).append(obj)
        children_by_parent.setdefault(obj, [])
        if parent:
            parent_inv = parent.matrix_world.inverted_safe()
        else:
            parent_inv = root_inv
        joint_matrices[obj] = parent_inv @ obj.matrix_world
    try:
        lines = ["<CoordinateSystem> { Z-Up }", ""]
        material_refs, texture_refs, warnings = _write_materials_and_textures(lines, objects, resources_root)
        if len(lines) > 2:
            lines.append("")
        lines.append("<Material> mat_default {")
        lines.append("  <Scalar> diffr { 1 }")
        lines.append("  <Scalar> diffg { 1 }")
        lines.append("  <Scalar> diffb { 1 }")
        lines.append("  <Scalar> diffa { 1 }")
        lines.append("}")
        lines.append("")
        group_lines = ["<Group> %s {" % actor_name, "  <Dart> { structured }"]
        mesh_refs = {}
        for index, obj in enumerate(objects):
            pool_name = _clean_name("%s_pool_%d" % (_strip_blender_suffix(obj.name), index), "fish_pool")
            indices, polygon_lines = _write_mesh_pool_and_polygons(
                context,
                lines,
                obj,
                pool_name,
                joint_matrices[obj],
                resources_root,
                material_refs,
                texture_refs,
                apply_modifiers,
            )
            group_lines.extend(polygon_lines)
            mesh_refs[obj] = (pool_name, indices)
        group_lines.append("  <Joint> %s {" % root_joint_name)
        group_lines.append("    <Transform> {")
        group_lines.extend(_identity_matrix4_lines("      "))
        group_lines.append("    }")
        group_lines.append("    <DefaultPose> {")
        group_lines.extend(_identity_matrix4_lines("      "))
        group_lines.append("    }")
        for child in children_by_parent.get(None, []):
            _append_joint_tree(group_lines, "    ", child, children_by_parent, joint_matrices, mesh_refs)
        group_lines.append("  }")
        group_lines.append("}")
        lines.extend(group_lines)
        with open(egg_path, "w", encoding="utf-8", newline="\n") as egg_file:
            egg_file.write("\n".join(lines))
        return warnings
    finally:
        scene.frame_set(original_frame)


def _append_anim_table(lines, indent, obj, children_by_parent, sampled_channels, fps):
    name = _joint_name(obj)
    lines.append("%s<Table> %s {" % (indent, name))
    lines.append("%s  <Xfm$Anim_S$> xform {" % indent)
    lines.append("%s    <Scalar> fps { %s }" % (indent, _fmt(fps)))
    for channel in ("h", "p", "r", "x", "y", "z"):
        _append_anim_values(lines, indent + "    ", channel, sampled_channels[obj][channel])
    lines.append("%s  }" % indent)
    for child in children_by_parent.get(obj, []):
        _append_anim_table(lines, indent + "  ", child, children_by_parent, sampled_channels, fps)
    lines.append("%s}" % indent)


def _export_actor_anim_egg(context, egg_path, root, objects, actor_name, root_joint_name, fps):
    scene = context.scene
    original_frame = scene.frame_current
    frames = list(range(int(scene.frame_start), int(scene.frame_end) + 1))
    if not frames:
        frames = [1]
    export_set = set(objects)
    children_by_parent = {None: []}
    for obj in objects:
        parent = _nearest_export_parent(obj, root, export_set)
        children_by_parent.setdefault(parent, []).append(obj)
        children_by_parent.setdefault(obj, [])
    sampled = {obj: {"h": [], "p": [], "r": [], "x": [], "y": [], "z": []} for obj in objects}
    root_channels = {"h": [], "p": [], "r": [], "x": [], "y": [], "z": []}
    scene.frame_set(frames[0])
    root_start_inv = root.matrix_world.inverted_safe()
    try:
        for frame in frames:
            scene.frame_set(frame)
            root_matrix = root_start_inv @ root.matrix_world
            root_values = _matrix_channels(root_matrix)
            for channel in root_channels:
                root_channels[channel].append(root_values[channel])
            for obj in objects:
                parent = _nearest_export_parent(obj, root, export_set)
                if parent:
                    parent_inv = parent.matrix_world.inverted_safe()
                else:
                    parent_inv = root.matrix_world.inverted_safe()
                values = _matrix_channels(parent_inv @ obj.matrix_world)
                for channel in sampled[obj]:
                    sampled[obj][channel].append(values[channel])
        lines = [
            "<CoordinateSystem> { Z-Up }",
            "",
            "<Table> {",
            "  <Bundle> %s {" % actor_name,
            "    <Table> \"<skeleton>\" {",
            "      <Table> %s {" % root_joint_name,
            "        <Xfm$Anim_S$> xform {",
            "          <Scalar> fps { %s }" % _fmt(fps),
        ]
        for channel in ("h", "p", "r", "x", "y", "z"):
            _append_anim_values(lines, "          ", channel, root_channels[channel])
        lines.append("        }")
        for child in children_by_parent.get(None, []):
            _append_anim_table(lines, "        ", child, children_by_parent, sampled, fps)
        lines.extend([
            "      }",
            "    }",
            "    <Table> morph {",
            "    }",
            "  }",
            "}",
        ])
        with open(egg_path, "w", encoding="utf-8", newline="\n") as egg_file:
            egg_file.write("\n".join(lines))
    finally:
        scene.frame_set(original_frame)


def _create_material(name, color):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = color
    return mat


def _assign_material(obj, mat):
    obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.material_index = 0


def _create_mesh_object(name, vertices, faces, mat):
    mesh = bpy.data.meshes.new("%sMesh" % name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    _assign_material(obj, mat)
    return obj


def _create_sphere(name, radius, scale, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=radius, location=(0, 0, 0))
    obj = bpy.context.object
    obj.name = name
    obj.data.name = "%sMesh" % name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _assign_material(obj, mat)
    return obj


def _set_parent(child, parent, location):
    child.parent = parent
    child.location = location
    child.rotation_euler = (0, 0, 0)


def _key_rot(obj, frame, xyz_degrees):
    bpy.context.scene.frame_set(frame)
    obj.rotation_euler = tuple(math.radians(v) for v in xyz_degrees)
    obj.keyframe_insert(data_path="rotation_euler", frame=frame)


def _key_loc(obj, frame, xyz):
    bpy.context.scene.frame_set(frame)
    obj.location = xyz
    obj.keyframe_insert(data_path="location", frame=frame)


def _snippet_text(context):
    key = _safe_scene_key(context)
    genus_id = context.scene.tt_fish_genus_id
    genus_name = context.scene.tt_fish_genus_name.strip() or key
    species_names = [name.strip() for name in context.scene.tt_fish_species_names.split(",") if name.strip()]
    if not species_names:
        species_names = [genus_name]
    phase = _phase_literal(context.scene.tt_fish_phase)
    zone_expr = context.scene.tt_fish_zone_expr.strip() or "Anywhere"
    min_weight = context.scene.tt_fish_min_weight
    max_weight = context.scene.tt_fish_max_weight
    rarity = context.scene.tt_fish_rarity
    species_entries = []
    for _species in species_names:
        species_entries.append("      (%s, %s, %s, (%s,))" % (min_weight, max_weight, rarity, zone_expr))
    if len(species_entries) == 1:
        fish_dict_value = "(%s,)" % species_entries[0].strip()
    else:
        fish_dict_value = "(\n%s)" % ",\n".join(species_entries)
    return """FishGlobals.py additions
------------------------
Use an unused genus id. This repo currently uses 0 through 34, so {genus_id} is a good next custom id if nobody else has taken it.

Add this entry inside FishFileDict:

  {genus_id}: ({phase}, '{key}-zero', '{key}-swim', '{key}-swim', None,
      ({photo_x}, {photo_y}, {photo_z}), {photo_scale}, {photo_h}, {photo_p}),

Optional: add this inside FishAudioFileDict, or skip it for a silent fish:

  {genus_id}: ('Clownfish.ogg', 1, 0.0, 1.0),

Add this inside __fishDict before __pondInfoDict is built:

  {genus_id}: {fish_dict_value},

TTLocalizerEnglish.py additions
-------------------------------
Add this inside FishGenusNames:

 {genus_id}: '{genus_name}',

Add this inside FishSpeciesNames:

 {genus_id}: {species_tuple},

BingoGlobals.py addition
------------------------
Add this if the fish can appear in ponds used by Fish Bingo. Replace mickeyButton with a real FishBingo model node when you make a custom icon.

 {genus_id}: ('mickeyButton',),
""".format(
        genus_id=genus_id,
        phase=phase,
        key=key,
        photo_x=_fmt(context.scene.tt_fish_photo_x),
        photo_y=_fmt(context.scene.tt_fish_photo_y),
        photo_z=_fmt(context.scene.tt_fish_photo_z),
        photo_scale=_fmt(context.scene.tt_fish_photo_scale),
        photo_h=_fmt(context.scene.tt_fish_photo_h),
        photo_p=_fmt(context.scene.tt_fish_photo_p),
        fish_dict_value=fish_dict_value,
        genus_name=genus_name.replace("'", "\\'"),
        species_tuple=repr(tuple(species_names)),
    )


class FishCreatorPreferences(AddonPreferences):
    bl_idname = __name__

    egg2bam_path: StringProperty(
        name="egg2bam Path",
        subtype="FILE_PATH",
        default=_DEFAULT_EGG2BAM,
        description="Path to Panda3D egg2bam.exe",
    )

    resources_root: StringProperty(
        name="Resources Root",
        subtype="DIR_PATH",
        default=_DEFAULT_RESOURCES_ROOT,
        description="Open Toontown resources folder",
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "egg2bam_path")
        layout.prop(self, "resources_root")


class TTFISH_OT_create_template(Operator):
    bl_idname = "tt_fish.create_template"
    bl_label = "Create Fish Template"
    bl_description = "Create a simple body/tail/fin fish actor template with a swim animation"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        key = _safe_scene_key(context)
        root = bpy.data.objects.new(key, None)
        root.empty_display_type = "PLAIN_AXES"
        root.empty_display_size = 0.35
        root["tt_fish_export_root"] = True
        root["tt_fish_actor_name"] = key
        bpy.context.collection.objects.link(root)

        body_mat = _create_material("%s_body_mat" % key, (0.12, 0.64, 0.92, 1.0))
        belly_mat = _create_material("%s_belly_mat" % key, (0.95, 0.88, 0.48, 1.0))
        fin_mat = _create_material("%s_fin_mat" % key, (0.98, 0.42, 0.24, 1.0))
        eye_mat = _create_material("%s_eye_mat" % key, (0.02, 0.02, 0.025, 1.0))

        body = _create_sphere("%s_body" % key, 1.0, (0.42, 0.95, 0.36), body_mat)
        belly = _create_sphere("%s_belly" % key, 1.0, (0.26, 0.58, 0.16), belly_mat)
        left_eye = _create_sphere("%s_left_eye" % key, 1.0, (0.045, 0.045, 0.045), eye_mat)
        right_eye = _create_sphere("%s_right_eye" % key, 1.0, (0.045, 0.045, 0.045), eye_mat)

        tail = _create_mesh_object(
            "%s_tail" % key,
            [
                (0, 0.0, 0.18),
                (0, 0.0, -0.18),
                (0, -0.55, 0.45),
                (0, -0.70, 0.0),
                (0, -0.55, -0.45),
            ],
            [(0, 2, 3), (0, 3, 1), (1, 3, 4)],
            fin_mat,
        )
        dorsal = _create_mesh_object(
            "%s_dorsal_fin" % key,
            [(-0.05, -0.18, 0), (0.05, -0.18, 0), (0, 0.24, 0.38)],
            [(0, 1, 2)],
            fin_mat,
        )
        left_fin = _create_mesh_object(
            "%s_left_fin" % key,
            [(0, 0.12, 0), (0, -0.24, 0.08), (0.42, -0.18, -0.18)],
            [(0, 1, 2)],
            fin_mat,
        )
        right_fin = _create_mesh_object(
            "%s_right_fin" % key,
            [(0, 0.12, 0), (0, -0.24, 0.08), (-0.42, -0.18, -0.18)],
            [(0, 2, 1)],
            fin_mat,
        )

        _set_parent(body, root, (0, 0, 0))
        _set_parent(belly, body, (0, 0.25, -0.19))
        _set_parent(tail, body, (0, -0.78, 0))
        _set_parent(dorsal, body, (0, -0.18, 0.27))
        _set_parent(left_fin, body, (0.34, 0.05, -0.04))
        _set_parent(right_fin, body, (-0.34, 0.05, -0.04))
        _set_parent(left_eye, body, (0.16, 0.79, 0.12))
        _set_parent(right_eye, body, (-0.16, 0.79, 0.12))

        scene = context.scene
        scene.frame_start = 1
        scene.frame_end = 32
        scene.render.fps = 24
        for frame, tail_h, body_z, body_r in (
            (1, -18, 0.0, 0),
            (8, 18, 0.035, 2),
            (16, -18, 0.0, 0),
            (24, 18, -0.035, -2),
            (32, -18, 0.0, 0),
        ):
            _key_rot(tail, frame, (0, 0, tail_h))
            _key_rot(left_fin, frame, (0, tail_h * 0.35, 0))
            _key_rot(right_fin, frame, (0, -tail_h * 0.35, 0))
            _key_rot(body, frame, (body_r, 0, 0))
            _key_loc(body, frame, (0, 0, body_z))

        scene.frame_set(1)
        bpy.ops.object.select_all(action="DESELECT")
        for obj in (root, body, belly, tail, dorsal, left_fin, right_fin, left_eye, right_eye):
            obj.select_set(True)
        context.view_layer.objects.active = root
        self.report({"INFO"}, "Created fish template %s" % key)
        return {"FINISHED"}


class TTFISH_OT_export_actor(Operator):
    bl_idname = "tt_fish.export_actor"
    bl_label = "Export Fish Actor"
    bl_description = "Export selected fish template as *-zero.bam and *-swim.bam"
    bl_options = {"REGISTER"}

    apply_modifiers: BoolProperty(
        name="Apply Modifiers",
        default=True,
        description="Export evaluated meshes with visible modifiers applied",
    )

    keep_egg: BoolProperty(
        name="Keep Intermediate EGG",
        default=False,
        description="Write debug EGG files beside the BAM files",
    )

    def execute(self, context):
        root = _active_fish_root(context)
        if root is None:
            self.report({"ERROR"}, "No fish root found. Select a template root or create one first.")
            return {"CANCELLED"}
        objects = _mesh_objects_under(root)
        if not objects:
            self.report({"ERROR"}, "Fish root has no visible mesh children.")
            return {"CANCELLED"}
        prefs = _addon_preferences(context)
        resources_root = bpy.path.abspath(prefs.resources_root if prefs else _DEFAULT_RESOURCES_ROOT)
        egg2bam = _find_egg2bam(prefs.egg2bam_path if prefs else "")
        if not egg2bam:
            self.report({"ERROR"}, "Could not find egg2bam.exe. Set it in Add-on Preferences.")
            return {"CANCELLED"}

        key = _safe_scene_key(context)
        actor_name = _clean_name(root.get("tt_fish_actor_name", key), key)
        root_joint_name = _clean_name("joint_%s_root" % actor_name, "joint_fish_root")
        phase_folder = _phase_folder(context.scene.tt_fish_phase)
        out_dir = os.path.join(resources_root, phase_folder, "models", "char")
        os.makedirs(out_dir, exist_ok=True)
        zero_bam = os.path.join(out_dir, "%s-zero.bam" % key)
        swim_bam = os.path.join(out_dir, "%s-swim.bam" % key)
        if self.keep_egg:
            temp_dir = None
            zero_egg = os.path.splitext(zero_bam)[0] + ".egg"
            swim_egg = os.path.splitext(swim_bam)[0] + ".egg"
        else:
            temp_dir = tempfile.mkdtemp(prefix="tt_fish_export_", dir=out_dir)
            zero_egg = os.path.join(temp_dir, "%s-zero.egg" % key)
            swim_egg = os.path.join(temp_dir, "%s-swim.egg" % key)
        try:
            warnings = _export_actor_model_egg(
                context,
                zero_egg,
                root,
                objects,
                actor_name,
                root_joint_name,
                resources_root,
                self.apply_modifiers,
            )
            _export_actor_anim_egg(
                context,
                swim_egg,
                root,
                objects,
                actor_name,
                root_joint_name,
                context.scene.render.fps,
            )
            ok_model, model_output = _run_egg2bam(egg2bam, zero_egg, zero_bam)
            ok_anim, anim_output = _run_egg2bam(egg2bam, swim_egg, swim_bam)
            if not ok_model or not ok_anim:
                print(model_output)
                print(anim_output)
                self.report({"ERROR"}, "egg2bam failed. See the Blender console for details.")
                return {"CANCELLED"}
            for warning in warnings:
                self.report({"WARNING"}, warning)
                print("Fish export warning:", warning)
            self.report({"INFO"}, "Exported %s-zero.bam and %s-swim.bam" % (key, key))
            print("Exported fish model:", zero_bam)
            print("Exported fish animation:", swim_bam)
            return {"FINISHED"}
        finally:
            if temp_dir and os.path.exists(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)


class TTFISH_OT_copy_snippets(Operator):
    bl_idname = "tt_fish.copy_snippets"
    bl_label = "Copy Code Snippets"
    bl_description = "Copy FishGlobals, localizer, and bingo snippets to the clipboard"

    def execute(self, context):
        context.window_manager.clipboard = _snippet_text(context)
        self.report({"INFO"}, "Copied fish code snippets to clipboard")
        return {"FINISHED"}


class TTFISH_PT_panel(Panel):
    bl_idname = "TTFISH_PT_panel"
    bl_label = "Fish Creator For Toontown"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Toontown Fish"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        box = layout.box()
        box.label(text="Fish")
        box.prop(scene, "tt_fish_key")
        box.prop(scene, "tt_fish_phase")
        box.prop(scene, "tt_fish_genus_id")
        box.prop(scene, "tt_fish_genus_name")
        box.prop(scene, "tt_fish_species_names")
        box.operator(TTFISH_OT_create_template.bl_idname, icon="OUTLINER_OB_ARMATURE")

        box = layout.box()
        box.label(text="Ponds and Collection")
        box.prop(scene, "tt_fish_zone_expr")
        row = box.row(align=True)
        row.prop(scene, "tt_fish_min_weight")
        row.prop(scene, "tt_fish_max_weight")
        box.prop(scene, "tt_fish_rarity")

        box = layout.box()
        box.label(text="Photo Tuning")
        row = box.row(align=True)
        row.prop(scene, "tt_fish_photo_x")
        row.prop(scene, "tt_fish_photo_y")
        row.prop(scene, "tt_fish_photo_z")
        row = box.row(align=True)
        row.prop(scene, "tt_fish_photo_scale")
        row.prop(scene, "tt_fish_photo_h")
        row.prop(scene, "tt_fish_photo_p")

        box = layout.box()
        box.label(text="Export")
        export_op = box.operator(TTFISH_OT_export_actor.bl_idname, icon="EXPORT")
        export_op.apply_modifiers = True
        export_op.keep_egg = False
        debug_op = box.operator(TTFISH_OT_export_actor.bl_idname, text="Export Fish Actor and Keep EGG", icon="FILE_TEXT")
        debug_op.apply_modifiers = True
        debug_op.keep_egg = True
        box.operator(TTFISH_OT_copy_snippets.bl_idname, icon="COPYDOWN")


classes = (
    FishCreatorPreferences,
    TTFISH_OT_create_template,
    TTFISH_OT_export_actor,
    TTFISH_OT_copy_snippets,
    TTFISH_PT_panel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.tt_fish_key = StringProperty(name="File Key", default="customFish", description="BAM filename prefix, for example rainbowGuppy")
    bpy.types.Scene.tt_fish_phase = StringProperty(name="Phase", default="4", description="Resource phase number, usually 4 for fish actors")
    bpy.types.Scene.tt_fish_genus_id = IntProperty(name="Genus ID", default=36, min=0, max=255)
    bpy.types.Scene.tt_fish_genus_name = StringProperty(name="Genus Name", default="Custom Fish")
    bpy.types.Scene.tt_fish_species_names = StringProperty(name="Species Names", default="Custom Fish", description="Comma-separated species names")
    bpy.types.Scene.tt_fish_zone_expr = StringProperty(name="Zones", default="Anywhere", description="FishGlobals zone tuple expression, such as Anywhere or TTG.ToontownCentral")
    bpy.types.Scene.tt_fish_min_weight = IntProperty(name="Min", default=1, min=1, max=255)
    bpy.types.Scene.tt_fish_max_weight = IntProperty(name="Max", default=5, min=1, max=255)
    bpy.types.Scene.tt_fish_rarity = IntProperty(name="Rarity", default=3, min=1, max=10)
    bpy.types.Scene.tt_fish_photo_x = FloatProperty(name="X", default=0.0)
    bpy.types.Scene.tt_fish_photo_y = FloatProperty(name="Y", default=0.0)
    bpy.types.Scene.tt_fish_photo_z = FloatProperty(name="Z", default=0.0)
    bpy.types.Scene.tt_fish_photo_scale = FloatProperty(name="Scale", default=0.45, min=0.01)
    bpy.types.Scene.tt_fish_photo_h = FloatProperty(name="H", default=-35.0)
    bpy.types.Scene.tt_fish_photo_p = FloatProperty(name="P", default=20.0)


def unregister():
    for attr in (
        "tt_fish_key",
        "tt_fish_phase",
        "tt_fish_genus_id",
        "tt_fish_genus_name",
        "tt_fish_species_names",
        "tt_fish_zone_expr",
        "tt_fish_min_weight",
        "tt_fish_max_weight",
        "tt_fish_rarity",
        "tt_fish_photo_x",
        "tt_fish_photo_y",
        "tt_fish_photo_z",
        "tt_fish_photo_scale",
        "tt_fish_photo_h",
        "tt_fish_photo_p",
    ):
        if hasattr(bpy.types.Scene, attr):
            delattr(bpy.types.Scene, attr)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
