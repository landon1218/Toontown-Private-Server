"""The classic launcher skin: one background render, plus hotspots over it.

The whole window is a single 750x500 image -- the same layout Toontown Online
shipped with -- drawn into a Canvas.  Every control is a *region* of that image
rather than a widget: there is no Tk button anywhere in the front end, because a
Tk button cannot be made to look like a painted one, and the render already has
the art.

Two consequences worth knowing before editing this file:

*  The rectangles in ``REGIONS`` are measured off ``assets/launcher.png`` in
   image pixels.  Re-render the art and they have to be re-measured; nothing
   derives them automatically.
*  Hit testing is done in Python against those rectangles (see :class:`Hotspots`)
   instead of with canvas item tags.  Tk has no alpha, so an "invisible but
   clickable" item does not exist -- an item is either painted over the art or
   not clickable at all.

Hover, pressed and disabled states are *baked* images: ``tools/bake_launcher_
skin.py`` crops each button out of the render, tints it, and drops the result in
``assets/states/``, which this module lays over the region.  Tk has no alpha and
no image filters, so the alternative -- a stippled rectangle -- is a visible
dither pattern at this size, and it is only kept as the fallback for when the
state art is missing.
"""

import os
import sys
import tkinter as tk

WIDTH = 750
HEIGHT = 500

BACKGROUND_FILE = 'launcher.png'

# --- regions, in background-image pixels ---------------------------------
# The big red button.
PLAY_RECT = (471, 146, 684, 231)

# The white paper on the left.  The news list gets the top of it; the status
# line, detail line and progress bar sit underneath, still on the paper, so the
# scene art on the right is never covered by chrome.
NEWS_RECT = (22, 70, 366, 400)
STATUS_POS = (24, 403)
DETAIL_POS = (24, 419)
PROGRESS_RECT = (26, 432, 362, 446)
NEWS_TEXT_WIDTH = NEWS_RECT[2] - NEWS_RECT[0] - 26   # room for the scrollbar

# Small print, right-aligned on the paper beside the "Game News" plaque.
VERSION_POS = (362, 26)

# The strip of blue buttons along the bottom, measured from the render.
BOTTOM_Y = (468, 494)
BOTTOM_BUTTONS = (
    ('report_bug', 'Report a Bug', (8, 120)),
    ('players_guide', "Player's Guide", (132, 244)),
    ('homepage', 'Homepage', (256, 368)),
    ('create_account', 'Create Account', (380, 491)),
    ('manage_account', 'Manage Account', (503, 615)),
    ('quit', 'Quit', (628, 739)),
)

# --- palette pulled off the render ---------------------------------------
PAPER_INK = '#2b2b28'
PAPER_INK_MUTED = '#6b6b62'
PAPER_RULE = '#c9c7b4'
LINK_BLUE = '#1c56a8'
PROGRESS_TROUGH = '#efece0'
PROGRESS_EDGE = '#8a7a55'
PROGRESS_FILL = '#f2b21c'

# Comic Sans is what Toontown's own UI used, and it is on every Windows box we
# ship to.  Tk falls back on its own if it is missing, so this is safe to state
# plainly rather than probing the font list.
FONT = 'Comic Sans MS'
FONT_TITLE = (FONT, 10, 'bold')
FONT_BODY = (FONT, 9)
FONT_SMALL = (FONT, 8)
FONT_TINY = (FONT, 7)


def bottom_rect(span):
    """(x0, x1) of a bottom button -> the full rectangle."""
    return (span[0], BOTTOM_Y[0], span[1], BOTTOM_Y[1])


def asset_path(name=BACKGROUND_FILE):
    """Where the skin art lives, frozen or not.

    PyInstaller unpacks ``--add-data`` into ``sys._MEIPASS``; running from the
    repo it sits beside this module.  The repo copy in ``resources/launcher`` is
    the master -- ``build_launcher.py --sync`` copies it in here.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [os.path.join(here, 'assets', name)]
    base = getattr(sys, '_MEIPASS', None)
    if base:
        candidates.insert(0, os.path.join(base, 'ttlauncher', 'assets', name))
        candidates.insert(1, os.path.join(base, 'assets', name))
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def load_background(master):
    """The background render as a PhotoImage, or ``None`` if it is missing.

    Tk 8.6 reads PNG natively, so this needs no imaging library -- which matters,
    because the launcher freezes into one exe with nothing but the standard
    library in it.
    """
    path = asset_path()
    if not path:
        return None
    try:
        return tk.PhotoImage(master=master, file=path)
    except tk.TclError:
        return None


STATE_DIR = 'states'
STATE_NAMES = ('hover', 'press', 'dim')


def load_states(master):
    """Baked button art as ``{button: {state: PhotoImage}}``.

    Missing files are simply absent from the mapping; :class:`Hotspot` falls
    back to a stippled overlay for anything it does not get an image for, so a
    half-baked ``states/`` directory still produces a working window.
    """
    images = {}
    for name, _label, _span in BOTTOM_BUTTONS:
        images.setdefault(name, {})
    images.setdefault('play', {})
    for button in list(images):
        for state in STATE_NAMES:
            path = asset_path(os.path.join(STATE_DIR,
                                           '%s_%s.png' % (button, state)))
            if not path:
                continue
            try:
                images[button][state] = tk.PhotoImage(master=master, file=path)
            except tk.TclError:
                pass
    return images


def _stipple_supported(canvas):
    try:
        item = canvas.create_rectangle(-20, -20, -10, -10, fill='#ffffff',
                                       stipple='gray25', outline='')
    except tk.TclError:
        return False
    canvas.delete(item)
    return True


class Hotspot:
    """One clickable rectangle of the background art.

    Draws nothing of its own until the pointer arrives: hover lightens the
    region, press darkens it and lays a dark inner edge over it so the painted
    button reads as pushed in.
    """

    def __init__(self, canvas, name, rect, command=None, stipple=True,
                 enabled=True, images=None):
        self.canvas = canvas
        self.name = name
        self.rect = rect
        self.command = command
        self.enabled = enabled
        # PhotoImages have to outlive this call or Tk collects them and the
        # canvas draws nothing where the button was.
        self.images = dict(images or {})
        x0, y0, x1, y1 = rect

        if self.images:
            def overlay(state):
                image = self.images.get(state)
                if image is None:
                    return canvas.create_rectangle(
                        x0, y0, x1, y1, outline='', state='hidden')
                return canvas.create_image(x0, y0, anchor='nw', image=image,
                                           state='hidden')
            self.hover = overlay('hover')
            self.press = overlay('press')
            self.dim = overlay('dim')
        elif stipple:
            self.hover = canvas.create_rectangle(
                x0, y0, x1, y1, fill='#ffffff', stipple='gray25', outline='',
                state='hidden')
            self.press = canvas.create_rectangle(
                x0, y0, x1, y1, fill='#000000', stipple='gray50', outline='',
                state='hidden')
            self.dim = canvas.create_rectangle(
                x0, y0, x1, y1, fill='#5a5a5a', stipple='gray50', outline='',
                state='hidden')
        else:
            # No stipples: outline the region instead of tinting it. Uglier,
            # but it never paints a solid slab over the artwork.
            self.hover = canvas.create_rectangle(
                x0, y0, x1, y1, outline='#ffffff', width=2, state='hidden')
            self.press = canvas.create_rectangle(
                x0, y0, x1, y1, outline='#000000', width=2, state='hidden')
            self.dim = canvas.create_rectangle(
                x0, y0, x1, y1, outline='#5a5a5a', width=1, state='hidden')
        self.edge = canvas.create_rectangle(
            x0 + 1, y0 + 1, x1 - 1, y1 - 1, outline='#3a0d0d', width=2,
            state='hidden')
        self.set_enabled(enabled)

    def contains(self, x, y):
        x0, y0, x1, y1 = self.rect
        return x0 <= x <= x1 and y0 <= y <= y1

    def _show(self, item, visible):
        self.canvas.itemconfigure(item, state='normal' if visible else 'hidden')

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        self._show(self.dim, not self.enabled)
        if not self.enabled:
            self.set_hover(False)
            self.set_pressed(False)

    def set_hover(self, hovering):
        self._show(self.hover, bool(hovering) and self.enabled)

    def set_pressed(self, pressed):
        pressed = bool(pressed) and self.enabled
        self._show(self.press, pressed)
        # The baked pressed art already carries its own recessed edge; the
        # drawn one is only there to sell the stippled fallback.
        self._show(self.edge, pressed and not self.images)

    def invoke(self):
        if self.enabled and self.command:
            self.command()


class Hotspots:
    """Mouse dispatch for a set of :class:`Hotspot` regions on one canvas."""

    def __init__(self, canvas, images=None):
        self.canvas = canvas
        self.stipple = _stipple_supported(canvas)
        self.images = images or {}
        self.spots = {}
        self._hovered = None
        self._armed = None
        canvas.bind('<Motion>', self._on_motion)
        canvas.bind('<Leave>', self._on_leave)
        canvas.bind('<Button-1>', self._on_press)
        canvas.bind('<ButtonRelease-1>', self._on_release)

    def add(self, name, rect, command=None, enabled=True):
        spot = Hotspot(self.canvas, name, rect, command,
                       stipple=self.stipple, enabled=enabled,
                       images=self.images.get(name))
        self.spots[name] = spot
        return spot

    def __getitem__(self, name):
        return self.spots[name]

    def get(self, name):
        return self.spots.get(name)

    def _at(self, x, y):
        for spot in self.spots.values():
            if spot.contains(x, y):
                return spot
        return None

    def _on_motion(self, event):
        spot = self._at(event.x, event.y)
        if spot is not self._hovered:
            if self._hovered is not None:
                self._hovered.set_hover(False)
            self._hovered = spot
            if spot is not None:
                spot.set_hover(True)
            self.canvas.configure(
                cursor='hand2' if (spot and spot.enabled) else '')
        if self._armed is not None:
            # Dragging off a pressed button releases it, the way every other
            # button on the machine behaves.
            self._armed.set_pressed(self._armed is spot)

    def _on_leave(self, _event=None):
        if self._hovered is not None:
            self._hovered.set_hover(False)
            self._hovered = None
        if self._armed is not None:
            self._armed.set_pressed(False)
        self.canvas.configure(cursor='')

    def _on_press(self, event):
        spot = self._at(event.x, event.y)
        if spot is not None and spot.enabled:
            self._armed = spot
            spot.set_pressed(True)

    def _on_release(self, event):
        spot = self._armed
        self._armed = None
        if spot is None:
            return
        spot.set_pressed(False)
        if spot.contains(event.x, event.y):
            spot.invoke()


class ProgressBar:
    """A drawn progress bar. Canvas items, so it sits on the paper seamlessly."""

    def __init__(self, canvas, rect=PROGRESS_RECT):
        self.canvas = canvas
        self.rect = rect
        x0, y0, x1, y1 = rect
        self.trough = canvas.create_rectangle(
            x0, y0, x1, y1, fill=PROGRESS_TROUGH, outline=PROGRESS_EDGE,
            width=1, state='hidden')
        self.bar = canvas.create_rectangle(
            x0 + 2, y0 + 2, x0 + 2, y1 - 2, fill=PROGRESS_FILL, outline='',
            state='hidden')
        self.fraction = 0.0
        self.visible = False

    def set(self, fraction):
        x0, y0, x1, y1 = self.rect
        self.fraction = max(0.0, min(1.0, float(fraction or 0.0)))
        width = (x1 - x0 - 4) * self.fraction
        self.canvas.coords(self.bar, x0 + 2, y0 + 2, x0 + 2 + width, y1 - 2)
        self.show(True)

    def show(self, visible):
        self.visible = bool(visible)
        state = 'normal' if self.visible else 'hidden'
        self.canvas.itemconfigure(self.trough, state=state)
        self.canvas.itemconfigure(self.bar, state=state)


class NewsPane:
    """The scrolling release-notes list that lives on the paper.

    A child Canvas rather than a Text widget, and for one reason: the paper in
    the render is not a flat colour -- it shades from white at the top to a
    warmer tone at the bottom -- so any widget with a solid background sits on it
    as a visible patch.  This canvas paints the *same background image*, offset
    so its paper lines up with the window's, and scrolls the text over it.  The
    background item is re-anchored on every scroll so it stays put while the
    notes move.
    """

    PAD_X = 8
    PAD_Y = 6
    ENTRY_GAP = 10

    def __init__(self, parent, background, rect=NEWS_RECT):
        self.rect = rect
        x0, y0, x1, y1 = rect
        self.width = x1 - x0
        self.height = y1 - y0
        self.background = background
        self.canvas = tk.Canvas(parent, width=self.width, height=self.height,
                                highlightthickness=0, bd=0, takefocus=0)
        if background is None:
            self.canvas.configure(bg='#fbfbf6')
        self.bg_item = None
        if background is not None:
            self.bg_item = self.canvas.create_image(-x0, -y0, anchor='nw',
                                                    image=background)
        self.content_height = self.height
        self.link_command = None
        self._link_item = None
        self._scroll_track = None
        self._scroll_thumb = None
        self._drag_origin = None

        self.canvas.bind('<MouseWheel>', self._on_wheel)
        self.canvas.bind('<Button-4>', lambda e: self._scroll_by(-3))
        self.canvas.bind('<Button-5>', lambda e: self._scroll_by(3))
        self.canvas.bind('<Button-1>', self._on_click)
        self.canvas.bind('<Motion>', self._on_motion)
        self.canvas.bind('<B1-Motion>', self._on_drag)
        self.canvas.bind('<ButtonRelease-1>', self._on_release)

    # ---- content ---------------------------------------------------------
    def set_entries(self, entries, link_text=None, link_command=None,
                    empty_text='No release notes yet.'):
        """Draw the list. ``entries`` are ``(heading, body)`` pairs."""
        self.canvas.delete('content')
        self._link_item = None
        self.link_command = link_command
        y = self.PAD_Y
        text_width = self.width - self.PAD_X * 2 - 14

        if not entries:
            self.canvas.create_text(self.PAD_X, y, anchor='nw',
                                    text=empty_text, fill=PAPER_INK_MUTED,
                                    font=FONT_BODY, width=text_width,
                                    tags='content')
            y += 24
        for index, (heading, body) in enumerate(entries):
            if index:
                self.canvas.create_line(self.PAD_X, y, self.PAD_X + text_width,
                                        y, fill=PAPER_RULE, tags='content')
                y += self.ENTRY_GAP
            item = self.canvas.create_text(self.PAD_X, y, anchor='nw',
                                           text=heading, fill=PAPER_INK,
                                           font=FONT_TITLE, width=text_width,
                                           tags='content')
            y = self.canvas.bbox(item)[3] + 2
            item = self.canvas.create_text(self.PAD_X, y, anchor='nw',
                                           text=body or '(no notes)',
                                           fill=PAPER_INK, font=FONT_BODY,
                                           width=text_width, tags='content')
            y = self.canvas.bbox(item)[3] + self.ENTRY_GAP

        if link_text:
            y += 2
            self._link_item = self.canvas.create_text(
                self.PAD_X, y, anchor='nw', text=link_text, fill=LINK_BLUE,
                font=FONT_SMALL, width=text_width, tags='content')
            y = self.canvas.bbox(self._link_item)[3] + self.PAD_Y

        self.content_height = max(self.height, y + self.PAD_Y)
        self.canvas.configure(scrollregion=(0, 0, self.width,
                                            self.content_height))
        self.canvas.yview_moveto(0.0)
        self._sync_background()
        self._draw_scrollbar()

    # ---- scrolling -------------------------------------------------------
    def _sync_background(self):
        if self.bg_item is not None:
            self.canvas.coords(self.bg_item, -self.rect[0],
                               -self.rect[1] + self.canvas.canvasy(0))
        self._place_thumb()

    def _scroll_by(self, units):
        if self.content_height <= self.height:
            return
        self.canvas.yview_scroll(units, 'units')
        self._sync_background()

    def _on_wheel(self, event):
        self._scroll_by(-1 if event.delta > 0 else 1)

    # ---- the scrollbar ---------------------------------------------------
    def _draw_scrollbar(self):
        self.canvas.delete('scroll')
        self._scroll_track = self._scroll_thumb = None
        if self.content_height <= self.height:
            return
        x = self.width - 10
        self._scroll_track = self.canvas.create_rectangle(
            x, self.PAD_Y, x + 6, self.height - self.PAD_Y,
            fill='#e6e3d4', outline='#bdb9a4', tags='scroll')
        self._scroll_thumb = self.canvas.create_rectangle(
            x, self.PAD_Y, x + 6, self.PAD_Y + 40, fill='#9a8f6d',
            outline='#6f6549', tags='scroll')
        self._place_thumb()

    def _place_thumb(self):
        if not self._scroll_thumb:
            return
        top = self.PAD_Y
        bottom = self.height - self.PAD_Y
        span = bottom - top
        visible = self.height / float(self.content_height)
        thumb = max(24, span * visible)
        first, _last = self.canvas.yview()
        y = top + (span - thumb) * first
        x = self.width - 10
        # The scrollbar rides with the view, so it lives in canvas coordinates.
        offset = self.canvas.canvasy(0)
        self.canvas.coords(self._scroll_track, x, top + offset, x + 6,
                           bottom + offset)
        self.canvas.coords(self._scroll_thumb, x, y + offset, x + 6,
                           y + thumb + offset)

    # ---- mouse -----------------------------------------------------------
    def _thumb_hit(self, event):
        if not self._scroll_thumb:
            return False
        x0, y0, x1, y1 = self.canvas.coords(self._scroll_thumb)
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        return x0 - 4 <= x <= x1 + 4 and y0 <= y <= y1

    def _link_hit(self, event):
        if not self._link_item:
            return False
        x0, y0, x1, y1 = self.canvas.bbox(self._link_item)
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        return x0 <= x <= x1 and y0 <= y <= y1

    def _on_motion(self, event):
        over = self._link_hit(event) or self._thumb_hit(event)
        self.canvas.configure(cursor='hand2' if over else '')

    def _on_click(self, event):
        if self._thumb_hit(event):
            # Widget coordinates, not canvas ones: canvasy() moves with the very
            # scroll this drag is producing, which makes the thumb chase itself.
            self._drag_origin = (event.y, self.canvas.yview()[0])
            return
        self._drag_origin = None
        if self._link_hit(event) and self.link_command:
            self.link_command()

    def _on_drag(self, event):
        if not self._drag_origin or self.content_height <= self.height:
            return
        start_y, start_first = self._drag_origin
        span = (self.height - self.PAD_Y * 2)
        delta = (event.y - start_y) / float(span)
        self.canvas.yview_moveto(max(0.0, min(1.0, start_first + delta)))
        self._sync_background()

    def _on_release(self, _event=None):
        self._drag_origin = None
