bl_info = {
    "name": "Toontown BAM Exporter",
    "author": "Open Toontown local tools",
    "version": (1, 3, 0),
    "blender": (2, 92, 0),
    "location": "File > Export > Panda3D BAM (.bam)",
    "description": "Export Toontown props and classic Cog armature animations to Panda3D BAM files.",
    "category": "Import-Export",
}

import math
import os
import re
import shutil
import subprocess
import tempfile

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import AddonPreferences, Operator, Panel
from bpy_extras.io_utils import ExportHelper, ImportHelper
from mathutils import Matrix, Vector


_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_ADDON_DIR, "..", ".."))
_DEFAULT_RESOURCES_ROOT = os.path.join(_REPO_ROOT, "resources")
_DEFAULT_EGG2BAM = r"B:\Panda3D-1.11.0-x64\bin\egg2bam.exe"
_DEFAULT_BAM2EGG = r"B:\Panda3D-1.11.0-x64\bin\bam2egg.exe"
_DEFAULT_LAUNCH_ANCHOR = "TT_launch_anchor"
_DEFAULT_TARGET_ANCHOR = "TT_target_anchor"
_DEFAULT_FLOOR_TARGET = "TT_cog_floor_target"
_DEFAULT_FLOOR_GUIDE = "TT_battle_floor_guide"
_DEFAULT_AUTHORED_DISTANCE = 11.0
_DEFAULT_TOON_POINT = (0.0, -6.0, 0.0)
_DEFAULT_SUIT_POINT = (0.0, 5.0, 0.0)


def _addon_preferences(context):
    addon = context.preferences.addons.get(__name__)
    if addon:
        return addon.preferences
    return None


def _clean_name(value, fallback):
    value = value or fallback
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


def _strip_blender_suffix(name):
    return re.sub(r"\.\d{3}$", "", name or "")


def _is_fx_locator(obj):
    """Return True for invisible Blender markers that should survive export.

    Toontown/Panda code finds particles with calls like
    prop.find('**/joint_attachEmitter').  Plain Axes empties normally have no
    geometry, so mesh-only exporters drop them unless we explicitly write a
    real EGG Group for them.
    """
    if obj is None or obj.type != "EMPTY":
        return False
    name = _strip_blender_suffix(obj.name).lower()
    return name.startswith("joint_") or name.startswith("fx_")


def _is_battle_floor_guide(obj):
    return bool(obj and obj.get("tt_battle_floor_guide"))


# Blender object types that can produce polygons through to_mesh().  Curves are
# real prop geometry: a bevelled curve is the natural way to model a spring or a
# cable, and dropping them silently left holes in exported props.
_GEOMETRY_TYPES = {"MESH", "CURVE", "SURFACE", "FONT"}


def _is_exportable_geometry(obj):
    return obj is not None and obj.type in _GEOMETRY_TYPES


def _object_has_own_animation(obj):
    """True when this object carries its own keyframed transform."""
    action = getattr(getattr(obj, "animation_data", None), "action", None)
    return bool(action and action.fcurves)


def _object_visible_for_export(obj):
    if _is_battle_floor_guide(obj):
        return False
    try:
        return obj.visible_get()
    except Exception:
        return not getattr(obj, "hide_viewport", False)


def _collect_object_tree(objects):
    ordered = []
    seen = set()

    def add(obj):
        if obj is None or obj in seen:
            return
        seen.add(obj)
        ordered.append(obj)
        for child in getattr(obj, "children", []):
            add(child)

    for obj in objects:
        add(obj)
    return ordered


def _split_export_objects(objects):
    mesh_objects = [obj for obj in objects if _is_exportable_geometry(obj) and _object_visible_for_export(obj)]
    locator_objects = [obj for obj in objects if _is_fx_locator(obj) and _object_visible_for_export(obj)]
    return mesh_objects, locator_objects


def _actor_part_objects(root_object, locator_objects, mesh_objects):
    """Objects that get a skeleton joint of their own in an Actor-pair export.

    Locator Empties are always parts.  So is any other non-root object that
    carries its own keyframes: artists animate the visible pieces of a
    multi-part prop directly (a glove punching out of a hammer, springs
    stretching behind it), and a piece without a joint of its own is rigidly
    bound to the root joint -- it would freeze at its first-frame pose and just
    ride along with the whole prop.
    """
    parts = []
    seen = set()
    for obj in list(locator_objects or ()) + list(mesh_objects or ()):
        if obj is None or obj is root_object or obj in seen:
            continue
        if _is_fx_locator(obj) or _object_has_own_animation(obj):
            seen.add(obj)
            parts.append(obj)
    return parts


def _part_source_for_object(obj, part_objects):
    """Return the part this geometry belongs to: itself, or its nearest part ancestor.

    A mesh parented (directly or through other objects) under a part Empty is a
    MOVING PART of a multi-part animated prop: its vertices are skinned to that
    part's skeleton joint instead of the root joint, so the -chan file can move
    it independently (e.g. a garden sprinkler head spinning while the base stays
    still on the root joint).  An animated mesh or curve is its own part.
    """
    parts = set(part_objects)
    node = obj
    while node is not None:
        if node in parts:
            return node
        node = node.parent
    return None


def _append_locator_group(lines, indent, obj, matrix):
    """Write an Empty as a searchable Panda node for a STATIC (non-actor) prop.

    Preserve the full authored matrix, not only translation.  Directional FX
    uses the locator axes, and hand-fit baking may rotate both the prop and its
    emitter around the hand origin.  The <DCS> { net } flag is also essential:
    without it, egg2bam/Panda may flatten this geometry-free marker away and
    NodePath.find('**/joint_attachEmitter') then returns nothing.  (Animated
    actor props use _append_locator_joint instead.)
    """
    name = _clean_name(_strip_blender_suffix(obj.name), "fx_locator")
    lines.append("%s<Group> %s {" % (indent, name))
    lines.append("%s  <DCS> { net }" % indent)
    lines.append("%s  <Transform> {" % indent)
    lines.extend(_matrix4_lines(indent + "    ", matrix))
    lines.append("%s  }" % indent)
    lines.append("%s}" % indent)


def _append_anim_values(lines, indent, channel, values):
    if len(values) == 1:
        lines.append("%s<S$Anim> %s { <V> { %s } }" % (indent, channel, _fmt(values[0])))
        return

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


def _identity_matrix4_lines(indent):
    return [
        "%s<Matrix4> {" % indent,
        "%s  1 0 0 0" % indent,
        "%s  0 1 0 0" % indent,
        "%s  0 0 1 0" % indent,
        "%s  0 0 0 1" % indent,
        "%s}" % indent,
    ]


def _append_vertex_ref_block(lines, indent, indices, pool_name):
    """Assign a rigid prop mesh to a Character joint.

    Panda Actor animations only deform/move geometry that is actually bound to
    a <Joint>.  A same-named <Group> with <DCS> can survive flattening and is
    useful for locator nodes, but it does not make the prop body follow a root
    joint translation.  This block is what makes a one-joint animated prop fly
    when its -chan file animates the root joint.
    """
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


def _matrix4_lines(indent, matrix):
    """Write a mathutils.Matrix as a Panda EGG <Matrix4>.

    Panda uses the row-vector convention (point * M) with the translation in the
    LAST ROW, which is the transpose of Blender's column-major matrix.  Each EGG
    row is therefore a column of the Blender matrix: egg_row[i] = matrix[*][i].
    """
    out = ["%s<Matrix4> {" % indent]
    for i in range(4):
        row = (matrix[0][i], matrix[1][i], matrix[2][i], matrix[3][i])
        out.append("%s  %s" % (indent, _fmt_list(row)))
    out.append("%s}" % indent)
    return out


def _append_locator_joint(lines, indent, obj, matrix, vertex_refs=None):
    """Write an FX Empty as a real <Joint> for an ANIMATED actor prop.

    Actor-pair exports animate these locator joints directly in the -chan file.
    That is more reliable than making them passive children of the animated root:
    the prop root may be converted into battle-stage space, and a static child
    offset can drift from the authored Blender marker after Panda applies Actor
    joint transforms.  A named skeleton joint still lets battle code use
    Actor.exposeJoint('joint_attachEmitter'), but the channel now owns the exact
    marker motion.

    When vertex_refs is given (list of (pool_name, indices)), the joint is a
    MOVING PART joint: mesh geometry authored in the Empty's local space is
    rigid-bound to it, so the -chan channel carries that part around (rotating
    sprinkler heads, cake flames, and other two-part props).  The joint rest
    pose stays identity because the channel owns the full transform; the
    vertices are therefore written in the Empty's local space by the caller.
    """
    name = _clean_name(_strip_blender_suffix(obj.name), "joint_attachEmitter")
    matrix_lines = _matrix4_lines(indent + "    ", matrix)
    lines.append("%s<Joint> %s {" % (indent, name))
    lines.append("%s  <Transform> {" % indent)
    lines.extend(matrix_lines)
    lines.append("%s  }" % indent)
    # Panda character binding uses <DefaultPose> as the rest pose; TNT's emitter
    # joint carries it too.  Writing it (identical to the transform) keeps the
    # emitter's authored orientation, so directional particle emission is right.
    lines.append("%s  <DefaultPose> {" % indent)
    lines.extend(matrix_lines)
    lines.append("%s  }" % indent)
    for pool_name, indices in vertex_refs or ():
        _append_vertex_ref_block(lines, indent + "  ", indices, pool_name)
    lines.append("%s}" % indent)


def _append_locator_dcs_group(lines, indent, obj, matrix):
    """Write an FX Empty as a TNT-style DCS node for an animated rigid prop.

    Toontown's TNT does not rely on Actor.exposeJoint() at runtime.  Its
    joint_attachEmitter exists as a <Group> with <DCS> { net }, and Panda binds
    that node to the same-named skeleton joint.  That gives MovieTrap a normal
    scene NodePath from find('**/joint_attachEmitter'), which is safer to parent
    particles to than an exposed CharacterJoint when the Actor is cleaned up.
    """
    name = _clean_name(_strip_blender_suffix(obj.name), "joint_attachEmitter")
    matrix_lines = _matrix4_lines(indent + "    ", matrix)
    lines.append("%s<Group> %s {" % (indent, name))
    lines.append("%s  <DCS> { net }" % indent)
    lines.append("%s  <Transform> {" % indent)
    lines.extend(matrix_lines)
    lines.append("%s  }" % indent)
    lines.append("%s}" % indent)


def _find_egg2bam(explicit_path):
    candidates = []
    if explicit_path:
        candidates.append(bpy.path.abspath(explicit_path))
    from_path = shutil.which("egg2bam") or shutil.which("egg2bam.exe")
    if from_path:
        candidates.append(from_path)
    candidates.append(_DEFAULT_EGG2BAM)

    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return None


def _find_bam2egg(explicit_path):
    candidates = []
    if explicit_path:
        candidates.append(bpy.path.abspath(explicit_path))
    from_path = shutil.which("bam2egg") or shutil.which("bam2egg.exe")
    if from_path:
        candidates.append(from_path)
    candidates.append(_DEFAULT_BAM2EGG)

    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return None


def _run_bam2egg(bam2egg, bam_path, egg_path):
    commands = [
        [bam2egg, "-o", egg_path, bam_path],
        [bam2egg, bam_path, egg_path],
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
        if result.returncode == 0 and os.path.exists(egg_path):
            return True, "\n".join(outputs)
    return False, "\n".join(outputs)


def _operator_import_egg(filepath):
    if hasattr(bpy.ops, "import_scene") and hasattr(bpy.ops.import_scene, "egg"):
        kwargs = {"filepath": filepath}
        try:
            result = bpy.ops.import_scene.egg(**kwargs)
        except TypeError:
            result = bpy.ops.import_scene.egg(filepath=filepath)
        return "FINISHED" in result
    return False


def _import_egg_objects(filepath):
    before = set(bpy.data.objects)
    if not _operator_import_egg(filepath):
        raise RuntimeError("Could not import EGG. Enable a Blender EGG importer add-on first.")
    after = set(bpy.data.objects)
    return [obj for obj in after - before]


def _resources_root_from_asset_path(asset_path):
    current = os.path.abspath(asset_path)
    if os.path.isfile(current):
        current = os.path.dirname(current)
    while current and os.path.dirname(current) != current:
        if re.match(r"^phase_[0-9.]+$", os.path.basename(current), re.IGNORECASE):
            return os.path.dirname(current)
        current = os.path.dirname(current)
    return None


def _resolve_imported_egg_texture_paths(egg_path, source_dir, resources_root):
    """Make BAM texture references readable from bam2egg's temporary folder."""
    with open(egg_path, "r", encoding="utf-8") as handle:
        egg_text = handle.read()

    source_dir = os.path.abspath(source_dir)
    inferred_root = _resources_root_from_asset_path(source_dir)
    configured_root = os.path.abspath(bpy.path.abspath(resources_root or _DEFAULT_RESOURCES_ROOT))
    resource_roots = [root for root in (inferred_root, configured_root) if root]

    def replace_texture_path(match):
        texture_path = match.group(2).replace("/", os.sep)
        if os.path.isabs(texture_path):
            return match.group(1) + match.group(2) + match.group(3)

        candidates = [os.path.join(root, texture_path) for root in resource_roots]
        candidates.append(os.path.join(source_dir, texture_path))
        for candidate in candidates:
            candidate = os.path.abspath(candidate)
            if os.path.isfile(candidate):
                return match.group(1) + candidate.replace("\\", "/") + match.group(3)
        return match.group(1) + match.group(2) + match.group(3)

    resolved_text = re.sub(
        r'(<Texture>\s+[^\s{]+\s*\{\s*")([^"]+)(")',
        replace_texture_path,
        egg_text,
    )
    if resolved_text != egg_text:
        with open(egg_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(resolved_text)


def _import_bam_objects(bam2egg, filepath, resources_root=None):
    filepath = bpy.path.abspath(filepath)
    if not os.path.exists(filepath):
        raise RuntimeError("Prop file does not exist: %s" % filepath)

    if filepath.lower().endswith(".egg"):
        return _import_egg_objects(filepath)

    temp_dir = tempfile.mkdtemp(prefix="toontown_prop_import_")
    try:
        egg_path = os.path.join(temp_dir, os.path.splitext(os.path.basename(filepath))[0] + ".egg")
        ok, output = _run_bam2egg(bam2egg, filepath, egg_path)
        if not ok:
            raise RuntimeError("bam2egg failed for %s:\n%s" % (filepath, output))
        _resolve_imported_egg_texture_paths(
            egg_path,
            os.path.dirname(filepath),
            resources_root,
        )
        return _import_egg_objects(egg_path)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _root_objects(objects):
    object_set = set(objects)
    return [obj for obj in objects if obj.parent not in object_set]


def _make_empty(context, name, location=(0.0, 0.0, 0.0), display_type="PLAIN_AXES", display_size=1.0):
    empty = bpy.data.objects.new(name, None)
    empty.empty_display_type = display_type
    empty.empty_display_size = display_size
    empty.location = location
    context.collection.objects.link(empty)
    return empty


def _force_anchor_world_transform(obj, location, display_type=None, display_size=None):
    if not obj:
        return
    if display_type:
        obj.empty_display_type = display_type
    if display_size is not None:
        obj.empty_display_size = display_size
    obj.parent = None
    obj.parent_type = "OBJECT"
    obj.parent_bone = ""
    try:
        obj.matrix_parent_inverse = Matrix.Identity(4)
    except Exception:
        pass
    obj.rotation_mode = "XYZ"
    obj.location = tuple(location)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    for attr, value in (
        ("delta_location", (0.0, 0.0, 0.0)),
        ("delta_rotation_euler", (0.0, 0.0, 0.0)),
        ("delta_rotation_quaternion", (1.0, 0.0, 0.0, 0.0)),
        ("delta_scale", (1.0, 1.0, 1.0)),
    ):
        if hasattr(obj, attr):
            try:
                setattr(obj, attr, value)
            except Exception:
                pass
    obj.matrix_world = Matrix.Translation(Vector(location))


def _update_mesh_geometry(mesh, verts, faces):
    if hasattr(mesh, "clear_geometry"):
        mesh.clear_geometry()
    else:
        mesh.vertices.clear()
        mesh.edges.clear()
        mesh.polygons.clear()
    mesh.from_pydata(verts, [], faces)
    mesh.update()


def _create_or_update_floor_guide(context, launch, target):
    if not launch or not target:
        return None, None
    launch_pos = launch.matrix_world.to_translation()
    target_pos = target.matrix_world.to_translation()
    floor_pos = Vector((target_pos.x, target_pos.y, 0.0))

    floor_target = bpy.data.objects.get(_DEFAULT_FLOOR_TARGET)
    if floor_target is None:
        floor_target = _make_empty(
            context,
            _DEFAULT_FLOOR_TARGET,
            location=tuple(floor_pos),
            display_type="CIRCLE",
            display_size=1.25,
        )
    _force_anchor_world_transform(floor_target, floor_pos, display_type="CIRCLE", display_size=1.25)
    floor_target["tt_battle_floor_guide"] = "cog_floor_target"
    floor_target["tt_battle_stage_anchor"] = "floor_target"
    floor_target["tt_battle_stage_point"] = "suit_floor_1v1"
    floor_target["tt_battle_stage_world_point"] = tuple(float(v) for v in floor_pos)
    floor_target.show_name = True

    guide = bpy.data.objects.get(_DEFAULT_FLOOR_GUIDE)
    if guide is not None and guide.type != "MESH" and guide.get("tt_battle_floor_guide"):
        bpy.data.objects.remove(guide, do_unlink=True)
        guide = None
    if guide is None:
        mesh = bpy.data.meshes.new(_DEFAULT_FLOOR_GUIDE + "_mesh")
        guide = bpy.data.objects.new(_DEFAULT_FLOOR_GUIDE, mesh)
        context.collection.objects.link(guide)

    forward = Vector((target_pos.x - launch_pos.x, target_pos.y - launch_pos.y, 0.0))
    if forward.length <= 0.0001:
        forward = Vector((0.0, 1.0, 0.0))
    else:
        forward.normalize()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    start = Vector((launch_pos.x, launch_pos.y, 0.0)) - forward
    end = floor_pos + forward
    half_width = 4.0
    verts = [
        tuple(start - right * half_width),
        tuple(start + right * half_width),
        tuple(end + right * half_width),
        tuple(end - right * half_width),
    ]
    _update_mesh_geometry(guide.data, verts, [(0, 1, 2, 3)])
    guide["tt_battle_floor_guide"] = "floor_plane"
    guide.hide_render = True
    guide.hide_select = True
    guide.show_in_front = True
    guide.display_type = "WIRE"
    guide.location = (0.0, 0.0, 0.0)
    guide.rotation_euler = (0.0, 0.0, 0.0)
    guide.scale = (1.0, 1.0, 1.0)
    return floor_target, guide


def _wrap_prop_in_root_empty(context, objects, actor_name):
    root = _make_empty(context, "%s_root" % actor_name, display_type="ARROWS", display_size=1.25)
    root["tt_prop_actor_name"] = actor_name
    root["tt_prop_export_root"] = True
    for obj in _root_objects(objects):
        obj.parent = root
        obj.matrix_parent_inverse = root.matrix_world.inverted_safe()
    return root


def _select_objects(context, objects, active=None):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    if active:
        active.select_set(True)
        context.view_layer.objects.active = active


def _path_for_egg(path, resources_root):
    path = bpy.path.abspath(path)
    if not path:
        return None
    path = os.path.abspath(path)
    resources_root = bpy.path.abspath(resources_root or _DEFAULT_RESOURCES_ROOT)
    resources_root = os.path.abspath(resources_root) if resources_root else ""
    if resources_root:
        try:
            path_cmp = os.path.normcase(path)
            resources_root_cmp = os.path.normcase(resources_root)
            if os.path.commonpath([path_cmp, resources_root_cmp]) == resources_root_cmp:
                return os.path.relpath(path, resources_root).replace("\\", "/")
        except ValueError:
            pass
    return path.replace("\\", "/")


def _image_from_material(material):
    if not material:
        return None

    if material.use_nodes and material.node_tree:
        nodes = material.node_tree.nodes
        principled = None
        for node in nodes:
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

        for node in nodes:
            if node.type == "TEX_IMAGE" and node.image:
                return node.image

    return None


def _texture_key_from_image(image):
    if not image or not image.filepath:
        return None
    return os.path.normcase(os.path.abspath(bpy.path.abspath(image.filepath)))


def _material_color(material):
    if material:
        if material.use_nodes and material.node_tree:
            for node in material.node_tree.nodes:
                if node.type != "BSDF_PRINCIPLED":
                    continue
                base_color = node.inputs.get("Base Color")
                alpha = node.inputs.get("Alpha")
                if base_color:
                    color = base_color.default_value
                    a = color[3] if len(color) > 3 else material.diffuse_color[3]
                    if alpha:
                        try:
                            a = alpha.default_value
                        except Exception:
                            pass
                    return (color[0], color[1], color[2], a)
        color = material.diffuse_color
        return (color[0], color[1], color[2], color[3])
    return (1.0, 1.0, 1.0, 1.0)


def _vertex_rgba(vcol_layer, loop_index, material, material_col, material_is_white):
    if vcol_layer:
        col = vcol_layer[loop_index].color
        vertex_col = (col[0], col[1], col[2], col[3])
        if material is None:
            return vertex_col
        vertex_is_white = all(abs(vertex_col[i] - 1.0) < 0.0001 for i in range(3))
        if material_is_white and not vertex_is_white:
            return vertex_col
    return material_col


_DEFAULT_SLOT_INFO = (None, "mat_default", None, (1.0, 1.0, 1.0, 1.0), True)


def _material_slot_infos(mesh, material_refs, texture_refs, default_mat):
    """Precompute per-material-slot export data once per mesh.

    The old exporter walked each material's node tree for every triangle (and
    again for every loop vertex through _material_color), which made high-poly
    exports freeze for minutes.
    """
    infos = []
    for material in mesh.materials:
        mat_ref = default_mat
        tex_ref = None
        color = (1.0, 1.0, 1.0, 1.0)
        if material:
            mat_ref = material_refs.get(material.name, default_mat)
            image = _image_from_material(material)
            if image and image.filepath:
                tex_ref = texture_refs.get(_texture_key_from_image(image))
            color = _material_color(material)
        is_white = all(abs(color[i] - 1.0) < 0.0001 for i in range(3))
        infos.append((material, mat_ref, tex_ref, color, is_white))
    return infos


def _collect_mesh_objects(context, use_selection):
    if use_selection:
        objects = _collect_object_tree(context.selected_objects)
    else:
        objects = context.scene.objects
    return [
        obj for obj in objects
        if (_is_exportable_geometry(obj) or _is_fx_locator(obj)) and _object_visible_for_export(obj)
    ]


def _write_materials_and_textures(lines, objects, resources_root):
    material_refs = {}
    texture_refs = {}
    warnings = []

    for obj in objects:
        if not _is_exportable_geometry(obj):
            continue
        for slot_index, material in enumerate(obj.data.materials):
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
                    tex_key = image_path
                    if tex_key not in texture_refs:
                        tex_ref = _clean_name("tex_%s" % os.path.splitext(os.path.basename(image_path))[0], "tex")
                        texture_refs[tex_key] = tex_ref
                        egg_path = _path_for_egg(image_path, resources_root)
                        lines.append("<Texture> %s { \"%s\" }" % (tex_ref, _quote_path(egg_path)))
                else:
                    warnings.append(
                        "%s material %s uses missing image: %s" %
                        (obj.name, material.name, image_path)
                    )
            elif image:
                warnings.append(
                    "%s material %s uses an unsaved or packed image; save it as a PNG first." %
                    (obj.name, material.name)
                )

    return material_refs, texture_refs, warnings


def _mesh_to_egg(context, obj, depsgraph, apply_modifiers):
    eval_obj = obj.evaluated_get(depsgraph) if apply_modifiers else obj
    mesh = eval_obj.to_mesh()
    mesh.calc_loop_triangles()
    try:
        mesh.calc_normals_split()
    except Exception:
        pass
    return eval_obj, mesh


def _export_egg(context, filepath, objects, resources_root, apply_modifiers):
    depsgraph = context.evaluated_depsgraph_get()
    mesh_objects, locator_objects = _split_export_objects(objects)
    lines = []
    warnings = []
    lines.append("<CoordinateSystem> { Z-Up }")
    lines.append("")

    material_refs, texture_refs, material_warnings = _write_materials_and_textures(
        lines, mesh_objects, resources_root
    )
    warnings.extend(material_warnings)
    if len(lines) > 2:
        lines.append("")

    default_mat = "mat_default"
    lines.append("<Material> %s {" % default_mat)
    lines.append("  <Scalar> diffr { 1 }")
    lines.append("  <Scalar> diffg { 1 }")
    lines.append("  <Scalar> diffb { 1 }")
    lines.append("  <Scalar> diffa { 1 }")
    lines.append("}")
    lines.append("")

    for obj_index, obj in enumerate(mesh_objects):
        eval_obj, mesh = _mesh_to_egg(context, obj, depsgraph, apply_modifiers)
        uv_layer = mesh.uv_layers.active.data if mesh.uv_layers.active else None
        vcol_layer = mesh.vertex_colors.active.data if mesh.vertex_colors.active else None
        world = obj.matrix_world
        normal_matrix = world.to_3x3().inverted().transposed()
        pool_name = _clean_name("%s_pool_%d" % (obj.name, obj_index), "mesh_pool")
        group_name = _clean_name(obj.name, "mesh")

        slot_infos = _material_slot_infos(mesh, material_refs, texture_refs, default_mat)
        loops = mesh.loops
        vertices = mesh.vertices
        fmt = _fmt

        vertex_lines = []
        polygon_lines = []
        # Reuse identical loop vertices (same source vertex, normal, UV and
        # color) instead of writing three fresh vertices per triangle.  Smooth
        # high-poly meshes shrink ~6x, which also keeps egg2bam fast.
        vertex_cache = {}
        vertex_index = 0
        tri_total = len(mesh.loop_triangles)
        print("BAM export: %s (%d triangles)" % (obj.name, tri_total))

        for tri_number, tri in enumerate(mesh.loop_triangles):
            if tri_number and tri_number % 50000 == 0:
                print("BAM export: %s %d/%d triangles" % (obj.name, tri_number, tri_total))
            if 0 <= tri.material_index < len(slot_infos):
                material, mat_ref, tex_ref, material_col, material_is_white = slot_infos[tri.material_index]
            else:
                material, mat_ref, tex_ref, material_col, material_is_white = _DEFAULT_SLOT_INFO

            tri_indices = []
            for loop_index in tri.loops:
                loop = loops[loop_index]
                normal = normal_matrix @ loop.normal
                normal.normalize()
                normal_str = "%s %s %s" % (fmt(normal.x), fmt(normal.y), fmt(normal.z))
                uv_str = None
                if uv_layer:
                    uv = uv_layer[loop_index].uv
                    uv_str = "%s %s" % (fmt(uv.x), fmt(uv.y))
                col = _vertex_rgba(vcol_layer, loop_index, material, material_col, material_is_white)
                rgba_str = "%s %s %s %s" % (fmt(col[0]), fmt(col[1]), fmt(col[2]), fmt(col[3]))
                key = (loop.vertex_index, normal_str, uv_str, rgba_str)
                index = vertex_cache.get(key)
                if index is None:
                    index = vertex_index
                    vertex_cache[key] = index
                    vertex_index += 1
                    co = world @ vertices[loop.vertex_index].co
                    vertex_lines.append("    <Vertex> %d {" % index)
                    vertex_lines.append(
                        "      %s %s %s" % (fmt(co.x), fmt(co.y), fmt(co.z))
                    )
                    vertex_lines.append("      <Normal> { %s }" % normal_str)
                    if uv_str is not None:
                        vertex_lines.append("      <UV> { %s }" % uv_str)
                    vertex_lines.append("      <RGBA> { %s }" % rgba_str)
                    vertex_lines.append("    }")
                tri_indices.append(index)

            polygon_lines.append("  <Polygon> {")
            polygon_lines.append("    <MRef> { %s }" % mat_ref)
            if tex_ref:
                polygon_lines.append("    <TRef> { %s }" % tex_ref)
            polygon_lines.append(
                "    <VertexRef> { %s <Ref> { %s } }" %
                (" ".join(str(index) for index in tri_indices), pool_name)
            )
            polygon_lines.append("  }")

        lines.append("<Group> %s {" % group_name)
        lines.append("  <VertexPool> %s {" % pool_name)
        lines.extend(vertex_lines)
        lines.append("  }")
        lines.extend(polygon_lines)
        lines.append("}")
        lines.append("")

        eval_obj.to_mesh_clear()

    for locator in locator_objects:
        _append_locator_group(lines, "", locator, locator.matrix_world)
        lines.append("")

    with open(filepath, "w", encoding="utf-8", newline="\n") as egg_file:
        egg_file.write("\n".join(lines))

    return warnings


def _export_actor_model_egg(context, filepath, objects, root_object, actor_name, root_joint_name, resources_root, apply_modifiers):
    depsgraph = context.evaluated_depsgraph_get()
    root_matrix = root_object.matrix_world.copy()
    root_inverse = root_matrix.inverted_safe()
    mesh_objects, locator_objects = _split_export_objects(objects)
    lines = []
    warnings = []
    lines.append("<CoordinateSystem> { Z-Up }")
    lines.append("")

    material_refs, texture_refs, material_warnings = _write_materials_and_textures(
        lines, mesh_objects, resources_root
    )
    warnings.extend(material_warnings)
    if len(lines) > 2:
        lines.append("")

    default_mat = "mat_default"
    lines.append("<Material> %s {" % default_mat)
    lines.append("  <Scalar> diffr { 1 }")
    lines.append("  <Scalar> diffg { 1 }")
    lines.append("  <Scalar> diffb { 1 }")
    lines.append("  <Scalar> diffa { 1 }")
    lines.append("}")
    lines.append("")

    # Whole-prop flight needs the visible mesh rigidly bound to the animated
    # root <Joint>.  The earlier DCS-only TNT-style body group exported a valid
    # Actor and kept joint_attachEmitter findable, but the rocket body itself was
    # not skinned to the animated joint, so ActorInterval played while the model
    # sat still.  TNT can get away with mostly static body geometry because its
    # animation only wiggles a fuse/marker; a flying prop cannot.
    #
    # Keep TNT's safe searchable locator idea, but put locator DCS groups under
    # the animated root joint.  The body mesh is assigned to root_joint_name with
    # <VertexRef>, so any prop exported through Actor Pair can move/rotate as a
    # rigid one-joint Actor.
    part_objects = _actor_part_objects(root_object, locator_objects, mesh_objects)
    group_lines = []
    group_lines.append("<Group> %s {" % actor_name)
    group_lines.append("  <Dart> { structured }")
    root_joint_vertex_refs = []
    part_vertex_refs = {}
    total_vertices = 0

    for obj_index, obj in enumerate(mesh_objects):
        eval_obj, mesh = _mesh_to_egg(context, obj, depsgraph, apply_modifiers)
        uv_layer = mesh.uv_layers.active.data if mesh.uv_layers.active else None
        vcol_layer = mesh.vertex_colors.active.data if mesh.vertex_colors.active else None
        # A moving part (a joint_*/fx_* Empty, or any animated child object) owns
        # its own joint: that joint's rest pose is identity and the -chan channel
        # owns the full part transform, so the vertices must be written in the
        # part's LOCAL space.  Root-joint meshes stay in prop-root space.
        part_source = _part_source_for_object(obj, part_objects)
        if part_source is not None:
            local_matrix = part_source.matrix_world.inverted_safe() @ obj.matrix_world
        else:
            local_matrix = root_inverse @ obj.matrix_world
        normal_matrix = local_matrix.to_3x3().inverted_safe().transposed()
        pool_name = _clean_name("%s_pool_%d" % (obj.name, obj_index), "mesh_pool")

        slot_infos = _material_slot_infos(mesh, material_refs, texture_refs, default_mat)
        loops = mesh.loops
        vertices = mesh.vertices
        fmt = _fmt

        vertex_lines = []
        vertex_cache = {}
        vertex_index = 0
        tri_total = len(mesh.loop_triangles)
        print("BAM actor export: %s (%d triangles)" % (obj.name, tri_total))

        for tri_number, tri in enumerate(mesh.loop_triangles):
            if tri_number and tri_number % 50000 == 0:
                print("BAM actor export: %s %d/%d triangles" % (obj.name, tri_number, tri_total))
            if 0 <= tri.material_index < len(slot_infos):
                material, mat_ref, tex_ref, material_col, material_is_white = slot_infos[tri.material_index]
            else:
                material, mat_ref, tex_ref, material_col, material_is_white = _DEFAULT_SLOT_INFO

            tri_indices = []
            for loop_index in tri.loops:
                loop = loops[loop_index]
                normal = normal_matrix @ loop.normal
                normal.normalize()
                normal_str = "%s %s %s" % (fmt(normal.x), fmt(normal.y), fmt(normal.z))
                uv_str = None
                if uv_layer:
                    uv = uv_layer[loop_index].uv
                    uv_str = "%s %s" % (fmt(uv.x), fmt(uv.y))
                col = _vertex_rgba(vcol_layer, loop_index, material, material_col, material_is_white)
                rgba_str = "%s %s %s %s" % (fmt(col[0]), fmt(col[1]), fmt(col[2]), fmt(col[3]))
                key = (loop.vertex_index, normal_str, uv_str, rgba_str)
                index = vertex_cache.get(key)
                if index is None:
                    index = vertex_index
                    vertex_cache[key] = index
                    vertex_index += 1
                    co = local_matrix @ vertices[loop.vertex_index].co
                    vertex_lines.append("  <Vertex> %d {" % index)
                    vertex_lines.append(
                        "    %s %s %s" % (fmt(co.x), fmt(co.y), fmt(co.z))
                    )
                    vertex_lines.append("    <Normal> { %s }" % normal_str)
                    if uv_str is not None:
                        vertex_lines.append("    <UV> { %s }" % uv_str)
                    vertex_lines.append("    <RGBA> { %s }" % rgba_str)
                    vertex_lines.append("  }")
                tri_indices.append(index)

            group_lines.append("  <Polygon> {")
            group_lines.append("    <MRef> { %s }" % mat_ref)
            if tex_ref:
                group_lines.append("    <TRef> { %s }" % tex_ref)
            group_lines.append(
                "    <VertexRef> { %s <Ref> { %s } }" %
                (" ".join(str(index) for index in tri_indices), pool_name)
            )
            group_lines.append("  }")

        lines.append("<VertexPool> %s {" % pool_name)
        lines.extend(vertex_lines)
        lines.append("}")
        lines.append("")
        if vertex_index:
            if part_source is not None:
                part_vertex_refs.setdefault(part_source.name, []).append(
                    (pool_name, list(range(vertex_index)))
                )
            else:
                root_joint_vertex_refs.append((pool_name, list(range(vertex_index))))
            total_vertices += vertex_index

        eval_obj.to_mesh_clear()

    if total_vertices > 10000:
        warnings.append(
            "Animated prop %s exports %d vertices across %d joint(s). Actor props are CPU-skinned; keep them low-poly to avoid choppy prop-only playback." %
            (actor_name, total_vertices, len(part_objects) + 1)
        )

    group_lines.append("  <Joint> %s {" % root_joint_name)
    group_lines.append("    <Transform> {")
    group_lines.extend(_identity_matrix4_lines("      "))
    group_lines.append("    }")
    group_lines.append("    <DefaultPose> {")
    group_lines.extend(_identity_matrix4_lines("      "))
    group_lines.append("    }")
    for pool_name, indices in root_joint_vertex_refs:
        _append_vertex_ref_block(group_lines, "    ", indices, pool_name)
    group_lines.append("  }")
    for part in part_objects:
        _append_locator_joint(
            group_lines,
            "  ",
            part,
            Matrix.Identity(4),
            vertex_refs=part_vertex_refs.get(part.name),
        )
    group_lines.append("}")
    lines.extend(group_lines)

    with open(filepath, "w", encoding="utf-8", newline="\n") as egg_file:
        egg_file.write("\n".join(lines))

    return warnings

def _frame_range(scene, use_scene_range, frame_start, frame_end, frame_step):
    start = int(scene.frame_start if use_scene_range else frame_start)
    end = int(scene.frame_end if use_scene_range else frame_end)
    if end < start:
        start, end = end, start
    step = max(1, int(frame_step))
    return list(range(start, end + 1, step))


def _stage_basis_matrix(launch_object, target_object, origin=None, direction_origin=None):
    if origin is None:
        origin = launch_object.matrix_world.to_translation()
    if direction_origin is None:
        direction_origin = launch_object.matrix_world.to_translation()
    target = target_object.matrix_world.to_translation()
    direction_origin = Vector(direction_origin)
    forward = Vector((target.x - direction_origin.x, target.y - direction_origin.y, 0.0))
    if forward.length <= 0.0001:
        raise RuntimeError("Launch and target anchors are in the same place.")
    y_axis = forward.normalized()
    up = Vector((0.0, 0.0, 1.0))
    if abs(y_axis.dot(up)) > 0.98:
        up = Vector((1.0, 0.0, 0.0))
    x_axis = y_axis.cross(up).normalized()
    z_axis = x_axis.cross(y_axis).normalized()
    return Matrix((
        (x_axis.x, y_axis.x, z_axis.x, origin.x),
        (x_axis.y, y_axis.y, z_axis.y, origin.y),
        (x_axis.z, y_axis.z, z_axis.z, origin.z),
        (0.0, 0.0, 0.0, 1.0),
    ))


def _matrix_to_panda_hpr(matrix):
    """Convert a Blender rotation matrix into Panda3D H/P/R degrees."""
    sp = max(-1.0, min(1.0, matrix[2][1]))
    p = math.asin(sp)
    if abs(sp) < 0.9999:
        h = math.atan2(-matrix[0][1], matrix[1][1])
        r = math.atan2(-matrix[2][0], matrix[2][2])
    else:
        h = math.atan2(matrix[1][0], matrix[0][0])
        r = 0.0
    return math.degrees(h), math.degrees(p), math.degrees(r)


def _actor_channel_basis(context, root_object, frames, launch_object=None, target_object=None):
    scene = context.scene
    scene.frame_set(frames[0])
    context.view_layer.update()
    start_matrix = root_object.matrix_world.copy()
    start_translation = start_matrix.to_translation()
    if launch_object and target_object:
        # Full-authored battle props are played under a runtime flight parent
        # placed at the prop's actual frame-1 release point.  The movie code
        # aims that parent from the release point to the Cog, not from the Toon
        # root anchor to the Cog.  Build the channel in that same basis so a
        # path authored from the hand to the Cog floor lands on the floor in
        # game instead of being pulled into the Toon-root lane.
        basis = _stage_basis_matrix(
            launch_object,
            target_object,
            origin=start_translation,
            direction_origin=start_translation,
        )
        return basis.inverted_safe(), basis.inverted_safe()

    # Without anchors, keep the old relative-root behavior.  This makes generic
    # animated props start at identity while still moving in world axes from
    # their first sampled position.
    return Matrix.Translation(-start_translation), start_matrix.inverted_safe()


def _sample_actor_object_channels(context, obj, frames, translation_inverse, transform_inverse):
    scene = context.scene
    channels = {
        "i": [],
        "j": [],
        "k": [],
        "h": [],
        "p": [],
        "r": [],
        "x": [],
        "y": [],
        "z": [],
    }
    for frame in frames:
        scene.frame_set(frame)
        context.view_layer.update()
        loc = (translation_inverse @ obj.matrix_world).to_translation()
        transform_relative = transform_inverse @ obj.matrix_world
        # Keep scale as a first-class Actor channel.  With battle-stage anchors
        # this is the scale in the runtime flight-parent space; without anchors
        # it remains relative to the first sampled pose.
        _rel_loc, rel_rot, rel_scale = transform_relative.decompose()
        h, p, r = _matrix_to_panda_hpr(rel_rot.to_matrix())
        channels["i"].append(rel_scale.x)
        channels["j"].append(rel_scale.y)
        channels["k"].append(rel_scale.z)
        channels["h"].append(h)
        channels["p"].append(p)
        channels["r"].append(r)
        channels["x"].append(loc.x)
        channels["y"].append(loc.y)
        channels["z"].append(loc.z)

    return channels


def _sample_actor_root_channels(context, root_object, frames, launch_object=None, target_object=None, authored_distance=_DEFAULT_AUTHORED_DISTANCE):
    translation_inverse, transform_inverse = _actor_channel_basis(
        context,
        root_object,
        frames,
        launch_object=launch_object,
        target_object=target_object,
    )
    return _sample_actor_object_channels(context, root_object, frames, translation_inverse, transform_inverse)


def _evaluated_mesh_world_min_z(context, mesh_objects):
    """Return the lowest evaluated mesh point in Blender world space.

    Actor channels animate an object's origin, but props such as a flat letter
    rarely have their origin on the visible bottom.  Sampling evaluated bound
    boxes makes floor protection follow the exported geometry (including
    object transforms and modifiers), rather than assuming root Z == floor Z.
    """
    depsgraph = context.evaluated_depsgraph_get()
    lowest = None
    for obj in mesh_objects or ():
        if not obj or obj.type != "MESH" or not _object_visible_for_export(obj):
            continue
        try:
            evaluated = obj.evaluated_get(depsgraph)
            matrix = evaluated.matrix_world
            corners = evaluated.bound_box
        except Exception:
            evaluated = obj
            matrix = obj.matrix_world
            corners = obj.bound_box
        for corner in corners:
            z = (matrix @ Vector(corner)).z
            if lowest is None or z < lowest:
                lowest = z
    return lowest


def _sample_actor_floor_corrections(context, mesh_objects, frames, floor_z, clearance):
    """Measure the upward channel correction needed on every sampled frame."""
    corrections = []
    protected_z = float(floor_z) + max(float(clearance), 0.0)
    for frame in frames:
        context.scene.frame_set(frame)
        context.view_layer.update()
        lowest = _evaluated_mesh_world_min_z(context, mesh_objects)
        corrections.append(max(0.0, protected_z - lowest) if lowest is not None else 0.0)
    return corrections


def _export_actor_anim_egg(context, filepath, root_object, actor_name, root_joint_name, frames, fps, launch_object=None, target_object=None, authored_distance=_DEFAULT_AUTHORED_DISTANCE, locator_objects=None, mesh_objects=None, prevent_floor_penetration=True, floor_object=None, floor_clearance=0.02):
    translation_inverse, transform_inverse = _actor_channel_basis(
        context,
        root_object,
        frames,
        launch_object=launch_object,
        target_object=target_object,
    )
    channels = _sample_actor_object_channels(context, root_object, frames, translation_inverse, transform_inverse)
    # Same rule as the -mod file, so every joint written there gets a channel.
    part_objects = _actor_part_objects(root_object, locator_objects, mesh_objects)
    locator_channels = []
    for part in part_objects:
        name = _clean_name(_strip_blender_suffix(part.name), "joint_attachEmitter")
        locator_channels.append((name, _sample_actor_object_channels(context, part, frames, translation_inverse, transform_inverse)))

    # Keep the exported visible geometry above the authored battle floor.  The
    # same correction is applied to every sibling joint because locator joints
    # carry full transforms rather than inheriting the animated root channel.
    # Runtime code performs a second clamp after placing the Actor at the real
    # Toon's hand, which covers Toon-height differences that Blender cannot
    # know at export time.
    #
    # "The floor" only means something when the prop was actually staged against
    # one -- an anchored battle export, or an explicit floor guide.  Otherwise
    # z=0 is just wherever the artist happened to model, and clamping to it
    # lifts a hand-held prop clean off its authored path.
    staged_against_floor = floor_object is not None or bool(launch_object and target_object)
    if prevent_floor_penetration and mesh_objects and staged_against_floor:
        floor_z = floor_object.matrix_world.to_translation().z if floor_object else 0.0
        corrections = _sample_actor_floor_corrections(
            context,
            mesh_objects,
            frames,
            floor_z,
            floor_clearance,
        )
        for index, correction in enumerate(corrections):
            channels["z"][index] += correction
            for _locator_name, part_channels in locator_channels:
                part_channels["z"][index] += correction
        maximum = max(corrections) if corrections else 0.0
        if maximum > 0.0001:
            print("Actor floor protection raised %s by up to %.6f Blender/Panda units." % (actor_name, maximum))
    lines = []
    lines.append("<CoordinateSystem> { Z-Up }")
    lines.append("")
    lines.append("<Table> {")
    lines.append("  <Bundle> %s {" % actor_name)
    lines.append("    <Table> \"<skeleton>\" {")
    lines.append("      <Table> %s {" % root_joint_name)
    lines.append("        <Xfm$Anim_S$> xform {")
    lines.append("          <Scalar> fps { %s }" % _fmt(fps))
    for channel in ("i", "j", "k", "h", "p", "r", "x", "y", "z"):
        _append_anim_values(lines, "          ", channel, channels[channel])
    lines.append("        }")
    lines.append("      }")
    for locator_name, channels in locator_channels:
        lines.append("      <Table> %s {" % locator_name)
        lines.append("        <Xfm$Anim_S$> xform {")
        lines.append("          <Scalar> fps { %s }" % _fmt(fps))
        for channel in ("i", "j", "k", "h", "p", "r", "x", "y", "z"):
            _append_anim_values(lines, "          ", channel, channels[channel])
        lines.append("        }")
        lines.append("      }")
    lines.append("    }")
    lines.append("    <Table> morph {")
    lines.append("    }")
    lines.append("  }")
    lines.append("}")

    with open(filepath, "w", encoding="utf-8", newline="\n") as egg_file:
        egg_file.write("\n".join(lines))


def _actor_pair_paths(filepath):
    bam_path = bpy.path.abspath(filepath)
    if not bam_path.lower().endswith(".bam"):
        bam_path += ".bam"
    stem = os.path.splitext(bam_path)[0]
    lower_stem = stem.lower()
    if lower_stem.endswith("-mod"):
        stem = stem[:-4]
    elif lower_stem.endswith("-chan"):
        stem = stem[:-5]
    return stem + "-mod.bam", stem + "-chan.bam"


def _actor_name_from_prop_path(filepath):
    stem = os.path.splitext(os.path.basename(filepath))[0]
    lower = stem.lower()
    if lower.endswith("-mod"):
        stem = stem[:-4]
    elif lower.endswith("-chan"):
        stem = stem[:-5]
    return _clean_name(stem, "prop")


def _actor_root_joint_name(root_object, actor_name):
    """Return the TNT-style animated joint/DCS group name for this prop.

    The Actor bundle keeps the short prop key, such as ``bottlerocket``.  The
    actual animated skeleton joint must be a separate node name, normally the
    imported/root Empty name, such as ``bottlerocket_root``.  If the visible DCS
    group, skeleton joint, and Actor bundle all share ``bottlerocket``, Panda can
    bind the Actor but the visible prop may not follow the channel correctly.
    TNT avoids that by using bundle ``tnt`` and root joint/DCS ``joint_fuse``.
    """
    root_name = _clean_name(_strip_blender_suffix(getattr(root_object, "name", "")), "%s_root" % actor_name)
    if root_name == actor_name:
        root_name = "%s_root" % actor_name
    return root_name


def _actor_pair_root_from_active(active):
    """Find the animated prop root from the active selection.

    Artists often click the visible mesh before using File > Export.  When the
    Toon Anim importer created the prop, it tagged the root Empty with
    tt_prop_export_root, so climb to that root instead of sampling the child mesh
    as the animation joint.
    """
    obj = active
    while obj is not None:
        try:
            if obj.get("tt_prop_export_root") or obj.get("toon_battle_prop_root"):
                return obj
        except Exception:
            pass
        obj = getattr(obj, "parent", None)
    return active


def _run_egg2bam(egg2bam, egg_path, bam_path, resources_root=None):
    path_options = []
    inferred_root = _resources_root_from_asset_path(bam_path)
    resources_root = inferred_root or resources_root
    if resources_root:
        resources_root = os.path.abspath(bpy.path.abspath(resources_root))
        path_options = ["-pp", resources_root, "-ps", "rel", "-pd", resources_root]
    commands = [
        [egg2bam] + path_options + ["-o", bam_path, egg_path],
        [egg2bam] + path_options + [egg_path, bam_path],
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


def _make_export_temp_dir(output_path, prefix):
    """Keep Panda intermediates on the output drive when possible.

    Some Windows Panda tool builds cannot reopen an EGG in the system temp
    directory when Blender and the project are on a different drive.
    """
    output_dir = os.path.dirname(os.path.abspath(output_path))
    try:
        return tempfile.mkdtemp(prefix=prefix, dir=output_dir or None)
    except OSError:
        return tempfile.mkdtemp(prefix=prefix)


def _normalize_cog_anim_name(value, filepath):
    name = (value or "").strip().strip('"').strip("'")
    if not name:
        name = os.path.splitext(os.path.basename(filepath))[0]
    name = re.split(r"[\\/]+", name)[-1]
    lowered = name.lower()
    for ext in (".egg.pz", ".egg", ".bam"):
        if lowered.endswith(ext):
            name = name[:-len(ext)]
            break
    match = re.match(r"^suit[abc]-(.+)$", name, re.I)
    if match:
        name = match.group(1)
    name = re.sub(r"\s+", "_", name.strip())
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("._-")
    return name or "custom"


def _find_cog_armature(context):
    active = context.view_layer.objects.active
    obj = active
    while obj is not None:
        if obj.type == "ARMATURE":
            return obj
        obj = getattr(obj, "parent", None)
    selected = [obj for obj in context.selected_objects if obj.type == "ARMATURE"]
    if selected:
        return selected[0]
    tagged = [
        obj for obj in context.scene.objects
        if obj.type == "ARMATURE" and obj.get("toon_cog_body_armature")
    ]
    return sorted(tagged, key=lambda item: item.name)[-1] if tagged else None


def _cog_body_from_armature(armature, requested="AUTO"):
    if requested in {"A", "B", "C"}:
        return requested.lower()
    tagged = str(armature.get("toon_cog_body", "")).lower()
    if tagged in {"a", "b", "c"}:
        return tagged
    names = [_strip_blender_suffix(armature.name)]
    names.extend(bone.name for bone in armature.data.bones)
    for name in names:
        match = re.match(r"^suit([abc])$", name, re.I)
        if match:
            return match.group(1).lower()
    return ""


def _validate_cog_action(armature, body, action):
    root_name = "suit%s" % body.upper()
    bone_names = {bone.name for bone in armature.data.bones}
    if root_name not in bone_names:
        raise RuntimeError(
            "The selected armature does not contain the required %s skeleton root." % root_name
        )
    data_path_re = re.compile(r'^pose\.bones\["([^"]+)"\]\.([A-Za-z_]+)$')
    missing = set()
    for curve in action.fcurves:
        match = data_path_re.match(curve.data_path)
        if match and match.group(1) not in bone_names:
            missing.add(match.group(1))
    if missing:
        preview = ", ".join(sorted(missing)[:6])
        raise RuntimeError(
            "The action targets bones that are not in Cog body %s: %s%s" %
            (body.upper(), preview, "..." if len(missing) > 6 else "")
        )


def _cog_animation_path(filepath, body, anim_name):
    requested = bpy.path.abspath(filepath)
    folder = os.path.dirname(requested)
    return os.path.join(folder, "suit%s-%s.bam" % (body.upper(), anim_name))


def _set_yabee_animation(yabee_settings, name, frame_start, frame_end, fps):
    anim_list = yabee_settings.opt_anim_list.anim_collection
    old_anims = [(anim.name, anim.from_frame, anim.to_frame, anim.fps) for anim in anim_list]
    old_active = yabee_settings.opt_anim_list.active_index
    while len(anim_list):
        anim_list.remove(0)
    anim = anim_list.add()
    anim.name = name
    anim.from_frame = int(frame_start)
    anim.to_frame = int(frame_end)
    anim.fps = int(round(fps))
    yabee_settings.opt_anim_list.active_index = 0
    return old_anims, old_active


def _restore_yabee_animation(yabee_settings, old_anims, old_active):
    anim_list = yabee_settings.opt_anim_list.anim_collection
    while len(anim_list):
        anim_list.remove(0)
    for name, frame_start, frame_end, fps in old_anims:
        anim = anim_list.add()
        anim.name = name
        anim.from_frame = frame_start
        anim.to_frame = frame_end
        anim.fps = fps
    yabee_settings.opt_anim_list.active_index = min(old_active, max(0, len(anim_list) - 1))


def _export_cog_animation_egg(context, filepath, armature, anim_name, frame_start, frame_end, fps):
    if not hasattr(context.scene, "yabee_settings"):
        raise RuntimeError(
            "Cog animation export needs the YABEE Panda3D EGG exporter addon enabled."
        )
    yabee = context.scene.yabee_settings
    old_values = {
        "opt_anims_from_actions": yabee.opt_anims_from_actions,
        "opt_separate_anim_files": yabee.opt_separate_anim_files,
        "opt_anim_only": yabee.opt_anim_only,
        "opt_copy_tex_files": yabee.opt_copy_tex_files,
        "opt_tbs_proc": yabee.opt_tbs_proc,
        "opt_merge_actor": yabee.opt_merge_actor,
        "opt_apply_modifiers": yabee.opt_apply_modifiers,
        "opt_pview": yabee.opt_pview,
    }
    old_anims, old_active = _set_yabee_animation(
        yabee, anim_name, frame_start, frame_end, fps
    )
    old_selection = list(context.selected_objects)
    old_active_object = context.view_layer.objects.active
    try:
        bpy.ops.object.select_all(action="DESELECT")
        armature.select_set(True)
        context.view_layer.objects.active = armature
        yabee.opt_anims_from_actions = False
        yabee.opt_separate_anim_files = False
        yabee.opt_anim_only = True
        yabee.opt_copy_tex_files = False
        yabee.opt_tbs_proc = "NO"
        yabee.opt_merge_actor = False
        yabee.opt_apply_modifiers = False
        yabee.opt_pview = False
        result = bpy.ops.export.panda3d_egg(filepath=filepath)
        if result == {"CANCELLED"}:
            raise RuntimeError("YABEE cancelled Cog animation export.")
    finally:
        for key, value in old_values.items():
            setattr(yabee, key, value)
        _restore_yabee_animation(yabee, old_anims, old_active)
        bpy.ops.object.select_all(action="DESELECT")
        for obj in old_selection:
            if obj.name in bpy.data.objects:
                obj.select_set(True)
        if old_active_object and old_active_object.name in bpy.data.objects:
            context.view_layer.objects.active = old_active_object


def _clean_cog_animation_egg(filepath):
    with open(filepath, "r", encoding="utf-8", errors="ignore") as egg_file:
        text = egg_file.read()
    drop_block = re.compile(r"<S\$Anim>\s+(?:s|scale|sx|sy|sz|i|j|k|shear|shxy|shxz|shyz)\b", re.I)
    drop_scalar = re.compile(r"<Scalar>\s+(?:s|scale|sx|sy|sz|i|j|k|shear|shxy|shxz|shyz)\b", re.I)
    order_re = re.compile(r"(<Scalar>\s+order\s*\{)([^}]*)\}", re.I)
    lines = text.splitlines(True)
    output = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if drop_scalar.search(line):
            index += 1
            continue
        if drop_block.search(line):
            depth = line.count("{") - line.count("}")
            index += 1
            while index < len(lines) and depth > 0:
                depth += lines[index].count("{") - lines[index].count("}")
                index += 1
            continue

        def clean_order(match):
            order = "".join(ch for ch in match.group(2).strip() if ch.lower() not in "sijk")
            return "%s %s }" % (match.group(1), order or "hprxyz")

        output.append(order_re.sub(clean_order, line))
        index += 1
    with open(filepath, "w", encoding="utf-8", newline="\n") as egg_file:
        egg_file.write("".join(output))


def _find_matching_brace(text, open_brace):
    depth = 0
    for index in range(open_brace, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _egg_number(value):
    if abs(value) < 0.0000001:
        value = 0.0
    return "%.7g" % value


def _static_anim_channel(indent, channel, value, frame_count):
    values = [_egg_number(value)] * max(1, int(frame_count))
    rows = []
    for index in range(0, len(values), 7):
        rows.append(indent + "    " + " ".join(values[index:index + 7]))
    return (
        "%s<S$Anim> %s {\n%s  <V> {\n%s\n%s  }\n%s}\n" %
        (indent, channel, indent, "\n".join(rows), indent, indent)
    )


def _inject_cog_rest_translations(filepath, armature, fallback_frame_count):
    """Fill sparse YABEE translation tracks with the rig's local rest offset."""
    rest_xyz = {}
    for bone in armature.data.bones:
        matrix = bone.parent.matrix_local.inverted() @ bone.matrix_local if bone.parent else bone.matrix_local.copy()
        rest_xyz[bone.name] = matrix.to_translation()
    if not rest_xyz:
        return 0

    with open(filepath, "r", encoding="utf-8", errors="ignore") as egg_file:
        text = egg_file.read()
    table_re = re.compile(
        r'(?P<table_indent>^[ \t]*)<Table>\s+(?:"(?P<qname>[^"]+)"|(?P<name>[^\s{]+))\s*\{\s*\n'
        r'(?P<xfm_indent>[ \t]*)<Xfm\$Anim[^>]*>\s+xform\s*\{',
        re.M,
    )
    insertions = []
    injected = 0
    for match in table_re.finditer(text):
        bone_name = match.group("qname") or match.group("name")
        rest = rest_xyz.get(bone_name)
        if rest is None:
            continue
        # The final brace in the regex match opens <Xfm$Anim>; the first opens
        # the surrounding joint table.
        open_brace = text.rfind("{", match.start(), match.end())
        close_brace = _find_matching_brace(text, open_brace)
        if close_brace < 0:
            continue
        body = text[open_brace + 1:close_brace]
        if not re.search(r"<S\$Anim>\s+\w+\b", body):
            continue
        missing = [channel for channel in ("x", "y", "z") if not re.search(r"<S\$Anim>\s+%s\b" % channel, body)]
        if not missing:
            continue
        values_match = re.search(r"<S\$Anim>\s+\w+\s*\{.*?<V>\s*\{([^}]*)\}", body, re.S)
        frame_count = fallback_frame_count
        if values_match:
            frame_count = max(1, len(re.findall(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", values_match.group(1))))
        channel_values = {"x": rest.x, "y": rest.y, "z": rest.z}
        indent = match.group("xfm_indent") + "  "
        snippet = "".join(_static_anim_channel(indent, channel, channel_values[channel], frame_count) for channel in missing)
        insertions.append((close_brace, snippet))
        injected += len(missing)
    for index, snippet in reversed(insertions):
        text = text[:index] + snippet + text[index:]
    if insertions:
        with open(filepath, "w", encoding="utf-8", newline="\n") as egg_file:
            egg_file.write(text)
    return injected


def _force_cog_bundle_name(filepath, bundle_name):
    with open(filepath, "r", encoding="utf-8", errors="ignore") as egg_file:
        text = egg_file.read()
    bundle_re = re.compile(r'(<Bundle>\s+)(?:"[^"]+"|[^\s{]+)', re.I)
    text, count = bundle_re.subn(r'\1%s' % bundle_name, text, count=1)
    if not count:
        raise RuntimeError("YABEE output did not contain a Panda <Bundle> animation table.")
    if not re.search(r"<Xfm\$Anim", text, re.I):
        raise RuntimeError("YABEE output did not contain any joint animation channels.")
    with open(filepath, "w", encoding="utf-8", newline="\n") as egg_file:
        egg_file.write(text)


class BAMExporterPreferences(AddonPreferences):
    bl_idname = __name__

    egg2bam_path: StringProperty(
        name="egg2bam Path",
        subtype="FILE_PATH",
        default=_DEFAULT_EGG2BAM,
        description="Path to Panda3D egg2bam.exe",
    )

    bam2egg_path: StringProperty(
        name="bam2egg Path",
        subtype="FILE_PATH",
        default=_DEFAULT_BAM2EGG,
        description="Path to Panda3D bam2egg.exe, used for importing existing BAM props into Blender",
    )

    resources_root: StringProperty(
        name="Resources Root",
        subtype="DIR_PATH",
        default=_DEFAULT_RESOURCES_ROOT,
        description="Project resources folder. Texture paths inside this folder are written as phase_* paths.",
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "egg2bam_path")
        layout.prop(self, "bam2egg_path")
        layout.prop(self, "resources_root")


class EXPORT_SCENE_OT_panda3d_bam(Operator, ExportHelper):
    bl_idname = "export_scene.panda3d_bam"
    bl_label = "Export Panda3D BAM"
    bl_options = {"PRESET"}

    filename_ext = ".bam"
    filter_glob: StringProperty(default="*.bam", options={"HIDDEN"})

    export_mode: EnumProperty(
        name="Export Mode",
        items=(
            ("STATIC", "Static BAM", "Export one static prop BAM"),
            ("ACTOR_PAIR", "Animated Prop Actor Pair", "Export prop-mod.bam and prop-chan.bam for one-joint Panda3D Actor props"),
            ("COG_ANIM", "Cog Animation", "Export the active classic Cog armature action as suitA-, suitB-, or suitC- animation BAM"),
        ),
        default="STATIC",
    )

    use_selection: BoolProperty(
        name="Selected Objects Only",
        default=True,
        description="Export selected meshes and child FX locator empties named joint_* or fx_*",
    )

    apply_modifiers: BoolProperty(
        name="Apply Modifiers",
        default=True,
        description="Export evaluated meshes with visible modifiers applied",
    )

    keep_egg: BoolProperty(
        name="Keep Intermediate EGG",
        default=False,
        description="Write a .egg beside the BAM for debugging",
    )

    clean_animation_channels: BoolProperty(
        name="Remove Scale/Shear Channels",
        default=False,
        description="Remove YABEE scale/shear tracks from Cog animations. Leave off when intentional Cog squash/stretch is keyed.",
    )

    actor_name: StringProperty(
        name="Actor/Anim Name",
        default="",
        description="Animation name or prop Actor name. For Cogs use the short name only; suitA/B/C is added automatically.",
    )

    cog_body: EnumProperty(
        name="Cog Body",
        items=(
            ("AUTO", "Auto Detect", "Detect A, B, or C from the Toon Anim tag, armature name, or skeleton root"),
            ("A", "Body A (large)", "Export for the suitA skeleton"),
            ("B", "Body B (medium)", "Export for the suitB skeleton"),
            ("C", "Body C (small)", "Export for the suitC skeleton"),
        ),
        default="AUTO",
    )

    use_scene_frame_range: BoolProperty(
        name="Use Scene Frame Range",
        default=True,
        description="Use the scene start/end frames for animated prop export",
    )

    frame_start: IntProperty(
        name="Start",
        default=1,
        description="First frame to sample when Use Scene Frame Range is off",
    )

    frame_end: IntProperty(
        name="End",
        default=132,
        description="Last frame to sample when Use Scene Frame Range is off",
    )

    frame_step: IntProperty(
        name="Step",
        default=1,
        min=1,
        description="Frame sampling step for animated prop export",
    )

    fps: FloatProperty(
        name="FPS",
        default=24.0,
        min=1.0,
        description="Animation FPS written into the Panda animation table",
    )

    use_stage_anchors: BoolProperty(
        name="Use Battle Stage Anchors",
        default=True,
        description="Export prop motion relative to launch/target anchors instead of only relative to the first prop frame",
    )

    launch_anchor_name: StringProperty(
        name="Launch Anchor",
        default=_DEFAULT_LAUNCH_ANCHOR,
        description="Empty/object marking where the prop leaves the Toon hand in the staged Blender scene",
    )

    target_anchor_name: StringProperty(
        name="Target Anchor",
        default=_DEFAULT_TARGET_ANCHOR,
        description="Empty/object marking the Cog impact point in the staged Blender scene",
    )

    authored_distance: FloatProperty(
        name="Authored Distance",
        default=_DEFAULT_AUTHORED_DISTANCE,
        min=0.001,
        description="Legacy field kept for old operator presets; anchored Actor-pair export now uses frame-1 release-to-target distance directly",
    )

    prevent_floor_penetration: BoolProperty(
        name="Keep Visible Prop Above Floor",
        default=True,
        description="Raise sampled Actor channels whenever evaluated prop geometry would pass below the battle floor",
    )

    floor_clearance: FloatProperty(
        name="Floor Clearance",
        default=0.02,
        min=0.0,
        description="Small gap kept between the prop's lowest evaluated point and the battle floor",
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "export_mode")
        layout.prop(self, "use_selection")
        layout.prop(self, "apply_modifiers")
        layout.prop(self, "keep_egg")

        if self.export_mode == "ACTOR_PAIR":
            box = layout.box()
            box.label(text="Animated Prop")
            box.prop(self, "actor_name")
            box.label(text="Active object supplies the root animation.")
            box.prop(self, "use_scene_frame_range")
            if not self.use_scene_frame_range:
                row = box.row(align=True)
                row.prop(self, "frame_start")
                row.prop(self, "frame_end")
            row = box.row(align=True)
            row.prop(self, "frame_step")
            row.prop(self, "fps")
            box.prop(self, "use_stage_anchors")
            if self.use_stage_anchors:
                box.prop(self, "launch_anchor_name")
                box.prop(self, "target_anchor_name")
            box.prop(self, "prevent_floor_penetration")
            if self.prevent_floor_penetration:
                box.prop(self, "floor_clearance")
        elif self.export_mode == "COG_ANIM":
            box = layout.box()
            box.label(text="Classic Cog Animation")
            box.prop(self, "cog_body")
            box.prop(self, "actor_name", text="Animation Name")
            box.prop(self, "use_scene_frame_range")
            if not self.use_scene_frame_range:
                row = box.row(align=True)
                row.prop(self, "frame_start")
                row.prop(self, "frame_end")
            box.prop(self, "fps")
            box.prop(self, "clean_animation_channels")
            box.label(text="A/B/C use different rigs; export each body separately.", icon="INFO")

        prefs = _addon_preferences(context)
        if prefs:
            box = layout.box()
            box.label(text="Panda3D")
            box.prop(prefs, "egg2bam_path")
            box.prop(prefs, "resources_root")

    def execute(self, context):
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        prefs = _addon_preferences(context)
        egg2bam_path = _find_egg2bam(prefs.egg2bam_path if prefs else "")
        if not egg2bam_path:
            self.report({"ERROR"}, "Could not find egg2bam.exe. Set it in the exporter options.")
            return {"CANCELLED"}

        if self.export_mode == "COG_ANIM":
            return self._execute_cog_animation(context, egg2bam_path)

        objects = _collect_mesh_objects(context, self.use_selection)
        mesh_objects, locator_objects = _split_export_objects(objects)
        if not mesh_objects:
            self.report({"ERROR"}, "No visible mesh objects to export.")
            return {"CANCELLED"}

        if self.export_mode == "ACTOR_PAIR":
            return self._execute_actor_pair(context, objects, egg2bam_path)

        return self._execute_static(context, objects, egg2bam_path)

    def _execute_static(self, context, objects, egg2bam_path):
        mesh_objects, locator_objects = _split_export_objects(objects)
        prefs = _addon_preferences(context)
        bam_path = bpy.path.abspath(self.filepath)
        if not bam_path.lower().endswith(".bam"):
            bam_path += ".bam"
        os.makedirs(os.path.dirname(bam_path), exist_ok=True)

        resources_root = prefs.resources_root if prefs else _DEFAULT_RESOURCES_ROOT
        if self.keep_egg:
            egg_path = os.path.splitext(bam_path)[0] + ".egg"
            temp_dir = None
        else:
            temp_dir = _make_export_temp_dir(bam_path, ".blender_bam_export_")
            egg_path = os.path.join(temp_dir, os.path.splitext(os.path.basename(bam_path))[0] + ".egg")

        try:
            warnings = _export_egg(
                context,
                egg_path,
                objects,
                resources_root,
                self.apply_modifiers,
            )
            ok, output = _run_egg2bam(egg2bam_path, egg_path, bam_path, resources_root)
            if not ok:
                self.report({"ERROR"}, "egg2bam failed. See console for details.")
                print(output)
                return {"CANCELLED"}

            for warning in warnings:
                self.report({"WARNING"}, warning)
                print("BAM export warning:", warning)

            if locator_objects:
                names = ", ".join(_strip_blender_suffix(obj.name) for obj in locator_objects)
                print("Exported FX locator(s):", names)

            self.report({"INFO"}, "Exported BAM: %s" % bam_path)
            print("Exported BAM:", bam_path)
            return {"FINISHED"}
        finally:
            if temp_dir and os.path.exists(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)

    def _execute_actor_pair(self, context, objects, egg2bam_path):
        mesh_objects, locator_objects = _split_export_objects(objects)
        root_object = _actor_pair_root_from_active(context.view_layer.objects.active)
        if root_object is None:
            self.report({"ERROR"}, "No active object. Make the animated root object active before exporting.")
            return {"CANCELLED"}

        # Animation on something the exporter cannot carry is the quietest way to
        # lose work: it used to just not appear in the prop.  Say so out loud.
        exported = set(objects)
        dropped = [
            obj for obj in _collect_object_tree([root_object])
            if obj is not root_object and obj not in exported and _object_has_own_animation(obj)
        ]
        if dropped:
            self.report(
                {"WARNING"},
                "Animated but not exported: %s. Only visible geometry and joint_*/fx_* Empties become prop joints." %
                ", ".join(_strip_blender_suffix(obj.name) for obj in dropped),
            )

        prefs = _addon_preferences(context)
        resources_root = prefs.resources_root if prefs else _DEFAULT_RESOURCES_ROOT
        scene = context.scene
        frames = _frame_range(
            scene,
            self.use_scene_frame_range,
            self.frame_start,
            self.frame_end,
            self.frame_step,
        )
        if not frames:
            self.report({"ERROR"}, "No animation frames to export.")
            return {"CANCELLED"}

        mod_bam_path, chan_bam_path = _actor_pair_paths(self.filepath)
        os.makedirs(os.path.dirname(mod_bam_path), exist_ok=True)
        os.makedirs(os.path.dirname(chan_bam_path), exist_ok=True)
        inferred_actor_name = _actor_name_from_prop_path(mod_bam_path)
        requested_actor_name = (self.actor_name or "").strip()
        # Older Blender sessions may still have the old default "bottlerocket"
        # stored in the operator preset.  Do not let that leak into future props
        # when the output filename clearly names a different Actor.
        if requested_actor_name == "bottlerocket" and inferred_actor_name != "bottlerocket":
            requested_actor_name = ""
        actor_name = _clean_name(requested_actor_name, inferred_actor_name)
        root_joint_name = _actor_root_joint_name(root_object, actor_name)
        launch_object = None
        target_object = None
        floor_object = None
        if self.use_stage_anchors:
            launch_object = bpy.data.objects.get(self.launch_anchor_name)
            target_object = bpy.data.objects.get(self.target_anchor_name)
            if launch_object is None or target_object is None:
                self.report({"ERROR"}, "Missing battle stage anchors. Use the panel's Create Battle Stage Anchors button, or turn off Use Battle Stage Anchors.")
                return {"CANCELLED"}
            floor_object = bpy.data.objects.get(_DEFAULT_FLOOR_TARGET)

        if self.keep_egg:
            temp_dir = None
            mod_egg_path = os.path.splitext(mod_bam_path)[0] + ".egg"
            chan_egg_path = os.path.splitext(chan_bam_path)[0] + ".egg"
        else:
            temp_dir = _make_export_temp_dir(mod_bam_path, ".blender_actor_prop_export_")
            mod_egg_path = os.path.join(temp_dir, os.path.splitext(os.path.basename(mod_bam_path))[0] + ".egg")
            chan_egg_path = os.path.join(temp_dir, os.path.splitext(os.path.basename(chan_bam_path))[0] + ".egg")

        original_frame = scene.frame_current
        try:
            scene.frame_set(frames[0])
            warnings = _export_actor_model_egg(
                context,
                mod_egg_path,
                objects,
                root_object,
                actor_name,
                root_joint_name,
                resources_root,
                self.apply_modifiers,
            )
            _export_actor_anim_egg(
                context,
                chan_egg_path,
                root_object,
                actor_name,
                root_joint_name,
                frames,
                self.fps,
                launch_object=launch_object,
                target_object=target_object,
                authored_distance=self.authored_distance,
                locator_objects=locator_objects,
                mesh_objects=mesh_objects,
                prevent_floor_penetration=self.prevent_floor_penetration,
                floor_object=floor_object,
                floor_clearance=self.floor_clearance,
            )

            ok_model, model_output = _run_egg2bam(egg2bam_path, mod_egg_path, mod_bam_path, resources_root)
            ok_anim, anim_output = _run_egg2bam(egg2bam_path, chan_egg_path, chan_bam_path, resources_root)
            if not ok_model or not ok_anim:
                self.report({"ERROR"}, "egg2bam failed for animated prop pair. See console for details.")
                print(model_output)
                print(anim_output)
                return {"CANCELLED"}

            for warning in warnings:
                self.report({"WARNING"}, warning)
                print("BAM export warning:", warning)

            if locator_objects:
                names = ", ".join(_strip_blender_suffix(obj.name) for obj in locator_objects)
                print("Exported FX locator(s):", names)

            self.report({"INFO"}, "Exported Actor prop: %s and %s" % (mod_bam_path, chan_bam_path))
            print("Exported Actor prop model:", mod_bam_path)
            print("Exported Actor prop anim:", chan_bam_path)
            print("Exported Actor bundle/root joint:", actor_name, root_joint_name)
            return {"FINISHED"}
        finally:
            scene.frame_set(original_frame)
            if temp_dir and os.path.exists(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)

    def _execute_cog_animation(self, context, egg2bam_path):
        armature = _find_cog_armature(context)
        if armature is None:
            self.report({"ERROR"}, "Select or activate a classic Cog armature first.")
            return {"CANCELLED"}
        if armature.get("toon_cog_variant") == "skeleton" or "_robot" in armature.name.lower():
            self.report({"ERROR"}, "Cog Animation mode exports classic suitA/B/C rigs, not Skelecog rigs.")
            return {"CANCELLED"}
        body = _cog_body_from_armature(armature, self.cog_body)
        if not body:
            self.report({"ERROR"}, "Could not detect Cog body A, B, or C. Choose Cog Body explicitly.")
            return {"CANCELLED"}
        action = getattr(getattr(armature, "animation_data", None), "action", None)
        if not action or not action.fcurves:
            self.report({"ERROR"}, "The Cog armature has no active action to export.")
            return {"CANCELLED"}
        try:
            _validate_cog_action(armature, body, action)
        except Exception as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}

        scene = context.scene
        frame_start = int(scene.frame_start if self.use_scene_frame_range else self.frame_start)
        frame_end = int(scene.frame_end if self.use_scene_frame_range else self.frame_end)
        if frame_end < frame_start:
            frame_start, frame_end = frame_end, frame_start
        anim_name = _normalize_cog_anim_name(self.actor_name, self.filepath)
        bam_path = _cog_animation_path(self.filepath, body, anim_name)
        folder = os.path.dirname(bam_path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        bundle_name = "suit%s" % body.upper()
        prefs = _addon_preferences(context)
        resources_root = prefs.resources_root if prefs else _DEFAULT_RESOURCES_ROOT

        if self.keep_egg:
            temp_dir = None
            egg_path = os.path.splitext(bam_path)[0] + ".egg"
        else:
            temp_dir = _make_export_temp_dir(bam_path, ".blender_cog_anim_export_")
            egg_path = os.path.join(temp_dir, os.path.splitext(os.path.basename(bam_path))[0] + ".egg")

        original_frame = scene.frame_current
        try:
            _export_cog_animation_egg(
                context,
                egg_path,
                armature,
                anim_name,
                frame_start,
                frame_end + 1,
                self.fps,
            )
            _inject_cog_rest_translations(
                egg_path,
                armature,
                max(1, frame_end - frame_start + 1),
            )
            if self.clean_animation_channels:
                _clean_cog_animation_egg(egg_path)
            _force_cog_bundle_name(egg_path, bundle_name)
            ok, output = _run_egg2bam(egg2bam_path, egg_path, bam_path, resources_root)
            if not ok:
                self.report({"ERROR"}, "egg2bam failed for Cog animation. See console for details.")
                print(output)
                return {"CANCELLED"}
            self.report({"INFO"}, "Exported %s animation: %s" % (bundle_name, bam_path))
            print("Exported Cog animation:", bam_path)
            print("Exported Cog bundle/action:", bundle_name, action.name)
            return {"FINISHED"}
        except Exception as error:
            self.report({"ERROR"}, str(error))
            print("Cog animation export failed:", error)
            return {"CANCELLED"}
        finally:
            scene.frame_set(original_frame)
            if temp_dir and os.path.exists(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)


class IMPORT_SCENE_OT_toontown_battle_prop(Operator, ImportHelper):
    bl_idname = "import_scene.toontown_battle_prop"
    bl_label = "Import Toontown Battle Prop"
    bl_description = "Import a resources BAM prop and wrap it in an animated root Empty"

    filename_ext = ".bam"
    filter_glob: StringProperty(default="*.bam;*.egg", options={"HIDDEN"})

    def invoke(self, context, event):
        prefs = _addon_preferences(context)
        resources_root = prefs.resources_root if prefs else _DEFAULT_RESOURCES_ROOT
        props_dir = os.path.join(bpy.path.abspath(resources_root), "phase_5", "models", "props")
        if os.path.isdir(props_dir):
            self.filepath = os.path.join(props_dir, "")
        return super().invoke(context, event)

    def execute(self, context):
        prefs = _addon_preferences(context)
        bam2egg_path = _find_bam2egg(prefs.bam2egg_path if prefs else "")
        if not bam2egg_path:
            self.report({"ERROR"}, "Could not find bam2egg.exe. Set it in the exporter preferences.")
            return {"CANCELLED"}

        try:
            resources_root = prefs.resources_root if prefs else _DEFAULT_RESOURCES_ROOT
            objects = _import_bam_objects(bam2egg_path, self.filepath, resources_root)
            if not objects:
                self.report({"ERROR"}, "No objects were imported from %s." % self.filepath)
                return {"CANCELLED"}

            actor_name = _actor_name_from_prop_path(self.filepath)
            root = _wrap_prop_in_root_empty(context, objects, actor_name)
            root["tt_prop_source_bam"] = bpy.path.abspath(self.filepath)

            launch = bpy.data.objects.get(_DEFAULT_LAUNCH_ANCHOR)
            if launch:
                root.location = launch.location

            export_objects = [obj for obj in objects if obj.type == "MESH"] + [root]
            _select_objects(context, export_objects, active=root)
            self.report({"INFO"}, "Imported prop %s with root Empty %s." % (actor_name, root.name))
            return {"FINISHED"}
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}


class OBJECT_OT_toontown_create_battle_stage(Operator):
    bl_idname = "object.toontown_create_battle_stage"
    bl_label = "Create Battle Stage Anchors"
    bl_description = "Create launch and target Empty anchors for staged battle prop animation"

    authored_distance: FloatProperty(
        name="Authored Distance",
        default=_DEFAULT_AUTHORED_DISTANCE,
        min=0.001,
    )

    def execute(self, context):
        launch = bpy.data.objects.get(_DEFAULT_LAUNCH_ANCHOR)
        if launch is None:
            launch = _make_empty(
                context,
                _DEFAULT_LAUNCH_ANCHOR,
                location=_DEFAULT_TOON_POINT,
                display_type="SPHERE",
                display_size=0.6,
            )
        target = bpy.data.objects.get(_DEFAULT_TARGET_ANCHOR)
        if target is None:
            target = _make_empty(
                context,
                _DEFAULT_TARGET_ANCHOR,
                location=_DEFAULT_SUIT_POINT,
                display_type="CUBE",
                display_size=0.8,
            )

        # Match the real 1v1 BattleBase points exactly.  Do not derive the
        # target from the editable authored-distance field; old saved values
        # can otherwise make the Cog preview too close.  Also clear any parent
        # or delta transforms left on old anchors so local-space transforms
        # cannot corrupt their world-space distance.
        _force_anchor_world_transform(launch, _DEFAULT_TOON_POINT, display_type="SPHERE", display_size=0.6)
        _force_anchor_world_transform(target, _DEFAULT_SUIT_POINT, display_type="CUBE", display_size=0.8)
        floor_target, _guide = _create_or_update_floor_guide(context, launch, target)
        self.authored_distance = (Vector(_DEFAULT_SUIT_POINT) - Vector(_DEFAULT_TOON_POINT)).length
        launch["tt_battle_stage_anchor"] = "launch"
        launch["tt_battle_stage_point"] = "toon_1v1"
        target["tt_battle_stage_anchor"] = "target"
        target["tt_battle_stage_point"] = "suit_1v1"
        _select_objects(context, [obj for obj in (launch, target, floor_target) if obj], active=launch)
        self.report({"INFO"}, "Created real 1v1 anchors: Toon root Y=-6, Cog/root floor Y=5.")
        return {"FINISHED"}


class VIEW3D_PT_panda3d_bam_export(Panel):
    bl_label = "Panda3D BAM Export"
    bl_idname = "VIEW3D_PT_panda3d_bam_export"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Toontown"

    def draw(self, context):
        layout = self.layout
        layout.operator(EXPORT_SCENE_OT_panda3d_bam.bl_idname, icon="EXPORT")
        layout.operator(OBJECT_OT_toontown_create_battle_stage.bl_idname, icon="EMPTY_AXIS")


def _menu_func_export(self, context):
    self.layout.operator(
        EXPORT_SCENE_OT_panda3d_bam.bl_idname,
        text="Panda3D BAM (.bam)",
    )


def _menu_func_import(self, context):
    self.layout.operator(
        IMPORT_SCENE_OT_toontown_battle_prop.bl_idname,
        text="Toontown Battle Prop (.bam/.egg)",
    )


classes = (
    BAMExporterPreferences,
    EXPORT_SCENE_OT_panda3d_bam,
    IMPORT_SCENE_OT_toontown_battle_prop,
    OBJECT_OT_toontown_create_battle_stage,
    VIEW3D_PT_panda3d_bam_export,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.TOPBAR_MT_file_export.append(_menu_func_export)
    bpy.types.TOPBAR_MT_file_import.append(_menu_func_import)


def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(_menu_func_import)
    bpy.types.TOPBAR_MT_file_export.remove(_menu_func_export)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
