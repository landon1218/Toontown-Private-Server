"""The launcher window: the original Toontown Online front end, redrawn.

Tkinter because it is in the standard library: the launcher must freeze into one
exe with no wheels to build for a machine that is not ours.

The window is one 750x500 render (``ttlauncher/assets/launcher.png``) in a
Canvas, with every control hit-tested as a region of that image -- see
:mod:`ttlauncher.skin` for the geometry and the hover/pressed overlays.  Nothing
here is a Tk widget except the news pane, and that is a canvas too.

All network and disk work happens on a worker thread and reports back through a
queue that the Tk main loop drains on a timer.  Touching widgets from the worker
would be a race, and a launcher that hangs its window while downloading a
gigabyte looks broken to the person waiting on it.

This window asks the player for nothing.  Signup and login both live in the
game, where the account creation screen takes the access key and the server ties
it to the account, so there is nothing left for the launcher to collect: check,
download, play.
"""

import queue
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import messagebox

from . import changelog as changelog_mod
from . import config as config_mod
from . import skin
from .updater import UpdateError, Updater

# The bottom strip is stubbed until the sites behind it exist. Put a URL here
# and that button starts opening it -- the wiring below already handles it.
LINKS = {
    'report_bug': None,
    'players_guide': None,
    'homepage': None,
    'create_account': None,
    'manage_account': None,
}

STUB_TEXT = {
    'report_bug': 'Bug reports are not set up yet. For now, tell Landon '
                  'directly and include the log from client/logs.',
    'players_guide': "The player's guide has not been written yet.",
    'homepage': 'There is no website yet.',
    'create_account': 'Accounts are created inside the game: press PLAY, then '
                      '"Create Account" on the login screen, and enter your '
                      'access key there.',
    'manage_account': 'Account management is not set up yet.',
}


def _human(size):
    size = float(size or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return '%.1f %s' % (size, unit)
        size /= 1024.0


class LauncherApp:
    def __init__(self, root, config=None, updater=None, autostart=True):
        self.root = root
        self.config = config or config_mod.load()
        self.events = queue.Queue()
        self.updater = updater or Updater(self.config.install_dir,
                                          self.config.manifest_urls,
                                          self._safe_public_key(),
                                          log=self._log)
        self.settings = self.updater.load_settings()
        self.body = None
        self.plan = None
        self.worker = None
        self.busy = False
        self.ready = False
        self.recent = []
        self.history = None       # every release, once it has been fetched
        self.showing_all = False
        self._rate_start = None
        self._rate_base = 0

        self._build_ui()
        self.root.after(100, self._drain)
        if autostart:
            self.check_for_updates()

    def _safe_public_key(self):
        try:
            return self.config.public_key
        except RuntimeError:
            return b''

    # ---- layout ---------------------------------------------------------
    def _build_ui(self):
        self.root.title('%s' % config_mod.APP_NAME)
        self.root.configure(bg='#000000')
        self.root.geometry('%dx%d' % (skin.WIDTH, skin.HEIGHT))
        self.root.resizable(False, False)

        self.canvas = tk.Canvas(self.root, width=skin.WIDTH, height=skin.HEIGHT,
                                highlightthickness=0, bd=0, bg='#7ea8d8')
        self.canvas.pack(fill='both', expand=True)

        # Held on self: a PhotoImage that goes out of scope is garbage collected
        # out from under the canvas and the window paints empty.
        self.background = skin.load_background(self.root)
        if self.background is not None:
            self.canvas.create_image(0, 0, anchor='nw', image=self.background)
        else:
            self._draw_fallback()

        self.news = skin.NewsPane(self.canvas, self.background)
        self.canvas.create_window(skin.NEWS_RECT[0], skin.NEWS_RECT[1],
                                  anchor='nw', window=self.news.canvas)

        self.status_item = self.canvas.create_text(
            skin.STATUS_POS[0], skin.STATUS_POS[1], anchor='nw',
            text='Starting up...', fill=skin.PAPER_INK, font=skin.FONT_SMALL,
            width=skin.NEWS_TEXT_WIDTH)
        self.detail_item = self.canvas.create_text(
            skin.DETAIL_POS[0], skin.DETAIL_POS[1], anchor='nw', text='',
            fill=skin.PAPER_INK_MUTED, font=skin.FONT_TINY,
            width=skin.NEWS_TEXT_WIDTH)
        self.version_item = self.canvas.create_text(
            skin.VERSION_POS[0], skin.VERSION_POS[1], anchor='ne',
            text='build %s' % self.config.build_stamp,
            fill=skin.PAPER_INK_MUTED, font=skin.FONT_TINY, justify='right')
        self.progress = skin.ProgressBar(self.canvas)

        self.button_art = skin.load_states(self.root)
        self.hotspots = skin.Hotspots(self.canvas, self.button_art)
        self.hotspots.add('play', skin.PLAY_RECT, self.on_play, enabled=False)
        for name, _label, span in skin.BOTTOM_BUTTONS:
            self.hotspots.add(name, skin.bottom_rect(span),
                              lambda n=name: self.on_bottom_button(n))

        # Re-check and Repair have no painted button in the original art, and
        # inventing one would spoil it. They live on the right-click menu and on
        # F5 instead -- the two people who ever need them know where they are.
        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label='Check for updates again',
                              command=self.check_for_updates)
        self.menu.add_command(label='Repair install...', command=self.on_repair)
        self.canvas.bind('<Button-3>', self._popup_menu)
        self.root.bind('<F5>', lambda _e: self.check_for_updates())

    def _popup_menu(self, event):
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def _draw_fallback(self):
        """Without the render, draw enough of a window to still be usable."""
        self.canvas.create_rectangle(0, 0, skin.WIDTH, skin.HEIGHT,
                                     fill='#7ea8d8', outline='')
        self.canvas.create_rectangle(8, 8, 374, 453, fill='#fbfbf6',
                                     outline='#6b6b62')
        self.canvas.create_rectangle(*skin.PLAY_RECT, fill='#d32b1e',
                                     outline='#7a1109', width=3)
        self.canvas.create_text(
            (skin.PLAY_RECT[0] + skin.PLAY_RECT[2]) // 2,
            (skin.PLAY_RECT[1] + skin.PLAY_RECT[3]) // 2, text='PLAY',
            fill='#ffe14d', font=(skin.FONT, 28, 'bold'))
        for _name, label, span in skin.BOTTOM_BUTTONS:
            rect = skin.bottom_rect(span)
            self.canvas.create_rectangle(*rect, fill='#2b62c4', outline='#16336a')
            self.canvas.create_text((rect[0] + rect[2]) // 2,
                                    (rect[1] + rect[3]) // 2, text=label,
                                    fill='#ffffff', font=skin.FONT_SMALL)

    # ---- worker plumbing ------------------------------------------------
    def _log(self, message):
        self.events.put(('log', message))

    def _post(self, kind, payload):
        self.events.put((kind, payload))

    def _progress(self, label, done, total):
        self._post('progress', (label, done, total))

    def _status(self, message):
        self._post('status', message)

    def _run(self, function):
        if self.busy:
            return
        self.busy = True
        self._set_controls(False)
        self.worker = threading.Thread(target=self._wrap, args=(function,),
                                       daemon=True)
        self.worker.start()

    def _wrap(self, function):
        try:
            function()
        except UpdateError as exc:
            self._post('error', str(exc))
        except Exception as exc:  # noqa: BLE001 - last resort for the UI
            self._post('error', '%s: %s' % (type(exc).__name__, exc))
        finally:
            self._post('done', None)

    def _drain(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                self._handle(kind, payload)
        except queue.Empty:
            pass
        self.root.after(100, self._drain)

    def _handle(self, kind, payload):
        if kind == 'status':
            self._set_text(self.status_item, payload)
            self._set_text(self.detail_item, '')
        elif kind == 'log':
            self._set_text(self.detail_item, payload)
        elif kind == 'progress':
            label, done, total = payload
            if total:
                fraction = max(0.0, min(1.0, float(done) / total))
                self.progress.set(fraction)
                self._set_text(self.detail_item,
                               '%s  --  %s / %s%s'
                               % (label, _human(done), _human(total),
                                  self._rate(done)))
            else:
                self._set_text(self.detail_item,
                               '%s  --  %s' % (label, _human(done)))
        elif kind == 'manifest':
            self.body = payload
            self._set_text(
                self.version_item,
                'version %s\nbuild %s' % (payload.get('version', '?'),
                                          self.config.build_stamp))
            self.recent = changelog_mod.entries_from(payload)
            self.showing_all = False
            self._render_news()
        elif kind == 'history':
            self.history = payload
            self.showing_all = True
            self._render_news()
        elif kind == 'ready':
            self.ready = True
            self._set_text(self.status_item, payload)
            self.progress.set(1.0)
            self.hotspots['play'].set_enabled(True)
        elif kind == 'error':
            self._set_text(self.status_item, 'Something went wrong')
            self._set_text(self.detail_item,
                           payload.splitlines()[0] if payload else '')
            self.progress.show(False)
            messagebox.showerror('Launcher', payload)
        elif kind == 'launched':
            self._set_text(self.status_item, 'Game running. Have fun!')
        elif kind == 'done':
            self.busy = False
            self._set_controls(True)
            self._rate_start = None

    def _set_text(self, item, text):
        self.canvas.itemconfigure(item, text=text or '')

    def _rate(self, done):
        now = time.time()
        if self._rate_start is None:
            self._rate_start = now
            self._rate_base = done
            return ''
        elapsed = now - self._rate_start
        if elapsed < 1.5:
            return ''
        speed = (done - self._rate_base) / elapsed
        if speed <= 0:
            return ''
        return '  (%s/s)' % _human(speed)

    def _set_controls(self, enabled):
        # PLAY has a second condition: there is nothing to play until an update
        # check has finished, however idle the launcher looks.
        self.hotspots['play'].set_enabled(enabled and self.ready)

    # ---- news -----------------------------------------------------------
    def _render_news(self):
        entries = self.history if self.showing_all else self.recent
        entries = entries or []
        formatted = [(changelog_mod.heading(entry), entry['changelog'])
                     for entry in entries]

        link_text = None
        command = None
        if self.showing_all:
            link_text = 'Show only the latest %d releases' \
                        % changelog_mod.RECENT_LIMIT
            command = self.show_recent_news
        elif self.history:
            link_text = 'Show every release since the beginning (%d)' \
                        % len(self.history)
            command = self.show_all_news
        elif self.body is not None and changelog_mod.has_history(self.body):
            link_text = 'Show every release since the beginning...'
            command = self.load_all_news

        self.news.set_entries(formatted, link_text, command,
                              empty_text='Checking for news...')

    def load_all_news(self):
        if self.busy or self.body is None:
            return
        self.news.set_entries([], 'Loading the full history...', None,
                              empty_text='')

        body = self.body

        def fetch():
            self._status('Fetching every release note...')
            entries = self.updater.fetch_changelog_history(body)
            self._post('history', entries)
            self._post('status', 'Showing all %d releases.' % len(entries))

        self._run(fetch)

    def show_all_news(self):
        if not self.history:
            return
        self.showing_all = True
        self._render_news()

    def show_recent_news(self):
        self.showing_all = False
        self._render_news()

    # ---- actions --------------------------------------------------------
    def check_for_updates(self, repair=False):
        self._run(lambda: self._do_update(repair))

    def on_repair(self):
        if messagebox.askyesno(
                'Repair install',
                'Re-check every installed file against the server and '
                're-download anything that does not match?\n\nThis can take a '
                'few minutes.'):
            self.check_for_updates(repair=True)

    def _do_update(self, repair):
        self._status('Checking for updates...')
        body = self.updater.fetch_manifest()
        self._post('manifest', body)

        self._status('Working out what needs downloading...')
        plan = self.updater.plan(body, repair=repair)
        self.plan = plan
        if plan.up_to_date:
            self._post('ready', 'Up to date (%s). Ready to play!'
                       % body['version'])
            return

        self._status('Update available: %s' % plan.reason)
        self._log('%d file(s) to install, %s to download'
                  % (len(plan.needed), _human(plan.download_bytes)))
        self.updater.apply(plan, progress=self._progress, status=self._status)
        self._post('ready', 'Updated to %s. Ready to play!' % body['version'])

    def on_play(self):
        if not self.body or not self.ready:
            return

        def launch():
            self._status('Starting the game...')
            self.updater.launch(self.body)
            self._post('launched', None)

        self._run(launch)

    def on_bottom_button(self, name):
        if name == 'quit':
            self.root.destroy()
            return
        url = LINKS.get(name)
        if url:
            webbrowser.open(url)
            return
        label = dict((n, l) for n, l, _s in skin.BOTTOM_BUTTONS).get(name, name)
        messagebox.showinfo(label, STUB_TEXT.get(name, 'Not available yet.'))


def run():
    root = tk.Tk()
    try:
        LauncherApp(root)
    except Exception as exc:  # noqa: BLE001
        messagebox.showerror('Launcher', 'Could not start: %s' % exc)
        return 1
    root.mainloop()
    return 0
