#!/usr/bin/env python3
"""Shared building blocks for the Toontown Editor Suite.

This module lets the four standalone editors (boss battle waves, cog building
difficulty, cog street spawns, toontask quests) run either on their own OR
embedded side by side inside ``toontown_editor_suite.py``.

Two things make embedding possible:

* ``EmbeddableEditorMixin`` - each editor is now a ``tk.Frame`` instead of a
  ``tk.Tk`` window.  Frames do not have window-manager methods such as
  ``title`` / ``geometry`` / ``protocol``, so the mixin supplies safe shims.
  When the editor owns its window (standalone) the shims drive the real
  toplevel; when embedded they are no-ops (the suite owns the window) except
  ``title`` which is forwarded to the suite so the window caption can follow
  the active tool.

* ``apply_cog_theme`` / ``apply_toon_theme`` - ttk styling is global per Tk
  interpreter, so when tools share one window their themes would clobber each
  other.  Each tool re-applies its own theme when it becomes the active tab.
  The three cog tools share one dark brass "cog" theme (previously only the
  boss editor had it); the toontask editor uses a bright, playful Toontown
  theme.
"""

import tkinter as tk
from tkinter import ttk


# ---------------------------------------------------------------------------
# Palettes
# ---------------------------------------------------------------------------

# Dark "cog HQ" palette shared by the three cog editors.
COG_COLORS = {
    'bg': '#12161b',
    'header': '#0c0f13',
    'panel': '#1c2229',
    'panel_alt': '#242b34',
    'field': '#111820',
    'field_alt': '#18202a',
    'border': '#343c47',
    'text': '#edf1f4',
    'muted': '#aeb7c2',
    'heading': '#f5f0df',
    'brass': '#d8b35a',
    'brass_dark': '#8f6f2b',
    'danger': '#c84b45',
    'steel': '#596778',
    'selected': '#3b536f',
    'row_even': '#151c24',
    'row_odd': '#1a222c',
    'reserve_row': '#211f18',
}

# Bright, playful "Toontown" palette used by the toon-facing tools.
TOON_COLORS = {
    'bg': '#bfe6ff',        # soft sky blue
    'header': '#1f7dc4',    # deeper sky for banners
    'panel': '#fff6df',     # cream card
    'soft': '#ffe9b0',      # warm tan
    'field': '#ffffff',
    'field_alt': '#fbf4e2',
    'border': '#e2c98a',
    'text': '#26313c',
    'muted': '#5b6b78',
    'heading': '#1f4e79',   # deep blue titles
    'accent': '#2fa64e',    # Toontown green
    'accent_dark': '#1f7d38',
    'accent_text': '#ffffff',
    'sunny': '#ffcf3f',
    'danger': '#c0392b',
    'selected': '#7fc6ff',
    'row_even': '#fffaf0',
    'row_odd': '#fff2d6',
}

FONT = 'Segoe UI'


def _use_clam(style):
    try:
        if 'clam' in style.theme_names():
            style.theme_use('clam')
    except tk.TclError:
        pass


# ---------------------------------------------------------------------------
# Themes
# ---------------------------------------------------------------------------

def apply_cog_theme(widget):
    """Apply the shared dark cog/brass theme. Safe to call repeatedly."""
    c = COG_COLORS
    style = ttk.Style(widget)
    _use_clam(style)

    bg, panel, panel_alt = c['bg'], c['panel'], c['panel_alt']
    field, text, muted = c['field'], c['text'], c['muted']
    brass, selected, border = c['brass'], c['selected'], c['border']

    style.configure('.', background=bg, foreground=text, fieldbackground=field,
                    bordercolor=border, lightcolor=border, darkcolor=border,
                    font=(FONT, 10))
    style.configure('TFrame', background=bg)
    style.configure('Panel.TFrame', background=panel, relief='flat')
    style.configure('Header.TFrame', background=c['header'], relief='flat')
    style.configure('Soft.TFrame', background=panel_alt, relief='flat')
    style.configure('TLabelframe', background=panel, foreground=text,
                    bordercolor=border, relief='solid')
    style.configure('TLabelframe.Label', background=panel, foreground=brass,
                    font=(FONT, 9, 'bold'))
    style.configure('Section.TLabelframe', background=panel, foreground=text,
                    bordercolor=border, relief='solid')
    style.configure('Section.TLabelframe.Label', background=panel, foreground=brass,
                    font=(FONT, 9, 'bold'))
    style.configure('TLabel', background=bg, foreground=text)
    style.configure('Panel.TLabel', background=panel, foreground=text)
    style.configure('Soft.TLabel', background=panel_alt, foreground=text)
    style.configure('AltPanel.TLabel', background=panel_alt, foreground=text)
    style.configure('Title.TLabel', font=(FONT, 17, 'bold'),
                    background=c['header'], foreground=c['heading'])
    style.configure('Section.TLabel', background=panel, foreground=c['heading'],
                    font=(FONT, 11, 'bold'))
    style.configure('SubTitle.TLabel', font=(FONT, 10, 'bold'),
                    background=panel, foreground=brass)
    style.configure('Hint.TLabel', font=(FONT, 9), background=panel, foreground=muted)
    style.configure('TinyHint.TLabel', font=(FONT, 8), background=panel, foreground=muted)
    style.configure('Status.TLabel', font=(FONT, 9), background=c['header'], foreground=muted)
    style.configure('TButton', padding=(10, 6), background=panel_alt, foreground=text,
                    bordercolor=border, focusthickness=1, focuscolor=c['brass_dark'])
    style.map('TButton', background=[('active', '#303946'), ('pressed', '#151a21')],
              foreground=[('disabled', '#68717c')])
    style.configure('Accent.TButton', padding=(12, 6), background=c['brass_dark'],
                    foreground=c['heading'], font=(FONT, 9, 'bold'))
    style.map('Accent.TButton', background=[('active', '#a58238'), ('pressed', '#6f5520')])
    style.configure('Danger.TButton', padding=(10, 6), background='#72312d', foreground=text)
    style.map('Danger.TButton', background=[('active', '#8e3c36'), ('pressed', '#4d201d')])
    style.configure('TCheckbutton', background=panel, foreground=text)
    style.map('TCheckbutton', background=[('active', panel)], foreground=[('disabled', '#68717c')])
    style.configure('TRadiobutton', background=panel, foreground=text)
    style.map('TRadiobutton', background=[('active', panel)], foreground=[('disabled', '#68717c')])
    style.configure('ListToggle.TRadiobutton', background=panel, foreground=text,
                    font=(FONT, 9, 'bold'))
    style.map('ListToggle.TRadiobutton', background=[('active', panel)],
              foreground=[('selected', brass)])
    style.configure('TEntry', fieldbackground=field, foreground=text,
                    insertcolor=text, bordercolor=border)
    style.map('TEntry', fieldbackground=[('readonly', panel_alt)])
    style.configure('TCombobox', fieldbackground=field, background=field, foreground=text,
                    arrowcolor=brass, bordercolor=border)
    style.map('TCombobox', fieldbackground=[('readonly', field)], foreground=[('readonly', text)],
              selectbackground=[('readonly', selected)], selectforeground=[('readonly', text)])
    style.configure('TSpinbox', fieldbackground=field, background=field, foreground=text,
                    arrowcolor=brass, bordercolor=border)
    style.configure('TNotebook', background=bg, borderwidth=0)
    style.configure('TNotebook.Tab', padding=(12, 7), background=panel_alt,
                    foreground=muted)
    style.map('TNotebook.Tab', background=[('selected', panel)],
              foreground=[('selected', brass)])
    style.configure('TPanedwindow', background=bg)
    style.configure('Treeview', background=field, fieldbackground=field, foreground=text,
                    rowheight=28, bordercolor=border, font=(FONT, 9))
    style.configure('Treeview.Heading', font=(FONT, 9, 'bold'), background=panel_alt,
                    foreground=brass, relief='flat')
    style.map('Treeview', background=[('selected', selected)], foreground=[('selected', '#ffffff')])
    style.configure('TScrollbar', background=panel_alt, troughcolor=bg,
                    bordercolor=border, arrowcolor=muted)
    style.configure('TSeparator', background=border)
    return style


def apply_toon_theme(widget):
    """Apply the bright, playful Toontown theme. Safe to call repeatedly."""
    c = TOON_COLORS
    style = ttk.Style(widget)
    _use_clam(style)

    bg, panel, soft = c['bg'], c['panel'], c['soft']
    field, text, muted = c['field'], c['text'], c['muted']
    accent, border, selected = c['accent'], c['border'], c['selected']

    style.configure('.', background=bg, foreground=text, fieldbackground=field,
                    bordercolor=border, lightcolor=border, darkcolor=border,
                    font=(FONT, 10))
    style.configure('TFrame', background=bg)
    style.configure('Panel.TFrame', background=panel, relief='flat')
    style.configure('Soft.TFrame', background=soft, relief='flat')
    style.configure('Header.TFrame', background=c['header'], relief='flat')
    style.configure('TLabelframe', background=panel, foreground=text,
                    bordercolor=border, relief='solid')
    style.configure('TLabelframe.Label', background=panel, foreground=c['heading'],
                    font=(FONT, 9, 'bold'))
    style.configure('Section.TLabelframe', background=panel, foreground=text,
                    bordercolor=border, relief='solid')
    style.configure('Section.TLabelframe.Label', background=panel, foreground=c['heading'],
                    font=(FONT, 10, 'bold'))
    style.configure('TLabel', background=bg, foreground=text)
    style.configure('Panel.TLabel', background=panel, foreground=text)
    style.configure('Soft.TLabel', background=soft, foreground=text)
    style.configure('AltPanel.TLabel', background=soft, foreground=text)
    style.configure('Hint.TLabel', background=panel, foreground=muted, font=(FONT, 9))
    style.configure('TinyHint.TLabel', background=panel, foreground=muted, font=(FONT, 8))
    style.configure('Title.TLabel', background=bg, foreground=c['heading'],
                    font=(FONT, 16, 'bold'))
    style.configure('Section.TLabel', background=panel, foreground=c['heading'],
                    font=(FONT, 11, 'bold'))
    style.configure('SubTitle.TLabel', background=panel, foreground=c['accent_dark'],
                    font=(FONT, 10, 'bold'))
    style.configure('Status.TLabel', background=bg, foreground=muted, font=(FONT, 9))
    style.configure('TButton', padding=(9, 5), background=soft, foreground=text,
                    bordercolor=border, focusthickness=1, focuscolor=accent)
    style.map('TButton', background=[('active', '#ffdf8f'), ('pressed', '#f0cf6f')],
              foreground=[('disabled', '#9aa6b0')])
    style.configure('Accent.TButton', padding=(12, 6), background=accent,
                    foreground=c['accent_text'], font=(FONT, 9, 'bold'))
    style.map('Accent.TButton', background=[('active', c['accent_dark']), ('pressed', '#155f2a')])
    style.configure('Danger.TButton', padding=(9, 5), background='#e8b7b1',
                    foreground='#7a1712')
    style.map('Danger.TButton', background=[('active', '#dd9a92'), ('pressed', '#c77b72')])
    style.configure('TCheckbutton', background=panel, foreground=text)
    style.map('TCheckbutton', background=[('active', panel)])
    style.configure('TRadiobutton', background=panel, foreground=text)
    style.map('TRadiobutton', background=[('active', panel)])
    style.configure('TEntry', fieldbackground=field, foreground=text,
                    insertcolor=text, bordercolor=border)
    style.configure('TCombobox', fieldbackground=field, background=field, foreground=text,
                    arrowcolor=c['accent_dark'], bordercolor=border)
    style.map('TCombobox', fieldbackground=[('readonly', field)], foreground=[('readonly', text)],
              selectbackground=[('readonly', selected)], selectforeground=[('readonly', text)])
    style.configure('TSpinbox', fieldbackground=field, background=field, foreground=text,
                    arrowcolor=c['accent_dark'], bordercolor=border)
    style.configure('TNotebook', background=bg, borderwidth=0)
    style.configure('TNotebook.Tab', padding=(12, 7), background=soft, foreground=muted)
    style.map('TNotebook.Tab', background=[('selected', panel)],
              foreground=[('selected', c['heading'])])
    style.configure('TPanedwindow', background=bg)
    style.configure('Treeview', background=field, fieldbackground=field, foreground=text,
                    rowheight=25, bordercolor=border, font=(FONT, 9))
    style.configure('Treeview.Heading', font=(FONT, 9, 'bold'), background=soft,
                    foreground=c['heading'], relief='flat')
    style.map('Treeview', background=[('selected', selected)], foreground=[('selected', '#0c2c4a')])
    style.configure('TScrollbar', background=soft, troughcolor=bg,
                    bordercolor=border, arrowcolor=muted)
    style.configure('TSeparator', background=border)
    return style


# ---------------------------------------------------------------------------
# Embedding support
# ---------------------------------------------------------------------------

class EmbeddableEditorMixin:
    """Mixin giving a ``tk.Frame``-based editor safe window-manager shims.

    Subclasses must set ``self._standalone`` in ``__init__`` (defaults to True).
    They keep calling ``self.title(...)`` / ``self.geometry(...)`` etc. exactly
    as they did when they were ``tk.Tk`` subclasses.
    """

    _standalone = True
    _title_callback = None

    def _toplevel(self):
        return self.winfo_toplevel()

    def title(self, text=None):
        if text is None:
            return getattr(self, '_display_title', '')
        self._display_title = text
        if self._standalone:
            try:
                self._toplevel().title(text)
            except tk.TclError:
                pass
        elif self._title_callback is not None:
            try:
                self._title_callback(text)
            except Exception:
                pass
        return None

    def geometry(self, *args, **kwargs):
        if self._standalone:
            return self._toplevel().geometry(*args, **kwargs)
        return None

    def minsize(self, *args, **kwargs):
        if self._standalone:
            return self._toplevel().minsize(*args, **kwargs)
        return None

    def maxsize(self, *args, **kwargs):
        if self._standalone:
            return self._toplevel().maxsize(*args, **kwargs)
        return None

    def resizable(self, *args, **kwargs):
        if self._standalone:
            return self._toplevel().resizable(*args, **kwargs)
        return None

    def iconbitmap(self, *args, **kwargs):
        if self._standalone:
            try:
                return self._toplevel().iconbitmap(*args, **kwargs)
            except tk.TclError:
                pass
        return None

    def protocol(self, *args, **kwargs):
        if self._standalone:
            return self._toplevel().protocol(*args, **kwargs)
        return None


def run_standalone(editor_cls, *, geometry=None, minsize=None, title=None):
    """Run a single editor in its own window (used by each tool's ``main()``).

    The window-close button defers to the editor's own ``destroy`` (which runs
    that tool's unsaved-changes prompt).  The whole app only exits once the
    editor frame has actually been torn down, so cancelling the prompt keeps the
    window open.
    """
    root = tk.Tk()
    if title:
        root.title(title)
    editor = editor_cls(root, standalone=True)
    editor.pack(fill='both', expand=True)
    if geometry:
        root.geometry(geometry)
    if minsize:
        root.minsize(*minsize)

    def _on_close():
        editor.destroy()
        try:
            still_open = bool(editor.winfo_exists())
        except tk.TclError:
            still_open = False
        if not still_open:
            try:
                root.destroy()
            except tk.TclError:
                pass

    root.protocol('WM_DELETE_WINDOW', _on_close)
    root.mainloop()
    return 0
