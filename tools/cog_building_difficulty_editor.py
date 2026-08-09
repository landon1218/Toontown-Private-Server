#!/usr/bin/env python
"""
Cleaner editor for toontown/building/SuitBuildingGlobals.py.

Put this file in open-toontown-develop/tools and run it to edit Cog building
building difficulty rows without hand-editing the SuitBuildingInfo tuple.
"""

from __future__ import print_function

import ast
import os
import re
import shutil
import sys
import time

try:  # Python 3
    import tkinter as tk
    from tkinter import filedialog, messagebox
    from tkinter import ttk
except ImportError:  # Python 2 fallback
    import Tkinter as tk
    import tkFileDialog as filedialog
    import tkMessageBox as messagebox
    import ttk

try:
    from editor_suite_common import EmbeddableEditorMixin, apply_cog_theme, run_standalone
except ImportError:  # allow running from another working directory
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from editor_suite_common import EmbeddableEditorMixin, apply_cog_theme, run_standalone


APP_TITLE = "Cog Building Difficulty Editor"
APP_VERSION = "2.0"

NORMAL_BUILDING_LAST_INDEX = 8
COG_MAX_LEVEL = 15

INTRO_TEXT = (
    "Pick a difficulty row, edit the plain fields, then Save Changes. "
    "Rows 0-8 are the normal street building difficulties. Rows 9+ are special rows."
)

COG_COUNT_HELP = (
    "Cog amount is the level pool. The game spends this pool on regular cogs. "
    "Higher pool = more cogs/reserve cogs. The final floor also gets one extra boss cog."
)


class ParseError(Exception):
    pass


class SuitBuildingFile(object):
    """Loads and saves only the SuitBuildingInfo assignment."""

    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.text = ""
        self.prefix = ""
        self.suffix = ""
        self.data = []

    def load(self):
        if not os.path.isfile(self.path):
            raise ParseError("File does not exist:\n%s" % self.path)

        with open(self.path, "r") as handle:
            self.text = handle.read()

        match = re.search(r"^[ \t]*SuitBuildingInfo[ \t]*=", self.text, re.MULTILINE)
        if not match:
            raise ParseError("Could not find a top-level SuitBuildingInfo assignment in this file.")

        equals = self.text.find("=", match.start())
        expr_start = self.text.find("(", equals)
        if expr_start < 0:
            raise ParseError("Could not find the start of the SuitBuildingInfo tuple.")

        expr_end = self._find_matching_tuple_end(self.text, expr_start)
        expr = self.text[expr_start:expr_end]

        try:
            parsed = ast.literal_eval(expr)
        except Exception as exc:
            raise ParseError("Could not parse SuitBuildingInfo:\n%s" % exc)

        self.prefix = self.text[:match.start()]
        self.suffix = self.text[expr_end:]
        self.data = [self._normalize_row(row) for row in parsed]
        return self.data

    def save(self):
        if not self.data:
            raise ParseError("Nothing is loaded yet.")

        backup_path = self.path + ".backup-%s" % time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(self.path, backup_path)

        with open(self.path, "w") as handle:
            handle.write(self.prefix)
            handle.write(self._format_data(self.data))
            handle.write(self.suffix)

        return backup_path

    def _find_matching_tuple_end(self, text, start):
        depth = 0
        in_string = None
        escaped = False
        for index in range(start, len(text)):
            char = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == in_string:
                    in_string = None
                continue

            if char in ("'", '"'):
                in_string = char
            elif char in "([{":
                depth += 1
            elif char in ")]}":
                depth -= 1
                if depth == 0:
                    return index + 1

        raise ParseError("Could not find the end of the SuitBuildingInfo tuple.")

    def _normalize_row(self, row):
        row = tuple(row)
        if len(row) < 5:
            raise ParseError("A SuitBuildingInfo row has fewer than 5 fields: %r" % (row,))

        normalized = [
            tuple(row[0]),
            tuple(row[1]),
            tuple(row[2]),
            tuple(row[3]),
            tuple(row[4]),
        ]
        if len(row) > 5:
            normalized.append(tuple(row[5]))
        return tuple(normalized)

    def _format_number(self, value):
        try:
            number = float(value)
            if number.is_integer():
                return str(int(number))
            return ("%.6f" % number).rstrip("0").rstrip(".")
        except Exception:
            return str(value)

    def _format_pair(self, pair):
        return "(%s, %s)" % (self._format_number(pair[0]), self._format_number(pair[1]))

    def _format_tuple(self, values):
        if len(values) == 1:
            return "(%s,)" % self._format_number(values[0])
        return "(%s)" % ", ".join(self._format_number(value) for value in values)

    def _format_data(self, rows):
        lines = []
        lines.append("SuitBuildingInfo = (\n")
        for index, row in enumerate(rows):
            floors, suit_lvls, boss_lvls, pool, mults = row[:5]
            revives = row[5] if len(row) > 5 else None

            if index <= NORMAL_BUILDING_LAST_INDEX:
                label = "Normal street building difficulty %s" % index
            else:
                label = "Special building row %s" % index

            lines.append("    # %s\n" % label)
            lines.append("    (\n")
            lines.append("        %s,  # floors min/max\n" % self._format_pair(floors))
            lines.append("        %s,  # regular cog level min/max\n" % self._format_pair(suit_lvls))
            lines.append("        %s,  # final floor boss cog level min/max\n" % self._format_pair(boss_lvls))
            lines.append("        %s,  # cog amount level pool min/max; higher = more cogs/reserves\n" % self._format_pair(pool))
            lines.append("        %s,  # floor pool multipliers\n" % self._format_tuple(mults))
            if revives is not None:
                lines.append("        %s,  # optional skelecog revives\n" % self._format_tuple(revives))
            lines.append("    )")
            if index != len(rows) - 1:
                lines.append(",")
            lines.append("\n")
        lines.append(")")
        return "".join(lines)


class DifficultyEditor(EmbeddableEditorMixin, tk.Frame):
    def __init__(self, master=None, standalone=True):
        tk.Frame.__init__(self, master)
        self._standalone = standalone
        self.title("%s v%s" % (APP_TITLE, APP_VERSION))
        self.geometry("1160x760")
        self.minsize(1040, 680)

        self.repo_root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
        self.default_path = os.path.join(self.repo_root, "toontown", "building", "SuitBuildingGlobals.py")

        self.model = None
        self.rows = []
        self.current_index = None
        self.loading_fields = False
        self.dirty = False
        self.vars = {}
        self.multiplier_vars = []
        self._selection_guard = False

        self._setup_style()
        self._build_ui()
        self.file_var.set(self.default_path)
        self.load_file()

    def _setup_style(self):
        # NOTE: do not use option_add("*Font", "Segoe UI 10") here - that is an
        # invalid Tk font string (a family with a space must be braced), and it
        # sets a GLOBAL option that then breaks every other tool in the suite
        # ("expected integer but got 'UI'"). The default font comes from the
        # shared theme's base '.' style instead.
        try:
            self.style = apply_cog_theme(self)
        except Exception:
            pass

    def apply_theme(self):
        """Re-apply this tool's theme (called by the suite when it becomes active)."""
        self._setup_style()

    def _build_ui(self):
        outer = ttk.Frame(self, padding=12)
        outer.pack(fill=tk.BOTH, expand=True)

        header = ttk.Frame(outer)
        header.pack(fill=tk.X)
        ttk.Label(header, text="Cog Building Difficulty Editor", style="Title.TLabel").pack(anchor=tk.W)
        ttk.Label(header, text=INTRO_TEXT, style="Hint.TLabel", wraplength=950).pack(anchor=tk.W, pady=(3, 8))

        file_frame = ttk.Frame(outer)
        file_frame.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(file_frame, text="Editing:").pack(side=tk.LEFT)
        self.file_var = tk.StringVar()
        ttk.Entry(file_frame, textvariable=self.file_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        ttk.Button(file_frame, text="Browse", command=self.browse_file).pack(side=tk.LEFT)
        ttk.Button(file_frame, text="Reload", command=self.reload_file_clicked).pack(side=tk.LEFT, padx=(6, 0))

        paned = ttk.Panedwindow(outer, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True)

        left = ttk.Frame(paned, padding=(0, 0, 10, 0))
        right = ttk.Frame(paned)
        paned.add(left, weight=1)
        paned.add(right, weight=3)

        ttk.Label(left, text="Difficulty rows", font=("Segoe UI", 10, "bold")).pack(anchor=tk.W)
        ttk.Label(left, text="Select one row to edit. Normal rows are 0-8.", style="Hint.TLabel").pack(anchor=tk.W, pady=(0, 6))

        tree_frame = ttk.Frame(left)
        tree_frame.pack(fill=tk.BOTH, expand=True)
        columns = ("kind", "floors", "levels", "pool", "rough")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="tree headings", selectmode="browse", height=22)
        self.tree.heading("#0", text="Row")
        self.tree.heading("kind", text="Type")
        self.tree.heading("floors", text="Floors")
        self.tree.heading("levels", text="Cog Lvl")
        self.tree.heading("pool", text="Pool")
        self.tree.heading("rough", text="Cogs")
        self.tree.column("#0", width=60, stretch=False, anchor=tk.W)
        self.tree.column("kind", width=82, stretch=False, anchor=tk.W)
        self.tree.column("floors", width=60, stretch=False, anchor=tk.CENTER)
        self.tree.column("levels", width=65, stretch=False, anchor=tk.CENTER)
        self.tree.column("pool", width=65, stretch=False, anchor=tk.CENTER)
        self.tree.column("rough", width=75, stretch=False, anchor=tk.CENTER)
        tree_scroll = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tree_scroll.pack(side=tk.LEFT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)

        left_buttons = ttk.Frame(left)
        left_buttons.pack(fill=tk.X, pady=(8, 0))
        ttk.Button(left_buttons, text="Reset Selected From File", command=self.reset_selected_from_file).pack(fill=tk.X)

        self.summary_var = tk.StringVar(value="Select a difficulty row.")
        summary = ttk.LabelFrame(right, text="Plain English summary", padding=10, style="Section.TLabelframe")
        summary.pack(fill=tk.X)
        ttk.Label(summary, textvariable=self.summary_var, wraplength=720, justify=tk.LEFT).pack(anchor=tk.W)

        editor = ttk.Frame(right)
        editor.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        basic = ttk.LabelFrame(editor, text="Main balance", padding=10, style="Section.TLabelframe")
        basic.pack(fill=tk.X)

        self._add_pair_row(basic, 0, "Floors", "floors_min", "floors_max", 1, 5,
                           "How many floors this building difficulty can roll.")
        self._add_pair_row(basic, 1, "Regular cog levels", "suit_min", "suit_max", 1, COG_MAX_LEVEL,
                           "Level range used for regular cogs on each floor.")
        self._add_pair_row(basic, 2, "Final floor boss level", "boss_min", "boss_max", 1, COG_MAX_LEVEL,
                           "Extra cog added on the final floor.")
        self._add_pair_row(basic, 3, "Cog amount / level pool", "pool_min", "pool_max", 1, 9999,
                           "The main cog-count control. Higher means more cogs/reserves.")

        cog_buttons = ttk.Frame(basic)
        cog_buttons.grid(row=4, column=0, columnspan=6, sticky=tk.W, pady=(8, 0))
        ttk.Label(cog_buttons, text="Quick cog amount:").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(cog_buttons, text="-20% fewer", command=lambda: self.scale_pool(0.80)).pack(side=tk.LEFT, padx=2)
        ttk.Button(cog_buttons, text="+25% more", command=lambda: self.scale_pool(1.25)).pack(side=tk.LEFT, padx=2)
        ttk.Button(cog_buttons, text="+50% more", command=lambda: self.scale_pool(1.50)).pack(side=tk.LEFT, padx=2)
        ttk.Button(cog_buttons, text="Double", command=lambda: self.scale_pool(2.00)).pack(side=tk.LEFT, padx=2)

        multiplier_frame = ttk.LabelFrame(editor, text="Floor ramp", padding=10, style="Section.TLabelframe")
        multiplier_frame.pack(fill=tk.X, pady=(10, 0))
        ttk.Label(multiplier_frame, text="Each floor multiplies the cog amount pool. Later floors can be tougher.", style="Hint.TLabel").grid(row=0, column=0, columnspan=8, sticky=tk.W)
        ramp_buttons = ttk.Frame(multiplier_frame)
        ramp_buttons.grid(row=1, column=0, columnspan=8, sticky=tk.W, pady=(8, 4))
        ttk.Button(ramp_buttons, text="Match to max floors", command=self.match_multiplier_count).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(ramp_buttons, text="Flat", command=lambda: self.set_ramp("flat")).pack(side=tk.LEFT, padx=2)
        ttk.Button(ramp_buttons, text="Gentle", command=lambda: self.set_ramp("gentle")).pack(side=tk.LEFT, padx=2)
        ttk.Button(ramp_buttons, text="Normal", command=lambda: self.set_ramp("normal")).pack(side=tk.LEFT, padx=2)
        ttk.Button(ramp_buttons, text="Steep", command=lambda: self.set_ramp("steep")).pack(side=tk.LEFT, padx=2)

        self.multiplier_entries_frame = ttk.Frame(multiplier_frame)
        self.multiplier_entries_frame.grid(row=2, column=0, columnspan=8, sticky=tk.W)

        advanced = ttk.LabelFrame(editor, text="Advanced", padding=10, style="Section.TLabelframe")
        advanced.pack(fill=tk.X, pady=(10, 0))
        self._add_single_row(advanced, 0, "Skelecog revives", "revives", 0, 999,
                             "Normally 0. Special rows can use this to revive cogs as skelecogs.")

        preview_frame = ttk.LabelFrame(editor, text="What this will do in game", padding=10, style="Section.TLabelframe")
        preview_frame.pack(fill=tk.BOTH, expand=True, pady=(10, 0))
        self.preview_text = tk.Text(preview_frame, height=10, wrap=tk.WORD, relief=tk.FLAT, padx=8, pady=8)
        self.preview_text.pack(fill=tk.BOTH, expand=True)
        self.preview_text.configure(state=tk.DISABLED)

        bottom = ttk.Frame(outer)
        bottom.pack(fill=tk.X, pady=(10, 0))
        self.status_var = tk.StringVar(value="")
        ttk.Label(bottom, textvariable=self.status_var, style="Hint.TLabel").pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(bottom, text="Save Changes", command=self.save_file).pack(side=tk.RIGHT)

        self._wire_field_traces()

    def _add_pair_row(self, parent, row, label, key_min, key_max, from_value, to_value, help_text):
        ttk.Label(parent, text=label + ":").grid(row=row, column=0, sticky=tk.W, pady=4)
        ttk.Label(parent, text="Min").grid(row=row, column=1, sticky=tk.E, padx=(14, 3))
        self.vars[key_min] = tk.StringVar()
        tk.Spinbox(parent, textvariable=self.vars[key_min], from_=from_value, to=to_value, width=7).grid(row=row, column=2, sticky=tk.W)
        ttk.Label(parent, text="Max").grid(row=row, column=3, sticky=tk.E, padx=(16, 3))
        self.vars[key_max] = tk.StringVar()
        tk.Spinbox(parent, textvariable=self.vars[key_max], from_=from_value, to=to_value, width=7).grid(row=row, column=4, sticky=tk.W)
        ttk.Label(parent, text=help_text, style="Hint.TLabel", wraplength=420).grid(row=row, column=5, sticky=tk.W, padx=(18, 0))

    def _add_single_row(self, parent, row, label, key, from_value, to_value, help_text):
        ttk.Label(parent, text=label + ":").grid(row=row, column=0, sticky=tk.W, pady=4)
        self.vars[key] = tk.StringVar()
        tk.Spinbox(parent, textvariable=self.vars[key], from_=from_value, to=to_value, width=7).grid(row=row, column=2, sticky=tk.W)
        ttk.Label(parent, text=help_text, style="Hint.TLabel", wraplength=580).grid(row=row, column=3, columnspan=3, sticky=tk.W, padx=(18, 0))

    def _wire_field_traces(self):
        for var in self.vars.values():
            self._trace_var(var, self.on_field_changed)

    def _trace_var(self, var, callback):
        try:
            var.trace_add("write", lambda *_args: callback())
        except AttributeError:
            var.trace("w", lambda *_args: callback())

    def browse_file(self):
        initial = self.file_var.get() or self.default_path
        path = filedialog.askopenfilename(
            title="Choose SuitBuildingGlobals.py",
            initialdir=os.path.dirname(initial),
            filetypes=[("Python files", "*.py"), ("All files", "*.*")],
        )
        if path:
            self.file_var.set(path)
            self.load_file()

    def reload_file_clicked(self):
        if self.dirty:
            result = messagebox.askyesno(APP_TITLE, "Reload from disk and discard unsaved edits?")
            if not result:
                return
        self.load_file()

    def load_file(self):
        try:
            self.model = SuitBuildingFile(self.file_var.get())
            self.rows = list(self.model.load())
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            self.status_var.set("Could not load file.")
            return

        self.current_index = None
        self.dirty = False
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(self.rows):
            self.tree.insert("", tk.END, iid=str(index), text=str(index), values=self._tree_values(index, row))

        if self.rows:
            self.tree.selection_set("0")
            self.tree.focus("0")
            self.select_index(0)
        self.status_var.set("Loaded %s difficulty rows." % len(self.rows))

    def _kind_for_index(self, index):
        if index <= NORMAL_BUILDING_LAST_INDEX:
            return "Normal"
        return "Special"

    def _tree_values(self, index, row):
        floors, suit_lvls, boss_lvls, pool, mults = row[:5]
        return (
            self._kind_for_index(index),
            "%s-%s" % (floors[0], floors[1]),
            "%s-%s" % (suit_lvls[0], suit_lvls[1]),
            "%s-%s" % (pool[0], pool[1]),
            self._short_rough_cogs(row),
        )

    def _short_rough_cogs(self, row):
        floors, suit_lvls, _boss_lvls, pool, mults = row[:5]
        floor_index = max(0, int(floors[1]) - 1)
        mult = float(mults[min(floor_index, len(mults) - 1)]) if mults else 1.0
        min_pool = float(pool[0]) * mult
        max_pool = float(pool[1]) * mult
        low = max(1, int(min_pool / float(max(suit_lvls[1], 1))))
        high = max(1, int(max_pool / float(max(suit_lvls[0], 1))))
        return "~%s-%s" % (low, high)

    def on_tree_select(self, _event=None):
        if self._selection_guard:
            return
        selection = self.tree.selection()
        if not selection:
            return
        new_index = int(selection[0])
        if new_index == self.current_index:
            return

        if self.current_index is not None:
            if not self.commit_current(show_errors=True):
                self._selection_guard = True
                self.tree.selection_set(str(self.current_index))
                self.tree.focus(str(self.current_index))
                self._selection_guard = False
                return

        self.select_index(new_index)

    def select_index(self, index):
        self.current_index = index
        row = self.rows[index]
        floors, suit_lvls, boss_lvls, pool, mults = row[:5]
        revives = row[5][0] if len(row) > 5 and row[5] else 0

        self.loading_fields = True
        self.vars["floors_min"].set(str(floors[0]))
        self.vars["floors_max"].set(str(floors[1]))
        self.vars["suit_min"].set(str(suit_lvls[0]))
        self.vars["suit_max"].set(str(suit_lvls[1]))
        self.vars["boss_min"].set(str(boss_lvls[0]))
        self.vars["boss_max"].set(str(boss_lvls[1]))
        self.vars["pool_min"].set(str(pool[0]))
        self.vars["pool_max"].set(str(pool[1]))
        self.vars["revives"].set(str(revives))
        self._build_multiplier_entries(mults)
        self.loading_fields = False
        self.update_preview()
        self.status_var.set("Editing %s row %s." % (self._kind_for_index(index).lower(), index))

    def _build_multiplier_entries(self, values):
        for widget in self.multiplier_entries_frame.winfo_children():
            widget.destroy()

        self.multiplier_vars = []
        for index, value in enumerate(values):
            var = tk.StringVar(value=self._format_small_number(value))
            self._trace_var(var, self.on_field_changed)
            self.multiplier_vars.append(var)
            row = index // 5
            col = (index % 5) * 2
            ttk.Label(self.multiplier_entries_frame, text="Floor %s" % (index + 1)).grid(row=row, column=col, sticky=tk.W, padx=(0, 4), pady=3)
            ttk.Entry(self.multiplier_entries_frame, textvariable=var, width=7).grid(row=row, column=col + 1, sticky=tk.W, padx=(0, 14), pady=3)

    def _format_small_number(self, value):
        try:
            number = float(value)
            if number.is_integer():
                return str(int(number))
            return ("%.3f" % number).rstrip("0").rstrip(".")
        except Exception:
            return str(value)

    def on_field_changed(self):
        if self.loading_fields:
            return
        self.dirty = True
        self.update_preview()

    def reset_selected_from_file(self):
        if self.current_index is None:
            return
        try:
            fresh_model = SuitBuildingFile(self.file_var.get())
            fresh_rows = list(fresh_model.load())
            if self.current_index >= len(fresh_rows):
                raise ParseError("This row no longer exists on disk.")
            self.rows[self.current_index] = fresh_rows[self.current_index]
            self.select_index(self.current_index)
            self.refresh_tree_row(self.current_index)
            self.dirty = True
            self.status_var.set("Reset selected row from disk. Save Changes to keep it.")
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))

    def read_int(self, label, key):
        raw = self.vars[key].get().strip()
        try:
            value = int(float(raw))
        except Exception:
            raise ValueError("%s must be a whole number." % label)
        return value

    def read_int_pair(self, label, key_min, key_max):
        min_value = self.read_int(label + " min", key_min)
        max_value = self.read_int(label + " max", key_max)
        if min_value > max_value:
            raise ValueError("%s min cannot be higher than max." % label)
        return (min_value, max_value)

    def read_fields(self):
        floors = self.read_int_pair("Floors", "floors_min", "floors_max")
        suit_lvls = self.read_int_pair("Regular cog levels", "suit_min", "suit_max")
        boss_lvls = self.read_int_pair("Final floor boss level", "boss_min", "boss_max")
        pool = self.read_int_pair("Cog amount / level pool", "pool_min", "pool_max")
        revives = self.read_int("Skelecog revives", "revives")

        if floors[0] < 1 or floors[1] < 1:
            raise ValueError("Floors must be at least 1.")
        if suit_lvls[0] < 1 or boss_lvls[0] < 1:
            raise ValueError("Cog levels must be at least 1.")
        if suit_lvls[1] > COG_MAX_LEVEL or boss_lvls[1] > COG_MAX_LEVEL:
            raise ValueError("Cog levels cannot be higher than %s." % COG_MAX_LEVEL)
        if pool[0] < 1:
            raise ValueError("Cog amount / level pool must be at least 1.")
        if pool[1] < suit_lvls[0]:
            raise ValueError("Cog amount max is lower than the minimum regular cog level, so this row may spawn no regular cogs.")
        if revives < 0:
            raise ValueError("Skelecog revives cannot be below 0.")

        multipliers = []
        for index, var in enumerate(self.multiplier_vars):
            raw = var.get().strip()
            try:
                value = float(raw)
            except Exception:
                raise ValueError("Floor %s multiplier must be a number." % (index + 1))
            if value <= 0:
                raise ValueError("Floor %s multiplier must be greater than 0." % (index + 1))
            multipliers.append(value)

        if len(multipliers) < floors[1]:
            raise ValueError("A %s-floor max building needs at least %s floor multipliers. Click 'Match to max floors'." % (floors[1], floors[1]))

        row = (floors, suit_lvls, boss_lvls, pool, tuple(multipliers))
        if revives > 0:
            row += ((revives,),)
        return row

    def commit_current(self, show_errors=True):
        if self.current_index is None:
            return True
        try:
            row = self.read_fields()
        except Exception as exc:
            if show_errors:
                messagebox.showerror(APP_TITLE, str(exc))
                self.status_var.set("Fix the highlighted row before switching or saving.")
            return False

        self.rows[self.current_index] = row
        if self.model is not None:
            self.model.data = list(self.rows)
        self.refresh_tree_row(self.current_index)
        self.update_preview()
        return True

    def refresh_tree_row(self, index):
        if not self.tree.exists(str(index)):
            return
        self.tree.item(str(index), values=self._tree_values(index, self.rows[index]))

    def match_multiplier_count(self):
        try:
            max_floors = self.read_int("Floors max", "floors_max")
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return
        if max_floors < 1:
            messagebox.showerror(APP_TITLE, "Max floors must be at least 1.")
            return

        values = [var.get() for var in self.multiplier_vars]
        while len(values) < max_floors:
            values.append(values[-1] if values else "1")
        values = values[:max_floors]
        self._build_multiplier_entries(values)
        self.dirty = True
        self.update_preview()

    def set_ramp(self, mode):
        try:
            max_floors = self.read_int("Floors max", "floors_max")
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return
        if max_floors < 1:
            messagebox.showerror(APP_TITLE, "Max floors must be at least 1.")
            return

        values = []
        for i in range(max_floors):
            if mode == "flat":
                value = 1.0
            elif mode == "gentle":
                value = 1.0 + (i * 0.20)
            elif mode == "normal":
                value = 1.0 + (i * 0.40)
            elif mode == "steep":
                value = 1.0 + (i * 0.65)
            else:
                value = 1.0
            values.append(self._format_small_number(value))

        self._build_multiplier_entries(values)
        self.dirty = True
        self.update_preview()

    def scale_pool(self, scale):
        try:
            min_pool = self.read_int("Cog amount min", "pool_min")
            max_pool = self.read_int("Cog amount max", "pool_max")
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return

        new_min = max(1, int(round(min_pool * scale)))
        new_max = max(new_min, int(round(max_pool * scale)))
        self.vars["pool_min"].set(str(new_min))
        self.vars["pool_max"].set(str(new_max))
        self.dirty = True
        self.update_preview()

    def update_preview(self):
        try:
            row = self.read_fields()
            preview = self.make_preview(row)
            summary = self.make_summary(row)
        except Exception as exc:
            preview = "Fix this before saving:\n\n%s" % exc
            summary = "This row has an invalid value right now. Fix it before saving."

        self.summary_var.set(summary)
        self.preview_text.configure(state=tk.NORMAL)
        self.preview_text.delete("1.0", tk.END)
        self.preview_text.insert(tk.END, preview)
        self.preview_text.configure(state=tk.DISABLED)

    def make_summary(self, row):
        floors, suit_lvls, boss_lvls, pool, _mults = row[:5]
        revives_text = ""
        if len(row) > 5 and row[5] and row[5][0] > 0:
            revives_text = " Skelecog revives: %s." % row[5][0]
        return (
            "This difficulty can make %s-%s floor buildings. Regular cogs are level %s-%s. "
            "The final floor adds a boss cog at level %s-%s. Cog amount pool is %s-%s.%s"
        ) % (floors[0], floors[1], suit_lvls[0], suit_lvls[1], boss_lvls[0], boss_lvls[1], pool[0], pool[1], revives_text)

    def make_preview(self, row):
        floors, suit_lvls, boss_lvls, pool, mults = row[:5]
        lines = []
        lines.append(COG_COUNT_HELP + "\n\n")
        lines.append("Estimated regular cogs by floor:\n")
        max_floor = int(floors[1])
        for floor_index in range(max_floor):
            mult = float(mults[min(floor_index, len(mults) - 1)])
            min_pool = int(float(pool[0]) * mult)
            max_pool = int(float(pool[1]) * mult)
            rough_low = max(1, int(min_pool / float(max(suit_lvls[1], 1))))
            rough_high = max(1, int(max_pool / float(max(suit_lvls[0], 1))))
            final_note = ""
            if floor_index + 1 == max_floor:
                final_note = " + 1 final boss cog level %s-%s" % (boss_lvls[0], boss_lvls[1])
            lines.append("  Floor %s: pool %s-%s, roughly %s-%s regular cogs%s\n" % (
                floor_index + 1, min_pool, max_pool, rough_low, rough_high, final_note
            ))

        lines.append("\nNotes:\n")
        lines.append("  - Only 4 cogs can be active in the battle at once. Extra cogs become reserves.\n")
        lines.append("  - Raising cog levels makes the same pool create fewer, stronger cogs.\n")
        lines.append("  - Raising the pool makes the building longer because it creates more cogs.\n")
        if self.current_index is not None and self.current_index > NORMAL_BUILDING_LAST_INDEX:
            lines.append("  - This is a special row, not a normal street difficulty row.\n")
        return "".join(lines)

    def save_file(self):
        if not self.commit_current(show_errors=True):
            return
        if self.model is None:
            messagebox.showerror(APP_TITLE, "No file is loaded.")
            return
        try:
            self.model.data = list(self.rows)
            backup = self.model.save()
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return

        self.dirty = False
        self.status_var.set("Saved. Backup created: %s" % backup)
        messagebox.showinfo(APP_TITLE, "Saved SuitBuildingGlobals.py.\n\nBackup created:\n%s" % backup)

    def destroy(self):
        if self._standalone and self.dirty:
            try:
                result = messagebox.askyesnocancel(APP_TITLE, "Save your changes before closing?")
                if result is None:
                    return
                if result:
                    self.save_file()
                    if self.dirty:
                        return
            except Exception:
                pass
        tk.Frame.destroy(self)


def check_file(path):
    model = SuitBuildingFile(path)
    rows = model.load()
    print("Loaded %s rows from %s" % (len(rows), path))
    print(model._format_data(rows)[:300])
    return 0


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--check":
        return check_file(sys.argv[2])
    return run_standalone(DifficultyEditor)


if __name__ == "__main__":
    sys.exit(main())
