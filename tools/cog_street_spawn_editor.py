#!/usr/bin/env python3
"""
Cog Street Spawn Editor for Open Toontown style sources.

Edits the server-side live JSON spawn config in:
    toontown/suit/cog_street_spawn_config.json

The AI server now reads and live-reloads this JSON for new street/building boss spawns.
"""

import ast
import datetime
import json
import os
import re
import shutil
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from editor_suite_common import EmbeddableEditorMixin, apply_cog_theme, run_standalone
except ImportError:  # allow running from another working directory
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from editor_suite_common import EmbeddableEditorMixin, apply_cog_theme, run_standalone

APP_TITLE = "Cog Street Spawn Editor"

AI_REL_PATH = os.path.join("toontown", "suit", "DistributedSuitPlannerAI.py")
BASE_REL_PATH = os.path.join("toontown", "suit", "SuitPlannerBase.py")
CONFIG_REL_PATH = os.path.join("toontown", "suit", "cog_street_spawn_config.json")
CONFIG_MODULE_REL_PATH = os.path.join("toontown", "suit", "CogStreetSpawnConfig.py")

IDX_ZONE = 0
IDX_MIN_SUITS = 1
IDX_MAX_SUITS = 2
IDX_MIN_BUILDINGS = 3
IDX_MAX_BUILDINGS = 4
IDX_BUILDING_WEIGHT = 5
IDX_MAX_SUITS_BATTLE = 6
IDX_JOIN_CHANCES = 7
IDX_DEPT_WEIGHTS = 8
IDX_LEVELS = 9
IDX_HEIGHTS = 10
IDX_SUPPORT_BOT_CHANCE = 11

NORMAL_TOKEN = "normal"
MAX_COG_LEVEL = 15
MAX_COG_TYPE = 8
V2_DEFAULT_CHANCE = 12.5
V2_DEFAULT_MAX = 2
V2_DEFAULT_REVIVES = 1
V2_DEFAULT_INVASION_CHANCE = V2_DEFAULT_CHANCE
V2_DEFAULT_BUILDING_BOSS_CHANCE = V2_DEFAULT_CHANCE
V2_DEFAULT_BUILDING_BOSS_REVIVES = V2_DEFAULT_REVIVES
FIELD_OFFICE_DEFAULT_MIN = 2
FIELD_OFFICE_DEFAULT_MAX = 3
SUPPORT_BOT_MAX_CHANCE = 15.0
MIX_NORMAL_IID = "__normal_street_roll__"
MATERIALIZED_MIX_TOTAL = 10000
SUPPORT_BOT_DEPT_CODE = "support"
SUPPORT_BOT_DEFAULT_CHANCES = {
    1100: 5.0, 1200: 7.0, 1300: 9.0,
    2100: 4.0, 2200: 6.0, 2300: 8.0,
    3100: 8.0, 3200: 10.0, 3300: 12.0,
    4100: 7.0, 4200: 9.0, 4300: 11.0,
    5100: 9.0, 5200: 11.0, 5300: 13.0,
    9100: 12.0, 9200: 14.0,
}
FIELD_OFFICE_NEIGHBORHOOD_ZONES = frozenset((
    1100, 1200, 1300,
    2100, 2200, 2300,
    3100, 3200, 3300,
    4100, 4200, 4300,
    5100, 5200, 5300,
    9100, 9200,
))

DEPTS = [
    ("c", "Bossbot"),
    ("l", "Lawbot"),
    ("m", "Cashbot"),
    ("s", "Sellbot"),
]
DEPT_NAME_BY_CODE = dict(DEPTS)
DEPT_CODE_BY_NAME = {name: code for code, name in DEPTS}

ZONE_NAMES = {
    1100: "Barnacle Boulevard",
    1200: "Seaweed Street",
    1300: "Lighthouse Lane",
    2100: "Silly Street",
    2200: "Loopy Lane",
    2300: "Punchline Place",
    3100: "Walrus Way",
    3200: "Sleet Street",
    3300: "Polar Place",
    4100: "Alto Avenue",
    4200: "Baritone Boulevard",
    4300: "Tenor Terrace",
    5100: "Elm Street",
    5200: "Maple Street",
    5300: "Oak Street",
    9100: "Lullaby Lane",
    9200: "Pajama Place",
    10000: "Bossbot HQ",
    11000: "Sellbot HQ Courtyard",
    11200: "Sellbot Factory Exterior",
    12000: "Cashbot HQ",
    13000: "Lawbot HQ",
}

COGS = [
    ("c", "f", "Flunky", 1),
    ("c", "p", "Pencil Pusher", 2),
    ("c", "ym", "Yesman", 3),
    ("c", "mm", "Micromanager", 4),
    ("c", "ds", "Downsizer", 5),
    ("c", "hh", "Head Hunter", 6),
    ("c", "cr", "Corporate Raider", 7),
    ("c", "tbc", "The Big Cheese", 8),
    ("l", "bf", "Bottom Feeder", 1),
    ("l", "b", "Bloodsucker", 2),
    ("l", "dt", "Double Talker", 3),
    ("l", "ac", "Ambulance Chaser", 4),
    ("l", "bs", "Back Stabber", 5),
    ("l", "sd", "Spin Doctor", 6),
    ("l", "le", "Legal Eagle", 7),
    ("l", "bw", "Big Wig", 8),
    ("m", "sc", "Short Change", 1),
    ("m", "pp", "Penny Pincher", 2),
    ("m", "tw", "Tightwad", 3),
    ("m", "bc", "Bean Counter", 4),
    ("m", "nc", "Number Cruncher", 5),
    ("m", "mb", "Money Bags", 6),
    ("m", "ls", "Loan Shark", 7),
    ("m", "rb", "Robber Baron", 8),
    ("s", "cc", "Cold Caller", 1),
    ("s", "tm", "Telemarketer", 2),
    ("s", "nd", "Name Dropper", 3),
    ("s", "gh", "Glad Hander", 4),
    ("s", "ms", "Mover & Shaker", 5),
    ("s", "tf", "Two-Face", 6),
    ("s", "m", "The Mingler", 7),
    ("s", "mh", "Mr. Hollywood", 8),
]

SUPPORT_BOTS = [
    ("hlp", "Helping Hand", 1),
    ("gg", "Go-Getter", 2),
    ("bkp", "Back-Up Plan", 3),
    ("tp", "Team Player", 4),
    ("sn", "Safety Net", 5),
    ("dc", "Damage Controller", 6),
    ("ea", "Executive Assistant", 7),
    ("cso", "Chief Support Officer", 8),
]

COGS_BY_CODE = {code: (dept, code, name, cog_type) for dept, code, name, cog_type in COGS}
COG_NAME_BY_CODE = {code: name for _dept, code, name, _type in COGS}
COG_TYPE_BY_CODE = {code: cog_type for _dept, code, _name, cog_type in COGS}
COG_DEPT_BY_CODE = {code: dept for dept, code, _name, _type in COGS}
SUPPORT_BOTS_BY_CODE = {code: (code, name, tier) for code, name, tier in SUPPORT_BOTS}
SUPPORT_BOT_NAME_BY_CODE = {code: name for code, name, _tier in SUPPORT_BOTS}
SUPPORT_BOT_TYPE_BY_CODE = {code: tier for code, _name, tier in SUPPORT_BOTS}
ALL_NORMAL_SPAWN_CODES = frozenset(list(COGS_BY_CODE) + list(SUPPORT_BOTS_BY_CODE))
MIX_DEPTS = DEPTS + [(SUPPORT_BOT_DEPT_CODE, "Support Bot")]
MIX_DEPT_CODE_BY_NAME = dict(MIX_DEPTS)

JOIN_LABELS = [
    "Very cog-heavy",
    "Cog-heavy",
    "Even / slight cog lead",
    "Toons +1",
    "Toons +2",
    "Toons +3",
]

HELP_TEXT = """What this edits

This tool edits the server-side cog street spawn controls in cog_street_spawn_config.json.

1. Normal street rules
    The normal street spawn table. This controls walking cog population, building takeover pressure, department weights, allowed cog levels, and max cogs in one battle.

2. SpecificCogHoodInfo
    The full individual normal spawn list for each street. Every regular Cog and Support Bot with a nonzero roll is shown and can be weighted separately.

3. V2CogHoodInfo
    Optional V2.0 rules per street. Each street can have its own V2.0 spawn chance, max active V2.0 street cogs, and revive count.

4. V2SpecificCogHoodInfo
    The full individual V2.0 Cog list for each street. Every regular Cog with a nonzero V2.0 roll is shown and can be weighted separately.

Normal street values

Street Cog Population Min / Max
    The planner tries to keep this many walking cogs active on the street.

Normal Cog Building Population Min / Max
    The target range for ordinary cog buildings only. Field Offices are counted separately below.

Field Office Population Min / Max
    The target range for Cog Field Offices only. These values are stored in each street's separate fieldOffices JSON section and are enforced by the AI server.

    Older configs did not contain these values. They are migrated to 2-3 on normal neighborhood streets, matching the practical result of the original global Cogdo allocator. HQ areas remain 0-0.

Combined building pressure
    Normal Cog Buildings and Field Offices remain separate targets, but both consume real Toon building doors on the street. Keep their combined maximum within the number of usable buildings on that street.

Building Takeover Weight
    Relative chance this area is picked when the global building takeover system chooses where to create a cog building. 0 means normal takeovers should not pick it.

Max Cogs In One Battle
    The max number of cogs allowed in one street battle for this area.

Support Bot Spawn Chance
    Percent chance that an eligible ordinary walking street spawn is replaced
    by one of the Support Bots. The server caps this at 15 percent. The Support
    Bot tier follows the street's allowed battle level, so higher-level streets
    naturally choose stronger Support Bots. A Support Bot selected for a normal
    building takeover creates a mixed-department interior, and that building's
    exterior street spawns remain Support Bots.

Department Weights
    Bossbot / Lawbot / Cashbot / Sellbot chances. These should add to 100.

Allowed Battle Levels
    The displayed cog levels the normal street table can choose from. The cog name/type is then chosen based on those levels.

Exact normal cog mix

Individual cog weights
    Every active Cog and Support Bot is shown directly. Weights are relative: a row with weight 200 appears twice as often as a row with weight 100.

    Older Normal Street Table Roll data is automatically expanded into the full effective per-Cog list when the editor loads it.

V2.0 street rules

V2.0 Spawn Chance
    Percent chance that a newly spawned walking street cog becomes V2.0. This is per street.

Max Active V2.0 On This Street
    Caps how many walking V2.0 cogs this street planner can have active at once.

V2.0 Revives
    How many revives the street V2.0 cogs get. 1 means normal V2.0 behavior.

V2.0 exact cog mix
    This only applies after the V2.0 chance succeeds. Example for Loopy Lane:
        Chance 1.0
        Max active 1
        V2 normal roll weight 0
        V2 exact Big Cheese weight 100
    Result: about 1% of new walking street spawns can be a V2.0 Big Cheese, capped at one active V2.0 cog on that Loopy Lane planner.

    Older V2 Normal Street Roll data is automatically expanded into the full per-Cog V2.0 list. Support Bots do not become V2.0.

Important

Invasions keep the invading cog name, but can now roll V2.0 using the per-street invasion chance. Building top-floor bosses can now roll V2.0 using the per-street building boss chance. Exact/special V2.0 mixes are for normal walking fly-in street cogs after the V2.0 roll succeeds.
"""


def parse_int(value, fallback=0):
    try:
        return int(float(str(value).strip()))
    except Exception:
        return fallback


def parse_float(value, fallback=0.0):
    try:
        return float(str(value).strip())
    except Exception:
        return fallback


def clamp(value, low, high):
    return max(low, min(high, value))


def pretty_zone(zone):
    zone = int(zone)
    return "%s (%s)" % (ZONE_NAMES.get(zone, "Unknown Area"), zone)


def display_cog(code):
    if code == NORMAL_TOKEN:
        return "Normal Street Table Roll"
    if code in SUPPORT_BOTS_BY_CODE:
        return "Support Bot %s" % SUPPORT_BOT_NAME_BY_CODE[code]
    if code not in COGS_BY_CODE:
        return str(code)
    dept = COG_DEPT_BY_CODE[code]
    return "%s %s" % (DEPT_NAME_BY_CODE[dept], COG_NAME_BY_CODE[code])


def find_assignment_block(text, name, open_char=None, close_char=None):
    match = re.search(r"\b%s\s*=" % re.escape(name), text)
    if not match:
        raise ValueError("Could not find %s = in file." % name)

    if open_char is None:
        candidates = [text.find("[", match.end()), text.find("{", match.end())]
        candidates = [value for value in candidates if value != -1]
        if not candidates:
            raise ValueError("Could not find opening literal for %s." % name)
        start = min(candidates)
        open_char = text[start]
        close_char = "]" if open_char == "[" else "}"
    else:
        start = text.find(open_char, match.end())
        if start == -1:
            raise ValueError("Could not find opening %s for %s." % (open_char, name))

    depth = 0
    in_string = False
    string_char = ""
    escaped = False
    for index in range(start, len(text)):
        ch = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == string_char:
                in_string = False
        else:
            if ch in ("'", '"'):
                in_string = True
                string_char = ch
            elif ch == open_char:
                depth += 1
            elif ch == close_char:
                depth -= 1
                if depth == 0:
                    return start, index + 1
    raise ValueError("Could not find closing %s for %s." % (close_char, name))


def load_literal_from_file(path, name, default=None):
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    try:
        start, end = find_assignment_block(text, name)
    except ValueError:
        if default is not None:
            return default
        raise
    return ast.literal_eval(text[start:end])


def normalize_spawn_table(data):
    fixed = []
    for row in data:
        row = list(row)
        if len(row) not in (11, 12):
            raise ValueError("SuitHoodInfo row for zone %s has %s columns; expected 11 or 12." % (row[0] if row else "?", len(row)))
        row[IDX_JOIN_CHANCES] = tuple(row[IDX_JOIN_CHANCES])
        row[IDX_DEPT_WEIGHTS] = tuple(row[IDX_DEPT_WEIGHTS])
        row[IDX_LEVELS] = tuple(row[IDX_LEVELS])
        row[IDX_HEIGHTS] = []
        if len(row) > IDX_SUPPORT_BOT_CHANCE:
            row[IDX_SUPPORT_BOT_CHANCE] = clamp(
                parse_float(row[IDX_SUPPORT_BOT_CHANCE], 0.0),
                0.0,
                SUPPORT_BOT_MAX_CHANCE,
            )
        fixed.append(row)
    return fixed


def get_row_support_bot_chance(row, fallback=0.0):
    if len(row) <= IDX_SUPPORT_BOT_CHANCE:
        return clamp(parse_float(fallback, 0.0), 0.0, SUPPORT_BOT_MAX_CHANCE)
    return clamp(
        parse_float(row[IDX_SUPPORT_BOT_CHANCE], fallback),
        0.0,
        SUPPORT_BOT_MAX_CHANCE,
    )


def set_row_support_bot_chance(row, value):
    row = list(row)
    while len(row) <= IDX_SUPPORT_BOT_CHANCE:
        row.append(0.0)
    row[IDX_SUPPORT_BOT_CHANCE] = clamp(
        parse_float(value, 0.0), 0.0, SUPPORT_BOT_MAX_CHANCE)
    return row


def apply_support_bot_table(spawn, support_bot_table):
    raw = dict(support_bot_table or {})
    result = []
    for source_row in spawn:
        row = list(source_row)
        zone = int(row[IDX_ZONE])
        chance = raw.get(zone, raw.get(str(zone), get_row_support_bot_chance(row)))
        result.append(set_row_support_bot_chance(row, chance))
    return result


def default_field_office_range(zone):
    """Return the legacy Cogdo system's practical per-street starting range.

    The old server did not store Field Office targets by street.  It globally
    allocated roughly 13.5 percent of usable building doors as Cogdos, which is
    normally two to three Field Offices on each neighborhood street.  HQ areas
    never participate in that allocation.
    """
    if int(zone) in FIELD_OFFICE_NEIGHBORHOOD_ZONES:
        return [FIELD_OFFICE_DEFAULT_MIN, FIELD_OFFICE_DEFAULT_MAX]
    return [0, 0]


def normalize_field_office_table(data, zones):
    """Normalize independent per-street Field Office min/max targets.

    Version 1 configs had no fieldOffices section.  Missing values migrate to
    the effective range produced by the legacy global Cogdo allocator instead
    of incorrectly appearing as 0-0 in the editor.
    """
    result = {}
    raw = dict(data or {})
    for zone in zones:
        default_minimum, default_maximum = default_field_office_range(zone)
        value = raw.get(zone, raw.get(str(zone), None))
        minimum = default_minimum
        maximum = default_maximum
        if isinstance(value, dict):
            minimum = value.get("minBuildings", value.get("min", value.get("minimum", minimum)))
            maximum = value.get("maxBuildings", value.get("max", value.get("maximum", maximum)))
        elif isinstance(value, (list, tuple)):
            if len(value) > 0:
                minimum = value[0]
            if len(value) > 1:
                maximum = value[1]
            else:
                maximum = minimum
        minimum = max(0, parse_int(minimum, default_minimum))
        maximum = max(minimum, parse_int(maximum, default_maximum))
        result[int(zone)] = [minimum, maximum]
    return result


def normalize_mix_table(data):
    result = {}
    if not data:
        return result
    for zone, entries in dict(data).items():
        zone = int(zone)
        cleaned = []
        for entry in entries:
            if isinstance(entry, (list, tuple)):
                if len(entry) < 2:
                    continue
                code = str(entry[0])
                weight = parse_int(entry[1], 0)
            else:
                code = str(entry)
                weight = 1
            if weight > 0 and (code == NORMAL_TOKEN or code in ALL_NORMAL_SPAWN_CODES):
                cleaned.append((code, weight))
        if cleaned:
            result[zone] = cleaned
    return result


def normalize_v2_table(data, zones):
    result = {}
    raw = dict(data or {})
    for zone in zones:
        default = (V2_DEFAULT_CHANCE, V2_DEFAULT_MAX, V2_DEFAULT_REVIVES, V2_DEFAULT_INVASION_CHANCE, V2_DEFAULT_BUILDING_BOSS_CHANCE, V2_DEFAULT_BUILDING_BOSS_REVIVES)
        value = raw.get(zone, raw.get(str(zone), default))
        chance, max_count, revives, invasion_chance, building_boss_chance, building_boss_revives = default
        if isinstance(value, dict):
            chance = value.get("chance", chance)
            max_count = value.get("max", value.get("maxCount", value.get("maxActive", max_count)))
            revives = value.get("revives", revives)
            invasion_chance = value.get("invasionChance", chance)
            building_boss_chance = value.get("buildingBossChance", chance)
            building_boss_revives = value.get("buildingBossRevives", revives)
        elif isinstance(value, (list, tuple)):
            if len(value) > 0:
                chance = value[0]
            if len(value) > 1:
                max_count = value[1]
            if len(value) > 2:
                revives = value[2]
            if len(value) > 3:
                invasion_chance = value[3]
            else:
                invasion_chance = chance
            if len(value) > 4:
                building_boss_chance = value[4]
            else:
                building_boss_chance = chance
            if len(value) > 5:
                building_boss_revives = value[5]
            else:
                building_boss_revives = revives
        result[int(zone)] = [
            clamp(parse_float(chance, V2_DEFAULT_CHANCE), 0.0, 100.0),
            max(0, parse_int(max_count, V2_DEFAULT_MAX)),
            max(0, parse_int(revives, V2_DEFAULT_REVIVES)),
            clamp(parse_float(invasion_chance, parse_float(chance, V2_DEFAULT_CHANCE)), 0.0, 100.0),
            clamp(parse_float(building_boss_chance, parse_float(chance, V2_DEFAULT_CHANCE)), 0.0, 100.0),
            max(0, parse_int(building_boss_revives, parse_int(revives, V2_DEFAULT_REVIVES))),
        ]
    return result


def mix_to_json(entries):
    return [{"cog": str(code), "weight": int(weight)} for code, weight in entries if int(weight) > 0]


def mix_from_json(entries):
    cleaned = []
    for entry in entries or []:
        if isinstance(entry, dict):
            code = str(entry.get("cog", entry.get("code", NORMAL_TOKEN)))
            weight = parse_int(entry.get("weight"), 0)
        elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
            code = str(entry[0])
            weight = parse_int(entry[1], 0)
        else:
            continue
        if weight > 0 and (code == NORMAL_TOKEN or code in ALL_NORMAL_SPAWN_CODES):
            cleaned.append((code, weight))
    return cleaned


def dept_weights_from_json(value, fallback):
    if isinstance(value, dict):
        return tuple(parse_int(value.get(key), fallback[i]) for i, key in enumerate(("bossbot", "lawbot", "cashbot", "sellbot")))
    if isinstance(value, (list, tuple)):
        return tuple(parse_int(value[i], fallback[i]) if i < len(value) else fallback[i] for i in range(4))
    return tuple(fallback)


def load_all_tables_from_json(config_path):
    with open(config_path, "r", encoding="utf-8") as handle:
        config_data = json.load(handle)
    streets = config_data.get("streets", {})
    if not isinstance(streets, dict):
        raise ValueError("Config JSON needs a top-level streets object.")
    spawn = []
    field_offices = {}
    exact = {}
    v2 = {}
    v2_exact = {}
    for zone_key in sorted(streets.keys(), key=lambda value: int(value)):
        zone = int(zone_key)
        entry = streets.get(zone_key, {}) or {}
        normal = entry.get("normal", {}) or {}
        field_office_rules = entry.get("fieldOffices", entry.get("cogdos", {})) or {}
        v2_rules = entry.get("v2", {}) or {}
        dept_weights = dept_weights_from_json(normal.get("deptWeights"), (25, 25, 25, 25))
        row = [
            zone,
            parse_int(normal.get("minSuits"), 1),
            parse_int(normal.get("maxSuits"), 5),
            parse_int(normal.get("minBuildings"), 0),
            parse_int(normal.get("maxBuildings"), 99),
            parse_int(normal.get("buildingWeight"), 100),
            parse_int(normal.get("maxSuitsPerBattle"), 4),
            tuple(parse_int(x, 0) for x in normal.get("joinChances", (1, 5, 10, 40, 60, 80))),
            dept_weights,
            tuple(parse_int(x, 1) for x in normal.get("levels", (1, 2, 3))),
            [],
            clamp(
                parse_float(
                    normal.get("supportBotChance"),
                    SUPPORT_BOT_DEFAULT_CHANCES.get(zone, 0.0),
                ),
                0.0,
                SUPPORT_BOT_MAX_CHANCE,
            ),
        ]
        spawn.append(row)
        field_offices[zone] = field_office_rules
        exact_entries = mix_from_json(normal.get("exactCogMix", []))
        exact[zone] = materialize_normal_spawn_mix(row, exact_entries)
        # The individual list now includes Support Bots directly, so disable
        # the older one-number replacement pass to avoid double-spawning them.
        row = set_row_support_bot_chance(row, 0.0)
        spawn[-1] = row
        chance = clamp(parse_float(v2_rules.get("chance"), V2_DEFAULT_CHANCE), 0.0, 100.0)
        revives = max(0, parse_int(v2_rules.get("revives"), V2_DEFAULT_REVIVES))
        v2[zone] = [
            chance,
            max(0, parse_int(v2_rules.get("maxActive", v2_rules.get("maxCount")), V2_DEFAULT_MAX)),
            revives,
            clamp(parse_float(v2_rules.get("invasionChance"), chance), 0.0, 100.0),
            clamp(parse_float(v2_rules.get("buildingBossChance"), chance), 0.0, 100.0),
            max(0, parse_int(v2_rules.get("buildingBossRevives"), revives)),
        ]
        v2_exact_entries = [entry for entry in mix_from_json(v2_rules.get("exactCogMix", [])) if entry[0] == NORMAL_TOKEN or entry[0] in COGS_BY_CODE]
        v2_exact[zone] = materialize_v2_spawn_mix(row, v2_exact_entries)
    zones = [row[IDX_ZONE] for row in spawn]
    return (
        normalize_spawn_table(spawn),
        normalize_field_office_table(field_offices, zones),
        normalize_mix_table(exact),
        normalize_v2_table(v2, zones),
        normalize_mix_table(v2_exact),
    )


def make_json_config(spawn, field_offices, exact, v2, v2_exact):
    streets = {}
    normalized_field_offices = normalize_field_office_table(field_offices, [row[IDX_ZONE] for row in spawn])
    for row in spawn:
        zone = int(row[IDX_ZONE])
        field_office_min, field_office_max = normalized_field_offices.get(zone, default_field_office_range(zone))
        chance, max_count, revives, invasion_chance, building_boss_chance, building_boss_revives = v2.get(zone, [V2_DEFAULT_CHANCE, V2_DEFAULT_MAX, V2_DEFAULT_REVIVES, V2_DEFAULT_INVASION_CHANCE, V2_DEFAULT_BUILDING_BOSS_CHANCE, V2_DEFAULT_BUILDING_BOSS_REVIVES])
        normal_section = {
            "minSuits": int(row[IDX_MIN_SUITS]),
            "maxSuits": int(row[IDX_MAX_SUITS]),
            "minBuildings": int(row[IDX_MIN_BUILDINGS]),
            "maxBuildings": int(row[IDX_MAX_BUILDINGS]),
            "buildingWeight": int(row[IDX_BUILDING_WEIGHT]),
            "maxSuitsPerBattle": int(row[IDX_MAX_SUITS_BATTLE]),
            "joinChances": [int(x) for x in row[IDX_JOIN_CHANCES]],
            "deptWeights": {
                "bossbot": int(row[IDX_DEPT_WEIGHTS][0]),
                "lawbot": int(row[IDX_DEPT_WEIGHTS][1]),
                "cashbot": int(row[IDX_DEPT_WEIGHTS][2]),
                "sellbot": int(row[IDX_DEPT_WEIGHTS][3]),
            },
            "levels": [int(x) for x in row[IDX_LEVELS]],
            "exactCogMix": mix_to_json(exact.get(zone, [])),
        }
        # Old callers may still pass an 11-column SuitHoodInfo row. In that
        # case, leave supportBotChance untouched during the merge instead of
        # accidentally overwriting a configured street value with zero.
        if len(row) > IDX_SUPPORT_BOT_CHANCE:
            normal_section["supportBotChance"] = float(
                get_row_support_bot_chance(row)
            )

        streets[str(zone)] = {
            "name": ZONE_NAMES.get(zone, ""),
            "normal": normal_section,
            "fieldOffices": {
                "minBuildings": int(field_office_min),
                "maxBuildings": int(field_office_max),
            },
            "v2": {
                "chance": float(chance),
                "maxActive": int(max_count),
                "revives": int(revives),
                "invasionChance": float(invasion_chance),
                "buildingBossChance": float(building_boss_chance),
                "buildingBossRevives": int(building_boss_revives),
                "exactCogMix": mix_to_json(v2_exact.get(zone, [])),
            },
        }
    return {
        "_comment": "Server-side live-editable cog street spawn config. Normal Cog Buildings, Field Offices, Support Bots, exact mixes, and V2.0 rules are configured per street.",
        "version": 2,
        "streets": streets,
    }


def merge_json_config(current_config, generated_config):
    """Update editor-owned values while preserving unknown/custom JSON fields."""
    result = dict(current_config or {})
    result["_comment"] = generated_config.get("_comment", "")
    result["version"] = generated_config.get("version", 2)
    current_streets = result.get("streets", {})
    if not isinstance(current_streets, dict):
        current_streets = {}
    generated_streets = generated_config.get("streets", {}) or {}
    merged_streets = {}
    for zone in sorted(set(current_streets) | set(generated_streets), key=lambda value: int(value)):
        old_entry = current_streets.get(zone, {})
        new_entry = generated_streets.get(zone)
        if new_entry is None:
            merged_streets[zone] = old_entry
            continue
        merged_entry = dict(old_entry) if isinstance(old_entry, dict) else {}
        merged_entry["name"] = new_entry.get("name", merged_entry.get("name", ""))
        for section in ("normal", "fieldOffices", "v2"):
            old_section = merged_entry.get(section, {})
            merged_section = dict(old_section) if isinstance(old_section, dict) else {}
            merged_section.update(new_entry.get(section, {}) or {})
            merged_entry[section] = merged_section
        merged_streets[zone] = merged_entry
    result["streets"] = merged_streets
    return result


def save_json_config(config_path, spawn, field_offices, exact, v2, v2_exact, make_backup=True):
    current_config = {}
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as handle:
                current_config = json.load(handle)
        except Exception:
            current_config = {}
    if make_backup and os.path.exists(config_path):
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(config_path, config_path + ".bak_" + stamp)
    config_data = merge_json_config(current_config, make_json_config(spawn, field_offices, exact, v2, v2_exact))
    os.makedirs(os.path.dirname(config_path), exist_ok=True)
    with open(config_path, "w", encoding="utf-8", newline="") as handle:
        json.dump(config_data, handle, indent=2, sort_keys=True)
        handle.write("\n")


def load_all_tables(ai_path):
    config_path = os.path.join(os.path.dirname(ai_path), "cog_street_spawn_config.json")
    if os.path.exists(config_path):
        return load_all_tables_from_json(config_path)

    try:
        spawn = normalize_spawn_table(load_literal_from_file(ai_path, "SuitHoodInfo"))
        zones = [int(row[IDX_ZONE]) for row in spawn]
        field_offices = normalize_field_office_table({}, zones)
        exact = normalize_mix_table(load_literal_from_file(ai_path, "SpecificCogHoodInfo", default={}))
        v2 = normalize_v2_table(load_literal_from_file(ai_path, "V2CogHoodInfo", default={}), zones)
        v2_exact = normalize_mix_table(load_literal_from_file(ai_path, "V2SpecificCogHoodInfo", default={}))
        spawn = apply_support_bot_table(spawn, SUPPORT_BOT_DEFAULT_CHANCES)
        materialized_exact = {}
        materialized_v2 = {}
        for index, row in enumerate(spawn):
            zone = int(row[IDX_ZONE])
            materialized_exact[zone] = materialize_normal_spawn_mix(row, exact.get(zone, []))
            materialized_v2[zone] = materialize_v2_spawn_mix(row, v2_exact.get(zone, []))
            spawn[index] = set_row_support_bot_chance(row, 0.0)
        return spawn, field_offices, materialized_exact, v2, materialized_v2
    except Exception:
        config_module_path = os.path.join(os.path.dirname(ai_path), "CogStreetSpawnConfig.py")
        spawn = normalize_spawn_table(load_literal_from_file(config_module_path, "DEFAULT_SUIT_HOOD_INFO"))
        zones = [int(row[IDX_ZONE]) for row in spawn]
        field_office_defaults = load_literal_from_file(config_module_path, "DEFAULT_FIELD_OFFICE_HOOD_INFO", default={})
        field_offices = normalize_field_office_table(field_office_defaults, zones)
        exact = normalize_mix_table(load_literal_from_file(config_module_path, "DEFAULT_SPECIFIC_COG_HOOD_INFO", default={}))
        v2 = normalize_v2_table(load_literal_from_file(config_module_path, "DEFAULT_V2_COG_HOOD_INFO", default={}), zones)
        v2_exact = normalize_mix_table(load_literal_from_file(config_module_path, "DEFAULT_V2_SPECIFIC_COG_HOOD_INFO", default={}))
        support_bot_defaults = load_literal_from_file(config_module_path, "DEFAULT_SUPPORT_BOT_HOOD_INFO", default={})
        spawn = apply_support_bot_table(spawn, support_bot_defaults)
        materialized_exact = {}
        materialized_v2 = {}
        for index, row in enumerate(spawn):
            zone = int(row[IDX_ZONE])
            materialized_exact[zone] = materialize_normal_spawn_mix(row, exact.get(zone, []))
            materialized_v2[zone] = materialize_v2_spawn_mix(row, v2_exact.get(zone, []))
            spawn[index] = set_row_support_bot_chance(row, 0.0)
        return spawn, field_offices, materialized_exact, v2, materialized_v2


def server_supports_field_office_config(root):
    """Best-effort check that the installed AI source consumes fieldOffices JSON."""
    for rel_path in (CONFIG_MODULE_REL_PATH, AI_REL_PATH):
        path = os.path.join(root, rel_path)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
        except OSError:
            continue
        if "fieldOffices" in text or "DEFAULT_FIELD_OFFICE_HOOD_INFO" in text:
            return True
    return False


def fmt_float(value):
    text = ("%.3f" % float(value)).rstrip("0").rstrip(".")
    return text if text else "0"


def format_spawn_table(data, indent="    "):
    lines = ["["]
    for row in data:
        # Legacy SuitHoodInfo remains an 11-column table. Support Bot chance
        # lives only in the JSON config and must not be appended to this table.
        clean = list(row[:IDX_SUPPORT_BOT_CHANCE])
        clean[IDX_JOIN_CHANCES] = tuple(clean[IDX_JOIN_CHANCES])
        clean[IDX_DEPT_WEIGHTS] = tuple(clean[IDX_DEPT_WEIGHTS])
        clean[IDX_LEVELS] = tuple(clean[IDX_LEVELS])
        clean[IDX_HEIGHTS] = []
        lines.append(indent + "    " + repr(clean) + ",")
    lines.append(indent + "]")
    return "\n".join(lines)


def format_mix_table(data, indent="    "):
    lines = ["{"]
    for zone in sorted(data.keys()):
        entries = []
        for code, weight in data.get(zone, []):
            if weight > 0 and (code == NORMAL_TOKEN or code in ALL_NORMAL_SPAWN_CODES):
                entries.append((code, int(weight)))
        if entries and not (len(entries) == 1 and entries[0][0] == NORMAL_TOKEN):
            lines.append(indent + "    " + "%r: %r," % (int(zone), tuple(entries)))
    lines.append(indent + "}")
    return "\n".join(lines)


def format_v2_table(data, indent="    "):
    lines = ["{"]
    for zone in sorted(data.keys()):
        values = list(data[zone])
        while len(values) < 6:
            values.append(values[0] if len(values) in (3, 4) else values[2] if len(values) == 5 else 0)
        chance, max_count, revives, invasion_chance, building_boss_chance, building_boss_revives = values[:6]
        lines.append(indent + "    " + "%r: {'chance': %s, 'max': %d, 'revives': %d, 'invasionChance': %s, 'buildingBossChance': %s, 'buildingBossRevives': %d}," % (int(zone), fmt_float(chance), int(max_count), int(revives), fmt_float(invasion_chance), fmt_float(building_boss_chance), int(building_boss_revives)))
    lines.append(indent + "}")
    return "\n".join(lines)


def format_assignment_literal(name, literal, indent):
    if name == "SuitHoodInfo":
        return format_spawn_table(literal, indent)
    if name == "V2CogHoodInfo":
        return format_v2_table(literal, indent)
    return format_mix_table(literal, indent)


def replace_assignment_in_file(path, name, literal, make_backup=True, insert_after_name=None):
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()

    if re.search(r"\b%s\s*=" % re.escape(name), text):
        start, end = find_assignment_block(text, name)
        line_start = text.rfind("\n", 0, start) + 1
        prefix = text[line_start:start]
        indent = prefix[:len(prefix) - len(prefix.lstrip())]
        new_literal = format_assignment_literal(name, literal, indent)
        new_text = text[:start] + new_literal + text[end:]
    else:
        if not insert_after_name:
            raise ValueError("Could not find %s and no insert point was provided." % name)
        start, end = find_assignment_block(text, insert_after_name)
        line_start = text.rfind("\n", 0, start) + 1
        prefix = text[line_start:start]
        indent = prefix[:len(prefix) - len(prefix.lstrip())]
        new_literal = format_assignment_literal(name, literal, indent)
        new_text = text[:end] + "\n" + indent + name + " = " + new_literal + text[end:]

    if make_backup:
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(path, path + ".bak_" + stamp)

    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(new_text)


def detect_project_root():
    here = os.path.abspath(os.path.dirname(__file__))
    candidates = [os.getcwd(), os.path.abspath(os.path.join(here, os.pardir)), here]
    for candidate in candidates:
        if os.path.exists(os.path.join(candidate, AI_REL_PATH)):
            return candidate
    return os.getcwd()


def max_level_for_cog_type(cog_type):
    if int(cog_type) >= MAX_COG_TYPE:
        return MAX_COG_LEVEL
    return int(cog_type) + 4


def cog_types_for_level(level):
    level = int(level)
    types = [cog_type for cog_type in range(1, MAX_COG_TYPE + 1) if cog_type <= level <= max_level_for_cog_type(cog_type)]
    if not types and level > MAX_COG_TYPE:
        return [MAX_COG_TYPE]
    return types


def possible_normal_cog_names(levels, weights):
    names = []
    seen = set()
    for dept_index, weight in enumerate(weights):
        if int(weight) <= 0:
            continue
        dept_code = DEPTS[dept_index][0]
        for level in sorted(set(int(x) for x in levels)):
            for cog_type in cog_types_for_level(level):
                for c_dept, c_code, c_name, c_type in COGS:
                    if c_dept == dept_code and c_type == cog_type:
                        key = (dept_code, c_code)
                        if key not in seen:
                            seen.add(key)
                            names.append("%s %s" % (DEPT_NAME_BY_CODE[dept_code], c_name))
    return names


def possible_support_bot_names(levels):
    names = []
    seen = set()
    by_tier = {tier: name for _code, name, tier in SUPPORT_BOTS}
    for level in sorted(set(int(x) for x in levels)):
        tier = min(MAX_COG_TYPE, max(1, int(level)))
        name = by_tier.get(tier)
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


def compatible_levels_for_cog(levels, cog_code):
    cog_type = COG_TYPE_BY_CODE.get(cog_code, SUPPORT_BOT_TYPE_BY_CODE.get(cog_code, 1))
    valid = [level for level in levels if cog_type <= int(level) <= max_level_for_cog_type(cog_type)]
    if valid:
        return valid
    return [cog_type]


def _normalize_probability_map(probabilities):
    cleaned = {str(code): max(0.0, float(value)) for code, value in probabilities.items() if float(value) > 0.0}
    total = sum(cleaned.values())
    if total <= 0.0:
        return {}
    return {code: value / total for code, value in cleaned.items()}


def _quantize_probability_map(probabilities, total_weight=MATERIALIZED_MIX_TOTAL):
    probabilities = _normalize_probability_map(probabilities)
    if not probabilities:
        return []
    raw = {code: value * int(total_weight) for code, value in probabilities.items()}
    weights = {code: int(value) for code, value in raw.items()}
    for code, value in raw.items():
        if value > 0.0 and weights[code] <= 0:
            weights[code] = 1
    difference = int(total_weight) - sum(weights.values())
    if difference > 0:
        order = sorted(raw, key=lambda code: (raw[code] - int(raw[code]), raw[code]), reverse=True)
        for index in range(difference):
            weights[order[index % len(order)]] += 1
    elif difference < 0:
        order = sorted(weights, key=lambda code: weights[code], reverse=True)
        remaining = -difference
        index = 0
        while remaining > 0 and order:
            code = order[index % len(order)]
            if weights[code] > 1:
                weights[code] -= 1
                remaining -= 1
            index += 1
            if index > len(order) * int(total_weight):
                break
    regular_order = [code for _dept, code, _name, _type in COGS]
    support_order = [code for code, _name, _tier in SUPPORT_BOTS]
    ordered_codes = [code for code in regular_order + support_order if weights.get(code, 0) > 0]
    ordered_codes += sorted(code for code in weights if code not in ordered_codes and weights[code] > 0)
    return [(code, int(weights[code])) for code in ordered_codes]


def normal_street_probability_map(row):
    levels = [int(value) for value in row[IDX_LEVELS]]
    dept_weights = [max(0, int(value)) for value in row[IDX_DEPT_WEIGHTS]]
    if not levels or sum(dept_weights) <= 0:
        return {}
    probabilities = {}
    level_probability = 1.0 / float(len(levels))
    dept_total = float(sum(dept_weights))
    code_by_dept_type = {(dept, cog_type): code for dept, code, _name, cog_type in COGS}
    for level in levels:
        types = cog_types_for_level(level)
        if not types:
            continue
        type_probability = 1.0 / float(len(types))
        for dept_index, dept_weight in enumerate(dept_weights):
            if dept_weight <= 0:
                continue
            dept_code = DEPTS[dept_index][0]
            dept_probability = dept_weight / dept_total
            for cog_type in types:
                code = code_by_dept_type.get((dept_code, cog_type))
                if code:
                    probabilities[code] = probabilities.get(code, 0.0) + level_probability * type_probability * dept_probability
    return _normalize_probability_map(probabilities)


def support_bot_probability_map(levels):
    levels = [int(value) for value in levels]
    if not levels:
        return {}
    probabilities = {}
    share = 1.0 / float(len(levels))
    code_by_tier = {tier: code for code, _name, tier in SUPPORT_BOTS}
    for level in levels:
        tier = min(MAX_COG_TYPE, max(1, level))
        code = code_by_tier.get(tier)
        if code:
            probabilities[code] = probabilities.get(code, 0.0) + share
    return _normalize_probability_map(probabilities)


def apply_legacy_exact_mix(base_probabilities, entries, allow_support=False):
    entries = [(str(code), int(weight)) for code, weight in entries or [] if int(weight) > 0]
    if not entries:
        return _normalize_probability_map(base_probabilities)
    total = float(sum(weight for _code, weight in entries))
    probabilities = {}
    for code, weight in entries:
        share = weight / total
        if code == NORMAL_TOKEN:
            for base_code, base_share in base_probabilities.items():
                probabilities[base_code] = probabilities.get(base_code, 0.0) + share * base_share
        elif code in COGS_BY_CODE or (allow_support and code in SUPPORT_BOTS_BY_CODE):
            probabilities[code] = probabilities.get(code, 0.0) + share
    return _normalize_probability_map(probabilities)


def materialize_normal_spawn_mix(row, legacy_entries):
    base = normal_street_probability_map(row)
    regular = apply_legacy_exact_mix(base, legacy_entries, allow_support=True)
    has_support_entries = any(code in SUPPORT_BOTS_BY_CODE for code, _weight in legacy_entries or [])
    support_chance = 0.0 if has_support_entries else get_row_support_bot_chance(row) / 100.0
    support_chance = clamp(support_chance, 0.0, 1.0)
    probabilities = {code: share * (1.0 - support_chance) for code, share in regular.items()}
    if support_chance > 0.0:
        for code, share in support_bot_probability_map(row[IDX_LEVELS]).items():
            probabilities[code] = probabilities.get(code, 0.0) + support_chance * share
    return _quantize_probability_map(probabilities)


def materialize_v2_spawn_mix(row, legacy_entries):
    base = normal_street_probability_map(row)
    probabilities = apply_legacy_exact_mix(base, legacy_entries, allow_support=False)
    probabilities = {code: share for code, share in probabilities.items() if code in COGS_BY_CODE}
    return _quantize_probability_map(probabilities)


class ScrollableFrame(ttk.Frame):
    def __init__(self, parent):
        ttk.Frame.__init__(self, parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, borderwidth=0, highlightthickness=0)
        self.inner = ttk.Frame(self.canvas)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.window_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Enter>", self._bind_mousewheel)
        self.canvas.bind("<Leave>", self._unbind_mousewheel)

    def _on_inner_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self.window_id, width=event.width)

    def _bind_mousewheel(self, _event=None):
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _unbind_mousewheel(self, _event=None):
        self.canvas.unbind_all("<MouseWheel>")

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


class CogStreetSpawnEditor(EmbeddableEditorMixin, tk.Frame):
    def __init__(self, master=None, standalone=True):
        tk.Frame.__init__(self, master)
        self._standalone = standalone
        self.title(APP_TITLE)
        self.geometry("1280x820")
        self.minsize(980, 640)
        apply_cog_theme(self)

        self.root_var = tk.StringVar(value=detect_project_root())
        self.sync_base_var = tk.BooleanVar(value=False)
        self.backup_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="Ready.")

        self.data = []
        self.field_office_data = {}
        self.exact_data = {}
        self.v2_data = {}
        self.v2_exact_data = {}
        self.current_index = None
        self.loading = False

        self._build_ui()
        self._load_from_project()

    def apply_theme(self):
        """Re-apply this tool's theme (called by the suite when it becomes active)."""
        apply_cog_theme(self)

    def _build_ui(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        top = ttk.Frame(self, padding=(10, 10, 10, 6))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="Project Root:").grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.root_var).grid(row=0, column=1, sticky="ew", padx=(6, 6))
        ttk.Button(top, text="Browse", command=self._browse_root).grid(row=0, column=2, padx=(0, 6))
        ttk.Button(top, text="Reload", command=self._load_from_project).grid(row=0, column=3, padx=(0, 6))
        ttk.Button(top, text="Save JSON Config", command=self._save_files).grid(row=0, column=4)
        opts = ttk.Frame(top)
        opts.grid(row=1, column=1, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Checkbutton(opts, text="Legacy Python table sync disabled by JSON loader", variable=self.sync_base_var, state="disabled").pack(side="left", padx=(0, 18))
        ttk.Checkbutton(opts, text="Make .bak backup before saving", variable=self.backup_var).pack(side="left")

        self.notebook = ttk.Notebook(self)
        self.notebook.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.basic_tab = ttk.Frame(self.notebook, padding=8)
        self.exact_tab = ttk.Frame(self.notebook, padding=8)
        self.v2_tab = ttk.Frame(self.notebook, padding=8)
        self.help_tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.basic_tab, text="Normal Street Table")
        self.notebook.add(self.exact_tab, text="Individual Street Spawns")
        self.notebook.add(self.v2_tab, text="V2.0 Street Rules")
        self.notebook.add(self.help_tab, text="Value Help")
        self._build_basic_tab(self.basic_tab)
        self._build_exact_tab(self.exact_tab)
        self._build_v2_tab(self.v2_tab)
        self._build_help_tab(self.help_tab)

        ttk.Label(self, textvariable=self.status_var, relief="sunken", anchor="w", padding=(8, 4)).grid(row=2, column=0, sticky="ew")

    def _build_basic_tab(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        paned = ttk.Panedwindow(parent, orient="horizontal")
        paned.grid(row=0, column=0, sticky="nsew")
        left_scroll = ScrollableFrame(paned)
        right = ttk.Frame(paned)
        paned.add(left_scroll, weight=0)
        paned.add(right, weight=1)
        form_parent = left_scroll.inner
        form_parent.columnconfigure(0, weight=1)

        picker = ttk.LabelFrame(form_parent, text="Area")
        picker.grid(row=0, column=0, sticky="ew", padx=(0, 8), pady=(0, 8))
        picker.columnconfigure(0, weight=1)
        self.zone_combo = ttk.Combobox(picker, state="readonly", width=42)
        self.zone_combo.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        self.zone_combo.bind("<<ComboboxSelected>>", self._on_zone_selected)
        buttons = ttk.Frame(picker)
        buttons.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 8))
        ttk.Button(buttons, text="Apply Current Edits", command=self._collect_basic).pack(side="left")
        ttk.Button(buttons, text="Normalize Dept Weights", command=self._normalize_dept_weights).pack(side="left", padx=(8, 0))

        form = ttk.Frame(form_parent)
        form.grid(row=1, column=0, sticky="new", padx=(0, 8))
        form.columnconfigure(0, weight=1)
        self.vars = {}
        row = 0
        row = self._add_number_pair(form, row, "Street Cog Population", "Min", "Max", IDX_MIN_SUITS, IDX_MAX_SUITS, 0, 200)
        row = self._add_number_pair(form, row, "Normal Cog Buildings", "Min", "Max", IDX_MIN_BUILDINGS, IDX_MAX_BUILDINGS, 0, 999)
        self.field_office_min_var = tk.IntVar(value=FIELD_OFFICE_DEFAULT_MIN)
        self.field_office_max_var = tk.IntVar(value=FIELD_OFFICE_DEFAULT_MAX)
        row = self._add_number_pair_vars(form, row, "Cog Field Offices", "Min", "Max", self.field_office_min_var, self.field_office_max_var, 0, 999)
        row = self._add_number(form, row, "Building Takeover Weight", IDX_BUILDING_WEIGHT, 0, 1000)
        row = self._add_number(form, row, "Max Cogs In One Battle", IDX_MAX_SUITS_BATTLE, 1, 12)

        support_box = ttk.LabelFrame(form, text="Support Bot Spawns")
        support_box.grid(row=row, column=0, sticky="ew", pady=(8, 0))
        self.support_bot_chance_var = tk.StringVar(value="0")
        ttk.Label(
            support_box,
            text="Support Bots now have their own editable rows on the Individual Street Spawns tab. Their individual weights are saved with the other street Cogs.",
            wraplength=340,
            justify="left",
        ).grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        row += 1

        dept_box = ttk.LabelFrame(form, text="Department Weights - should total 100")
        dept_box.grid(row=row, column=0, sticky="ew", pady=(8, 0))
        dept_box.columnconfigure(1, weight=1)
        self.dept_vars = []
        for i, (_code, label) in enumerate(DEPTS):
            var = tk.IntVar(value=0)
            self.dept_vars.append(var)
            ttk.Label(dept_box, text=label).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            spin = tk.Spinbox(dept_box, from_=0, to=100, increment=5, textvariable=var, width=7, command=self._refresh_basic_preview)
            spin.grid(row=i, column=1, sticky="w", padx=8, pady=3)
            spin.bind("<KeyRelease>", lambda _event: self._refresh_basic_preview())
        self.dept_total_var = tk.StringVar(value="Total: 0")
        ttk.Label(dept_box, textvariable=self.dept_total_var).grid(row=4, column=0, columnspan=2, sticky="w", padx=8, pady=(5, 8))
        row += 1

        levels_box = ttk.LabelFrame(form, text="Allowed Battle Levels")
        levels_box.grid(row=row, column=0, sticky="ew", pady=(8, 0))
        self.level_vars = []
        for level in range(1, MAX_COG_LEVEL + 1):
            var = tk.BooleanVar(value=False)
            self.level_vars.append(var)
            ttk.Checkbutton(levels_box, text=str(level), variable=var, command=self._refresh_basic_preview).grid(row=(level - 1) // 5, column=(level - 1) % 5, sticky="w", padx=8, pady=4)
        row += 1

        join_box = ttk.LabelFrame(form, text="Join Chances (%)")
        join_box.grid(row=row, column=0, sticky="ew", pady=(8, 0))
        join_box.columnconfigure(1, weight=1)
        self.join_vars = []
        for i, label in enumerate(JOIN_LABELS):
            var = tk.IntVar(value=0)
            self.join_vars.append(var)
            ttk.Label(join_box, text="%s [index %s]" % (label, i)).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            tk.Spinbox(join_box, from_=0, to=100, increment=5, textvariable=var, width=7).grid(row=i, column=1, sticky="w", padx=8, pady=3)

        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=2)
        right.rowconfigure(1, weight=1)
        table_box = ttk.LabelFrame(right, text="Full Spawn Table Preview")
        table_box.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        table_box.columnconfigure(0, weight=1)
        table_box.rowconfigure(0, weight=1)
        columns = ("area", "suits", "normal_buildings", "field_offices", "bweight", "battle", "support", "depts", "levels", "exact", "v2")
        self.tree = ttk.Treeview(table_box, columns=columns, show="headings", height=12)
        headings = {
            "area": "Area", "suits": "Street Cogs", "normal_buildings": "Normal Buildings", "field_offices": "Field Offices", "bweight": "Takeover Wt", "battle": "Battle Max", "support": "Support Bot Share", "depts": "Dept Weights", "levels": "Levels", "exact": "Exact Normal", "v2": "V2 Rules",
        }
        widths = {"area": 190, "suits": 85, "normal_buildings": 110, "field_offices": 95, "bweight": 90, "battle": 75, "support": 100, "depts": 255, "levels": 110, "exact": 180, "v2": 220}
        for col in columns:
            self.tree.heading(col, text=headings[col])
            self.tree.column(col, width=widths[col], anchor="w", stretch=(col in ("area", "depts", "exact", "v2")))
        yscroll = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        xscroll = ttk.Scrollbar(table_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

        preview_box = ttk.LabelFrame(right, text="Possible Cog Name Preview")
        preview_box.grid(row=1, column=0, sticky="nsew")
        preview_box.columnconfigure(0, weight=1)
        preview_box.rowconfigure(0, weight=1)
        self.preview_text = tk.Text(preview_box, height=9, wrap="word")
        self.preview_text.grid(row=0, column=0, sticky="nsew")
        preview_scroll = ttk.Scrollbar(preview_box, orient="vertical", command=self.preview_text.yview)
        self.preview_text.configure(yscrollcommand=preview_scroll.set)
        preview_scroll.grid(row=0, column=1, sticky="ns")

    def _build_exact_tab(self, parent):
        self._build_mix_tab(parent, "exact")

    def _build_v2_tab(self, parent):
        parent.columnconfigure(0, weight=0)
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(0, weight=1)
        left = ScrollableFrame(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        form = left.inner
        form.columnconfigure(0, weight=1)

        area_box = ttk.LabelFrame(form, text="Area")
        area_box.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        area_box.columnconfigure(0, weight=1)
        self.v2_zone_combo = ttk.Combobox(area_box, state="readonly", width=42)
        self.v2_zone_combo.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        self.v2_zone_combo.bind("<<ComboboxSelected>>", self._on_v2_zone_selected)

        settings = ttk.LabelFrame(form, text="Per-Street V2.0 Rules")
        settings.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        settings.columnconfigure(1, weight=1)
        self.v2_chance_var = tk.StringVar(value=str(V2_DEFAULT_CHANCE))
        self.v2_max_var = tk.IntVar(value=V2_DEFAULT_MAX)
        self.v2_revives_var = tk.IntVar(value=V2_DEFAULT_REVIVES)
        self.v2_invasion_chance_var = tk.StringVar(value=str(V2_DEFAULT_INVASION_CHANCE))
        self.v2_building_boss_chance_var = tk.StringVar(value=str(V2_DEFAULT_BUILDING_BOSS_CHANCE))
        self.v2_building_boss_revives_var = tk.IntVar(value=V2_DEFAULT_BUILDING_BOSS_REVIVES)
        ttk.Label(settings, text="V2.0 Street Spawn Chance (%)").grid(row=0, column=0, sticky="w", padx=8, pady=5)
        chance_spin = tk.Spinbox(settings, from_=0.0, to=100.0, increment=0.1, format="%.1f", textvariable=self.v2_chance_var, width=8, command=self._refresh_v2_preview)
        chance_spin.grid(row=0, column=1, sticky="w", padx=8, pady=5)
        chance_spin.bind("<KeyRelease>", lambda _event: self._refresh_v2_preview())
        ttk.Label(settings, text="Max Active V2.0 On This Street").grid(row=1, column=0, sticky="w", padx=8, pady=5)
        max_spin = tk.Spinbox(settings, from_=0, to=50, increment=1, textvariable=self.v2_max_var, width=8, command=self._refresh_v2_preview)
        max_spin.grid(row=1, column=1, sticky="w", padx=8, pady=5)
        max_spin.bind("<KeyRelease>", lambda _event: self._refresh_v2_preview())
        ttk.Label(settings, text="V2.0 Street Revives").grid(row=2, column=0, sticky="w", padx=8, pady=5)
        rev_spin = tk.Spinbox(settings, from_=0, to=10, increment=1, textvariable=self.v2_revives_var, width=8, command=self._refresh_v2_preview)
        rev_spin.grid(row=2, column=1, sticky="w", padx=8, pady=5)
        rev_spin.bind("<KeyRelease>", lambda _event: self._refresh_v2_preview())
        ttk.Label(settings, text="V2.0 Invasion Chance (%)").grid(row=3, column=0, sticky="w", padx=8, pady=5)
        invasion_spin = tk.Spinbox(settings, from_=0.0, to=100.0, increment=0.1, format="%.1f", textvariable=self.v2_invasion_chance_var, width=8, command=self._refresh_v2_preview)
        invasion_spin.grid(row=3, column=1, sticky="w", padx=8, pady=5)
        invasion_spin.bind("<KeyRelease>", lambda _event: self._refresh_v2_preview())
        ttk.Label(settings, text="Building Boss V2.0 Chance (%)").grid(row=4, column=0, sticky="w", padx=8, pady=5)
        boss_chance_spin = tk.Spinbox(settings, from_=0.0, to=100.0, increment=0.1, format="%.1f", textvariable=self.v2_building_boss_chance_var, width=8, command=self._refresh_v2_preview)
        boss_chance_spin.grid(row=4, column=1, sticky="w", padx=8, pady=5)
        boss_chance_spin.bind("<KeyRelease>", lambda _event: self._refresh_v2_preview())
        ttk.Label(settings, text="Building Boss V2.0 Revives").grid(row=5, column=0, sticky="w", padx=8, pady=5)
        boss_rev_spin = tk.Spinbox(settings, from_=0, to=10, increment=1, textvariable=self.v2_building_boss_revives_var, width=8, command=self._refresh_v2_preview)
        boss_rev_spin.grid(row=5, column=1, sticky="w", padx=8, pady=5)
        boss_rev_spin.bind("<KeyRelease>", lambda _event: self._refresh_v2_preview())
        ttk.Button(settings, text="Apply V2.0 Settings", command=self._save_v2_from_controls).grid(row=6, column=0, columnspan=2, sticky="w", padx=8, pady=(5, 8))

        mix = ttk.LabelFrame(form, text="Individual V2.0 Cog Rolls")
        mix.grid(row=2, column=0, sticky="ew")
        mix.columnconfigure(1, weight=1)
        self.v2_normal_weight_var = tk.IntVar(value=0)
        self.v2_dept_var = tk.StringVar(value="Bossbot")
        self.v2_cog_name_var = tk.StringVar(value="The Big Cheese")
        self.v2_cog_weight_var = tk.IntVar(value=5)
        ttk.Button(mix, text="Rebuild From Normal Street Table", command=self._rebuild_v2_from_normal_table).grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=5)
        ttk.Label(mix, text="Department").grid(row=1, column=0, sticky="w", padx=8, pady=5)
        self.v2_dept_combo = ttk.Combobox(mix, state="readonly", values=[name for _code, name in DEPTS], textvariable=self.v2_dept_var, width=24)
        self.v2_dept_combo.grid(row=1, column=1, sticky="ew", padx=8, pady=5)
        self.v2_dept_combo.bind("<<ComboboxSelected>>", lambda _event: self._refresh_v2_cog_options())
        ttk.Label(mix, text="Cog Name").grid(row=2, column=0, sticky="w", padx=8, pady=5)
        self.v2_cog_combo = ttk.Combobox(mix, state="readonly", textvariable=self.v2_cog_name_var, width=24)
        self.v2_cog_combo.grid(row=2, column=1, sticky="ew", padx=8, pady=5)
        ttk.Label(mix, text="Weight").grid(row=3, column=0, sticky="w", padx=8, pady=5)
        tk.Spinbox(mix, from_=1, to=10000, increment=1, textvariable=self.v2_cog_weight_var, width=8).grid(row=3, column=1, sticky="w", padx=8, pady=5)
        button_row = ttk.Frame(mix)
        button_row.grid(row=4, column=0, columnspan=2, sticky="ew", padx=8, pady=(5, 8))
        ttk.Button(button_row, text="Add / Update V2 Cog", command=self._add_v2_cog).pack(side="left")
        ttk.Button(button_row, text="Remove Selected", command=self._remove_v2_cog).pack(side="left", padx=(8, 0))
        ttk.Button(button_row, text="Reset From Street Table", command=self._rebuild_v2_from_normal_table).pack(side="left", padx=(8, 0))
        helper = ttk.Label(form, text="Every V2.0 Cog roll for the selected street is listed on the right. Change a Cog's weight, add another Cog, or remove one to control that street's V2.0 name distribution.", wraplength=360, justify="left")
        helper.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self._refresh_v2_cog_options()

        right = ttk.Frame(parent)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=2)
        right.rowconfigure(1, weight=1)
        list_box = ttk.LabelFrame(right, text="Individual V2.0 Cog Rolls For Selected Area")
        list_box.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        list_box.columnconfigure(0, weight=1)
        list_box.rowconfigure(0, weight=1)
        self.v2_tree = ttk.Treeview(list_box, columns=("cog", "weight", "chance", "levels"), show="headings", height=10)
        for col, label, width in (("cog", "Cog", 230), ("weight", "Weight", 80), ("chance", "Chance", 75), ("levels", "Level Behavior", 320)):
            self.v2_tree.heading(col, text=label)
            self.v2_tree.column(col, width=width, stretch=(col != "weight"))
        self.v2_tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(list_box, orient="vertical", command=self.v2_tree.yview)
        self.v2_tree.configure(yscrollcommand=scroll.set)
        scroll.grid(row=0, column=1, sticky="ns")
        self.v2_tree.bind("<<TreeviewSelect>>", self._on_v2_tree_selected)

        preview_box = ttk.LabelFrame(right, text="V2.0 Preview")
        preview_box.grid(row=1, column=0, sticky="nsew")
        preview_box.columnconfigure(0, weight=1)
        preview_box.rowconfigure(0, weight=1)
        self.v2_preview_text = tk.Text(preview_box, height=9, wrap="word")
        self.v2_preview_text.grid(row=0, column=0, sticky="nsew")
        preview_scroll = ttk.Scrollbar(preview_box, orient="vertical", command=self.v2_preview_text.yview)
        self.v2_preview_text.configure(yscrollcommand=preview_scroll.set)
        preview_scroll.grid(row=0, column=1, sticky="ns")

    def _build_mix_tab(self, parent, mode):
        parent.columnconfigure(0, weight=0)
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(0, weight=1)
        left = ttk.Frame(parent)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.columnconfigure(0, weight=1)
        area_box = ttk.LabelFrame(left, text="Area")
        area_box.grid(row=0, column=0, sticky="ew")
        area_box.columnconfigure(0, weight=1)
        self.exact_zone_combo = ttk.Combobox(area_box, state="readonly", width=42)
        self.exact_zone_combo.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        self.exact_zone_combo.bind("<<ComboboxSelected>>", self._on_exact_zone_selected)

        mix_box = ttk.LabelFrame(left, text="Individual Spawn List")
        mix_box.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        mix_box.columnconfigure(0, weight=1)
        self.exact_normal_weight_var = tk.IntVar(value=0)
        ttk.Button(mix_box, text="Rebuild From Normal Table + Support Bots", command=self._rebuild_exact_from_normal_table).grid(row=0, column=0, sticky="ew", padx=8, pady=8)

        add_box = ttk.LabelFrame(left, text="Add / Update Individual Street Spawn")
        add_box.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        add_box.columnconfigure(1, weight=1)
        self.exact_dept_var = tk.StringVar(value="Sellbot")
        self.exact_cog_name_var = tk.StringVar(value="Glad Hander")
        self.exact_cog_weight_var = tk.IntVar(value=5)
        ttk.Label(add_box, text="Department").grid(row=0, column=0, sticky="w", padx=8, pady=5)
        self.exact_dept_combo = ttk.Combobox(add_box, state="readonly", values=[name for _code, name in MIX_DEPTS], textvariable=self.exact_dept_var, width=24)
        self.exact_dept_combo.grid(row=0, column=1, sticky="ew", padx=8, pady=5)
        self.exact_dept_combo.bind("<<ComboboxSelected>>", lambda _event: self._refresh_exact_cog_options())
        ttk.Label(add_box, text="Cog Name").grid(row=1, column=0, sticky="w", padx=8, pady=5)
        self.exact_cog_combo = ttk.Combobox(add_box, state="readonly", textvariable=self.exact_cog_name_var, width=24)
        self.exact_cog_combo.grid(row=1, column=1, sticky="ew", padx=8, pady=5)
        ttk.Label(add_box, text="Weight").grid(row=2, column=0, sticky="w", padx=8, pady=5)
        tk.Spinbox(add_box, from_=1, to=10000, increment=1, textvariable=self.exact_cog_weight_var, width=8).grid(row=2, column=1, sticky="w", padx=8, pady=5)
        button_row = ttk.Frame(add_box)
        button_row.grid(row=3, column=0, columnspan=2, sticky="ew", padx=8, pady=(5, 8))
        ttk.Button(button_row, text="Add / Update Cog", command=self._add_exact_cog).pack(side="left")
        ttk.Button(button_row, text="Remove Selected", command=self._remove_exact_cog).pack(side="left", padx=(8, 0))
        ttk.Button(button_row, text="Reset From Normal Table", command=self._rebuild_exact_from_normal_table).pack(side="left", padx=(8, 0))
        helper = ttk.Label(left, text="All active regular Cogs and Support Bots for this street are listed on the right. Their weights are relative; larger values spawn more often.", wraplength=350, justify="left")
        helper.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self._refresh_exact_cog_options()

        right = ttk.Frame(parent)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=2)
        right.rowconfigure(1, weight=1)
        list_box = ttk.LabelFrame(right, text="Individual Normal Cog and Support Bot Rolls For Selected Area")
        list_box.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        list_box.columnconfigure(0, weight=1)
        list_box.rowconfigure(0, weight=1)
        self.exact_tree = ttk.Treeview(list_box, columns=("cog", "weight", "chance", "levels"), show="headings", height=10)
        for col, label, width in (("cog", "Cog", 230), ("weight", "Weight", 80), ("chance", "Chance", 75), ("levels", "Level Behavior", 320)):
            self.exact_tree.heading(col, text=label)
            self.exact_tree.column(col, width=width, stretch=(col != "weight"))
        self.exact_tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(list_box, orient="vertical", command=self.exact_tree.yview)
        self.exact_tree.configure(yscrollcommand=scroll.set)
        scroll.grid(row=0, column=1, sticky="ns")
        self.exact_tree.bind("<<TreeviewSelect>>", self._on_exact_tree_selected)

        preview_box = ttk.LabelFrame(right, text="Individual Spawn Mix Preview")
        preview_box.grid(row=1, column=0, sticky="nsew")
        preview_box.columnconfigure(0, weight=1)
        preview_box.rowconfigure(0, weight=1)
        self.exact_preview_text = tk.Text(preview_box, height=9, wrap="word")
        self.exact_preview_text.grid(row=0, column=0, sticky="nsew")
        preview_scroll = ttk.Scrollbar(preview_box, orient="vertical", command=self.exact_preview_text.yview)
        self.exact_preview_text.configure(yscrollcommand=preview_scroll.set)
        preview_scroll.grid(row=0, column=1, sticky="ns")

    def _build_help_tab(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        text = tk.Text(parent, wrap="word")
        text.insert("1.0", HELP_TEXT)
        text.configure(state="disabled")
        text.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scrollbar.set)
        scrollbar.grid(row=0, column=1, sticky="ns")

    def _add_number(self, parent, row, label, key, min_value, max_value):
        var = tk.IntVar(value=0)
        self.vars[key] = var
        box = ttk.Frame(parent)
        box.grid(row=row, column=0, sticky="ew", pady=4)
        ttk.Label(box, text=label, width=26).pack(side="left")
        tk.Spinbox(box, from_=min_value, to=max_value, textvariable=var, width=8).pack(side="left", padx=(8, 0))
        return row + 1

    def _add_number_pair(self, parent, row, label, left_label, right_label, left_key, right_key, min_value, max_value):
        left = tk.IntVar(value=0)
        right = tk.IntVar(value=0)
        self.vars[left_key] = left
        self.vars[right_key] = right
        box = ttk.Frame(parent)
        box.grid(row=row, column=0, sticky="ew", pady=4)
        ttk.Label(box, text=label, width=26).pack(side="left")
        ttk.Label(box, text=left_label).pack(side="left")
        tk.Spinbox(box, from_=min_value, to=max_value, textvariable=left, width=7).pack(side="left", padx=(4, 10))
        ttk.Label(box, text=right_label).pack(side="left")
        tk.Spinbox(box, from_=min_value, to=max_value, textvariable=right, width=7).pack(side="left", padx=(4, 0))
        return row + 1

    def _add_number_pair_vars(self, parent, row, label, left_label, right_label, left, right, min_value, max_value):
        box = ttk.Frame(parent)
        box.grid(row=row, column=0, sticky="ew", pady=4)
        ttk.Label(box, text=label, width=26).pack(side="left")
        ttk.Label(box, text=left_label).pack(side="left")
        tk.Spinbox(box, from_=min_value, to=max_value, textvariable=left, width=7, command=self._refresh_basic_preview).pack(side="left", padx=(4, 10))
        ttk.Label(box, text=right_label).pack(side="left")
        tk.Spinbox(box, from_=min_value, to=max_value, textvariable=right, width=7, command=self._refresh_basic_preview).pack(side="left", padx=(4, 0))
        return row + 1

    def _browse_root(self):
        path = filedialog.askdirectory(initialdir=self.root_var.get() or os.getcwd(), title="Select project root")
        if path:
            self.root_var.set(path)
            self._load_from_project()

    def _load_from_project(self):
        root = self.root_var.get().strip()
        ai_path = os.path.join(root, AI_REL_PATH)
        if not os.path.exists(ai_path):
            messagebox.showerror(APP_TITLE, "Could not find:\n%s" % ai_path)
            return
        try:
            self.data, self.field_office_data, self.exact_data, self.v2_data, self.v2_exact_data = load_all_tables(ai_path)
        except Exception as exc:
            messagebox.showerror(APP_TITLE, "Failed to read spawn data:\n%s" % exc)
            return
        self.current_index = 0 if self.data else None
        self._rebuild_zone_combos()
        self._refresh_table()
        if self.data:
            self._select_index(0)
        self.status_var.set("Loaded %s street spawn rows." % len(self.data))

    def _rebuild_zone_combos(self):
        values = [pretty_zone(row[IDX_ZONE]) for row in self.data]
        for combo in (self.zone_combo, self.exact_zone_combo, self.v2_zone_combo):
            combo.configure(values=values)
            if values:
                combo.current(0)

    def _collect_all_visible(self):
        self._collect_basic(show_status=False)
        self._save_exact_from_controls()
        self._save_v2_from_controls(show_status=False)

    def _select_index(self, idx):
        if idx < 0 or idx >= len(self.data):
            return
        self.loading = True
        self.current_index = idx
        self.zone_combo.current(idx)
        self.exact_zone_combo.current(idx)
        self.v2_zone_combo.current(idx)
        self._load_basic(idx)
        self._load_exact(idx)
        self._load_v2(idx)
        iid = str(idx)
        if self.tree.exists(iid):
            self.tree.selection_set(iid)
            self.tree.see(iid)
        self.loading = False
        self._refresh_basic_preview()
        self._refresh_exact_preview()
        self._refresh_v2_preview()

    def _on_zone_selected(self, _event=None):
        if self.loading:
            return
        self._collect_all_visible()
        self._select_index(self.zone_combo.current())

    def _on_exact_zone_selected(self, _event=None):
        if self.loading:
            return
        self._collect_all_visible()
        self._select_index(self.exact_zone_combo.current())

    def _on_v2_zone_selected(self, _event=None):
        if self.loading:
            return
        self._collect_all_visible()
        self._select_index(self.v2_zone_combo.current())

    def _on_tree_selected(self, _event=None):
        if self.loading:
            return
        selection = self.tree.selection()
        if not selection:
            return
        idx = int(selection[0])
        if idx == self.current_index:
            return
        self._collect_all_visible()
        self._select_index(idx)

    def _load_basic(self, idx):
        row = self.data[idx]
        for key, var in self.vars.items():
            var.set(int(row[key]))
        self.support_bot_chance_var.set("0")
        zone = int(row[IDX_ZONE])
        field_office_min, field_office_max = self.field_office_data.get(zone, default_field_office_range(zone))
        self.field_office_min_var.set(int(field_office_min))
        self.field_office_max_var.set(int(field_office_max))
        for i, var in enumerate(self.dept_vars):
            var.set(int(row[IDX_DEPT_WEIGHTS][i]))
        levels = set(int(x) for x in row[IDX_LEVELS])
        for i, var in enumerate(self.level_vars):
            var.set((i + 1) in levels)
        join = list(row[IDX_JOIN_CHANCES])
        while len(join) < 6:
            join.append(0)
        for i, var in enumerate(self.join_vars):
            var.set(int(join[i]))

    def _collect_basic(self, show_status=True):
        if self.current_index is None or not self.data:
            return False
        row = list(self.data[self.current_index])
        for key, var in self.vars.items():
            row[key] = parse_int(var.get())
        row[IDX_DEPT_WEIGHTS] = tuple(parse_int(v.get()) for v in self.dept_vars)
        row[IDX_LEVELS] = tuple(i + 1 for i, v in enumerate(self.level_vars) if bool(v.get()))
        row[IDX_JOIN_CHANCES] = tuple(parse_int(v.get()) for v in self.join_vars)
        row[IDX_HEIGHTS] = []
        row = set_row_support_bot_chance(row, 0.0)
        self.data[self.current_index] = row
        zone = int(row[IDX_ZONE])
        default_minimum, default_maximum = default_field_office_range(zone)
        field_office_min = max(0, parse_int(self.field_office_min_var.get(), default_minimum))
        field_office_max = max(field_office_min, parse_int(self.field_office_max_var.get(), default_maximum))
        self.field_office_data[zone] = [field_office_min, field_office_max]
        self._refresh_table()
        self._refresh_basic_preview()
        if show_status:
            self.status_var.set("Applied normal table edits to %s." % pretty_zone(row[IDX_ZONE]))
        return True

    def _normalize_dept_weights(self):
        weights = [max(0, parse_int(v.get())) for v in self.dept_vars]
        total = sum(weights)
        if total <= 0:
            weights = [0, 0, 0, 100]
        else:
            weights = [int(round(w * 100.0 / total)) for w in weights]
            diff = 100 - sum(weights)
            if diff:
                weights[max(range(len(weights)), key=lambda i: weights[i])] += diff
        for i, value in enumerate(weights):
            self.dept_vars[i].set(value)
        self._refresh_basic_preview()

    def _refresh_basic_preview(self):
        if self.loading or not hasattr(self, "preview_text"):
            return
        weights = [parse_int(v.get()) for v in self.dept_vars]
        total = sum(weights)
        self.dept_total_var.set("Total: %s%s" % (total, "  OK" if total == 100 else "  WARNING: should be 100"))
        levels = [i + 1 for i, v in enumerate(self.level_vars) if bool(v.get())]
        names = possible_normal_cog_names(levels, weights) if levels else []
        self.preview_text.configure(state="normal")
        self.preview_text.delete("1.0", "end")
        if not levels:
            self.preview_text.insert("end", "Pick at least one allowed battle level.\n")
        elif not any(w > 0 for w in weights):
            self.preview_text.insert("end", "Give at least one department a weight above 0.\n")
        else:
            self.preview_text.insert("end", "Normal street-table rolls can choose these cog names:\n\n")
            for name in names:
                self.preview_text.insert("end", "• " + name + "\n")
        zone = self._current_zone()
        entries = self.exact_data.get(zone, []) if zone is not None else []
        total = float(sum(weight for _code, weight in entries))
        support_entries = [(code, weight) for code, weight in entries if code in SUPPORT_BOTS_BY_CODE]
        support_total = sum(weight for _code, weight in support_entries)
        support_percent = (support_total * 100.0 / total) if total else 0.0
        self.preview_text.insert("end", "\nSupport Bot share from the individual list: %.2f%%\n" % support_percent)
        for code, weight in support_entries:
            percent = (weight * 100.0 / total) if total else 0.0
            self.preview_text.insert("end", "• %.2f%% Support Bot %s\n" % (percent, SUPPORT_BOT_NAME_BY_CODE[code]))
        if self.current_index is not None and self.current_index < len(self.data):
            current_row = self.data[self.current_index]
            zone = int(current_row[IDX_ZONE])
            normal_min = parse_int(self.vars[IDX_MIN_BUILDINGS].get(), current_row[IDX_MIN_BUILDINGS])
            normal_max = parse_int(self.vars[IDX_MAX_BUILDINGS].get(), current_row[IDX_MAX_BUILDINGS])
            default_field_min, default_field_max = default_field_office_range(zone)
            field_min = max(0, parse_int(self.field_office_min_var.get(), default_field_min))
            field_max = max(field_min, parse_int(self.field_office_max_var.get(), default_field_max))
            self.preview_text.insert("end", "\nBuilding targets for this street:\n")
            self.preview_text.insert("end", "• Normal Cog Buildings: %s-%s\n" % (normal_min, normal_max))
            self.preview_text.insert("end", "• Cog Field Offices: %s-%s\n" % (field_min, field_max))
            self.preview_text.insert("end", "• Combined range: %s-%s occupied Toon buildings\n" % (normal_min + field_min, normal_max + field_max))
            exact = self.exact_data.get(zone, [])
            v2_exact = self.v2_exact_data.get(zone, [])
            if exact:
                self.preview_text.insert("end", "\nExact normal mix active: %s\n" % self._mix_summary(exact))
            if v2_exact:
                self.preview_text.insert("end", "V2 exact mix active: %s\n" % self._mix_summary(v2_exact))
        self.preview_text.configure(state="disabled")

    def _refresh_table(self):
        if not hasattr(self, "tree"):
            return
        for item in self.tree.get_children():
            self.tree.delete(item)
        for idx, row in enumerate(self.data):
            weights = row[IDX_DEPT_WEIGHTS]
            dept_text = ", ".join("%s %s" % (DEPTS[i][1], weights[i]) for i in range(4))
            self.tree.insert("", "end", iid=str(idx), text=str(idx), values=(
                pretty_zone(int(row[IDX_ZONE])),
                "%s-%s" % (row[IDX_MIN_SUITS], row[IDX_MAX_SUITS]),
                "%s-%s" % (row[IDX_MIN_BUILDINGS], row[IDX_MAX_BUILDINGS]),
                "%s-%s" % tuple(self.field_office_data.get(int(row[IDX_ZONE]), default_field_office_range(int(row[IDX_ZONE])))),
                row[IDX_BUILDING_WEIGHT],
                row[IDX_MAX_SUITS_BATTLE],
                self._support_mix_summary(int(row[IDX_ZONE])),
                dept_text,
                ", ".join(str(x) for x in row[IDX_LEVELS]),
                self._mix_summary(self.exact_data.get(int(row[IDX_ZONE]), []), empty="Normal only"),
                self._v2_summary(int(row[IDX_ZONE])),
            ))

    def _row_for_zone(self, zone):
        for row in self.data:
            if int(row[IDX_ZONE]) == int(zone):
                return row
        return None

    def _current_zone(self):
        if self.current_index is None or self.current_index >= len(self.data):
            return None
        return int(self.data[self.current_index][IDX_ZONE])

    def _mix_summary(self, entries, empty="None"):
        if not entries:
            return empty
        if len(entries) > 5:
            return "%s individual weighted rolls" % len(entries)
        pieces = []
        for code, weight in entries:
            if code == NORMAL_TOKEN:
                pieces.append("Normal %s" % weight)
            else:
                pieces.append("%s %s" % (display_cog(code), weight))
        return ", ".join(pieces)

    def _support_mix_summary(self, zone):
        entries = self.exact_data.get(int(zone), [])
        total = float(sum(weight for _code, weight in entries))
        support = sum(weight for code, weight in entries if code in SUPPORT_BOTS_BY_CODE)
        return "%.2f%%" % ((support * 100.0 / total) if total else 0.0)

    def _v2_summary(self, zone):
        chance, max_count, revives, invasion_chance, boss_chance, boss_revives = self.v2_data.get(int(zone), [V2_DEFAULT_CHANCE, V2_DEFAULT_MAX, V2_DEFAULT_REVIVES, V2_DEFAULT_INVASION_CHANCE, V2_DEFAULT_BUILDING_BOSS_CHANCE, V2_DEFAULT_BUILDING_BOSS_REVIVES])
        exact = self.v2_exact_data.get(int(zone), [])
        return "%s%% street, %s%% invasion, boss %s%%, max %s; %s" % (fmt_float(chance), fmt_float(invasion_chance), fmt_float(boss_chance), max_count, self._mix_summary(exact, empty="Normal V2 rolls"))

    def _selected_cog_code(self, dept_var, name_var, allow_support=False):
        dept_name = dept_var.get()
        cog_name = name_var.get()
        if allow_support and dept_name == "Support Bot":
            for code, name, _tier in SUPPORT_BOTS:
                if name == cog_name:
                    return code
            return None
        dept_code = DEPT_CODE_BY_NAME.get(dept_name, "s")
        for d_code, code, name, _type in COGS:
            if d_code == dept_code and name == cog_name:
                return code
        return None

    def _refresh_cog_options(self, dept_var, combo, name_var, allow_support=False):
        dept_name = dept_var.get()
        if allow_support and dept_name == "Support Bot":
            values = [name for _code, name, _tier in SUPPORT_BOTS]
        else:
            dept_code = DEPT_CODE_BY_NAME.get(dept_name, "s")
            values = [name for d_code, _code, name, _type in COGS if d_code == dept_code]
        combo.configure(values=values)
        if values and name_var.get() not in values:
            name_var.set(values[0])

    def _refresh_exact_cog_options(self):
        self._refresh_cog_options(self.exact_dept_var, self.exact_cog_combo, self.exact_cog_name_var, allow_support=True)

    def _refresh_v2_cog_options(self):
        self._refresh_cog_options(self.v2_dept_var, self.v2_cog_combo, self.v2_cog_name_var, allow_support=False)

    def _load_exact(self, idx):
        zone = int(self.data[idx][IDX_ZONE])
        entries = list(self.exact_data.get(zone, []))
        if not entries:
            entries = materialize_normal_spawn_mix(self.data[idx], [])
            self.exact_data[zone] = entries
        self.exact_normal_weight_var.set(0)
        self._refresh_mix_tree(self.exact_tree, entries, allow_support=True)

    def _save_exact_from_controls(self):
        zone = self._current_zone()
        if zone is None or not hasattr(self, "exact_tree"):
            return
        entries = []
        for item in self.exact_tree.get_children():
            code = self.exact_tree.item(item, "text")
            weight = parse_int(self.exact_tree.set(item, "weight"), 0)
            if code in ALL_NORMAL_SPAWN_CODES and weight > 0:
                entries.append((code, weight))
        self.exact_data[zone] = entries
        row = self._row_for_zone(zone)
        if row is not None:
            updated = set_row_support_bot_chance(row, 0.0)
            for index, current in enumerate(self.data):
                if int(current[IDX_ZONE]) == zone:
                    self.data[index] = updated
                    break
        self._refresh_mix_tree(self.exact_tree, entries, allow_support=True)
        self._refresh_table()

    def _refresh_mix_tree(self, tree, exact_entries, allow_support=False):
        for item in tree.get_children():
            tree.delete(item)
        zone = self._current_zone()
        levels = []
        row = self._row_for_zone(zone) if zone is not None else None
        if row:
            levels = [int(x) for x in row[IDX_LEVELS]]
        total = float(sum(max(0, int(weight)) for _code, weight in exact_entries))
        for code, weight in exact_entries:
            if code == NORMAL_TOKEN:
                continue
            if code not in COGS_BY_CODE and not (allow_support and code in SUPPORT_BOTS_BY_CODE):
                continue
            compat = compatible_levels_for_cog(levels, code)
            level_text = "Possible level(s): " + ", ".join(str(x) for x in compat)
            chance_text = "%.2f%%" % ((int(weight) * 100.0 / total) if total else 0.0)
            tree.insert("", "end", iid=code, text=code, values=(display_cog(code), int(weight), chance_text, level_text))

    def _rebuild_exact_from_normal_table(self):
        zone = self._current_zone()
        row = self._row_for_zone(zone) if zone is not None else None
        if row is None:
            return
        # Rebuild from the normal department/level table. Existing Support Bot
        # rows determine the Support Bot share so rebuilding does not erase it.
        current = self.exact_data.get(zone, [])
        total = float(sum(weight for _code, weight in current))
        support_share = (sum(weight for code, weight in current if code in SUPPORT_BOTS_BY_CODE) / total) if total else 0.0
        migration_row = set_row_support_bot_chance(row, support_share * 100.0)
        entries = materialize_normal_spawn_mix(migration_row, [])
        self.exact_data[zone] = entries
        self._refresh_mix_tree(self.exact_tree, entries, allow_support=True)
        self._refresh_exact_preview()
        self.status_var.set("Rebuilt individual street spawns for %s." % pretty_zone(zone))

    def _add_exact_cog(self):
        code = self._selected_cog_code(self.exact_dept_var, self.exact_cog_name_var, allow_support=True)
        if not code:
            messagebox.showerror(APP_TITLE, "Pick a valid cog.")
            return
        weight = max(1, parse_int(self.exact_cog_weight_var.get(), 1))
        existing = [
            (self.exact_tree.item(item, "text"), parse_int(self.exact_tree.set(item, "weight"), 1))
            for item in self.exact_tree.get_children()
            if self.exact_tree.item(item, "text") in ALL_NORMAL_SPAWN_CODES
            and self.exact_tree.item(item, "text") != code
        ]
        existing.append((code, weight))
        self._refresh_mix_tree(self.exact_tree, existing, allow_support=True)
        self._save_exact_from_controls()
        self._refresh_exact_preview()
        self.status_var.set("Added/updated exact normal %s." % display_cog(code))

    def _remove_exact_cog(self):
        for item in self.exact_tree.selection():
            self.exact_tree.delete(item)
        self._save_exact_from_controls()
        self._refresh_exact_preview()

    def _on_exact_tree_selected(self, _event=None):
        selection = self.exact_tree.selection()
        if not selection:
            return
        code = self.exact_tree.item(selection[0], "text")
        if code in SUPPORT_BOTS_BY_CODE:
            self.exact_dept_var.set("Support Bot")
            self._refresh_exact_cog_options()
            self.exact_cog_name_var.set(SUPPORT_BOT_NAME_BY_CODE[code])
        elif code in COGS_BY_CODE:
            self.exact_dept_var.set(DEPT_NAME_BY_CODE[COG_DEPT_BY_CODE[code]])
            self._refresh_exact_cog_options()
            self.exact_cog_name_var.set(COG_NAME_BY_CODE[code])
        else:
            return
        self.exact_cog_weight_var.set(parse_int(self.exact_tree.set(selection[0], "weight"), 1))

    def _refresh_exact_preview(self):
        if self.loading or not hasattr(self, "exact_preview_text"):
            return
        self._save_exact_from_controls()
        zone = self._current_zone()
        self.exact_preview_text.configure(state="normal")
        self.exact_preview_text.delete("1.0", "end")
        if zone is None:
            self.exact_preview_text.insert("end", "Pick an area.\n")
        else:
            row = self._row_for_zone(zone)
            levels = [int(x) for x in row[IDX_LEVELS]] if row else []
            entries = self.exact_data.get(zone, [])
            total = sum(weight for _code, weight in entries)
            self.exact_preview_text.insert("end", "%s walking fly-in spawns use this individual weighted list:\n\n" % pretty_zone(zone))
            for code, weight in entries:
                percent = (weight * 100.0 / total) if total else 0.0
                compat = compatible_levels_for_cog(levels, code)
                self.exact_preview_text.insert("end", "• %.2f%% %s, possible level(s): %s\n" % (percent, display_cog(code), ", ".join(str(x) for x in compat)))
            support_total = sum(weight for code, weight in entries if code in SUPPORT_BOTS_BY_CODE)
            support_percent = (support_total * 100.0 / total) if total else 0.0
            self.exact_preview_text.insert("end", "\nCombined Support Bot share: %.2f%%\n" % support_percent)
        self.exact_preview_text.configure(state="disabled")

    def _load_v2(self, idx):
        zone = int(self.data[idx][IDX_ZONE])
        chance, max_count, revives, invasion_chance, boss_chance, boss_revives = self.v2_data.get(zone, [V2_DEFAULT_CHANCE, V2_DEFAULT_MAX, V2_DEFAULT_REVIVES, V2_DEFAULT_INVASION_CHANCE, V2_DEFAULT_BUILDING_BOSS_CHANCE, V2_DEFAULT_BUILDING_BOSS_REVIVES])
        self.v2_chance_var.set(fmt_float(chance))
        self.v2_max_var.set(int(max_count))
        self.v2_revives_var.set(int(revives))
        self.v2_invasion_chance_var.set(fmt_float(invasion_chance))
        self.v2_building_boss_chance_var.set(fmt_float(boss_chance))
        self.v2_building_boss_revives_var.set(int(boss_revives))
        entries = list(self.v2_exact_data.get(zone, []))
        if not entries:
            entries = materialize_v2_spawn_mix(self.data[idx], [])
            self.v2_exact_data[zone] = entries
        self.v2_normal_weight_var.set(0)
        self._refresh_mix_tree(self.v2_tree, entries, allow_support=False)

    def _save_v2_from_controls(self, show_status=True):
        zone = self._current_zone()
        if zone is None or not hasattr(self, "v2_tree"):
            return
        chance = clamp(parse_float(self.v2_chance_var.get(), V2_DEFAULT_CHANCE), 0.0, 100.0)
        max_count = max(0, parse_int(self.v2_max_var.get(), V2_DEFAULT_MAX))
        revives = max(0, parse_int(self.v2_revives_var.get(), V2_DEFAULT_REVIVES))
        invasion_chance = clamp(parse_float(self.v2_invasion_chance_var.get(), chance), 0.0, 100.0)
        boss_chance = clamp(parse_float(self.v2_building_boss_chance_var.get(), chance), 0.0, 100.0)
        boss_revives = max(0, parse_int(self.v2_building_boss_revives_var.get(), revives))
        self.v2_data[zone] = [chance, max_count, revives, invasion_chance, boss_chance, boss_revives]
        entries = []
        for item in self.v2_tree.get_children():
            code = self.v2_tree.item(item, "text")
            weight = parse_int(self.v2_tree.set(item, "weight"), 0)
            if code in COGS_BY_CODE and weight > 0:
                entries.append((code, weight))
        self.v2_exact_data[zone] = entries
        self._refresh_mix_tree(self.v2_tree, entries, allow_support=False)
        self._refresh_table()
        if show_status:
            self.status_var.set("Applied V2.0 settings to %s." % pretty_zone(zone))

    def _rebuild_v2_from_normal_table(self):
        zone = self._current_zone()
        row = self._row_for_zone(zone) if zone is not None else None
        if row is None:
            return
        entries = materialize_v2_spawn_mix(row, [])
        self.v2_exact_data[zone] = entries
        self._refresh_mix_tree(self.v2_tree, entries, allow_support=False)
        self._refresh_v2_preview()
        self.status_var.set("Rebuilt individual V2.0 rolls for %s." % pretty_zone(zone))

    def _add_v2_cog(self):
        code = self._selected_cog_code(self.v2_dept_var, self.v2_cog_name_var)
        if not code:
            messagebox.showerror(APP_TITLE, "Pick a valid cog.")
            return
        weight = max(1, parse_int(self.v2_cog_weight_var.get(), 1))
        existing = [
            (self.v2_tree.item(item, "text"), parse_int(self.v2_tree.set(item, "weight"), 1))
            for item in self.v2_tree.get_children()
            if self.v2_tree.item(item, "text") in COGS_BY_CODE
            and self.v2_tree.item(item, "text") != code
        ]
        existing.append((code, weight))
        self._refresh_mix_tree(self.v2_tree, existing, allow_support=False)
        self._save_v2_from_controls()
        self._refresh_v2_preview()
        self.status_var.set("Added/updated exact V2.0 %s." % display_cog(code))

    def _remove_v2_cog(self):
        for item in self.v2_tree.selection():
            self.v2_tree.delete(item)
        self._save_v2_from_controls()
        self._refresh_v2_preview()

    def _on_v2_tree_selected(self, _event=None):
        selection = self.v2_tree.selection()
        if not selection:
            return
        code = self.v2_tree.item(selection[0], "text")
        if code not in COGS_BY_CODE:
            return
        self.v2_dept_var.set(DEPT_NAME_BY_CODE[COG_DEPT_BY_CODE[code]])
        self._refresh_v2_cog_options()
        self.v2_cog_name_var.set(COG_NAME_BY_CODE[code])
        self.v2_cog_weight_var.set(parse_int(self.v2_tree.set(selection[0], "weight"), 1))

    def _refresh_v2_preview(self):
        if self.loading or not hasattr(self, "v2_preview_text"):
            return
        self._save_v2_from_controls(show_status=False)
        zone = self._current_zone()
        self.v2_preview_text.configure(state="normal")
        self.v2_preview_text.delete("1.0", "end")
        if zone is None:
            self.v2_preview_text.insert("end", "Pick an area.\n")
        else:
            chance, max_count, revives, invasion_chance, boss_chance, boss_revives = self.v2_data.get(zone, [V2_DEFAULT_CHANCE, V2_DEFAULT_MAX, V2_DEFAULT_REVIVES, V2_DEFAULT_INVASION_CHANCE, V2_DEFAULT_BUILDING_BOSS_CHANCE, V2_DEFAULT_BUILDING_BOSS_REVIVES])
            row = self._row_for_zone(zone)
            levels = [int(x) for x in row[IDX_LEVELS]] if row else []
            self.v2_preview_text.insert("end", "%s V2.0 street rules:\n\n" % pretty_zone(zone))
            self.v2_preview_text.insert("end", "• %.3g%% chance per new normal walking street cog\n" % chance)
            self.v2_preview_text.insert("end", "• %.3g%% chance per new invasion walking street cog\n" % invasion_chance)
            self.v2_preview_text.insert("end", "• Max %s active V2.0 walking cogs on this street planner\n" % max_count)
            self.v2_preview_text.insert("end", "• Street V2.0 cogs get %s revive(s)\n" % revives)
            self.v2_preview_text.insert("end", "• Building top-floor boss chance: %.3g%% with %s revive(s)\n\n" % (boss_chance, boss_revives))
            self.v2_preview_text.insert("end", "Support Bots are intentionally excluded from V2.0 conversion.\n\n")
            entries = self.v2_exact_data.get(zone, [])
            if not entries:
                self.v2_preview_text.insert("end", "When the V2.0 roll succeeds, the cog uses the normal street table and becomes V2.0.\n")
            else:
                total = sum(weight for _code, weight in entries)
                self.v2_preview_text.insert("end", "After the V2.0 chance succeeds, this V2.0 weighted mix is used:\n\n")
                for code, weight in entries:
                    percent = (weight * 100.0 / total) if total else 0.0
                    if code == NORMAL_TOKEN:
                        self.v2_preview_text.insert("end", "• %.1f%% V2.0 normal street-table roll\n" % percent)
                    else:
                        compat = compatible_levels_for_cog(levels, code)
                        self.v2_preview_text.insert("end", "• %.1f%% V2.0 %s, possible level(s): %s\n" % (percent, display_cog(code), ", ".join(str(x) for x in compat)))
        self.v2_preview_text.configure(state="disabled")

    def _validate_all_rows(self):
        self._collect_all_visible()
        problems = []
        for row in self.data:
            zone = int(row[IDX_ZONE])
            weights = [int(x) for x in row[IDX_DEPT_WEIGHTS]]
            if sum(weights) != 100:
                problems.append("%s department weights total %s instead of 100." % (pretty_zone(zone), sum(weights)))
            if not row[IDX_LEVELS]:
                problems.append("%s has no allowed battle levels." % pretty_zone(zone))
            if any(int(level) < 1 or int(level) > MAX_COG_LEVEL for level in row[IDX_LEVELS]):
                problems.append("%s has a battle level outside 1-%s." % (pretty_zone(zone), MAX_COG_LEVEL))
            if int(row[IDX_MIN_SUITS]) > int(row[IDX_MAX_SUITS]):
                problems.append("%s street cog min is higher than max." % pretty_zone(zone))
            if int(row[IDX_MIN_BUILDINGS]) > int(row[IDX_MAX_BUILDINGS]):
                problems.append("%s normal Cog Building min is higher than max." % pretty_zone(zone))
            support_chance = get_row_support_bot_chance(row)
            if support_chance < 0.0 or support_chance > SUPPORT_BOT_MAX_CHANCE:
                problems.append(
                    "%s Support Bot chance must be from 0 to %s."
                    % (pretty_zone(zone), fmt_float(SUPPORT_BOT_MAX_CHANCE))
                )
            field_office_min, field_office_max = self.field_office_data.get(zone, default_field_office_range(zone))
            if int(field_office_min) > int(field_office_max):
                problems.append("%s Field Office min is higher than max." % pretty_zone(zone))
            chance, max_count, revives, invasion_chance, boss_chance, boss_revives = self.v2_data.get(zone, [V2_DEFAULT_CHANCE, V2_DEFAULT_MAX, V2_DEFAULT_REVIVES, V2_DEFAULT_INVASION_CHANCE, V2_DEFAULT_BUILDING_BOSS_CHANCE, V2_DEFAULT_BUILDING_BOSS_REVIVES])
            if chance < 0 or chance > 100:
                problems.append("%s V2 street chance must be from 0 to 100." % pretty_zone(zone))
            if invasion_chance < 0 or invasion_chance > 100:
                problems.append("%s V2 invasion chance must be from 0 to 100." % pretty_zone(zone))
            if boss_chance < 0 or boss_chance > 100:
                problems.append("%s building boss V2 chance must be from 0 to 100." % pretty_zone(zone))
            if max_count < 0:
                problems.append("%s V2 max active cannot be negative." % pretty_zone(zone))
            if boss_revives < 0:
                problems.append("%s building boss V2 revives cannot be negative." % pretty_zone(zone))
            for table_name, table in (("exact normal", self.exact_data), ("exact V2.0", self.v2_exact_data)):
                for code, weight in table.get(zone, []):
                    allowed = ALL_NORMAL_SPAWN_CODES if table_name == "exact normal" else frozenset(COGS_BY_CODE)
                    if code != NORMAL_TOKEN and code not in allowed:
                        problems.append("%s has unknown %s cog code %s." % (pretty_zone(zone), table_name, code))
                    if int(weight) <= 0:
                        problems.append("%s has %s entry %s with non-positive weight." % (pretty_zone(zone), table_name, code))
        return problems

    def _save_files(self):
        if not self.data:
            messagebox.showerror(APP_TITLE, "Nothing is loaded.")
            return
        problems = self._validate_all_rows()
        if problems:
            shown = "\n".join(problems[:12])
            if len(problems) > 12:
                shown += "\n...and %s more." % (len(problems) - 12)
            if not messagebox.askyesno(APP_TITLE, "The table has possible problems:\n\n%s\n\nSave anyway?" % shown):
                return
        root = self.root_var.get().strip()
        config_path = os.path.join(root, CONFIG_REL_PATH)
        try:
            save_json_config(config_path, self.data, self.field_office_data, self.exact_data, self.v2_data, self.v2_exact_data, make_backup=self.backup_var.get())
            legacy_count = 0
        except Exception as exc:
            messagebox.showerror(APP_TITLE, "Save failed:\n%s" % exc)
            return
        if server_supports_field_office_config(root):
            if legacy_count:
                self.status_var.set("Saved JSON config and %s legacy Python file(s), including Support Bot and Field Office rules." % legacy_count)
            else:
                self.status_var.set("Saved JSON config with individual Cog/Support Bot rolls, V2.0 rolls, and Field Office rules.")
            messagebox.showinfo(APP_TITLE, "Saved successfully. Individual regular Cog and Support Bot weights, V2.0 Cog weights, Normal Cog Buildings, and Cog Field Offices are stored per street.")
        else:
            self.status_var.set("Saved separate Field Office values, but matching AI-server support was not detected.")
            messagebox.showwarning(
                APP_TITLE,
                "The editor saved the new fieldOffices values successfully, but this project does not appear to contain the matching AI-server loader yet. The controls are preserved in JSON, but will not change live Field Office spawns until the server-side patch is installed.",
            )


def main():
    return run_standalone(CogStreetSpawnEditor)


if __name__ == "__main__":
    main()
