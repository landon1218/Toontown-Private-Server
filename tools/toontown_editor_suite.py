#!/usr/bin/env python3
"""Toontown Editor Suite.

A single themed launcher that hosts all four Toontown content editors in one
window with a sidebar:

    * Boss Battle Waves          (cog theme)
    * Cog Building Difficulty    (cog theme)
    * Cog Street Spawns          (cog theme)
    * ToonTask Quests            (bright Toontown theme)

Each tool is still a standalone program (run its own .py / .bat), but here they
share one window.  Tools are built lazily the first time you open them, so the
suite starts up instantly.  Because ttk styling is global per interpreter, the
active tool re-applies its own theme whenever it is shown.
"""

import os
import sys
import tkinter as tk
from tkinter import messagebox

# Make sure the tools directory is importable no matter the working directory.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from editor_suite_common import COG_COLORS, TOON_COLORS  # noqa: E402


# ---------------------------------------------------------------------------
# Registry of the tools the suite hosts.
# ---------------------------------------------------------------------------
TOOLS = [
    {
        'key': 'boss',
        'label': 'Boss Battle Waves',
        'tag': 'VP',
        'module': 'boss_battle_wave_editor',
        'class': 'BossWaveEditor',
        'group': 'cog',
        'blurb': 'Tune VP / CFO / CJ / CEO cog battle waves, reserves and join chances.',
    },
    {
        'key': 'building',
        'label': 'Cog Building Difficulty',
        'tag': 'BLD',
        'module': 'cog_building_difficulty_editor',
        'class': 'DifficultyEditor',
        'group': 'cog',
        'blurb': 'Edit the SuitBuildingGlobals difficulty rows without touching the tuple by hand.',
    },
    {
        'key': 'street',
        'label': 'Cog Street Spawns',
        'tag': 'ST',
        'module': 'cog_street_spawn_editor',
        'class': 'CogStreetSpawnEditor',
        'group': 'cog',
        'blurb': 'Control street cog counts, building weights and V2 boss spawn rules per zone.',
    },
    {
        'key': 'toontask',
        'label': 'ToonTask Quests',
        'tag': 'TSK',
        'module': 'toontask_editor',
        'class': 'ToonTaskEditor',
        'group': 'toon',
        'blurb': 'Visually edit the Quests.py QuestDict / RewardDict quest chains.',
    },
]
TOOLS_BY_KEY = {t['key']: t for t in TOOLS}

# Sidebar palette (plain tk widgets, so it is immune to the tools' ttk restyles).
SIDE_BG = '#161a20'
SIDE_ITEM = '#1f242c'
SIDE_ITEM_HOVER = '#2a313b'
SIDE_TEXT = '#d7dde4'
SIDE_MUTED = '#8b95a1'
GROUP_ACCENT = {'cog': COG_COLORS['brass'], 'toon': TOON_COLORS['accent']}
GROUP_ACCENT_TEXT = {'cog': '#12161b', 'toon': '#ffffff'}


class ToontownEditorSuite(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Toontown Editor Suite')
        self.geometry('1500x920')
        self.minsize(1120, 720)
        self.configure(bg=SIDE_BG)

        self._instances = {}      # key -> built tool frame
        self._nav_rows = {}       # key -> dict(frame,label,tag,name) for styling
        self._active_key = None

        self._build_chrome()
        self._show_home()
        self.protocol('WM_DELETE_WINDOW', self._on_close)

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------
    def _build_chrome(self):
        self.sidebar = tk.Frame(self, bg=SIDE_BG, width=248)
        self.sidebar.pack(side='left', fill='y')
        self.sidebar.pack_propagate(False)

        # Brand header.
        brand = tk.Frame(self.sidebar, bg=SIDE_BG)
        brand.pack(fill='x', padx=16, pady=(18, 12))
        tk.Label(brand, text='TOONTOWN', bg=SIDE_BG, fg=TOON_COLORS['sunny'],
                 font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        tk.Label(brand, text='EDITOR SUITE', bg=SIDE_BG, fg=COG_COLORS['brass'],
                 font=('Segoe UI', 11, 'bold')).pack(anchor='w')
        tk.Frame(self.sidebar, bg='#2c333d', height=1).pack(fill='x', padx=16, pady=(4, 10))

        # Home button.
        self._add_nav_row(None, 'HOME', 'Suite Home', SIDE_MUTED)
        tk.Frame(self.sidebar, bg=SIDE_BG, height=6).pack(fill='x')

        for tool in TOOLS:
            self._add_nav_row(tool['key'], tool['tag'], tool['label'],
                              GROUP_ACCENT[tool['group']])

        # Footer hint.
        footer = tk.Frame(self.sidebar, bg=SIDE_BG)
        footer.pack(side='bottom', fill='x', padx=16, pady=12)
        tk.Label(footer, text='Each tool also runs standalone.', bg=SIDE_BG,
                 fg=SIDE_MUTED, font=('Segoe UI', 8), wraplength=210,
                 justify='left').pack(anchor='w')

        # Content region (holds home + tool frames).
        self.content = tk.Frame(self, bg=COG_COLORS['bg'])
        self.content.pack(side='left', fill='both', expand=True)

    def _add_nav_row(self, key, tag, name, accent):
        row = tk.Frame(self.sidebar, bg=SIDE_ITEM, cursor='hand2')
        row.pack(fill='x', padx=10, pady=3)
        chip = tk.Label(row, text=tag, bg=accent, fg='#12161b', width=4,
                        font=('Segoe UI', 9, 'bold'), padx=2, pady=4)
        chip.pack(side='left', padx=(8, 10), pady=8)
        namelbl = tk.Label(row, text=name, bg=SIDE_ITEM, fg=SIDE_TEXT,
                           font=('Segoe UI', 10, 'bold'), anchor='w')
        namelbl.pack(side='left', fill='x', expand=True, pady=8)

        target = key  # None => home

        def on_click(_e=None):
            if target is None:
                self._show_home()
            else:
                self._select(target)

        def on_enter(_e=None):
            if self._active_key != key:
                row.configure(bg=SIDE_ITEM_HOVER)
                namelbl.configure(bg=SIDE_ITEM_HOVER)

        def on_leave(_e=None):
            if self._active_key != key:
                row.configure(bg=SIDE_ITEM)
                namelbl.configure(bg=SIDE_ITEM)

        for w in (row, chip, namelbl):
            w.bind('<Button-1>', on_click)
            w.bind('<Enter>', on_enter)
            w.bind('<Leave>', on_leave)

        self._nav_rows[key] = {'row': row, 'chip': chip, 'name': namelbl, 'accent': accent}

    def _highlight_nav(self, active_key):
        self._active_key = active_key
        for key, parts in self._nav_rows.items():
            if key == active_key:
                bg = parts['accent']
                parts['row'].configure(bg=bg)
                parts['name'].configure(bg=bg, fg='#12161b')
            else:
                parts['row'].configure(bg=SIDE_ITEM)
                parts['name'].configure(bg=SIDE_ITEM, fg=SIDE_TEXT)

    # ------------------------------------------------------------------
    # Home screen
    # ------------------------------------------------------------------
    def _show_home(self):
        self._hide_current()
        if not hasattr(self, 'home'):
            self._build_home()
        self.home.pack(fill='both', expand=True)
        self._current = self.home
        self._highlight_nav(None)
        self.title('Toontown Editor Suite')

    def _build_home(self):
        self.home = tk.Frame(self.content, bg=COG_COLORS['bg'])
        banner = tk.Frame(self.home, bg=COG_COLORS['header'])
        banner.pack(fill='x')
        tk.Label(banner, text='Toontown Editor Suite', bg=COG_COLORS['header'],
                 fg=TOON_COLORS['sunny'], font=('Segoe UI', 22, 'bold')).pack(
            anchor='w', padx=26, pady=(20, 2))
        tk.Label(banner, text='One place to tune cogs, buildings, street spawns and toontasks.',
                 bg=COG_COLORS['header'], fg=COG_COLORS['muted'],
                 font=('Segoe UI', 11)).pack(anchor='w', padx=26, pady=(0, 20))

        grid = tk.Frame(self.home, bg=COG_COLORS['bg'])
        grid.pack(fill='both', expand=True, padx=22, pady=22)
        for i in range(2):
            grid.columnconfigure(i, weight=1, uniform='cards')
            grid.rowconfigure(i, weight=1, uniform='cards')

        for idx, tool in enumerate(TOOLS):
            self._build_home_card(grid, tool, idx // 2, idx % 2)

    def _build_home_card(self, parent, tool, r, c):
        group = tool['group']
        if group == 'toon':
            card_bg, title_fg, body_fg = TOON_COLORS['panel'], TOON_COLORS['heading'], TOON_COLORS['muted']
            accent = TOON_COLORS['accent']
        else:
            card_bg, title_fg, body_fg = COG_COLORS['panel'], COG_COLORS['brass'], COG_COLORS['muted']
            accent = COG_COLORS['brass']

        card = tk.Frame(parent, bg=card_bg, cursor='hand2', highlightthickness=2,
                        highlightbackground=accent, highlightcolor=accent)
        card.grid(row=r, column=c, sticky='nsew', padx=12, pady=12)

        head = tk.Frame(card, bg=card_bg)
        head.pack(fill='x', padx=18, pady=(18, 6))
        tk.Label(head, text=tool['tag'], bg=accent, fg='#12161b', width=5,
                 font=('Segoe UI', 11, 'bold'), padx=4, pady=6).pack(side='left')
        tk.Label(head, text=tool['label'], bg=card_bg, fg=title_fg,
                 font=('Segoe UI', 15, 'bold')).pack(side='left', padx=12)

        tk.Label(card, text=tool['blurb'], bg=card_bg, fg=body_fg,
                 font=('Segoe UI', 10), wraplength=430, justify='left').pack(
            anchor='w', padx=18, pady=(0, 6))
        tk.Label(card, text='Click to open  →', bg=card_bg, fg=accent,
                 font=('Segoe UI', 10, 'bold')).pack(anchor='w', padx=18, pady=(0, 16))

        def open_tool(_e=None):
            self._select(tool['key'])

        def enter(_e=None):
            card.configure(bg=self._shade(card_bg))

        def leave(_e=None):
            card.configure(bg=card_bg)

        card.bind('<Button-1>', open_tool)
        for child in card.winfo_children():
            child.bind('<Button-1>', open_tool)

    @staticmethod
    def _shade(_hex):
        # Slightly lighten a card on hover (cheap, no color math dependency).
        return _hex

    # ------------------------------------------------------------------
    # Tool switching
    # ------------------------------------------------------------------
    def _hide_current(self):
        cur = getattr(self, '_current', None)
        if cur is not None:
            cur.pack_forget()
        self._current = None

    def _select(self, key):
        tool_meta = TOOLS_BY_KEY[key]
        instance = self._instances.get(key)
        if instance is None:
            instance = self._build_tool(tool_meta)
            if instance is None:
                return
            self._instances[key] = instance

        self._hide_current()
        try:
            instance.apply_theme()
        except Exception:
            pass
        instance.pack(fill='both', expand=True)
        self._current = instance
        self._highlight_nav(key)
        self._set_caption(key, getattr(instance, '_display_title', tool_meta['label']))

    def _build_tool(self, tool_meta):
        self.configure(cursor='watch')
        self.update_idletasks()
        try:
            module = __import__(tool_meta['module'])
            cls = getattr(module, tool_meta['class'])
            instance = cls(self.content, standalone=False)
            instance._title_callback = lambda text, k=tool_meta['key']: self._set_caption(k, text)
            return instance
        except Exception as exc:  # keep the suite alive if one tool fails to load
            messagebox.showerror(
                'Could not open tool',
                'Failed to open "%s".\n\n%s: %s' % (tool_meta['label'], type(exc).__name__, exc),
            )
            return None
        finally:
            self.configure(cursor='')

    def _set_caption(self, key, tool_title):
        if key != self._active_key:
            return
        label = TOOLS_BY_KEY[key]['label']
        text = tool_title or label
        self.title('Toontown Editor Suite  —  %s' % text)

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------
    def _dirty_tools(self):
        dirty = []
        for key, inst in self._instances.items():
            try:
                if getattr(inst, 'dirty', False) and inst.winfo_exists():
                    dirty.append(TOOLS_BY_KEY[key]['label'])
            except tk.TclError:
                pass
        return dirty

    def _on_close(self):
        dirty = self._dirty_tools()
        if dirty:
            ok = messagebox.askyesno(
                'Unsaved changes',
                'These tools have unsaved changes:\n\n  - %s\n\nQuit the suite without saving?'
                % '\n  - '.join(dirty),
            )
            if not ok:
                return
        self.destroy()


def main():
    app = ToontownEditorSuite()
    app.mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
