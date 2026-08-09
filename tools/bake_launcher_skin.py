"""Bake the launcher's hover/pressed/disabled button art out of the render.

    python tools/bake_launcher_skin.py

The launcher window is one painted image (``resources/launcher/launcher.png``)
with its buttons painted into it, so there is no second render of "the PLAY
button, but lit up".  This makes them: it crops each button rectangle out of the
render, tints it, and writes the result to ``resources/launcher/states/``.  The
launcher swaps those in on hover and press.

Why bake instead of tinting at runtime: Tk has no alpha and no image filters, so
the only thing the launcher itself can do is lay a stippled (dithered) rectangle
over the art -- which at this size looks like a screen door rather than a colour
change.  Pillow is on the dev machine anyway for the art pipeline, and the
resulting files are a few KB, so the tint is done here once.

Re-run this after re-rendering ``launcher.png`` or after moving any rectangle in
``launcher/ttlauncher/skin.py`` -- the crops come straight from that table.  Then
``python launcher/build_launcher.py --sync`` copies them into the package.
"""

import argparse
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'launcher'))

SOURCE = os.path.join(REPO, 'resources', 'launcher', 'launcher.png')
TARGET = os.path.join(REPO, 'resources', 'launcher', 'states')

# How far the pressed art slides down, in pixels. Two is enough to read as a
# button going in without the label visibly leaving its painted socket.
PRESS_DROP = 2


def regions():
    """(name, rect) for everything that gets a baked state, from the skin."""
    from ttlauncher import skin
    items = [('play', skin.PLAY_RECT)]
    for name, _label, span in skin.BOTTOM_BUTTONS:
        items.append((name, skin.bottom_rect(span)))
    return items


def hover_image(crop):
    """Lit up, not washed out: a little brighter, a little more saturated."""
    from PIL import ImageEnhance
    out = ImageEnhance.Brightness(crop).enhance(1.13)
    return ImageEnhance.Color(out).enhance(1.12)


def press_image(crop):
    """Pushed in: darker, slid down, with a shadow across the top edge."""
    from PIL import Image, ImageEnhance
    dark = ImageEnhance.Brightness(crop).enhance(0.80)
    width, height = dark.size
    out = Image.new('RGB', (width, height))
    # Fill the gap the slide leaves with a darker copy of the top edge, so the
    # button looks recessed rather than detached from its socket.
    top = ImageEnhance.Brightness(
        dark.crop((0, 0, width, 1)).resize((width, PRESS_DROP + 2))
    ).enhance(0.62)
    out.paste(top, (0, 0))
    out.paste(dark.crop((0, 0, width, height - PRESS_DROP)), (0, PRESS_DROP))
    return out


def disabled_image(crop):
    """Not yet: drained of colour and dimmed, but still legible."""
    from PIL import ImageEnhance
    out = ImageEnhance.Color(crop).enhance(0.28)
    return ImageEnhance.Brightness(out).enhance(0.86)


STATES = (('hover', hover_image), ('press', press_image),
          ('dim', disabled_image))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', default=SOURCE)
    parser.add_argument('--target', default=TARGET)
    args = parser.parse_args(argv)

    try:
        from PIL import Image
    except ImportError:
        raise SystemExit(
            'Pillow is needed to bake the skin (the launcher itself does not '
            'use it).\n  pip install pillow')

    if not os.path.isfile(args.source):
        raise SystemExit('no launcher render at %s' % args.source)
    render = Image.open(args.source).convert('RGB')
    os.makedirs(args.target, exist_ok=True)

    written = 0
    for name, rect in regions():
        crop = render.crop(rect)
        for state, function in STATES:
            path = os.path.join(args.target, '%s_%s.png' % (name, state))
            function(crop).save(path, optimize=True)
            written += 1
        print('  %-16s %dx%d' % (name, crop.width, crop.height))
    print('')
    print('Wrote %d state images to %s' % (written, args.target))
    print('Now run:  python launcher/build_launcher.py --sync')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
