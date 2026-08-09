bl_info = {
    "name": "Toontown Toon Animation Pipeline",
    "author": "OpenAI / project-local tooling",
    "version": (0, 11, 3),
    "blender": (2, 92, 0),
    "location": "View3D > Sidebar > Toon Anim",
    "description": "Scan Toontown BAMs, import Toon/Cog assets, and export custom split Toon animations.",
    "category": "Import-Export",
}

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import Operator, Panel, PropertyGroup, UIList
from bpy_extras import anim_utils
from bpy_extras.io_utils import ImportHelper
from mathutils import Euler, Matrix, Vector

try:
    import addon_utils
except Exception:
    addon_utils = None

TOON_FILE_RE = re.compile(
    r"tt_a_chr_(?P<body>dg[slm]|[chmrfpbs])_(?P<bottom>shorts|skirt|heads)_(?P<part>head|torso|legs)_(?P<name>.+?)\.(?P<ext>bam|egg|egg\.pz)$",
    re.IGNORECASE,
)
FRIENDLY_TOON_FILE_RE = re.compile(
    r"(?:tt_)?(?:(?P<size>small|medium|large)_+)?(?P<part>legs|leg|body|torso|head)_+(?:(?P<bottom>shorts|skirt)_+)?(?P<name>.+?)\.(?P<ext>bam|egg|egg\.pz)$",
    re.IGNORECASE,
)
GENERIC_HEAD_FILE_RE = re.compile(
    r"(?P<species>cat|horse|mouse|rabbit|duck|monkey|bear|pig)-heads-(?P<lod>1000|500|250)\.(?P<ext>bam|egg|egg\.pz)$",
    re.IGNORECASE,
)
MODEL_LODS = {"1000", "500", "250"}
PARTS = ("legs", "torso", "head")
PART_ORDER = {part: index for index, part in enumerate(PARTS)}
BODY_LABELS = {"dgs": "Small dog", "dgm": "Medium dog", "dgl": "Large dog"}
SPECIES_LABELS = {
    "d": "Dog",
    "c": "Cat",
    "h": "Horse",
    "m": "Mouse",
    "r": "Rabbit",
    "f": "Duck",
    "p": "Monkey",
    "b": "Bear",
    "s": "Pig",
}
SPECIES_NAME_TO_CODE = {
    "cat": "c",
    "horse": "h",
    "mouse": "m",
    "rabbit": "r",
    "duck": "f",
    "monkey": "p",
    "bear": "b",
    "pig": "s",
}
SPECIES_CODE_TO_HEAD_PREFIX = {
    "c": "cat",
    "h": "horse",
    "m": "mouse",
    "r": "rabbit",
    "f": "duck",
    "p": "monkey",
    "b": "bear",
    "s": "pig",
}
SPECIES_ITEMS = tuple((code, label, label) for code, label in SPECIES_LABELS.items())
HEAD_STYLE_ITEMS = (
    ("dls", "Dog Long Shorts", "Dog medium/long shorts head"),
    ("dss", "Dog Short Skirt", "Dog medium skirt head"),
    ("dsl", "Dog Short Shorts", "Dog small shorts head"),
    ("dll", "Dog Long Long", "Dog large shorts head"),
    ("cls", "Cat Long Shorts", "Cat long/short head"),
    ("css", "Cat Short Shorts", "Cat short/short head"),
    ("csl", "Cat Short Long", "Cat short/long head"),
    ("cll", "Cat Long Long", "Cat long/long head"),
    ("hls", "Horse Long Shorts", "Horse long/short head"),
    ("hss", "Horse Short Shorts", "Horse short/short head"),
    ("hsl", "Horse Short Long", "Horse short/long head"),
    ("hll", "Horse Long Long", "Horse long/long head"),
    ("mls", "Mouse Long Shorts", "Mouse long/short head"),
    ("mss", "Mouse Short Shorts", "Mouse short/short head"),
    ("rls", "Rabbit Long Shorts", "Rabbit long/short head"),
    ("rss", "Rabbit Short Shorts", "Rabbit short/short head"),
    ("rsl", "Rabbit Short Long", "Rabbit short/long head"),
    ("rll", "Rabbit Long Long", "Rabbit long/long head"),
    ("fls", "Duck Long Shorts", "Duck long/short head"),
    ("fss", "Duck Short Shorts", "Duck short/short head"),
    ("fsl", "Duck Short Long", "Duck short/long head"),
    ("fll", "Duck Long Long", "Duck long/long head"),
    ("pls", "Monkey Long Shorts", "Monkey long/short head"),
    ("pss", "Monkey Short Shorts", "Monkey short/short head"),
    ("psl", "Monkey Short Long", "Monkey short/long head"),
    ("pll", "Monkey Long Long", "Monkey long/long head"),
    ("bls", "Bear Long Shorts", "Bear long/short head"),
    ("bss", "Bear Short Shorts", "Bear short/short head"),
    ("bsl", "Bear Short Long", "Bear short/long head"),
    ("bll", "Bear Long Long", "Bear long/long head"),
    ("sls", "Pig Long Shorts", "Pig long/short head"),
    ("sss", "Pig Short Shorts", "Pig short/short head"),
    ("ssl", "Pig Short Long", "Pig short/long head"),
    ("sll", "Pig Long Long", "Pig long/long head"),
)
TORSO_STYLE_ITEMS = (
    ("ss", "Small Shorts", "Small torso with shorts"),
    ("ms", "Medium Shorts", "Medium torso with shorts"),
    ("ls", "Large Shorts", "Large torso with shorts"),
    ("sd", "Small Skirt", "Small torso with skirt"),
    ("md", "Medium Skirt", "Medium torso with skirt"),
    ("ld", "Large Skirt", "Large torso with skirt"),
)
LEG_STYLE_ITEMS = (
    ("s", "Small Legs", "Small legs"),
    ("m", "Medium Legs", "Medium legs"),
    ("l", "Large Legs", "Large legs"),
)
SEX_ITEMS = (
    ("m", "Boy", "Use the shorts torso family"),
    ("f", "Girl", "Use the skirt torso family"),
)
SIZE_TO_BODY = {"s": "dgs", "m": "dgm", "l": "dgl"}
BODY_TO_SIZE = {"dgs": "s", "dgm": "m", "dgl": "l"}
SIZE_WORD_TO_BODY = {"small": "dgs", "medium": "dgm", "large": "dgl"}
BODY_TO_SIZE_WORD = {"dgs": "small", "dgm": "medium", "dgl": "large"}
DOG_HEAD_STYLE_TO_ASSET = {
    "dsl": ("dgs", "shorts"),
    "dls": ("dgm", "shorts"),
    "dss": ("dgm", "skirt"),
    "dll": ("dgl", "shorts"),
}
DEFAULT_HEAD_BY_SPECIES = {
    "d": "dls",
    "c": "cls",
    "h": "hls",
    "m": "mls",
    "r": "rls",
    "f": "fls",
    "p": "pls",
    "b": "bls",
    "s": "sls",
}
CUSTOM_ANIM_PART_ITEMS = (
    ("AUTO", "Auto", "Infer the Toon part from the filename"),
    ("LEGS", "Legs", "Bind the animation to the imported legs armature"),
    ("TORSO", "Torso", "Bind the animation to the imported torso armature"),
    ("HEAD", "Head", "Bind the animation to the imported head armature"),
)
PROP_PREVIEW_HAND_ITEMS = (
    ("RIGHT", "Right", "Attach to the Toon's in-game right-hand hold joint"),
    ("LEFT", "Left", "Attach to the Toon's in-game left-hand hold joint"),
)
PROP_BAKE_CLIPBOARD_KIND = "toontown_prop_bake_values"
PROP_PREVIEW_DEFAULT_CONTROL_MATRIX_PROP = "toon_prop_preview_default_control_matrix_v1"
PROP_TARGET_RELATIVE_FIT_MATRIX_KEY = "target_relative_fit_matrix"
ANIM_SPLICE_CLIPBOARD_KIND = "toontown_animation_splice_v1"
ANIM_SPLICE_TARGET_ITEMS = (
    (
        "TOON",
        "Loaded Toon + Controls",
        "Copy/paste the complete Tall IK clip including its managed game-output channels",
    ),
    ("SELECTED", "Selected Armatures", "Copy/paste actions on selected armature objects"),
    ("ACTIVE", "Active Armature", "Copy/paste only the active armature action"),
)
MODEL_FILE_EXTENSIONS = (".bam", ".egg", ".egg.pz")
TEXTURE_FILE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".rgb", ".tif", ".tiff", ".tga")
COG_BODY_BASE_SIZES = {"a": 6.06, "b": 5.29, "c": 4.14}
COG_DEPT_LABELS = {"c": "Bossbot", "l": "Lawbot", "m": "Cashbot", "s": "Sellbot"}
COG_DEPT_TEXTURES = {"c": "c", "l": "l", "m": "m", "s": "s"}
COG_SKELE_TIE_TEXTURES = {
    "c": "cog_robot_tie_boss.png",
    "l": "cog_robot_tie_legal.png",
    "m": "cog_robot_tie_money.png",
    "s": "cog_robot_tie_sales.png",
}
COG_VARIANT_ITEMS = (
    ("normal", "Normal", "Import the regular suited Cog body and selected head"),
    ("skeleton", "Skelecog", "Import the matching robot/skeleton Cog body"),
)
COG_NON_ANIM_STEMS = {"mod", "lose-mod", "heads", "head-textures"}
COG_ANIM_FILE_RE = re.compile(r"^suit(?P<body>[abc])-(?P<anim>.+)\.(?:bam|egg|egg\.pz)$", re.IGNORECASE)
COG_DEFINITIONS = {
    "f": {"label": "Flunky", "dept": "c", "body": "c", "heads": ("flunky", "glasses"), "scale": 4.0 / COG_BODY_BASE_SIZES["c"], "height": 4.88},
    "p": {"label": "Pencil Pusher", "dept": "c", "body": "b", "heads": ("pencilpusher",), "scale": 3.35 / COG_BODY_BASE_SIZES["b"], "height": 5.0},
    "ym": {"label": "Yesman", "dept": "c", "body": "a", "heads": ("yesman",), "scale": 4.125 / COG_BODY_BASE_SIZES["a"], "height": 5.28},
    "mm": {"label": "Micromanager", "dept": "c", "body": "c", "heads": ("micromanager",), "scale": 2.5 / COG_BODY_BASE_SIZES["c"], "height": 3.25},
    "ds": {"label": "Downsizer", "dept": "c", "body": "b", "heads": ("beancounter",), "scale": 4.5 / COG_BODY_BASE_SIZES["b"], "height": 6.08},
    "hh": {"label": "Head Hunter", "dept": "c", "body": "a", "heads": ("headhunter",), "scale": 6.5 / COG_BODY_BASE_SIZES["a"], "height": 7.45},
    "cr": {"label": "Corporate Raider", "dept": "c", "body": "c", "heads": ("flunky",), "head_texture": "corporate-raider.png", "scale": 6.75 / COG_BODY_BASE_SIZES["c"], "height": 8.23},
    "tbc": {"label": "The Big Cheese", "dept": "c", "body": "a", "heads": ("bigcheese",), "scale": 7.0 / COG_BODY_BASE_SIZES["a"], "height": 9.34},
    "bf": {"label": "Bottom Feeder", "dept": "l", "body": "c", "heads": ("tightwad",), "head_texture": "bottom-feeder.png", "scale": 4.0 / COG_BODY_BASE_SIZES["c"], "height": 4.81},
    "b": {"label": "Bloodsucker", "dept": "l", "body": "b", "heads": ("movershaker",), "head_texture": "blood-sucker.png", "scale": 4.375 / COG_BODY_BASE_SIZES["b"], "height": 6.17},
    "dt": {"label": "Double Talker", "dept": "l", "body": "a", "heads": ("twoface",), "head_texture": "double-talker.png", "scale": 4.25 / COG_BODY_BASE_SIZES["a"], "height": 5.63},
    "ac": {"label": "Ambulance Chaser", "dept": "l", "body": "b", "heads": ("ambulancechaser",), "scale": 4.35 / COG_BODY_BASE_SIZES["b"], "height": 6.39},
    "bs": {"label": "Back Stabber", "dept": "l", "body": "a", "heads": ("backstabber",), "scale": 4.5 / COG_BODY_BASE_SIZES["a"], "height": 6.71},
    "sd": {"label": "Spin Doctor", "dept": "l", "body": "b", "heads": ("telemarketer",), "head_texture": "spin-doctor.png", "scale": 5.65 / COG_BODY_BASE_SIZES["b"], "height": 7.9},
    "le": {"label": "Legal Eagle", "dept": "l", "body": "a", "heads": ("legaleagle",), "scale": 7.125 / COG_BODY_BASE_SIZES["a"], "height": 8.27},
    "bw": {"label": "Big Wig", "dept": "l", "body": "a", "heads": ("bigwig",), "scale": 7.0 / COG_BODY_BASE_SIZES["a"], "height": 8.69},
    "sc": {"label": "Short Change", "dept": "m", "body": "c", "heads": ("coldcaller",), "scale": 3.6 / COG_BODY_BASE_SIZES["c"], "height": 4.77},
    "pp": {"label": "Penny Pincher", "dept": "m", "body": "a", "heads": ("pennypincher",), "scale": 3.55 / COG_BODY_BASE_SIZES["a"], "height": 5.26},
    "tw": {"label": "Tightwad", "dept": "m", "body": "c", "heads": ("tightwad",), "scale": 4.5 / COG_BODY_BASE_SIZES["c"], "height": 5.41},
    "bc": {"label": "Bean Counter", "dept": "m", "body": "b", "heads": ("beancounter",), "scale": 4.4 / COG_BODY_BASE_SIZES["b"], "height": 5.95},
    "nc": {"label": "Number Cruncher", "dept": "m", "body": "a", "heads": ("numbercruncher",), "scale": 5.25 / COG_BODY_BASE_SIZES["a"], "height": 7.22},
    "mb": {"label": "Money Bags", "dept": "m", "body": "c", "heads": ("moneybags",), "scale": 5.3 / COG_BODY_BASE_SIZES["c"], "height": 6.97},
    "ls": {"label": "Loan Shark", "dept": "m", "body": "b", "heads": ("loanshark",), "scale": 6.5 / COG_BODY_BASE_SIZES["b"], "height": 8.58},
    "rb": {"label": "Robber Baron", "dept": "m", "body": "a", "heads": ("yesman",), "head_texture": "robber-baron.png", "scale": 7.0 / COG_BODY_BASE_SIZES["a"], "height": 8.95},
    "cc": {"label": "Cold Caller", "dept": "s", "body": "c", "heads": ("coldcaller",), "head_color": (0.25, 0.35, 1.0, 1.0), "scale": 3.5 / COG_BODY_BASE_SIZES["c"], "height": 4.63},
    "tm": {"label": "Telemarketer", "dept": "s", "body": "b", "heads": ("telemarketer",), "scale": 3.75 / COG_BODY_BASE_SIZES["b"], "height": 5.24},
    "nd": {"label": "Name Dropper", "dept": "s", "body": "a", "heads": ("numbercruncher",), "head_texture": "name-dropper.png", "scale": 4.35 / COG_BODY_BASE_SIZES["a"], "height": 5.98},
    "gh": {"label": "Glad Hander", "dept": "s", "body": "c", "heads": ("gladhander",), "scale": 4.75 / COG_BODY_BASE_SIZES["c"], "height": 6.4},
    "ms": {"label": "Mover & Shaker", "dept": "s", "body": "b", "heads": ("movershaker",), "scale": 4.75 / COG_BODY_BASE_SIZES["b"], "height": 6.7},
    "tf": {"label": "Two-Face", "dept": "s", "body": "a", "heads": ("twoface",), "scale": 5.25 / COG_BODY_BASE_SIZES["a"], "height": 6.95},
    "m": {"label": "The Mingler", "dept": "s", "body": "a", "heads": ("twoface",), "head_texture": "mingler.png", "scale": 5.75 / COG_BODY_BASE_SIZES["a"], "height": 7.61},
    "mh": {"label": "Mr. Hollywood", "dept": "s", "body": "a", "heads": ("yesman",), "scale": 7.0 / COG_BODY_BASE_SIZES["a"], "height": 8.95},
}
COG_TYPE_ITEMS = tuple(
    (code, "%s - %s" % (COG_DEPT_LABELS[data["dept"]], data["label"]), data["label"])
    for code, data in COG_DEFINITIONS.items()
)
DEFAULT_RESOURCE_ROOT = r"B:\open-toontown-develop\resources"
DEFAULT_PANDA_BIN_DIR = r"B:\Panda3D-1.11.0-x64\bin"
DEFAULT_EXPORT_ROOT = r"B:\open-toontown-develop\anim_work\NewAnimations"
DEFAULT_BATTLE_LAUNCH_ANCHOR = "TT_launch_anchor"
DEFAULT_BATTLE_TARGET_ANCHOR = "TT_target_anchor"
DEFAULT_BATTLE_FLOOR_TARGET = "TT_cog_floor_target"
DEFAULT_BATTLE_FLOOR_GUIDE = "TT_battle_floor_guide"
DEFAULT_BATTLE_AUTHORED_DISTANCE = 11.0
DEFAULT_BATTLE_TOON_POINT = (0.0, -6.0, 0.0)
DEFAULT_BATTLE_SUIT_POINT = (0.0, 5.0, 0.0)
DEFAULT_BATTLE_SUIT_H = 179.0
DROP_BATTLE_PROP_NAMES = {"flowerpot", "sandbag", "anvil", "weight", "safe", "piano", "ship"}
TOON_GAME_ANIM_TO_ASSET_NAME = {
    "pushbutton": "press-button",
    "throw": "pie-throw",
    "hammer-use": ("use_hammer", "hammer_use"),
    "firecracker_use": ("firecracker-use", "firecracker"),
    "bentwand_cast": ("bentwand-cast", "cast-bentwand"),
    "hold-magnet": "hold_magnet",
    "happy-dance": "happy_dance",
}
COG_GAME_ANIM_TO_ASSET_NAME = {
    "drop-react": "anvil-drop",
    "pie-small-react": "pie-small",
    "squirt-small-react": "squirt-small",
    "squirt-large-react": "squirt-large",
    "flail": "flailing",
}
BATTLE_PROP_MODEL_MAP = {
    "creampie": {"phase": "3.5", "model": "tart"},
    "creampie-slice": {"phase": "5", "model": "cream-pie-slice"},
    "fruitpie-slice": {"phase": "5", "model": "fruit-pie-slice"},
    "birthday-cake": {"phase": "5", "model": "birthday-cake-mod", "chan": "birthday-cake-chan"},
    "wedding-cake": {"phase": "5", "model": "wedding_cake"},
    "splat-creampie": {"phase": "3.5", "model": "splat-mod", "chan": "splat-chan"},
    "splat-birthday-cake": {"phase": "3.5", "model": "splat-mod", "chan": "splat-chan"},
    "squirting-flower": {"phase": "3.5", "model": "squirting-flower"},
    "glass": {"phase": "5", "model": "glass-mod", "chan": "glass-chan"},
    "water-gun": {"phase": "4", "model": "water-gun"},
    "bottle": {"phase": "3.5", "model": "bottle"},
    "firehose": {"phase": "5", "model": "firehose-mod", "chan": "firehose-chan"},
    "stormcloud": {"phase": "4", "model": "stormcloud-mod", "chan": "stormcloud-chan"},
    "geyser": {"phase": "5", "model": "geyser"},
    "button": {"phase": "3.5", "model": "button"},
    "flowerpot": {"phase": "5", "model": "flowerpot-mod", "chan": "flowerpot-chan"},
    "sandbag": {"phase": "5", "model": "sandbag-mod", "chan": "sandbag-chan"},
    "anvil": {"phase": "4", "model": "anvil-mod", "chan": "anvil-chan"},
    "weight": {"phase": "5", "model": "weight-mod", "chan": "weight-chan"},
    "safe": {"phase": "5", "model": "safe-mod", "chan": "safe-chan"},
    "piano": {"phase": "5", "model": "piano-mod", "chan": "piano-chan"},
    "feather": {"phase": "5", "model": "feather-mod", "chan": "feather-chan"},
    "lipstick": {"phase": "5", "model": "lipstick"},
    "lips": {"phase": "5", "model": "lips"},
    "hat": {"phase": "5", "model": "hat"},
    "cane": {"phase": "5", "model": "cane"},
    "cubes": {"phase": "5", "model": "cubes-mod", "chan": "cubes-chan"},
    "ladder": {"phase": "5", "model": "ladder2"},
    "fishing-pole": {"phase": "4", "model": "fishing-pole-mod", "chan": "fishing-pole-chan"},
    "1dollar": {"phase": "5", "model": "1dollar-bill-mod", "chan": "1dollar-bill-chan"},
    "5dollar": {"phase": "5", "model": "1dollar-bill-mod", "chan": "1dollar-bill-chan"},
    "10dollar": {"phase": "5", "model": "1dollar-bill-mod", "chan": "1dollar-bill-chan"},
    "small-magnet": {"phase": "5", "model": "magnet"},
    "big-magnet": {"phase": "5", "model": "magnet"},
    "hypno-goggles": {"phase": "5", "model": "hypnotize-mod", "chan": "hypnotize-chan"},
    "slideshow": {"phase": "5", "model": "av_screen"},
    "banana": {"phase": "5", "model": "banana-peel-mod", "chan": "banana-peel-chan"},
    "rake": {"phase": "5", "model": "rake-mod", "chan": "rake-chan"},
    "rake-react": {"phase": "5", "model": "rake-step-mod", "chan": "rake-step-chan"},
    "marbles": {"phase": "5", "model": "marbles-mod", "chan": "marbles-chan"},
    "quicksand": {"phase": "5", "model": "quicksand"},
    "trapdoor": {"phase": "5", "model": "trapdoor"},
    "tnt": {"phase": "5", "model": "tnt-mod", "chan": "tnt-chan"},
    "traintrack": {"phase": "5", "model": "traintrack2"},
    "train": {"phase": "5", "model": "train"},
    "megaphone": {"phase": "5", "model": "megaphone"},
    "bikehorn": {"phase": "5", "model": "bikehorn"},
    "whistle": {"phase": "5", "model": "whistle"},
    "bugle": {"phase": "5", "model": "bugle"},
    "aoogah": {"phase": "5", "model": "aoogah"},
    "elephant": {"phase": "5", "model": "elephant"},
    "fog_horn": {"phase": "5", "model": "fog_horn"},
    "singing": {"phase": "5", "model": "singing"},
    "electric-megaphone": {"phase": "5", "model": "electric_megaphone"},
    "toy-squeak-hammer": {"phase": "5", "model": "toy_squeak_hammer"},
    "wooden-mallet": {"phase": "5", "model": "wooden_mallet"},
    "sledge-hammer": {"phase": "5", "model": "sledge_hammer"},
    "bottlerocket-static": {"phase": "5", "model": "bottlerocket"},
    "bottlerocket": {"phase": "5", "model": "bottlerocket-mod", "chan": "bottlerocket-chan"},
    "sodacan-static": {"phase": "5", "model": "sodacan"},
    "sodacan": {"phase": "5", "model": "sodacan-mod", "chan": "sodacan-chan"},
    "suit_explosion": {"phase": "3.5", "model": "suit_explosion-mod", "chan": "suit_explosion-chan"},
    "kapow": {"phase": "5", "model": "kapow-mod", "chan": "kapow-chan"},
    "bentwand": {"phase": "5", "model": "bentwand"},
}
BATTLE_MOVIE_GAG_PRESETS = (
    {
        "id": "DROP_SAFE",
        "label": "Drop: Safe",
        "description": "MovieDrop.py safe: Toon pushbutton, safe actor over the Cog, Cog drop-react",
        "source": "toontown/battle/MovieDrop.py",
        "toon_anim": "pushbutton",
        "cog_anim": "drop-react",
        "prop": "safe",
        "prop_origin": "target",
        "markers": (("button", 59), ("safe appears", 103), ("impact", 115)),
    },
    {
        "id": "DROP_PIANO",
        "label": "Drop: Piano",
        "description": "MovieDrop.py piano: Toon pushbutton, piano actor over the Cog, Cog drop-react",
        "source": "toontown/battle/MovieDrop.py",
        "toon_anim": "pushbutton",
        "cog_anim": "drop-react",
        "prop": "piano",
        "prop_origin": "target",
        "markers": (("button", 59), ("piano appears", 103), ("impact", 115)),
    },
    {
        "id": "DROP_ANVIL",
        "label": "Drop: Anvil",
        "description": "MovieDrop.py anvil: Toon pushbutton, anvil actor over the Cog, Cog drop-react",
        "source": "toontown/battle/MovieDrop.py",
        "toon_anim": "pushbutton",
        "cog_anim": "drop-react",
        "prop": "anvil",
        "prop_origin": "target",
        "markers": (("button", 59), ("anvil appears", 103), ("impact", 115)),
    },
    {
        "id": "THROW_CREAM_PIE",
        "label": "Throw: Cream Pie",
        "description": "MovieThrow.py cream pie: Toon throw, pie flight, Cog pie-small-react, target splat",
        "source": "toontown/battle/MovieThrow.py",
        "toon_anim": "throw",
        "cog_anim": "pie-small-react",
        "prop": "creampie",
        "prop_origin": "launch",
        "flight": True,
        "splat": "splat-creampie",
        "markers": (("pie leaves hand", 65), ("pie hits", 72), ("splat", 73)),
    },
    {
        "id": "THROW_BIRTHDAY_CAKE",
        "label": "Throw: Birthday Cake",
        "description": "MovieThrow.py birthday cake: Toon throw, cake actor/flight, Cog pie-small-react, target splat",
        "source": "toontown/battle/MovieThrow.py",
        "toon_anim": "throw",
        "cog_anim": "pie-small-react",
        "prop": "birthday-cake",
        "prop_origin": "launch",
        "flight": True,
        "splat": "splat-birthday-cake",
        "markers": (("cake leaves hand", 65), ("cake hits", 72), ("splat", 73)),
    },
    {
        "id": "SQUIRT_GLASS",
        "label": "Squirt: Glass",
        "description": "MovieSquirt.py glass: Toon spit, glass actor at the hand, Cog squirt-small-react",
        "source": "toontown/battle/MovieSquirt.py",
        "toon_anim": "spit",
        "cog_anim": "squirt-small-react",
        "prop": "glass",
        "prop_origin": "launch",
        "prop_z": 3.0,
        "markers": (("spray", 82), ("contact", 85)),
    },
    {
        "id": "SQUIRT_STORMCLOUD",
        "label": "Squirt: Storm Cloud",
        "description": "MovieSquirt.py storm cloud: Toon pushbutton, cloud actor above the Cog, Cog soak",
        "source": "toontown/battle/MovieSquirt.py",
        "toon_anim": "pushbutton",
        "cog_anim": "soak",
        "prop": "stormcloud",
        "prop_origin": "target",
        "prop_z": "over_cog",
        "scale_to": 3.0,
        "markers": (("cloud rises", 36), ("rain", 60), ("soak", 70)),
    },
)
BATTLE_MOVIE_EXTRA_GAG_PRESETS = (
    {
        "id": "LURE_SMALL_MAGNET",
        "label": "Lure: Small Magnet",
        "description": "MovieLure.py magnet gag: Toon hold-magnet, magnet prop, Cog reach/hypnotize setup",
        "source": "toontown/battle/MovieLure.py",
        "toon_anim": "hold-magnet",
        "cog_anim": "reach",
        "prop": "small-magnet",
        "prop_origin": "launch",
        "prop_z": 3.0,
        "markers": (("magnet held", 24), ("cogs reach", 72), ("hypnosis", 105)),
    },
    {
        "id": "LURE_HYPNO_GOGGLES",
        "label": "Lure: Hypno Goggles",
        "description": "MovieLure.py hypno goggles: Toon hypnotize, animated goggles, Cog reach/hypnotize setup",
        "source": "toontown/battle/MovieLure.py",
        "toon_anim": "hypnotize",
        "cog_anim": "reach",
        "prop": "hypno-goggles",
        "prop_origin": "launch",
        "markers": (("goggles appear", 1), ("hypnosis starts", 50), ("cogs reach", 105)),
    },
    {
        "id": "SOUND_BIKEHORN",
        "label": "Sound: Bike Horn",
        "description": "MovieSound.py bike horn: Toon sound, megaphone + horn at hand, code-driven grow/stretch/shrink",
        "source": "toontown/battle/MovieSound.py",
        "toon_anim": "sound",
        "cog_anim": "squirt-small-react",
        "prop": "bikehorn",
        "prop_origin": "launch",
        "sound_gag": True,
        "hand_pos": (-1.1, -1.4, 0.1),
        "hand_hpr": (145.0, 0.0, 0.0),
        "instr_max": (0.325, 0.325, 0.325),
        "instr_stretch": (0.3, 0.55, 0.3),
        "markers": (("megaphone out", 1), ("instrument grows", 25), ("honk + stretch", 59), ("shrink", 74), ("put away", 101)),
    },
    {
        "id": "SOUND_FOGHORN",
        "label": "Sound: Fog Horn",
        "description": "MovieSound.py fog horn: Toon sound, megaphone + fog horn at hand, code-driven grow/stretch/shrink",
        "source": "toontown/battle/MovieSound.py",
        "toon_anim": "sound",
        "cog_anim": "squirt-small-react",
        "prop": "fog_horn",
        "prop_origin": "launch",
        "sound_gag": True,
        "hand_pos": (-0.8, -0.9, 0.2),
        "hand_hpr": (145.0, 0.0, 0.0),
        "instr_max": (0.15, 0.15, 0.15),
        "instr_stretch": (0.2, 0.2, 0.2),
        "markers": (("megaphone out", 1), ("instrument grows", 25), ("blast + stretch", 59), ("shrink", 74), ("put away", 101)),
    },
    {
        "id": "SOUND_ELECTRIC_MEGAPHONE",
        "label": "Sound: Electric Megaphone",
        "description": "MovieSound.py custom gag (level slot 3): Toon sound, megaphone + electric megaphone at hand, code-driven grow/stretch/shrink",
        "source": "toontown/battle/MovieSound.py",
        "toon_anim": "sound",
        "cog_anim": "squirt-small-react",
        "prop": "electric-megaphone",
        "prop_origin": "launch",
        "sound_gag": True,
        "hand_pos": (-1.1, -1.4, 0.1),
        "hand_hpr": (145.0, 0.0, 0.0),
        "instr_max": (0.325, 0.325, 0.325),
        "instr_stretch": (0.3, 0.55, 0.3),
        "markers": (("megaphone out", 1), ("instrument grows", 25), ("buzz + stretch", 59), ("shrink", 74), ("put away", 101)),
    },
    {
        "id": "TOONUP_TICKLE",
        "label": "Toon-Up: Feather",
        "description": "MovieHeal.py feather: Toon tickle, feather actor at hand",
        "source": "toontown/battle/MovieHeal.py",
        "toon_anim": "tickle",
        "prop": "feather",
        "prop_origin": "launch",
        "prop_z": 3.0,
        "markers": (("feather appears", 1), ("tickle", 44), ("heal", 75)),
    },
    {
        "id": "TOONUP_JUGGLE",
        "label": "Toon-Up: Juggling Cubes",
        "description": "MovieHeal.py juggling cubes: Toon juggle, animated cubes prop",
        "source": "toontown/battle/MovieHeal.py",
        "toon_anim": "juggle",
        "prop": "cubes",
        "prop_origin": "launch",
        "prop_z": 3.0,
        "markers": (("cubes appear", 1), ("juggle", 40), ("heal", 110)),
    },
    {
        "id": "TRAP_TNT",
        "label": "Trap: TNT",
        "description": "MovieTrap.py TNT: Toon trap throw/place timing, animated TNT prop, Cog drop-react placeholder",
        "source": "toontown/battle/MovieTrap.py",
        "toon_anim": "throw",
        "cog_anim": "drop-react",
        "prop": "tnt",
        "prop_origin": "target",
        "markers": (("trap set", 24), ("cog trips", 74), ("explosion", 105)),
    },
    {
        "id": "HAMMER_SLEDGE",
        "label": "Hammer: Sledge Hammer",
        "description": "MovieHammer.py custom gag: Toon hammer-use, sledge hammer prop, Cog drop-react",
        "source": "toontown/battle/MovieHammer.py",
        "toon_anim": "hammer-use",
        "cog_anim": "drop-react",
        "prop": "sledge-hammer",
        "prop_origin": "launch",
        "prop_z": 3.0,
        "markers": (("windup", 20), ("swing", 42), ("impact", 54)),
    },
    {
        "id": "BOOM_BOTTLE_ROCKET",
        "label": "Boom: Bottle Rocket",
        "description": "MovieBoom.py custom gag: Toon firecracker_use, bottle rocket actor, Cog pie-small-react placeholder",
        "source": "toontown/battle/MovieBoom.py",
        "toon_anim": "firecracker_use",
        "cog_anim": "pie-small-react",
        "prop": "bottlerocket",
        "prop_origin": "launch",
        "flight": True,
        "markers": (("static rocket", 1), ("rocket launches", 104), ("impact", 130)),
    },
    {
        "id": "BOOM_SODA_CAN",
        "label": "Boom: Soda Can",
        "description": "MovieBoom.py custom gag: Toon toss, soda can Actor flight, Cog pie-small-react placeholder",
        "source": "toontown/battle/MovieBoom.py",
        "toon_anim": "toss",
        "cog_anim": "pie-small-react",
        "prop": "sodacan",
        "prop_origin": "launch",
        "markers": (("can in hand", 4), ("can launches", 62), ("impact", 126)),
    },
    {
        "id": "MAGIC_BENTWAND",
        "label": "Movie/Magic: Bent Wand",
        "description": "MovieMagic.py custom gag: Toon bentwand_cast, wand prop, Cog flail",
        "source": "toontown/battle/MovieMagic.py",
        "toon_anim": "bentwand_cast",
        "cog_anim": "flail",
        "prop": "bentwand",
        "prop_origin": "launch",
        "prop_z": 3.0,
        "markers": (("cast", 34), ("zap", 54), ("cog reacts", 66)),
    },
    {
        "id": "FIRE_BUTTON",
        "label": "Fire: Button",
        "description": "MovieFire.py fire gag: Toon pushbutton/wave timing, button prop trigger, Cog reaction varies",
        "source": "toontown/battle/MovieFire.py",
        "toon_anim": "pushbutton",
        "cog_anim": "drop-react",
        "prop": "button",
        "prop_origin": "launch",
        "prop_z": 3.0,
        "markers": (("button", 59), ("cannon", 90), ("fire", 130)),
    },
)
BATTLE_MOVIE_SOURCE_PRESETS = (
    {
        "id": "SOURCE_MOVIE",
        "label": "Source: Movie.py",
        "description": "Shared battle movie helpers and orchestration code",
        "source": "toontown/battle/Movie.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_CAMERA",
        "label": "Source: MovieCamera.py",
        "description": "Battle movie camera support",
        "source": "toontown/battle/MovieCamera.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_UTIL",
        "label": "Source: MovieUtil.py",
        "description": "Shared battle movie utility code",
        "source": "toontown/battle/MovieUtil.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_DROP",
        "label": "Source: MovieDrop.py",
        "description": "All Drop gag movie variants",
        "source": "toontown/battle/MovieDrop.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_THROW",
        "label": "Source: MovieThrow.py",
        "description": "All Throw gag movie variants",
        "source": "toontown/battle/MovieThrow.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_SQUIRT",
        "label": "Source: MovieSquirt.py",
        "description": "All Squirt gag movie variants",
        "source": "toontown/battle/MovieSquirt.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_LURE",
        "label": "Source: MovieLure.py",
        "description": "All Lure gag movie variants",
        "source": "toontown/battle/MovieLure.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_SOUND",
        "label": "Source: MovieSound.py",
        "description": "All Sound gag movie variants",
        "source": "toontown/battle/MovieSound.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_HEAL",
        "label": "Source: MovieHeal.py / Toon-Up",
        "description": "All Toon-Up gag movie variants",
        "source": "toontown/battle/MovieHeal.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_TRAP",
        "label": "Source: MovieTrap.py",
        "description": "All Trap gag movie variants",
        "source": "toontown/battle/MovieTrap.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_HAMMER",
        "label": "Source: MovieHammer.py",
        "description": "Custom Hammer gag movie",
        "source": "toontown/battle/MovieHammer.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_BOOM",
        "label": "Source: MovieBoom.py",
        "description": "Custom Boom gag movie",
        "source": "toontown/battle/MovieBoom.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_MAGIC",
        "label": "Source: MovieMagic.py / Movie gag",
        "description": "Custom Movie/Magic gag movie spec",
        "source": "toontown/battle/MovieMagic.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_FIRE",
        "label": "Source: MovieFire.py",
        "description": "Fire gag movie",
        "source": "toontown/battle/MovieFire.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_NPC_SOS",
        "label": "Source: MovieNPCSOS.py",
        "description": "NPC SOS battle movie",
        "source": "toontown/battle/MovieNPCSOS.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_PET_SOS",
        "label": "Source: MoviePetSOS.py",
        "description": "Pet SOS battle movie",
        "source": "toontown/battle/MoviePetSOS.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_SOS",
        "label": "Source: MovieSOS.py",
        "description": "SOS battle movie",
        "source": "toontown/battle/MovieSOS.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_SUIT_ATTACKS",
        "label": "Source: MovieSuitAttacks.py",
        "description": "Cog attack movie code for reaction/reference timing",
        "source": "toontown/battle/MovieSuitAttacks.py",
        "source_only": True,
    },
    {
        "id": "SOURCE_MOVIE_TOON_VICTORY",
        "label": "Source: MovieToonVictory.py",
        "description": "Toon victory battle movie",
        "source": "toontown/battle/MovieToonVictory.py",
        "source_only": True,
    },
)
BATTLE_MOVIE_ALL_PRESETS = BATTLE_MOVIE_GAG_PRESETS + BATTLE_MOVIE_EXTRA_GAG_PRESETS + BATTLE_MOVIE_SOURCE_PRESETS
BATTLE_MOVIE_GAG_PRESET_ITEMS = tuple(
    (preset["id"], preset["label"], preset["description"])
    for preset in BATTLE_MOVIE_ALL_PRESETS
)
BATTLE_MOVIE_PREVIEW_PROP = "toon_battle_movie_preview"

# Edit these tuples if a Toon rig uses a different bone name. The selector
# matches when any keyword appears in the bone name, limited to the listed parts.
TOON_BONE_SELECT_GROUPS = {
    "head": {
        "label": "Head",
        "description": "Select every bone on the imported head part",
        "parts": ("head",),
        "keywords": (),
    },
    "face": {
        "label": "Face",
        "description": "Select face, muzzle, eyes, mouth, and expression bones",
        "parts": ("head",),
        "keywords": ("face", "muzzle", "eye", "lid", "brow", "mouth", "jaw", "lip", "nose", "cheek", "tooth", "teeth", "tongue"),
    },
    "ears": {
        "label": "Ears",
        "description": "Select ear bones on the imported head part",
        "parts": ("head",),
        "keywords": ("ear",),
    },
    "torso": {
        "label": "Torso",
        "description": "Select center torso, spine, cage, and waist bones",
        "parts": ("torso",),
        "keywords": ("def_spine", "def_cage", "torso", "waist", "chest", "hips", "root"),
    },
    "neck": {
        "label": "Neck",
        "description": "Select the neck and head attachment bones on the torso part",
        "parts": ("torso",),
        "keywords": ("def_neck", "def_head"),
    },
    "left_shoulder": {
        "label": "L Shoulder",
        "description": "Select the left shoulder bone",
        "parts": ("torso",),
        "keywords": ("def_left_shoulder",),
    },
    "right_shoulder": {
        "label": "R Shoulder",
        "description": "Select the right shoulder bone",
        "parts": ("torso",),
        "keywords": ("def_right_shoulder",),
    },
    "left_elbow": {
        "label": "L Elbow",
        "description": "Select the left elbow and forearm bones",
        "parts": ("torso",),
        "keywords": ("def_left_elbow", "def_left_forearm"),
    },
    "right_elbow": {
        "label": "R Elbow",
        "description": "Select the right elbow and forearm bones",
        "parts": ("torso",),
        "keywords": ("def_right_elbow", "def_right_forearm"),
    },
    "left_wrist": {
        "label": "L Wrist",
        "description": "Select the left wrist helper bones",
        "parts": ("torso",),
        "keywords": ("def_left_wrist", "def_left_neg_wrist"),
    },
    "right_wrist": {
        "label": "R Wrist",
        "description": "Select the right wrist helper bones",
        "parts": ("torso",),
        "keywords": ("def_right_wrist", "def_right_neg_wrist"),
    },
    "left_hand": {
        "label": "L Hand",
        "description": "Select the left palm, fingers, thumb, and hold bone",
        "parts": ("torso",),
        "keywords": ("def_left_palm", "def_joint_left_hold", "def_left_mid", "def_left_thumb"),
    },
    "right_hand": {
        "label": "R Hand",
        "description": "Select the right palm, fingers, thumb, and hold bone",
        "parts": ("torso",),
        "keywords": ("def_right_palm", "def_joint_right_hold", "def_right_mid", "def_right_thumb"),
    },
    "left_sleeve": {
        "label": "L Sleeve",
        "description": "Select left sleeve deformation bones",
        "parts": ("torso",),
        "keywords": ("def_left_sleeve",),
    },
    "right_sleeve": {
        "label": "R Sleeve",
        "description": "Select right sleeve deformation bones",
        "parts": ("torso",),
        "keywords": ("def_right_sleeve",),
    },
    "pants": {
        "label": "Pants",
        "description": "Select pant top and pant bottom bones",
        "parts": ("torso",),
        "keywords": ("def_left_pant", "def_right_pant"),
    },
    "left_hip": {
        "label": "L Hip",
        "description": "Select the left hip bone",
        "parts": ("legs",),
        "keywords": ("def_left_hip",),
    },
    "right_hip": {
        "label": "R Hip",
        "description": "Select the right hip bone",
        "parts": ("legs",),
        "keywords": ("def_right_hip",),
    },
    "left_knee": {
        "label": "L Knee",
        "description": "Select the left knee bone",
        "parts": ("legs",),
        "keywords": ("def_left_knee",),
    },
    "right_knee": {
        "label": "R Knee",
        "description": "Select the right knee bone",
        "parts": ("legs",),
        "keywords": ("def_right_knee",),
    },
    "left_ankle": {
        "label": "L Ankle",
        "description": "Select the left ankle bone",
        "parts": ("legs",),
        "keywords": ("def_left_ankle",),
    },
    "right_ankle": {
        "label": "R Ankle",
        "description": "Select the right ankle bone",
        "parts": ("legs",),
        "keywords": ("def_right_ankle",),
    },
    "left_foot": {
        "label": "L Foot",
        "description": "Select the left foot/ball bone",
        "parts": ("legs",),
        "keywords": ("def_left_ball", "left_foot", "left_toe", "left_shoe"),
    },
    "right_foot": {
        "label": "R Foot",
        "description": "Select the right foot/ball bone",
        "parts": ("legs",),
        "keywords": ("def_right_ball", "right_foot", "right_toe", "right_shoe"),
    },
    "feet": {
        "label": "Feet",
        "description": "Select both foot/ball bones",
        "parts": ("legs",),
        "keywords": ("def_left_ball", "def_right_ball", "foot", "toe", "shoe"),
    },
    "ankles": {
        "label": "Ankles",
        "description": "Select both ankle bones",
        "parts": ("legs",),
        "keywords": ("def_left_ankle", "def_right_ankle"),
    },
    "roots": {
        "label": "Roots",
        "description": "Select root, joint, hips, and transform helper bones",
        "parts": (),
        "keywords": ("root", "joint", "hips", "transform", "def_head"),
    },
    "all": {
        "label": "All",
        "description": "Select every bone on every imported Toon armature",
        "parts": (),
        "keywords": (),
    },
}

TOON_BONE_SELECT_HOTKEYS = (
    ("torso", "ONE", True, True, False),
    ("neck", "TWO", True, True, False),
    ("left_shoulder", "THREE", True, True, False),
    ("right_shoulder", "FOUR", True, True, False),
    ("left_hand", "FIVE", True, True, False),
    ("right_hand", "SIX", True, True, False),
    ("pants", "SEVEN", True, True, False),
    ("left_ankle", "EIGHT", True, True, False),
    ("right_ankle", "NINE", True, True, False),
    ("feet", "ZERO", True, True, False),
)

# Animator-only control rig for the large/tall Toon.  These controls live in a
# separate armature because Panda joints do not contain Blender bone lengths
# and YABEE exports every bone in a selected armature, including non-deforming
# helpers.  The separate rig drives the untouched game skeleton through
# constraints and is visually baked back to the original three part armatures
# before split export.
TALL_TOON_RIG_NAME = "TT_Tall_Toon_Control_Rig"
TALL_TOON_RIG_VERSION = 3
TALL_TOON_RIG_TAG = "toon_tall_control_rig"
TALL_TOON_RIG_CONSTRAINT_PREFIX = "TT_TALL_RIG_"
TALL_TOON_RIG_DRIVER_PREFIX = "DRV_"
TALL_TOON_RIG_PREVIEW_STATE_PROP = "toon_rig_stock_preview_state"
TALL_TOON_RIG_DRIVER_BASELINES_PROP = "toon_rig_driver_baselines"
TALL_TOON_IK_ASSIST_PROP = "toon_rig_ik_assist"
TALL_TOON_CONTROL_CLIP_TAG = "toon_tall_control_clip"
TALL_TOON_CONTROL_CLIP_SUPPORT_PROP = "toon_tall_control_support_actions"
TALL_TOON_CONTROL_CLIP_VERSION = 1
TALL_TOON_RIG_FULL_COVERAGE_PROP = "toon_tall_full_driver_coverage"
TALL_TOON_ELBOW_BEND_PROP = "elbow_bend"
TALL_TOON_ELBOW_BEND_FOLD_FRACTION = 0.5
TALL_TOON_RIG_CONTROL_LAYER = 0
TALL_TOON_RIG_MECHANISM_LAYER = 1
TALL_TOON_RIG_DRIVER_LAYER = 2
TALL_TOON_RIG_CONTROL_NAMES = (
    "CTRL_master",
    "CTRL_hips",
    "CTRL_body",
    "CTRL_spine",
    "CTRL_chest",
    "CTRL_neck",
    "CTRL_head",
    "CTRL_hand_ik.L",
    "CTRL_elbow_pole.L",
    "CTRL_hand_ik.R",
    "CTRL_elbow_pole.R",
    "CTRL_foot_ik.L",
    "CTRL_knee_pole.L",
    "CTRL_toe.L",
    "CTRL_foot_ik.R",
    "CTRL_knee_pole.R",
    "CTRL_toe.R",
)
TALL_TOON_RIG_CONTROL_GROUPS = {
    "ALL": TALL_TOON_RIG_CONTROL_NAMES,
    "BODY": ("CTRL_master", "CTRL_hips", "CTRL_body", "CTRL_spine", "CTRL_chest"),
    "HEAD": ("CTRL_neck", "CTRL_head"),
    "ARMS": ("CTRL_hand_ik.L", "CTRL_elbow_pole.L", "CTRL_hand_ik.R", "CTRL_elbow_pole.R"),
    "LEGS": (
        "CTRL_foot_ik.L",
        "CTRL_knee_pole.L",
        "CTRL_toe.L",
        "CTRL_foot_ik.R",
        "CTRL_knee_pole.R",
        "CTRL_toe.R",
    ),
    "LEFT": ("CTRL_hand_ik.L", "CTRL_elbow_pole.L", "CTRL_foot_ik.L", "CTRL_knee_pole.L", "CTRL_toe.L"),
    "RIGHT": ("CTRL_hand_ik.R", "CTRL_elbow_pole.R", "CTRL_foot_ik.R", "CTRL_knee_pole.R", "CTRL_toe.R"),
}
TALL_TOON_RIG_CONTROL_GROUP_ITEMS = (
    ("ALL", "All", "Select every animator-facing Tall Toon control"),
    ("BODY", "Body", "Select master, hips, body, spine, and chest controls"),
    ("HEAD", "Head", "Select neck and head controls"),
    ("ARMS", "Arms", "Select both hand IK and elbow pole controls"),
    ("LEGS", "Legs", "Select both foot IK, knee pole, and toe controls"),
    ("LEFT", "Left", "Select left-side limb controls"),
    ("RIGHT", "Right", "Select right-side limb controls"),
)
TALL_TOON_RIG_REQUIRED_BONES = {
    "legs": (
        "def_left_hip",
        "def_left_knee",
        "def_left_ankle",
        "def_left_ball",
        "def_right_hip",
        "def_right_knee",
        "def_right_ankle",
        "def_right_ball",
        "joint_hips",
    ),
    "torso": (
        "root",
        "def_spineB",
        "def_cageA",
        "def_neck",
        "def_head",
        "def_left_shoulder",
        "def_left_elbow",
        "def_left_forearm",
        "def_left_neg_wrist",
        "def_left_wrist",
        "def_left_palm",
        "def_left_sleeve_long",
        "def_left_sleeve_short",
        "def_right_shoulder",
        "def_right_elbow",
        "def_right_forearm",
        "def_right_neg_wrist",
        "def_right_wrist",
        "def_right_palm",
        "def_right_sleeve_long",
        "def_right_sleeve_short",
    ),
}
POSE_BONE_DATA_PATH_RE = re.compile(r'^pose\.bones\["([^"]+)"\]\.([A-Za-z_]+)$')
POSE_BONE_CUSTOM_PROP_DATA_PATH_RE = re.compile(
    r'^pose\.bones\["([^"]+)"\]\["([^"]+)"\]$'
)
FIT_EPSILON = 0.00001
FIT_STATIC_EPSILON = 0.025
FIT_FOOT_BONE_NAMES = ("def_left_ball", "def_right_ball", "def_left_ankle", "def_right_ankle")
FIT_FLOOR_MOVER_BONE_NAMES = ("def_left_hip", "def_right_hip", "joint_hips")
FIT_ROOT_FALLBACK_BONE_NAMES = ("joint_root", "root", "joint_hips")
FIT_REFERENCE_FOOT_OFFSET_BONES = (
    "def_left_knee",
    "def_right_knee",
    "def_left_ankle",
    "def_right_ankle",
    "def_left_ball",
    "def_right_ball",
)
FIT_AUTO_FOOT_OFFSET_BONE_PAIRS = (
    ("def_left_knee", "def_right_knee"),
    ("def_left_ankle", "def_right_ankle"),
    ("def_left_ball", "def_right_ball"),
)
FIT_AUTO_FOOT_OFFSET_AXIS = 0
FIT_AUTO_FOOT_MIN_OFFSET = 0.05
FIT_AUTO_FOOT_MAGNITUDE_TOLERANCE = 0.35
FIT_AUTO_HIP_SIDE_AXIS = 0
FIT_AUTO_HIP_Y_AXIS = 1
FIT_AUTO_HIP_HEIGHT_AXIS = 2
FIT_AUTO_HIP_MOTION_DIFF_THRESHOLD = 0.35
FIT_AUTO_HIP_HEIGHT_DIFF_THRESHOLD = 0.04
FIT_AUTO_HIP_REPAIR_SIGNATURE_PROP = "toon_auto_hip_position_signature"

_SCAN_RUNNING = False
_AUTO_BODY_REPLACE_RUNNING = False
_AUTO_ANIM_SWITCH_RUNNING = False
_TOON_SHAPE_UPDATE_RUNNING = False
_ADDON_KEYMAPS = []


def addon_msg(self, message):
    try:
        self.report({"INFO"}, message)
    except Exception:
        print(message)


def _clean_dir(path):
    return bpy.path.abspath(path or "").strip().strip('"')


def _to_panda_path(root, full_path):
    rel = os.path.relpath(full_path, root).replace("\\", "/")
    bits = rel.split("/")
    for i, bit in enumerate(bits):
        if bit.startswith("phase_"):
            return "/".join(bits[i:])
    return rel


def _find_tool(settings, name):
    candidates = []
    if settings.panda_bin_dir:
        base = _clean_dir(settings.panda_bin_dir)
        candidates.append(os.path.join(base, name + ".exe"))
        candidates.append(os.path.join(base, name))
    env = os.environ.get("PANDA3D_BIN")
    if env:
        candidates.append(os.path.join(env, name + ".exe"))
        candidates.append(os.path.join(env, name))
    from_path = shutil.which(name) or shutil.which(name + ".exe")
    if from_path:
        candidates.append(from_path)
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return None


def _run_converter(tool, src, dst):
    attempts = ([tool, "-o", dst, src], [tool, src, dst])
    last = None
    for cmd in attempts:
        try:
            subprocess.check_output(cmd, stderr=subprocess.STDOUT)
            return True, ""
        except subprocess.CalledProcessError as e:
            last = e.output.decode("utf-8", errors="replace")
        except Exception as e:
            last = str(e)
    return False, last or "unknown converter error"


def _ensure_egg(settings, filepath):
    filepath = _clean_dir(filepath)
    lower = filepath.lower()
    if lower.endswith(".egg"):
        return filepath
    if lower.endswith(".egg.pz"):
        return filepath
    if not lower.endswith(".bam"):
        return filepath
    tool = _find_tool(settings, "bam2egg")
    if not tool:
        raise RuntimeError("Could not find bam2egg. Set Panda3D Bin Dir or add Panda3D's bin folder to PATH.")

    # Cache by resource-relative path, not only by file stem.  The old stem-only
    # cache could accidentally reuse a stale/empty EGG if two props shared a name
    # or if the BAM changed after a failed conversion.
    cache_root = Path(_clean_dir(settings.resource_root)) / ".toon_anim_cache" / "egg"
    try:
        rel = os.path.relpath(filepath, _clean_dir(settings.resource_root))
    except Exception:
        rel = os.path.basename(filepath)
    safe_rel = re.sub(r"[^A-Za-z0-9_.-]+", "_", rel.replace("\\", "/"))
    dst = cache_root / (Path(safe_rel).with_suffix(".egg").name)
    cache_root.mkdir(parents=True, exist_ok=True)

    src_mtime = 0.0
    try:
        src_mtime = os.path.getmtime(filepath)
    except Exception:
        pass
    if dst.exists() and os.path.getsize(str(dst)) > 0:
        try:
            if os.path.getmtime(str(dst)) >= src_mtime:
                return str(dst)
        except Exception:
            pass

    ok, output = _run_converter(tool, filepath, str(dst))
    if not ok:
        raise RuntimeError("bam2egg failed for %s:\n%s" % (filepath, output))
    if not dst.exists() or os.path.getsize(str(dst)) <= 0:
        raise RuntimeError("bam2egg did not create a readable EGG for %s." % filepath)
    return str(dst)



def _battle_prop_actor_name_from_path(filepath):
    stem = Path(filepath).stem
    lower = stem.lower()
    if lower.endswith("-mod"):
        stem = stem[:-4]
    elif lower.endswith("-chan"):
        stem = stem[:-5]
    stem = re.sub(r"[^A-Za-z0-9_]+", "_", stem).strip("_")
    return stem or "prop"


def _battle_prop_root_objects(objects):
    object_set = set(objects)
    roots = [obj for obj in objects if obj.parent not in object_set]
    return roots or list(objects)


def _make_battle_empty(context, name, location=(0.0, 0.0, 0.0), display_type="PLAIN_AXES", display_size=1.0):
    empty = bpy.data.objects.new(name, None)
    empty.empty_display_type = display_type
    empty.empty_display_size = display_size
    empty.location = location
    context.collection.objects.link(empty)
    return empty


def _select_objects(context, objects, active=None):
    """Select objects without requiring an Object-mode UI context.

    Blender's ``bpy.ops.object.select_all`` fails its poll while the user is in
    Pose/Edit mode or when an import operator is finishing from a file-browser
    region.  Hand-prop imports can legitimately run in those contexts, so use
    the view-layer data API exclusively and only make an object active after
    Blender confirms it could be selected in that view layer.
    """
    view_layer = context.view_layer

    for obj in list(view_layer.objects):
        try:
            obj.select_set(False, view_layer=view_layer)
        except (ReferenceError, RuntimeError):
            pass

    try:
        view_layer.objects.active = None
    except (ReferenceError, RuntimeError):
        pass

    candidates = list(objects or ())
    if active is not None:
        candidates.append(active)

    selected = []
    seen = set()
    for obj in candidates:
        if obj is None:
            continue
        try:
            pointer = obj.as_pointer()
            if not pointer or pointer in seen:
                continue
            seen.add(pointer)
            if view_layer.objects.get(obj.name) is not obj:
                continue
            obj.select_set(True, view_layer=view_layer)
            if obj.select_get(view_layer=view_layer):
                selected.append(obj)
        except (ReferenceError, RuntimeError):
            continue

    new_active = next((obj for obj in selected if obj is active), None)
    if new_active is None and selected:
        new_active = selected[0]
    if new_active is not None:
        try:
            view_layer.objects.active = new_active
        except (ReferenceError, RuntimeError):
            new_active = None
    return new_active


def _wrap_battle_prop_in_root_empty(context, objects, actor_name):
    root = _make_battle_empty(context, "%s_root" % actor_name, display_type="ARROWS", display_size=1.25)
    root["tt_prop_actor_name"] = actor_name
    root["tt_prop_export_root"] = True
    root["toon_battle_prop_root"] = True
    for obj in _battle_prop_root_objects(objects):
        obj.parent = root
        obj.matrix_parent_inverse = root.matrix_world.inverted_safe()
    return root


def _battle_import_messages(messages):
    if not messages:
        return ""
    lines = []
    for level, msg in messages[-12:]:
        lines.append("%s: %s" % (level, msg))
    return "\n".join(lines)


def _convert_battle_prop_to_egg(settings, filepath):
    filepath = _clean_dir(filepath)
    lower = filepath.lower()
    if lower.endswith(".egg") or lower.endswith(".egg.pz"):
        return filepath, None, ""
    if not lower.endswith(".bam"):
        return filepath, None, ""
    tool = _find_tool(settings, "bam2egg")
    if not tool:
        raise RuntimeError("Could not find bam2egg. Set Panda3D Bin Dir in the Toon Anim Setup panel.")
    temp_dir = tempfile.mkdtemp(prefix="toontown_prop_import_")
    egg_path = os.path.join(temp_dir, Path(filepath).stem + ".egg")
    ok, output = _run_converter(tool, filepath, egg_path)
    if not ok:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise RuntimeError("bam2egg failed for %s:\n%s" % (filepath, output))
    if not os.path.exists(egg_path) or os.path.getsize(egg_path) <= 0:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise RuntimeError("bam2egg finished but did not create a readable EGG for %s." % filepath)
    return egg_path, temp_dir, output


def _import_battle_prop_objects(context, filepath):
    settings = context.scene.toon_anim_settings
    filepath = _resolve_prop_preview_path(settings, filepath)
    if not filepath or not os.path.isfile(filepath):
        raise RuntimeError("Choose an existing .bam, .egg, or .egg.pz battle prop file.")
    egg_path, temp_dir, converter_output = _convert_battle_prop_to_egg(settings, filepath)
    try:
        objects, _actions, messages = _import_static_prop_egg_with_fallback(egg_path, search_dir=settings.resource_root)
        if not objects:
            details = _battle_import_messages(messages)
            if converter_output:
                tail = "\n".join((converter_output or "").splitlines()[-8:])
                details = (details + "\n" + tail).strip()
            hint = (
                "Converted %s to %s, but Blender imported zero objects. "
                "This usually means the old operator importer did not build the EGG tree; "
                "make sure blender-egg-importer-master is enabled, then try this Toon Anim importer again."
            ) % (filepath, egg_path)
            if details:
                hint += "\n\nImporter details:\n" + details
            raise RuntimeError(hint)
        return objects, temp_dir, filepath
    except Exception:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def _battle_stage_anchor_names(settings):
    return (
        settings.battle_prop_launch_anchor or DEFAULT_BATTLE_LAUNCH_ANCHOR,
        settings.battle_prop_target_anchor or DEFAULT_BATTLE_TARGET_ANCHOR,
    )


def _battle_stage_points(distance=None):
    """Return the real one-Toon/one-Cog battle preview points.

    In the uploaded Toontown source, BattleBase.toonPoints[0] is (0, -6, 0)
    and BattleBase.suitPoints[0] is (0, 5, 0), so the initial center-to-center
    spacing for a normal 1v1 battle is exactly 11 Panda units.  Hand-launched
    prop export does not use this as the flight length; it measures from the
    prop's frame-1 release/root position to the target in the same basis the
    runtime flight parent uses.

    Important: do not build the target from the editable Authored Distance
    field.  A saved .blend can keep an old/custom value there, which made the
    preview Cog drift closer than the real in-game 1v1 battle point while the
    UI still claimed it was using the real 11-unit spacing.
    """
    launch = Vector(DEFAULT_BATTLE_TOON_POINT)
    target = Vector(DEFAULT_BATTLE_SUIT_POINT)
    return launch, target


def _real_battle_stage_distance():
    launch, target = _battle_stage_points()
    return (target - launch).length


def _force_battle_anchor_world_transform(obj, location, display_type=None, display_size=None):
    """Put an anchor at an exact world-space BattleBase point.

    Existing anchors in saved authoring scenes may have been accidentally
    parented, scaled, or given delta transforms.  Setting obj.location alone
    only changes local space in those cases, which is enough to make the Cog
    preview too close even though the numeric point looks correct.
    """
    if not obj:
        return
    if display_type:
        obj.empty_display_type = display_type
    if display_size is not None:
        obj.empty_display_size = display_size
    obj.parent = None
    obj.parent_type = "OBJECT"
    obj.parent_bone = ""
    try:
        obj.matrix_parent_inverse = Matrix.Identity(4)
    except Exception:
        pass
    obj.rotation_mode = "XYZ"
    obj.location = tuple(location)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    for attr, value in (
        ("delta_location", (0.0, 0.0, 0.0)),
        ("delta_rotation_euler", (0.0, 0.0, 0.0)),
        ("delta_rotation_quaternion", (1.0, 0.0, 0.0, 0.0)),
        ("delta_scale", (1.0, 1.0, 1.0)),
    ):
        if hasattr(obj, attr):
            try:
                setattr(obj, attr, value)
            except Exception:
                pass
    obj.matrix_world = Matrix.Translation(Vector(location))


def _update_mesh_geometry(mesh, verts, faces):
    if hasattr(mesh, "clear_geometry"):
        mesh.clear_geometry()
    else:
        mesh.vertices.clear()
        mesh.edges.clear()
        mesh.polygons.clear()
    mesh.from_pydata(verts, [], faces)
    mesh.update()


def _create_or_update_battle_floor_guide(context, launch, target):
    if not launch or not target:
        return None, None
    launch_pos = launch.matrix_world.to_translation()
    target_pos = target.matrix_world.to_translation()
    floor_pos = Vector((target_pos.x, target_pos.y, 0.0))

    floor_target = bpy.data.objects.get(DEFAULT_BATTLE_FLOOR_TARGET)
    if floor_target is None:
        floor_target = _make_battle_empty(
            context,
            DEFAULT_BATTLE_FLOOR_TARGET,
            location=tuple(floor_pos),
            display_type="CIRCLE",
            display_size=1.25,
        )
    _force_battle_anchor_world_transform(floor_target, floor_pos, display_type="CIRCLE", display_size=1.25)
    floor_target["tt_battle_floor_guide"] = "cog_floor_target"
    floor_target["tt_battle_stage_anchor"] = "floor_target"
    floor_target["tt_battle_stage_point"] = "suit_floor_1v1"
    floor_target["tt_battle_stage_world_point"] = tuple(float(v) for v in floor_pos)
    floor_target.show_name = True

    guide = bpy.data.objects.get(DEFAULT_BATTLE_FLOOR_GUIDE)
    if guide is not None and guide.type != "MESH" and guide.get("tt_battle_floor_guide"):
        bpy.data.objects.remove(guide, do_unlink=True)
        guide = None
    if guide is None:
        mesh = bpy.data.meshes.new(DEFAULT_BATTLE_FLOOR_GUIDE + "_mesh")
        guide = bpy.data.objects.new(DEFAULT_BATTLE_FLOOR_GUIDE, mesh)
        context.collection.objects.link(guide)

    forward = Vector((target_pos.x - launch_pos.x, target_pos.y - launch_pos.y, 0.0))
    if forward.length <= 0.0001:
        forward = Vector((0.0, 1.0, 0.0))
    else:
        forward.normalize()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    start = Vector((launch_pos.x, launch_pos.y, 0.0)) - forward
    end = floor_pos + forward
    half_width = 4.0
    verts = [
        tuple(start - right * half_width),
        tuple(start + right * half_width),
        tuple(end + right * half_width),
        tuple(end - right * half_width),
    ]
    _update_mesh_geometry(guide.data, verts, [(0, 1, 2, 3)])
    guide["tt_battle_floor_guide"] = "floor_plane"
    guide.hide_render = True
    guide.hide_select = True
    guide.show_in_front = True
    guide.display_type = "WIRE"
    guide.location = (0.0, 0.0, 0.0)
    guide.rotation_euler = (0.0, 0.0, 0.0)
    guide.scale = (1.0, 1.0, 1.0)
    return floor_target, guide


def _battle_stage_basis_matrix(launch_object, target_object, origin_object=None, direction_origin_object=None):
    origin_source = origin_object or launch_object
    origin = origin_source.matrix_world.to_translation()
    direction_source = direction_origin_object or origin_source
    direction_origin = direction_source.matrix_world.to_translation()
    target = target_object.matrix_world.to_translation()
    forward = Vector((target.x - direction_origin.x, target.y - direction_origin.y, 0.0))
    if forward.length <= 0.0001:
        raise RuntimeError("Launch and target anchors are in the same place.")
    y_axis = forward.normalized()
    up = Vector((0.0, 0.0, 1.0))
    if abs(y_axis.dot(up)) > 0.98:
        up = Vector((1.0, 0.0, 0.0))
    x_axis = y_axis.cross(up).normalized()
    z_axis = x_axis.cross(y_axis).normalized()
    return Matrix((
        (x_axis.x, y_axis.x, z_axis.x, origin.x),
        (x_axis.y, y_axis.y, z_axis.y, origin.y),
        (x_axis.z, y_axis.z, z_axis.z, origin.z),
        (0.0, 0.0, 0.0, 1.0),
    ))


def _create_or_update_battle_stage_anchors(context, reset_to_real_points=True):
    settings = context.scene.toon_anim_settings
    launch_name, target_name = _battle_stage_anchor_names(settings)
    launch_point, target_point = _battle_stage_points()
    real_distance = _real_battle_stage_distance()

    launch = bpy.data.objects.get(launch_name)
    if launch is None:
        launch = _make_battle_empty(
            context,
            launch_name,
            location=tuple(launch_point),
            display_type="SPHERE",
            display_size=0.6,
        )
    if reset_to_real_points:
        _force_battle_anchor_world_transform(launch, launch_point, display_type="SPHERE", display_size=0.6)

    target = bpy.data.objects.get(target_name)
    if target is None:
        target = _make_battle_empty(
            context,
            target_name,
            location=tuple(target_point),
            display_type="CUBE",
            display_size=0.8,
        )
    if reset_to_real_points:
        _force_battle_anchor_world_transform(target, target_point, display_type="CUBE", display_size=0.8)
    _create_or_update_battle_floor_guide(context, launch, target)

    # Keep the exporter scale field synchronized with BattleBase, instead of
    # letting an old saved value silently shorten the 1v1 staging distance.
    try:
        settings.battle_prop_authored_distance = real_distance
    except Exception:
        pass

    launch["tt_battle_stage_anchor"] = "launch"
    launch["tt_battle_stage_point"] = "toon_1v1"
    target["tt_battle_stage_anchor"] = "target"
    target["tt_battle_stage_point"] = "suit_1v1"
    launch["tt_battle_stage_world_point"] = tuple(float(v) for v in launch_point)
    target["tt_battle_stage_world_point"] = tuple(float(v) for v in target_point)
    launch["tt_battle_stage_distance"] = real_distance
    target["tt_battle_stage_distance"] = real_distance
    bpy.context.view_layer.update()
    return launch, target


def _set_world_loc_hpr(obj, location, hpr=(0.0, 0.0, 0.0)):
    if not obj:
        return
    obj.location = location
    obj.rotation_mode = "XYZ"
    # The exporter samples Blender XYZ as Panda r/p/h, so setting Z to heading
    # matches the way the battle code stores actor H values.
    obj.rotation_euler = (
        math.radians(float(hpr[2])),
        math.radians(float(hpr[1])),
        math.radians(float(hpr[0])),
    )
    bpy.context.view_layer.update()


def _place_preview_toon_at_launch(context, launch):
    legs = _latest_part_armature_for_settings(context, "legs")
    if not legs:
        return False
    _set_world_loc_hpr(legs, launch.matrix_world.to_translation(), (0.0, 0.0, 0.0))
    legs["tt_battle_preview_actor"] = "toon"
    return True


def _place_preview_cog_at_target(context, body_armature, target):
    if not body_armature:
        return False
    _set_world_loc_hpr(body_armature, target.matrix_world.to_translation(), (DEFAULT_BATTLE_SUIT_H, 0.0, 0.0))
    body_armature["tt_battle_preview_actor"] = "target_cog"
    return True


def _prop_anim_sibling_path(model_path):
    model_path = _clean_dir(model_path)
    if not model_path:
        return ""
    path = Path(model_path)
    name = path.name
    lower = name.lower()
    suffixes = (".bam", ".egg", ".egg.pz")
    ext = ""
    stem = name
    for candidate_ext in suffixes:
        if lower.endswith(candidate_ext):
            ext = name[-len(candidate_ext):]
            stem = name[:-len(candidate_ext)]
            break
    stem_lower = stem.lower()
    if stem_lower.endswith("-mod"):
        base = stem[:-4]
    elif stem_lower.endswith("_mod"):
        base = stem[:-4]
    else:
        base = stem
    candidates = []
    for candidate_ext in (ext, ".bam", ".egg", ".egg.pz"):
        if not candidate_ext:
            continue
        candidates.append(path.with_name(base + "-chan" + candidate_ext))
        candidates.append(path.with_name(base + "_chan" + candidate_ext))
    seen = set()
    for candidate in candidates:
        key = str(candidate).lower()
        if key in seen:
            continue
        seen.add(key)
        if candidate.is_file():
            return str(candidate)
    return str(path.with_name(base + "-chan" + (ext or ".bam")))


def _read_text_egg_from_bam_or_egg(settings, filepath):
    filepath = _resolve_prop_preview_path(settings, filepath)
    if not filepath or not os.path.isfile(filepath):
        raise RuntimeError("Choose an existing .bam, .egg, or .egg.pz animation file.")
    temp_dir = None
    try:
        egg_path, temp_dir, _output = _convert_battle_prop_to_egg(settings, filepath)
        if egg_path.lower().endswith(".egg.pz"):
            raise RuntimeError("Compressed .egg.pz animation preview is not supported here. Convert it to .egg or .bam first.")
        with open(egg_path, "r", encoding="utf-8", errors="ignore") as handle:
            return handle.read(), egg_path
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


_PROP_CHAN_CHANNEL_RE = re.compile(
    r"<S\$Anim>\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\{\s*<V>\s*\{(?P<values>.*?)\}",
    re.I | re.S,
)
_PROP_CHAN_TABLE_RE = re.compile(
    r"<Table>\s+(?P<name>\"[^\"]+\"|[A-Za-z0-9_.\-]+)\s*\{",
    re.I,
)


def _parse_prop_chan_channels(text):
    channels = {}
    for match in _PROP_CHAN_CHANNEL_RE.finditer(text):
        name = match.group("name").lower()
        if name not in {"i", "j", "k", "h", "p", "r", "x", "y", "z"}:
            continue
        values = [float(value) for value in re.findall(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", match.group("values"))]
        if values:
            channels[name] = values
    return channels


def _parse_prop_chan_egg_tables(text):
    """Parse a prop -chan egg into per-joint channel dicts.

    Returns (fps, [(joint_name, channels), ...]) in file order.  The root
    joint is written first by the exporter; later tables are moving-part /
    locator joints (e.g. joint_head on a two-part sprinkler prop).
    """
    fps = 24.0
    fps_match = re.search(r"<Scalar>\s+fps\s*\{\s*([-+]?\d+(?:\.\d+)?)\s*\}", text, re.I)
    if fps_match:
        try:
            fps = float(fps_match.group(1))
        except Exception:
            fps = 24.0

    matches = list(_PROP_CHAN_TABLE_RE.finditer(text))
    tables = []
    for i, match in enumerate(matches):
        name = match.group("name").strip('"')
        if name.lower() in {"<skeleton>", "morph"}:
            continue
        segment_end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        channels = _parse_prop_chan_channels(text[match.end():segment_end])
        if channels:
            tables.append((name, channels))
    return fps, tables


def _parse_prop_chan_egg_text(text):
    fps, tables = _parse_prop_chan_egg_tables(text)
    if not tables:
        raise RuntimeError("No i/j/k/h/p/r/x/y/z animation channels were found in the prop -chan file.")
    # First joint table is the animated prop root; extra tables belong to
    # moving-part joints and are applied separately to matching empties.
    channels = tables[0][1]
    frame_count = max(len(values) for values in channels.values())
    return fps, frame_count, channels


def _channel_value(channels, name, index, default=0.0):
    values = channels.get(name)
    if not values:
        return default
    if index < len(values):
        return values[index]
    return values[-1]


def _panda_hpr_to_blender_euler(h_degrees, p_degrees, r_degrees):
    matrix = (
        Matrix.Rotation(math.radians(h_degrees), 4, "Z") @
        Matrix.Rotation(math.radians(p_degrees), 4, "X") @
        Matrix.Rotation(math.radians(r_degrees), 4, "Y")
    )
    return matrix.to_euler("XYZ")


def _add_keyed_curve(action, data_path, index, values, frame_start):
    curve = action.fcurves.new(data_path=data_path, index=index)
    curve.keyframe_points.add(len(values))
    for offset, value in enumerate(values):
        point = curve.keyframe_points[offset]
        point.co = (frame_start + offset, value)
        point.interpolation = "LINEAR"
    curve.update()
    return curve


def _channels_matrix(channels, index):
    """Rebuild one sampled frame of a prop -chan joint as a Blender matrix."""
    loc = Matrix.Translation((
        _channel_value(channels, "x", index, 0.0),
        _channel_value(channels, "y", index, 0.0),
        _channel_value(channels, "z", index, 0.0),
    ))
    rot = _panda_hpr_to_blender_euler(
        _channel_value(channels, "h", index, 0.0),
        _channel_value(channels, "p", index, 0.0),
        _channel_value(channels, "r", index, 0.0),
    ).to_matrix().to_4x4()
    scale = Matrix.Diagonal((
        _channel_value(channels, "i", index, 1.0),
        _channel_value(channels, "j", index, 1.0),
        _channel_value(channels, "k", index, 1.0),
        1.0,
    ))
    return loc @ rot @ scale


def _apply_prop_chan_part_tables(root, tables, frame_count, frame_start):
    """Preview moving-part joint channels on matching child empties.

    The -chan writes part joints (joint_head etc.) in bundle space as siblings
    of the root joint.  For viewport playback the part empty is keyed with the
    per-frame RELATIVE transform root^-1 @ part, so a moving root does not
    double-transform the part.  The empty's authored action is preserved with
    a fake user so authoring keys are not lost when previewing.
    """
    if len(tables) < 2:
        return []
    root_channels = tables[0][1]
    applied = []
    for joint_name, channels in tables[1:]:
        target = None
        for child in _object_descendants(root):
            if child.type == "EMPTY" and _clean_name(_strip_blender_suffix(child.name), "") == joint_name:
                target = child
                break
        if target is None or target.parent is not root:
            print("Prop chan preview: no direct child empty found for joint '%s'; skipping." % joint_name)
            continue

        if target.animation_data and target.animation_data.action:
            old_action = target.animation_data.action
            if "_preview" not in old_action.name:
                old_action.use_fake_user = True
                target["tt_prop_part_authored_action"] = old_action.name

        target.rotation_mode = "XYZ"
        target.matrix_parent_inverse = Matrix.Identity(4)
        action = bpy.data.actions.new("%s_chan_preview" % joint_name)
        loc_values = [[], [], []]
        rot_values = [[], [], []]
        scale_values = [[], [], []]
        prev_euler = None
        for index in range(frame_count):
            rel = _channels_matrix(root_channels, index).inverted_safe() @ _channels_matrix(channels, index)
            loc, rot, scl = rel.decompose()
            if prev_euler is None:
                euler = rot.to_matrix().to_euler("XYZ")
            else:
                euler = rot.to_matrix().to_euler("XYZ", prev_euler)
            prev_euler = euler
            for axis in range(3):
                loc_values[axis].append(loc[axis])
                rot_values[axis].append(euler[axis])
                scale_values[axis].append(scl[axis])
        for axis in range(3):
            _add_keyed_curve(action, "location", axis, loc_values[axis], frame_start)
            _add_keyed_curve(action, "rotation_euler", axis, rot_values[axis], frame_start)
            _add_keyed_curve(action, "scale", axis, scale_values[axis], frame_start)
        if not target.animation_data:
            target.animation_data_create()
        target.animation_data.action = action
        applied.append(joint_name)
    return applied


def _is_drop_battle_prop(root):
    actor_name = str(root.get("tt_prop_actor_name") or _strip_blender_suffix(root.name) or "").lower()
    actor_name = re.sub(r"[_-]?root$", "", actor_name)
    actor_name = re.sub(r"[_-](?:mod|chan)$", "", actor_name)
    return actor_name in DROP_BATTLE_PROP_NAMES


def _ensure_battle_prop_stage_parent(context, root, origin="launch"):
    settings = context.scene.toon_anim_settings
    launch_name, target_name = _battle_stage_anchor_names(settings)
    launch = bpy.data.objects.get(launch_name)
    target = bpy.data.objects.get(target_name)
    if launch is None or target is None:
        launch, target = _create_or_update_battle_stage_anchors(context, reset_to_real_points=True)
    origin_object = target if origin == "target" else launch

    parent_name = "%s_StagePreview" % root.name
    parent = bpy.data.objects.get(parent_name)
    if parent is None:
        parent = _make_battle_empty(context, parent_name, display_type="ARROWS", display_size=1.1)
        parent["toon_battle_prop_stage_preview"] = True
    parent.matrix_world = _battle_stage_basis_matrix(
        launch,
        target,
        origin_object=origin_object,
        direction_origin_object=origin_object,
    )
    parent["toon_battle_prop_stage_launch"] = launch.name
    parent["toon_battle_prop_stage_target"] = target.name
    parent["toon_battle_prop_stage_origin"] = origin

    root.parent = parent
    root.parent_type = "OBJECT"
    root.parent_bone = ""
    root.matrix_parent_inverse = Matrix.Identity(4)
    root.location = (0.0, 0.0, 0.0)
    root.rotation_mode = "XYZ"
    root.rotation_euler = (0.0, 0.0, 0.0)
    root.scale = (1.0, 1.0, 1.0)
    root["toon_battle_prop_stage_parent"] = parent.name
    bpy.context.view_layer.update()
    return parent


def _apply_prop_chan_to_root(context, root, chan_path, stage_origin=None):
    if not root:
        raise RuntimeError("Import/select a battle prop root first, such as bottlerocket_root.")
    settings = context.scene.toon_anim_settings
    if root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP):
        _restore_battle_prop_hand_preview(root, restore_action=True)

    chan_path = _resolve_prop_preview_path(settings, chan_path)
    text, egg_path = _read_text_egg_from_bam_or_egg(settings, chan_path)
    fps, chan_tables = _parse_prop_chan_egg_tables(text)
    if not chan_tables:
        raise RuntimeError("No i/j/k/h/p/r/x/y/z animation channels were found in the prop -chan file.")
    channels = chan_tables[0][1]
    frame_count = max(len(values) for values in channels.values())

    origin = stage_origin or ("target" if _is_drop_battle_prop(root) else "launch")
    _ensure_battle_prop_stage_parent(context, root, origin=origin)
    root.rotation_mode = "XYZ"
    frame_start = 1
    action_name = "%s_%s_preview" % (
        _clean_name(root.get("tt_prop_actor_name") or _strip_blender_suffix(root.name), "prop"),
        Path(chan_path).stem,
    )
    action = bpy.data.actions.new(action_name)

    loc_values = [[], [], []]
    rot_values = [[], [], []]
    scale_values = [[], [], []]
    for index in range(frame_count):
        loc_values[0].append(_channel_value(channels, "x", index, 0.0))
        loc_values[1].append(_channel_value(channels, "y", index, 0.0))
        loc_values[2].append(_channel_value(channels, "z", index, 0.0))
        # Panda H/P/R rotates around Z/X/Y.  Convert back to Blender's XYZ
        # Euler curves so viewport playback matches the in-game Actor.
        euler = _panda_hpr_to_blender_euler(
            _channel_value(channels, "h", index, 0.0),
            _channel_value(channels, "p", index, 0.0),
            _channel_value(channels, "r", index, 0.0),
        )
        rot_values[0].append(euler.x)
        rot_values[1].append(euler.y)
        rot_values[2].append(euler.z)
        scale_values[0].append(_channel_value(channels, "i", index, 1.0))
        scale_values[1].append(_channel_value(channels, "j", index, 1.0))
        scale_values[2].append(_channel_value(channels, "k", index, 1.0))

    for axis in range(3):
        _add_keyed_curve(action, "location", axis, loc_values[axis], frame_start)
        _add_keyed_curve(action, "rotation_euler", axis, rot_values[axis], frame_start)
        _add_keyed_curve(action, "scale", axis, scale_values[axis], frame_start)

    if not root.animation_data:
        root.animation_data_create()
    root.animation_data.action = action
    root["tt_prop_chan_source"] = chan_path
    root["tt_prop_chan_preview_action"] = action.name
    root["tt_prop_chan_preview_egg"] = egg_path

    part_joints = _apply_prop_chan_part_tables(root, chan_tables, frame_count, frame_start)
    if part_joints:
        print("Prop chan preview: applied moving-part channel(s) to %s." % ", ".join(part_joints))

    scene = context.scene
    scene.frame_start = frame_start
    scene.frame_end = max(scene.frame_end, frame_start + frame_count - 1)
    try:
        scene.render.fps = int(round(fps))
        scene.render.fps_base = 1.0
    except Exception:
        pass
    scene.frame_set(frame_start)
    bpy.context.view_layer.update()
    return action, fps, frame_count

def _strip_blender_suffix(name):
    return re.sub(r"\.\d{3}$", "", name or "")


def _clean_name(value, fallback):
    """Return an Egg-safe name for prop Actor/DCS/joint nodes.

    This helper is intentionally local to the Toon Anim addon too; the BAM
    exporter addon has its own copy, but Blender does not share module globals
    between separately installed addons.
    """
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value or "")).strip("._-")
    if not name:
        name = str(fallback or "prop")
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("._-") or "prop"


def _find_loaded_addon(predicate):
    for module in list(sys.modules.values()):
        try:
            if predicate(module):
                return module
        except Exception:
            pass
    if addon_utils:
        try:
            modules = addon_utils.modules()
        except Exception:
            modules = []
        for module in modules:
            try:
                if predicate(module):
                    return module
            except Exception:
                pass
    return None


def _get_egg_importer_module():
    module = _find_loaded_addon(
        lambda m: hasattr(m, "importer")
        and getattr(m, "bl_info", {}).get("name") == "Import Panda3D .egg models"
    )
    if module:
        return module.importer
    return None


def _new_import_context():
    importer = _get_egg_importer_module()
    if not importer:
        return None, None, []
    context = importer.EggContext()
    messages = []

    def remember(level, msg):
        messages.append((level, context.prefix_message(msg)))

    context.info = lambda msg: remember("INFO", msg)
    context.warn = lambda msg: remember("WARNING", msg)
    context.error = lambda msg: remember("ERROR", msg)
    return importer, context, messages


def _operator_import_egg(filepath):
    filepath = _clean_dir(filepath)
    directory = os.path.dirname(filepath)
    filename = os.path.basename(filepath)
    kwargs = {
        "filepath": filepath,
        "directory": directory,
        "files": [{"name": filename}],
    }
    try:
        result = bpy.ops.import_scene.egg(**kwargs)
    except TypeError:
        result = bpy.ops.import_scene.egg(filepath=filepath)
    if result == {"CANCELLED"}:
        raise RuntimeError("Blender's EGG importer cancelled while importing %s" % filepath)


_EGG_NUMBER_RE = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")
_EGG_VERTEX_UV_RE = re.compile(r"<UV>\s*\{([^}]*)\}", re.I | re.S)
_EGG_VERTEX_RGBA_RE = re.compile(r"<RGBA>\s*\{([^}]*)\}", re.I | re.S)


def _egg_named_blocks(text, tag):
    pattern = re.compile(
        r"<%s>\s+(?:\"(?P<qname>[^\"]+)\"|(?P<name>[^\s{]+))\s*\{"
        % re.escape(tag),
        re.I,
    )
    for match in pattern.finditer(text):
        open_brace = text.find("{", match.start(), match.end())
        if open_brace < 0:
            continue
        close_brace = _find_matching_brace(text, open_brace)
        if close_brace < 0:
            continue
        yield match.group("qname") or match.group("name"), text[open_brace + 1:close_brace]


def _egg_unnamed_blocks(text, tag):
    pattern = re.compile(r"<%s>\s*\{" % re.escape(tag), re.I)
    for match in pattern.finditer(text):
        open_brace = text.find("{", match.start(), match.end())
        if open_brace < 0:
            continue
        close_brace = _find_matching_brace(text, open_brace)
        if close_brace < 0:
            continue
        yield text[open_brace + 1:close_brace]


def _egg_numbers(text):
    return [float(value) for value in _EGG_NUMBER_RE.findall(text or "")]


def _parse_egg_textures(text):
    textures = {}
    for name, body in _egg_named_blocks(text, "Texture"):
        match = re.search(r"\"([^\"]+)\"", body)
        if match:
            textures[name] = match.group(1)
    return textures


def _parse_egg_vertex_pools(text):
    pools = {}
    for pool_name, pool_body in _egg_named_blocks(text, "VertexPool"):
        vertices = {}
        for vertex_name, vertex_body in _egg_named_blocks(pool_body, "Vertex"):
            try:
                vertex_index = int(vertex_name)
            except Exception:
                continue
            values = _egg_numbers(vertex_body)
            if len(values) < 3:
                continue
            uv = (0.0, 0.0)
            uv_match = _EGG_VERTEX_UV_RE.search(vertex_body)
            if uv_match:
                uv_values = _egg_numbers(uv_match.group(1))
                if len(uv_values) >= 2:
                    uv = (uv_values[0], uv_values[1])
            color = (1.0, 1.0, 1.0, 1.0)
            color_match = _EGG_VERTEX_RGBA_RE.search(vertex_body)
            if color_match:
                color_values = _egg_numbers(color_match.group(1))
                if len(color_values) >= 4:
                    color = tuple(color_values[:4])
            vertices[vertex_index] = {
                "co": (values[0], values[1], values[2]),
                "uv": uv,
                "color": color,
            }
        if vertices:
            pools[pool_name] = vertices
    return pools


def _resolve_egg_texture_path(texture_path, search_dir):
    texture_path = (texture_path or "").replace("\\", os.sep).replace("/", os.sep)
    if not texture_path:
        return ""
    candidates = []
    if os.path.isabs(texture_path):
        candidates.append(texture_path)
    if search_dir:
        search_dir = _clean_dir(search_dir)
        candidates.append(os.path.join(search_dir, texture_path))
        if os.path.basename(search_dir).lower() != "resources":
            candidates.append(os.path.join(os.path.dirname(search_dir), texture_path))
    for candidate in candidates:
        candidate = _clean_dir(candidate)
        if candidate and os.path.isfile(candidate):
            return candidate
    return ""


def _material_for_egg_texture(texture_name, texture_path, search_dir, cache):
    key = texture_name or "default"
    if key in cache:
        return cache[key]
    material = bpy.data.materials.new("Egg_%s" % _clean_name(key, "material"))
    material.diffuse_color = (1.0, 1.0, 1.0, 1.0)
    resolved = _resolve_egg_texture_path(texture_path, search_dir)
    if resolved:
        try:
            image = bpy.data.images.load(resolved, check_existing=True)
            material.use_nodes = True
            nodes = material.node_tree.nodes
            bsdf = nodes.get("Principled BSDF")
            tex_node = nodes.new(type="ShaderNodeTexImage")
            tex_node.image = image
            if bsdf:
                material.node_tree.links.new(tex_node.outputs.get("Color"), bsdf.inputs.get("Base Color"))
        except Exception:
            pass
    cache[key] = material
    return material


def _fallback_import_static_prop_egg(filepath, search_dir=None):
    """Import simple prop EGG meshes when the old external importer trips.

    This is deliberately mesh-only.  It is meant for stock battle prop -mod
    files such as piano/safe/flowerpot, where the Toon Anim addon wraps the
    visible mesh in a root Empty and applies the -chan motion to that root.
    """
    with open(filepath, "r", encoding="utf-8", errors="ignore") as handle:
        text = handle.read()
    pools = _parse_egg_vertex_pools(text)
    if not pools:
        raise RuntimeError("Fallback EGG importer found no VertexPool blocks in %s." % filepath)

    textures = _parse_egg_textures(text)

    # Share pool vertices between faces instead of duplicating three vertices
    # per triangle; duplicating made high-poly imports take minutes and look
    # frozen, and tripled the mesh memory for no visual gain.
    verts = []
    pool_maps = {}
    for pool_name, pool_vertices in pools.items():
        mapping = {}
        for vertex_index, vertex in pool_vertices.items():
            mapping[vertex_index] = len(verts)
            verts.append(vertex["co"])
        pool_maps[pool_name] = mapping

    faces = []
    face_texture_names = []
    loop_uvs = []
    loop_colors = []
    skipped_refs = 0

    vertex_ref_re = re.compile(r"<VertexRef>\s*\{(?P<indices>.*?)<Ref>\s*\{\s*(?P<pool>[^\s}]+)", re.I | re.S)
    tref_re = re.compile(r"<TRef>\s*\{\s*([^\s}]+)", re.I)
    index_re = re.compile(r"\b\d+\b")

    for polygon_body in _egg_unnamed_blocks(text, "Polygon"):
        ref_match = vertex_ref_re.search(polygon_body)
        if not ref_match:
            continue
        pool_name = ref_match.group("pool")
        pool = pools.get(pool_name)
        mapping = pool_maps.get(pool_name)
        if not pool or mapping is None:
            skipped_refs += 1
            continue
        indices = [int(value) for value in index_re.findall(ref_match.group("indices"))]
        if len(indices) < 3:
            continue
        face = []
        missing = False
        for vertex_index in indices:
            mapped = mapping.get(vertex_index)
            if mapped is None:
                missing = True
                break
            face.append(mapped)
        # Blender rejects polygons that repeat a vertex, which the old
        # duplicate-everything path could never produce.
        if missing or len(set(face)) != len(face):
            skipped_refs += 1
            continue
        texture_match = tref_re.search(polygon_body)
        texture_name = texture_match.group(1) if texture_match else "default"
        faces.append(face)
        face_texture_names.append(texture_name)
        for vertex_index in indices:
            vertex = pool[vertex_index]
            loop_uvs.extend(vertex["uv"])
            loop_colors.extend(vertex["color"])

    if not faces:
        raise RuntimeError("Fallback EGG importer found no usable Polygon VertexRef blocks in %s." % filepath)

    mesh_name = _clean_name(Path(filepath).stem, "prop_mesh")
    mesh = bpy.data.meshes.new(mesh_name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()

    material_cache = {}
    material_indices = {}
    for texture_name in face_texture_names:
        if texture_name in material_indices:
            continue
        material = _material_for_egg_texture(texture_name, textures.get(texture_name, ""), search_dir, material_cache)
        mesh.materials.append(material)
        material_indices[texture_name] = len(mesh.materials) - 1
    face_material_indices = [material_indices.get(name, 0) for name in face_texture_names]
    if len(mesh.polygons) == len(face_material_indices):
        mesh.polygons.foreach_set("material_index", face_material_indices)
    else:
        for polygon, material_index in zip(mesh.polygons, face_material_indices):
            polygon.material_index = material_index

    # foreach_set is the bulk C-side path; per-element uv_layer.data[i]
    # assignment is what froze Blender on models with millions of loops.
    if loop_uvs and len(mesh.loops) * 2 == len(loop_uvs):
        uv_layer = mesh.uv_layers.new(name="UVMap")
        uv_layer.data.foreach_set("uv", loop_uvs)
    if loop_colors and len(mesh.loops) * 4 == len(loop_colors):
        color_layer = mesh.vertex_colors.new(name="EggColor")
        color_layer.data.foreach_set("color", loop_colors)

    obj = bpy.data.objects.new(mesh_name, mesh)
    bpy.context.collection.objects.link(obj)
    obj["toon_prop_fallback_egg_import"] = True
    obj["toon_prop_fallback_skipped_refs"] = skipped_refs
    return [obj], [("WARNING", "Used built-in static prop EGG fallback importer for %s." % filepath)]


# Above this size the external "Import Panda3D .egg models" addon does not
# fail -- it grinds for many minutes to hours of per-vertex Python and looks
# like a hard freeze.  Stock Toontown props are well under 1 MB; anything
# bigger is a high-poly custom/online model that the mesh-only built-in
# importer handles in a couple of seconds.
_BIG_EGG_BYTES = 4 * 1024 * 1024


def _import_static_prop_egg_with_fallback(filepath, search_dir=None):
    try:
        egg_size = os.path.getsize(filepath)
    except Exception:
        egg_size = 0
    if egg_size > _BIG_EGG_BYTES:
        print(
            "Toon Anim: %s is %.1f MB; using the fast built-in mesh importer "
            "instead of the external EGG importer." % (filepath, egg_size / 1e6)
        )
        objects, messages = _fallback_import_static_prop_egg(filepath, search_dir=search_dir)
        messages.append((
            "INFO",
            "High-poly EGG (%.1f MB): imported mesh-only with the built-in importer." % (egg_size / 1e6),
        ))
        return objects, [], messages
    before_objects = set(bpy.data.objects)
    try:
        objects, actions, messages = _import_egg_files([filepath], search_dir=search_dir)
        return objects, actions, messages
    except Exception as original_error:
        for obj in [obj for obj in bpy.data.objects if obj not in before_objects]:
            try:
                bpy.data.objects.remove(obj, do_unlink=True)
            except TypeError:
                bpy.data.objects.remove(obj)
            except Exception:
                pass
        objects, messages = _fallback_import_static_prop_egg(filepath, search_dir=search_dir)
        messages.append(("WARNING", "External EGG importer failed first: %s" % original_error))
        return objects, [], messages


def _import_egg_files(filepaths, auto_bind=True, search_dir=None):
    filepaths = [_clean_dir(path) for path in filepaths]
    before_objects = set(bpy.data.objects)
    before_actions = set(bpy.data.actions)
    _importer, context, messages = _new_import_context()
    if context:
        roots = []
        for filepath in filepaths:
            context.search_dir = _clean_dir(search_dir) if search_dir else os.path.dirname(filepath)
            roots.append(context.read_file(filepath))
        for root in roots:
            root.build_tree(context)
        context.assign_vertex_groups()
        if auto_bind:
            context.auto_bind()
        context.final_report()
    else:
        for filepath in filepaths:
            try:
                _operator_import_egg(filepath)
            except Exception as e:
                raise RuntimeError(
                    "Could not import EGG. Install/enable blender-egg-importer-master or another "
                    "Blender 2.92-compatible Panda3D EGG importer first.\n%s" % e
                )
    objects = [obj for obj in bpy.data.objects if obj not in before_objects]
    actions = [action for action in bpy.data.actions if action not in before_actions]
    return objects, actions, messages


def _import_egg(filepath):
    objects, _actions, _messages = _import_egg_files([filepath])
    return objects


def _set_yabee_animation(settings, name, frame_start, frame_end, fps):
    anim_list = settings.opt_anim_list.anim_collection
    old_anims = [(anim.name, anim.from_frame, anim.to_frame, anim.fps) for anim in anim_list]
    old_active = settings.opt_anim_list.active_index
    while len(anim_list):
        anim_list.remove(0)
    anim = anim_list.add()
    anim.name = name
    anim.from_frame = int(frame_start)
    anim.to_frame = int(frame_end)
    anim.fps = int(fps)
    settings.opt_anim_list.active_index = 0
    return old_anims, old_active


def _restore_yabee_animation(settings, old_anims, old_active):
    anim_list = settings.opt_anim_list.anim_collection
    while len(anim_list):
        anim_list.remove(0)
    for name, frame_start, frame_end, fps in old_anims:
        anim = anim_list.add()
        anim.name = name
        anim.from_frame = frame_start
        anim.to_frame = frame_end
        anim.fps = fps
    settings.opt_anim_list.active_index = min(old_active, max(0, len(anim_list) - 1))


def _export_egg(filepath, use_selection=True, anim_name=None, frame_start=None, frame_end=None, fps=None, anim_only=True):
    filepath = _clean_dir(filepath)
    if not anim_name:
        anim_name = Path(filepath).stem
    if frame_start is None:
        frame_start = bpy.context.scene.frame_start
    if frame_end is None:
        frame_end = bpy.context.scene.frame_end + 1
    if fps is None:
        fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base

    # Animation-only exports must go through the configured YABEE animation
    # list below.  A generic export_scene.egg operator can silently write a
    # model EGG instead of a bindable <Bundle> animation table.
    if not anim_only and hasattr(bpy.ops, "export_scene"):
        try:
            bpy.ops.export_scene.egg(filepath=filepath, use_selection=use_selection)
            return
        except (AttributeError, TypeError):
            try:
                bpy.ops.export_scene.egg(filepath=filepath)
                return
            except Exception:
                pass
        except Exception:
            pass

    if not hasattr(bpy.context.scene, "yabee_settings"):
        raise RuntimeError("Could not export EGG. Enable the YABEE Panda3D EGG exporter addon first.")

    ysett = bpy.context.scene.yabee_settings
    old_values = {
        "opt_anims_from_actions": ysett.opt_anims_from_actions,
        "opt_separate_anim_files": ysett.opt_separate_anim_files,
        "opt_anim_only": ysett.opt_anim_only,
        "opt_copy_tex_files": ysett.opt_copy_tex_files,
        "opt_tbs_proc": ysett.opt_tbs_proc,
        "opt_merge_actor": ysett.opt_merge_actor,
        "opt_apply_modifiers": ysett.opt_apply_modifiers,
        "opt_pview": ysett.opt_pview,
    }
    old_anims, old_active = _set_yabee_animation(ysett, anim_name, frame_start, frame_end, fps)
    try:
        ysett.opt_anims_from_actions = False
        ysett.opt_separate_anim_files = False
        ysett.opt_anim_only = anim_only
        ysett.opt_copy_tex_files = False
        ysett.opt_tbs_proc = "NO"
        ysett.opt_merge_actor = False
        ysett.opt_apply_modifiers = False
        ysett.opt_pview = False
        result = bpy.ops.export.panda3d_egg(filepath=filepath)
    except Exception as e:
        raise RuntimeError("Could not export EGG through YABEE.\n%s" % e)
    finally:
        for key, value in old_values.items():
            setattr(ysett, key, value)
        _restore_yabee_animation(ysett, old_anims, old_active)
    if result == {"CANCELLED"}:
        raise RuntimeError("YABEE cancelled while exporting %s" % filepath)


def _clean_egg_text(text, drop_scale=True, drop_shear=True):
    drop_block = re.compile(r"<S\$Anim>\s+(?:s|scale|sx|sy|sz|i|j|k|shear|shxy|shxz|shyz)\b", re.I)
    drop_scalar = re.compile(r"<Scalar>\s+(?:s|scale|sx|sy|sz|i|j|k|shear|shxy|shxz|shyz)\b", re.I)
    order_re = re.compile(r"(<Scalar>\s+order\s*\{)([^}]*)\}", re.I)

    def brace_delta(line):
        return line.count("{") - line.count("}")

    def clean_order(line):
        def repl(m):
            remove = set()
            if drop_scale:
                remove.add("s")
            if drop_shear:
                remove.update("ijk")
            order = "".join(ch for ch in m.group(2).strip() if ch.lower() not in remove)
            return "%s %s }" % (m.group(1), order or "hprxyz")
        return order_re.sub(repl, line)

    lines = text.splitlines(True)
    out = []
    i = 0
    skipped = 0
    while i < len(lines):
        line = lines[i]
        if (drop_scale or drop_shear) and drop_scalar.search(line):
            skipped += 1
            i += 1
            continue
        if (drop_scale or drop_shear) and drop_block.search(line):
            depth = brace_delta(line)
            skipped += 1
            i += 1
            while i < len(lines) and depth > 0:
                depth += brace_delta(lines[i])
                skipped += 1
                i += 1
            continue
        out.append(clean_order(line))
        i += 1
    return "".join(out), skipped


def _clean_egg_file(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as handle:
        text = handle.read()
    cleaned, skipped = _clean_egg_text(text)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(cleaned)
    return skipped


def _egg_float(value):
    if abs(value) < 0.0000001:
        value = 0.0
    return ("%.7g" % value).rstrip("0").rstrip(".") if "." in ("%.7g" % value) else "%.7g" % value


def _format_static_anim_channel(indent, channel, value, frame_count):
    values = [_egg_float(value)] * max(1, int(frame_count))
    wrapped = []
    row_indent = indent + "    "
    for i in range(0, len(values), 7):
        wrapped.append(row_indent + " ".join(values[i:i + 7]))
    return (
        "%s<S$Anim> %s {\n"
        "%s  <V> {\n"
        "%s\n"
        "%s  }\n"
        "%s}\n"
    ) % (indent, channel, indent, "\n".join(wrapped), indent, indent)


def _count_anim_values(xform_body, fallback=1):
    match = re.search(r"<S\$Anim>\s+\w+\s*\{.*?<V>\s*\{([^}]*)\}", xform_body, re.S)
    if not match:
        return max(1, int(fallback))
    return max(1, len(re.findall(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", match.group(1))))


def _find_matching_brace(text, open_brace_index):
    # str.find/str.count run in C.  The old per-character Python loop took
    # tens of seconds per VertexPool on multi-megabyte high-poly EGG files.
    depth = 0
    search_from = open_brace_index
    find = text.find
    count = text.count
    while True:
        close_index = find("}", search_from)
        if close_index < 0:
            return -1
        depth += count("{", search_from, close_index) - 1
        if depth == 0:
            return close_index
        search_from = close_index + 1


def _bone_rest_xyz_map(armature_obj):
    if not armature_obj or armature_obj.type != "ARMATURE":
        return {}
    rest = {}
    for bone in armature_obj.data.bones:
        matrix = _bone_local_matrix(bone)
        translation = matrix.to_translation()
        rest[bone.name] = (translation.x, translation.y, translation.z)
    return rest


def _inject_static_xyz_channels(egg_path, armature_obj, fallback_frame_count=1):
    """Add static joint translation tracks to YABEE animation-only exports.

    Panda3D's Actor animations are not safely sparse for Toon skeletons: when an
    animation table contains only H/P/R for a joint, Panda treats the missing
    X/Y/Z channels as zero during that animation.  For the Toontown split Toon
    rigs that folds the torso/arms/head into the parent joint until the custom
    animation ends.  We keep any real animated X/Y/Z tracks YABEE exported, and
    only add constant rest-pose X/Y/Z tracks when they are missing.
    """
    rest_xyz = _bone_rest_xyz_map(armature_obj)
    if not rest_xyz:
        return 0

    path = Path(egg_path)
    text = path.read_text(encoding="utf-8", errors="ignore")
    table_re = re.compile(
        r"(?P<table_indent>^[ \t]*)<Table>\s+(?:\"(?P<qname>[^\"]+)\"|(?P<name>[^\s{]+))\s*\{\s*\n"
        r"(?P<xfm_indent>[ \t]*)<Xfm\$Anim[^>]*>\s+xform\s*\{",
        re.M,
    )

    insertions = []
    injected = 0
    for match in table_re.finditer(text):
        bone_name = match.group("qname") or match.group("name")
        if bone_name not in rest_xyz:
            continue
        # The match contains both the outer <Table> brace and the inner xform
        # brace.  Insert channels inside <Xfm$Anim>, not beside it.
        open_brace = text.rfind("{", match.start(), match.end())
        if open_brace < 0:
            continue
        close_brace = _find_matching_brace(text, open_brace)
        if close_brace < 0:
            continue
        body = text[open_brace + 1:close_brace]
        missing = [channel for channel in ("x", "y", "z") if not re.search(r"<S\$Anim>\s+%s\b" % channel, body)]
        if not missing:
            continue
        # If the xform has no animated channels at all, it is usually the skeleton
        # root.  Leaving it sparse is safe and avoids adding a differently-sized
        # root track.
        if not re.search(r"<S\$Anim>\s+\w+\b", body):
            continue
        frame_count = _count_anim_values(body, fallback_frame_count)
        channel_indent = match.group("xfm_indent") + "  "
        x, y, z = rest_xyz[bone_name]
        values = {"x": x, "y": y, "z": z}
        snippet = ""
        for channel in missing:
            snippet += _format_static_anim_channel(channel_indent, channel, values[channel], frame_count)
        insertions.append((close_brace, snippet))
        injected += len(missing)

    if not insertions:
        return 0

    for index, snippet in reversed(insertions):
        text = text[:index] + snippet + text[index:]
    path.write_text(text, encoding="utf-8")
    return injected


def _force_animation_bundle_name(egg_path, bundle_name):
    """Make an animation table bind to the exact Panda Actor bundle name."""
    path = Path(egg_path)
    text = path.read_text(encoding="utf-8", errors="ignore")
    bundle_re = re.compile(r'(<Bundle>\s+)(?:"[^"]+"|[^\s{]+)', re.I)
    text, count = bundle_re.subn(r'\1%s' % bundle_name, text, count=1)
    if not count:
        raise RuntimeError("Exported EGG did not contain a Panda <Bundle> animation table.")
    if not re.search(r"<Xfm\$Anim", text, re.I):
        raise RuntimeError("Exported EGG did not contain any joint animation channels.")
    path.write_text(text, encoding="utf-8")


def _cog_export_body(armature):
    if not armature or armature.type != "ARMATURE":
        return ""
    body = str(armature.get("toon_cog_body", "")).lower()
    if body in {"a", "b", "c"}:
        return body
    names = [_strip_blender_suffix(armature.name)]
    names.extend(bone.name for bone in armature.data.bones)
    for name in names:
        match = re.match(r"^suit([abc])$", name, re.I)
        if match:
            return match.group(1).lower()
    return ""


def _validate_cog_export_action(armature, body, action):
    root_name = "suit%s" % body.upper()
    bone_names = {bone.name for bone in armature.data.bones}
    if root_name not in bone_names:
        raise RuntimeError(
            "The selected armature does not contain the required %s skeleton root." % root_name
        )
    missing = set()
    for curve in action.fcurves:
        match = POSE_BONE_DATA_PATH_RE.match(curve.data_path)
        if match and match.group(1) not in bone_names:
            missing.add(match.group(1))
    if missing:
        preview = ", ".join(sorted(missing)[:6])
        raise RuntimeError(
            "The active action targets bones that are not in Cog body %s: %s%s" %
            (body.upper(), preview, "..." if len(missing) > 6 else "")
        )



def _normalize_export_anim_name(raw_name):
    """Return the short animation id used at the end of Toon anim filenames.

    The UI field is meant to contain only the custom animation name, e.g.
    ``hammer_pullout``.  It is easy to paste a full Toontown filename instead,
    e.g. ``tt_a_chr_dgm_shorts_torso_hammer_pullout.egg``.  Since the exporter
    builds the Toontown prefix itself per selected split part, keeping that full
    filename would duplicate the prefix.  Normalize it here so both inputs
    produce ``tt_a_chr_dgm_shorts_torso_hammer_pullout`` for the torso part.
    """
    name = (raw_name or "").strip().strip('"').strip("'")
    if not name:
        return ""

    # Accept a pasted path as well as a bare filename.
    name = re.split(r"[\\/]+", name)[-1]

    # Strip supported Panda/Toontown file extensions.  Handle .egg.pz before
    # .egg so compressed EGG names normalize correctly.
    lowered = name.lower()
    for ext in (".egg.pz", ".egg", ".bam"):
        if lowered.endswith(ext):
            name = name[:-len(ext)]
            break

    # If the user pasted a full Toontown split-animation filename, keep only
    # the animation suffix.  Loop a few times so even an accidentally doubled
    # name normalizes all the way down.
    for _ in range(4):
        match = re.match(
            r"^tt_a_chr_(?:dg[slm])_(?:shorts|skirt)_(?:head|torso|legs)_(.+)$",
            name,
            re.IGNORECASE,
        )
        if not match:
            break
        name = match.group(1)

    # Cog animation outputs use suitA-/suitB-/suitC- prefixes.  Accepting a
    # pasted full filename here avoids producing suitA-suitA_custom.bam.
    cog_match = re.match(r"^suit[abc]-(.+)$", name, re.IGNORECASE)
    if cog_match:
        name = cog_match.group(1)

    # Keep the name filesystem-friendly without being too aggressive.
    name = re.sub(r"\s+", "_", name.strip())
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)
    return name.strip("._-")

def _strip_ext_for_registry(panda_path):
    for ext in (".egg.pz", ".bam", ".egg"):
        if panda_path.lower().endswith(ext):
            return panda_path[:-len(ext)]
    return panda_path


def _filename_anim_name(anim_name):
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", anim_name or "").strip("._-")
    return name.lower() or "custom"


def _friendly_part_token(part):
    if part == "torso":
        return "body"
    if part == "legs":
        return "legs"
    if part == "head":
        return "head"
    return part or "part"


def _export_size_word_for_part(settings, part):
    if part == "legs":
        size = getattr(settings, "leg_style", "m")
        return {"s": "small", "m": "medium", "l": "large"}.get(size, "medium")
    if part == "torso":
        body, _bottom = _torso_body_bottom(getattr(settings, "torso_style", "ms"))
        return BODY_TO_SIZE_WORD.get(body, "medium")
    # Species heads are stored as animal head assets, but the exported split
    # animation belongs to the currently assembled Toon body size.
    return BODY_TO_SIZE_WORD.get(getattr(settings, "body", "dgm"), "medium")


def _friendly_export_stem(settings, part, anim_name):
    # New export naming: head_{name} / body_{name} / legs_{name}.  Only
    # Large-body/Large-leg Toons are supported, so the size/bottom tokens are no
    # longer encoded in the filename.
    return "%s_%s" % (_friendly_part_token(part), _filename_anim_name(anim_name))


def _friendly_match_metadata(match):
    # The size/bottom groups are optional in the new naming scheme; default to
    # Large body + shorts since that is the only supported body style.
    size = match.group("size")
    body = SIZE_WORD_TO_BODY.get(size.lower(), "dgl") if size else "dgl"
    part = match.group("part").lower()
    if part == "leg":
        part = "legs"
    elif part == "body":
        part = "torso"
    bottom = match.group("bottom")
    bottom = bottom.lower() if bottom else "shorts"
    return {
        "body": body,
        "bottom": bottom,
        "part": part,
        "name": match.group("name"),
    }


def _species_from_head_style(head_style):
    head_style = head_style or "dls"
    return head_style[0] if head_style else "d"


def _torso_size(torso_style):
    torso_style = torso_style or "ms"
    if torso_style[0] in SIZE_TO_BODY:
        return torso_style[0]
    return "m"


def _torso_body_bottom(torso_style):
    size = _torso_size(torso_style)
    bottom = "skirt" if (torso_style or "").endswith("d") else "shorts"
    return SIZE_TO_BODY.get(size, "dgm"), bottom


def _dog_head_style_for_body_bottom(body, bottom):
    size = BODY_TO_SIZE.get(body, "m")
    if bottom == "skirt" and body == "dgm":
        return "dss"
    return {"s": "dsl", "m": "dls", "l": "dll"}.get(size, "dls")


def _default_head_style_for_species(species, torso_style):
    if species == "d":
        body, bottom = _torso_body_bottom(torso_style)
        return _dog_head_style_for_body_bottom(body, bottom)
    return DEFAULT_HEAD_BY_SPECIES.get(species, "dls")


def _sync_legacy_body_bottom(settings):
    body, bottom = _torso_body_bottom(settings.torso_style)
    settings.body = body
    settings.bottom = bottom


def _unique_candidates(candidates):
    seen = set()
    result = []
    for body, bottom in candidates:
        if not body or not bottom:
            continue
        key = (body, bottom)
        if key in seen:
            continue
        seen.add(key)
        result.append(key)
    return result


def _part_asset_candidates(settings, part):
    torso_body, torso_bottom = _torso_body_bottom(getattr(settings, "torso_style", "ms"))
    legacy_body = getattr(settings, "body", torso_body)
    legacy_bottom = getattr(settings, "bottom", torso_bottom)

    if part == "legs":
        leg_body = SIZE_TO_BODY.get(getattr(settings, "leg_style", "m"), "dgm")
        return _unique_candidates([
            (leg_body, "shorts"),
            (torso_body, "shorts"),
            (legacy_body, "shorts"),
        ])

    if part == "torso":
        return _unique_candidates([
            (torso_body, torso_bottom),
            (legacy_body, legacy_bottom),
        ])

    if part == "head":
        species = getattr(settings, "species", "d")
        head_style = getattr(settings, "head_style", _default_head_style_for_species(species, getattr(settings, "torso_style", "ms")))
        if species != "d":
            return _unique_candidates([(species, "heads")])

        candidates = []
        head_body_bottom = DOG_HEAD_STYLE_TO_ASSET.get(head_style)
        if head_body_bottom:
            candidates.append(head_body_bottom)
            if head_body_bottom[1] == "skirt":
                candidates.append((head_body_bottom[0], "shorts"))
        candidates.extend([
            (_dog_head_style_for_body_bottom(torso_body, torso_bottom) and DOG_HEAD_STYLE_TO_ASSET.get(_dog_head_style_for_body_bottom(torso_body, torso_bottom), ("dgm", "shorts"))),
            (legacy_body, legacy_bottom),
            (legacy_body, "shorts"),
            ("dgm", "shorts"),
        ])
        return _unique_candidates(candidates)

    return _unique_candidates([(legacy_body, legacy_bottom)])


def _primary_body_bottom_for_part(settings, part):
    candidates = _part_asset_candidates(settings, part)
    if candidates:
        return candidates[0]
    return getattr(settings, "body", "dgm"), getattr(settings, "bottom", "shorts")


def _style_for_part(settings, part):
    if part == "legs":
        return getattr(settings, "leg_style", "m")
    if part == "torso":
        return getattr(settings, "torso_style", "ms")
    if part == "head":
        return getattr(settings, "head_style", "dls")
    return ""


def _validate_export_part_metadata(settings, part, export_obj, export_body, export_bottom):
    """Reject exporting one imported Toon body as another body style."""
    if not export_obj:
        return
    actual_part = export_obj.get("toon_part", "")
    actual_body = export_obj.get("toon_body", "")
    actual_bottom = export_obj.get("toon_bottom", "")
    if actual_part and actual_part != part:
        raise RuntimeError(
            "Selected %s object %s is tagged as %s. Select the %s armature for this export."
            % (part, export_obj.name, actual_part, part)
        )
    if actual_body and actual_bottom and (actual_body != export_body or actual_bottom != export_bottom):
        expected_style = _style_for_part(settings, part)
        raise RuntimeError(
            "Selected %s armature %s is %s/%s, but the export settings would write it as %s/%s (%s). "
            "Import the matching Toon body first, or change the export settings before exporting."
            % (
                part,
                export_obj.name,
                actual_body,
                actual_bottom,
                export_body,
                export_bottom,
                expected_style,
            )
        )


def _find_asset_for_part(scene, kind, part, name, candidates, phase=None):
    for index, (body, bottom) in enumerate(candidates):
        matches = [
            asset
            for asset in scene.toon_anim_assets
            if asset.kind == kind
            and asset.part == part
            and asset.name == name
            and asset.body == body
            and asset.bottom == bottom
            and (phase is None or asset.phase == phase)
        ]
        if matches:
            return sorted(matches, key=lambda a: _asset_path_rank(a.abs_path))[0], index
    return None, None


def _latest_part_armature_for_settings(context, part):
    settings = context.scene.toon_anim_settings
    for body, bottom in _part_asset_candidates(settings, part):
        armature = _latest_part_armature(context, body, bottom, part)
        if armature:
            return armature
    return None


def _clean_object_name(name):
    return _strip_blender_suffix(name or "").lower()


def _object_search_names(obj):
    names = [_clean_object_name(getattr(obj, "name", ""))]
    data = getattr(obj, "data", None)
    if data:
        names.append(_clean_object_name(getattr(data, "name", "")))
    expanded = []
    for name in names:
        expanded.append(name)
        expanded.append(name.replace("_", "-"))
        expanded.append(name.replace("-", "_"))
    return expanded


def _object_name_matches_any(obj, tokens):
    names = _object_search_names(obj)
    for token in tokens:
        token = token.lower()
        token_forms = (token, token.replace("_", "-"), token.replace("-", "_"))
        if any(form in name for form in token_forms for name in names):
            return True
    return False


def _tokens_for_inactive_head_variants(head_style):
    animal = _species_from_head_style(head_style)
    shape = (head_style or "dls")[1:3]
    if shape == "ll":
        return ("short",)
    if shape == "ss":
        return ("long",)

    tokens = []
    if shape == "ls":
        if animal != "r":
            tokens.extend(("ears-short",))
        else:
            tokens.extend(("ears-long",))
        if animal != "r":
            tokens.extend(("eyes-short", "muzzle-long"))
        else:
            tokens.extend(("muzzle-short",))
        tokens.extend(("joint_pupill_short", "joint_pupilr_short", "head-short", "head-front-short"))
    elif shape == "sl":
        if animal != "r":
            tokens.extend(("ears-long",))
        else:
            tokens.extend(("ears-short",))
        if animal != "r":
            tokens.extend(("eyes-long", "muzzle-short"))
        else:
            tokens.extend(("muzzle-long",))
        tokens.extend(("joint_pupill_long", "joint_pupilr_long", "head-long", "head-front-long"))
    return tuple(tokens)


def _prune_inactive_species_head_objects(objects, head_style):
    if _species_from_head_style(head_style) == "d":
        return objects, 0

    tokens = _tokens_for_inactive_head_variants(head_style)
    if not tokens:
        return objects, 0

    removed_names = set()
    for obj in list(objects):
        if getattr(obj, "type", "") == "ARMATURE":
            continue
        if not _object_name_matches_any(obj, tokens):
            continue
        removed_names.add(getattr(obj, "name", ""))
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except TypeError:
            bpy.data.objects.remove(obj)
        except Exception:
            pass

    if not removed_names:
        return objects, 0

    remaining = []
    for obj in objects:
        try:
            if obj.name not in removed_names and obj.name in bpy.data.objects:
                remaining.append(obj)
        except Exception:
            pass
    return remaining, len(removed_names)


class _ExistingJoint:
    def __init__(self, matrix):
        self.matrix = matrix


def _bone_local_matrix(bone):
    if bone.parent:
        return bone.parent.matrix_local.inverted() @ bone.matrix_local
    return bone.matrix_local.copy()


def _part_armatures(context, body, bottom, part):
    armatures = []
    for obj in context.scene.objects:
        if obj.type != "ARMATURE":
            continue
        if obj.get("toon_part") != part:
            continue
        if body and obj.get("toon_body") != body:
            continue
        if bottom and obj.get("toon_bottom") != bottom:
            continue
        armatures.append(obj)
    return armatures


def _latest_part_armature(context, body, bottom, part):
    armatures = _part_armatures(context, body, bottom, part)
    if not armatures and bottom == "skirt":
        armatures = _part_armatures(context, body, "shorts", part)
    if not armatures:
        return None
    return sorted(armatures, key=lambda obj: obj.name)[-1]


def _build_animation_actions_for_armature(egg_path, armature_obj):
    _importer, context, messages = _new_import_context()
    if not context:
        raise RuntimeError(
            "Animation binding needs blender-egg-importer-master enabled. "
            "The normal Blender import operator cannot bind animation-only EGG tables to an existing armature."
        )

    egg_path = _clean_dir(egg_path)
    before_actions = set(bpy.data.actions)
    context.search_dir = os.path.dirname(egg_path)
    root = context.read_file(egg_path)
    for bone in armature_obj.data.bones:
        context.joints[bone.name] = _ExistingJoint(_bone_local_matrix(bone))
    root.build_tree(context)
    context.final_report()
    actions = [action for action in bpy.data.actions if action not in before_actions]
    return actions, context.bundle_actions, messages


def _action_frame_end(action):
    if not action or not action.fcurves:
        return 0
    return int(max(curve.range()[1] for curve in action.fcurves))


def _reset_armature_pose(armature_obj):
    if not armature_obj or armature_obj.type != "ARMATURE" or not getattr(armature_obj, "pose", None):
        return 0

    reset = 0
    for pose_bone in armature_obj.pose.bones:
        try:
            pose_bone.matrix_basis = Matrix.Identity(4)
        except Exception:
            pass
        try:
            pose_bone.location = (0, 0, 0)
            pose_bone.scale = (1, 1, 1)
            pose_bone.rotation_quaternion = (1, 0, 0, 0)
            pose_bone.rotation_axis_angle = (0, 0, 1, 0)
            pose_bone.rotation_euler = (0, 0, 0)
            reset += 1
        except Exception:
            pass
    return reset


def _reset_toon_armature_poses(context, armatures=None):
    if armatures is None:
        armatures = [obj for obj in _managed_body_objects(context) if obj.type == "ARMATURE"]
        if not armatures:
            armatures = _selectable_toon_armatures(context)

    reset = 0
    for armature in armatures:
        reset += _reset_armature_pose(armature)
    bpy.context.view_layer.update()
    return reset


def _bind_action(armature_obj, action):
    if not armature_obj.animation_data:
        armature_obj.animation_data_create()
    _reset_armature_pose(armature_obj)
    armature_obj.animation_data.action = action
    for pose_bone in armature_obj.pose.bones:
        pose_bone.rotation_mode = "QUATERNION"


def _armature_from_objects(objects, part):
    armatures = [obj for obj in objects if obj.type == "ARMATURE" and obj.get("toon_part") == part]
    if not armatures:
        return None
    return sorted(armatures, key=lambda obj: obj.name)[-1]


def _parent_to_bone(child, parent_armature, bone_name):
    if not child or not parent_armature or bone_name not in parent_armature.data.bones:
        return False
    bone = parent_armature.data.bones[bone_name]
    child.parent = parent_armature
    child.parent_type = "BONE"
    child.parent_bone = bone_name
    child.matrix_parent_inverse = Matrix.Identity(4)
    # Blender's object-to-bone parenting places the child at the bone tail.
    # Panda Actor.attach() uses the joint origin, which maps to the bone head.
    child.location = (0, -bone.length, 0)
    child.rotation_euler = (0, 0, 0)
    child.scale = (1, 1, 1)
    child["toon_attached_to"] = "%s:%s" % (parent_armature.name, bone_name)
    child["toon_attach_offset"] = "joint-origin"
    return True


def _assemble_toon_parts(legs, torso, head):
    attached = []
    if _parent_to_bone(torso, legs, "joint_hips"):
        attached.append("torso->joint_hips")
    head_bone = None
    if torso:
        if "def_head" in torso.data.bones:
            head_bone = "def_head"
        elif "joint_head" in torso.data.bones:
            head_bone = "joint_head"
    if head_bone and _parent_to_bone(head, torso, head_bone):
        attached.append("head->%s" % head_bone)
    bpy.context.view_layer.update()
    return attached


def _latest_torso_armature(context):
    torso = _latest_part_armature_for_settings(context, "torso")
    if torso:
        return torso
    torso_armatures = [
        obj
        for obj in context.scene.objects
        if obj.type == "ARMATURE" and obj.get("toon_part") == "torso"
    ]
    if torso_armatures:
        return sorted(torso_armatures, key=lambda obj: obj.name)[-1]
    return None


def _toon_hand_bone_name(torso, hand):
    if not torso or torso.type != "ARMATURE":
        return None
    if hand == "LEFT":
        candidates = ("def_joint_left_hold", "joint_Lhold", "joint_left_hold")
        contains = ("left", "hold")
    else:
        candidates = ("def_joint_right_hold", "joint_Rhold", "joint_right_hold")
        contains = ("right", "hold")
    for bone_name in candidates:
        if bone_name in torso.data.bones:
            return bone_name
    for bone in torso.data.bones:
        name = bone.name.lower()
        if all(bit in name for bit in contains):
            return bone.name
    return None


def _resolve_prop_preview_path(settings, filepath):
    raw_path = (filepath or "").strip().strip('"')
    if not raw_path:
        return ""
    candidates = [raw_path, bpy.path.abspath(raw_path)]
    resource_root = _clean_dir(getattr(settings, "resource_root", ""))
    if resource_root:
        normalized = raw_path.replace("\\", "/")
        if normalized.startswith("resources/"):
            candidates.append(os.path.join(os.path.dirname(resource_root), raw_path))
            candidates.append(os.path.join(resource_root, normalized[len("resources/"):]))
        if not os.path.isabs(raw_path):
            candidates.append(os.path.join(resource_root, raw_path))
    for candidate in candidates:
        candidate = _clean_dir(candidate)
        if candidate and os.path.isfile(candidate):
            return candidate
    return _clean_dir(raw_path)


def _prop_preview_roots(objects):
    object_set = set(objects)
    roots = [obj for obj in objects if obj.parent not in object_set]
    return roots or list(objects)


def _set_prop_preview_collection(context, objects, name, imported):
    collection = bpy.data.collections.new(name)
    collection["toon_prop_preview_collection"] = True
    collection["toon_prop_preview_imported"] = bool(imported)
    context.scene.collection.children.link(collection)
    for obj in objects:
        for old_collection in list(obj.users_collection):
            old_collection.objects.unlink(obj)
        collection.objects.link(obj)
        obj["toon_prop_preview"] = True
        obj["toon_prop_preview_imported"] = bool(imported)
    return collection


def _apply_texture_to_mesh_objects(objects, texture_path, material_prefix):
    texture_path = _clean_dir(texture_path)
    if not texture_path or not os.path.isfile(texture_path):
        return 0
    image = bpy.data.images.load(texture_path, check_existing=True)
    material = bpy.data.materials.new("%s_%s" % (material_prefix, Path(texture_path).stem))
    material.use_nodes = True
    nodes = material.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    tex_node = nodes.new(type="ShaderNodeTexImage")
    tex_node.image = image
    if bsdf:
        material.node_tree.links.new(tex_node.outputs.get("Color"), bsdf.inputs.get("Base Color"))

    assigned = 0
    for obj in objects:
        if obj.type != "MESH":
            continue
        obj.data.materials.clear()
        obj.data.materials.append(material)
        assigned += 1
    return assigned


def _apply_prop_preview_texture(objects, texture_path):
    return _apply_texture_to_mesh_objects(objects, texture_path, "ToonPropPreview")


def _prop_preview_joint_origin_location(obj):
    stored = obj.get("toon_prop_joint_origin_location")
    if stored and len(stored) == 3:
        return Vector(stored)
    return Vector(obj.location)


def _apply_prop_preview_offset(obj, settings):
    origin = _prop_preview_joint_origin_location(obj)
    obj.location = origin + Vector((
        settings.prop_preview_offset_x,
        settings.prop_preview_offset_y,
        settings.prop_preview_offset_z,
    ))
    obj.rotation_euler = (
        math.radians(settings.prop_preview_rot_x),
        math.radians(settings.prop_preview_rot_y),
        math.radians(settings.prop_preview_rot_z),
    )
    obj.scale = (
        settings.prop_preview_scale,
        settings.prop_preview_scale,
        settings.prop_preview_scale,
    )


def _link_object_to_collection(obj, collection):
    if collection and obj.name not in collection.objects:
        try:
            collection.objects.link(obj)
            return
        except Exception:
            pass
    if obj.name not in bpy.context.scene.collection.objects:
        try:
            bpy.context.scene.collection.objects.link(obj)
        except Exception:
            pass


def _collection_for_objects(objects):
    for obj in objects:
        if getattr(obj, "users_collection", None):
            collections = list(obj.users_collection)
            if collections:
                return collections[0]
    return None


def _make_prop_preview_control(context, objects, bone_name):
    collection = _collection_for_objects(objects)
    base_name = "Toon_HandProp_Control_%s" % bone_name
    control = bpy.data.objects.new(base_name, None)
    control.empty_display_type = "ARROWS"
    control.empty_display_size = 0.45
    control["toon_prop_preview"] = True
    control["toon_prop_preview_imported"] = True
    control["toon_prop_preview_control"] = True
    control["toon_prop_source_path"] = objects[0].get("toon_prop_source_path", "") if objects else ""
    _link_object_to_collection(control, collection)
    return control


def _parent_prop_roots_to_control(roots, control):
    for root in roots:
        local_basis = root.matrix_basis.copy()
        root.parent = control
        root.parent_type = "OBJECT"
        root.parent_bone = ""
        root.matrix_parent_inverse = Matrix.Identity(4)
        root.matrix_basis = local_basis
        root["toon_prop_preview_child_of_control"] = True
        root["toon_prop_preview_control_name"] = control.name
        _store_matrix_property(root, "toon_prop_preview_default_local_matrix", local_basis)


def _store_prop_preview_default_control_matrices(control):
    """Remember each imported object's clean matrix in hand-control space.

    Static props can be represented differently depending on how Blender 2.92
    imported them.  The fast mesh-only EGG importer normally creates an identity
    mesh root, while the external Panda EGG importer may preserve part of the
    Z-up/Panda orientation on an object or wrapper.  Copy/Bake must transfer the
    artist's adjustment, not replace the target file's own clean orientation.

    Store the untouched preview hierarchy before the authoring control receives
    any hand offset.  Later Copy can derive a clean-relative fit matrix even for
    nested mesh roots below importer-created wrappers.
    """
    if not control:
        return 0
    bpy.context.view_layer.update()
    try:
        control_inverse = control.matrix_world.inverted_safe()
    except Exception:
        control_inverse = Matrix.Identity(4)

    stored = 0
    for obj in _object_descendants(control):
        if not obj or not obj.get("toon_prop_preview_imported"):
            continue
        if _matrix_property(obj, PROP_PREVIEW_DEFAULT_CONTROL_MATRIX_PROP) is not None:
            continue
        try:
            clean_control_matrix = control_inverse @ obj.matrix_world.copy()
            _store_matrix_property(
                obj,
                PROP_PREVIEW_DEFAULT_CONTROL_MATRIX_PROP,
                clean_control_matrix,
            )
            stored += 1
        except Exception:
            pass
    return stored


def _attach_objects_to_toon_hand(context, objects, hand, apply_offset=True):
    settings = context.scene.toon_anim_settings
    torso = _latest_torso_armature(context)
    if not torso:
        raise RuntimeError("Import a full Toon model first so the torso hand joint exists.")
    bone_name = _toon_hand_bone_name(torso, hand)
    if not bone_name:
        raise RuntimeError("Could not find a %s-hand hold bone on %s." % (hand.lower(), torso.name))

    roots = _prop_preview_roots(objects)
    if not roots:
        raise RuntimeError("Imported prop did not contain any root objects to attach.")

    # Use one obvious control object for authoring.  The old workflow parented
    # every imported mesh/root directly to the hand.  That made it very easy to
    # accidentally move a hammer head mesh instead of the actual prop root, then
    # copy values from a different object.  The control is the only object that
    # stores the clean hand baseline, so copy/paste always uses the same space
    # that Panda3D will use when the prop is attached in-game.
    control = _make_prop_preview_control(context, objects, bone_name)
    if not _parent_to_bone(control, torso, bone_name):
        bpy.data.objects.remove(control, do_unlink=True)
        raise RuntimeError("Could not attach the prop control to %s." % bone_name)

    control["toon_prop_joint_origin_location"] = tuple(control.location)
    _store_matrix_property(control, "toon_prop_joint_origin_matrix", control.matrix_basis.copy())
    control["toon_prop_attached_to"] = "%s:%s" % (torso.name, bone_name)
    _parent_prop_roots_to_control(roots, control)
    bpy.context.view_layer.update()
    _store_prop_preview_default_control_matrices(control)

    if apply_offset:
        _apply_prop_preview_offset(control, settings)

    bpy.context.view_layer.update()
    return torso, bone_name, [control]


def _import_prop_preview_file(context):
    settings = context.scene.toon_anim_settings
    selected = _active_or_first_visible_prop_asset(context.scene, settings)
    filepath = selected.abs_path if selected else _resolve_prop_preview_path(settings, settings.prop_preview_file)
    if not filepath or not os.path.isfile(filepath):
        raise RuntimeError("Select a scanned prop first. Use Scan Assets if the prop list is empty.")
    egg = _ensure_egg(settings, filepath)
    objects, _actions, _messages = _import_static_prop_egg_with_fallback(egg, search_dir=settings.resource_root)
    if not objects:
        raise RuntimeError("Imported zero objects from %s." % egg)
    name = "Toon_PropPreview_%s" % Path(filepath).stem
    _set_prop_preview_collection(context, objects, name, imported=True)
    texture_path = _resolve_prop_preview_path(settings, settings.prop_preview_texture)
    if texture_path:
        _apply_prop_preview_texture(objects, texture_path)
    for obj in objects:
        obj["toon_prop_source_path"] = filepath
    return objects


def _set_cog_asset_collection(context, objects, name, cog_code="", variant="normal"):
    collection = bpy.data.collections.new(name)
    collection["toon_cog_asset_collection"] = True
    collection["toon_cog_code"] = cog_code
    collection["toon_cog_variant"] = variant
    context.scene.collection.children.link(collection)
    for obj in objects:
        for old_collection in list(obj.users_collection):
            old_collection.objects.unlink(obj)
        collection.objects.link(obj)
        obj["toon_cog_asset"] = True
        obj["toon_cog_code"] = cog_code
        obj["toon_cog_variant"] = variant
    return collection


def _cog_definition(code):
    return COG_DEFINITIONS.get(code or "", COG_DEFINITIONS["f"])


def _cog_body_prefix(body):
    return "suit%s" % (body or "c").upper()


def _cog_resource_path(settings, panda_path):
    root = _clean_dir(getattr(settings, "resource_root", ""))
    if not root:
        return ""
    return _clean_dir(os.path.join(root, panda_path.replace("/", os.sep)))


def _cog_body_model_path(settings, body, variant):
    if variant == "skeleton":
        return _cog_resource_path(settings, "phase_5/models/char/cog%s_robot-zero.bam" % body.upper())
    return _cog_resource_path(settings, "phase_3.5/models/char/%s-mod.bam" % _cog_body_prefix(body))


def _cog_head_model_path(settings, body):
    phase = "phase_3.5" if body == "c" else "phase_4"
    return _cog_resource_path(settings, "%s/models/char/%s-heads.bam" % (phase, _cog_body_prefix(body)))


def _cog_texture_path(settings, phase, filename):
    return _cog_resource_path(settings, "%s/maps/%s" % (phase, filename))


def _mesh_base_name(obj):
    return _strip_blender_suffix(getattr(obj, "name", "")).lower()


def _find_objects_by_base_name(objects, names, obj_type=None):
    wanted = {name.lower() for name in names}
    found = []
    for obj in objects:
        if obj_type and obj.type != obj_type:
            continue
        if _mesh_base_name(obj) in wanted:
            found.append(obj)
    return found


def _set_mesh_color_material(objects, color, material_name):
    material = bpy.data.materials.new(material_name)
    material.diffuse_color = color
    assigned = 0
    for obj in objects:
        if obj.type != "MESH":
            continue
        obj.data.materials.clear()
        obj.data.materials.append(material)
        assigned += 1
    return assigned


def _apply_regular_cog_body_textures(settings, objects, dept):
    prefix = COG_DEPT_TEXTURES.get(dept, "c")
    assignments = (
        (("torso",), "%s_blazer.png" % prefix),
        (("arms",), "%s_sleeve.png" % prefix),
        (("legs",), "%s_leg.png" % prefix),
    )
    assigned = 0
    for names, filename in assignments:
        texture_path = _cog_texture_path(settings, "phase_3.5", filename)
        targets = _find_objects_by_base_name(objects, names, obj_type="MESH")
        if targets and os.path.isfile(texture_path):
            assigned += _apply_texture_to_mesh_objects(targets, texture_path, "ToonCog")
    return assigned


def _apply_skelecog_tie_texture(settings, objects, dept):
    texture_name = COG_SKELE_TIE_TEXTURES.get(dept)
    if not texture_name:
        return 0
    texture_path = _cog_texture_path(settings, "phase_5", texture_name)
    if not os.path.isfile(texture_path):
        return 0
    targets = [obj for obj in objects if obj.type == "MESH" and "tie" in _mesh_base_name(obj)]
    return _apply_texture_to_mesh_objects(targets, texture_path, "ToonCogTie") if targets else 0


def _find_cog_body_armature(objects, body, variant):
    if variant == "skeleton":
        expected = "cog%s_robot" % body.upper()
    else:
        expected = _cog_body_prefix(body)
    armatures = [obj for obj in objects if obj.type == "ARMATURE" and _mesh_base_name(obj) == expected.lower()]
    if not armatures:
        armatures = [obj for obj in objects if obj.type == "ARMATURE"]
    return sorted(armatures, key=lambda obj: obj.name)[0] if armatures else None


def _find_cog_head_joint(body_armature):
    if not body_armature:
        return None
    candidates = ("to_head", "joint_head", "def_head")
    children = list(getattr(body_armature, "children", []) or [])
    for candidate in candidates:
        for child in children:
            if _mesh_base_name(child) == candidate.lower():
                return child
    for child in children:
        name = _mesh_base_name(child)
        if "head" in name:
            return child
    return None


def _find_cog_head_bone_name(body_armature):
    if not body_armature or body_armature.type != "ARMATURE":
        return None
    for bone_name in ("joint_head", "to_head", "def_head"):
        if bone_name in body_armature.data.bones:
            return bone_name
    for bone in body_armature.data.bones:
        name = bone.name.lower()
        if "head" in name:
            return bone.name
    return None


def _parent_at_joint_origin(child, parent):
    child.parent = parent
    child.matrix_parent_inverse = Matrix.Identity(4)
    child.location = (0, 0, 0)
    child.rotation_euler = (0, 0, 0)
    child.scale = (1, 1, 1)


def _prepare_cog_head(settings, definition, body_objects, head_objects):
    selected_head_names = tuple(definition.get("heads", ()))
    selected_head_meshes = _find_objects_by_base_name(head_objects, selected_head_names, obj_type="MESH")
    if not selected_head_meshes:
        raise RuntimeError("Could not find Cog head mesh(es): %s." % ", ".join(selected_head_names))

    keep = set(selected_head_meshes)
    head_armatures = [obj for obj in head_objects if obj.type == "ARMATURE"]
    keep.update(head_armatures)
    _remove_objects_and_empty_collections([obj for obj in head_objects if obj not in keep])

    body_armature = _find_cog_body_armature(body_objects, definition["body"], "normal")
    head_joint = _find_cog_head_joint(body_armature)
    if head_armatures:
        head_armature = head_armatures[0]
        head_bone_name = _find_cog_head_bone_name(body_armature)
        if head_bone_name and _parent_to_bone(head_armature, body_armature, head_bone_name):
            head_armature["toon_cog_head_attached_to"] = "%s:%s" % (body_armature.name, head_bone_name)
        elif head_joint:
            _parent_at_joint_origin(head_armature, head_joint)
            head_armature["toon_cog_head_attached_to"] = "%s:%s" % (head_joint.name, "object")
        head_armature["toon_cog_head_armature"] = True

    texture_name = definition.get("head_texture")
    if texture_name:
        texture_path = _cog_texture_path(settings, "phase_4", texture_name)
        if not os.path.isfile(texture_path):
            texture_path = _cog_texture_path(settings, "phase_3.5", texture_name)
        if os.path.isfile(texture_path):
            _apply_texture_to_mesh_objects(selected_head_meshes, texture_path, "ToonCogHead")
    if definition.get("head_color"):
        _set_mesh_color_material(selected_head_meshes, definition["head_color"], "ToonCogHeadColor_%s" % definition["label"].replace(" ", "_"))
    return selected_head_meshes + head_armatures


def _cog_asset_objects(context):
    return [obj for obj in context.scene.objects if obj.get("toon_cog_asset")]


def _latest_cog_body_armature(context):
    armatures = [
        obj for obj in context.scene.objects
        if obj.type == "ARMATURE" and obj.get("toon_cog_body_armature")
    ]
    if not armatures:
        armatures = [
            obj for obj in context.scene.objects
            if obj.type == "ARMATURE" and obj.get("toon_cog_asset")
        ]
    return sorted(armatures, key=lambda obj: obj.name)[-1] if armatures else None


def _import_cog_for_settings(context):
    settings = context.scene.toon_anim_settings
    cog_code = getattr(settings, "cog_type", "f")
    variant = getattr(settings, "cog_variant", "normal")
    definition = _cog_definition(cog_code)
    body = definition["body"]

    body_path = _cog_body_model_path(settings, body, variant)
    if not body_path or not os.path.isfile(body_path):
        raise RuntimeError("Could not find Cog body model: %s" % body_path)

    old_objects = _cog_asset_objects(context)
    body_egg = _ensure_egg(settings, body_path)
    body_objects, _actions, _messages = _import_egg_files([body_egg], search_dir=settings.resource_root)
    if not body_objects:
        raise RuntimeError("Imported zero objects from %s." % body_egg)

    all_objects = list(body_objects)
    body_armature = _find_cog_body_armature(body_objects, body, variant)
    if not body_armature:
        raise RuntimeError("Imported Cog body did not contain an armature.")

    if variant == "normal":
        _apply_regular_cog_body_textures(settings, body_objects, definition["dept"])
        head_path = _cog_head_model_path(settings, body)
        if not os.path.isfile(head_path):
            raise RuntimeError("Could not find Cog head model: %s" % head_path)
        head_egg = _ensure_egg(settings, head_path)
        head_objects, _head_actions, _head_messages = _import_egg_files([head_egg], search_dir=settings.resource_root)
        if not head_objects:
            raise RuntimeError("Imported zero objects from %s." % head_egg)
        kept_head_objects = _prepare_cog_head(settings, definition, body_objects, head_objects)
        all_objects.extend(kept_head_objects)
    else:
        _apply_skelecog_tie_texture(settings, body_objects, definition["dept"])
        body_armature.scale = (
            definition["scale"] * 1.0173,
            definition["scale"] * 1.0173,
            definition["scale"] * 1.0173,
        )

    if variant == "normal":
        body_armature.scale = (definition["scale"], definition["scale"], definition["scale"])
    body_armature["toon_cog_body_armature"] = True
    body_armature["toon_cog_body"] = body
    body_armature["toon_cog_dept"] = definition["dept"]
    body_armature["toon_cog_height"] = definition["height"]
    body_armature["toon_bundle"] = _strip_blender_suffix(body_armature.name)
    for obj in all_objects:
        obj["toon_cog_source_path"] = body_path

    collection_name = "Toon_Cog_%s_%s" % (definition["label"].replace(" ", "_").replace("&", "and"), variant)
    _set_cog_asset_collection(context, all_objects, collection_name, cog_code=cog_code, variant=variant)
    if old_objects:
        _remove_objects_and_empty_collections(old_objects)
    bpy.context.view_layer.update()
    return all_objects, body_armature, definition


def _prop_preview_objects(context, imported_only=False):
    objects = []
    for obj in context.scene.objects:
        if not obj.get("toon_prop_preview"):
            continue
        if imported_only and not obj.get("toon_prop_preview_imported"):
            continue
        objects.append(obj)
    return objects


def _prop_preview_root_for_object(obj):
    if not obj or not obj.get("toon_prop_preview"):
        return None
    root = obj
    while root.parent and root.parent.get("toon_prop_preview"):
        root = root.parent
    return root


def _selected_or_latest_prop_preview_root(context):
    candidates = []
    active = context.view_layer.objects.active
    if active:
        root = _prop_preview_root_for_object(active)
        if root:
            candidates.append(root)
    for obj in context.selected_objects:
        root = _prop_preview_root_for_object(obj)
        if root and root not in candidates:
            candidates.append(root)

    preview_objects = _prop_preview_objects(context, imported_only=True)
    controls = [obj for obj in preview_objects if obj.get("toon_prop_preview_control")]
    for control in controls:
        if control not in candidates:
            candidates.append(control)

    roots = _prop_preview_roots(preview_objects)
    for root in roots:
        if root not in candidates:
            candidates.append(root)

    # New imports create a Toon_HandProp_Control empty.  Prefer it because it is
    # the true authoring root and stores the clean hand-joint baseline.
    for root in candidates:
        if root.get("toon_prop_preview_control") and root.parent_type == "BONE" and root.get("toon_prop_joint_origin_location"):
            return root
    for root in candidates:
        if root.parent_type == "BONE" and root.get("toon_prop_joint_origin_location"):
            return root
    return candidates[0] if candidates else None


def _float_list(values):
    return [float(value) for value in values]


def _matrix_to_flat_list(matrix):
    return [float(matrix[row][col]) for row in range(4) for col in range(4)]


def _matrix_from_flat_list(values):
    if not values or len(values) != 16:
        raise RuntimeError("Clipboard prop bake matrix is malformed.")
    return Matrix((
        tuple(float(values[index]) for index in range(0, 4)),
        tuple(float(values[index]) for index in range(4, 8)),
        tuple(float(values[index]) for index in range(8, 12)),
        tuple(float(values[index]) for index in range(12, 16)),
    ))


def _store_matrix_property(obj, key, matrix):
    obj[key] = _matrix_to_flat_list(matrix)


def _matrix_property(obj, key):
    values = obj.get(key)
    if values and len(values) == 16:
        try:
            return _matrix_from_flat_list(values)
        except Exception:
            pass
    return None


def _prop_preview_joint_origin_matrix(obj):
    stored_matrix = _matrix_property(obj, "toon_prop_joint_origin_matrix")
    if stored_matrix is not None:
        return stored_matrix
    return Matrix.Translation(_prop_preview_joint_origin_location(obj))


def _prop_bake_payload_for_object(obj):
    if not obj:
        raise RuntimeError("Select or import a held prop first.")
    if not obj.get("toon_prop_joint_origin_location") and not obj.get("toon_prop_joint_origin_matrix"):
        raise RuntimeError("The selected prop was not attached by this addon, so no clean hand baseline was stored.")

    baseline_matrix = _prop_preview_joint_origin_matrix(obj)
    current_matrix = obj.matrix_basis.copy()
    try:
        delta_matrix = baseline_matrix.inverted() @ current_matrix
    except Exception:
        clean_location = _prop_preview_joint_origin_location(obj)
        delta_matrix = Matrix.Translation(Vector(obj.location) - clean_location)
        delta_matrix @= obj.rotation_euler.to_matrix().to_4x4()
        delta_matrix @= Matrix.Diagonal((obj.scale.x, obj.scale.y, obj.scale.z, 1.0))

    delta_location, delta_rotation, delta_scale = delta_matrix.decompose()
    rotation_degrees = tuple(math.degrees(value) for value in delta_rotation.to_euler("XYZ"))
    locator_scope = _prop_preview_control_root(obj) or obj
    return {
        "kind": PROP_BAKE_CLIPBOARD_KIND,
        "version": 8,
        "source_object": obj.name,
        "source_path": obj.get("toon_prop_source_path", ""),
        "hand_bone": obj.get("toon_prop_attached_to", ""),
        "location": _float_list(delta_location),
        "rotation_degrees": _float_list(rotation_degrees),
        "scale": _float_list(delta_scale),
        "matrix": _matrix_to_flat_list(delta_matrix),
        PROP_TARGET_RELATIVE_FIT_MATRIX_KEY: _matrix_to_flat_list(delta_matrix),
        "locator_names": _prop_locator_names_under(locator_scope),
        "debug_clean_hand_location": _float_list(_prop_preview_joint_origin_location(obj)),
        "debug_current_held_location": _float_list(obj.location),
    }


def _read_prop_bake_payload(text):
    try:
        payload = json.loads((text or "").strip())
    except Exception:
        raise RuntimeError("Clipboard does not contain prop bake values copied by this addon.")
    if not isinstance(payload, dict) or payload.get("kind") != PROP_BAKE_CLIPBOARD_KIND:
        raise RuntimeError("Clipboard does not contain prop bake values copied by this addon.")
    for key in ("location", "rotation_degrees", "scale"):
        values = payload.get(key)
        if not isinstance(values, list) or len(values) != 3:
            raise RuntimeError("Clipboard prop bake values are missing %s." % key)
    matrix_values = payload.get("matrix")
    if matrix_values is not None and (not isinstance(matrix_values, list) or len(matrix_values) != 16):
        raise RuntimeError("Clipboard prop bake matrix is malformed.")
    locator_names = payload.get("locator_names")
    if locator_names is not None and (
        not isinstance(locator_names, list)
        or any(not isinstance(name, str) for name in locator_names)
    ):
        raise RuntimeError("Clipboard prop locator names are malformed.")
    fit_matrix = payload.get("fit_matrix")
    if fit_matrix is not None and (not isinstance(fit_matrix, list) or len(fit_matrix) != 16):
        raise RuntimeError("Clipboard prop fit matrix is malformed.")
    target_relative_fit = payload.get(PROP_TARGET_RELATIVE_FIT_MATRIX_KEY)
    if target_relative_fit is not None and (
        not isinstance(target_relative_fit, list) or len(target_relative_fit) != 16
    ):
        raise RuntimeError("Clipboard target-relative prop fit matrix is malformed.")
    root_bakes = payload.get("root_bakes")
    if root_bakes is not None:
        if not isinstance(root_bakes, list) or not root_bakes:
            raise RuntimeError("Clipboard multi-root prop values are malformed.")
        for root_bake in root_bakes:
            if not isinstance(root_bake, dict) or not isinstance(root_bake.get("name"), str):
                raise RuntimeError("Clipboard multi-root prop values are malformed.")
            root_matrix = root_bake.get("matrix")
            if not isinstance(root_matrix, list) or len(root_matrix) != 16:
                raise RuntimeError("Clipboard multi-root prop matrix is malformed.")
            root_fit = root_bake.get(PROP_TARGET_RELATIVE_FIT_MATRIX_KEY)
            if root_fit is not None and (not isinstance(root_fit, list) or len(root_fit) != 16):
                raise RuntimeError("Clipboard multi-root target-relative fit matrix is malformed.")
            root_locators = root_bake.get("locator_names", [])
            if not isinstance(root_locators, list) or any(not isinstance(name, str) for name in root_locators):
                raise RuntimeError("Clipboard multi-root prop locator names are malformed.")
    shared_locator_names = payload.get("shared_locator_names")
    if shared_locator_names is not None and (
        not isinstance(shared_locator_names, list)
        or any(not isinstance(name, str) for name in shared_locator_names)
    ):
        raise RuntimeError("Clipboard shared prop locator names are malformed.")
    return payload


def _prop_bake_payload_from_context(context, settings):
    texts = []
    for text in (
        context.window_manager.clipboard,
        settings.prop_bake_clipboard,
    ):
        if text and text not in texts:
            texts.append(text)
    last_error = None
    for text in texts:
        try:
            return _read_prop_bake_payload(text)
        except Exception as error:
            last_error = error
    if last_error:
        raise last_error
    raise RuntimeError("Clipboard does not contain prop bake values copied by this addon.")


def _active_prop_bake_target(context):
    active = context.view_layer.objects.active
    if active and active.type != "ARMATURE" and not _is_prop_locator_object(active):
        target = _prop_clean_bake_root(active) or active
        if _prop_meshes_under(target):
            return target
    for obj in context.selected_objects:
        if obj.type == "ARMATURE" or _is_prop_locator_object(obj):
            continue
        target = _prop_clean_bake_root(obj) or obj
        if _prop_meshes_under(target):
            return target
    if active and active.type != "ARMATURE":
        target = _prop_clean_bake_root(active) or active
        if _prop_meshes_under(target):
            return target
    for obj in context.selected_objects:
        if obj.type == "ARMATURE":
            continue
        target = _prop_clean_bake_root(obj) or obj
        if _prop_meshes_under(target):
            return target
    return None


def _prop_clean_bake_root(obj):
    """Return the top clean prop root for a selected mesh/root.

    In the hammer workflow it is very common to click the visible
    Hammer_Head_Base mesh.  Pasting onto only that child bakes one piece of the
    model and leaves the rest in the old space.  Climb to the top non-armature
    prop object so Paste + Bake is applied once to the whole prop hierarchy.
    """
    if not obj:
        return None
    root = obj
    while root.parent and root.parent.type != "ARMATURE" and not root.parent.get("toon_prop_preview"):
        root = root.parent
    return root


def _prop_preview_control_root(obj):
    """Return the Toon_HandProp_Control owning a selected preview object."""
    root = obj
    while root:
        if root.get("toon_prop_preview_control"):
            return root
        root = root.parent
    return None


def _prop_preview_direct_roots_under_control(control):
    """Return the imported top-level prop objects parented to a hand control."""
    if not control or not control.get("toon_prop_preview_control"):
        return []
    return [
        child
        for child in control.children
        if child.get("toon_prop_preview_child_of_control")
        and child.get("toon_prop_preview_imported")
    ]


def _is_prop_locator_name(name):
    name = _strip_blender_suffix(name or "").lower()
    return name.startswith("joint_") or name.startswith("fx_")


def _is_prop_locator_object(obj):
    return bool(obj and obj.type == "EMPTY" and _is_prop_locator_name(obj.name))


def _prop_preview_bake_candidates_below(root):
    """Return clean-file bake roots represented by one imported preview root.

    Panda EGG imports can put an otherwise static prop mesh below an Armature
    wrapper.  Paste deliberately cannot target the Armature, so in that case
    the matching clean-file bake root is the first non-armature object below
    it.  Non-armature hierarchies remain grouped at their top root.
    """
    if not root:
        return []
    if root.type != "ARMATURE":
        # Static EGG/BAM files commonly import the visible mesh and pure
        # joint_attachEmitter/fx_* marker Empties as separate top-level roots.
        # Those markers belong to the prop; they are not independent bake
        # targets.  Only roots whose subtree actually contains geometry count.
        return [root] if _prop_meshes_under(root) else []

    candidates = []
    for child in root.children:
        if not child.get("toon_prop_preview_imported"):
            continue
        candidates.extend(_prop_preview_bake_candidates_below(child))
    return candidates


def _prop_preview_mesh_bake_roots(control):
    candidates = []
    for root in _prop_preview_direct_roots_under_control(control):
        candidates.extend(_prop_preview_bake_candidates_below(root))
    return sorted(
        _ordered_unique_objects(candidates),
        key=lambda obj: _strip_blender_suffix(obj.name).lower(),
    )


def _prop_preview_bake_source(obj):
    """Return the preview object equivalent to Paste/Bake's clean target."""
    control = _prop_preview_control_root(obj)
    if not control:
        return obj

    candidates = _prop_preview_mesh_bake_roots(control)
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        # All mesh roots came from one imported prop file and share this one
        # hand control.  Treat them as a logical unit; the clipboard stores an
        # absolute desired matrix for each root so cake/candle, bear-trap halves,
        # and similar multi-root props can be baked together.
        return control
    return obj


def _latest_prop_preview_control(context):
    controls = [
        obj
        for obj in _prop_preview_objects(context, imported_only=True)
        if obj.get("toon_prop_preview_control")
    ]
    if not controls:
        return None
    active = context.view_layer.objects.active
    if active in controls:
        return active
    return sorted(controls, key=lambda obj: obj.name)[-1]


def _selected_or_latest_prop_preview_source(context, allow_fallback=True):
    """Return the preview object whose authored placement should be copied.

    Prefer the active preview object and resolve it to the same non-armature root
    that Paste/Bake can target in the clean prop file.  If nothing useful is
    selected, fall back to the newest control.
    """
    active = context.view_layer.objects.active
    if active and active.get("toon_prop_preview") and active.get("toon_prop_preview_imported"):
        return _prop_preview_bake_source(active)

    for obj in context.selected_objects:
        if obj.get("toon_prop_preview") and obj.get("toon_prop_preview_imported"):
            return _prop_preview_bake_source(obj)

    if not allow_fallback:
        return None

    control = _latest_prop_preview_control(context)
    if control:
        return control

    return _selected_or_latest_prop_preview_root(context)


def _prop_preview_control_delta_matrix(control):
    baseline_matrix = _prop_preview_joint_origin_matrix(control)
    try:
        return baseline_matrix.inverted() @ control.matrix_basis.copy()
    except Exception:
        clean_location = _prop_preview_joint_origin_location(control)
        delta = Matrix.Translation(Vector(control.location) - clean_location)
        delta @= control.rotation_euler.to_matrix().to_4x4()
        delta @= Matrix.Diagonal((control.scale.x, control.scale.y, control.scale.z, 1.0))
        return delta


def _prop_preview_root_local_matrix(control, prop_root):
    bpy.context.view_layer.update()
    try:
        return control.matrix_world.inverted_safe() @ prop_root.matrix_world.copy()
    except Exception:
        return prop_root.matrix_local.copy()


def _prop_preview_clean_control_matrix(control, prop_root, current_control_matrix=None):
    """Return the imported prop root's untouched matrix in control space.

    New previews store this on every imported object before the control is
    moved.  The older direct-root property keeps already-open Blender files
    usable.  For legacy nested imports that have no saved clean matrix, using
    the current control-space matrix preserves the historical control-only
    workflow instead of inventing an unsafe rotation.
    """
    stored = _matrix_property(prop_root, PROP_PREVIEW_DEFAULT_CONTROL_MATRIX_PROP)
    if stored is not None:
        return stored

    stored = _matrix_property(prop_root, "toon_prop_preview_default_local_matrix")
    if stored is not None and prop_root.parent == control:
        return stored

    if current_control_matrix is not None:
        return current_control_matrix.copy()
    return _prop_preview_root_local_matrix(control, prop_root)


def _prop_target_relative_fit_matrix(desired_matrix, clean_source_matrix):
    """Return the authored hand adjustment independently of import baseline."""
    try:
        return desired_matrix @ clean_source_matrix.inverted_safe()
    except Exception:
        return desired_matrix.copy()


def _prop_bake_payload_for_preview_control_roots(control, prop_roots):
    """Build one clipboard payload for a logical prop with several mesh roots."""
    if not control.get("toon_prop_joint_origin_location") and not control.get("toon_prop_joint_origin_matrix"):
        raise RuntimeError("The selected prop was not attached by this addon, so no clean hand baseline was stored.")

    control_delta = _prop_preview_control_delta_matrix(control)
    all_locators = _prop_locator_objects_under(control)
    nested_locators = set()
    root_bakes = []
    for prop_root in prop_roots:
        root_locators = _prop_locator_objects_under(prop_root)
        nested_locators.update(root_locators)
        current_control_matrix = _prop_preview_root_local_matrix(control, prop_root)
        clean_control_matrix = _prop_preview_clean_control_matrix(
            control,
            prop_root,
            current_control_matrix=current_control_matrix,
        )
        desired_matrix = control_delta @ current_control_matrix
        target_relative_fit = _prop_target_relative_fit_matrix(
            desired_matrix,
            clean_control_matrix,
        )
        root_bakes.append({
            "name": _strip_blender_suffix(prop_root.name),
            "source_object": prop_root.name,
            "matrix": _matrix_to_flat_list(desired_matrix),
            PROP_TARGET_RELATIVE_FIT_MATRIX_KEY: _matrix_to_flat_list(target_relative_fit),
            "locator_names": sorted({
                _prop_locator_export_name(locator)
                for locator in root_locators
            }),
        })

    shared_locator_names = sorted({
        _prop_locator_export_name(locator)
        for locator in all_locators
        if locator not in nested_locators
    })
    primary_matrix = _matrix_from_flat_list(root_bakes[0]["matrix"])
    location, rotation, scale = primary_matrix.decompose()
    rotation_degrees = tuple(math.degrees(value) for value in rotation.to_euler("XYZ"))
    return {
        "kind": PROP_BAKE_CLIPBOARD_KIND,
        "version": 8,
        "source_object": control.name,
        "source_control": control.name,
        "source_path": control.get("toon_prop_source_path", ""),
        "hand_bone": control.get("toon_prop_attached_to", ""),
        "copied_from": "multi_root_hand_control",
        "location": _float_list(location),
        "rotation_degrees": _float_list(rotation_degrees),
        "scale": _float_list(scale),
        "matrix": _matrix_to_flat_list(primary_matrix),
        "fit_matrix": _matrix_to_flat_list(control_delta),
        PROP_TARGET_RELATIVE_FIT_MATRIX_KEY: _matrix_to_flat_list(control_delta),
        "root_bakes": root_bakes,
        "shared_locator_names": shared_locator_names,
        "locator_names": sorted({
            _prop_locator_export_name(locator)
            for locator in all_locators
        }),
        "debug_clean_hand_location": _float_list(_prop_preview_joint_origin_location(control)),
        "debug_control_location": _float_list(control.location),
    }


def _prop_bake_payload_for_preview_source(obj):
    """Build a hand-space bake payload from either the control or prop root.

    Copying must include both the control offset and the imported prop root's
    local matrix.  Many Panda props import with a non-identity root matrix (for
    example ``cane``).  Omitting that matrix when the control itself is selected
    makes Paste + Bake replace the prop's clean root transform with only the
    small hand adjustment, so the next import cannot reproduce the pose that
    was visible in the Toon scene.
    """
    if not obj:
        raise RuntimeError("Select or import a held prop first.")

    obj = _prop_preview_bake_source(obj)
    control = _prop_preview_control_root(obj)
    if control and obj == control:
        prop_roots = _prop_preview_mesh_bake_roots(control)
        if len(prop_roots) > 1:
            return _prop_bake_payload_for_preview_control_roots(control, prop_roots)
    if not control or obj == control:
        return _prop_bake_payload_for_object(obj)

    if not control.get("toon_prop_joint_origin_location") and not control.get("toon_prop_joint_origin_matrix"):
        raise RuntimeError("The selected prop was not attached by this addon, so no clean hand baseline was stored.")

    prop_root = obj
    control_delta = _prop_preview_control_delta_matrix(control)

    # Use the full transform chain from the hand control to the clean-file bake
    # target.  A static Panda prop such as cane can import as
    # control -> Armature -> Mesh, with the important clean transform on the
    # Mesh.  Looking only at the direct child (the identity Armature) loses it.
    prop_local = _prop_preview_root_local_matrix(control, prop_root)
    clean_prop_local = _prop_preview_clean_control_matrix(
        control,
        prop_root,
        current_control_matrix=prop_local,
    )

    delta_matrix = control_delta @ prop_local
    target_relative_fit = _prop_target_relative_fit_matrix(
        delta_matrix,
        clean_prop_local,
    )
    delta_location, delta_rotation, delta_scale = delta_matrix.decompose()
    rotation_degrees = tuple(math.degrees(value) for value in delta_rotation.to_euler("XYZ"))
    return {
        "kind": PROP_BAKE_CLIPBOARD_KIND,
        "version": 8,
        "source_object": prop_root.name,
        "source_control": control.name,
        "source_path": control.get("toon_prop_source_path", prop_root.get("toon_prop_source_path", "")),
        "hand_bone": control.get("toon_prop_attached_to", ""),
        "copied_from": "bake_target_under_hand_control",
        "location": _float_list(delta_location),
        "rotation_degrees": _float_list(rotation_degrees),
        "scale": _float_list(delta_scale),
        "matrix": _matrix_to_flat_list(delta_matrix),
        PROP_TARGET_RELATIVE_FIT_MATRIX_KEY: _matrix_to_flat_list(target_relative_fit),
        "locator_names": _prop_locator_names_under(control),
        "debug_clean_hand_location": _float_list(_prop_preview_joint_origin_location(control)),
        "debug_control_location": _float_list(control.location),
        "debug_prop_root_location": _float_list(prop_root.location),
    }


def _prop_bake_payload_for_battle_prop_root(root):
    """Build a held-fit payload from an Import Battle Prop root.

    Import Battle Prop creates ``bottlerocket_root`` as the animated flight
    controller, not a hand-preview object.  The original Copy Held Fit button
    only understood Toon_HandProp_Control preview objects, so clicking the
    selected battle prop root still raised "Select or import a held prop
    first."  For animated props, copying from the battle root is valid: the
    root's current matrix is the hand pose the artist lined up, and the stored
    import matrix is the clean launch/baseline pose.
    """
    if not root:
        raise RuntimeError("Select or import a held prop first. Select the imported battle prop root or one of its child meshes.")

    baseline_matrix = _matrix_property(root, PROP_BATTLE_PROP_HELD_BASE_MATRIX_PROP)
    if baseline_matrix is None:
        # Older scenes made before this patch do not have the stored import
        # baseline.  Identity is safer than refusing the workflow: it makes the
        # copied matrix match the visible root placement.
        baseline_matrix = Matrix.Identity(4)

    fit_matrix_space = "battle_root_import_delta"
    current_matrix = root.matrix_basis.copy()

    # If Attach Prop To Toon Hand is active, the root is bone-parented only for
    # viewport preview.  Copy the local offset from the hand joint origin instead
    # of the root's world/import delta; otherwise the Blender bone-tail helper
    # offset would get baked into the -mod file.
    if root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP):
        hand_origin = _matrix_property(root, PROP_BATTLE_PROP_HAND_PREVIEW_JOINT_ORIGIN_MATRIX_PROP)
        if hand_origin is None:
            hand_origin = Matrix.Identity(4)
        try:
            delta_matrix = hand_origin.inverted_safe() @ current_matrix
        except Exception:
            delta_matrix = current_matrix
        fit_matrix_space = "battle_root_hand_preview_delta"
    else:
        try:
            delta_matrix = baseline_matrix.inverted_safe() @ current_matrix
        except Exception:
            delta_matrix = current_matrix

    delta_location, delta_rotation, delta_scale = delta_matrix.decompose()
    rotation_degrees = tuple(math.degrees(value) for value in delta_rotation.to_euler("XYZ"))
    actor_name = root.get("tt_prop_actor_name") or re.sub(r"_root$", "", root.name)
    return {
        "kind": PROP_BAKE_CLIPBOARD_KIND,
        "version": 6,
        "source_object": root.name,
        "source_path": root.get("tt_prop_source_bam", root.get("toon_prop_source_path", "")),
        "hand_bone": root.get(PROP_BATTLE_PROP_HAND_PREVIEW_TARGET_PROP, "battle_prop_root"),
        "copied_from": "battle_prop_hand_preview" if root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP) else "battle_prop_root",
        "actor_name": actor_name,
        "fit_matrix_space": fit_matrix_space,
        "location": _float_list(delta_location),
        "rotation_degrees": _float_list(rotation_degrees),
        "scale": _float_list(delta_scale),
        "matrix": _matrix_to_flat_list(delta_matrix),
        "locator_names": _prop_locator_names_under(root),
        "battle_root_import_matrix": _matrix_to_flat_list(baseline_matrix),
        "debug_import_root_location": _float_list(baseline_matrix.to_translation()),
        "debug_current_root_location": _float_list(current_matrix.to_translation()),
    }


def _default_matrix_for_prop_object(obj):
    """Return the object's clean default matrix for a transform reset.

    Preview controls need to return to their stored hand-joint origin matrix
    instead of object identity, because Blender bone parenting uses a tail-based
    offset while Panda3D's prop attach point is the joint origin.  Clean,
    unparented props use identity.
    """
    if obj and obj.get("toon_prop_preview_control"):
        stored_matrix = _matrix_property(obj, "toon_prop_joint_origin_matrix")
        if stored_matrix is not None:
            return stored_matrix
    return Matrix.Identity(4)


def _clear_prop_transform_to_default(obj):
    """Clear every object-level transform field on a prop object.

    This intentionally clears normal transform fields, hidden delta transform
    fields, and the parent inverse.  Mesh vertex data is not modified, so this
    is safe to use as a quick reset while placing the prop.
    """
    obj.rotation_mode = "XYZ"
    try:
        obj.matrix_parent_inverse = Matrix.Identity(4)
    except Exception:
        pass
    _clear_delta_transforms(obj)
    obj.matrix_basis = _default_matrix_for_prop_object(obj)
    bpy.context.view_layer.update()


def _prop_transform_reset_target(obj):
    if not obj or obj.type == "ARMATURE":
        return None

    preview_control = _prop_preview_control_root(obj)
    if preview_control:
        return preview_control

    return _prop_clean_bake_root(obj) or obj


def _prop_meshes_under(root):
    if not root:
        return []
    meshes = []
    if root.type == "MESH":
        meshes.append(root)
    for obj in _object_descendants(root):
        if obj.type == "MESH":
            meshes.append(obj)
    return meshes


def _prop_locator_objects_under(root):
    """Return exported joint_/fx_ Empty locators in a prop hierarchy."""
    if not root:
        return []
    objects = [root]
    objects.extend(_object_descendants(root))
    locators = []
    for obj in objects:
        if _is_prop_locator_object(obj):
            locators.append(obj)
    return locators


def _prop_locator_export_name(locator):
    return _strip_blender_suffix(locator.name) if locator else ""


def _prop_locator_names_under(root):
    return sorted({
        _prop_locator_export_name(locator)
        for locator in _prop_locator_objects_under(root)
    })


def _object_parent_depth(obj):
    depth = 0
    parent = getattr(obj, "parent", None)
    while parent is not None:
        depth += 1
        parent = parent.parent
    return depth


def _ordered_unique_objects(objects):
    unique = []
    seen = set()
    for obj in objects or ():
        if obj is None or obj in seen:
            continue
        seen.add(obj)
        unique.append(obj)
    return sorted(unique, key=lambda obj: (_object_parent_depth(obj), obj.name.lower()))


def _collection_has_single_prop_root(collection, target):
    roots = []
    for obj in collection.objects:
        if obj.type != "MESH":
            continue
        root = _prop_clean_bake_root(obj) or obj
        if root not in roots:
            roots.append(root)
    return len(roots) == 1 and roots[0] == target


def _resolve_prop_bake_locator_objects(context, target, payload):
    """Resolve locator Empties that must follow one static prop bake.

    Descendant locators are unambiguous.  Panda imports may instead create
    locator-only top-level siblings, so Copy records their exported names and
    Paste/Bake matches those names among the target's selection, parent, and
    collections.  Ambiguous or missing named locators are reported instead of
    silently leaving particle emitters behind.
    """
    descendant_locators = _prop_locator_objects_under(target)
    resolved = list(descendant_locators)
    wanted_names = {
        _strip_blender_suffix(name).lower()
        for name in (payload.get("locator_names") or ())
        if name
    }
    locator_scope_explicit = bool(payload.get("locator_scope_explicit"))

    candidates = []
    for obj in context.selected_objects:
        if _is_prop_locator_object(obj):
            candidates.append(obj)

    parent = target.parent
    if parent is not None:
        candidates.extend(obj for obj in parent.children if _is_prop_locator_object(obj))

    target_source = target.get("toon_prop_source_path", "")
    for collection in getattr(target, "users_collection", ()):
        collection_locators = [obj for obj in collection.objects if _is_prop_locator_object(obj)]
        if wanted_names or collection.get("toon_prop_preview_collection") or _collection_has_single_prop_root(collection, target):
            candidates.extend(collection_locators)

    if target_source:
        candidates.extend(
            obj
            for obj in context.scene.objects
            if _is_prop_locator_object(obj)
            and obj.get("toon_prop_source_path", "") == target_source
        )

    candidates = _ordered_unique_objects(candidates)
    resolved_names = {
        _prop_locator_export_name(locator).lower()
        for locator in resolved
    }
    missing = []
    ambiguous = []
    for wanted in sorted(wanted_names - resolved_names):
        matches = [
            locator
            for locator in candidates
            if _prop_locator_export_name(locator).lower() == wanted
        ]
        selected_matches = [locator for locator in matches if locator.select_get()]
        if len(selected_matches) == 1:
            resolved.append(selected_matches[0])
        elif len(matches) == 1:
            resolved.append(matches[0])
        elif not matches:
            missing.append(wanted)
        else:
            ambiguous.append(wanted)

    if missing:
        raise RuntimeError(
            "Could not find clean-prop locator(s): %s. Put the matching joint_/fx_ Empties in the prop's collection or select them with the prop."
            % ", ".join(missing)
        )
    if ambiguous:
        raise RuntimeError(
            "Multiple clean-prop locators match: %s. Select the intended locator Empties with the prop, then Bake again."
            % ", ".join(ambiguous)
        )

    if not wanted_names and not locator_scope_explicit:
        resolved.extend(candidates)
    return _ordered_unique_objects(resolved)


def _normalized_prop_object_name(obj_or_name):
    name = obj_or_name.name if hasattr(obj_or_name, "name") else str(obj_or_name or "")
    return _strip_blender_suffix(name).lower()


def _candidate_prop_bake_roots(context, selected_target):
    objects = [selected_target]
    objects.extend(context.selected_objects)
    for collection in getattr(selected_target, "users_collection", ()):
        objects.extend(collection.objects)

    roots = []
    for obj in objects:
        if not obj or obj.type == "ARMATURE" or _is_prop_locator_object(obj):
            continue
        root = _prop_clean_bake_root(obj) or obj
        if _prop_meshes_under(root) and root not in roots:
            roots.append(root)
    return sorted(roots, key=lambda obj: _normalized_prop_object_name(obj))


def _resolve_prop_bake_targets(context, selected_target, payload):
    """Resolve one or more clean mesh roots represented by a Copy payload."""
    root_bakes = payload.get("root_bakes") or []
    if len(root_bakes) <= 1:
        return [(selected_target, payload)]

    entry_names = {_normalized_prop_object_name(entry["name"]) for entry in root_bakes}
    target_scope_names = {
        _normalized_prop_object_name(obj)
        for obj in [selected_target] + _object_descendants(selected_target)
        if obj.type != "ARMATURE" and not _is_prop_locator_object(obj)
    }

    # The clean authoring file may already group the formerly top-level import
    # roots below one Empty.  In that case apply the common hand-fit delta once
    # to the grouped root and bake its whole hierarchy in one pass.
    if entry_names.issubset(target_scope_names):
        fit_values = payload.get("fit_matrix")
        if not fit_values:
            raise RuntimeError("The copied multi-root prop is missing its common hand-fit matrix.")
        grouped_payload = dict(payload)
        grouped_payload["matrix"] = _matrix_to_flat_list(
            _matrix_from_flat_list(fit_values)
            @ _base_matrix_for_prop_bake_object(selected_target)
        )
        grouped_payload["locator_names"] = list(payload.get("locator_names") or ())
        grouped_payload["locator_scope_explicit"] = True
        return [(selected_target, grouped_payload)]

    candidates = _candidate_prop_bake_roots(context, selected_target)
    resolved = []
    used = set()
    shared_locator_names = list(payload.get("shared_locator_names") or ())
    for index, entry in enumerate(root_bakes):
        wanted = _normalized_prop_object_name(entry["name"])
        matches = [
            candidate
            for candidate in candidates
            if candidate not in used and _normalized_prop_object_name(candidate) == wanted
        ]
        selected_matches = [candidate for candidate in matches if candidate.select_get()]
        if len(selected_matches) == 1:
            target = selected_matches[0]
        elif len(matches) == 1:
            target = matches[0]
        elif not matches:
            raise RuntimeError(
                "Could not find clean prop root %s. Keep all pieces in the same collection or select every prop root before Bake."
                % entry["name"]
            )
        else:
            raise RuntimeError(
                "Multiple clean prop roots match %s. Select the intended roots, then Bake again."
                % entry["name"]
            )
        used.add(target)
        root_payload = dict(payload)
        root_payload["matrix"] = list(entry["matrix"])
        entry_fit = entry.get(PROP_TARGET_RELATIVE_FIT_MATRIX_KEY)
        if entry_fit:
            root_payload[PROP_TARGET_RELATIVE_FIT_MATRIX_KEY] = list(entry_fit)
        else:
            root_payload.pop(PROP_TARGET_RELATIVE_FIT_MATRIX_KEY, None)
        root_payload["locator_names"] = list(entry.get("locator_names") or ())
        if index == 0:
            root_payload["locator_names"].extend(shared_locator_names)
        root_payload["locator_scope_explicit"] = True
        resolved.append((target, root_payload))
    return resolved


# Versioned properties.  The older 0.3.4 bake backup could be captured after a
# bad bake in already-saved .blend files, so 0.3.5 intentionally starts a new
# clean-baseline slot instead of trusting stale backup mesh data.
PROP_BAKE_BASE_MESH_PROP = "toon_prop_bake_base_mesh_data_v2"
PROP_BAKE_BASE_OBJECT_MATRIX_PROP = "toon_prop_bake_base_object_matrix_v2"
PROP_BAKE_BASE_PARENT_INVERSE_PROP = "toon_prop_bake_base_parent_inverse_v1"
PROP_LAST_BAKE_MATRIX_PROP = "toon_prop_last_bake_matrix_v2"
PROP_BAKE_OLD_BASE_MESH_PROP = "toon_prop_bake_base_mesh_data"
PROP_BAKE_OLD_LAST_MATRIX_PROP = "toon_prop_last_bake_matrix"
# Separate storage for animated Actor -mod hand-fit bakes.  These intentionally
# do not reuse the normal static prop bake slots because an animated prop root
# can have keyframed motion; capturing that root as the clean baseline is the
# exact failure mode that makes bottlerocket-mod float beside the Toon's hand.
PROP_ACTOR_MOD_FIT_BASE_MESH_PROP = "toon_actor_mod_fit_base_mesh_data_v1"
PROP_ACTOR_MOD_FIT_BASE_OBJECT_MATRIX_PROP = "toon_actor_mod_fit_base_object_matrix_v1"
PROP_ACTOR_MOD_FIT_LAST_MATRIX_PROP = "toon_actor_mod_fit_last_matrix_v1"
# Import Battle Prop roots are allowed to act as a held-fit source now.  Store
# their clean/root baseline at import time so Copy Held Fit can capture only the
# artist-authored hand-placement delta instead of mistaking the battle launch
# position for part of the model offset.
PROP_BATTLE_PROP_HELD_BASE_MATRIX_PROP = "toon_battle_prop_held_fit_base_matrix_v1"
# Temporary preview parenting for animated battle props.  This lets the
# artist parent bottlerocket_root to the Toon hand while lining up the held
# -mod placement, without accidentally exporting the Toon hand motion into
# bottlerocket-chan.
PROP_BATTLE_PROP_HAND_PREVIEW_PROP = "toon_battle_prop_hand_preview_v1"
PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_NAME_PROP = "toon_battle_prop_hand_preview_parent_name_v1"
PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_TYPE_PROP = "toon_battle_prop_hand_preview_parent_type_v1"
PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_BONE_PROP = "toon_battle_prop_hand_preview_parent_bone_v1"
PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_INVERSE_PROP = "toon_battle_prop_hand_preview_parent_inverse_v1"
PROP_BATTLE_PROP_HAND_PREVIEW_MATRIX_BASIS_PROP = "toon_battle_prop_hand_preview_matrix_basis_v1"
PROP_BATTLE_PROP_HAND_PREVIEW_ACTION_PROP = "toon_battle_prop_hand_preview_action_v1"
PROP_BATTLE_PROP_HAND_PREVIEW_JOINT_ORIGIN_MATRIX_PROP = "toon_battle_prop_hand_preview_joint_origin_matrix_v1"
PROP_BATTLE_PROP_HAND_PREVIEW_TARGET_PROP = "toon_battle_prop_hand_preview_target_v1"


def _get_prop_bake_base_mesh(mesh_obj):
    """Return the stored clean mesh data used to make prop rebakes absolute."""
    if not mesh_obj or mesh_obj.type != "MESH":
        return None
    backup_name = mesh_obj.get(PROP_BAKE_BASE_MESH_PROP, "")
    if backup_name and backup_name in bpy.data.meshes:
        return bpy.data.meshes[backup_name]
    return None


def _prop_bake_objects_under(root, extra_objects=None):
    """Return the prop hierarchy plus associated sibling locator objects."""
    if not root:
        return []
    objects = [root]
    objects.extend(_object_descendants(root))
    for extra in extra_objects or ():
        objects.append(extra)
        objects.extend(_object_descendants(extra))
    return [
        obj
        for obj in _ordered_unique_objects(objects)
        if obj and obj.type != "ARMATURE"
    ]


def _store_prop_bake_object_matrix(obj):
    if not obj:
        return 0
    stored = 0
    if _matrix_property(obj, PROP_BAKE_BASE_OBJECT_MATRIX_PROP) is None:
        _store_matrix_property(obj, PROP_BAKE_BASE_OBJECT_MATRIX_PROP, obj.matrix_basis.copy())
        stored += 1
    if _matrix_property(obj, PROP_BAKE_BASE_PARENT_INVERSE_PROP) is None:
        _store_matrix_property(
            obj,
            PROP_BAKE_BASE_PARENT_INVERSE_PROP,
            obj.matrix_parent_inverse.copy(),
        )
        stored += 1
    return stored


def _base_matrix_for_prop_bake_object(obj):
    stored = _matrix_property(obj, PROP_BAKE_BASE_OBJECT_MATRIX_PROP)
    if stored is not None:
        return stored
    return obj.matrix_basis.copy()


def _ensure_prop_bake_base_state(root, extra_objects=None):
    """Create clean mesh/object-transform backups before the first prop bake.

    The important bit is preserving the prop file's default object matrix.  Many
    BAM/EGG props do not keep all orientation in raw vertices; part of the clean
    prop orientation can live on the Blender object.  If Bake resets that object
    to identity, the next import can look twisted even though the target .blend
    looked okay.  Store both the mesh and object matrices, then every rebake is
    made relative to that same clean baseline.
    """
    stored = 0
    for obj in _prop_bake_objects_under(root, extra_objects=extra_objects):
        stored += _store_prop_bake_object_matrix(obj)
    for mesh_obj in _prop_meshes_under(root):
        if _get_prop_bake_base_mesh(mesh_obj):
            continue
        backup = mesh_obj.data.copy()
        backup.name = "%s_TTPropBakeBaseV2" % mesh_obj.data.name
        backup["toon_prop_bake_backup_v2"] = True
        try:
            backup.use_fake_user = True
        except Exception:
            pass
        mesh_obj[PROP_BAKE_BASE_MESH_PROP] = backup.name
        stored += 1
    return stored


def _delete_prop_custom_property(obj, key):
    try:
        if key in obj:
            del obj[key]
    except Exception:
        pass


def _clear_old_prop_bake_properties(obj):
    # Do not let a saved .blend from the broken 0.3.4 pass restore an already
    # bad mesh backup.  The v2 backup captured by this patch is the authority.
    _delete_prop_custom_property(obj, PROP_BAKE_OLD_BASE_MESH_PROP)
    _delete_prop_custom_property(obj, PROP_BAKE_OLD_LAST_MATRIX_PROP)


def _restore_prop_bake_object_matrices(root, extra_objects=None):
    restored = 0
    for obj in _prop_bake_objects_under(root, extra_objects=extra_objects):
        matrix = _matrix_property(obj, PROP_BAKE_BASE_OBJECT_MATRIX_PROP)
        if matrix is None:
            continue
        # matrix_basis is the complete evaluated local basis, including delta
        # transforms.  Clear delta channels first, then assign that stored basis
        # so the same transform is preserved exactly without being applied twice
        # or removed after assignment.
        _clear_delta_transforms(obj)
        obj.matrix_basis = matrix
        parent_inverse = _matrix_property(obj, PROP_BAKE_BASE_PARENT_INVERSE_PROP)
        if parent_inverse is not None:
            try:
                obj.matrix_parent_inverse = parent_inverse
            except Exception:
                pass
        restored += 1
    return restored


def _restore_previous_prop_bake(root, extra_objects=None):
    """Undo any prior addon bake so the next paste/bake overwrites it."""
    restored = 0
    for obj in _prop_bake_objects_under(root, extra_objects=extra_objects):
        _clear_old_prop_bake_properties(obj)

    for mesh_obj in _prop_meshes_under(root):
        backup = _get_prop_bake_base_mesh(mesh_obj)
        if backup:
            mesh_obj.data = backup.copy()
            _delete_prop_custom_property(mesh_obj, PROP_LAST_BAKE_MATRIX_PROP)
            _clear_delta_transforms(mesh_obj)
            restored += 1

    restored += _restore_prop_bake_object_matrices(root, extra_objects=extra_objects)
    if restored:
        bpy.context.view_layer.update()
    return restored


def _prop_bake_scope_has_memory(root, extra_objects=None):
    for obj in _prop_bake_objects_under(root, extra_objects=extra_objects):
        if (
            _matrix_property(obj, PROP_BAKE_BASE_OBJECT_MATRIX_PROP) is not None
            or _matrix_property(obj, PROP_BAKE_BASE_PARENT_INVERSE_PROP) is not None
            or obj.get(PROP_BAKE_BASE_MESH_PROP, "")
        ):
            return True
    return False


def _clear_prop_bake_memory(root, extra_objects=None):
    """Forget saved bake baselines for the selected prop without moving it."""
    cleared = 0
    for obj in _prop_bake_objects_under(root, extra_objects=extra_objects):
        for key in (
            PROP_BAKE_BASE_OBJECT_MATRIX_PROP,
            PROP_BAKE_BASE_PARENT_INVERSE_PROP,
            PROP_BAKE_BASE_MESH_PROP,
            PROP_LAST_BAKE_MATRIX_PROP,
            PROP_BAKE_OLD_BASE_MESH_PROP,
            PROP_BAKE_OLD_LAST_MATRIX_PROP,
            PROP_ACTOR_MOD_FIT_BASE_OBJECT_MATRIX_PROP,
            PROP_ACTOR_MOD_FIT_BASE_MESH_PROP,
            PROP_ACTOR_MOD_FIT_LAST_MATRIX_PROP,
        ):
            if key in obj:
                _delete_prop_custom_property(obj, key)
                cleared += 1
    bpy.context.view_layer.update()
    return cleared


def _clear_delta_transforms(obj):
    for attr, value in (
        ("delta_location", (0, 0, 0)),
        ("delta_rotation_euler", (0, 0, 0)),
        ("delta_rotation_quaternion", (1, 0, 0, 0)),
        ("delta_scale", (1, 1, 1)),
    ):
        if hasattr(obj, attr):
            try:
                setattr(obj, attr, value)
            except Exception:
                pass


def _reset_prop_object_transform(obj):
    """Clear all object-level transform state before applying a hand bake.

    The copied prop values are absolute hand-space offsets.  If the clean prop
    still has a leftover location, rotation, scale, delta transform, parent
    inverse, or previous pasted matrix, Blender can visually look correct while
    exporting a compounded transform.  Reset first so every paste starts from a
    true identity object transform.
    """
    obj.rotation_mode = "XYZ"
    obj.matrix_basis = Matrix.Identity(4)
    try:
        obj.matrix_parent_inverse = Matrix.Identity(4)
    except Exception:
        pass
    obj.location = (0, 0, 0)
    obj.rotation_euler = (0, 0, 0)
    obj.scale = (1, 1, 1)

    # Delta transforms are easy to forget because they are not shown in the
    # normal transform fields, but they still affect the exported object matrix.
    for attr, value in (
        ("delta_location", (0, 0, 0)),
        ("delta_rotation_euler", (0, 0, 0)),
        ("delta_rotation_quaternion", (1, 0, 0, 0)),
        ("delta_scale", (1, 1, 1)),
    ):
        if hasattr(obj, attr):
            try:
                setattr(obj, attr, value)
            except Exception:
                pass


def _apply_prop_bake_payload(obj, payload, locator_objects=None):
    # Capture the target prop's clean object matrix/mesh before paste changes
    # anything.  Rebakes restore to this baseline, so paste/bake overwrites
    # instead of adding another offset on top of the last one.
    locator_objects = _ordered_unique_objects(locator_objects or ())
    _ensure_prop_bake_base_state(obj, extra_objects=locator_objects)
    restored_bakes = _restore_previous_prop_bake(obj, extra_objects=locator_objects)
    bpy.context.view_layer.update()

    base_root_world = obj.matrix_world.copy()
    base_world_by_locator = [
        (locator, locator.matrix_world.copy())
        for locator in locator_objects
    ]

    obj.rotation_mode = "XYZ"
    _clear_delta_transforms(obj)
    # The clipboard matrix is the exact hand-space placement the artist saw
    # when Copy was pressed.  It must replace the clean target's object basis,
    # not be multiplied by that basis: clean prop files commonly retain import
    # translation or scale, and composing those values a second time moves and
    # resizes the prop.  Keep reading the version-8 target-relative metadata for
    # clipboard compatibility, but the authoritative paste value is the full
    # matrix, as it was before 0.11.2.
    obj.matrix_basis = _matrix_from_prop_bake_payload(payload)
    bpy.context.view_layer.update()

    world_delta = obj.matrix_world.copy() @ base_root_world.inverted_safe()
    for locator, base_world in base_world_by_locator:
        try:
            _clear_delta_transforms(locator)
            locator.matrix_world = world_delta @ base_world
        except Exception:
            pass
    bpy.context.view_layer.update()
    return restored_bakes


def _bake_mesh_object_transform(obj):
    if obj.type != "MESH":
        raise RuntimeError("Automatic bake supports mesh objects. Select the prop mesh, or paste values and use Blender's Ctrl+A apply workflow.")
    matrix = obj.matrix_basis.copy()
    obj.data.transform(matrix)
    obj.data.update()
    _reset_prop_object_transform(obj)
    return 1


def _object_descendants(obj):
    descendants = []
    pending = list(getattr(obj, "children", ()))
    while pending:
        child = pending.pop(0)
        descendants.append(child)
        pending.extend(list(getattr(child, "children", ())))
    return descendants


def _bake_prop_target_transform(obj, locator_objects=None):
    """Bake a copied hand-space transform onto a clean prop target.

    This version preserves the clean prop's default object matrices.  Older code
    reset the selected prop object to identity after baking, which is not safe for
    imported BAM/EGG props whose neutral orientation is partly stored as object
    transform data.  We bake only the difference between the clean baseline and
    the pasted placement into vertex data, then restore the baseline transforms.

    Locator Empties have no vertex data, so restoring the hierarchy used to snap
    joint_attachEmitter/fx_* nodes back to their clean positions while the mesh
    stayed baked in its new hand fit.  Capture and restore their complete desired
    world matrices too, including rotation, so exported FX attachment points stay
    aligned with the transformed prop.
    """
    meshes = _prop_meshes_under(obj)
    if not meshes:
        raise RuntimeError("Automatic bake needs a mesh or a prop root with child mesh objects selected.")

    locator_objects = _ordered_unique_objects(
        list(_prop_locator_objects_under(obj)) + list(locator_objects or ())
    )
    _ensure_prop_bake_base_state(obj, extra_objects=locator_objects)
    desired_world_by_mesh = [(mesh, mesh.matrix_world.copy()) for mesh in meshes]
    desired_world_by_locator = [
        (locator, locator.matrix_world.copy())
        for locator in locator_objects
    ]

    # Restore the original prop object hierarchy before calculating the mesh
    # delta.  Child transforms are part of the clean model and must not be lost.
    _restore_prop_bake_object_matrices(obj, extra_objects=locator_objects)
    bpy.context.view_layer.update()

    # Apply locator objects first.  If a mesh is parented below a joint_/fx_
    # Empty (a moving-part hierarchy), its object world matrix now already
    # contains that locator movement.  Calculating the mesh-data delta afterward
    # prevents the hand-fit transform from being applied twice to that mesh.
    adjusted_locators = 0
    for locator, desired_world in desired_world_by_locator:
        try:
            _clear_delta_transforms(locator)
            locator.matrix_world = desired_world
            adjusted_locators += 1
        except Exception:
            pass
    bpy.context.view_layer.update()

    baked = 0
    for mesh, desired_world in desired_world_by_mesh:
        try:
            current_world = mesh.matrix_world.copy()
            bake_matrix = current_world.inverted_safe() @ desired_world
            mesh.data.transform(bake_matrix)
            mesh.data.update()
            _store_matrix_property(mesh, PROP_LAST_BAKE_MATRIX_PROP, bake_matrix)
            _clear_delta_transforms(mesh)
            baked += 1
        except Exception:
            pass

    bpy.context.view_layer.update()
    return baked, adjusted_locators


def _actor_mod_fit_base_mesh(mesh_obj):
    if not mesh_obj or mesh_obj.type != "MESH":
        return None
    backup_name = mesh_obj.get(PROP_ACTOR_MOD_FIT_BASE_MESH_PROP, "")
    if backup_name and backup_name in bpy.data.meshes:
        return bpy.data.meshes[backup_name]
    return None


def _actor_mod_fit_objects_under(root):
    """Objects whose clean local transforms belong to an Actor -mod model.

    The animated root Empty is deliberately excluded.  It owns the -chan flight
    path and must stay exactly where the artist keyed it.
    """
    if not root:
        return []
    return [obj for obj in _object_descendants(root) if obj and obj.type != "ARMATURE"]


def _actor_mod_fit_locator_objects(root):
    return [
        locator
        for locator in _prop_locator_objects_under(root)
        if locator != root
    ]


def _store_actor_mod_fit_object_matrix(obj):
    if obj and _matrix_property(obj, PROP_ACTOR_MOD_FIT_BASE_OBJECT_MATRIX_PROP) is None:
        _store_matrix_property(obj, PROP_ACTOR_MOD_FIT_BASE_OBJECT_MATRIX_PROP, obj.matrix_basis.copy())
        return 1
    return 0


def _ensure_actor_mod_fit_base_state(root):
    """Store a clean model baseline without ever storing the flight root.

    Normal static-prop baking can treat the selected object as the prop root.
    Animated Actor props are different: the selected root is the moving skeleton
    joint used by the -chan file.  If we bake the hand placement through that
    root, the -mod offset and -chan flight offset get mixed together and the
    rocket appears beside the Toon's hand.
    """
    stored = 0
    for obj in _actor_mod_fit_objects_under(root):
        stored += _store_actor_mod_fit_object_matrix(obj)
    for mesh_obj in _prop_meshes_under(root):
        if _actor_mod_fit_base_mesh(mesh_obj):
            continue
        backup = mesh_obj.data.copy()
        backup.name = "%s_TTActorModFitBaseV1" % mesh_obj.data.name
        backup["toon_actor_mod_fit_backup_v1"] = True
        try:
            backup.use_fake_user = True
        except Exception:
            pass
        mesh_obj[PROP_ACTOR_MOD_FIT_BASE_MESH_PROP] = backup.name
        stored += 1
    return stored


def _restore_actor_mod_fit_base_state(root):
    restored = 0
    for mesh_obj in _prop_meshes_under(root):
        backup = _actor_mod_fit_base_mesh(mesh_obj)
        if backup:
            mesh_obj.data = backup.copy()
            _delete_prop_custom_property(mesh_obj, PROP_ACTOR_MOD_FIT_LAST_MATRIX_PROP)
            _clear_delta_transforms(mesh_obj)
            restored += 1

    for obj in _actor_mod_fit_objects_under(root):
        matrix = _matrix_property(obj, PROP_ACTOR_MOD_FIT_BASE_OBJECT_MATRIX_PROP)
        if matrix is None:
            continue
        _clear_delta_transforms(obj)
        obj.matrix_basis = matrix
        restored += 1

    if restored:
        bpy.context.view_layer.update()
    return restored


def _matrix_from_prop_bake_payload(payload):
    matrix_values = payload.get("matrix")
    if matrix_values is not None:
        return _matrix_from_flat_list(matrix_values)

    location = Matrix.Translation(Vector(tuple(float(value) for value in payload["location"])))
    rotation = Euler(
        tuple(math.radians(float(value)) for value in payload["rotation_degrees"]),
        "XYZ",
    ).to_matrix().to_4x4()
    scale_values = payload.get("scale", (1.0, 1.0, 1.0))
    scale = Matrix.Diagonal((float(scale_values[0]), float(scale_values[1]), float(scale_values[2]), 1.0))
    return location @ rotation @ scale


def _battle_prop_root_from_object(obj):
    while obj is not None:
        if obj.get("toon_battle_prop_root") or obj.get("tt_prop_export_root"):
            return obj
        obj = obj.parent
    return None


def _active_battle_prop_root(context):
    active = context.view_layer.objects.active
    root = _battle_prop_root_from_object(active)
    if root:
        return root
    for obj in context.selected_objects:
        root = _battle_prop_root_from_object(obj)
        if root:
            return root
    return _find_battle_prop_root(context)


def _selected_battle_prop_root(context):
    """Return only an explicitly active/selected battle prop root."""
    active = context.view_layer.objects.active
    root = _battle_prop_root_from_object(active)
    if root:
        return root
    for obj in context.selected_objects:
        root = _battle_prop_root_from_object(obj)
        if root:
            return root
    return None


def _store_battle_prop_hand_preview_state(root):
    if not root or root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP):
        return
    root[PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_NAME_PROP] = root.parent.name if root.parent else ""
    root[PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_TYPE_PROP] = root.parent_type or "OBJECT"
    root[PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_BONE_PROP] = root.parent_bone or ""
    _store_matrix_property(root, PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_INVERSE_PROP, root.matrix_parent_inverse.copy())
    _store_matrix_property(root, PROP_BATTLE_PROP_HAND_PREVIEW_MATRIX_BASIS_PROP, root.matrix_basis.copy())
    action = root.animation_data.action if root.animation_data and root.animation_data.action else None
    root[PROP_BATTLE_PROP_HAND_PREVIEW_ACTION_PROP] = action.name if action else ""


def _delete_battle_prop_hand_preview_props(root):
    for key in (
        PROP_BATTLE_PROP_HAND_PREVIEW_PROP,
        PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_NAME_PROP,
        PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_TYPE_PROP,
        PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_BONE_PROP,
        PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_INVERSE_PROP,
        PROP_BATTLE_PROP_HAND_PREVIEW_MATRIX_BASIS_PROP,
        PROP_BATTLE_PROP_HAND_PREVIEW_ACTION_PROP,
        PROP_BATTLE_PROP_HAND_PREVIEW_JOINT_ORIGIN_MATRIX_PROP,
        PROP_BATTLE_PROP_HAND_PREVIEW_TARGET_PROP,
    ):
        _delete_prop_custom_property(root, key)


def _restore_battle_prop_hand_preview(root, restore_action=True):
    """Undo temporary Toon-hand parenting used only for viewport preview."""
    if not root or not root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP):
        return False, ""

    action_name = root.get(PROP_BATTLE_PROP_HAND_PREVIEW_ACTION_PROP, "")
    parent_name = root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_NAME_PROP, "")
    parent_type = root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_TYPE_PROP, "OBJECT") or "OBJECT"
    parent_bone = root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_BONE_PROP, "")
    parent_inverse = _matrix_property(root, PROP_BATTLE_PROP_HAND_PREVIEW_PARENT_INVERSE_PROP) or Matrix.Identity(4)
    matrix_basis = _matrix_property(root, PROP_BATTLE_PROP_HAND_PREVIEW_MATRIX_BASIS_PROP) or root.matrix_basis.copy()

    parent = bpy.data.objects.get(parent_name) if parent_name else None
    root.parent = parent
    root.parent_type = parent_type if parent else "OBJECT"
    root.parent_bone = parent_bone if parent else ""
    root.matrix_parent_inverse = parent_inverse
    root.matrix_basis = matrix_basis
    _clear_delta_transforms(root)

    if restore_action:
        if action_name and action_name in bpy.data.actions:
            if not root.animation_data:
                root.animation_data_create()
            root.animation_data.action = bpy.data.actions[action_name]
        elif root.animation_data:
            root.animation_data.action = None

    _delete_battle_prop_hand_preview_props(root)
    bpy.context.view_layer.update()
    return True, action_name


def _toon_hand_joint_origin_world_matrix(context, torso, bone_name):
    """Return the same hand-joint origin matrix Panda uses for held props.

    The existing hand preview path uses Blender bone parenting with the child
    shifted back by the bone length because Blender places bone-parented
    objects at the tail while Panda Actor.attach() uses the joint origin/head.
    Build the matrix through that exact same path on a temporary Empty so snap
    helpers and attach helpers cannot drift apart.
    """
    temp = bpy.data.objects.new("TT_hand_snap_matrix_probe", None)
    context.scene.collection.objects.link(temp)
    try:
        if not _parent_to_bone(temp, torso, bone_name):
            raise RuntimeError("Could not resolve the Toon hand joint matrix.")
        bpy.context.view_layer.update()
        return temp.matrix_world.copy()
    finally:
        bpy.data.objects.remove(temp, do_unlink=True)
        bpy.context.view_layer.update()


def _snap_battle_prop_root_to_toon_hand(context, root, hand):
    """Move a free battle prop root to the Toon hand pose without parenting it."""
    if not root:
        raise RuntimeError("Import/select a battle prop root first, such as bottlerocket_root.")
    torso = _latest_torso_armature(context)
    if not torso:
        raise RuntimeError("Import the default Toon first so the hand hold joint exists.")
    bone_name = _toon_hand_bone_name(torso, hand)
    if not bone_name:
        raise RuntimeError("Could not find a %s-hand hold bone on %s." % (hand.lower(), torso.name))

    # If the old temporary preview attachment is active, restore it first so the
    # new snap leaves the prop as a normal free root instead of still riding the
    # Toon armature.
    if root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP):
        _restore_battle_prop_hand_preview(root, restore_action=True)

    target_matrix = _toon_hand_joint_origin_world_matrix(context, torso, bone_name)

    # This is intentionally only a transform move.  No custom bake payload is
    # written, no mesh data is touched, and no keyframe is inserted.
    _clear_delta_transforms(root)
    root.parent = None
    root.parent_type = "OBJECT"
    root.parent_bone = ""
    root.matrix_parent_inverse = Matrix.Identity(4)
    root.matrix_world = target_matrix
    bpy.context.view_layer.update()
    return torso, bone_name


def _attach_battle_prop_root_to_toon_hand_preview(context, root, hand):
    if not root:
        raise RuntimeError("Import/select a battle prop root first, such as bottlerocket_root.")
    torso = _latest_torso_armature(context)
    if not torso:
        raise RuntimeError("Import the default Toon first so the hand hold joint exists.")
    bone_name = _toon_hand_bone_name(torso, hand)
    if not bone_name:
        raise RuntimeError("Could not find a %s-hand hold bone on %s." % (hand.lower(), torso.name))

    if root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP):
        _restore_battle_prop_hand_preview(root, restore_action=True)

    _store_battle_prop_hand_preview_state(root)
    if root.animation_data and root.animation_data.action:
        # During preview the prop should ride the Toon hand only.  The saved
        # action is restored automatically by Bake Fit Into -mod or Export.
        root.animation_data.action = None

    if not _parent_to_bone(root, torso, bone_name):
        raise RuntimeError("Could not attach %s to %s." % (root.name, bone_name))
    _store_matrix_property(root, PROP_BATTLE_PROP_HAND_PREVIEW_JOINT_ORIGIN_MATRIX_PROP, root.matrix_basis.copy())
    root[PROP_BATTLE_PROP_HAND_PREVIEW_PROP] = True
    root[PROP_BATTLE_PROP_HAND_PREVIEW_TARGET_PROP] = "%s:%s" % (torso.name, bone_name)
    bpy.context.view_layer.update()
    return torso, bone_name


def _active_or_first_visible_animation_asset(scene, settings):
    selected = _selected_toon_asset(scene)
    if selected and selected.kind == "animation" and _asset_matches_search(settings, selected):
        return selected
    for index, asset in enumerate(scene.toon_anim_assets):
        if asset.kind == "animation" and _asset_matches_search(settings, asset):
            scene.toon_anim_asset_index = index
            return asset
    return None


def _bake_actor_mod_fit_to_root(root, payload):
    """Bake copied held-prop placement into the Actor -mod mesh only.

    The root Empty is the prop's animation joint.  This routine keeps that root
    and its keyframes untouched, bakes the copied hand-fit matrix into mesh
    vertices, and applies the same matrix to joint_/fx_ locator empties so
    exposed fuse joints still sit on the rocket after the -mod bake.
    """
    if not root:
        raise RuntimeError("Select the imported battle prop root or one of its child meshes.")
    meshes = _prop_meshes_under(root)
    if not meshes:
        raise RuntimeError("The selected battle prop root has no mesh children to bake into bottlerocket-mod.")

    fit_matrix = _matrix_from_prop_bake_payload(payload)
    restored_preview_action = ""
    if payload.get("fit_matrix_space") == "battle_root_hand_preview_delta" or root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP):
        _restored_preview, restored_preview_action = _restore_battle_prop_hand_preview(root, restore_action=False)

    _ensure_actor_mod_fit_base_state(root)
    restored = _restore_actor_mod_fit_base_state(root)

    # When Copy Held Fit was taken from an Import Battle Prop root, the copied
    # matrix is a delta from that root's import/battle-launch baseline to the
    # hand pose.  Reset the target root back to its own import baseline before
    # baking, otherwise using the same scene would apply the hand placement
    # twice: once through the already-moved root and once through the copied
    # mesh bake.  This does not delete or rewrite root keyframes; it only fixes
    # the current transform used for the -mod bake.
    if payload.get("fit_matrix_space") in {"battle_root_import_delta", "battle_root_hand_preview_delta"}:
        target_baseline = _matrix_property(root, PROP_BATTLE_PROP_HELD_BASE_MATRIX_PROP)
        if target_baseline is None and payload.get("battle_root_import_matrix"):
            try:
                target_baseline = _matrix_from_flat_list(payload.get("battle_root_import_matrix"))
            except Exception:
                target_baseline = None
        if target_baseline is not None:
            root.matrix_basis = target_baseline
            _clear_delta_transforms(root)

    bpy.context.view_layer.update()

    root_world = root.matrix_world.copy()
    root_inv = root_world.inverted_safe()

    desired_world_by_mesh = []
    for mesh in meshes:
        try:
            base_world = mesh.matrix_world.copy()
            base_rel = root_inv @ base_world
            desired_world = root_world @ fit_matrix @ base_rel
            desired_world_by_mesh.append((mesh, desired_world))
        except Exception:
            pass

    desired_world_by_locator = []
    for locator in _actor_mod_fit_locator_objects(root):
        try:
            base_rel = root_inv @ locator.matrix_world.copy()
            desired_world_by_locator.append((locator, root_world @ fit_matrix @ base_rel))
        except Exception:
            pass

    # Move locator objects before deriving mesh-data deltas.  A moving-part mesh
    # parented below joint_* already inherits this object transform, so its data
    # receives only the remaining delta instead of the hand fit twice.
    adjusted_locators = 0
    for locator, desired_world in sorted(
        desired_world_by_locator,
        key=lambda item: (_object_parent_depth(item[0]), item[0].name.lower()),
    ):
        try:
            _clear_delta_transforms(locator)
            locator.matrix_world = desired_world
            adjusted_locators += 1
        except Exception:
            pass
    bpy.context.view_layer.update()

    baked_meshes = 0
    for mesh, desired_world in desired_world_by_mesh:
        try:
            current_world = mesh.matrix_world.copy()
            bake_matrix = current_world.inverted_safe() @ desired_world
            mesh.data.transform(bake_matrix)
            mesh.data.update()
            _store_matrix_property(mesh, PROP_ACTOR_MOD_FIT_LAST_MATRIX_PROP, bake_matrix)
            _clear_delta_transforms(mesh)
            baked_meshes += 1
        except Exception:
            pass

    if restored_preview_action and restored_preview_action in bpy.data.actions:
        if not root.animation_data:
            root.animation_data_create()
        root.animation_data.action = bpy.data.actions[restored_preview_action]

    bpy.context.view_layer.update()
    return baked_meshes, adjusted_locators, restored


def _detach_for_split_export(objects):
    saved = []
    for obj in objects:
        saved.append(
            (
                obj,
                obj.parent,
                obj.parent_type,
                obj.parent_bone,
                obj.matrix_parent_inverse.copy(),
                obj.matrix_basis.copy(),
            )
        )
        obj.parent = None
        obj.parent_type = "OBJECT"
        obj.parent_bone = ""
        obj.matrix_parent_inverse = Matrix.Identity(4)
        obj.location = (0, 0, 0)
        obj.rotation_euler = (0, 0, 0)
        obj.scale = (1, 1, 1)
    bpy.context.view_layer.update()
    return saved


def _restore_split_export_parenting(saved):
    for obj, parent, parent_type, parent_bone, matrix_parent_inverse, matrix_basis in saved:
        obj.parent = parent
        obj.parent_type = parent_type
        obj.parent_bone = parent_bone
        obj.matrix_parent_inverse = matrix_parent_inverse
        obj.matrix_basis = matrix_basis
    bpy.context.view_layer.update()


def _rename_action(action, asset):
    base = "Toon_%s_%s_%s_%s" % (asset.body, asset.bottom, asset.part, asset.name)
    action.name = base
    return action


def _part_rank(part):
    return PART_ORDER.get(part, len(PARTS))


def _asset_path_rank(path):
    lower = (path or "").lower()
    if lower.endswith(".egg"):
        ext_rank = 0
    elif lower.endswith(".egg.pz"):
        ext_rank = 1
    elif lower.endswith(".bam"):
        ext_rank = 2
    else:
        ext_rank = 9
    return ext_rank, lower


def _asset_scan_sort_key(asset):
    kind_rank = 0 if asset["kind"] == "model" else 1
    return (
        kind_rank,
        asset["body"],
        asset["bottom"],
        asset["name"].lower(),
        asset["phase"],
        _part_rank(asset["part"]),
        _asset_path_rank(asset["abs_path"]),
    )


def _asset_display_name(body, bottom, part, name, kind):
    body_label = BODY_LABELS.get(body, SPECIES_LABELS.get(body, body))
    if kind == "animation":
        return "%s %s | %s | animation" % (body_label, bottom, name)
    return "%s %s | %s %s | model" % (body_label, bottom, part, name)


def _dedupe_assets_by_part(assets):
    by_part = {}
    for asset in assets:
        part = asset.part
        previous = by_part.get(part)
        if not previous or _asset_path_rank(asset.abs_path) < _asset_path_rank(previous.abs_path):
            by_part[part] = asset
    return [by_part[part] for part in PARTS if part in by_part]


def _select_matching_animation_assets(scene, selected, body, bottom):
    settings = scene.toon_anim_settings
    wanted = []
    used_fallback = False
    for part in PARTS:
        candidates = _part_asset_candidates(settings, part)
        candidates.extend([(body, bottom), (selected.body, selected.bottom)])
        candidates = _unique_candidates(candidates)
        asset, candidate_index = _find_asset_for_part(
            scene,
            "animation",
            part,
            selected.name,
            candidates,
            phase=selected.phase,
        )
        if not asset:
            continue
        wanted.append(asset)
        if candidate_index and candidate_index > 0:
            used_fallback = True

    wanted = _dedupe_assets_by_part(wanted)
    if wanted:
        return wanted, used_fallback

    wanted = _dedupe_assets_by_part([
        asset
        for asset in scene.toon_anim_assets
        if asset.kind == "animation"
        and asset.phase == selected.phase
        and asset.body == selected.body
        and asset.bottom == selected.bottom
        and asset.name == selected.name
    ])
    return wanted, selected.body != body or selected.bottom != bottom


def _matching_model_assets(scene, settings):
    wanted = []
    for part in PARTS:
        asset, _candidate_index = _find_asset_for_part(
            scene,
            "model",
            part,
            settings.lod,
            _part_asset_candidates(settings, part),
        )
        if asset:
            wanted.append(asset)
    return sorted(_dedupe_assets_by_part(wanted), key=lambda a: _part_rank(a.part))


def _is_toon_body_object(obj):
    return bool(obj.get("toon_managed_body_part")) or (
        obj.get("toon_kind") == "model" and obj.get("toon_part") in PARTS
    )


def _managed_body_objects(context):
    return [obj for obj in list(context.scene.objects) if _is_toon_body_object(obj)]


def _snapshot_current_toon_actions(context):
    actions_by_part = {}
    for obj in _managed_body_objects(context):
        if obj.type != "ARMATURE":
            continue
        part = obj.get("toon_part", "")
        if part not in PARTS:
            continue
        anim_data = obj.animation_data
        if anim_data and anim_data.action:
            actions_by_part[part] = anim_data.action
    return actions_by_part


def _restore_current_toon_actions(context, actions_by_part):
    restored = 0
    for part, action in actions_by_part.items():
        if not action or action.name not in bpy.data.actions:
            continue
        armature = _latest_part_armature_for_settings(context, part)
        if not armature:
            continue
        _bind_action(armature, action)
        _auto_repair_leg_action_feet(context, armature, duplicate=True)
        restored += 1
    return restored


def _anim_splice_active_armature(context):
    obj = getattr(context, "object", None) or getattr(context.view_layer.objects, "active", None)
    if obj and obj.type == "ARMATURE":
        return obj
    for obj in context.selected_objects:
        if obj.type == "ARMATURE":
            return obj
    return None


def _anim_splice_selected_armatures(context):
    armatures = [obj for obj in context.selected_objects if obj.type == "ARMATURE"]
    if armatures:
        return sorted(armatures, key=lambda obj: obj.name)
    active = _anim_splice_active_armature(context)
    return [active] if active else []


def _anim_splice_toon_armatures(context):
    rig = _find_tall_toon_control_rig(context)
    if rig:
        try:
            parts = _tall_rig_parts_from_metadata(context, rig)
            return [parts[part] for part in PARTS] + [rig]
        except Exception:
            pass
    armatures = [obj for obj in _managed_body_objects(context) if obj.type == "ARMATURE"]
    if armatures:
        return sorted(armatures, key=lambda obj: (PART_ORDER.get(obj.get("toon_part", ""), 99), obj.name))
    return _anim_splice_selected_armatures(context)


def _anim_splice_source_armatures(context):
    settings = context.scene.toon_anim_settings
    mode = getattr(settings, "anim_splice_target_mode", "TOON")
    if mode == "ACTIVE":
        active = _anim_splice_active_armature(context)
        return [active] if active else []
    if mode == "SELECTED":
        return _anim_splice_selected_armatures(context)
    return _anim_splice_toon_armatures(context)


def _anim_splice_target_armatures(context):
    return _anim_splice_source_armatures(context)


def _anim_splice_selected_bone_names(armature_obj):
    names = set()
    if not armature_obj or armature_obj.type != "ARMATURE":
        return names
    for bone in armature_obj.data.bones:
        try:
            if bone.select:
                names.add(bone.name)
        except Exception:
            pass
    try:
        for pose_bone in armature_obj.pose.bones:
            if pose_bone.bone.select:
                names.add(pose_bone.name)
    except Exception:
        pass
    return names


def _anim_splice_action_range(action):
    if not action or not action.fcurves:
        return (0, 0)
    start = int(min(curve.range()[0] for curve in action.fcurves))
    end = int(max(curve.range()[1] for curve in action.fcurves))
    return (start, end)


def _anim_splice_curve_key_data(curve, frame, value, source_start, key=None, generated=False):
    data = {
        "frame": float(frame) - float(source_start),
        "value": float(value),
        "generated": bool(generated),
    }
    if key is not None:
        for attr in ("type", "interpolation", "easing", "handle_left_type", "handle_right_type"):
            try:
                data[attr] = getattr(key, attr)
            except Exception:
                pass
        for attr in ("amplitude", "back", "period"):
            try:
                data[attr] = float(getattr(key, attr))
            except Exception:
                pass
        try:
            data["handle_left"] = [float(key.handle_left.x - key.co.x), float(key.handle_left.y - key.co.y)]
            data["handle_right"] = [float(key.handle_right.x - key.co.x), float(key.handle_right.y - key.co.y)]
        except Exception:
            pass
    else:
        data["interpolation"] = "BEZIER"
    return data


def _anim_splice_copy_fcurve_segment(curve, source_start, source_end):
    keys_by_frame = {}
    source_start = float(source_start)
    source_end = float(source_end)
    if source_end < source_start:
        source_start, source_end = source_end, source_start

    for frame in (source_start, source_end):
        key = round(frame, 6)
        keys_by_frame[key] = _anim_splice_curve_key_data(
            curve,
            frame,
            curve.evaluate(frame),
            source_start,
            key=None,
            generated=True,
        )

    for key in curve.keyframe_points:
        frame = float(key.co.x)
        if source_start - 0.0001 <= frame <= source_end + 0.0001:
            keys_by_frame[round(frame, 6)] = _anim_splice_curve_key_data(
                curve,
                frame,
                key.co.y,
                source_start,
                key=key,
                generated=False,
            )

    return [keys_by_frame[frame] for frame in sorted(keys_by_frame.keys())]


def _anim_splice_curve_payload(curve, source_start, source_end):
    group_name = ""
    try:
        if curve.group:
            group_name = curve.group.name
    except Exception:
        pass
    return {
        "data_path": curve.data_path,
        "array_index": int(curve.array_index),
        "group": group_name,
        "keys": _anim_splice_copy_fcurve_segment(curve, source_start, source_end),
    }


def _anim_splice_action_payload(armature_obj, action, source_start, source_end, selected_bones_only=False):
    selected_bones = _anim_splice_selected_bone_names(armature_obj) if selected_bones_only else set()
    if selected_bones_only and not selected_bones:
        raise RuntimeError("Selected Bones Only is on, but no pose bones are selected on %s." % armature_obj.name)

    curves = []
    skipped_curves = 0
    for curve in action.fcurves:
        if selected_bones_only:
            bone_name, _prop_name = _parse_pose_bone_data_path(curve.data_path)
            if bone_name not in selected_bones:
                skipped_curves += 1
                continue
        curves.append(_anim_splice_curve_payload(curve, source_start, source_end))

    return {
        "object_name": armature_obj.name,
        "part": armature_obj.get("toon_part", ""),
        "tall_control_rig": bool(armature_obj.get(TALL_TOON_RIG_TAG)),
        "body": armature_obj.get("toon_body", ""),
        "bottom": armature_obj.get("toon_bottom", ""),
        "action_name": action.name,
        "source_start": int(source_start),
        "source_end": int(source_end),
        "frame_count": int(abs(int(source_end) - int(source_start))) + 1,
        "curves": curves,
        "skipped_curves": skipped_curves,
    }


def _anim_splice_write_clipboard(context, payload):
    text = json.dumps(payload, sort_keys=True)
    settings = context.scene.toon_anim_settings
    settings.anim_splice_clipboard = text
    try:
        context.window_manager.clipboard = text
    except Exception:
        pass
    return text


def _anim_splice_read_clipboard(context):
    settings = context.scene.toon_anim_settings
    candidates = [getattr(settings, "anim_splice_clipboard", "")]
    try:
        candidates.append(context.window_manager.clipboard)
    except Exception:
        pass
    for text in candidates:
        if not text:
            continue
        try:
            payload = json.loads(text)
        except Exception:
            continue
        if payload.get("kind") == ANIM_SPLICE_CLIPBOARD_KIND:
            return payload
    raise RuntimeError("The animation splice clipboard is empty. Copy an animation section first.")


def _anim_splice_ensure_action(armature_obj, suggested_name="Spliced_Action"):
    if not armature_obj.animation_data:
        armature_obj.animation_data_create()
    action = armature_obj.animation_data.action
    if not action:
        clean_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", suggested_name or "Spliced_Action").strip("._-") or "Spliced_Action"
        action = bpy.data.actions.new(clean_name)
        armature_obj.animation_data.action = action
    return action


def _anim_splice_find_target_for_item(context, item, targets, item_count=1):
    settings = context.scene.toon_anim_settings
    mode = getattr(settings, "anim_splice_target_mode", "TOON")
    part = item.get("part", "")
    object_name = item.get("object_name", "")

    if item.get("tall_control_rig"):
        for obj in targets:
            if obj and obj.type == "ARMATURE" and bool(obj.get(TALL_TOON_RIG_TAG)):
                return obj
        return None

    if mode == "ACTIVE":
        return targets[0] if targets else None

    if mode == "TOON" and part in PARTS:
        armature = _latest_part_armature_for_settings(context, part)
        if armature:
            return armature

    if item_count == 1 and len(targets) == 1:
        return targets[0]

    if part:
        matching = [obj for obj in targets if obj.get("toon_part", "") == part]
        if len(matching) == 1:
            return matching[0]

    if object_name:
        for obj in targets:
            if obj.name == object_name:
                return obj

    return None


def _anim_splice_shift_curve_keys(curve, frame_start, amount):
    moved = 0
    for key in curve.keyframe_points:
        if key.co.x >= frame_start - 0.0001:
            key.co.x += amount
            key.handle_left.x += amount
            key.handle_right.x += amount
            moved += 1
    if moved:
        curve.update()
    return moved


def _anim_splice_shift_action_keys(action, frame_start, amount):
    moved = 0
    for curve in action.fcurves:
        moved += _anim_splice_shift_curve_keys(curve, frame_start, amount)
    return moved


def _anim_splice_snapshot_action_keys(action):
    snapshot = {}
    for curve in action.fcurves:
        key = (curve.data_path, int(curve.array_index))
        snapshot[key] = {
            "group": curve.group.name if curve.group else "",
            "extrapolation": curve.extrapolation,
            "mute": bool(curve.mute),
            "lock": bool(curve.lock),
            "keys": [
                _anim_splice_curve_key_data(
                    curve,
                    float(point.co.x),
                    float(point.co.y),
                    0.0,
                    key=point,
                    generated=False,
                )
                for point in curve.keyframe_points
            ],
        }
    return snapshot


def _anim_splice_restore_action_keys(action, snapshot):
    wanted = set(snapshot)
    for curve in list(action.fcurves):
        if (curve.data_path, int(curve.array_index)) not in wanted:
            action.fcurves.remove(curve)
    for (data_path, array_index), curve_data in snapshot.items():
        curve = next(
            (
                item
                for item in action.fcurves
                if item.data_path == data_path and int(item.array_index) == int(array_index)
            ),
            None,
        )
        if curve is None:
            try:
                curve = action.fcurves.new(
                    data_path=data_path,
                    index=int(array_index),
                    action_group=curve_data.get("group") or None,
                )
            except TypeError:
                curve = action.fcurves.new(data_path=data_path, index=int(array_index))
        for point in reversed(curve.keyframe_points):
            try:
                curve.keyframe_points.remove(point, fast=True)
            except TypeError:
                curve.keyframe_points.remove(point)
        curve.extrapolation = curve_data.get("extrapolation", "CONSTANT")
        curve.mute = bool(curve_data.get("mute", False))
        curve.lock = bool(curve_data.get("lock", False))
        _anim_splice_insert_curve_keys(curve, curve_data, 0.0)


def _anim_splice_pose_curve_default(data_path, array_index):
    _bone_name, prop_name = _parse_pose_bone_data_path(data_path)
    defaults = {
        "location": (0.0, 0.0, 0.0),
        "rotation_euler": (0.0, 0.0, 0.0),
        "rotation_quaternion": (1.0, 0.0, 0.0, 0.0),
        "rotation_axis_angle": (0.0, 0.0, 1.0, 0.0),
        "scale": (1.0, 1.0, 1.0),
        TALL_TOON_ELBOW_BEND_PROP: (0.0,),
    }
    values = defaults.get(prop_name)
    if values is None or not 0 <= int(array_index) < len(values):
        return None
    return float(values[int(array_index)])


def _anim_splice_reset_missing_pose_curves(action, incoming_curves, paste_start, paste_end, insert_gap):
    incoming = {
        (curve_data.get("data_path", ""), int(curve_data.get("array_index", 0)))
        for curve_data in incoming_curves
    }
    inserted = 0
    removed = 0
    for curve in list(action.fcurves):
        key = (curve.data_path, int(curve.array_index))
        if key in incoming:
            continue
        default_value = _anim_splice_pose_curve_default(*key)
        if default_value is None:
            continue
        if not insert_gap:
            removed += _anim_splice_remove_curve_keys_in_range(curve, float(paste_start), float(paste_end))
        for frame in sorted({float(paste_start), float(paste_end)}):
            try:
                point = curve.keyframe_points.insert(frame=frame, value=default_value, options={"FAST"})
            except TypeError:
                point = curve.keyframe_points.insert(frame, default_value)
            point.interpolation = "LINEAR"
            inserted += 1
        curve.update()
    return inserted, removed


def _anim_splice_ensure_fcurve(action, curve_data):
    data_path = curve_data.get("data_path", "")
    array_index = int(curve_data.get("array_index", 0))
    for curve in action.fcurves:
        if curve.data_path == data_path and curve.array_index == array_index:
            return curve
    group = curve_data.get("group", "") or None
    try:
        return action.fcurves.new(data_path=data_path, index=array_index, action_group=group)
    except TypeError:
        return action.fcurves.new(data_path=data_path, index=array_index)


def _anim_splice_remove_curve_keys_in_range(curve, frame_start, frame_end):
    removed = 0
    for key in reversed(curve.keyframe_points):
        if frame_start - 0.0001 <= key.co.x <= frame_end + 0.0001:
            try:
                curve.keyframe_points.remove(key, fast=True)
            except TypeError:
                curve.keyframe_points.remove(key)
            removed += 1
    return removed


def _anim_splice_apply_key_settings(key, key_data, frame, value):
    for attr in ("type", "interpolation", "easing", "handle_left_type", "handle_right_type"):
        if attr in key_data:
            try:
                setattr(key, attr, key_data[attr])
            except Exception:
                pass
    for attr in ("amplitude", "back", "period"):
        if attr in key_data:
            try:
                setattr(key, attr, float(key_data[attr]))
            except Exception:
                pass
    try:
        if "handle_left" in key_data:
            offset = key_data["handle_left"]
            key.handle_left.x = frame + float(offset[0])
            key.handle_left.y = value + float(offset[1])
        if "handle_right" in key_data:
            offset = key_data["handle_right"]
            key.handle_right.x = frame + float(offset[0])
            key.handle_right.y = value + float(offset[1])
    except Exception:
        pass


def _anim_splice_insert_curve_keys(curve, curve_data, paste_start):
    inserted = 0
    for key_data in curve_data.get("keys", ()):
        frame = float(paste_start) + float(key_data.get("frame", 0.0))
        value = float(key_data.get("value", 0.0))
        try:
            key = curve.keyframe_points.insert(frame=frame, value=value, options={"FAST"})
        except TypeError:
            key = curve.keyframe_points.insert(frame, value)
        _anim_splice_apply_key_settings(key, key_data, frame, value)
        inserted += 1
    curve.update()
    return inserted


def _anim_splice_paste_item_to_armature(
    context,
    item,
    armature_obj,
    paste_start,
    insert_gap=False,
    shifted_actions=None,
    reset_missing_pose_curves=False,
):
    suggested_name = "%s_spliced_%s" % (armature_obj.name, item.get("part", "action") or "action")
    action = _anim_splice_ensure_action(armature_obj, suggested_name)
    frame_count = int(item.get("frame_count", 1) or 1)
    source_start = int(item.get("source_start", 0))
    source_end = int(item.get("source_end", source_start))
    paste_end = float(paste_start) + abs(source_end - source_start)

    if insert_gap:
        if shifted_actions is None:
            shifted_actions = set()
        action_id = id(action)
        if action_id not in shifted_actions:
            _anim_splice_shift_action_keys(action, float(paste_start), frame_count)
            shifted_actions.add(action_id)

    inserted = 0
    removed = 0
    if reset_missing_pose_curves:
        reset_inserted, reset_removed = _anim_splice_reset_missing_pose_curves(
            action,
            item.get("curves", ()),
            paste_start,
            paste_end,
            insert_gap,
        )
        inserted += reset_inserted
        removed += reset_removed
    for curve_data in item.get("curves", ()):
        curve = _anim_splice_ensure_fcurve(action, curve_data)
        if not insert_gap:
            removed += _anim_splice_remove_curve_keys_in_range(curve, float(paste_start), paste_end)
        inserted += _anim_splice_insert_curve_keys(curve, curve_data, float(paste_start))

    if armature_obj.animation_data:
        armature_obj.animation_data.action = action
    return inserted, removed, paste_end



def _parse_pose_bone_data_path(data_path):
    match = POSE_BONE_DATA_PATH_RE.match(data_path or "")
    if match:
        return match.group(1), match.group(2)
    custom_match = POSE_BONE_CUSTOM_PROP_DATA_PATH_RE.match(data_path or "")
    if custom_match:
        return custom_match.group(1), custom_match.group(2)
    return None, None


def _action_frame_start(action):
    if not action or not action.fcurves:
        return 0
    return int(min(curve.range()[0] for curve in action.fcurves))


def _action_location_curves(action):
    curves_by_bone = {}
    if not action:
        return curves_by_bone
    for curve in action.fcurves:
        bone_name, prop_name = _parse_pose_bone_data_path(curve.data_path)
        if not bone_name or prop_name != "location" or curve.array_index not in (0, 1, 2):
            continue
        curves_by_bone.setdefault(bone_name, {})[curve.array_index] = curve
    return curves_by_bone


def _copy_action_with_suffix(action, suffix):
    fitted = action.copy()
    suffix = (suffix or "copy").strip("_")
    base = re.sub(r"_(?:fit|feetfix)(?:\.\d+)?$", "", action.name)
    fitted.name = "%s_%s" % (base, suffix)
    return fitted


def _copy_action_for_fit(action):
    return _copy_action_with_suffix(action, "fit")


def _curve_static_value(curve, tolerance=FIT_STATIC_EPSILON):
    if not curve or not curve.keyframe_points:
        return None
    values = [key.co.y for key in curve.keyframe_points]
    base_value = values[0]
    if max(abs(value - base_value) for value in values) > tolerance:
        return None
    return sum(values) / len(values)


def _curve_average_value(curve):
    if not curve or not curve.keyframe_points:
        return None
    values = [key.co.y for key in curve.keyframe_points]
    return sum(values) / len(values)


def _offset_curve_keys(curve, offset):
    changed = 0
    for key in curve.keyframe_points:
        key.co.y += offset
        key.handle_left.y += offset
        key.handle_right.y += offset
        changed += 1
    curve.update()
    return changed


def _matching_sign_value(value, reference_value):
    if abs(value) <= FIT_EPSILON or abs(reference_value) <= FIT_EPSILON:
        return value
    return abs(value) if reference_value > 0.0 else -abs(value)


def _copy_curve_values(target_curve, source_curve):
    if not target_curve or not source_curve or not target_curve.keyframe_points:
        return 0

    changed = 0
    source_keys = source_curve.keyframe_points
    same_layout = len(source_keys) == len(target_curve.keyframe_points)
    if same_layout:
        for target_key, source_key in zip(target_curve.keyframe_points, source_keys):
            if abs(target_key.co.x - source_key.co.x) > FIT_EPSILON:
                same_layout = False
                break

    if same_layout:
        for target_key, source_key in zip(target_curve.keyframe_points, source_keys):
            target_key.co.y = source_key.co.y
            target_key.handle_left.y = source_key.handle_left.y
            target_key.handle_right.y = source_key.handle_right.y
            changed += 1
    else:
        for target_key in target_curve.keyframe_points:
            value = source_curve.evaluate(target_key.co.x)
            delta = value - target_key.co.y
            target_key.co.y += delta
            target_key.handle_left.y += delta
            target_key.handle_right.y += delta
            changed += 1

    target_curve.update()
    return changed


def _find_fit_foot_bones(armature):
    found = []
    for name in FIT_FOOT_BONE_NAMES:
        pose_bone = armature.pose.bones.get(name) if armature.pose else None
        if pose_bone:
            found.append(pose_bone)
    if found:
        return found

    keywords = TOON_BONE_SELECT_GROUPS["feet"]["keywords"]
    for pose_bone in armature.pose.bones:
        lower = pose_bone.name.lower()
        if any(keyword.lower() in lower for keyword in keywords):
            found.append(pose_bone)
    return found


def _rest_bone_world_z(armature, bone_name):
    bone = armature.data.bones.get(bone_name)
    if not bone:
        return None
    return (armature.matrix_world @ bone.matrix_local).to_translation().z


def _pose_bone_world_z(armature, pose_bone):
    return (armature.matrix_world @ pose_bone.matrix).to_translation().z


def _find_fit_floor_mover_bone_names(armature, curves_by_bone):
    movers = [name for name in FIT_FLOOR_MOVER_BONE_NAMES if name in armature.pose.bones]
    if movers:
        return movers
    for name in FIT_ROOT_FALLBACK_BONE_NAMES:
        if name in curves_by_bone or name in armature.pose.bones:
            return [name]
    for name in curves_by_bone.keys():
        lower = name.lower()
        if "hips" in lower or "root" in lower or lower.startswith("joint_"):
            return [name]
    return []


def _offset_location_curve(action, bone_name, axis, offset, frame_start, frame_end, fallback_value):
    data_path = 'pose.bones["%s"].location' % bone_name
    curve = action.fcurves.find(data_path, index=axis)
    if not curve:
        curve = action.fcurves.new(data_path=data_path, index=axis)
        curve.keyframe_points.insert(frame_start, fallback_value)
        if frame_end != frame_start:
            curve.keyframe_points.insert(frame_end, fallback_value)

    changed = 0
    for key in curve.keyframe_points:
        key.co.y += offset
        key.handle_left.y += offset
        key.handle_right.y += offset
        changed += 1
    curve.update()
    return changed


def _offset_existing_location_curve(curve, offset):
    changed = 0
    for key in curve.keyframe_points:
        key.co.y += offset
        key.handle_left.y += offset
        key.handle_right.y += offset
        changed += 1
    curve.update()
    return changed


def _fit_root_mover_baselines_to_current_rig(armature, action):
    curves_by_bone = _action_location_curves(action)
    mover_bones = _find_fit_floor_mover_bone_names(armature, curves_by_bone)
    if not mover_bones:
        return 0, 0

    frame_start = _action_frame_start(action)
    changed_keys = 0
    changed_curves = 0
    for bone_name in mover_bones:
        for curve in curves_by_bone.get(bone_name, {}).values():
            base_value = curve.evaluate(frame_start)
            if abs(base_value) <= FIT_EPSILON:
                continue
            changed_keys += _offset_existing_location_curve(curve, -base_value)
            changed_curves += 1
    return changed_keys, changed_curves


def _floor_fit_leg_action(context, armature, action, strength=1.0):
    foot_bones = _find_fit_foot_bones(armature)
    if not foot_bones:
        return 0.0, 0

    rest_zs = [_rest_bone_world_z(armature, pose_bone.name) for pose_bone in foot_bones]
    rest_zs = [z for z in rest_zs if z is not None]
    if not rest_zs:
        return 0.0, 0
    rest_floor_z = min(rest_zs)

    scene = context.scene
    old_frame = scene.frame_current
    frame_start = _action_frame_start(action)
    frame_end = max(frame_start, _action_frame_end(action))
    lowest_animated_z = None
    try:
        for frame in range(frame_start, frame_end + 1):
            scene.frame_set(frame)
            context.view_layer.update()
            frame_low = min(_pose_bone_world_z(armature, pose_bone) for pose_bone in foot_bones)
            lowest_animated_z = frame_low if lowest_animated_z is None else min(lowest_animated_z, frame_low)
    finally:
        scene.frame_set(old_frame)
        context.view_layer.update()

    if lowest_animated_z is None:
        return 0.0, 0

    offset = (rest_floor_z - lowest_animated_z) * max(0.0, min(float(strength), 2.0))
    if abs(offset) <= FIT_EPSILON:
        return 0.0, 0

    curves_by_bone = _action_location_curves(action)
    mover_bones = _find_fit_floor_mover_bone_names(armature, curves_by_bone)
    if not mover_bones:
        return 0.0, 0

    changed = 0
    for bone_name in mover_bones:
        changed += _offset_location_curve(action, bone_name, 2, offset, frame_start, frame_end, 0.0)
    return offset, changed


def _leg_armatures_with_actions(context):
    leg_armatures = [
        obj for obj in _managed_body_objects(context)
        if obj.type == "ARMATURE" and obj.get("toon_part") == "legs" and obj.animation_data and obj.animation_data.action
    ]
    if not leg_armatures:
        leg_armatures = [
            obj for obj in _selectable_toon_armatures(context)
            if obj.get("toon_part") == "legs" and obj.animation_data and obj.animation_data.action
        ]
    return leg_armatures


def _find_reference_leg_animation_file(context):
    settings = context.scene.toon_anim_settings
    explicit_path = _clean_dir(getattr(settings, "fit_reference_anim_file", ""))
    if explicit_path:
        if not os.path.isfile(explicit_path):
            raise RuntimeError("Reference Legs Anim does not exist: %s" % explicit_path)
        return explicit_path

    folder = _clean_dir(getattr(settings, "custom_anim_folder", ""))
    anim_name = (getattr(settings, "custom_anim_name", "") or "").strip()
    if not folder or not anim_name or not os.path.isdir(folder):
        return ""

    matches = []
    for dirpath, _dirs, files in os.walk(folder):
        for filename in files:
            if not filename.lower().endswith((".egg", ".egg.pz", ".bam")):
                continue
            try:
                meta = _infer_custom_anim_metadata(os.path.join(dirpath, filename), "auto")
            except Exception:
                continue
            if meta["part"] != "legs" or meta["name"].lower() != anim_name.lower():
                continue
            if meta["body"] == "dgl" and meta["bottom"] == "shorts":
                matches.append(meta["filepath"])

    if not matches:
        return ""
    return sorted(matches, key=lambda path: (_asset_path_rank(path), path.lower()))[0]


def _remove_temporary_actions(actions):
    for action in actions:
        if not action or action.users:
            continue
        try:
            bpy.data.actions.remove(action)
        except Exception:
            pass


def _repair_static_foot_offsets_from_reference(target_action, reference_action):
    target_curves_by_bone = _action_location_curves(target_action)
    reference_curves_by_bone = _action_location_curves(reference_action)
    changed_bones = set()
    changed_curves = 0
    changed_keys = 0

    for bone_name in FIT_REFERENCE_FOOT_OFFSET_BONES:
        target_curves = target_curves_by_bone.get(bone_name, {})
        reference_curves = reference_curves_by_bone.get(bone_name, {})
        for axis in (0, 1, 2):
            target_curve = target_curves.get(axis)
            reference_curve = reference_curves.get(axis)
            if not target_curve or not reference_curve:
                continue
            target_value = _curve_static_value(target_curve)
            reference_value = _curve_static_value(reference_curve)
            if target_value is None or reference_value is None:
                continue
            fixed_value = _matching_sign_value(target_value, reference_value)
            offset = fixed_value - target_value
            if abs(offset) <= FIT_STATIC_EPSILON:
                continue
            changed_keys += _offset_curve_keys(target_curve, offset)
            changed_curves += 1
            changed_bones.add(bone_name)

    return sorted(changed_bones), changed_curves, changed_keys


def _mirrored_foot_offset_corrections(action):
    curves_by_bone = _action_location_curves(action)
    corrections = []
    changed_bones = set()

    for left_bone, right_bone in FIT_AUTO_FOOT_OFFSET_BONE_PAIRS:
        left_curve = curves_by_bone.get(left_bone, {}).get(FIT_AUTO_FOOT_OFFSET_AXIS)
        right_curve = curves_by_bone.get(right_bone, {}).get(FIT_AUTO_FOOT_OFFSET_AXIS)
        left_value = _curve_static_value(left_curve)
        right_value = _curve_static_value(right_curve)
        if left_value is None or right_value is None:
            continue
        biggest = max(abs(left_value), abs(right_value))
        if biggest < FIT_AUTO_FOOT_MIN_OFFSET:
            continue
        if left_value * right_value >= 0.0:
            continue
        relative_delta = abs(abs(left_value) - abs(right_value)) / biggest
        if relative_delta > FIT_AUTO_FOOT_MAGNITUDE_TOLERANCE:
            continue

        fixed_value = _matching_sign_value(right_value, left_value)
        offset = fixed_value - right_value
        if abs(offset) <= FIT_STATIC_EPSILON:
            continue
        corrections.append((right_bone, FIT_AUTO_FOOT_OFFSET_AXIS, offset))
        changed_bones.add(right_bone)

    return corrections, sorted(changed_bones)


def _needs_right_hip_y_repair(action):
    curves_by_bone = _action_location_curves(action)
    left_curve = curves_by_bone.get("def_left_hip", {}).get(FIT_AUTO_HIP_Y_AXIS)
    right_curve = curves_by_bone.get("def_right_hip", {}).get(FIT_AUTO_HIP_Y_AXIS)
    left_avg = _curve_average_value(left_curve)
    right_avg = _curve_average_value(right_curve)
    if left_avg is None or right_avg is None:
        return False
    return (left_avg - right_avg) > FIT_AUTO_HIP_MOTION_DIFF_THRESHOLD


def _repair_right_hip_y_from_left(action):
    curves_by_bone = _action_location_curves(action)
    left_curve = curves_by_bone.get("def_left_hip", {}).get(FIT_AUTO_HIP_Y_AXIS)
    right_curve = curves_by_bone.get("def_right_hip", {}).get(FIT_AUTO_HIP_Y_AXIS)
    if not _needs_right_hip_y_repair(action):
        return [], 0, 0
    changed_keys = _copy_curve_values(right_curve, left_curve)
    if not changed_keys:
        return [], 0, 0
    return ["def_right_hip"], 1, changed_keys


def _is_small_or_medium_leg_armature(armature):
    body = armature.get("toon_body", "") if armature else ""
    if body in ("dgs", "dgm"):
        return True
    if body == "dgl":
        return False
    settings = bpy.context.scene.toon_anim_settings if hasattr(bpy.context.scene, "toon_anim_settings") else None
    return bool(settings and getattr(settings, "leg_style", "m") in ("s", "m"))


def _hip_position_repair_signature(context, armature):
    settings = context.scene.toon_anim_settings
    body = armature.get("toon_body", "") if armature else ""
    leg_style = getattr(settings, "leg_style", "")
    side_nudge = max(0.0, min(float(getattr(settings, "fit_hip_side_nudge", 0.0)), 0.5))
    balance_strength = max(0.0, min(float(getattr(settings, "fit_hip_height_balance", 1.0)), 1.0))
    return "%s:%s:%.4f:%.4f" % (body, leg_style, side_nudge, balance_strength)


def _needs_hip_position_repair(context, armature, action, force=False):
    if not _is_small_or_medium_leg_armature(armature):
        return False
    if not force and action.get(FIT_AUTO_HIP_REPAIR_SIGNATURE_PROP) == _hip_position_repair_signature(context, armature):
        return False

    settings = context.scene.toon_anim_settings
    side_nudge = max(0.0, min(float(getattr(settings, "fit_hip_side_nudge", 0.0)), 0.5))
    if side_nudge > FIT_EPSILON:
        return True

    balance_strength = max(0.0, min(float(getattr(settings, "fit_hip_height_balance", 1.0)), 1.0))
    if balance_strength <= FIT_EPSILON:
        return False

    curves_by_bone = _action_location_curves(action)
    left_curve = curves_by_bone.get("def_left_hip", {}).get(FIT_AUTO_HIP_HEIGHT_AXIS)
    right_curve = curves_by_bone.get("def_right_hip", {}).get(FIT_AUTO_HIP_HEIGHT_AXIS)
    left_avg = _curve_average_value(left_curve)
    right_avg = _curve_average_value(right_curve)
    return left_avg is not None and right_avg is not None and (right_avg - left_avg) > FIT_AUTO_HIP_HEIGHT_DIFF_THRESHOLD


def _repair_hip_position_nudges(context, armature, action, force=False):
    if not _is_small_or_medium_leg_armature(armature):
        return [], 0, 0
    if not force and action.get(FIT_AUTO_HIP_REPAIR_SIGNATURE_PROP) == _hip_position_repair_signature(context, armature):
        return [], 0, 0

    settings = context.scene.toon_anim_settings
    curves_by_bone = _action_location_curves(action)
    corrections = []
    repaired_bones = set()

    side_nudge = max(0.0, min(float(getattr(settings, "fit_hip_side_nudge", 0.0)), 0.5))
    if side_nudge > FIT_EPSILON:
        corrections.append(("def_left_hip", FIT_AUTO_HIP_SIDE_AXIS, -side_nudge))
        corrections.append(("def_right_hip", FIT_AUTO_HIP_SIDE_AXIS, side_nudge))
        repaired_bones.update(("def_left_hip", "def_right_hip"))

    balance_strength = max(0.0, min(float(getattr(settings, "fit_hip_height_balance", 1.0)), 1.0))
    if balance_strength > FIT_EPSILON:
        left_curve = curves_by_bone.get("def_left_hip", {}).get(FIT_AUTO_HIP_HEIGHT_AXIS)
        right_curve = curves_by_bone.get("def_right_hip", {}).get(FIT_AUTO_HIP_HEIGHT_AXIS)
        left_avg = _curve_average_value(left_curve)
        right_avg = _curve_average_value(right_curve)
        if left_avg is not None and right_avg is not None:
            height_delta = right_avg - left_avg
            if height_delta > FIT_AUTO_HIP_HEIGHT_DIFF_THRESHOLD:
                offset = height_delta * 0.5 * balance_strength
                corrections.append(("def_left_hip", FIT_AUTO_HIP_HEIGHT_AXIS, offset))
                corrections.append(("def_right_hip", FIT_AUTO_HIP_HEIGHT_AXIS, -offset))
                repaired_bones.update(("def_left_hip", "def_right_hip"))

    changed_curves, changed_keys = _apply_action_location_offsets(action, corrections)
    if changed_keys:
        action[FIT_AUTO_HIP_REPAIR_SIGNATURE_PROP] = _hip_position_repair_signature(context, armature)
    return sorted(repaired_bones), changed_curves, changed_keys


def _apply_action_location_offsets(action, corrections):
    curves_by_bone = _action_location_curves(action)
    changed_curves = 0
    changed_keys = 0
    for bone_name, axis, offset in corrections:
        curve = curves_by_bone.get(bone_name, {}).get(axis)
        if not curve:
            continue
        changed_keys += _offset_curve_keys(curve, offset)
        changed_curves += 1
    return changed_curves, changed_keys


def _auto_repair_leg_action_feet(context, armature, duplicate=False, force=False):
    settings = context.scene.toon_anim_settings
    if not force and not getattr(settings, "fit_auto_repair_feet", True):
        return None, [], 0, 0
    if not armature or armature.type != "ARMATURE" or armature.get("toon_part") != "legs":
        return None, [], 0, 0
    action = armature.animation_data.action if armature.animation_data else None
    if not action:
        return None, [], 0, 0

    needs_hip_repair = _needs_right_hip_y_repair(action)
    needs_hip_position = _needs_hip_position_repair(context, armature, action, force=force)
    corrections, changed_bones = _mirrored_foot_offset_corrections(action)
    if not needs_hip_repair and not needs_hip_position and not corrections:
        return action, [], 0, 0

    if duplicate:
        action = _copy_action_with_suffix(action, "feetfix")
        _bind_action(armature, action)
        needs_hip_repair = _needs_right_hip_y_repair(action)
        needs_hip_position = _needs_hip_position_repair(context, armature, action, force=force)
        corrections, changed_bones = _mirrored_foot_offset_corrections(action)

    repaired_bones = set(changed_bones)
    changed_curves = 0
    changed_keys = 0
    if needs_hip_repair:
        hip_bones, hip_curves, hip_keys = _repair_right_hip_y_from_left(action)
        repaired_bones.update(hip_bones)
        changed_curves += hip_curves
        changed_keys += hip_keys

    if needs_hip_position:
        hip_bones, hip_curves, hip_keys = _repair_hip_position_nudges(context, armature, action, force=force)
        repaired_bones.update(hip_bones)
        changed_curves += hip_curves
        changed_keys += hip_keys

    foot_curves, foot_keys = _apply_action_location_offsets(action, corrections)
    changed_curves += foot_curves
    changed_keys += foot_keys
    return action, sorted(repaired_bones), changed_curves, changed_keys


def _repair_current_toon_feet_from_reference(context):
    settings = context.scene.toon_anim_settings
    leg_armatures = _leg_armatures_with_actions(context)
    if not leg_armatures:
        raise RuntimeError("No active legs action found. Load or preserve an animation first.")

    reference_file = _find_reference_leg_animation_file(context)
    if not reference_file:
        raise RuntimeError(
            "Set Reference Legs Anim to the good large/long legs animation, or set Custom Anim Folder and Custom Anim Name "
            "so it can auto-find the large shorts legs file."
        )

    duplicate = bool(getattr(settings, "fit_duplicate_actions", True))
    total_keys = 0
    total_curves = 0
    repaired_parts = []
    repaired_bones = set()

    for armature in sorted(leg_armatures, key=lambda obj: obj.name):
        target_action = armature.animation_data.action if armature.animation_data else None
        if not target_action:
            continue
        if duplicate:
            target_action = _copy_action_with_suffix(target_action, "feetfix")
            _bind_action(armature, target_action)

        reference_actions = []
        try:
            reference_egg = _ensure_egg(settings, reference_file)
            actions, bundle_actions, _messages = _build_animation_actions_for_armature(reference_egg, armature)
            reference_actions = actions
            reference_action = _choose_action_for_armature(actions, bundle_actions, armature)
            if not reference_action:
                raise RuntimeError("No reference action was created from %s" % reference_file)

            changed_bones, changed_curves, changed_keys = _repair_static_foot_offsets_from_reference(
                target_action,
                reference_action,
            )
        finally:
            _remove_temporary_actions(reference_actions)

        if changed_keys:
            total_keys += changed_keys
            total_curves += changed_curves
            repaired_parts.append("legs")
            repaired_bones.update(changed_bones)

    if not repaired_parts:
        raise RuntimeError("The lower-leg and foot offsets already match the reference, or no static foot offset curves were found.")

    context.view_layer.update()
    return repaired_parts, sorted(repaired_bones), total_curves, total_keys, reference_file


def _fit_current_toon_animation_to_model(context):
    settings = context.scene.toon_anim_settings
    leg_armatures = _leg_armatures_with_actions(context)
    if not leg_armatures:
        raise RuntimeError("No active legs action found. Load or preserve an animation first.")

    fitted_parts = []
    total_keys = 0
    total_curves = 0
    floor_offsets = []
    duplicate = bool(getattr(settings, "fit_duplicate_actions", True))
    fit_strength = float(getattr(settings, "fit_motion_scale", 1.0))
    floor_fit = bool(getattr(settings, "fit_feet_to_floor", True))
    if not floor_fit:
        raise RuntimeError("Feet to Floor is off. Turn it on to run the safe fitter.")

    for armature in sorted(leg_armatures, key=lambda obj: obj.name):
        action = armature.animation_data.action if armature.animation_data else None
        if not action:
            continue
        if duplicate:
            action = _copy_action_for_fit(action)
            _bind_action(armature, action)
        baseline_keys, baseline_curves = _fit_root_mover_baselines_to_current_rig(armature, action)
        offset, floor_keys = _floor_fit_leg_action(context, armature, action, fit_strength)
        if baseline_keys or floor_keys:
            total_keys += baseline_keys + floor_keys
            floor_curves = len(_find_fit_floor_mover_bone_names(armature, _action_location_curves(action))) if floor_keys else 0
            total_curves += baseline_curves + floor_curves
            if floor_keys:
                floor_offsets.append(offset)
            fitted_parts.append("legs")

    if not fitted_parts:
        raise RuntimeError("The legs action already appears fitted, or no leg root movers were found.")

    context.view_layer.update()
    return fitted_parts, total_curves, total_keys, floor_offsets


def _has_imported_body_objects(context):
    return bool(_managed_body_objects(context))


def _bone_group_enum_items(self=None, context=None):
    return [
        (key, data["label"], data["description"])
        for key, data in TOON_BONE_SELECT_GROUPS.items()
    ]


def _selectable_toon_armatures(context):
    managed = [obj for obj in _managed_body_objects(context) if obj.type == "ARMATURE"]
    if managed:
        return sorted(managed, key=lambda obj: obj.name)

    selected = [obj for obj in context.selected_objects if obj.type == "ARMATURE"]
    if selected:
        return sorted(selected, key=lambda obj: obj.name)

    return sorted([obj for obj in context.scene.objects if obj.type == "ARMATURE"], key=lambda obj: obj.name)


def _bone_matches_group(armature_obj, bone, group):
    data = TOON_BONE_SELECT_GROUPS[group]
    parts = data.get("parts", ())
    keywords = data.get("keywords", ())
    part = armature_obj.get("toon_part", "")

    if parts and part not in parts:
        return False
    if not keywords:
        return True

    name = bone.name.lower()
    return any(keyword.lower() in name for keyword in keywords)


def _set_object_mode_safely(mode):
    try:
        bpy.ops.object.mode_set(mode=mode)
        return True
    except Exception:
        return False


def _deselect_all_objects(context):
    """Deselect objects without using bpy.ops.object.select_all.

    bpy.ops.object.select_all can fail when this addon is run from Pose Mode
    or from a UI region whose context is not considered an Object context.
    Direct object selection is safe here and works for our export setup.
    """
    for obj in context.scene.objects:
        try:
            obj.select_set(False)
        except Exception:
            pass
    try:
        context.view_layer.objects.active = None
    except Exception:
        pass


def _select_toon_bone_group(context, group, extend=False):
    if group not in TOON_BONE_SELECT_GROUPS:
        raise RuntimeError("Unknown Toon bone group: %s" % group)

    armatures = _selectable_toon_armatures(context)
    if not armatures:
        raise RuntimeError("No Toon armatures found. Import a full Toon model first.")

    if context.mode != "OBJECT":
        _set_object_mode_safely("OBJECT")

    if not extend:
        _deselect_all_objects(context)
    for armature in armatures:
        armature.select_set(True)
    context.view_layer.objects.active = armatures[0]
    _set_object_mode_safely("POSE")

    if not extend:
        for armature in armatures:
            for bone in armature.data.bones:
                bone.select = False
                try:
                    bone.select_head = False
                    bone.select_tail = False
                except Exception:
                    pass

    selected = 0
    active_bone = None
    active_armature = None
    for armature in armatures:
        matched_for_armature = []
        for bone in armature.data.bones:
            if not _bone_matches_group(armature, bone, group):
                continue
            bone.select = True
            try:
                bone.select_head = True
                bone.select_tail = True
            except Exception:
                pass
            matched_for_armature.append(bone)
            selected += 1
        if matched_for_armature and active_bone is None:
            active_armature = armature
            active_bone = matched_for_armature[0]

    if active_armature and active_bone:
        context.view_layer.objects.active = active_armature
        active_armature.data.bones.active = active_bone
        _set_object_mode_safely("POSE")

    if selected == 0:
        data = TOON_BONE_SELECT_GROUPS[group]
        raise RuntimeError("No bones matched %s. Edit TOON_BONE_SELECT_GROUPS keywords for this rig." % data["label"])

    return selected, len(armatures)


def _find_tall_toon_control_rig(context):
    rigs = [
        obj
        for obj in context.scene.objects
        if obj.type == "ARMATURE" and bool(obj.get(TALL_TOON_RIG_TAG))
    ]
    if not rigs:
        return None
    exact = [obj for obj in rigs if obj.name == TALL_TOON_RIG_NAME]
    return exact[0] if exact else sorted(rigs, key=lambda obj: obj.name)[-1]


def _tall_toon_part_armatures(context, require_head=True):
    by_part = {}
    candidates = [obj for obj in _managed_body_objects(context) if obj.type == "ARMATURE"]
    if not candidates:
        candidates = [
            obj
            for obj in context.scene.objects
            if obj.type == "ARMATURE" and obj.get("toon_part", "") in PARTS
        ]
    for part in PARTS:
        matches = [obj for obj in candidates if obj.get("toon_part", "") == part]
        if matches:
            by_part[part] = sorted(matches, key=lambda obj: obj.name)[-1]

    needed_parts = ("legs", "torso", "head") if require_head else ("legs", "torso")
    missing_parts = [part for part in needed_parts if part not in by_part]
    if missing_parts:
        raise RuntimeError(
            "Import and assemble a full Toon before building controls. Missing: %s."
            % ", ".join(missing_parts)
        )

    for part, bone_names in TALL_TOON_RIG_REQUIRED_BONES.items():
        armature = by_part.get(part)
        missing = [name for name in bone_names if name not in armature.data.bones]
        if missing:
            raise RuntimeError(
                "%s is not the supported tall Toon %s rig; missing %s."
                % (armature.name, part, ", ".join(missing))
            )

    legs = by_part["legs"]
    torso = by_part["torso"]
    leg_identity = " ".join(
        str(value).lower()
        for value in (legs.name, legs.get("toon_bundle", ""), legs.get("toon_body", ""))
    )
    torso_identity = " ".join(
        str(value).lower()
        for value in (torso.name, torso.get("toon_bundle", ""), torso.get("toon_body", ""))
    )
    legs_look_tall = "dog-legs-l" in leg_identity or "dgl" in leg_identity
    torso_looks_tall = "dog-torso-l" in torso_identity or "dgl" in torso_identity
    if not (legs_look_tall and torso_looks_tall):
        settings = context.scene.toon_anim_settings
        if getattr(settings, "leg_style", "") != "l" or not str(getattr(settings, "torso_style", "")).startswith("l"):
            raise RuntimeError(
                "Tall Toon Controls only supports large/tall legs with a large/tall torso. "
                "Choose Legs: Large and Body/Torso: Large, then import the full model."
            )
    return by_part


def _tall_world_pose_matrix(armature, bone_name):
    return armature.matrix_world @ armature.pose.bones[bone_name].matrix


def _tall_world_pose_head(armature, bone_name):
    return _tall_world_pose_matrix(armature, bone_name).translation.copy()


def _tall_rig_layer_mask(index):
    return tuple(layer == index for layer in range(32))


def _tall_rig_activate_object(obj, mode="OBJECT"):
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass
    for scene_obj in bpy.context.scene.objects:
        try:
            scene_obj.select_set(False)
        except Exception:
            pass
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    if mode != "OBJECT":
        bpy.ops.object.mode_set(mode=mode)


def _tall_add_edit_bone(edit_bones, name, head, tail, roll_vector=None, parent=None, connected=False, layer=None):
    bone = edit_bones.new(name)
    bone.head = Vector(head)
    bone.tail = Vector(tail)
    if (bone.tail - bone.head).length < 0.00001:
        bone.tail = bone.head + Vector((0.0, 0.1, 0.0))
    if roll_vector is not None:
        roll_vector = Vector(roll_vector)
        if roll_vector.length > 0.000001:
            bone.align_roll(roll_vector.normalized())
    bone.parent = parent
    bone.use_connect = bool(parent and connected)
    if layer is not None:
        bone.layers = _tall_rig_layer_mask(layer)
    return bone


def _tall_add_edit_bone_from_matrix(
    edit_bones,
    name,
    matrix,
    length=0.3,
    parent=None,
    connected=False,
    layer=None,
):
    matrix = matrix.copy()
    head = matrix.translation
    basis = matrix.to_3x3()
    y_axis = basis.col[1]
    z_axis = basis.col[2]
    if y_axis.length < 0.000001:
        y_axis = Vector((0.0, 1.0, 0.0))
    if z_axis.length < 0.000001:
        z_axis = Vector((0.0, 0.0, 1.0))
    return _tall_add_edit_bone(
        edit_bones,
        name,
        head,
        head + y_axis.normalized() * max(float(length), 0.05),
        z_axis,
        parent=parent,
        connected=connected,
        layer=layer,
    )


def _tall_chain_geometry(root, joint, tip, fallback_bend):
    root = Vector(root)
    joint = Vector(joint)
    tip = Vector(tip)
    upper = joint - root
    lower = tip - joint
    if upper.length < 0.0001 or lower.length < 0.0001:
        raise RuntimeError("A tall Toon limb contains a zero-length joint span.")

    plane_normal = upper.cross(lower)
    if plane_normal.length < 0.00001:
        fallback = Vector(fallback_bend)
        plane_normal = upper.cross(fallback)
        if plane_normal.length < 0.00001:
            plane_normal = upper.cross(Vector((0.0, 0.0, 1.0)))
        if plane_normal.length < 0.00001:
            plane_normal = Vector((1.0, 0.0, 0.0))
    plane_normal.normalize()

    root_to_tip = tip - root
    projected = root + root_to_tip * (
        (joint - root).dot(root_to_tip) / max(root_to_tip.length_squared, 0.00000001)
    )
    bend = joint - projected
    if bend.length < 0.00001:
        bend = Vector(fallback_bend)
        bend -= root_to_tip.normalized() * bend.dot(root_to_tip.normalized())
    if bend.length < 0.00001:
        bend = plane_normal.cross(root_to_tip)
    bend.normalize()
    pole = joint + bend * max(upper.length, lower.length) * 1.5
    return plane_normal, pole


def _tall_rig_driver_map(parts, full_coverage=None):
    legs = parts["legs"]
    torso = parts["torso"]
    mapping = {
        "legs": {
            "joint_hips": "CTRL_hips",
            "def_left_hip": "MCH_thigh.L",
            "def_left_knee": "MCH_shin.L",
            "def_left_ankle": "MCH_foot.L",
            "def_left_ball": "CTRL_toe.L",
            "def_right_hip": "MCH_thigh.R",
            "def_right_knee": "MCH_shin.R",
            "def_right_ankle": "MCH_foot.R",
            "def_right_ball": "CTRL_toe.R",
        },
        "torso": {
            "root": "CTRL_body",
            "def_spineB": "CTRL_spine",
            "def_cageA": "CTRL_chest",
            "def_neck": "CTRL_neck",
            "def_head": "CTRL_head",
            "def_left_shoulder": "MCH_arm.L",
            "def_left_elbow": "MCH_forearm.L",
            "def_left_forearm": "MCH_forearm.L",
            "def_left_neg_wrist": "MCH_hand.L",
            "def_left_wrist": "MCH_hand.L",
            "def_left_palm": "MCH_hand.L",
            "def_left_sleeve_long": "MCH_arm.L",
            "def_left_sleeve_short": "MCH_arm.L",
            "def_right_shoulder": "MCH_arm.R",
            "def_right_elbow": "MCH_forearm.R",
            "def_right_forearm": "MCH_forearm.R",
            "def_right_neg_wrist": "MCH_hand.R",
            "def_right_wrist": "MCH_hand.R",
            "def_right_palm": "MCH_hand.R",
            "def_right_sleeve_long": "MCH_arm.R",
            "def_right_sleeve_short": "MCH_arm.R",
        },
    }
    for name in ("joint_nameTag", "joint_shadow"):
        if name in legs.data.bones:
            mapping["legs"][name] = "CTRL_master"
    if "def_joint_attachFlower" in torso.data.bones:
        mapping["torso"]["def_joint_attachFlower"] = "CTRL_chest"
    for side, suffix in (("left", "L"), ("right", "R")):
        for piece in ("top", "bottom"):
            name = "def_%s_pant_%s" % (side, piece)
            if name in torso.data.bones:
                mapping["torso"][name] = "MCH_thigh.%s" % suffix

    if full_coverage is None:
        rig = _find_tall_toon_control_rig(bpy.context) if getattr(bpy, "context", None) else None
        full_coverage = bool(rig and rig.get(TALL_TOON_RIG_FULL_COVERAGE_PROP))
    if full_coverage:
        mapping.setdefault("head", {})
        for part, armature in parts.items():
            part_mapping = mapping.setdefault(part, {})
            for bone in armature.data.bones:
                if bone.name in part_mapping:
                    continue
                lower_name = bone.name.lower()
                if part == "head":
                    mechanism = "CTRL_head"
                elif part == "legs":
                    mechanism = "CTRL_master"
                elif "left" in lower_name and any(
                    token in lower_name for token in ("hold", "mid", "thumb", "finger", "palm", "wrist")
                ):
                    mechanism = "MCH_hand.L"
                elif "right" in lower_name and any(
                    token in lower_name for token in ("hold", "mid", "thumb", "finger", "palm", "wrist")
                ):
                    mechanism = "MCH_hand.R"
                elif "head" in lower_name:
                    mechanism = "CTRL_head"
                elif "neck" in lower_name:
                    mechanism = "CTRL_neck"
                else:
                    mechanism = "CTRL_body"
                part_mapping[bone.name] = mechanism
    return mapping


def _tall_rig_remove_constraints(armature):
    removed = 0
    if not armature or armature.type != "ARMATURE":
        return removed
    for pose_bone in armature.pose.bones:
        for constraint in list(pose_bone.constraints):
            if constraint.name.startswith(TALL_TOON_RIG_CONSTRAINT_PREFIX):
                pose_bone.constraints.remove(constraint)
                removed += 1
    return removed


def _tall_rig_has_live_output_constraints(context):
    for obj in context.scene.objects:
        if obj.type != "ARMATURE" or bool(obj.get(TALL_TOON_RIG_TAG)):
            continue
        for pose_bone in obj.pose.bones:
            for constraint in pose_bone.constraints:
                if (
                    constraint.name.startswith(TALL_TOON_RIG_CONSTRAINT_PREFIX + "COPY_")
                    and not constraint.mute
                ):
                    return True
    return False


def _remove_tall_toon_control_rig(context):
    rig = _find_tall_toon_control_rig(context)
    removed_constraints = 0
    for obj in context.scene.objects:
        if obj.type == "ARMATURE" and not bool(obj.get(TALL_TOON_RIG_TAG)):
            removed_constraints += _tall_rig_remove_constraints(obj)
            if obj.get("toon_tall_internal_output"):
                obj.hide_select = False
                try:
                    del obj["toon_tall_internal_output"]
                except Exception:
                    pass
    removed_rig = False
    if rig and rig.name in bpy.data.objects:
        if context.object == rig and context.mode != "OBJECT":
            _set_object_mode_safely("OBJECT")
        data = rig.data
        bpy.data.objects.remove(rig, do_unlink=True)
        if data and data.users == 0:
            bpy.data.armatures.remove(data)
        removed_rig = True
    context.view_layer.update()
    return removed_rig, removed_constraints


def _tall_rig_configure_control_pose_bones(rig):
    groups = {}
    for name, color in (
        ("Body", "THEME03"),
        ("Left", "THEME04"),
        ("Right", "THEME01"),
        ("Head", "THEME05"),
    ):
        group = rig.pose.bone_groups.new(name=name)
        group.color_set = color
        groups[name] = group

    for name in TALL_TOON_RIG_CONTROL_NAMES:
        pose_bone = rig.pose.bones.get(name)
        if not pose_bone:
            continue
        pose_bone.rotation_mode = "XYZ"
        pose_bone.lock_scale = (True, True, True)
        if name in ("CTRL_spine", "CTRL_chest", "CTRL_neck", "CTRL_head", "CTRL_toe.L", "CTRL_toe.R"):
            pose_bone.lock_location = (True, True, True)
        if "pole" in name:
            pose_bone.lock_rotation = (True, True, True)
        if name.endswith(".L"):
            pose_bone.bone_group = groups["Left"]
        elif name.endswith(".R"):
            pose_bone.bone_group = groups["Right"]
        elif name in ("CTRL_neck", "CTRL_head"):
            pose_bone.bone_group = groups["Head"]
        else:
            pose_bone.bone_group = groups["Body"]

    for name in ("MCH_arm.L", "MCH_forearm.L", "MCH_arm.R", "MCH_forearm.R", "MCH_thigh.L", "MCH_shin.L", "MCH_thigh.R", "MCH_shin.R"):
        pose_bone = rig.pose.bones.get(name)
        if pose_bone:
            pose_bone.ik_stretch = 0.0


def _tall_rig_configure_elbow_bend_property(rig, side):
    pole_name = "CTRL_elbow_pole.%s" % side
    pole = rig.pose.bones.get(pole_name)
    if not pole:
        raise RuntimeError("Tall Toon elbow pole is missing: %s" % pole_name)
    try:
        current = float(pole.get(TALL_TOON_ELBOW_BEND_PROP, 0.0))
    except Exception:
        current = 0.0
    pole[TALL_TOON_ELBOW_BEND_PROP] = min(max(current, 0.0), 1.0)
    try:
        metadata = dict(pole.get("_RNA_UI", {}))
    except Exception:
        metadata = {}
    metadata[TALL_TOON_ELBOW_BEND_PROP] = {
        "min": 0.0,
        "max": 1.0,
        "soft_min": 0.0,
        "soft_max": 1.0,
        "description": "Pull the solved wrist toward the shoulder to add elbow bend without stretching",
    }
    pole["_RNA_UI"] = metadata
    return pole


def _tall_rig_configure_elbow_bend_target(rig, side):
    target_name = "MCH_hand_target.%s" % side
    anchor_name = "MCH_shoulder_anchor.%s" % side
    hand_name = "CTRL_hand_ik.%s" % side
    forearm_name = "MCH_forearm.%s" % side
    required = (target_name, anchor_name, hand_name, forearm_name)
    missing = [name for name in required if name not in rig.pose.bones]
    if missing:
        raise RuntimeError("Tall Toon elbow-bend setup is missing bone(s): %s" % ", ".join(missing))

    pole = _tall_rig_configure_elbow_bend_property(rig, side)
    target = rig.pose.bones[target_name]
    goal_constraint_name = TALL_TOON_RIG_CONSTRAINT_PREFIX + "ELBOW_BEND_GOAL_" + side
    distance_constraint_name = TALL_TOON_RIG_CONSTRAINT_PREFIX + "ELBOW_BEND_DISTANCE_" + side
    for constraint_name in (goal_constraint_name, distance_constraint_name):
        constraint = target.constraints.get(constraint_name)
        if constraint:
            if constraint_name == distance_constraint_name:
                try:
                    constraint.driver_remove("distance")
                except Exception:
                    pass
            target.constraints.remove(constraint)

    copy_goal = target.constraints.new("COPY_TRANSFORMS")
    copy_goal.name = goal_constraint_name
    copy_goal.target = rig
    copy_goal.subtarget = hand_name
    copy_goal.target_space = "WORLD"
    copy_goal.owner_space = "WORLD"
    copy_goal.mix_mode = "REPLACE"
    copy_goal.influence = 1.0

    upper_length = float(rig.data.bones["MCH_arm.%s" % side].length)
    lower_length = float(rig.data.bones[forearm_name].length)
    maximum_reach = upper_length + lower_length
    minimum_reach = abs(upper_length - lower_length)
    margin = max(maximum_reach * 0.0001, 0.00001)
    low = minimum_reach + margin
    high = maximum_reach - margin

    distance_limit = target.constraints.new("LIMIT_DISTANCE")
    distance_limit.name = distance_constraint_name
    distance_limit.target = rig
    distance_limit.subtarget = anchor_name
    distance_limit.head_tail = 0.0
    distance_limit.limit_mode = "LIMITDIST_INSIDE"
    distance_limit.owner_space = "WORLD"
    distance_limit.target_space = "WORLD"
    distance_driver = distance_limit.driver_add("distance")
    distance_driver.driver.type = "SCRIPTED"
    goal = distance_driver.driver.variables.new()
    goal.name = "goal"
    goal.type = "LOC_DIFF"
    goal.targets[0].id = rig
    goal.targets[0].bone_target = hand_name
    goal.targets[0].transform_space = "WORLD_SPACE"
    goal.targets[1].id = rig
    goal.targets[1].bone_target = anchor_name
    goal.targets[1].transform_space = "WORLD_SPACE"
    bend = distance_driver.driver.variables.new()
    bend.name = "bend"
    bend.type = "SINGLE_PROP"
    bend.targets[0].id = rig
    bend.targets[0].data_path = 'pose.bones["%s"]["%s"]' % (
        pole.name,
        TALL_TOON_ELBOW_BEND_PROP,
    )
    distance_driver.driver.expression = (
        "max(%.9f,min(goal,%.9f)-min(max(bend,0),1)*min(max(bend,0),1)*%.9f*(min(goal,%.9f)-%.9f))"
        % (low, high, TALL_TOON_ELBOW_BEND_FOLD_FRACTION, high, low)
    )

    forearm = rig.pose.bones[forearm_name]
    ik_name = TALL_TOON_RIG_CONSTRAINT_PREFIX + "IK_ARM_" + side
    arm_ik = forearm.constraints.get(ik_name)
    if arm_ik and arm_ik.type != "IK":
        forearm.constraints.remove(arm_ik)
        arm_ik = None
    if not arm_ik:
        arm_ik = forearm.constraints.new("IK")
        arm_ik.name = ik_name
    arm_ik.target = rig
    arm_ik.subtarget = target_name
    arm_ik.pole_target = rig
    arm_ik.pole_subtarget = pole.name
    arm_ik.chain_count = 2
    arm_ik.use_stretch = False
    arm_ik.pole_angle = 0.0
    return target, pole


def _tall_rig_insert_control_keys(rig, frame, selected_only=False):
    if not rig.animation_data:
        rig.animation_data_create()
    if not rig.animation_data.action:
        action = bpy.data.actions.new("TT_Tall_Toon_Controls")
        action.use_fake_user = True
        rig.animation_data.action = action
    keyed = 0
    for name in TALL_TOON_RIG_CONTROL_NAMES:
        pose_bone = rig.pose.bones.get(name)
        if not pose_bone or (selected_only and not pose_bone.bone.select):
            continue
        pose_bone.keyframe_insert(data_path="location", frame=frame, group=name)
        pose_bone.keyframe_insert(data_path="rotation_euler", frame=frame, group=name)
        if name.startswith("CTRL_elbow_pole.") and TALL_TOON_ELBOW_BEND_PROP in pose_bone:
            pose_bone.keyframe_insert(
                data_path='["%s"]' % TALL_TOON_ELBOW_BEND_PROP,
                frame=frame,
                group=name,
            )
        keyed += 1
    return keyed


def _build_tall_toon_control_rig(context):
    parts = _tall_toon_part_armatures(context, require_head=True)
    existing = _find_tall_toon_control_rig(context)
    if existing and _tall_rig_stock_preview_active(existing):
        raise RuntimeError("Return to Controls before rebuilding the Tall Toon rig.")
    if existing and _tall_rig_needs_endpoint_upgrade(existing):
        raise RuntimeError(
            "Use Upgrade Tall Toon Rig first so the existing control action and keys are preserved."
        )
    _remove_tall_toon_control_rig(context)
    legs = parts["legs"]
    torso = parts["torso"]
    current_frame = context.scene.frame_current

    driver_map = _tall_rig_driver_map(parts, full_coverage=True)
    initial_world = {}
    for part, mapping in driver_map.items():
        armature = parts[part]
        initial_world[part] = {
            name: _tall_world_pose_matrix(armature, name).copy()
            for name in mapping
        }

    arm_points = {}
    leg_points = {}
    for side, source_side, fallback in (("L", "left", (0.0, -1.0, 0.0)), ("R", "right", (0.0, -1.0, 0.0))):
        shoulder = _tall_world_pose_head(torso, "def_%s_shoulder" % source_side)
        elbow = _tall_world_pose_head(torso, "def_%s_elbow" % source_side)
        wrist = _tall_world_pose_head(torso, "def_%s_wrist" % source_side)
        normal, pole = _tall_chain_geometry(shoulder, elbow, wrist, fallback)
        arm_points[side] = (shoulder, elbow, wrist, normal, pole)
    for side, source_side in (("L", "left"), ("R", "right")):
        hip = _tall_world_pose_head(legs, "def_%s_hip" % source_side)
        knee = _tall_world_pose_head(legs, "def_%s_knee" % source_side)
        ankle = _tall_world_pose_head(legs, "def_%s_ankle" % source_side)
        normal, pole = _tall_chain_geometry(hip, knee, ankle, (0.0, 1.0, 0.0))
        leg_points[side] = (hip, knee, ankle, normal, pole)

    data = bpy.data.armatures.new(TALL_TOON_RIG_NAME)
    rig = bpy.data.objects.new(TALL_TOON_RIG_NAME, data)
    context.scene.collection.objects.link(rig)
    rig.matrix_world = Matrix.Identity(4)
    rig.show_in_front = True
    rig.lock_location = (True, True, True)
    rig.lock_rotation = (True, True, True)
    rig.lock_scale = (True, True, True)
    data.display_type = "BBONE"
    rig[TALL_TOON_RIG_TAG] = True
    rig[TALL_TOON_RIG_FULL_COVERAGE_PROP] = True
    rig["toon_tall_control_rig_version"] = TALL_TOON_RIG_VERSION
    rig["toon_rig_part_objects"] = json.dumps({part: obj.name for part, obj in parts.items()}, sort_keys=True)
    rig["toon_rig_build_frame"] = int(current_frame)
    rig[TALL_TOON_RIG_DRIVER_BASELINES_PROP] = json.dumps(
        {
            "%s::%s" % (part, deform_name): _matrix_to_flat_list(matrix)
            for part, matrices in initial_world.items()
            for deform_name, matrix in matrices.items()
        },
        sort_keys=True,
    )

    _tall_rig_activate_object(rig, "EDIT")
    edit_bones = data.edit_bones
    all_foot_points = [leg_points[side][2] for side in ("L", "R")]
    floor_center = (all_foot_points[0] + all_foot_points[1]) * 0.5
    floor_center.z = min(point.z for point in all_foot_points)
    master = _tall_add_edit_bone(
        edit_bones,
        "CTRL_master",
        floor_center,
        floor_center + Vector((0.0, 0.0, 0.65)),
        layer=TALL_TOON_RIG_CONTROL_LAYER,
    )
    hips = _tall_add_edit_bone_from_matrix(
        edit_bones,
        "CTRL_hips",
        _tall_world_pose_matrix(legs, "joint_hips"),
        length=0.65,
        parent=master,
        layer=TALL_TOON_RIG_CONTROL_LAYER,
    )
    body = _tall_add_edit_bone_from_matrix(
        edit_bones,
        "CTRL_body",
        _tall_world_pose_matrix(torso, "root"),
        length=0.5,
        parent=hips,
        layer=TALL_TOON_RIG_CONTROL_LAYER,
    )
    spine = _tall_add_edit_bone_from_matrix(
        edit_bones,
        "CTRL_spine",
        _tall_world_pose_matrix(torso, "def_spineB"),
        length=0.6,
        parent=body,
        layer=TALL_TOON_RIG_CONTROL_LAYER,
    )
    chest = _tall_add_edit_bone_from_matrix(
        edit_bones,
        "CTRL_chest",
        _tall_world_pose_matrix(torso, "def_cageA"),
        length=0.75,
        parent=spine,
        layer=TALL_TOON_RIG_CONTROL_LAYER,
    )
    neck = _tall_add_edit_bone_from_matrix(
        edit_bones,
        "CTRL_neck",
        _tall_world_pose_matrix(torso, "def_neck"),
        length=0.45,
        parent=chest,
        layer=TALL_TOON_RIG_CONTROL_LAYER,
    )
    _tall_add_edit_bone_from_matrix(
        edit_bones,
        "CTRL_head",
        _tall_world_pose_matrix(torso, "def_head"),
        length=0.65,
        parent=neck,
        layer=TALL_TOON_RIG_CONTROL_LAYER,
    )

    for side in ("L", "R"):
        shoulder, elbow, wrist, normal, pole = arm_points[side]
        upper = _tall_add_edit_bone(
            edit_bones,
            "MCH_arm.%s" % side,
            shoulder,
            elbow,
            normal,
            parent=chest,
            connected=False,
            layer=TALL_TOON_RIG_MECHANISM_LAYER,
        )
        forearm = _tall_add_edit_bone(
            edit_bones,
            "MCH_forearm.%s" % side,
            elbow,
            wrist,
            normal,
            parent=upper,
            connected=True,
            layer=TALL_TOON_RIG_MECHANISM_LAYER,
        )
        _tall_add_edit_bone(
            edit_bones,
            "MCH_shoulder_anchor.%s" % side,
            shoulder,
            shoulder + Vector((0.0, 0.0, 0.3)),
            parent=chest,
            connected=False,
            layer=TALL_TOON_RIG_MECHANISM_LAYER,
        )
        hand_source = "def_%s_wrist" % ("left" if side == "L" else "right")
        hand_control = _tall_add_edit_bone_from_matrix(
            edit_bones,
            "CTRL_hand_ik.%s" % side,
            _tall_world_pose_matrix(torso, hand_source),
            length=0.45,
            parent=master,
            layer=TALL_TOON_RIG_CONTROL_LAYER,
        )
        _tall_add_edit_bone_from_matrix(
            edit_bones,
            "MCH_hand_target.%s" % side,
            hand_control.matrix.copy(),
            length=0.3,
            parent=master,
            layer=TALL_TOON_RIG_MECHANISM_LAYER,
        )
        # The freely movable IK target may travel beyond the non-stretching
        # two-bone chain.  Keep a separate socket connected to the solved
        # forearm tip so the actual wrist/palm can never leave the arm.  A
        # pose constraint added below copies only the target's rotation.
        _tall_add_edit_bone_from_matrix(
            edit_bones,
            "MCH_hand.%s" % side,
            _tall_world_pose_matrix(torso, hand_source),
            length=0.45,
            parent=forearm,
            connected=True,
            layer=TALL_TOON_RIG_MECHANISM_LAYER,
        )
        _tall_add_edit_bone(
            edit_bones,
            "CTRL_elbow_pole.%s" % side,
            pole,
            pole + Vector((0.0, 0.0, 0.3)),
            parent=master,
            layer=TALL_TOON_RIG_CONTROL_LAYER,
        )

        hip, knee, ankle, leg_normal, knee_pole = leg_points[side]
        thigh = _tall_add_edit_bone(
            edit_bones,
            "MCH_thigh.%s" % side,
            hip,
            knee,
            leg_normal,
            parent=hips,
            connected=False,
            layer=TALL_TOON_RIG_MECHANISM_LAYER,
        )
        shin = _tall_add_edit_bone(
            edit_bones,
            "MCH_shin.%s" % side,
            knee,
            ankle,
            leg_normal,
            parent=thigh,
            connected=True,
            layer=TALL_TOON_RIG_MECHANISM_LAYER,
        )
        source_side = "left" if side == "L" else "right"
        foot = _tall_add_edit_bone_from_matrix(
            edit_bones,
            "CTRL_foot_ik.%s" % side,
            _tall_world_pose_matrix(legs, "def_%s_ankle" % source_side),
            length=0.5,
            parent=master,
            layer=TALL_TOON_RIG_CONTROL_LAYER,
        )
        # Match the hand setup at the ankle: translation comes from the
        # solved shin tip, while the animator's foot target supplies rotation.
        foot_socket = _tall_add_edit_bone_from_matrix(
            edit_bones,
            "MCH_foot.%s" % side,
            _tall_world_pose_matrix(legs, "def_%s_ankle" % source_side),
            length=0.5,
            parent=shin,
            connected=True,
            layer=TALL_TOON_RIG_MECHANISM_LAYER,
        )
        _tall_add_edit_bone(
            edit_bones,
            "CTRL_knee_pole.%s" % side,
            knee_pole,
            knee_pole + Vector((0.0, 0.0, 0.3)),
            parent=master,
            layer=TALL_TOON_RIG_CONTROL_LAYER,
        )
        _tall_add_edit_bone_from_matrix(
            edit_bones,
            "CTRL_toe.%s" % side,
            _tall_world_pose_matrix(legs, "def_%s_ball" % source_side),
            length=0.35,
            parent=foot_socket,
            layer=TALL_TOON_RIG_CONTROL_LAYER,
        )

    for part, mapping in driver_map.items():
        armature = parts[part]
        for deform_name in mapping:
            length = max(float(armature.pose.bones[deform_name].length), 0.05)
            _tall_add_edit_bone_from_matrix(
                edit_bones,
                TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name,
                initial_world[part][deform_name],
                length=length,
                layer=TALL_TOON_RIG_DRIVER_LAYER,
            )

    _tall_rig_activate_object(rig, "POSE")
    _tall_rig_configure_control_pose_bones(rig)
    # EditBone matrices retain head/roll but cannot preserve every component of
    # an evaluated Panda joint matrix.  Set the complete driver pose matrices
    # before calculating Child Of inverses so scale and artificial rest axes
    # survive the world-delta transfer exactly.
    for part, mapping in driver_map.items():
        for deform_name in mapping:
            driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
            rig.pose.bones[driver_name].matrix = rig.matrix_world.inverted_safe() @ initial_world[part][deform_name]
    for side in ("L", "R"):
        _tall_rig_configure_elbow_bend_target(rig, side)

        leg_ik = rig.pose.bones["MCH_shin.%s" % side].constraints.new("IK")
        leg_ik.name = TALL_TOON_RIG_CONSTRAINT_PREFIX + "IK_LEG_" + side
        leg_ik.target = rig
        leg_ik.subtarget = "CTRL_foot_ik.%s" % side
        leg_ik.pole_target = rig
        leg_ik.pole_subtarget = "CTRL_knee_pole.%s" % side
        leg_ik.chain_count = 2
        leg_ik.use_stretch = False
        leg_ik.pole_angle = 0.0

        for endpoint, control, label in (
            ("MCH_hand.%s" % side, "CTRL_hand_ik.%s" % side, "HAND"),
            ("MCH_foot.%s" % side, "CTRL_foot_ik.%s" % side, "FOOT"),
        ):
            rotation = rig.pose.bones[endpoint].constraints.new("COPY_ROTATION")
            rotation.name = TALL_TOON_RIG_CONSTRAINT_PREFIX + label + "_ROTATION_" + side
            rotation.target = rig
            rotation.subtarget = control
            rotation.target_space = "WORLD"
            rotation.owner_space = "WORLD"
            rotation.mix_mode = "REPLACE"

    context.view_layer.update()
    for part, mapping in driver_map.items():
        for deform_name, mechanism_name in mapping.items():
            driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
            driver = rig.pose.bones[driver_name]
            delta = driver.constraints.new("CHILD_OF")
            delta.name = TALL_TOON_RIG_CONSTRAINT_PREFIX + "DELTA_" + part + "_" + deform_name
            delta.target = rig
            delta.subtarget = mechanism_name
            delta.target_space = "WORLD"
            delta.owner_space = "WORLD"
            context.view_layer.update()
            delta.inverse_matrix = _tall_world_pose_matrix(rig, mechanism_name).inverted_safe()

    for part, mapping in driver_map.items():
        armature = parts[part]
        for deform_name in mapping:
            constraint = armature.pose.bones[deform_name].constraints.new("COPY_TRANSFORMS")
            constraint.name = TALL_TOON_RIG_CONSTRAINT_PREFIX + "COPY_" + part + "_" + deform_name
            constraint.target = rig
            constraint.subtarget = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
            constraint.target_space = "WORLD"
            constraint.owner_space = "WORLD"
            constraint.mix_mode = "REPLACE"

    if not rig.animation_data:
        rig.animation_data_create()
    action = bpy.data.actions.new("TT_Tall_Toon_Controls")
    action.use_fake_user = True
    rig.animation_data.action = action
    _tall_rig_insert_control_keys(rig, current_frame, selected_only=False)
    data.layers = tuple(index == TALL_TOON_RIG_CONTROL_LAYER for index in range(32))
    context.scene.frame_set(current_frame)
    context.view_layer.update()

    for bone in data.bones:
        bone.select = bone.name in TALL_TOON_RIG_CONTROL_NAMES
    data.bones.active = data.bones.get("CTRL_master")
    _tall_rig_activate_object(rig, "POSE")
    return rig, parts, sum(len(mapping) for mapping in driver_map.values())


def _tall_rig_needs_endpoint_upgrade(rig):
    if not rig or rig.type != "ARMATURE":
        return False
    try:
        version = int(rig.get("toon_tall_control_rig_version", 0))
    except Exception:
        version = 0
    if version < TALL_TOON_RIG_VERSION:
        return True
    required = (
        "MCH_hand.L",
        "MCH_hand.R",
        "MCH_foot.L",
        "MCH_foot.R",
        "MCH_hand_target.L",
        "MCH_hand_target.R",
        "MCH_shoulder_anchor.L",
        "MCH_shoulder_anchor.R",
    )
    if any(name not in rig.data.bones for name in required):
        return True
    try:
        for side, source_side in (("L", "left"), ("R", "right")):
            toe = rig.data.bones["CTRL_toe.%s" % side]
            if not toe.parent or toe.parent.name != "MCH_foot.%s" % side:
                return True
            for endpoint, control, label in (
                ("MCH_hand.%s" % side, "CTRL_hand_ik.%s" % side, "HAND_ROTATION_" + side),
                ("MCH_foot.%s" % side, "CTRL_foot_ik.%s" % side, "FOOT_ROTATION_" + side),
            ):
                rotation = rig.pose.bones[endpoint].constraints.get(TALL_TOON_RIG_CONSTRAINT_PREFIX + label)
                if (
                    not rotation
                    or rotation.type != "COPY_ROTATION"
                    or rotation.target != rig
                    or rotation.subtarget != control
                ):
                    return True
            pole = rig.pose.bones.get("CTRL_elbow_pole.%s" % side)
            target = rig.pose.bones.get("MCH_hand_target.%s" % side)
            forearm = rig.pose.bones.get("MCH_forearm.%s" % side)
            if not pole or TALL_TOON_ELBOW_BEND_PROP not in pole or not target or not forearm:
                return True
            copy_goal = target.constraints.get(TALL_TOON_RIG_CONSTRAINT_PREFIX + "ELBOW_BEND_GOAL_" + side)
            distance_limit = target.constraints.get(TALL_TOON_RIG_CONSTRAINT_PREFIX + "ELBOW_BEND_DISTANCE_" + side)
            arm_ik = forearm.constraints.get(TALL_TOON_RIG_CONSTRAINT_PREFIX + "IK_ARM_" + side)
            if (
                not copy_goal
                or copy_goal.type != "COPY_TRANSFORMS"
                or copy_goal.target != rig
                or copy_goal.subtarget != "CTRL_hand_ik.%s" % side
                or not distance_limit
                or distance_limit.type != "LIMIT_DISTANCE"
                or distance_limit.target != rig
                or distance_limit.subtarget != "MCH_shoulder_anchor.%s" % side
                or not arm_ik
                or arm_ik.type != "IK"
                or arm_ik.target != rig
                or arm_ik.subtarget != "MCH_hand_target.%s" % side
            ):
                return True
            for deform_name in (
                "def_%s_neg_wrist" % source_side,
                "def_%s_wrist" % source_side,
                "def_%s_palm" % source_side,
            ):
                if _tall_rig_driver_delta(rig, "torso", deform_name).subtarget != "MCH_hand.%s" % side:
                    return True
            if (
                _tall_rig_driver_delta(rig, "legs", "def_%s_ankle" % source_side).subtarget
                != "MCH_foot.%s" % side
            ):
                return True
    except Exception:
        return True
    return False


def _tall_rig_driver_delta(rig, part, deform_name):
    driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
    driver = rig.pose.bones.get(driver_name)
    if not driver:
        raise RuntimeError("Tall Toon driver bone is missing: %s" % driver_name)
    for constraint in driver.constraints:
        if (
            constraint.type == "CHILD_OF"
            and constraint.name.startswith(TALL_TOON_RIG_CONSTRAINT_PREFIX + "DELTA_")
        ):
            return constraint
    raise RuntimeError("Tall Toon delta constraint is missing on %s" % driver_name)


def _tall_rig_configure_endpoint_rotation(rig, endpoint_name, control_name, label):
    endpoint = rig.pose.bones.get(endpoint_name)
    if not endpoint:
        raise RuntimeError("Tall Toon endpoint bone is missing: %s" % endpoint_name)
    constraint_name = TALL_TOON_RIG_CONSTRAINT_PREFIX + label
    rotation = endpoint.constraints.get(constraint_name)
    if rotation and rotation.type != "COPY_ROTATION":
        endpoint.constraints.remove(rotation)
        rotation = None
    if not rotation:
        rotation = endpoint.constraints.new("COPY_ROTATION")
        rotation.name = constraint_name
    rotation.target = rig
    rotation.subtarget = control_name
    rotation.target_space = "WORLD"
    rotation.owner_space = "WORLD"
    rotation.mix_mode = "REPLACE"
    rotation.influence = 1.0
    rotation.mute = False


def _upgrade_tall_toon_control_rig(context, rig):
    """Add endpoint sockets and elbow-bend targets without losing control keys."""
    if not rig or rig.type != "ARMATURE" or not bool(rig.get(TALL_TOON_RIG_TAG)):
        raise RuntimeError("No Tall Toon control rig was found.")
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Resume Controls before upgrading the Tall Toon rig.")
    if _tall_rig_stock_preview_active(rig):
        raise RuntimeError("Return to Controls before upgrading the Tall Toon rig.")
    if not _tall_rig_needs_endpoint_upgrade(rig):
        return 0, 0

    required = (
        "MCH_forearm.L",
        "MCH_forearm.R",
        "MCH_arm.L",
        "MCH_arm.R",
        "MCH_shin.L",
        "MCH_shin.R",
        "CTRL_master",
        "CTRL_chest",
        "CTRL_hand_ik.L",
        "CTRL_hand_ik.R",
        "CTRL_elbow_pole.L",
        "CTRL_elbow_pole.R",
        "CTRL_foot_ik.L",
        "CTRL_foot_ik.R",
        "CTRL_toe.L",
        "CTRL_toe.R",
    )
    missing = [name for name in required if name not in rig.data.bones]
    if missing:
        raise RuntimeError("Cannot upgrade this Tall Toon rig; missing bone(s): %s" % ", ".join(missing))

    _tall_rig_activate_object(rig, "EDIT")
    edit_bones = rig.data.edit_bones
    created = 0
    for side in ("L", "R"):
        for endpoint_name, parent_name, control_name, default_length in (
            ("MCH_hand.%s" % side, "MCH_forearm.%s" % side, "CTRL_hand_ik.%s" % side, 0.45),
            ("MCH_foot.%s" % side, "MCH_shin.%s" % side, "CTRL_foot_ik.%s" % side, 0.50),
        ):
            if endpoint_name in edit_bones:
                continue
            parent = edit_bones[parent_name]
            control = edit_bones[control_name]
            _tall_add_edit_bone_from_matrix(
                edit_bones,
                endpoint_name,
                control.matrix.copy(),
                length=max(float(control.length), default_length),
                parent=parent,
                connected=True,
                layer=TALL_TOON_RIG_MECHANISM_LAYER,
            )
            created += 1

        shoulder_anchor_name = "MCH_shoulder_anchor.%s" % side
        if shoulder_anchor_name not in edit_bones:
            arm = edit_bones["MCH_arm.%s" % side]
            _tall_add_edit_bone_from_matrix(
                edit_bones,
                shoulder_anchor_name,
                arm.matrix.copy(),
                length=0.3,
                parent=edit_bones["CTRL_chest"],
                layer=TALL_TOON_RIG_MECHANISM_LAYER,
            )
            created += 1

        hand_target_name = "MCH_hand_target.%s" % side
        if hand_target_name not in edit_bones:
            hand_control = edit_bones["CTRL_hand_ik.%s" % side]
            _tall_add_edit_bone_from_matrix(
                edit_bones,
                hand_target_name,
                hand_control.matrix.copy(),
                length=0.3,
                parent=edit_bones["CTRL_master"],
                layer=TALL_TOON_RIG_MECHANISM_LAYER,
            )
            created += 1

        # Preserve the toe's armature-space rest matrix while moving its
        # parent from the free target to the new solved foot socket.
        toe = edit_bones["CTRL_toe.%s" % side]
        toe_matrix = toe.matrix.copy()
        toe.parent = edit_bones["MCH_foot.%s" % side]
        toe.use_connect = False
        toe.matrix = toe_matrix

    _tall_rig_activate_object(rig, "POSE")
    for side in ("L", "R"):
        _tall_rig_configure_elbow_bend_target(rig, side)
        _tall_rig_configure_endpoint_rotation(
            rig,
            "MCH_hand.%s" % side,
            "CTRL_hand_ik.%s" % side,
            "HAND_ROTATION_" + side,
        )
        _tall_rig_configure_endpoint_rotation(
            rig,
            "MCH_foot.%s" % side,
            "CTRL_foot_ik.%s" % side,
            "FOOT_ROTATION_" + side,
        )

    # Keep the version-1 inverse matrices: each new endpoint has the same
    # build-pose world matrix as the target it replaces.  This preserves the
    # complete existing control action, including keys on the build frame.
    retargeted = 0
    for side, source_side in (("L", "left"), ("R", "right")):
        for deform_name in (
            "def_%s_neg_wrist" % source_side,
            "def_%s_wrist" % source_side,
            "def_%s_palm" % source_side,
        ):
            delta = _tall_rig_driver_delta(rig, "torso", deform_name)
            delta.target = rig
            delta.subtarget = "MCH_hand.%s" % side
            retargeted += 1
        delta = _tall_rig_driver_delta(rig, "legs", "def_%s_ankle" % source_side)
        delta.target = rig
        delta.subtarget = "MCH_foot.%s" % side
        retargeted += 1

    rig["toon_tall_control_rig_version"] = TALL_TOON_RIG_VERSION
    context.view_layer.update()
    return created, retargeted


def _ensure_tall_toon_control_rig(context, strict=False, focus=True):
    """Return a healthy Tall IK rig, creating or upgrading it when safe."""
    rig = _find_tall_toon_control_rig(context)
    created = False
    if rig:
        if rig.get("toon_rig_baked_mode"):
            if strict:
                raise RuntimeError("Use Resume Controls before preparing the Tall Toon IK rig.")
            return rig
        if _tall_rig_stock_preview_active(rig):
            return rig
        if _tall_rig_needs_endpoint_upgrade(rig):
            _upgrade_tall_toon_control_rig(context, rig)
    else:
        try:
            _tall_toon_part_armatures(context, require_head=True)
        except RuntimeError:
            if strict:
                raise
            return None
        rig, _parts, _driven = _build_tall_toon_control_rig(context)
        created = True

    # A new authoring rig always starts in the same linked-clip format used by
    # stock conversion, trimming, clearing, splicing, and export.  Keep the
    # low-level seed action only long enough for the clean-clip constructor to
    # capture a rollback snapshot, then discard it so the animator sees one
    # meaningful Tall IK action instead of two competing choices.
    if created:
        seed_action = rig.animation_data.action if rig.animation_data else None
        _new_tall_control_clip(context, "new-tall-toon-clip")
        if seed_action and not bool(seed_action.get(TALL_TOON_CONTROL_CLIP_TAG)):
            seed_action.use_fake_user = False
            try:
                bpy.data.actions.remove(seed_action, do_unlink=True)
            except TypeError:
                if seed_action.users == 0:
                    bpy.data.actions.remove(seed_action)

    if focus:
        _focus_tall_rig_for_animation(context, rig, select_all=True)
    return rig


def _tall_rig_parts_from_metadata(context, rig):
    parts = {}
    try:
        stored = json.loads(rig.get("toon_rig_part_objects", "{}"))
    except Exception:
        stored = {}
    for part in PARTS:
        obj = bpy.data.objects.get(stored.get(part, ""))
        if obj and obj.type == "ARMATURE" and obj.name in context.scene.objects:
            parts[part] = obj
    if len(parts) != len(PARTS):
        parts = _tall_toon_part_armatures(context, require_head=True)
    return parts


def _select_tall_rig_controls(context, group="ALL", extend=False):
    rig = _find_tall_toon_control_rig(context)
    if not rig:
        raise RuntimeError("Prepare the Tall Toon IK rig first.")
    names = TALL_TOON_RIG_CONTROL_GROUPS.get(group)
    if names is None:
        raise RuntimeError("Unknown Tall Toon control group: %s" % group)
    _tall_rig_activate_object(rig, "POSE")
    rig.data.layers[TALL_TOON_RIG_CONTROL_LAYER] = True
    if not extend:
        for bone in rig.data.bones:
            bone.select = False
    selected = 0
    first = None
    for name in names:
        bone = rig.data.bones.get(name)
        if not bone:
            continue
        bone.select = True
        try:
            bone.select_head = True
            bone.select_tail = True
        except Exception:
            pass
        first = first or bone
        selected += 1
    if first:
        rig.data.bones.active = first
    return selected


def _focus_tall_rig_for_animation(context, rig=None, select_all=True):
    """Keep body-part armatures internal and present only the IK rig for editing."""
    rig = rig or _find_tall_toon_control_rig(context)
    if not rig:
        return None
    try:
        parts = _tall_rig_parts_from_metadata(context, rig)
    except Exception:
        parts = {}
    for armature in parts.values():
        armature.hide_select = True
        try:
            armature.select_set(False)
        except Exception:
            pass
        armature["toon_tall_internal_output"] = True
    rig.hide_select = False
    if select_all:
        _select_tall_rig_controls(context, "ALL", False)
    else:
        _tall_rig_activate_object(rig, "POSE")

    screen = getattr(context, "screen", None)
    for area in getattr(screen, "areas", ()) if screen else ():
        if area.type not in {"DOPESHEET_EDITOR", "GRAPH_EDITOR"}:
            continue
        space = area.spaces.active
        dopesheet = getattr(space, "dopesheet", None)
        if dopesheet and hasattr(dopesheet, "show_only_selected"):
            dopesheet.show_only_selected = True
    context.view_layer.update()
    return rig


def _focus_part_armatures_for_bone_keys(context, parts=None, select_bones=True):
    """Put the part armatures in front so their bone keys show in the Timeline.

    Bone-first animation lives on the part actions, so leaving the keyless IK
    rig active makes the Timeline look empty: "Only Show Selected" hides
    unselected objects, unselected bones, and (2.91+) any object that is not in
    pose mode while the active object is."""
    if not parts:
        parts = {}
        for part in PARTS:
            armature = _latest_part_armature_for_settings(context, part)
            if armature:
                parts[part] = armature
    armatures = []
    for part in PARTS:
        armature = parts.get(part)
        if armature and armature not in armatures:
            armatures.append(armature)
    if not armatures:
        return None
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass
    for scene_obj in context.scene.objects:
        try:
            scene_obj.select_set(False)
        except Exception:
            pass
    active = None
    for armature in armatures:
        armature.hide_select = False
        try:
            armature.select_set(True)
        except Exception:
            continue
        active = active or armature
        if not select_bones:
            continue
        for bone in armature.data.bones:
            bone.select = True
            try:
                bone.select_head = True
                bone.select_tail = True
            except Exception:
                pass
    if active is None:
        return None
    context.view_layer.objects.active = active
    # Multi-object pose mode: every selected armature comes along.
    try:
        bpy.ops.object.mode_set(mode="POSE")
    except Exception:
        pass
    context.view_layer.update()
    return active


def _reset_tall_rig_controls(context, selected_only=True):
    rig = _find_tall_toon_control_rig(context)
    if not rig:
        raise RuntimeError("Prepare the Tall Toon IK rig first.")
    _tall_rig_activate_object(rig, "POSE")
    reset = 0
    for name in TALL_TOON_RIG_CONTROL_NAMES:
        pose_bone = rig.pose.bones.get(name)
        if not pose_bone or (selected_only and not pose_bone.bone.select):
            continue
        pose_bone.matrix_basis = Matrix.Identity(4)
        if name.startswith("CTRL_elbow_pole.") and TALL_TOON_ELBOW_BEND_PROP in pose_bone:
            pose_bone[TALL_TOON_ELBOW_BEND_PROP] = 0.0
        reset += 1
    context.view_layer.update()
    return reset


def _tall_rig_all_pose_constraints(armatures):
    constraints = []
    for armature in armatures:
        for pose_bone in armature.pose.bones:
            for constraint in pose_bone.constraints:
                constraints.append((armature, pose_bone, constraint, bool(constraint.mute)))
    return constraints


def _tall_rig_all_drivers(armatures):
    drivers = []
    for armature in armatures:
        animation_data = armature.animation_data
        if not animation_data:
            continue
        for fcurve in animation_data.drivers:
            drivers.append((armature, fcurve, bool(fcurve.mute)))
    return drivers


def _begin_tall_rig_visual_bake(context, rig):
    if _tall_rig_stock_preview_active(rig):
        raise RuntimeError("Convert Stock Preview to Controls, or Return to Controls, before baking/exporting.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError(
            "Use Upgrade Tall Toon Rig before baking or exporting this animation."
        )
    parts = _tall_rig_parts_from_metadata(context, rig)
    armatures = [parts[part] for part in PARTS]
    for armature in armatures:
        animation_data = armature.animation_data
        if animation_data and getattr(animation_data, "use_tweak_mode", False):
            raise RuntimeError("Exit NLA Tweak Mode before baking Tall Toon Controls.")

    scene = context.scene
    frame = int(scene.frame_current)
    subframe = float(getattr(scene, "frame_subframe", 0.0))
    armature_state = {}
    for armature in armatures:
        animation_data = armature.animation_data
        armature_state[armature] = {
            "had_animation_data": bool(animation_data),
            "action": animation_data.action if animation_data else None,
            "action_blend_type": getattr(animation_data, "action_blend_type", "REPLACE") if animation_data else "REPLACE",
            "action_extrapolation": getattr(animation_data, "action_extrapolation", "HOLD") if animation_data else "HOLD",
            "action_influence": float(getattr(animation_data, "action_influence", 1.0)) if animation_data else 1.0,
            "use_nla": bool(getattr(animation_data, "use_nla", True)) if animation_data else True,
        }
    constraint_state = _tall_rig_all_pose_constraints(armatures)
    driver_state = _tall_rig_all_drivers(armatures)
    actions_before = set(bpy.data.actions)

    try:
        baked_actions = list(anim_utils.bake_action_objects(
            [(armature, None) for armature in armatures],
            frames=range(int(scene.frame_start), int(scene.frame_end) + 1),
            only_selected=False,
            do_pose=True,
            do_object=False,
            do_visual_keying=True,
            do_constraint_clear=False,
            do_parents_clear=False,
            do_clean=False,
        ))
        if len(baked_actions) != len(armatures) or any(action is None for action in baked_actions):
            raise RuntimeError("Blender did not create all three Tall Toon baked actions.")

        anim_name = _normalize_export_anim_name(context.scene.toon_anim_settings.export_anim_name) or "toon-rig-bake"
        for armature, action in zip(armatures, baked_actions):
            part = armature.get("toon_part", "part")
            action.name = "TT_BAKED_%s_%s" % (part, anim_name)
            action["toon_tall_rig_bake"] = True
            action["toon_tall_rig_part"] = part
            animation_data = armature.animation_data or armature.animation_data_create()
            animation_data.action = action
            animation_data.action_blend_type = "REPLACE"
            animation_data.action_influence = 1.0
            animation_data.use_nla = False

        # Visual baking includes every active pose constraint and driver.
        # Mute them while playing/exporting the baked actions or they would be
        # applied a second time.
        for _armature, _pose_bone, constraint, _old_mute in constraint_state:
            constraint.mute = True
        for _armature, fcurve, _old_mute in driver_state:
            fcurve.mute = True
        scene.frame_set(frame, subframe=subframe)
        context.view_layer.update()
    except Exception:
        for action in list(bpy.data.actions):
            if action not in actions_before:
                try:
                    bpy.data.actions.remove(action, do_unlink=True)
                except TypeError:
                    bpy.data.actions.remove(action)
        for armature, state in armature_state.items():
            animation_data = armature.animation_data
            if animation_data:
                animation_data.action = state["action"]
        for _armature, _pose_bone, constraint, old_mute in constraint_state:
            constraint.mute = old_mute
        for _armature, fcurve, old_mute in driver_state:
            fcurve.mute = old_mute
        scene.frame_set(frame, subframe=subframe)
        raise

    return {
        "parts": parts,
        "armatures": armatures,
        "armature_state": armature_state,
        "constraint_state": constraint_state,
        "driver_state": driver_state,
        "baked_actions": baked_actions,
        "frame": frame,
        "subframe": subframe,
    }


def _restore_tall_rig_visual_bake(context, state, remove_baked=True):
    for armature, saved in state["armature_state"].items():
        animation_data = armature.animation_data
        if not animation_data:
            animation_data = armature.animation_data_create()
        animation_data.action = saved["action"]
        animation_data.action_blend_type = saved["action_blend_type"]
        animation_data.action_extrapolation = saved["action_extrapolation"]
        animation_data.action_influence = saved["action_influence"]
        animation_data.use_nla = saved["use_nla"]
    for _armature, _pose_bone, constraint, old_mute in state["constraint_state"]:
        try:
            constraint.mute = old_mute
        except Exception:
            pass
    for _armature, fcurve, old_mute in state["driver_state"]:
        try:
            fcurve.mute = old_mute
        except Exception:
            pass
    context.scene.frame_set(state["frame"], subframe=state["subframe"])
    context.view_layer.update()
    if remove_baked:
        for action in state["baked_actions"]:
            if action and action.name in bpy.data.actions:
                try:
                    bpy.data.actions.remove(action, do_unlink=True)
                except TypeError:
                    if action.users == 0:
                        bpy.data.actions.remove(action)


def _persist_tall_rig_bake_state(rig, state):
    payload = {
        "armatures": {},
        "constraints": [],
        "drivers": [],
        "baked_actions": [action.name for action in state["baked_actions"]],
    }
    for armature, saved in state["armature_state"].items():
        old_action = saved["action"]
        if old_action:
            old_action.use_fake_user = True
        payload["armatures"][armature.name] = {
            "action": old_action.name if old_action else "",
            "had_animation_data": saved["had_animation_data"],
            "action_blend_type": saved["action_blend_type"],
            "action_extrapolation": saved["action_extrapolation"],
            "action_influence": saved["action_influence"],
            "use_nla": saved["use_nla"],
        }
    for armature, pose_bone, constraint, old_mute in state["constraint_state"]:
        payload["constraints"].append((armature.name, pose_bone.name, constraint.name, old_mute))
    for armature, fcurve, old_mute in state["driver_state"]:
        payload["drivers"].append((armature.name, fcurve.data_path, int(fcurve.array_index), old_mute))
    for action in state["baked_actions"]:
        action.use_fake_user = True
    rig["toon_rig_bake_state"] = json.dumps(payload, sort_keys=True)
    rig["toon_rig_baked_mode"] = True


def _resume_tall_rig_controls(context, rig, remove_baked=True):
    raw = rig.get("toon_rig_bake_state", "")
    if not raw:
        raise RuntimeError("Tall Toon Controls are already live; there is no baked state to resume.")
    payload = json.loads(raw)
    for armature_name, saved in payload.get("armatures", {}).items():
        armature = bpy.data.objects.get(armature_name)
        if not armature or armature.type != "ARMATURE":
            continue
        animation_data = armature.animation_data or armature.animation_data_create()
        animation_data.action = bpy.data.actions.get(saved.get("action", ""))
        animation_data.action_blend_type = saved.get("action_blend_type", "REPLACE")
        animation_data.action_extrapolation = saved.get("action_extrapolation", "HOLD")
        animation_data.action_influence = float(saved.get("action_influence", 1.0))
        animation_data.use_nla = bool(saved.get("use_nla", True))
    for armature_name, bone_name, constraint_name, old_mute in payload.get("constraints", []):
        armature = bpy.data.objects.get(armature_name)
        pose_bone = armature.pose.bones.get(bone_name) if armature and armature.type == "ARMATURE" else None
        constraint = pose_bone.constraints.get(constraint_name) if pose_bone else None
        if constraint:
            constraint.mute = bool(old_mute)
    for armature_name, data_path, array_index, old_mute in payload.get("drivers", []):
        armature = bpy.data.objects.get(armature_name)
        animation_data = armature.animation_data if armature else None
        if not animation_data:
            continue
        for fcurve in animation_data.drivers:
            if fcurve.data_path == data_path and int(fcurve.array_index) == int(array_index):
                fcurve.mute = bool(old_mute)
                break
    if remove_baked:
        for action_name in payload.get("baked_actions", []):
            action = bpy.data.actions.get(action_name)
            if action:
                action.use_fake_user = False
                try:
                    bpy.data.actions.remove(action, do_unlink=True)
                except TypeError:
                    if action.users == 0:
                        bpy.data.actions.remove(action)
    try:
        del rig["toon_rig_bake_state"]
    except Exception:
        pass
    rig["toon_rig_baked_mode"] = False
    context.scene.frame_set(context.scene.frame_current)
    context.view_layer.update()


def _tall_rig_stock_preview_state(rig):
    if not rig:
        return None
    raw = rig.get(TALL_TOON_RIG_PREVIEW_STATE_PROP, "")
    if not raw:
        return None
    try:
        state = json.loads(raw)
    except Exception:
        return None
    return state if isinstance(state, dict) else None


def _tall_rig_stock_preview_active(rig):
    return bool(_tall_rig_stock_preview_state(rig))


def _tall_rig_output_constraints(parts):
    records = []
    for part, armature in parts.items():
        if not armature or armature.type != "ARMATURE":
            continue
        for pose_bone in armature.pose.bones:
            for constraint in pose_bone.constraints:
                if constraint.name.startswith(TALL_TOON_RIG_CONSTRAINT_PREFIX + "COPY_"):
                    records.append((part, armature, pose_bone, constraint))
    return records


def _begin_tall_rig_stock_preview(context, rig):
    """Suspend only rig outputs so bound stock part actions play unchanged."""
    if not rig:
        raise RuntimeError("Prepare the Tall Toon IK rig first.")
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Resume Controls before previewing a stock animation.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError("Use Upgrade Tall Toon Rig before previewing stock animations.")
    existing = _tall_rig_stock_preview_state(rig)
    if existing:
        return existing, False

    parts = _tall_rig_parts_from_metadata(context, rig)
    scene = context.scene
    state = {
        "version": 1,
        "source_label": "",
        "frame_start": int(scene.frame_start),
        "frame_end": int(scene.frame_end),
        "frame_current": int(scene.frame_current),
        "frame_subframe": float(getattr(scene, "frame_subframe", 0.0)),
        "rig_action": rig.animation_data.action.name if rig.animation_data and rig.animation_data.action else "",
        "rig_action_fake_user": bool(rig.animation_data.action.use_fake_user) if rig.animation_data and rig.animation_data.action else False,
        "rig_animation": {
            "action_blend_type": getattr(rig.animation_data, "action_blend_type", "REPLACE") if rig.animation_data else "REPLACE",
            "action_extrapolation": getattr(rig.animation_data, "action_extrapolation", "HOLD") if rig.animation_data else "HOLD",
            "action_influence": float(getattr(rig.animation_data, "action_influence", 1.0)) if rig.animation_data else 1.0,
            "use_nla": bool(getattr(rig.animation_data, "use_nla", True)) if rig.animation_data else True,
        },
        "parts": {},
        "constraints": [],
    }
    if rig.animation_data and rig.animation_data.action:
        rig.animation_data.action.use_fake_user = True
    rig_animation_data = rig.animation_data or rig.animation_data_create()
    rig_animation_data.action_blend_type = "REPLACE"
    rig_animation_data.action_extrapolation = "HOLD"
    rig_animation_data.action_influence = 1.0
    rig_animation_data.use_nla = False
    for part, armature in parts.items():
        animation_data = armature.animation_data or armature.animation_data_create()
        action = animation_data.action if animation_data else None
        action_fake_user = bool(action.use_fake_user) if action else False
        if action:
            action.use_fake_user = True
        state["parts"][part] = {
            "object": armature.name,
            "action": action.name if action else "",
            "action_fake_user": action_fake_user,
            "action_blend_type": getattr(animation_data, "action_blend_type", "REPLACE") if animation_data else "REPLACE",
            "action_extrapolation": getattr(animation_data, "action_extrapolation", "HOLD") if animation_data else "HOLD",
            "action_influence": float(getattr(animation_data, "action_influence", 1.0)) if animation_data else 1.0,
            "use_nla": bool(getattr(animation_data, "use_nla", True)) if animation_data else True,
        }
        animation_data.action_blend_type = "REPLACE"
        animation_data.action_extrapolation = "HOLD"
        animation_data.action_influence = 1.0
        animation_data.use_nla = False
    for part, armature, pose_bone, constraint in _tall_rig_output_constraints(parts):
        state["constraints"].append(
            [armature.name, pose_bone.name, constraint.name, bool(constraint.mute)]
        )
        constraint.mute = True
    rig[TALL_TOON_RIG_PREVIEW_STATE_PROP] = json.dumps(state, sort_keys=True)
    scene.frame_set(scene.frame_current)
    context.view_layer.update()
    return state, True


def _set_tall_rig_stock_preview_label(rig, label):
    state = _tall_rig_stock_preview_state(rig)
    if not state:
        return
    state["source_label"] = str(label or "Stock Animation")
    rig[TALL_TOON_RIG_PREVIEW_STATE_PROP] = json.dumps(state, sort_keys=True)


def _restore_tall_rig_preview_constraints(context, state):
    for armature_name, bone_name, constraint_name, old_mute in state.get("constraints", ()): 
        armature = bpy.data.objects.get(armature_name)
        pose_bone = armature.pose.bones.get(bone_name) if armature and armature.type == "ARMATURE" else None
        constraint = pose_bone.constraints.get(constraint_name) if pose_bone else None
        if constraint:
            constraint.mute = bool(old_mute)
    context.view_layer.update()


def _return_from_tall_rig_stock_preview(context, rig, restore_actions=True):
    state = _tall_rig_stock_preview_state(rig)
    if not state:
        return False
    if restore_actions:
        if not rig.animation_data:
            rig.animation_data_create()
        rig.animation_data.action = bpy.data.actions.get(state.get("rig_action", ""))
        if rig.animation_data.action:
            rig.animation_data.action.use_fake_user = bool(state.get("rig_action_fake_user", False))
        rig_saved = state.get("rig_animation", {})
        rig.animation_data.action_blend_type = rig_saved.get("action_blend_type", "REPLACE")
        rig.animation_data.action_extrapolation = rig_saved.get("action_extrapolation", "HOLD")
        rig.animation_data.action_influence = float(rig_saved.get("action_influence", 1.0))
        rig.animation_data.use_nla = bool(rig_saved.get("use_nla", True))
        for part, saved in state.get("parts", {}).items():
            armature = bpy.data.objects.get(saved.get("object", ""))
            if not armature or armature.type != "ARMATURE":
                continue
            animation_data = armature.animation_data or armature.animation_data_create()
            _reset_armature_pose(armature)
            animation_data.action = bpy.data.actions.get(saved.get("action", ""))
            if animation_data.action:
                animation_data.action.use_fake_user = bool(saved.get("action_fake_user", False))
            animation_data.action_blend_type = saved.get("action_blend_type", "REPLACE")
            animation_data.action_extrapolation = saved.get("action_extrapolation", "HOLD")
            animation_data.action_influence = float(saved.get("action_influence", 1.0))
            animation_data.use_nla = bool(saved.get("use_nla", True))
    _restore_tall_rig_preview_constraints(context, state)
    try:
        del rig[TALL_TOON_RIG_PREVIEW_STATE_PROP]
    except Exception:
        pass
    if restore_actions:
        scene = context.scene
        scene.frame_start = int(state.get("frame_start", scene.frame_start))
        scene.frame_end = int(state.get("frame_end", scene.frame_end))
        scene.frame_set(
            int(state.get("frame_current", scene.frame_current)),
            subframe=float(state.get("frame_subframe", 0.0)),
        )
    else:
        context.scene.frame_set(context.scene.frame_current)
    context.view_layer.update()
    return True


def _tall_control_clip_support_actions(action):
    if not action:
        return {}
    raw = action.get(TALL_TOON_CONTROL_CLIP_SUPPORT_PROP, "")
    if not raw:
        return {}
    try:
        stored = json.loads(raw)
    except Exception:
        return {}
    return stored if isinstance(stored, dict) else {}


def _tag_tall_control_clip(action, support_actions, source_label, frame_start, frame_end):
    action[TALL_TOON_CONTROL_CLIP_TAG] = True
    action["toon_tall_control_clip_version"] = TALL_TOON_CONTROL_CLIP_VERSION
    action["toon_tall_control_source"] = str(source_label or "Tall Toon Clip")
    action["toon_tall_control_frame_start"] = int(frame_start)
    action["toon_tall_control_frame_end"] = int(frame_end)
    action[TALL_TOON_CONTROL_CLIP_SUPPORT_PROP] = json.dumps(
        {part: support_actions[part].name for part in PARTS if part in support_actions},
        sort_keys=True,
    )
    action.use_fake_user = True
    for support in support_actions.values():
        support.use_fake_user = True
        support["toon_tall_support_for"] = action.name
        support["toon_tall_internal_support"] = True


def _strip_tall_support_curves_covered_by_rig(rig, parts, support_actions):
    """Remove redundant part curves only when a verified rig output replaces them."""
    driver_map = _tall_rig_driver_map(parts)
    covered = {part: set() for part in PARTS}
    for part, mapping in driver_map.items():
        armature = parts.get(part)
        if not armature:
            continue
        for bone_name in mapping:
            driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + bone_name
            pose_bone = armature.pose.bones.get(bone_name)
            constraint = pose_bone.constraints.get(
                TALL_TOON_RIG_CONSTRAINT_PREFIX + "COPY_" + part + "_" + bone_name
            ) if pose_bone else None
            if (
                driver_name in rig.pose.bones
                and constraint
                and constraint.type == "COPY_TRANSFORMS"
                and constraint.target == rig
                and constraint.subtarget == driver_name
            ):
                covered.setdefault(part, set()).add(bone_name)

    removed = 0
    preserved = 0
    for part, action in support_actions.items():
        action["toon_tall_internal_support"] = True
        for curve in list(action.fcurves):
            bone_name, _prop_name = _parse_pose_bone_data_path(curve.data_path)
            if bone_name and bone_name in covered.get(part, set()):
                action.fcurves.remove(curve)
                removed += 1
            else:
                preserved += 1
    return removed, preserved


def _tall_control_clip_action_range(action):
    actions = [action]
    actions.extend(
        bpy.data.actions.get(name)
        for name in _tall_control_clip_support_actions(action).values()
    )
    ranges = [_anim_splice_action_range(item) for item in actions if item and item.fcurves]
    if not ranges:
        return (
            int(action.get("toon_tall_control_frame_start", 0)),
            int(action.get("toon_tall_control_frame_end", 0)),
        )
    return min(item[0] for item in ranges), max(item[1] for item in ranges)


def _validate_active_tall_control_clip_set(context, rig):
    action = rig.animation_data.action if rig and rig.animation_data else None
    if not action or not bool(action.get(TALL_TOON_CONTROL_CLIP_TAG)):
        return action
    parts = _tall_rig_parts_from_metadata(context, rig)
    support_names = _tall_control_clip_support_actions(action)
    missing = [part for part in PARTS if not bpy.data.actions.get(support_names.get(part, ""))]
    if missing:
        raise RuntimeError("Tall control clip is missing support action(s): %s" % ", ".join(missing))
    mismatched = []
    for part in PARTS:
        active = parts[part].animation_data.action if parts[part].animation_data else None
        if active != bpy.data.actions[support_names[part]]:
            mismatched.append(part)
    if mismatched:
        raise RuntimeError(
            "The active Tall clip and its %s support action(s) do not match. Use Activate Tall Control Clip first."
            % ", ".join(mismatched)
        )
    return action


def _tall_control_trim_cubic_point(p0, p1, p2, p3, amount):
    inverse = 1.0 - amount
    return (
        p0 * (inverse ** 3)
        + p1 * (3.0 * inverse * inverse * amount)
        + p2 * (3.0 * inverse * amount * amount)
        + p3 * (amount ** 3)
    )


def _tall_control_trim_split_bezier(previous, following, frame):
    """Split a monotonic FCurve Bezier segment without changing its left side."""
    p0 = Vector(previous.co)
    p1 = Vector(previous.handle_right)
    p2 = Vector(following.handle_left)
    p3 = Vector(following.co)
    low = 0.0
    high = 1.0
    # Blender clamps FCurve handle X coordinates to the key interval.  Find
    # the Bezier parameter by X rather than assuming it equals the frame ratio.
    for _iteration in range(64):
        amount = (low + high) * 0.5
        if _tall_control_trim_cubic_point(p0, p1, p2, p3, amount).x < frame:
            low = amount
        else:
            high = amount
    amount = (low + high) * 0.5
    a = p0.lerp(p1, amount)
    b = p1.lerp(p2, amount)
    c = p2.lerp(p3, amount)
    d = a.lerp(b, amount)
    e = b.lerp(c, amount)
    boundary = d.lerp(e, amount)
    if abs(float(boundary.x) - float(frame)) > 0.00001:
        raise RuntimeError("Could not preserve a Bezier curve at the trim boundary.")
    return a, d, boundary


def _tall_control_trim_plan_curve_after(curve, frame):
    """Preflight one curve and capture everything needed for a lossless trim."""
    epsilon = 0.0001
    points = sorted(curve.keyframe_points, key=lambda item: float(item.co.x))
    if not points:
        return {"curve": curve, "empty": True}
    active_modifiers = [
        modifier
        for modifier in curve.modifiers
        if not bool(getattr(modifier, "mute", False))
    ]
    if active_modifiers:
        raise RuntimeError(
            "%s[%s] has active FCurve modifiers. Apply or remove them before trimming; "
            "modifiers can keep animating after the last key."
            % (curve.data_path, curve.array_index)
        )

    exact = next(
        (point for point in points if abs(float(point.co.x) - float(frame)) <= epsilon),
        None,
    )
    previous = next(
        (point for point in reversed(points) if float(point.co.x) < float(frame) - epsilon),
        None,
    )
    following = next(
        (point for point in points if float(point.co.x) > float(frame) + epsilon),
        None,
    )
    plan = {
        "curve": curve,
        "empty": False,
        "sample": float(curve.evaluate(float(frame))),
        "exact": exact,
        "previous": previous,
        "following": following,
        "mode": "EXACT" if exact else "",
    }

    if exact:
        # Removing the following key can recalculate AUTO handles on the
        # incoming segment.  Freeze their evaluated positions before mutation.
        if previous and previous.interpolation == "BEZIER":
            plan["incoming"] = (
                Vector(previous.handle_right),
                Vector(exact.handle_left),
            )
        return plan

    if previous and following:
        interpolation = previous.interpolation
        if interpolation not in {"CONSTANT", "LINEAR", "BEZIER"}:
            raise RuntimeError(
                "%s[%s] crosses frame %s with %s interpolation. Add a key at the playhead "
                "or bake that easing before trimming."
                % (curve.data_path, curve.array_index, frame, interpolation)
            )
        plan["mode"] = interpolation
        if interpolation == "BEZIER":
            plan["split"] = _tall_control_trim_split_bezier(previous, following, float(frame))
        return plan

    # A curve may start late or finish early.  Constant extrapolation can be
    # converted to a boundary key without changing the retained side.
    if curve.extrapolation != "CONSTANT":
        raise RuntimeError(
            "%s[%s] uses linear extrapolation across frame %s. Add a boundary key first."
            % (curve.data_path, curve.array_index, frame)
        )
    plan["mode"] = "TAIL" if previous else "HEAD"
    return plan


def _tall_control_trim_apply_curve_after(plan, frame):
    curve = plan["curve"]
    if plan.get("empty"):
        return 0, 0
    boundary = plan["exact"]
    inserted = 0
    if boundary is None:
        try:
            boundary = curve.keyframe_points.insert(
                frame=float(frame),
                value=float(plan["sample"]),
                options={"FAST"},
            )
        except TypeError:
            boundary = curve.keyframe_points.insert(float(frame), float(plan["sample"]))
        inserted = 1

    removed = 0
    for point in reversed(curve.keyframe_points):
        if float(point.co.x) > float(frame) + 0.0001:
            try:
                curve.keyframe_points.remove(point, fast=True)
            except TypeError:
                curve.keyframe_points.remove(point)
            removed += 1

    boundary.co.y = float(plan["sample"])
    previous = plan.get("previous")
    if plan["mode"] == "BEZIER":
        previous_right, boundary_left, calculated_boundary = plan["split"]
        if abs(float(calculated_boundary.y) - float(plan["sample"])) > 0.0001:
            raise RuntimeError("Bezier boundary evaluation changed while trimming %s." % curve.data_path)
        previous.interpolation = "BEZIER"
        previous.handle_right_type = "FREE"
        previous.handle_right = previous_right
        boundary.handle_left_type = "FREE"
        boundary.handle_left = boundary_left
    elif plan["mode"] == "EXACT" and plan.get("incoming"):
        previous_right, boundary_left = plan["incoming"]
        previous.handle_right_type = "FREE"
        previous.handle_right = previous_right
        boundary.handle_left_type = "FREE"
        boundary.handle_left = boundary_left
    elif plan["mode"] == "TAIL" and previous:
        # This interpolation was previously unused after the curve's last key.
        previous.interpolation = "CONSTANT"

    boundary.interpolation = "CONSTANT"
    boundary.handle_right_type = "FREE"
    boundary.handle_right = Vector((float(frame) + (1.0 / 3.0), float(plan["sample"])))
    curve.extrapolation = "CONSTANT"
    curve.update()
    if abs(float(curve.evaluate(float(frame))) - float(plan["sample"])) > 0.0001:
        raise RuntimeError("A curve changed at the Tall clip trim boundary.")
    if abs(float(curve.evaluate(float(frame) + 100.0)) - float(plan["sample"])) > 0.0001:
        raise RuntimeError("A curve did not hold after the Tall clip trim boundary.")
    return inserted, removed


def _tall_control_trim_marker_snapshot(action):
    return [(marker.name, int(marker.frame)) for marker in action.pose_markers]


def _tall_control_trim_restore_markers(action, snapshot):
    for marker in reversed(action.pose_markers):
        action.pose_markers.remove(marker)
    for name, frame in snapshot:
        action.pose_markers.new(name).frame = int(frame)


def _trim_active_tall_control_clip_after(context, rig=None, frame=None):
    """Trim a linked Tall control/support set after ``frame``, keeping it."""
    rig = rig or _find_tall_toon_control_rig(context)
    if not rig:
        raise RuntimeError("Prepare the Tall Toon IK rig first.")
    if _tall_rig_stock_preview_active(rig):
        raise RuntimeError("Convert Stock Preview to Controls, or Return to Controls, before trimming.")
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Resume Controls before trimming the active clip.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError("Use Upgrade Tall Toon Rig before trimming the active clip.")

    control_action = _validate_active_tall_control_clip_set(context, rig)
    if not control_action or not bool(control_action.get(TALL_TOON_CONTROL_CLIP_TAG)):
        raise RuntimeError("Create or activate a linked Tall Control Clip before trimming.")
    support_names = _tall_control_clip_support_actions(control_action)
    support_actions = {
        part: bpy.data.actions.get(support_names.get(part, ""))
        for part in PARTS
    }
    missing = [part for part in PARTS if support_actions[part] is None]
    if missing:
        raise RuntimeError("Tall control clip is missing support action(s): %s" % ", ".join(missing))
    actions = [control_action] + [support_actions[part] for part in PARTS]
    if len({id(action) for action in actions}) != len(actions):
        raise RuntimeError("The active Tall clip reuses an action in more than one linked slot.")

    parts = _tall_rig_parts_from_metadata(context, rig)
    for obj in [rig] + [parts[part] for part in PARTS]:
        animation_data = obj.animation_data
        if animation_data and getattr(animation_data, "use_tweak_mode", False):
            raise RuntimeError("Exit NLA Tweak Mode before trimming the active Tall clip.")

    scene = context.scene
    settings = scene.toon_anim_settings
    frame = int(scene.frame_current if frame is None else frame)
    clip_start = int(control_action.get("toon_tall_control_frame_start", scene.frame_start))
    clip_end = int(control_action.get("toon_tall_control_frame_end", scene.frame_end))
    if clip_end < clip_start:
        raise RuntimeError("The active Tall clip has an invalid stored frame range.")
    if not clip_start <= frame <= clip_end:
        raise RuntimeError(
            "Frame %s is outside the active Tall clip range %s-%s."
            % (frame, clip_start, clip_end)
        )

    # Preflight every curve before touching any of the four linked actions.
    plans = {
        action: [
            _tall_control_trim_plan_curve_after(curve, frame)
            for curve in action.fcurves
        ]
        for action in actions
    }
    key_snapshots = {
        action: _anim_splice_snapshot_action_keys(action)
        for action in actions
    }
    marker_snapshots = {
        action: _tall_control_trim_marker_snapshot(action)
        for action in actions
    }
    old_state = {
        "frame_start": int(scene.frame_start),
        "frame_end": int(scene.frame_end),
        "frame_current": int(scene.frame_current),
        "subframe": float(getattr(scene, "frame_subframe", 0.0)),
        "clip_start": int(control_action.get("toon_tall_control_frame_start", clip_start)),
        "clip_end": int(control_action.get("toon_tall_control_frame_end", clip_end)),
        "splice_start": int(settings.anim_splice_start),
        "splice_end": int(settings.anim_splice_end),
        "use_preview_range": bool(scene.use_preview_range),
        "preview_start": int(scene.frame_preview_start),
        "preview_end": int(scene.frame_preview_end),
    }

    inserted = 0
    removed = 0
    try:
        for action in actions:
            for plan in plans[action]:
                curve_inserted, curve_removed = _tall_control_trim_apply_curve_after(plan, frame)
                inserted += curve_inserted
                removed += curve_removed
            for marker in reversed(action.pose_markers):
                if int(marker.frame) > frame:
                    action.pose_markers.remove(marker)

        control_action["toon_tall_control_frame_start"] = clip_start
        control_action["toon_tall_control_frame_end"] = frame
        scene.frame_start = clip_start
        scene.frame_end = frame
        scene.frame_set(frame)
        if scene.use_preview_range:
            scene.frame_preview_start = clip_start
            scene.frame_preview_end = frame
        settings.anim_splice_start = min(max(int(settings.anim_splice_start), clip_start), frame)
        settings.anim_splice_end = min(
            max(int(settings.anim_splice_end), int(settings.anim_splice_start)),
            frame,
        )
        context.view_layer.update()
    except Exception:
        for action in actions:
            try:
                _anim_splice_restore_action_keys(action, key_snapshots[action])
                _tall_control_trim_restore_markers(action, marker_snapshots[action])
            except Exception as restore_error:
                print(
                    "[Toon Anim] Could not roll back %s after trim failure: %s"
                    % (action.name, restore_error)
                )
        control_action["toon_tall_control_frame_start"] = old_state["clip_start"]
        control_action["toon_tall_control_frame_end"] = old_state["clip_end"]
        scene.frame_start = old_state["frame_start"]
        scene.frame_end = old_state["frame_end"]
        scene.use_preview_range = old_state["use_preview_range"]
        scene.frame_preview_start = old_state["preview_start"]
        scene.frame_preview_end = old_state["preview_end"]
        scene.frame_set(old_state["frame_current"], subframe=old_state["subframe"])
        settings.anim_splice_start = old_state["splice_start"]
        settings.anim_splice_end = old_state["splice_end"]
        context.view_layer.update()
        raise
    return control_action, actions, inserted, removed


def _tall_control_clear_plan_curve(curve, frame):
    active_modifiers = [
        modifier
        for modifier in curve.modifiers
        if not bool(getattr(modifier, "mute", False))
    ]
    if active_modifiers:
        raise RuntimeError(
            "%s[%s] has active FCurve modifiers. Apply or remove them before clearing; "
            "modifiers can keep animating after the last key."
            % (curve.data_path, curve.array_index)
        )
    if not curve.keyframe_points:
        # An empty FCurve contributes no evaluated animation.  Leaving it empty
        # is safer than guessing a property default (scale and quaternion
        # defaults are not zero).
        return {"curve": curve, "empty": True}
    return {
        "curve": curve,
        "empty": False,
        "sample": float(curve.evaluate(float(frame))),
    }


def _tall_control_clear_apply_curve(plan, frame):
    curve = plan["curve"]
    if plan.get("empty"):
        return 0, 0
    removed = 0
    for point in reversed(curve.keyframe_points):
        try:
            curve.keyframe_points.remove(point, fast=True)
        except TypeError:
            curve.keyframe_points.remove(point)
        removed += 1
    try:
        boundary = curve.keyframe_points.insert(
            frame=float(frame),
            value=float(plan["sample"]),
            options={"FAST"},
        )
    except TypeError:
        boundary = curve.keyframe_points.insert(float(frame), float(plan["sample"]))
    boundary.type = "KEYFRAME"
    boundary.interpolation = "CONSTANT"
    boundary.handle_left_type = "FREE"
    boundary.handle_right_type = "FREE"
    boundary.handle_left = Vector((float(frame) - (1.0 / 3.0), float(plan["sample"])))
    boundary.handle_right = Vector((float(frame) + (1.0 / 3.0), float(plan["sample"])))
    curve.extrapolation = "CONSTANT"
    curve.update()
    if abs(float(curve.evaluate(float(frame))) - float(plan["sample"])) > 0.0001:
        raise RuntimeError("A curve changed while clearing the Tall clip to its current pose.")
    if abs(float(curve.evaluate(float(frame) + 100.0)) - float(plan["sample"])) > 0.0001:
        raise RuntimeError("A cleared Tall clip curve did not hold its current pose.")
    return 1, removed


def _clear_active_tall_control_clip_to_current_pose(context, rig=None, frame=None):
    """Replace a linked Tall clip with one held pose at the current frame."""
    rig = rig or _find_tall_toon_control_rig(context)
    if not rig:
        raise RuntimeError("Prepare the Tall Toon IK rig first.")
    if _tall_rig_stock_preview_active(rig):
        raise RuntimeError(
            "Convert Stock Preview to Controls, or Return to Controls, before clearing the clip."
        )
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Resume Controls before clearing the active clip.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError("Use Upgrade Tall Toon Rig before clearing the active clip.")

    control_action = _validate_active_tall_control_clip_set(context, rig)
    if not control_action or not bool(control_action.get(TALL_TOON_CONTROL_CLIP_TAG)):
        raise RuntimeError("Create or activate a linked Tall Control Clip before clearing it.")
    support_names = _tall_control_clip_support_actions(control_action)
    support_actions = {
        part: bpy.data.actions.get(support_names.get(part, ""))
        for part in PARTS
    }
    missing = [part for part in PARTS if support_actions[part] is None]
    if missing:
        raise RuntimeError("Tall control clip is missing support action(s): %s" % ", ".join(missing))
    actions = [control_action] + [support_actions[part] for part in PARTS]
    if len({id(action) for action in actions}) != len(actions):
        raise RuntimeError("The active Tall clip reuses an action in more than one linked slot.")

    parts = _tall_rig_parts_from_metadata(context, rig)
    for obj in [rig] + [parts[part] for part in PARTS]:
        animation_data = obj.animation_data
        if animation_data and getattr(animation_data, "use_tweak_mode", False):
            raise RuntimeError("Exit NLA Tweak Mode before clearing the active Tall clip.")

    scene = context.scene
    settings = scene.toon_anim_settings
    frame = int(scene.frame_current if frame is None else frame)
    clip_start = int(control_action.get("toon_tall_control_frame_start", scene.frame_start))
    clip_end = int(control_action.get("toon_tall_control_frame_end", scene.frame_end))
    if clip_end < clip_start:
        raise RuntimeError("The active Tall clip has an invalid stored frame range.")
    if not clip_start <= frame <= clip_end:
        raise RuntimeError(
            "Frame %s is outside the active Tall clip range %s-%s."
            % (frame, clip_start, clip_end)
        )

    # Sampling and modifier checks finish for every curve before any action is
    # changed, so a preflight failure cannot partially clear a linked set.
    plans = {
        action: [
            _tall_control_clear_plan_curve(curve, frame)
            for curve in action.fcurves
        ]
        for action in actions
    }
    key_snapshots = {
        action: _anim_splice_snapshot_action_keys(action)
        for action in actions
    }
    marker_snapshots = {
        action: _tall_control_trim_marker_snapshot(action)
        for action in actions
    }
    old_state = {
        "frame_start": int(scene.frame_start),
        "frame_end": int(scene.frame_end),
        "frame_current": int(scene.frame_current),
        "subframe": float(getattr(scene, "frame_subframe", 0.0)),
        "clip_start": int(control_action.get("toon_tall_control_frame_start", clip_start)),
        "clip_end": int(control_action.get("toon_tall_control_frame_end", clip_end)),
        "splice_start": int(settings.anim_splice_start),
        "splice_end": int(settings.anim_splice_end),
        "use_preview_range": bool(scene.use_preview_range),
        "preview_start": int(scene.frame_preview_start),
        "preview_end": int(scene.frame_preview_end),
    }

    inserted = 0
    removed = 0
    try:
        for action in actions:
            for plan in plans[action]:
                curve_inserted, curve_removed = _tall_control_clear_apply_curve(plan, frame)
                inserted += curve_inserted
                removed += curve_removed
            for marker in reversed(action.pose_markers):
                action.pose_markers.remove(marker)

        control_action["toon_tall_control_frame_start"] = frame
        control_action["toon_tall_control_frame_end"] = frame
        scene.frame_start = frame
        scene.frame_end = frame
        scene.frame_set(frame)
        if scene.use_preview_range:
            scene.frame_preview_start = frame
            scene.frame_preview_end = frame
        settings.anim_splice_start = frame
        settings.anim_splice_end = frame
        context.view_layer.update()
    except Exception:
        for action in actions:
            try:
                _anim_splice_restore_action_keys(action, key_snapshots[action])
                _tall_control_trim_restore_markers(action, marker_snapshots[action])
            except Exception as restore_error:
                print(
                    "[Toon Anim] Could not roll back %s after clear failure: %s"
                    % (action.name, restore_error)
                )
        control_action["toon_tall_control_frame_start"] = old_state["clip_start"]
        control_action["toon_tall_control_frame_end"] = old_state["clip_end"]
        scene.frame_start = old_state["frame_start"]
        scene.frame_end = old_state["frame_end"]
        scene.use_preview_range = old_state["use_preview_range"]
        scene.frame_preview_start = old_state["preview_start"]
        scene.frame_preview_end = old_state["preview_end"]
        scene.frame_set(old_state["frame_current"], subframe=old_state["subframe"])
        settings.anim_splice_start = old_state["splice_start"]
        settings.anim_splice_end = old_state["splice_end"]
        context.view_layer.update()
        raise
    return control_action, actions, inserted, removed


def _tall_rig_action_has_driver_corrections(action):
    if not action:
        return False
    marker = 'pose.bones["%s' % TALL_TOON_RIG_DRIVER_PREFIX
    return any(curve.data_path.startswith(marker) for curve in action.fcurves)


def _tall_rig_driver_baselines(context, rig, parts):
    driver_map = _tall_rig_driver_map(parts)
    raw = rig.get(TALL_TOON_RIG_DRIVER_BASELINES_PROP, "")
    if raw:
        try:
            stored = json.loads(raw)
            baselines = {
                tuple(key.split("::", 1)): _matrix_from_flat_list(values)
                for key, values in stored.items()
            }
            if all((part, bone) in baselines for part, mapping in driver_map.items() for bone in mapping):
                return baselines
        except Exception:
            pass

    current_action = rig.animation_data.action if rig.animation_data else None
    if _tall_rig_action_has_driver_corrections(current_action):
        raise RuntimeError(
            "This rig has correction keys but no stored baseline. Activate its original TT_Tall_Toon_Controls action first."
        )
    deltas = []
    for part, mapping in driver_map.items():
        for deform_name in mapping:
            delta = _tall_rig_driver_delta(rig, part, deform_name)
            deltas.append((delta, bool(delta.mute)))
            delta.mute = True
    context.view_layer.update()
    baselines = {}
    try:
        for part, mapping in driver_map.items():
            for deform_name in mapping:
                driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
                baselines[(part, deform_name)] = _tall_world_pose_matrix(rig, driver_name).copy()
    finally:
        for delta, old_mute in deltas:
            delta.mute = old_mute
        context.view_layer.update()
    rig[TALL_TOON_RIG_DRIVER_BASELINES_PROP] = json.dumps(
        {"%s::%s" % key: _matrix_to_flat_list(matrix) for key, matrix in baselines.items()},
        sort_keys=True,
    )
    return baselines


def _remove_objects_and_empty_collections(objects):
    collections = set()
    for obj in list(objects):
        if obj.name not in bpy.data.objects:
            continue
        for collection in obj.users_collection:
            collections.add(collection)
        bpy.data.objects.remove(obj, do_unlink=True)

    for collection in sorted(collections, key=lambda col: col.name):
        if collection.name not in bpy.data.collections:
            continue
        if collection.objects or collection.children:
            continue
        if not (collection.name.startswith("Toon_") or collection.get("toon_managed_body_part")):
            continue
        try:
            bpy.data.collections.remove(collection, do_unlink=True)
        except TypeError:
            bpy.data.collections.remove(collection)


def _purge_unused_toon_actions():
    removed = 0
    for action in list(bpy.data.actions):
        if action.users == 0 and action.name.startswith("Toon_"):
            bpy.data.actions.remove(action)
            removed += 1
    return removed


def _bind_animation_triplet(context, selected):
    scene = context.scene
    settings = scene.toon_anim_settings
    if selected.kind != "animation":
        raise RuntimeError("Selected asset is a model, not an animation.")

    wanted, used_fallback = _select_matching_animation_assets(scene, selected, settings.body, settings.bottom)
    if not wanted:
        raise RuntimeError("No matching animation parts found.")

    missing_armatures = []
    bound = 0
    bound_actions = []
    max_frame = 0
    skipped_channels = 0
    for asset in sorted(wanted, key=lambda a: _part_rank(a.part)):
        armature = _latest_part_armature(context, asset.body, asset.bottom, asset.part)
        if not armature:
            armature = _latest_part_armature_for_settings(context, asset.part)
        if not armature:
            missing_armatures.append(asset.part)
            continue

        egg = _ensure_egg(settings, asset.abs_path)
        actions, bundle_actions, messages = _build_animation_actions_for_armature(egg, armature)
        skipped_channels += sum(1 for level, msg in messages if level == "WARNING" and "non-existent joint" in msg)

        bundle_name = armature.get("toon_bundle") or _strip_blender_suffix(armature.name)
        action = bundle_actions.get(bundle_name)
        if not action and len(bundle_actions) == 1:
            action = next(iter(bundle_actions.values()))
        if not action and actions:
            action = actions[0]
        if not action:
            raise RuntimeError("No Blender action was created from %s" % egg)

        _rename_action(action, asset)
        _bind_action(armature, action)
        _auto_repair_leg_action_feet(context, armature, duplicate=False)
        bound_actions.append((action, asset))
        max_frame = max(max_frame, _action_frame_end(action))
        bound += 1

    if missing_armatures:
        raise RuntimeError("Import the full Toon model first; missing armature(s): %s." % ", ".join(sorted(set(missing_armatures))))
    if bound == 0:
        raise RuntimeError("No actions were bound. Import a matching full Toon model first.")

    scene.frame_start = 0
    scene.frame_end = max(1, max_frame)
    scene.frame_set(scene.frame_start)
    removed_actions = _purge_unused_toon_actions()
    for action, asset in bound_actions:
        _rename_action(action, asset)
    settings.last_loaded_custom_anim_mode = ""
    return bound, used_fallback, skipped_channels, removed_actions


def _bind_animation_triplet_with_tall_preview(context, selected):
    """Bind stock actions normally, but protect and suspend a live Tall rig."""
    rig = _find_tall_toon_control_rig(context) or _ensure_tall_toon_control_rig(
        context,
        strict=False,
        focus=False,
    )
    if not rig:
        return _bind_animation_triplet(context, selected)
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Resume Tall Toon Controls before loading a stock animation.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError("Use Upgrade Tall Toon Rig before loading a stock animation.")

    parts = _tall_rig_parts_from_metadata(context, rig)
    already_previewing = _tall_rig_stock_preview_active(rig)
    rollback = {}
    for part, armature in parts.items():
        action = armature.animation_data.action if armature.animation_data else None
        rollback[part] = (action, bool(action.use_fake_user) if action else False)
        if action:
            action.use_fake_user = True
    old_range = (context.scene.frame_start, context.scene.frame_end, context.scene.frame_current)
    _state, started = _begin_tall_rig_stock_preview(context, rig)
    try:
        result = _bind_animation_triplet(context, selected)
    except Exception:
        if started:
            _return_from_tall_rig_stock_preview(context, rig, restore_actions=True)
        elif already_previewing:
            for part, (action, old_fake_user) in rollback.items():
                armature = parts[part]
                animation_data = armature.animation_data or armature.animation_data_create()
                _reset_armature_pose(armature)
                animation_data.action = action
                if action:
                    action.use_fake_user = old_fake_user
            context.scene.frame_start = int(old_range[0])
            context.scene.frame_end = int(old_range[1])
            context.scene.frame_set(int(old_range[2]))
            context.view_layer.update()
        raise
    if already_previewing:
        active_actions = {
            armature.animation_data.action
            for armature in parts.values()
            if armature.animation_data and armature.animation_data.action
        }
        for action, old_fake_user in rollback.values():
            if not action or action in active_actions:
                continue
            action.use_fake_user = old_fake_user
            if action.users == 0:
                try:
                    bpy.data.actions.remove(action, do_unlink=True)
                except TypeError:
                    if action.users == 0:
                        bpy.data.actions.remove(action)
    _set_tall_rig_stock_preview_label(rig, selected.name)
    return result


def _tall_rigid_matrix(matrix):
    return Matrix.Translation(matrix.translation) @ matrix.to_quaternion().to_matrix().to_4x4()


def _tall_set_control_world(context, rig, bone_name, matrix, previous_eulers=None):
    pose_bone = rig.pose.bones[bone_name]
    pose_bone.matrix = rig.matrix_world.inverted_safe() @ _tall_rigid_matrix(matrix)
    location, rotation, _scale = pose_bone.matrix_basis.decompose()
    previous = previous_eulers.get(bone_name) if previous_eulers is not None else None
    euler = rotation.to_euler("XYZ", previous) if previous is not None else rotation.to_euler("XYZ")
    pose_bone.location = location
    pose_bone.rotation_mode = "XYZ"
    pose_bone.rotation_euler = euler
    pose_bone.scale = (1.0, 1.0, 1.0)
    if previous_eulers is not None:
        previous_eulers[bone_name] = euler.copy()
    context.view_layer.update()


def _tall_set_pole_world(context, rig, bone_name, location, previous_eulers=None):
    matrix = _tall_world_pose_matrix(rig, bone_name)
    matrix.translation = Vector(location)
    _tall_set_control_world(context, rig, bone_name, matrix, previous_eulers=previous_eulers)


def _tall_matrix_error(actual, expected):
    translation = (actual.translation - expected.translation).length
    rotation = math.degrees(actual.to_quaternion().rotation_difference(expected.to_quaternion()).angle)
    rotation = min(abs(rotation), abs(360.0 - rotation))
    scale = (actual.to_scale() - expected.to_scale()).length
    return translation, rotation, scale


def _retarget_tall_rig_stock_preview(context, rig):
    """Convert the active stock preview into dense, editable Tall Rig keys."""
    preview_state = _tall_rig_stock_preview_state(rig)
    if not preview_state:
        raise RuntimeError("Load or select a Toon Assets animation first to enter Stock Preview.")
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Resume Controls before converting a stock animation.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError("Use Upgrade Tall Toon Rig before converting stock animation.")

    scene = context.scene
    parts = _tall_rig_parts_from_metadata(context, rig)
    support_actions = {}
    for part in PARTS:
        animation_data = parts[part].animation_data
        action = animation_data.action if animation_data else None
        if not action:
            raise RuntimeError("The stock preview has no %s action to convert." % part)
        support_actions[part] = action

    source_start = min(_action_frame_start(action) for action in support_actions.values())
    source_end = max(_action_frame_end(action) for action in support_actions.values())
    if source_end < source_start:
        source_start, source_end = source_end, source_start
    frame_count = int(source_end - source_start) + 1
    if frame_count < 1:
        raise RuntimeError("The stock preview contains no animation frames.")

    driver_map = _tall_rig_driver_map(parts)
    baselines = _tall_rig_driver_baselines(context, rig, parts)
    driver_data = {}
    delta_states = []
    for part, mapping in driver_map.items():
        for deform_name, mechanism_name in mapping.items():
            delta = _tall_rig_driver_delta(rig, part, deform_name)
            delta_states.append((delta, bool(delta.mute)))
            driver_data[(part, deform_name)] = {
                "base": baselines[(part, deform_name)].copy(),
                "initial_mechanism": delta.inverse_matrix.inverted_safe(),
                "mechanism": mechanism_name,
            }
    build_control = {
        name: rig.matrix_world @ rig.data.bones[name].matrix_local
        for name in TALL_TOON_RIG_CONTROL_NAMES
    }

    # Stock Preview already mutes these, but enforce the narrow set in case a
    # file was edited manually after preview began.
    output_records = _tall_rig_output_constraints(parts)
    for _part, _armature, _pose_bone, constraint in output_records:
        constraint.mute = True

    old_frame = int(scene.frame_current)
    old_subframe = float(getattr(scene, "frame_subframe", 0.0))
    source_frames = {}
    for frame in range(source_start, source_end + 1):
        scene.frame_set(frame)
        context.view_layer.update()
        source_frames[frame] = {
            (part, deform_name): _tall_world_pose_matrix(parts[part], deform_name).copy()
            for part, mapping in driver_map.items()
            for deform_name in mapping
        }

    old_action = rig.animation_data.action if rig.animation_data else None
    if old_action:
        old_action.use_fake_user = True
    old_pose = {pose_bone.name: pose_bone.matrix_basis.copy() for pose_bone in rig.pose.bones}
    old_rotation_modes = {pose_bone.name: pose_bone.rotation_mode for pose_bone in rig.pose.bones}
    new_action = None
    owned_support_actions = {}

    def desired_mechanism(source_matrix, part, deform_name):
        data = driver_data[(part, deform_name)]
        return source_matrix @ data["base"].inverted_safe() @ data["initial_mechanism"]

    direct_controls = (
        ("CTRL_hips", "legs", "joint_hips"),
        ("CTRL_body", "torso", "root"),
        ("CTRL_spine", "torso", "def_spineB"),
        ("CTRL_chest", "torso", "def_cageA"),
        ("CTRL_neck", "torso", "def_neck"),
        ("CTRL_head", "torso", "def_head"),
    )
    previous_eulers = {}
    try:
        source_label = preview_state.get("source_label") or "stock-animation"
        safe_label = re.sub(r"[^A-Za-z0-9_.-]+", "_", source_label).strip("._-") or "stock-animation"
        new_action = bpy.data.actions.new("TT_Clip_%s" % safe_label)
        new_action.use_fake_user = True
        if not rig.animation_data:
            rig.animation_data_create()
        rig.animation_data.action = None
        for control_name in TALL_TOON_RIG_CONTROL_NAMES:
            rig.pose.bones[control_name].matrix_basis = Matrix.Identity(4)
        for side in ("L", "R"):
            pole = rig.pose.bones.get("CTRL_elbow_pole.%s" % side)
            if pole and TALL_TOON_ELBOW_BEND_PROP in pole:
                pole[TALL_TOON_ELBOW_BEND_PROP] = 0.0
        for delta, _old_mute in delta_states:
            delta.mute = True
        context.view_layer.update()
        for (part, deform_name), matrix in baselines.items():
            driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
            driver = rig.pose.bones[driver_name]
            driver.rotation_mode = "QUATERNION"
            driver.matrix = rig.matrix_world.inverted_safe() @ matrix
        for delta, old_mute in delta_states:
            delta.mute = old_mute
        rig.animation_data.action = new_action
        context.view_layer.update()

        for frame in range(source_start, source_end + 1):
            scene.frame_set(frame)
            for control_name in TALL_TOON_RIG_CONTROL_NAMES:
                rig.pose.bones[control_name].matrix_basis = Matrix.Identity(4)
            for side in ("L", "R"):
                pole = rig.pose.bones.get("CTRL_elbow_pole.%s" % side)
                if pole and TALL_TOON_ELBOW_BEND_PROP in pole:
                    pole[TALL_TOON_ELBOW_BEND_PROP] = 0.0
            context.view_layer.update()
            desired = source_frames[frame]

            hips_world = desired_mechanism(
                desired[("legs", "joint_hips")],
                "legs",
                "joint_hips",
            )
            hips_initial = driver_data[("legs", "joint_hips")]["initial_mechanism"]
            master_world = hips_world @ hips_initial.inverted_safe() @ build_control["CTRL_master"]
            _tall_set_control_world(
                context,
                rig,
                "CTRL_master",
                master_world,
                previous_eulers=previous_eulers,
            )

            for control_name, part, deform_name in direct_controls:
                _tall_set_control_world(
                    context,
                    rig,
                    control_name,
                    desired_mechanism(desired[(part, deform_name)], part, deform_name),
                    previous_eulers=previous_eulers,
                )

            for side, source_side in (("L", "left"), ("R", "right")):
                shoulder_name = "def_%s_shoulder" % source_side
                wrist_name = "def_%s_wrist" % source_side
                shoulder = desired_mechanism(desired[("torso", shoulder_name)], "torso", shoulder_name)
                wrist = desired_mechanism(desired[("torso", wrist_name)], "torso", wrist_name)
                _tall_set_control_world(
                    context,
                    rig,
                    "CTRL_hand_ik.%s" % side,
                    wrist,
                    previous_eulers=previous_eulers,
                )
                elbow_pole_name = "CTRL_elbow_pole.%s" % side
                shoulder_initial = driver_data[("torso", shoulder_name)]["initial_mechanism"]
                elbow_pole = shoulder @ (
                    shoulder_initial.inverted_safe() @ build_control[elbow_pole_name].translation
                )
                _tall_set_pole_world(
                    context,
                    rig,
                    elbow_pole_name,
                    elbow_pole,
                    previous_eulers=previous_eulers,
                )

                hip_name = "def_%s_hip" % source_side
                ankle_name = "def_%s_ankle" % source_side
                hip = desired_mechanism(desired[("legs", hip_name)], "legs", hip_name)
                ankle = desired_mechanism(desired[("legs", ankle_name)], "legs", ankle_name)
                _tall_set_control_world(
                    context,
                    rig,
                    "CTRL_foot_ik.%s" % side,
                    ankle,
                    previous_eulers=previous_eulers,
                )
                knee_pole_name = "CTRL_knee_pole.%s" % side
                hip_initial = driver_data[("legs", hip_name)]["initial_mechanism"]
                knee_pole = hip @ (hip_initial.inverted_safe() @ build_control[knee_pole_name].translation)
                _tall_set_pole_world(
                    context,
                    rig,
                    knee_pole_name,
                    knee_pole,
                    previous_eulers=previous_eulers,
                )

                ball_name = "def_%s_ball" % source_side
                _tall_set_control_world(
                    context,
                    rig,
                    "CTRL_toe.%s" % side,
                    desired_mechanism(desired[("legs", ball_name)], "legs", ball_name),
                    previous_eulers=previous_eulers,
                )

            _tall_rig_insert_control_keys(rig, frame, selected_only=False)

            mechanism_world = {
                key: _tall_world_pose_matrix(rig, data["mechanism"]).copy()
                for key, data in driver_data.items()
            }
            for delta, _old_mute in delta_states:
                delta.mute = True
            context.view_layer.update()
            for (part, deform_name), data in driver_data.items():
                desired_driver_base = (
                    data["initial_mechanism"]
                    @ mechanism_world[(part, deform_name)].inverted_safe()
                    @ desired[(part, deform_name)]
                )
                driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
                driver = rig.pose.bones[driver_name]
                driver.rotation_mode = "QUATERNION"
                driver.matrix = rig.matrix_world.inverted_safe() @ desired_driver_base
                driver.keyframe_insert(data_path="location", frame=frame, group=driver_name)
                driver.keyframe_insert(data_path="rotation_quaternion", frame=frame, group=driver_name)
                driver.keyframe_insert(data_path="scale", frame=frame, group=driver_name)
            for delta, old_mute in delta_states:
                delta.mute = old_mute
            context.view_layer.update()

        for curve in new_action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
        for group in new_action.groups:
            if group.name.startswith(TALL_TOON_RIG_DRIVER_PREFIX):
                try:
                    group.show_expanded = False
                    group.lock = True
                except Exception:
                    pass

        # Validate the generated driver output while the stock skeleton remains
        # in preview mode.  The original part constraints are a direct copy of
        # these matrices, so this also validates the committed visible pose.
        maximum_error = [0.0, 0.0, 0.0]
        for frame in range(source_start, source_end + 1):
            scene.frame_set(frame)
            context.view_layer.update()
            for (part, deform_name), expected in source_frames[frame].items():
                driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
                error = _tall_matrix_error(_tall_world_pose_matrix(rig, driver_name), expected)
                maximum_error = [max(maximum_error[index], error[index]) for index in range(3)]

        if old_action:
            new_action["toon_tall_previous_control_action"] = old_action.name
        owned_support_actions = {
            part: source_action.copy()
            for part, source_action in support_actions.items()
        }
        for part, owned_action in owned_support_actions.items():
            owned_action.name = "TT_INTERNAL_Output_%s_%s" % (safe_label, part)
        _stripped_support_curves, remaining_support_curves = _strip_tall_support_curves_covered_by_rig(
            rig,
            parts,
            owned_support_actions,
        )
        _tag_tall_control_clip(
            new_action,
            owned_support_actions,
            source_label,
            source_start,
            source_end,
        )
        _tall_configure_active_action(rig, new_action)
        for part in PARTS:
            _tall_configure_active_action(
                parts[part],
                owned_support_actions[part],
                reset_pose=True,
            )
        scene.frame_start = int(source_start)
        scene.frame_end = int(source_end)
        scene.frame_set(int(source_start))
        context.scene.toon_anim_settings.tall_control_clip_action = new_action.name
        _return_from_tall_rig_stock_preview(context, rig, restore_actions=False)
        # The converted clip is now the driver.  The preview return restores
        # the pre-preview constraint mutes, which are all muted when the load
        # started from bone-first mode, so force the outputs live here.
        _tall_rig_set_output_constraints_muted(context, parts, False)
        for source_action in support_actions.values():
            if source_action.users == 0 and not source_action.use_fake_user:
                try:
                    bpy.data.actions.remove(source_action, do_unlink=True)
                except TypeError:
                    try:
                        if source_action.users == 0:
                            bpy.data.actions.remove(source_action)
                    except Exception as cleanup_error:
                        print("[Toon Anim] Could not clean temporary source action: %s" % cleanup_error)
                except Exception as cleanup_error:
                    print("[Toon Anim] Could not clean temporary source action: %s" % cleanup_error)
        context.view_layer.update()
        new_action["toon_tall_internal_support_curve_count"] = int(remaining_support_curves)
        return new_action, frame_count, maximum_error
    except Exception:
        for delta, old_mute in delta_states:
            delta.mute = old_mute
        if not rig.animation_data:
            rig.animation_data_create()
        rig.animation_data.action = old_action
        if _tall_rig_stock_preview_active(rig):
            for part in PARTS:
                _tall_configure_active_action(parts[part], support_actions[part], reset_pose=True)
        for name, matrix_basis in old_pose.items():
            pose_bone = rig.pose.bones.get(name)
            if pose_bone:
                pose_bone.rotation_mode = old_rotation_modes.get(name, pose_bone.rotation_mode)
                pose_bone.matrix_basis = matrix_basis
        if new_action:
            new_action.use_fake_user = False
            try:
                bpy.data.actions.remove(new_action, do_unlink=True)
            except TypeError:
                if new_action.users == 0:
                    bpy.data.actions.remove(new_action)
        for owned_action in owned_support_actions.values():
            owned_action.use_fake_user = False
            if owned_action.users == 0:
                try:
                    bpy.data.actions.remove(owned_action, do_unlink=True)
                except TypeError:
                    if owned_action.users == 0:
                        bpy.data.actions.remove(owned_action)
        scene.frame_set(old_frame, subframe=old_subframe)
        context.view_layer.update()
        raise


def _reset_tall_rig_pose_to_baseline(context, rig, parts, baselines=None):
    baselines = baselines or _tall_rig_driver_baselines(context, rig, parts)
    if not rig.animation_data:
        rig.animation_data_create()
    rig.animation_data.action = None
    for control_name in TALL_TOON_RIG_CONTROL_NAMES:
        pose_bone = rig.pose.bones.get(control_name)
        if pose_bone:
            pose_bone.rotation_mode = "XYZ"
            pose_bone.matrix_basis = Matrix.Identity(4)
    for side in ("L", "R"):
        pole = rig.pose.bones.get("CTRL_elbow_pole.%s" % side)
        if pole and TALL_TOON_ELBOW_BEND_PROP in pole:
            pole[TALL_TOON_ELBOW_BEND_PROP] = 0.0
    delta_states = []
    for part, mapping in _tall_rig_driver_map(parts).items():
        for deform_name in mapping:
            delta = _tall_rig_driver_delta(rig, part, deform_name)
            delta_states.append((delta, bool(delta.mute)))
            delta.mute = True
    context.view_layer.update()
    try:
        for (part, deform_name), matrix in baselines.items():
            driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
            driver = rig.pose.bones.get(driver_name)
            if not driver:
                continue
            driver.rotation_mode = "QUATERNION"
            driver.matrix = rig.matrix_world.inverted_safe() @ matrix
    finally:
        for delta, old_mute in delta_states:
            delta.mute = old_mute
        context.view_layer.update()


# ---------------------------------------------------------------------------
# Bone-first workflow: the Toon part bones own the animation as one ordinary
# set of keyframes, and the Tall IK rig is a keyless posing helper ("IK
# Assist").  Posing with the controls, then keying, folds the solved pose into
# plain bone keys, so the dope sheet never mixes IK-control keys with hidden
# driver-correction keys.
# ---------------------------------------------------------------------------


def _tall_rig_ik_assist_active(rig):
    return bool(rig and rig.get(TALL_TOON_IK_ASSIST_PROP))


def _tall_rig_set_output_constraints_muted(context, parts, muted):
    for _part, _armature, _pose_bone, constraint in _tall_rig_output_constraints(parts):
        constraint.mute = bool(muted)
    context.view_layer.update()


def _tall_reset_control_pose(rig):
    for control_name in TALL_TOON_RIG_CONTROL_NAMES:
        pose_bone = rig.pose.bones.get(control_name)
        if pose_bone:
            pose_bone.matrix_basis = Matrix.Identity(4)
    for side in ("L", "R"):
        pole = rig.pose.bones.get("CTRL_elbow_pole.%s" % side)
        if pole and TALL_TOON_ELBOW_BEND_PROP in pole:
            pole[TALL_TOON_ELBOW_BEND_PROP] = 0.0


def _tall_rig_sample_part_world(parts, driver_map=None):
    driver_map = driver_map or _tall_rig_driver_map(parts)
    return {
        (part, bone): _tall_world_pose_matrix(parts[part], bone).copy()
        for part, mapping in driver_map.items()
        for bone in mapping
    }


def _tall_discard_rig_action_keys(rig):
    """The helper rig never owns keys in bone-first mode; drop strays (auto-key)."""
    animation_data = rig.animation_data
    if not animation_data or not animation_data.action:
        return
    action = animation_data.action
    if bool(action.get(TALL_TOON_CONTROL_CLIP_TAG)):
        action.use_fake_user = True
        animation_data.action = None
        return
    animation_data.action = None
    if action.users == 0 and not action.use_fake_user:
        try:
            bpy.data.actions.remove(action, do_unlink=True)
        except TypeError:
            if action.users == 0:
                bpy.data.actions.remove(action)


def _tall_rig_snap_controls_to_pose(context, rig, parts, desired):
    """Pose the IK controls and the unkeyed driver offsets so the rig-driven
    output reproduces the given world-space part pose exactly.

    Same math as the stock retarget, restricted to one frame, and inserting no
    keyframes anywhere."""
    driver_map = _tall_rig_driver_map(parts)
    baselines = _tall_rig_driver_baselines(context, rig, parts)
    driver_data = {}
    delta_states = []
    for part, mapping in driver_map.items():
        for deform_name, mechanism_name in mapping.items():
            delta = _tall_rig_driver_delta(rig, part, deform_name)
            delta_states.append((delta, bool(delta.mute)))
            driver_data[(part, deform_name)] = {
                "base": baselines[(part, deform_name)].copy(),
                "initial_mechanism": delta.inverse_matrix.inverted_safe(),
                "mechanism": mechanism_name,
            }
    build_control = {
        name: rig.matrix_world @ rig.data.bones[name].matrix_local
        for name in TALL_TOON_RIG_CONTROL_NAMES
    }

    def desired_mechanism(source_matrix, part, deform_name):
        data = driver_data[(part, deform_name)]
        return source_matrix @ data["base"].inverted_safe() @ data["initial_mechanism"]

    _tall_reset_control_pose(rig)
    try:
        for delta, _old_mute in delta_states:
            delta.mute = True
        context.view_layer.update()
        for (part, deform_name), matrix in baselines.items():
            driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
            driver = rig.pose.bones[driver_name]
            driver.rotation_mode = "QUATERNION"
            driver.matrix = rig.matrix_world.inverted_safe() @ matrix
    finally:
        for delta, old_mute in delta_states:
            delta.mute = old_mute
        context.view_layer.update()

    previous_eulers = {}
    hips_world = desired_mechanism(desired[("legs", "joint_hips")], "legs", "joint_hips")
    hips_initial = driver_data[("legs", "joint_hips")]["initial_mechanism"]
    master_world = hips_world @ hips_initial.inverted_safe() @ build_control["CTRL_master"]
    _tall_set_control_world(context, rig, "CTRL_master", master_world, previous_eulers=previous_eulers)

    for control_name, part, deform_name in (
        ("CTRL_hips", "legs", "joint_hips"),
        ("CTRL_body", "torso", "root"),
        ("CTRL_spine", "torso", "def_spineB"),
        ("CTRL_chest", "torso", "def_cageA"),
        ("CTRL_neck", "torso", "def_neck"),
        ("CTRL_head", "torso", "def_head"),
    ):
        _tall_set_control_world(
            context,
            rig,
            control_name,
            desired_mechanism(desired[(part, deform_name)], part, deform_name),
            previous_eulers=previous_eulers,
        )

    for side, source_side in (("L", "left"), ("R", "right")):
        shoulder_name = "def_%s_shoulder" % source_side
        wrist_name = "def_%s_wrist" % source_side
        shoulder = desired_mechanism(desired[("torso", shoulder_name)], "torso", shoulder_name)
        wrist = desired_mechanism(desired[("torso", wrist_name)], "torso", wrist_name)
        _tall_set_control_world(context, rig, "CTRL_hand_ik.%s" % side, wrist, previous_eulers=previous_eulers)
        elbow_pole_name = "CTRL_elbow_pole.%s" % side
        shoulder_initial = driver_data[("torso", shoulder_name)]["initial_mechanism"]
        elbow_pole = shoulder @ (shoulder_initial.inverted_safe() @ build_control[elbow_pole_name].translation)
        _tall_set_pole_world(context, rig, elbow_pole_name, elbow_pole, previous_eulers=previous_eulers)

        hip_name = "def_%s_hip" % source_side
        ankle_name = "def_%s_ankle" % source_side
        hip = desired_mechanism(desired[("legs", hip_name)], "legs", hip_name)
        ankle = desired_mechanism(desired[("legs", ankle_name)], "legs", ankle_name)
        _tall_set_control_world(context, rig, "CTRL_foot_ik.%s" % side, ankle, previous_eulers=previous_eulers)
        knee_pole_name = "CTRL_knee_pole.%s" % side
        hip_initial = driver_data[("legs", hip_name)]["initial_mechanism"]
        knee_pole = hip @ (hip_initial.inverted_safe() @ build_control[knee_pole_name].translation)
        _tall_set_pole_world(context, rig, knee_pole_name, knee_pole, previous_eulers=previous_eulers)

        ball_name = "def_%s_ball" % source_side
        _tall_set_control_world(
            context,
            rig,
            "CTRL_toe.%s" % side,
            desired_mechanism(desired[("legs", ball_name)], "legs", ball_name),
            previous_eulers=previous_eulers,
        )

    mechanism_world = {
        key: _tall_world_pose_matrix(rig, data["mechanism"]).copy()
        for key, data in driver_data.items()
    }
    try:
        for delta, _old_mute in delta_states:
            delta.mute = True
        context.view_layer.update()
        for (part, deform_name), data in driver_data.items():
            desired_driver_base = (
                data["initial_mechanism"]
                @ mechanism_world[(part, deform_name)].inverted_safe()
                @ desired[(part, deform_name)]
            )
            driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
            driver = rig.pose.bones[driver_name]
            driver.rotation_mode = "QUATERNION"
            driver.matrix = rig.matrix_world.inverted_safe() @ desired_driver_base
    finally:
        for delta, old_mute in delta_states:
            delta.mute = old_mute
        context.view_layer.update()


def _tall_part_bone_depth(bone):
    depth = 0
    parent = bone.parent
    while parent:
        depth += 1
        parent = parent.parent
    return depth


def _tall_ensure_part_action(armature, anim_name=None):
    animation_data = armature.animation_data or armature.animation_data_create()
    if not animation_data.action:
        part = armature.get("toon_part", "part")
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", anim_name or "toon-animation").strip("._-") or "toon-animation"
        action = bpy.data.actions.new("TT_Anim_%s_%s" % (safe, part))
        action.use_fake_user = True
        animation_data.action = action
    animation_data.action_blend_type = "REPLACE"
    animation_data.action_extrapolation = "HOLD"
    animation_data.action_influence = 1.0
    animation_data.use_nla = False
    return animation_data.action


def _tall_key_bone_pose(context, parts, frame, anim_name=None, only_selected=False, only_parts=None):
    """Store the current visible pose (IK helper included when live) as normal
    keyframes on the real Toon part bones."""
    selection = None
    if only_selected:
        selection = set()
        for part, armature in parts.items():
            for pose_bone in armature.pose.bones:
                if pose_bone.bone.select:
                    selection.add((part, pose_bone.name))
        if not selection:
            return 0
    desired = {}
    for part, armature in parts.items():
        if only_parts is not None and part not in only_parts:
            continue
        for pose_bone in armature.pose.bones:
            key = (part, pose_bone.name)
            if selection is not None and key not in selection:
                continue
            desired[key] = _tall_world_pose_matrix(armature, pose_bone.name).copy()
    records = _tall_rig_output_constraints(parts)
    old_mutes = [(record[3], bool(record[3].mute)) for record in records]
    for constraint, _old_mute in old_mutes:
        constraint.mute = True
    context.view_layer.update()
    keyed = 0
    try:
        for part, armature in parts.items():
            if only_parts is not None and part not in only_parts:
                continue
            world_inverse = armature.matrix_world.inverted_safe()
            _tall_ensure_part_action(armature, anim_name)
            by_depth = {}
            for pose_bone in armature.pose.bones:
                if (part, pose_bone.name) not in desired:
                    continue
                by_depth.setdefault(_tall_part_bone_depth(pose_bone.bone), []).append(pose_bone)
            for depth in sorted(by_depth):
                for pose_bone in by_depth[depth]:
                    pose_bone.matrix = world_inverse @ desired[(part, pose_bone.name)]
                context.view_layer.update()
            for depth in sorted(by_depth):
                for pose_bone in by_depth[depth]:
                    group = pose_bone.name
                    pose_bone.keyframe_insert(data_path="location", frame=frame, group=group)
                    if pose_bone.rotation_mode == "QUATERNION":
                        pose_bone.keyframe_insert(data_path="rotation_quaternion", frame=frame, group=group)
                    elif pose_bone.rotation_mode == "AXIS_ANGLE":
                        pose_bone.keyframe_insert(data_path="rotation_axis_angle", frame=frame, group=group)
                    else:
                        pose_bone.keyframe_insert(data_path="rotation_euler", frame=frame, group=group)
                    pose_bone.keyframe_insert(data_path="scale", frame=frame, group=group)
                    keyed += 1
    finally:
        for constraint, old_mute in old_mutes:
            constraint.mute = old_mute
        context.view_layer.update()
    return keyed


def _tall_control_clip_is_pristine(action):
    """True for a just-created clean clip: every linked curve holds <= 1 key."""
    if not action or not bool(action.get(TALL_TOON_CONTROL_CLIP_TAG)):
        return False
    curves = list(action.fcurves)
    for name in _tall_control_clip_support_actions(action).values():
        support = bpy.data.actions.get(name)
        if support:
            curves.extend(support.fcurves)
    return all(len(curve.keyframe_points) <= 1 for curve in curves)


def _tall_drop_control_clip(context, rig, parts, action):
    support_names = _tall_control_clip_support_actions(action)
    for part in PARTS:
        armature = parts.get(part)
        support = bpy.data.actions.get(support_names.get(part, ""))
        if armature and armature.animation_data and armature.animation_data.action == support:
            armature.animation_data.action = None
            _reset_armature_pose(armature)
        if support:
            support.use_fake_user = False
            if support.users == 0:
                try:
                    bpy.data.actions.remove(support, do_unlink=True)
                except TypeError:
                    if support.users == 0:
                        bpy.data.actions.remove(support)
    if rig.animation_data and rig.animation_data.action == action:
        rig.animation_data.action = None
    action.use_fake_user = False
    if action.users == 0:
        try:
            bpy.data.actions.remove(action, do_unlink=True)
        except TypeError:
            if action.users == 0:
                bpy.data.actions.remove(action)


def _tall_enter_bone_mode(context, rig):
    """Put the Toon part bones in charge of the animation.

    The IK rig keeps no action; a pristine just-created clip is discarded, a
    meaningful legacy clip is preserved behind a fake user."""
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Use Resume Controls (or Keep as Bone Animation) first.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError("Use Upgrade Tall Toon Rig first.")
    if _tall_rig_ik_assist_active(rig):
        _tall_ik_assist_stop(context, rig)
    parts = _tall_rig_parts_from_metadata(context, rig)
    if _tall_rig_stock_preview_active(rig):
        # Adopt the preview: the parts already own these bound actions.
        try:
            del rig[TALL_TOON_RIG_PREVIEW_STATE_PROP]
        except Exception:
            pass
    active = rig.animation_data.action if rig.animation_data else None
    if active is not None and _tall_control_clip_is_pristine(active):
        _tall_drop_control_clip(context, rig, parts, active)
    elif active is not None:
        active.use_fake_user = True
        rig.animation_data.action = None
    _tall_rig_set_output_constraints_muted(context, parts, True)
    for armature in parts.values():
        armature.hide_select = False
        try:
            del armature["toon_tall_internal_output"]
        except Exception:
            pass
    _tall_reset_control_pose(rig)
    context.view_layer.update()
    return parts


def _tall_rig_bone_mode_pending(context, rig):
    """True when only a pristine seed clip stands between us and bone mode."""
    if not rig or rig.get("toon_rig_baked_mode") or _tall_rig_stock_preview_active(rig):
        return False
    if not _tall_rig_has_live_output_constraints(context):
        return False
    action = rig.animation_data.action if rig.animation_data else None
    return _tall_control_clip_is_pristine(action)


def _tall_ik_assist_refresh(context, rig, parts=None):
    """Re-aim the helper controls at the part-bone animation on this frame."""
    parts = parts or _tall_rig_parts_from_metadata(context, rig)
    _tall_rig_set_output_constraints_muted(context, parts, True)
    try:
        desired = _tall_rig_sample_part_world(parts)
    finally:
        _tall_rig_set_output_constraints_muted(context, parts, False)
    _tall_rig_snap_controls_to_pose(context, rig, parts, desired)
    _tall_discard_rig_action_keys(rig)
    context.view_layer.update()


def _tall_ik_assist_start(context, rig):
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Use Resume Controls (or Keep as Bone Animation) before IK posing.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError("Use Upgrade Tall Toon Rig before IK posing.")
    if _tall_rig_ik_assist_active(rig):
        return _tall_rig_parts_from_metadata(context, rig)
    if _tall_rig_stock_preview_active(rig) or _tall_rig_bone_mode_pending(context, rig):
        _tall_enter_bone_mode(context, rig)
    elif _tall_rig_has_live_output_constraints(context):
        raise RuntimeError(
            "A legacy IK clip is still driving the Toon. Click 'Switch to Bone Animation' first."
        )
    parts = _tall_rig_parts_from_metadata(context, rig)
    _tall_discard_rig_action_keys(rig)
    rig[TALL_TOON_IK_ASSIST_PROP] = json.dumps({"version": 1})
    for armature in parts.values():
        armature.hide_select = True
        try:
            armature.select_set(False)
        except Exception:
            pass
    rig.hide_select = False
    _tall_ik_assist_refresh(context, rig, parts)
    _select_tall_rig_controls(context, "ALL", False)
    return parts


def _tall_ik_assist_stop(context, rig, reset_controls=True):
    try:
        parts = _tall_rig_parts_from_metadata(context, rig)
    except Exception:
        parts = None
    if parts:
        _tall_rig_set_output_constraints_muted(context, parts, True)
        for armature in parts.values():
            armature.hide_select = False
    _tall_discard_rig_action_keys(rig)
    if reset_controls:
        _tall_reset_control_pose(rig)
    try:
        del rig[TALL_TOON_IK_ASSIST_PROP]
    except Exception:
        pass
    context.view_layer.update()


_TALL_IK_ASSIST_GUARD = [False]


@persistent
def _tall_ik_assist_frame_handler(scene):
    if _TALL_IK_ASSIST_GUARD[0] or scene is None:
        return
    rigs = [
        obj
        for obj in scene.objects
        if obj.type == "ARMATURE"
        and bool(obj.get(TALL_TOON_RIG_TAG))
        and bool(obj.get(TALL_TOON_IK_ASSIST_PROP))
    ]
    if not rigs:
        return
    _TALL_IK_ASSIST_GUARD[0] = True
    try:
        context = bpy.context
        for rig in rigs:
            try:
                _tall_ik_assist_refresh(context, rig)
            except Exception as error:
                print("[Toon Anim] IK posing scrub sync failed: %s" % error)
                try:
                    _tall_ik_assist_stop(context, rig)
                except Exception:
                    pass
    finally:
        _TALL_IK_ASSIST_GUARD[0] = False


def _tall_ik_assist_remove_handler():
    for handler in list(bpy.app.handlers.frame_change_post):
        if getattr(handler, "__name__", "") == "_tall_ik_assist_frame_handler":
            bpy.app.handlers.frame_change_post.remove(handler)


def _tall_ik_assist_install_handler():
    _tall_ik_assist_remove_handler()
    bpy.app.handlers.frame_change_post.append(_tall_ik_assist_frame_handler)


def _tall_convert_ik_clip_to_bone_animation(context, rig):
    """Turn whatever the rig currently drives into plain bone keyframes."""
    scene = context.scene
    if _tall_rig_ik_assist_active(rig):
        _tall_ik_assist_stop(context, rig)
    if _tall_rig_stock_preview_active(rig):
        state = _tall_rig_stock_preview_state(rig) or {}
        label = state.get("source_label") or "stock animation"
        _tall_enter_bone_mode(context, rig)
        return label
    if rig.get("toon_rig_baked_mode"):
        payload = {}
        try:
            payload = json.loads(rig.get("toon_rig_bake_state", "{}") or "{}")
        except Exception:
            payload = {}
        for action_name in payload.get("baked_actions", []):
            action = bpy.data.actions.get(action_name)
            if not action:
                continue
            if action.name.startswith("TT_BAKED_"):
                action.name = "TT_Anim_" + action.name[len("TT_BAKED_"):]
            action.use_fake_user = True
            try:
                del action["toon_tall_rig_bake"]
            except Exception:
                pass
        try:
            del rig["toon_rig_bake_state"]
        except Exception:
            pass
        rig["toon_rig_baked_mode"] = False
        _tall_enter_bone_mode(context, rig)
        return "baked animation"
    control_action = rig.animation_data.action if rig.animation_data else None
    if (
        control_action
        and bool(control_action.get(TALL_TOON_CONTROL_CLIP_TAG))
        and not _tall_control_clip_is_pristine(control_action)
        and _tall_rig_has_live_output_constraints(context)
    ):
        start, end = _tall_control_clip_action_range(control_action)
        scene.frame_start = int(start)
        scene.frame_end = max(int(start), int(end))
        state = _begin_tall_rig_visual_bake(context, rig)
        label = control_action.name
        safe_source = label[len("TT_Clip_"):] if label.startswith("TT_Clip_") else label
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", safe_source).strip("._-") or "toon-animation"
        for armature, action in zip(state["armatures"], state["baked_actions"]):
            part = armature.get("toon_part", "part")
            action.name = "TT_Anim_%s_%s" % (safe, part)
            action.use_fake_user = True
            try:
                del action["toon_tall_rig_bake"]
            except Exception:
                pass
        control_action.use_fake_user = True
        _tall_enter_bone_mode(context, rig)
        scene.frame_set(int(scene.frame_start))
        return label
    label = control_action.name if control_action else ""
    _tall_enter_bone_mode(context, rig)
    return label


def _tall_animation_data_snapshot(obj):
    animation_data = obj.animation_data
    return {
        "had_animation_data": bool(animation_data),
        "action": animation_data.action if animation_data else None,
        "action_blend_type": getattr(animation_data, "action_blend_type", "REPLACE") if animation_data else "REPLACE",
        "action_extrapolation": getattr(animation_data, "action_extrapolation", "HOLD") if animation_data else "HOLD",
        "action_influence": float(getattr(animation_data, "action_influence", 1.0)) if animation_data else 1.0,
        "use_nla": bool(getattr(animation_data, "use_nla", True)) if animation_data else True,
    }


def _tall_configure_active_action(obj, action, reset_pose=False):
    if reset_pose:
        _reset_armature_pose(obj)
    animation_data = obj.animation_data or obj.animation_data_create()
    animation_data.action = action
    animation_data.action_blend_type = "REPLACE"
    animation_data.action_extrapolation = "HOLD"
    animation_data.action_influence = 1.0
    animation_data.use_nla = False
    return animation_data


def _tall_restore_animation_data(obj, state, reset_pose=False):
    if reset_pose:
        _reset_armature_pose(obj)
    animation_data = obj.animation_data or obj.animation_data_create()
    animation_data.action = state["action"]
    animation_data.action_blend_type = state["action_blend_type"]
    animation_data.action_extrapolation = state["action_extrapolation"]
    animation_data.action_influence = state["action_influence"]
    animation_data.use_nla = state["use_nla"]
    if not state["had_animation_data"] and not animation_data.action:
        try:
            obj.animation_data_clear()
        except Exception:
            pass


def _activate_tall_control_clip(context, action):
    rig = _find_tall_toon_control_rig(context)
    if not rig:
        raise RuntimeError("Prepare the Tall Toon IK rig first.")
    if not action or not bool(action.get(TALL_TOON_CONTROL_CLIP_TAG)):
        raise RuntimeError("Choose a Tall IK clip created by Load as Editable IK or New Clean IK Clip.")
    if int(action.get("toon_tall_control_clip_version", 0)) != TALL_TOON_CONTROL_CLIP_VERSION:
        raise RuntimeError("This Tall control clip uses an unsupported clip format version.")
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Resume Controls before switching Tall control clips.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError("Use Upgrade Tall Toon Rig before switching Tall control clips.")
    support_names = _tall_control_clip_support_actions(action)
    missing = [part for part in PARTS if not bpy.data.actions.get(support_names.get(part, ""))]
    if missing:
        raise RuntimeError("Tall control clip is missing support action(s): %s" % ", ".join(missing))
    if _tall_rig_stock_preview_active(rig):
        raise RuntimeError("Use Return to Controls before activating a different Tall control clip.")
    parts = _tall_rig_parts_from_metadata(context, rig)
    baselines = _tall_rig_driver_baselines(context, rig, parts)
    scene = context.scene
    snapshots = {"rig": _tall_animation_data_snapshot(rig)}
    snapshots.update({part: _tall_animation_data_snapshot(parts[part]) for part in PARTS})
    old_range = (scene.frame_start, scene.frame_end, scene.frame_current, float(getattr(scene, "frame_subframe", 0.0)))
    old_clip_name = scene.toon_anim_settings.tall_control_clip_action
    try:
        _reset_tall_rig_pose_to_baseline(context, rig, parts, baselines)
        for part in PARTS:
            _tall_configure_active_action(
                parts[part],
                bpy.data.actions[support_names[part]],
                reset_pose=True,
            )
        _tall_configure_active_action(rig, action)
        scene.frame_start = int(action.get("toon_tall_control_frame_start", scene.frame_start))
        scene.frame_end = int(action.get("toon_tall_control_frame_end", scene.frame_end))
        scene.frame_set(max(scene.frame_start, min(scene.frame_current, scene.frame_end)))
        scene.toon_anim_settings.tall_control_clip_action = action.name
        # An activated control clip is the driver; leaving bone-first mode
        # must bring the rig outputs back online.
        _tall_rig_set_output_constraints_muted(context, parts, False)
        context.view_layer.update()
    except Exception:
        _tall_restore_animation_data(rig, snapshots["rig"])
        for part in PARTS:
            _tall_restore_animation_data(parts[part], snapshots[part], reset_pose=True)
        scene.frame_start, scene.frame_end = int(old_range[0]), int(old_range[1])
        scene.frame_set(int(old_range[2]), subframe=old_range[3])
        scene.toon_anim_settings.tall_control_clip_action = old_clip_name
        context.view_layer.update()
        raise
    return action


def _new_tall_control_clip(context, name):
    rig = _find_tall_toon_control_rig(context)
    if not rig:
        raise RuntimeError("Prepare the Tall Toon IK rig first.")
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Resume Controls before creating a Tall control clip.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError("Use Upgrade Tall Toon Rig before creating a Tall control clip.")
    if _tall_rig_stock_preview_active(rig):
        raise RuntimeError("Use Return to Controls before creating a new Tall control clip.")
    parts = _tall_rig_parts_from_metadata(context, rig)
    baselines = _tall_rig_driver_baselines(context, rig, parts)
    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name or "new-toon-clip").strip("._-") or "new-toon-clip"
    scene = context.scene
    frame = int(scene.frame_current)
    snapshots = {"rig": _tall_animation_data_snapshot(rig)}
    snapshots.update({part: _tall_animation_data_snapshot(parts[part]) for part in PARTS})
    old_range = (scene.frame_start, scene.frame_end, scene.frame_current, float(getattr(scene, "frame_subframe", 0.0)))
    old_clip_name = scene.toon_anim_settings.tall_control_clip_action
    control_action = None
    support_actions = {}
    delta_states = []
    try:
        control_action = bpy.data.actions.new("TT_Clip_%s" % safe_name)
        support_actions = {
            part: bpy.data.actions.new("TT_INTERNAL_Output_%s_%s" % (safe_name, part))
            for part in PARTS
        }
        for created_action in (control_action,) + tuple(support_actions.values()):
            created_action.use_fake_user = True
        _tag_tall_control_clip(control_action, support_actions, safe_name, frame, frame)
        _reset_tall_rig_pose_to_baseline(context, rig, parts, baselines)
        _tall_configure_active_action(rig, control_action)
        for part in PARTS:
            _tall_configure_active_action(parts[part], support_actions[part], reset_pose=True)

        _tall_rig_insert_control_keys(rig, frame, selected_only=False)
        for part, mapping in _tall_rig_driver_map(parts).items():
            for deform_name in mapping:
                delta = _tall_rig_driver_delta(rig, part, deform_name)
                delta_states.append((delta, bool(delta.mute)))
                delta.mute = True
        context.view_layer.update()
        for (part, deform_name), matrix in baselines.items():
            driver_name = TALL_TOON_RIG_DRIVER_PREFIX + part + "__" + deform_name
            driver = rig.pose.bones[driver_name]
            driver.rotation_mode = "QUATERNION"
            driver.matrix = rig.matrix_world.inverted_safe() @ matrix
            driver.keyframe_insert(data_path="location", frame=frame, group=driver_name)
            driver.keyframe_insert(data_path="rotation_quaternion", frame=frame, group=driver_name)
            driver.keyframe_insert(data_path="scale", frame=frame, group=driver_name)
        for group in control_action.groups:
            if group.name.startswith(TALL_TOON_RIG_DRIVER_PREFIX):
                try:
                    group.show_expanded = False
                    group.lock = True
                except Exception:
                    pass
        scene.toon_anim_settings.tall_control_clip_action = control_action.name
        # A fresh control clip is the driver; leaving bone-first mode must
        # bring the rig outputs back online.
        _tall_rig_set_output_constraints_muted(context, parts, False)
        context.view_layer.update()
        return control_action, support_actions
    except Exception:
        for delta, old_mute in delta_states:
            delta.mute = old_mute
        _tall_restore_animation_data(rig, snapshots["rig"])
        for part in PARTS:
            _tall_restore_animation_data(parts[part], snapshots[part], reset_pose=True)
        scene.frame_start, scene.frame_end = int(old_range[0]), int(old_range[1])
        scene.frame_set(int(old_range[2]), subframe=old_range[3])
        scene.toon_anim_settings.tall_control_clip_action = old_clip_name
        for created_action in tuple(support_actions.values()) + ((control_action,) if control_action else ()): 
            created_action.use_fake_user = False
            if created_action.users == 0:
                try:
                    bpy.data.actions.remove(created_action, do_unlink=True)
                except TypeError:
                    if created_action.users == 0:
                        bpy.data.actions.remove(created_action)
        context.view_layer.update()
        raise
    finally:
        for delta, old_mute in delta_states:
            delta.mute = old_mute


def _custom_anim_part_to_internal(value):
    value = (value or "AUTO").lower()
    if value == "auto":
        return "auto"
    if value in PARTS:
        return value
    return "auto"


def _infer_custom_anim_metadata(filepath, part_override="auto"):
    filepath = _clean_dir(filepath)
    name = os.path.basename(filepath)
    match = TOON_FILE_RE.match(name)
    friendly_match = FRIENDLY_TOON_FILE_RE.match(name)
    body = ""
    bottom = ""
    part = ""
    anim_name = _strip_ext_for_registry(Path(name).name)

    if match:
        body = match.group("body").lower()
        bottom = match.group("bottom").lower()
        part = match.group("part").lower()
        anim_name = match.group("name")
    elif friendly_match:
        friendly = _friendly_match_metadata(friendly_match)
        body = friendly["body"]
        bottom = friendly["bottom"]
        part = friendly["part"]
        anim_name = friendly["name"]
    else:
        lower = name.lower()
        for candidate in PARTS:
            if ("_%s_" % candidate) in lower or lower.startswith(candidate + "_") or ("-%s-" % candidate) in lower:
                part = candidate
                break
        if not part and "_body_" in lower:
            part = "torso"

    if part_override and part_override != "auto":
        part = part_override

    if part not in PARTS:
        raise RuntimeError(
            "Could not tell which Toon part this animation is for. "
            "Use a filename like tt_a_chr_dgm_shorts_torso_my_anim.egg, "
            "or set Custom Part to Legs, Torso, or Head."
        )

    return {
        "filepath": filepath,
        "body": body,
        "bottom": bottom,
        "part": part,
        "name": anim_name,
    }


def _find_loaded_part_armature(context, part, body="", bottom=""):
    candidates = []

    armature = _latest_part_armature_for_settings(context, part)
    if armature:
        return armature

    if body:
        armature = _latest_part_armature(context, body, bottom or "", part)
        if armature:
            return armature

    for obj in context.scene.objects:
        if obj.type == "ARMATURE" and obj.get("toon_part") == part:
            candidates.append(obj)
    if candidates:
        return sorted(candidates, key=lambda obj: obj.name)[-1]
    return None


def _choose_action_for_armature(actions, bundle_actions, armature):
    bundle_name = armature.get("toon_bundle") or _strip_blender_suffix(armature.name)
    action = bundle_actions.get(bundle_name)
    if not action and len(bundle_actions) == 1:
        action = next(iter(bundle_actions.values()))
    if not action and actions:
        action = actions[0]
    return action


def _bind_custom_animation_file(context, filepath, part_override="auto"):
    scene = context.scene
    settings = scene.toon_anim_settings
    meta = _infer_custom_anim_metadata(filepath, part_override)
    return _bind_custom_animation_meta(context, meta)


def _bind_custom_animation_meta(context, meta):
    scene = context.scene
    settings = scene.toon_anim_settings
    armature = _find_loaded_part_armature(context, meta["part"], meta["body"], meta["bottom"])
    if not armature:
        raise RuntimeError(
            "Import the full Toon model first; no loaded %s armature was found." % meta["part"]
        )

    egg = _ensure_egg(settings, meta["filepath"])
    actions, bundle_actions, messages = _build_animation_actions_for_armature(egg, armature)
    action = _choose_action_for_armature(actions, bundle_actions, armature)
    if not action:
        raise RuntimeError("No Blender action was created from %s" % egg)

    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", meta["name"]).strip("_") or Path(egg).stem
    action.name = "Custom_%s_%s" % (meta["part"], safe_name)
    _bind_action(armature, action)
    _auto_repair_leg_action_feet(context, armature, duplicate=False)

    max_frame = _action_frame_end(action)
    scene.frame_start = 0
    scene.frame_end = max(1, max_frame)
    scene.frame_set(scene.frame_start)

    skipped_channels = sum(1 for level, msg in messages if level == "WARNING" and "non-existent joint" in msg)
    _purge_unused_toon_actions()
    return meta, action, skipped_channels


def _custom_anim_scan_sort_key(meta):
    return (_part_rank(meta["part"]), _asset_path_rank(meta["filepath"]))


def _custom_anim_settings_match_sort_key(settings, meta):
    candidates = _part_asset_candidates(settings, meta["part"]) if settings else []
    body_bottom = (meta["body"], meta["bottom"])
    try:
        candidate_rank = candidates.index(body_bottom)
    except ValueError:
        candidate_rank = len(candidates) + 1
    return (
        _part_rank(meta["part"]),
        candidate_rank,
        _asset_path_rank(meta["filepath"]),
        meta["filepath"].lower(),
    )


def _find_custom_animation_set_files(folder, anim_name, settings=None):
    folder = _clean_dir(folder)
    if not folder or not os.path.isdir(folder):
        raise RuntimeError("Choose a Custom Anim Folder first.")
    anim_name = (anim_name or "").strip()
    if not anim_name:
        raise RuntimeError("Enter a Custom Anim Name first, like hammer_pullout_A or hammer_slam_B.")

    matches = []
    for dirpath, _dirs, files in os.walk(folder):
        for filename in files:
            m = TOON_FILE_RE.match(filename)
            friendly_match = FRIENDLY_TOON_FILE_RE.match(filename)
            if not m and not friendly_match:
                continue
            file_anim_name = m.group("name") if m else friendly_match.group("name")
            if file_anim_name.lower() != anim_name.lower():
                continue
            if file_anim_name in MODEL_LODS:
                continue
            path = os.path.join(dirpath, filename)
            meta = _infer_custom_anim_metadata(path, "auto")
            matches.append(meta)

    if not matches:
        raise RuntimeError("No split Toon animation files named %s were found in %s." % (anim_name, folder))

    by_part = {}
    for meta in sorted(matches, key=lambda item: _custom_anim_settings_match_sort_key(settings, item)):
        if meta["part"] not in by_part:
            by_part[meta["part"]] = meta
    return [by_part[part] for part in PARTS if part in by_part]


def _bind_custom_animation_set(context, folder, anim_name):
    scene = context.scene
    settings = scene.toon_anim_settings
    metas = _find_custom_animation_set_files(folder, anim_name, settings)
    bound = []
    skipped_channels = 0
    missing_parts = []
    for meta in metas:
        if not _find_loaded_part_armature(context, meta["part"], meta["body"], meta["bottom"]):
            missing_parts.append(meta["part"])
            continue
        meta, action, skipped = _bind_custom_animation_meta(context, meta)
        bound.append((meta, action))
        skipped_channels += skipped
    if not bound:
        raise RuntimeError(
            "No matching imported Toon armatures were found for %s. Import at least one of: %s."
            % (anim_name, ", ".join(meta["part"] for meta in metas))
        )

    max_frame = max((_action_frame_end(action) for _meta, action in bound), default=1)
    scene.frame_start = 0
    scene.frame_end = max(1, max_frame)
    scene.frame_set(scene.frame_start)
    return bound, skipped_channels, missing_parts


def _bind_custom_animation_set_with_tall_preview(context, folder, anim_name):
    rig = _find_tall_toon_control_rig(context) or _ensure_tall_toon_control_rig(
        context,
        strict=False,
        focus=False,
    )
    if not rig:
        return _bind_custom_animation_set(context, folder, anim_name)
    if rig.get("toon_rig_baked_mode"):
        raise RuntimeError("Resume Tall Toon Controls before loading a custom animation set.")
    if _tall_rig_needs_endpoint_upgrade(rig):
        raise RuntimeError("Use Upgrade Tall Toon Rig before loading a custom animation set.")

    metas = _find_custom_animation_set_files(folder, anim_name, context.scene.toon_anim_settings)
    found_parts = {meta["part"] for meta in metas}
    missing_files = [part for part in PARTS if part not in found_parts]
    if missing_files:
        raise RuntimeError(
            "Tall Toon conversion needs a complete custom legs/torso/head set; missing %s."
            % ", ".join(missing_files)
        )

    parts = _tall_rig_parts_from_metadata(context, rig)
    already_previewing = _tall_rig_stock_preview_active(rig)
    rollback = {}
    for part, armature in parts.items():
        action = armature.animation_data.action if armature.animation_data else None
        rollback[part] = (action, bool(action.use_fake_user) if action else False)
        if action:
            action.use_fake_user = True
    scene = context.scene
    old_range = (
        scene.frame_start,
        scene.frame_end,
        scene.frame_current,
        float(getattr(scene, "frame_subframe", 0.0)),
    )
    _state, started = _begin_tall_rig_stock_preview(context, rig)
    try:
        result = _bind_custom_animation_set(context, folder, anim_name)
        bound_parts = {meta["part"] for meta, _action in result[0]}
        missing_bound = [part for part in PARTS if part not in bound_parts]
        if result[2] or missing_bound:
            raise RuntimeError(
                "The custom set could not bind all Tall Toon parts; missing %s."
                % ", ".join(sorted(set(result[2]) | set(missing_bound)))
            )
    except Exception:
        if started:
            _return_from_tall_rig_stock_preview(context, rig, restore_actions=True)
        elif already_previewing:
            for part, (action, old_fake_user) in rollback.items():
                _reset_armature_pose(parts[part])
                animation_data = parts[part].animation_data or parts[part].animation_data_create()
                animation_data.action = action
                if action:
                    action.use_fake_user = old_fake_user
            scene.frame_start, scene.frame_end = int(old_range[0]), int(old_range[1])
            scene.frame_set(int(old_range[2]), subframe=old_range[3])
            context.view_layer.update()
        raise

    if already_previewing:
        active_actions = {
            armature.animation_data.action
            for armature in parts.values()
            if armature.animation_data and armature.animation_data.action
        }
        for action, old_fake_user in rollback.values():
            if not action or action in active_actions:
                continue
            action.use_fake_user = old_fake_user
            if action.users == 0:
                try:
                    bpy.data.actions.remove(action, do_unlink=True)
                except TypeError:
                    if action.users == 0:
                        bpy.data.actions.remove(action)
    _set_tall_rig_stock_preview_label(rig, "Custom: %s" % anim_name)
    return result


def _remember_custom_animation_file(settings, filepath, part):
    settings.last_loaded_custom_anim_mode = "FILE"
    settings.last_loaded_custom_anim_file = filepath
    settings.last_loaded_custom_anim_part = part
    settings.last_loaded_custom_anim_folder = ""
    settings.last_loaded_custom_anim_name = ""


def _remember_custom_animation_set(settings, folder, anim_name):
    settings.last_loaded_custom_anim_mode = "SET"
    settings.last_loaded_custom_anim_file = ""
    settings.last_loaded_custom_anim_part = "AUTO"
    settings.last_loaded_custom_anim_folder = folder
    settings.last_loaded_custom_anim_name = anim_name


def _auto_rebind_current_animation(context):
    settings = context.scene.toon_anim_settings
    mode = getattr(settings, "last_loaded_custom_anim_mode", "")
    if mode == "FILE":
        filepath = _clean_dir(settings.last_loaded_custom_anim_file)
        if filepath and os.path.isfile(filepath):
            meta, action, skipped_channels = _bind_custom_animation_file(
                context,
                filepath,
                _custom_anim_part_to_internal(settings.last_loaded_custom_anim_part),
            )
            skipped_note = "; skipped %s unmatched channels" % skipped_channels if skipped_channels else ""
            settings.last_status = "Rebound custom %s animation: %s%s." % (meta["part"], action.name, skipped_note)
            return True
    elif mode == "SET":
        folder = _clean_dir(settings.last_loaded_custom_anim_folder)
        anim_name = settings.last_loaded_custom_anim_name
        if folder and anim_name:
            bound, skipped_channels, missing_parts = _bind_custom_animation_set(context, folder, anim_name)
            skipped_note = "; skipped %s unmatched channels" % skipped_channels if skipped_channels else ""
            missing_note = "; no imported %s armature(s)" % ", ".join(missing_parts) if missing_parts else ""
            parts = ", ".join(meta["part"] for meta, _action in bound)
            settings.last_status = "Rebound custom animation set %s for %s%s%s." % (anim_name, parts, skipped_note, missing_note)
            return True

    return _auto_switch_selected_animation(context)


def _clear_current_toon_animation(context):
    cleared = 0
    armatures = [obj for obj in _managed_body_objects(context) if obj.type == "ARMATURE"]
    if not armatures:
        armatures = _selectable_toon_armatures(context)
    for armature in armatures:
        ad = armature.animation_data
        if ad and ad.action:
            ad.action = None
            cleared += 1
    reset = _reset_toon_armature_poses(context, armatures)
    settings = context.scene.toon_anim_settings
    settings.last_loaded_custom_anim_mode = ""
    return cleared, reset


def _import_asset(context, asset, mark_body_part=False):
    settings = context.scene.toon_anim_settings
    egg = _ensure_egg(settings, asset.abs_path)
    objects, _actions, _messages = _import_egg_files([egg], search_dir=settings.resource_root)
    if asset.kind == "model" and not objects:
        raise RuntimeError(
            "Imported zero Blender objects from %s. The EGG exists, but the Blender importer did not build geometry/armatures."
            % egg
        )
    root_name = "Toon_%s_%s_%s_%s" % (asset.body, asset.bottom, asset.part, asset.name)
    collection = bpy.data.collections.new(root_name)
    collection["toon_pipeline_collection"] = True
    if mark_body_part:
        collection["toon_managed_body_part"] = True
    context.scene.collection.children.link(collection)
    for obj in objects:
        obj["toon_part"] = asset.part
        obj["toon_anim_name"] = asset.name
        obj["toon_body"] = asset.body
        obj["toon_bottom"] = asset.bottom
        obj["toon_phase"] = asset.phase
        obj["toon_kind"] = asset.kind
        obj["toon_source_path"] = asset.path
        if mark_body_part:
            obj["toon_managed_body_part"] = True
        if obj.type == "ARMATURE":
            obj["toon_bundle"] = _strip_blender_suffix(obj.name)
        for old_collection in list(obj.users_collection):
            old_collection.objects.unlink(obj)
        collection.objects.link(obj)
    if asset.kind == "model" and asset.part == "head":
        objects, removed = _prune_inactive_species_head_objects(objects, settings.head_style)
        if removed:
            print("[Toon Anim] Removed %s inactive head variant object(s) for %s." % (removed, settings.head_style))
    return objects


def _import_full_model_for_settings(context, replace_existing=True, restore_existing_actions=False):
    scene = context.scene
    settings = scene.toon_anim_settings
    wanted = _matching_model_assets(scene, settings)
    if not wanted:
        raise RuntimeError("No matching model parts. Run Scan first and check Body/Bottom/LOD.")
    missing_parts = [part for part in PARTS if not any(asset.part == part for asset in wanted)]
    if missing_parts:
        raise RuntimeError(
            "Missing model part(s): %s. Run Scan again or check the selected head/torso/legs styles."
            % ", ".join(missing_parts)
        )

    if replace_existing:
        rig = _find_tall_toon_control_rig(context)
        if rig:
            if _tall_rig_stock_preview_active(rig):
                _return_from_tall_rig_stock_preview(context, rig, restore_actions=True)
            if rig.get("toon_rig_baked_mode") and rig.get("toon_rig_bake_state"):
                _resume_tall_rig_controls(context, rig, remove_baked=True)
            _remove_tall_toon_control_rig(context)

    old_objects = _managed_body_objects(context) if replace_existing else []
    old_actions = _snapshot_current_toon_actions(context) if old_objects and restore_existing_actions else {}
    imported = 0
    imported_objects = []
    for asset in wanted:
        objects = _import_asset(context, asset, mark_body_part=True)
        imported_objects.extend(objects)
        imported += len(objects)

    legs = _armature_from_objects(imported_objects, "legs")
    torso = _armature_from_objects(imported_objects, "torso")
    head = _armature_from_objects(imported_objects, "head")
    attached = _assemble_toon_parts(legs, torso, head)
    if old_objects:
        _remove_objects_and_empty_collections(old_objects)
    restored_actions = _restore_current_toon_actions(context, old_actions) if old_actions else 0
    return imported, attached, restored_actions


def _selected_toon_asset(scene):
    assets = scene.toon_anim_assets
    idx = scene.toon_anim_asset_index
    if idx < 0 or idx >= len(assets):
        return None
    return assets[idx]


def _clamp_collection_index(owner, collection_name, index_name):
    collection = getattr(owner, collection_name, None)
    if collection is None or not hasattr(owner, index_name):
        return 0
    count = len(collection)
    index = int(getattr(owner, index_name))
    clamped = max(0, min(index, count - 1)) if count else 0
    if index != clamped:
        setattr(owner, index_name, clamped)
    return clamped


def _auto_switch_selected_animation(context):
    global _AUTO_ANIM_SWITCH_RUNNING
    if _AUTO_ANIM_SWITCH_RUNNING or _SCAN_RUNNING:
        return False
    if not context or not hasattr(context.scene, "toon_anim_settings"):
        return False
    settings = context.scene.toon_anim_settings
    if not getattr(settings, "auto_switch_animation", True):
        return False
    selected = _selected_toon_asset(context.scene)
    if not selected or selected.kind != "animation":
        return False
    if not _has_imported_body_objects(context):
        return False
    # Tall authoring loads stock motion through the explicit "Load as Editable
    # IK" command.  Merely browsing the asset list must not create dense clips
    # or leave the rig suspended in Stock Preview.
    if _find_tall_toon_control_rig(context):
        return False

    _AUTO_ANIM_SWITCH_RUNNING = True
    rebound = False
    try:
        bound, used_fallback, skipped_channels, _removed_actions = _bind_animation_triplet_with_tall_preview(
            context, selected
        )
        fallback_note = " using fallback body/bottom" if used_fallback else ""
        skipped_note = "; skipped %s unmatched channels" % skipped_channels if skipped_channels else ""
        settings.last_status = "Bound %s part actions for %s%s%s." % (bound, selected.name, fallback_note, skipped_note)
        rebound = True
    except Exception as e:
        settings.last_status = "Auto animation switch failed: %s" % e
        print("[Toon Anim] " + settings.last_status)
    finally:
        _AUTO_ANIM_SWITCH_RUNNING = False
    return rebound


def _auto_replace_body_parts(context):
    global _AUTO_BODY_REPLACE_RUNNING
    if _AUTO_BODY_REPLACE_RUNNING or _SCAN_RUNNING:
        return
    if not context or not hasattr(context.scene, "toon_anim_settings"):
        return
    settings = context.scene.toon_anim_settings
    if not getattr(settings, "auto_replace_body_parts", True):
        return
    if not _has_imported_body_objects(context):
        return

    _AUTO_BODY_REPLACE_RUNNING = True
    success = False
    restored_actions = 0
    try:
        imported, attached, restored_actions = _import_full_model_for_settings(
            context,
            replace_existing=True,
            restore_existing_actions=True,
        )
        rig = _ensure_tall_toon_control_rig(context, strict=False, focus=True)
        suffix = " Assembled %s." % ", ".join(attached) if attached else ""
        action_note = " Preserved %s active action(s)." % restored_actions if restored_actions else ""
        ik_note = " Tall IK controls are ready." if rig else ""
        settings.last_status = "Replaced Toon body (%s objects).%s%s%s" % (
            imported,
            suffix,
            action_note,
            ik_note,
        )
        success = True
    except Exception as e:
        settings.last_status = "Auto body replace failed: %s" % e
        print("[Toon Anim] " + settings.last_status)
    finally:
        _AUTO_BODY_REPLACE_RUNNING = False

    should_rebind = not restored_actions or getattr(settings, "last_loaded_custom_anim_mode", "") == "SET"
    if success and should_rebind:
        try:
            _auto_rebind_current_animation(context)
        except Exception as e:
            settings.last_status = "Replaced Toon body, but animation rebind failed: %s" % e
            print("[Toon Anim] " + settings.last_status)


def _trigger_auto_replace_from_settings_update(settings, context):
    if _SCAN_RUNNING or _AUTO_BODY_REPLACE_RUNNING:
        return
    if not getattr(settings, "auto_replace_body_parts", True):
        return
    if not context or not hasattr(context.scene, "toon_anim_assets"):
        return
    _auto_replace_body_parts(context)


def _on_body_settings_update(settings, context):
    global _TOON_SHAPE_UPDATE_RUNNING
    if _TOON_SHAPE_UPDATE_RUNNING:
        return
    _TOON_SHAPE_UPDATE_RUNNING = True
    try:
        size = BODY_TO_SIZE.get(settings.body, "m")
        settings.leg_style = size
        settings.torso_style = size + ("d" if settings.bottom == "skirt" else "s")
        settings.sex = "f" if settings.bottom == "skirt" else "m"
        if settings.species == "d":
            settings.head_style = _dog_head_style_for_body_bottom(settings.body, settings.bottom)
    finally:
        _TOON_SHAPE_UPDATE_RUNNING = False
    _trigger_auto_replace_from_settings_update(settings, context)


def _on_species_settings_update(settings, context):
    global _TOON_SHAPE_UPDATE_RUNNING
    if _TOON_SHAPE_UPDATE_RUNNING:
        return
    _TOON_SHAPE_UPDATE_RUNNING = True
    try:
        settings.head_style = _default_head_style_for_species(settings.species, settings.torso_style)
        _sync_legacy_body_bottom(settings)
    finally:
        _TOON_SHAPE_UPDATE_RUNNING = False
    _trigger_auto_replace_from_settings_update(settings, context)


def _on_head_style_settings_update(settings, context):
    global _TOON_SHAPE_UPDATE_RUNNING
    if _TOON_SHAPE_UPDATE_RUNNING:
        return
    _TOON_SHAPE_UPDATE_RUNNING = True
    try:
        settings.species = _species_from_head_style(settings.head_style)
        _sync_legacy_body_bottom(settings)
    finally:
        _TOON_SHAPE_UPDATE_RUNNING = False
    _trigger_auto_replace_from_settings_update(settings, context)


def _on_torso_style_settings_update(settings, context):
    global _TOON_SHAPE_UPDATE_RUNNING
    if _TOON_SHAPE_UPDATE_RUNNING:
        return
    _TOON_SHAPE_UPDATE_RUNNING = True
    try:
        _sync_legacy_body_bottom(settings)
        settings.sex = "f" if settings.bottom == "skirt" else "m"
        if settings.species == "d":
            settings.head_style = _default_head_style_for_species("d", settings.torso_style)
    finally:
        _TOON_SHAPE_UPDATE_RUNNING = False
    _trigger_auto_replace_from_settings_update(settings, context)


def _on_leg_style_settings_update(settings, context):
    global _TOON_SHAPE_UPDATE_RUNNING
    if _TOON_SHAPE_UPDATE_RUNNING:
        return
    _TOON_SHAPE_UPDATE_RUNNING = True
    try:
        _sync_legacy_body_bottom(settings)
    finally:
        _TOON_SHAPE_UPDATE_RUNNING = False
    _trigger_auto_replace_from_settings_update(settings, context)


def _on_sex_settings_update(settings, context):
    global _TOON_SHAPE_UPDATE_RUNNING
    if _TOON_SHAPE_UPDATE_RUNNING:
        return
    _TOON_SHAPE_UPDATE_RUNNING = True
    try:
        size = _torso_size(settings.torso_style)
        settings.torso_style = size + ("d" if settings.sex == "f" else "s")
        _sync_legacy_body_bottom(settings)
        if settings.species == "d":
            settings.head_style = _default_head_style_for_species("d", settings.torso_style)
    finally:
        _TOON_SHAPE_UPDATE_RUNNING = False
    _trigger_auto_replace_from_settings_update(settings, context)


def _on_asset_index_update(scene, context):
    if _SCAN_RUNNING or _AUTO_ANIM_SWITCH_RUNNING:
        return
    if not context or not hasattr(context.scene, "toon_anim_settings"):
        return
    _auto_switch_selected_animation(context)


class ToonAnimSettings(PropertyGroup):
    resource_root: StringProperty(
        name="Resource Root",
        description="Folder containing phase_3, phase_3.5, phase_5, etc.",
        subtype="DIR_PATH",
        default=DEFAULT_RESOURCE_ROOT,
    )
    panda_bin_dir: StringProperty(
        name="Panda3D Bin Dir",
        description="Folder containing bam2egg/egg2bam. Leave blank if they are on PATH.",
        subtype="DIR_PATH",
        default=DEFAULT_PANDA_BIN_DIR,
    )
    export_root: StringProperty(
        name="Export Folder",
        description="Folder where exported Toon animation EGG/BAM files are written",
        subtype="DIR_PATH",
        default=DEFAULT_EXPORT_ROOT,
    )
    export_to_phase_tree: BoolProperty(
        name="Use phase folder tree",
        description="When enabled, export into Export Folder/phase_x/models/char. When disabled, export directly into Export Folder.",
        default=False,
    )
    species: EnumProperty(
        name="Species",
        items=SPECIES_ITEMS,
        default="d",
        update=_on_species_settings_update,
    )
    head_style: EnumProperty(
        name="Head Type",
        items=HEAD_STYLE_ITEMS,
        default="dls",
        update=_on_head_style_settings_update,
    )
    torso_style: EnumProperty(
        name="Body/Torso",
        items=TORSO_STYLE_ITEMS,
        default="ms",
        update=_on_torso_style_settings_update,
    )
    leg_style: EnumProperty(
        name="Legs",
        items=LEG_STYLE_ITEMS,
        default="m",
        update=_on_leg_style_settings_update,
    )
    sex: EnumProperty(
        name="Sex",
        items=SEX_ITEMS,
        default="m",
        update=_on_sex_settings_update,
    )
    body: EnumProperty(
        name="Body",
        items=[("dgs", "Small dog", "dgs"), ("dgm", "Medium dog", "dgm"), ("dgl", "Large dog", "dgl")],
        default="dgm",
        update=_on_body_settings_update,
    )
    bottom: EnumProperty(
        name="Bottom",
        items=[("shorts", "Shorts", "shorts"), ("skirt", "Skirt", "skirt")],
        default="shorts",
        update=_on_body_settings_update,
    )
    lod: EnumProperty(
        name="LOD",
        items=[("1000", "1000", "Highest detail"), ("500", "500", "Medium detail"), ("250", "250", "Low detail")],
        default="1000",
        update=_on_body_settings_update,
    )
    show_all_assets: BoolProperty(
        name="Show All",
        description="Show every scanned Toon body/bottom instead of filtering to the selected Body and Bottom",
        default=False,
    )
    asset_search: StringProperty(
        name="Search Animations",
        description="Filter the scanned model and animation list by name, part, phase, or path",
        default="",
    )
    auto_replace_body_parts: BoolProperty(
        name="Auto Replace Body",
        description="Replace the imported Toon body when Body, Bottom, or LOD changes",
        default=True,
        options={"HIDDEN"},
    )
    auto_switch_animation: BoolProperty(
        name="Auto Switch Animation",
        description="Bind the selected animation set as soon as an animation row is selected",
        default=True,
        options={"HIDDEN"},
    )
    custom_anim_file: StringProperty(
        name="Custom Anim File",
        description="A custom Toon animation EGG/BAM to bind to the imported Toon model for viewport testing",
        subtype="FILE_PATH",
        default="",
    )
    custom_anim_folder: StringProperty(
        name="Custom Anim Folder",
        description="Folder containing custom split Toon animation EGG/BAM files",
        subtype="DIR_PATH",
        default="",
    )
    custom_anim_name: StringProperty(
        name="Custom Anim Name",
        description="Animation name to load as a split set, for example hammer_pullout_A",
        default="",
    )
    custom_anim_part: EnumProperty(
        name="Custom Part",
        description="Which imported Toon part should receive the custom animation file",
        items=CUSTOM_ANIM_PART_ITEMS,
        default="AUTO",
    )
    anim_splice_target_mode: EnumProperty(
        name="Copy/Paste Target",
        description="Which armature actions the animation splicer reads from and writes to",
        items=ANIM_SPLICE_TARGET_ITEMS,
        default="TOON",
    )
    anim_splice_start: IntProperty(
        name="Copy Start",
        description="First frame copied from the source animation section",
        default=1,
        min=-100000,
        max=100000,
    )
    anim_splice_end: IntProperty(
        name="Copy End",
        description="Last frame copied from the source animation section",
        default=24,
        min=-100000,
        max=100000,
    )
    anim_splice_selected_bones_only: BoolProperty(
        name="Selected Bones Only",
        description="Only copy pose curves for selected bones. Leave off to copy the full section",
        default=False,
    )
    anim_splice_insert_gap: BoolProperty(
        name="Insert Gap",
        description="Move existing keys after the paste frame forward before adding the copied section",
        default=False,
    )
    anim_splice_clipboard: StringProperty(default="", options={"HIDDEN"})
    tall_control_clip_action: StringProperty(
        name="Tall Control Clip",
        description="Saved Tall Toon control clip to activate together with its linked legs, torso, and head actions",
        default="",
    )
    tall_new_clip_name: StringProperty(
        name="New Clip Name",
        description="Name for a clean Tall IK clip; required game-output actions are managed internally",
        default="new-toon-clip",
    )
    prop_preview_file: StringProperty(
        name="Prop File",
        description="Prop model EGG/BAM to import and attach to the imported Toon's hand",
        subtype="FILE_PATH",
        default="",
    )
    prop_preview_texture: StringProperty(
        name="Prop Texture",
        description="Optional image texture to apply to imported prop meshes for viewport preview",
        subtype="FILE_PATH",
        default="",
    )
    prop_preview_hand: EnumProperty(
        name="Hand",
        description="Toon hand hold joint used for the prop preview",
        items=PROP_PREVIEW_HAND_ITEMS,
        default="RIGHT",
    )
    prop_search: StringProperty(
        name="Search Props",
        description="Filter scanned prop models by name, phase, or path",
        default="",
    )
    battle_prop_authored_distance: FloatProperty(
        name="Authored Distance",
        description="Legacy field kept for old scenes; hand-launched Actor export now uses frame-1 release-to-target distance directly",
        default=DEFAULT_BATTLE_AUTHORED_DISTANCE,
        min=0.001,
    )
    battle_prop_launch_anchor: StringProperty(
        name="Launch Anchor",
        description="Empty marking where the prop leaves the Toon hand",
        default=DEFAULT_BATTLE_LAUNCH_ANCHOR,
    )
    battle_prop_target_anchor: StringProperty(
        name="Target Anchor",
        description="Empty marking the Cog/root floor target used to aim hand-launched prop motion",
        default=DEFAULT_BATTLE_TARGET_ANCHOR,
    )
    battle_prop_prevent_floor_penetration: BoolProperty(
        name="Keep Visible Prop Above Floor",
        description="At export, raise channel samples whose evaluated prop geometry would pass below the battle floor",
        default=True,
    )
    battle_prop_floor_clearance: FloatProperty(
        name="Floor Clearance",
        description="Small gap between the prop's lowest evaluated point and the battle floor",
        default=0.02,
        min=0.0,
    )
    battle_prop_model_file: StringProperty(
        name="Animated -mod",
        description="Animated prop model file, usually phase_5/models/props/name-mod.bam",
        subtype="FILE_PATH",
        default="",
    )
    battle_prop_anim_file: StringProperty(
        name="Animated -chan",
        description="Animated prop channel file, usually phase_5/models/props/name-chan.bam",
        subtype="FILE_PATH",
        default="",
    )
    battle_movie_gag: EnumProperty(
        name="Movie Gag",
        description="Toontown battle movie preset to assemble as a Toon, Cog, and gag preview scene",
        items=BATTLE_MOVIE_GAG_PRESET_ITEMS,
        default="DROP_SAFE",
    )
    battle_movie_autoplay: BoolProperty(
        name="Play Scene",
        description="Start Blender timeline playback after building the battle movie preview scene",
        default=True,
    )
    cog_type: EnumProperty(
        name="Cog Type",
        description="Cog DNA type to assemble",
        items=COG_TYPE_ITEMS,
        default="f",
    )
    cog_variant: EnumProperty(
        name="Variant",
        description="Import a normal Cog or matching Skelecog body",
        items=COG_VARIANT_ITEMS,
        default="normal",
    )
    cog_animation_search: StringProperty(
        name="Search Cog Animations",
        description="Filter available Cog animations for the selected body type",
        default="",
    )
    prop_preview_offset_x: FloatProperty(
        name="X",
        description="Local X offset from the in-game hand joint origin",
        default=0.0,
    )
    prop_preview_offset_y: FloatProperty(
        name="Y",
        description="Local Y offset from the in-game hand joint origin",
        default=0.0,
    )
    prop_preview_offset_z: FloatProperty(
        name="Z",
        description="Local Z offset from the in-game hand joint origin",
        default=0.0,
    )
    prop_preview_rot_x: FloatProperty(
        name="Rot X",
        description="Local X rotation in degrees after hand attachment",
        default=0.0,
    )
    prop_preview_rot_y: FloatProperty(
        name="Rot Y",
        description="Local Y rotation in degrees after hand attachment",
        default=0.0,
    )
    prop_preview_rot_z: FloatProperty(
        name="Rot Z",
        description="Local Z rotation in degrees after hand attachment",
        default=0.0,
    )
    prop_preview_scale: FloatProperty(
        name="Scale",
        description="Uniform scale after hand attachment",
        default=1.0,
        min=0.001,
    )
    prop_bake_clipboard: StringProperty(default="", options={"HIDDEN"})
    last_loaded_custom_anim_mode: StringProperty(default="", options={"HIDDEN"})
    last_loaded_custom_anim_file: StringProperty(default="", options={"HIDDEN"})
    last_loaded_custom_anim_folder: StringProperty(default="", options={"HIDDEN"})
    last_loaded_custom_anim_name: StringProperty(default="", options={"HIDDEN"})
    last_loaded_custom_anim_part: StringProperty(default="AUTO", options={"HIDDEN"})
    fit_motion_scale: FloatProperty(
        name="Fit Strength",
        description="Multiplier for the safe feet-to-floor correction; 1.0 applies the measured correction",
        default=1.0,
        min=0.0,
        max=2.0,
    )
    fit_reference_anim_file: StringProperty(
        name="Reference Legs Anim",
        description="Good large/long legs animation used to repair mirrored lower-leg and foot offsets",
        subtype="FILE_PATH",
        default="",
    )
    fit_feet_to_floor: BoolProperty(
        name="Feet to Floor",
        description="Shift the leg root movers so the lowest foot contact lines up with the current rig floor",
        default=True,
    )
    fit_duplicate_actions: BoolProperty(
        name="Duplicate Actions",
        description="Create fitted action copies before editing so the preserved source actions remain available",
        default=True,
    )
    fit_auto_repair_feet: BoolProperty(
        name="Auto Repair Hips/Feet",
        description="Automatically fix obvious right-hip motion and mirrored lower-leg offsets when loading or preserving leg animations",
        default=True,
    )
    fit_hip_side_nudge: FloatProperty(
        name="Hip Side Nudge",
        description="For medium/small leg rigs, push the left hip left and the right hip right when auto repair runs",
        default=0.15,
        min=0.0,
        max=0.5,
    )
    fit_hip_height_balance: FloatProperty(
        name="Hip Height Balance",
        description="For medium/small leg rigs, balance hip height when the right hip is higher than the left; 1.0 fully balances the pair",
        default=1.0,
        min=0.0,
        max=1.0,
    )
    export_phase: StringProperty(name="Export Phase", default="phase_3.5")
    export_anim_name: StringProperty(name="Export Anim Name", default="my-full-body-test")
    clean_export: BoolProperty(name="Clean scale/shear channels", default=True)
    clean_cog_export: BoolProperty(
        name="Remove Cog scale/shear channels",
        description="Remove YABEE scale/shear tracks from Cog animations. Leave off when intentional Cog squash/stretch is keyed.",
        default=False,
    )
    convert_export_to_bam: BoolProperty(name="Convert EGG to BAM", default=True)
    last_status: StringProperty(name="Status", default="")


class ToonAnimAsset(PropertyGroup):
    display_name: StringProperty(default="")
    phase: StringProperty(default="")
    body: StringProperty(default="")
    bottom: StringProperty(default="")
    part: StringProperty(default="")
    name: StringProperty(default="")
    kind: StringProperty(default="")
    path: StringProperty(default="")
    abs_path: StringProperty(default="")


class ToonPropAsset(PropertyGroup):
    display_name: StringProperty(default="")
    phase: StringProperty(default="")
    name: StringProperty(default="")
    path: StringProperty(default="")
    abs_path: StringProperty(default="")


class ToonCogAsset(PropertyGroup):
    display_name: StringProperty(default="")
    phase: StringProperty(default="")
    body: StringProperty(default="")
    name: StringProperty(default="")
    kind: StringProperty(default="")
    path: StringProperty(default="")
    abs_path: StringProperty(default="")


def _asset_visible_for_settings(settings, asset):
    if asset.part not in PARTS:
        return False
    if asset.kind == "model" and asset.name != settings.lod:
        return False
    return (asset.body, asset.bottom) in _part_asset_candidates(settings, asset.part)


def _asset_matches_search(settings, asset):
    query = getattr(settings, "asset_search", "").strip().lower()
    if not query:
        return True
    haystack = " ".join((
        asset.display_name,
        asset.name,
        asset.kind,
        asset.part,
        asset.body,
        asset.bottom,
        asset.phase,
        asset.path,
        asset.abs_path,
    )).lower()
    return all(term in haystack for term in query.split())


class TOONANIM_UL_assets(UIList):
    def filter_items(self, context, data, propname):
        assets = getattr(data, propname)
        settings = context.scene.toon_anim_settings
        flags = []
        seen_animation_sets = set()
        for item in assets:
            show = True
            if not settings.show_all_assets and not _asset_visible_for_settings(settings, item):
                show = False
            if show and not _asset_matches_search(settings, item):
                show = False
            if item.kind == "animation":
                key = (item.phase, item.body, item.bottom, item.name)
                if key in seen_animation_sets:
                    show = False
                else:
                    if show:
                        seen_animation_sets.add(key)
            flags.append(self.bitflag_filter_item if show else 0)
        return flags, []

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        icon_name = "ARMATURE_DATA" if item.kind == "animation" else "MESH_DATA"
        row.label(text=item.display_name, icon=icon_name)


def _prop_matches_search(settings, asset):
    query = getattr(settings, "prop_search", "").strip().lower()
    if not query:
        return True
    haystack = " ".join((
        asset.display_name,
        asset.name,
        asset.phase,
        asset.path,
        asset.abs_path,
    )).lower()
    return all(term in haystack for term in query.split())


class TOONANIM_UL_animation_assets(UIList):
    def filter_items(self, context, data, propname):
        assets = getattr(data, propname)
        settings = context.scene.toon_anim_settings
        flags = []
        seen_animation_sets = set()
        for item in assets:
            show = item.kind == "animation" and _asset_matches_search(settings, item)
            if show and not settings.show_all_assets and not _asset_visible_for_settings(settings, item):
                show = False
            if show:
                key = (item.phase, item.body, item.bottom, item.name)
                if key in seen_animation_sets:
                    show = False
                else:
                    seen_animation_sets.add(key)
            flags.append(self.bitflag_filter_item if show else 0)
        return flags, []

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.label(text=item.display_name, icon="ACTION")


class TOONANIM_UL_prop_assets(UIList):
    def filter_items(self, context, data, propname):
        assets = getattr(data, propname)
        settings = context.scene.toon_anim_settings
        flags = [self.bitflag_filter_item if _prop_matches_search(settings, item) else 0 for item in assets]
        return flags, []

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.label(text=item.display_name, icon="MESH_DATA")


def _selected_cog_body(settings):
    return _cog_definition(getattr(settings, "cog_type", "f"))["body"]


def _cog_animation_matches_settings(settings, asset):
    if asset.body and asset.body != _selected_cog_body(settings):
        return False
    query = getattr(settings, "cog_animation_search", "").strip().lower()
    if not query:
        return True
    haystack = " ".join((
        asset.display_name,
        asset.name,
        asset.kind,
        asset.phase,
        asset.path,
        asset.abs_path,
    )).lower()
    return all(term in haystack for term in query.split())


class TOONANIM_UL_cog_animation_assets(UIList):
    def filter_items(self, context, data, propname):
        assets = getattr(data, propname)
        settings = context.scene.toon_anim_settings
        flags = [self.bitflag_filter_item if _cog_animation_matches_settings(settings, item) else 0 for item in assets]
        return flags, []

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.label(text=item.display_name, icon="ACTION")


def _strip_asset_extension(filename):
    return re.sub(r"\.(egg\.pz|egg|bam|png|jpe?g|rgb|tiff?|tga)$", "", filename, flags=re.IGNORECASE)


def _phase_from_panda_path(panda_path):
    return panda_path.split("/", 1)[0] if "/" in panda_path else "custom"


def _is_prop_model_path(panda_path):
    normalized = panda_path.replace("\\", "/").lower()
    return "/models/props/" in normalized and normalized.endswith(MODEL_FILE_EXTENSIONS)


def _infer_scan_anim_metadata(filename):
    """Best-effort metadata for a custom-named split-part animation BAM/egg.

    The strict tt_a_chr_ / friendly / generic-head patterns miss hand-named
    exports like ``large_body_use_hammer.bam`` or ``use_hammer_legs.bam``.  As
    long as the filename contains a recognizable split part (legs/torso/body/
    head) it is treated as an animation so it shows up in the scan, regardless
    of the animation name.  Returns None for non-animation files or names with
    no part hint (so static models/props are not listed as animations).
    """
    lower = filename.lower()
    if not lower.endswith((".bam", ".egg", ".egg.pz")):
        return None
    stem = _strip_asset_extension(filename)
    stem_lower = stem.lower()
    if stem in MODEL_LODS:
        return None
    # Skip obvious static model exports rather than listing them as animations.
    if stem_lower.endswith(("_1000", "_500", "_250", "-mod", "-zero")) or "-heads" in stem_lower:
        return None
    part = ""
    if "legs" in stem_lower or "_leg" in stem_lower or stem_lower.startswith("leg") or "-leg" in stem_lower:
        part = "legs"
    elif "torso" in stem_lower or "body" in stem_lower:
        part = "torso"
    elif "head" in stem_lower:
        part = "head"
    if part not in PARTS:
        return None
    if "large" in stem_lower:
        body = "dgl"
    elif "medium" in stem_lower:
        body = "dgm"
    elif "small" in stem_lower:
        body = "dgs"
    else:
        body = "dgl"
    bottom = "skirt" if "skirt" in stem_lower else "shorts"
    return {"body": body, "bottom": bottom, "part": part, "name": stem}


def _scan_cog_animation_assets(root):
    found = []
    seen = set()
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in {"__pycache__"}]
        for filename in files:
            full = os.path.join(dirpath, filename)
            panda_path = _to_panda_path(root, full)
            normalized = panda_path.replace("\\", "/").lower()
            if "/models/char/" not in normalized:
                continue
            match = COG_ANIM_FILE_RE.match(filename)
            if not match:
                continue
            anim = match.group("anim")
            if anim.lower() in COG_NON_ANIM_STEMS:
                continue
            key = panda_path.lower()
            if key in seen:
                continue
            seen.add(key)
            phase = _phase_from_panda_path(panda_path)
            body = match.group("body").lower()
            found.append({
                "phase": phase,
                "body": body,
                "name": anim,
                "kind": "animation",
                "path": panda_path,
                "abs_path": full,
                "display_name": "%s | Body %s | %s" % (phase, body.upper(), anim),
            })
    return sorted(found, key=lambda item: (item["body"], _asset_path_rank(item["abs_path"]), item["name"].lower()))


def _scan_prop_assets(root):
    found = []
    seen = set()
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in {"__pycache__"}]
        for filename in files:
            full = os.path.join(dirpath, filename)
            panda_path = _to_panda_path(root, full)
            if not _is_prop_model_path(panda_path):
                continue
            key = panda_path.lower()
            if key in seen:
                continue
            seen.add(key)
            phase = _phase_from_panda_path(panda_path)
            name = _strip_asset_extension(filename)
            found.append({
                "phase": phase,
                "name": name,
                "path": panda_path,
                "abs_path": full,
                "display_name": "%s | %s" % (phase, name),
            })
    return sorted(found, key=lambda item: (item["phase"], item["name"].lower(), _asset_path_rank(item["abs_path"])))


def _populate_prop_assets(scene, root):
    found = _scan_prop_assets(root)
    scene.toon_prop_assets.clear()
    for asset in found:
        item = scene.toon_prop_assets.add()
        item.phase = asset["phase"]
        item.name = asset["name"]
        item.path = asset["path"]
        item.abs_path = asset["abs_path"]
        item.display_name = asset["display_name"]
    scene.toon_prop_asset_index = 0
    return found


def _populate_cog_animation_assets(scene, root):
    found = _scan_cog_animation_assets(root)
    scene.toon_cog_anim_assets.clear()
    for asset in found:
        item = scene.toon_cog_anim_assets.add()
        item.phase = asset["phase"]
        item.body = asset["body"]
        item.name = asset["name"]
        item.kind = asset["kind"]
        item.path = asset["path"]
        item.abs_path = asset["abs_path"]
        item.display_name = asset["display_name"]
    scene.toon_cog_anim_asset_index = 0
    return found


def _selected_prop_asset(scene):
    assets = scene.toon_prop_assets
    idx = scene.toon_prop_asset_index
    if idx < 0 or idx >= len(assets):
        return None
    return assets[idx]


def _active_or_first_visible_prop_asset(scene, settings):
    selected = _selected_prop_asset(scene)
    if selected and _prop_matches_search(settings, selected):
        return selected
    for index, asset in enumerate(scene.toon_prop_assets):
        if _prop_matches_search(settings, asset):
            scene.toon_prop_asset_index = index
            return asset
    return None


def _selected_cog_anim_asset(scene):
    assets = scene.toon_cog_anim_assets
    idx = scene.toon_cog_anim_asset_index
    if idx < 0 or idx >= len(assets):
        return None
    return assets[idx]


def _active_or_first_visible_cog_anim_asset(scene, settings):
    selected = _selected_cog_anim_asset(scene)
    if selected and _cog_animation_matches_settings(settings, selected):
        return selected
    for index, asset in enumerate(scene.toon_cog_anim_assets):
        if _cog_animation_matches_settings(settings, asset):
            scene.toon_cog_anim_asset_index = index
            return asset
    return None


def _battle_movie_preset(preset_id):
    for preset in BATTLE_MOVIE_ALL_PRESETS:
        if preset["id"] == preset_id:
            return preset
    return BATTLE_MOVIE_ALL_PRESETS[0]


def _game_anim_search_names(game_name, aliases):
    names = []
    if game_name:
        names.append(game_name)
    asset_names = aliases.get(game_name or "")
    if isinstance(asset_names, (tuple, list, set)):
        alias_names = asset_names
    else:
        alias_names = (asset_names,)
    for asset_name in alias_names:
        if asset_name and asset_name not in names:
            names.append(asset_name)
    return names


def _find_toon_animation_asset_by_game_name(scene, settings, game_name):
    names = _game_anim_search_names(game_name, TOON_GAME_ANIM_TO_ASSET_NAME)
    for name in names:
        for index, asset in enumerate(scene.toon_anim_assets):
            if (
                asset.kind == "animation"
                and asset.name == name
                and _asset_visible_for_settings(settings, asset)
            ):
                scene.toon_anim_asset_index = index
                return asset
    for name in names:
        for index, asset in enumerate(scene.toon_anim_assets):
            if asset.kind == "animation" and asset.name == name:
                scene.toon_anim_asset_index = index
                return asset
    return None


def _bind_toon_animation_by_game_name(context, game_name):
    scene = context.scene
    settings = scene.toon_anim_settings
    asset = _find_toon_animation_asset_by_game_name(scene, settings, game_name)
    if not asset:
        names = ", ".join(_game_anim_search_names(game_name, TOON_GAME_ANIM_TO_ASSET_NAME))
        raise RuntimeError("Could not find Toon animation asset for game anim %s (%s)." % (game_name, names))
    bound, used_fallback, skipped_channels, _removed = _bind_animation_triplet_with_tall_preview(context, asset)
    return asset, bound, used_fallback, skipped_channels


def _find_cog_animation_asset_by_game_name(scene, settings, game_name):
    names = _game_anim_search_names(game_name, COG_GAME_ANIM_TO_ASSET_NAME)
    selected_body = _selected_cog_body(settings)
    for name in names:
        for index, asset in enumerate(scene.toon_cog_anim_assets):
            if asset.name == name and (not asset.body or asset.body == selected_body):
                scene.toon_cog_anim_asset_index = index
                return asset
    return None


def _bind_cog_animation_by_game_name(context, armature, game_name):
    scene = context.scene
    settings = scene.toon_anim_settings
    asset = _find_cog_animation_asset_by_game_name(scene, settings, game_name)
    if not asset:
        names = ", ".join(_game_anim_search_names(game_name, COG_GAME_ANIM_TO_ASSET_NAME))
        raise RuntimeError("Could not find Cog animation asset for game anim %s (%s)." % (game_name, names))
    egg = _ensure_egg(settings, asset.abs_path)
    actions, bundle_actions, messages = _build_animation_actions_for_armature(egg, armature)
    action = _choose_action_for_armature(actions, bundle_actions, armature)
    if not action:
        raise RuntimeError("No Blender action was created from %s." % egg)
    definition = _cog_definition(getattr(settings, "cog_type", "f"))
    action.name = "Cog_%s_%s" % (definition["label"].replace(" ", "_").replace("&", "and"), asset.name)
    _bind_action(armature, action)
    skipped_channels = sum(1 for level, msg in messages if level == "WARNING" and "non-existent joint" in msg)
    return asset, action, skipped_channels


def _phase_folder_name(phase):
    text = str(phase).strip()
    if text.startswith("phase_"):
        return text
    return "phase_%s" % text


def _battle_movie_prop_path(settings, prop_name, want_channel=False):
    entry = BATTLE_PROP_MODEL_MAP.get(prop_name)
    if not entry:
        raise RuntimeError("No BattleProps.py model mapping is registered for %s." % prop_name)
    stem_key = "chan" if want_channel else "model"
    stem = entry.get(stem_key, "")
    if not stem:
        return ""
    if stem.lower().endswith(MODEL_FILE_EXTENSIONS):
        filename = stem
    else:
        filename = stem + ".bam"
    root = _clean_dir(getattr(settings, "resource_root", ""))
    return _clean_dir(os.path.join(root, _phase_folder_name(entry["phase"]), "models", "props", filename))


def _mark_battle_movie_preview(root):
    if not root:
        return
    root[BATTLE_MOVIE_PREVIEW_PROP] = True
    for obj in _object_descendants(root):
        obj[BATTLE_MOVIE_PREVIEW_PROP] = True
    parent_name = root.get("toon_battle_prop_stage_parent", "")
    parent = bpy.data.objects.get(parent_name)
    if parent:
        parent[BATTLE_MOVIE_PREVIEW_PROP] = True


def _remove_battle_movie_preview_objects(context):
    objects = [obj for obj in context.scene.objects if obj.get(BATTLE_MOVIE_PREVIEW_PROP)]
    if objects:
        _remove_objects_and_empty_collections(objects)
    return len(objects)


def _import_battle_movie_prop(context, prop_name):
    settings = context.scene.toon_anim_settings
    filepath = _battle_movie_prop_path(settings, prop_name, want_channel=False)
    if not os.path.isfile(filepath):
        raise RuntimeError("Could not find %s prop model at %s." % (prop_name, filepath))
    temp_dir = None
    try:
        objects, temp_dir, source_path = _import_battle_prop_objects(context, filepath)
        root = _wrap_battle_prop_in_root_empty(context, objects, prop_name)
        root["tt_prop_source_bam"] = source_path
        root["toon_battle_movie_prop_name"] = prop_name
        for obj in objects:
            obj["toon_battle_movie_prop_name"] = prop_name
        _store_matrix_property(root, PROP_BATTLE_PROP_HELD_BASE_MATRIX_PROP, root.matrix_basis.copy())
        _mark_battle_movie_preview(root)
        return root
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


def _apply_battle_movie_prop_chan(context, root, prop_name, origin):
    settings = context.scene.toon_anim_settings
    chan_path = _battle_movie_prop_path(settings, prop_name, want_channel=True)
    if not chan_path:
        return None, 0
    if not os.path.isfile(chan_path):
        raise RuntimeError("Could not find %s prop animation at %s." % (prop_name, chan_path))
    action, _fps, frame_count = _apply_prop_chan_to_root(context, root, chan_path, stage_origin=origin)
    _mark_battle_movie_preview(root)
    return action, frame_count


def _clear_battle_movie_timeline_markers(scene):
    for marker in list(scene.timeline_markers):
        if marker.name.startswith("TT Movie - "):
            scene.timeline_markers.remove(marker)


def _add_battle_movie_timeline_markers(scene, preset):
    _clear_battle_movie_timeline_markers(scene)
    scene.timeline_markers.new("TT Movie - start", frame=scene.frame_start)
    for label, frame in preset.get("markers", ()):
        scene.timeline_markers.new("TT Movie - %s" % label, frame=int(frame))


def _key_object_visibility(obj, frame, visible):
    obj.hide_viewport = not visible
    obj.hide_render = not visible
    obj.keyframe_insert(data_path="hide_viewport", frame=frame)
    obj.keyframe_insert(data_path="hide_render", frame=frame)


def _key_object_transform(obj, frame):
    obj.keyframe_insert(data_path="location", frame=frame)
    obj.keyframe_insert(data_path="rotation_euler", frame=frame)
    obj.keyframe_insert(data_path="scale", frame=frame)


def _key_object_scale(obj, frame):
    obj.keyframe_insert(data_path="scale", frame=frame)


def _set_action_interpolation(action, interpolation):
    if not action:
        return
    for curve in action.fcurves:
        for point in curve.keyframe_points:
            point.interpolation = interpolation


def _battle_movie_stage_prop_parent(context, root, origin, z_offset=0.0):
    parent = _ensure_battle_prop_stage_parent(context, root, origin=origin)
    if z_offset:
        parent.location.z += float(z_offset)
    parent[BATTLE_MOVIE_PREVIEW_PROP] = True
    _mark_battle_movie_preview(root)
    return parent


def _battle_movie_prop_z_offset(preset, definition):
    z_value = preset.get("prop_z", 0.0)
    if z_value == "over_cog":
        return float(definition.get("height", 5.0)) + 3.0
    if z_value == "cog_height":
        return float(definition.get("height", 5.0))
    return float(z_value or 0.0)


def _stage_static_flight_prop(context, root, preset, definition):
    settings = context.scene.toon_anim_settings
    distance = float(settings.battle_prop_authored_distance or DEFAULT_BATTLE_AUTHORED_DISTANCE)
    hit_z = max(2.4, float(definition.get("height", 5.0)) * 0.62)
    parent = _battle_movie_stage_prop_parent(context, root, "launch")
    parent.rotation_mode = "XYZ"

    scene = context.scene
    _key_object_visibility(root, 1, True)
    parent.location = (parent.location.x, parent.location.y, 3.0)
    parent.rotation_euler = (0.0, 0.0, 0.0)
    parent.scale = (0.05, 0.05, 0.05)
    _key_object_transform(parent, 1)
    parent.scale = (1.0, 1.0, 1.0)
    _key_object_transform(parent, 24)
    parent.location = (parent.location.x, parent.location.y, 3.0)
    _key_object_transform(parent, 64)
    parent.location = (parent.location.x, parent.location.y + distance, hit_z)
    parent.rotation_euler = (0.0, 0.0, math.radians(35.0))
    _key_object_transform(parent, 72)
    _key_object_visibility(root, 72, True)
    _key_object_visibility(root, 76, False)
    if root.animation_data and root.animation_data.action:
        _set_action_interpolation(root.animation_data.action, "BEZIER")
    scene.frame_end = max(scene.frame_end, 96)


def _stage_actor_prop(context, root, preset, definition):
    origin = preset.get("prop_origin", "launch")
    z_offset = _battle_movie_prop_z_offset(preset, definition)
    action, frame_count = _apply_battle_movie_prop_chan(context, root, preset["prop"], origin)
    _key_object_visibility(root, context.scene.frame_start, True)
    if z_offset:
        parent_name = root.get("toon_battle_prop_stage_parent", "")
        parent = bpy.data.objects.get(parent_name) or _battle_movie_stage_prop_parent(context, root, origin)
        parent.location.z += z_offset
        parent[BATTLE_MOVIE_PREVIEW_PROP] = True
    elif not action:
        _battle_movie_stage_prop_parent(context, root, origin)
    scale_to = float(preset.get("scale_to", 1.0) or 1.0)
    if scale_to != 1.0:
        root.scale = (0.05, 0.05, 0.05)
        _key_object_scale(root, 1)
        root.scale = (scale_to, scale_to, scale_to)
        _key_object_scale(root, 36)
        _key_object_scale(root, 120)
        root.scale = (0.05, 0.05, 0.05)
        _key_object_scale(root, 132)
    context.scene.frame_end = max(context.scene.frame_end, 1 + frame_count, 132 if scale_to != 1.0 else 1)


# ---------------------------------------------------------------------------
# SOUND GAG (MovieSound.py) STAGING
#
# Sound gags do NOT use -chan skeletal animation.  MovieSound.py parents TWO
# static props to the Toon's right hold joint at the same time: the classic
# megaphone plus the instrument (bike horn, fog horn, electric megaphone...).
# The instrument starts at scale 0.001 (invisible), then runtime
# LerpScaleIntervals drive the whole gag:
#
#   t=0.00s  megaphoneShow   - both props parented to the hand
#   t=1.00s  instrumentAppear- instrument grows 0.001 -> instr_max over 0.2s
#   t=2.45s  attackTrack     - squash/stretch to instr_stretch and back
#            (tSound; the gag sfx plays here)
#   t=3.05s  instrumentshrink- instrument shrinks back to 0.001 over 0.1s
#   t=4.20s  megaphoneHide   - both props removed ("toon puts it away")
#
# The staging below reproduces that timeline at 24 fps with scale/visibility
# keyframes so a new instrument model can be authored and tuned visually.
# Tune the instrument control's pos/hpr/scale in the viewport, then copy the
# numbers into the gag's registry movie spec (hand_pos / hand_hpr / instr_max
# / instr_stretch in gag_battle_registry.json) or its MovieSound.py function.
# NOTE: instr_max / instr_stretch preset values are FINAL in-game scales
# (already multiplied by MovieSound.INSTRUMENT_SCALE_MODIFIER = 0.5).
# ---------------------------------------------------------------------------
SOUND_GAG_FPS = 24.0
SOUND_GAG_FRAME_SHOW = 1
SOUND_GAG_FRAME_GROW_START = 25
SOUND_GAG_FRAME_GROW_END = 30
SOUND_GAG_FRAME_STRETCH_START = 59
SOUND_GAG_FRAME_STRETCH_MID = 64
SOUND_GAG_FRAME_STRETCH_END = 69
SOUND_GAG_FRAME_SHRINK_START = 74
SOUND_GAG_FRAME_SHRINK_END = 76
SOUND_GAG_FRAME_HIDE = 101
SOUND_GAG_INSTR_MIN = 0.001


def _attach_battle_movie_prop_to_hand(context, root, hand="RIGHT"):
    """Attach a battle-movie prop root to the Toon hand and return the control.

    Reuses the prop-preview hand attachment (control Empty parented to the
    hold bone) and tags everything as movie-preview so Clear Movie Preview
    removes it.
    """
    _torso, _bone_name, controls = _attach_objects_to_toon_hand(
        context, [root], hand, apply_offset=False)
    control = controls[0]
    control[BATTLE_MOVIE_PREVIEW_PROP] = True
    _mark_battle_movie_preview(root)
    return control


def _key_sound_gag_instrument_scale(control, instr_max, instr_stretch):
    """Keyframe the MovieSound grow/stretch/shrink scale timeline."""
    min_scale = (SOUND_GAG_INSTR_MIN,) * 3
    timeline = (
        (SOUND_GAG_FRAME_SHOW, min_scale),
        (SOUND_GAG_FRAME_GROW_START, min_scale),
        (SOUND_GAG_FRAME_GROW_END, instr_max),
        (SOUND_GAG_FRAME_STRETCH_START, instr_max),
        (SOUND_GAG_FRAME_STRETCH_MID, instr_stretch),
        (SOUND_GAG_FRAME_STRETCH_END, instr_max),
        (SOUND_GAG_FRAME_SHRINK_START, instr_max),
        (SOUND_GAG_FRAME_SHRINK_END, min_scale),
    )
    for frame, scale in timeline:
        control.scale = scale
        _key_object_scale(control, frame)


def _stage_sound_gag_prop(context, root, preset, definition):
    """Stage a MovieSound.py sound gag: megaphone + instrument at the hand."""
    prop_name = preset.get("prop", "")
    # The classic megaphone is always the "carrier" prop, unless the preset
    # stages the megaphone itself as the instrument.
    mega_root = None
    if prop_name != "megaphone":
        mega_root = _import_battle_movie_prop(context, "megaphone")
        _attach_battle_movie_prop_to_hand(context, mega_root, "RIGHT")

    control = _attach_battle_movie_prop_to_hand(context, root, "RIGHT")
    control.location = Vector(preset.get("hand_pos", (-1.1, -1.4, 0.1)))
    hand_hpr = preset.get("hand_hpr", (145.0, 0.0, 0.0))
    control.rotation_mode = "XYZ"
    control.rotation_euler = _panda_hpr_to_blender_euler(*hand_hpr)

    instr_max = tuple(preset.get("instr_max", (0.325, 0.325, 0.325)))
    instr_stretch = tuple(preset.get("instr_stretch", (0.3, 0.55, 0.3)))
    _key_sound_gag_instrument_scale(control, instr_max, instr_stretch)

    for staged_root in (mega_root, root):
        if not staged_root:
            continue
        _key_object_visibility(staged_root, SOUND_GAG_FRAME_SHOW, True)
        _key_object_visibility(staged_root, SOUND_GAG_FRAME_HIDE - 1, True)
        _key_object_visibility(staged_root, SOUND_GAG_FRAME_HIDE, False)

    if control.animation_data and control.animation_data.action:
        _set_action_interpolation(control.animation_data.action, "LINEAR")
    context.scene.frame_end = max(context.scene.frame_end, SOUND_GAG_FRAME_HIDE + 9)
    return control


def _stage_battle_movie_splat(context, preset, definition):
    splat_name = preset.get("splat", "")
    if not splat_name:
        return None
    root = _import_battle_movie_prop(context, splat_name)
    action, frame_count = _apply_battle_movie_prop_chan(context, root, splat_name, "target")
    parent_name = root.get("toon_battle_prop_stage_parent", "")
    parent = bpy.data.objects.get(parent_name)
    if parent:
        parent.location.z += max(2.0, float(definition.get("height", 5.0)) * 0.75)
        parent[BATTLE_MOVIE_PREVIEW_PROP] = True
    _key_object_visibility(root, 1, False)
    _key_object_visibility(root, 72, False)
    _key_object_visibility(root, 73, True)
    root.scale = (1.0, 1.0, 1.0)
    _key_object_visibility(root, max(92, 73 + frame_count), False)
    if action:
        _set_action_interpolation(action, "LINEAR")
    context.scene.frame_end = max(context.scene.frame_end, max(96, 73 + frame_count))
    return root


def _configure_battle_movie_default_toon(settings):
    global _TOON_SHAPE_UPDATE_RUNNING
    previous_shape_update = _TOON_SHAPE_UPDATE_RUNNING
    _TOON_SHAPE_UPDATE_RUNNING = True
    try:
        settings.species = "r"
        settings.sex = "m"
        settings.head_style = "rsl"
        settings.torso_style = "ls"
        settings.leg_style = "l"
        settings.lod = "1000"
        _sync_legacy_body_bottom(settings)
    finally:
        _TOON_SHAPE_UPDATE_RUNNING = previous_shape_update


class TOONANIM_OT_scan(Operator):
    bl_idname = "toon_anim.scan_assets"
    bl_label = "Scan Toon BAMs"
    bl_description = "Scan phase folders for split Toon model/animation BAMs"

    def execute(self, context):
        global _SCAN_RUNNING
        scene = context.scene
        settings = scene.toon_anim_settings
        root = _clean_dir(settings.resource_root)
        if not root or not os.path.isdir(root):
            self.report({"ERROR"}, "Choose a Resource Root containing phase_* folders first.")
            return {"CANCELLED"}

        found = []
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in {"__pycache__"}]
            for filename in files:
                m = TOON_FILE_RE.match(filename)
                friendly_match = FRIENDLY_TOON_FILE_RE.match(filename)
                generic_match = None
                if not m and not friendly_match:
                    generic_match = _infer_scan_anim_metadata(filename)
                full = os.path.join(dirpath, filename)
                panda_path = _to_panda_path(root, full)
                if panda_path.startswith("phase_"):
                    phase = panda_path.split("/", 1)[0]
                elif m and m.group("name") not in MODEL_LODS:
                    phase = panda_path.split("/", 1)[0] if "/" in panda_path else "custom"
                elif friendly_match and friendly_match.group("name") not in MODEL_LODS:
                    phase = panda_path.split("/", 1)[0] if "/" in panda_path else "custom"
                elif generic_match:
                    # A custom-named animation that isn't under a phase_* folder
                    # (e.g. dropped straight into the resource root).
                    phase = _phase_from_panda_path(panda_path)
                else:
                    continue
                if m:
                    name = m.group("name")
                    body = m.group("body").lower()
                    bottom = m.group("bottom").lower()
                    part = m.group("part").lower()
                    kind = "model" if name in MODEL_LODS else "animation"
                elif friendly_match:
                    friendly = _friendly_match_metadata(friendly_match)
                    name = friendly["name"]
                    body = friendly["body"]
                    bottom = friendly["bottom"]
                    part = friendly["part"]
                    kind = "animation"
                else:
                    head_match = GENERIC_HEAD_FILE_RE.match(filename)
                    if head_match:
                        body = SPECIES_NAME_TO_CODE[head_match.group("species").lower()]
                        bottom = "heads"
                        part = "head"
                        name = head_match.group("lod")
                        kind = "model"
                    else:
                        # Last resort: any custom-named split-part animation
                        # (e.g. large_body_use_hammer.bam) that didn't match the
                        # strict/friendly patterns above.
                        generic = generic_match or _infer_scan_anim_metadata(filename)
                        if not generic:
                            continue
                        body = generic["body"]
                        bottom = generic["bottom"]
                        part = generic["part"]
                        name = generic["name"]
                        kind = "animation"
                found.append({
                    "phase": phase,
                    "body": body,
                    "bottom": bottom,
                    "part": part,
                    "name": name,
                    "kind": kind,
                    "path": panda_path,
                    "abs_path": full,
                })

        _SCAN_RUNNING = True
        try:
            scene.toon_anim_assets.clear()
            for asset in sorted(found, key=_asset_scan_sort_key):
                item = scene.toon_anim_assets.add()
                item.phase = asset["phase"]
                item.body = asset["body"]
                item.bottom = asset["bottom"]
                item.part = asset["part"]
                item.name = asset["name"]
                item.kind = asset["kind"]
                item.path = asset["path"]
                item.abs_path = asset["abs_path"]
                item.display_name = _asset_display_name(item.body, item.bottom, item.part, item.name, item.kind)
            scene.toon_anim_asset_index = 0
            prop_assets = _populate_prop_assets(scene, root)
            cog_animation_assets = _populate_cog_animation_assets(scene, root)
        finally:
            _SCAN_RUNNING = False

        animation_sets = {
            (asset["phase"], asset["body"], asset["bottom"], asset["name"])
            for asset in found
            if asset["kind"] == "animation"
        }
        message = "Scanned %s Toon files (%s animation sets), %s props, and %s Cog animations." % (
            len(found),
            len(animation_sets),
            len(prop_assets),
            len(cog_animation_assets),
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class _ImportMixin:
    def import_asset(self, context, asset):
        return _import_asset(context, asset)


class TOONANIM_OT_import_selected(Operator, _ImportMixin):
    bl_idname = "toon_anim.import_selected"
    bl_label = "Import Selected BAM/EGG"
    bl_description = "Convert selected BAM to EGG if needed and import it"

    def execute(self, context):
        assets = context.scene.toon_anim_assets
        idx = context.scene.toon_anim_asset_index
        if idx < 0 or idx >= len(assets):
            self.report({"ERROR"}, "No selected asset.")
            return {"CANCELLED"}
        if assets[idx].kind == "animation":
            return bpy.ops.toon_anim.import_animation_triplet()
        try:
            objects = self.import_asset(context, assets[idx])
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Imported %s objects." % len(objects)
        context.scene.toon_anim_settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_import_full_model(Operator, _ImportMixin):
    bl_idname = "toon_anim.import_full_model"
    bl_label = "Import Full Toon Model"
    bl_description = "Import legs, torso, and head model BAMs for the selected Toon shape and LOD"

    def execute(self, context):
        try:
            if not context.scene.toon_anim_assets:
                result = bpy.ops.toon_anim.scan_assets()
                if "CANCELLED" in result:
                    return {"CANCELLED"}
            imported, attached, restored_actions = _import_full_model_for_settings(
                context,
                replace_existing=True,
                restore_existing_actions=True,
            )
            rig = _ensure_tall_toon_control_rig(context, strict=False, focus=True)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        suffix = " Assembled %s." % ", ".join(attached) if attached else ""
        action_note = " Preserved %s active action(s)." % restored_actions if restored_actions else ""
        ik_note = " Tall IK controls are ready." if rig else ""
        message = "Imported full Toon model (%s objects).%s%s%s" % (imported, suffix, action_note, ik_note)
        context.scene.toon_anim_settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_import_tall_model(Operator, _ImportMixin):
    bl_idname = "toon_anim.import_tall_model"
    bl_label = "Import / Replace Tall Toon"
    bl_description = "Import the chosen head on a tall torso and tall legs, assemble it, and attach Tall IK"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        global _TOON_SHAPE_UPDATE_RUNNING
        settings = context.scene.toon_anim_settings
        previous_shape_update = _TOON_SHAPE_UPDATE_RUNNING
        _TOON_SHAPE_UPDATE_RUNNING = True
        try:
            settings.torso_style = "ld" if settings.sex == "f" else "ls"
            settings.leg_style = "l"
            _sync_legacy_body_bottom(settings)
        finally:
            _TOON_SHAPE_UPDATE_RUNNING = previous_shape_update

        try:
            if not context.scene.toon_anim_assets:
                result = bpy.ops.toon_anim.scan_assets()
                if "CANCELLED" in result:
                    return {"CANCELLED"}
            imported, attached, restored_actions = _import_full_model_for_settings(
                context,
                replace_existing=True,
                restore_existing_actions=True,
            )
            _ensure_tall_toon_control_rig(context, strict=True, focus=True)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        suffix = " Assembled %s." % ", ".join(attached) if attached else ""
        action_note = " Preserved %s active action(s)." % restored_actions if restored_actions else ""
        message = "Imported Tall Toon with automatic IK controls (%s objects).%s%s" % (
            imported,
            suffix,
            action_note,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_import_default_toon(Operator, _ImportMixin):
    bl_idname = "toon_anim.import_default_toon"
    bl_label = "Import Default Toon"
    bl_description = "Import a Rabbit Short Long head with long shorts torso and long legs"
    bl_options = {"REGISTER", "UNDO"}

    prepare_tall_ik: BoolProperty(
        name="Prepare Tall IK",
        description="Build and focus the authoring rig after import",
        default=True,
        options={"HIDDEN"},
    )

    def execute(self, context):
        global _TOON_SHAPE_UPDATE_RUNNING
        settings = context.scene.toon_anim_settings
        previous_shape_update = _TOON_SHAPE_UPDATE_RUNNING
        _TOON_SHAPE_UPDATE_RUNNING = True
        try:
            settings.species = "r"
            settings.sex = "m"
            settings.head_style = "rsl"
            settings.torso_style = "ls"
            settings.leg_style = "l"
            settings.lod = "1000"
            _sync_legacy_body_bottom(settings)
        finally:
            _TOON_SHAPE_UPDATE_RUNNING = previous_shape_update

        try:
            if not context.scene.toon_anim_assets:
                result = bpy.ops.toon_anim.scan_assets()
                if "CANCELLED" in result:
                    return {"CANCELLED"}
            imported, attached, restored_actions = _import_full_model_for_settings(
                context,
                replace_existing=True,
                restore_existing_actions=True,
            )
            if self.prepare_tall_ik:
                _ensure_tall_toon_control_rig(context, strict=True, focus=True)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        suffix = " Assembled %s." % ", ".join(attached) if attached else ""
        action_note = " Preserved %s active action(s)." % restored_actions if restored_actions else ""
        if self.prepare_tall_ik:
            message = "Imported Default Toon with automatic Tall IK controls (%s objects).%s%s" % (
                imported,
                suffix,
                action_note,
            )
        else:
            message = "Imported preview Toon (%s objects).%s%s" % (imported, suffix, action_note)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_assemble_full_model(Operator):
    bl_idname = "toon_anim.assemble_full_model"
    bl_label = "Assemble Imported Toon"
    bl_description = "Parent torso/head armatures to the same split-part joints used by the game"

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        legs = _latest_part_armature_for_settings(context, "legs")
        torso = _latest_part_armature_for_settings(context, "torso")
        head = _latest_part_armature_for_settings(context, "head")
        missing = [part for part, obj in (("legs", legs), ("torso", torso), ("head", head)) if not obj]
        if missing:
            self.report({"ERROR"}, "Missing imported armature(s): %s." % ", ".join(missing))
            return {"CANCELLED"}
        attached = _assemble_toon_parts(legs, torso, head)
        if not attached:
            self.report({"ERROR"}, "Could not find joint_hips/def_head attachment bones on the imported parts.")
            return {"CANCELLED"}
        rig = _ensure_tall_toon_control_rig(context, strict=False, focus=True)
        ik_note = " Tall IK controls are ready." if rig else ""
        message = "Assembled Toon parts: %s.%s" % (", ".join(attached), ik_note)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_import_animation_triplet(Operator, _ImportMixin):
    bl_idname = "toon_anim.import_animation_triplet"
    bl_label = "Load as Editable IK"
    bl_description = "Load the selected split Toon animation and convert it into one editable Tall IK clip"

    def execute(self, context):
        scene = context.scene
        assets = scene.toon_anim_assets
        idx = scene.toon_anim_asset_index
        if idx < 0 or idx >= len(assets):
            self.report({"ERROR"}, "Select an animation asset first.")
            return {"CANCELLED"}
        selected = assets[idx]
        if selected.kind != "animation":
            self.report({"ERROR"}, "Selected asset is a model, not an animation.")
            return {"CANCELLED"}
        try:
            bound, used_fallback, skipped_channels, _removed_actions = _bind_animation_triplet_with_tall_preview(
                context, selected
            )
            rig = _find_tall_toon_control_rig(context)
            converted = None
            if rig and _tall_rig_stock_preview_active(rig):
                action, frame_count, error = _retarget_tall_rig_stock_preview(context, rig)
                _focus_tall_rig_for_animation(context, rig, select_all=True)
                converted = (action, frame_count, error)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        fallback_note = " using fallback body/bottom" if used_fallback else ""
        skipped_note = "; skipped %s unmatched channels" % skipped_channels if skipped_channels else ""
        if converted:
            action, frame_count, error = converted
            approximate = error[0] > 0.001 or error[1] > 0.1 or error[2] > 0.001
            message = (
                "Loaded %s as editable Tall IK clip %s (%s frames)%s%s."
                % (selected.name, action.name, frame_count, fallback_note, skipped_note)
            )
            if approximate:
                message += " Non-stretch IK approximation: max %.4f units / %.2f degrees." % (
                    error[0],
                    error[1],
                )
        else:
            approximate = False
            message = "Bound %s part actions for %s%s%s." % (bound, selected.name, fallback_note, skipped_note)
        scene.toon_anim_settings.last_status = message
        self.report({"WARNING"} if approximate else {"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_load_custom_animation_file(Operator):
    bl_idname = "toon_anim.load_custom_animation_file"
    bl_label = "Load Custom Animation File"
    bl_description = "Bind one custom EGG/BAM animation file to the matching imported Toon part"

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        filepath = _clean_dir(settings.custom_anim_file)
        if not filepath or not os.path.isfile(filepath):
            self.report({"ERROR"}, "Choose a Custom Anim File first.")
            return {"CANCELLED"}
        if _find_tall_toon_control_rig(context):
            message = (
                "A Tall rig cannot safely preview only one split part. Load a complete Custom Animation Set "
                "(legs, torso, and head) as Editable IK instead."
            )
            settings.last_status = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}
        part = _custom_anim_part_to_internal(settings.custom_anim_part)
        try:
            meta, action, skipped_channels = _bind_custom_animation_file(context, filepath, part)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        _remember_custom_animation_file(settings, filepath, settings.custom_anim_part)
        skipped_note = "; skipped %s unmatched channels" % skipped_channels if skipped_channels else ""
        message = "Loaded custom %s animation: %s%s." % (meta["part"], action.name, skipped_note)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_load_custom_animation_set(Operator):
    bl_idname = "toon_anim.load_custom_animation_set"
    bl_label = "Load Custom Animation Set"
    bl_description = "Bind every matching legs/torso/head custom animation file from a folder to the imported Toon model"

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        folder = _clean_dir(settings.custom_anim_folder)
        rig_parts = None
        try:
            rig = _find_tall_toon_control_rig(context)
            if rig:
                rig_parts = _tall_enter_bone_mode(context, rig)
            bound, skipped_channels, missing_parts = _bind_custom_animation_set(
                context,
                folder,
                settings.custom_anim_name,
            )
            converted = None
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        # Bone keys live on the parts; select them so the Timeline shows them.
        try:
            _focus_part_armatures_for_bone_keys(context, rig_parts)
        except Exception as error:
            print("[Toon Anim] Could not focus the part armatures: %s" % error)

        _remember_custom_animation_set(settings, folder, settings.custom_anim_name)
        skipped_note = "; skipped %s unmatched channels" % skipped_channels if skipped_channels else ""
        missing_note = "; no imported %s armature(s)" % ", ".join(missing_parts) if missing_parts else ""
        parts = ", ".join(meta["part"] for meta, _action in bound)
        if converted:
            action, frame_count, error = converted
            message = "Loaded custom set %s as editable Tall IK clip %s (%s frames)%s%s." % (
                settings.custom_anim_name,
                action.name,
                frame_count,
                skipped_note,
                missing_note,
            )
            approximate = error[0] > 0.001 or error[1] > 0.1 or error[2] > 0.001
        else:
            approximate = False
            message = "Loaded custom animation set %s for %s%s%s." % (
                settings.custom_anim_name,
                parts,
                skipped_note,
                missing_note,
            )
        settings.last_status = message
        self.report({"WARNING"} if approximate else {"INFO"}, message)
        return {"FINISHED"}



class TOONANIM_OT_set_splice_frame(Operator):
    bl_idname = "toon_anim.set_splice_frame"
    bl_label = "Set Splice Frame"
    bl_description = "Set the animation splice start or end frame to the current scene frame"
    bl_options = {"REGISTER", "UNDO"}

    target: EnumProperty(
        name="Target",
        items=(
            ("START", "Start", "Set Copy Start to the current frame"),
            ("END", "End", "Set Copy End to the current frame"),
        ),
        default="START",
    )

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        frame = int(context.scene.frame_current)
        if self.target == "END":
            settings.anim_splice_end = frame
        else:
            settings.anim_splice_start = frame
        return {"FINISHED"}


class TOONANIM_OT_copy_animation_section(Operator):
    bl_idname = "toon_anim.copy_animation_section"
    bl_label = "Copy Animation Section"
    bl_description = "Copy full action keys or a frame section from the active loaded Toon/armature animations"
    bl_options = {"REGISTER", "UNDO"}

    use_action_range: BoolProperty(
        name="Whole Action",
        description="Copy the entire keyed range of each source action instead of the manual Copy Start/End range",
        default=False,
    )

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if rig and _tall_rig_stock_preview_active(rig):
            message = "Convert Stock Preview to Controls, or Return to Controls, before copying a splice section."
            settings.last_status = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}
        tall_linked_action = None
        common_range = None
        if rig and getattr(settings, "anim_splice_target_mode", "TOON") == "TOON":
            if settings.anim_splice_selected_bones_only:
                message = (
                    "Selected Bones Only cannot be used with linked Tall clips because the hidden correction "
                    "and support curves must stay together."
                )
                settings.last_status = message
                self.report({"ERROR"}, message)
                return {"CANCELLED"}
            try:
                tall_linked_action = _validate_active_tall_control_clip_set(context, rig)
            except Exception as e:
                settings.last_status = str(e)
                self.report({"ERROR"}, str(e))
                return {"CANCELLED"}
            if not tall_linked_action or not bool(tall_linked_action.get(TALL_TOON_CONTROL_CLIP_TAG)):
                message = "Convert a Stock Preview or activate a saved Tall Control Clip before copying."
                settings.last_status = message
                self.report({"ERROR"}, message)
                return {"CANCELLED"}
            if self.use_action_range:
                common_range = _tall_control_clip_action_range(tall_linked_action)
        armatures = _anim_splice_source_armatures(context)
        if not armatures:
            message = "No Toon/armature objects found to copy animation from."
            settings.last_status = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}

        items = []
        skipped = []
        try:
            for armature in armatures:
                action = armature.animation_data.action if armature.animation_data else None
                if not action:
                    skipped.append(armature.name)
                    continue
                if common_range is not None:
                    source_start, source_end = common_range
                elif self.use_action_range:
                    source_start, source_end = _anim_splice_action_range(action)
                else:
                    source_start = int(settings.anim_splice_start)
                    source_end = int(settings.anim_splice_end)
                    if source_end < source_start:
                        source_start, source_end = source_end, source_start
                item = _anim_splice_action_payload(
                    armature,
                    action,
                    source_start,
                    source_end,
                    selected_bones_only=bool(settings.anim_splice_selected_bones_only),
                )
                if tall_linked_action:
                    item["tall_linked_slot"] = "controls" if armature == rig else armature.get("toon_part", "")
                    item["reset_missing_pose_curves"] = True
                if item["curves"] or tall_linked_action:
                    items.append(item)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        if not items:
            message = "No keyed animation curves were found in the requested copy range."
            if skipped:
                message += " Skipped armatures without actions: %s." % ", ".join(skipped)
            settings.last_status = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}

        payload = {
            "kind": ANIM_SPLICE_CLIPBOARD_KIND,
            "version": 2 if tall_linked_action else 1,
            "target_mode": getattr(settings, "anim_splice_target_mode", "TOON"),
            "selected_bones_only": bool(settings.anim_splice_selected_bones_only),
            "tall_linked_control_clip": bool(tall_linked_action),
            "items": items,
        }
        _anim_splice_write_clipboard(context, payload)

        part_labels = []
        for item in items:
            label = item.get("part") or item.get("object_name") or "action"
            part_labels.append("%s:%s-%s" % (label, item.get("source_start"), item.get("source_end")))
        message = "Copied animation section for %s." % ", ".join(part_labels)
        if skipped:
            message += " Skipped %s without actions." % ", ".join(skipped)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_paste_animation_section(Operator):
    bl_idname = "toon_anim.paste_animation_section"
    bl_label = "Paste Animation Section"
    bl_description = "Paste the copied animation section at the current frame in the current target animation"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if rig and _tall_rig_stock_preview_active(rig):
            message = "Convert Stock Preview to Controls, or Return to Controls, before pasting a splice section."
            settings.last_status = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}
        try:
            payload = _anim_splice_read_clipboard(context)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        targets = _anim_splice_target_armatures(context)
        if not targets:
            message = "No Toon/armature targets found to paste animation onto."
            settings.last_status = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}

        paste_start = int(context.scene.frame_current)
        insert_gap = bool(getattr(settings, "anim_splice_insert_gap", False))
        shifted_actions = set()
        total_inserted = 0
        total_removed = 0
        pasted_labels = []
        max_end = paste_start
        action_snapshots = []
        active_tall_action = None

        try:
            items = list(payload.get("items", ()))
            tall_payload = bool(payload.get("tall_linked_control_clip")) or (
                payload.get("target_mode") == "TOON"
                and any(item.get("tall_control_rig") for item in items)
            )
            prepared = []
            if tall_payload:
                if not rig or getattr(settings, "anim_splice_target_mode", "TOON") != "TOON":
                    raise RuntimeError("A linked Tall clip must be pasted with Copy/Paste Target set to Loaded Toon + Controls.")
                if payload.get("selected_bones_only"):
                    raise RuntimeError("This Tall clipboard is incomplete. Recopy it with Selected Bones Only turned off.")
                active_tall_action = _validate_active_tall_control_clip_set(context, rig)
                if not active_tall_action or not bool(active_tall_action.get(TALL_TOON_CONTROL_CLIP_TAG)):
                    raise RuntimeError("Create or activate a Tall Control Clip before pasting a linked animation set.")
                item_by_slot = {}
                for item in items:
                    slot = item.get("tall_linked_slot")
                    if not slot:
                        slot = "controls" if item.get("tall_control_rig") else item.get("part", "")
                    if slot in item_by_slot:
                        raise RuntimeError("The Tall clipboard contains more than one %s action slot." % slot)
                    item_by_slot[slot] = item
                expected_slots = set(PARTS) | {"controls"}
                missing_slots = sorted(expected_slots - set(item_by_slot))
                unexpected_slots = sorted(set(item_by_slot) - expected_slots)
                if missing_slots or unexpected_slots:
                    detail = []
                    if missing_slots:
                        detail.append("missing %s" % ", ".join(missing_slots))
                    if unexpected_slots:
                        detail.append("unexpected %s" % ", ".join(unexpected_slots))
                    raise RuntimeError("Incomplete Tall clipboard (%s). Copy the linked clip again." % "; ".join(detail))
                parts = _tall_rig_parts_from_metadata(context, rig)
                target_by_slot = {part: parts[part] for part in PARTS}
                target_by_slot["controls"] = rig
                prepared = [(item_by_slot[slot], target_by_slot[slot]) for slot in tuple(PARTS) + ("controls",)]
            else:
                for item in items:
                    armature = _anim_splice_find_target_for_item(context, item, targets, item_count=len(items))
                    if armature:
                        prepared.append((item, armature))

            if not prepared:
                raise RuntimeError("The copied animation section did not match any current target armatures.")
            target_ids = [id(armature) for _item, armature in prepared]
            if len(target_ids) != len(set(target_ids)):
                raise RuntimeError("More than one clipboard action matched the same target armature.")
            snapshotted_actions = set()
            for _item, armature in prepared:
                action = armature.animation_data.action if armature.animation_data else None
                if tall_payload and not action:
                    raise RuntimeError("Tall target %s has no active linked action." % armature.name)
                if action and action.name not in snapshotted_actions:
                    action_snapshots.append((action, _anim_splice_snapshot_action_keys(action)))
                    snapshotted_actions.add(action.name)

            for item, armature in prepared:
                inserted, removed, paste_end = _anim_splice_paste_item_to_armature(
                    context,
                    item,
                    armature,
                    paste_start,
                    insert_gap=insert_gap,
                    shifted_actions=shifted_actions,
                    reset_missing_pose_curves=bool(item.get("reset_missing_pose_curves")) and tall_payload,
                )
                max_end = max(max_end, paste_end)
                if inserted:
                    total_inserted += inserted
                    total_removed += removed
                    pasted_labels.append(armature.get("toon_part", "") or armature.name)
                elif tall_payload:
                    pasted_labels.append(armature.get("toon_part", "") or armature.name)

            if not total_inserted:
                raise RuntimeError("The copied animation section contains no keys that can be pasted.")

            if active_tall_action:
                clip_start, clip_end = _tall_control_clip_action_range(active_tall_action)
                active_tall_action["toon_tall_control_frame_start"] = int(clip_start)
                active_tall_action["toon_tall_control_frame_end"] = int(clip_end)
                context.scene.frame_start = min(context.scene.frame_start, int(clip_start))
                context.scene.frame_end = max(context.scene.frame_end, int(max_end), int(clip_end))
            else:
                context.scene.frame_end = max(context.scene.frame_end, int(max_end))
            context.view_layer.update()
        except Exception as e:
            for action, snapshot in action_snapshots:
                try:
                    _anim_splice_restore_action_keys(action, snapshot)
                except Exception as restore_error:
                    print("[Toon Anim] Could not roll back %s after splice failure: %s" % (action.name, restore_error))
            context.scene.frame_set(context.scene.frame_current)
            context.view_layer.update()
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        mode_note = "inserted" if insert_gap else "pasted"
        message = "%s %d keys at frame %d for %s" % (mode_note.capitalize(), total_inserted, paste_start, ", ".join(pasted_labels))
        if total_removed and not insert_gap:
            message += " after replacing %d old keys" % total_removed
        message += "."
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_create_battle_stage(Operator):
    bl_idname = "toon_anim.create_battle_stage"
    bl_label = "Create Battle Stage Anchors"
    bl_description = "Create launch and target empties for authoring an animated battle prop path"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        launch, target = _create_or_update_battle_stage_anchors(context, reset_to_real_points=True)
        floor_target = bpy.data.objects.get(DEFAULT_BATTLE_FLOOR_TARGET)
        _select_objects(context, [obj for obj in (launch, target, floor_target) if obj], active=launch)
        message = "Created real 1v1 anchors: Toon root Y=-6, Cog/root floor Y=5."
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}



class TOONANIM_OT_build_battle_prop_preview_scene(Operator):
    bl_idname = "toon_anim.build_battle_prop_preview_scene"
    bl_label = "Build Real Battle Preview Scene"
    bl_description = "Create real 1v1 battle anchors, place the default Toon at launch, and place Mr. Hollywood at the target"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            if not context.scene.toon_anim_assets:
                result = bpy.ops.toon_anim.scan_assets()
                if "CANCELLED" in result:
                    return {"CANCELLED"}
            launch, target = _create_or_update_battle_stage_anchors(context, reset_to_real_points=True)

            global _TOON_SHAPE_UPDATE_RUNNING
            previous_shape_update = _TOON_SHAPE_UPDATE_RUNNING
            _TOON_SHAPE_UPDATE_RUNNING = True
            try:
                settings.species = "r"
                settings.sex = "m"
                settings.head_style = "rsl"
                settings.torso_style = "ls"
                settings.leg_style = "l"
                settings.lod = "1000"
                _sync_legacy_body_bottom(settings)
            finally:
                _TOON_SHAPE_UPDATE_RUNNING = previous_shape_update

            _import_full_model_for_settings(context, replace_existing=True, restore_existing_actions=True)
            toon_placed = _place_preview_toon_at_launch(context, launch)

            settings.cog_type = "mh"
            settings.cog_variant = "normal"
            _objects, body_armature, definition = _import_cog_for_settings(context)
            cog_placed = _place_preview_cog_at_target(context, body_armature, target)

            _select_objects(context, [launch, target], active=launch)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        message = "Built real 1v1 preview: default Toon at launch, %s at target, root spacing %.1f units." % (
            definition["label"],
            float(settings.battle_prop_authored_distance or DEFAULT_BATTLE_AUTHORED_DISTANCE),
        )
        if not toon_placed:
            message += " Toon placement could not be verified."
        if not cog_placed:
            message += " Cog placement could not be verified."
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_build_battle_movie_preview_scene(Operator):
    bl_idname = "toon_anim.build_battle_movie_preview_scene"
    bl_label = "Build Movie Gag Scene"
    bl_description = "Build a Toon/Cog/gag preview from the selected Toontown battle movie preset"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        settings = scene.toon_anim_settings
        preset = _battle_movie_preset(settings.battle_movie_gag)
        try:
            if not preset.get("source_only") and (not scene.toon_anim_assets or not scene.toon_cog_anim_assets):
                result = bpy.ops.toon_anim.scan_assets()
                if "CANCELLED" in result:
                    return {"CANCELLED"}

            removed_preview_objects = _remove_battle_movie_preview_objects(context)
            launch, target = _create_or_update_battle_stage_anchors(context, reset_to_real_points=True)

            if preset.get("source_only"):
                scene.frame_start = 0
                scene.frame_end = max(scene.frame_end, 96)
                scene.frame_set(scene.frame_start)
                _add_battle_movie_timeline_markers(scene, preset)
                _select_objects(context, [launch, target], active=launch)
                detail = ""
                if removed_preview_objects:
                    detail = " Removed %d old movie preview object(s)." % removed_preview_objects
                message = "Selected %s from %s. This is a source/reference movie entry; use a mapped gag preset to auto-stage actors and props.%s" % (
                    preset["label"],
                    preset["source"],
                    detail,
                )
                settings.last_status = message
                self.report({"INFO"}, message)
                return {"FINISHED"}

            _configure_battle_movie_default_toon(settings)
            _import_full_model_for_settings(context, replace_existing=True, restore_existing_actions=True)
            toon_placed = _place_preview_toon_at_launch(context, launch)

            _objects, body_armature, definition = _import_cog_for_settings(context)
            cog_placed = _place_preview_cog_at_target(context, body_armature, target)

            notes = []
            toon_asset = None
            toon_fallback = False
            toon_skipped = 0
            toon_anim = preset.get("toon_anim", "")
            if toon_anim:
                try:
                    toon_asset, _toon_bound, toon_fallback, toon_skipped = _bind_toon_animation_by_game_name(
                        context,
                        toon_anim,
                    )
                except RuntimeError as e:
                    notes.append(str(e))
            else:
                notes.append("no Toon animation mapped")

            cog_asset = None
            cog_action = None
            cog_skipped = 0
            cog_anim = preset.get("cog_anim", "")
            if cog_anim:
                try:
                    cog_asset, cog_action, cog_skipped = _bind_cog_animation_by_game_name(
                        context,
                        body_armature,
                        cog_anim,
                    )
                except RuntimeError as e:
                    notes.append(str(e))
            else:
                notes.append("no Cog animation mapped")

            scene.frame_start = 0
            scene.frame_end = max(scene.frame_end, _action_frame_end(cog_action), 96)
            root = None
            splat = None
            prop_name = preset.get("prop", "")
            if prop_name:
                try:
                    root = _import_battle_movie_prop(context, prop_name)
                    if preset.get("sound_gag"):
                        _stage_sound_gag_prop(context, root, preset, definition)
                    elif preset.get("flight"):
                        entry = BATTLE_PROP_MODEL_MAP.get(prop_name, {})
                        if entry.get("chan"):
                            _apply_battle_movie_prop_chan(context, root, prop_name, preset.get("prop_origin", "launch"))
                        else:
                            _battle_movie_stage_prop_parent(context, root, preset.get("prop_origin", "launch"))
                        _stage_static_flight_prop(context, root, preset, definition)
                    else:
                        _stage_actor_prop(context, root, preset, definition)
                    splat = _stage_battle_movie_splat(context, preset, definition)
                except RuntimeError as e:
                    notes.append(str(e))
            else:
                notes.append("no Prop mapped")

            if not root:
                if preset.get("prop_origin") == "target":
                    _select_objects(context, [target], active=target)
                else:
                    _select_objects(context, [launch], active=launch)

            scene.frame_start = 0
            scene.frame_end = max(scene.frame_end, 96)
            scene.frame_set(scene.frame_start)
            _add_battle_movie_timeline_markers(scene, preset)
            if root or splat:
                _select_objects(context, [obj for obj in (root, splat) if obj], active=root)
            if settings.battle_movie_autoplay:
                try:
                    bpy.ops.screen.animation_play()
                except Exception:
                    pass
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        if removed_preview_objects:
            notes.append("removed %d old movie preview object(s)" % removed_preview_objects)
        if toon_fallback:
            notes.append("Toon anim used body fallback")
        skipped = int(toon_skipped or 0) + int(cog_skipped or 0)
        if skipped:
            notes.append("skipped %d unmatched channels" % skipped)
        if not toon_placed:
            notes.append("Toon placement not verified")
        if not cog_placed:
            notes.append("Cog placement not verified")
        detail = "; ".join(notes)
        if detail:
            detail = " (%s)" % detail
        message = "Built %s from %s: Toon %s, Cog %s, Prop %s%s." % (
            preset["label"],
            preset["source"],
            toon_asset.name if toon_asset else (preset.get("toon_anim") or "none"),
            cog_asset.name if cog_asset else (preset.get("cog_anim") or "none"),
            preset.get("prop") or "none",
            detail,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_play_battle_movie_preview_scene(Operator):
    bl_idname = "toon_anim.play_battle_movie_preview_scene"
    bl_label = "Play Movie Gag Scene"
    bl_description = "Play the currently built battle movie preview scene from the first frame"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        settings = scene.toon_anim_settings
        try:
            scene.frame_set(scene.frame_start)
            context.view_layer.update()
            bpy.ops.screen.animation_play()
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Playing battle movie preview from frame %d." % scene.frame_start
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_import_battle_prop(Operator, ImportHelper):
    bl_idname = "toon_anim.import_battle_prop"
    bl_label = "Import Toontown Battle Prop"
    bl_description = "Import a BAM/EGG battle prop and wrap it in an animated root Empty for prop flight authoring"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".bam"
    filter_glob: StringProperty(default="*.bam;*.egg;*.egg.pz", options={"HIDDEN"})

    def invoke(self, context, event):
        settings = context.scene.toon_anim_settings
        props_dir = os.path.join(_clean_dir(settings.resource_root), "phase_5", "models", "props")
        if os.path.isdir(props_dir):
            self.filepath = os.path.join(props_dir, "")
        return super().invoke(context, event)

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        temp_dir = None
        try:
            objects, temp_dir, source_path = _import_battle_prop_objects(context, self.filepath)
            actor_name = _battle_prop_actor_name_from_path(source_path)
            root = _wrap_battle_prop_in_root_empty(context, objects, actor_name)
            root["tt_prop_source_bam"] = source_path

            launch = bpy.data.objects.get(settings.battle_prop_launch_anchor or DEFAULT_BATTLE_LAUNCH_ANCHOR)
            if launch:
                root.location = launch.matrix_world.to_translation()

            # Save the clean Import Battle Prop baseline.  Copy Held Fit can now
            # use bottlerocket_root itself as the source after the artist moves
            # it into the Toon's hand, while Bake Fit Into -mod can restore the
            # root before applying the mesh-only held offset.
            _store_matrix_property(root, PROP_BATTLE_PROP_HELD_BASE_MATRIX_PROP, root.matrix_basis.copy())

            export_objects = [obj for obj in objects if obj.type == "MESH"] + [root]
            _select_objects(context, export_objects, active=root)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        finally:
            if temp_dir:
                shutil.rmtree(temp_dir, ignore_errors=True)

        message = "Imported battle prop %s with animated root %s." % (actor_name, root.name)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_snap_battle_prop_to_toon_hand(Operator):
    bl_idname = "toon_anim.snap_battle_prop_to_toon_hand"
    bl_label = "Snap Prop Root To Toon Hand"
    bl_description = "Move the selected battle prop root to the Toon hand pose without parenting, baking, or keyframing it"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            root = _active_battle_prop_root(context)
            torso, bone_name = _snap_battle_prop_root_to_toon_hand(
                context,
                root,
                settings.prop_preview_hand,
            )
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        _select_objects(context, [root], active=root)
        action_note = ""
        if root.animation_data and root.animation_data.action:
            action_note = " Root still has an action; insert/adjust a keyframe if you want the animation to keep this pose."
        message = "Moved %s to %s on %s without attaching or baking.%s" % (
            root.name,
            bone_name,
            torso.name,
            action_note,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


def _battle_prop_evaluated_world_min_z(context, root):
    """Return the lowest visible point under a battle-prop root."""
    depsgraph = context.evaluated_depsgraph_get()
    lowest = None
    meshes = [obj for obj in _object_descendants(root) if obj.type == "MESH"]
    for obj in meshes:
        try:
            evaluated = obj.evaluated_get(depsgraph)
            matrix = evaluated.matrix_world
            corners = evaluated.bound_box
        except Exception:
            matrix = obj.matrix_world
            corners = obj.bound_box
        for corner in corners:
            z = (matrix @ Vector(corner)).z
            if lowest is None or z < lowest:
                lowest = z
    return lowest


class TOONANIM_OT_snap_battle_prop_to_cog_floor(Operator):
    bl_idname = "toon_anim.snap_battle_prop_to_cog_floor"
    bl_label = "Snap Prop Bottom To Cog Floor"
    bl_description = "Move the selected battle prop so its lowest evaluated mesh point, not its origin, rests on the real Cog floor"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            root = _active_battle_prop_root(context)
            if not root:
                raise RuntimeError("Import/select a battle prop root first.")
            if root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP):
                _restore_battle_prop_hand_preview(root, restore_action=True)
            _create_or_update_battle_stage_anchors(context, reset_to_real_points=True)
            floor_target = bpy.data.objects.get(DEFAULT_BATTLE_FLOOR_TARGET)
            if not floor_target:
                raise RuntimeError("Could not create the Cog floor target.")
            floor_z = floor_target.matrix_world.to_translation().z
            lowest = _battle_prop_evaluated_world_min_z(context, root)
            if lowest is None:
                raise RuntimeError("The selected battle prop has no mesh geometry to align to the floor.")
            clearance = max(float(settings.battle_prop_floor_clearance), 0.0)
            matrix = root.matrix_world.copy()
            translation = matrix.to_translation()
            translation.z += floor_z + clearance - lowest
            matrix.translation = translation
            root.matrix_world = matrix
            context.view_layer.update()
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        _select_objects(context, [root], active=root)
        message = "Moved %s so its visible bottom rests %.3f units above %s." % (
            root.name,
            max(float(settings.battle_prop_floor_clearance), 0.0),
            floor_target.name,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_attach_battle_prop_to_toon_hand(Operator):
    bl_idname = "toon_anim.attach_battle_prop_to_toon_hand"
    bl_label = "Attach Prop To Toon Hand"
    bl_description = "Temporarily parent the selected battle prop root to the Toon hand for held -mod lineup preview"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            root = _active_battle_prop_root(context)
            torso, bone_name = _attach_battle_prop_root_to_toon_hand_preview(
                context,
                root,
                settings.prop_preview_hand,
            )
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        _select_objects(context, [root], active=root)
        message = "Attached %s to %s on %s for preview. Move/rotate the root locally, then Copy Held Fit." % (
            root.name,
            bone_name,
            torso.name,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_play_selected_toon_animation_only(Operator):
    bl_idname = "toon_anim.play_selected_toon_animation_only"
    bl_label = "Play Selected Toon Animation Only"
    bl_description = "Load the selected Toon animation set and start viewport playback while hand-preview battle props follow the Toon hand only"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        settings = scene.toon_anim_settings
        try:
            if not scene.toon_anim_assets:
                result = bpy.ops.toon_anim.scan_assets()
                if "CANCELLED" in result:
                    return {"CANCELLED"}
            selected = _active_or_first_visible_animation_asset(scene, settings)
            if not selected:
                raise RuntimeError("No Toon animations match the current search.")
            if not _has_imported_body_objects(context):
                raise RuntimeError("Import the default Toon first, then play the selected animation.")

            # Keep preview-attached battle props from playing their own flight
            # path while checking the Toon hand pose.  Non-preview props are left
            # alone so normal prop animation authoring is not disturbed.
            muted_roots = 0
            for obj in context.scene.objects:
                root = _battle_prop_root_from_object(obj)
                if not root or root != obj or not root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP):
                    continue
                if root.animation_data and root.animation_data.action:
                    root[PROP_BATTLE_PROP_HAND_PREVIEW_ACTION_PROP] = root.animation_data.action.name
                    root.animation_data.action = None
                    muted_roots += 1

            bound, used_fallback, skipped_channels, _removed_actions = _bind_animation_triplet_with_tall_preview(
                context, selected
            )
            scene.frame_set(scene.frame_start)
            context.view_layer.update()
            try:
                if not getattr(context.screen, "is_animation_playing", False):
                    bpy.ops.screen.animation_play()
            except Exception:
                pass
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        fallback_note = " using fallback body/bottom" if used_fallback else ""
        skipped_note = "; skipped %s unmatched channels" % skipped_channels if skipped_channels else ""
        muted_note = "; muted %s preview prop action(s)" % muted_roots if muted_roots else ""
        message = "Playing Toon animation %s (%s part action(s)%s%s%s)." % (
            selected.name,
            bound,
            fallback_note,
            skipped_note,
            muted_note,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


def _find_battle_prop_root(context):
    # Prefer the active object's own prop root, then fall back to scanning.
    obj = context.view_layer.objects.active
    while obj is not None:
        if obj.get("toon_battle_prop_root") or obj.get("tt_prop_export_root"):
            return obj
        obj = obj.parent
    for scene_obj in context.scene.objects:
        if scene_obj.get("toon_battle_prop_root") or scene_obj.get("tt_prop_export_root"):
            return scene_obj
    return None


def _battle_prop_root_joint_name(root, actor_name):
    root_name = _clean_name(_strip_blender_suffix(getattr(root, "name", "")), "%s_root" % actor_name)
    if root_name == actor_name:
        root_name = "%s_root" % actor_name
    return root_name


def _battle_prop_export_selection(root):
    objects = []
    if root:
        objects.append(root)
        for child in _object_descendants(root):
            if child.type == "MESH":
                objects.append(child)
            elif child.type == "EMPTY":
                name = _strip_blender_suffix(child.name).lower()
                if name.startswith("joint_") or name.startswith("fx_"):
                    objects.append(child)
    return objects


def _matrix_to_panda_hpr(matrix):
    """Convert a Blender 3x3 rotation matrix to Panda3D h/p/r degrees.

    Panda composes hpr as Rz(h) @ Rx(p) @ Ry(r) in a Z-up right-handed
    space (roll first, then pitch, then heading), which matches Blender's
    axes directly, so no basis change is needed.
    """
    sp = max(-1.0, min(1.0, matrix[2][1]))
    p = math.asin(sp)
    if abs(sp) < 0.9999:
        h = math.atan2(-matrix[0][1], matrix[1][1])
        r = math.atan2(-matrix[2][0], matrix[2][2])
    else:
        h = math.atan2(matrix[1][0], matrix[0][0])
        r = 0.0
    return (math.degrees(h), math.degrees(p), math.degrees(r))


def _unwrap_angle(previous, value):
    if previous is None:
        return value
    while value - previous > 180.0:
        value -= 360.0
    while value - previous < -180.0:
        value += 360.0
    return value


def _format_egg_anim_values(values, indent):
    rows = []
    for i in range(0, len(values), 6):
        rows.append(indent + " ".join("%.6f" % v for v in values[i:i + 6]))
    return "\n".join(rows)


def _write_prop_chan_egg(egg_path, bundle_name, root_joint_name, fps, channels):
    lines = []
    lines.append("<CoordinateSystem> { Z-Up }")
    lines.append("")
    lines.append("<Table> {")
    lines.append("  <Bundle> %s {" % bundle_name)
    lines.append('    <Table> "<skeleton>" {')
    lines.append("      <Table> %s {" % root_joint_name)
    lines.append("        <Xfm$Anim_S$> xform {")
    lines.append("          <Scalar> fps { %.6f }" % fps)
    for channel in ("i", "j", "k", "h", "p", "r", "x", "y", "z"):
        if channel not in channels:
            continue
        lines.append("          <S$Anim> %s {" % channel)
        lines.append("            <V> {")
        lines.append(_format_egg_anim_values(channels[channel], "              "))
        lines.append("            }")
        lines.append("          }")
    lines.append("        }")
    lines.append("      }")
    lines.append("    }")
    lines.append("  }")
    lines.append("}")
    with open(egg_path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


class TOONANIM_OT_export_battle_prop_anim(Operator):
    bl_idname = "toon_anim.export_battle_prop_anim"
    bl_label = "Export Battle Prop Actor Pair"
    bl_description = (
        "Export the selected/imported battle prop as a one-joint Actor pair: "
        "prop-mod.egg/.bam plus prop-chan.egg/.bam. The Actor bundle uses the "
        "prop key, while the animated root joint uses the root Empty name and the mesh is rigid-bound to it."
    )

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        scene = context.scene
        root = _find_battle_prop_root(context)
        if root is None:
            self.report({"ERROR"}, "No battle prop root found. Use Import Battle Prop first, then select the root Empty.")
            return {"CANCELLED"}
        if root.get(PROP_BATTLE_PROP_HAND_PREVIEW_PROP):
            _restore_battle_prop_hand_preview(root, restore_action=True)

        actor_name = root.get("tt_prop_actor_name") or re.sub(r"_root$", "", root.name)
        actor_name = _clean_name(actor_name, "prop")
        root_joint_name = _battle_prop_root_joint_name(root, actor_name)
        export_root = _clean_dir(settings.export_root)
        if not export_root:
            self.report({"ERROR"}, "Choose an Export Root first (Export panel).")
            return {"CANCELLED"}
        out_dir = Path(export_root)
        out_dir.mkdir(parents=True, exist_ok=True)

        if not hasattr(bpy.ops.export_scene, "panda3d_bam"):
            self.report({"ERROR"}, "The Toontown BAM Exporter addon is not enabled. Enable it, then use this button again.")
            return {"CANCELLED"}

        export_objects = _battle_prop_export_selection(root)
        if not any(obj.type == "MESH" for obj in export_objects):
            self.report({"ERROR"}, "The selected battle prop root has no visible mesh children to export.")
            return {"CANCELLED"}

        old_selection = list(context.selected_objects)
        old_active = context.view_layer.objects.active
        old_frame = scene.frame_current
        filepath = str(out_dir / ("%s.bam" % actor_name))
        launch_name = settings.battle_prop_launch_anchor or DEFAULT_BATTLE_LAUNCH_ANCHOR
        target_name = settings.battle_prop_target_anchor or DEFAULT_BATTLE_TARGET_ANCHOR
        use_stage = bool(bpy.data.objects.get(launch_name) and bpy.data.objects.get(target_name))
        fps = scene.render.fps / scene.render.fps_base

        try:
            bpy.ops.object.select_all(action="DESELECT")
            for obj in export_objects:
                obj.select_set(True)
            context.view_layer.objects.active = root

            result = bpy.ops.export_scene.panda3d_bam(
                filepath=filepath,
                export_mode="ACTOR_PAIR",
                use_selection=True,
                apply_modifiers=True,
                keep_egg=True,
                actor_name=actor_name,
                use_scene_frame_range=True,
                frame_start=scene.frame_start,
                frame_end=scene.frame_end,
                frame_step=1,
                fps=fps,
                use_stage_anchors=use_stage,
                launch_anchor_name=launch_name,
                target_anchor_name=target_name,
                authored_distance=float(settings.battle_prop_authored_distance or DEFAULT_BATTLE_AUTHORED_DISTANCE),
                prevent_floor_penetration=bool(settings.battle_prop_prevent_floor_penetration),
                floor_clearance=float(settings.battle_prop_floor_clearance),
            )
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        finally:
            scene.frame_set(old_frame)
            try:
                bpy.ops.object.select_all(action="DESELECT")
                for obj in old_selection:
                    if obj and obj.name in bpy.data.objects:
                        obj.select_set(True)
                if old_active and old_active.name in bpy.data.objects:
                    context.view_layer.objects.active = old_active
            except Exception:
                pass

        if "CANCELLED" in result:
            settings.last_status = "Battle prop Actor pair export was cancelled or failed."
            return {"CANCELLED"}

        message = "Exported root-skinned battle prop Actor pair for %s using root joint %s." % (actor_name, root_joint_name)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}



class TOONANIM_OT_import_battle_prop_actor_pair(Operator, ImportHelper):
    bl_idname = "toon_anim.import_battle_prop_actor_pair"
    bl_label = "Import -mod + Load -chan"
    bl_description = "Import an existing animated prop -mod file, find its matching -chan file, and play it in the real battle stage"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".bam"
    filter_glob: StringProperty(default="*-mod.bam;*-mod.egg;*.bam;*.egg;*.egg.pz", options={"HIDDEN"})

    def invoke(self, context, event):
        settings = context.scene.toon_anim_settings
        if settings.battle_prop_model_file and os.path.isfile(_clean_dir(settings.battle_prop_model_file)):
            self.filepath = _clean_dir(settings.battle_prop_model_file)
        else:
            props_dir = os.path.join(_clean_dir(settings.resource_root), "phase_5", "models", "props")
            if os.path.isdir(props_dir):
                self.filepath = os.path.join(props_dir, "")
        return super().invoke(context, event)

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        temp_dir = None
        try:
            launch, _target = _create_or_update_battle_stage_anchors(context, reset_to_real_points=True)
            objects, temp_dir, source_path = _import_battle_prop_objects(context, self.filepath)
            actor_name = _battle_prop_actor_name_from_path(source_path)
            root = _wrap_battle_prop_in_root_empty(context, objects, actor_name)
            root["tt_prop_source_bam"] = source_path
            settings.battle_prop_model_file = source_path
            root.location = launch.matrix_world.to_translation()
            _store_matrix_property(root, PROP_BATTLE_PROP_HELD_BASE_MATRIX_PROP, root.matrix_basis.copy())

            chan_path = _prop_anim_sibling_path(source_path)
            loaded_note = ""
            if os.path.isfile(chan_path):
                settings.battle_prop_anim_file = chan_path
                _action, fps, frame_count = _apply_prop_chan_to_root(context, root, chan_path)
                loaded_note = " Loaded %s frame(s) at %.1f fps from %s." % (frame_count, fps, Path(chan_path).name)
            else:
                settings.battle_prop_anim_file = chan_path
                loaded_note = " No matching -chan file found beside it; use Attach -chan To Selected."

            export_objects = [obj for obj in objects if obj.type == "MESH"] + [root]
            _select_objects(context, export_objects, active=root)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        finally:
            if temp_dir:
                shutil.rmtree(temp_dir, ignore_errors=True)

        message = "Imported animated prop model %s with preview root %s.%s" % (actor_name, root.name, loaded_note)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_load_battle_prop_chan(Operator, ImportHelper):
    bl_idname = "toon_anim.load_battle_prop_chan"
    bl_label = "Attach -chan To Selected"
    bl_description = "Load a prop -chan BAM/EGG onto the selected battle prop root for viewport playback"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".bam"
    filter_glob: StringProperty(default="*-chan.bam;*-chan.egg;*.bam;*.egg;*.egg.pz", options={"HIDDEN"})

    def invoke(self, context, event):
        settings = context.scene.toon_anim_settings
        root = _active_battle_prop_root(context)
        candidate = ""
        if settings.battle_prop_anim_file:
            candidate = _clean_dir(settings.battle_prop_anim_file)
        if (not candidate or not os.path.isfile(candidate)) and root:
            candidate = _prop_anim_sibling_path(root.get("tt_prop_source_bam", root.get("toon_prop_source_path", "")))
        if candidate:
            self.filepath = candidate
        else:
            props_dir = os.path.join(_clean_dir(settings.resource_root), "phase_5", "models", "props")
            if os.path.isdir(props_dir):
                self.filepath = os.path.join(props_dir, "")
        return super().invoke(context, event)

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            root = _active_battle_prop_root(context)
            action, fps, frame_count = _apply_prop_chan_to_root(context, root, self.filepath)
            settings.battle_prop_anim_file = _clean_dir(self.filepath)
            _select_objects(context, [root], active=root)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        message = "Loaded prop channel %s onto %s (%s frames at %.1f fps)." % (
            action.name,
            root.name,
            frame_count,
            fps,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_play_battle_prop_chan(Operator):
    bl_idname = "toon_anim.play_battle_prop_chan"
    bl_label = "Play Prop Preview"
    bl_description = "Start playback for the currently loaded animated prop channel"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        root = _active_battle_prop_root(context)
        if not root or not root.animation_data or not root.animation_data.action:
            message = "No selected battle prop root has a loaded -chan action."
            settings.last_status = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}
        context.scene.frame_set(context.scene.frame_start)
        try:
            if not getattr(context.screen, "is_animation_playing", False):
                bpy.ops.screen.animation_play()
        except Exception:
            pass
        message = "Playing %s on %s." % (root.animation_data.action.name, root.name)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


def _is_part_locator_name(name):
    return _is_prop_locator_name(name)


def _key_loop_safe_spin(context, empty, spin_axis, turns):
    """Key a linear spin on a part Empty sized for a seamless Actor.loop().

    The full-turn key is placed one frame PAST the scene end: the exported clip
    samples start..end inclusive, so the last exported frame lands one step
    short of the start pose and looping playback never doubles a frame.
    Existing rotation keys on the Empty are removed first.
    """
    scene = context.scene
    start = scene.frame_start
    end = scene.frame_end
    if end <= start:
        end = start + 59
        scene.frame_end = end
    if empty.animation_data and empty.animation_data.action:
        action = empty.animation_data.action
        for curve in [c for c in action.fcurves if c.data_path == "rotation_euler"]:
            action.fcurves.remove(curve)
    axis_index = {"X": 0, "Y": 1, "Z": 2}[spin_axis]
    empty.rotation_mode = "XYZ"
    empty.rotation_euler = (0.0, 0.0, 0.0)
    empty.keyframe_insert("rotation_euler", frame=start)
    spin = [0.0, 0.0, 0.0]
    spin[axis_index] = math.tau * turns
    empty.rotation_euler = spin
    empty.keyframe_insert("rotation_euler", frame=end + 1)
    if empty.animation_data and empty.animation_data.action:
        for curve in empty.animation_data.action.fcurves:
            if curve.data_path == "rotation_euler":
                for point in curve.keyframe_points:
                    point.interpolation = "LINEAR"
                curve.update()
    return start, end


class TOONANIM_OT_make_rotating_prop_part(Operator):
    bl_idname = "toon_anim.make_rotating_prop_part"
    bl_label = "Make Selected Meshes A Moving Part"
    bl_description = (
        "Turn the selected mesh(es) into one moving part of a multi-part animated prop: "
        "creates a joint_<name> Empty under the battle prop root and parents the meshes to it. "
        "The exporter skins these meshes to that joint so the -chan can move them while the "
        "rest of the prop stays still. Animate the joint_<name> Empty by hand, or use "
        "Key Looping Spin On Part for an automatic seamless spin"
    )
    bl_options = {"REGISTER", "UNDO"}

    part_name: StringProperty(
        name="Part Name",
        default="head",
        description="Joint becomes joint_<name>; must be unique within this prop",
    )
    pivot: EnumProperty(
        name="Pivot",
        items=(
            ("ACTIVE", "Active Mesh Origin", "Pivot on the active mesh object's origin"),
            ("CURSOR", "3D Cursor", "Pivot on the 3D cursor"),
            ("MEDIAN", "Selection Median", "Pivot on the median of the selected mesh origins"),
        ),
        default="ACTIVE",
    )
    spin_axis: EnumProperty(
        name="Spin Axis",
        items=(
            ("Z", "Z (turntable)", "Rotate around global Z, like a sprinkler head"),
            ("X", "X", "Rotate around global X"),
            ("Y", "Y", "Rotate around global Y"),
        ),
        default="Z",
    )
    turns: FloatProperty(
        name="Full Turns",
        default=1.0,
        min=-20.0,
        max=20.0,
        description="Full rotations over the scene frame range; negative spins the other way",
    )
    key_spin: BoolProperty(
        name="Key Looping Spin",
        default=False,
        description="Also insert linear rotation keys sized so Actor.loop() plays a seamless spin. "
        "Off by default: the part is created static so you can animate the joint Empty yourself",
    )

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        root = _find_battle_prop_root(context)
        if root is None:
            self.report({"ERROR"}, "No battle prop root found. Import/author a battle prop first.")
            return {"CANCELLED"}

        meshes = [obj for obj in context.selected_objects if obj.type == "MESH"]
        if not meshes:
            self.report({"ERROR"}, "Select the mesh object(s) that should become the moving part.")
            return {"CANCELLED"}

        joint_name = "joint_%s" % _clean_name(self.part_name, "part")
        for obj in bpy.data.objects:
            if _strip_blender_suffix(obj.name) == joint_name and obj.type == "EMPTY":
                self.report({"ERROR"}, "An Empty named %s already exists. Pick a unique part name." % joint_name)
                return {"CANCELLED"}

        active = context.view_layer.objects.active
        if active not in meshes:
            active = meshes[0]
        if self.pivot == "CURSOR":
            pivot_world = context.scene.cursor.location.copy()
        elif self.pivot == "MEDIAN":
            pivot_world = sum((m.matrix_world.to_translation() for m in meshes), Vector()) / len(meshes)
        else:
            pivot_world = active.matrix_world.to_translation()

        empty = bpy.data.objects.new(joint_name, None)
        empty.empty_display_type = "PLAIN_AXES"
        empty.empty_display_size = 0.25
        collection = root.users_collection[0] if root.users_collection else context.scene.collection
        collection.objects.link(empty)
        # Parent with an identity parent-inverse so the empty's LOCAL transform
        # is exactly its transform in prop-root space; the exporter and the
        # chan preview both assume that.
        empty.parent = root
        empty.matrix_parent_inverse = Matrix.Identity(4)
        empty.matrix_basis = root.matrix_world.inverted_safe() @ Matrix.Translation(pivot_world)
        context.view_layer.update()

        for mesh in meshes:
            world = mesh.matrix_world.copy()
            mesh.parent = empty
            mesh.matrix_parent_inverse = Matrix.Identity(4)
            mesh.matrix_basis = empty.matrix_world.inverted_safe() @ world
        context.view_layer.update()

        note = " Animate the %s Empty by hand, or use Key Looping Spin On Part." % joint_name
        if self.key_spin:
            start, end = _key_loop_safe_spin(context, empty, self.spin_axis, self.turns)
            note = " Keyed %.2f turn(s) around %s over frames %d-%d (loop-safe)." % (
                self.turns,
                self.spin_axis,
                start,
                end,
            )

        _select_objects(context, [empty], active=empty)
        message = "Created moving part %s under %s with %d mesh(es).%s" % (
            joint_name,
            root.name,
            len(meshes),
            note,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_key_prop_part_spin(Operator):
    bl_idname = "toon_anim.key_prop_part_spin"
    bl_label = "Key Looping Spin On Part"
    bl_description = (
        "Key a seamless looping spin on the selected joint_*/fx_* part Empty over the "
        "scene frame range. Replaces any existing rotation keys on that Empty"
    )
    bl_options = {"REGISTER", "UNDO"}

    spin_axis: EnumProperty(
        name="Spin Axis",
        items=(
            ("Z", "Z (turntable)", "Rotate around global Z, like a sprinkler head"),
            ("X", "X", "Rotate around global X"),
            ("Y", "Y", "Rotate around global Y"),
        ),
        default="Z",
    )
    turns: FloatProperty(
        name="Full Turns",
        default=1.0,
        min=-20.0,
        max=20.0,
        description="Full rotations over the scene frame range; negative spins the other way",
    )

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        empty = context.view_layer.objects.active
        if empty is None or empty.type != "EMPTY" or not _is_part_locator_name(empty.name):
            self.report({"ERROR"}, "Select a joint_*/fx_* part Empty first (e.g. joint_head).")
            return {"CANCELLED"}
        start, end = _key_loop_safe_spin(context, empty, self.spin_axis, self.turns)
        message = "Keyed %.2f loop-safe turn(s) around %s on %s over frames %d-%d." % (
            self.turns,
            self.spin_axis,
            empty.name,
            start,
            end,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_import_hand_prop(Operator):
    bl_idname = "toon_anim.import_hand_prop"
    bl_label = "Import Hand Prop"
    bl_description = "Import the selected scanned prop and parent it to the Toon's in-game hand hold joint"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            if not context.scene.toon_prop_assets:
                root = _clean_dir(settings.resource_root)
                if not root or not os.path.isdir(root):
                    raise RuntimeError("Choose a Resource Root containing phase_* folders first.")
                _populate_prop_assets(context.scene, root)
            if not _active_or_first_visible_prop_asset(context.scene, settings):
                raise RuntimeError("No scanned props match the current search.")
            old_objects = _prop_preview_objects(context, imported_only=True)
            objects = _import_prop_preview_file(context)
            _torso, bone_name, attached = _attach_objects_to_toon_hand(
                context,
                objects,
                settings.prop_preview_hand,
                apply_offset=True,
            )
            if old_objects:
                _remove_objects_and_empty_collections(old_objects)
            if attached:
                # Imported meshes/locators are often still selected by the EGG
                # importer.  Leave only the authoring control selected; otherwise
                # G/R/S transforms both the parent and its selected children.
                selected_control = _select_objects(context, attached, active=attached[0])
                if selected_control is None:
                    raise RuntimeError("The prop was imported, but its hand-prop control could not be selected in this view layer.")
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        selected = _selected_prop_asset(context.scene)
        prop_name = selected.display_name if selected else "prop"
        message = (
            "Imported %s and attached it to %s. The hand-prop control is selected; "
            "move/rotate/scale that control, then Copy."
        ) % (prop_name, bone_name)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_import_cog_model(Operator):
    bl_idname = "toon_anim.import_cog_model"
    bl_label = "Import Selected Cog"
    bl_description = "Assemble the selected Cog type as a normal Cog or Skelecog"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            objects, armature, definition = _import_cog_for_settings(context)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        _deselect_all_objects(context)
        for obj in objects:
            obj.select_set(True)
        if objects:
            context.view_layer.objects.active = armature or objects[0]
        message = "Imported %s %s (%s objects)." % (
            "Skelecog" if settings.cog_variant == "skeleton" else "Cog",
            definition["label"],
            len(objects),
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_load_cog_animation(Operator):
    bl_idname = "toon_anim.load_cog_animation"
    bl_label = "Load Cog Animation"
    bl_description = "Bind the selected Cog animation to the imported Cog body"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            if not context.scene.toon_cog_anim_assets:
                root = _clean_dir(settings.resource_root)
                if not root or not os.path.isdir(root):
                    raise RuntimeError("Choose a Resource Root containing phase_* folders first.")
                _populate_cog_animation_assets(context.scene, root)
            asset = _active_or_first_visible_cog_anim_asset(context.scene, settings)
            if not asset:
                raise RuntimeError("No Cog animations match the selected Cog/body and search.")
            armature = _latest_cog_body_armature(context)
            if not armature:
                raise RuntimeError("Import a Cog first, then load an animation.")
            egg = _ensure_egg(settings, asset.abs_path)
            actions, bundle_actions, messages = _build_animation_actions_for_armature(egg, armature)
            action = _choose_action_for_armature(actions, bundle_actions, armature)
            if not action:
                raise RuntimeError("No Blender action was created from %s." % egg)
            definition = _cog_definition(getattr(settings, "cog_type", "f"))
            action.name = "Cog_%s_%s" % (definition["label"].replace(" ", "_").replace("&", "and"), asset.name)
            _bind_action(armature, action)
            max_frame = _action_frame_end(action)
            context.scene.frame_start = 0
            context.scene.frame_end = max(1, max_frame)
            context.scene.frame_set(context.scene.frame_start)
            skipped_channels = sum(1 for level, msg in messages if level == "WARNING" and "non-existent joint" in msg)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        skipped_note = "; skipped %s unmatched channels" % skipped_channels if skipped_channels else ""
        message = "Loaded Cog animation %s%s." % (asset.name, skipped_note)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_new_cog_animation(Operator):
    bl_idname = "toon_anim.new_cog_animation"
    bl_label = "New Cog Animation"
    bl_description = "Create and bind a blank action on the imported Cog body for custom animation"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        armature = _latest_cog_body_armature(context)
        body = _cog_export_body(armature)
        if not armature or not body:
            self.report({"ERROR"}, "Import a normal Cog body A, B, or C first.")
            return {"CANCELLED"}
        if armature.get("toon_cog_variant") == "skeleton" or "_robot" in armature.name.lower():
            self.report({"ERROR"}, "Classic Cog actions require a Normal Cog, not a Skelecog.")
            return {"CANCELLED"}
        anim_name = _normalize_export_anim_name(settings.export_anim_name) or "custom"
        settings.export_anim_name = anim_name
        action = bpy.data.actions.new("Cog_Body%s_%s" % (body.upper(), anim_name))
        _bind_action(armature, action)
        context.scene.frame_set(context.scene.frame_start)
        message = "Created blank Cog body %s action %s." % (body.upper(), action.name)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_copy_prop_bake_values(Operator):
    bl_idname = "toon_anim.copy_prop_bake_values"
    bl_label = "Copy Held Prop Values"
    bl_description = "Copy the selected held prop's placement delta so it can be pasted onto the clean prop model"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            # Honor an explicit selection first.  A leftover static preview
            # control must not steal Copy Held Fit when an animated battle prop
            # root is the object the artist actually selected.
            active = context.view_layer.objects.active
            root = None
            battle_root = None
            if active and active.get("toon_prop_preview") and active.get("toon_prop_preview_imported"):
                root = _prop_preview_bake_source(active)
            else:
                battle_root = _battle_prop_root_from_object(active)

            if root is not None:
                payload = _prop_bake_payload_for_preview_source(root)
            elif battle_root is not None:
                payload = _prop_bake_payload_for_battle_prop_root(battle_root)
            else:
                root = _selected_or_latest_prop_preview_source(context, allow_fallback=False)
                battle_root = None if root else _selected_battle_prop_root(context)
                if root:
                    payload = _prop_bake_payload_for_preview_source(root)
                if battle_root:
                    payload = _prop_bake_payload_for_battle_prop_root(battle_root)
                if not root and not battle_root:
                    root = _selected_or_latest_prop_preview_source(context, allow_fallback=True)
                    if root:
                        payload = _prop_bake_payload_for_preview_source(root)
                    else:
                        # Animated battle props imported through Import Battle
                        # Prop are marked as toon_battle_prop_root, not preview
                        # objects.  Fall back to the scene's prop root only when
                        # neither workflow has an explicit/fresh preview source.
                        battle_root = _active_battle_prop_root(context)
                        payload = _prop_bake_payload_for_battle_prop_root(battle_root)
            text = json.dumps(payload, indent=2, sort_keys=True)
            settings.prop_bake_clipboard = text
            context.window_manager.clipboard = text
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        loc = payload["location"]
        rot = payload["rotation_degrees"]
        message = "Copied prop bake values: loc %.4f, %.4f, %.4f; rot %.1f, %.1f, %.1f." % (
            loc[0],
            loc[1],
            loc[2],
            rot[0],
            rot[1],
            rot[2],
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_paste_prop_bake_values(Operator):
    bl_idname = "toon_anim.paste_prop_bake_values"
    bl_label = "Paste Prop Values"
    bl_description = "Paste copied held-prop placement values onto the selected clean prop object"
    bl_options = {"REGISTER", "UNDO"}

    apply_after_paste: BoolProperty(
        name="Apply After Paste",
        description="Bake the pasted transform into mesh data, restore clean object transforms, and move matching joint/FX locators",
        default=False,
        options={"HIDDEN"},
    )

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            payload = _prop_bake_payload_from_context(context, settings)
            selected_target = _active_prop_bake_target(context)
            if not selected_target:
                raise RuntimeError("Select the clean prop object to receive the copied values.")
            target = _prop_clean_bake_root(selected_target) or selected_target
            target_payloads = _resolve_prop_bake_targets(context, target, payload)
            resolved_scopes = []
            for bake_target, root_payload in target_payloads:
                locator_objects = _resolve_prop_bake_locator_objects(
                    context,
                    bake_target,
                    root_payload,
                )
                resolved_scopes.append((bake_target, root_payload, locator_objects))

            restored_count = 0
            baked_count = 0
            all_locators = []
            had_previous_bake = any(
                _prop_bake_scope_has_memory(
                    bake_target,
                    extra_objects=locator_objects,
                )
                for bake_target, _root_payload, locator_objects in resolved_scopes
            )
            for bake_target, root_payload, locator_objects in resolved_scopes:
                restored_count += _apply_prop_bake_payload(
                    bake_target,
                    root_payload,
                    locator_objects=locator_objects,
                )
                if self.apply_after_paste:
                    root_baked_count, _root_locator_count = _bake_prop_target_transform(
                        bake_target,
                        locator_objects=locator_objects,
                    )
                    baked_count += root_baked_count
                all_locators.extend(locator_objects)
                bake_target.select_set(True)
            all_locators = _ordered_unique_objects(all_locators)
            locator_count = len(all_locators)
            for locator in all_locators:
                locator.select_set(True)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        root_note = ""
        try:
            if target != selected_target:
                root_note = " using prop root %s" % target.name
        except Exception:
            root_note = ""

        restored_note = ""
        try:
            if restored_count and had_previous_bake:
                restored_note = "; restored %s previous bake value(s)" % restored_count
        except Exception:
            restored_note = ""

        if self.apply_after_paste:
            action = "Pasted and baked"
            if len(target_payloads) > 1:
                root_note = " across %s prop roots" % len(target_payloads)
            locator_note = "; moved %s joint/FX locator(s)" % locator_count if locator_count else ""
            message = "%s prop values onto %s%s (%s mesh object(s) baked%s%s)." % (
                action,
                selected_target.name,
                root_note,
                baked_count,
                locator_note,
                restored_note,
            )
        else:
            action = "Pasted"
            if len(target_payloads) > 1:
                root_note = " across %s prop roots" % len(target_payloads)
            locator_note = "; moved %s joint/FX locator(s)" % locator_count if locator_count else ""
            message = "%s prop values onto %s%s%s%s." % (
                action,
                selected_target.name,
                root_note,
                locator_note,
                restored_note,
            )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_paste_actor_mod_fit_values(Operator):
    bl_idname = "toon_anim.paste_actor_mod_fit_values"
    bl_label = "Bake Held Fit Into Actor -mod"
    bl_description = "Bake copied held-prop placement into the selected animated prop model without moving or rebaking the flight root"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            payload = _prop_bake_payload_from_context(context, settings)
            root = _active_battle_prop_root(context)
            if not root:
                raise RuntimeError("Select the imported battle prop root, or one of its child meshes, before baking the Actor -mod fit.")
            baked_count, locator_count, restored_count = _bake_actor_mod_fit_to_root(root, payload)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        actor_name = root.get("tt_prop_actor_name") or re.sub(r"_root$", "", root.name)
        restored_note = "; restored previous Actor -mod fit baseline" if restored_count else ""
        locator_note = "; adjusted %s FX locator(s)" % locator_count if locator_count else ""
        message = "Baked held hand fit into %s-mod on %s mesh object(s)%s%s. Flight root/keyframes were left untouched." % (
            actor_name,
            baked_count,
            locator_note,
            restored_note,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_reset_prop_bake_baseline(Operator):
    bl_idname = "toon_anim.reset_prop_bake_baseline"
    bl_label = "Reset Prop Bake Baseline"
    bl_description = "Forget saved hand-prop bake backups so the next bake treats the selected prop's current clean shape as the baseline"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            selected_target = _active_prop_bake_target(context)
            if not selected_target:
                raise RuntimeError("Select the clean prop object whose bake baseline should be reset.")
            target = _prop_clean_bake_root(selected_target) or selected_target
            payload = {}
            try:
                payload = _prop_bake_payload_from_context(context, settings)
            except Exception:
                pass
            target_payloads = _resolve_prop_bake_targets(context, target, payload)
            cleared = 0
            for reset_target, root_payload in target_payloads:
                try:
                    locator_objects = _resolve_prop_bake_locator_objects(
                        context,
                        reset_target,
                        root_payload,
                    )
                except Exception:
                    locator_objects = _prop_locator_objects_under(reset_target)
                    locator_objects.extend(
                        obj for obj in context.selected_objects if _is_prop_locator_object(obj)
                    )
                cleared += _clear_prop_bake_memory(
                    reset_target,
                    extra_objects=_ordered_unique_objects(locator_objects),
                )
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        root_note = ""
        if len(target_payloads) > 1:
            root_note = " across %s prop roots" % len(target_payloads)
        elif target != selected_target:
            root_note = " using prop root %s" % target.name
        message = "Reset prop bake baseline on %s%s (%s stored value(s) cleared)." % (selected_target.name, root_note, cleared)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_clear_selected_prop_transform(Operator):
    bl_idname = "toon_anim.clear_selected_prop_transform"
    bl_label = "Clear ALL Prop Transform Data"
    bl_description = "Reset the selected prop/control back to its default object transform"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            selected_target = _active_prop_bake_target(context)
            if not selected_target:
                raise RuntimeError("Select a prop object or Toon_HandProp_Control to reset.")
            target = _prop_transform_reset_target(selected_target)
            if not target:
                raise RuntimeError("Select a prop object or Toon_HandProp_Control to reset.")
            _clear_prop_transform_to_default(target)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        root_note = ""
        if target != selected_target:
            root_note = " using prop root/control %s" % target.name
        message = "Cleared transform data on %s%s." % (selected_target.name, root_note)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_build_tall_toon_controls(Operator):
    bl_idname = "toon_anim.build_tall_toon_controls"
    bl_label = "Prepare / Repair Tall IK"
    bl_description = "Create a separate full-body animator rig for the assembled large torso, large legs, and head"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            rig = _ensure_tall_toon_control_rig(context, strict=True, focus=True)
            parts = _tall_rig_parts_from_metadata(context, rig)
            driven = sum(len(mapping) for mapping in _tall_rig_driver_map(parts).values())
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = (
            "Tall IK rig %s is ready with %s protected game-bone drivers. "
            "Move hand/foot controls, aim with elbow/knee poles, and use Elbow Bend for extra arm flex."
            % (rig.name, driven)
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_upgrade_tall_toon_controls(Operator):
    bl_idname = "toon_anim.upgrade_tall_toon_controls"
    bl_label = "Upgrade Tall Toon Rig"
    bl_description = "Keep existing control keys while adding endpoint sockets and elbow-bend helpers"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig:
            self.report({"ERROR"}, "No Tall Toon control rig was found.")
            return {"CANCELLED"}
        try:
            created, retargeted = _upgrade_tall_toon_control_rig(context, rig)
            _select_tall_rig_controls(context, "ALL", False)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if not created and not retargeted:
            message = "Tall Toon Controls are already up to date."
        else:
            message = (
                "Upgraded Tall Toon Controls in place and preserved existing keys. "
                "Hands/feet stay attached, and the elbow-bend sliders are ready."
            )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_convert_tall_toon_stock_animation(Operator):
    bl_idname = "toon_anim.convert_tall_toon_stock_animation"
    bl_label = "Convert Preview to Controls"
    bl_description = "Solve the currently previewed stock Toon animation onto editable Tall Toon controls"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig:
            self.report({"ERROR"}, "Prepare the Tall Toon IK rig first.")
            return {"CANCELLED"}
        try:
            action, frame_count, error = _retarget_tall_rig_stock_preview(context, rig)
            _select_tall_rig_controls(context, "ALL", False)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        approximate = error[0] > 0.001 or error[1] > 0.1 or error[2] > 0.001
        if approximate:
            message = (
                "Converted %s (%s frames). This stock clip uses squash/stretch, so the non-stretch IK result "
                "is an approximation (max %.4f units / %.2f degrees)."
                % (action.name, frame_count, error[0], error[1])
            )
        else:
            message = (
                "Converted stock animation to %s (%s frames). Max solve error %.6f units / %.4f degrees."
                % (action.name, frame_count, error[0], error[1])
            )
        settings.last_status = message
        self.report({"WARNING"} if approximate else {"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_return_from_tall_toon_stock_preview(Operator):
    bl_idname = "toon_anim.return_from_tall_toon_stock_preview"
    bl_label = "Return to Controls"
    bl_description = "Discard the temporary stock preview and restore the previous linked control/support action set"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig or not _tall_rig_stock_preview_active(rig):
            self.report({"ERROR"}, "No Tall Toon stock preview is active.")
            return {"CANCELLED"}
        _return_from_tall_rig_stock_preview(context, rig, restore_actions=True)
        _select_tall_rig_controls(context, "ALL", False)
        message = "Returned to the previous editable Tall Toon control clip."
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_new_tall_toon_control_clip(Operator):
    bl_idname = "toon_anim.new_tall_toon_control_clip"
    bl_label = "New Clean IK Clip"
    bl_description = "Create a clean editable Tall IK clip with its required internal game-output channels"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            action, _support = _new_tall_control_clip(context, settings.tall_new_clip_name)
            _select_tall_rig_controls(context, "ALL", False)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Created clean Tall IK clip: %s." % action.name
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_activate_tall_toon_control_clip(Operator):
    bl_idname = "toon_anim.activate_tall_toon_control_clip"
    bl_label = "Activate Tall Control Clip"
    bl_description = "Activate the selected Tall IK action and all managed game-output channels"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        action = bpy.data.actions.get(settings.tall_control_clip_action)
        try:
            action = _activate_tall_control_clip(context, action)
            _select_tall_rig_controls(context, "ALL", False)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Activated linked Tall Toon control clip: %s." % action.name
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_trim_tall_toon_control_clip_after(Operator):
    bl_idname = "toon_anim.trim_tall_toon_control_clip_after"
    bl_label = "Trim Clip After Playhead"
    bl_description = (
        "Keep the current frame and safely remove every later key from the complete Tall IK clip"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        frame = int(context.scene.frame_current)
        try:
            action, linked_actions, inserted, removed = _trim_active_tall_control_clip_after(
                context,
                frame=frame,
            )
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Trimmed %s after frame %s: removed %s keys and inserted %s boundary keys." % (
            action.name,
            frame,
            removed,
            inserted,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_clear_tall_toon_control_clip_to_current_pose(Operator):
    bl_idname = "toon_anim.clear_tall_toon_control_clip_to_current_pose"
    bl_label = "Clear Clip to Current Pose"
    bl_description = (
        "Replace the complete Tall IK clip with one held pose sampled at the current frame"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        frame = int(context.scene.frame_current)
        try:
            action, linked_actions, inserted, removed = (
                _clear_active_tall_control_clip_to_current_pose(
                    context,
                    frame=frame,
                )
            )
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Cleared %s to the pose at frame %s: replaced %s keys with %s pose keys." % (
            action.name,
            frame,
            removed,
            inserted,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_select_tall_toon_controls(Operator):
    bl_idname = "toon_anim.select_tall_toon_controls"
    bl_label = "Select Tall Toon Controls"
    bl_description = "Select a useful group on the Tall Toon animator rig"
    bl_options = {"REGISTER", "UNDO"}

    group: EnumProperty(items=TALL_TOON_RIG_CONTROL_GROUP_ITEMS, default="ALL")
    extend: BoolProperty(name="Extend Selection", default=False)

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        try:
            selected = _select_tall_rig_controls(context, self.group, self.extend)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Selected %s Tall Toon control(s)." % selected
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_key_tall_toon_controls(Operator):
    bl_idname = "toon_anim.key_tall_toon_controls"
    bl_label = "Key Tall Toon Controls"
    bl_description = "Insert location and rotation keys on the selected or all Tall Toon controls"
    bl_options = {"REGISTER", "UNDO"}

    all_controls: BoolProperty(name="All Controls", default=False)

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig:
            self.report({"ERROR"}, "Prepare the Tall Toon IK rig first.")
            return {"CANCELLED"}
        if _tall_rig_stock_preview_active(rig):
            self.report({"ERROR"}, "Convert Stock Preview to Controls, or Return to Controls, before adding keys.")
            return {"CANCELLED"}
        if rig.get("toon_rig_baked_mode"):
            self.report({"ERROR"}, "Resume Controls before adding control keys.")
            return {"CANCELLED"}
        try:
            keyed = _tall_rig_insert_control_keys(
                rig,
                context.scene.frame_current,
                selected_only=not self.all_controls,
            )
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if not keyed and not self.all_controls:
            self.report({"ERROR"}, "Select one or more Tall Toon controls first.")
            return {"CANCELLED"}
        message = "Keyed %s Tall Toon control(s) on frame %s." % (keyed, context.scene.frame_current)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_reset_tall_toon_controls(Operator):
    bl_idname = "toon_anim.reset_tall_toon_controls"
    bl_label = "Reset Tall Toon Controls"
    bl_description = "Return selected or all controls to the pose where the rig was built"
    bl_options = {"REGISTER", "UNDO"}

    all_controls: BoolProperty(name="All Controls", default=False)

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if rig and _tall_rig_stock_preview_active(rig):
            self.report({"ERROR"}, "Convert Stock Preview to Controls, or Return to Controls, before resetting controls.")
            return {"CANCELLED"}
        try:
            reset = _reset_tall_rig_controls(context, selected_only=not self.all_controls)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if not reset and not self.all_controls:
            self.report({"ERROR"}, "Select one or more Tall Toon controls first.")
            return {"CANCELLED"}
        message = "Reset %s Tall Toon control(s)." % reset
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_bake_tall_toon_controls(Operator):
    bl_idname = "toon_anim.bake_tall_toon_controls"
    bl_label = "Bake Controls to Toon"
    bl_description = "Visually bake the control rig onto new actions on the original legs, torso, and head armatures"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig:
            self.report({"ERROR"}, "Prepare the Tall Toon IK rig first.")
            return {"CANCELLED"}
        if rig.get("toon_rig_baked_mode"):
            self.report({"ERROR"}, "Controls are already baked. Use Resume Controls before baking again.")
            return {"CANCELLED"}
        try:
            state = _begin_tall_rig_visual_bake(context, rig)
            _persist_tall_rig_bake_state(rig, state)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Baked Tall Toon Controls to legs, torso, and head actions. Export now, or Resume Controls to keep editing."
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_resume_tall_toon_controls(Operator):
    bl_idname = "toon_anim.resume_tall_toon_controls"
    bl_label = "Resume Controls"
    bl_description = "Restore the editable control actions and remove the temporary baked Toon actions"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig:
            self.report({"ERROR"}, "No Tall Toon control rig was found.")
            return {"CANCELLED"}
        try:
            _resume_tall_rig_controls(context, rig, remove_baked=True)
            _select_tall_rig_controls(context, "ALL", False)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Restored editable Tall Toon Controls."
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_export_tall_toon_controls(Operator):
    bl_idname = "toon_anim.export_tall_toon_controls"
    bl_label = "Bake + Export Editable IK"
    bl_description = "Temporarily bake the Tall IK clip, export the three game animations, then restore editable controls"

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig:
            self.report({"ERROR"}, "Prepare the Tall Toon IK rig first.")
            return {"CANCELLED"}
        if rig.get("toon_rig_baked_mode"):
            message = (
                "Tall Toon Controls are already baked. Use Resume Controls before "
                "Bake + Export Editable IK."
            )
            settings.last_status = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}
        try:
            _validate_active_tall_control_clip_set(context, rig)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        old_mode = context.mode
        old_active = context.view_layer.objects.active
        old_selected = list(context.selected_objects)
        old_hide_select = {}
        state = None
        result = {"CANCELLED"}
        try:
            state = _begin_tall_rig_visual_bake(context, rig)
            parts = state["parts"]

            if context.mode != "OBJECT":
                _set_object_mode_safely("OBJECT")
            _deselect_all_objects(context)
            for part in PARTS:
                part_obj = parts[part]
                old_hide_select[part_obj.name] = bool(part_obj.hide_select)
                part_obj.hide_select = False
                part_obj.select_set(True)
            context.view_layer.objects.active = parts["torso"]
            result = bpy.ops.toon_anim.export_selected_parts()
            if "CANCELLED" in result:
                raise RuntimeError("Tall Toon split export was cancelled. Check the Export panel status.")
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            result = {"CANCELLED"}
        finally:
            if state:
                _restore_tall_rig_visual_bake(context, state, remove_baked=True)
            if context.mode != "OBJECT":
                _set_object_mode_safely("OBJECT")
            _deselect_all_objects(context)
            for obj_name, hide_select in old_hide_select.items():
                obj = bpy.data.objects.get(obj_name)
                if obj:
                    obj.hide_select = hide_select
            for obj in old_selected:
                if obj and obj.name in bpy.data.objects:
                    obj.select_set(True)
            if old_active and old_active.name in bpy.data.objects:
                context.view_layer.objects.active = old_active
                if old_mode == "POSE" and old_active.type == "ARMATURE":
                    _set_object_mode_safely("POSE")
        if "FINISHED" in result:
            message = "Baked and exported the Tall Toon rig, then restored editable controls."
            settings.last_status = message
            self.report({"INFO"}, message)
        return result


class TOONANIM_OT_remove_tall_toon_controls(Operator):
    bl_idname = "toon_anim.remove_tall_toon_controls"
    bl_label = "Remove Tall Toon Controls"
    bl_description = "Remove the animator-only rig and its constraints without changing the original game skeleton"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        restored_preview = bool(rig and _tall_rig_stock_preview_active(rig))
        if restored_preview:
            _return_from_tall_rig_stock_preview(context, rig, restore_actions=True)
        baked = bool(rig and rig.get("toon_rig_baked_mode"))
        removed_rig, removed_constraints = _remove_tall_toon_control_rig(context)
        if not removed_rig and not removed_constraints:
            self.report({"ERROR"}, "No Tall Toon control rig was found.")
            return {"CANCELLED"}
        baked_note = " The baked Toon actions remain active." if baked else ""
        preview_note = " Restored the pre-preview actions first." if restored_preview else ""
        message = "Removed Tall Toon Controls and %s game-bone constraint(s).%s%s" % (
            removed_constraints,
            baked_note,
            preview_note,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_convert_ik_clip_to_bone_animation(Operator):
    bl_idname = "toon_anim.convert_ik_clip_to_bone_animation"
    bl_label = "Switch to Bone Animation"
    bl_description = (
        "Bake the current IK clip onto the Toon bones as one ordinary set of keyframes; "
        "the IK rig becomes a keyless pose helper"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig:
            self.report({"ERROR"}, "Prepare the Tall Toon IK rig first.")
            return {"CANCELLED"}
        try:
            label = _tall_convert_ik_clip_to_bone_animation(context, rig)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        # Hand the baked keys' owners the selection so the Timeline shows them.
        try:
            _focus_part_armatures_for_bone_keys(context, _tall_rig_parts_from_metadata(context, rig))
        except Exception as error:
            print("[Toon Anim] Could not focus the part armatures: %s" % error)
        source_note = " from %s" % label if label else ""
        message = (
            "Bone animation is now the single editing surface%s. The IK rig is a pose helper only."
            % source_note
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_new_tall_bone_animation(Operator):
    bl_idname = "toon_anim.new_tall_bone_animation"
    bl_label = "New Bone Animation"
    bl_description = "Start a fresh animation as plain keyframes on the Toon bones (rest pose keyed on the start frame)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        settings = scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig:
            self.report({"ERROR"}, "Import a Tall Toon first.")
            return {"CANCELLED"}
        try:
            parts = _tall_enter_bone_mode(context, rig)
            safe = re.sub(
                r"[^A-Za-z0-9_.-]+", "_", settings.tall_new_clip_name or "new-toon-animation"
            ).strip("._-") or "new-toon-animation"
            for part in PARTS:
                armature = parts[part]
                animation_data = armature.animation_data or armature.animation_data_create()
                if animation_data.action:
                    animation_data.action.use_fake_user = True
                action = bpy.data.actions.new("TT_Anim_%s_%s" % (safe, part))
                action.use_fake_user = True
                _tall_configure_active_action(armature, action, reset_pose=True)
            scene.frame_set(int(scene.frame_start))
            keyed = _tall_key_bone_pose(context, parts, int(scene.frame_start), anim_name=safe)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        # The seed key sits on the part bones; select them so it is visible.
        try:
            _focus_part_armatures_for_bone_keys(context, parts)
        except Exception as error:
            print("[Toon Anim] Could not focus the part armatures: %s" % error)
        message = "Started bone animation '%s' (%s bones keyed on frame %s)." % (
            safe,
            keyed,
            int(scene.frame_start),
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_start_tall_ik_posing(Operator):
    bl_idname = "toon_anim.start_tall_ik_posing"
    bl_label = "Start IK Posing"
    bl_description = (
        "Aim the IK helper at the current bone pose so you can pose naturally; "
        "keys still go on the Toon bones only"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig:
            self.report({"ERROR"}, "Import a Tall Toon first.")
            return {"CANCELLED"}
        try:
            _tall_ik_assist_start(context, rig)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "IK posing on. Pose the controls, then 'Key Pose to Bones'. Scrubbing follows your bone keys."
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_stop_tall_ik_posing(Operator):
    bl_idname = "toon_anim.stop_tall_ik_posing"
    bl_label = "Done Posing"
    bl_description = "Turn the IK helper off; the Toon plays your bone keyframes directly"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig or not _tall_rig_ik_assist_active(rig):
            self.report({"ERROR"}, "IK posing is not active.")
            return {"CANCELLED"}
        try:
            _tall_ik_assist_stop(context, rig)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "IK posing off. The Toon plays the bone keyframes; unkeyed control changes were discarded."
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_key_tall_ik_pose(Operator):
    bl_idname = "toon_anim.key_tall_ik_pose"
    bl_label = "Key Pose to Bones"
    bl_description = "Store the current pose (IK helper included) as normal keyframes on every Toon bone"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if not rig:
            self.report({"ERROR"}, "Import a Tall Toon first.")
            return {"CANCELLED"}
        if rig.get("toon_rig_baked_mode") or _tall_rig_stock_preview_active(rig):
            self.report({"ERROR"}, "Finish the preview/bake state above before keying the pose.")
            return {"CANCELLED"}
        try:
            if not _tall_rig_ik_assist_active(rig):
                if _tall_rig_bone_mode_pending(context, rig):
                    _tall_enter_bone_mode(context, rig)
                elif _tall_rig_has_live_output_constraints(context):
                    raise RuntimeError(
                        "A legacy IK clip is still driving the Toon. Click 'Switch to Bone Animation' first."
                    )
            parts = _tall_rig_parts_from_metadata(context, rig)
            anim_name = settings.tall_new_clip_name or settings.export_anim_name
            frame = int(context.scene.frame_current)
            keyed = _tall_key_bone_pose(context, parts, frame, anim_name=anim_name)
            if _tall_rig_ik_assist_active(rig):
                _tall_discard_rig_action_keys(rig)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Keyed %s Toon bones on frame %s." % (keyed, frame)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_load_animation_as_bones(Operator, _ImportMixin):
    bl_idname = "toon_anim.load_animation_as_bones"
    bl_label = "Load Animation onto Toon"
    bl_description = "Load the selected split Toon animation as ordinary bone keyframes (the IK rig stays a helper)"

    def execute(self, context):
        scene = context.scene
        settings = scene.toon_anim_settings
        assets = scene.toon_anim_assets
        idx = scene.toon_anim_asset_index
        if idx < 0 or idx >= len(assets):
            self.report({"ERROR"}, "Select an animation asset first.")
            return {"CANCELLED"}
        selected = assets[idx]
        if selected.kind != "animation":
            self.report({"ERROR"}, "Selected asset is a model, not an animation.")
            return {"CANCELLED"}
        rig = _find_tall_toon_control_rig(context)
        parts = None
        try:
            if rig:
                parts = _tall_enter_bone_mode(context, rig)
            bound, used_fallback, skipped_channels, _removed_actions = _bind_animation_triplet(context, selected)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        # The keys landed on the part armatures, so hand them the selection --
        # otherwise the Timeline sits empty behind the keyless IK rig.
        try:
            _focus_part_armatures_for_bone_keys(context, parts)
        except Exception as error:
            print("[Toon Anim] Could not focus the part armatures: %s" % error)
        fallback_note = " using fallback body/bottom" if used_fallback else ""
        skipped_note = "; skipped %s unmatched channels" % skipped_channels if skipped_channels else ""
        message = "Loaded %s as bone keyframes on %s part(s)%s%s." % (
            selected.name,
            bound,
            fallback_note,
            skipped_note,
        )
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_export_bone_animation(Operator):
    bl_idname = "toon_anim.export_bone_animation"
    bl_label = "Export Toon Animation"
    bl_description = "Export the keyed Toon bone animation into Toontown's split legs/torso/head files"

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        try:
            if rig:
                if rig.get("toon_rig_baked_mode"):
                    raise RuntimeError("Use Resume Controls (or Keep as Bone Animation) before exporting.")
                if _tall_rig_stock_preview_active(rig):
                    raise RuntimeError("Use Keep as Bone Animation, or Go Back, before exporting.")
                if _tall_rig_ik_assist_active(rig):
                    _tall_ik_assist_stop(context, rig)
                if _tall_rig_has_live_output_constraints(context):
                    raise RuntimeError(
                        "A legacy IK clip is live. Use 'Bake + Export Editable IK', or 'Switch to Bone Animation'."
                    )
                parts = _tall_rig_parts_from_metadata(context, rig)
            else:
                parts = _tall_toon_part_armatures(context, require_head=True)
            missing = [
                part
                for part in PARTS
                if not (
                    parts[part].animation_data
                    and parts[part].animation_data.action
                    and len(parts[part].animation_data.action.fcurves)
                )
            ]
            if len(missing) == len(PARTS):
                raise RuntimeError("No bone keys yet. Load an animation or key a pose first.")
            if missing:
                # A stock clip may legitimately leave a part (usually the head)
                # without channels; hold its current pose so the split export
                # stays complete.
                frame = int(context.scene.frame_start)
                context.scene.frame_set(frame)
                context.view_layer.update()
                anim_name = settings.export_anim_name or settings.tall_new_clip_name
                _tall_key_bone_pose(context, parts, frame, anim_name=anim_name, only_parts=set(missing))
            for armature in parts.values():
                armature.hide_select = False
            _tall_rig_activate_object(parts["legs"], "OBJECT")
            for part in PARTS:
                parts[part].select_set(True)
            context.view_layer.objects.active = parts["legs"]
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        result = bpy.ops.toon_anim.export_selected_parts()
        if "FINISHED" in result:
            self.report({"INFO"}, (settings.last_status or "Exported Toon animation.")[:200])
        else:
            self.report({"ERROR"}, (settings.last_status or "Export failed.")[:200])
        return result


class TOONANIM_OT_clear_animation(Operator):
    bl_idname = "toon_anim.clear_animation"
    bl_label = "Clear Animation"
    bl_description = "Remove the current action from the imported Toon armatures"

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)
        if rig:
            if _tall_rig_stock_preview_active(rig):
                message = "Use Convert Preview or Return to Controls before clearing a Tall Toon animation."
            else:
                message = (
                    "Tall Toon Controls use a managed full-body clip. Create a New Clean IK Clip, "
                    "or remove Tall Toon Controls before clearing the split actions."
                )
            settings.last_status = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}
        try:
            cleared, reset = _clear_current_toon_animation(context)
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        message = "Cleared animation from %s Toon armature(s) and reset %s pose bone(s)." % (cleared, reset)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_export_selected_parts(Operator):
    bl_idname = "toon_anim.export_selected_parts"
    bl_label = "Export Selected Part Animations"
    bl_description = "Export selected objects into Toontown's split legs/torso/head animation filenames"

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        if _find_tall_toon_control_rig(context) and _tall_rig_has_live_output_constraints(context):
            message = (
                "Tall Toon Controls are live. Use 'Bake + Export Editable IK' so the assembled world-space controls "
                "are baked safely before the split armatures are detached."
            )
            settings.last_status = message
            self.report({"ERROR"}, message)
            return {"CANCELLED"}
        export_root = _clean_dir(settings.export_root)
        if not export_root:
            self.report({"ERROR"}, "Choose an Export Root first.")
            return {"CANCELLED"}
        raw_anim_name = settings.export_anim_name.strip()
        anim_name = _normalize_export_anim_name(raw_anim_name)
        if not anim_name:
            self.report({"ERROR"}, "Export Anim Name cannot be empty.")
            return {"CANCELLED"}
        if anim_name != raw_anim_name:
            settings.export_anim_name = anim_name

        old_mode = context.mode
        selected = list(context.selected_objects)
        if context.mode != "OBJECT" and not _set_object_mode_safely("OBJECT"):
            self.report({"ERROR"}, "Could not switch to Object Mode for export. Switch to Object Mode manually and try again.")
            return {"CANCELLED"}

        if not selected:
            self.report({"ERROR"}, "Select the objects/armatures you want to export.")
            return {"CANCELLED"}

        by_part = {part: [] for part in PARTS}
        for obj in selected:
            part = obj.get("toon_part", "")
            if part not in PARTS:
                lname = obj.name.lower()
                part = next((p for p in PARTS if p in lname), "")
            if part in PARTS:
                by_part[part].append(obj)

        if not any(by_part.values()):
            self.report({"ERROR"}, "Selected objects are not tagged as Toon parts and their names do not contain legs/torso/head.")
            return {"CANCELLED"}

        for part in PARTS:
            if by_part[part]:
                continue
            armature = _latest_part_armature_for_settings(context, part)
            if armature:
                by_part[part].append(armature)

        if settings.export_to_phase_tree:
            out_dir = Path(export_root) / settings.export_phase / "models" / "char"
        else:
            out_dir = Path(export_root)
        out_dir.mkdir(parents=True, exist_ok=True)
        exported_parts = {}
        old_selection = list(context.selected_objects)
        old_active = context.view_layer.objects.active
        try:
            for part, objects in by_part.items():
                if not objects:
                    continue
                export_objects = [obj for obj in objects if obj.type == "ARMATURE"]
                if not export_objects:
                    armature = _latest_part_armature_for_settings(context, part)
                    if armature:
                        export_objects = [armature]
                if not export_objects:
                    export_objects = objects
                detached = _detach_for_split_export(export_objects)
                try:
                    _deselect_all_objects(context)
                    for obj in export_objects:
                        obj.select_set(True)
                    context.view_layer.objects.active = export_objects[0]
                    export_body, export_bottom = _primary_body_bottom_for_part(settings, part)
                    _validate_export_part_metadata(settings, part, export_objects[0], export_body, export_bottom)
                    stem = _friendly_export_stem(settings, part, anim_name)
                    egg_path = str(out_dir / (stem + ".egg"))
                    _export_egg(
                        egg_path,
                        use_selection=True,
                        anim_name=anim_name,
                        frame_start=context.scene.frame_start,
                        frame_end=context.scene.frame_end + 1,
                        fps=context.scene.render.fps / context.scene.render.fps_base,
                        anim_only=True,
                    )
                    # YABEE can export rotation-only tracks for bones whose location
                    # was never keyed. Panda3D then evaluates the missing translation
                    # channels as zero, which collapses split Toon rigs into a ball.
                    # Put the rest-pose joint offsets back before optional cleanup/BAM
                    # conversion.
                    _inject_static_xyz_channels(
                        egg_path,
                        export_objects[0] if export_objects and export_objects[0].type == "ARMATURE" else None,
                        max(1, context.scene.frame_end - context.scene.frame_start + 1),
                    )
                    if settings.clean_export:
                        _clean_egg_file(egg_path)
                    final_path = egg_path
                    if settings.convert_export_to_bam:
                        tool = _find_tool(settings, "egg2bam")
                        if not tool:
                            raise RuntimeError("Could not find egg2bam. Set Panda3D Bin Dir or add Panda3D's bin folder to PATH.")
                        bam_path = str(out_dir / (stem + ".bam"))
                        ok, output = _run_converter(tool, egg_path, bam_path)
                        if not ok:
                            raise RuntimeError("egg2bam failed for %s:\n%s" % (egg_path, output))
                        final_path = bam_path
                finally:
                    _restore_split_export_parenting(detached)
                if settings.export_to_phase_tree:
                    registry_ref = str(Path(settings.export_phase) / "models" / "char" / Path(final_path).name)
                else:
                    registry_ref = str(Path(final_path))
                exported_parts[part] = {
                    _style_for_part(settings, part): _strip_ext_for_registry(registry_ref.replace("\\", "/"))
                }
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        finally:
            _deselect_all_objects(context)
            for obj in old_selection:
                if obj.name in bpy.data.objects:
                    obj.select_set(True)
            if old_active and old_active.name in bpy.data.objects:
                context.view_layer.objects.active = old_active
            if old_mode == "POSE" and old_active and old_active.name in bpy.data.objects and old_active.type == "ARMATURE":
                _set_object_mode_safely("POSE")

        registry_path = Path(export_root) / "custom_toon_anims.json"
        registry = {"version": 1, "animations": []}
        if registry_path.exists():
            try:
                with open(registry_path, "r", encoding="utf-8") as handle:
                    registry = json.load(handle)
            except Exception:
                registry = {"version": 1, "animations": []}
        entry = {
            "name": anim_name,
            "phase": settings.export_phase,
            "body": settings.body,
            "bottom": settings.bottom,
            "species": settings.species,
            "sex": settings.sex,
            "styles": {
                "legs": settings.leg_style,
                "torso": settings.torso_style,
                "head": settings.head_style,
            },
            "parts": exported_parts,
        }
        animations = [a for a in registry.get("animations", []) if not (a.get("name") == anim_name and a.get("body") == settings.body and a.get("bottom") == settings.bottom)]
        animations.append(entry)
        registry["animations"] = animations
        with open(registry_path, "w", encoding="utf-8") as handle:
            json.dump(registry, handle, indent=2, sort_keys=True)
            handle.write("\n")

        message = "Exported %s part animation files to %s and updated custom_toon_anims.json." % (len(exported_parts), str(out_dir))
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_export_cog_animation(Operator):
    bl_idname = "toon_anim.export_cog_animation"
    bl_label = "Export Current Cog Animation"
    bl_description = "Export the current Cog armature action with the suitA, suitB, or suitC bundle and filename required by Toontown"

    def execute(self, context):
        settings = context.scene.toon_anim_settings
        export_root = _clean_dir(settings.export_root)
        if not export_root:
            self.report({"ERROR"}, "Choose an Export Root first.")
            return {"CANCELLED"}
        anim_name = _normalize_export_anim_name(settings.export_anim_name)
        if not anim_name:
            self.report({"ERROR"}, "Export Anim Name cannot be empty.")
            return {"CANCELLED"}
        settings.export_anim_name = anim_name

        armature = _latest_cog_body_armature(context)
        body = _cog_export_body(armature)
        if not armature or not body:
            self.report({"ERROR"}, "Import a normal Cog body A, B, or C before exporting its animation.")
            return {"CANCELLED"}
        if armature.get("toon_cog_variant") == "skeleton" or "_robot" in armature.name.lower():
            self.report({"ERROR"}, "This exports classic suitA/B/C animations. Import a Normal Cog, not a Skelecog.")
            return {"CANCELLED"}
        action = getattr(getattr(armature, "animation_data", None), "action", None)
        if not action or not action.fcurves:
            self.report({"ERROR"}, "The imported Cog armature has no active animation action to export.")
            return {"CANCELLED"}
        try:
            _validate_cog_export_action(armature, body, action)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        out_dir = Path(export_root)
        if settings.export_to_phase_tree:
            out_dir = out_dir / settings.export_phase / "models" / "char"
        out_dir.mkdir(parents=True, exist_ok=True)
        bundle_name = "suit%s" % body.upper()
        stem = "%s-%s" % (bundle_name, _filename_anim_name(anim_name))
        egg_path = str(out_dir / (stem + ".egg"))

        old_mode = context.mode
        old_selection = list(context.selected_objects)
        old_active = context.view_layer.objects.active
        if context.mode != "OBJECT" and not _set_object_mode_safely("OBJECT"):
            self.report({"ERROR"}, "Could not switch to Object Mode for export.")
            return {"CANCELLED"}
        try:
            _deselect_all_objects(context)
            armature.select_set(True)
            context.view_layer.objects.active = armature
            _export_egg(
                egg_path,
                use_selection=True,
                anim_name=anim_name,
                frame_start=context.scene.frame_start,
                frame_end=context.scene.frame_end + 1,
                fps=context.scene.render.fps / context.scene.render.fps_base,
                anim_only=True,
            )
            _inject_static_xyz_channels(
                egg_path,
                armature,
                max(1, context.scene.frame_end - context.scene.frame_start + 1),
            )
            if settings.clean_cog_export:
                _clean_egg_file(egg_path)
            _force_animation_bundle_name(egg_path, bundle_name)
            final_path = egg_path
            if settings.convert_export_to_bam:
                tool = _find_tool(settings, "egg2bam")
                if not tool:
                    raise RuntimeError("Could not find egg2bam. Set Panda3D Bin Dir or add Panda3D's bin folder to PATH.")
                bam_path = str(out_dir / (stem + ".bam"))
                ok, output = _run_converter(tool, egg_path, bam_path)
                if not ok:
                    raise RuntimeError("egg2bam failed for %s:\n%s" % (egg_path, output))
                final_path = bam_path
        except Exception as e:
            settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        finally:
            _deselect_all_objects(context)
            for obj in old_selection:
                if obj.name in bpy.data.objects:
                    obj.select_set(True)
            if old_active and old_active.name in bpy.data.objects:
                context.view_layer.objects.active = old_active
            if old_mode == "POSE" and old_active and old_active.name in bpy.data.objects and old_active.type == "ARMATURE":
                _set_object_mode_safely("POSE")

        message = "Exported Cog body %s animation to %s." % (body.upper(), final_path)
        settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class TOONANIM_OT_select_bone_group(Operator):
    bl_idname = "toon_anim.select_bone_group"
    bl_label = "Select Toon Bones"
    bl_description = "Select a named group of Toon bones across the imported Toon armatures"
    bl_options = {"REGISTER", "UNDO"}

    selection_group: StringProperty(
        name="Bone Group",
        default="head",
    )
    extend: BoolProperty(
        name="Extend Selection",
        default=False,
        options={"HIDDEN"},
    )

    def invoke(self, context, event):
        # Panel button Shift-click should add to the current bone selection.
        # The existing Alt+Shift hotkeys keep their replace-selection behavior.
        self.extend = bool(getattr(event, "shift", False) and getattr(event, "type", "") == "LEFTMOUSE")
        return self.execute(context)

    def execute(self, context):
        settings = context.scene.toon_anim_settings if hasattr(context.scene, "toon_anim_settings") else None
        try:
            selected, armatures = _select_toon_bone_group(context, self.selection_group, self.extend)
        except Exception as e:
            if settings:
                settings.last_status = str(e)
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        label = TOON_BONE_SELECT_GROUPS[self.selection_group]["label"]
        action = "Added" if self.extend else "Selected"
        message = "%s %s %s bone(s) across %s armature(s)." % (action, selected, label, armatures)
        if settings:
            settings.last_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class ToonAnimPanelBase:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Toon Anim"


def _draw_bone_group_row(layout, groups):
    row = layout.row(align=True)
    for group in groups:
        op = row.operator("toon_anim.select_bone_group", text=TOON_BONE_SELECT_GROUPS[group]["label"])
        op.selection_group = group


def _draw_help_box(layout, title, lines, icon="INFO"):
    box = layout.box()
    box.label(text=title, icon=icon)
    for line in lines:
        if not line:
            box.separator(factor=0.35)
        else:
            box.label(text=line, icon="BLANK1")


class TOONANIM_PT_panel(ToonAnimPanelBase, Panel):
    bl_label = "Toon Animation Pipeline"
    bl_idname = "TOONANIM_PT_panel"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.toon_anim_settings

        layout.label(text="Tall Toon IK animation workflow", icon="ARMATURE_DATA")
        if settings.last_status:
            layout.label(text=settings.last_status[:120], icon="INFO")


class TOONANIM_PT_setup(ToonAnimPanelBase, Panel):
    bl_label = "Setup"
    bl_idname = "TOONANIM_PT_setup"
    bl_parent_id = "TOONANIM_PT_panel"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        settings = context.scene.toon_anim_settings
        layout.prop(settings, "resource_root")
        layout.prop(settings, "panda_bin_dir")
        layout.prop(settings, "export_root")
        layout.prop(settings, "export_to_phase_tree")


class TOONANIM_PT_help_workflows(ToonAnimPanelBase, Panel):
    bl_label = "Help / Workflows"
    bl_idname = "TOONANIM_PT_help_workflows"
    bl_parent_id = "TOONANIM_PT_panel"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        _draw_help_box(
            layout,
            "Static Hand Props",
            (
                "1. Import a Tall Toon, then choose the Left or Right hand.",
                "2. Import Prop from Static Gag Hand Props.",
                "3. Move, rotate, and scale the prop preview control.",
                "4. Copy, then Bake, to bake that hand fit into the prop.",
                "Bake moves joint_ and fx_ attachment locators with the mesh.",
                "Rotate the control/root, not random child meshes.",
            ),
            icon="HAND",
        )
        _draw_help_box(
            layout,
            "Animated Actor Props",
            (
                "Use Import -mod + -chan for existing actor props.",
                "Use Import Static/Author New when making a new actor prop.",
                "The -mod is the visible prop and any locator nodes.",
                "The -chan animates the actor root after game placement.",
                "For thrown props, frame 1 local 0,0,0 is the hand release point.",
                "For Drop props, frame 1 is target/Cog-local.",
            ),
            icon="ACTION",
        )
        _draw_help_box(
            layout,
            "Throw / Launch Setup",
            (
                "Make a held -mod fit first, using Attach Prop To Hand.",
                "Copy Held Fit, then Bake Fit Into -mod.",
                "Animate the root from local zero toward +Y target direction.",
                "Add Z arc and spin after frame 1, not floor-to-hand motion.",
                "Game code should place the actor at the hand on release.",
            ),
            icon="EMPTY_ARROWS",
        )
        _draw_help_box(
            layout,
            "FX Emitters / Locator Nodes",
            (
                "Add Empty objects under the prop root for attachment points.",
                "Name them exactly like the source expects, such as fx_smoke.",
                "joint_ and fx_ locators are kept with actor prop hand-fit bakes.",
                "Put the empty where particles, trails, or sounds should start.",
                "In game, attach effects with prop.find('**/fx_name') or similar.",
            ),
            icon="PARTICLES",
        )
        _draw_help_box(
            layout,
            "Hand Rotation Tips",
            (
                "Use the addon hand preview to see the real Toon hold joint.",
                "Adjust local rotation until the prop sits correctly in-hand.",
                "Copy/Bake stores the final matrix, so exact numbers are optional.",
                "If it doubles the offset in game, the -chan probably starts offset.",
                "Keep animated -chan frame 1 local zero unless source says otherwise.",
            ),
            icon="CONSTRAINT_BONE",
        )


class TOONANIM_PT_models_section(ToonAnimPanelBase, Panel):
    bl_label = "Animating Models"
    bl_idname = "TOONANIM_PT_models_section"
    bl_parent_id = "TOONANIM_PT_panel"

    def draw(self, context):
        self.layout.label(text="Toons and Cogs", icon="OUTLINER_OB_ARMATURE")


class TOONANIM_PT_static_gag_props_section(ToonAnimPanelBase, Panel):
    bl_label = "Static Gag Hand Props"
    bl_idname = "TOONANIM_PT_static_gag_props_section"
    bl_parent_id = "TOONANIM_PT_panel"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        self.layout.label(text="Held prop setup", icon="HAND")


class TOONANIM_PT_animated_gag_props_section(ToonAnimPanelBase, Panel):
    bl_label = "Animated Gag Props"
    bl_idname = "TOONANIM_PT_animated_gag_props_section"
    bl_parent_id = "TOONANIM_PT_panel"

    def draw(self, context):
        self.layout.label(text="Movie and actor props", icon="ACTION")


class TOONANIM_PT_toon_model(ToonAnimPanelBase, Panel):
    bl_label = "Toon Model"
    bl_idname = "TOONANIM_PT_toon_model"
    bl_parent_id = "TOONANIM_PT_models_section"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        settings = context.scene.toon_anim_settings

        row = layout.row(align=True)
        row.prop(settings, "species")
        row.prop(settings, "sex")
        layout.prop(settings, "head_style")
        row = layout.row(align=True)
        row.prop(settings, "lod")
        row.label(text="Tall Body + Tall Legs", icon="CHECKMARK")
        layout.operator(
            "toon_anim.import_tall_model",
            text="Import / Replace Tall Toon",
            icon="OUTLINER_OB_ARMATURE",
        )
        layout.label(text="Tall torso + tall legs are prepared for IK automatically.", icon="INFO")


def _tall_draw_shared_control_tools(layout, context, rig):
    """Elbow sliders, control pickers, and reset - shared by both workflows."""
    elbow_row = layout.row(align=True)
    for side, label in (("L", "Left Elbow"), ("R", "Right Elbow")):
        pole = rig.pose.bones.get("CTRL_elbow_pole.%s" % side)
        if pole and TALL_TOON_ELBOW_BEND_PROP in pole:
            elbow_row.prop(
                pole,
                '["%s"]' % TALL_TOON_ELBOW_BEND_PROP,
                text=label,
                slider=True,
            )
    row = layout.row(align=True)
    for group, label in (("BODY", "Body"), ("ARMS", "Hands"), ("LEGS", "Feet"), ("ALL", "All")):
        op = row.operator("toon_anim.select_tall_toon_controls", text=label)
        op.group = group
        op.extend = False
    op = layout.operator("toon_anim.reset_tall_toon_controls", text="Reset Selected Controls", icon="LOOP_BACK")
    op.all_controls = False
    layout.label(text="G moves hands/feet; R turns wrists/feet.", icon="INFO")
    layout.label(text="Move elbow poles to aim the bend; sliders add extra bend.", icon="BLANK1")


class TOONANIM_PT_tall_toon_controls(ToonAnimPanelBase, Panel):
    bl_label = "Tall Toon Controls"
    bl_idname = "TOONANIM_PT_tall_toon_controls"
    bl_parent_id = "TOONANIM_PT_models_section"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)

        if not rig:
            layout.label(text="Import a tall-body, tall-leg Toon above.", icon="INFO")
            layout.operator(
                "toon_anim.build_tall_toon_controls",
                text="Prepare / Repair Tall IK",
                icon="CONSTRAINT_BONE",
            )
            layout.label(text="Normal Toon imports prepare and attach this automatically.", icon="BLANK1")
            return

        preview_state = _tall_rig_stock_preview_state(rig)
        if preview_state:
            box = layout.box()
            box.label(
                text="Stock Preview: %s" % (preview_state.get("source_label") or "Toon animation"),
                icon="PLAY",
            )
            box.operator(
                "toon_anim.convert_ik_clip_to_bone_animation",
                text="Keep as Bone Animation",
                icon="ACTION",
            )
            row = box.row(align=True)
            row.operator(
                "toon_anim.convert_tall_toon_stock_animation",
                text="Make Legacy IK Clip",
                icon="CONSTRAINT_BONE",
            )
            row.operator("toon_anim.return_from_tall_toon_stock_preview", text="Go Back", icon="LOOP_BACK")
            return

        baked = bool(rig.get("toon_rig_baked_mode"))
        if baked:
            box = layout.box()
            box.label(text="Temporary baked output is active.", icon="ACTION")
            box.operator(
                "toon_anim.convert_ik_clip_to_bone_animation",
                text="Keep as Bone Animation",
                icon="ACTION",
            )
            box.operator("toon_anim.resume_tall_toon_controls", text="Resume IK Editing", icon="LOOP_BACK")
            return

        if _tall_rig_needs_endpoint_upgrade(rig):
            box = layout.box()
            box.alert = True
            box.label(text="This older Tall rig needs a control update.", icon="ERROR")
            box.operator("toon_anim.upgrade_tall_toon_controls", text="Update Rig Safely", icon="FILE_REFRESH")
            return

        assist = _tall_rig_ik_assist_active(rig)
        legacy_live = (
            not assist
            and _tall_rig_has_live_output_constraints(context)
            and not _tall_rig_bone_mode_pending(context, rig)
        )
        if legacy_live:
            active_action = rig.animation_data.action if rig.animation_data else None
            box = layout.box()
            box.label(text="Legacy IK clip is driving the Toon.", icon="ERROR")
            box.label(
                text="Clip: %s" % (active_action.name if active_action else "unknown"),
                icon="ACTION",
            )
            box.operator(
                "toon_anim.convert_ik_clip_to_bone_animation",
                text="Switch to Bone Animation (Recommended)",
                icon="ACTION",
            )
            box.label(text="One set of bone keys; the IK rig becomes a pose helper.", icon="INFO")

            edit_box = layout.box()
            edit_box.label(text="Legacy IK Clip Tools", icon="KEY_HLT")
            row = edit_box.row(align=True)
            row.prop(settings, "tall_new_clip_name", text="")
            row.operator("toon_anim.new_tall_toon_control_clip", text="New IK Clip", icon="ADD")
            edit_box.operator("toon_anim.trim_tall_toon_control_clip_after", icon="AUTOMERGE_OFF")
            edit_box.operator("toon_anim.clear_tall_toon_control_clip_to_current_pose", icon="TRASH")
            row = edit_box.row(align=True)
            op = row.operator("toon_anim.key_tall_toon_controls", text="Key Selected", icon="KEY_HLT")
            op.all_controls = False
            op = row.operator("toon_anim.key_tall_toon_controls", text="Key Whole Pose", icon="KEY_HLT")
            op.all_controls = True
            edit_box.prop(context.scene.tool_settings, "use_keyframe_insert_auto", text="Auto Key IK Controls")
            _tall_draw_shared_control_tools(edit_box, context, rig)
            if settings.last_status:
                layout.label(text=settings.last_status[:120], icon="INFO")
            return

        # Bone-first mode: the Toon bones own the animation, IK is a helper.
        try:
            parts = _tall_rig_parts_from_metadata(context, rig)
        except Exception:
            parts = None
        anim_label = "No bone animation yet"
        if parts:
            torso_anim = parts["torso"].animation_data.action if parts["torso"].animation_data else None
            if torso_anim:
                anim_label = torso_anim.name
                for prefix in ("TT_Anim_", "Toon_"):
                    if anim_label.startswith(prefix):
                        anim_label = anim_label[len(prefix):]
                        break

        anim_box = layout.box()
        anim_box.label(text="Animation: %s" % anim_label, icon="ACTION")
        row = anim_box.row(align=True)
        row.prop(settings, "tall_new_clip_name", text="")
        row.operator("toon_anim.new_tall_bone_animation", text="New", icon="ADD")
        anim_box.label(text="All keys live on the Toon bones - one channel per bone.", icon="INFO")

        ik_box = layout.box()
        ik_box.label(text="IK Helper", icon="CON_KINEMATIC")
        if not assist:
            ik_box.operator("toon_anim.start_tall_ik_posing", text="Start IK Posing", icon="PLAY")
            ik_box.label(text="Pose with IK, then key to bones. The helper never owns keys.", icon="INFO")
            layout.separator()
            layout.label(text="Or select the Toon and key bones directly.", icon="BONE_DATA")
            layout.prop(context.scene.tool_settings, "use_keyframe_insert_auto", text="Auto Key Bones")
        else:
            ik_box.operator("toon_anim.key_tall_ik_pose", text="Key Pose to Bones", icon="KEY_HLT")
            _tall_draw_shared_control_tools(ik_box, context, rig)
            ik_box.operator("toon_anim.stop_tall_ik_posing", text="Done Posing (Back to Bones)", icon="CHECKMARK")
            ik_box.label(text="Scrubbing re-aims the helper at your bone keys.", icon="INFO")
            ik_box.label(text="Unkeyed control changes are discarded on frame change.", icon="BLANK1")
        if settings.last_status:
            layout.label(text=settings.last_status[:120], icon="INFO")


class TOONANIM_PT_tall_toon_advanced(ToonAnimPanelBase, Panel):
    bl_label = "Advanced / Recovery"
    bl_idname = "TOONANIM_PT_tall_toon_advanced"
    bl_parent_id = "TOONANIM_PT_tall_toon_controls"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)

        layout.label(text="Use only when repairing or inspecting an older file.", icon="INFO")
        if not rig:
            layout.operator("toon_anim.build_tall_toon_controls", text="Prepare / Repair Tall IK", icon="CONSTRAINT_BONE")
        else:
            if _tall_rig_needs_endpoint_upgrade(rig) and not rig.get("toon_rig_baked_mode"):
                layout.operator("toon_anim.upgrade_tall_toon_controls", icon="FILE_REFRESH")
            if _tall_rig_stock_preview_active(rig):
                row = layout.row(align=True)
                row.operator("toon_anim.convert_tall_toon_stock_animation", text="Make Preview Editable", icon="ACTION")
                row.operator("toon_anim.return_from_tall_toon_stock_preview", text="Discard Preview", icon="LOOP_BACK")
            elif rig.get("toon_rig_baked_mode"):
                layout.operator("toon_anim.resume_tall_toon_controls", icon="LOOP_BACK")
            else:
                layout.prop_search(settings, "tall_control_clip_action", bpy.data, "actions", text="Open Clip")
                layout.operator("toon_anim.activate_tall_toon_control_clip", icon="FILE_TICK")
                layout.operator("toon_anim.bake_tall_toon_controls", text="Bake for Inspection", icon="ACTION")
                layout.separator()
                layout.label(text="Legacy IK-clip loading (old workflow):", icon="INFO")
                layout.operator("toon_anim.import_animation_triplet", text="Load as Legacy IK Clip", icon="CONSTRAINT_BONE")
            layout.operator("toon_anim.remove_tall_toon_controls", icon="TRASH")
        layout.operator("toon_anim.assemble_full_model", text="Repair Split-Part Attachments", icon="CONSTRAINT_BONE")


class TOONANIM_PT_toon_assets(ToonAnimPanelBase, Panel):
    bl_label = "Stock Toon Animations"
    bl_idname = "TOONANIM_PT_toon_assets"
    bl_parent_id = "TOONANIM_PT_models_section"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        settings = scene.toon_anim_settings

        row = layout.row(align=True)
        row.prop(settings, "asset_search", text="", icon="VIEWZOOM")
        row.operator("toon_anim.scan_assets", text="", icon="FILE_REFRESH")
        _clamp_collection_index(scene, "toon_anim_assets", "toon_anim_asset_index")
        layout.template_list(
            "TOONANIM_UL_animation_assets",
            "",
            scene,
            "toon_anim_assets",
            scene,
            "toon_anim_asset_index",
            rows=7,
        )
        layout.operator("toon_anim.load_animation_as_bones", text="Load Animation onto Toon", icon="ACTION")
        layout.label(text="Loads as plain bone keyframes on the selected parts.", icon="INFO")
        layout.label(text="The IK helper stays available.", icon="BLANK1")


class TOONANIM_PT_custom_animation(ToonAnimPanelBase, Panel):
    bl_label = "Custom Animation Files"
    bl_idname = "TOONANIM_PT_custom_animation"
    bl_parent_id = "TOONANIM_PT_models_section"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        settings = context.scene.toon_anim_settings
        rig = _find_tall_toon_control_rig(context)

        if not rig:
            layout.prop(settings, "custom_anim_file")
            row = layout.row(align=True)
            row.prop(settings, "custom_anim_part")
            row.operator("toon_anim.load_custom_animation_file", text="Load", icon="ACTION")
            layout.separator()
        layout.prop(settings, "custom_anim_folder")
        layout.prop(settings, "custom_anim_name")
        layout.operator("toon_anim.load_custom_animation_set", text="Load Set onto Toon", icon="FILE_FOLDER")
        if rig:
            layout.label(text="Loads as plain bone keyframes; use a complete legs/torso/head set.", icon="INFO")


class TOONANIM_PT_animation_splicer(ToonAnimPanelBase, Panel):
    bl_label = "Animation Splicer"
    bl_idname = "TOONANIM_PT_animation_splicer"
    bl_parent_id = "TOONANIM_PT_models_section"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        settings = context.scene.toon_anim_settings

        layout.prop(settings, "anim_splice_target_mode")
        row = layout.row(align=True)
        row.prop(settings, "anim_splice_start")
        op = row.operator("toon_anim.set_splice_frame", text="Now")
        op.target = "START"
        row = layout.row(align=True)
        row.prop(settings, "anim_splice_end")
        op = row.operator("toon_anim.set_splice_frame", text="Now")
        op.target = "END"
        layout.prop(settings, "anim_splice_selected_bones_only")
        layout.prop(settings, "anim_splice_insert_gap")
        layout.use_property_split = False
        row = layout.row(align=True)
        op = row.operator("toon_anim.copy_animation_section", text="Copy Section", icon="COPYDOWN")
        op.use_action_range = False
        op = row.operator("toon_anim.copy_animation_section", text="Copy Whole", icon="ACTION")
        op.use_action_range = True
        layout.operator("toon_anim.paste_animation_section", text="Paste at Current Frame", icon="PASTEDOWN")
        if settings.anim_splice_target_mode == "TOON" and _find_tall_toon_control_rig(context):
            layout.label(text="Tall mode copies the complete IK clip as one unit.", icon="INFO")
            layout.label(text="Create a New Clean IK Clip before building a new composition.", icon="BLANK1")
        else:
            layout.label(text="Load/source an anim, copy frames, load/edit the target anim, then paste.", icon="INFO")


class TOONANIM_PT_hand_props(ToonAnimPanelBase, Panel):
    bl_label = "Hand Props"
    bl_idname = "TOONANIM_PT_hand_props"
    bl_parent_id = "TOONANIM_PT_static_gag_props_section"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        settings = scene.toon_anim_settings

        layout.use_property_split = True
        layout.prop(settings, "prop_preview_hand")
        layout.prop(settings, "prop_preview_texture")
        layout.use_property_split = False
        layout.prop(settings, "prop_search", text="", icon="VIEWZOOM")
        _clamp_collection_index(scene, "toon_prop_assets", "toon_prop_asset_index")
        layout.template_list("TOONANIM_UL_prop_assets", "", scene, "toon_prop_assets", scene, "toon_prop_asset_index", rows=5)
        layout.operator("toon_anim.import_hand_prop", text="Import Prop", icon="IMPORT")
        layout.separator()
        row = layout.row(align=True)
        row.operator("toon_anim.copy_prop_bake_values", text="Copy", icon="COPYDOWN")
        row.operator("toon_anim.paste_prop_bake_values", text="Paste", icon="PASTEDOWN")
        op = row.operator("toon_anim.paste_prop_bake_values", text="Bake", icon="CHECKMARK")
        op.apply_after_paste = True
        layout.operator("toon_anim.clear_selected_prop_transform", text="Clear Transform", icon="FILE_REFRESH")
        layout.operator("toon_anim.reset_prop_bake_baseline", text="Reset Bake Baseline", icon="FILE_REFRESH")



class TOONANIM_PT_battle_movie_preview(ToonAnimPanelBase, Panel):
    bl_label = "Movie Gag Scene"
    bl_idname = "TOONANIM_PT_battle_movie_preview"
    bl_parent_id = "TOONANIM_PT_animated_gag_props_section"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.toon_anim_settings
        preset = _battle_movie_preset(settings.battle_movie_gag)

        layout.use_property_split = True
        layout.prop(settings, "battle_movie_gag")
        layout.prop(settings, "cog_type")
        layout.prop(settings, "cog_variant")
        layout.prop(settings, "battle_movie_autoplay")
        layout.use_property_split = False
        row = layout.row(align=True)
        row.operator("toon_anim.build_battle_movie_preview_scene", icon="SCENE_DATA")
        row.operator("toon_anim.play_battle_movie_preview_scene", text="", icon="PLAY")
        layout.label(text="Source: %s" % preset["source"], icon="TEXT")
        if preset.get("source_only"):
            layout.label(text="Reference entry; choose a mapped preset to auto-stage actors.", icon="INFO")
        else:
            layout.label(
                text="Toon %s, Cog %s, Prop %s" % (
                    preset.get("toon_anim") or "none",
                    preset.get("cog_anim") or "none",
                    preset.get("prop") or "none",
                ),
                icon="INFO",
            )


class TOONANIM_PT_battle_props(ToonAnimPanelBase, Panel):
    bl_label = "Battle Prop Staging"
    bl_idname = "TOONANIM_PT_battle_props"
    bl_parent_id = "TOONANIM_PT_animated_gag_props_section"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.toon_anim_settings
        layout.use_property_split = True
        layout.prop(settings, "battle_prop_launch_anchor")
        layout.prop(settings, "battle_prop_target_anchor")
        layout.prop(settings, "battle_prop_prevent_floor_penetration")
        if settings.battle_prop_prevent_floor_penetration:
            layout.prop(settings, "battle_prop_floor_clearance")
        layout.use_property_split = False
        row = layout.row(align=True)
        row.operator("toon_anim.create_battle_stage", text="Real 1v1 Anchors", icon="EMPTY_AXIS")
        row.operator("toon_anim.build_battle_prop_preview_scene", text="Toon + Mr Hollywood", icon="SCENE_DATA")
        layout.label(text="Anchors: Toon root Y=-6, Cog/root floor Y=5.", icon="INFO")
        layout.label(text="Export measures frame-1 prop root -> target; it does not scale to 11.", icon="INFO")
        layout.label(text="Floor protection measures visible mesh bounds, not the root origin.", icon="INFO")
        layout.separator()
        layout.label(text="Animated prop debug:", icon="ACTION")
        row = layout.row(align=True)
        row.operator("toon_anim.import_battle_prop", text="Import Static/Author New", icon="IMPORT")
        row.operator("toon_anim.import_battle_prop_actor_pair", text="Import -mod + -chan", icon="ARMATURE_DATA")
        row = layout.row(align=True)
        row.operator("toon_anim.load_battle_prop_chan", text="Attach -chan", icon="FILE_TICK")
        row.operator("toon_anim.play_battle_prop_chan", text="Play Prop", icon="PLAY")
        layout.separator()
        # Multi-part animated props: static base on the root joint, moving parts on joint_* Empties.
        layout.label(text="Multi-part props (static base + moving parts):", icon="CON_ROTLIKE")
        row = layout.row(align=True)
        row.operator("toon_anim.make_rotating_prop_part", text="Make Selected Meshes A Moving Part", icon="EMPTY_AXIS")
        row.operator("toon_anim.key_prop_part_spin", text="Key Looping Spin On Part", icon="DRIVER_ROTATIONAL_DIFFERENCE")
        layout.label(text="Meshes under a joint_* Empty skin to that joint; the rest ride the root.", icon="INFO")
        layout.label(text="Animate the joint_* Empty itself; repeat once per moving part.", icon="INFO")
        layout.use_property_split = True
        layout.prop(settings, "battle_prop_model_file")
        layout.prop(settings, "battle_prop_anim_file")
        layout.use_property_split = False
        layout.separator()
        layout.label(text="Held preview helpers:", icon="HAND")
        layout.prop(settings, "prop_preview_hand")
        preview_row = layout.row(align=True)
        preview_op = preview_row.operator(
            "toon_anim.import_default_toon",
            text="Import Preview Toon",
            icon="OUTLINER_OB_ARMATURE",
        )
        preview_op.prepare_tall_ik = False
        preview_row.operator("toon_anim.snap_battle_prop_to_toon_hand", text="Snap Root To Hand", icon="EMPTY_ARROWS")
        preview_row.operator("toon_anim.attach_battle_prop_to_toon_hand", text="Attach Prop To Hand", icon="CONSTRAINT_BONE")
        layout.operator("toon_anim.snap_battle_prop_to_cog_floor", text="Snap Visible Bottom To Cog Floor", icon="EMPTY_ARROWS")
        anim_row = layout.row(align=True)
        anim_row.prop(settings, "asset_search", text="Search Toon Anim", icon="VIEWZOOM")
        anim_row.operator("toon_anim.scan_assets", text="", icon="FILE_REFRESH")
        _clamp_collection_index(context.scene, "toon_anim_assets", "toon_anim_asset_index")
        layout.template_list(
            "TOONANIM_UL_animation_assets",
            "battle_preview_anims",
            context.scene,
            "toon_anim_assets",
            context.scene,
            "toon_anim_asset_index",
            rows=5,
        )
        layout.operator("toon_anim.play_selected_toon_animation_only", text="Play Selected Toon Animation Only", icon="PLAY")
        layout.separator()
        layout.operator("toon_anim.export_battle_prop_anim", text="Export Battle Prop Actor Pair", icon="EXPORT")
        layout.label(text="Actor -mod hand fit:", icon="HAND")
        fit_row = layout.row(align=True)
        fit_row.operator("toon_anim.copy_prop_bake_values", text="Copy Held Fit", icon="COPYDOWN")
        fit_row.operator("toon_anim.paste_actor_mod_fit_values", text="Bake Fit Into -mod", icon="CHECKMARK")
        layout.label(text="Bake/Export automatically detaches the temporary hand preview first.", icon="INFO")
        layout.label(text="Animate the imported root Empty, then export the Actor -mod/-chan pair above.", icon="INFO")
        layout.label(text="It bakes the root's full motion per frame, so rotation is always captured.", icon="BLANK1")


class TOONANIM_PT_cog_assets(ToonAnimPanelBase, Panel):
    bl_label = "Cogs"
    bl_idname = "TOONANIM_PT_cog_assets"
    bl_parent_id = "TOONANIM_PT_models_section"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        settings = scene.toon_anim_settings

        layout.use_property_split = True
        layout.prop(settings, "cog_type")
        layout.prop(settings, "cog_variant")
        layout.use_property_split = False
        layout.operator("toon_anim.import_cog_model", icon="IMPORT")
        layout.separator()
        row = layout.row(align=True)
        row.prop(settings, "cog_animation_search", text="", icon="VIEWZOOM")
        row.operator("toon_anim.scan_assets", text="", icon="FILE_REFRESH")
        _clamp_collection_index(scene, "toon_cog_anim_assets", "toon_cog_anim_asset_index")
        layout.template_list(
            "TOONANIM_UL_cog_animation_assets",
            "",
            scene,
            "toon_cog_anim_assets",
            scene,
            "toon_cog_anim_asset_index",
            rows=7,
        )
        row = layout.row(align=True)
        row.operator("toon_anim.new_cog_animation", icon="ADD")
        row.operator("toon_anim.load_cog_animation", icon="ACTION")


class TOONANIM_PT_bone_shortcuts(ToonAnimPanelBase, Panel):
    bl_label = "Bone Shortcuts"
    bl_idname = "TOONANIM_PT_bone_shortcuts"
    bl_parent_id = "TOONANIM_PT_models_section"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        if _find_tall_toon_control_rig(context):
            layout.label(text="Original game bones are locked while Tall IK is active.", icon="INFO")
            layout.label(text="Use the colored controls in Tall Toon Controls.", icon="BLANK1")
            return
        _draw_bone_group_row(layout, ("head", "face", "ears"))
        _draw_bone_group_row(layout, ("torso", "neck", "pants"))
        _draw_bone_group_row(layout, ("left_shoulder", "right_shoulder"))
        _draw_bone_group_row(layout, ("left_elbow", "right_elbow"))
        _draw_bone_group_row(layout, ("left_wrist", "right_wrist"))
        _draw_bone_group_row(layout, ("left_hand", "right_hand"))
        _draw_bone_group_row(layout, ("left_sleeve", "right_sleeve"))
        _draw_bone_group_row(layout, ("left_hip", "right_hip"))
        _draw_bone_group_row(layout, ("left_knee", "right_knee"))
        _draw_bone_group_row(layout, ("left_ankle", "right_ankle"))
        _draw_bone_group_row(layout, ("left_foot", "right_foot", "feet"))
        _draw_bone_group_row(layout, ("ankles", "roots", "all"))


class TOONANIM_PT_export(ToonAnimPanelBase, Panel):
    bl_label = "Export"
    bl_idname = "TOONANIM_PT_export"
    bl_parent_id = "TOONANIM_PT_models_section"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        settings = context.scene.toon_anim_settings

        layout.prop(settings, "export_phase")
        layout.prop(settings, "export_anim_name")
        layout.prop(settings, "clean_export")
        layout.prop(settings, "convert_export_to_bam")
        rig = _find_tall_toon_control_rig(context)
        legacy_live = (
            rig
            and not _tall_rig_ik_assist_active(rig)
            and _tall_rig_has_live_output_constraints(context)
            and not _tall_rig_bone_mode_pending(context, rig)
        )
        if rig and not legacy_live:
            layout.operator("toon_anim.export_bone_animation", text="Export Toon Animation", icon="EXPORT")
            layout.label(text="Exports the bone keys into split legs/body/head files.", icon="INFO")
        elif rig:
            layout.operator("toon_anim.export_tall_toon_controls", text="Bake + Export Editable IK", icon="EXPORT")
            layout.label(text="The game skeleton is baked temporarily; your IK clip stays editable.", icon="INFO")
        else:
            layout.operator("toon_anim.export_selected_parts", icon="EXPORT")
        layout.separator()
        layout.prop(settings, "clean_cog_export")
        layout.operator("toon_anim.export_cog_animation", icon="ARMATURE_DATA")
        layout.label(text="Cog A/B/C rigs differ; export one clip per imported body.", icon="INFO")


classes = (
    ToonAnimSettings,
    ToonAnimAsset,
    ToonPropAsset,
    ToonCogAsset,
    TOONANIM_UL_assets,
    TOONANIM_UL_animation_assets,
    TOONANIM_UL_prop_assets,
    TOONANIM_UL_cog_animation_assets,
    TOONANIM_OT_scan,
    TOONANIM_OT_import_selected,
    TOONANIM_OT_import_full_model,
    TOONANIM_OT_import_tall_model,
    TOONANIM_OT_import_default_toon,
    TOONANIM_OT_assemble_full_model,
    TOONANIM_OT_import_animation_triplet,
    TOONANIM_OT_load_custom_animation_file,
    TOONANIM_OT_load_custom_animation_set,
    TOONANIM_OT_set_splice_frame,
    TOONANIM_OT_copy_animation_section,
    TOONANIM_OT_paste_animation_section,
    TOONANIM_OT_create_battle_stage,
    TOONANIM_OT_build_battle_prop_preview_scene,
    TOONANIM_OT_build_battle_movie_preview_scene,
    TOONANIM_OT_play_battle_movie_preview_scene,
    TOONANIM_OT_import_battle_prop,
    TOONANIM_OT_snap_battle_prop_to_toon_hand,
    TOONANIM_OT_snap_battle_prop_to_cog_floor,
    TOONANIM_OT_attach_battle_prop_to_toon_hand,
    TOONANIM_OT_play_selected_toon_animation_only,
    TOONANIM_OT_export_battle_prop_anim,
    TOONANIM_OT_import_battle_prop_actor_pair,
    TOONANIM_OT_load_battle_prop_chan,
    TOONANIM_OT_play_battle_prop_chan,
    TOONANIM_OT_make_rotating_prop_part,
    TOONANIM_OT_key_prop_part_spin,
    TOONANIM_OT_import_hand_prop,
    TOONANIM_OT_import_cog_model,
    TOONANIM_OT_load_cog_animation,
    TOONANIM_OT_new_cog_animation,
    TOONANIM_OT_copy_prop_bake_values,
    TOONANIM_OT_paste_prop_bake_values,
    TOONANIM_OT_paste_actor_mod_fit_values,
    TOONANIM_OT_reset_prop_bake_baseline,
    TOONANIM_OT_clear_selected_prop_transform,
    TOONANIM_OT_build_tall_toon_controls,
    TOONANIM_OT_upgrade_tall_toon_controls,
    TOONANIM_OT_convert_tall_toon_stock_animation,
    TOONANIM_OT_return_from_tall_toon_stock_preview,
    TOONANIM_OT_new_tall_toon_control_clip,
    TOONANIM_OT_activate_tall_toon_control_clip,
    TOONANIM_OT_trim_tall_toon_control_clip_after,
    TOONANIM_OT_clear_tall_toon_control_clip_to_current_pose,
    TOONANIM_OT_select_tall_toon_controls,
    TOONANIM_OT_key_tall_toon_controls,
    TOONANIM_OT_reset_tall_toon_controls,
    TOONANIM_OT_bake_tall_toon_controls,
    TOONANIM_OT_resume_tall_toon_controls,
    TOONANIM_OT_export_tall_toon_controls,
    TOONANIM_OT_remove_tall_toon_controls,
    TOONANIM_OT_convert_ik_clip_to_bone_animation,
    TOONANIM_OT_new_tall_bone_animation,
    TOONANIM_OT_start_tall_ik_posing,
    TOONANIM_OT_stop_tall_ik_posing,
    TOONANIM_OT_key_tall_ik_pose,
    TOONANIM_OT_load_animation_as_bones,
    TOONANIM_OT_export_bone_animation,
    TOONANIM_OT_clear_animation,
    TOONANIM_OT_export_selected_parts,
    TOONANIM_OT_export_cog_animation,
    TOONANIM_OT_select_bone_group,
    TOONANIM_PT_panel,
    TOONANIM_PT_setup,
    TOONANIM_PT_help_workflows,
    TOONANIM_PT_models_section,
    TOONANIM_PT_static_gag_props_section,
    TOONANIM_PT_animated_gag_props_section,
    TOONANIM_PT_toon_model,
    TOONANIM_PT_tall_toon_controls,
    TOONANIM_PT_tall_toon_advanced,
    TOONANIM_PT_toon_assets,
    TOONANIM_PT_custom_animation,
    TOONANIM_PT_animation_splicer,
    TOONANIM_PT_hand_props,
    TOONANIM_PT_battle_movie_preview,
    TOONANIM_PT_battle_props,
    TOONANIM_PT_cog_assets,
    TOONANIM_PT_bone_shortcuts,
    TOONANIM_PT_export,
)


# The implementation above is shared by three small, independently enableable
# add-ons.  Only data types and operators are leased here; each frontend owns
# its own panels, tab, and registration lifecycle.  Keeping one shared module
# avoids three copies of the importer/exporter logic while preventing an error
# in one workflow from registering unrelated UI.
FEATURE_TOON_IK = "TOON_IK"
FEATURE_COG = "COG"
FEATURE_PROPS = "PROPS"

_COMMON_CLASSES = (
    ToonAnimSettings,
    ToonAnimAsset,
    ToonPropAsset,
    ToonCogAsset,
)

_FEATURE_CLASSES = {
    FEATURE_TOON_IK: (
        TOONANIM_UL_assets,
        TOONANIM_UL_animation_assets,
        TOONANIM_OT_scan,
        TOONANIM_OT_import_selected,
        TOONANIM_OT_import_full_model,
        TOONANIM_OT_import_tall_model,
        TOONANIM_OT_import_default_toon,
        TOONANIM_OT_assemble_full_model,
        TOONANIM_OT_import_animation_triplet,
        TOONANIM_OT_load_custom_animation_file,
        TOONANIM_OT_load_custom_animation_set,
        TOONANIM_OT_set_splice_frame,
        TOONANIM_OT_copy_animation_section,
        TOONANIM_OT_paste_animation_section,
        TOONANIM_OT_build_tall_toon_controls,
        TOONANIM_OT_upgrade_tall_toon_controls,
        TOONANIM_OT_convert_tall_toon_stock_animation,
        TOONANIM_OT_return_from_tall_toon_stock_preview,
        TOONANIM_OT_new_tall_toon_control_clip,
        TOONANIM_OT_activate_tall_toon_control_clip,
        TOONANIM_OT_trim_tall_toon_control_clip_after,
        TOONANIM_OT_clear_tall_toon_control_clip_to_current_pose,
        TOONANIM_OT_select_tall_toon_controls,
        TOONANIM_OT_key_tall_toon_controls,
        TOONANIM_OT_reset_tall_toon_controls,
        TOONANIM_OT_bake_tall_toon_controls,
        TOONANIM_OT_resume_tall_toon_controls,
        TOONANIM_OT_export_tall_toon_controls,
        TOONANIM_OT_remove_tall_toon_controls,
        TOONANIM_OT_convert_ik_clip_to_bone_animation,
        TOONANIM_OT_new_tall_bone_animation,
        TOONANIM_OT_start_tall_ik_posing,
        TOONANIM_OT_stop_tall_ik_posing,
        TOONANIM_OT_key_tall_ik_pose,
        TOONANIM_OT_load_animation_as_bones,
        TOONANIM_OT_export_bone_animation,
        TOONANIM_OT_clear_animation,
        TOONANIM_OT_export_selected_parts,
        TOONANIM_OT_select_bone_group,
    ),
    FEATURE_COG: (
        TOONANIM_UL_cog_animation_assets,
        TOONANIM_OT_scan,
        TOONANIM_OT_set_splice_frame,
        TOONANIM_OT_copy_animation_section,
        TOONANIM_OT_paste_animation_section,
        TOONANIM_OT_import_cog_model,
        TOONANIM_OT_load_cog_animation,
        TOONANIM_OT_new_cog_animation,
        TOONANIM_OT_export_cog_animation,
    ),
    FEATURE_PROPS: (
        TOONANIM_UL_animation_assets,
        TOONANIM_UL_prop_assets,
        TOONANIM_OT_scan,
        TOONANIM_OT_import_default_toon,
        TOONANIM_OT_create_battle_stage,
        TOONANIM_OT_build_battle_prop_preview_scene,
        TOONANIM_OT_build_battle_movie_preview_scene,
        TOONANIM_OT_play_battle_movie_preview_scene,
        TOONANIM_OT_import_battle_prop,
        TOONANIM_OT_snap_battle_prop_to_toon_hand,
        TOONANIM_OT_snap_battle_prop_to_cog_floor,
        TOONANIM_OT_attach_battle_prop_to_toon_hand,
        TOONANIM_OT_play_selected_toon_animation_only,
        TOONANIM_OT_export_battle_prop_anim,
        TOONANIM_OT_import_battle_prop_actor_pair,
        TOONANIM_OT_load_battle_prop_chan,
        TOONANIM_OT_play_battle_prop_chan,
        TOONANIM_OT_make_rotating_prop_part,
        TOONANIM_OT_key_prop_part_spin,
        TOONANIM_OT_import_hand_prop,
        TOONANIM_OT_copy_prop_bake_values,
        TOONANIM_OT_paste_prop_bake_values,
        TOONANIM_OT_paste_actor_mod_fit_values,
        TOONANIM_OT_reset_prop_bake_baseline,
        TOONANIM_OT_clear_selected_prop_transform,
    ),
}

_LEGACY_PANEL_CLASSES = (
    TOONANIM_PT_panel,
    TOONANIM_PT_setup,
    TOONANIM_PT_help_workflows,
    TOONANIM_PT_models_section,
    TOONANIM_PT_static_gag_props_section,
    TOONANIM_PT_animated_gag_props_section,
    TOONANIM_PT_toon_model,
    TOONANIM_PT_tall_toon_controls,
    TOONANIM_PT_tall_toon_advanced,
    TOONANIM_PT_toon_assets,
    TOONANIM_PT_custom_animation,
    TOONANIM_PT_animation_splicer,
    TOONANIM_PT_hand_props,
    TOONANIM_PT_battle_movie_preview,
    TOONANIM_PT_battle_props,
    TOONANIM_PT_cog_assets,
    TOONANIM_PT_bone_shortcuts,
    TOONANIM_PT_export,
)

_ACTIVE_FEATURES = set()
_FEATURE_REFCOUNTS = {}
_CLASS_FEATURE_USERS = {}
_COMMON_REGISTERED = False
_LEGACY_PANELS_REGISTERED = False


def _unique_classes(classes_to_register):
    seen = set()
    unique = []
    for cls in classes_to_register:
        if cls in seen:
            continue
        seen.add(cls)
        unique.append(cls)
    return tuple(unique)


def _register_scene_properties():
    bpy.types.Scene.toon_anim_settings = bpy.props.PointerProperty(type=ToonAnimSettings)
    bpy.types.Scene.toon_anim_assets = CollectionProperty(type=ToonAnimAsset)
    bpy.types.Scene.toon_anim_asset_index = IntProperty(default=0, update=_on_asset_index_update)
    bpy.types.Scene.toon_prop_assets = CollectionProperty(type=ToonPropAsset)
    bpy.types.Scene.toon_prop_asset_index = IntProperty(default=0)
    bpy.types.Scene.toon_cog_anim_assets = CollectionProperty(type=ToonCogAsset)
    bpy.types.Scene.toon_cog_anim_asset_index = IntProperty(default=0)


def _unregister_scene_properties():
    for name in (
        "toon_cog_anim_asset_index",
        "toon_cog_anim_assets",
        "toon_prop_asset_index",
        "toon_prop_assets",
        "toon_anim_asset_index",
        "toon_anim_assets",
        "toon_anim_settings",
    ):
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)


def _register_common_classes():
    global _COMMON_REGISTERED
    if _COMMON_REGISTERED:
        return
    registered = []
    try:
        for cls in _COMMON_CLASSES:
            bpy.utils.register_class(cls)
            registered.append(cls)
        _register_scene_properties()
    except Exception:
        _unregister_scene_properties()
        for cls in reversed(registered):
            try:
                bpy.utils.unregister_class(cls)
            except Exception:
                pass
        raise
    _COMMON_REGISTERED = True


def _unregister_common_classes():
    global _COMMON_REGISTERED
    if not _COMMON_REGISTERED:
        return
    _unregister_scene_properties()
    for cls in reversed(_COMMON_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
    _COMMON_REGISTERED = False


def register_feature(feature):
    """Register one frontend's operators while sharing common RNA safely."""
    if feature not in _FEATURE_CLASSES:
        raise ValueError("Unknown Toon animation feature: %s" % feature)
    if feature in _ACTIVE_FEATURES:
        _FEATURE_REFCOUNTS[feature] = _FEATURE_REFCOUNTS.get(feature, 1) + 1
        return

    started_common = not _COMMON_REGISTERED
    acquired = []
    try:
        _register_common_classes()
        for cls in _unique_classes(_FEATURE_CLASSES[feature]):
            users = _CLASS_FEATURE_USERS.setdefault(cls, set())
            if not users:
                bpy.utils.register_class(cls)
            users.add(feature)
            acquired.append(cls)
        if feature == FEATURE_TOON_IK:
            _register_keymaps()
            _tall_ik_assist_install_handler()
    except Exception:
        if feature == FEATURE_TOON_IK:
            _unregister_keymaps()
            _tall_ik_assist_remove_handler()
        for cls in reversed(acquired):
            users = _CLASS_FEATURE_USERS.get(cls, set())
            users.discard(feature)
            if not users:
                _CLASS_FEATURE_USERS.pop(cls, None)
                try:
                    bpy.utils.unregister_class(cls)
                except Exception:
                    pass
        if started_common and not _ACTIVE_FEATURES:
            _unregister_common_classes()
        raise
    _ACTIVE_FEATURES.add(feature)
    _FEATURE_REFCOUNTS[feature] = 1


def unregister_feature(feature):
    """Release one frontend without disturbing any other enabled frontend."""
    if feature not in _ACTIVE_FEATURES:
        return
    references = _FEATURE_REFCOUNTS.get(feature, 1)
    if references > 1:
        _FEATURE_REFCOUNTS[feature] = references - 1
        return
    if feature == FEATURE_TOON_IK:
        _unregister_keymaps()
        _tall_ik_assist_remove_handler()
    for cls in reversed(_unique_classes(_FEATURE_CLASSES[feature])):
        users = _CLASS_FEATURE_USERS.get(cls, set())
        users.discard(feature)
        if users:
            continue
        _CLASS_FEATURE_USERS.pop(cls, None)
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
    _ACTIVE_FEATURES.discard(feature)
    _FEATURE_REFCOUNTS.pop(feature, None)
    if not _ACTIVE_FEATURES:
        _unregister_common_classes()


def _keymap_item_uses_combo(keymap_item, key_type, alt, shift, ctrl):
    if not getattr(keymap_item, "active", True):
        return False
    return (
        getattr(keymap_item, "type", None) == key_type
        and getattr(keymap_item, "value", None) == "PRESS"
        and bool(getattr(keymap_item, "alt", False)) == bool(alt)
        and bool(getattr(keymap_item, "shift", False)) == bool(shift)
        and bool(getattr(keymap_item, "ctrl", False)) == bool(ctrl)
        and not bool(getattr(keymap_item, "oskey", False))
    )


def _find_hotkey_conflicts(keyconfigs, keymap_names, key_type, alt, shift, ctrl, operator_id):
    conflicts = []
    checked = set()
    for attr in ("active", "user", "default"):
        keyconfig = getattr(keyconfigs, attr, None)
        if not keyconfig or id(keyconfig) in checked:
            continue
        checked.add(id(keyconfig))
        for keymap_name in keymap_names:
            keymap = keyconfig.keymaps.get(keymap_name)
            if not keymap:
                continue
            for keymap_item in keymap.keymap_items:
                if getattr(keymap_item, "idname", "") == operator_id:
                    continue
                if _keymap_item_uses_combo(keymap_item, key_type, alt, shift, ctrl):
                    conflicts.append("%s: %s" % (keymap.name, keymap_item.name or keymap_item.idname))
    return conflicts


def _remove_addon_keymap_items(keyconfig, operator_id):
    if not keyconfig:
        return
    for keymap in keyconfig.keymaps:
        for keymap_item in list(keymap.keymap_items):
            if getattr(keymap_item, "idname", "") == operator_id:
                try:
                    keymap.keymap_items.remove(keymap_item)
                except Exception:
                    pass


def _register_keymaps():
    keyconfigs = bpy.context.window_manager.keyconfigs
    keyconfig = keyconfigs.addon if keyconfigs else None
    if not keyconfig:
        return

    keymap = keyconfig.keymaps.new(name="Pose", space_type="EMPTY")
    for group, key_type, alt, shift, ctrl in TOON_BONE_SELECT_HOTKEYS:
        keymap_item = keymap.keymap_items.new(
            TOONANIM_OT_select_bone_group.bl_idname,
            key_type,
            "PRESS",
            alt=alt,
            shift=shift,
            ctrl=ctrl,
        )
        keymap_item.properties.selection_group = group
        _ADDON_KEYMAPS.append((keymap, keymap_item))


def _unregister_keymaps():
    for keymap, keymap_item in _ADDON_KEYMAPS:
        try:
            keymap.keymap_items.remove(keymap_item)
        except Exception:
            pass
    _ADDON_KEYMAPS.clear()


def register():
    """Compatibility entry point for the old combined add-on file.

    New installs use the three feature frontends.  Keeping this lease-based
    entry point makes an old .blend/setup coexist safely during migration.
    """
    global _LEGACY_PANELS_REGISTERED
    if _LEGACY_PANELS_REGISTERED:
        return
    activated = []
    registered_panels = []
    try:
        for feature in (FEATURE_TOON_IK, FEATURE_COG, FEATURE_PROPS):
            register_feature(feature)
            activated.append(feature)
        for cls in _LEGACY_PANEL_CLASSES:
            bpy.utils.register_class(cls)
            registered_panels.append(cls)
    except Exception:
        for cls in reversed(registered_panels):
            try:
                bpy.utils.unregister_class(cls)
            except Exception:
                pass
        for feature in reversed(activated):
            unregister_feature(feature)
        raise
    _LEGACY_PANELS_REGISTERED = True


def unregister():
    global _LEGACY_PANELS_REGISTERED
    if not _LEGACY_PANELS_REGISTERED:
        return
    for cls in reversed(_LEGACY_PANEL_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
    for feature in (FEATURE_PROPS, FEATURE_COG, FEATURE_TOON_IK):
        unregister_feature(feature)
    _LEGACY_PANELS_REGISTERED = False


if __name__ == "__main__":
    register()
