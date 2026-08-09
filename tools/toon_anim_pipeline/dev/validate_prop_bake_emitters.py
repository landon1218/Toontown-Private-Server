"""Headless Blender 2.92 regression tests for static hand-prop Copy/Bake.

Run from the repository root:

    blender-2.92.0-windows64/blender.exe --background --factory-startup \
        --python tools/toon_anim_pipeline/dev/validate_prop_bake_emitters.py
"""

import math
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector


ROOT = Path(__file__).resolve().parents[3]
ADDON = ROOT / "tools" / "toon_anim_pipeline" / "toon_anim_blender_addon.py"
namespace = {
    "__file__": str(ADDON),
    "__name__": "toon_anim_prop_bake_validation",
}
exec(compile(ADDON.read_text(encoding="utf-8"), str(ADDON), "exec"), namespace)


def matrix_error(actual, expected):
    return max(
        abs(float(actual[row][column]) - float(expected[row][column]))
        for row in range(4)
        for column in range(4)
    )


def assert_matrix(actual, expected, label, tolerance=0.00001):
    error = matrix_error(actual, expected)
    assert error <= tolerance, "%s matrix error %.9f" % (label, error)


def world_vertices(obj):
    return [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]


def assert_vectors(actual, expected, label, tolerance=0.00001):
    assert len(actual) == len(expected), "%s length mismatch" % label
    error = max((a - e).length for a, e in zip(actual, expected)) if actual else 0.0
    assert error <= tolerance, "%s vector error %.9f" % (label, error)


def make_empty(name, collection, parent=None, matrix_basis=None):
    obj = bpy.data.objects.new(name, None)
    collection.objects.link(obj)
    if parent is not None:
        obj.parent = parent
        obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_basis = matrix_basis.copy() if matrix_basis is not None else Matrix.Identity(4)
    return obj


def make_mesh(name, collection, parent=None, matrix_basis=None):
    mesh = bpy.data.meshes.new(name + "Data")
    mesh.from_pydata(
        ((0.0, 0.0, 0.0), (1.25, 0.1, -0.2), (-0.35, 1.1, 0.4), (0.2, -0.45, 1.4)),
        (),
        ((0, 1, 2), (0, 3, 1), (0, 2, 3), (1, 3, 2)),
    )
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    if parent is not None:
        obj.parent = parent
        obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_basis = matrix_basis.copy() if matrix_basis is not None else Matrix.Identity(4)
    return obj


def rotation(x, y, z):
    return Euler(tuple(math.radians(value) for value in (x, y, z)), "XYZ").to_matrix().to_4x4()


def payload(matrix, locator_names):
    location, quaternion, scale = matrix.decompose()
    return {
        "kind": namespace["PROP_BAKE_CLIPBOARD_KIND"],
        "version": 6,
        "location": [float(value) for value in location],
        "rotation_degrees": [
            math.degrees(value) for value in quaternion.to_euler("XYZ")
        ],
        "scale": [float(value) for value in scale],
        "matrix": namespace["_matrix_to_flat_list"](matrix),
        "locator_names": list(locator_names),
    }


def select_only(active, extras=()):
    for obj in bpy.context.scene.objects:
        obj.select_set(False)
    active.select_set(True)
    for obj in extras:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active


# Keep the test entirely in memory and independent of user .blend files.
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
collection = bpy.context.scene.collection

fit = Matrix.Translation(Vector((1.25, -2.5, 0.75))) @ rotation(23.0, -37.0, 61.0)

# The imported hand control must ignore pure top-level locator roots, and
# selecting that locator must resolve back to the same visible mesh source.
control = make_empty("Toon_HandProp_Control_Test", collection)
control["toon_prop_preview"] = True
control["toon_prop_preview_imported"] = True
control["toon_prop_preview_control"] = True
hand_baseline = Matrix.Translation(Vector((0.0, -1.75, 0.0))) @ rotation(4.0, -6.0, 9.0)
control["toon_prop_joint_origin_location"] = tuple(hand_baseline.to_translation())
namespace["_store_matrix_property"](
    control, "toon_prop_joint_origin_matrix", hand_baseline
)
control.matrix_basis = hand_baseline @ fit
preview_mesh_basis = Matrix.Translation(Vector((0.15, 0.3, -0.2))) @ rotation(0.0, 17.0, 0.0)
preview_mesh = make_mesh("PreviewPropMesh", collection, control, preview_mesh_basis)
preview_locator = make_empty(
    "joint_attachEmitter_preview",
    collection,
    control,
    Matrix.Translation(Vector((0.0, 0.0, 2.4))) @ rotation(11.0, 5.0, -9.0),
)
for obj in (preview_mesh, preview_locator):
    obj["toon_prop_preview"] = True
    obj["toon_prop_preview_imported"] = True
    obj["toon_prop_preview_child_of_control"] = True

control_payload = namespace["_prop_bake_payload_for_preview_source"](control)
locator_payload = namespace["_prop_bake_payload_for_preview_source"](preview_locator)
expected_preview_matrix = fit @ preview_mesh_basis
assert_matrix(
    namespace["_matrix_from_flat_list"](control_payload["matrix"]),
    expected_preview_matrix,
    "control Copy payload",
)
assert_matrix(
    namespace["_matrix_from_flat_list"](locator_payload["matrix"]),
    expected_preview_matrix,
    "locator-selected Copy payload",
)
assert control_payload["locator_names"] == ["joint_attachEmitter_preview"]

# Multi-root imports (for example cake+candle or two bear-trap halves) must Copy
# and Bake as one logical prop rather than forcing the artist to fit each piece.
multi_control = make_empty("Toon_HandProp_Control_Multi", collection)
multi_control["toon_prop_preview"] = True
multi_control["toon_prop_preview_imported"] = True
multi_control["toon_prop_preview_control"] = True
multi_baseline = Matrix.Translation(Vector((0.0, -2.2, 0.0))) @ rotation(-3.0, 8.0, 5.0)
multi_control["toon_prop_joint_origin_location"] = tuple(multi_baseline.to_translation())
namespace["_store_matrix_property"](
    multi_control, "toon_prop_joint_origin_matrix", multi_baseline
)
multi_control.matrix_basis = multi_baseline @ fit
piece_a_basis = Matrix.Translation(Vector((-0.8, 0.1, 0.2))) @ rotation(2.0, 7.0, -4.0)
piece_b_basis = Matrix.Translation(Vector((0.9, -0.2, 0.35))) @ rotation(-5.0, 11.0, 6.0)
preview_piece_a = make_mesh("MultiPieceA", collection, multi_control, piece_a_basis)
preview_piece_b = make_mesh("MultiPieceB", collection, multi_control, piece_b_basis)
preview_shared_locator = make_empty(
    "joint_attachEmitter_multi",
    collection,
    multi_control,
    Matrix.Translation(Vector((0.0, 0.25, 2.1))) @ rotation(14.0, -9.0, 27.0),
)
for obj in (preview_piece_a, preview_piece_b, preview_shared_locator):
    obj["toon_prop_preview"] = True
    obj["toon_prop_preview_imported"] = True
    obj["toon_prop_preview_child_of_control"] = True

multi_payload = namespace["_prop_bake_payload_for_preview_source"](multi_control)
multi_locator_payload = namespace["_prop_bake_payload_for_preview_source"](
    preview_shared_locator
)
assert len(multi_payload["root_bakes"]) == 2
assert multi_locator_payload["root_bakes"] == multi_payload["root_bakes"]
assert multi_payload["shared_locator_names"] == ["joint_attachEmitter_multi"]
root_bakes_by_name = {entry["name"]: entry for entry in multi_payload["root_bakes"]}
assert_matrix(
    namespace["_matrix_from_flat_list"](root_bakes_by_name["MultiPieceA"]["matrix"]),
    fit @ piece_a_basis,
    "multi piece A Copy",
)
assert_matrix(
    namespace["_matrix_from_flat_list"](root_bakes_by_name["MultiPieceB"]["matrix"]),
    fit @ piece_b_basis,
    "multi piece B Copy",
)

multi_clean_collection = bpy.data.collections.new("MultiCleanCollection")
bpy.context.scene.collection.children.link(multi_clean_collection)
clean_piece_a = make_mesh("MultiPieceA", multi_clean_collection, matrix_basis=piece_a_basis)
clean_piece_b = make_mesh("MultiPieceB", multi_clean_collection, matrix_basis=piece_b_basis)
clean_shared_locator = make_empty(
    "joint_attachEmitter_multi",
    multi_clean_collection,
    matrix_basis=Matrix.Translation(Vector((0.0, 0.25, 2.1))) @ rotation(14.0, -9.0, 27.0),
)
select_only(clean_piece_a)
multi_targets = namespace["_resolve_prop_bake_targets"](
    bpy.context, clean_piece_a, multi_payload
)
assert [
    namespace["_normalized_prop_object_name"](target)
    for target, _root_payload in multi_targets
] == ["multipiecea", "multipieceb"]
desired_multi_vertices = {}
resolved_multi_locators = {}
for target, root_payload in multi_targets:
    root_locators = namespace["_resolve_prop_bake_locator_objects"](
        bpy.context, target, root_payload
    )
    resolved_multi_locators[target.name] = root_locators
    namespace["_apply_prop_bake_payload"](
        target, root_payload, locator_objects=root_locators
    )
    desired_multi_vertices[target.name] = world_vertices(target)
bpy.context.view_layer.update()
desired_multi_locator = clean_shared_locator.matrix_world.copy()
for target, _root_payload in multi_targets:
    namespace["_bake_prop_target_transform"](
        target,
        locator_objects=resolved_multi_locators[target.name],
    )
    assert_vectors(
        world_vertices(target),
        desired_multi_vertices[target.name],
        "multi-root baked " + target.name,
    )
assert_matrix(clean_shared_locator.matrix_world, desired_multi_locator, "multi shared emitter")
assert clean_shared_locator.get(namespace["PROP_BAKE_BASE_OBJECT_MATRIX_PROP"])
for target, _root_payload in multi_targets:
    namespace["_clear_prop_bake_memory"](
        target,
        extra_objects=resolved_multi_locators[target.name],
    )
for obj in (clean_piece_a, clean_piece_b, clean_shared_locator):
    assert namespace["PROP_BAKE_BASE_OBJECT_MATRIX_PROP"] not in obj
    assert namespace["PROP_BAKE_BASE_PARENT_INVERSE_PROP"] not in obj

# Copy records the exact hand-space matrix visible in the Toon scene.  A clean
# target can still have import-time translation, rotation, or scale on its
# object.  Paste must replace that basis rather than multiplying the relative
# hand fit by it, which was the 0.11.2 regression that moved and resized props.
different_target_basis = (
    Matrix.Translation(Vector((-4.0, 3.25, 1.5)))
    @ rotation(-19.0, 8.0, 27.0)
    @ Matrix.Scale(0.25, 4)
)
different_target = make_mesh(
    "DifferentImportBaseline",
    collection,
    matrix_basis=different_target_basis,
)
namespace["_apply_prop_bake_payload"](different_target, control_payload)
bpy.context.view_layer.update()
assert_matrix(
    different_target.matrix_basis,
    expected_preview_matrix,
    "absolute hand placement paste",
)
desired_different_vertices = world_vertices(different_target)
namespace["_bake_prop_target_transform"](different_target)
assert_matrix(
    different_target.matrix_basis,
    different_target_basis,
    "different target baseline restored",
)
assert_vectors(
    world_vertices(different_target),
    desired_different_vertices,
    "different target baked placement",
)

# Nested emitter: geometry and the emitter's full world matrix must survive
# baseline restoration, and an identical rebake must not accumulate transforms.
nested_root_basis = Matrix.Translation(Vector((-0.4, 0.2, 0.3))) @ rotation(7.0, -3.0, 12.0)
nested_root = make_empty("NestedPropRoot", collection, matrix_basis=nested_root_basis)
nested_mesh = make_mesh(
    "NestedPropMesh",
    collection,
    nested_root,
    Matrix.Translation(Vector((0.3, -0.1, 0.2)))
    @ rotation(-4.0, 9.0, 2.0)
    @ Matrix.Scale(3.666342, 4),
)
nested_locator = make_empty(
    "joint_attachEmitter_nested",
    collection,
    nested_mesh,
    Matrix.Translation(Vector((0.2, 0.4, 1.8))) @ rotation(31.0, -8.0, 19.0),
)
nested_locator.matrix_parent_inverse = Matrix.Scale(1.0 / 3.666342, 4)
nested_payload = payload(fit @ nested_root_basis, ("joint_attachEmitter_nested",))
baseline_root_basis = nested_root.matrix_basis.copy()
baseline_mesh_basis = nested_mesh.matrix_basis.copy()
baseline_locator_parent_inverse = nested_locator.matrix_parent_inverse.copy()

first_vertices = None
first_locator_world = None
baseline_backup_name = None
for bake_index in range(2):
    namespace["_apply_prop_bake_payload"](
        nested_root, nested_payload, locator_objects=(nested_locator,)
    )
    bpy.context.view_layer.update()
    desired_vertices = world_vertices(nested_mesh)
    desired_locator_world = nested_locator.matrix_world.copy()
    baked_count, locator_count = namespace["_bake_prop_target_transform"](
        nested_root, locator_objects=(nested_locator,)
    )
    assert baked_count == 1
    assert locator_count == 1
    assert_matrix(nested_root.matrix_basis, baseline_root_basis, "nested root baseline")
    assert_matrix(nested_mesh.matrix_basis, baseline_mesh_basis, "nested mesh baseline")
    assert_matrix(
        nested_locator.matrix_parent_inverse,
        baseline_locator_parent_inverse,
        "nested emitter parent inverse",
    )
    assert_vectors(world_vertices(nested_mesh), desired_vertices, "nested baked vertices")
    assert_matrix(nested_locator.matrix_world, desired_locator_world, "nested emitter")
    backup_name = nested_mesh.get(namespace["PROP_BAKE_BASE_MESH_PROP"], "")
    assert backup_name and backup_name in bpy.data.meshes
    if bake_index == 0:
        first_vertices = world_vertices(nested_mesh)
        first_locator_world = nested_locator.matrix_world.copy()
        baseline_backup_name = backup_name
    else:
        assert_vectors(world_vertices(nested_mesh), first_vertices, "nested idempotent vertices")
        assert_matrix(nested_locator.matrix_world, first_locator_world, "nested idempotent emitter")
        assert backup_name == baseline_backup_name

# Top-level sibling emitter: locator names from Copy let Paste/Bake associate it
# with the one clean prop mesh in the collection even though it is not parented.
sibling_collection = bpy.data.collections.new("SiblingPropCollection")
bpy.context.scene.collection.children.link(sibling_collection)
sibling_basis = Matrix.Translation(Vector((0.6, -0.2, 0.1))) @ rotation(-6.0, 14.0, 3.0)
sibling_mesh = make_mesh("SiblingPropMesh", sibling_collection, matrix_basis=sibling_basis)
sibling_locator = make_empty(
    "joint_attachEmitter_sibling",
    sibling_collection,
    matrix_basis=Matrix.Translation(Vector((0.2, -0.1, 2.75))) @ rotation(18.0, 22.0, -7.0),
)
sibling_mesh.delta_location = (0.35, -0.15, 0.2)
sibling_mesh.delta_rotation_euler = tuple(math.radians(value) for value in (9.0, -4.0, 13.0))
sibling_locator.delta_location = (-0.1, 0.25, 0.4)
sibling_locator.delta_rotation_euler = tuple(math.radians(value) for value in (-7.0, 12.0, 5.0))
bpy.context.view_layer.update()
sibling_clean_basis = sibling_mesh.matrix_basis.copy()
sibling_payload = payload(fit @ sibling_clean_basis, ("joint_attachEmitter_sibling",))
select_only(sibling_locator, extras=(sibling_mesh,))
assert namespace["_active_prop_bake_target"](bpy.context) == sibling_mesh
select_only(sibling_mesh)
resolved = namespace["_resolve_prop_bake_locator_objects"](
    bpy.context, sibling_mesh, sibling_payload
)
assert resolved == [sibling_locator]
namespace["_apply_prop_bake_payload"](
    sibling_mesh, sibling_payload, locator_objects=resolved
)
bpy.context.view_layer.update()
desired_sibling_vertices = world_vertices(sibling_mesh)
desired_sibling_locator = sibling_locator.matrix_world.copy()
baked_count, locator_count = namespace["_bake_prop_target_transform"](
    sibling_mesh, locator_objects=resolved
)
assert (baked_count, locator_count) == (1, 1)
assert_vectors(world_vertices(sibling_mesh), desired_sibling_vertices, "sibling baked vertices")
assert_matrix(sibling_locator.matrix_world, desired_sibling_locator, "sibling emitter")

# A mesh below a locator already inherits the adjusted locator object matrix;
# its vertices must not receive the same fit a second time.
part_root = make_empty("PartPropRoot", collection)
part_locator = make_empty(
    "joint_part",
    collection,
    part_root,
    Matrix.Translation(Vector((0.1, 0.25, 0.6))) @ rotation(0.0, 0.0, 13.0),
)
part_mesh = make_mesh(
    "PartPropMesh",
    collection,
    part_locator,
    Matrix.Translation(Vector((0.4, 0.0, 0.2))),
)
part_payload = payload(fit, ("joint_part",))
namespace["_apply_prop_bake_payload"](
    part_root, part_payload, locator_objects=(part_locator,)
)
bpy.context.view_layer.update()
desired_part_vertices = world_vertices(part_mesh)
namespace["_bake_prop_target_transform"](
    part_root, locator_objects=(part_locator,)
)
assert_vectors(world_vertices(part_mesh), desired_part_vertices, "locator-parented mesh")

# Old clipboard payloads without a matrix must compose Blender XYZ rotations in
# the same order as current full-matrix payloads.
legacy = {
    "location": (1.0, 2.0, 3.0),
    "rotation_degrees": (23.0, -37.0, 61.0),
    "scale": (1.2, 0.8, 1.1),
}
legacy_expected = (
    Matrix.Translation(Vector(legacy["location"]))
    @ rotation(*legacy["rotation_degrees"])
    @ Matrix.Diagonal((1.2, 0.8, 1.1, 1.0))
)
assert_matrix(
    namespace["_matrix_from_prop_bake_payload"](legacy),
    legacy_expected,
    "legacy XYZ payload",
)

# Actor -mod fitting uses the same no-double-transform rule for moving-part
# meshes parented under joint_/fx_ Empty objects.
actor_root = make_empty(
    "ActorPropRoot",
    collection,
    matrix_basis=Matrix.Translation(Vector((-0.5, 0.4, 0.25))) @ rotation(3.0, -5.0, 8.0),
)
actor_locator = make_empty(
    "joint_actor_part",
    collection,
    actor_root,
    Matrix.Translation(Vector((0.15, 0.3, 0.8))) @ rotation(0.0, 0.0, 21.0),
)
actor_mesh = make_mesh(
    "ActorPartMesh",
    collection,
    actor_locator,
    Matrix.Translation(Vector((0.45, -0.1, 0.2))),
)
bpy.context.view_layer.update()
actor_root_world = actor_root.matrix_world.copy()
actor_root_inverse = actor_root_world.inverted_safe()
actor_base_mesh_world = actor_mesh.matrix_world.copy()
actor_base_locator_world = actor_locator.matrix_world.copy()
actor_desired_mesh_world = (
    actor_root_world @ fit @ (actor_root_inverse @ actor_base_mesh_world)
)
actor_desired_vertices = [
    actor_desired_mesh_world @ vertex.co.copy()
    for vertex in actor_mesh.data.vertices
]
actor_desired_locator_world = (
    actor_root_world @ fit @ (actor_root_inverse @ actor_base_locator_world)
)
actor_payload = payload(fit, ("joint_actor_part",))
for _actor_bake_index in range(2):
    actor_counts = namespace["_bake_actor_mod_fit_to_root"](
        actor_root,
        actor_payload,
    )
    assert actor_counts[0:2] == (1, 1)
    assert_vectors(world_vertices(actor_mesh), actor_desired_vertices, "actor moving-part mesh")
    assert_matrix(actor_locator.matrix_world, actor_desired_locator_world, "actor locator")
    assert_matrix(actor_root.matrix_world, actor_root_world, "actor root unchanged")

# Static BAM export must retain the complete locator matrix.  Panda EGG uses a
# row-vector convention, so the four serialized rows are Blender's columns.
EXPORTER = ROOT / "tools" / "blender_bam_exporter" / "blender_bam_exporter.py"
export_namespace = {
    "__file__": str(EXPORTER),
    "__name__": "toon_anim_locator_export_validation",
}
exec(
    compile(EXPORTER.read_text(encoding="utf-8"), str(EXPORTER), "exec"),
    export_namespace,
)
export_matrix = Matrix.Translation(Vector((2.5, -1.25, 4.0))) @ rotation(19.0, 33.0, -47.0)
lines = []
export_namespace["_append_locator_group"](
    lines, "", sibling_locator, export_matrix
)
assert any("<Matrix4>" in line for line in lines)
assert not any("<Translate>" in line for line in lines)
matrix_line = next(index for index, line in enumerate(lines) if "<Matrix4>" in line)
serialized_rows = [
    tuple(float(value) for value in lines[matrix_line + 1 + index].split())
    for index in range(4)
]
expected_rows = [
    tuple(float(export_matrix[row][column]) for row in range(4))
    for column in range(4)
]
for index, (actual, expected) in enumerate(zip(serialized_rows, expected_rows)):
    error = max(abs(a - e) for a, e in zip(actual, expected))
    assert error <= 0.000001, "exported Matrix4 row %s error %.9f" % (index, error)

print("TT_PROP_BAKE_EMITTER_VALIDATION_OK")
