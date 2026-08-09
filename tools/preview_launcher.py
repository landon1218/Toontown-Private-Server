"""Open the launcher window with fake data, so the skin can be checked offline.

    python tools/preview_launcher.py
    python tools/preview_launcher.py --shot dist/launcher_preview.png --hover play

No network, no install directory, no game: a stub updater stands in for the real
one and the window is fed a made-up manifest.  That is the point -- the layout of
``launcher/ttlauncher/skin.py`` is a table of pixel rectangles measured off the
background render, and the only honest way to check them is to look.

``--shot`` grabs the window to a PNG (needs Pillow, which the launcher itself
never uses).  ``--hover``/``--press`` force a button into that state first, so
the hover and pressed overlays can be compared side by side.
"""

import argparse
import os
import sys
import time
import tkinter as tk

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'launcher'))

from ttlauncher import config as config_mod  # noqa: E402
from ttlauncher import ui as ui_mod          # noqa: E402

SAMPLE = [
    ('1.0.48', '2026-07-29T18:04:11Z',
     'Magic Lamp wish text no longer floats above the Cog.\n'
     'Crate of Explosives hits every Cog in the battle again.'),
    ('1.0.47', '2026-07-21T02:10:00Z',
     'Field Offices: the boss floor now spawns two support Cogs.'),
    ('1.0.46', '2026-07-14T22:41:00Z',
     'Bots walk the streets instead of teleporting between fights. This one '
     'is a long note on purpose, so the wrapping in the news pane gets '
     'exercised by something other than a single tidy line of text.'),
    ('1.0.45', '2026-07-02T19:00:00Z', 'Group Finder.'),
    ('1.0.44', '2026-06-25T19:00:00Z', 'Spectate your friends.'),
]


class StubUpdater:
    def __init__(self, entries=SAMPLE):
        self.entries = entries
        self.manifest_source = 'file:///preview/manifest.json'

    def load_settings(self):
        return {}

    def fetch_changelog_history(self, _body):
        rows = []
        for index in range(40):
            version, released, text = self.entries[index % len(self.entries)]
            rows.append({'version': '%s.%d' % (version, index),
                         'released': released, 'changelog': text})
        return rows


def sample_manifest():
    return {
        'schema': 1,
        'version': SAMPLE[0][0],
        'released': SAMPLE[0][1],
        'changelog': SAMPLE[0][2],
        'changelogs': [{'version': v, 'released': r, 'changelog': c}
                       for v, r, c in SAMPLE],
        'history': {'sha256': 'preview', 'entries': 40},
    }


def build(root, ready=True):
    config = config_mod.Config('', ['file:///preview/manifest.json'],
                               os.path.join(os.path.dirname(__file__),
                                            '_preview_install'),
                               config_mod.BUILD_STAMP)
    app = ui_mod.LauncherApp(root, config=config, updater=StubUpdater(),
                             autostart=False)
    app._handle('manifest', sample_manifest())
    if ready:
        app._handle('ready', 'Up to date (%s). Ready to play!' % SAMPLE[0][0])
        app._handle('progress', ('resources', 480 * 1024 * 1024,
                                 1100 * 1024 * 1024))
    return app


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shot', default=None, help='save a PNG and exit')
    parser.add_argument('--hover', default=None, help='hotspot to hover')
    parser.add_argument('--press', default=None, help='hotspot to press')
    parser.add_argument('--all-news', action='store_true',
                        help='start with the full history loaded')
    parser.add_argument('--not-ready', action='store_true',
                        help='show the pre-update state (PLAY disabled)')
    args = parser.parse_args(argv)

    if os.name == 'nt':
        # Without this, Tk lays out in logical pixels while the screen grab
        # comes back in physical ones and the shot is cropped nonsense.
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001 - old Windows, or no shcore
            pass

    root = tk.Tk()
    app = build(root, ready=not args.not_ready)
    if args.all_news:
        # Through the real path -- worker thread, queue, re-render -- rather
        # than by poking the attributes, so the preview exercises the button.
        app.load_all_news()
        deadline = time.time() + 5
        while not app.showing_all and time.time() < deadline:
            root.update()
            time.sleep(0.05)
    if args.hover:
        app.hotspots[args.hover].set_hover(True)
    if args.press:
        app.hotspots[args.press].set_hover(True)
        app.hotspots[args.press].set_pressed(True)

    if not args.shot:
        root.mainloop()
        return 0

    # The grab reads the screen, so the window has to actually be in front of
    # whatever terminal launched it -- otherwise the shot is somebody's
    # wallpaper, which is exactly what happened the first time.
    root.attributes('-topmost', True)
    root.deiconify()
    root.lift()
    try:
        root.focus_force()
    except tk.TclError:
        pass
    root.update_idletasks()
    root.update()
    root.after(900, root.quit)
    root.mainloop()
    root.update()
    from PIL import ImageGrab
    x = root.winfo_rootx()
    y = root.winfo_rooty()
    box = (x, y, x + root.winfo_width(), y + root.winfo_height())
    image = ImageGrab.grab(box, all_screens=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.shot)), exist_ok=True)
    image.save(args.shot)
    print('wrote %s (%dx%d)' % (args.shot, image.width, image.height))
    root.destroy()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
