from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from texture_tools import (
    RgbaCanvas,
    composite_over,
    image_size,
    load_config,
    read_image_rgba,
    save_json,
    save_layered_psd,
    save_rgba_png,
)


def load_panda_model(bam_path: str, resource_root: str):
    try:
        from panda3d.core import Filename, getModelPath, loadPrcFileData
        loadPrcFileData('', 'window-type none')
        loadPrcFileData('', 'audio-library-name null')
        # Give Panda the same root Toontown uses so phase_5/maps/... resolves.
        mp = getModelPath()
        mp.appendDirectory(Filename.fromOsSpecific(resource_root))
        mp.appendDirectory(Filename.fromOsSpecific(str(Path(resource_root) / 'phase_5')))
        mp.appendDirectory(Filename.fromOsSpecific(str(Path(resource_root) / 'phase_4')))
        mp.appendDirectory(Filename.fromOsSpecific(str(Path(resource_root) / 'phase_3.5')))
        mp.appendDirectory(Filename.fromOsSpecific(str(Path(resource_root) / 'phase_3')))
        from direct.showbase.ShowBase import ShowBase
        base = ShowBase(windowType='none')
        model = base.loader.loadModel(Filename.fromOsSpecific(bam_path))
        return base, model
    except Exception as e:
        raise RuntimeError(
            'Panda3D could not load the BAM. Make sure you run this with Panda3D Python.\n'
            f'BAM: {bam_path}\nDetails: {e}'
        )


def uv_to_pixel(u: float, v: float, width: int, height: int, flip_v: bool) -> tuple[int, int]:
    # Do not hard-wrap UVs; Toontown props sometimes intentionally use outside-0..1 ranges.
    x = int(round(u * (width - 1)))
    y_val = (1.0 - v) if flip_v else v
    y = int(round(y_val * (height - 1)))
    return x, y


def safe_get_uv(reader, row: int):
    try:
        reader.setRow(row)
        uv = reader.getData2f()
        return float(uv[0]), float(uv[1])
    except Exception:
        return None


def extract_uv_edges(model, width: int, height: int, flip_v: bool):
    """Return UV edges as pixel coordinate pairs.

    The extraction walks every GeomNode and decomposes primitives to triangles.
    This is intentionally broad for v1: it draws all UVs on the selected texture.
    """
    from panda3d.core import GeomVertexReader, InternalName

    edges: list[tuple[tuple[int, int], tuple[int, int]]] = []
    geom_count = 0
    tri_count = 0
    texcoord_name = InternalName.getTexcoord()

    nodes = model.findAllMatches('**/+GeomNode')
    for np in nodes:
        gnode = np.node()
        for gi in range(gnode.getNumGeoms()):
            geom = gnode.getGeom(gi)
            vdata = geom.getVertexData()
            try:
                if not vdata.getFormat().hasColumn(texcoord_name):
                    continue
            except Exception:
                # Some Panda versions want a string fallback.
                try:
                    if not vdata.getFormat().hasColumn('texcoord'):
                        continue
                except Exception:
                    continue

            geom_count += 1
            uv_reader = GeomVertexReader(vdata, texcoord_name)

            for pi in range(geom.getNumPrimitives()):
                prim = geom.getPrimitive(pi).decompose()
                for p in range(prim.getNumPrimitives()):
                    start = prim.getPrimitiveStart(p)
                    end = prim.getPrimitiveEnd(p)
                    if end - start < 2:
                        continue
                    verts = []
                    for vi in range(start, end):
                        try:
                            row = prim.getVertex(vi)
                        except Exception:
                            continue
                        uv = safe_get_uv(uv_reader, row)
                        if uv is None:
                            continue
                        u, v = uv
                        if not math.isfinite(u) or not math.isfinite(v):
                            continue
                        verts.append(uv_to_pixel(u, v, width, height, flip_v))
                    if len(verts) >= 2:
                        for i in range(len(verts)):
                            a = verts[i]
                            b = verts[(i + 1) % len(verts)]
                            edges.append((a, b))
                        if len(verts) == 3:
                            tri_count += 1

    return edges, {'geom_count': geom_count, 'edge_count': len(edges), 'triangle_count': tri_count}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='Extract UV wire overlay from a Panda3D BAM model.')
    ap.add_argument('--bam', required=True)
    ap.add_argument('--texture', required=True)
    ap.add_argument('--resource-root', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--config', default=str(HERE / 'config.json'))
    ap.add_argument('--flip-v', choices=('true', 'false'), default=None)
    ap.add_argument('--stroke', type=int, default=None)
    args = ap.parse_args(argv)

    config = load_config(args.config) if os.path.exists(args.config) else {}
    flip_v = config.get('flip_v', True) if args.flip_v is None else (args.flip_v == 'true')
    stroke = int(args.stroke if args.stroke is not None else config.get('uv_overlay_stroke_px', 2))
    color = tuple(config.get('uv_overlay_color_rgba', [0, 255, 255, 220]))
    if len(color) != 4:
        color = (0, 255, 255, 220)

    width, height = image_size(args.texture)
    _base, model = load_panda_model(args.bam, args.resource_root)
    edges, meta = extract_uv_edges(model, width, height, flip_v)

    canvas = RgbaCanvas(width, height)
    for (x0, y0), (x1, y1) in edges:
        canvas.draw_line(x0, y0, x1, y1, color, stroke)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save_png(out)

    meta.update({
        'bam': args.bam,
        'texture': args.texture,
        'overlay': str(out),
        'texture_width': width,
        'texture_height': height,
        'flip_v': flip_v,
        'stroke_px': stroke,
        'color_rgba': list(color),
    })

    # Build the single-document artifacts so the texture + UV overlay can open
    # in ONE Paint.NET tab: a layered .psd (editable layers) and a flattened
    # .uv_combined.png (baked, always-opens fallback). Best-effort: if the
    # texture cannot be read back to pixels, we keep the two-file workflow.
    tex_path = Path(args.texture)
    psd_path = tex_path.with_name(tex_path.stem + '.uv_painter.psd')
    combined_path = tex_path.with_name(tex_path.stem + '.uv_combined.png')
    try:
        tw, th, tex_rgba = read_image_rgba(args.texture)
        if (tw, th) != (width, height):
            raise ValueError(
                f'Texture pixel size {tw}x{th} does not match measured size {width}x{height}.'
            )
        overlay_rgba = bytes(canvas.pixels)
        layers = [('Texture', bytes(tex_rgba)), ('UV Overlay', overlay_rgba)]
        merged = composite_over(width, height, layers)
        save_rgba_png(combined_path, width, height, bytes(merged))
        save_layered_psd(psd_path, width, height, layers, merged)
        meta['psd'] = str(psd_path)
        meta['combined_png'] = str(combined_path)
    except Exception as e:
        meta['single_doc_error'] = str(e)

    save_json(out.with_suffix('.json'), meta)

    print(json.dumps(meta, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
