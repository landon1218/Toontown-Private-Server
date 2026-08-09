from __future__ import annotations

import json
import os
import re
import struct
import zlib
from pathlib import Path
from typing import Iterable, Optional

TEXTURE_EXTS = ('.png', '.jpg', '.jpeg', '.rgb', '.tga', '.tif', '.tiff', '.bmp')


def norm_path(path: str | os.PathLike) -> str:
    return str(path).replace('\\', '/')


def load_config(config_path: str | os.PathLike) -> dict:
    with open(config_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_json(path: str | os.PathLike, data: dict) -> None:
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)


def png_size(path: str | os.PathLike) -> tuple[int, int]:
    """Return PNG dimensions without Pillow."""
    with open(path, 'rb') as f:
        sig = f.read(24)
    if len(sig) < 24 or sig[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError(f'Not a PNG file: {path}')
    width, height = struct.unpack('>II', sig[16:24])
    return int(width), int(height)


def image_size(path: str | os.PathLike) -> tuple[int, int]:
    """Currently supports PNG exactly; falls back to Panda3D for other formats if available."""
    suffix = Path(path).suffix.lower()
    if suffix == '.png':
        return png_size(path)
    try:
        from panda3d.core import PNMImage
        img = PNMImage()
        if not img.read(str(path)):
            raise ValueError(f'Panda3D could not read image: {path}')
        return int(img.getXSize()), int(img.getYSize())
    except Exception as e:
        raise ValueError(f'Could not determine image size for {path}. PNG is safest for v1. Details: {e}')


def _dedupe(seq: Iterable[str]) -> list[str]:
    seen = set()
    out = []
    for item in seq:
        key = norm_path(item).lower()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def scan_bam_for_texture_strings(bam_path: str | os.PathLike) -> list[str]:
    """Find texture-like strings embedded in a BAM binary.

    This is intentionally only a fallback/shortcut. Panda3D inspection is better
    when available, but this works well for many Toontown custom props.
    """
    data = Path(bam_path).read_bytes()
    pattern = rb'[A-Za-z0-9_./\\: -]{2,}\.(?:png|jpg|jpeg|rgb|tga|tif|tiff|bmp)'
    hits = []
    for m in re.finditer(pattern, data, flags=re.IGNORECASE):
        raw = m.group(0)
        # Strip common binary/string-prefix junk.
        text = raw.decode('latin1', errors='ignore').strip('\x00 \t\r\n')
        text = text.replace('\\', '/')
        # If the string has binary garbage before a phase path, keep phase_*.
        phase_idx = text.lower().find('phase_')
        maps_idx = text.lower().find('maps/')
        if phase_idx > 0:
            text = text[phase_idx:]
        elif maps_idx > 0:
            text = text[maps_idx:]
        hits.append(text)
    return _dedupe(hits)


def resolve_texture_reference(ref: str, bam_path: str | os.PathLike, resource_root: str | os.PathLike, maps_dirs: list[str]) -> Optional[str]:
    ref = ref.strip().replace('\\', '/')
    if not ref:
        return None

    candidates: list[Path] = []
    ref_path = Path(ref)
    root = Path(resource_root)
    bam_dir = Path(bam_path).parent

    if ref_path.is_absolute():
        candidates.append(ref_path)
    else:
        candidates.append(root / ref)
        candidates.append(bam_dir / ref)
        # Many Toontown model refs are just a filename, while textures live in phase_X/maps.
        base = Path(ref).name
        for d in maps_dirs:
            candidates.append(root / d / base)
        # If ref starts with maps/foo.png, test each phase_X/maps/foo.png.
        if ref.lower().startswith('maps/'):
            base = ref.split('/', 1)[1]
            for d in maps_dirs:
                candidates.append(root / d / base)

    for c in candidates:
        try:
            if c.exists() and c.is_file():
                return str(c)
        except OSError:
            pass
    return None


def guess_texture_by_model_name(bam_path: str | os.PathLike, resource_root: str | os.PathLike, maps_dirs: list[str]) -> Optional[str]:
    """Toontown custom prop fallback: pumpkin_muffin.bam -> pumpkin_muffin.png, etc."""
    stem = Path(bam_path).stem
    root = Path(resource_root)
    stems = [stem]
    # Common animation suffixes.
    for suffix in ('-mod', '-chan'):
        if stem.endswith(suffix):
            stems.append(stem[:-len(suffix)])
    # Common custom naming variants.
    stems += [stem.replace('-', '_'), stem.replace('_', '-')]
    stems = _dedupe(stems)

    candidates = []
    for d in maps_dirs:
        maps = root / d
        for s in stems:
            for ext in TEXTURE_EXTS:
                candidates.append(maps / f'{s}{ext}')
                candidates.append(maps / f'{s}_texture{ext}')
                candidates.append(maps / f'{s}-texture{ext}')

    for c in candidates:
        if c.exists() and c.is_file():
            return str(c)
    return None


def find_texture_for_bam(
    bam_path: str | os.PathLike,
    resource_root: str | os.PathLike,
    maps_dirs: list[str],
    known_aliases: Optional[dict[str, str]] = None,
) -> tuple[Optional[str], list[str]]:
    """Return best texture path and all detected candidates."""
    candidates: list[str] = []

    for ref in scan_bam_for_texture_strings(bam_path):
        resolved = resolve_texture_reference(ref, bam_path, resource_root, maps_dirs)
        if resolved:
            candidates.append(resolved)

    if known_aliases:
        stem = Path(bam_path).stem.lower()
        for key, ref in known_aliases.items():
            if stem == key.lower():
                resolved = resolve_texture_reference(ref, bam_path, resource_root, maps_dirs)
                if resolved:
                    candidates.append(resolved)

    guessed = guess_texture_by_model_name(bam_path, resource_root, maps_dirs)
    if guessed:
        candidates.append(guessed)

    candidates = _dedupe(candidates)
    return (candidates[0] if candidates else None), candidates


class RgbaCanvas:
    def __init__(self, width: int, height: int):
        self.width = int(width)
        self.height = int(height)
        self.pixels = bytearray(self.width * self.height * 4)

    def blend_pixel(self, x: int, y: int, rgba: tuple[int, int, int, int]):
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return
        r, g, b, a = [max(0, min(255, int(v))) for v in rgba]
        idx = (y * self.width + x) * 4
        dst_a = self.pixels[idx + 3]
        # Simple source-over blend, good enough for UV lines.
        src_af = a / 255.0
        dst_af = dst_a / 255.0
        out_af = src_af + dst_af * (1.0 - src_af)
        if out_af <= 0:
            return
        for off, src in enumerate((r, g, b)):
            dst = self.pixels[idx + off]
            out = int((src * src_af + dst * dst_af * (1.0 - src_af)) / out_af)
            self.pixels[idx + off] = max(0, min(255, out))
        self.pixels[idx + 3] = max(0, min(255, int(out_af * 255)))

    def draw_point(self, x: int, y: int, rgba: tuple[int, int, int, int], stroke: int = 1):
        radius = max(0, int(stroke) // 2)
        if radius <= 0:
            self.blend_pixel(x, y, rgba)
            return
        for yy in range(y - radius, y + radius + 1):
            for xx in range(x - radius, x + radius + 1):
                self.blend_pixel(xx, yy, rgba)

    def draw_line(self, x0: int, y0: int, x1: int, y1: int, rgba: tuple[int, int, int, int], stroke: int = 1):
        x0, y0, x1, y1 = map(int, (x0, y0, x1, y1))
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        x, y = x0, y0
        while True:
            self.draw_point(x, y, rgba, stroke)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy

    def save_png(self, path: str | os.PathLike):
        save_rgba_png(path, self.width, self.height, bytes(self.pixels))


def save_rgba_png(path: str | os.PathLike, width: int, height: int, rgba_bytes: bytes) -> None:
    """Write a non-interlaced 8-bit RGBA PNG with only stdlib."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)

    if len(rgba_bytes) != width * height * 4:
        raise ValueError('RGBA byte length does not match dimensions')

    raw = bytearray()
    row_bytes = width * 4
    for y in range(height):
        raw.append(0)  # filter type 0
        start = y * row_bytes
        raw.extend(rgba_bytes[start:start + row_bytes])

    png = bytearray()
    png.extend(b'\x89PNG\r\n\x1a\n')
    png.extend(chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)))
    png.extend(chunk(b'IDAT', zlib.compress(bytes(raw), 9)))
    png.extend(chunk(b'IEND', b''))
    Path(path).write_bytes(bytes(png))


# ---------------------------------------------------------------------------
# Single-document helpers: read a texture back to RGBA, composite layers, and
# write a layered Photoshop (.psd) file so the texture and UV overlay can live
# in ONE Paint.NET tab instead of two.
# ---------------------------------------------------------------------------

def read_image_rgba(path: str | os.PathLike) -> tuple[int, int, bytearray]:
    """Read any image into (width, height, RGBA bytes).

    Tries Pillow first (fast), then Panda3D's PNMImage (always available in the
    Panda python this tool runs under). Raises if neither can read it.
    """
    # Fast path: Pillow, if installed.
    try:
        from PIL import Image  # type: ignore
        im = Image.open(path).convert('RGBA')
        w, h = im.size
        return int(w), int(h), bytearray(im.tobytes())
    except Exception:
        pass

    # Reliable path: Panda3D PNMImage.
    from panda3d.core import PNMImage  # type: ignore
    img = PNMImage()
    if not img.read(str(path)):
        raise ValueError(f'Could not read image for RGBA extraction: {path}')
    w = int(img.getXSize())
    h = int(img.getYSize())
    maxval = float(img.getMaxval()) or 255.0
    scale = 255.0 / maxval
    has_alpha = img.hasAlpha()
    buf = bytearray(w * h * 4)
    idx = 0
    for y in range(h):
        for x in range(w):
            buf[idx] = int(round(img.getRedVal(x, y) * scale)) & 0xFF
            buf[idx + 1] = int(round(img.getGreenVal(x, y) * scale)) & 0xFF
            buf[idx + 2] = int(round(img.getBlueVal(x, y) * scale)) & 0xFF
            buf[idx + 3] = (int(round(img.getAlphaVal(x, y) * scale)) & 0xFF) if has_alpha else 255
            idx += 4
    return w, h, buf


def composite_over(width: int, height: int, layers: list[tuple[str, bytes]]) -> bytearray:
    """Flatten a bottom-to-top list of (name, RGBA bytes) with source-over blending."""
    out = bytearray(width * height * 4)  # starts fully transparent
    n = width * height
    for _name, src in layers:
        for i in range(n):
            j = i * 4
            sa = src[j + 3] / 255.0
            if sa <= 0.0:
                continue
            if sa >= 1.0:
                out[j] = src[j]
                out[j + 1] = src[j + 1]
                out[j + 2] = src[j + 2]
                out[j + 3] = 255
                continue
            da = out[j + 3] / 255.0
            oa = sa + da * (1.0 - sa)
            if oa <= 0.0:
                continue
            inv = da * (1.0 - sa)
            out[j] = int((src[j] * sa + out[j] * inv) / oa)
            out[j + 1] = int((src[j + 1] * sa + out[j + 1] * inv) / oa)
            out[j + 2] = int((src[j + 2] * sa + out[j + 2] * inv) / oa)
            out[j + 3] = int(oa * 255)
    return out


def _split_channels(rgba: bytes, n: int) -> tuple[bytearray, bytearray, bytearray, bytearray]:
    r = bytearray(n)
    g = bytearray(n)
    b = bytearray(n)
    a = bytearray(n)
    for i in range(n):
        j = i * 4
        r[i] = rgba[j]
        g[i] = rgba[j + 1]
        b[i] = rgba[j + 2]
        a[i] = rgba[j + 3]
    return r, g, b, a


def save_layered_psd(
    path: str | os.PathLike,
    width: int,
    height: int,
    layers: list[tuple[str, bytes]],
    merged_rgba: bytes | None = None,
) -> None:
    """Write a minimal, valid 8-bit RGBA .psd with N layers (bottom-to-top).

    Uses raw (uncompressed) channel data for simplicity/robustness. Paint.NET
    5.1+ opens this natively with each layer intact.
    """
    def be16(v: int) -> bytes:
        return struct.pack('>H', v)

    def be32(v: int) -> bytes:
        return struct.pack('>I', v)

    def s16(v: int) -> bytes:
        return struct.pack('>h', v)

    n = width * height
    channel_ids = (0, 1, 2, -1)  # R, G, B, transparency(alpha)

    # File header: 4 channels, 8-bit, RGB color mode (3).
    header = b'8BPS' + be16(1) + (b'\x00' * 6) + be16(4) + be32(height) + be32(width) + be16(8) + be16(3)
    color_mode_data = be32(0)
    image_resources = be32(0)

    layer_records = bytearray()
    channel_image_data = bytearray()

    for name, rgba in layers:
        r, g, b, a = _split_channels(rgba, n)
        planes = {0: r, 1: g, 2: b, -1: a}

        rec = bytearray()
        rec += be32(0) + be32(0) + be32(height) + be32(width)  # top, left, bottom, right
        rec += be16(len(channel_ids))
        for cid in channel_ids:
            rec += s16(cid) + be32(2 + n)  # channel length = 2 (compression) + raw bytes
        rec += b'8BIM' + b'norm'          # blend mode signature + key
        rec += bytes([255, 0, 0, 0])       # opacity=255, clipping=0, flags=0(visible), filler=0

        extra = bytearray()
        extra += be32(0)  # layer mask data length
        extra += be32(0)  # blending ranges length
        nm = name.encode('latin1', 'replace')[:255]
        pascal = bytes([len(nm)]) + nm
        pascal += b'\x00' * ((4 - (len(pascal) % 4)) % 4)  # pad to multiple of 4
        extra += pascal
        rec += be32(len(extra)) + extra

        layer_records += rec
        for cid in channel_ids:
            channel_image_data += be16(0) + bytes(planes[cid])  # compression 0 = raw

    layers_info = be16(len(layers)) + bytes(layer_records) + bytes(channel_image_data)
    if len(layers_info) % 2 == 1:
        layers_info += b'\x00'
    layer_info_section = be32(len(layers_info)) + layers_info
    layer_and_mask = layer_info_section + be32(0)  # global layer mask info length = 0
    layer_and_mask_section = be32(len(layer_and_mask)) + layer_and_mask

    if merged_rgba is None:
        merged_rgba = composite_over(width, height, layers)
    mr, mg, mb, ma = _split_channels(merged_rgba, n)
    image_data_section = be16(0) + bytes(mr) + bytes(mg) + bytes(mb) + bytes(ma)

    with open(path, 'wb') as f:
        f.write(header)
        f.write(color_mode_data)
        f.write(image_resources)
        f.write(layer_and_mask_section)
        f.write(image_data_section)
