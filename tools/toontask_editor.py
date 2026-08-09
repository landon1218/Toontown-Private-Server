#!/usr/bin/env python3
"""
Human-friendly ToonTask / Quest editor for Open Toontown style sources.

This tool edits the existing toontown/quest/Quests.py QuestDict, RewardDict,
and RequiredRewardTrackDict instead of introducing a new quest format. It is
intentionally conservative:
- it keeps the rest of Quests.py untouched,
- it makes timestamped backups before saving,
- it compiles the generated file before writing,
- it stores quest fields as real Python expressions so custom constants still work.
"""

from __future__ import annotations

import ast
import copy
import datetime as _dt
import os
import re
import shutil
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk
except Exception as exc:  # pragma: no cover - useful when launched from a broken Python install
    print("Tkinter could not be imported. Install a normal desktop Python build with tkinter.")
    raise

try:
    from editor_suite_common import EmbeddableEditorMixin, apply_toon_theme, run_standalone, TOON_COLORS
except ImportError:  # allow running from another working directory
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from editor_suite_common import EmbeddableEditorMixin, apply_toon_theme, run_standalone, TOON_COLORS

APP_TITLE = "ToonTask Quest Editor"
# NPC quest-choice movies serialize every quest ID as an unsigned 16-bit value.
# Keep custom quests above the stock content while remaining network-safe.
CUSTOM_QUEST_ID_MIN = 60000
MAX_QUEST_ID = 65535
# Reward history is also stored as uint16 in standard Toontown DC files. Keep
# generated reward IDs high enough to avoid classic content, but below 65536.
CUSTOM_REWARD_ID_MIN = 50000
MAX_REWARD_ID = 65535

QUEST_FIELDS = ("tier", "start", "task", "from_npc", "to_npc", "reward", "next", "dialog")
DIALOG_KEYS = [
    ("GREETING", "Greeting / first hello"),
    ("QUEST", "Quest offer text"),
    ("INCOMPLETE", "Incomplete text"),
    ("INCOMPLETE_PROGRESS", "Incomplete, talking to correct NPC"),
    ("INCOMPLETE_WRONG_NPC", "Incomplete, wrong NPC"),
    ("COMPLETE", "Complete / turn-in text"),
    ("LEAVING", "Leaving / goodbye text"),
]

START_PRESETS = [
    ("Start", "Starts a pickable task chain"),
    ("Cont", "Continuation step after another quest"),
    ("OBSOLETE", "Hidden/unused old quest"),
]

TIER_PRESETS = [
    # Toontown Central uses four separate progression tiers. Keep the exact
    # expressions visible so custom tasks land in the intended reward track.
    ("TT_TIER", "TTC opening task"),
    ("TT_TIER + 1", "TTC track-training start"),
    ("TT_TIER + 2", "TTC main task line"),
    ("TT_TIER + 3", "TTC track-training completion"),

    # Donald's Dock.
    ("DD_TIER", "Donald's Dock track-training start"),
    ("DD_TIER + 1", "Donald's Dock main task line"),
    ("DD_TIER + 2", "Donald's Dock track-training completion"),

    # Daisy Gardens has one combined progression tier in this source.
    ("DG_TIER", "Daisy Gardens main task line"),

    # Minnie's Melodyland.
    ("MM_TIER", "Minnie's Melodyland track-training start"),
    ("MM_TIER + 1", "Minnie's Melodyland main task line"),
    ("MM_TIER + 2", "Minnie's Melodyland track-training completion"),

    # The Brrrgh.
    ("BR_TIER", "The Brrrgh track-training start"),
    ("BR_TIER + 1", "The Brrrgh main task line"),
    ("BR_TIER + 2", "The Brrrgh track-training completion"),

    # Donald's Dreamland has four distinct sections in RequiredRewardTrackDict.
    ("DL_TIER", "Donald's Dreamland section 1"),
    ("DL_TIER + 1", "Donald's Dreamland section 2"),
    ("DL_TIER + 2", "Donald's Dreamland section 3"),
    ("DL_TIER + 3", "Donald's Dreamland section 4"),

    # Lawbot HQ task stages.
    ("LAWBOT_HQ_TIER", "Lawbot HQ stage 1"),
    ("LAWBOT_HQ_TIER + 1", "Lawbot HQ stage 2"),
    ("LAWBOT_HQ_TIER + 2", "Lawbot HQ stage 3"),
    ("LAWBOT_HQ_TIER + 3", "Lawbot HQ stage 4"),
    ("LAWBOT_HQ_TIER + 4", "Lawbot HQ stage 5"),
    ("LAWBOT_HQ_TIER + 5", "Lawbot HQ stage 6"),
    ("LAWBOT_HQ_TIER + 6", "Lawbot HQ stage 7"),
    ("LAWBOT_HQ_TIER + 7", "Lawbot HQ stage 8"),
    ("LAWBOT_HQ_TIER + 8", "Lawbot HQ stage 9"),
    ("LAWBOT_HQ_TIER + 9", "Lawbot HQ stage 10"),
    ("LAWBOT_HQ_TIER + 10", "Lawbot HQ stage 11"),
    ("LAWBOT_HQ_TIER + 11", "Lawbot HQ stage 12"),
    ("LAWBOT_HQ_TIER + 12", "Lawbot HQ stage 13"),
    ("LAWBOT_HQ_TIER + 13", "Lawbot HQ stage 14"),

    # Bossbot HQ task stages.
    ("BOSSBOT_HQ_TIER", "Bossbot HQ stage 1"),
    ("BOSSBOT_HQ_TIER + 1", "Bossbot HQ stage 2"),
    ("BOSSBOT_HQ_TIER + 2", "Bossbot HQ stage 3"),
    ("BOSSBOT_HQ_TIER + 3", "Bossbot HQ stage 4"),
    ("BOSSBOT_HQ_TIER + 4", "Bossbot HQ stage 5"),
    ("BOSSBOT_HQ_TIER + 5", "Bossbot HQ stage 6"),
    ("BOSSBOT_HQ_TIER + 6", "Bossbot HQ stage 7"),
    ("BOSSBOT_HQ_TIER + 7", "Bossbot HQ stage 8"),
    ("BOSSBOT_HQ_TIER + 8", "Bossbot HQ stage 9"),
    ("BOSSBOT_HQ_TIER + 9", "Bossbot HQ stage 10"),
    ("BOSSBOT_HQ_TIER + 10", "Bossbot HQ stage 11"),
    ("BOSSBOT_HQ_TIER + 11", "Bossbot HQ stage 12"),
    ("BOSSBOT_HQ_TIER + 12", "Bossbot HQ stage 13"),
    ("BOSSBOT_HQ_TIER + 13", "Bossbot HQ stage 14"),
    ("BOSSBOT_HQ_TIER + 14", "Bossbot HQ stage 15"),
    ("BOSSBOT_HQ_TIER + 15", "Bossbot HQ stage 16"),
    ("BOSSBOT_HQ_TIER + 16", "Bossbot HQ stage 17"),

    ("ELDER_TIER", "Elder / endgame rotation"),

    # Advanced fallback entries. The combo remains editable, so any custom
    # expression can still be typed even when it is not listed here.
    ("0", "Raw tier 0"),
    ("1", "Raw tier 1"),
    ("2", "Raw tier 2"),
    ("3", "Raw tier 3"),
    ("4", "Raw tier 4"),
    ("5", "Raw tier 5"),
    ("6", "Raw tier 6"),
    ("7", "Raw tier 7"),
    ("8", "Raw tier 8"),
    ("9", "Raw tier 9"),
    ("10", "Raw tier 10"),
    ("11", "Raw tier 11"),
    ("12", "Raw tier 12"),
    ("13", "Raw tier 13"),
    ("14", "Raw tier 14"),
    ("15", "Raw tier 15"),
    ("16", "Raw tier 16"),
    ("17", "Raw tier 17"),
    ("18", "Raw tier 18"),
    ("32", "Raw tier 32"),
    ("49", "Raw tier 49"),
]

NPC_PRESETS = [
    ("Any", "Any NPC"),
    ("Same", "Same NPC that gave the task"),
    ("ToonHQ", "Any Toon HQ officer"),
    ("ToonTailor", "Any tailor"),
]

NEXT_PRESETS = [
    ("NA", "No next step"),
]

REWARD_PRESETS = [
    ("NA", "No reward on this step"),
]

LOCATION_PRESETS = [
    ("Anywhere", "Anywhere"),
    ("ToontownGlobals.ToontownCentral", "Toontown Central"),
    ("ToontownGlobals.DonaldsDock", "Donald's Dock"),
    ("ToontownGlobals.DaisyGardens", "Daisy Gardens"),
    ("ToontownGlobals.MinniesMelodyland", "Minnie's Melodyland"),
    ("ToontownGlobals.TheBrrrgh", "The Brrrgh"),
    ("ToontownGlobals.DonaldsDreamland", "Donald's Dreamland"),
    ("ToontownGlobals.SellbotHQ", "Sellbot HQ"),
    ("ToontownGlobals.CashbotHQ", "Cashbot HQ"),
    ("ToontownGlobals.LawbotHQ", "Lawbot HQ"),
    ("ToontownGlobals.BossbotHQ", "Bossbot HQ"),
    ("ToontownGlobals.SellbotFactoryInt", "Sellbot Factory interior"),
    ("ToontownGlobals.CashbotMintIntA", "Cashbot Mint A"),
    ("ToontownGlobals.CashbotMintIntB", "Cashbot Mint B"),
    ("ToontownGlobals.CashbotMintIntC", "Cashbot Mint C"),
]

NPC_HOOD_LABELS = {
    1000: "Donald's Dock",
    2000: "Toontown Central",
    3000: "The Brrrgh",
    4000: "Minnie's Melodyland",
    5000: "Daisy Gardens",
    6000: "Outdoor Zone",
    8000: "Goofy Speedway",
    9000: "Donald's Dreamland",
    10000: "Bossbot HQ",
    11000: "Sellbot HQ",
    12000: "Cashbot HQ",
    13000: "Lawbot HQ",
    16000: "Estates",
}

COG_TYPE_PRESETS = [
    ("Any", "Any Cog"),
    ("'f'", "Flunky"),
    ("'p'", "Pencil Pusher"),
    ("'ym'", "Yesman"),
    ("'mm'", "Micromanager"),
    ("'ds'", "Downsizer"),
    ("'hh'", "Head Hunter"),
    ("'cr'", "Corporate Raider"),
    ("'tbc'", "The Big Cheese"),
    ("'bf'", "Bottom Feeder"),
    ("'b'", "Bloodsucker"),
    ("'dt'", "Double Talker"),
    ("'ac'", "Ambulance Chaser"),
    ("'bs'", "Back Stabber"),
    ("'sd'", "Spin Doctor"),
    ("'le'", "Legal Eagle"),
    ("'bw'", "Big Wig"),
    ("'sc'", "Short Change"),
    ("'pp'", "Penny Pincher"),
    ("'tw'", "Tightwad"),
    ("'bc'", "Bean Counter"),
    ("'nc'", "Number Cruncher"),
    ("'mb'", "Money Bags"),
    ("'ls'", "Loan Shark"),
    ("'rb'", "Robber Baron"),
    ("'cc'", "Cold Caller"),
    ("'tm'", "Telemarketer"),
    ("'nd'", "Name Dropper"),
    ("'gh'", "Glad Hander"),
    ("'ms'", "Mover & Shaker"),
    ("'tf'", "Two-Face"),
    ("'m'", "The Mingler"),
    ("'mh'", "Mr. Hollywood"),
]

COG_TRACK_PRESETS = [
    ("Any", "Any department"),
    ("'c'", "Bossbot"),
    ("'l'", "Lawbot"),
    ("'m'", "Cashbot"),
    ("'s'", "Sellbot"),
]

HOLDER_TYPE_PRESETS = [
    ("'type'", "Specific Cog type"),
    ("'level'", "Cog level"),
    ("'track'", "Cog department"),
]

HOLDER_PRESETS = [("Any", "Any Cog"), ("AnyFish", "Any fish")] + COG_TYPE_PRESETS[1:] + COG_TRACK_PRESETS[1:]

GAG_TRACK_PRESETS = [
    ("ToontownBattleGlobals.HEAL_TRACK", "Toon-Up"),
    ("ToontownBattleGlobals.TRAP_TRACK", "Trap"),
    ("ToontownBattleGlobals.LURE_TRACK", "Lure"),
    ("ToontownBattleGlobals.SOUND_TRACK", "Sound"),
    ("ToontownBattleGlobals.THROW_TRACK", "Throw"),
    ("ToontownBattleGlobals.SQUIRT_TRACK", "Squirt"),
    ("ToontownBattleGlobals.DROP_TRACK", "Drop"),
    ("ToontownBattleGlobals.HAMMER_TRACK", "Hammer"),
    ("ToontownBattleGlobals.MAGIC_TRACK", "Magic"),
    ("ToontownBattleGlobals.BOOM_TRACK", "Boom"),
    ("0", "Track index 0"),
    ("1", "Track index 1"),
    ("2", "Track index 2"),
    ("3", "Track index 3"),
    ("4", "Track index 4"),
    ("5", "Track index 5"),
    ("6", "Track index 6"),
    ("7", "Track index 7"),
    ("8", "Track index 8"),
    ("9", "Track index 9"),
]

TRACK_CHOICE_PRESETS = GAG_TRACK_PRESETS

NEWBIE_LAFF_PRESETS = [
    ("NEWBIE_HP", "Toontown Central newbie laff"),
    ("SELLBOT_HQ_NEWBIE_HP", "Sellbot HQ newbie laff"),
    ("CASHBOT_HQ_NEWBIE_HP", "Cashbot HQ newbie laff"),
]

FISH_LOCATION_PRESETS = [
    ("Anywhere", "Any playground"),
    ("ToontownGlobals.ToontownCentral", "Toontown Central"),
    ("ToontownGlobals.DonaldsDock", "Donald's Dock"),
    ("ToontownGlobals.DaisyGardens", "Daisy Gardens"),
    ("ToontownGlobals.MinniesMelodyland", "Minnie's Melodyland"),
    ("ToontownGlobals.TheBrrrgh", "The Brrrgh"),
    ("ToontownGlobals.DonaldsDreamland", "Donald's Dreamland"),
]

FISH_TYPE_PRESETS = [
    ("AnyFish", "Any fish species"),
]

# Field tuple: (internal_name, user_label, kind, default_expression)
TASK_SCHEMAS: Dict[str, List[Tuple[str, str, str, str]]] = {
    "CogQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many cogs", "int", "1"), ("cog_type", "Cog type", "cog_type", "Any")],
    "CogNewbieQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many cogs", "int", "1"), ("cog_type", "Cog type", "cog_type", "Any"), ("newbie_laff", "Newbie max laff", "newbie", "NEWBIE_HP")],
    "CogTrackQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many cogs", "int", "1"), ("track", "Cog department", "cog_track", "'s'")],
    "CogLevelQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many cogs", "int", "1"), ("level", "Minimum Cog level", "level", "1")],
    "SkelecogQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many skelecogs", "int", "1")],
    "SkelecogNewbieQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many skelecogs", "int", "1"), ("newbie_laff", "Newbie max laff", "newbie", "SELLBOT_HQ_NEWBIE_HP")],
    "SkelecogTrackQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many skelecogs", "int", "1"), ("track", "Cog department", "cog_track", "'s'")],
    "SkelecogLevelQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many skelecogs", "int", "1"), ("level", "Minimum Cog level", "level", "1")],
    "SkeleReviveQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many Version 2.0 Cogs", "int", "1")],
    "V2CogQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many Version 2.0 Cogs", "int", "1")],
    "V2CogTrackQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many Version 2.0 Cogs", "int", "1"), ("track", "Cog department", "cog_track", "'s'")],
    "V2CogLevelQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many Version 2.0 Cogs", "int", "1"), ("level", "Minimum Cog level", "level", "1")],
    "FishQuest": [("location", "Playground", "fish_location", "ToontownGlobals.ToontownCentral"), ("count", "How many fish", "int", "1"), ("fish_type", "Fish species", "fish_type", "AnyFish")],
    "ForemanQuest": [("location", "Where", "location", "ToontownGlobals.SellbotHQ"), ("count", "How many foremen", "int", "1")],
    "ForemanNewbieQuest": [("location", "Where", "location", "ToontownGlobals.SellbotHQ"), ("count", "How many foremen", "int", "1"), ("newbie_laff", "Newbie max laff", "newbie", "SELLBOT_HQ_NEWBIE_HP")],
    "VPQuest": [("location", "Where", "location", "ToontownGlobals.SellbotHQ"), ("count", "How many VPs", "int", "1")],
    "VPNewbieQuest": [("location", "Where", "location", "ToontownGlobals.SellbotHQ"), ("count", "How many VPs", "int", "1"), ("newbie_laff", "Newbie max laff", "newbie", "SELLBOT_HQ_NEWBIE_HP")],
    "SupervisorQuest": [("location", "Where", "location", "ToontownGlobals.CashbotHQ"), ("count", "How many supervisors", "int", "1")],
    "SupervisorNewbieQuest": [("location", "Where", "location", "ToontownGlobals.CashbotHQ"), ("count", "How many supervisors", "int", "1"), ("newbie_laff", "Newbie max laff", "newbie", "CASHBOT_HQ_NEWBIE_HP")],
    "CFOQuest": [("location", "Where", "location", "ToontownGlobals.CashbotHQ"), ("count", "How many CFOs", "int", "1")],
    "CFONewbieQuest": [("location", "Where", "location", "ToontownGlobals.CashbotHQ"), ("count", "How many CFOs", "int", "1"), ("newbie_laff", "Newbie max laff", "newbie", "CASHBOT_HQ_NEWBIE_HP")],
    "RescueQuest": [("location", "Where", "location", "ToontownGlobals.SellbotHQ"), ("count", "Toons to rescue", "int", "1")],
    "RescueNewbieQuest": [("location", "Where", "location", "ToontownGlobals.SellbotHQ"), ("count", "Toons to rescue", "int", "1"), ("newbie_laff", "Newbie max laff", "newbie", "SELLBOT_HQ_NEWBIE_HP")],
    "BuildingQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many buildings", "int", "1"), ("track", "Building department", "cog_track", "Any"), ("floors", "Minimum floors", "floors", "1")],
    "BuildingNewbieQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many buildings", "int", "1"), ("track", "Building department", "cog_track", "Any"), ("floors", "Minimum floors", "floors", "1"), ("newbie_laff", "Newbie max laff", "newbie", "NEWBIE_HP")],
    "FactoryQuest": [("location", "Where", "location", "ToontownGlobals.SellbotHQ"), ("count", "How many factories", "int", "1")],
    "FactoryNewbieQuest": [("location", "Where", "location", "ToontownGlobals.SellbotHQ"), ("count", "How many factories", "int", "1"), ("newbie_laff", "Newbie max laff", "newbie", "SELLBOT_HQ_NEWBIE_HP")],
    "MintQuest": [("location", "Where", "location", "ToontownGlobals.CashbotMintIntA"), ("count", "How many mints", "int", "1")],
    "MintNewbieQuest": [("location", "Where", "location", "ToontownGlobals.CashbotMintIntA"), ("count", "How many mints", "int", "1"), ("newbie_laff", "Newbie max laff", "newbie", "CASHBOT_HQ_NEWBIE_HP")],
    "CogPartQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many Cog disguise parts", "int", "1")],
    "CogPartNewbieQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many Cog disguise parts", "int", "1"), ("newbie_laff", "Newbie max laff", "newbie", "SELLBOT_HQ_NEWBIE_HP")],
    "DeliverGagQuest": [("count", "How many gags", "int", "1"), ("gag_track", "Gag track", "gag_track", "ToontownBattleGlobals.THROW_TRACK"), ("gag_level", "Gag level index", "gag_level", "0")],
    "DeliverItemQuest": [("item", "Item ID", "item", "1")],
    "VisitQuest": [],
    "RecoverItemQuest": [("location", "Where", "location", "Anywhere"), ("count", "How many items", "int", "1"), ("item", "Item ID", "item", "1"), ("chance", "Recover chance %", "chance", "VeryEasy"), ("holder", "Drops from", "holder", "Any"), ("holder_type", "Drop-holder type", "holder_type", "'type'")],
    "TrackChoiceQuest": [("track_a", "Choice A", "track_choice", "ToontownBattleGlobals.SOUND_TRACK"), ("track_b", "Choice B", "track_choice", "ToontownBattleGlobals.HEAL_TRACK")],
    "FriendQuest": [],
    "FriendNewbieQuest": [("newbie_laff", "Newbie max laff", "newbie", "NEWBIE_HP")],
    "TrolleyQuest": [],
    "MailboxQuest": [],
    "PhoneQuest": [],
    "MinigameNewbieQuest": [("count", "How many trolley games", "int", "1"), ("newbie_laff", "Newbie max laff", "newbie", "NEWBIE_HP")],
}

TASK_CLASS_LABELS = {
    "CogQuest": "Defeat specific Cogs",
    "CogTrackQuest": "Defeat Cogs by department",
    "CogLevelQuest": "Defeat Cogs by minimum level",
    "SkelecogQuest": "Defeat Skelecogs",
    "SkelecogTrackQuest": "Defeat Skelecogs by department",
    "SkelecogLevelQuest": "Defeat Skelecogs by minimum level",
    "SkeleReviveQuest": "Legacy Version 2.0 Cog objective",
    "V2CogQuest": "Defeat Version 2.0 Cogs",
    "V2CogTrackQuest": "Defeat Version 2.0 Cogs by department",
    "V2CogLevelQuest": "Defeat Version 2.0 Cogs by minimum level",
    "FishQuest": "Catch a fish species at a location",
    "VisitQuest": "Visit or talk to an NPC",
    "RecoverItemQuest": "Recover items from Cogs or fishing",
}

REWARD_CLASS_PRESETS = [
    ("MaxHpReward", "+ max laff"),
    ("MoneyReward", "Jellybeans"),
    ("MaxMoneyReward", "Jellybean jar max"),
    ("MaxGagCarryReward", "Gag carry max"),
    ("MaxQuestCarryReward", "Task carry slots"),
    ("TeleportReward", "Teleport access"),
    ("TrackTrainingReward", "Unlock track training"),
    ("TrackProgressReward", "Track training progress"),
    ("TrackCompleteReward", "Complete gag track"),
    ("ClothingTicketReward", "Clothing ticket"),
    ("TIPClothingTicketReward", "TIP clothing ticket"),
    ("CheesyEffectReward", "Cheesy effect"),
    ("CogSuitPartReward", "Cog suit disguise part"),
    ("ForFunGagExpReward", "For-fun gag XP"),
    ("ForFunRestockReward", "For-fun restock"),
    ("ForFunGagExpBoostReward", "Gag XP boost event"),
    ("ForFunJellybeanBoostReward", "Jellybean boost event"),
    ("ForFunRerollTicketReward", "Reroll ticket"),
]

PERCENT_PRESETS = [
    ("VeryEasy", "100% base"),
    ("Easy", "75% base"),
    ("Medium", "50% base"),
    ("Hard", "25% base"),
    ("VeryHard", "20% base"),
    ("100", "100%"),
    ("75", "75%"),
    ("50", "50%"),
    ("25", "25%"),
    ("20", "20%"),
    ("10", "10%"),
]

FIELD_PRESETS = {
    "tier": TIER_PRESETS,
    "start": START_PRESETS,
    "npc": NPC_PRESETS,
    "next": NEXT_PRESETS,
    "reward": REWARD_PRESETS,
    "location": LOCATION_PRESETS,
    "cog_type": COG_TYPE_PRESETS,
    "cog_track": COG_TRACK_PRESETS,
    "holder_type": HOLDER_TYPE_PRESETS,
    "holder": HOLDER_PRESETS,
    "gag_track": GAG_TRACK_PRESETS,
    "track_choice": TRACK_CHOICE_PRESETS,
    "newbie": NEWBIE_LAFF_PRESETS,
    "fish_location": FISH_LOCATION_PRESETS,
    "fish_type": FISH_TYPE_PRESETS,
    "chance": PERCENT_PRESETS,
    "reward_class": REWARD_CLASS_PRESETS,
}

FRIENDLY_EXPR: Dict[str, str] = {}
for _items in [TIER_PRESETS, START_PRESETS, NPC_PRESETS, NEXT_PRESETS, REWARD_PRESETS, LOCATION_PRESETS, COG_TYPE_PRESETS, COG_TRACK_PRESETS, HOLDER_TYPE_PRESETS, HOLDER_PRESETS, GAG_TRACK_PRESETS, TRACK_CHOICE_PRESETS, NEWBIE_LAFF_PRESETS, FISH_LOCATION_PRESETS, FISH_TYPE_PRESETS, PERCENT_PRESETS, REWARD_CLASS_PRESETS]:
    for _expr, _label in _items:
        FRIENDLY_EXPR.setdefault(_expr, _label)


def extract_expr(value: str) -> str:
    """Convert a displayed combo string back to the real Python expression."""
    value = (value or "").strip()
    if "  —  " in value:
        value = value.split("  —  ", 1)[0].strip()
    return value


def labeled(expr: str, label: Optional[str] = None) -> str:
    expr = str(expr).strip()
    if label is None and re.fullmatch(r"\d+", expr):
        # Plain numbers must not pick up unrelated labels (e.g. 'Raw tier 1' on a count of 1).
        return expr
    label = label if label is not None else FRIENDLY_EXPR.get(expr)
    if label:
        return f"{expr}  —  {label}"
    return expr


def preset_values(kind: str, existing: Optional[Iterable[str]] = None) -> List[str]:
    values: List[str] = []
    seen = set()
    for expr, label in FIELD_PRESETS.get(kind, []):
        val = labeled(expr, label)
        values.append(val)
        seen.add(expr)
    if existing:
        for expr in existing:
            if not expr or expr in seen:
                continue
            values.append(labeled(expr))
            seen.add(expr)
    return values


def friendly(expr: str, extra: Optional[Dict[str, str]] = None) -> str:
    expr = str(expr).strip()
    if extra and expr in extra:
        return extra[expr]
    if expr in FRIENDLY_EXPR:
        return FRIENDLY_EXPR[expr]
    if re.fullmatch(r"\d+", expr):
        return expr
    try:
        value = ast.literal_eval(expr)
        if isinstance(value, str):
            return value
    except Exception:
        pass
    return expr


# Context-specific name lookups. The global FRIENDLY_EXPR table has collisions
# (e.g. 'm' is both The Mingler and the Cashbot track), so summaries use these.
COG_TYPE_NAMES = {expr: label for expr, label in COG_TYPE_PRESETS[1:]}
COG_TRACK_NAMES = {"'c'": "Bossbot", "'l'": "Lawbot", "'m'": "Cashbot", "'s'": "Sellbot"}
LOCATION_NAMES = dict(LOCATION_PRESETS)
CHANCE_NAMES = {
    "VeryEasy": "very easy to find",
    "Easy": "easy to find",
    "Medium": "medium difficulty",
    "Hard": "hard to find",
    "VeryHard": "very hard to find",
}
# Track index fallbacks (ToontownBattleGlobals is parsed at load time too).
TRACK_INDEX_NAMES = ["Toon-Up", "Trap", "Lure", "Sound", "Throw", "Squirt", "Drop", "Hammer", "Magic", "Boom"]


def _split_camel(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)


def location_label(expr: str) -> str:
    expr = extract_expr(expr or "Anywhere")
    if expr in LOCATION_NAMES:
        return LOCATION_NAMES[expr]
    if "." in expr:
        return _split_camel(expr.split(".")[-1])
    if re.fullmatch(r"\d+", expr):
        return f"zone {expr}"
    return friendly(expr)


def location_phrase(expr: str) -> str:
    e = extract_expr(expr or "Anywhere")
    if e in ("", "Anywhere"):
        return "anywhere"
    return f"in {location_label(e)}"


def track_label(expr: str) -> str:
    """Friendly name for a gag-track expression like ToontownBattleGlobals.THROW_TRACK or 4."""
    e = extract_expr(expr)
    for preset_expr, label in GAG_TRACK_PRESETS:
        if e == preset_expr and not re.fullmatch(r"\d+", preset_expr):
            return label
    idx = int_from_expr(e)
    if idx is not None and 0 <= idx < len(TRACK_INDEX_NAMES):
        return TRACK_INDEX_NAMES[idx]
    if e.endswith("_TRACK"):
        base = e.split(".")[-1][: -len("_TRACK")]
        return base.replace("_", " ").title()
    return friendly(e)


def track_index(expr: str, track_indexes: Optional[Dict[str, int]] = None) -> Optional[int]:
    e = extract_expr(expr)
    idx = int_from_expr(e)
    if idx is not None:
        return idx
    name = e.split(".")[-1]
    if track_indexes and name in track_indexes:
        return track_indexes[name]
    builtin = {"HEAL_TRACK": 0, "TRAP_TRACK": 1, "LURE_TRACK": 2, "SOUND_TRACK": 3, "THROW_TRACK": 4, "SQUIRT_TRACK": 5, "DROP_TRACK": 6, "HAMMER_TRACK": 7, "MAGIC_TRACK": 8, "BOOM_TRACK": 9}
    return builtin.get(name)


def chance_phrase(expr: str) -> str:
    e = extract_expr(expr)
    if e in CHANCE_NAMES:
        return CHANCE_NAMES[e]
    if re.fullmatch(r"\d+", e):
        return f"{e}% drop chance"
    return e


def cog_phrase(count_expr: str, cog_type_expr: str = "Any") -> str:
    """'3 Flunky Cogs', '1 Cog', '4 Sellbot Cogs' style phrases."""
    e = extract_expr(cog_type_expr)
    n = int_from_expr(count_expr)
    word = "Cog" if n == 1 else "Cogs"
    if e in ("", "Any"):
        return f"{count_expr} {word}"
    name = COG_TYPE_NAMES.get(e) or COG_TRACK_NAMES.get(e) or friendly(e)
    return f"{count_expr} {name} {word}"


def holder_phrase(holder_expr: str, holder_type_expr: str = "'type'") -> str:
    h = extract_expr(holder_expr)
    ht = extract_expr(holder_type_expr)
    if h == "AnyFish":
        return "fishing"
    if h in ("", "Any"):
        return "any Cog"
    if ht == "'track'" or h in COG_TRACK_NAMES:
        return f"{COG_TRACK_NAMES.get(h, friendly(h))} Cogs"
    if ht == "'level'":
        return f"level {h}+ Cogs"
    return f"{COG_TYPE_NAMES.get(h, friendly(h))} Cogs"


def counted(count_expr: str, singular: str, plural: Optional[str] = None) -> str:
    n = int_from_expr(count_expr)
    word = singular if n == 1 else (plural or singular + "s")
    return f"{count_expr} {word}"


def is_int_expr(expr: str) -> bool:
    try:
        node = ast.parse(str(expr).strip(), mode="eval").body
        return isinstance(node, ast.Constant) and isinstance(node.value, int)
    except Exception:
        return False


def int_from_expr(expr: str) -> Optional[int]:
    try:
        node = ast.parse(str(expr).strip(), mode="eval").body
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return int(node.value)
    except Exception:
        pass
    return None


def ensure_expr(expr: str, field_name: str) -> Optional[str]:
    expr = extract_expr(expr)
    if not expr:
        return f"{field_name}: expression is empty"
    try:
        ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        return f"{field_name}: invalid Python expression {expr!r}: {exc}"
    return None


def src(node: ast.AST, text: str) -> str:
    # ast.get_source_segment() repeatedly splits/scans large files and becomes very slow
    # on Quests.py. ast.unparse is much faster here and keeps valid Python expressions.
    return ast.unparse(node).strip()


def one_line(text: str, limit: int = 90) -> str:
    text = " ".join(str(text).split())
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text


def format_string_literal(value: str) -> str:
    return repr(value)


def expr_tuple(class_name: str, args: Sequence[str], indent: str = "       ") -> str:
    args = [extract_expr(a) for a in args]
    if not args:
        return f"({class_name},)"
    lines = [f"({class_name},"]
    for i, arg in enumerate(args):
        comma = "," if i < len(args) - 1 else ""
        lines.append(f"{indent}{arg}{comma}")
    lines[-1] += ")"
    return "\n".join(lines)


def find_named_assignment(module: ast.Module, name: str) -> Optional[ast.Assign]:
    for node in module.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return node
    return None


def replace_statement(text: str, node: ast.AST, replacement: str) -> str:
    lines = text.splitlines(True)
    start = node.lineno - 1
    end = node.end_lineno
    if not replacement.endswith("\n"):
        replacement += "\n"
    return "".join(lines[:start]) + replacement + "".join(lines[end:])


@dataclass
class QuestEntry:
    quest_id: int
    tier: str
    start: str
    task_class: str
    task_args: List[str] = field(default_factory=list)
    from_npc: str = "Any"
    to_npc: str = "ToonHQ"
    reward: str = "NA"
    next_quest: str = "NA"
    dialog: str = "DefaultDialog"

    def clone(self, new_id: int) -> "QuestEntry":
        cloned = copy.deepcopy(self)
        cloned.quest_id = new_id
        return cloned

    def task_expr(self) -> str:
        return expr_tuple(self.task_class, self.task_args, indent="        ")

    def summary(
        self,
        npc_names: Optional[Dict[int, str]] = None,
        item_names: Optional[Dict[int, Tuple[str, str, str]]] = None,
        gag_names: Optional[List[List[str]]] = None,
        track_indexes: Optional[Dict[str, int]] = None,
    ) -> str:
        schema = TASK_SCHEMAS.get(self.task_class, [])
        labels = {name: arg for (name, _label, _kind, _default), arg in zip(schema, self.task_args)}
        count = labels.get("count") or labels.get("num") or "1"
        where = location_phrase(labels.get("location", "Anywhere"))
        newbie = " (helping newbie Toons)" if "Newbie" in self.task_class else ""

        def item_text(item_expr: str, item_count: Optional[str] = None) -> str:
            iid = int_from_expr(extract_expr(item_expr or ""))
            if item_names and iid in item_names:
                singular, plural, article = item_names[iid]
                n = int_from_expr(item_count) if item_count else 1
                if n == 1:
                    return f"{article}{singular}" if article else singular
                return f"{item_count} {plural or singular}"
            base = f"item #{item_expr}"
            return f"{item_count} of {base}" if item_count and int_from_expr(item_count) != 1 else base

        if self.task_class in ("CogQuest", "CogNewbieQuest"):
            return f"Defeat {cog_phrase(count, labels.get('cog_type', 'Any'))} {where}{newbie}"
        if self.task_class in ("CogTrackQuest", "SkelecogTrackQuest"):
            dept = COG_TRACK_NAMES.get(extract_expr(labels.get("track", "Any")), "")
            kind = "Skelecogs" if "Skelecog" in self.task_class else "Cogs"
            return f"Defeat {count} {dept} {kind} {where}".replace("  ", " ")
        if self.task_class in ("CogLevelQuest", "SkelecogLevelQuest"):
            kind = "Skelecogs" if "Skelecog" in self.task_class else "Cogs"
            return f"Defeat {count} level {labels.get('level', '?')}+ {kind} {where}"
        if self.task_class in ("SkelecogQuest", "SkelecogNewbieQuest"):
            return f"Defeat {counted(count, 'Skelecog')} {where}{newbie}"
        if self.task_class in ("SkeleReviveQuest", "V2CogQuest"):
            return f"Defeat {counted(count, 'Version 2.0 Cog')} {where}"
        if self.task_class == "V2CogTrackQuest":
            dept = COG_TRACK_NAMES.get(extract_expr(labels.get("track", "Any")), "")
            return f"Defeat {count} {dept} Version 2.0 Cogs {where}".replace("  ", " ")
        if self.task_class == "V2CogLevelQuest":
            return f"Defeat {count} level {labels.get('level', '?')}+ Version 2.0 Cogs {where}"
        if self.task_class == "FishQuest":
            fish_expr = extract_expr(labels.get("fish_type", "AnyFish"))
            fish_name = "fish" if fish_expr == "AnyFish" else fish_expr
            return f"Catch {count} {fish_name} {where}"
        if self.task_class in ("BuildingQuest", "BuildingNewbieQuest"):
            dept = extract_expr(labels.get("track", "Any"))
            dept_name = "" if dept in ("Any", "") else COG_TRACK_NAMES.get(dept, friendly(dept)) + " "
            floors = extract_expr(labels.get("floors", "1"))
            floors_text = f" ({floors}+ floors)" if int_from_expr(floors) not in (None, 0, 1) else ""
            return f"Take back {counted(count, dept_name + 'Cog building')}{floors_text} {where}{newbie}"
        if self.task_class in ("FactoryQuest", "FactoryNewbieQuest"):
            return f"Complete {counted(count, 'factory run')} {where}{newbie}"
        if self.task_class in ("MintQuest", "MintNewbieQuest"):
            return f"Complete {counted(count, 'mint run')} {where}{newbie}"
        if self.task_class == "RecoverItemQuest":
            holder = holder_phrase(labels.get("holder", "Any"), labels.get("holder_type", "'type'"))
            return f"Recover {item_text(labels.get('item', '?'), count)} from {holder} {where} ({chance_phrase(labels.get('chance', 'VeryEasy'))})"
        if self.task_class == "DeliverItemQuest":
            return f"Deliver {item_text(labels.get('item', '?'))}"
        if self.task_class == "DeliverGagQuest":
            t = track_index(labels.get("gag_track", ""), track_indexes)
            lvl = int_from_expr(labels.get("gag_level", ""))
            if gag_names and t is not None and lvl is not None and 0 <= t < len(gag_names) and 0 <= lvl < len(gag_names[t]):
                return f"Deliver {count} {gag_names[t][lvl]} gag(s)"
            return f"Deliver {count} {track_label(labels.get('gag_track', ''))} gag(s) (slot {labels.get('gag_level', '?')})"
        if self.task_class == "VisitQuest":
            return "Just visit / talk to the target NPC"
        if self.task_class == "TrackChoiceQuest":
            return f"Choose a new gag track: {track_label(labels.get('track_a', ''))} or {track_label(labels.get('track_b', ''))}"
        if self.task_class in ("FriendQuest", "FriendNewbieQuest"):
            return f"Make a friend{newbie}"
        if self.task_class == "TrolleyQuest":
            return "Ride the trolley"
        if self.task_class == "MailboxQuest":
            return "Check your mailbox at your estate"
        if self.task_class == "PhoneQuest":
            return "Use the phone to call Clarabelle"
        if self.task_class == "MinigameNewbieQuest":
            return f"Play {counted(count, 'trolley game')} with newbie Toons"
        if self.task_class in ("ForemanQuest", "ForemanNewbieQuest"):
            return f"Defeat {counted(count, 'Factory Foreman', 'Factory Foremen')} {where}{newbie}"
        if self.task_class in ("VPQuest", "VPNewbieQuest"):
            return f"Defeat {counted(count, 'Sellbot VP')} {where}{newbie}"
        if self.task_class in ("SupervisorQuest", "SupervisorNewbieQuest"):
            return f"Defeat {counted(count, 'Mint Supervisor')} {where}{newbie}"
        if self.task_class in ("CFOQuest", "CFONewbieQuest"):
            return f"Defeat {counted(count, 'Cashbot CFO')} {where}{newbie}"
        if self.task_class in ("RescueQuest", "RescueNewbieQuest"):
            return f"Rescue {counted(count, 'Toon')} from the Sellbot VP{newbie}"
        if self.task_class in ("CogPartQuest", "CogPartNewbieQuest"):
            return f"Recover {counted(count, 'Cog disguise part')} {where}{newbie}"
        return f"{self.task_class}({', '.join(self.task_args)})"


@dataclass
class RewardEntry:
    reward_id: int
    reward_class: str
    args: List[str] = field(default_factory=list)

    def clone(self, new_id: int) -> "RewardEntry":
        cloned = copy.deepcopy(self)
        cloned.reward_id = new_id
        return cloned

    def summary(self) -> str:
        if self.reward_class == "MaxHpReward" and self.args:
            return f"+{self.args[0]} max laff"
        if self.reward_class == "MoneyReward" and self.args:
            return f"{self.args[0]} jellybeans"
        if self.reward_class == "MaxMoneyReward" and self.args:
            return f"Jellybean jar holds {self.args[0]}"
        if self.reward_class == "MaxGagCarryReward" and self.args:
            return f"Carry {self.args[0]} gags"
        if self.reward_class == "MaxQuestCarryReward" and self.args:
            return f"Carry {self.args[0]} ToonTasks"
        if self.reward_class == "TeleportReward" and self.args:
            return f"Teleport access to {location_label(self.args[0])}"
        if self.reward_class == "TrackTrainingReward":
            if self.args and extract_expr(self.args[0]) not in ("", "None"):
                return f"Start training the {track_label(self.args[0])} gag track"
            return "Start gag track training (Toon's choice)"
        if self.reward_class == "TrackProgressReward" and len(self.args) >= 2:
            track = extract_expr(self.args[0])
            name = "Chosen gag track" if track in ("None", "") else track_label(track)
            return f"{name} training progress ({self.args[1]}/16)"
        if self.reward_class == "TrackCompleteReward":
            if self.args and extract_expr(self.args[0]) not in ("", "None"):
                return f"Complete the {track_label(self.args[0])} gag track"
            return "Complete gag track training"
        if self.reward_class == "CogSuitPartReward" and len(self.args) >= 2:
            dept = COG_TRACK_NAMES.get(extract_expr(self.args[0]), friendly(self.args[0]))
            return f"{dept} Cog disguise part"
        if self.reward_class == "ClothingTicketReward":
            return "Clothing ticket (new outfit at the tailor)"
        if self.reward_class == "TIPClothingTicketReward":
            return "Clothing ticket (Toon Island Party)"
        if self.reward_class == "CheesyEffectReward" and self.args:
            effect = extract_expr(self.args[0])
            if "." in effect:
                effect = effect.split(".")[-1]
            if effect.startswith("CE"):
                effect = _split_camel(effect[2:])
            return f"Cheesy effect: {effect}"
        label = FRIENDLY_EXPR.get(self.reward_class)
        if label:
            return f"{label} {' '.join(self.args)}".strip()
        return f"{self.reward_class}({', '.join(self.args)})"


class QuestSource:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.quest_path = self.root / "toontown" / "quest" / "Quests.py"
        self.localizer_path = self.root / "toontown" / "toonbase" / "TTLocalizerEnglish.py"
        self.npc_path = self.root / "toontown" / "toon" / "NPCToons.py"
        self.fish_globals_path = self.root / "toontown" / "fishing" / "FishGlobals.py"
        self.toontown_globals_path = self.root / "toontown" / "toonbase" / "ToontownGlobals.py"
        self.battle_globals_path = self.root / "toontown" / "toonbase" / "ToontownBattleGlobals.py"
        self.text = ""
        self.quest_node: Optional[ast.Assign] = None
        self.reward_node: Optional[ast.Assign] = None
        self.required_reward_node: Optional[ast.Assign] = None
        self.quests: Dict[int, QuestEntry] = {}
        self.rewards: Dict[int, RewardEntry] = {}
        # Exact tier expression -> ordered required reward IDs. Keeping this in
        # the editor lets custom rewards become real progression rewards without
        # requiring a manual edit to RequiredRewardTrackDict.
        self.required_reward_tracks: Dict[str, List[str]] = {}
        self.npc_names: Dict[int, str] = {}
        self.npc_zones: Dict[int, int] = {}
        self.fish_types: List[Tuple[str, str]] = []
        self.fish_type_names: Dict[str, str] = {}
        self.fish_zones: Dict[str, set] = {}
        self.hood_children: Dict[str, set] = {}
        self.item_names: Dict[int, Tuple[str, str, str]] = {}
        self.gag_names: List[List[str]] = []
        self.track_indexes: Dict[str, int] = {}
        self.unique_locations: List[str] = []
        self.optional_reward_ids: set = set()
        self.load()

    def load(self) -> None:
        if not self.quest_path.exists():
            raise FileNotFoundError(f"Could not find {self.quest_path}")
        self.text = self.quest_path.read_text(encoding="utf-8")
        module = ast.parse(self.text)
        self.quest_node = find_named_assignment(module, "QuestDict")
        self.reward_node = find_named_assignment(module, "RewardDict")
        self.required_reward_node = find_named_assignment(module, "RequiredRewardTrackDict")
        if self.quest_node is None:
            raise ValueError("QuestDict assignment was not found in Quests.py")
        if self.reward_node is None:
            raise ValueError("RewardDict assignment was not found in Quests.py")
        if self.required_reward_node is None:
            raise ValueError("RequiredRewardTrackDict assignment was not found in Quests.py")
        self.quests = self._parse_quest_dict(self.quest_node)
        self.rewards = self._parse_reward_dict(self.reward_node)
        self.required_reward_tracks = self._parse_required_reward_tracks(self.required_reward_node)
        self.npc_names = self._load_npc_names()
        self.npc_zones = self._load_npc_zones()
        self.fish_types = self._load_fish_types()
        self.fish_type_names = dict(self.fish_types)
        self.fish_zones = self._load_fish_zones()
        self.hood_children = self._load_hood_children()
        self.item_names = self._load_item_names()
        self.gag_names = self._load_gag_names()
        self.track_indexes = self._load_track_indexes()
        self.optional_reward_ids = self._load_optional_reward_ids()
        self.unique_locations = sorted({arg for q in self.quests.values() for arg in q.task_args if "ToontownGlobals." in arg} | {e for e, _ in LOCATION_PRESETS})

    def _parse_quest_dict(self, assign: ast.Assign) -> Dict[int, QuestEntry]:
        if not isinstance(assign.value, ast.Dict):
            raise ValueError("QuestDict is not a literal dictionary assignment")
        quests: Dict[int, QuestEntry] = {}
        for key_node, value_node in zip(assign.value.keys, assign.value.values):
            if key_node is None:
                continue
            key_value = int_from_expr(src(key_node, self.text))
            if key_value is None:
                continue
            if not isinstance(value_node, ast.Tuple) or len(value_node.elts) < 8:
                continue
            fields = [src(e, self.text) for e in value_node.elts[:8]]
            task_node = value_node.elts[2]
            task_class = "VisitQuest"
            task_args: List[str] = []
            if isinstance(task_node, ast.Tuple) and task_node.elts:
                task_class = src(task_node.elts[0], self.text)
                task_args = [src(e, self.text) for e in task_node.elts[1:]]
            quests[key_value] = QuestEntry(
                quest_id=key_value,
                tier=fields[0],
                start=fields[1],
                task_class=task_class,
                task_args=task_args,
                from_npc=fields[3],
                to_npc=fields[4],
                reward=fields[5],
                next_quest=fields[6],
                dialog=fields[7],
            )
        return quests

    def _parse_reward_dict(self, assign: ast.Assign) -> Dict[int, RewardEntry]:
        rewards: Dict[int, RewardEntry] = {}
        if not isinstance(assign.value, ast.Dict):
            return rewards
        for key_node, value_node in zip(assign.value.keys, assign.value.values):
            if key_node is None:
                continue
            reward_id = int_from_expr(src(key_node, self.text))
            if reward_id is None:
                continue
            if not isinstance(value_node, ast.Tuple) or not value_node.elts:
                continue
            reward_class = src(value_node.elts[0], self.text)
            args = [src(e, self.text) for e in value_node.elts[1:]]
            rewards[reward_id] = RewardEntry(reward_id, reward_class, args)
        return rewards

    def _parse_required_reward_tracks(self, assign: ast.Assign) -> Dict[str, List[str]]:
        """Parse RequiredRewardTrackDict while preserving tier/reward expressions."""
        tracks: Dict[str, List[str]] = {}
        if not isinstance(assign.value, ast.Dict):
            return tracks
        for key_node, value_node in zip(assign.value.keys, assign.value.values):
            if key_node is None:
                continue
            tier_expr = extract_expr(src(key_node, self.text))
            if not isinstance(value_node, (ast.Tuple, ast.List)):
                continue
            tracks[tier_expr] = [extract_expr(src(elt, self.text)) for elt in value_node.elts]
        return tracks

    def required_reward_occurrences(self, reward_expr: str) -> List[Tuple[str, int]]:
        wanted = extract_expr(reward_expr)
        found: List[Tuple[str, int]] = []
        for tier_expr, rewards in self.required_reward_tracks.items():
            for index, reward in enumerate(rewards):
                if extract_expr(reward) == wanted:
                    found.append((tier_expr, index))
        return found

    def add_required_reward(self, tier_expr: str, reward_expr: str, after_reward_expr: Optional[str] = None) -> Tuple[int, str]:
        """Add a reward once to a tier, preserving the tier's progression order."""
        tier = extract_expr(tier_expr)
        reward = extract_expr(reward_expr)
        rewards = self.required_reward_tracks.setdefault(tier, [])
        normalized = [extract_expr(value) for value in rewards]
        if reward in normalized:
            return (normalized.index(reward), "already present")
        placement = "end of tier"
        insert_at = len(rewards)
        if after_reward_expr is not None:
            previous = extract_expr(after_reward_expr)
            matches = [i for i, value in enumerate(rewards) if extract_expr(value) == previous]
            if len(matches) == 1:
                insert_at = matches[0] + 1
                placement = f"after reward {previous}"
        rewards.insert(insert_at, reward)
        return (insert_at, placement)

    def remove_required_reward(self, reward_expr: str) -> int:
        wanted = extract_expr(reward_expr)
        removed = 0
        for tier, rewards in list(self.required_reward_tracks.items()):
            kept = [value for value in rewards if extract_expr(value) != wanted]
            removed += len(rewards) - len(kept)
            self.required_reward_tracks[tier] = kept
        return removed

    @staticmethod
    def _module_string_constants(module: ast.Module) -> Dict[str, str]:
        """Map of simple top-level string assignments (lToonHQ = 'Toon HQ')."""
        consts: Dict[str, str] = {}
        for node in module.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        consts[target.id] = node.value.value
        return consts

    def _parse_named_dict_segments(self, path: Path, name: str) -> Dict[int, str]:
        if not path.exists():
            return {}
        text = path.read_text(encoding="utf-8")
        try:
            module = ast.parse(text)
        except Exception:
            return {}
        node = find_named_assignment(module, name)
        out: Dict[int, str] = {}
        if not node or not isinstance(node.value, ast.Dict):
            return out
        consts = self._module_string_constants(module)

        def string_of(n: ast.AST) -> str:
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                return n.value
            if isinstance(n, ast.Name) and n.id in consts:
                return consts[n.id]
            return one_line(src(n, text), 60)

        for key_node, value_node in zip(node.value.keys, node.value.values):
            if key_node is None:
                continue
            key = int_from_expr(src(key_node, text))
            if key is None:
                continue
            if isinstance(value_node, ast.List) and value_node.elts:
                out[key] = string_of(value_node.elts[0])
            else:
                out[key] = string_of(value_node)
        return out

    def _load_npc_names(self) -> Dict[int, str]:
        names = self._parse_named_dict_segments(self.localizer_path, "NPCToonNames")
        # Add source-only NPC ids that may not have a clean localizer literal.
        if self.npc_path.exists():
            text = self.npc_path.read_text(encoding="utf-8")
            try:
                module = ast.parse(text)
                node = find_named_assignment(module, "NPCToonDict")
                if node and isinstance(node.value, ast.Dict):
                    for key_node in node.value.keys:
                        if key_node is None:
                            continue
                        key = int_from_expr(src(key_node, text))
                        if key is not None and key not in names:
                            names[key] = f"NPC {key}"
            except Exception:
                pass
        names.setdefault(999, "Toon Tailor")
        names.setdefault(1000, "Toon HQ")
        return names

    def _load_npc_zones(self) -> Dict[int, int]:
        zones: Dict[int, int] = {}
        if not self.npc_path.exists():
            return zones
        text = self.npc_path.read_text(encoding="utf-8")
        try:
            module = ast.parse(text)
        except Exception:
            return zones

        node = find_named_assignment(module, "NPCToonDict")
        if node and isinstance(node.value, ast.Dict):
            for key_node, value_node in zip(node.value.keys, node.value.values):
                if key_node is None or not isinstance(value_node, ast.Tuple) or not value_node.elts:
                    continue
                npc_id = int_from_expr(src(key_node, text))
                zone_id = int_from_expr(src(value_node.elts[0], text))
                if npc_id is not None and zone_id is not None:
                    zones[npc_id] = zone_id

        # NPCToons.py also appends or overrides NPCs inside setup functions and
        # conditional blocks.  Walk the full AST so special NPCs such as Flippy
        # still appear in their real playground group.
        for stmt in ast.walk(module):
            if not isinstance(stmt, ast.Assign) or not isinstance(stmt.value, ast.Tuple) or not stmt.value.elts:
                continue
            zone_id = int_from_expr(src(stmt.value.elts[0], text))
            if zone_id is None:
                continue
            for target in stmt.targets:
                if not isinstance(target, ast.Subscript) or not isinstance(target.value, ast.Name) or target.value.id != "NPCToonDict":
                    continue
                npc_id = int_from_expr(src(target.slice, text))
                if npc_id is not None:
                    zones[npc_id] = zone_id
        return zones

    def _load_fish_types(self) -> List[Tuple[str, str]]:
        out: List[Tuple[str, str]] = [("AnyFish", "Any fish species")]
        if not self.localizer_path.exists():
            return out
        text = self.localizer_path.read_text(encoding="utf-8")
        try:
            module = ast.parse(text)
        except Exception:
            return out
        node = find_named_assignment(module, "FishSpeciesNames")
        if not node or not isinstance(node.value, ast.Dict):
            return out
        for key_node, value_node in zip(node.value.keys, node.value.values):
            genus = int_from_expr(src(key_node, text)) if key_node is not None else None
            if genus is None:
                continue
            try:
                names = ast.literal_eval(value_node)
            except Exception:
                continue
            if not isinstance(names, (list, tuple)):
                continue
            for species, name in enumerate(names):
                out.append((f"({genus}, {species})", str(name)))
        return out

    @staticmethod
    def _normalize_zone_expr(expr: str) -> str:
        expr = extract_expr(expr)
        if expr.startswith("TTG."):
            return "ToontownGlobals." + expr[4:]
        if expr and "." not in expr and expr != "Anywhere":
            return "ToontownGlobals." + expr
        return expr

    def _load_fish_zones(self) -> Dict[str, set]:
        out: Dict[str, set] = {}
        if not self.fish_globals_path.exists():
            return out
        text = self.fish_globals_path.read_text(encoding="utf-8")
        try:
            module = ast.parse(text)
        except Exception:
            return out
        node = find_named_assignment(module, "__fishDict")
        if not node or not isinstance(node.value, ast.Dict):
            return out
        for key_node, species_node in zip(node.value.keys, node.value.values):
            genus = int_from_expr(src(key_node, text)) if key_node is not None else None
            if genus is None or not isinstance(species_node, (ast.Tuple, ast.List)):
                continue
            for species, desc in enumerate(species_node.elts):
                if not isinstance(desc, (ast.Tuple, ast.List)) or len(desc.elts) <= 3:
                    continue
                zone_node = desc.elts[3]
                if not isinstance(zone_node, (ast.Tuple, ast.List)):
                    continue
                zones = {self._normalize_zone_expr(src(zone, text)) for zone in zone_node.elts}
                out[f"({genus}, {species})"] = zones
        return out

    def _load_hood_children(self) -> Dict[str, set]:
        out: Dict[str, set] = {}
        if not self.toontown_globals_path.exists():
            return out
        text = self.toontown_globals_path.read_text(encoding="utf-8")
        try:
            module = ast.parse(text)
        except Exception:
            return out
        node = find_named_assignment(module, "HoodHierarchy")
        if not node or not isinstance(node.value, ast.Dict):
            return out
        for hood_node, child_node in zip(node.value.keys, node.value.values):
            if hood_node is None or not isinstance(child_node, (ast.Tuple, ast.List)):
                continue
            hood = self._normalize_zone_expr(src(hood_node, text))
            out[hood] = {self._normalize_zone_expr(src(child, text)) for child in child_node.elts}
        return out

    def fish_available_at(self, fish_expr: str, location_expr: str) -> Optional[bool]:
        fish_expr = extract_expr(fish_expr)
        location_expr = self._normalize_zone_expr(location_expr)
        if fish_expr == "AnyFish" or location_expr == "Anywhere":
            return True
        zones = self.fish_zones.get(fish_expr)
        if not zones:
            return None
        if "Anywhere" in zones or location_expr in zones:
            return True
        for hood, children in self.hood_children.items():
            if location_expr in children and hood in zones:
                return True
        return False

    def npc_group(self, npc_id: int) -> str:
        if npc_id in (999, 1000, 20000, 20001):
            return "Global / Special"
        zone_id = self.npc_zones.get(npc_id, -1)
        if zone_id >= 0:
            hood_id = (zone_id // 1000) * 1000
            return NPC_HOOD_LABELS.get(hood_id, f"Other Zone {hood_id}")
        # Most ordinary NPC IDs use the same thousand-block as their hood.
        # This fallback keeps a dynamically defined NPC grouped sensibly even
        # when its zone expression cannot be resolved statically.
        id_hood = (npc_id // 1000) * 1000
        return NPC_HOOD_LABELS.get(id_hood, "Global / Special")

    def _load_item_names(self) -> Dict[int, Tuple[str, str, str]]:
        """QuestsItemDict entries are [singular, plural, article]."""
        out: Dict[int, Tuple[str, str, str]] = {}
        if not self.localizer_path.exists():
            return out
        text = self.localizer_path.read_text(encoding="utf-8")
        try:
            module = ast.parse(text)
        except Exception:
            return out
        node = find_named_assignment(module, "QuestsItemDict")
        if not node or not isinstance(node.value, ast.Dict):
            return out
        for key_node, value_node in zip(node.value.keys, node.value.values):
            if key_node is None:
                continue
            key = int_from_expr(src(key_node, text))
            if key is None:
                continue
            try:
                value = ast.literal_eval(value_node)
            except Exception:
                continue
            if isinstance(value, (list, tuple)) and value:
                singular = str(value[0])
                plural = str(value[1]) if len(value) > 1 else singular + "s"
                article = str(value[2]) if len(value) > 2 else ""
                out[key] = (singular, plural, article)
        return out

    def _load_gag_names(self) -> List[List[str]]:
        """Statically rebuild BattleGlobalAvPropStrings, replaying the expanded-gag
        helper calls (_insertPlaceholderGagNames / _replaceExpandedGagName) that the
        localizer applies after the base literal."""
        if not self.localizer_path.exists():
            return []
        text = self.localizer_path.read_text(encoding="utf-8")
        try:
            module = ast.parse(text)
        except Exception:
            return []
        rows: List[List[str]] = []
        insert_indexes: Sequence[int] = (3, 5)
        for node in module.body:
            if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
                continue
            name = node.targets[0].id
            try:
                if name == "_NewGagLevelIndexes":
                    insert_indexes = tuple(ast.literal_eval(node.value))
                elif name == "BattleGlobalAvPropStrings":
                    value = node.value
                    if isinstance(value, (ast.Tuple, ast.List)):
                        rows = [list(row) for row in ast.literal_eval(value)]
                    elif isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and rows:
                        fn = value.func.id
                        if fn == "_insertPlaceholderGagNames" and len(value.args) == 2:
                            placeholder = ast.literal_eval(value.args[1])
                            for row in rows:
                                for idx in insert_indexes:
                                    row.insert(idx, placeholder)
                        elif fn == "_replaceExpandedGagName" and len(value.args) == 4:
                            t = ast.literal_eval(value.args[1])
                            lvl = ast.literal_eval(value.args[2])
                            rows[t][lvl] = ast.literal_eval(value.args[3])
            except Exception:
                continue
        return rows

    def _load_track_indexes(self) -> Dict[str, int]:
        """NAME_TRACK -> index constants from ToontownBattleGlobals.py."""
        out: Dict[str, int] = {}
        if not self.battle_globals_path.exists():
            return out
        try:
            module = ast.parse(self.battle_globals_path.read_text(encoding="utf-8"))
        except Exception:
            return out
        for node in module.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, int):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id.endswith("_TRACK"):
                        out[target.id] = node.value.value
        return out

    def _load_optional_reward_ids(self) -> set:
        """Read OptionalRewardTrackDict from Quests.py so For Fun tasks can be separated visually."""
        out = set()
        try:
            module = ast.parse(self.text)
            node = find_named_assignment(module, "OptionalRewardTrackDict")
            if not node or not isinstance(node.value, ast.Dict):
                return out
            for value_node in node.value.values:
                if isinstance(value_node, ast.Tuple):
                    for elt in value_node.elts:
                        reward_id = int_from_expr(src(elt, self.text))
                        if reward_id is not None:
                            out.add(reward_id)
        except Exception:
            pass
        return out

    def quest_dict_source(self) -> str:
        lines = ["QuestDict = {"]
        for quest_id in sorted(self.quests):
            q = self.quests[quest_id]
            task = q.task_expr()
            task_lines = task.splitlines()
            lines.append(f"  {quest_id}: ({extract_expr(q.tier)},")
            lines.append(f"       {extract_expr(q.start)},")
            if len(task_lines) == 1:
                lines.append(f"       {task_lines[0]},")
            else:
                lines.append(f"       {task_lines[0]}")
                for tl in task_lines[1:-1]:
                    lines.append(f"       {tl}")
                lines.append(f"       {task_lines[-1]},")
            lines.append(f"       {extract_expr(q.from_npc)},")
            lines.append(f"       {extract_expr(q.to_npc)},")
            lines.append(f"       {extract_expr(q.reward)},")
            lines.append(f"       {extract_expr(q.next_quest)},")
            lines.append(f"       {extract_expr(q.dialog)}),")
        lines.append("}")
        return "\n".join(lines)

    def reward_dict_source(self) -> str:
        lines = ["RewardDict = {"]
        for reward_id in sorted(self.rewards):
            r = self.rewards[reward_id]
            tup = expr_tuple(extract_expr(r.reward_class), r.args, indent=" ")
            if "\n" not in tup:
                lines.append(f" {reward_id}: {tup},")
            else:
                parts = tup.splitlines()
                lines.append(f" {reward_id}: {parts[0]}")
                for p in parts[1:-1]:
                    lines.append(f"  {p}")
                lines.append(f"  {parts[-1]},")
        lines.append("}")
        return "\n".join(lines)

    def required_reward_track_source(self) -> str:
        lines = ["RequiredRewardTrackDict = {"]
        for tier_expr, rewards in self.required_reward_tracks.items():
            lines.append(f" {extract_expr(tier_expr)}: (")
            for reward in rewards:
                lines.append(f"  {extract_expr(reward)},")
            lines.append(" ),")
        lines.append("}")
        return "\n".join(lines)

    def build_new_text(self) -> str:
        if self.quest_node is None or self.reward_node is None or self.required_reward_node is None:
            raise RuntimeError("Source was not loaded")
        text = self.text
        # Replace lower statement first so earlier line numbers remain valid.
        nodes = [
            (self.quest_node, self.quest_dict_source()),
            (self.reward_node, self.reward_dict_source()),
            (self.required_reward_node, self.required_reward_track_source()),
        ]
        nodes.sort(key=lambda pair: pair[0].lineno, reverse=True)
        for node, replacement in nodes:
            text = replace_statement(text, node, replacement)
        return text

    def compile_generated(self) -> Tuple[bool, str]:
        try:
            new_text = self.build_new_text()
            compile(new_text, str(self.quest_path), "exec")
            return True, "Generated Quests.py compiles."
        except Exception:
            return False, traceback.format_exc()

    def save(self) -> Path:
        unsafe_quest_ids = sorted(qid for qid in self.quests if qid < 0 or qid > MAX_QUEST_ID)
        if unsafe_quest_ids:
            preview = ", ".join(str(qid) for qid in unsafe_quest_ids[:10])
            if len(unsafe_quest_ids) > 10:
                preview += ", ..."
            raise ValueError(
                f"Cannot save: QuestDict contains IDs outside uint16 (0-{MAX_QUEST_ID}): {preview}. "
                "These IDs can crash an AI district when an NPC offers the task."
            )
        ok, msg = self.compile_generated()
        if not ok:
            raise ValueError("Generated Quests.py did not compile.\n\n" + msg)
        new_text = self.build_new_text()
        backups = self.root / "tools" / "toontask_editor_backups"
        backups.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = backups / f"Quests_{stamp}.py"
        shutil.copy2(str(self.quest_path), str(backup_path))
        self.quest_path.write_text(new_text, encoding="utf-8")
        self.load()
        return backup_path


class ScrollText(ttk.Frame):
    def __init__(self, parent, height=6, width=60, **kwargs):
        super().__init__(parent)
        self.text = tk.Text(self, height=height, width=width, wrap="word", undo=True, **kwargs)
        y = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=y.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        y.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

    def get(self) -> str:
        return self.text.get("1.0", "end-1c")

    def set(self, value: str) -> None:
        self.text.delete("1.0", "end")
        self.text.insert("1.0", value or "")



class ToolTip:
    """Small tooltip used by the visual card canvas."""

    def __init__(self, widget: tk.Widget):
        self.widget = widget
        self.tip: Optional[tk.Toplevel] = None

    def show(self, text: str, x: int, y: int) -> None:
        self.hide()
        if not text:
            return
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x + 18}+{y + 18}")
        frame = tk.Frame(self.tip, background="#111820", borderwidth=1, relief="solid")
        frame.pack(fill="both", expand=True)
        label = tk.Label(
            frame,
            text=text,
            justify="left",
            background="#111820",
            foreground="#f2f6fa",
            padx=10,
            pady=8,
            font=("Segoe UI", 9),
            wraplength=520,
        )
        label.pack()

    def hide(self) -> None:
        if self.tip is not None:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None


class ToonTaskEditor(EmbeddableEditorMixin, tk.Frame):
    """Visual, card-first quest editor for classic Open Toontown QuestDict sources."""

    CARD_W = 330
    CARD_H = 186
    CARD_GAP_X = 56
    CARD_GAP_Y = 46

    STAGE_ORDER = [
        "Tutorial / TTC",
        "Donald's Dock",
        "Daisy Gardens",
        "Minnie's Melodyland",
        "The Brrrgh",
        "Donald's Dreamland",
        "Lawbot HQ",
        "Bossbot HQ",
        "Elder / Endgame",
        "Other",
    ]

    def __init__(self, master=None, standalone=True):
        tk.Frame.__init__(self, master)
        self._standalone = standalone
        self.title("Visual ToonTask Quest Editor")
        self.geometry("1640x960")
        self.minsize(1240, 760)
        self.configure(background=TOON_COLORS['bg'])
        self._setup_style()

        self.source: Optional[QuestSource] = None
        self.current_quest_id: Optional[int] = None
        self.current_reward_id: Optional[int] = None
        self.dirty = False
        self.card_items: Dict[int, List[int]] = {}
        self.card_by_item: Dict[int, int] = {}
        self.task_vars: Dict[str, tk.StringVar] = {}
        self.raw_mode_var = tk.BooleanVar(value=False)
        # Every preset combobox is registered here so its dropdown values can be
        # refilled with real data (NPC names, rewards, quests...) once a source loads.
        self._preset_combos: List[Tuple[ttk.Combobox, str]] = []

        self.root_var = tk.StringVar(value="No source loaded")
        self.status_var = tk.StringVar(value="Ready")
        self.section_var = tk.StringVar(value="Storyline Progression")
        self.stage_var = tk.StringVar(value="Tutorial / TTC")
        self.search_var = tk.StringVar()
        self.show_obsolete_var = tk.BooleanVar(value=False)
        self.zoom_var = tk.DoubleVar(value=1.0)
        self.search_refresh_after_id = None

        # Performance caches. QuestDict is large, so these avoid repeatedly
        # scanning every ToonTask when the user clicks/hover/navigates a card.
        self._next_cache: Dict[str, List[int]] = {}
        self._predecessor_cache: Dict[int, List[int]] = {}
        self._stage_cache: Dict[int, str] = {}
        self._chain_root_cache: Dict[int, Optional[int]] = {}
        self._chain_levels_cache: Dict[int, List[List[int]]] = {}
        self._chain_count_cache: Dict[int, int] = {}
        self._final_reward_cache: Dict[int, str] = {}
        self._for_fun_cache: Dict[int, bool] = {}
        self._chain_search_cache: Dict[int, str] = {}

        self.quest_id_var = tk.StringVar()
        self.tier_var = tk.StringVar()
        self.start_var = tk.StringVar()
        self.from_var = tk.StringVar()
        self.to_var = tk.StringVar()
        self.reward_var = tk.StringVar()
        self.next_var = tk.StringVar()
        self.dialog_var = tk.StringVar()
        self.task_class_var = tk.StringVar()

        self.reward_id_var = tk.StringVar()
        self.reward_class_var = tk.StringVar()

        self.tooltip: Optional[ToolTip] = None

        self._build_ui()
        self._load_default_root()

    # ------------------------------------------------------------------
    # Window / style / loading
    # ------------------------------------------------------------------
    def _setup_style(self) -> None:
        self.style = apply_toon_theme(self)

    def apply_theme(self) -> None:
        """Re-apply this tool's theme (called by the suite when it becomes active)."""
        self._setup_style()

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=(12, 10, 12, 6))
        top.pack(fill="x")
        ttk.Label(top, text="Visual ToonTask Quest Editor", style="Title.TLabel").pack(side="left")
        ttk.Label(top, textvariable=self.root_var).pack(side="left", padx=(20, 8))
        ttk.Button(top, text="Open Source Root", command=self.open_root).pack(side="right", padx=3)
        ttk.Button(top, text="Reload", command=self.reload_source).pack(side="right", padx=3)
        ttk.Button(top, text="Validate", command=self.validate_all).pack(side="right", padx=3)
        ttk.Button(top, text="Save Quests.py", style="Accent.TButton", command=self.save_source).pack(side="right", padx=3)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        self.visual_tab = ttk.Frame(self.notebook, style="Panel.TFrame", padding=8)
        self.edit_tab = ttk.Frame(self.notebook, style="Panel.TFrame", padding=8)
        self.rewards_tab = ttk.Frame(self.notebook, style="Panel.TFrame", padding=8)
        self.npcs_tab = ttk.Frame(self.notebook, style="Panel.TFrame", padding=8)
        self.list_tab = ttk.Frame(self.notebook, style="Panel.TFrame", padding=8)
        self.notebook.add(self.visual_tab, text="Visual Flow")
        self.notebook.add(self.edit_tab, text="Edit Selected Task")
        self.notebook.add(self.rewards_tab, text="Rewards")
        self.notebook.add(self.npcs_tab, text="NPC Browser")
        self.notebook.add(self.list_tab, text="Advanced List")
        self.notebook.bind("<<NotebookTabChanged>>", self.on_notebook_tab_changed)

        self._build_visual_tab(self.visual_tab)
        self._build_edit_tab(self.edit_tab)
        self._build_rewards_tab(self.rewards_tab)
        self._build_npc_tab(self.npcs_tab)
        self._build_list_tab(self.list_tab)

        bottom = ttk.Frame(self, padding=(12, 0, 12, 8))
        bottom.pack(fill="x")
        ttk.Label(bottom, textvariable=self.status_var).pack(side="left")

    def _load_default_root(self) -> None:
        here = Path(__file__).resolve()
        candidates = [here.parents[1], Path.cwd(), Path.cwd().parent]
        for c in candidates:
            if (c / "toontown" / "quest" / "Quests.py").exists():
                self.load_root(c)
                return

    def open_root(self) -> None:
        initial = str(Path.cwd())
        if self.source:
            initial = str(self.source.root)
        selected = filedialog.askdirectory(title="Select your Toontown source root", initialdir=initial)
        if selected:
            self.load_root(Path(selected))

    def load_root(self, root: Path) -> None:
        try:
            self.source = QuestSource(Path(root))
            self.root_var.set(str(self.source.root))
            self.dirty = False
            self.current_quest_id = None
            self.invalidate_caches()
            self.refresh_all()
            self.status_var.set(f"Loaded {len(self.source.quests)} ToonTasks and {len(self.source.rewards)} static rewards. Showing one progress section at a time for speed.")
        except Exception as exc:
            messagebox.showerror("Could not load source", str(exc))
            self.status_var.set("Load failed.")

    def reload_source(self) -> None:
        if not self.source:
            self._load_default_root()
            return
        if self.dirty and not messagebox.askyesno("Discard unsaved changes?", "Reloading will discard unsaved editor changes. Continue?"):
            return
        self.load_root(self.source.root)

    def mark_dirty(self, reason: str = "Changed") -> None:
        self.dirty = True
        self.invalidate_caches()
        self.status_var.set(reason + " — unsaved")

    def invalidate_caches(self) -> None:
        self._next_cache.clear()
        self._predecessor_cache.clear()
        self._stage_cache.clear()
        self._chain_root_cache.clear()
        self._chain_levels_cache.clear()
        self._chain_count_cache.clear()
        self._final_reward_cache.clear()
        self._for_fun_cache.clear()
        self._chain_search_cache.clear()

    def on_notebook_tab_changed(self, _event=None) -> None:
        # Heavy tables are loaded only when opened. The visual editor stays fast
        # and does not populate every quest/reward/NPC table up front.
        selected = self.notebook.select()
        if selected == str(self.rewards_tab):
            self.refresh_reward_tree()
        elif selected == str(self.npcs_tab):
            self.refresh_npc_tree()
        elif selected == str(self.list_tab):
            self.refresh_quest_tree()

    # ------------------------------------------------------------------
    # Visual flow tab
    # ------------------------------------------------------------------
    def _build_visual_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(1, weight=1)

        controls = ttk.Frame(parent, style="Panel.TFrame")
        controls.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        ttk.Label(controls, text="View", style="Panel.TLabel").pack(side="left")
        section = ttk.Combobox(
            controls,
            textvariable=self.section_var,
            values=["Storyline Progression", "For Fun Tasks", "All Tasks"],
            width=24,
            state="readonly",
        )
        section.pack(side="left", padx=(6, 14))
        section.bind("<<ComboboxSelected>>", lambda _e: self.refresh_visual_flow())
        ttk.Label(controls, text="Area", style="Panel.TLabel").pack(side="left")
        self.stage_combo = ttk.Combobox(controls, textvariable=self.stage_var, values=["Tutorial / TTC"], width=24, state="readonly")
        self.stage_combo.pack(side="left", padx=(6, 14))
        self.stage_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh_visual_flow())
        ttk.Label(controls, text="Search", style="Panel.TLabel").pack(side="left")
        search = ttk.Entry(controls, textvariable=self.search_var, width=34)
        search.pack(side="left", padx=(6, 12))
        search.bind("<KeyRelease>", self.schedule_visual_refresh)
        ttk.Checkbutton(controls, text="Show obsolete", variable=self.show_obsolete_var, command=self.refresh_visual_flow).pack(side="left", padx=(0, 12))
        ttk.Button(controls, text="− Zoom", command=lambda: self.set_zoom(max(0.70, self.zoom_var.get() - 0.10))).pack(side="left", padx=2)
        ttk.Button(controls, text="+ Zoom", command=lambda: self.set_zoom(min(1.35, self.zoom_var.get() + 0.10))).pack(side="left", padx=2)
        ttk.Button(controls, text="New Start Chain", command=self.new_start_chain).pack(side="right", padx=2)

        stage_panel = ttk.Frame(parent, style="Soft.TFrame", padding=8)
        stage_panel.grid(row=1, column=0, sticky="ns", padx=(0, 8))
        ttk.Label(stage_panel, text="Progress Sections", style="Soft.TLabel", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 6))
        self.stage_list = tk.Listbox(
            stage_panel,
            height=18,
            width=24,
            exportselection=False,
            bg=TOON_COLORS['field'],
            fg=TOON_COLORS['text'],
            selectbackground=TOON_COLORS['selected'],
            selectforeground="#0c2c4a",
            highlightthickness=0,
            borderwidth=0,
            activestyle="none",
            font=("Segoe UI", 10),
        )
        self.stage_list.pack(fill="y", expand=True)
        self.stage_list.bind("<<ListboxSelect>>", self.on_stage_list_select)
        ttk.Label(
            stage_panel,
            text="Each card is a task step.\nHover cards for reward/dialog text.\nClick a card to edit it.",
            style="Soft.TLabel",
            wraplength=180,
        ).pack(anchor="w", pady=(12, 0))

        canvas_wrap = ttk.Frame(parent, style="Panel.TFrame")
        canvas_wrap.grid(row=1, column=1, sticky="nsew")
        canvas_wrap.rowconfigure(0, weight=1)
        canvas_wrap.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(canvas_wrap, bg="#d7f0ff", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        xbar = ttk.Scrollbar(canvas_wrap, orient="horizontal", command=self.canvas.xview)
        ybar = ttk.Scrollbar(canvas_wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=xbar.set, yscrollcommand=ybar.set)
        xbar.grid(row=1, column=0, sticky="ew")
        ybar.grid(row=0, column=1, sticky="ns")
        self.tooltip = ToolTip(self.canvas)
        self.canvas.bind("<Leave>", lambda _e: self.tooltip.hide() if self.tooltip else None)

        inspector = ttk.Frame(parent, style="Soft.TFrame", padding=10)
        inspector.grid(row=1, column=2, sticky="nsew", padx=(8, 0))
        inspector.columnconfigure(0, weight=1)
        self._build_visual_inspector(inspector)

    def _build_visual_inspector(self, parent: ttk.Frame) -> None:
        ttk.Label(parent, text="Selected ToonTask", style="Soft.TLabel", font=("Segoe UI", 12, "bold")).grid(row=0, column=0, sticky="w")
        self.card_preview = tk.Canvas(parent, height=214, width=320, bg="#d7f0ff", highlightthickness=0)
        self.card_preview.grid(row=1, column=0, sticky="ew", pady=(8, 10))

        nav = ttk.Frame(parent, style="Soft.TFrame")
        nav.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        ttk.Button(nav, text="◀ Previous", command=self.go_previous_quest).pack(side="left", padx=2)
        ttk.Button(nav, text="Next ▶", command=self.go_next_quest).pack(side="left", padx=2)
        ttk.Button(nav, text="Center Chain", command=self.center_selected_chain).pack(side="left", padx=2)

        self.chain_info_var = tk.StringVar(value="No task selected")
        ttk.Label(parent, textvariable=self.chain_info_var, style="Soft.TLabel", wraplength=330).grid(row=3, column=0, sticky="ew", pady=(0, 8))

        quick = ttk.LabelFrame(parent, text="Quick Edit")
        quick.grid(row=4, column=0, sticky="nsew")
        quick.columnconfigure(1, weight=1)
        self._form_field(quick, 0, "Quest ID", self.quest_id_var, readonly=True)
        self._form_field(quick, 1, "Tier", self.tier_var, kind="tier", on_select=self.apply_basic_fields)
        self._form_field(quick, 2, "Start", self.start_var, kind="start", on_select=self.apply_basic_fields)
        self._form_field(quick, 3, "From NPC", self.from_var, kind="npc", on_select=self.apply_basic_fields)
        self._form_field(quick, 4, "To NPC", self.to_var, kind="npc", on_select=self.apply_basic_fields)
        self._form_field(quick, 5, "Reward", self.reward_var, kind="reward", on_select=self.apply_basic_fields)
        self._form_field(quick, 6, "Next", self.next_var, kind="next", on_select=self.apply_basic_fields)

        btns = ttk.Frame(parent, style="Soft.TFrame")
        btns.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(btns, text="Apply", command=self.apply_basic_fields).pack(side="left", padx=2)
        ttk.Button(btns, text="Duplicate", command=self.duplicate_quest).pack(side="left", padx=2)
        ttk.Button(btns, text="Delete", command=self.delete_quest).pack(side="left", padx=2)

        progression_row = ttk.LabelFrame(parent, text="Extra progression reward")
        progression_row.grid(row=6, column=0, sticky="ew", pady=(8, 0))
        ttk.Button(
            progression_row,
            text="Make Reward Unique + Required",
            command=self.make_unique_required_reward,
        ).pack(fill="x", padx=5, pady=(5, 2))
        ttk.Button(
            progression_row,
            text="Add Alternative Objective",
            command=self.add_alternative_objective,
        ).pack(fill="x", padx=5, pady=(2, 5))

        insert_row = ttk.Frame(parent, style="Soft.TFrame")
        insert_row.grid(row=7, column=0, sticky="ew", pady=(6, 0))
        ttk.Label(insert_row, text="Insert blank step:", style="Soft.TLabel").pack(side="left", padx=(2, 6))
        ttk.Button(insert_row, text="↑ Before", command=self.insert_step_before).pack(side="left", padx=2)
        ttk.Button(insert_row, text="↓ After", command=self.insert_step_after).pack(side="left", padx=2)

        ttk.Button(parent, text="Open Full Editor", command=lambda: self.notebook.select(self.edit_tab)).grid(row=8, column=0, sticky="ew", pady=(12, 0))

    def set_zoom(self, value: float) -> None:
        self.zoom_var.set(value)
        self.refresh_visual_flow()

    def schedule_visual_refresh(self, _event=None) -> None:
        if self.search_refresh_after_id:
            self.after_cancel(self.search_refresh_after_id)
        self.search_refresh_after_id = self.after(180, self.refresh_visual_flow)

    def on_stage_list_select(self, _event=None) -> None:
        sel = self.stage_list.curselection()
        if not sel:
            return
        text = self.stage_list.get(sel[0])
        self.stage_var.set(text)
        self.stage_combo.set(text)
        self.refresh_visual_flow()

    # ------------------------------------------------------------------
    # Edit tab
    # ------------------------------------------------------------------
    def _build_edit_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(1, weight=1)

        header = ttk.Frame(parent, style="Panel.TFrame")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Label(header, text="Detailed Editor", style="Section.TLabel").pack(side="left")
        ttk.Button(header, text="Apply All Detail Fields", command=self.apply_all_detail_fields).pack(side="right", padx=2)
        ttk.Button(header, text="Back to Visual Flow", command=lambda: self.notebook.select(self.visual_tab)).pack(side="right", padx=2)

        basic = ttk.LabelFrame(parent, text="Task Identity / Chain")
        basic.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        basic.columnconfigure(1, weight=1)
        self._form_field(basic, 0, "Quest ID", self.quest_id_var, readonly=True)
        self._form_field(basic, 1, "Tier", self.tier_var, kind="tier", on_select=self.apply_basic_fields)
        self._form_field(basic, 2, "Start / Cont", self.start_var, kind="start", on_select=self.apply_basic_fields)
        self._form_field(basic, 3, "From NPC", self.from_var, kind="npc", on_select=self.apply_basic_fields)
        self._form_field(basic, 4, "To NPC", self.to_var, kind="npc", on_select=self.apply_basic_fields)
        self._form_field(basic, 5, "Reward", self.reward_var, kind="reward", on_select=self.apply_basic_fields)
        self._form_field(basic, 6, "Next Quest", self.next_var, kind="next", on_select=self.apply_basic_fields)
        self._form_field(basic, 7, "Dialog", self.dialog_var)
        progression = ttk.LabelFrame(basic, text="Extra storyline reward")
        progression.grid(row=8, column=0, columnspan=2, sticky="ew", padx=6, pady=(12, 6))
        ttk.Button(
            progression,
            text="Make Reward Unique + Add to This Tier",
            command=self.make_unique_required_reward,
        ).pack(side="left", padx=5, pady=5)
        ttk.Button(
            progression,
            text="Create Alternative Objective",
            command=self.add_alternative_objective,
        ).pack(side="left", padx=5, pady=5)
        ttk.Label(
            progression,
            text="The tool creates the reward ID and edits RequiredRewardTrackDict automatically.",
            style="Hint.TLabel",
            wraplength=330,
        ).pack(side="left", padx=8, pady=5)

        task = ttk.LabelFrame(parent, text="Task Builder")
        task.grid(row=1, column=1, sticky="nsew", padx=(6, 0))
        task.columnconfigure(1, weight=1)
        ttk.Label(task, text="Task Type", style="Panel.TLabel").grid(row=0, column=0, sticky="w", padx=6, pady=5)
        task_class_values = [labeled(cls, TASK_CLASS_LABELS.get(cls)) for cls in sorted(TASK_SCHEMAS, key=lambda name: (TASK_CLASS_LABELS.get(name, name), name))]
        self.task_class_combo = ttk.Combobox(task, textvariable=self.task_class_var, values=task_class_values, width=42)
        self.task_class_combo.grid(row=0, column=1, sticky="ew", padx=6, pady=5)
        self.task_class_combo.bind("<<ComboboxSelected>>", lambda _e: self.on_task_class_selected())
        ttk.Button(task, text="Rebuild", command=self.rebuild_task_fields).grid(row=0, column=2, padx=6)
        self.task_fields_frame = ttk.Frame(task, style="Panel.TFrame")
        self.task_fields_frame.grid(row=1, column=0, columnspan=3, sticky="nsew", padx=6, pady=6)
        task.rowconfigure(1, weight=1)
        self.raw_task_text = ScrollText(task, height=7)
        self.raw_task_text.grid(row=2, column=0, columnspan=3, sticky="ew", padx=6, pady=(4, 6))
        ttk.Checkbutton(task, text="Use raw tuple exactly", variable=self.raw_mode_var).grid(row=3, column=0, columnspan=2, sticky="w", padx=6)
        ttk.Button(task, text="Apply Task", command=self.apply_task_builder).grid(row=3, column=2, sticky="e", padx=6, pady=6)

        dialog = ttk.LabelFrame(parent, text="Dialog Expression")
        dialog.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        dialog.columnconfigure(0, weight=1)
        parent.rowconfigure(2, weight=1)
        self.raw_dialog_text = ScrollText(dialog, height=8)
        self.raw_dialog_text.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        ttk.Label(dialog, text="Use DefaultDialog, TTLocalizer.QuestDialogDict[1234], or a custom dict expression.", style="Hint.TLabel").grid(row=1, column=0, sticky="w", padx=6, pady=(0, 6))
        ttk.Button(dialog, text="Apply Dialog", command=self.apply_dialog).grid(row=2, column=0, sticky="e", padx=6, pady=(0, 6))

    # ------------------------------------------------------------------
    # Rewards / NPC / List tabs
    # ------------------------------------------------------------------
    def _build_rewards_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=2)
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(0, weight=1)
        left = ttk.Frame(parent, style="Panel.TFrame")
        right = ttk.Frame(parent, style="Panel.TFrame", padding=8)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right.grid(row=0, column=1, sticky="nsew")
        cols = ("class", "args", "required", "summary")
        self.reward_tree = ttk.Treeview(left, columns=cols, show="tree headings", selectmode="browse")
        self.reward_tree.heading("#0", text="ID")
        for col, text, width in [("class", "Class", 160), ("args", "Args", 190), ("required", "Required In", 230), ("summary", "Reward Text", 330)]:
            self.reward_tree.heading(col, text=text)
            self.reward_tree.column(col, width=width, stretch=(col == "summary"))
        ry = ttk.Scrollbar(left, orient="vertical", command=self.reward_tree.yview)
        self.reward_tree.configure(yscrollcommand=ry.set)
        self.reward_tree.pack(side="left", fill="both", expand=True)
        ry.pack(side="right", fill="y")
        self.reward_tree.bind("<<TreeviewSelect>>", self.on_reward_select)

        right.columnconfigure(1, weight=1)
        self._form_field(right, 0, "Reward ID", self.reward_id_var)
        self._form_field(right, 1, "Reward Class", self.reward_class_var, kind="reward_class", on_select=self._auto_apply_reward)
        ttk.Label(right, text="Arguments, one Python expression per line", style="Panel.TLabel").grid(row=2, column=0, columnspan=2, sticky="w", pady=(12, 4))
        self.reward_args_text = ScrollText(right, height=12)
        self.reward_args_text.grid(row=3, column=0, columnspan=2, sticky="nsew")
        right.rowconfigure(3, weight=1)
        btns = ttk.Frame(right, style="Panel.TFrame")
        btns.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Button(btns, text="Apply Reward", command=self.apply_reward).pack(side="left", padx=2)
        ttk.Button(btns, text="Use on Selected Task", command=self.use_selected_reward).pack(side="left", padx=2)
        ttk.Button(btns, text="New", command=self.new_reward).pack(side="left", padx=2)
        ttk.Button(btns, text="Duplicate", command=self.duplicate_reward).pack(side="left", padx=2)
        ttk.Button(btns, text="Delete", command=self.delete_reward).pack(side="left", padx=2)

    def _build_npc_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        search_row = ttk.Frame(parent, style="Panel.TFrame")
        search_row.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(search_row, text="NPC Search", style="Panel.TLabel").pack(side="left")
        self.npc_search_var = tk.StringVar()
        npc_search = ttk.Entry(search_row, textvariable=self.npc_search_var, width=38)
        npc_search.pack(side="left", fill="x", expand=True, padx=6)
        npc_search.bind("<KeyRelease>", lambda _e: self.refresh_npc_tree())
        ttk.Button(search_row, text="Set From NPC", command=lambda: self.insert_selected_npc("from")).pack(side="right", padx=2)
        ttk.Button(search_row, text="Set To NPC", command=lambda: self.insert_selected_npc("to")).pack(side="right", padx=2)
        self.npc_tree = ttk.Treeview(parent, columns=("name", "usage"), show="tree headings", selectmode="browse")
        self.npc_tree.heading("#0", text="Playground / NPC ID")
        self.npc_tree.heading("name", text="Name")
        self.npc_tree.heading("usage", text="Used By")
        self.npc_tree.column("#0", width=100, stretch=False)
        self.npc_tree.column("name", width=360)
        self.npc_tree.column("usage", width=400)
        ny = ttk.Scrollbar(parent, orient="vertical", command=self.npc_tree.yview)
        self.npc_tree.configure(yscrollcommand=ny.set)
        self.npc_tree.grid(row=1, column=0, sticky="nsew")
        ny.grid(row=1, column=1, sticky="ns")

    def _build_list_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        top = ttk.Frame(parent, style="Panel.TFrame")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(top, text="Search", style="Panel.TLabel").pack(side="left")
        self.list_search_var = tk.StringVar()
        list_search = ttk.Entry(top, textvariable=self.list_search_var, width=42)
        list_search.pack(side="left", fill="x", expand=True, padx=6)
        list_search.bind("<KeyRelease>", lambda _e: self.refresh_quest_tree())
        ttk.Button(top, text="Select in Visual Flow", command=self.select_from_quest_tree).pack(side="right", padx=2)
        cols = ("tier", "start", "task", "from", "to", "reward", "next", "summary")
        self.quest_tree = ttk.Treeview(parent, columns=cols, show="tree headings", selectmode="browse")
        self.quest_tree.heading("#0", text="ID")
        for col, text, width in [("tier", "Tier", 95), ("start", "Step", 70), ("task", "Task", 150), ("from", "From", 90), ("to", "To", 90), ("reward", "Reward", 100), ("next", "Next", 110), ("summary", "Summary", 440)]:
            self.quest_tree.heading(col, text=text)
            self.quest_tree.column(col, width=width, stretch=(col == "summary"))
        qy = ttk.Scrollbar(parent, orient="vertical", command=self.quest_tree.yview)
        self.quest_tree.configure(yscrollcommand=qy.set)
        self.quest_tree.grid(row=1, column=0, sticky="nsew")
        qy.grid(row=1, column=1, sticky="ns")
        self.quest_tree.bind("<<TreeviewSelect>>", self.on_quest_tree_select)

    def _form_field(self, parent: ttk.Frame, row: int, label: str, var: tk.StringVar, kind: Optional[str] = None, readonly: bool = False, on_select=None) -> None:
        label_style = "Panel.TLabel"
        try:
            if str(parent.cget("style")) == "Soft.TFrame":
                label_style = "Soft.TLabel"
        except tk.TclError:
            pass
        ttk.Label(parent, text=label, style=label_style).grid(row=row, column=0, sticky="w", padx=6, pady=4)
        if readonly:
            widget = ttk.Entry(parent, textvariable=var, state="readonly")
        elif kind:
            widget = ttk.Combobox(parent, textvariable=var, values=self.values_for_kind(kind), width=48 if kind == "tier" else 34)
            self._preset_combos.append((widget, kind))
            if on_select is not None:
                widget.bind("<<ComboboxSelected>>", lambda _e: on_select())
        else:
            widget = ttk.Entry(parent, textvariable=var)
            if on_select is not None:
                widget.bind("<Return>", lambda _e: on_select())
        widget.grid(row=row, column=1, sticky="ew", padx=6, pady=4)

    def values_for_kind(self, kind: str) -> List[str]:
        """Dropdown values for a field kind, using real loaded game data when available."""
        if kind == "int":
            return [str(i) for i in (1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50)]
        if kind == "level":
            return [str(i) for i in list(range(1, 13)) + [15, 20, 30, 40, 50]]
        if kind == "floors":
            return [str(i) for i in range(1, 7)]
        if kind == "gag_level":
            return [f"{i}  —  gag slot {i + 1}" for i in range(0, 10)]
        if not self.source:
            return preset_values(kind)
        if kind == "npc":
            values = [labeled(expr, label) for expr, label in NPC_PRESETS]
            ordered = sorted(self.source.npc_names.items(), key=lambda kv: (self.source.npc_group(kv[0]), kv[1].lower(), kv[0]))
            values += [f"{nid}  —  [{self.source.npc_group(nid)}] {name}" for nid, name in ordered]
            return values
        if kind == "fish_type":
            return [labeled(expr, label) for expr, label in self.source.fish_types]
        if kind == "reward":
            values = [labeled("NA", "No reward on this step")]
            values += [f"{rid}  —  {self.source.rewards[rid].summary()}" for rid in sorted(self.source.rewards)]
            return values
        if kind == "next":
            values = [labeled("NA", "No next step")]
            values += [f"{qid}  —  {one_line(self.quest_summary(self.source.quests[qid]), 70)}" for qid in sorted(self.source.quests)]
            return values
        if kind == "item":
            return [f"{iid}  —  {names[0]}" for iid, names in sorted(self.source.item_names.items())]
        if kind == "location":
            return [labeled(expr, location_label(expr)) for expr in self.source.unique_locations]
        return preset_values(kind)

    def refresh_combo_values(self) -> None:
        alive: List[Tuple[ttk.Combobox, str]] = []
        cache: Dict[str, List[str]] = {}
        for combo, kind in self._preset_combos:
            try:
                if not combo.winfo_exists():
                    continue
                if kind not in cache:
                    cache[kind] = self.values_for_kind(kind)
                combo.configure(values=cache[kind])
                alive.append((combo, kind))
            except tk.TclError:
                continue
        self._preset_combos = alive

    def quest_summary(self, q: QuestEntry) -> str:
        if not self.source:
            return q.summary()
        summary = q.summary(self.source.npc_names, self.source.item_names, self.source.gag_names, self.source.track_indexes)
        if q.task_class == "FishQuest" and len(q.task_args) >= 3:
            fish_expr = extract_expr(q.task_args[2])
            fish_name = self.source.fish_type_names.get(fish_expr, fish_expr)
            count = extract_expr(q.task_args[1])
            where = location_phrase(q.task_args[0])
            summary = f"Catch {count} {fish_name} {where}"
        return summary

    def _task_arg_label(self, kind: str, expr: str) -> Optional[str]:
        """Friendly display label for a task-builder argument value."""
        e = extract_expr(str(expr))
        if kind == "item" and self.source:
            iid = int_from_expr(e)
            if iid in self.source.item_names:
                return self.source.item_names[iid][0]
        if kind == "location":
            return location_label(e)
        if kind == "cog_type":
            return COG_TYPE_NAMES.get(e)
        if kind == "cog_track":
            return COG_TRACK_NAMES.get(e)
        if kind in ("gag_track", "track_choice"):
            return track_label(e)
        if kind == "chance":
            return CHANCE_NAMES.get(e)
        if kind == "holder":
            if e == "Any":
                return "Any Cog"
            if e == "AnyFish":
                return "Any fish"
            return COG_TYPE_NAMES.get(e) or COG_TRACK_NAMES.get(e)
        if kind == "fish_type" and self.source:
            return self.source.fish_type_names.get(e)
        return None

    # ------------------------------------------------------------------
    # Refresh / draw
    # ------------------------------------------------------------------
    def refresh_all(self) -> None:
        self.refresh_stage_controls()
        self.refresh_combo_values()
        self.refresh_visual_flow()
        # Rewards/NPC/Advanced List are intentionally lazy-loaded when their
        # tab is opened, because loading all of them makes the visual editor feel
        # sluggish on large QuestDict files.
        self.refresh_selected_views()
        self.on_notebook_tab_changed()

    def refresh_stage_controls(self) -> None:
        stages = []
        if self.source:
            present = {self.stage_for_quest(q) for q in self.source.quests.values()}
            stages = [s for s in self.STAGE_ORDER if s in present]
            stages += sorted(s for s in present if s not in stages)
        if not stages:
            stages = ["Tutorial / TTC"]
        self.stage_combo.configure(values=stages)
        self.stage_list.delete(0, "end")
        for s in stages:
            self.stage_list.insert("end", s)
        if self.stage_var.get() not in stages:
            # Default to Tutorial/TTC when present; otherwise first available section.
            self.stage_var.set("Tutorial / TTC" if "Tutorial / TTC" in stages else stages[0])
            self.stage_combo.set(self.stage_var.get())
        try:
            idx = stages.index(self.stage_var.get())
            self.stage_list.selection_clear(0, "end")
            self.stage_list.selection_set(idx)
            self.stage_list.see(idx)
        except ValueError:
            pass

    def refresh_visual_flow(self) -> None:
        self.canvas.delete("all")
        self.card_items.clear()
        self.card_by_item.clear()
        if not self.source:
            self.canvas.create_text(60, 40, text="Open a Toontown source root to begin.", fill="#1f4e79", anchor="nw", font=("Segoe UI", 15, "bold"))
            return
        starts = self.filtered_chain_starts()
        if not starts:
            self.canvas.create_text(60, 40, text="No tasks match this view/search.", fill="#1f4e79", anchor="nw", font=("Segoe UI", 15, "bold"))
            self.canvas.configure(scrollregion=(0, 0, 900, 500))
            return
        z = self.zoom_var.get()
        x0 = int(34 * z)
        y = int(36 * z)
        max_x = 1000
        for root_id in starts:
            levels = self.chain_levels(root_id)
            title = f"Chain {root_id} • {self.stage_for_quest(self.source.quests[root_id])} • {self.chain_step_count(root_id)} step(s)"
            self.canvas.create_text(x0, y, text=title, fill="#1f4e79", anchor="nw", font=("Segoe UI", max(10, int(11 * z)), "bold"))
            y += int(28 * z)
            branch_rows = max(1, max((len(level) for level in levels), default=1))
            for col, level in enumerate(levels):
                x = x0 + int(col * (self.CARD_W + self.CARD_GAP_X) * z)
                max_x = max(max_x, x + int(self.CARD_W * z) + 60)
                for row, qid in enumerate(level):
                    cy = y + int(row * (self.CARD_H + 18) * z)
                    self.draw_quest_card(qid, x, cy, z)
                    # connector from previous level to current level
                    if col > 0:
                        px = x - int(self.CARD_GAP_X * z) + int(self.CARD_W * z)
                        py = cy + int(self.CARD_H * z / 2)
                        self.canvas.create_line(px + 8, py, x - 10, py, fill="#61758b", width=max(1, int(2 * z)), arrow="last")
            y += int((branch_rows * (self.CARD_H + 18) + self.CARD_GAP_Y) * z)
        self.canvas.configure(scrollregion=(0, 0, max_x, max(y + 80, 600)))
        self.highlight_selected_card()
        self.refresh_card_preview()

    def draw_quest_card(self, qid: int, x: int, y: int, z: float = 1.0) -> None:
        if not self.source or qid not in self.source.quests:
            return
        q = self.source.quests[qid]
        w = int(self.CARD_W * z)
        h = int(self.CARD_H * z)
        selected = qid == self.current_quest_id
        for_fun = self.is_for_fun_quest(qid)
        obsolete = extract_expr(q.start) == "OBSOLETE"
        fill = "#f5efe1" if not for_fun else "#e8f3ff"
        outline = "#4d7fb8" if selected else ("#9d8360" if not for_fun else "#5e8fc3")
        if obsolete:
            fill = "#ddd7d0"
            outline = "#8c7f75"
        line_w = 4 if selected else 2
        ids: List[int] = []
        ids.append(self.round_rect(x, y, x + w, y + h, int(16 * z), fill=fill, outline=outline, width=line_w))
        top_fill = "#d9b46d" if not for_fun else "#8fc7f7"
        if obsolete:
            top_fill = "#b9aca0"
        ids.append(self.round_rect(x + 6, y + 6, x + w - 6, y + int(36 * z), int(11 * z), fill=top_fill, outline=top_fill, width=1))
        title = f"ToonTask #{qid}"
        ids.append(self.canvas.create_text(x + int(14 * z), y + int(13 * z), text=title, anchor="nw", fill="#1a2028", font=("Segoe UI", max(8, int(10 * z)), "bold")))
        ids.append(self.canvas.create_text(x + w - int(14 * z), y + int(13 * z), text=friendly(q.start), anchor="ne", fill="#1a2028", font=("Segoe UI", max(8, int(9 * z)), "bold")))
        summary = self.quest_summary(q)
        reward = self.reward_summary_expr(self.final_reward_expr(qid) or q.reward)
        npc = f"{self.npc_label(q.from_npc)} → {self.npc_label(q.to_npc)}"
        ids.append(self.canvas.create_text(x + int(16 * z), y + int(48 * z), text=one_line(summary, 110), anchor="nw", fill="#202733", font=("Segoe UI", max(8, int(10 * z)), "bold"), width=w - int(32 * z)))
        ids.append(self.canvas.create_text(x + int(16 * z), y + int(112 * z), text=one_line(npc, 60), anchor="nw", fill="#475363", font=("Segoe UI", max(7, int(9 * z))), width=w - int(32 * z)))
        ids.append(self.canvas.create_text(x + int(16 * z), y + int(140 * z), text=one_line("Reward: " + reward, 80), anchor="nw", fill="#2a5f3e", font=("Segoe UI", max(7, int(9 * z)), "bold"), width=w - int(32 * z)))
        self.card_items[qid] = ids
        for item in ids:
            self.card_by_item[item] = qid
            self.canvas.tag_bind(item, "<Button-1>", lambda e, quest_id=qid: self.select_quest(quest_id, center=False))
            self.canvas.tag_bind(item, "<Enter>", lambda e, quest_id=qid: self.show_card_tooltip(quest_id, e))
            self.canvas.tag_bind(item, "<Leave>", lambda e: self.tooltip.hide() if self.tooltip else None)

    def round_rect(self, x1, y1, x2, y2, r, **kwargs):
        points = [
            x1 + r, y1,
            x2 - r, y1,
            x2, y1,
            x2, y1 + r,
            x2, y2 - r,
            x2, y2,
            x2 - r, y2,
            x1 + r, y2,
            x1, y2,
            x1, y2 - r,
            x1, y1 + r,
            x1, y1,
        ]
        return self.canvas.create_polygon(points, smooth=True, **kwargs)

    def show_card_tooltip(self, qid: int, event) -> None:
        if not self.source or not self.tooltip or qid not in self.source.quests:
            return
        q = self.source.quests[qid]
        text = (
            f"ToonTask #{qid}\n"
            f"Area: {self.stage_for_quest(q)}\n"
            f"Task: {self.quest_summary(q)}\n"
            f"From: {self.npc_label(q.from_npc)}\n"
            f"To: {self.npc_label(q.to_npc)}\n"
            f"Reward on this step: {self.reward_summary_expr(q.reward)}\n"
            f"Final chain reward: {self.reward_summary_expr(self.final_reward_expr(qid) or q.reward)}\n"
            f"Next: {self.next_label(q.next_quest)}\n"
            f"Dialog: {one_line(q.dialog, 90)}"
        )
        self.tooltip.show(text, event.x_root, event.y_root)

    def refresh_card_preview(self) -> None:
        self.card_preview.delete("all")
        if not self.source or self.current_quest_id not in self.source.quests:
            self.card_preview.create_text(12, 18, text="No task selected", anchor="nw", fill="#1f4e79", font=("Segoe UI", 12, "bold"))
            return
        # Draw a compact in-game style card without registering click bindings.
        qid = self.current_quest_id
        q = self.source.quests[qid]
        self.card_preview.create_rectangle(10, 10, 310, 204, fill="#f7efd9", outline="#d2a957", width=3)
        self.card_preview.create_rectangle(18, 18, 302, 48, fill="#d9b46d", outline="#d9b46d")
        self.card_preview.create_text(28, 25, text=f"ToonTask #{qid}", anchor="nw", fill="#1a2028", font=("Segoe UI", 11, "bold"))
        self.card_preview.create_text(28, 58, text=one_line(self.quest_summary(q), 110), anchor="nw", fill="#202733", font=("Segoe UI", 10, "bold"), width=264)
        self.card_preview.create_text(28, 126, text=one_line(f"{self.npc_label(q.from_npc)} → {self.npc_label(q.to_npc)}", 56), anchor="nw", fill="#465567", font=("Segoe UI", 9), width=264)
        self.card_preview.create_text(28, 152, text=one_line("Reward: " + self.reward_summary_expr(self.final_reward_expr(qid) or q.reward), 90), anchor="nw", fill="#2a5f3e", font=("Segoe UI", 9, "bold"), width=264)

    def highlight_selected_card(self) -> None:
        if not self.current_quest_id:
            return
        for qid, items in self.card_items.items():
            for item in items[:1]:
                if qid == self.current_quest_id:
                    self.canvas.itemconfigure(item, outline="#4d7fb8", width=4)
                else:
                    # Don't try to recreate the exact color; refresh redraws accurately.
                    self.canvas.itemconfigure(item, width=2)

    # ------------------------------------------------------------------
    # Selection and navigation
    # ------------------------------------------------------------------
    def select_quest(self, quest_id: int, center: bool = True) -> None:
        if not self.source or quest_id not in self.source.quests:
            return
        self.current_quest_id = quest_id
        self.load_selected_into_fields()
        self.refresh_selected_views()
        if self.notebook.select() == str(self.list_tab):
            self.refresh_quest_tree_selection()
        if center:
            if quest_id not in self.card_items and self.source:
                root = self.chain_root(quest_id) or quest_id
                if root in self.source.quests:
                    wanted_stage = self.stage_for_quest(self.source.quests[root])
                    if self.stage_var.get() != wanted_stage:
                        self.stage_var.set(wanted_stage)
                        self.stage_combo.set(wanted_stage)
                        self.refresh_visual_flow()
            self.center_selected_card()

    def load_selected_into_fields(self) -> None:
        if not self.source or self.current_quest_id not in self.source.quests:
            return
        q = self.source.quests[self.current_quest_id]
        self.quest_id_var.set(str(q.quest_id))
        self.tier_var.set(labeled(q.tier))
        self.start_var.set(labeled(q.start))
        self.from_var.set(labeled(q.from_npc, self.npc_label(q.from_npc)))
        self.to_var.set(labeled(q.to_npc, self.npc_label(q.to_npc)))
        self.reward_var.set(labeled(q.reward, self.reward_summary_expr(q.reward)))
        next_ids = self.next_ids(q.next_quest)
        next_label = None
        if len(next_ids) == 1 and next_ids[0] in self.source.quests:
            next_label = one_line(self.quest_summary(self.source.quests[next_ids[0]]), 70)
        self.next_var.set(labeled(q.next_quest, next_label))
        self.dialog_var.set(q.dialog)
        self.raw_dialog_text.set(q.dialog)
        self.task_class_var.set(labeled(q.task_class, TASK_CLASS_LABELS.get(q.task_class)))
        self.raw_task_text.set(q.task_expr())
        self.rebuild_task_fields(q)

    def refresh_selected_views(self) -> None:
        self.refresh_card_preview()
        self.highlight_selected_card()
        if self.source and self.current_quest_id in self.source.quests:
            root = self.chain_root(self.current_quest_id)
            count = self.chain_step_count(root) if root else 1
            final = self.final_reward_expr(root) if root else self.source.quests[self.current_quest_id].reward
            details = f"Chain root: {root} • Chain steps: {count} • Final reward: {self.reward_summary_expr(final or 'NA')}"
            reward_id = int_from_expr(final or "")
            if reward_id is not None:
                occurrences = self.source.required_reward_occurrences(str(reward_id))
                if occurrences:
                    same_tier_alternatives = 0
                    root_tier = extract_expr(self.source.quests[root].tier) if root in self.source.quests else ""
                    for qid, candidate in self.source.quests.items():
                        if extract_expr(candidate.start) != "Start" or extract_expr(candidate.tier) != root_tier:
                            continue
                        if extract_expr(self.final_reward_expr(qid) or "") == str(reward_id):
                            same_tier_alternatives += 1
                    details += f" • Required slot • {same_tier_alternatives} objective option(s)"
            self.chain_info_var.set(details)
        else:
            self.chain_info_var.set("No task selected")

    def go_previous_quest(self) -> None:
        if not self.current_quest_id:
            return
        prevs = self.predecessors(self.current_quest_id)
        if not prevs:
            self.status_var.set("This is the first step in its chain.")
            return
        if len(prevs) == 1:
            self.select_quest(prevs[0])
            return
        self.choose_branch(prevs, "Choose previous branch")

    def go_next_quest(self) -> None:
        if not self.source or not self.current_quest_id:
            return
        nexts = self.next_ids(self.source.quests[self.current_quest_id].next_quest)
        if not nexts:
            self.status_var.set("This is the last step in its chain.")
            return
        if len(nexts) == 1:
            self.select_quest(nexts[0])
            return
        self.choose_branch(nexts, "Choose next branch")

    def choose_branch(self, ids: List[int], title: str) -> None:
        win = tk.Toplevel(self)
        win.title(title)
        win.transient(self)
        win.grab_set()
        win.configure(background=TOON_COLORS['panel'])
        ttk.Label(win, text=title, style="Panel.TLabel", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=12, pady=(12, 6))
        box = tk.Listbox(win, width=74, height=min(12, len(ids)), bg=TOON_COLORS['field'], fg=TOON_COLORS['text'], selectbackground=TOON_COLORS['selected'], highlightthickness=0)
        box.pack(fill="both", expand=True, padx=12, pady=6)
        for qid in ids:
            q = self.source.quests.get(qid) if self.source else None
            box.insert("end", f"{qid}: {self.quest_summary(q) if q else 'missing quest'}")
        def accept():
            sel = box.curselection()
            if sel:
                self.select_quest(ids[sel[0]])
            win.destroy()
        ttk.Button(win, text="Open Selected", command=accept).pack(anchor="e", padx=12, pady=(4, 12))
        box.bind("<Double-Button-1>", lambda _e: accept())

    def center_selected_chain(self) -> None:
        if not self.current_quest_id:
            return
        root = self.chain_root(self.current_quest_id)
        if self.source and root in self.source.quests:
            wanted_stage = self.stage_for_quest(self.source.quests[root])
            if self.stage_var.get() != wanted_stage:
                self.stage_var.set(wanted_stage)
                self.stage_combo.set(wanted_stage)
        self.refresh_visual_flow()
        self.center_selected_card()

    def center_selected_card(self) -> None:
        if not self.current_quest_id or self.current_quest_id not in self.card_items:
            return
        item = self.card_items[self.current_quest_id][0]
        bbox = self.canvas.bbox(item)
        if not bbox:
            return
        sr = self.canvas.cget("scrollregion").split()
        if len(sr) == 4:
            x1, y1, x2, y2 = map(float, sr)
            cx = (bbox[0] + bbox[2]) / 2
            cy = (bbox[1] + bbox[3]) / 2
            width = max(1, x2 - x1)
            height = max(1, y2 - y1)
            self.canvas.xview_moveto(max(0, (cx - self.canvas.winfo_width() / 2) / width))
            self.canvas.yview_moveto(max(0, (cy - self.canvas.winfo_height() / 2) / height))

    # ------------------------------------------------------------------
    # Data helpers
    # ------------------------------------------------------------------
    def stage_for_quest(self, q: QuestEntry) -> str:
        cached = self._stage_cache.get(q.quest_id)
        if cached:
            return cached
        tier = extract_expr(q.tier)
        if "DD_TIER" in tier:
            stage = "Donald's Dock"
        elif "DG_TIER" in tier:
            stage = "Daisy Gardens"
        elif "MM_TIER" in tier:
            stage = "Minnie's Melodyland"
        elif "BR_TIER" in tier:
            stage = "The Brrrgh"
        elif "DL_TIER" in tier:
            stage = "Donald's Dreamland"
        elif "LAWBOT_HQ_TIER" in tier:
            stage = "Lawbot HQ"
        elif "BOSSBOT_HQ_TIER" in tier:
            stage = "Bossbot HQ"
        elif "ELDER_TIER" in tier or "LOOPING_FINAL_TIER" in tier:
            stage = "Elder / Endgame"
        elif "TT_TIER" in tier or tier in {"0", "1", "2", "3"}:
            stage = "Tutorial / TTC"
        else:
            stage = "Other"
        self._stage_cache[q.quest_id] = stage
        return stage

    def next_ids(self, next_expr: str) -> List[int]:
        expr = extract_expr(next_expr)
        if expr in self._next_cache:
            return list(self._next_cache[expr])
        if expr in ("", "NA", "OBSOLETE"):
            result: List[int] = []
        else:
            result = []
            try:
                value = ast.literal_eval(expr)
                if isinstance(value, int):
                    result = [value]
                elif isinstance(value, tuple):
                    result = [int(v) for v in value if isinstance(v, int)]
            except Exception:
                pass
            if not result and re.fullmatch(r"\d+", expr):
                result = [int(expr)]
        self._next_cache[expr] = list(result)
        return result

    def predecessors(self, quest_id: int) -> List[int]:
        if not self.source:
            return []
        if not self._predecessor_cache:
            for qid, q in self.source.quests.items():
                for nid in self.next_ids(q.next_quest):
                    self._predecessor_cache.setdefault(nid, []).append(qid)
            for ids in self._predecessor_cache.values():
                ids.sort()
        return list(self._predecessor_cache.get(quest_id, []))

    def chain_root(self, quest_id: int) -> Optional[int]:
        if quest_id in self._chain_root_cache:
            return self._chain_root_cache[quest_id]
        if not self.source or quest_id not in self.source.quests:
            self._chain_root_cache[quest_id] = None
            return None
        seen = set()
        cur = quest_id
        best = cur
        while cur not in seen:
            seen.add(cur)
            q = self.source.quests.get(cur)
            if q and extract_expr(q.start) == "Start":
                best = cur
            prevs = self.predecessors(cur)
            if not prevs:
                self._chain_root_cache[quest_id] = best
                return best
            cur = prevs[0]
            best = cur
        self._chain_root_cache[quest_id] = best
        return best

    def chain_levels(self, root_id: int, max_depth: int = 24) -> List[List[int]]:
        if root_id in self._chain_levels_cache:
            return [list(level) for level in self._chain_levels_cache[root_id]]
        if not self.source or root_id not in self.source.quests:
            return []
        levels: List[List[int]] = [[root_id]]
        seen = {root_id}
        frontier = [root_id]
        for _ in range(max_depth):
            nxt: List[int] = []
            for qid in frontier:
                q = self.source.quests.get(qid)
                if not q:
                    continue
                for nid in self.next_ids(q.next_quest):
                    if nid in self.source.quests and nid not in nxt:
                        nxt.append(nid)
            nxt = [n for n in nxt if n not in seen]
            if not nxt:
                break
            levels.append(nxt)
            seen.update(nxt)
            frontier = nxt
        self._chain_levels_cache[root_id] = [list(level) for level in levels]
        return levels

    def chain_ids(self, root_id: int) -> List[int]:
        """Return every quest step reachable from a chain root, in display order."""
        return [qid for level in self.chain_levels(root_id) for qid in level]

    def chain_terminal_ids(self, root_id: int) -> List[int]:
        if not self.source:
            return []
        ids = set(self.chain_ids(root_id))
        terminals: List[int] = []
        for qid in ids:
            q = self.source.quests.get(qid)
            if not q:
                continue
            internal_next = [nid for nid in self.next_ids(q.next_quest) if nid in ids]
            if not internal_next:
                terminals.append(qid)
        return sorted(terminals)

    def _remap_next_expr(self, next_expr: str, id_map: Dict[int, int]) -> str:
        expr = extract_expr(next_expr)
        if expr in ("", "NA", "OBSOLETE"):
            return expr or "NA"
        try:
            value = ast.literal_eval(expr)
        except Exception:
            return expr
        if isinstance(value, int):
            return str(id_map.get(value, value))
        if isinstance(value, tuple):
            mapped = [id_map.get(value_id, value_id) if isinstance(value_id, int) else value_id for value_id in value]
            if len(mapped) == 1:
                return f"({mapped[0]},)"
            return "(" + ", ".join(str(value_id) for value_id in mapped) + ")"
        return expr

    def chain_step_count(self, root_id: Optional[int]) -> int:
        if not root_id:
            return 0
        if root_id not in self._chain_count_cache:
            self._chain_count_cache[root_id] = sum(len(level) for level in self.chain_levels(root_id))
        return self._chain_count_cache[root_id]

    def final_reward_expr(self, quest_id: Optional[int], seen: Optional[set] = None) -> Optional[str]:
        if quest_id is None:
            return None
        if seen is None and quest_id in self._final_reward_cache:
            return self._final_reward_cache[quest_id]
        if not self.source or quest_id not in self.source.quests:
            return None
        seen = seen or set()
        if quest_id in seen:
            return self.source.quests[quest_id].reward
        seen.add(quest_id)
        q = self.source.quests[quest_id]
        nexts = self.next_ids(q.next_quest)
        if not nexts:
            result = q.reward
        else:
            result = self.final_reward_expr(nexts[0], seen) or q.reward
        if len(seen) == 1:
            self._final_reward_cache[quest_id] = result
        return result

    def is_for_fun_quest(self, quest_id: int) -> bool:
        if quest_id in self._for_fun_cache:
            return self._for_fun_cache[quest_id]
        if not self.source or quest_id not in self.source.quests:
            return False
        q = self.source.quests[quest_id]
        reward_exprs = {extract_expr(q.reward), extract_expr(self.final_reward_expr(quest_id) or "")}
        result = False
        for expr in reward_exprs:
            rid = int_from_expr(expr)
            if rid is not None:
                reward = self.source.rewards.get(rid)
                if reward and reward.reward_class.startswith("ForFun"):
                    result = True
                    break
                if rid in getattr(self.source, "optional_reward_ids", set()):
                    result = True
                    break
                # Classic optional / just-for-fun rewards tend to live in these bands.
                if 2000 <= rid < 3000:
                    result = True
                    break
            if "ForFunTaskRewards" in expr:
                result = True
                break
        self._for_fun_cache[quest_id] = result
        return result

    def filtered_chain_starts(self) -> List[int]:
        if not self.source:
            return []
        query = self.search_var.get().strip().lower()
        stage = self.stage_var.get()
        section = self.section_var.get()
        starts: List[int] = []
        for qid, q in sorted(self.source.quests.items()):
            if extract_expr(q.start) != "Start":
                continue
            if not self.show_obsolete_var.get() and extract_expr(q.start) == "OBSOLETE":
                continue
            if self.stage_for_quest(q) != stage:
                continue
            is_fun = self.is_for_fun_quest(qid)
            if section == "Storyline Progression" and is_fun:
                continue
            if section == "For Fun Tasks" and not is_fun:
                continue
            chain_text = self.chain_search_blob(qid).lower()
            if query and query not in chain_text:
                continue
            starts.append(qid)
        return starts

    def chain_search_blob(self, root_id: int) -> str:
        if root_id in self._chain_search_cache:
            return self._chain_search_cache[root_id]
        if not self.source:
            return ""
        parts: List[str] = []
        for level in self.chain_levels(root_id):
            for qid in level:
                q = self.source.quests.get(qid)
                if q:
                    parts.extend([str(qid), q.tier, q.start, q.task_class, " ".join(q.task_args), q.from_npc, q.to_npc, q.reward, q.next_quest, self.quest_summary(q), self.npc_label(q.from_npc), self.npc_label(q.to_npc), self.reward_summary_expr(q.reward)])
        blob = " ".join(parts)
        self._chain_search_cache[root_id] = blob
        return blob

    def npc_label(self, expr: str) -> str:
        if not self.source:
            return friendly(expr)
        raw = extract_expr(expr)
        if raw in FRIENDLY_EXPR:
            return FRIENDLY_EXPR[raw]
        nid = int_from_expr(raw)
        if nid is not None:
            return self.source.npc_names.get(nid, f"NPC {nid}")
        return friendly(raw)

    def next_label(self, expr: str) -> str:
        """Friendly text for a Next field: '#110 (Ride the trolley)'."""
        e = extract_expr(expr or "NA")
        if e in ("", "NA"):
            return "nothing (end of chain)"
        ids = self.next_ids(e)
        if not ids:
            return e
        parts = []
        for nid in ids:
            q = self.source.quests.get(nid) if self.source else None
            parts.append(f"#{nid} ({one_line(self.quest_summary(q), 50)})" if q else f"#{nid}")
        return ", ".join(parts)

    def reward_summary_expr(self, expr: str) -> str:
        if not self.source:
            return friendly(expr)
        raw = extract_expr(expr or "NA")
        if raw == "NA":
            return "No reward"
        if raw in ("Any", "AnyCashbotSuitPart", "AnyLawbotSuitPart", "AnyBossbotSuitPart"):
            return friendly(raw)
        rid = int_from_expr(raw)
        if rid is not None and rid in self.source.rewards:
            return self.source.rewards[rid].summary()
        if "ForFunTaskRewards" in raw:
            return raw
        return friendly(raw)

    # ------------------------------------------------------------------
    # Editing quest fields / task fields
    # ------------------------------------------------------------------
    def apply_basic_fields(self) -> None:
        if not self.source or self.current_quest_id not in self.source.quests:
            return
        q = self.source.quests[self.current_quest_id]
        q.tier = extract_expr(self.tier_var.get())
        q.start = extract_expr(self.start_var.get())
        q.from_npc = extract_expr(self.from_var.get())
        q.to_npc = extract_expr(self.to_var.get())
        q.reward = extract_expr(self.reward_var.get())
        q.next_quest = extract_expr(self.next_var.get())
        q.dialog = extract_expr(self.dialog_var.get())
        for field, expr in [("Tier", q.tier), ("Start", q.start), ("From NPC", q.from_npc), ("To NPC", q.to_npc), ("Reward", q.reward), ("Next", q.next_quest), ("Dialog", q.dialog)]:
            err = ensure_expr(expr, field)
            if err:
                messagebox.showerror("Invalid field", err)
                return
        self.mark_dirty("Task fields updated")
        self.refresh_all()
        self.select_quest(q.quest_id, center=False)

    def apply_all_detail_fields(self) -> None:
        self.apply_basic_fields()
        self.apply_task_builder(silent=True)
        self.apply_dialog(silent=True)
        self.refresh_all()

    def rebuild_task_fields(self, q: Optional[QuestEntry] = None) -> None:
        for child in self.task_fields_frame.winfo_children():
            child.destroy()
        self.task_vars.clear()
        cls = extract_expr(self.task_class_var.get()) or (q.task_class if q else "VisitQuest")
        schema = TASK_SCHEMAS.get(cls, [])
        args = list(q.task_args if q and q.task_class == cls else [])
        for i, (name, label, kind, default) in enumerate(schema):
            value = args[i] if i < len(args) else default
            var = tk.StringVar(value=labeled(value, self._task_arg_label(kind, value)))
            self.task_vars[name] = var
            self._form_field(self.task_fields_frame, i, label, var, kind=kind, on_select=self.apply_task_builder)
        if not schema:
            ttk.Label(self.task_fields_frame, text="This task type has no extra arguments.", style="Panel.TLabel").grid(row=0, column=0, sticky="w", padx=6, pady=6)

    def on_task_class_selected(self) -> None:
        """Picking a new task type rebuilds the argument fields and applies immediately."""
        self.rebuild_task_fields()
        if self.source and self.current_quest_id in self.source.quests and not self.raw_mode_var.get():
            self.apply_task_builder()

    def apply_task_builder(self, silent: bool = False) -> None:
        if not self.source or self.current_quest_id not in self.source.quests:
            return
        q = self.source.quests[self.current_quest_id]
        if self.raw_mode_var.get():
            self.apply_raw_task(silent=silent)
            return
        cls = extract_expr(self.task_class_var.get())
        if cls not in TASK_SCHEMAS:
            if not silent:
                messagebox.showerror("Invalid task type", f"Unknown task type: {cls}")
            return
        args = [extract_expr(var.get()) for var in self.task_vars.values()]
        for i, arg in enumerate(args):
            err = ensure_expr(arg, f"Task arg {i + 1}")
            if err:
                if not silent:
                    messagebox.showerror("Invalid task argument", err)
                return
        if cls == "FishQuest" and self.source and len(args) >= 3:
            available = self.source.fish_available_at(args[2], args[0])
            if available is False:
                fish_name = self.source.fish_type_names.get(args[2], args[2])
                location_name = location_label(args[0])
                if not silent:
                    messagebox.showerror(
                        "Fish unavailable here",
                        f"{fish_name} cannot be caught at {location_name}. "
                        "Choose a compatible fish or playground so the task cannot become impossible.",
                    )
                return
        q.task_class = cls
        q.task_args = args
        self.raw_task_text.set(q.task_expr())
        self.mark_dirty("Task objective updated")
        if not silent:
            self.refresh_all()
            self.select_quest(q.quest_id, center=False)

    def apply_raw_task(self, silent: bool = False) -> None:
        if not self.source or self.current_quest_id not in self.source.quests:
            return
        raw = self.raw_task_text.get().strip()
        try:
            node = ast.parse(raw, mode="eval").body
            if not isinstance(node, ast.Tuple) or not node.elts:
                raise ValueError("Raw task must be a tuple, like (CogQuest, Anywhere, 4, Any)")
            q = self.source.quests[self.current_quest_id]
            q.task_class = ast.unparse(node.elts[0]).strip()
            q.task_args = [ast.unparse(e).strip() for e in node.elts[1:]]
            self.task_class_var.set(labeled(q.task_class, TASK_CLASS_LABELS.get(q.task_class)))
            self.rebuild_task_fields(q)
            self.mark_dirty("Raw task tuple applied")
            if not silent:
                self.refresh_all()
                self.select_quest(q.quest_id, center=False)
        except Exception as exc:
            if not silent:
                messagebox.showerror("Invalid raw task", str(exc))

    def apply_dialog(self, silent: bool = False) -> None:
        if not self.source or self.current_quest_id not in self.source.quests:
            return
        raw = self.raw_dialog_text.get().strip() or "DefaultDialog"
        err = ensure_expr(raw, "Dialog")
        if err:
            if not silent:
                messagebox.showerror("Invalid dialog", err)
            return
        q = self.source.quests[self.current_quest_id]
        q.dialog = raw
        self.dialog_var.set(raw)
        self.mark_dirty("Dialog updated")
        if not silent:
            self.refresh_all()
            self.select_quest(q.quest_id, center=False)

    # ------------------------------------------------------------------
    # Quest create / duplicate / delete
    # ------------------------------------------------------------------
    def next_free_quest_id(self, minimum: int = CUSTOM_QUEST_ID_MIN) -> int:
        """Return the first unused quest ID in the network-safe custom range.

        Do not base allocation on the largest existing quest ID: older editor
        versions could create IDs above uint16 (for example 90000), and allowing
        one of those entries to move the allocation cursor would make every new
        quest unsafe as well.
        """
        minimum = max(CUSTOM_QUEST_ID_MIN, int(minimum))
        if minimum > MAX_QUEST_ID:
            raise ValueError(
                f"Quest IDs must be between {CUSTOM_QUEST_ID_MIN} and {MAX_QUEST_ID}; "
                "NPC quest choices serialize them as uint16."
            )
        used = set(self.source.quests) if self.source else set()
        for qid in range(minimum, MAX_QUEST_ID + 1):
            if qid not in used:
                return qid
        raise ValueError(
            f"No free network-safe custom quest IDs remain in "
            f"{CUSTOM_QUEST_ID_MIN}-{MAX_QUEST_ID}."
        )

    def new_start_chain(self) -> None:
        if not self.source:
            return
        qid = self.next_free_quest_id()
        q = QuestEntry(qid, "TT_TIER", "Start", "VisitQuest", [], "Any", "ToonHQ", "NA", "NA", "DefaultDialog")
        self.source.quests[qid] = q
        self.current_quest_id = qid
        self.mark_dirty("New start chain created")
        self.refresh_all()
        self.select_quest(qid)

    def _replace_next_id(self, next_expr: str, old_id: int, new_id: int) -> str:
        """Swap old_id for new_id inside a Next expression, preserving single-id vs.
        branch-tuple form. Used when splicing a step into an existing chain."""
        ids = self.next_ids(next_expr)
        if old_id not in ids:
            return next_expr
        ids = [new_id if i == old_id else i for i in ids]
        if not ids:
            return "NA"
        if len(ids) == 1:
            return str(ids[0])
        return "(" + ", ".join(str(i) for i in ids) + ")"

    def _blank_step(self, qid: int, tier: str, start: str, from_npc: str, to_npc: str, next_quest: str) -> QuestEntry:
        """A fresh, ready-to-fill step that inherits chain context but carries no objective
        (a plain VisitQuest) — so an inserted step starts clean instead of a full clone."""
        return QuestEntry(
            quest_id=qid,
            tier=tier,
            start=start,
            task_class="VisitQuest",
            task_args=[],
            from_npc=from_npc,
            to_npc=to_npc,
            reward="NA",
            next_quest=next_quest,
            dialog="DefaultDialog",
        )

    def insert_step_after(self) -> None:
        """Insert a blank step immediately AFTER the selected one. The new step takes over
        whatever the current step pointed at, so the rest of the chain is never orphaned."""
        if not self.source or self.current_quest_id not in self.source.quests:
            return
        current = self.source.quests[self.current_quest_id]
        qid = self.next_free_quest_id()
        q = self._blank_step(qid, current.tier, "Cont", current.to_npc, "Same", current.next_quest)
        self.source.quests[qid] = q
        current.next_quest = str(qid)
        self.current_quest_id = qid
        self.mark_dirty(f"Inserted step #{qid} after #{current.quest_id}")
        self.refresh_all()
        self.select_quest(qid)

    def insert_step_before(self) -> None:
        """Insert a blank step immediately BEFORE the selected one. Every predecessor is
        re-pointed at the new step, and chain-root/Start status is carried over, so no
        existing link is orphaned."""
        if not self.source or self.current_quest_id not in self.source.quests:
            return
        current = self.source.quests[self.current_quest_id]
        preds = self.predecessors(current.quest_id)
        qid = self.next_free_quest_id()
        if preds:
            start = "Cont"
        else:
            # current was the head of its chain; the new step becomes the head.
            start = current.start
            current.start = "Cont"
        q = self._blank_step(qid, current.tier, start, current.from_npc, "Same", str(current.quest_id))
        for pid in preds:
            p = self.source.quests[pid]
            p.next_quest = self._replace_next_id(p.next_quest, current.quest_id, qid)
        self.source.quests[qid] = q
        self.current_quest_id = qid
        self.mark_dirty(f"Inserted step #{qid} before #{current.quest_id}")
        self.refresh_all()
        self.select_quest(qid)

    # Backwards-compatible alias for older wiring / muscle memory.
    def new_next_step(self) -> None:
        self.insert_step_after()

    def duplicate_quest(self) -> None:
        if not self.source or self.current_quest_id not in self.source.quests:
            return
        qid = self.next_free_quest_id()
        self.source.quests[qid] = self.source.quests[self.current_quest_id].clone(qid)
        self.source.quests[qid].next_quest = "NA"
        self.current_quest_id = qid
        self.mark_dirty("Task duplicated")
        self.refresh_all()
        self.select_quest(qid)

    def _custom_reward_is_already_unique(self, tier_expr: str, reward_id: int) -> bool:
        """Whether a custom reward already represents one required reward slot.

        Multiple Start quests may intentionally share that one slot; those are
        alternative objectives, not duplicate rewards in the progression list.
        """
        if not self.source or reward_id < CUSTOM_REWARD_ID_MIN:
            return False
        occurrences = self.source.required_reward_occurrences(str(reward_id))
        return len(occurrences) == 1 and extract_expr(occurrences[0][0]) == extract_expr(tier_expr)

    def _make_unique_required_reward(self, show_message: bool = True) -> Optional[int]:
        if not self.source or self.current_quest_id not in self.source.quests:
            return None
        root_id = self.chain_root(self.current_quest_id) or self.current_quest_id
        root = self.source.quests[root_id]
        terminal_ids = self.chain_terminal_ids(root_id)
        if not terminal_ids:
            terminal_ids = [root_id]
        terminal_rewards = {extract_expr(self.source.quests[qid].reward) for qid in terminal_ids}
        if len(terminal_rewards) != 1:
            messagebox.showerror(
                "Mixed final rewards",
                "This chain has branches with different final rewards. Make every ending use the same reward before creating a unique progression reward.",
            )
            return None
        old_reward_expr = next(iter(terminal_rewards))
        old_reward_id = int_from_expr(old_reward_expr)
        if old_reward_id is None or old_reward_id not in self.source.rewards:
            messagebox.showerror(
                "Choose a real reward first",
                "Select a normal static reward on the final task step first, such as 102 (+3 max Laff). The tool will clone it and assign the new ID automatically.",
            )
            return None
        if self._custom_reward_is_already_unique(root.tier, old_reward_id):
            if show_message:
                messagebox.showinfo(
                    "Already unique",
                    f"Reward #{old_reward_id} is already a unique required reward in {friendly(root.tier)}. No additional progression entry was added.",
                )
            return old_reward_id

        new_reward_id = self.next_free_reward_id(CUSTOM_REWARD_ID_MIN)
        self.source.rewards[new_reward_id] = self.source.rewards[old_reward_id].clone(new_reward_id)
        for qid in terminal_ids:
            self.source.quests[qid].reward = str(new_reward_id)
        _index, placement = self.source.add_required_reward(root.tier, str(new_reward_id), old_reward_expr)
        self.current_reward_id = new_reward_id
        self.mark_dirty(f"Created unique required reward #{new_reward_id}")
        self.refresh_all()
        self.select_quest(self.current_quest_id, center=False)
        if show_message:
            messagebox.showinfo(
                "Unique extra reward created",
                f"Created reward #{new_reward_id}: {self.source.rewards[new_reward_id].summary()}.\n\n"
                f"It was added to {friendly(root.tier)} ({placement}) and assigned to the end of this task chain. "
                "Saving Quests.py will write RewardDict and RequiredRewardTrackDict automatically.",
            )
        return new_reward_id

    def make_unique_required_reward(self) -> None:
        self._make_unique_required_reward(show_message=True)

    def add_alternative_objective(self) -> None:
        """Duplicate the selected whole chain as another objective for one reward slot."""
        if not self.source or self.current_quest_id not in self.source.quests:
            return
        root_id = self.chain_root(self.current_quest_id) or self.current_quest_id
        self.current_quest_id = root_id
        reward_id = self._make_unique_required_reward(show_message=False)
        if reward_id is None:
            return
        # Re-resolve after reward creation because mark_dirty invalidates caches.
        root_id = self.chain_root(self.current_quest_id) or self.current_quest_id
        old_ids = self.chain_ids(root_id)
        if not old_ids:
            old_ids = [root_id]
        id_map: Dict[int, int] = {}
        for old_id in old_ids:
            id_map[old_id] = self.next_free_quest_id()
            # Reserve immediately so the next generated ID cannot repeat.
            self.source.quests[id_map[old_id]] = self.source.quests[old_id].clone(id_map[old_id])
        for old_id, new_id in id_map.items():
            clone = self.source.quests[new_id]
            clone.next_quest = self._remap_next_expr(self.source.quests[old_id].next_quest, id_map)
        new_root_id = id_map[root_id]
        self.current_quest_id = new_root_id
        self.mark_dirty(f"Created alternative objective #{new_root_id} for reward #{reward_id}")
        self.refresh_all()
        self.select_quest(new_root_id)
        messagebox.showinfo(
            "Alternative objective created",
            f"Created a new alternative chain starting at quest #{new_root_id}.\n\n"
            f"Both chains share unique required reward #{reward_id}. Edit the new chain's Task Type and values now. "
            "When this reward slot is reached, the game can choose either objective; the reward is only listed once in the tier.",
        )

    def delete_quest(self) -> None:
        if not self.source or self.current_quest_id not in self.source.quests:
            return
        qid = self.current_quest_id
        if not messagebox.askyesno("Delete ToonTask", f"Delete ToonTask #{qid}? This will also clear any direct Next links pointing to it."):
            return
        for q in self.source.quests.values():
            nexts = self.next_ids(q.next_quest)
            if qid in nexts:
                remaining = [n for n in nexts if n != qid]
                if not remaining:
                    q.next_quest = "NA"
                elif len(remaining) == 1:
                    q.next_quest = str(remaining[0])
                else:
                    q.next_quest = "(" + ", ".join(str(n) for n in remaining) + ")"
        del self.source.quests[qid]
        self.current_quest_id = None
        self.mark_dirty("Task deleted")
        self.refresh_all()

    # ------------------------------------------------------------------
    # Reward editing
    # ------------------------------------------------------------------
    def refresh_reward_tree(self) -> None:
        if not hasattr(self, "reward_tree"):
            return
        self.reward_tree.delete(*self.reward_tree.get_children())
        if not self.source:
            return
        for rid in sorted(self.source.rewards):
            r = self.source.rewards[rid]
            occurrences = self.source.required_reward_occurrences(str(rid))
            required_in = ", ".join(friendly(tier) for tier, _index in occurrences)
            self.reward_tree.insert(
                "",
                "end",
                iid=str(rid),
                text=str(rid),
                values=(r.reward_class, ", ".join(r.args), one_line(required_in, 54), r.summary()),
            )

    def on_reward_select(self, _event=None) -> None:
        if not self.source:
            return
        sel = self.reward_tree.selection()
        if not sel:
            return
        rid = int(sel[0])
        self.current_reward_id = rid
        r = self.source.rewards[rid]
        self.reward_id_var.set(str(r.reward_id))
        self.reward_class_var.set(labeled(r.reward_class))
        self.reward_args_text.set("\n".join(r.args))

    def next_free_reward_id(self, minimum: int = CUSTOM_REWARD_ID_MIN) -> int:
        if not self.source:
            return minimum
        used = set(self.source.rewards)
        for rewards in self.source.required_reward_tracks.values():
            used.update(rid for rid in (int_from_expr(value) for value in rewards) if rid is not None)
        used.update(rid for rid in (int_from_expr(q.reward) for q in self.source.quests.values()) if rid is not None)
        rid = max(minimum, max((value for value in used if value >= minimum), default=minimum - 1) + 1)
        while rid in used and rid <= MAX_REWARD_ID:
            rid += 1
        if rid > MAX_REWARD_ID:
            raise ValueError("No free uint16 custom reward IDs remain.")
        return rid

    def _auto_apply_reward(self) -> None:
        """Apply the reward class picked in the dropdown, if a valid reward ID is set."""
        try:
            int(extract_expr(self.reward_id_var.get()))
        except Exception:
            return
        self.apply_reward()

    def apply_reward(self) -> None:
        if not self.source:
            return
        try:
            rid = int(extract_expr(self.reward_id_var.get()))
        except Exception:
            messagebox.showerror("Invalid reward", "Reward ID must be a number.")
            return
        if rid < 0 or rid > MAX_REWARD_ID:
            messagebox.showerror("Invalid reward", f"Reward ID must be between 0 and {MAX_REWARD_ID}; reward history is stored as uint16.")
            return
        reward_class = extract_expr(self.reward_class_var.get())
        err = ensure_expr(reward_class, "Reward class")
        if err:
            messagebox.showerror("Invalid reward", err)
            return
        args = [line.strip() for line in self.reward_args_text.get().splitlines() if line.strip()]
        for i, arg in enumerate(args):
            err = ensure_expr(arg, f"Reward arg {i + 1}")
            if err:
                messagebox.showerror("Invalid reward arg", err)
                return
        self.source.rewards[rid] = RewardEntry(rid, reward_class, args)
        self.current_reward_id = rid
        self.mark_dirty("Reward updated")
        self.refresh_all()

    def use_selected_reward(self) -> None:
        if not self.source or self.current_reward_id is None or self.current_quest_id not in self.source.quests:
            return
        self.source.quests[self.current_quest_id].reward = str(self.current_reward_id)
        self.reward_var.set(labeled(str(self.current_reward_id), self.reward_summary_expr(str(self.current_reward_id))))
        self.mark_dirty("Reward assigned to selected task")
        self.refresh_all()
        self.select_quest(self.current_quest_id, center=False)

    def new_reward(self) -> None:
        if not self.source:
            return
        rid = self.next_free_reward_id()
        self.source.rewards[rid] = RewardEntry(rid, "MoneyReward", ["100"])
        self.current_reward_id = rid
        self.reward_id_var.set(str(rid))
        self.reward_class_var.set(labeled("MoneyReward"))
        self.reward_args_text.set("100")
        self.mark_dirty("New reward created")
        self.refresh_reward_tree()
        self.reward_tree.selection_set(str(rid))

    def duplicate_reward(self) -> None:
        if not self.source or self.current_reward_id not in self.source.rewards:
            return
        rid = self.next_free_reward_id()
        self.source.rewards[rid] = self.source.rewards[self.current_reward_id].clone(rid)
        self.current_reward_id = rid
        self.mark_dirty("Reward duplicated")
        self.refresh_reward_tree()
        self.reward_tree.selection_set(str(rid))

    def delete_reward(self) -> None:
        if not self.source or self.current_reward_id not in self.source.rewards:
            return
        rid = self.current_reward_id
        if any(extract_expr(q.reward) == str(rid) for q in self.source.quests.values()):
            messagebox.showerror("Reward in use", "This reward is still directly used by at least one task. Change those tasks first.")
            return
        required_occurrences = self.source.required_reward_occurrences(str(rid))
        if required_occurrences:
            tiers = ", ".join(friendly(tier) for tier, _index in required_occurrences)
            messagebox.showerror(
                "Required reward in use",
                f"Reward #{rid} is still in RequiredRewardTrackDict for: {tiers}. Remove or replace that progression slot first.",
            )
            return
        if not messagebox.askyesno("Delete reward", f"Delete reward #{rid}?"):
            return
        del self.source.rewards[rid]
        self.current_reward_id = None
        self.mark_dirty("Reward deleted")
        self.refresh_reward_tree()

    # ------------------------------------------------------------------
    # NPC / list support
    # ------------------------------------------------------------------
    def refresh_npc_tree(self) -> None:
        if not hasattr(self, "npc_tree"):
            return
        self.npc_tree.delete(*self.npc_tree.get_children())
        if not self.source:
            return
        query = self.npc_search_var.get().lower() if hasattr(self, "npc_search_var") else ""
        usage: Dict[int, List[str]] = {}
        for qid, q in self.source.quests.items():
            for expr, label in [(q.from_npc, "from"), (q.to_npc, "to")]:
                nid = int_from_expr(expr)
                if nid is not None:
                    usage.setdefault(nid, []).append(f"{label} #{qid}")
        grouped: Dict[str, List[Tuple[int, str]]] = {}
        for nid, name in self.source.npc_names.items():
            group = self.source.npc_group(nid)
            hay = f"{group} {nid} {name} {' '.join(usage.get(nid, []))}".lower()
            if query and query not in hay:
                continue
            grouped.setdefault(group, []).append((nid, name))

        group_order = {name: i for i, name in enumerate(list(NPC_HOOD_LABELS.values()) + ["Global / Special"])}
        for group in sorted(grouped, key=lambda name: (group_order.get(name, 999), name)):
            group_iid = f"group:{group}"
            self.npc_tree.insert("", "end", iid=group_iid, text=group, values=(f"{len(grouped[group])} NPCs", ""), open=bool(query))
            for nid, name in sorted(grouped[group], key=lambda item: (item[1].lower(), item[0])):
                self.npc_tree.insert(group_iid, "end", iid=str(nid), text=str(nid), values=(name, one_line(", ".join(usage.get(nid, [])), 90)))

    def insert_selected_npc(self, target: str) -> None:
        if not hasattr(self, "npc_tree"):
            return
        sel = self.npc_tree.selection()
        if not sel:
            return
        expr = sel[0]
        if not re.fullmatch(r"\d+", expr):
            return
        if target == "from":
            self.from_var.set(labeled(expr, self.npc_label(expr)))
        else:
            self.to_var.set(labeled(expr, self.npc_label(expr)))
        if self.source and self.current_quest_id in self.source.quests:
            self.apply_basic_fields()
        self.notebook.select(self.visual_tab)

    def refresh_quest_tree(self) -> None:
        if not hasattr(self, "quest_tree"):
            return
        self.quest_tree.delete(*self.quest_tree.get_children())
        if not self.source:
            return
        query = self.list_search_var.get().strip().lower() if hasattr(self, "list_search_var") else ""
        for qid, q in sorted(self.source.quests.items()):
            summary = self.quest_summary(q)
            blob = " ".join([str(qid), q.tier, q.start, q.task_class, q.from_npc, q.to_npc, q.reward, q.next_quest, summary, self.npc_label(q.from_npc), self.npc_label(q.to_npc), self.reward_summary_expr(q.reward)]).lower()
            if query and query not in blob:
                continue
            self.quest_tree.insert("", "end", iid=str(qid), text=str(qid), values=(friendly(q.tier), friendly(q.start), q.task_class, self.npc_label(q.from_npc), self.npc_label(q.to_npc), self.reward_summary_expr(q.reward), q.next_quest, summary))
        self.refresh_quest_tree_selection()

    def refresh_quest_tree_selection(self) -> None:
        if not hasattr(self, "quest_tree") or not self.current_quest_id:
            return
        iid = str(self.current_quest_id)
        if self.quest_tree.exists(iid):
            self.quest_tree.selection_set(iid)
            self.quest_tree.see(iid)

    def on_quest_tree_select(self, _event=None) -> None:
        sel = self.quest_tree.selection()
        if sel:
            self.select_quest(int(sel[0]), center=False)

    def select_from_quest_tree(self) -> None:
        sel = self.quest_tree.selection()
        if not sel:
            return
        qid = int(sel[0])
        if self.source and qid in self.source.quests:
            wanted_stage = self.stage_for_quest(self.source.quests[qid])
            self.stage_var.set(wanted_stage)
            self.stage_combo.set(wanted_stage)
            self.notebook.select(self.visual_tab)
            self.refresh_visual_flow()
            self.select_quest(qid)
            self.center_selected_card()

    # ------------------------------------------------------------------
    # Save / validate
    # ------------------------------------------------------------------
    def validate_all(self) -> None:
        if not self.source:
            return
        problems: List[str] = []
        for qid, q in sorted(self.source.quests.items()):
            if qid < 0 or qid > MAX_QUEST_ID:
                problems.append(
                    f"QuestDict ID {qid} is outside the uint16 range 0-{MAX_QUEST_ID}; "
                    "offering this quest can crash the AI district."
                )
            for field, expr in [("tier", q.tier), ("start", q.start), ("from", q.from_npc), ("to", q.to_npc), ("reward", q.reward), ("next", q.next_quest), ("dialog", q.dialog)]:
                err = ensure_expr(expr, f"Quest {qid} {field}")
                if err:
                    problems.append(err)
            for nid in self.next_ids(q.next_quest):
                if nid < 0 or nid > MAX_QUEST_ID:
                    problems.append(
                        f"Quest {qid} points to out-of-range next quest {nid}; "
                        f"quest IDs must fit uint16 (0-{MAX_QUEST_ID})."
                    )
                if nid not in self.source.quests:
                    problems.append(f"Quest {qid} points to missing next quest {nid}")
            rid = int_from_expr(q.reward)
            if rid is not None and rid not in self.source.rewards and q.reward not in ("NA", "Any", "AnyCashbotSuitPart", "AnyLawbotSuitPart", "AnyBossbotSuitPart"):
                problems.append(f"Quest {qid} uses reward {rid}, but it is not in static RewardDict. This is OK only for dynamic/custom rewards.")
        for rid in self.source.rewards:
            if rid < 0 or rid > MAX_REWARD_ID:
                problems.append(f"RewardDict ID {rid} is outside the uint16 range 0-{MAX_REWARD_ID}.")

        # Required progression rewards must exist and must have at least one
        # eligible Start quest in the same tier. This catches the two mistakes
        # that previously required hand-checking RequiredRewardTrackDict.
        starts_by_tier: Dict[str, set] = {}
        for qid, q in self.source.quests.items():
            if extract_expr(q.start) != "Start":
                continue
            tier_expr = extract_expr(q.tier)
            final_expr = extract_expr(self.final_reward_expr(qid) or q.reward)
            starts_by_tier.setdefault(tier_expr, set()).add(final_expr)
        for tier_expr, reward_exprs in self.source.required_reward_tracks.items():
            for reward_expr in reward_exprs:
                rid = int_from_expr(reward_expr)
                if rid is not None and rid not in self.source.rewards:
                    problems.append(f"Required tier {tier_expr} uses reward {rid}, but RewardDict has no such reward.")
                tier_starts = starts_by_tier.get(extract_expr(tier_expr), set())
                if extract_expr(reward_expr) not in tier_starts and "Any" not in tier_starts:
                    problems.append(f"Required tier {tier_expr} has reward {reward_expr}, but no Start quest (or generic Any-reward task) in that tier can award it.")
        for qid, q in self.source.quests.items():
            if extract_expr(q.start) != "Start":
                continue
            final_expr = extract_expr(self.final_reward_expr(qid) or q.reward)
            rid = int_from_expr(final_expr)
            if rid is not None and rid >= CUSTOM_REWARD_ID_MIN and not self.source.required_reward_occurrences(final_expr):
                problems.append(f"Custom quest chain {qid} uses reward {rid}, but it is not in RequiredRewardTrackDict.")

        ok, msg = self.source.compile_generated()
        if not ok:
            problems.append(msg)
        if problems:
            messagebox.showwarning("Validation finished", "Found issues:\n\n" + "\n".join(problems[:50]) + ("\n..." if len(problems) > 50 else ""))
            self.status_var.set(f"Validation found {len(problems)} issue(s).")
        else:
            messagebox.showinfo("Validation finished", "No blocking issues found. Generated Quests.py compiles.")
            self.status_var.set("Validation passed.")

    def save_source(self) -> None:
        if not self.source:
            return
        try:
            backup = self.source.save()
            self.dirty = False
            self.refresh_all()
            self.status_var.set(f"Saved Quests.py. Backup: {backup}")
            messagebox.showinfo("Saved", f"Quests.py saved.\nBackup created:\n{backup}")
        except Exception as exc:
            messagebox.showerror("Save failed", str(exc))
            self.status_var.set("Save failed.")

    def destroy(self) -> None:
        if self._standalone and self.dirty:
            if not messagebox.askyesno("Unsaved changes", "You have unsaved quest edits. Close anyway?"):
                return
        super().destroy()


def main() -> int:
    return run_standalone(ToonTaskEditor)


if __name__ == "__main__":
    raise SystemExit(main())
