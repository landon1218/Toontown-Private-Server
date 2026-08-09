#!/usr/bin/env python3
"""Boss Battle Wave Editor for VP / CFO / CJ / CEO.

Edits config/boss_battle_waves.json. The AI server reads that JSON when
creating the cog battles for each boss and falls back to old code if a boss,
phase, or toon group is disabled/missing.
"""

import copy
import json
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from editor_suite_common import EmbeddableEditorMixin, apply_cog_theme, run_standalone
except ImportError:  # allow running from another working directory
    import os as _os
    sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    from editor_suite_common import EmbeddableEditorMixin, apply_cog_theme, run_standalone

SUITS_BY_DEPT = {
    'c': [('random', 'Random Bossbot'), ('f', 'Flunky'), ('p', 'Pencil Pusher'), ('ym', 'Yesman'), ('mm', 'Micromanager'), ('ds', 'Downsizer'), ('hh', 'Head Hunter'), ('cr', 'Corporate Raider'), ('tbc', 'The Big Cheese')],
    'l': [('random', 'Random Lawbot'), ('bf', 'Bottom Feeder'), ('b', 'Bloodsucker'), ('dt', 'Double Talker'), ('ac', 'Ambulance Chaser'), ('bs', 'Back Stabber'), ('sd', 'Spin Doctor'), ('le', 'Legal Eagle'), ('bw', 'Big Wig')],
    'm': [('random', 'Random Cashbot'), ('sc', 'Short Change'), ('pp', 'Penny Pincher'), ('tw', 'Tightwad'), ('bc', 'Bean Counter'), ('nc', 'Number Cruncher'), ('mb', 'Money Bags'), ('ls', 'Loan Shark'), ('rb', 'Robber Baron')],
    's': [('random', 'Random Sellbot'), ('cc', 'Cold Caller'), ('tm', 'Telemarketer'), ('nd', 'Name Dropper'), ('gh', 'Glad Hander'), ('ms', 'Mover & Shaker'), ('tf', 'Two-Face'), ('m', 'The Mingler'), ('mh', 'Mr. Hollywood')]
}

BOSS_ORDER = ['sellbot_vp', 'cashbot_cfo', 'lawbot_cj', 'bossbot_ceo',
              'sellbot_field_office', 'lawbot_field_office']
BOSS_LABELS = {
    'sellbot_vp': 'Sellbot VP',
    'cashbot_cfo': 'Cashbot CFO',
    'lawbot_cj': 'Lawbot CJ',
    'bossbot_ceo': 'Bossbot CEO',
    # Cogdominium Field Offices: phase 1 is the wave before the minigame,
    # phase 2 is the boss floor wave.  The level 15 final boss and its two
    # Support Bots are added in code after phase 2 is cleared.
    'sellbot_field_office': 'Sellbot Field Office',
    'lawbot_field_office': 'Lawbot Field Office'
}
DEPT_LABELS = {'s': 'Sellbot', 'm': 'Cashbot', 'l': 'Lawbot', 'c': 'Bossbot'}

MIN_COG_LEVEL = 1
MAX_COG_LEVEL = 15
MAX_COG_COUNT = 20

DEFAULT_CONFIG = {
  "version": 1,
  "enabled": True,
  "notes": [
    "Boss cog battle waves are read by the AI server. Restart the AI/server after saving changes.",
    "Each toon_group is the number of toons on that battle side, normally 1-4.",
    "Only four active cogs can fight at once. Extra active entries are moved into reserves at 100 percent join chance.",
    "Reserve join_chance is the percent of enemy HP removed before that reserve cog joins."
  ],
  "bosses": {}
}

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
    'reserve_row': '#211f18'
}

DEPT_ACCENTS = {
    's': ('#b4473f', 'SELLBOT'),
    'm': ('#39774f', 'CASHBOT'),
    'l': ('#456e9d', 'LAWBOT'),
    'c': ('#8b6d37', 'BOSSBOT')
}


def entry(level, count=1, suit='random', join_chance=None):
    data = {"suit": suit, "level": level, "count": count}
    if join_chance is not None:
        data["join_chance"] = join_chance
    return data


def wave(active, reserve):
    return {"active": active, "reserve": reserve}


def generic_waves(low, high, boss12=False):
    return {
        "1": wave([entry(low), entry(min(low + 1, high))], [entry(min(low + 2, high), join_chance=35), entry(12 if boss12 else high, join_chance=75)]),
        "2": wave([entry(low), entry(min(low + 1, high)), entry(min(low + 2, high))], [entry(high, join_chance=30), entry(12 if boss12 else high, join_chance=65)]),
        "3": wave([entry(low), entry(min(low + 1, high)), entry(min(low + 2, high))], [entry(high, join_chance=25), entry(high, join_chance=55), entry(12 if boss12 else high, join_chance=80)]),
        "4": wave([entry(low), entry(min(low + 1, high)), entry(min(low + 2, high)), entry(high)], [entry(high, join_chance=25), entry(high, join_chance=50), entry(12 if boss12 else high, join_chance=75), entry(12 if boss12 else high, join_chance=100)])
    }


def build_default_config():
    config = copy.deepcopy(DEFAULT_CONFIG)
    bosses = {
        'sellbot_vp': ('Sellbot VP', 's', [('1', 'Phase 1 - Factory Battle', False, 0, 5, 6, True), ('2', 'Phase 2 - Skelecog Battle', True, 0, 6, 8, True)]),
        'cashbot_cfo': ('Cashbot CFO', 'm', [('1', 'Phase 1 - Vault Battle', False, 0, 7, 12, False)]),
        'lawbot_cj': ('Lawbot CJ', 'l', [('1', 'Phase 1 - Cog Battle', False, 0, 7, 12, False), ('2', 'Phase 2 - Skelecog Battle', True, 0, 8, 12, False)]),
        'bossbot_ceo': ('Bossbot CEO', 'c', [('1', 'Phase 1 - Waiter Battle', False, 0, 8, 12, False), ('3', 'Phase 3 - Diner Battle', True, 1, 9, 12, False)]),
        # Cogdominium Field Offices.  Phase 1 is the wave fought before the
        # minigame, phase 2 is the boss floor wave; the level 15 final boss
        # and its two Support Bots are added in code after phase 2 clears.
        'sellbot_field_office': ('Sellbot Field Office', 's', [('1', 'Phase 1 - Entry Wave', False, 0, 8, 12, False), ('2', 'Phase 2 - Boss Floor Wave', False, 0, 8, 12, False)]),
        'lawbot_field_office': ('Lawbot Field Office', 'l', [('1', 'Phase 1 - Entry Wave', False, 0, 8, 12, False), ('2', 'Phase 2 - Boss Floor Wave', False, 0, 8, 12, False)])
    }
    for key, (name, dept, phases) in bosses.items():
        config['bosses'][key] = {'display_name': name, 'dept': dept, 'enabled': True, 'battle_phases': {}}
        for phase_id, phase_name, default_skele, default_revives, low, high, boss12 in phases:
            config['bosses'][key]['battle_phases'][phase_id] = {
                'display_name': phase_name,
                'enabled': True,
                'default_skelecog': default_skele,
                'default_revives': default_revives,
                'toon_groups': generic_waves(low, high, boss12=boss12)
            }
    return config


class BossWaveEditor(EmbeddableEditorMixin, tk.Frame):
    def __init__(self, master=None, standalone=True):
        tk.Frame.__init__(self, master)
        self._standalone = standalone
        self.title('Cog Suit Boss Battle Wave Editor')
        self.geometry('1260x820')
        self.minsize(1100, 720)
        self.root_path = self.find_root_path()
        self.config_path = os.path.join(self.root_path, 'config', 'boss_battle_waves.json')
        self.config_data = None
        self.current_list_name = 'active'
        self.list_var = tk.StringVar(value='active')
        self.selected_index = None
        self.dirty = False
        self._building = False
        self.configure(bg=COG_COLORS['bg'])
        self.setup_style()
        self.load_config(create_if_missing=True)
        self.build_ui()
        self.refresh_everything()
        self.protocol('WM_DELETE_WINDOW', self.on_close)

    def find_root_path(self):
        here = os.path.abspath(os.path.dirname(__file__))
        root = os.path.abspath(os.path.join(here, os.pardir))
        if os.path.isdir(os.path.join(root, 'toontown')):
            return root
        return os.getcwd()

    def setup_style(self):
        apply_cog_theme(self)

    def apply_theme(self):
        """Re-apply this tool's theme (called by the suite when it becomes active)."""
        apply_cog_theme(self)

    def load_config(self, create_if_missing=False):
        if os.path.exists(self.config_path):
            with open(self.config_path, 'r') as handle:
                self.config_data = json.load(handle)
        elif create_if_missing:
            self.config_data = build_default_config()
            self.save_config(show_message=False)
        else:
            self.config_data = build_default_config()
        self.ensure_config_shape()
        self.dirty = False

    def ensure_config_shape(self):
        defaults = build_default_config()
        if not isinstance(self.config_data, dict):
            self.config_data = defaults
        self.config_data.setdefault('version', 1)
        self.config_data.setdefault('enabled', True)
        self.config_data.setdefault('notes', defaults['notes'])
        self.config_data.setdefault('bosses', {})
        for boss_key, boss_spec in defaults['bosses'].items():
            self.config_data['bosses'].setdefault(boss_key, copy.deepcopy(boss_spec))
            self.config_data['bosses'][boss_key].setdefault('display_name', boss_spec['display_name'])
            self.config_data['bosses'][boss_key].setdefault('dept', boss_spec['dept'])
            self.config_data['bosses'][boss_key].setdefault('enabled', True)
            self.config_data['bosses'][boss_key].setdefault('battle_phases', {})
            for phase_id, phase_spec in boss_spec['battle_phases'].items():
                self.config_data['bosses'][boss_key]['battle_phases'].setdefault(phase_id, copy.deepcopy(phase_spec))
                phase = self.config_data['bosses'][boss_key]['battle_phases'][phase_id]
                phase.setdefault('display_name', phase_spec['display_name'])
                phase.setdefault('enabled', True)
                phase.setdefault('default_skelecog', phase_spec.get('default_skelecog', False))
                phase.setdefault('default_revives', phase_spec.get('default_revives', 0))
                phase.setdefault('toon_groups', {})
                for group_id, group_spec in phase_spec['toon_groups'].items():
                    phase['toon_groups'].setdefault(group_id, copy.deepcopy(group_spec))
                    phase['toon_groups'][group_id].setdefault('active', [])
                    phase['toon_groups'][group_id].setdefault('reserve', [])

    def build_ui(self):
        header = tk.Frame(self, bg=COG_COLORS['header'])
        header.pack(fill=tk.X)
        header.columnconfigure(0, weight=1)

        title_area = tk.Frame(header, bg=COG_COLORS['header'])
        title_area.grid(row=0, column=0, sticky='w', padx=16, pady=(12, 10))
        tk.Label(title_area, text='COG SUIT BATTLE CONTROL PANEL', bg=COG_COLORS['header'], fg=COG_COLORS['heading'], font=('Segoe UI', 17, 'bold')).pack(anchor='w')
        tk.Label(title_area, text='VP / CFO / CJ / CEO wave editor  •  custom JSON battle tuning', bg=COG_COLORS['header'], fg=COG_COLORS['muted'], font=('Segoe UI', 9)).pack(anchor='w', pady=(2, 0))

        header_actions = ttk.Frame(header, style='Header.TFrame')
        header_actions.grid(row=0, column=1, sticky='e', padx=16, pady=12)
        ttk.Button(header_actions, text='Validate', command=self.validate_and_show).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(header_actions, text='Reload', command=self.reload_config).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(header_actions, text='Save JSON', style='Accent.TButton', command=self.save_config).pack(side=tk.LEFT)

        path_frame = tk.Frame(self, bg=COG_COLORS['bg'])
        path_frame.pack(fill=tk.X, padx=14, pady=(8, 0))
        self.path_label = tk.Label(path_frame, text='Editing: %s' % self.config_path, bg=COG_COLORS['bg'], fg=COG_COLORS['muted'], anchor='w', font=('Segoe UI', 9))
        self.path_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        main = ttk.Frame(self, padding=(14, 10, 14, 8))
        main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)

        left = ttk.Frame(main, style='Panel.TFrame', padding=10)
        left.grid(row=0, column=0, sticky='nsw', padx=(0, 12))
        left.columnconfigure(0, weight=1)

        select_box = ttk.LabelFrame(left, text='SELECT BATTLE', style='Section.TLabelframe', padding=(10, 8, 10, 10))
        select_box.grid(row=0, column=0, sticky='we')
        select_box.columnconfigure(0, weight=1)
        ttk.Label(select_box, text='Choose the boss, phase, and toon group you want to tune.', style='Hint.TLabel', wraplength=270).grid(row=0, column=0, sticky='we', pady=(0, 8))

        self.global_enabled = tk.BooleanVar(value=True)
        ttk.Checkbutton(select_box, text='Use custom boss battle waves', variable=self.global_enabled, command=self.on_global_enabled).grid(row=1, column=0, sticky='w', pady=(0, 10))

        ttk.Label(select_box, text='Boss', style='Panel.TLabel').grid(row=2, column=0, sticky='w')
        self.boss_var = tk.StringVar(value='sellbot_vp')
        self.boss_combo = ttk.Combobox(select_box, textvariable=self.boss_var, state='readonly', values=[BOSS_LABELS[k] for k in BOSS_ORDER], width=31)
        self.boss_combo.grid(row=3, column=0, sticky='we', pady=(2, 8))
        self.boss_combo.bind('<<ComboboxSelected>>', self.on_boss_selected)

        self.boss_enabled = tk.BooleanVar(value=True)
        ttk.Checkbutton(select_box, text='Enable this boss override', variable=self.boss_enabled, command=self.on_boss_enabled).grid(row=4, column=0, sticky='w', pady=(0, 10))

        ttk.Label(select_box, text='Battle phase', style='Panel.TLabel').grid(row=5, column=0, sticky='w')
        self.phase_var = tk.StringVar()
        self.phase_combo = ttk.Combobox(select_box, textvariable=self.phase_var, state='readonly', width=31)
        self.phase_combo.grid(row=6, column=0, sticky='we', pady=(2, 8))
        self.phase_combo.bind('<<ComboboxSelected>>', self.on_phase_selected)

        self.phase_enabled = tk.BooleanVar(value=True)
        ttk.Checkbutton(select_box, text='Enable this phase override', variable=self.phase_enabled, command=self.on_phase_enabled).grid(row=7, column=0, sticky='w', pady=(0, 8))

        phase_box = ttk.LabelFrame(left, text='PHASE DEFAULTS', style='Section.TLabelframe', padding=(10, 8, 10, 10))
        phase_box.grid(row=1, column=0, sticky='we', pady=(10, 0))
        phase_box.columnconfigure(1, weight=1)
        self.default_skele = tk.BooleanVar(value=False)
        ttk.Checkbutton(phase_box, text='Skelecogs by default', variable=self.default_skele, command=self.on_phase_flags).grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 6))
        ttk.Label(phase_box, text='Default revives', style='Panel.TLabel').grid(row=1, column=0, sticky='w')
        self.default_revives = tk.IntVar(value=0)
        ttk.Spinbox(phase_box, from_=0, to=10, textvariable=self.default_revives, width=7, command=self.on_phase_flags).grid(row=1, column=1, sticky='w', padx=(10, 0))
        ttk.Label(phase_box, text='Entries can override these defaults one cog at a time.', style='TinyHint.TLabel', wraplength=260).grid(row=2, column=0, columnspan=2, sticky='we', pady=(8, 0))

        group_box = ttk.LabelFrame(left, text='TOON GROUP SIZE', style='Section.TLabelframe', padding=(10, 8, 10, 10))
        group_box.grid(row=2, column=0, sticky='we', pady=(10, 0))
        self.group_var = tk.StringVar(value='1')
        for i in range(1, 5):
            text = '%d toon%s' % (i, '' if i == 1 else 's')
            ttk.Radiobutton(group_box, text=text, value=str(i), variable=self.group_var, command=self.on_group_selected).grid(row=0, column=i - 1, sticky='w', padx=(0, 10))
        ttk.Label(group_box, text='A full 8-toon boss usually has two groups of 4.', style='TinyHint.TLabel', wraplength=270).grid(row=1, column=0, columnspan=4, sticky='we', pady=(8, 0))

        preset_box = ttk.LabelFrame(left, text='QUICK TOOLS', style='Section.TLabelframe', padding=(10, 8, 10, 10))
        preset_box.grid(row=3, column=0, sticky='we', pady=(10, 0))
        preset_box.columnconfigure(0, weight=1)
        ttk.Button(preset_box, text='Copy Group 1 → All Groups', command=self.copy_group_one_to_all).grid(row=0, column=0, sticky='we', pady=(0, 6))
        ttk.Button(preset_box, text='Scale This Group From Previous', command=self.scale_from_previous_group).grid(row=1, column=0, sticky='we', pady=(0, 6))
        ttk.Button(preset_box, text='Reset Current Phase Defaults', command=self.reset_current_phase).grid(row=2, column=0, sticky='we', pady=(0, 6))
        ttk.Button(preset_box, text='Reset All Defaults', style='Danger.TButton', command=self.reset_all_defaults).grid(row=3, column=0, sticky='we')

        file_box = ttk.LabelFrame(left, text='JSON COPY', style='Section.TLabelframe', padding=(10, 8, 10, 10))
        file_box.grid(row=4, column=0, sticky='we', pady=(10, 0))
        file_box.columnconfigure(0, weight=1)
        file_box.columnconfigure(1, weight=1)
        ttk.Button(file_box, text='Import...', command=self.import_json).grid(row=0, column=0, sticky='we', padx=(0, 5))
        ttk.Button(file_box, text='Export...', command=self.export_json).grid(row=0, column=1, sticky='we', padx=(5, 0))

        right = ttk.Frame(main, style='Panel.TFrame', padding=12)
        right.grid(row=0, column=1, sticky='nsew')
        right.rowconfigure(2, weight=1)
        right.columnconfigure(0, weight=1)

        summary = ttk.LabelFrame(right, text='CURRENT WAVE', style='Section.TLabelframe', padding=(10, 8, 10, 10))
        summary.grid(row=0, column=0, sticky='we')
        summary.columnconfigure(1, weight=1)
        self.dept_badge = tk.Label(summary, text='SELLBOT', bg=DEPT_ACCENTS['s'][0], fg='#ffffff', font=('Segoe UI', 9, 'bold'), padx=10, pady=3)
        self.dept_badge.grid(row=0, column=0, sticky='w', padx=(0, 10))
        self.summary_label = ttk.Label(summary, text='', style='SubTitle.TLabel')
        self.summary_label.grid(row=0, column=1, sticky='w')
        self.active_note = ttk.Label(summary, text='Active cogs start in battle. Reserve cogs join by HP removed percentage.', style='Hint.TLabel')
        self.active_note.grid(row=1, column=0, columnspan=2, sticky='w', pady=(6, 0))

        list_tabs = ttk.Frame(right, style='Panel.TFrame')
        list_tabs.grid(row=1, column=0, sticky='we', pady=(10, 0))
        list_tabs.columnconfigure(2, weight=1)
        ttk.Radiobutton(list_tabs, text='ACTIVE COGS', value='active', variable=self.list_var, style='ListToggle.TRadiobutton', command=lambda: self.switch_list('active')).grid(row=0, column=0, sticky='w', padx=(0, 16))
        ttk.Radiobutton(list_tabs, text='RESERVE WAVES', value='reserve', variable=self.list_var, style='ListToggle.TRadiobutton', command=lambda: self.switch_list('reserve')).grid(row=0, column=1, sticky='w', padx=(0, 16))
        self.list_label = ttk.Label(list_tabs, text='', style='Hint.TLabel')
        self.list_label.grid(row=0, column=2, sticky='w')
        ttk.Button(list_tabs, text='Move Up', command=lambda: self.move_selected(-1)).grid(row=0, column=3, sticky='e', padx=(6, 0))
        ttk.Button(list_tabs, text='Move Down', command=lambda: self.move_selected(1)).grid(row=0, column=4, sticky='e', padx=(6, 0))

        tree_frame = ttk.Frame(right, style='Panel.TFrame')
        tree_frame.grid(row=2, column=0, sticky='nsew', pady=(8, 10))
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        columns = ('count', 'suit', 'level', 'skele', 'revives', 'v2', 'join')
        self.tree = ttk.Treeview(tree_frame, columns=columns, show='headings', selectmode='browse')
        headings = {'count': 'Count', 'suit': 'Cog', 'level': 'Level', 'skele': 'Skele', 'revives': 'Revives', 'v2': 'V2.0', 'join': 'Join %'}
        widths = {'count': 70, 'suit': 260, 'level': 70, 'skele': 70, 'revives': 80, 'v2': 70, 'join': 80}
        for col in columns:
            self.tree.heading(col, text=headings[col])
            self.tree.column(col, width=widths[col], anchor=tk.CENTER if col != 'suit' else tk.W)
        self.tree.grid(row=0, column=0, sticky='nsew')
        scroll = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky='ns')
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.tag_configure('active_even', background=COG_COLORS['row_even'])
        self.tree.tag_configure('active_odd', background=COG_COLORS['row_odd'])
        self.tree.tag_configure('reserve_even', background=COG_COLORS['reserve_row'])
        self.tree.tag_configure('reserve_odd', background='#29251b')
        self.tree.bind('<<TreeviewSelect>>', self.on_tree_select)
        self.tree.bind('<Double-1>', self.on_tree_double_click)

        editor = ttk.LabelFrame(right, text='COG ENTRY EDITOR', style='Section.TLabelframe', padding=(10, 8, 10, 10))
        editor.grid(row=3, column=0, sticky='we')
        for i in range(9):
            editor.columnconfigure(i, weight=1)
        ttk.Label(editor, text='Count', style='Panel.TLabel').grid(row=0, column=0, sticky='w')
        ttk.Label(editor, text='Cog', style='Panel.TLabel').grid(row=0, column=1, sticky='w')
        ttk.Label(editor, text='Level', style='Panel.TLabel').grid(row=0, column=2, sticky='w')
        self.join_label = ttk.Label(editor, text='Join %', style='Panel.TLabel')
        self.join_label.grid(row=0, column=3, sticky='w')
        ttk.Label(editor, text='Revives', style='Panel.TLabel').grid(row=0, column=4, sticky='w')
        self.count_var = tk.IntVar(value=1)
        self.level_var = tk.IntVar(value=5)
        self.join_var = tk.IntVar(value=50)
        self.revives_var = tk.IntVar(value=0)
        self.suit_var = tk.StringVar(value='random')
        self.skele_var = tk.BooleanVar(value=False)
        self.v2_var = tk.BooleanVar(value=False)
        self.count_spin = ttk.Spinbox(editor, from_=1, to=20, textvariable=self.count_var, width=6)
        self.count_spin.grid(row=1, column=0, sticky='we', padx=(0, 8))
        self.suit_combo = ttk.Combobox(editor, textvariable=self.suit_var, state='readonly', width=28)
        self.suit_combo.grid(row=1, column=1, sticky='we', padx=(0, 8))
        self.level_spin = ttk.Spinbox(editor, from_=MIN_COG_LEVEL, to=MAX_COG_LEVEL, textvariable=self.level_var, width=6)
        self.level_spin.grid(row=1, column=2, sticky='we', padx=(0, 8))
        self.join_spin = ttk.Spinbox(editor, from_=0, to=100, textvariable=self.join_var, width=6)
        self.join_spin.grid(row=1, column=3, sticky='we', padx=(0, 8))
        self.revives_spin = ttk.Spinbox(editor, from_=0, to=10, textvariable=self.revives_var, width=6)
        self.revives_spin.grid(row=1, column=4, sticky='we', padx=(0, 8))
        ttk.Checkbutton(editor, text='Skele', variable=self.skele_var).grid(row=1, column=5, sticky='w', padx=(0, 8))
        ttk.Checkbutton(editor, text='V2.0', variable=self.v2_var).grid(row=1, column=6, sticky='w', padx=(0, 8))
        ttk.Button(editor, text='Add Entry', style='Accent.TButton', command=self.add_entry).grid(row=1, column=7, sticky='we', padx=(0, 6))
        ttk.Button(editor, text='Update Selected', command=self.update_entry).grid(row=1, column=8, sticky='we')
        self.editor_hint = ttk.Label(editor, text='', style='TinyHint.TLabel')
        self.editor_hint.grid(row=2, column=0, columnspan=9, sticky='we', pady=(8, 0))

        action_frame = ttk.Frame(right, style='Panel.TFrame')
        action_frame.grid(row=4, column=0, sticky='we', pady=(8, 0))
        ttk.Button(action_frame, text='Duplicate Selected', command=self.duplicate_selected).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(action_frame, text='Delete Selected', style='Danger.TButton', command=self.delete_selected).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(action_frame, text='Clear Current List', style='Danger.TButton', command=self.clear_current_list).pack(side=tk.LEFT, padx=(0, 6))

        self.status_var = tk.StringVar(value='Ready. Choose a boss, phase, group, then edit active or reserve cogs.')
        status = tk.Label(self, textvariable=self.status_var, bg=COG_COLORS['header'], fg=COG_COLORS['muted'], anchor='w', font=('Segoe UI', 9), padx=14, pady=5)
        status.pack(side=tk.BOTTOM, fill=tk.X)

    def get_boss_key(self):
        selected_label = self.boss_var.get()
        for key in BOSS_ORDER:
            if BOSS_LABELS[key] == selected_label:
                return key
        return self.boss_var.get() or 'sellbot_vp'

    def get_boss(self):
        return self.config_data['bosses'][self.get_boss_key()]

    def phase_id_from_label(self, label):
        boss = self.get_boss()
        for phase_id, spec in boss['battle_phases'].items():
            if self.format_phase_label(phase_id, spec) == label:
                return phase_id
        return sorted(boss['battle_phases'].keys())[0]

    def get_phase_id(self):
        return self.phase_id_from_label(self.phase_var.get())

    def get_phase(self):
        return self.get_boss()['battle_phases'][self.get_phase_id()]

    def get_group(self):
        phase = self.get_phase()
        return phase['toon_groups'][self.group_var.get()]

    def format_phase_label(self, phase_id, spec):
        return '%s: %s' % (phase_id, spec.get('display_name', 'Battle Phase'))

    def mark_dirty(self):
        self.dirty = True
        self.title('Cog Suit Boss Battle Wave Editor *')
        if hasattr(self, 'status_var'):
            self.status_var.set('Unsaved changes. Save JSON when you are done tuning this wave.')

    def refresh_everything(self):
        self._building = True
        self.list_var.set(self.current_list_name)
        self.global_enabled.set(bool(self.config_data.get('enabled', True)))
        boss_key = self.get_boss_key()
        if boss_key not in BOSS_ORDER:
            boss_key = 'sellbot_vp'
        self.boss_var.set(BOSS_LABELS[boss_key])
        self.refresh_phase_combo()
        self.refresh_flags()
        self.refresh_suit_combo()
        self.refresh_tree()
        self.refresh_editor_state()
        self._building = False

    def refresh_phase_combo(self):
        boss = self.get_boss()
        phases = boss.get('battle_phases', {})
        labels = [self.format_phase_label(k, phases[k]) for k in sorted(phases.keys(), key=lambda x: int(x))]
        self.phase_combo.configure(values=labels)
        if self.phase_var.get() not in labels:
            self.phase_var.set(labels[0] if labels else '')

    def refresh_flags(self):
        boss = self.get_boss()
        phase = self.get_phase()
        self.boss_enabled.set(bool(boss.get('enabled', True)))
        self.phase_enabled.set(bool(phase.get('enabled', True)))
        self.default_skele.set(bool(phase.get('default_skelecog', False)))
        self.default_revives.set(int(phase.get('default_revives', 0)))

    def refresh_suit_combo(self):
        dept = self.get_boss().get('dept', 's')
        choices = ['%s - %s' % (code, name) for code, name in SUITS_BY_DEPT.get(dept, SUITS_BY_DEPT['s'])]
        self.suit_combo.configure(values=choices)
        current = self.suit_var.get()
        current_code = current.split(' - ', 1)[0] if ' - ' in current else current
        if current_code not in [c.split(' - ')[0] for c in choices]:
            self.suit_var.set(choices[0])
        else:
            for choice in choices:
                if choice.startswith(current_code + ' - '):
                    self.suit_var.set(choice)
                    break

    def refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        group = self.get_group()
        entries = group.get(self.current_list_name, [])
        for index, entry in enumerate(entries):
            tag = '%s_%s' % (self.current_list_name, 'even' if index % 2 == 0 else 'odd')
            self.tree.insert('', tk.END, iid=str(index), values=self.entry_to_values(entry), tags=(tag,))
        boss = self.get_boss()
        phase = self.get_phase()
        active_count = sum(int(e.get('count', 1)) for e in group.get('active', []))
        reserve_count = sum(int(e.get('count', 1)) for e in group.get('reserve', []))
        dept = boss.get('dept', 's')
        accent, dept_name = DEPT_ACCENTS.get(dept, DEPT_ACCENTS['s'])
        if hasattr(self, 'dept_badge'):
            self.dept_badge.configure(text=dept_name, bg=accent)
        self.summary_label.configure(text='%s  |  %s  |  %s toon group' % (boss.get('display_name'), phase.get('display_name'), self.group_var.get()))
        if hasattr(self, 'list_label'):
            self.list_label.configure(text='%d active / %d reserve cogs in this group' % (active_count, reserve_count))
        if self.current_list_name == 'active' and active_count > 4:
            self.active_note.configure(text='Warning: this group has %d active cogs. The game can only fight 4 at once and will move extras into reserves.' % active_count)
        else:
            self.active_note.configure(text='Active cogs start in battle. Reserve cogs join when enemy HP removed reaches their Join %.')
        self.selected_index = None
        self.refresh_editor_state()

    def refresh_editor_state(self):
        if not hasattr(self, 'join_spin'):
            return
        is_reserve = self.current_list_name == 'reserve'
        self.list_var.set(self.current_list_name)
        self.join_spin.configure(state='normal' if is_reserve else 'disabled')
        self.join_label.configure(text='Join %' if is_reserve else 'Join %')
        if is_reserve:
            self.editor_hint.configure(text='Reserve cogs wait off-screen, then join when the battle has removed this percent of enemy HP.')
        else:
            self.editor_hint.configure(text='Active cogs begin on the field immediately. Join % is disabled here because it only applies to reserves.')

    def suit_display(self, code):
        dept = self.get_boss().get('dept', 's')
        for suit_code, name in SUITS_BY_DEPT.get(dept, []):
            if suit_code == code:
                return '%s - %s' % (suit_code, name)
        return code

    def entry_to_values(self, entry):
        return (
            entry.get('count', 1),
            self.suit_display(entry.get('suit', 'random')),
            entry.get('level', 1),
            'yes' if entry.get('skelecog', self.get_phase().get('default_skelecog', False)) else 'no',
            entry.get('revives', self.get_phase().get('default_revives', 0)),
            'yes' if entry.get('v2', False) else 'no',
            entry.get('join_chance', '') if self.current_list_name == 'reserve' else ''
        )

    def selected_entries(self):
        return self.get_group().setdefault(self.current_list_name, [])

    def combo_code(self):
        value = self.suit_var.get()
        if ' - ' in value:
            return value.split(' - ', 1)[0]
        return value or 'random'

    def form_entry(self):
        data = {
            'suit': self.combo_code(),
            'level': max(MIN_COG_LEVEL, min(MAX_COG_LEVEL, int(self.level_var.get()))),
            'count': max(1, min(MAX_COG_COUNT, int(self.count_var.get())))
        }
        phase = self.get_phase()
        if bool(self.skele_var.get()) != bool(phase.get('default_skelecog', False)):
            data['skelecog'] = bool(self.skele_var.get())
        if int(self.revives_var.get()) != int(phase.get('default_revives', 0)):
            data['revives'] = max(0, min(10, int(self.revives_var.get())))
        if bool(self.v2_var.get()):
            data['v2'] = True
        if self.current_list_name == 'reserve':
            data['join_chance'] = max(0, min(100, int(self.join_var.get())))
        return data

    def load_entry_into_form(self, entry):
        self.count_var.set(int(entry.get('count', 1)))
        self.level_var.set(int(entry.get('level', 1)))
        self.join_var.set(int(entry.get('join_chance', 50)))
        self.revives_var.set(int(entry.get('revives', self.get_phase().get('default_revives', 0))))
        self.skele_var.set(bool(entry.get('skelecog', self.get_phase().get('default_skelecog', False))))
        self.v2_var.set(bool(entry.get('v2', False)))
        code = entry.get('suit', 'random')
        self.suit_var.set(code)
        self.refresh_suit_combo()

    def on_boss_selected(self, _event=None):
        if self._building:
            return
        self.refresh_phase_combo()
        self.refresh_flags()
        self.refresh_suit_combo()
        self.refresh_tree()
        if hasattr(self, 'status_var'):
            self.status_var.set('Boss changed. Review each phase and group before saving.')

    def on_phase_selected(self, _event=None):
        if self._building:
            return
        self.refresh_flags()
        self.refresh_tree()
        if hasattr(self, 'status_var'):
            self.status_var.set('Phase changed. Active and reserve lists are separate for each toon group.')

    def on_group_selected(self):
        if self._building:
            return
        self.refresh_tree()
        if hasattr(self, 'status_var'):
            self.status_var.set('Toon group changed. This group has its own active and reserve wave setup.')

    def on_global_enabled(self):
        self.config_data['enabled'] = bool(self.global_enabled.get())
        self.mark_dirty()

    def on_boss_enabled(self):
        self.get_boss()['enabled'] = bool(self.boss_enabled.get())
        self.mark_dirty()

    def on_phase_enabled(self):
        self.get_phase()['enabled'] = bool(self.phase_enabled.get())
        self.mark_dirty()

    def on_phase_flags(self):
        if self._building:
            return
        phase = self.get_phase()
        phase['default_skelecog'] = bool(self.default_skele.get())
        phase['default_revives'] = max(0, min(10, int(self.default_revives.get())))
        self.mark_dirty()
        self.refresh_tree()

    def switch_list(self, list_name):
        self.current_list_name = list_name
        self.list_var.set(list_name)
        self.refresh_tree()
        if hasattr(self, 'status_var'):
            self.status_var.set('Editing %s cogs for the current group.' % ('reserve' if list_name == 'reserve' else 'active'))

    def on_tree_select(self, _event=None):
        selection = self.tree.selection()
        if not selection:
            self.selected_index = None
            return
        self.selected_index = int(selection[0])
        entries = self.selected_entries()
        if 0 <= self.selected_index < len(entries):
            self.load_entry_into_form(entries[self.selected_index])

    def on_tree_double_click(self, _event=None):
        self.update_entry()

    def add_entry(self):
        self.selected_entries().append(self.form_entry())
        self.mark_dirty()
        self.refresh_tree()
        if hasattr(self, 'status_var'):
            self.status_var.set('Entry added to %s list.' % self.current_list_name)

    def update_entry(self):
        entries = self.selected_entries()
        if self.selected_index is None or not (0 <= self.selected_index < len(entries)):
            messagebox.showinfo('No selection', 'Select an entry first, or use Add to create a new one.')
            return
        entries[self.selected_index] = self.form_entry()
        self.mark_dirty()
        self.refresh_tree()
        if hasattr(self, 'status_var'):
            self.status_var.set('Selected entry updated.')

    def delete_selected(self):
        entries = self.selected_entries()
        if self.selected_index is None or not (0 <= self.selected_index < len(entries)):
            return
        del entries[self.selected_index]
        self.mark_dirty()
        self.refresh_tree()
        if hasattr(self, 'status_var'):
            self.status_var.set('Selected entry deleted.')

    def duplicate_selected(self):
        entries = self.selected_entries()
        if self.selected_index is None or not (0 <= self.selected_index < len(entries)):
            return
        entries.insert(self.selected_index + 1, copy.deepcopy(entries[self.selected_index]))
        self.mark_dirty()
        self.refresh_tree()
        if hasattr(self, 'status_var'):
            self.status_var.set('Selected entry duplicated.')

    def move_selected(self, amount):
        entries = self.selected_entries()
        if self.selected_index is None:
            return
        new_index = self.selected_index + amount
        if new_index < 0 or new_index >= len(entries):
            return
        entries[self.selected_index], entries[new_index] = entries[new_index], entries[self.selected_index]
        self.mark_dirty()
        self.refresh_tree()
        self.tree.selection_set(str(new_index))
        self.selected_index = new_index
        if hasattr(self, 'status_var'):
            self.status_var.set('Selected entry moved.')

    def clear_current_list(self):
        if messagebox.askyesno('Clear list', 'Clear all %s entries for this group?' % self.current_list_name):
            self.get_group()[self.current_list_name] = []
            self.mark_dirty()
            self.refresh_tree()
            if hasattr(self, 'status_var'):
                self.status_var.set('Cleared %s list for this group.' % self.current_list_name)

    def copy_group_one_to_all(self):
        phase = self.get_phase()
        source = copy.deepcopy(phase['toon_groups']['1'])
        for group_id in ('2', '3', '4'):
            phase['toon_groups'][group_id] = copy.deepcopy(source)
        self.mark_dirty()
        self.refresh_tree()
        if hasattr(self, 'status_var'):
            self.status_var.set('Group 1 wave copied to groups 2, 3, and 4.')

    def scale_from_previous_group(self):
        current = int(self.group_var.get())
        if current <= 1:
            messagebox.showinfo('Scale group', 'Choose group 2, 3, or 4 first.')
            return
        phase = self.get_phase()
        previous = copy.deepcopy(phase['toon_groups'][str(current - 1)])
        reserve = previous.setdefault('reserve', [])
        # Add one moderate reserve cog so each higher group gets a little more wave pressure.
        reserve.append({'suit': 'random', 'level': min(MAX_COG_LEVEL, 5 + current + int(self.get_phase_id())), 'count': 1, 'join_chance': min(100, 45 + current * 10)})
        if sum(int(e.get('count', 1)) for e in previous.get('active', [])) < 4:
            previous.setdefault('active', []).append({'suit': 'random', 'level': min(MAX_COG_LEVEL, 4 + current + int(self.get_phase_id())), 'count': 1})
        phase['toon_groups'][str(current)] = previous
        self.mark_dirty()
        self.refresh_tree()
        if hasattr(self, 'status_var'):
            self.status_var.set('Current group scaled from the previous group.')

    def reset_current_phase(self):
        if not messagebox.askyesno('Reset phase', 'Reset this phase to the built-in defaults?'):
            return
        defaults = build_default_config()
        boss_key = self.get_boss_key()
        phase_id = self.get_phase_id()
        self.config_data['bosses'][boss_key]['battle_phases'][phase_id] = copy.deepcopy(defaults['bosses'][boss_key]['battle_phases'][phase_id])
        self.mark_dirty()
        self.refresh_everything()
        if hasattr(self, 'status_var'):
            self.status_var.set('Current phase reset to defaults.')

    def reset_all_defaults(self):
        if not messagebox.askyesno('Reset all', 'Reset all boss battle waves to the built-in defaults?'):
            return
        self.config_data = build_default_config()
        self.mark_dirty()
        self.refresh_everything()
        if hasattr(self, 'status_var'):
            self.status_var.set('All boss battle waves reset to defaults.')

    def validate(self):
        problems = []
        if not isinstance(self.config_data, dict):
            return ['Config is not a JSON object.']
        for boss_key, boss in self.config_data.get('bosses', {}).items():
            dept = boss.get('dept')
            if dept not in SUITS_BY_DEPT:
                problems.append('%s has unknown dept %r.' % (boss_key, dept))
            for phase_id, phase in boss.get('battle_phases', {}).items():
                for group_id, group in phase.get('toon_groups', {}).items():
                    active_count = 0
                    for list_name in ('active', 'reserve'):
                        for i, item in enumerate(group.get(list_name, [])):
                            prefix = '%s phase %s group %s %s #%d' % (boss_key, phase_id, group_id, list_name, i + 1)
                            try:
                                level = int(item.get('level', 0))
                                if level < MIN_COG_LEVEL or level > MAX_COG_LEVEL:
                                    problems.append(prefix + ': level must be %d-%d.' % (MIN_COG_LEVEL, MAX_COG_LEVEL))
                            except Exception:
                                problems.append(prefix + ': level is not a number.')
                            try:
                                count = int(item.get('count', 1))
                                if count < 1 or count > MAX_COG_COUNT:
                                    problems.append(prefix + ': count must be 1-%d.' % MAX_COG_COUNT)
                                if list_name == 'active':
                                    active_count += count
                            except Exception:
                                problems.append(prefix + ': count is not a number.')
                            if list_name == 'reserve':
                                try:
                                    join = int(item.get('join_chance', 50))
                                    if join < 0 or join > 100:
                                        problems.append(prefix + ': join_chance must be 0-100.')
                                except Exception:
                                    problems.append(prefix + ': join_chance is not a number.')
                    if active_count > 4:
                        problems.append('%s phase %s group %s has %d active cogs; game will move extras to reserves.' % (boss_key, phase_id, group_id, active_count))
        return problems

    def validate_and_show(self):
        problems = self.validate()
        if not problems:
            if hasattr(self, 'status_var'):
                self.status_var.set('Validation passed. No problems found.')
            messagebox.showinfo('Validation', 'Looks good. No problems found.')
        else:
            if hasattr(self, 'status_var'):
                self.status_var.set('Validation found %d warning%s.' % (len(problems), '' if len(problems) == 1 else 's'))
            messagebox.showwarning('Validation', '\n'.join(problems[:20]) + ('\n...' if len(problems) > 20 else ''))

    def save_config(self, show_message=True):
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        with open(self.config_path, 'w') as handle:
            json.dump(self.config_data, handle, indent=2, sort_keys=True)
            handle.write('\n')
        self.dirty = False
        self.title('Cog Suit Boss Battle Wave Editor')
        if hasattr(self, 'status_var'):
            self.status_var.set('Saved boss_battle_waves.json. Restart the AI/server for changes to take effect cleanly.')
        if show_message:
            messagebox.showinfo('Saved', 'Saved boss battle waves. Restart the AI/server for changes to take effect cleanly.')

    def reload_config(self):
        if self.dirty and not messagebox.askyesno('Reload', 'Discard unsaved changes and reload from disk?'):
            return
        self.load_config(create_if_missing=True)
        self.refresh_everything()
        if hasattr(self, 'status_var'):
            self.status_var.set('Reloaded boss battle waves from disk.')

    def import_json(self):
        path = filedialog.askopenfilename(title='Import boss battle wave JSON', filetypes=[('JSON files', '*.json'), ('All files', '*.*')])
        if not path:
            return
        with open(path, 'r') as handle:
            self.config_data = json.load(handle)
        self.ensure_config_shape()
        self.mark_dirty()
        self.refresh_everything()
        if hasattr(self, 'status_var'):
            self.status_var.set('Imported JSON. Review and save to apply it to the main config file.')

    def export_json(self):
        path = filedialog.asksaveasfilename(title='Export boss battle wave JSON', defaultextension='.json', filetypes=[('JSON files', '*.json'), ('All files', '*.*')])
        if not path:
            return
        with open(path, 'w') as handle:
            json.dump(self.config_data, handle, indent=2, sort_keys=True)
            handle.write('\n')
        if hasattr(self, 'status_var'):
            self.status_var.set('Exported a copy of the current boss battle wave JSON.')

    def on_close(self):
        self.destroy()

    def destroy(self):
        if self._standalone and self.dirty:
            answer = messagebox.askyesnocancel('Unsaved changes', 'Save changes before closing?')
            if answer is None:
                return
            if answer:
                self.save_config(show_message=False)
        tk.Frame.destroy(self)


def main():
    return run_standalone(BossWaveEditor)


if __name__ == '__main__':
    sys.exit(main())
