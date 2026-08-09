"""List visible Tall Toon meshes weighted to shoulder/sleeve bones."""

import bpy


names = {
    "def_left_shoulder",
    "def_left_sleeve_long",
    "def_left_sleeve_short",
    "def_right_shoulder",
    "def_right_sleeve_long",
    "def_right_sleeve_short",
}
for obj in bpy.context.scene.objects:
    if obj.type != "MESH":
        continue
    matching = [group for group in obj.vertex_groups if group.name in names]
    if not matching:
        continue
    counts = {}
    for group in matching:
        count = 0
        total = 0.0
        for vertex in obj.data.vertices:
            for assignment in vertex.groups:
                if assignment.group == group.index and assignment.weight > 0.000001:
                    count += 1
                    total += float(assignment.weight)
        counts[group.name] = (count, round(total, 4))
    print(
        "TT_SLEEVE_MESH",
        obj.name,
        "hide", obj.hide_get(), obj.hide_viewport, obj.hide_render,
        "counts", counts,
    )
