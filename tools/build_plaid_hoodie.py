"""Build the lightweight plaid hoodie assets used by Toon.py.

Run this with Panda3D's Python.  The generated BAM is intentionally a rigid,
low-poly hood/cowl: the normal toon torso supplies the animated body and arms.
"""

import math
import os
import sys

from panda3d.core import (
    Filename,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    NodePath,
    PNMImage,
)


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
MODEL_PATH = os.path.join(
    ROOT,
    'resources',
    'phase_4',
    'models',
    'accessories',
    'tt_m_chr_avt_acc_plaidHoodie.bam',
)
TEXTURE_PATH = os.path.join(
    ROOT,
    'resources',
    'phase_4',
    'maps',
    'tt_t_chr_avt_acc_plaidHoodie.png',
)
SHIRT_PATH = os.path.join(
    ROOT,
    'resources',
    'phase_4',
    'maps',
    'tt_t_chr_avt_shirt_plaidHoodie.png',
)
SLEEVE_PATH = os.path.join(
    ROOT,
    'resources',
    'phase_4',
    'maps',
    'tt_t_chr_avt_shirtSleeve_plaidHoodie.png',
)
PREVIEW_PATH = os.path.join(ROOT, 'screenshots', 'plaid_hoodie_preview.png')


def _write_plaid(path, width, height, shade_edges=False, spacing=16):
    image = PNMImage(width, height, 4)
    image.setMaxval(255)
    for y in range(height):
        for x in range(width):
            # Deep teal and navy base with warm cream/red crossing threads.
            base = (30, 91, 88)
            if (x // spacing + y // spacing) % 2:
                base = (26, 58, 78)
            if x % spacing in (0, 1) or y % spacing in (0, 1):
                base = (204, 183, 128)
            if x % (spacing * 2) in (spacing // 2, spacing // 2 + 1) or \
                    y % (spacing * 2) in (spacing // 2, spacing // 2 + 1):
                base = (132, 43, 48)
            if x % max(2, spacing // 2) == spacing // 4 or \
                    y % max(2, spacing // 2) == spacing // 4:
                base = tuple(max(0, channel - 18) for channel in base)
            if shade_edges:
                edge = min(x, y, width - 1 - x, height - 1 - y)
                factor = min(1.0, 0.55 + edge / 12.0)
                base = tuple(int(channel * factor) for channel in base)
            image.setXelA(x, y, base[0] / 255.0, base[1] / 255.0, base[2] / 255.0, 1.0)
    image.write(Filename.fromOsSpecific(path))


def _build_hood():
    fmt = GeomVertexFormat.getV3n3t2()
    data = GeomVertexData('plaid-hoodie', fmt, Geom.UHStatic)
    vertices = GeomVertexWriter(data, 'vertex')
    normals = GeomVertexWriter(data, 'normal')
    texcoords = GeomVertexWriter(data, 'texcoord')
    triangles = GeomTriangles(Geom.UHStatic)

    def add_vertex(point, normal, uv):
        index = vertices.getWriteRow()
        vertices.addData3(*point)
        normals.addData3(*normal)
        texcoords.addData2(*uv)
        return index

    def add_quad(a, b, c, d, normal, u0=0.0, v0=0.0, u1=1.0, v1=1.0):
        ids = (
            add_vertex(a, normal, (u0, v0)),
            add_vertex(b, normal, (u1, v0)),
            add_vertex(c, normal, (u1, v1)),
            add_vertex(d, normal, (u0, v1)),
        )
        triangles.addVertices(ids[0], ids[1], ids[2])
        triangles.addVertices(ids[0], ids[2], ids[3])

    segments = 14
    start = math.radians(-20.0)
    end = math.radians(200.0)
    front_y = -0.42
    back_y = 0.34
    center_z = 0.28
    outer_rx, outer_rz = 1.68, 1.58
    inner_rx, inner_rz = 1.04, 1.00

    rings = []
    for i in range(segments + 1):
        angle = start + (end - start) * i / segments
        rings.append((
            (outer_rx * math.cos(angle), front_y, center_z + outer_rz * math.sin(angle)),
            (inner_rx * math.cos(angle), front_y, center_z + inner_rz * math.sin(angle)),
            (outer_rx * math.cos(angle), back_y, center_z + outer_rz * math.sin(angle)),
            (inner_rx * math.cos(angle), back_y, center_z + inner_rz * math.sin(angle)),
        ))

    for i in range(segments):
        outer_f0, inner_f0, outer_b0, inner_b0 = rings[i]
        outer_f1, inner_f1, outer_b1, inner_b1 = rings[i + 1]
        u0 = i * 2.0 / segments
        u1 = (i + 1) * 2.0 / segments
        # Front and back faces of the padded arch.
        add_quad(outer_f0, outer_f1, inner_f1, inner_f0, (0, -1, 0), u0, 0, u1, 1)
        add_quad(outer_b1, outer_b0, inner_b0, inner_b1, (0, 1, 0), u0, 0, u1, 1)
        # Rounded-looking outer and inner walls.
        mid_angle = start + (end - start) * (i + 0.5) / segments
        outer_normal = (math.cos(mid_angle), 0, math.sin(mid_angle))
        inner_normal = (-math.cos(mid_angle), 0, -math.sin(mid_angle))
        add_quad(outer_f1, outer_f0, outer_b0, outer_b1, outer_normal, u0, 0, u1, 0.8)
        add_quad(inner_f0, inner_f1, inner_b1, inner_b0, inner_normal, u0, 0, u1, 0.8)

    # Close both ends of the arch.
    for ring, normal in ((rings[0], (1, 0, -0.2)), (rings[-1], (-1, 0, -0.2))):
        outer_f, inner_f, outer_b, inner_b = ring
        add_quad(outer_f, inner_f, inner_b, outer_b, normal)

    # A short shoulder cowl makes the arch read as a hoodie instead of a hat.
    add_quad((-1.62, front_y, 0.02), (1.62, front_y, 0.02), (1.28, front_y, -0.72),
             (-1.28, front_y, -0.72), (0, -1, 0), 0, 0, 2, 1)
    add_quad((1.62, back_y, 0.02), (-1.62, back_y, 0.02), (-1.28, back_y, -0.72),
             (1.28, back_y, -0.72), (0, 1, 0), 0, 0, 2, 1)

    geom = Geom(data)
    geom.addPrimitive(triangles)
    node = GeomNode('plaid-hoodie')
    node.addGeom(geom)
    model = NodePath(node)
    model.setTwoSided(True)
    model.writeBamFile(Filename.fromOsSpecific(MODEL_PATH))


def main():
    for path in (MODEL_PATH, TEXTURE_PATH, SHIRT_PATH, SLEEVE_PATH):
        os.makedirs(os.path.dirname(path), exist_ok=True)
    _write_plaid(TEXTURE_PATH, 64, 64)
    _write_plaid(SHIRT_PATH, 64, 64, shade_edges=True)
    _write_plaid(SLEEVE_PATH, 64, 64, shade_edges=True, spacing=4)
    _build_hood()
    print('Wrote %s' % MODEL_PATH)
    print('Wrote %s' % TEXTURE_PATH)
    print('Wrote %s' % SHIRT_PATH)
    print('Wrote %s' % SLEEVE_PATH)

    if '--preview' in sys.argv:
        _render_preview()


def _render_preview():
    from panda3d.core import AmbientLight, DirectionalLight, Point3, Vec4, loadPrcFileData

    loadPrcFileData('hoodie-preview', '\n'.join((
        'window-type offscreen',
        'win-size 600 800',
        'model-path %s' % os.path.join(ROOT, 'resources').replace('\\', '/'),
        'default-model-extension .bam',
        'audio-library-name null',
    )))
    from direct.showbase.ShowBase import ShowBase

    base = ShowBase()
    base.disableMouse()
    base.setBackgroundColor(0.12, 0.16, 0.2, 1)

    from toontown.toon import Toon, ToonDNA

    dna = ToonDNA.ToonDNA()
    dna.newToonRandom(seed=4, gender='m')
    dna.torso = 'ls'
    dna.legs = 'l'
    dna.topTex = ToonDNA.PlaidHoodieTopTex
    dna.topTexColor = 27
    dna.sleeveTex = ToonDNA.PlaidHoodieSleeveTex
    dna.sleeveTexColor = 27

    toon = Toon.Toon()
    toon.setDNA(dna)
    toon.reparentTo(base.render)
    toon.setH(180)
    toon.loop('neutral')

    ambient = AmbientLight('ambient')
    ambient.setColor(Vec4(0.62, 0.62, 0.65, 1))
    base.render.setLight(base.render.attachNewNode(ambient))
    key = DirectionalLight('key')
    key.setColor(Vec4(0.9, 0.86, 0.8, 1))
    key_node = base.render.attachNewNode(key)
    key_node.setHpr(-35, -40, 0)
    base.render.setLight(key_node)

    base.camera.setPos(0, -13, 4.8)
    base.camera.lookAt(Point3(0, 0, 4.0))
    for unused in range(5):
        base.graphicsEngine.renderFrame()
    os.makedirs(os.path.dirname(PREVIEW_PATH), exist_ok=True)
    base.screenshot(Filename.fromOsSpecific(PREVIEW_PATH), defaultFilename=False)
    print('Wrote %s' % PREVIEW_PATH)
    toon.delete()
    base.destroy()


if __name__ == '__main__':
    main()
