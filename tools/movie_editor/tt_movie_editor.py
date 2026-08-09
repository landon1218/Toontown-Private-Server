#!/usr/bin/env python3
"""
Toontown Battle Movie Editor

Standalone helper for editing Toontown battle movie Python files without touching
Panda3D at editor runtime.  It is intentionally data-oriented:

* Edit top-level literal constants inside toontown/battle/Movie*.py files.
  This is the safest way to tune authored movie values like animation names,
  prop names, FPS, frame markers, damage frames, sound file names, and path
  tables.
* Edit the prop registry in toontown/battle/BattleProps.py.
* Generate a simple data-driven gag movie module and optionally wire it into
  toontown/battle/Movie.py for tracks such as MAGIC, HAMMER, or BOOM.

Run from anywhere:
    python tools/movie_editor/tt_movie_editor.py

Then select the root folder that contains the `toontown` package.
"""

from __future__ import annotations

import ast
import json
import os
import pprint
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk
except Exception as exc:  # pragma: no cover - GUI import guard for headless tools
    print("Tkinter is required to run the editor GUI.")
    raise


SPEC_BEGIN = "# TT_MOVIE_EDITOR_SPEC_BEGIN"
SPEC_END = "# TT_MOVIE_EDITOR_SPEC_END"
DEFAULT_GAG_LEVEL_COUNT = 9
DEFAULT_NEW_GAG_LEVEL_INDEXES = (3, 5)
DEFAULT_PLACEHOLDER_GAG_TRACK = "THROW"
DEFAULT_PLACEHOLDER_GAG_LEVEL = 0
GAG_BATTLE_REGISTRY_RELATIVE_PATH = Path("toontown") / "toonbase" / "gag_battle_registry.json"
GAG_REGISTRY_LEVEL_KEYS = (
    "skill", "prop", "icon", "accuracy", "damage", "target", "max_targets", "placeholder",
)

GAG_REGISTRY_MOVIE_KEYS = (
    "toon_anim", "static_prop", "animated_prop", "prop_anim", "release_prop_to_world",
    "fps", "prop_spawn_frame", "prop_swap_frame", "prop_despawn_frame", "damage_frame",
    "pre_sound", "launch_sound", "impact_sound", "miss_sound",
    "pre_sound_frame", "launch_sound_frame", "impact_sound_frame", "miss_sound_frame",
    "pre_sound_duration", "launch_sound_duration", "impact_sound_duration", "miss_sound_duration",
    "fx", "hit_react_anim",
    "camera", "behavior", "approach_time", "return_time", "return_delay",
    "approach_distance", "toon_anim_paths", "toon_anim_lods", "flight_target",
    "damage_at_prop_anim_end", "code_throw_to_suit_feet", "throw_duration",
    "hand_pos", "hand_hpr", "hand_scale", "battle_pos", "battle_hpr", "battle_scale",
    "prop_scale", "pie_name", "anim_name", "animation_fps", "animation_frames",
    "pre_animation_hold", "button_to_prop_delay", "grow_duration", "shrink_duration",
    "fx_start_after_animation", "fx_stop_before_animation_end",
    "water_particles_per_emitter", "sound_level", "splash_scale",
    "appear_sfx", "attack_sfx", "impact_sfx", "miss_sfx",
    "appear_start", "attack_start", "react_after_sfx", "sfx_duration",
    "instr_max", "instr_stretch",
    "drop_shadow_scale", "drop_shadow_scale_single", "drop_shadow_scale_group",
    "drop_shadow_x_offset", "drop_shadow_y_offset", "drop_shadow_z_offset",
    "drop_shadow_lured_y_offset", "drop_shadow_miss_y_offset",
    "drop_object_x_offset", "drop_object_y_offset", "drop_object_z_offset",
    "drop_h_rotate", "drop_centered_prop",
)

OPTIONAL_NUMBER_KEYS = (
    "throw_duration", "hand_scale", "battle_scale", "prop_scale",
    "animation_fps", "animation_frames", "pre_animation_hold",
    "button_to_prop_delay", "grow_duration", "shrink_duration",
    "fx_start_after_animation", "fx_stop_before_animation_end",
    "water_particles_per_emitter", "sound_level", "splash_scale",
    "pre_sound_duration", "launch_sound_duration", "impact_sound_duration", "miss_sound_duration",
    "appear_start", "attack_start", "react_after_sfx", "sfx_duration",
    "drop_shadow_scale", "drop_shadow_scale_single", "drop_shadow_scale_group",
    "drop_shadow_x_offset", "drop_shadow_y_offset", "drop_shadow_z_offset",
    "drop_shadow_lured_y_offset", "drop_shadow_miss_y_offset",
    "drop_object_x_offset", "drop_object_y_offset", "drop_object_z_offset",
    "drop_h_rotate",
)

VECTOR_LEVEL_KEYS = ("hand_pos", "hand_hpr", "battle_pos", "battle_hpr", "instr_max", "instr_stretch")
TARGET_CHOICES = ["single", "group"]
FLIGHT_TARGET_CHOICES = ["(none)", "suit_feet", "suit_center", "suit_head", "battle"]

# Keys the editor manages internally on a level dict. They never sync to the
# registry and never appear inside generated Movie*.py specs.
EDITOR_INTERNAL_LEVEL_KEYS = ("_deleted_movie_keys",)

# Alias keys read by stock/custom movie code. The editor's normal sound/prop
# fields are the master copy: loading maps the alias into the editor field, and
# saving writes the edited value back to the alias so runtime code sees edits.
MOVIE_ALIAS_KEYS = (
    "appear_sfx", "attack_sfx", "impact_sfx", "miss_sfx",
    "appear_start", "attack_start", "sfx_duration",
    "anim_name", "pie_name",
)


@dataclass
class ConstantAssignment:
    name: str
    value_source: str
    lineno: int
    end_lineno: int


@dataclass
class PropEntry:
    phase: object
    key: str
    model: str
    anim: str = ""

    @classmethod
    def from_tuple(cls, value: Sequence[object]) -> "PropEntry":
        phase = value[0] if len(value) > 0 else 5
        key = str(value[1]) if len(value) > 1 else ""
        model = str(value[2]) if len(value) > 2 else ""
        anim = str(value[3]) if len(value) > 3 else ""
        return cls(phase=phase, key=key, model=model, anim=anim)

    def to_tuple(self) -> Tuple[object, ...]:
        if self.anim:
            return (self.phase, self.key, self.model, self.anim)
        return (self.phase, self.key, self.model)


@dataclass
class SourceReference:
    ref_id: str
    kind: str
    value: str
    lineno: int
    col_offset: int
    end_lineno: int
    end_col_offset: int
    function_name: str = ""
    constant_name: str = ""
    item_label: str = ""
    context: str = ""


DEFAULT_LEVEL_SPEC = {
    # Registry-facing gag info. These control the inventory entry, targeting,
    # damage text/help data, and battle table overrides when synced to
    # gag_battle_registry.json.
    "skill": 0,
    "prop": "",
    "icon": "",
    "accuracy": 75,
    "damage": [0, 0],
    "target": "single",
    "max_targets": 0,
    "placeholder": 0,

    # Movie-facing values used by generated Movie*.py modules and by stock
    # movies that read registry movie overrides.
    "toon_anim": "throw",
    "static_prop": "",
    "animated_prop": "",
    "prop_anim": "",
    "release_prop_to_world": 0,
    "fps": 24.0,
    "prop_spawn_frame": 1,
    "prop_swap_frame": 0,
    "prop_despawn_frame": 72,
    "damage_frame": 36,
    "pre_sound": "",
    "launch_sound": "",
    "impact_sound": "",
    "miss_sound": "",
    # Exact sound start frames.  These are separate from damage/prop frames so
    # every sound cue can be moved without also moving the gag hit or prop.
    "pre_sound_frame": 1,
    "launch_sound_frame": 1,
    "impact_sound_frame": 36,
    "miss_sound_frame": 36,
    # Optional per-cue durations in seconds.  Leave blank/0 to let the sound
    # play naturally, except generated pre-sounds keep their old loop-to-hit
    # behavior unless a duration is supplied.
    "pre_sound_duration": "",
    "launch_sound_duration": "",
    "impact_sound_duration": "",
    "miss_sound_duration": "",
    "fx": [],
    "hit_react_anim": "pie-small-react",
    "camera": "throw",
    "behavior": "standard",
    "approach_time": 0.0,
    "return_time": 0.0,
    "return_delay": 0.0,
    "approach_distance": 5.5,
    "flight_target": "",
    "damage_at_prop_anim_end": 0,
    "code_throw_to_suit_feet": 0,
}


DEFAULT_MOVIE_SPEC = {
    "display_name": "New Gag Movie",
    "track_constant": "MAGIC",
    "function_name": "doMagics",
    "toon_delay": 0.5,
    "suit_delay": 1.0,
    "levels": [dict(DEFAULT_LEVEL_SPEC, static_prop="", animated_prop="") for _ in range(DEFAULT_GAG_LEVEL_COUNT)],
}


EMPTY_CHOICE = "(none)"

TRACK_PRESETS = {
    "HEAL": ("MovieHeal", "doHeals"),
    "TRAP": ("MovieTrap", "doTraps"),
    "LURE": ("MovieLure", "doLures"),
    "SOUND": ("MovieSound", "doSounds"),
    "THROW": ("MovieThrow", "doThrows"),
    "SQUIRT": ("MovieSquirt", "doSquirts"),
    "DROP": ("MovieDrop", "doDrops"),
    "FIRE": ("MovieFire", "doFires"),
    "HAMMER": ("MovieHammer", "doHammers"),
    "MAGIC": ("MovieMagic", "doMagics"),
    "BOOM": ("MovieBoom", "doBooms"),
}

DEFAULT_TRACK_CHOICES = [
    "HEAL", "TRAP", "LURE", "SOUND", "THROW", "SQUIRT", "DROP",
    "HAMMER", "MAGIC", "BOOM", "FIRE",
]

CAMERA_CHOICES = ["throw", "sound", "squirt", "drop", "hammer", "lure-side", "boom-wide"]
BEHAVIOR_CHOICES = ["standard", "hammer_melee"]
FX_PARENT_CHOICES = ["animated_prop", "static_prop", "toon", "suit", "battle"]

PREVIEW_SCRIPT_NAME = "tt_movie_preview.py"

PREVIEW_COG_CHOICES = [
    "ds", "f", "p", "ym", "mm", "hh", "cr", "tbc",
    "bf", "b", "dt", "ac", "bs", "sd", "le", "bw",
    "sc", "pp", "tw", "bc", "nc", "mb", "ls", "rb",
    "cc", "tm", "nd", "gh", "ms", "tf", "m", "mh",
]

KNOWN_TOON_ANIMS = [
    "throw", "squirt", "water-gun", "hold-bottle", "firehose", "drop", "press-button",
    "pushbutton", "battlecast", "hold-magnet", "hypnotize", "toss", "spit",
    "tickle", "smooch", "happy-dance", "sprinkle-dust", "juggle", "climb",
    "walk", "wave", "duck",
    "sidestep-left", "sidestep-right", "slip-forward", "sound", "victory", "neutral",
    "firecracker_use", "hammer_swing", "hammer_throw", "wand-cast", "magician-cast",
]

KNOWN_HIT_REACT_ANIMS = [
    "pie-small-react", "pie-small-dodge", "squirt-small-react", "squirt-large-react",
    "drop-react", "flatten", "flail", "neutral",
]

SOUND_EXTENSIONS = (".ogg", ".mp3", ".wav", ".aif", ".aiff")
MODEL_EXTENSIONS = (".bam", ".egg")
SOURCE_REF_KINDS = [
    "All",
    "Animation",
    "Prop",
    "Sound",
    "FX / Particle",
    "Model / Path",
    "Camera",
    "Number / Timing",
    "Text / Other",
]

# The movie builder is intentionally locked to the user's current Toon workflow:
# long body + long legs only.  Custom Toon gag animations are expected to be
# exported as split-part BAMs under resources/phase_5/models/char using names
# such as legs_bentwand_cast.bam, body_bentwand_cast.bam, and
# head_bentwand_cast.bam.  A few older long-Toon prefixes are accepted too so
# existing Hammer/Boom exports keep showing up in the dropdowns.
TOON_PART_PREFIXES = {
    "legs": (
        "legs_",
        "long_legs_",
        "large_legs_",
        "tt_large_legs_shorts_",
    ),
    "torso": (
        "body_",
        "torso_",
        "long_body_",
        "long_torso_",
        "large_body_",
        "large_torso_",
        "tt_large_body_shorts_",
        "tt_large_torso_shorts_",
    ),
    "head": (
        "head_",
        "long_head_",
        "large_head_",
        "tt_large_head_shorts_",
    ),
}

STOCK_TRACK_ORDER = (
    "HEAL", "TRAP", "LURE", "SOUND", "THROW", "SQUIRT", "DROP", "HAMMER", "MAGIC", "BOOM",
)

DEFAULT_PROJECT_ROOT_CANDIDATES = (
    r"B:\open-toontown-develop",
)
RESOURCE_SCAN_SKIP_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", ".toon_anim_cache",
}


STOCK_AV_PROPS = (
    ("feather", "bullhorn", "lipstick", "bamboocane", "pixiedust", "baton", "baton"),
    ("banana", "rake", "marbles", "quicksand", "trapdoor", "tnt", "traintrack"),
    ("1dollar", "smmagnet", "5dollar", "bigmagnet", "10dollar", "hypnogogs", "hypnogogs"),
    ("bikehorn", "whistle", "bugle", "aoogah", "elephant", "foghorn", "singing"),
    ("cupcake", "fruitpieslice", "creampieslice", "fruitpie", "creampie", "cake", "cake"),
    ("flower", "waterglass", "waterballoon", "bottle", "firehose", "stormcloud", "stormcloud"),
    ("flowerpot", "sandbag", "anvil", "weight", "safe", "piano", "piano"),
    ("toysqueakhammer", "woodenmallet", "cheesehammer", "sledgehammer", "hammer5", "hammer6", "hammer7"),
    ("bentwand", "cardsqueeze", "smokebombs", "rabbitinhat", "trickmirror", "vanishingbox", "grandfinale"),
    ("bottlerocket", "shakensoda", "gascan", "explodingpresent", "doublebarrelshotgun", "tntstick", "starspangledbanner"),
)

THROW_PROPS = (
    "tart", "fruitpie-slice", "creampie-slice", "fruitpie", "creampie", "birthday-cake", "wedding-cake",
)

HAMMER_PROPS = (
    "toy-squeak-hammer", "wooden-mallet", "cheese-hammer", "toy-squeak-hammer",
    "toy-squeak-hammer", "toy-squeak-hammer", "toy-squeak-hammer",
)

AV_PROP_TO_EDITOR_PROP = {
    "bullhorn": "megaphone",
    "bamboocane": "cane",
    "pixiedust": "glow",
    "baton": "cubes",
    "smmagnet": "small-magnet",
    "bigmagnet": "big-magnet",
    "hypnogogs": "hypno-goggles",
    "foghorn": "fog_horn",
    "cupcake": "tart",
    "fruitpieslice": "fruitpie-slice",
    "creampieslice": "creampie-slice",
    "cake": "birthday-cake",
    "flower": "squirting-flower",
    "waterglass": "glass",
    "waterballoon": "water-gun",
    "toysqueakhammer": "toy-squeak-hammer",
    "woodenmallet": "wooden-mallet",
    "cheesehammer": "cheese-hammer",
    "sledgehammer": "sledge-hammer",
    "starhammer": "star-hammer",
    "bottlerocket": "bottlerocket-static",
}

TRACK_DEFAULT_CAMERA = {
    "SOUND": "sound",
    "SQUIRT": "squirt",
    "DROP": "drop",
    "TRAP": "drop",
    "LURE": "lure-side",
    "HAMMER": "hammer",
    "BOOM": "boom-wide",
    "FIRE": "drop",
}

TRACK_DEFAULT_TOON_ANIMS = {
    "HEAL": ("tickle", "sound", "smooch", "happy-dance", "sprinkle-dust", "juggle", "jump"),
    "TRAP": ("toss", "toss", "toss", "pushbutton", "pushbutton", "toss", "pushbutton"),
    "LURE": ("battlecast", "hold-magnet", "battlecast", "hold-magnet", "battlecast", "hypnotize", "pushbutton"),
    "SOUND": "sound",
    "THROW": "throw",
    "SQUIRT": ("pushbutton", "spit", "water-gun", "hold-bottle", "firehose", "pushbutton", "pushbutton"),
    "DROP": "pushbutton",
    "FIRE": "pushbutton",
    "HAMMER": "hammer-use",
    "MAGIC": "wand-cast",
    "BOOM": "firecracker_use",
}

TRAP_SOUND_PRESETS = (
    {"launch_sound": "TL_banana.ogg"},
    {"launch_sound": "TL_rake_throw_only.ogg"},
    {"launch_sound": "TL_marbles.ogg"},
    {"pre_sound": "AA_drop_trigger_box.ogg", "impact_sound": "TL_quicksand.ogg"},
    {"pre_sound": "AA_drop_trigger_box.ogg", "impact_sound": "TL_trap_door.ogg"},
    {"launch_sound": "TL_dynamite.ogg"},
    {"pre_sound": "AA_drop_trigger_box.ogg", "impact_sound": "TL_train_track_appear.ogg"},
)


def _candidate_path_from_text(value: str) -> Optional[Path]:
    value = (value or "").strip().strip('"')
    if not value:
        return None
    try:
        return Path(os.path.expandvars(os.path.expanduser(value)))
    except Exception:
        return None


def normalize_project_root_candidate(path: Optional[Path]) -> Optional[Path]:
    """Accept either the project root or its resources folder."""
    if path is None:
        return None
    try:
        path = path.resolve()
    except Exception:
        pass
    candidates = [path]
    try:
        if path.name.lower() == "resources":
            candidates.append(path.parent)
    except Exception:
        pass
    for candidate in candidates:
        if (candidate / "toontown" / "battle").is_dir():
            return candidate
    return None


def _walk_parent_candidates(path: Path) -> List[Path]:
    candidates = []
    try:
        resolved = path.resolve()
    except Exception:
        resolved = path
    candidates.append(resolved)
    candidates.extend(resolved.parents)
    return candidates


def find_default_project_root() -> str:
    """Find the user's Toontown project root without requiring a browse step."""
    raw_candidates: List[Path] = []
    for env_name in ("TOONTOWN_PROJECT_ROOT", "TOONTOWN_RESOURCES_ROOT", "TT_PROJECT_ROOT", "TT_RESOURCES"):
        candidate = _candidate_path_from_text(os.environ.get(env_name, ""))
        if candidate is not None:
            raw_candidates.append(candidate)
    for text in DEFAULT_PROJECT_ROOT_CANDIDATES:
        candidate = _candidate_path_from_text(text)
        if candidate is not None:
            raw_candidates.append(candidate)
    raw_candidates.extend(_walk_parent_candidates(Path(__file__)))
    raw_candidates.extend(_walk_parent_candidates(Path.cwd()))

    seen = set()
    for candidate in raw_candidates:
        key = str(candidate).lower()
        if key in seen:
            continue
        seen.add(key)
        root = normalize_project_root_candidate(candidate)
        if root is not None:
            return str(root)
    return ""


def sorted_unique(values: Sequence[str]) -> List[str]:
    clean = {str(value).strip() for value in values if str(value).strip()}
    return sorted(clean, key=lambda item: item.lower())


def clone_default_movie_spec() -> dict:
    return json.loads(json.dumps(DEFAULT_MOVIE_SPEC))


def choice_to_value(value: str) -> str:
    value = (value or "").strip()
    return "" if value == EMPTY_CHOICE else value


def value_to_choice(value: str) -> str:
    value = (value or "").strip()
    return value or EMPTY_CHOICE


def derive_movie_names(track_constant: str) -> Tuple[str, str]:
    track = re.sub(r"[^A-Za-z0-9_]", "", (track_constant or "MAGIC").strip().upper()) or "MAGIC"
    if track in TRACK_PRESETS:
        return TRACK_PRESETS[track]
    title = "".join(part.capitalize() for part in track.lower().split("_") if part)
    if not title:
        title = "Custom"
    return (f"Movie{title}", f"do{title}s")


def gag_registry_path(root: Path) -> Path:
    return root / GAG_BATTLE_REGISTRY_RELATIVE_PATH


def load_gag_battle_registry(root: Optional[Path]) -> dict:
    if root is None:
        return {}
    path = gag_registry_path(root)
    if not path.exists():
        return {}
    try:
        data = json.loads(read_text(path))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def save_gag_battle_registry(root: Path, registry: dict) -> Path:
    path = gag_registry_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup_file(path)
    write_text(path, json.dumps(registry, indent=2, sort_keys=True) + "\n")
    return path


def registry_tracks(root: Optional[Path]) -> Dict[str, object]:
    registry = load_gag_battle_registry(root)
    tracks = registry.get("tracks", {})
    return tracks if isinstance(tracks, dict) else {}


def registry_track_choices(root: Optional[Path]) -> List[str]:
    return sorted_unique([str(name).upper() for name in registry_tracks(root).keys()])


def registry_level_count(root: Optional[Path]) -> Optional[int]:
    registry = load_gag_battle_registry(root)
    try:
        count = int(registry.get("level_count"))
        return count if count > 0 else None
    except Exception:
        pass
    counts = []
    for track in registry_tracks(root).values():
        levels = track.get("levels") if isinstance(track, dict) else None
        if isinstance(levels, list):
            counts.append(len(levels))
    return max(counts) if counts else None


def registry_new_gag_level_indexes(root: Optional[Path]) -> Optional[Tuple[int, ...]]:
    registry = load_gag_battle_registry(root)
    raw_indexes = registry.get("inserted_level_indexes")
    if not isinstance(raw_indexes, (list, tuple)):
        return None
    try:
        return tuple(sorted(int(index) for index in raw_indexes))
    except Exception:
        return None


def registry_placeholder_gag(root: Optional[Path]) -> Optional[Tuple[str, int]]:
    registry = load_gag_battle_registry(root)
    placeholder = registry.get("placeholder")
    if not isinstance(placeholder, dict):
        return None
    track = str(placeholder.get("track") or DEFAULT_PLACEHOLDER_GAG_TRACK).strip().upper() or DEFAULT_PLACEHOLDER_GAG_TRACK
    try:
        level = int(placeholder.get("level", DEFAULT_PLACEHOLDER_GAG_LEVEL))
    except Exception:
        level = DEFAULT_PLACEHOLDER_GAG_LEVEL
    return (track, level)


def registry_level_data(root: Optional[Path], track: str, level_index: int) -> dict:
    track_data = registry_tracks(root).get((track or "").upper())
    if not isinstance(track_data, dict):
        return {}
    levels = track_data.get("levels")
    if not isinstance(levels, list):
        return {}
    try:
        level_index = int(level_index)
    except Exception:
        level_index = 0
    if 0 <= level_index < len(levels) and isinstance(levels[level_index], dict):
        return levels[level_index]
    return {}


def sync_level_spec_to_registry_level(level_data: dict, level_spec: dict) -> dict:
    """Copy one flattened editor level into registry level/movie blocks."""
    if not isinstance(level_data, dict):
        level_data = {}
    if not isinstance(level_spec, dict):
        return level_data

    for key in GAG_REGISTRY_LEVEL_KEYS:
        if key not in level_spec:
            continue
        value = level_spec.get(key)
        if key in ("prop", "icon", "target") and str(value or "").strip() == "":
            continue
        if key == "max_targets":
            try:
                value = int(float(value))
            except Exception:
                value = 0
            if value <= 0:
                level_data.pop(key, None)
                continue
        if key == "damage":
            if not isinstance(value, (list, tuple)) or len(value) == 0:
                continue
            value = [int(float(value[0])), int(float(value[1] if len(value) > 1 else value[0]))]
        level_data[key] = json.loads(json.dumps(value))

    movie_data = level_data.setdefault("movie", {})
    for key in GAG_REGISTRY_MOVIE_KEYS:
        if key in level_spec:
            value = level_spec[key]
            if key in ("hand_pos", "hand_hpr", "battle_pos", "battle_hpr", "instr_max", "instr_stretch"):
                if not isinstance(value, (list, tuple)) or len(value) < 3:
                    continue
            movie_data[key] = json.loads(json.dumps(value))

    # Custom movie code reads bespoke spec keys (hearts_radius,
    # match_spawn_frame, rainbow_scale, cog_fire_effect, ...). Pass every extra
    # level key straight through to the movie block so those knobs stay
    # editable instead of being silently dropped by the whitelist above.
    known_keys = set(GAG_REGISTRY_LEVEL_KEYS) | set(GAG_REGISTRY_MOVIE_KEYS) | set(EDITOR_INTERNAL_LEVEL_KEYS)
    known_keys.add("movie")
    for key, value in level_spec.items():
        if key in known_keys:
            continue
        try:
            movie_data[key] = json.loads(json.dumps(value))
        except Exception:
            continue

    # Keys deleted through the editor's custom-key table are tombstoned on the
    # level; remove them from the registry movie block on sync.
    for key in level_spec.get("_deleted_movie_keys", []) or []:
        if key not in level_spec:
            movie_data.pop(key, None)

    if not movie_data:
        level_data.pop("movie", None)
    return level_data


def sync_movie_spec_to_battle_registry(root: Path, spec: dict) -> Path:
    registry = load_gag_battle_registry(root)
    if not registry:
        registry = {
            "schema": 1,
            "description": "Editable gag battle balance registry.",
            "level_count": source_gag_level_count(root),
            "inserted_level_indexes": list(source_new_gag_level_indexes(root)),
            "placeholder": {"track": DEFAULT_PLACEHOLDER_GAG_TRACK, "level": DEFAULT_PLACEHOLDER_GAG_LEVEL},
            "tracks": {},
        }
    tracks = registry.setdefault("tracks", {})
    track = str(spec.get("track_constant") or "MAGIC").strip().upper() or "MAGIC"
    module, function = derive_movie_names(track)
    track_data = tracks.setdefault(track, {})
    track_data.setdefault("movie_module", module)
    track_data.setdefault("movie_function", spec.get("function_name") or function)
    track_data.setdefault("role", "custom gag")
    levels = track_data.setdefault("levels", [])
    spec_levels = spec.get("levels") if isinstance(spec.get("levels"), list) else []
    while len(levels) < len(spec_levels):
        levels.append({})
    for index, level_spec in enumerate(spec_levels):
        if not isinstance(level_spec, dict):
            continue
        level_data = levels[index] if isinstance(levels[index], dict) else {}
        levels[index] = sync_level_spec_to_registry_level(level_data, level_spec)
    registry["level_count"] = max(int(registry.get("level_count", 0) or 0), len(levels), source_gag_level_count(root))
    return save_gag_battle_registry(root, registry)


def scan_track_choices(root: Path) -> List[str]:
    choices = list(DEFAULT_TRACK_CHOICES)
    choices.extend(registry_track_choices(root))
    movie_path = battle_dir(root) / "Movie.py"
    if movie_path.exists():
        source = read_text(movie_path)
        choices.extend(re.findall(r"__findToonAttack\(([A-Z][A-Z0-9_]*)\)", source))
    battle_base = battle_dir(root) / "BattleBase.py"
    if battle_base.exists():
        try:
            tree = ast.parse(read_text(battle_base))
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and re.match(r"^[A-Z][A-Z0-9_]*$", target.id):
                            if target.id in TRACK_PRESETS or target.id in ("SOS", "NPCSOS", "PETSOS"):
                                choices.append(target.id)
        except Exception:
            pass
    return sorted_unique(choices)


def battle_camera_views_path(root: Path) -> Path:
    return root / "toontown" / "toonbase" / "battle_camera_views.json"


def scan_camera_view_choices(root: Path) -> List[str]:
    """Stock camera styles plus custom view names from battle_camera_views.json
    (authored with tt_battle_view_picker.py)."""
    choices = list(CAMERA_CHOICES)
    try:
        data = json.loads(read_text(battle_camera_views_path(root)))
        views = data.get("views", {}) if isinstance(data, dict) else {}
        if isinstance(views, dict):
            choices.extend(str(name) for name in views.keys())
    except Exception:
        pass
    return list(CAMERA_CHOICES) + sorted_unique([name for name in choices if name not in CAMERA_CHOICES])


def scan_spec_key_choices(root: Path) -> List[str]:
    """Every known movie spec key for the custom-key editor suggestions:
    the editor whitelist, keys already stored in registry movie blocks, and
    bespoke keys that Movie*.py code reads out of a spec dict."""
    keys = set(GAG_REGISTRY_MOVIE_KEYS)
    for track_data in registry_tracks(root).values():
        levels = track_data.get("levels") if isinstance(track_data, dict) else None
        if not isinstance(levels, list):
            continue
        for level in levels:
            movie_data = level.get("movie") if isinstance(level, dict) else None
            if isinstance(movie_data, dict):
                keys.update(str(key) for key in movie_data.keys())
    # Matches helper reads such as _frameTime(spec, 'match_spawn_frame', ...),
    # _specFloat(spec, 'hearts_radius', ...), and spec.get('cog_fire_effect').
    spec_read = re.compile(
        r"\(\s*spec\s*,\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]"
        r"|spec\.get\(\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]"
    )
    try:
        for path in battle_dir(root).glob("Movie*.py"):
            try:
                source = read_text(path)
            except Exception:
                continue
            for match in spec_read.finditer(source):
                keys.add(match.group(1) or match.group(2))
    except Exception:
        pass
    keys.difference_update(EDITOR_INTERNAL_LEVEL_KEYS)
    return sorted_unique(keys)


_RESOURCE_INDEX_CACHE: Dict[str, dict] = {}
_CHOICE_CACHE_BY_ROOT: Dict[str, Dict[str, object]] = {}


def clear_movie_editor_scan_cache(root: Optional[Path] = None) -> None:
    if root is None:
        _RESOURCE_INDEX_CACHE.clear()
        _CHOICE_CACHE_BY_ROOT.clear()
        return
    try:
        key = str(root.resolve()).lower()
    except Exception:
        key = str(root).lower()
    _RESOURCE_INDEX_CACHE.pop(key, None)
    _CHOICE_CACHE_BY_ROOT.pop(key, None)


def _empty_resource_index() -> dict:
    return {
        "models": {"props": [], "char": []},
        "sounds": [],
        "ptfs": [],
        "map_stems": [],
    }


def _should_skip_resource_dir(name: str) -> bool:
    lower = name.lower()
    return lower in RESOURCE_SCAN_SKIP_DIRS or lower.endswith(".movie_editor_backup")


def build_resource_index(root: Path, force: bool = False) -> dict:
    """Scan resources once and reuse the result across all dropdown builders.

    The old editor walked resources separately for props, char animations,
    sounds, FX, and model paths. On a full Toontown resources folder that made
    startup feel much slower than it needed to. This pass collects the file
    classes the editor actually needs in one os.walk.
    """
    try:
        root_key = str(root.resolve()).lower()
    except Exception:
        root_key = str(root).lower()
    if not force and root_key in _RESOURCE_INDEX_CACHE:
        return _RESOURCE_INDEX_CACHE[root_key]

    index = _empty_resource_index()
    resources = root / "resources"
    if not resources.exists():
        _RESOURCE_INDEX_CACHE[root_key] = index
        return index

    for current_dir, dirnames, filenames in os.walk(str(resources)):
        dirnames[:] = [name for name in dirnames if not _should_skip_resource_dir(name)]
        current_path = Path(current_dir)
        current_parts = tuple(part.lower() for part in current_path.parts)
        in_models = "models" in current_parts
        in_audio_sfx = "audio" in current_parts and "sfx" in current_parts
        for filename in filenames:
            suffix = Path(filename).suffix.lower()
            file_path = current_path / filename
            if suffix in MODEL_EXTENSIONS and in_models:
                if "props" in current_parts:
                    index["models"]["props"].append(file_path)
                elif "char" in current_parts:
                    index["models"]["char"].append(file_path)
            elif suffix in SOUND_EXTENSIONS and in_audio_sfx:
                index["sounds"].append(filename)
            elif suffix == ".ptf":
                stem = Path(filename).stem
                index["ptfs"].append(stem)
                index["ptfs"].append(filename)
            elif suffix in (".png", ".jpg", ".jpeg", ".rgb", ".rgba") and "maps" in current_parts:
                index["map_stems"].append(Path(filename).stem)

    index["map_stems"] = sorted_unique(index.get("map_stems", []))
    for kind in ("props", "char"):
        index["models"][kind] = sorted(index["models"][kind], key=lambda item: item.as_posix().lower())
    index["sounds"] = sorted_unique(index["sounds"])
    index["ptfs"] = sorted_unique(index["ptfs"])
    _RESOURCE_INDEX_CACHE[root_key] = index
    return index


def _parts_lower(path: Path) -> Tuple[str, ...]:
    return tuple(str(part).lower() for part in path.parts)


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except Exception:
        return False


def _phase_from_resource_path(file_path: Path) -> object:
    for part in file_path.parts:
        lower = str(part).lower()
        if lower.startswith("phase_"):
            raw = lower.split("phase_", 1)[1]
            try:
                value = float(raw)
                return int(value) if value.is_integer() else value
            except Exception:
                return raw
    return 5


def _model_path_from_file(root: Path, file_path: Path) -> str:
    """Return Panda model-path-relative path for resources/phase_*/... files."""
    file_path = file_path.resolve()
    resources = (root / "resources").resolve()
    if _is_relative_to(file_path, resources):
        return file_path.relative_to(resources).as_posix()
    try:
        return file_path.relative_to(root.resolve()).as_posix()
    except Exception:
        return file_path.as_posix()


def _iter_model_files(root: Path, model_kind: str) -> List[Path]:
    """Find BAM/EGG files under resources/*/models/<model_kind> using the shared index."""
    index = build_resource_index(root)
    files = index.get("models", {}).get(model_kind.lower(), [])
    return list(files)


def _split_custom_toon_anim_stem(stem: str) -> Optional[Tuple[str, str]]:
    lower = stem.lower()
    for part_name, prefixes in TOON_PART_PREFIXES.items():
        for prefix in prefixes:
            if lower.startswith(prefix):
                suffix = stem[len(prefix):].strip("_-")
                if suffix:
                    return part_name, suffix
    return None


def scan_custom_toon_animation_assets(root: Path) -> Dict[str, Dict[str, List[str]]]:
    """Return long-body/long-leg split Toon animation groups.

    Example file set:
      resources/phase_5/models/char/legs_bentwand_cast.bam
      resources/phase_5/models/char/body_bentwand_cast.bam
      resources/phase_5/models/char/head_bentwand_cast.bam

    becomes:
      {'bentwand_cast': {'legs': [...], 'torso': [...], 'head': [...]}}
    """
    grouped: Dict[str, Dict[str, List[str]]] = {}
    for file_path in _iter_model_files(root, "char"):
        split = _split_custom_toon_anim_stem(file_path.stem)
        if not split:
            continue
        part_name, anim_name = split
        grouped.setdefault(anim_name, {}).setdefault(part_name, []).append(_model_path_from_file(root, file_path))

    complete: Dict[str, Dict[str, List[str]]] = {}
    for anim_name, part_paths in grouped.items():
        # Long-bodied/long-legged Toons need at least torso/body and legs.
        if "torso" not in part_paths or "legs" not in part_paths:
            continue
        ordered: Dict[str, List[str]] = {}
        for part_name in ("torso", "legs", "head"):
            if part_name in part_paths:
                ordered[part_name] = sorted_unique(part_paths[part_name])
        complete[anim_name] = ordered
    return dict(sorted(complete.items(), key=lambda item: item[0].lower()))


def _prop_key_from_actor_model(stem: str) -> str:
    return re.sub(r"-(mod|chan)$", "", stem, flags=re.IGNORECASE)


def scan_prop_asset_entries(root: Path) -> Tuple[Dict[str, PropEntry], Dict[str, PropEntry]]:
    """Return static and actor prop entries derived directly from prop BAMs."""
    static_entries: Dict[str, PropEntry] = {}
    actor_models: Dict[str, Tuple[object, str]] = {}
    actor_anims: Dict[str, Tuple[object, str]] = {}

    for file_path in _iter_model_files(root, "props"):
        stem = file_path.stem
        phase = _phase_from_resource_path(file_path)
        lower = stem.lower()
        if lower.endswith("-chan"):
            actor_anims[_prop_key_from_actor_model(stem)] = (phase, stem)
        elif lower.endswith("-mod"):
            actor_models[_prop_key_from_actor_model(stem)] = (phase, stem)
        else:
            static_entries.setdefault(stem, PropEntry(phase, stem, stem))

    actor_entries: Dict[str, PropEntry] = {}
    for key, (phase, model) in actor_models.items():
        anim_info = actor_anims.get(key)
        if anim_info:
            actor_entries[key] = PropEntry(phase, key, model, anim_info[1])
    return static_entries, actor_entries


def scan_registered_prop_keys(root: Path) -> List[str]:
    keys: List[str] = []
    path = battle_dir(root) / "BattleProps.py"
    if not path.exists():
        return keys
    try:
        keys.extend(entry.key for entry in load_props(path))
    except Exception:
        pass
    try:
        tree = ast.parse(read_text(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                target_names = [target.id for target in node.targets if isinstance(target, ast.Name)]
                if "propName" in target_names:
                    for value_node in ast.walk(node.value):
                        if isinstance(value_node, ast.Constant) and isinstance(value_node.value, str):
                            keys.append(value_node.value.strip())
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute) and node.func.attr == "__useOptionalActorProp":
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        keys.append(node.args[0].value.strip())
    except Exception:
        pass
    return sorted_unique(keys)


def ensure_selected_props_registered(root: Path, spec: dict) -> List[str]:
    """Append selected raw prop BAMs to BattleProps.py when needed.

    This lets the New Movie Builder dropdown show future custom prop BAM files
    immediately.  If the user picks bentwand from phase_5/models/props, the
    generated movie can use globalPropPool.getProp('bentwand') because the tool
    adds (5, 'bentwand', 'bentwand') to Props before writing MovieMagic.py.
    """
    path = battle_dir(root) / "BattleProps.py"
    if not path.exists():
        return []

    try:
        entries = load_props(path)
    except Exception:
        return []

    existing = set(scan_registered_prop_keys(root))
    static_assets, actor_assets = scan_prop_asset_entries(root)
    added: List[str] = []

    for level in spec.get("levels", []):
        static_key = str(level.get("static_prop") or "").strip()
        animated_key = str(level.get("animated_prop") or "").strip()
        for key, asset_map in ((static_key, static_assets), (animated_key, actor_assets)):
            if not key or key in existing:
                continue
            entry = asset_map.get(key)
            if not entry:
                continue
            entries.append(entry)
            existing.add(key)
            added.append(key)

    if added:
        save_props(path, entries)
    return sorted_unique(added)


def scan_sound_choices(root: Path) -> List[str]:
    index = build_resource_index(root)
    choices: List[str] = list(index.get("sounds", []))
    for movie_path in (battle_dir(root)).glob("Movie*.py"):
        try:
            tree = ast.parse(read_text(movie_path))
        except Exception:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                value = node.value.strip()
                if value.lower().endswith(SOUND_EXTENSIONS):
                    choices.append(value)
    return sorted_unique(choices)


def scan_fx_choices(root: Path) -> List[str]:
    index = build_resource_index(root)
    choices: List[str] = ["SodaCanWaterBurst", "CogExplosion"]
    choices.extend(index.get("ptfs", []))
    for movie_path in battle_dir(root).glob("*.py"):
        try:
            for row in scan_source_references(movie_path):
                if row.kind == "FX / Particle":
                    choices.append(row.value)
        except Exception:
            continue
    return sorted_unique(choices)


def scan_model_path_choices(root: Path) -> List[str]:
    choices: List[str] = []
    for model_kind in ("props", "char"):
        for path in _iter_model_files(root, model_kind):
            choices.append(_model_path_from_file(root, path))
            choices.append(path.stem)
    return sorted_unique(choices)


def scan_icon_choices(root: Path) -> List[str]:
    """Find likely gag inventory icon keys without loading BAMs.

    Gag inventory entries usually store an icon key such as
    inventory_belldrop or electric_megaphone_inventory. The runtime resolves
    the real texture/model elsewhere, so the editor only needs convenient
    string choices.
    """
    choices: List[str] = []
    index = build_resource_index(root)
    for stem in index.get("map_stems", []):
        lower = stem.lower()
        if lower.startswith("inventory_") or lower.endswith("_inventory") or "gag" in lower:
            choices.append(stem)
    for track in registry_tracks(root).values():
        if not isinstance(track, dict):
            continue
        for level in track.get("levels", []) or []:
            if isinstance(level, dict) and level.get("icon"):
                choices.append(str(level.get("icon")))
    return sorted_unique(choices)


def scan_toon_animation_choices(root: Path) -> List[str]:
    choices: List[str] = list(KNOWN_TOON_ANIMS)

    # Add only complete long-body/long-leg custom split animations as friendly
    # animation names.  This turns legs_bentwand_cast/body_bentwand_cast into a
    # single dropdown item: bentwand_cast.
    choices.extend(scan_custom_toon_animation_assets(root).keys())

    for movie_path in (battle_dir(root)).glob("Movie*.py"):
        try:
            tree = ast.parse(read_text(movie_path))
        except Exception:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name == "ActorInterval" and len(node.args) >= 2:
                    first_arg = node.args[0]
                    if isinstance(first_arg, ast.Name) and first_arg.id == "toon":
                        anim_arg = node.args[1]
                        if isinstance(anim_arg, ast.Constant) and isinstance(anim_arg.value, str):
                            choices.append(anim_arg.value.strip())
                elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                    if node.func.value.id == "toon" and node.func.attr in ("loop", "pose") and node.args:
                        anim_arg = node.args[0]
                        if isinstance(anim_arg, ast.Constant) and isinstance(anim_arg.value, str):
                            choices.append(anim_arg.value.strip())
            elif isinstance(node, ast.Assign):
                target_names = [target.id for target in node.targets if isinstance(target, ast.Name)]
                target_text = " ".join(target_names).lower()
                if not ("toon" in target_text and "anim" in target_text):
                    continue
                for value_node in ast.walk(node.value):
                    if isinstance(value_node, ast.Constant) and isinstance(value_node.value, str):
                        value = value_node.value.strip()
                        if value and "/" not in value and not value.lower().endswith(SOUND_EXTENSIONS):
                            choices.append(value)
    bad_values = {"head", "torso", "legs", "body", "short", "medium", "long", "animated_prop", "static_prop", "prop_anim"}
    return sorted_unique(value for value in choices if value and value not in bad_values and not value.startswith("_"))


def scan_prop_choices(root: Path) -> Tuple[List[str], List[str], List[str]]:
    props: List[str] = []
    actor_props: List[str] = []
    prop_anims: List[str] = []
    path = battle_dir(root) / "BattleProps.py"
    if path.exists():
        try:
            for entry in load_props(path):
                props.append(entry.key)
                if entry.anim:
                    actor_props.append(entry.key)
                    prop_anims.append(entry.key)
                    prop_anims.append(entry.anim)
        except Exception:
            pass
        try:
            source = read_text(path)
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    target_names = [target.id for target in node.targets if isinstance(target, ast.Name)]
                    if any(name in ("propName", "Variants") for name in target_names):
                        for value_node in ast.walk(node.value):
                            if isinstance(value_node, ast.Constant) and isinstance(value_node.value, str):
                                value = value_node.value.strip()
                                if value and not value.lower().endswith(SOUND_EXTENSIONS):
                                    props.append(value)
                elif isinstance(node, ast.Call):
                    # Picks up __useOptionalActorProp('bottlerocket', ...), etc.
                    if isinstance(node.func, ast.Attribute) and node.func.attr == "__useOptionalActorProp":
                        if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                            actor_props.append(node.args[0].value)
                            prop_anims.append(node.args[0].value)
                            props.append(node.args[0].value)
        except Exception:
            pass

    # Also include raw prop files that are not in BattleProps.py yet.  These are
    # auto-registered into BattleProps.py when the generated movie is saved.
    static_assets, actor_assets = scan_prop_asset_entries(root)
    props.extend(static_assets.keys())
    props.extend(actor_assets.keys())
    actor_props.extend(actor_assets.keys())
    for key, entry in actor_assets.items():
        prop_anims.append(key)
        prop_anims.append(entry.anim)

    actor_props = sorted_unique(actor_props)
    prop_anims = sorted_unique(prop_anims or actor_props)
    return (sorted_unique(props), actor_props, prop_anims)



def scan_prop_file_choices(root: Path) -> Tuple[List[str], List[str], List[str]]:
    phases: List[str] = ["3.5", "4", "5"]
    models: List[str] = []
    anims: List[str] = [EMPTY_CHOICE]
    path = battle_dir(root) / "BattleProps.py"
    if path.exists():
        try:
            for entry in load_props(path):
                phases.append(str(entry.phase))
                models.append(entry.model)
                if entry.anim:
                    anims.append(entry.anim)
        except Exception:
            pass
    for file_path in _iter_model_files(root, "props"):
        phases.append(str(_phase_from_resource_path(file_path)))
        name = file_path.stem
        if name.lower().endswith("-chan"):
            anims.append(name)
        else:
            models.append(name)
    return (sorted_unique(phases), sorted_unique(models), [EMPTY_CHOICE] + sorted_unique(v for v in anims if v != EMPTY_CHOICE))

def scan_movie_editor_choices(root: Optional[Path], force: bool = False) -> Dict[str, object]:
    base: Dict[str, object] = {
        "tracks": list(DEFAULT_TRACK_CHOICES),
        "toon_anims": sorted_unique(KNOWN_TOON_ANIMS),
        "hit_reacts": sorted_unique(KNOWN_HIT_REACT_ANIMS),
        "props": [],
        "actor_props": [],
        "prop_anims": [],
        "sounds": [],
        "cameras": list(CAMERA_CHOICES),
        "prop_phases": ["3.5", "4", "5"],
        "prop_models": [],
        "prop_chans": [EMPTY_CHOICE],
        "toon_anim_paths": {},
        "fx": [],
        "model_paths": [],
        "icons": [],
        "spec_keys": sorted_unique(GAG_REGISTRY_MOVIE_KEYS),
    }
    if root is None:
        return base
    try:
        root = normalize_project_root_candidate(root) or root
        require_project_root(root)
    except Exception:
        return base

    try:
        cache_key = str(root.resolve()).lower()
    except Exception:
        cache_key = str(root).lower()
    if not force and cache_key in _CHOICE_CACHE_BY_ROOT:
        return json.loads(json.dumps(_CHOICE_CACHE_BY_ROOT[cache_key]))
    if force:
        clear_movie_editor_scan_cache(root)

    # Build this first so every later scanner reuses the same resources walk.
    build_resource_index(root, force=force)

    try:
        base["tracks"] = scan_track_choices(root)
    except Exception:
        pass
    try:
        base["toon_anim_paths"] = scan_custom_toon_animation_assets(root)
        base["toon_anims"] = scan_toon_animation_choices(root)
    except Exception:
        pass
    try:
        props, actor_props, prop_anims = scan_prop_choices(root)
        base["props"] = props
        base["actor_props"] = actor_props
        base["prop_anims"] = prop_anims
        phases, models, chans = scan_prop_file_choices(root)
        base["prop_phases"] = phases
        base["prop_models"] = models
        base["prop_chans"] = chans
    except Exception:
        pass
    try:
        base["sounds"] = scan_sound_choices(root)
    except Exception:
        pass
    try:
        base["fx"] = scan_fx_choices(root)
    except Exception:
        pass
    try:
        base["model_paths"] = scan_model_path_choices(root)
    except Exception:
        pass
    try:
        base["icons"] = scan_icon_choices(root)
    except Exception:
        pass
    try:
        base["spec_keys"] = scan_spec_key_choices(root)
    except Exception:
        pass
    try:
        base["cameras"] = scan_camera_view_choices(root)
    except Exception:
        pass
    _CHOICE_CACHE_BY_ROOT[cache_key] = json.loads(json.dumps(base))
    return base


GENERATED_MODULE_TEMPLATE = r'''# Auto-generated by tools/movie_editor/tt_movie_editor.py.
# You may hand-edit this file, but keep the JSON block intact if you want the
# editor to load it as a full timeline/spec later.
{spec_block}

from panda3d.core import *
from direct.actor import Actor
from direct.interval.IntervalGlobal import *
from direct.directnotify import DirectNotifyGlobal
import functools
import os

from .BattleBase import *
from .BattleProps import *
from .BattleSounds import *
from . import MovieCamera
from . import MovieUtil
from . import BattleParticles

notify = DirectNotifyGlobal.directNotify.newCategory('{module_name}')

MOVIE_SPEC = {spec_repr}
MOVIE_TRACK_CONSTANT = MOVIE_SPEC.get('track_constant', '')


def addHit(dict, suitId, hitCount):
    if suitId in dict:
        dict[suitId] += hitCount
    else:
        dict[suitId] = hitCount


def {function_name}(attacks):
    if len(attacks) == 0:
        return (None, None)

    suit_attacks = {{}}
    group_attacks = []
    for attack in attacks:
        target = attack.get('target')
        if isinstance(target, list):
            group_attacks.append(attack)
            continue
        if not target:
            continue
        suit = target.get('suit')
        if not suit:
            continue
        suit_attacks.setdefault(suit.doId, []).append(attack)

    mtrack = Sequence()
    single_track = Parallel()
    delay = 0.0
    for attack_group in sorted(suit_attacks.values(), key=lambda item: len(item)):
        if attack_group:
            ival = _doSuitAttacks(attack_group)
            if ival:
                single_track.append(Sequence(Wait(delay), ival))
            delay += float(MOVIE_SPEC.get('suit_delay', TOON_THROW_SUIT_DELAY))

    if len(single_track) > 0:
        mtrack.append(single_track)

    group_track = Parallel()
    for attack in group_attacks:
        tracks = _doGroupAttack(attack, 0.0)
        for track in tracks:
            group_track.append(track)
    if len(group_track) > 0:
        mtrack.append(group_track)

    if len(mtrack) == 0:
        return (None, None)

    cam_duration = mtrack.getDuration()
    cam_track = _chooseCamera(attacks, suit_attacks, cam_duration)
    return (mtrack, cam_track)


def _doSuitAttacks(attacks):
    toon_tracks = Parallel()
    delay = 0.0
    hit_count = 0
    for attack in attacks:
        target = attack.get('target')
        if target and target.get('hp', 0) > 0:
            hit_count += 1
        else:
            break

    for attack in attacks:
        tracks = _doSingleAttack(attack, delay, hit_count)
        for track in tracks:
            toon_tracks.append(track)
        delay += float(MOVIE_SPEC.get('toon_delay', TOON_THROW_DELAY))
    return toon_tracks


def _doGroupAttack(attack, delay):
    tracks = []
    targets = attack.get('target') or []
    if not isinstance(targets, list):
        return tracks
    for target in targets:
        one = dict(attack)
        one['target'] = target
        tracks += _doSingleAttack(one, delay, len(targets))
    return tracks


def _getLevelSpec(level):
    levels = MOVIE_SPEC.get('levels', [])
    if not levels:
        return {{}}
    level = int(max(0, min(level, len(levels) - 1)))
    spec = dict(levels[level])
    try:
        from toontown.toonbase import GagBattleRegistry
        spec = GagBattleRegistry.getMovieLevelSpec(MOVIE_TRACK_CONSTANT, level, spec)
    except Exception:
        pass
    if 'fps' not in spec:
        spec['fps'] = 24.0
    return spec


def _frameTime(spec, key, default=0.0):
    fps = float(spec.get('fps') or 24.0)
    value = spec.get(key, default)
    try:
        return float(value) / fps
    except Exception:
        return float(default) / fps


def _safeSound(filename):
    if not filename:
        return None
    try:
        return globalBattleSoundCache.getSound(filename)
    except Exception as e:
        notify.warning('Could not load sound %s: %s' % (filename, e))
        return None


def _getProp(name):
    if not name:
        return None
    try:
        return globalPropPool.getProp(name)
    except Exception as e:
        notify.warning('Could not load prop %s: %s' % (name, e))
        return None


def _showProp(prop, parent, battle):
    if not prop:
        return
    MovieUtil.showProps([prop], parent)
    battle.movie.needRestoreRenderProp(prop)


def _removeProp(prop, battle):
    if not prop:
        return
    flight_parent = None
    try:
        if prop.hasPythonTag('movieBoomFlightParent'):
            flight_parent = prop.getPythonTag('movieBoomFlightParent')
            prop.clearPythonTag('movieBoomFlightParent')
    except Exception:
        flight_parent = None
    MovieUtil.removeProp(prop)
    battle.movie.clearRenderProp(prop)
    if flight_parent:
        battle.movie.clearRenderProp(flight_parent)
        flight_parent.removeNode()


def _releasePropToFlight(prop, suit, battle, target_name='suit_feet', move_duration=0.0, spec=None):
    if not prop or not suit:
        return
    launch_pos = prop.getPos(battle)
    target_pos = _propWorldTargetPos(suit, battle, target_name, spec)
    flat_target = Point3(target_pos)
    flat_target.setZ(launch_pos.getZ())

    parent = battle.attachNewNode('%s-flight-root' % prop.getName())
    parent.setPos(battle, launch_pos)
    if (flat_target - launch_pos).lengthSquared() > 0.0001:
        parent.lookAt(battle, flat_target)
    else:
        parent.setHpr(battle, prop.getHpr(battle))

    prop.reparentTo(parent)
    prop.setPosHpr(0, 0, 0, 0, 0, 0)
    prop.setPythonTag('movieBoomFlightParent', parent)
    battle.movie.needRestoreRenderProp(parent)
    try:
        move_duration = float(move_duration or 0.0)
    except Exception:
        move_duration = 0.0
    if move_duration > 0.0:
        try:
            LerpPosInterval(parent, move_duration, _propWorldTargetPos(suit, battle, target_name, spec), other=battle).start()
        except Exception as e:
            notify.warning('Could not move released prop %s to target: %s' % (prop.getName(), e))


_PROP_ANIMATION_DURATION_CACHE = {{}}


def _propActorInterval(prop, anim_name, fallback_duration):
    if not prop or not anim_name:
        return Wait(fallback_duration)
    if isinstance(prop, Actor.Actor):
        try:
            return ActorInterval(prop, anim_name)
        except Exception as e:
            notify.warning('Could not play prop anim %s on %s: %s' % (anim_name, prop.getName(), e))
    return Wait(fallback_duration)


def _propAnimationDuration(prop_name, anim_name, fallback_duration):
    if not prop_name or not anim_name:
        return fallback_duration
    cache_key = (prop_name, anim_name)
    if cache_key in _PROP_ANIMATION_DURATION_CACHE:
        return _PROP_ANIMATION_DURATION_CACHE[cache_key]
    prop = _getProp(prop_name)
    duration = fallback_duration
    try:
        if isinstance(prop, Actor.Actor):
            duration = ActorInterval(prop, anim_name).getDuration()
    except Exception as e:
        notify.warning('Could not read prop anim duration %s on %s: %s' % (anim_name, prop_name, e))
    try:
        MovieUtil.removeProp(prop)
    except Exception:
        pass
    _PROP_ANIMATION_DURATION_CACHE[cache_key] = duration
    return duration


def _asVec3(value, default=None):
    if default is None:
        default = (0.0, 0.0, 0.0)
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        value = default
    try:
        return Vec3(float(value[0]), float(value[1]), float(value[2]))
    except Exception:
        return Vec3(float(default[0]), float(default[1]), float(default[2]))


def _hasVec3(spec, key):
    value = spec.get(key)
    return isinstance(value, (list, tuple)) and len(value) >= 3


def _floatOrNone(spec, key):
    value = spec.get(key)
    if value in (None, ''):
        return None
    try:
        return float(value)
    except Exception:
        return None


def _applyPropTransform(prop, spec, prefix='hand'):
    if not prop:
        return
    pos_key = '%s_pos' % prefix
    hpr_key = '%s_hpr' % prefix
    scale_key = '%s_scale' % prefix
    if _hasVec3(spec, pos_key):
        prop.setPos(_asVec3(spec.get(pos_key)))
    if _hasVec3(spec, hpr_key):
        prop.setHpr(_asVec3(spec.get(hpr_key)))
    scale = _floatOrNone(spec, scale_key)
    if scale is None and prefix == 'hand':
        scale = _floatOrNone(spec, 'prop_scale')
    if scale is not None:
        prop.setScale(scale)


def _propWorldTargetPos(suit, battle, target_name, spec=None):
    target_name = str(target_name or '').strip().lower()
    spec = spec or {{}}
    try:
        pos = suit.getPos(battle)
    except Exception:
        pos = Point3(0, 0, 0)
    if target_name in ('suit_head', 'head'):
        try:
            pos.setZ(pos.getZ() + suit.getHeight())
        except Exception:
            pos.setZ(pos.getZ() + 5.0)
    elif target_name in ('suit_center', 'center', 'torso'):
        try:
            pos.setZ(pos.getZ() + suit.getHeight() * 0.5)
        except Exception:
            pos.setZ(pos.getZ() + 2.5)
    elif target_name in ('battle', 'battle_pos') and _hasVec3(spec, 'battle_pos'):
        pos = Point3(_asVec3(spec.get('battle_pos')))
    return Point3(pos)


def _damageTime(spec):
    fallback = _frameTime(spec, 'damage_frame')
    if spec.get('damage_at_prop_anim_end'):
        anim_name = spec.get('prop_anim') or spec.get('animated_prop') or ''
        return _animatedPropStartTime(spec) + _propAnimationDuration(spec.get('animated_prop'), anim_name, max(0.05, fallback - _animatedPropStartTime(spec)))
    return fallback


def _toonName(toon):
    try:
        return toon.getName()
    except Exception:
        return str(toon)


def _asPathTuple(value):
    if not value:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return (value,)


def _resolveToonAnimPath(anim_path):
    if not anim_path:
        return None
    # Model-path-relative paths should stay phase_5/... rather than
    # resources/phase_5/... because Panda's model path already points at
    # resources.
    if anim_path.startswith('resources/'):
        anim_path = anim_path[len('resources/'):]
    if os.path.exists(anim_path):
        return anim_path
    filename = Filename(anim_path)
    if filename.resolveFilename(getModelPath().getValue()):
        return anim_path
    return None


def _getToonPartLods(spec, part_name):
    lods = spec.get('toon_anim_lods') or {{}}
    value = lods.get(part_name) or ('1000',)
    if isinstance(value, str):
        return (value,)
    return tuple(value)


def _rememberToonAnimLoad(toon, load_key, loaded_lods):
    cache = getattr(toon, '_movieEditorCustomAnimsLoaded', None)
    if cache is None:
        cache = {{}}
        setattr(toon, '_movieEditorCustomAnimsLoaded', cache)
    cache[load_key] = loaded_lods
    return loaded_lods


def _loadToonPartAnim(toon, anim_name, spec, part_name):
    paths = spec.get('toon_anim_paths') or {{}}
    part_paths = _asPathTuple(paths.get(part_name))
    resolved_path = None
    for anim_path in part_paths:
        resolved_path = _resolveToonAnimPath(anim_path)
        if resolved_path:
            break
    if not resolved_path:
        if part_paths:
            notify.warning('Could not find Toon %s %s BAM. Tried: %s' % (anim_name, part_name, ', '.join(part_paths)))
        return ()

    cache = getattr(toon, '_movieEditorCustomAnimsLoaded', None)
    load_key = '%s:%s:%s' % (part_name, anim_name, resolved_path)
    if cache is not None and load_key in cache:
        return cache.get(load_key)

    anim_dict = {{anim_name: resolved_path}}
    loaded_lods = []
    for lod_name in _getToonPartLods(spec, part_name):
        try:
            toon.loadAnims(anim_dict, part_name, lod_name)
            anim_control = toon.getAnimControl(anim_name, part_name, lod_name, allowAsyncBind=False)
            if anim_control:
                loaded_lods.append(lod_name)
            else:
                notify.warning('Could not bind %s for %s %s LOD %s.' % (resolved_path, _toonName(toon), part_name, lod_name))
        except Exception as e:
            notify.warning('Could not load %s for %s %s LOD %s: %s' % (resolved_path, _toonName(toon), part_name, lod_name, e))

    if not loaded_lods:
        notify.warning('Could not load %s on toon %s %s part.' % (resolved_path, _toonName(toon), part_name))
    return _rememberToonAnimLoad(toon, load_key, tuple(loaded_lods))


def _makeToonPartInterval(toon, anim_name, spec, part_name, duration=None):
    loaded_lods = _loadToonPartAnim(toon, anim_name, spec, part_name)
    if not loaded_lods:
        return None
    lod_name = loaded_lods[0] if len(loaded_lods) == 1 else None
    try:
        if duration is None:
            return ActorInterval(toon, anim_name, partName=part_name, lodName=lod_name)
        return ActorInterval(toon, anim_name, partName=part_name, lodName=lod_name, duration=duration)
    except Exception as e:
        notify.warning('Could not create %s interval on toon %s %s part: %s' % (anim_name, _toonName(toon), part_name, e))
        return None


def _makeSplitToonAnimInterval(toon, spec, fallback_duration):
    anim_name = spec.get('toon_anim')
    paths = spec.get('toon_anim_paths') or {{}}
    if not anim_name or not paths:
        return None

    main_part = 'torso' if paths.get('torso') else 'legs'
    main_track = _makeToonPartInterval(toon, anim_name, spec, main_part)
    if not main_track:
        return None
    try:
        duration = main_track.getDuration()
    except Exception:
        duration = fallback_duration

    track = Parallel(main_track)
    for part_name in ('legs', 'head'):
        if part_name == main_part or not paths.get(part_name):
            continue
        part_track = _makeToonPartInterval(toon, anim_name, spec, part_name, duration)
        if part_track:
            track.append(part_track)
    return track


def _resetToonParts(toon):
    for part_name in ('legs', 'torso', 'head'):
        try:
            toon.loop('neutral', partName=part_name)
        except Exception:
            pass
    try:
        toon.loop('neutral')
    except Exception:
        pass


def _floatSpec(spec, key, default=0.0):
    try:
        return float(spec.get(key, default))
    except Exception:
        return float(default)


def _calcMeleeAttackPos(toon, battle, target_pos, distance):
    orig_pos, _orig_hpr = battle.getActorPosHpr(toon)
    approach_vec = Vec3(orig_pos - target_pos)
    approach_vec.setZ(0.0)
    if approach_vec.length() < 0.01:
        approach_vec = Vec3(0.0, -1.0, 0.0)
    else:
        approach_vec.normalize()
    attack_pos = Point3(target_pos + approach_vec * distance)
    attack_pos.setZ(orig_pos.getZ())
    return attack_pos


def _moveToPointTrack(toon, battle, pos, hpr, duration):
    if duration <= 0.0:
        return Sequence(Func(toon.setPos, battle, pos), Func(toon.setHpr, battle, hpr))
    return Sequence(Func(toon.headsUp, battle, pos),
                    Parallel(ActorInterval(toon, 'run', duration=duration),
                             LerpPosInterval(toon, duration, pos, other=battle)),
                    Func(toon.setHpr, battle, hpr))


def _toonAnimInterval(toon, spec, fallback_duration):
    anim_name = spec.get('toon_anim')
    if not anim_name:
        return Wait(fallback_duration)

    split_track = _makeSplitToonAnimInterval(toon, spec, fallback_duration)
    if split_track:
        return split_track

    try:
        return ActorInterval(toon, anim_name)
    except Exception as e:
        notify.warning('Could not play toon anim %s on %s: %s' % (anim_name, _toonName(toon), e))
        _resetToonParts(toon)
        return Wait(fallback_duration)


def _soundInterval(filename, delay, node=None, duration=None):
    sound = _safeSound(filename)
    if not sound:
        return Wait(delay)
    if duration is None:
        return Sequence(Wait(delay), SoundInterval(sound, node=node))
    return Sequence(Wait(delay), SoundInterval(sound, duration=duration, node=node))



def _asFxEvents(spec):
    events = spec.get('fx') or spec.get('fx_events') or []
    if isinstance(events, dict):
        events = [events]
    if not isinstance(events, (list, tuple)):
        return []
    clean = []
    for event in events:
        if isinstance(event, str):
            event = {{'effect': event}}
        if not isinstance(event, dict):
            continue
        effect_name = str(event.get('effect') or event.get('file') or event.get('name') or '').strip()
        if not effect_name:
            continue
        event = dict(event)
        event['effect'] = effect_name
        clean.append(event)
    return clean


def _eventFrameTime(spec, event, key='frame', default=0.0):
    fps = float(spec.get('fps') or 24.0)
    value = event.get(key, default)
    try:
        return float(value) / fps
    except Exception:
        return float(default) / fps


def _animatedPropStartTime(spec):
    start_t = _frameTime(spec, 'prop_swap_frame')
    if spec.get('code_throw_to_suit_feet'):
        start_t += _floatSpec(spec, 'throw_duration', 0.0)
    return start_t


def _fxEventStartTime(spec, event):
    origin = str(event.get('frame_origin') or event.get('origin') or 'movie').strip().lower()
    local_key = None
    if 'prop_frame' in event:
        local_key = 'prop_frame'
    elif 'animated_prop_frame' in event:
        local_key = 'animated_prop_frame'

    if local_key:
        return _animatedPropStartTime(spec) + _eventFrameTime(spec, event, local_key, 0)

    if origin in ('animated_prop', 'prop', 'prop_anim', 'animated_prop_local', 'prop_local'):
        return _animatedPropStartTime(spec) + _eventFrameTime(spec, event, 'frame', event.get('start_frame', 0))

    return _eventFrameTime(spec, event, 'frame', event.get('start_frame', 0))


def _eventFloat(event, key, default=0.0):
    try:
        return float(event.get(key, default))
    except Exception:
        return float(default)


def _eventInt(event, key, default=0):
    try:
        return int(round(float(event.get(key, default))))
    except Exception:
        return int(default)


def _eventBool(event, key, default=False):
    value = event.get(key, default)
    if isinstance(value, str):
        value = value.strip().lower()
        return value not in ('', '0', 'false', 'no', 'off')
    return bool(value)


def _createFxEffect(effect_name, num_particles=None):
    if not effect_name:
        return None
    effect_name = str(effect_name).strip()
    file_name = effect_name[:-4] if effect_name.lower().endswith('.ptf') else effect_name
    try:
        BattleParticles.loadParticles()
    except Exception:
        pass

    def try_named():
        try:
            return BattleParticles.createParticleEffect(name=file_name, numParticles=num_particles)
        except Exception as e:
            notify.warning('Could not load particle effect %s: %s' % (effect_name, e))
            return None

    named_first = bool(file_name[:1].isupper())
    if named_first:
        effect = try_named()
        if effect:
            return effect
    try:
        effect = BattleParticles.createParticleEffect(file=file_name)
        if effect:
            return effect
    except Exception as e:
        notify.warning('Could not load particle file %s: %s' % (file_name, e))
    if not named_first:
        return try_named()
    return None


def _fxParentNode(parent_name, toon, suit, battle, static_prop, animated_prop):
    parent_name = str(parent_name or 'animated_prop').strip().lower()
    if parent_name in ('animated', 'animated_prop', 'actor_prop'):
        return animated_prop or static_prop or toon
    if parent_name in ('static', 'static_prop', 'hand_prop'):
        return static_prop or animated_prop or toon
    if parent_name == 'toon':
        return toon
    if parent_name in ('suit', 'cog', 'target'):
        return suit
    if parent_name in ('battle', 'render'):
        return battle
    return animated_prop or static_prop or toon


def _actorPartNames(actor):
    names = ['modelRoot']
    try:
        for part_name in actor.getPartNames():
            if part_name not in names:
                names.append(part_name)
    except Exception:
        pass
    return names


def _actorHasJoint(actor, part_name, joint_name):
    try:
        bundle = actor.getPartBundle(part_name)
        joint = bundle.findChild(joint_name) if bundle else None
        return bool(joint)
    except Exception:
        return False


def _exposeActorFxJoint(root, emitter_name):
    """Return a live Actor joint NodePath when an FX emitter is animated by a -chan.

    Animated props such as the soda can move the mesh with Actor joints, not by
    moving the prop NodePath itself.  A normal root.find('**/joint_attachEmitter')
    can therefore sample the static hand/launch position.  exposeJoint gives us
    a NodePath that follows the current animation frame, so detached bursts spawn
    where the can actually is when it lands/shakes/explodes.
    """
    if not root or not emitter_name:
        return None
    if not isinstance(root, Actor.Actor):
        return None
    tag_name = 'movieBoomFxExposedJoint:%s' % emitter_name
    try:
        if root.hasPythonTag(tag_name):
            exposed = root.getPythonTag(tag_name)
            if exposed and not exposed.isEmpty():
                return exposed
    except Exception:
        pass
    for part_name in _actorPartNames(root):
        if not _actorHasJoint(root, part_name, emitter_name):
            continue
        try:
            exposed = root.exposeJoint(None, part_name, emitter_name)
            if exposed and not exposed.isEmpty():
                try:
                    root.setPythonTag(tag_name, exposed)
                except Exception:
                    pass
                return exposed
        except Exception:
            pass
    return None


def _findFxEmitter(event, toon, suit, battle, static_prop, animated_prop):
    root = _fxParentNode(event.get('parent'), toon, suit, battle, static_prop, animated_prop)
    if not root:
        return None
    emitter_name = str(event.get('emitter') or event.get('attach_node') or '').strip()
    if emitter_name:
        live_joint = _exposeActorFxJoint(root, emitter_name)
        if live_joint:
            return live_joint
        patterns = [emitter_name] if emitter_name.startswith('**/') else ['**/' + emitter_name, emitter_name]
        for pattern in patterns:
            try:
                node = root.find(pattern)
                if node and not node.isEmpty():
                    return node
            except Exception:
                pass
        notify.warning('Could not find FX emitter %s under %s; using parent root.' % (emitter_name, root.getName()))
    return root


def _fxDuration(spec, event):
    duration = max(_eventFloat(event, 'duration', 0.35), 0.01)
    if 'duration_frames' in event:
        duration = max(_eventFrameTime(spec, event, 'duration_frames', 1), 0.01)
    return duration


def _fxSoftStop(event):
    if 'soft_stop' in event:
        return _eventFloat(event, 'soft_stop', 0.0)
    if 'soft_stop_t' in event:
        return _eventFloat(event, 'soft_stop_t', 0.0)
    if 'soft_stop_time' in event:
        return _eventFloat(event, 'soft_stop_time', 0.0)
    return 0.0


def _detachedFxStore(battle):
    movie = getattr(battle, 'movie', None)
    owner = movie or battle
    attr = '_movieBoomDetachedFx'
    store = getattr(owner, attr, None)
    if store is None:
        store = []
        try:
            setattr(owner, attr, store)
        except Exception:
            pass
    return store


def _rememberDetachedFx(battle, track, effect, anchor):
    try:
        _detachedFxStore(battle).append((track, effect, anchor))
    except Exception:
        pass


def _forgetDetachedFx(battle, track, effect, anchor):
    try:
        store = _detachedFxStore(battle)
        item = (track, effect, anchor)
        if item in store:
            store.remove(item)
    except Exception:
        pass


def cleanupDetachedFx(battle):
    """Stops leftover detached FX; used by the standalone preview when replaying."""
    try:
        store = list(_detachedFxStore(battle))
    except Exception:
        store = []
    for track, effect, anchor in store:
        try:
            track.finish()
        except Exception:
            pass
        try:
            effect.cleanup()
        except Exception:
            pass
        try:
            anchor.removeNode()
        except Exception:
            pass
    try:
        del _detachedFxStore(battle)[:]
    except Exception:
        pass


def _startDetachedFxBurst(spec, event, toon, suit, battle, static_prop, animated_prop):
    effect = _createFxEffect(event.get('effect'), event.get('num_particles'))
    if not effect:
        return
    emitter = _findFxEmitter(event, toon, suit, battle, static_prop, animated_prop)
    if not emitter:
        try:
            effect.cleanup()
        except Exception:
            pass
        return
    try:
        anchor = battle.attachNewNode('detached-gag-fx-%s' % event.get('effect', 'effect'))
    except Exception:
        anchor = render.attachNewNode('detached-gag-fx-%s' % event.get('effect', 'effect'))
    inherit_hpr = _eventBool(event, 'inherit_hpr', 1)
    try:
        anchor.setPos(battle, emitter.getPos(battle))
        if inherit_hpr:
            anchor.setHpr(battle, emitter.getHpr(battle))
        else:
            anchor.setHpr(0, 0, 0)
    except Exception:
        try:
            anchor.setPos(render, emitter.getPos(render))
            if inherit_hpr:
                anchor.setHpr(render, emitter.getHpr(render))
            else:
                anchor.setHpr(0, 0, 0)
        except Exception:
            pass
    scale = _eventFloat(event, 'scale', 1.0)
    if scale != 1.0:
        try:
            anchor.setScale(scale)
        except Exception:
            pass
    duration = _fxDuration(spec, event)
    soft_stop = _fxSoftStop(event)
    world_relative = int(_eventBool(event, 'world_relative', 0))
    cleanup = _eventBool(event, 'cleanup', True)
    track_holder = []

    def forget(track_holder=track_holder, battle=battle, effect=effect, anchor=anchor):
        track = track_holder[0] if track_holder else None
        if track:
            _forgetDetachedFx(battle, track, effect, anchor)

    track = Sequence(Func(battle.movie.needRestoreParticleEffect, effect),
                     ParticleInterval(effect, anchor, worldRelative=world_relative, duration=duration, softStopT=soft_stop, cleanup=cleanup),
                     Func(battle.movie.clearRestoreParticleEffect, effect),
                     Func(forget),
                     Func(anchor.removeNode))
    track_holder.append(track)
    try:
        _rememberDetachedFx(battle, track, effect, anchor)
        track.start()
    except Exception as e:
        notify.warning('Could not start detached FX %s: %s' % (event.get('effect'), e))
        try:
            _forgetDetachedFx(battle, track, effect, anchor)
        except Exception:
            pass
        try:
            effect.cleanup()
        except Exception:
            pass
        try:
            anchor.removeNode()
        except Exception:
            pass


def _makeFxBurstInterval(spec, event, toon, suit, battle, static_prop, animated_prop):
    if _eventBool(event, 'detached', _eventBool(event, 'detach', 0)):
        return Func(_startDetachedFxBurst, spec, event, toon, suit, battle, static_prop, animated_prop)
    effect = _createFxEffect(event.get('effect'), event.get('num_particles'))
    if not effect:
        return Wait(0.0)
    emitter = _findFxEmitter(event, toon, suit, battle, static_prop, animated_prop)
    if not emitter:
        try:
            effect.cleanup()
        except Exception:
            pass
        return Wait(0.0)
    duration = _fxDuration(spec, event)
    soft_stop = _fxSoftStop(event)
    world_relative = int(_eventBool(event, 'world_relative', 0))
    cleanup = _eventBool(event, 'cleanup', True)
    return Sequence(Func(battle.movie.needRestoreParticleEffect, effect),
                    ParticleInterval(effect, emitter, worldRelative=world_relative, duration=duration, softStopT=soft_stop, cleanup=cleanup),
                    Func(battle.movie.clearRestoreParticleEffect, effect))


def _makeFxTrack(spec, toon, suit, battle, static_prop=None, animated_prop=None):
    events = _asFxEvents(spec)
    if not events:
        return None
    track = Parallel()
    for event in events:
        count = max(1, _eventInt(event, 'burst_count', _eventInt(event, 'repeat_count', _eventInt(event, 'count', 1))))
        start_t = _fxEventStartTime(spec, event)
        spacing_t = _eventFrameTime(spec, event, 'repeat_spacing_frames', 1)
        if 'burst_spacing_frames' in event:
            spacing_t = _eventFrameTime(spec, event, 'burst_spacing_frames', event.get('repeat_spacing_frames', 1))
        if 'repeat_spacing' in event:
            spacing_t = max(_eventFloat(event, 'repeat_spacing', spacing_t), 0.0)
        if 'burst_spacing' in event:
            spacing_t = max(_eventFloat(event, 'burst_spacing', spacing_t), 0.0)
        for repeat_index in range(count):
            track.append(Sequence(Wait(max(start_t + repeat_index * spacing_t, 0.0)),
                                  _makeFxBurstInterval(spec, event, toon, suit, battle, static_prop, animated_prop)))
    return track
def _makePropTrack(spec, toon, suit, battle):
    hands = toon.getRightHands()
    static_prop = _getProp(spec.get('static_prop'))
    animated_prop = _getProp(spec.get('animated_prop'))
    prop_anim = spec.get('prop_anim') or spec.get('animated_prop') or ''

    spawn_t = _frameTime(spec, 'prop_spawn_frame')
    swap_t = _frameTime(spec, 'prop_swap_frame')
    despawn_t = _frameTime(spec, 'prop_despawn_frame')
    damage_t = _damageTime(spec)

    if not static_prop and not animated_prop:
        base_track = Wait(max(despawn_t, damage_t, 0.05))
        fx_track = _makeFxTrack(spec, toon, suit, battle, static_prop, animated_prop)
        return Parallel(base_track, fx_track) if fx_track else base_track

    track = Sequence()
    track.append(Wait(max(spawn_t, 0.0)))

    battle_parent = bool(_hasVec3(spec, 'battle_pos') or _hasVec3(spec, 'battle_hpr') or _floatOrNone(spec, 'battle_scale') is not None)
    prop_parent = battle if battle_parent else hands
    transform_prefix = 'battle' if battle_parent else 'hand'

    if static_prop:
        track.append(Func(_showProp, static_prop, prop_parent, battle))
        track.append(Func(_applyPropTransform, static_prop, spec, transform_prefix))

    if animated_prop and swap_t > spawn_t:
        track.append(Wait(max(swap_t - spawn_t, 0.0)))
        if static_prop:
            track.append(Func(_removeProp, static_prop, battle))
        track.append(Func(_showProp, animated_prop, prop_parent, battle))
        track.append(Func(_applyPropTransform, animated_prop, spec, transform_prefix))
        track.append(Func(animated_prop.pose, prop_anim, 0) if prop_anim else Wait(0.0))
        if spec.get('release_prop_to_world'):
            flight_target = spec.get('flight_target') or 'suit_feet'
            move_duration = _floatSpec(spec, 'throw_duration', 0.0) if (spec.get('code_throw_to_suit_feet') or spec.get('throw_duration')) else 0.0
            track.append(Func(_releasePropToFlight, animated_prop, suit, battle, flight_target, move_duration, spec))
        track.append(_propActorInterval(animated_prop, prop_anim, max(despawn_t - swap_t, 0.05)))
    else:
        track.append(Wait(max(despawn_t - spawn_t, 0.05)))

    if static_prop:
        track.append(Func(_removeProp, static_prop, battle))
    if animated_prop:
        track.append(Func(_removeProp, animated_prop, battle))
    fx_track = _makeFxTrack(spec, toon, suit, battle, static_prop, animated_prop)
    return Parallel(track, fx_track) if fx_track else track


def _soundStartTime(spec, sound_key, fallback_time):
    frame_key = '%s_frame' % sound_key
    if frame_key in spec and spec.get(frame_key) not in (None, ''):
        return _frameTime(spec, frame_key)
    if sound_key == 'pre_sound' and spec.get('appear_start') not in (None, ''):
        return max(_floatSpec(spec, 'appear_start', fallback_time), 0.0)
    if sound_key == 'launch_sound' and spec.get('attack_start') not in (None, ''):
        return max(_floatSpec(spec, 'attack_start', fallback_time), 0.0)
    return max(float(fallback_time), 0.0)


def _soundDuration(spec, sound_key, fallback=None):
    key = '%s_duration' % sound_key
    if key in spec and spec.get(key) not in (None, ''):
        try:
            value = float(spec.get(key))
            if value > 0.0:
                return value
        except Exception:
            pass
    if sound_key == 'launch_sound' and spec.get('sfx_duration') not in (None, ''):
        try:
            value = float(spec.get('sfx_duration'))
            if value > 0.0:
                return value
        except Exception:
            pass
    return fallback


def _makeSoundTrack(spec, hit_suit, toon):
    damage_t = _damageTime(spec)
    spawn_t = _frameTime(spec, 'prop_spawn_frame')
    swap_t = _frameTime(spec, 'prop_swap_frame')
    launch_default_t = swap_t if swap_t > 0 else spawn_t
    track = Parallel()
    if spec.get('pre_sound'):
        start_t = _soundStartTime(spec, 'pre_sound', spawn_t)
        duration = _soundDuration(spec, 'pre_sound', max(damage_t - start_t, 0.05))
        track.append(_soundInterval(spec.get('pre_sound'), start_t, toon, duration))
    if spec.get('launch_sound'):
        start_t = _soundStartTime(spec, 'launch_sound', launch_default_t)
        track.append(_soundInterval(spec.get('launch_sound'), start_t, toon, _soundDuration(spec, 'launch_sound')))
    if hit_suit and spec.get('impact_sound'):
        start_t = _soundStartTime(spec, 'impact_sound', damage_t)
        track.append(_soundInterval(spec.get('impact_sound'), start_t, toon, _soundDuration(spec, 'impact_sound')))
    elif not hit_suit and spec.get('miss_sound'):
        start_t = _soundStartTime(spec, 'miss_sound', damage_t)
        track.append(_soundInterval(spec.get('miss_sound'), start_t, toon, _soundDuration(spec, 'miss_sound')))
    return track


def _buildSuitResponse(target, toon, battle, impact_time, hpbonus, hit_react_anim):
    suit = target['suit']
    hp = target.get('hp', 0)
    kbbonus = target.get('kbbonus', 0)
    died = target.get('died', 0)
    revived = target.get('revived', 0)
    left_suits = target.get('leftSuits', [])
    right_suits = target.get('rightSuits', [])

    if hp > 0:
        suit_response = Sequence()
        suit_response.append(Wait(impact_time))
        suit_response.append(Func(suit.showHpText, -hp, openEnded=0, attackTrack=globals().get(MOVIE_SPEC.get('track_constant', ''), THROW)))
        suit_response.append(Func(suit.updateHealthBar, hp))
        suit_response.append(ActorInterval(suit, hit_react_anim or 'pie-small-react'))
        bonus_track = Sequence(Wait(impact_time))
        if kbbonus > 0:
            bonus_track.append(Wait(0.75))
            bonus_track.append(Func(suit.showHpText, -kbbonus, 2, openEnded=0, attackTrack=globals().get(MOVIE_SPEC.get('track_constant', ''), THROW)))
        if hpbonus > 0:
            bonus_track.append(Wait(0.75))
            bonus_track.append(Func(suit.showHpText, -hpbonus, 1, openEnded=0, attackTrack=globals().get(MOVIE_SPEC.get('track_constant', ''), THROW)))
        if revived != 0:
            suit_response.append(MovieUtil.createSuitReviveTrack(suit, toon, battle))
        elif died != 0:
            suit_response.append(MovieUtil.createSuitDeathTrack(suit, toon, battle))
        else:
            suit_response.append(Func(suit.loop, 'neutral'))
        return Parallel(suit_response, bonus_track)

    return MovieUtil.createSuitDodgeMultitrack(impact_time, suit, left_suits, right_suits)


def _doSingleAttack(attack, delay, hit_count):
    toon = attack['toon']
    target = attack.get('target')
    if isinstance(target, list):
        target = target[0] if target else None
    if not target:
        return []

    suit = target['suit']
    battle = attack['battle']
    spec = _getLevelSpec(attack.get('level', 0))
    damage_t = _damageTime(spec)
    despawn_t = _frameTime(spec, 'prop_despawn_frame')
    hit_suit = target.get('hp', 0) > 0

    suit_pos = suit.getPos(battle)
    orig_pos, orig_hpr = battle.getActorPosHpr(toon)
    fallback_duration = max(despawn_t, damage_t + 0.5, 0.75)

    if spec.get('behavior') == 'hammer_melee':
        approach_t = max(_floatSpec(spec, 'approach_time', 1.0), 0.0)
        return_t = max(_floatSpec(spec, 'return_time', 1.0), 0.0)
        return_delay = max(_floatSpec(spec, 'return_delay', 0.25), 0.0)
        approach_distance = max(_floatSpec(spec, 'approach_distance', 5.5), 0.0)
        attack_pos = _calcMeleeAttackPos(toon, battle, suit_pos, approach_distance)
        impact_time = delay + approach_t + damage_t
        toon_track = Sequence(Wait(delay),
                              _moveToPointTrack(toon, battle, attack_pos, toon.getHpr(battle), approach_t),
                              Func(toon.headsUp, battle, suit_pos),
                              Parallel(_toonAnimInterval(toon, spec, fallback_duration),
                                       _makePropTrack(spec, toon, suit, battle)),
                              Func(_resetToonParts, toon),
                              Wait(return_delay),
                              _moveToPointTrack(toon, battle, orig_pos, orig_hpr, return_t),
                              Func(toon.loop, 'neutral'))
        prop_track = Wait(0.0)
        sound_track = Sequence(Wait(delay + approach_t), _makeSoundTrack(spec, hit_suit, toon))
    else:
        impact_time = delay + damage_t
        toon_track = Sequence(Wait(delay),
                              Func(toon.headsUp, battle, suit_pos),
                              _toonAnimInterval(toon, spec, fallback_duration),
                              Func(_resetToonParts, toon),
                              Func(toon.setHpr, battle, orig_hpr))
        prop_track = Sequence(Wait(delay), _makePropTrack(spec, toon, suit, battle))
        sound_track = Sequence(Wait(delay), _makeSoundTrack(spec, hit_suit, toon))

    suit_track = _buildSuitResponse(target, toon, battle, impact_time, attack.get('hpbonus', 0), spec.get('hit_react_anim'))

    if not hit_suit and delay > 0:
        return [toon_track, prop_track, sound_track]
    return [toon_track, prop_track, sound_track, suit_track]


def _chooseCamera(attacks, suit_attacks, cam_duration):
    camera_name = None
    for attack in attacks:
        spec = _getLevelSpec(attack.get('level', 0))
        camera_name = spec.get('camera')
        if camera_name:
            break
    if camera_name and hasattr(MovieCamera, 'customShotForAttacks'):
        custom_shot = MovieCamera.customShotForAttacks(attacks, cam_duration, camera_name)
        if custom_shot:
            return custom_shot
    if camera_name == 'squirt':
        return MovieCamera.chooseSquirtShot(attacks, suit_attacks, cam_duration)
    if camera_name == 'hammer' and hasattr(MovieCamera, 'chooseHammerShot'):
        return MovieCamera.chooseHammerShot(attacks, cam_duration, min(2.0, cam_duration))
    if camera_name in ('boom-wide', 'battle-wide', 'wide') and hasattr(MovieCamera, 'heldShot'):
        return MovieCamera.heldShot(24, 0, 5.2, 89, -8, 0, cam_duration, 'boomWideShot')
    if camera_name == 'lure-side' and hasattr(MovieCamera, 'allGroupLowShot'):
        return MovieCamera.allGroupLowShot(None, cam_duration)
    if camera_name == 'drop':
        return MovieCamera.chooseDropShot(attacks, suit_attacks, cam_duration)
    return MovieCamera.chooseThrowShot(attacks, suit_attacks, cam_duration)
'''


class MovieEditorError(Exception):
    pass


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def backup_file(path: Path) -> Path:
    backup = path.with_suffix(path.suffix + ".movie_editor_backup")
    shutil.copy2(path, backup)
    return backup


def require_project_root(root: Path) -> None:
    if not (root / "toontown" / "battle").is_dir():
        raise MovieEditorError("Select the folder that contains toontown/battle.")


def battle_dir(root: Path) -> Path:
    return root / "toontown" / "battle"


def resolve_preview_python(root: Path) -> Path:
    """Prefer the repo-configured Panda ppython for preview subprocesses."""
    candidates: List[Path] = []
    ppython_file = root / "PPYTHON_PATH"
    if ppython_file.exists():
        try:
            configured = read_text(ppython_file).strip().splitlines()[0].strip()
            if configured:
                candidates.append(Path(configured))
        except Exception:
            pass

    current = Path(sys.executable)
    candidates.append(current)

    for candidate in candidates:
        if candidate.exists():
            return candidate
        if candidate.name.lower() == "ppython.exe":
            sibling_python = candidate.with_name("python.exe")
            if sibling_python.exists():
                return sibling_python
    return current


def parse_literal_assignments(path: Path) -> List[ConstantAssignment]:
    source = read_text(path)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise MovieEditorError(f"Could not parse {path}: {exc}") from exc

    rows: List[ConstantAssignment] = []
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
            continue
        name = node.targets[0].id
        if name.startswith("__"):
            continue
        try:
            ast.literal_eval(node.value)
        except Exception:
            # Keep the editor safe: only values that can be literal-evaluated are
            # rewritten.  Derived expressions can still be changed by hand.
            continue
        segment = ast.get_source_segment(source, node.value) or ""
        rows.append(ConstantAssignment(name, segment.strip(), node.lineno, getattr(node, "end_lineno", node.lineno)))
    return rows


def replace_assignment_values(path: Path, replacements: Dict[str, str]) -> None:
    source = read_text(path)
    rows = parse_literal_assignments(path)
    row_map = {row.name: row for row in rows}
    lines = source.splitlines()
    for name, value_source in sorted(replacements.items(), key=lambda item: row_map[item[0]].lineno, reverse=True):
        row = row_map.get(name)
        if not row:
            raise MovieEditorError(f"Could not find literal assignment for {name}.")
        try:
            ast.parse(f"_value = {value_source}\n")
        except SyntaxError as exc:
            raise MovieEditorError(f"{name} is not valid Python value syntax: {exc}") from exc
        new_line = f"{name} = {value_source.strip()}"
        lines[row.lineno - 1:row.end_lineno] = new_line.splitlines()
    backup_file(path)
    write_text(path, "\n".join(lines) + "\n")


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def _assign_name(node: ast.AST) -> str:
    if not isinstance(node, ast.Assign) or not node.targets:
        return ""
    target = node.targets[0]
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return _call_name(target)
    return ""


def _nearest_stack_node(stack: Sequence[ast.AST], node_type: object) -> Optional[ast.AST]:
    for node in reversed(stack):
        if isinstance(node, node_type):
            return node
    return None


def _is_docstring_constant(node: ast.Constant, stack: Sequence[ast.AST]) -> bool:
    if len(stack) < 2:
        return False
    expr = stack[-1]
    owner = stack[-2]
    if not isinstance(expr, ast.Expr):
        return False
    if not isinstance(owner, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    return bool(getattr(owner, "body", None)) and owner.body[0] is expr


def _source_item_label(node: ast.Constant, stack: Sequence[ast.AST]) -> str:
    for parent in reversed(stack):
        if isinstance(parent, (ast.Tuple, ast.List)):
            for index, item in enumerate(parent.elts):
                if item is node:
                    return f"[{index}]"
        if isinstance(parent, ast.Dict):
            for key, value in zip(parent.keys, parent.values):
                if key is node:
                    return "{key}"
                if value is node:
                    if isinstance(key, ast.Constant):
                        return f"[{key.value!r}]"
                    return "{value}"
    return ""


def _source_ref_kind(value: str, stack: Sequence[ast.AST]) -> str:
    lower_value = value.lower()
    call = _nearest_stack_node(stack, ast.Call)
    call_name = _call_name(call.func).lower() if isinstance(call, ast.Call) else ""
    assign = _nearest_stack_node(stack, ast.Assign)
    assign_name = _assign_name(assign).lower() if isinstance(assign, ast.Assign) else ""
    keyword = _nearest_stack_node(stack, ast.keyword)
    keyword_name = keyword.arg.lower() if isinstance(keyword, ast.keyword) and keyword.arg else ""

    if lower_value.endswith(SOUND_EXTENSIONS) or "sound" in assign_name or "sound" in call_name:
        return "Sound"
    if lower_value.endswith(MODEL_EXTENSIONS) or lower_value.startswith("phase_") or "/models/" in lower_value:
        return "Model / Path"
    effect_name = bool(re.search(r"(^|[_.])(effect|effects|fx)($|[_.])", call_name))
    effect_assign = bool(re.search(r"(^|_)(effect|effects|fx)($|_)", assign_name))
    if "particle" in call_name or "particle" in assign_name or effect_name or effect_assign:
        return "FX / Particle"
    if keyword_name in ("file", "config") and ("particle" in call_name or effect_name):
        return "FX / Particle"
    if "getprop" in call_name or "prop" in assign_name or assign_name in ("objects", "pieNames".lower(), "hammerNames".lower()):
        return "Prop"
    if any(token in call_name for token in ("actorinterval", ".loop", ".pose", ".pingpong", ".play")):
        return "Animation"
    if "anim" in assign_name or "animation" in assign_name:
        return "Animation"
    if "camera" in call_name or "shot" in call_name:
        return "Camera"
    return "Text / Other"


def _numeric_source_ref_kind(stack: Sequence[ast.AST]) -> str:
    call = _nearest_stack_node(stack, ast.Call)
    call_name = _call_name(call.func).lower() if isinstance(call, ast.Call) else ""
    assign = _nearest_stack_node(stack, ast.Assign)
    assign_name = _assign_name(assign).lower() if isinstance(assign, ast.Assign) else ""
    timing_words = (
        "wait", "lerp", "interval", "duration", "delay", "time", "frame", "fps",
        "scale", "pos", "hpr", "point", "vec", "offset", "distance", "height",
    )
    if any(word in call_name for word in timing_words) or any(word in assign_name for word in timing_words):
        return "Number / Timing"
    return "Number / Timing"


def scan_source_references(path: Path) -> List[SourceReference]:
    source = read_text(path)
    lines = source.splitlines()
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise MovieEditorError(f"Could not parse {path}: {exc}") from exc

    rows: List[SourceReference] = []
    stack: List[ast.AST] = []

    class Visitor(ast.NodeVisitor):
        def visit(self, node):  # type: ignore[override]
            stack.append(node)
            try:
                return super().visit(node)
            finally:
                stack.pop()

        def visit_Constant(self, node: ast.Constant):  # type: ignore[override]
            if isinstance(node.value, bool) or node.value is None:
                return
            is_string = isinstance(node.value, str)
            is_number = isinstance(node.value, (int, float))
            if not is_string and not is_number:
                return
            if is_string and not node.value:
                return
            if is_string and _is_docstring_constant(node, stack[:-1]):
                return
            end_lineno = getattr(node, "end_lineno", node.lineno)
            end_col = getattr(node, "end_col_offset", node.col_offset)
            if node.lineno != end_lineno:
                return
            context = lines[node.lineno - 1].strip() if 0 <= node.lineno - 1 < len(lines) else ""
            function = _nearest_stack_node(stack[:-1], (ast.FunctionDef, ast.AsyncFunctionDef))
            assign = _nearest_stack_node(stack[:-1], ast.Assign)
            constant_name = _assign_name(assign) if isinstance(assign, ast.Assign) else ""
            item_label = _source_item_label(node, stack[:-1])
            ref_id = f"{node.lineno}:{node.col_offset}:{end_lineno}:{end_col}:{len(rows)}"
            value = str(node.value) if is_string else repr(node.value)
            rows.append(SourceReference(
                ref_id=ref_id,
                kind=_source_ref_kind(node.value, stack[:-1]) if is_string else _numeric_source_ref_kind(stack[:-1]),
                value=value,
                lineno=node.lineno,
                col_offset=node.col_offset,
                end_lineno=end_lineno,
                end_col_offset=end_col,
                function_name=function.name if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) else "",
                constant_name=constant_name,
                item_label=item_label,
                context=context,
            ))

    Visitor().visit(tree)
    return rows


def replace_source_references(path: Path, replacements: Dict[str, str]) -> None:
    if not replacements:
        return
    rows = scan_source_references(path)
    row_map = {row.ref_id: row for row in rows}
    source = read_text(path)
    lines = source.splitlines()
    for ref_id, new_value in sorted(
        replacements.items(),
        key=lambda item: (row_map[item[0]].lineno, row_map[item[0]].col_offset),
        reverse=True,
    ):
        row = row_map.get(ref_id)
        if not row:
            raise MovieEditorError(f"Could not find source reference {ref_id}. Reload the file and try again.")
        if row.lineno != row.end_lineno:
            raise MovieEditorError("Multi-line string references are not edited by this tool yet.")
        line = lines[row.lineno - 1]
        if row.kind == "Number / Timing":
            try:
                ast.parse(f"_value = {new_value}\n")
            except SyntaxError as exc:
                raise MovieEditorError(f"{new_value!r} is not valid Python number/expression syntax: {exc}") from exc
            replacement = str(new_value).strip()
        else:
            replacement = repr(str(new_value))
        lines[row.lineno - 1] = line[:row.col_offset] + replacement + line[row.end_col_offset:]
    backup_file(path)
    write_text(path, "\n".join(lines) + "\n")


def find_assignment_span(path: Path, assignment_name: str) -> Tuple[int, int]:
    source = read_text(path)
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == assignment_name:
                return node.lineno, getattr(node, "end_lineno", node.lineno)
    raise MovieEditorError(f"Could not find assignment named {assignment_name} in {path}.")


def load_props(path: Path) -> List[PropEntry]:
    source = read_text(path)
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == "Props" for t in node.targets):
            continue
        raw = ast.literal_eval(node.value)
        return [PropEntry.from_tuple(item) for item in raw]
    raise MovieEditorError(f"Could not find Props tuple in {path}.")


def save_props(path: Path, entries: Sequence[PropEntry]) -> None:
    lineno, end_lineno = find_assignment_span(path, "Props")
    source = read_text(path)
    lines = source.splitlines()
    tuples = tuple(entry.to_tuple() for entry in entries)
    formatted = pprint.pformat(tuples, width=100)
    replacement = "Props = " + formatted
    backup_file(path)
    lines[lineno - 1:end_lineno] = replacement.splitlines()
    write_text(path, "\n".join(lines) + "\n")


def make_spec_block(spec: dict) -> str:
    data = json.dumps(spec, indent=2, sort_keys=True)
    return SPEC_BEGIN + "\n" + data + "\n" + SPEC_END


def extract_spec_from_text(source: str) -> Optional[dict]:
    start = source.find(SPEC_BEGIN)
    end = source.find(SPEC_END)
    if start < 0 or end < 0 or end <= start:
        return None
    raw = source[start + len(SPEC_BEGIN):end].strip()
    return json.loads(raw)


def load_movie_spec(path: Path) -> Optional[dict]:
    if not path.exists():
        return None
    return extract_spec_from_text(read_text(path))


def _eval_static_expr(node: ast.AST, constants: Dict[str, object]) -> object:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Tuple):
        return tuple(_eval_static_expr(item, constants) for item in node.elts)
    if isinstance(node, ast.List):
        return [_eval_static_expr(item, constants) for item in node.elts]
    if isinstance(node, ast.Dict):
        return {
            _eval_static_expr(key, constants): _eval_static_expr(value, constants)
            for key, value in zip(node.keys, node.values)
            if key is not None
        }
    if isinstance(node, ast.Name):
        if node.id in constants:
            return constants[node.id]
        raise ValueError(node.id)
    if isinstance(node, ast.UnaryOp):
        value = _eval_static_expr(node.operand, constants)
        if isinstance(node.op, ast.UAdd):
            return +value
        if isinstance(node.op, ast.USub):
            return -value
    if isinstance(node, ast.BinOp):
        left = _eval_static_expr(node.left, constants)
        right = _eval_static_expr(node.right, constants)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
    raise ValueError(type(node).__name__)


def static_constant_map(path: Path) -> Dict[str, object]:
    """Read literal and simple derived constants without importing game modules."""
    if not path.exists():
        return {}
    try:
        tree = ast.parse(read_text(path))
    except Exception:
        return {}

    constants: Dict[str, object] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                constants[node.targets[0].id] = _eval_static_expr(node.value, constants)
            except Exception:
                continue
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and isinstance(node.op, ast.Add):
            try:
                constants[node.target.id] = constants[node.target.id] + _eval_static_expr(node.value, constants)
            except Exception:
                continue
    return constants


def battle_globals_constants(root: Optional[Path]) -> Dict[str, object]:
    if root is None:
        return {}
    return static_constant_map(root / "toontown" / "toonbase" / "ToontownBattleGlobals.py")


def source_gag_level_count(root: Optional[Path] = None) -> int:
    registry_count = registry_level_count(root)
    if registry_count:
        return registry_count
    constants = battle_globals_constants(root)
    try:
        return int(constants.get("MAX_LEVEL_INDEX", DEFAULT_GAG_LEVEL_COUNT - 1)) + 1
    except Exception:
        return DEFAULT_GAG_LEVEL_COUNT


def source_new_gag_level_indexes(root: Optional[Path] = None) -> Tuple[int, ...]:
    registry_indexes = registry_new_gag_level_indexes(root)
    if registry_indexes is not None:
        return registry_indexes
    constants = battle_globals_constants(root)
    raw_indexes = constants.get("NEW_GAG_LEVEL_INDEXES", DEFAULT_NEW_GAG_LEVEL_INDEXES)
    if not isinstance(raw_indexes, (list, tuple)):
        return DEFAULT_NEW_GAG_LEVEL_INDEXES
    try:
        return tuple(sorted(int(index) for index in raw_indexes))
    except Exception:
        return DEFAULT_NEW_GAG_LEVEL_INDEXES


def source_gag_level(root: Optional[Path], final_level: int) -> int:
    source_level = int(final_level)
    for insert_index in source_new_gag_level_indexes(root):
        if final_level > insert_index:
            source_level -= 1
    return max(0, source_level)


def track_name_for_value(constants: Dict[str, object], track_value: object) -> str:
    for name, value in constants.items():
        if name.endswith("_TRACK") and value == track_value:
            return name[:-len("_TRACK")]
    return DEFAULT_PLACEHOLDER_GAG_TRACK


def placeholder_gag(root: Optional[Path] = None) -> Tuple[str, int]:
    registry_placeholder = registry_placeholder_gag(root)
    if registry_placeholder is not None:
        return registry_placeholder
    constants = battle_globals_constants(root)
    track_value = constants.get("PLACEHOLDER_GAG_TRACK")
    level_value = constants.get("PLACEHOLDER_GAG_LEVEL", DEFAULT_PLACEHOLDER_GAG_LEVEL)
    track_name = track_name_for_value(constants, track_value) if track_value is not None else DEFAULT_PLACEHOLDER_GAG_TRACK
    try:
        level = int(level_value)
    except Exception:
        level = DEFAULT_PLACEHOLDER_GAG_LEVEL
    return (track_name, level)


def resolve_source_movie_level(root: Optional[Path], track: str, final_level: int) -> Tuple[str, int]:
    if final_level in source_new_gag_level_indexes(root):
        return placeholder_gag(root)
    return (track, source_gag_level(root, final_level))


def infer_track_from_movie_names(module_name: str, function_name: str = "", fallback: str = "") -> str:
    module = module_name.strip().removesuffix(".py")
    function = function_name.strip()
    for track, (preset_module, preset_function) in TRACK_PRESETS.items():
        if module == preset_module or function == preset_function:
            return track
    fallback = fallback.strip().upper()
    if fallback:
        return fallback
    if module.startswith("Movie") and len(module) > len("Movie"):
        return re.sub(r"[^A-Za-z0-9_]", "", module[len("Movie"):]).upper()
    return "MAGIC"


def _level_value(value: object, level_index: int, default: str = "") -> str:
    if isinstance(value, (list, tuple)):
        if not value:
            return default
        return str(value[min(level_index, len(value) - 1)])
    if value is None:
        return default
    return str(value)


def _level_number(value: object, level_index: int, default: object = 0) -> object:
    if isinstance(value, (list, tuple)):
        if not value:
            return default
        return value[min(level_index, len(value) - 1)]
    return default if value is None else value


def _constant_sequence_item(constants: Dict[str, object], name: str, level_index: int) -> str:
    value = constants.get(name)
    if isinstance(value, (list, tuple)) and value:
        return str(value[min(level_index, len(value) - 1)])
    if isinstance(value, str):
        return value
    return ""


def _constant_string(constants: Dict[str, object], name: str, default: str = "") -> str:
    value = constants.get(name)
    return value if isinstance(value, str) else default


def _constant_float(constants: Dict[str, object], name: str, default: float) -> float:
    value = constants.get(name)
    try:
        return float(value)
    except Exception:
        return default


def _constant_int(constants: Dict[str, object], name: str, default: int) -> int:
    value = constants.get(name)
    try:
        return int(round(float(value)))
    except Exception:
        return default


def _frames(seconds: object, fps: float = 24.0, default: int = 0) -> int:
    try:
        return max(0, int(round(float(seconds) * float(fps))))
    except Exception:
        return default


def _stock_prop_for_level(track: str, level_index: int, root: Optional[Path] = None) -> str:
    track = track.upper()
    registry_level = registry_level_data(root, track, level_index)
    registry_prop = registry_level.get("prop") or registry_level.get("static_prop")
    if registry_prop:
        return str(registry_prop)
    constants = battle_globals_constants(root)
    av_props = constants.get("AvProps")
    track_value = constants.get(f"{track}_TRACK")
    if isinstance(av_props, (list, tuple)) and isinstance(track_value, int) and 0 <= track_value < len(av_props):
        try:
            row = av_props[track_value]
            raw = str(row[min(max(0, level_index), len(row) - 1)])
            return AV_PROP_TO_EDITOR_PROP.get(raw, raw)
        except Exception:
            pass
    if track == "THROW":
        return _level_value(THROW_PROPS, level_index)
    if track == "HAMMER":
        return _level_value(HAMMER_PROPS, level_index)
    try:
        track_index = STOCK_TRACK_ORDER.index(track)
        raw = STOCK_AV_PROPS[track_index][min(level_index, len(STOCK_AV_PROPS[track_index]) - 1)]
        return AV_PROP_TO_EDITOR_PROP.get(raw, raw)
    except Exception:
        return ""


def _copy_constant_dict(value: object) -> Optional[dict]:
    if isinstance(value, dict):
        return json.loads(json.dumps(value))
    return None


def _new_inferred_level(track: str, level_index: int, root: Optional[Path] = None) -> dict:
    level = dict(DEFAULT_LEVEL_SPEC)
    level["camera"] = TRACK_DEFAULT_CAMERA.get(track, "throw")
    level["toon_anim"] = _level_value(TRACK_DEFAULT_TOON_ANIMS.get(track, "throw"), level_index, "throw")
    level["static_prop"] = _stock_prop_for_level(track, level_index, root)
    if track == "DROP":
        level["hit_react_anim"] = "drop-react"
    elif track in ("TRAP", "FIRE"):
        level["hit_react_anim"] = "flatten"
    elif track == "SQUIRT":
        level["hit_react_anim"] = "squirt-small-react"
    else:
        level["hit_react_anim"] = "pie-small-react"
    return level


def _apply_common_inferred_sounds(level: dict, constants: Dict[str, object], track: str, level_index: int) -> None:
    hit_sound = _constant_sequence_item(constants, "hitSoundFiles", level_index)
    miss_sound = _constant_sequence_item(constants, "missSoundFiles", level_index)
    sound = _constant_sequence_item(constants, "soundFiles", level_index)
    appear_sound = _constant_sequence_item(constants, "appearSoundFiles", level_index)

    if hit_sound:
        level["impact_sound"] = hit_sound
    if miss_sound:
        level["miss_sound"] = miss_sound
    if appear_sound:
        level["pre_sound"] = appear_sound
    if sound:
        if track in ("HEAL", "SOUND", "LURE"):
            level["launch_sound"] = sound
        elif not level.get("impact_sound"):
            level["impact_sound"] = sound


def _set_sound_timing_defaults(level: dict, constants: Dict[str, object], track: str, level_index: int) -> None:
    """Expose the movie's effective sound cue timings as editable fields.

    The old editor only let the user pick the sound file.  These defaults make
    the current behavior visible in frames, then generated/registry-driven
    movies can move each cue independently.
    """
    fps = float(level.get("fps") or 24.0)
    spawn_frame = int(float(level.get("prop_spawn_frame", 1) or 0))
    swap_frame = int(float(level.get("prop_swap_frame", 0) or 0))
    damage_frame = int(float(level.get("damage_frame", 36) or 0))
    launch_frame = swap_frame if swap_frame > 0 else spawn_frame

    track = str(track or "").upper()
    pre_frame = spawn_frame
    impact_frame = damage_frame
    miss_frame = damage_frame

    if track == "DROP":
        button_pressed = _constant_float(constants, "tButtonPressed", 2.44)
        object_appears = _constant_float(constants, "tObjectAppears", 4.3)
        pre_frame = _frames(button_pressed - 0.3, fps, max(spawn_frame - 7, 0))
        launch_frame = _frames(button_pressed + 0.37, fps, pre_frame + 16)
        impact_frame = _frames(object_appears, fps, damage_frame)
        miss_frame = impact_frame
        _set_level_default(level, "pre_sound_duration", 0.67)
        _set_level_default(level, "launch_sound", "incoming_whistleALT.ogg")
        _set_level_default(level, "launch_sound_duration", 1.5)
    elif track == "SOUND":
        sound_frame = _frames(constants.get("tSound", 2.45), fps, 59)
        react_frame = _frames(constants.get("tSuitReact", 2.8), fps, damage_frame)
        pre_frame = spawn_frame
        launch_frame = sound_frame
        impact_frame = react_frame
        miss_frame = react_frame
    elif track == "THROW":
        _set_level_default(level, "launch_sound", "AA_pie_throw_only.ogg")
        launch_frame = _frames(constants.get("tPieLeavesHand", 2.7), fps, launch_frame)
        impact_frame = launch_frame
        miss_frame = _frames(constants.get("tSuitDodges", 2.45), fps, damage_frame)
    elif track == "BOOM":
        pre_frame = spawn_frame
        launch_frame = swap_frame if swap_frame > 0 else spawn_frame
        impact_frame = damage_frame
        miss_frame = damage_frame
    elif track == "HAMMER":
        pre_frame = spawn_frame
        launch_frame = spawn_frame
        impact_frame = damage_frame
        miss_frame = damage_frame

    level["pre_sound_frame"] = pre_frame
    level["launch_sound_frame"] = launch_frame
    level["impact_sound_frame"] = impact_frame
    level["miss_sound_frame"] = miss_frame


def _apply_track_inference(level: dict, constants: Dict[str, object], track: str, level_index: int) -> None:
    fps = _constant_float(constants, f"{track.lower()}AnimFps", 24.0)
    level["fps"] = fps

    if track == "THROW":
        launch_frame = _frames(constants.get("tPieLeavesHand", 2.7), 24.0, 65)
        damage_frame = _frames(constants.get("tPieHitsSuit", 3.0), 24.0, 72)
        shrink_frames = _frames(constants.get("tPieShrink", 0.7), 24.0, 17)
        level.update(prop_spawn_frame=launch_frame, damage_frame=damage_frame, prop_despawn_frame=damage_frame + shrink_frames)
    elif track == "SQUIRT":
        damage_frames = (58, 48, 48, 54, 76, 82, 90)
        level.update(prop_spawn_frame=1, damage_frame=_level_number(damage_frames, level_index, 58), prop_despawn_frame=112)
        if level_index >= 5:
            level["hit_react_anim"] = "soak"
    elif track == "DROP":
        objects = constants.get("objects")
        if isinstance(objects, (list, tuple)) and objects:
            level["static_prop"] = str(objects[min(level_index, len(objects) - 1)])
        button_frame = _frames(constants.get("tButtonPressed", 2.44), 24.0, 59)
        damage_frame = _frames(constants.get("tObjectAppears", 4.3), 24.0, 103)
        level.update(prop_spawn_frame=button_frame, damage_frame=damage_frame, prop_despawn_frame=damage_frame + 24)
    elif track == "SOUND":
        sound_frame = _frames(constants.get("tSound", 2.45), 24.0, 59)
        react_frame = _frames(constants.get("tSuitReact", 2.8), 24.0, 67)
        level.update(prop_spawn_frame=1, damage_frame=react_frame, prop_despawn_frame=sound_frame + 30)
        if level_index == 6:
            level["hit_react_anim"] = "flail"
    elif track == "HEAL":
        heal_frames = (54, 54, 78, 82, 76, 92, 132)
        despawn_frames = (112, 116, 130, 154, 128, 176, 228)
        level.update(prop_spawn_frame=1, damage_frame=_level_number(heal_frames, level_index, 72), prop_despawn_frame=_level_number(despawn_frames, level_index, 120))
    elif track == "TRAP":
        damage_frames = (84, 88, 88, 96, 100, 104, 132)
        level.update(prop_spawn_frame=1, damage_frame=_level_number(damage_frames, level_index, 96), prop_despawn_frame=_level_number(damage_frames, level_index, 96) + 48)
        if level["static_prop"] in ("rake", "marbles", "tnt", "traintrack"):
            level["animated_prop"] = level["static_prop"]
            level["prop_anim"] = level["static_prop"]
        sound_preset = TRAP_SOUND_PRESETS[min(level_index, len(TRAP_SOUND_PRESETS) - 1)]
        for key, value in sound_preset.items():
            if not level.get(key):
                level[key] = value
    elif track == "LURE":
        level.update(prop_spawn_frame=1, damage_frame=84, prop_despawn_frame=160)
        if level["static_prop"] in ("1dollar", "5dollar", "10dollar", "hypno-goggles"):
            level["animated_prop"] = level["static_prop"]
            level["prop_anim"] = level["static_prop"]
    elif track == "FIRE":
        level.update(static_prop="button", animated_prop="kapow", prop_anim="kapow", prop_spawn_frame=1, damage_frame=84, prop_despawn_frame=132)


def _apply_hammer_inference(level: dict, constants: Dict[str, object], level_index: int) -> None:
    fps = _constant_float(constants, "hammerAnimFps", 24.0)
    level["fps"] = fps
    level["toon_anim"] = _constant_string(constants, "hammerUseAnim", "hammer-use")
    level["static_prop"] = _level_value(HAMMER_PROPS, level_index)
    level["camera"] = "hammer"
    level["behavior"] = "hammer_melee"
    level["approach_time"] = _constant_float(constants, "tHammerRunToSuit", 1.0)
    level["return_time"] = _constant_float(constants, "tHammerRunBack", 1.0)
    level["return_delay"] = _constant_float(constants, "tHammerReturnDelay", 0.25)
    level["approach_distance"] = _constant_float(constants, "hammerSuitDistance", 5.5)
    level["prop_spawn_frame"] = _constant_int(constants, "hammerPulloutFrame", 32)
    level["damage_frame"] = _constant_int(constants, "hammerDamageFrame", 108)
    level["prop_despawn_frame"] = level["damage_frame"] + 24
    level["hit_react_anim"] = "drop-react"

    if level_index == _constant_int(constants, "toySqueakHammerLevel", 0):
        level["impact_sound"] = _constant_string(constants, "toySqueakHammerSqueakSoundFile", "hammer_squeak.ogg")
    elif level_index in (
        _constant_int(constants, "woodenMalletLevel", 1),
        _constant_int(constants, "cheeseHammerLevel", 2),
    ):
        level["pre_sound"] = _constant_string(constants, "woodenMalletPulloutSoundFile", "HG_wooden_mallet_pullout.ogg")
        level["impact_sound"] = _constant_string(constants, "woodenMalletBonkSoundFile", "hammer_bonk.ogg")
    elif level_index == _constant_int(constants, "sledgeHammerLevel", 3):
        level["pre_sound"] = _constant_string(constants, "woodenMalletPulloutSoundFile", "HG_wooden_mallet_pullout.ogg")
        level["impact_sound"] = _constant_string(constants, "sledgeHammerHitSoundFile", "HG_sledge_hit.ogg")

    anim_paths = _copy_constant_dict(constants.get("hammerUseAnimPaths"))
    if anim_paths:
        level["toon_anim_paths"] = anim_paths
    part_lods = _copy_constant_dict(constants.get("hammerPartLods"))
    if part_lods:
        level["toon_anim_lods"] = part_lods


def _apply_boom_inference(level: dict, constants: Dict[str, object]) -> None:
    fps = _constant_float(constants, "boomAnimFps", 24.0)
    swap_frame = _constant_int(constants, "boomAnimatedPropSwapFrame", 104)
    damage_after_swap = _constant_int(constants, "boomBottleRocketPropDamageFrame", 43)
    damage_frame = swap_frame + damage_after_swap
    level.update(
        fps=fps,
        toon_anim=_constant_string(constants, "boomFirecrackerAnim", "firecracker_use"),
        static_prop=_constant_string(constants, "boomStaticBottleRocketProp", "bottlerocket-static"),
        animated_prop=_constant_string(constants, "boomAnimatedBottleRocketProp", "bottlerocket"),
        prop_anim=_constant_string(constants, "boomBottleRocketAnim", "bottlerocket"),
        prop_spawn_frame=_constant_int(constants, "boomPropAppearsFrame", 11),
        prop_swap_frame=swap_frame,
        damage_frame=damage_frame,
        prop_despawn_frame=damage_frame + 24,
        pre_sound=_constant_string(constants, "boomFuseSoundFile", "BG_firecracker_fuse.ogg"),
        launch_sound=_constant_string(constants, "boomLaunchSoundFile", "firework_whistle_01.ogg"),
        impact_sound=_constant_string(constants, "boomExplosionSoundFile", "firework_explosion_01.ogg"),
        hit_react_anim="flail",
        camera="hammer",
    )
    anim_paths_by_size = constants.get("boomAnimPathsBySize")
    if isinstance(anim_paths_by_size, dict):
        large_paths = anim_paths_by_size.get("large")
        if isinstance(large_paths, dict):
            level["toon_anim_paths"] = json.loads(json.dumps(large_paths))
    part_lods = _copy_constant_dict(constants.get("boomPartLods"))
    if part_lods:
        level["toon_anim_lods"] = part_lods


def _registry_movie_block(registry_level: dict) -> dict:
    movie_data = registry_level.get("movie") if isinstance(registry_level, dict) else None
    return movie_data if isinstance(movie_data, dict) else {}


def _registry_level_has_real_gag(registry_level: dict) -> bool:
    if not isinstance(registry_level, dict):
        return False
    if str(registry_level.get("prop") or "").strip():
        return True
    if str(registry_level.get("icon") or "").strip():
        return True
    if _registry_movie_block(registry_level):
        return True
    return False


def _registered_actor_prop_keys(root: Optional[Path]) -> set:
    if not root:
        return set()
    keys = set()
    try:
        for entry in load_props(battle_dir(root) / "BattleProps.py"):
            if entry.anim:
                keys.add(entry.key)
    except Exception:
        pass
    try:
        _static_assets, actor_assets = scan_prop_asset_entries(root)
        keys.update(actor_assets.keys())
    except Exception:
        pass
    return keys


def _clear_cross_track_placeholder_values(level: dict, root: Optional[Path], target_track: str, final_level: int) -> dict:
    """Keep borrowed source timing, but do not let placeholder THROW art/sounds
    masquerade as the selected custom gag track. Inserted custom levels borrow
    a source movie for frame timing only; camera, Toon action, hit react, and
    sounds should come from the requested track or its registry movie block.
    """
    target_track = str(target_track or "").upper()
    defaults = _new_inferred_level(target_track, final_level, root)
    for key in ("camera", "toon_anim", "hit_react_anim", "behavior", "flight_target"):
        value = defaults.get(key)
        if value not in (None, ""):
            level[key] = value
    for key in ("pre_sound", "launch_sound", "impact_sound", "miss_sound"):
        level[key] = ""
    if target_track == "DROP":
        # Inserted Drop slots often borrow THROW Level 1 as a placeholder source.
        # Keep only a rough timing scaffold, then switch all visible movie/sound
        # defaults back to Drop semantics so the editor does not show cupcake/tart
        # timing for a bell/sign/etc.
        level.update(
            toon_anim="pushbutton",
            camera="drop",
            hit_react_anim="drop-react",
            prop_spawn_frame=59,
            damage_frame=103,
            prop_despawn_frame=127,
            pre_sound="AA_drop_trigger_box.ogg",
            launch_sound="incoming_whistleALT.ogg",
            impact_sound="",
            miss_sound="",
            pre_sound_frame=51,
            launch_sound_frame=67,
            impact_sound_frame=103,
            miss_sound_frame=103,
            pre_sound_duration=0.67,
            launch_sound_duration=1.5,
        )
    elif target_track == "SOUND":
        level.update(
            toon_anim="sound",
            camera="sound",
            prop_spawn_frame=1,
            damage_frame=67,
            prop_despawn_frame=89,
            pre_sound_frame=1,
            launch_sound_frame=59,
            impact_sound_frame=67,
            miss_sound_frame=67,
        )
    elif target_track == "SQUIRT":
        level.update(
            toon_anim="water-gun",
            camera="squirt",
            hit_react_anim="squirt-small-react",
            prop_spawn_frame=1,
            damage_frame=54,
            prop_despawn_frame=112,
            pre_sound="",
            launch_sound="",
            impact_sound="AA_squirt_neonwatergun.ogg",
            miss_sound="AA_squirt_neonwatergun_miss.ogg",
            pre_sound_frame=1,
            launch_sound_frame=1,
            impact_sound_frame=54,
            miss_sound_frame=54,
        )
    elif target_track == "THROW":
        level.update(
            toon_anim="throw",
            camera="throw",
            prop_spawn_frame=65,
            damage_frame=72,
            prop_despawn_frame=89,
            launch_sound="AA_pie_throw_only.ogg",
            launch_sound_frame=65,
            impact_sound_frame=65,
            miss_sound_frame=59,
        )
    return level


def _apply_movie_sound_aliases(level: dict, movie_data: dict, track: str = "") -> None:
    if not isinstance(movie_data, dict):
        return
    if movie_data.get("appear_sfx"):
        level["pre_sound"] = str(movie_data.get("appear_sfx"))
    if movie_data.get("attack_sfx"):
        # SOUND movies fire the attack SFX as the instrument/launch sound, not
        # as a throw-style impact sound. Keeping it here avoids showing the
        # placeholder tart hit sound on custom sound gags.
        level["launch_sound"] = str(movie_data.get("attack_sfx"))
    if movie_data.get("impact_sfx"):
        level["impact_sound"] = str(movie_data.get("impact_sfx"))
    if movie_data.get("miss_sfx"):
        level["miss_sound"] = str(movie_data.get("miss_sfx"))
    try:
        fps = float(level.get("fps") or 24.0)
    except Exception:
        fps = 24.0
    if movie_data.get("appear_start") not in (None, "") and "pre_sound_frame" not in movie_data:
        try:
            level["pre_sound_frame"] = int(round(float(movie_data.get("appear_start")) * fps))
        except Exception:
            pass
    if movie_data.get("attack_start") not in (None, "") and "launch_sound_frame" not in movie_data:
        try:
            level["launch_sound_frame"] = int(round(float(movie_data.get("attack_start")) * fps))
        except Exception:
            pass
    if movie_data.get("sfx_duration") not in (None, "") and "launch_sound_duration" not in movie_data:
        try:
            level["launch_sound_duration"] = float(movie_data.get("sfx_duration"))
        except Exception:
            pass


def apply_reverse_movie_aliases(level: dict) -> None:
    """The editor's sound/prop fields are the master copy for values that
    stock/custom movie code reads under alias keys (appear_sfx, attack_sfx,
    pie_name, anim_name, ...). Loading maps the alias into the editor field;
    this writes edits back so the runtime actually plays the new value.
    Only aliases already present on the level are touched."""
    if not isinstance(level, dict):
        return
    if "appear_sfx" in level:
        level["appear_sfx"] = str(level.get("pre_sound") or "")
    if "attack_sfx" in level:
        level["attack_sfx"] = str(level.get("launch_sound") or "")
    if "impact_sfx" in level:
        level["impact_sfx"] = str(level.get("impact_sound") or "")
    if "miss_sfx" in level:
        level["miss_sfx"] = str(level.get("miss_sound") or "")
    try:
        fps = float(level.get("fps") or 24.0) or 24.0
    except Exception:
        fps = 24.0
    if "appear_start" in level:
        try:
            level["appear_start"] = round(float(level.get("pre_sound_frame") or 0) / fps, 3)
        except Exception:
            pass
    if "attack_start" in level:
        try:
            level["attack_start"] = round(float(level.get("launch_sound_frame") or 0) / fps, 3)
        except Exception:
            pass
    if "sfx_duration" in level:
        duration = level.get("launch_sound_duration")
        if duration in (None, ""):
            level.pop("sfx_duration", None)
        else:
            try:
                level["sfx_duration"] = float(duration)
            except Exception:
                pass
    if "anim_name" in level and level.get("prop_anim"):
        level["anim_name"] = str(level.get("prop_anim"))
    if "pie_name" in level and level.get("static_prop"):
        level["pie_name"] = str(level.get("static_prop"))


def _set_level_default(level: dict, key: str, value: object) -> None:
    if key not in level or level.get(key) in (None, ""):
        level[key] = value


def _apply_drop_editor_defaults(level: dict, registry_prop: str) -> None:
    prop = str(registry_prop or level.get("prop") or level.get("static_prop") or "").strip()
    if prop in ("belldrop", "belldrop-centered"):
        _set_level_default(level, "pre_sound", "AA_drop_trigger_box.ogg")
        _set_level_default(level, "launch_sound", "incoming_whistleALT.ogg")
        _set_level_default(level, "impact_sound", "bell_drop.ogg")
        _set_level_default(level, "pre_sound_frame", 51)
        _set_level_default(level, "launch_sound_frame", 67)
        if level.get("impact_sound_frame") in (None, "", 103):
            level["impact_sound_frame"] = 109
        _set_level_default(level, "miss_sound_frame", 103)
        _set_level_default(level, "pre_sound_duration", 0.67)
        _set_level_default(level, "launch_sound_duration", 1.83)
        _set_level_default(level, "drop_centered_prop", "belldrop-centered")
        _set_level_default(level, "drop_shadow_scale_group", 2.8)
        _set_level_default(level, "drop_shadow_scale_single", 1.9)
        _set_level_default(level, "drop_shadow_x_offset", -6.5)
        _set_level_default(level, "drop_shadow_y_offset", 0.0)
        _set_level_default(level, "drop_shadow_z_offset", 0.5)
        _set_level_default(level, "drop_object_x_offset", 0.0)
        _set_level_default(level, "drop_object_y_offset", 0.0)
        _set_level_default(level, "drop_object_z_offset", 0.0)
    elif prop == "gagshop-sign":
        _set_level_default(level, "pre_sound", "AA_drop_trigger_box.ogg")
        _set_level_default(level, "launch_sound", "incoming_whistleALT.ogg")
        _set_level_default(level, "impact_sound", "gag_shop_hit.ogg")
        _set_level_default(level, "pre_sound_frame", 51)
        _set_level_default(level, "launch_sound_frame", 67)
        _set_level_default(level, "impact_sound_frame", 108)
        _set_level_default(level, "pre_sound_duration", 0.67)
        _set_level_default(level, "launch_sound_duration", 1.8)
        _set_level_default(level, "drop_shadow_scale", 3.6)
        _set_level_default(level, "drop_shadow_z_offset", 0.5)


def merge_registry_level_into_spec(level: dict, root: Optional[Path], track: str, level_index: int) -> dict:
    registry_level = registry_level_data(root, track, level_index) if root else {}
    if not isinstance(registry_level, dict):
        return level

    movie_data = _registry_movie_block(registry_level)
    registry_prop = str(registry_level.get("prop") or "").strip()
    actor_prop_keys = _registered_actor_prop_keys(root) if registry_prop else set()

    for key in GAG_REGISTRY_LEVEL_KEYS:
        if key in registry_level:
            level[key] = json.loads(json.dumps(registry_level[key]))

    # The registry's top-level ``prop`` is the real gag identity used by the
    # inventory/battle tables. Older movie code does not always expose that prop
    # through a generated ``static_prop``/``animated_prop`` field, so the editor
    # used to keep showing the placeholder movie prop (usually cupcake) even
    # when the registry had been changed to a real custom gag. Mirror the
    # registry prop into the visible movie prop slots unless the movie block has
    # an explicit override.
    if registry_prop:
        has_explicit_static = "static_prop" in movie_data
        has_explicit_animated = "animated_prop" in movie_data
        if not has_explicit_static and not has_explicit_animated:
            if registry_prop in actor_prop_keys or movie_data.get("anim_name"):
                level["static_prop"] = ""
                level["animated_prop"] = registry_prop
                if movie_data.get("anim_name") and not level.get("prop_anim"):
                    level["prop_anim"] = str(movie_data.get("anim_name"))
            else:
                level["animated_prop"] = ""
                level["static_prop"] = registry_prop

    for key, value in movie_data.items():
        level[key] = json.loads(json.dumps(value))

    # If a registry movie override moves the damage frame but does not have
    # explicit sound cue frames yet, keep the visible hit/miss cue timing lined
    # up with the new damage timing instead of leaving an old source placeholder.
    if "damage_frame" in movie_data:
        if "impact_sound_frame" not in movie_data:
            level["impact_sound_frame"] = level.get("damage_frame", level.get("impact_sound_frame", 0))
        if "miss_sound_frame" not in movie_data:
            level["miss_sound_frame"] = level.get("damage_frame", level.get("miss_sound_frame", 0))

    _apply_movie_sound_aliases(level, movie_data, track)
    if str(track or "").upper() == "DROP":
        _apply_drop_editor_defaults(level, registry_prop)

    # A few custom stock-movie overrides store the prop animation under a
    # movie-specific key because the runtime function reads it directly. Show it
    # in the normal Prop animation field too so it is not hidden from the builder.
    if movie_data.get("anim_name") and not level.get("prop_anim"):
        level["prop_anim"] = str(movie_data.get("anim_name"))
    if movie_data.get("pie_name") and not level.get("static_prop"):
        level["static_prop"] = str(movie_data.get("pie_name"))

    return level


def infer_source_level_spec(root: Path, track: str, source_level: int, constants: Optional[Dict[str, object]] = None) -> dict:
    if constants is None:
        module, _function = derive_movie_names(track)
        constants = static_constant_map(battle_dir(root) / f"{module}.py")
    level = _new_inferred_level(track, source_level, root)
    _apply_common_inferred_sounds(level, constants, track, source_level)
    _apply_track_inference(level, constants, track, source_level)
    if track == "HAMMER":
        _apply_hammer_inference(level, constants, source_level)
    elif track == "BOOM":
        _apply_boom_inference(level, constants)
    _set_sound_timing_defaults(level, constants, track, source_level)
    return level


def infer_level_spec(root: Path, track: str, source_level: int, constants: Optional[Dict[str, object]] = None) -> dict:
    level = infer_source_level_spec(root, track, source_level, constants)
    return merge_registry_level_into_spec(level, root, track, source_level)


def infer_final_level_spec(
    root: Path,
    target_track: str,
    final_level: int,
    source_track: Optional[str] = None,
    source_level: Optional[int] = None,
    constants: Optional[Dict[str, object]] = None,
) -> dict:
    """Infer movie timing from the source Movie*.py level, then overlay the
    final gag level from gag_battle_registry.json.

    The stock source movies are still seven-level files, while this project has
    inserted extra custom gag slots at final levels 4 and 6. Those inserted
    levels borrow placeholder movie timing, but their real prop/icon/damage/movie
    metadata lives under the requested track's final level in the registry.
    """
    target_track = str(target_track or "MAGIC").strip().upper() or "MAGIC"
    if source_track is None or source_level is None:
        source_track, source_level = resolve_source_movie_level(root, target_track, final_level)
    source_track = str(source_track or target_track).strip().upper() or target_track
    source_level = int(source_level or 0)
    if constants is None:
        source_module, _source_function = derive_movie_names(source_track)
        constants = static_constant_map(battle_dir(root) / f"{source_module}.py")
    level = infer_source_level_spec(root, source_track, source_level, constants)
    if source_track != target_track:
        level = _clear_cross_track_placeholder_values(level, root, target_track, final_level)

    # Prefer the actual selected gag slot. If a very old project has no final
    # registry row for that track/level, fall back to the source level metadata.
    target_registry_level = registry_level_data(root, target_track, final_level)
    if _registry_level_has_real_gag(target_registry_level):
        return merge_registry_level_into_spec(level, root, target_track, final_level)
    return merge_registry_level_into_spec(level, root, source_track, source_level)


def infer_movie_spec_from_module(
    root: Path,
    module_name: str,
    track_constant: str = "",
    function_name: str = "",
) -> Optional[dict]:
    module = module_name.strip().removesuffix(".py")
    if not module:
        return None
    path = battle_dir(root) / f"{module}.py"
    if not path.exists():
        return None

    track = infer_track_from_movie_names(module, function_name, track_constant)
    function = function_name.strip() or derive_movie_names(track)[1]
    constants = static_constant_map(path)
    spec = clone_default_movie_spec()
    spec["display_name"] = f"{track.title()} Gag Movie (inferred)"
    spec["track_constant"] = track
    spec["function_name"] = function
    spec["levels"] = []

    for final_level in range(source_gag_level_count(root)):
        level_track, source_level = resolve_source_movie_level(root, track, final_level)
        level_constants = constants
        if level_track != track:
            level_module, _level_function = derive_movie_names(level_track)
            level_constants = static_constant_map(battle_dir(root) / f"{level_module}.py")
        spec["levels"].append(infer_final_level_spec(
            root, track, final_level, level_track, source_level, level_constants
        ))

    validate_movie_spec(spec)
    return spec


def normalize_movie_spec_for_source(root: Path, spec: dict) -> dict:
    """Grow older 7-level specs to the source's current gag level count."""
    if not isinstance(spec, dict):
        return spec
    levels = spec.get("levels")
    if not isinstance(levels, list):
        return spec

    level_count = source_gag_level_count(root)
    if len(levels) >= level_count:
        return spec

    normalized = dict(spec)
    track = str(normalized.get("track_constant") or "").strip().upper() or "MAGIC"
    insert_count = len(source_new_gag_level_indexes(root))
    old_source_count = max(0, level_count - insert_count)
    new_levels: List[dict] = []

    if len(levels) == old_source_count:
        for final_level in range(level_count):
            level_track, source_level = resolve_source_movie_level(root, track, final_level)
            if level_track == track and source_level < len(levels):
                base_level = dict(levels[source_level])
                new_levels.append(merge_registry_level_into_spec(base_level, root, track, final_level))
            else:
                new_levels.append(infer_final_level_spec(root, track, final_level, level_track, source_level))
    else:
        new_levels = [dict(level) if isinstance(level, dict) else dict(DEFAULT_LEVEL_SPEC) for level in levels]
        while len(new_levels) < level_count:
            final_level = len(new_levels)
            level_track, source_level = resolve_source_movie_level(root, track, final_level)
            new_levels.append(infer_final_level_spec(root, track, final_level, level_track, source_level))

    normalized["levels"] = new_levels
    return normalized


def load_movie_spec_or_infer(
    root: Path,
    module_name: str,
    track_constant: str = "",
    function_name: str = "",
) -> Tuple[Optional[dict], bool]:
    module = module_name.strip().removesuffix(".py")
    if not module:
        return None, False
    path = battle_dir(root) / f"{module}.py"
    spec = load_movie_spec(path)
    if spec is not None:
        return normalize_movie_spec_for_source(root, spec), False
    return infer_movie_spec_from_module(root, module, track_constant, function_name), True


def validate_movie_spec(spec: dict) -> None:
    if not isinstance(spec, dict):
        raise MovieEditorError("Movie spec must be a JSON object.")
    if not spec.get("track_constant"):
        raise MovieEditorError("Movie spec needs track_constant, for example MAGIC.")
    if not spec.get("function_name"):
        raise MovieEditorError("Movie spec needs function_name, for example doMagics.")
    levels = spec.get("levels")
    if not isinstance(levels, list) or not levels:
        raise MovieEditorError("Movie spec needs a non-empty levels list.")
    for index, level in enumerate(levels):
        if not isinstance(level, dict):
            raise MovieEditorError(f"Level {index} must be a JSON object.")


def generate_movie_module(root: Path, module_name: str, spec: dict) -> Path:
    require_project_root(root)
    validate_movie_spec(spec)
    safe_module = module_name.strip()
    if not re.match(r"^Movie[A-Za-z0-9_]+$", safe_module):
        raise MovieEditorError("Module name must look like MovieMagic, MovieBoom, or MovieMyTrack.")
    function_name = spec["function_name"].strip()
    if not re.match(r"^do[A-Za-z0-9_]+$", function_name):
        raise MovieEditorError("Function name must look like doMagics or doBooms.")
    path = battle_dir(root) / f"{safe_module}.py"
    spec = json.loads(json.dumps(spec))
    for level in spec.get("levels", []):
        if isinstance(level, dict):
            for internal_key in EDITOR_INTERNAL_LEVEL_KEYS:
                level.pop(internal_key, None)
    spec_block = make_spec_block(spec)
    spec_repr = pprint.pformat(spec, width=100)
    text = GENERATED_MODULE_TEMPLATE.format(
        spec_block=spec_block,
        spec_repr=spec_repr,
        module_name=safe_module,
        function_name=function_name,
    )
    if path.exists():
        backup_file(path)
    write_text(path, text)
    return path


def patch_movie_dispatch(root: Path, module_name: str, function_name: str, track_constant: str) -> None:
    require_project_root(root)
    path = battle_dir(root) / "Movie.py"
    source = read_text(path)
    original = source

    import_line = f"from . import {module_name}\n"
    if import_line not in source:
        import_matches = list(re.finditer(r"^from \. import Movie[A-Za-z0-9_]+\n", source, re.MULTILINE))
        if not import_matches:
            raise MovieEditorError("Could not find Movie module import block in Movie.py.")
        insert_at = import_matches[-1].end()
        source = source[:insert_at] + import_line + source[insert_at:]

    call_block = textwrap.indent(
        f"ival, camIval = {module_name}.{function_name}(self.__findToonAttack({track_constant}))\n"
        "if ival:\n"
        "    track.append(ival)\n"
        "    camTrack.append(camIval)\n",
        "            ",
    )

    pattern = re.compile(
        r"^            ival, camIval = Movie[A-Za-z0-9_]+\.do[A-Za-z0-9_]+\(self\.__findToonAttack\(" +
        re.escape(track_constant) +
        r"\)\)\n"
        r"            if ival:\n"
        r"                track\.append\(ival\)\n"
        r"                camTrack\.append\(camIval\)\n",
        re.MULTILINE,
    )
    if pattern.search(source):
        source = pattern.sub(call_block, source, count=1)
    else:
        marker = "            if len(track) == 0:\n"
        idx = source.find(marker)
        if idx < 0:
            raise MovieEditorError("Could not find insertion point in __doToonAttacks.")
        source = source[:idx] + call_block + source[idx:]

    if source != original:
        backup_file(path)
        write_text(path, source)


def json_pretty(value: dict) -> str:
    return json.dumps(value, indent=2, sort_keys=True)


def level_damage_component(level: dict, index: int, default: int = 0) -> int:
    value = level.get("damage") if isinstance(level, dict) else None
    try:
        if isinstance(value, (list, tuple)) and value:
            return int(float(value[min(index, len(value) - 1)]))
        if value not in (None, ""):
            return int(float(value))
    except Exception:
        pass
    return int(default)


def coerce_optional_number(text: str):
    text = str(text or "").strip()
    if not text:
        return None
    try:
        value = float(text)
    except Exception:
        return None
    return int(value) if value.is_integer() else value


def coerce_vector_values(values: Sequence[str]) -> Optional[List[float]]:
    clean = [str(value or "").strip() for value in values]
    if not any(clean):
        return None
    while len(clean) < 3:
        clean.append("0")
    result: List[float] = []
    for text in clean[:3]:
        if not text:
            text = "0"
        result.append(float(text))
    return result


class ScrollText(ttk.Frame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent)
        self.text = tk.Text(self, undo=True, wrap="none", **kwargs)
        y = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        x = ttk.Scrollbar(self, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        y.grid(row=0, column=1, sticky="ns")
        x.grid(row=1, column=0, sticky="ew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

    def get(self) -> str:
        return self.text.get("1.0", "end-1c")

    def set(self, value: str) -> None:
        self.text.delete("1.0", "end")
        self.text.insert("1.0", value)


class VerticalScrolledFrame(ttk.Frame):
    """A lightweight scrollable frame for large editor forms."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self.canvas = tk.Canvas(self, borderwidth=0, highlightthickness=0, background="#f4f4f4")
        self.interior = ttk.Frame(self.canvas)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self._window_id = self.canvas.create_window((0, 0), window=self.interior, anchor="nw")

        self.interior.bind("<Configure>", self._on_interior_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Enter>", self._bind_mousewheel)
        self.canvas.bind("<Leave>", self._unbind_mousewheel)
        self.interior.bind("<Enter>", self._bind_mousewheel)
        self.interior.bind("<Leave>", self._unbind_mousewheel)

    def _on_interior_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self._window_id, width=event.width)

    def _bind_mousewheel(self, _event=None):
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", self._on_mousewheel)
        self.canvas.bind_all("<Button-5>", self._on_mousewheel)

    def _unbind_mousewheel(self, _event=None):
        self.canvas.unbind_all("<MouseWheel>")
        self.canvas.unbind_all("<Button-4>")
        self.canvas.unbind_all("<Button-5>")

    def _on_mousewheel(self, event):
        if getattr(event, "num", None) == 4:
            delta = -1
        elif getattr(event, "num", None) == 5:
            delta = 1
        else:
            delta = int(-1 * (event.delta / 120)) if event.delta else 0
        if delta:
            self.canvas.yview_scroll(delta, "units")


class CollapsibleSection(ttk.Frame):
    """Header + body block that can hide dense controls without losing data."""

    def __init__(self, parent, text: str, expanded: bool = True, padding: int = 8):
        super().__init__(parent)
        self.text = text
        self._expanded = bool(expanded)
        self.header = ttk.Frame(self)
        self.header.pack(fill="x")
        self.toggle_button = ttk.Button(self.header, width=3, command=self.toggle)
        self.toggle_button.pack(side="left")
        self.title_label = ttk.Label(self.header, text=text)
        self.title_label.pack(side="left", padx=(6, 0))
        self.title_label.bind("<Button-1>", lambda _e: self.toggle())
        self.body = ttk.Frame(self, padding=padding)
        self._sync_visibility()

    def toggle(self):
        self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool):
        self._expanded = bool(expanded)
        self._sync_visibility()

    def is_expanded(self) -> bool:
        return self._expanded

    def _sync_visibility(self):
        self.toggle_button.configure(text="▾" if self._expanded else "▸")
        if self._expanded:
            if not self.body.winfo_ismapped():
                self.body.pack(fill="both", expand=True, pady=(4, 0))
        else:
            if self.body.winfo_ismapped():
                self.body.pack_forget()


def normalize_fx_event(event: dict) -> dict:
    if not isinstance(event, dict):
        event = {}
    effect = str(event.get('effect') or event.get('file') or event.get('name') or '').strip()
    parent = str(event.get('parent') or 'animated_prop').strip() or 'animated_prop'
    emitter = str(event.get('emitter') or event.get('attach_node') or 'joint_attachEmitter').strip()

    def as_int(value, default):
        try:
            return int(round(float(value)))
        except Exception:
            return int(default)

    def as_float(value, default):
        try:
            return float(value)
        except Exception:
            return float(default)

    def as_bool(value, default=False):
        if value is None:
            return bool(default)
        if isinstance(value, str):
            return value.strip().lower() not in ('', '0', 'false', 'no', 'off')
        return bool(value)

    frame_origin = str(event.get('frame_origin') or event.get('origin') or 'movie').strip().lower()
    if frame_origin not in ('movie', 'animated_prop', 'prop'):
        frame_origin = 'movie'

    clean = {
        'effect': effect,
        'frame': max(0, as_int(event.get('frame', event.get('start_frame', event.get('prop_frame', 0))), 0)),
        'frame_origin': frame_origin,
        'duration': max(0.01, as_float(event.get('duration', 0.35), 0.35)),
        'burst_count': max(1, as_int(event.get('burst_count', event.get('repeat_count', event.get('count', 1))), 1)),
        'repeat_count': max(1, as_int(event.get('repeat_count', event.get('burst_count', event.get('count', 1))), 1)),
        'repeat_spacing_frames': max(0, as_int(event.get('burst_spacing_frames', event.get('repeat_spacing_frames', 1)), 1)),
        'parent': parent if parent in FX_PARENT_CHOICES else 'animated_prop',
        'emitter': emitter,
        'world_relative': 1 if as_bool(event.get('world_relative', 0)) else 0,
        'detached': 1 if as_bool(event.get('detached', event.get('detach', 0))) else 0,
        'cleanup': 1 if as_bool(event.get('cleanup', True), True) else 0,
    }
    if 'inherit_hpr' in event:
        clean['inherit_hpr'] = 1 if as_bool(event.get('inherit_hpr'), True) else 0
    if 'soft_stop' in event or 'soft_stop_t' in event or 'soft_stop_time' in event:
        soft_stop = event.get('soft_stop', event.get('soft_stop_t', event.get('soft_stop_time', 0.0)))
        clean['soft_stop'] = max(0.0, as_float(soft_stop, 0.0))
    if event.get('num_particles') not in (None, ''):
        clean['num_particles'] = max(1, as_int(event.get('num_particles'), 1))
    return clean


class PropDialog(simpledialog.Dialog):
    def __init__(
        self,
        parent,
        title: str,
        entry: Optional[PropEntry] = None,
        phase_choices: Optional[Sequence[str]] = None,
        model_choices: Optional[Sequence[str]] = None,
        anim_choices: Optional[Sequence[str]] = None,
    ):
        self.entry = entry or PropEntry(5, "", "", "")
        self.phase_choices = list(phase_choices or ["3.5", "4", "5"])
        self.model_choices = list(model_choices or [])
        self.anim_choices = list(anim_choices or [EMPTY_CHOICE])
        if str(self.entry.phase) not in self.phase_choices:
            self.phase_choices.insert(0, str(self.entry.phase))
        if self.entry.model and self.entry.model not in self.model_choices:
            self.model_choices.insert(0, self.entry.model)
        if self.entry.anim and self.entry.anim not in self.anim_choices:
            self.anim_choices.insert(0, self.entry.anim)
        self.result_entry: Optional[PropEntry] = None
        super().__init__(parent, title)

    def body(self, master):
        ttk.Label(master, text="Phase:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Prop key:").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Model:").grid(row=2, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Anim/chan:").grid(row=3, column=0, sticky="w", padx=4, pady=4)
        self.phase_var = tk.StringVar(value=str(self.entry.phase))
        self.key_var = tk.StringVar(value=self.entry.key)
        self.model_var = tk.StringVar(value=self.entry.model)
        self.anim_var = tk.StringVar(value=value_to_choice(self.entry.anim))

        ttk.Combobox(master, textvariable=self.phase_var, values=self.phase_choices, state="readonly", width=46).grid(row=0, column=1, sticky="ew", padx=4, pady=4)
        ttk.Entry(master, textvariable=self.key_var, width=48).grid(row=1, column=1, sticky="ew", padx=4, pady=4)
        model_state = "readonly" if self.model_choices else "normal"
        self.model_combo = ttk.Combobox(master, textvariable=self.model_var, values=self.model_choices, state=model_state, width=46)
        self.model_combo.grid(row=2, column=1, sticky="ew", padx=4, pady=4)
        self.model_combo.bind("<<ComboboxSelected>>", lambda _e: self.on_model_selected())
        ttk.Combobox(master, textvariable=self.anim_var, values=self.anim_choices, state="readonly", width=46).grid(row=3, column=1, sticky="ew", padx=4, pady=4)
        master.columnconfigure(1, weight=1)
        return master

    def on_model_selected(self):
        if not self.key_var.get().strip():
            key = self.model_var.get().strip()
            key = re.sub(r"-(mod|chan)$", "", key)
            self.key_var.set(key.replace("_", "-"))

    def apply(self):
        phase_text = self.phase_var.get().strip()
        try:
            phase = ast.literal_eval(phase_text)
        except Exception:
            phase = phase_text
        self.result_entry = PropEntry(
            phase=phase,
            key=self.key_var.get().strip(),
            model=self.model_var.get().strip(),
            anim=choice_to_value(self.anim_var.get()),
        )


class SourceReferenceDialog(simpledialog.Dialog):
    def __init__(self, parent, row: SourceReference, initial_value: str, choices: Sequence[str]):
        self.row = row
        self.initial_value = initial_value
        self.choices = list(choices)
        if initial_value and initial_value not in self.choices:
            self.choices.insert(0, initial_value)
        self.result_value: Optional[str] = None
        super().__init__(parent, "Edit gag piece")

    def body(self, master):
        ttk.Label(master, text=f"{self.row.kind}  |  line {self.row.lineno}").grid(row=0, column=0, sticky="w", padx=4, pady=(4, 2))
        context_label = ttk.Label(master, text=self.row.context, wraplength=680)
        context_label.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 8))
        self.value_var = tk.StringVar(value=self.initial_value)
        state = "normal"
        self.value_combo = ttk.Combobox(master, textvariable=self.value_var, values=self.choices, state=state, width=82)
        self.value_combo.grid(row=2, column=0, sticky="ew", padx=4, pady=4)
        master.columnconfigure(0, weight=1)
        return self.value_combo

    def apply(self):
        self.result_value = self.value_var.get()


class FxEventDialog(simpledialog.Dialog):
    def __init__(self, parent, event: Optional[dict] = None, fx_choices: Optional[Sequence[str]] = None):
        self.event = normalize_fx_event(event or {})
        self.fx_choices = [EMPTY_CHOICE] + sorted_unique(fx_choices or [])
        current_effect = self.event.get('effect', '')
        if current_effect and current_effect not in self.fx_choices:
            self.fx_choices.insert(0, current_effect)
        self.result_event: Optional[dict] = None
        super().__init__(parent, "FX event")

    def body(self, master):
        ttk.Label(master, text="Particle FX file/name:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Frame:").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Frame origin:").grid(row=2, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Duration seconds:").grid(row=3, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Burst count:").grid(row=4, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Spacing frames:").grid(row=5, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Parent:").grid(row=6, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Emitter / joint:").grid(row=7, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Particles per burst:").grid(row=8, column=0, sticky="w", padx=4, pady=4)

        self.effect_var = tk.StringVar(value=value_to_choice(self.event.get('effect', '')))
        self.frame_var = tk.StringVar(value=str(self.event.get('frame', 0)))
        self.frame_origin_var = tk.StringVar(value=str(self.event.get('frame_origin', 'movie')))
        self.duration_var = tk.StringVar(value=str(self.event.get('duration', 0.35)))
        self.count_var = tk.StringVar(value=str(self.event.get('burst_count', self.event.get('repeat_count', 1))))
        self.spacing_var = tk.StringVar(value=str(self.event.get('repeat_spacing_frames', 1)))
        self.parent_var = tk.StringVar(value=str(self.event.get('parent', 'animated_prop')))
        self.emitter_var = tk.StringVar(value=str(self.event.get('emitter', 'joint_attachEmitter')))
        self.num_particles_var = tk.StringVar(value=str(self.event.get('num_particles', '')))
        self.world_var = tk.BooleanVar(value=bool(self.event.get('world_relative', 0)))
        self.detached_var = tk.BooleanVar(value=bool(self.event.get('detached', 0)))
        self.cleanup_var = tk.BooleanVar(value=bool(self.event.get('cleanup', True)))

        ttk.Combobox(master, textvariable=self.effect_var, values=self.fx_choices, state="normal", width=46).grid(row=0, column=1, sticky="ew", padx=4, pady=4)
        tk.Spinbox(master, textvariable=self.frame_var, from_=0, to=10000, width=10).grid(row=1, column=1, sticky="w", padx=4, pady=4)
        ttk.Combobox(master, textvariable=self.frame_origin_var, values=["movie", "animated_prop"], state="readonly", width=20).grid(row=2, column=1, sticky="w", padx=4, pady=4)
        tk.Spinbox(master, textvariable=self.duration_var, from_=0.01, to=60, increment=0.05, width=10).grid(row=3, column=1, sticky="w", padx=4, pady=4)
        tk.Spinbox(master, textvariable=self.count_var, from_=1, to=200, width=10).grid(row=4, column=1, sticky="w", padx=4, pady=4)
        tk.Spinbox(master, textvariable=self.spacing_var, from_=0, to=10000, width=10).grid(row=5, column=1, sticky="w", padx=4, pady=4)
        ttk.Combobox(master, textvariable=self.parent_var, values=FX_PARENT_CHOICES, state="readonly", width=20).grid(row=6, column=1, sticky="w", padx=4, pady=4)
        ttk.Entry(master, textvariable=self.emitter_var, width=48).grid(row=7, column=1, sticky="ew", padx=4, pady=4)
        ttk.Entry(master, textvariable=self.num_particles_var, width=12).grid(row=8, column=1, sticky="w", padx=4, pady=4)
        ttk.Checkbutton(master, text="World-relative particles", variable=self.world_var).grid(row=9, column=1, sticky="w", padx=4, pady=4)
        ttk.Checkbutton(master, text="Detached world-space burst (can outlive prop/toon animation)", variable=self.detached_var).grid(row=10, column=1, sticky="w", padx=4, pady=4)
        ttk.Checkbutton(master, text="Cleanup after duration", variable=self.cleanup_var).grid(row=11, column=1, sticky="w", padx=4, pady=4)
        master.columnconfigure(1, weight=1)
        return master

    def apply(self):
        event = {
            'effect': choice_to_value(self.effect_var.get()),
            'frame': self.frame_var.get().strip(),
            'frame_origin': self.frame_origin_var.get().strip() or 'movie',
            'duration': self.duration_var.get().strip(),
            'burst_count': self.count_var.get().strip(),
            'repeat_count': self.count_var.get().strip(),
            'burst_spacing_frames': self.spacing_var.get().strip(),
            'repeat_spacing_frames': self.spacing_var.get().strip(),
            'parent': self.parent_var.get().strip() or 'animated_prop',
            'emitter': self.emitter_var.get().strip(),
            'world_relative': 1 if self.world_var.get() else 0,
            'detached': 1 if self.detached_var.get() else 0,
            'cleanup': 1 if self.cleanup_var.get() else 0,
        }
        for key in ('inherit_hpr', 'soft_stop'):
            if key in self.event:
                event[key] = self.event[key]
        num_particles = self.num_particles_var.get().strip()
        if num_particles:
            event['num_particles'] = num_particles
        self.result_event = normalize_fx_event(event)


class LevelJsonDialog(simpledialog.Dialog):
    def __init__(self, parent, level: dict):
        self.initial_level = json.loads(json.dumps(level if isinstance(level, dict) else {}))
        self.result_level: Optional[dict] = None
        super().__init__(parent, "Edit selected gag level JSON")

    def body(self, master):
        ttk.Label(
            master,
            text=(
                "Edit the full selected level. Top-level keys control registry gag info "
                "(damage, icon, target, max_targets). Movie keys are flattened here and sync into level['movie']."
            ),
            wraplength=760,
        ).pack(anchor="w", padx=4, pady=(4, 6))
        self.text = tk.Text(master, undo=True, wrap="none", width=100, height=28, font=("Consolas", 9))
        y = ttk.Scrollbar(master, orient="vertical", command=self.text.yview)
        x = ttk.Scrollbar(master, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        self.text.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
        y.pack(side="left", fill="y", pady=4)
        x.pack(side="bottom", fill="x", padx=4)
        self.text.insert("1.0", json.dumps(self.initial_level, indent=2, sort_keys=True))
        return self.text

    def validate(self):
        try:
            parsed = json.loads(self.text.get("1.0", "end-1c"))
            if not isinstance(parsed, dict):
                raise ValueError("Selected level JSON must be an object.")
            self.result_level = parsed
            return True
        except Exception as exc:
            messagebox.showerror("Invalid selected level JSON", str(exc), parent=self)
            return False


def parse_custom_key_value(text: str) -> object:
    """Parse a custom-key value the forgiving way: JSON first, then Python
    literals, otherwise keep the raw text as a plain string (so sound file
    names and prop keys do not need quotes)."""
    raw = (text or "").strip()
    if raw == "":
        return ""
    try:
        return json.loads(raw)
    except Exception:
        pass
    try:
        return ast.literal_eval(raw)
    except Exception:
        pass
    return raw


def format_custom_key_value(value: object) -> str:
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value)
    except Exception:
        return str(value)


class CustomKeyDialog(simpledialog.Dialog):
    def __init__(self, parent, key: str = "", value: object = "", key_choices: Optional[Sequence[str]] = None,
                 reserved_keys: Optional[Sequence[str]] = None, key_editable: bool = True):
        self.initial_key = str(key or "")
        self.initial_value = value
        self.key_choices = sorted_unique(key_choices or [])
        self.reserved_keys = set(reserved_keys or [])
        self.key_editable = key_editable
        self.result_item: Optional[Tuple[str, object]] = None
        super().__init__(parent, "Custom movie key")

    def body(self, master):
        ttk.Label(
            master,
            text=(
                "Custom keys are read by movie code with spec.get('key') / _frameTime(spec, 'key').\n"
                "Values: plain text stays a string; numbers, true/false, and [1, 2, 3] lists are parsed."
            ),
            justify="left",
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=4, pady=(4, 8))
        ttk.Label(master, text="Key:").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(master, text="Value:").grid(row=2, column=0, sticky="w", padx=4, pady=4)
        self.key_var = tk.StringVar(value=self.initial_key)
        key_state = "normal" if self.key_editable else "disabled"
        self.key_combo = ttk.Combobox(master, textvariable=self.key_var, values=self.key_choices, state=key_state, width=44)
        self.key_combo.grid(row=1, column=1, sticky="ew", padx=4, pady=4)
        self.value_var = tk.StringVar(value=format_custom_key_value(self.initial_value))
        ttk.Entry(master, textvariable=self.value_var, width=60).grid(row=2, column=1, sticky="ew", padx=4, pady=4)
        master.columnconfigure(1, weight=1)
        return self.key_combo if self.key_editable else master

    def validate(self):
        key = self.key_var.get().strip()
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
            messagebox.showerror(
                "Invalid key",
                "Keys must look like match_spawn_frame: letters, digits, and underscores only.",
                parent=self,
            )
            return False
        if key in self.reserved_keys:
            messagebox.showerror(
                "Key has its own field",
                f"'{key}' is already edited by a dedicated field in the builder. Edit it there instead.",
                parent=self,
            )
            return False
        self.result_item = (key, parse_custom_key_value(self.value_var.get()))
        return True


class MovieEditorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Toontown Battle Movie Editor")
        self.geometry("1360x860")
        self.minsize(1120, 720)
        self.project_root: Optional[Path] = None
        self.constants_path: Optional[Path] = None
        self.constant_rows: List[ConstantAssignment] = []
        self.constant_edits: Dict[str, str] = {}
        self.source_refs_path: Optional[Path] = None
        self.source_refs: List[SourceReference] = []
        self.source_ref_edits: Dict[str, str] = {}
        self.prop_entries: List[PropEntry] = []
        self.choice_cache: Dict[str, object] = scan_movie_editor_choices(None)
        self.builder_spec: dict = clone_default_movie_spec()
        self.builder_level_index = 0
        self.builder_combos: Dict[str, ttk.Combobox] = {}
        self.builder_vars: Dict[str, tk.StringVar] = {}
        self.builder_spin_vars: Dict[str, tk.StringVar] = {}
        self.builder_bool_vars: Dict[str, tk.BooleanVar] = {}
        self.builder_optional_number_vars: Dict[str, tk.StringVar] = {}
        self.builder_vector_vars: Dict[str, List[tk.StringVar]] = {}
        self.builder_fx_events: List[dict] = []
        self.builder_sections: List[CollapsibleSection] = []
        self._builder_preview_pending = False
        self.builder_source_preview: Optional[Tuple[str, str]] = None
        self.advanced_source_preview: Optional[Tuple[str, str]] = None
        self._build_ui()
        if self.root_var.get().strip():
            self.after(100, self.try_initial_load)

    def _build_ui(self):
        self.configure_style()
        top = ttk.Frame(self, padding=8)
        top.pack(side="top", fill="x")
        ttk.Label(top, text="Project/resources root:").pack(side="left")
        default_root_text = find_default_project_root()
        self.root_var = tk.StringVar(value=default_root_text)
        ttk.Entry(top, textvariable=self.root_var).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(top, text="Browse project", command=self.browse_root).pack(side="left")
        ttk.Button(top, text="Browse resources", command=self.browse_resources).pack(side="left", padx=(6, 0))
        ttk.Button(top, text="Reload", command=self.reload_all).pack(side="left", padx=(6, 0))

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._build_constants_tab()
        self._build_source_refs_tab()
        self._build_props_tab()
        self._build_registry_tab()
        self._build_new_movie_tab()
        self._build_generator_tab()
        self._build_help_tab()

    def configure_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        default_font = ("Segoe UI", 9) if sys.platform.startswith("win") else ("TkDefaultFont", 9)
        self.option_add("*Font", default_font)
        style.configure("TFrame", background="#f4f4f4")
        style.configure("TLabelframe", background="#f4f4f4")
        style.configure("TLabelframe.Label", font=(default_font[0], 9, "bold"))
        style.configure("TButton", padding=(8, 4))
        style.configure("Treeview", rowheight=24)
        style.configure("Treeview.Heading", font=(default_font[0], 9, "bold"))

    def add_builder_section(self, parent, title: str, expanded: bool = True, fill: str = "x", expand: bool = False):
        section = CollapsibleSection(parent, title, expanded=expanded, padding=8)
        section.pack(fill=fill, expand=expand, pady=(8, 0))
        self.builder_sections.append(section)
        return section.body

    def set_builder_sections_expanded(self, expanded: bool) -> None:
        for section in self.builder_sections:
            section.set_expanded(expanded)

    def focus_builder_core_sections(self) -> None:
        core_titles = {
            "Selected level: animations / props / sounds",
            "Panda3D preview",
            "Save / generate actions",
        }
        for section in self.builder_sections:
            section.set_expanded(section.text in core_titles)

    def _build_constants_tab(self):
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="Movie constants")
        left = ttk.Frame(tab)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Movie files").pack(anchor="w")
        self.movie_list = tk.Listbox(left, width=34, exportselection=False)
        self.movie_list.pack(fill="y", expand=True)
        self.movie_list.bind("<<ListboxSelect>>", lambda _e: self.on_movie_selected())
        ttk.Button(left, text="Refresh files", command=self.load_movie_files).pack(fill="x", pady=(6, 0))

        right = ttk.Frame(tab)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        columns = ("name", "value", "line")
        self.constants_tree = ttk.Treeview(right, columns=columns, show="headings", selectmode="browse")
        self.constants_tree.heading("name", text="Name")
        self.constants_tree.heading("value", text="Value")
        self.constants_tree.heading("line", text="Line")
        self.constants_tree.column("name", width=260, anchor="w")
        self.constants_tree.column("value", width=650, anchor="w")
        self.constants_tree.column("line", width=80, anchor="center")
        self.constants_tree.pack(fill="both", expand=True)
        self.constants_tree.bind("<Double-1>", lambda _e: self.edit_selected_constant())
        buttons = ttk.Frame(right)
        buttons.pack(fill="x", pady=(6, 0))
        ttk.Button(buttons, text="Edit selected", command=self.edit_selected_constant).pack(side="left")
        ttk.Button(buttons, text="Save edited constants", command=self.save_constants).pack(side="left", padx=6)
        ttk.Button(buttons, text="Open file in default editor", command=self.open_constants_file).pack(side="left")
        self.constants_status = tk.StringVar(value="Select a movie file to edit literal constants.")
        ttk.Label(right, textvariable=self.constants_status).pack(anchor="w", pady=(6, 0))

    def _build_source_refs_tab(self):
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="Gag pieces")

        left = ttk.Frame(tab)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Movie files").pack(anchor="w")
        self.source_movie_list = tk.Listbox(left, width=34, exportselection=False)
        self.source_movie_list.pack(fill="y", expand=True)
        self.source_movie_list.bind("<<ListboxSelect>>", lambda _e: self.on_source_movie_selected())
        ttk.Button(left, text="Refresh files", command=self.load_movie_files).pack(fill="x", pady=(6, 0))

        right = ttk.Frame(tab)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))

        filters = ttk.Frame(right)
        filters.pack(fill="x", pady=(0, 6))
        ttk.Label(filters, text="Kind:").pack(side="left")
        self.source_kind_var = tk.StringVar(value="All")
        ttk.Combobox(filters, textvariable=self.source_kind_var, values=SOURCE_REF_KINDS, state="readonly", width=18).pack(side="left", padx=(4, 12))
        ttk.Label(filters, text="Search:").pack(side="left")
        self.source_search_var = tk.StringVar(value="")
        ttk.Entry(filters, textvariable=self.source_search_var, width=34).pack(side="left", padx=4)
        ttk.Button(filters, text="Clear", command=lambda: self.source_search_var.set("")).pack(side="left", padx=(4, 0))
        self.source_kind_var.trace_add("write", lambda *_args: self.refresh_source_refs_tree())
        self.source_search_var.trace_add("write", lambda *_args: self.refresh_source_refs_tree())

        columns = ("kind", "value", "function", "constant", "line", "context")
        self.source_refs_tree = ttk.Treeview(right, columns=columns, show="headings", selectmode="browse")
        headings = [
            ("kind", "Kind", 120),
            ("value", "Value", 240),
            ("function", "Function", 170),
            ("constant", "Constant/item", 190),
            ("line", "Line", 70),
            ("context", "Source context", 520),
        ]
        for name, label, width in headings:
            self.source_refs_tree.heading(name, text=label)
            self.source_refs_tree.column(name, width=width, anchor="w")
        self.source_refs_tree.pack(fill="both", expand=True)
        self.source_refs_tree.bind("<Double-1>", lambda _e: self.edit_selected_source_ref())

        buttons = ttk.Frame(right)
        buttons.pack(fill="x", pady=(6, 0))
        ttk.Button(buttons, text="Edit selected piece", command=self.edit_selected_source_ref).pack(side="left")
        ttk.Button(buttons, text="Save edited pieces", command=self.save_source_refs).pack(side="left", padx=6)
        ttk.Button(buttons, text="Reload pieces", command=self.reload_source_refs).pack(side="left")
        ttk.Button(buttons, text="Open file in default editor", command=self.open_source_refs_file).pack(side="left", padx=6)

        self.source_refs_status = tk.StringVar(value="Select a movie file to edit animations, props, sounds, FX, particles, models, and other source references.")
        ttk.Label(right, textvariable=self.source_refs_status).pack(anchor="w", pady=(6, 0))

    def _build_props_tab(self):
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="Battle props")
        columns = ("index", "phase", "key", "model", "anim")
        self.props_tree = ttk.Treeview(tab, columns=columns, show="headings", selectmode="browse")
        for name, label, width in [
            ("index", "#", 50),
            ("phase", "Phase", 80),
            ("key", "Prop key", 200),
            ("model", "Model", 260),
            ("anim", "Anim/chan", 260),
        ]:
            self.props_tree.heading(name, text=label)
            self.props_tree.column(name, width=width, anchor="w")
        self.props_tree.pack(fill="both", expand=True)
        self.props_tree.bind("<Double-1>", lambda _e: self.edit_prop())
        buttons = ttk.Frame(tab)
        buttons.pack(fill="x", pady=(6, 0))
        ttk.Button(buttons, text="Reload props", command=self.load_props_tab).pack(side="left")
        ttk.Button(buttons, text="Add prop", command=self.add_prop).pack(side="left", padx=6)
        ttk.Button(buttons, text="Edit selected", command=self.edit_prop).pack(side="left")
        ttk.Button(buttons, text="Delete selected", command=self.delete_prop).pack(side="left", padx=6)
        ttk.Button(buttons, text="Save BattleProps.py", command=self.save_props_tab).pack(side="left")
        self.props_status = tk.StringVar(value="Load a project root to edit BattleProps.py.")
        ttk.Label(tab, textvariable=self.props_status).pack(anchor="w", pady=(6, 0))

    def _build_registry_tab(self):
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="Gag battle registry")

        help_text = (
            "This JSON overrides the legacy gag balance tables after the 9-level expansion. "
            "Edit damage, accuracy, target type, props/icons, and custom-track metadata here. "
            "Movie builder can also sync each level's gag info plus movie timing into the level and level['movie'] blocks."
        )
        ttk.Label(tab, text=help_text, wraplength=1200, justify="left").pack(anchor="w", pady=(0, 6))

        buttons = ttk.Frame(tab)
        buttons.pack(fill="x", pady=(0, 6))
        ttk.Button(buttons, text="Load registry", command=self.load_registry_tab).pack(side="left")
        ttk.Button(buttons, text="Save registry", command=self.save_registry_tab).pack(side="left", padx=6)
        ttk.Button(buttons, text="Pretty format", command=self.format_registry_tab).pack(side="left")

        self.registry_text = ScrollText(tab, font=("Consolas", 9), height=18)
        self.registry_text.pack(fill="both", expand=True)
        self.registry_status = tk.StringVar(value="Choose a project root and reload to edit gag_battle_registry.json.")
        ttk.Label(tab, textvariable=self.registry_status).pack(anchor="w", pady=(6, 0))

    def load_registry_tab(self):
        if not hasattr(self, "registry_text"):
            return
        try:
            root = self.get_root()
            path = gag_registry_path(root)
            if path.exists():
                text = read_text(path)
                status = f"Loaded {path.relative_to(root)}."
            else:
                text = json.dumps({
                    "schema": 1,
                    "description": "Editable gag battle balance registry.",
                    "level_count": source_gag_level_count(root),
                    "inserted_level_indexes": list(source_new_gag_level_indexes(root)),
                    "placeholder": {"track": DEFAULT_PLACEHOLDER_GAG_TRACK, "level": DEFAULT_PLACEHOLDER_GAG_LEVEL},
                    "tracks": {},
                }, indent=2, sort_keys=True) + "\n"
                status = f"No registry exists yet. Showing a starter file for {path.relative_to(root)}."
            self.registry_text.text.configure(state="normal")
            self.registry_text.text.delete("1.0", "end")
            self.registry_text.text.insert("1.0", text)
            self.registry_status.set(status)
        except Exception as exc:
            self.show_error("Could not load gag battle registry", exc)

    def save_registry_tab(self):
        try:
            root = self.get_root()
            raw = self.registry_text.text.get("1.0", "end").strip()
            registry = json.loads(raw) if raw else {}
            if not isinstance(registry, dict):
                raise MovieEditorError("Registry JSON must be an object.")
            path = save_gag_battle_registry(root, registry)
            self.registry_text.text.delete("1.0", "end")
            self.registry_text.text.insert("1.0", json.dumps(registry, indent=2, sort_keys=True) + "\n")
            self.registry_status.set(f"Saved {path.relative_to(root)}. Restart/reload the game server and client to apply battle-table changes.")
            self.refresh_builder_dropdowns(show_errors=False, force=True)
        except Exception as exc:
            self.show_error("Could not save gag battle registry", exc)

    def format_registry_tab(self):
        try:
            raw = self.registry_text.text.get("1.0", "end").strip()
            registry = json.loads(raw) if raw else {}
            self.registry_text.text.delete("1.0", "end")
            self.registry_text.text.insert("1.0", json.dumps(registry, indent=2, sort_keys=True) + "\n")
            self.registry_status.set("Registry JSON is valid and formatted.")
        except Exception as exc:
            self.show_error("Registry JSON is not valid", exc)


    def _build_new_movie_tab(self):
        tab = ttk.Frame(self.notebook, padding=0)
        self.notebook.add(tab, text="Movie builder")
        scrolled = VerticalScrolledFrame(tab)
        scrolled.pack(fill="both", expand=True, padx=8, pady=8)
        page = scrolled.interior
        self.builder_sections = []

        top = ttk.LabelFrame(page, text="Movie and level", padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Track:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.builder_track_var = tk.StringVar(value="MAGIC")
        self.builder_track_combo = ttk.Combobox(
            top,
            textvariable=self.builder_track_var,
            values=self.choice_cache.get("tracks", DEFAULT_TRACK_CHOICES),
            state="readonly",
            width=18,
        )
        self.builder_track_combo.grid(row=0, column=1, sticky="w", padx=4, pady=4)
        self.builder_track_combo.bind("<<ComboboxSelected>>", lambda _e: self.on_builder_track_changed())

        self.builder_output_var = tk.StringVar(value="MovieMagic.py -> doMagics()")
        ttk.Label(top, textvariable=self.builder_output_var).grid(row=0, column=2, sticky="w", padx=18, pady=4)

        ttk.Label(top, text="Level:").grid(row=0, column=3, sticky="w", padx=4, pady=4)
        self.builder_level_var = tk.StringVar(value="Level 1")
        self.builder_level_combo = ttk.Combobox(
            top,
            textvariable=self.builder_level_var,
            values=[f"Level {i}" for i in range(1, DEFAULT_GAG_LEVEL_COUNT + 1)],
            state="readonly",
            width=12,
        )
        self.builder_level_combo.grid(row=0, column=4, sticky="w", padx=4, pady=4)
        self.builder_level_combo.bind("<<ComboboxSelected>>", lambda _e: self.on_builder_level_changed())

        ttk.Label(top, text="Source preset:").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        self.builder_source_track_var = tk.StringVar(value="THROW")
        self.builder_source_track_combo = ttk.Combobox(
            top,
            textvariable=self.builder_source_track_var,
            values=self.choice_cache.get("tracks", DEFAULT_TRACK_CHOICES),
            state="readonly",
            width=18,
        )
        self.builder_source_track_combo.grid(row=1, column=1, sticky="w", padx=4, pady=4)
        self.builder_source_track_combo.bind("<<ComboboxSelected>>", lambda _e: self.update_builder_source_level_choices())
        self.builder_source_level_var = tk.StringVar(value="Level 1")
        self.builder_source_level_combo = ttk.Combobox(
            top,
            textvariable=self.builder_source_level_var,
            values=[f"Level {i}" for i in range(1, DEFAULT_GAG_LEVEL_COUNT + 1)],
            state="readonly",
            width=12,
        )
        self.builder_source_level_combo.grid(row=1, column=2, sticky="w", padx=4, pady=4)
        ttk.Button(top, text="Load source level into this level", command=self.load_builder_level_from_source).grid(row=1, column=3, sticky="w", padx=4, pady=4)
        ttk.Button(top, text="Reset this level", command=self.reset_builder_current_level).grid(row=1, column=4, sticky="w", padx=4, pady=4)
        ttk.Button(top, text="Save this level to registry", command=self.sync_builder_current_level_to_registry).grid(row=1, column=5, sticky="w", padx=4, pady=4)
        ttk.Button(top, text="Core view", command=self.focus_builder_core_sections).grid(row=0, column=6, sticky="e", padx=(18, 4), pady=4)
        ttk.Button(top, text="Expand all", command=lambda: self.set_builder_sections_expanded(True)).grid(row=1, column=6, sticky="e", padx=(18, 4), pady=4)
        ttk.Button(top, text="Collapse all", command=lambda: self.set_builder_sections_expanded(False)).grid(row=1, column=7, sticky="e", padx=4, pady=4)
        top.columnconfigure(2, weight=1)

        edit = self.add_builder_section(page, "Selected level: animations / props / sounds", expanded=True)

        def add_combo_to(master, row: int, col: int, label: str, key: str, values: Sequence[str], width: int = 28, editable: bool = False):
            ttk.Label(master, text=label).grid(row=row, column=col, sticky="w", padx=4, pady=4)
            var = tk.StringVar(value=EMPTY_CHOICE)
            combo = ttk.Combobox(master, textvariable=var, values=list(values), state="normal" if editable else "readonly", width=width)
            combo.grid(row=row, column=col + 1, sticky="ew", padx=4, pady=4)
            combo.bind("<<ComboboxSelected>>", self.schedule_builder_preview_update)
            if editable:
                var.trace_add("write", self.schedule_builder_preview_update)
            self.builder_vars[key] = var
            self.builder_combos[key] = combo
            return combo

        def add_combo(row: int, col: int, label: str, key: str, values: Sequence[str], width: int = 28):
            return add_combo_to(edit, row, col, label, key, values, width=width, editable=False)

        def add_editable_combo(master, row: int, col: int, label: str, key: str, values: Sequence[str], width: int = 28):
            return add_combo_to(master, row, col, label, key, values, width=width, editable=True)

        blank_props = [EMPTY_CHOICE]

        info = self.add_builder_section(page, "Gag info / inventory / targeting", expanded=False)
        ttk.Label(info, text="These fields sync to gag_battle_registry.json and control inventory icons, gag info text, targeting, and battle balance.").grid(row=0, column=0, columnspan=8, sticky="w", padx=4, pady=(0, 6))
        add_editable_combo(info, 1, 0, "Inventory prop:", "prop", [EMPTY_CHOICE] + self.choice_cache.get("props", []), width=24)
        add_editable_combo(info, 1, 2, "Icon key:", "icon", [EMPTY_CHOICE] + self.choice_cache.get("icons", []), width=28)
        add_combo_to(info, 1, 4, "Targeting:", "target", TARGET_CHOICES, width=12, editable=False)

        def add_info_spin(row: int, col: int, label: str, key: str, from_: int, to: int, width: int = 9):
            ttk.Label(info, text=label).grid(row=row, column=col, sticky="w", padx=4, pady=4)
            var = tk.StringVar(value=str(DEFAULT_LEVEL_SPEC.get(key, 0)))
            spin = tk.Spinbox(info, textvariable=var, from_=from_, to=to, increment=1, width=width, command=self.schedule_builder_preview_update)
            spin.grid(row=row, column=col + 1, sticky="w", padx=4, pady=4)
            var.trace_add("write", self.schedule_builder_preview_update)
            self.builder_spin_vars[key] = var
            return spin

        add_info_spin(2, 0, "Damage min:", "damage_min", 0, 9999)
        add_info_spin(2, 2, "Damage max:", "damage_max", 0, 9999)
        add_info_spin(2, 4, "Accuracy %:", "accuracy", 0, 100)
        add_info_spin(3, 0, "Skill unlock:", "skill", 0, 999999)
        add_info_spin(3, 2, "Max cogs hit:", "max_targets", 0, 8)
        placeholder_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(info, text="Placeholder / hidden level", variable=placeholder_var, command=self.schedule_builder_preview_update).grid(row=3, column=4, columnspan=2, sticky="w", padx=4, pady=4)
        self.builder_bool_vars["placeholder"] = placeholder_var

        # Main movie authoring controls for this selected level.
        add_combo(0, 0, "Toon animation:", "toon_anim", self.choice_cache.get("toon_anims", KNOWN_TOON_ANIMS))
        add_combo(0, 2, "Camera:", "camera", self.choice_cache.get("cameras", CAMERA_CHOICES), width=24)
        add_combo(1, 0, "Static hand prop:", "static_prop", blank_props)
        add_combo(1, 2, "Animated prop:", "animated_prop", blank_props)
        add_combo(2, 0, "Prop animation:", "prop_anim", blank_props)
        add_combo(2, 2, "Suit hit react:", "hit_react_anim", self.choice_cache.get("hit_reacts", KNOWN_HIT_REACT_ANIMS))
        add_combo(3, 0, "Pre sound:", "pre_sound", [EMPTY_CHOICE])
        add_combo(3, 2, "Launch sound:", "launch_sound", [EMPTY_CHOICE])
        add_combo(4, 0, "Impact sound:", "impact_sound", [EMPTY_CHOICE])
        add_combo(4, 2, "Miss sound:", "miss_sound", [EMPTY_CHOICE])
        add_combo(5, 0, "Behavior:", "behavior", BEHAVIOR_CHOICES, width=18)
        add_combo(5, 2, "Flight target:", "flight_target", FLIGHT_TARGET_CHOICES, width=18)
        release_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(edit, text="Release prop to world", variable=release_var, command=self.schedule_builder_preview_update).grid(row=6, column=0, columnspan=2, sticky="w", padx=4, pady=4)
        self.builder_bool_vars["release_prop_to_world"] = release_var
        throw_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(edit, text="Move released prop to target", variable=throw_var, command=self.schedule_builder_preview_update).grid(row=6, column=2, columnspan=2, sticky="w", padx=4, pady=4)
        self.builder_bool_vars["code_throw_to_suit_feet"] = throw_var
        damage_end_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(edit, text="Damage at prop anim end", variable=damage_end_var, command=self.schedule_builder_preview_update).grid(row=6, column=4, columnspan=2, sticky="w", padx=4, pady=4)
        self.builder_bool_vars["damage_at_prop_anim_end"] = damage_end_var

        sound_timing_frame = self.add_builder_section(page, "Sound timing (all sound cues)", expanded=True)
        ttk.Label(sound_timing_frame, text="Set the exact frame each selected sound starts on. Duration is optional seconds; blank/0 lets the sound play naturally, except generated pre-sounds loop to the hit unless overridden.").grid(row=0, column=0, columnspan=8, sticky="w", padx=4, pady=(0, 6))

        def add_sound_frame(row: int, col: int, label: str, key: str):
            ttk.Label(sound_timing_frame, text=label).grid(row=row, column=col, sticky="w", padx=4, pady=4)
            var = tk.StringVar(value=str(DEFAULT_LEVEL_SPEC.get(key, 0)))
            spin = tk.Spinbox(sound_timing_frame, textvariable=var, from_=0, to=10000, increment=1, width=8, command=self.schedule_builder_preview_update)
            spin.grid(row=row, column=col + 1, sticky="w", padx=4, pady=4)
            var.trace_add("write", self.schedule_builder_preview_update)
            self.builder_spin_vars[key] = var

        def add_sound_duration(row: int, col: int, label: str, key: str):
            ttk.Label(sound_timing_frame, text=label).grid(row=row, column=col, sticky="w", padx=4, pady=4)
            var = tk.StringVar(value="")
            ttk.Entry(sound_timing_frame, textvariable=var, width=8).grid(row=row, column=col + 1, sticky="w", padx=4, pady=4)
            var.trace_add("write", self.schedule_builder_preview_update)
            self.builder_optional_number_vars[key] = var

        add_sound_frame(1, 0, "Pre start frame:", "pre_sound_frame")
        add_sound_duration(1, 2, "Pre duration sec:", "pre_sound_duration")
        add_sound_frame(1, 4, "Launch start frame:", "launch_sound_frame")
        add_sound_duration(1, 6, "Launch duration sec:", "launch_sound_duration")
        add_sound_frame(2, 0, "Impact start frame:", "impact_sound_frame")
        add_sound_duration(2, 2, "Impact duration sec:", "impact_sound_duration")
        add_sound_frame(2, 4, "Miss start frame:", "miss_sound_frame")
        add_sound_duration(2, 6, "Miss duration sec:", "miss_sound_duration")

        number_frame = self.add_builder_section(page, "Frames / timing", expanded=False)

        def add_spin(row: int, col: int, label: str, key: str, from_: int, to: int, increment: float = 1.0, width: int = 10):
            ttk.Label(number_frame, text=label).grid(row=row, column=col, sticky="w", padx=4, pady=4)
            var = tk.StringVar(value=str(DEFAULT_LEVEL_SPEC.get(key, 0)))
            spin = tk.Spinbox(number_frame, textvariable=var, from_=from_, to=to, increment=increment, width=width, command=self.schedule_builder_preview_update)
            spin.grid(row=row, column=col + 1, sticky="w", padx=4, pady=4)
            var.trace_add("write", self.schedule_builder_preview_update)
            self.builder_spin_vars[key] = var
            return spin

        add_spin(0, 0, "FPS:", "fps", 1, 120, 1, width=8)
        add_spin(0, 2, "Prop spawn frame:", "prop_spawn_frame", 0, 10000)
        add_spin(0, 4, "Prop swap frame:", "prop_swap_frame", 0, 10000)
        add_spin(1, 0, "Prop despawn frame:", "prop_despawn_frame", 0, 10000)
        add_spin(1, 2, "Damage frame:", "damage_frame", 0, 10000)
        add_spin(2, 0, "Approach sec:", "approach_time", 0, 30, 0.1, width=8)
        add_spin(2, 2, "Return sec:", "return_time", 0, 30, 0.1, width=8)
        add_spin(2, 4, "Return delay:", "return_delay", 0, 30, 0.1, width=8)
        add_spin(3, 0, "Approach distance:", "approach_distance", 0, 30, 0.1, width=8)

        placement_frame = self.add_builder_section(page, "Prop placement / rotation / extra movie code", expanded=False)
        ttk.Label(placement_frame, text="Hand fields affect the gag while parented to the Toon hand. Battle fields are for world/battle-space props such as drops, bells, sprinklers, or thrown flight roots.").grid(row=0, column=0, columnspan=12, sticky="w", padx=4, pady=(0, 6))

        def add_vector(row: int, col: int, label: str, key: str):
            ttk.Label(placement_frame, text=label).grid(row=row, column=col, sticky="w", padx=4, pady=4)
            vars_for_key: List[tk.StringVar] = []
            for axis in range(3):
                var = tk.StringVar(value="")
                entry = ttk.Entry(placement_frame, textvariable=var, width=7)
                entry.grid(row=row, column=col + 1 + axis, sticky="w", padx=(2, 0), pady=4)
                var.trace_add("write", self.schedule_builder_preview_update)
                vars_for_key.append(var)
            self.builder_vector_vars[key] = vars_for_key

        def add_optional_number_to(master, row: int, col: int, label: str, key: str, width: int = 8):
            ttk.Label(master, text=label).grid(row=row, column=col, sticky="w", padx=4, pady=4)
            var = tk.StringVar(value="")
            ttk.Entry(master, textvariable=var, width=width).grid(row=row, column=col + 1, sticky="w", padx=4, pady=4)
            var.trace_add("write", self.schedule_builder_preview_update)
            self.builder_optional_number_vars[key] = var

        def add_optional_number(row: int, col: int, label: str, key: str, width: int = 8):
            add_optional_number_to(placement_frame, row, col, label, key, width)

        add_vector(1, 0, "Hand pos XYZ:", "hand_pos")
        add_vector(1, 5, "Hand HPR:", "hand_hpr")
        add_optional_number(1, 10, "Hand scale:", "hand_scale")
        add_vector(2, 0, "Battle pos XYZ:", "battle_pos")
        add_vector(2, 5, "Battle HPR:", "battle_hpr")
        add_optional_number(2, 10, "Battle scale:", "battle_scale")
        add_optional_number(3, 0, "Throw sec:", "throw_duration")
        add_optional_number(3, 2, "Button delay:", "button_to_prop_delay")
        add_optional_number(3, 4, "Grow sec:", "grow_duration")
        add_optional_number(3, 6, "Shrink sec:", "shrink_duration")
        add_optional_number(3, 8, "Water particles:", "water_particles_per_emitter")
        add_optional_number(3, 10, "Splash scale:", "splash_scale")
        add_optional_number(4, 0, "Prop scale:", "prop_scale")

        drop_frame = self.add_builder_section(page, "Drop shadow / drop prop tuning", expanded=False)
        ttk.Label(drop_frame, text="Drop-only controls. X moves left/right across the Cog row, Y moves forward/back, and Z raises/lowers the shadow or prop.").grid(row=0, column=0, columnspan=8, sticky="w", padx=4, pady=(0, 6))
        add_editable_combo(drop_frame, 1, 0, "Centered prop:", "drop_centered_prop", [EMPTY_CHOICE] + self.choice_cache.get("props", []), width=24)
        add_optional_number_to(drop_frame, 1, 2, "Shadow scale:", "drop_shadow_scale")
        add_optional_number_to(drop_frame, 1, 4, "1 cog scale:", "drop_shadow_scale_single")
        add_optional_number_to(drop_frame, 1, 6, "2+ cog scale:", "drop_shadow_scale_group")
        add_optional_number_to(drop_frame, 2, 0, "Shadow X L/R:", "drop_shadow_x_offset")
        add_optional_number_to(drop_frame, 2, 2, "Shadow Y F/B:", "drop_shadow_y_offset")
        add_optional_number_to(drop_frame, 2, 4, "Shadow Z:", "drop_shadow_z_offset")
        add_optional_number_to(drop_frame, 2, 6, "Lured Y:", "drop_shadow_lured_y_offset")
        add_optional_number_to(drop_frame, 3, 0, "Miss Y:", "drop_shadow_miss_y_offset")
        add_optional_number_to(drop_frame, 3, 2, "Prop X L/R:", "drop_object_x_offset")
        add_optional_number_to(drop_frame, 3, 4, "Prop Y F/B:", "drop_object_y_offset")
        add_optional_number_to(drop_frame, 3, 6, "Prop Z:", "drop_object_z_offset")
        add_optional_number_to(drop_frame, 4, 0, "Drop H rotate:", "drop_h_rotate")

        fx_frame = self.add_builder_section(page, "FX controls", expanded=False)
        fx_help = "Attach particle FX to the animated prop, static prop, Toon, Cog, or battle. For animated props, set Frame origin to animated_prop so frame 55 means frame 55 of the -chan, not frame 55 of the whole movie."
        ttk.Label(fx_frame, text=fx_help).pack(anchor="w", pady=(0, 6))
        columns = ("frame", "origin", "effect", "count", "spacing", "duration", "parent", "emitter", "detached")
        self.builder_fx_tree = ttk.Treeview(fx_frame, columns=columns, show="headings", selectmode="browse", height=4)
        for name, label, width in [
            ("frame", "Frame", 70),
            ("origin", "Origin", 105),
            ("effect", "Particle FX", 220),
            ("count", "Burst count", 90),
            ("spacing", "Spacing frames", 110),
            ("duration", "Duration sec", 95),
            ("parent", "Parent", 110),
            ("emitter", "Emitter / joint", 220),
            ("detached", "Detached", 75),
        ]:
            self.builder_fx_tree.heading(name, text=label)
            self.builder_fx_tree.column(name, width=width, anchor="w")
        self.builder_fx_tree.pack(side="left", fill="x", expand=True)
        self.builder_fx_tree.bind("<Double-1>", lambda _e: self.edit_builder_fx_event())
        fx_buttons = ttk.Frame(fx_frame)
        fx_buttons.pack(side="left", fill="y", padx=(8, 0))
        ttk.Button(fx_buttons, text="Add FX", command=self.add_builder_fx_event).pack(fill="x", pady=(0, 4))
        ttk.Button(fx_buttons, text="Edit FX", command=self.edit_builder_fx_event).pack(fill="x", pady=(0, 4))
        ttk.Button(fx_buttons, text="Duplicate", command=self.duplicate_builder_fx_event).pack(fill="x", pady=(0, 4))
        ttk.Button(fx_buttons, text="Delete", command=self.delete_builder_fx_event).pack(fill="x")

        custom_frame = self.add_builder_section(page, "Custom movie keys (advanced)", expanded=False)
        custom_help = (
            "Every remaining key on this gag level that has no dedicated field above. Custom movie code reads these "
            "directly (hearts_radius, match_spawn_frame, rainbow_scale, cog_fire_effect, ...), so loading an existing "
            "gag shows all of its knobs here. Add/Edit/Delete, then save to the registry or generate the movie as usual."
        )
        ttk.Label(custom_frame, text=custom_help, wraplength=1200, justify="left").pack(anchor="w", pady=(0, 6))
        custom_columns = ("key", "value", "type")
        self.builder_custom_tree = ttk.Treeview(custom_frame, columns=custom_columns, show="headings", selectmode="browse", height=5)
        for name, label, width in [
            ("key", "Key", 260),
            ("value", "Value", 620),
            ("type", "Type", 90),
        ]:
            self.builder_custom_tree.heading(name, text=label)
            self.builder_custom_tree.column(name, width=width, anchor="w")
        self.builder_custom_tree.pack(side="left", fill="x", expand=True)
        self.builder_custom_tree.bind("<Double-1>", lambda _e: self.edit_builder_custom_key())
        custom_buttons = ttk.Frame(custom_frame)
        custom_buttons.pack(side="left", fill="y", padx=(8, 0))
        ttk.Button(custom_buttons, text="Add key", command=self.add_builder_custom_key).pack(fill="x", pady=(0, 4))
        ttk.Button(custom_buttons, text="Edit key", command=self.edit_builder_custom_key).pack(fill="x", pady=(0, 4))
        ttk.Button(custom_buttons, text="Delete key", command=self.delete_builder_custom_key).pack(fill="x")

        preview = self.add_builder_section(page, "Panda3D preview", expanded=True)
        self.preview_hit_var = tk.BooleanVar(value=True)
        self.preview_defeat_var = tk.BooleanVar(value=False)
        self.preview_loop_var = tk.BooleanVar(value=False)
        self.preview_source_var = tk.BooleanVar(value=True)
        self.preview_damage_var = tk.StringVar(value="24")
        self.preview_cog_var = tk.StringVar(value="ds")
        ttk.Checkbutton(preview, text="Hit Cog", variable=self.preview_hit_var).grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Checkbutton(preview, text="Defeat FX", variable=self.preview_defeat_var).grid(row=0, column=1, sticky="w", padx=4, pady=4)
        ttk.Checkbutton(preview, text="Loop", variable=self.preview_loop_var).grid(row=0, column=2, sticky="w", padx=4, pady=4)
        ttk.Checkbutton(preview, text="Exact source movie", variable=self.preview_source_var).grid(row=0, column=3, sticky="w", padx=4, pady=4)
        ttk.Label(preview, text="Damage:").grid(row=0, column=4, sticky="w", padx=(18, 4), pady=4)
        tk.Spinbox(preview, textvariable=self.preview_damage_var, from_=0, to=999, width=7).grid(row=0, column=5, sticky="w", padx=4, pady=4)
        ttk.Label(preview, text="Cog:").grid(row=0, column=6, sticky="w", padx=(18, 4), pady=4)
        ttk.Combobox(preview, textvariable=self.preview_cog_var, values=PREVIEW_COG_CHOICES, state="readonly", width=10).grid(row=0, column=7, sticky="w", padx=4, pady=4)
        preview.columnconfigure(8, weight=1)
        ttk.Button(preview, text="Preview current level", command=self.preview_builder_level).grid(row=0, column=9, sticky="e", padx=(18, 4), pady=4)
        ttk.Button(preview, text="Generate + preview", command=self.generate_and_preview_from_builder).grid(row=0, column=10, sticky="e", padx=4, pady=4)

        buttons = self.add_builder_section(page, "Save / generate actions", expanded=True)
        action_buttons = [
            ("Refresh dropdowns from project", lambda: self.refresh_builder_dropdowns(force=True)),
            ("Reset movie", self.reset_new_movie_builder),
            ("Copy this level to all levels", self.copy_builder_level_to_all),
            ("Load existing gag", self.load_builder_spec_from_module),
            ("Edit selected level JSON", self.edit_builder_current_level_json),
            ("Sync movie/gag info to registry", self.sync_builder_movie_to_registry),
            ("Generate new Movie*.py", lambda: self.generate_from_builder(False)),
            ("Generate + patch Movie.py", lambda: self.generate_from_builder(True)),
        ]
        for index, (text, command) in enumerate(action_buttons):
            ttk.Button(buttons, text=text, command=command).grid(
                row=index // 4,
                column=index % 4,
                sticky="ew",
                padx=4,
                pady=4,
            )
        for column in range(4):
            buttons.columnconfigure(column, weight=1)

        preview_frame = self.add_builder_section(page, "Generated spec preview", expanded=False, fill="both", expand=True)
        self.builder_preview = ScrollText(preview_frame, font=("Consolas", 9), height=8)
        self.builder_preview.pack(fill="both", expand=True)

        self.builder_status = tk.StringVar(value="Pick a track and fill each level using dropdowns. Add new props on the Battle props tab first, then refresh dropdowns.")
        ttk.Label(page, textvariable=self.builder_status).pack(anchor="w", pady=(6, 0))

        # Avoid a duplicate full resources scan while the UI is still being built.
        # try_initial_load/reload_all performs the real scan once the root field is ready.
        self.load_builder_level_into_vars()
        self.update_builder_output_label()
        self.update_builder_preview()

    def _build_generator_tab(self):
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="Track generator")
        form = ttk.Frame(tab)
        form.pack(fill="x")
        ttk.Label(form, text="Module:").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(form, text="Function:").grid(row=0, column=2, sticky="w", padx=4, pady=4)
        ttk.Label(form, text="Track constant:").grid(row=0, column=4, sticky="w", padx=4, pady=4)
        self.module_var = tk.StringVar(value="MovieMagic")
        self.function_var = tk.StringVar(value="doMagics")
        self.track_var = tk.StringVar(value="MAGIC")
        self.module_combo = ttk.Combobox(
            form,
            textvariable=self.module_var,
            values=sorted_unique([preset[0] for preset in TRACK_PRESETS.values()]),
            state="readonly",
            width=22,
        )
        self.function_combo = ttk.Combobox(
            form,
            textvariable=self.function_var,
            values=sorted_unique([preset[1] for preset in TRACK_PRESETS.values()]),
            state="readonly",
            width=22,
        )
        self.track_combo = ttk.Combobox(
            form,
            textvariable=self.track_var,
            values=self.choice_cache.get("tracks", DEFAULT_TRACK_CHOICES),
            state="readonly",
            width=16,
        )
        self.module_combo.grid(row=0, column=1, sticky="w", padx=4, pady=4)
        self.function_combo.grid(row=0, column=3, sticky="w", padx=4, pady=4)
        self.track_combo.grid(row=0, column=5, sticky="w", padx=4, pady=4)
        self.track_combo.bind("<<ComboboxSelected>>", lambda _e: self.on_advanced_track_changed())

        button_row = ttk.Frame(tab)
        button_row.pack(fill="x", pady=(4, 6))
        ttk.Button(button_row, text="New default spec", command=self.new_default_spec).pack(side="left")
        ttk.Button(button_row, text="Load spec from module", command=self.load_spec_from_module).pack(side="left", padx=6)
        ttk.Button(button_row, text="Generate module", command=self.generate_module).pack(side="left")
        ttk.Button(button_row, text="Generate + patch Movie.py dispatch", command=self.generate_and_patch).pack(side="left", padx=6)
        ttk.Button(button_row, text="Preview JSON spec", command=self.preview_advanced_spec).pack(side="left")

        self.spec_text = ScrollText(tab, font=("Consolas", 10))
        self.spec_text.pack(fill="both", expand=True)
        self.new_default_spec()
        self.generator_status = tk.StringVar(value="This creates data-driven Movie*.py files for missing gag tracks.")
        ttk.Label(tab, textvariable=self.generator_status).pack(anchor="w", pady=(6, 0))

    def _build_help_tab(self):
        tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab, text="How to use")
        help_text = ScrollText(tab, font=("Consolas", 10))
        help_text.pack(fill="both", expand=True)
        help_text.set(textwrap.dedent("""
        WHAT THIS TOOL IS FOR
        ---------------------
        1. Movie constants tab
           Use this for existing movie files like MovieBoom.py, MovieHammer.py,
           MovieSquirt.py, MovieThrow.py, etc.  The editor exposes top-level
           literal assignments only.  That is deliberate: it lets you safely
           tune important authored values without trying to rewrite function code.

           Examples it can edit:
             boomAnimFps = 24.0
             boomFirecrackerAnim = 'firecracker_use'
             boomStaticBottleRocketProp = 'bottlerocket-static'
             boomAnimatedPropSwapFrame = 104
             boomBottleRocketPropDamageFrame = 43
             boomExplosionSoundFile = 'firework_explosion_01.ogg'
             boomAnimPathsBySize = {...}

        2. Gag pieces tab
           Use this to edit the exact source references inside a Movie*.py file:
             - Toon, Cog, and prop animation names
             - globalPropPool.getProp(...) prop keys
             - sound file names
             - BattleParticles / particle FX names
             - Detached world-space FX bursts that can outlive prop/toon animations
             - model paths
             - inline timing, frame, position, scale, distance, and duration numbers
             - other string references used by the movie code

           This is the broad editor for existing stock gags. It edits the real
           Python source literal in-place and creates a backup before saving.

        3. Battle props tab
           Use this to add model/actor prop registry entries in BattleProps.py.
           A static prop entry has: (phase, key, model)
           An animated prop entry has: (phase, key, model, anim)

        4. Gag battle registry tab
           Use this to edit toontown/toonbase/gag_battle_registry.json.
           It controls battle-side values such as damage, accuracy, single/group
           targeting, inventory props/icons, and custom behavior metadata.

        5. Movie builder tab
           Use this for data-driven gag movies. Pick a track, edit each gag
           level, then use Preview current level to open a Panda3D black-stage
           scene with a Toon, a Cog, props, sounds, hit reactions, and optional
           defeat FX. The preview uses the current unsaved values, so you can
           tune frame numbers before generating files.

           The "Custom movie keys (advanced)" section lists every key on the
           selected level that has no dedicated field above it.  Custom movie
           code reads these knobs directly out of the level spec / registry
           movie block (hearts_radius, match_spawn_frame, rainbow_scale,
           cog_fire_effect, button_grow_time, ...), so loading an existing gag
           shows ALL of its data, not just the standard fields.  Add key
           suggests every key found in the registry and read by Movie*.py
           code.  Values are typed: plain text stays a string, while numbers,
           true/false, and [1, 2, 3] lists are parsed.  Deleting a key also
           removes it from the registry movie block on the next sync.

           Sound alias keys (appear_sfx, attack_sfx, impact_sfx, miss_sfx,
           appear_start, attack_start, sfx_duration) and prop alias keys
           (pie_name, anim_name) are managed automatically: edit the normal
           sound/prop fields and the aliases follow, so gags whose movie code
           reads the alias pick up your edits.

           CUSTOM CAMERA ANGLES
           The Camera dropdown lists the stock styles first, then every custom
           view from toontown/toonbase/battle_camera_views.json.  Author those
           views with tools/movie_editor/tt_battle_view_picker.py (the Battle
           Camera Studio): fly the camera with F + WASD/arrows, press N to
           save the angle under a name, then pick that name as the gag's
           Camera value.  Custom views work on every track - stock movies and
           generated Movie*.py movies both check them first.  Views can be
           fixed battle angles or follow the attacking Toon / target Cog.

        6. Track generator tab
           Use this for tracks that are missing or temporarily routed through
           another movie, such as MAGIC currently being able to point at a new
           MovieMagic.doMagics function instead of MovieSquirt.doSquirts.

           The generated movie is a simple data-driven gag movie.  It supports:
             - the full configured gag level count from your registry/source
             - toon animation name per level
             - static prop per level
             - animated prop per level
             - prop animation name per level
             - FPS and frame markers per level
             - spawn/swap/despawn/damage frames
             - pre/launch/impact/miss sounds plus exact start frames and optional durations
             - suit hit reaction animation
             - camera style
             - behavior presets such as hammer_melee approach/return movement
             - syncing gag info, inventory icons, targeting, movie timing, transforms, sounds, and FX into the gag battle registry

        SAFETY
        ------
        Every save creates a .movie_editor_backup beside the edited Python file.
        The generated code is intentionally plain Python 3 and does not import
        Panda3D until the Toontown client imports the generated Movie*.py file.
        """).strip())
        help_text.text.configure(state="disabled")

    def show_error(self, title: str, exc: Exception) -> None:
        traceback.print_exc()
        messagebox.showerror(title, str(exc))

    def try_initial_load(self):
        try:
            self.reload_all()
        except Exception:
            # Startup should stay quiet if the editor was launched outside a
            # project root; the Browse button still handles that path.
            pass

    def browse_root(self):
        folder = filedialog.askdirectory(title="Select project root containing toontown/battle")
        if folder:
            self.root_var.set(folder)
            self.reload_all()

    def browse_resources(self):
        folder = filedialog.askdirectory(title="Select Toontown resources folder")
        if folder:
            root = normalize_project_root_candidate(Path(folder))
            self.root_var.set(str(root or folder))
            self.reload_all()

    def get_root(self) -> Path:
        root_text = self.root_var.get().strip()
        if not root_text:
            raise MovieEditorError("Choose a project root first.")
        selected = Path(root_text).resolve()
        root = normalize_project_root_candidate(selected)
        if root is None:
            require_project_root(selected)
            root = selected
        self.project_root = root
        if str(root) != root_text:
            self.root_var.set(str(root))
        return root

    def reload_all(self):
        try:
            root = self.get_root()
            self.load_movie_files()
            self.load_props_tab()
            self.load_registry_tab()
            self.refresh_builder_dropdowns(show_errors=False, force=True)
            self.constants_status.set(f"Loaded project: {root}")
        except Exception as exc:
            self.show_error("Could not load project", exc)

    def load_movie_files(self):
        root = self.get_root()
        self.movie_list.delete(0, "end")
        if hasattr(self, "source_movie_list"):
            self.source_movie_list.delete(0, "end")
        for path in sorted(battle_dir(root).glob("Movie*.py")):
            self.movie_list.insert("end", path.name)
            if hasattr(self, "source_movie_list"):
                self.source_movie_list.insert("end", path.name)

    def on_movie_selected(self):
        try:
            selection = self.movie_list.curselection()
            if not selection:
                return
            name = self.movie_list.get(selection[0])
            self.constants_path = battle_dir(self.get_root()) / name
            self.load_constants_file(self.constants_path)
        except Exception as exc:
            self.show_error("Could not load movie constants", exc)

    def load_constants_file(self, path: Path):
        self.constant_rows = parse_literal_assignments(path)
        self.constant_edits.clear()
        for item in self.constants_tree.get_children():
            self.constants_tree.delete(item)
        for row in self.constant_rows:
            self.constants_tree.insert("", "end", iid=row.name, values=(row.name, row.value_source, row.lineno))
        self.constants_status.set(f"{path.name}: {len(self.constant_rows)} editable literal constants loaded.")

    def edit_selected_constant(self):
        try:
            selected = self.constants_tree.selection()
            if not selected:
                return
            name = selected[0]
            values = self.constants_tree.item(name, "values")
            old_value = self.constant_edits.get(name, values[1])
            new_value = simpledialog.askstring(
                "Edit constant",
                f"Enter a Python value for {name}:\n(strings need quotes)",
                initialvalue=old_value,
                parent=self,
            )
            if new_value is None:
                return
            ast.parse(f"_value = {new_value}\n")
            self.constant_edits[name] = new_value.strip()
            self.constants_tree.item(name, values=(name, new_value.strip(), values[2]))
            self.constants_status.set(f"Edited {name}. Save when ready.")
        except Exception as exc:
            self.show_error("Invalid constant value", exc)

    def save_constants(self):
        try:
            if not self.constants_path:
                raise MovieEditorError("Choose a movie file first.")
            if not self.constant_edits:
                self.constants_status.set("No constant edits to save.")
                return
            replace_assignment_values(self.constants_path, dict(self.constant_edits))
            self.load_constants_file(self.constants_path)
            self.constants_status.set(f"Saved constants to {self.constants_path.name}. Backup created beside it.")
        except Exception as exc:
            self.show_error("Could not save constants", exc)

    def open_constants_file(self):
        if not self.constants_path:
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(self.constants_path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                os.system(f"open {self.constants_path!s}")
            else:
                os.system(f"xdg-open {self.constants_path!s}")
        except Exception as exc:
            self.show_error("Could not open file", exc)

    def on_source_movie_selected(self):
        try:
            selection = self.source_movie_list.curselection()
            if not selection:
                return
            name = self.source_movie_list.get(selection[0])
            self.source_refs_path = battle_dir(self.get_root()) / name
            self.load_source_refs_file(self.source_refs_path)
        except Exception as exc:
            self.show_error("Could not load gag pieces", exc)

    def load_source_refs_file(self, path: Path):
        self.source_refs = scan_source_references(path)
        self.source_ref_edits.clear()
        self.refresh_source_refs_tree()
        counts: Dict[str, int] = {}
        for row in self.source_refs:
            counts[row.kind] = counts.get(row.kind, 0) + 1
        summary = ", ".join(f"{kind}: {counts[kind]}" for kind in SOURCE_REF_KINDS[1:] if kind in counts)
        self.source_refs_status.set(f"{path.name}: {len(self.source_refs)} editable source references loaded. {summary}")

    def refresh_source_refs_tree(self):
        if not hasattr(self, "source_refs_tree"):
            return
        selected_kind = self.source_kind_var.get() if hasattr(self, "source_kind_var") else "All"
        search = self.source_search_var.get().strip().lower() if hasattr(self, "source_search_var") else ""
        for item in self.source_refs_tree.get_children():
            self.source_refs_tree.delete(item)
        for row in self.source_refs:
            if selected_kind != "All" and row.kind != selected_kind:
                continue
            haystack = " ".join([
                row.kind,
                row.value,
                row.function_name,
                row.constant_name,
                row.item_label,
                row.context,
                str(row.lineno),
            ]).lower()
            if search and search not in haystack:
                continue
            value = self.source_ref_edits.get(row.ref_id, row.value)
            constant = row.constant_name + row.item_label if row.constant_name else row.item_label
            display_kind = row.kind + (" *" if row.ref_id in self.source_ref_edits else "")
            self.source_refs_tree.insert(
                "",
                "end",
                iid=row.ref_id,
                values=(display_kind, value, row.function_name, constant, row.lineno, row.context),
            )

    def source_ref_choices_for_kind(self, row: SourceReference) -> List[str]:
        if row.kind == "Animation":
            values = []
            values.extend(self.choice_cache.get("toon_anims", []))
            values.extend(self.choice_cache.get("prop_anims", []))
            values.extend(self.choice_cache.get("hit_reacts", []))
            return sorted_unique(values)
        if row.kind == "Prop":
            values = []
            values.extend(self.choice_cache.get("props", []))
            values.extend(self.choice_cache.get("actor_props", []))
            return sorted_unique(values)
        if row.kind == "Sound":
            return sorted_unique(self.choice_cache.get("sounds", []))
        if row.kind == "FX / Particle":
            return sorted_unique(self.choice_cache.get("fx", []))
        if row.kind == "Model / Path":
            values = []
            values.extend(self.choice_cache.get("model_paths", []))
            values.extend(self.choice_cache.get("prop_models", []))
            return sorted_unique(values)
        if row.kind == "Camera":
            return list(CAMERA_CHOICES)
        if row.kind == "Number / Timing":
            return sorted_unique(item.value for item in self.source_refs if item.kind == "Number / Timing")
        return sorted_unique(item.value for item in self.source_refs if item.kind == row.kind)

    def edit_selected_source_ref(self):
        try:
            selected = self.source_refs_tree.selection()
            if not selected:
                return
            ref_id = selected[0]
            row = next((item for item in self.source_refs if item.ref_id == ref_id), None)
            if row is None:
                return
            old_value = self.source_ref_edits.get(ref_id, row.value)
            dialog = SourceReferenceDialog(self, row, old_value, self.source_ref_choices_for_kind(row))
            if dialog.result_value is None:
                return
            self.source_ref_edits[ref_id] = dialog.result_value
            self.refresh_source_refs_tree()
            self.source_refs_status.set("Edited gag piece. Save when ready.")
        except Exception as exc:
            self.show_error("Could not edit gag piece", exc)

    def save_source_refs(self):
        try:
            if not self.source_refs_path:
                raise MovieEditorError("Choose a movie file first.")
            if not self.source_ref_edits:
                self.source_refs_status.set("No gag piece edits to save.")
                return
            replace_source_references(self.source_refs_path, dict(self.source_ref_edits))
            self.load_source_refs_file(self.source_refs_path)
            if self.constants_path == self.source_refs_path:
                self.load_constants_file(self.constants_path)
            self.refresh_builder_dropdowns(show_errors=False, force=True)
            self.source_refs_status.set(f"Saved gag pieces to {self.source_refs_path.name}. Backup created beside it.")
        except Exception as exc:
            self.show_error("Could not save gag pieces", exc)

    def reload_source_refs(self):
        if self.source_refs_path:
            try:
                self.load_source_refs_file(self.source_refs_path)
            except Exception as exc:
                self.show_error("Could not reload gag pieces", exc)

    def open_source_refs_file(self):
        if not self.source_refs_path:
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(self.source_refs_path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                os.system(f"open {self.source_refs_path!s}")
            else:
                os.system(f"xdg-open {self.source_refs_path!s}")
        except Exception as exc:
            self.show_error("Could not open file", exc)

    def load_props_tab(self):
        try:
            root = self.get_root()
            path = battle_dir(root) / "BattleProps.py"
            self.prop_entries = load_props(path)
            self.refresh_props_tree()
            self.props_status.set(f"Loaded {len(self.prop_entries)} props from BattleProps.py.")
        except Exception as exc:
            self.show_error("Could not load BattleProps.py", exc)

    def refresh_props_tree(self):
        for item in self.props_tree.get_children():
            self.props_tree.delete(item)
        for index, entry in enumerate(self.prop_entries):
            self.props_tree.insert("", "end", iid=str(index), values=(index, repr(entry.phase), entry.key, entry.model, entry.anim))

    def selected_prop_index(self) -> Optional[int]:
        selected = self.props_tree.selection()
        if not selected:
            return None
        return int(selected[0])

    def add_prop(self):
        dialog = PropDialog(
            self,
            "Add prop",
            phase_choices=self.choice_cache.get("prop_phases"),
            model_choices=self.choice_cache.get("prop_models"),
            anim_choices=self.choice_cache.get("prop_chans"),
        )
        if dialog.result_entry:
            self.prop_entries.append(dialog.result_entry)
            self.refresh_props_tree()
            self.props_status.set("Added prop. Save when ready.")

    def edit_prop(self):
        index = self.selected_prop_index()
        if index is None:
            return
        dialog = PropDialog(
            self,
            "Edit prop",
            self.prop_entries[index],
            phase_choices=self.choice_cache.get("prop_phases"),
            model_choices=self.choice_cache.get("prop_models"),
            anim_choices=self.choice_cache.get("prop_chans"),
        )
        if dialog.result_entry:
            self.prop_entries[index] = dialog.result_entry
            self.refresh_props_tree()
            self.props_status.set("Edited prop. Save when ready.")

    def delete_prop(self):
        index = self.selected_prop_index()
        if index is None:
            return
        entry = self.prop_entries[index]
        if messagebox.askyesno("Delete prop", f"Delete prop {entry.key!r}?"):
            del self.prop_entries[index]
            self.refresh_props_tree()
            self.props_status.set("Deleted prop. Save when ready.")

    def save_props_tab(self):
        try:
            root = self.get_root()
            path = battle_dir(root) / "BattleProps.py"
            save_props(path, self.prop_entries)
            self.load_props_tab()
            self.refresh_builder_dropdowns(show_errors=False, force=True)
            self.props_status.set("Saved BattleProps.py. Backup created beside it. Dropdowns refreshed.")
        except Exception as exc:
            self.show_error("Could not save BattleProps.py", exc)

    def refresh_builder_dropdowns(self, show_errors: bool = True, force: bool = False):
        try:
            root = None
            root_text = self.root_var.get().strip() if hasattr(self, "root_var") else ""
            if root_text:
                selected = Path(root_text).resolve()
                root = normalize_project_root_candidate(selected) or selected
                require_project_root(root)
            self.choice_cache = scan_movie_editor_choices(root, force=force)
            if hasattr(self, "builder_track_combo"):
                current_track = self.builder_track_var.get() or "MAGIC"
                tracks = self.choice_cache.get("tracks", DEFAULT_TRACK_CHOICES) or DEFAULT_TRACK_CHOICES
                self.builder_track_combo.configure(values=tracks)
                if current_track in tracks:
                    self.builder_track_var.set(current_track)
                elif "MAGIC" in tracks:
                    self.builder_track_var.set("MAGIC")
                else:
                    self.builder_track_var.set(tracks[0])
            if hasattr(self, "builder_source_track_combo"):
                source_tracks = self.choice_cache.get("tracks", DEFAULT_TRACK_CHOICES) or DEFAULT_TRACK_CHOICES
                self.builder_source_track_combo.configure(values=source_tracks)
                current_source_track = self.builder_source_track_var.get() or self.builder_track_var.get() or "THROW"
                if current_source_track in source_tracks:
                    self.builder_source_track_var.set(current_source_track)
                elif source_tracks:
                    self.builder_source_track_var.set(source_tracks[0])
                self.update_builder_source_level_choices()
            if hasattr(self, "builder_combos"):
                combo_values = {
                    "prop": [EMPTY_CHOICE] + self.choice_cache.get("props", []),
                    "icon": [EMPTY_CHOICE] + self.choice_cache.get("icons", []),
                    "target": TARGET_CHOICES,
                    "toon_anim": self.choice_cache.get("toon_anims", KNOWN_TOON_ANIMS),
                    "camera": self.choice_cache.get("cameras", CAMERA_CHOICES),
                    "static_prop": [EMPTY_CHOICE] + self.choice_cache.get("props", []),
                    "animated_prop": [EMPTY_CHOICE] + self.choice_cache.get("actor_props", []),
                    "prop_anim": [EMPTY_CHOICE] + self.choice_cache.get("prop_anims", []),
                    "hit_react_anim": self.choice_cache.get("hit_reacts", KNOWN_HIT_REACT_ANIMS),
                    "pre_sound": [EMPTY_CHOICE] + self.choice_cache.get("sounds", []),
                    "launch_sound": [EMPTY_CHOICE] + self.choice_cache.get("sounds", []),
                    "impact_sound": [EMPTY_CHOICE] + self.choice_cache.get("sounds", []),
                    "miss_sound": [EMPTY_CHOICE] + self.choice_cache.get("sounds", []),
                    "behavior": BEHAVIOR_CHOICES,
                    "flight_target": FLIGHT_TARGET_CHOICES,
                    "drop_centered_prop": [EMPTY_CHOICE] + self.choice_cache.get("props", []),
                }
                for key, combo in self.builder_combos.items():
                    values = combo_values.get(key, [EMPTY_CHOICE])
                    combo.configure(values=values)
                    var = self.builder_vars.get(key)
                    if var and var.get() not in values:
                        if key in ("prop", "icon", "camera", "drop_centered_prop") and var.get().strip() not in ("", EMPTY_CHOICE):
                            combo.configure(values=[var.get()] + list(values))
                        elif key in ("static_prop", "animated_prop", "prop_anim", "pre_sound", "launch_sound", "impact_sound", "miss_sound", "flight_target"):
                            var.set(EMPTY_CHOICE)
                        elif values:
                            var.set(values[0])
            if hasattr(self, "track_combo"):
                self.track_combo.configure(values=self.choice_cache.get("tracks", DEFAULT_TRACK_CHOICES))
            if hasattr(self, "module_combo"):
                self.module_combo.configure(values=sorted_unique([preset[0] for preset in TRACK_PRESETS.values()]))
            if hasattr(self, "function_combo"):
                self.function_combo.configure(values=sorted_unique([preset[1] for preset in TRACK_PRESETS.values()]))
            if hasattr(self, "builder_level_combo"):
                self.update_builder_level_choices()
            if hasattr(self, "builder_status"):
                self.builder_status.set("Dropdowns refreshed from the cached resources scan, gag_battle_registry.json, BattleProps.py, Movie*.py, sounds, and FX.")
        except Exception as exc:
            if show_errors:
                self.show_error("Could not refresh dropdowns", exc)

    def project_gag_level_count(self) -> int:
        try:
            root_text = self.root_var.get().strip() if hasattr(self, "root_var") else ""
            selected = Path(root_text).resolve() if root_text else None
            root = normalize_project_root_candidate(selected) if selected else None
            if root and (root / "toontown" / "toonbase" / "ToontownBattleGlobals.py").exists():
                return source_gag_level_count(root)
        except Exception:
            pass
        return DEFAULT_GAG_LEVEL_COUNT

    def builder_level_count(self) -> int:
        spec_levels = self.builder_spec.get("levels") if isinstance(getattr(self, "builder_spec", None), dict) else []
        spec_count = len(spec_levels) if isinstance(spec_levels, list) else 0
        return max(self.project_gag_level_count(), spec_count, DEFAULT_GAG_LEVEL_COUNT)

    def update_builder_source_level_choices(self) -> None:
        if not hasattr(self, "builder_source_level_combo"):
            return
        count = self.project_gag_level_count()
        values = [f"Level {index}" for index in range(1, count + 1)]
        self.builder_source_level_combo.configure(values=values)
        if self.builder_source_level_var.get() not in values:
            self.builder_source_level_var.set(values[0] if values else "Level 1")

    def _parse_level_choice(self, value: str) -> int:
        match = re.search(r"(\d+)", value or "")
        if not match:
            return 0
        return max(0, int(match.group(1)) - 1)

    def _replace_current_builder_level(self, level: dict) -> None:
        self.ensure_builder_level_count()
        self.builder_spec["levels"][self.builder_level_index] = dict(level)
        self.load_builder_level_into_vars()
        self.update_builder_preview()

    def load_builder_level_from_source(self):
        try:
            self.save_builder_level_from_vars()
            source_track = self.builder_source_track_var.get().strip().upper() or self.builder_track_var.get().strip().upper() or "THROW"
            source_level = self._parse_level_choice(self.builder_source_level_var.get())
            root = None
            try:
                root = self.get_root()
            except Exception:
                root = None
            level = infer_level_spec(root, source_track, source_level) if root else _new_inferred_level(source_track, source_level, None)
            self._replace_current_builder_level(level)
            self.builder_status.set(f"Loaded {source_track} Level {source_level + 1} into {self.builder_track_var.get().upper()} Level {self.builder_level_index + 1}. Save/generate when ready.")
        except Exception as exc:
            self.show_error("Could not load source level", exc)

    def reset_builder_current_level(self):
        try:
            self.save_builder_level_from_vars()
            root = None
            try:
                root = self.get_root()
            except Exception:
                root = None
            track = self.builder_track_var.get().strip().upper() or "MAGIC"
            level_track, source_level = resolve_source_movie_level(root, track, self.builder_level_index)
            level = infer_final_level_spec(root, track, self.builder_level_index, level_track, source_level) if root else _new_inferred_level(level_track, source_level, None)
            self._replace_current_builder_level(level)
            self.builder_status.set(f"Reset {track} Level {self.builder_level_index + 1} from its current source movie defaults.")
        except Exception as exc:
            self.show_error("Could not reset level", exc)

    def sync_builder_current_level_to_registry(self):
        try:
            root = self.get_root()
            self.save_builder_level_from_vars()
            module, spec = self.builder_current_spec()
            track = str(spec.get("track_constant") or "MAGIC").strip().upper() or "MAGIC"
            level_index = self.builder_level_index
            registry = load_gag_battle_registry(root)
            if not registry:
                registry = {
                    "schema": 1,
                    "description": "Editable gag battle balance registry.",
                    "level_count": source_gag_level_count(root),
                    "inserted_level_indexes": list(source_new_gag_level_indexes(root)),
                    "placeholder": {"track": DEFAULT_PLACEHOLDER_GAG_TRACK, "level": DEFAULT_PLACEHOLDER_GAG_LEVEL},
                    "tracks": {},
                }
            tracks = registry.setdefault("tracks", {})
            track_data = tracks.setdefault(track, {})
            track_data.setdefault("movie_module", module)
            track_data.setdefault("movie_function", spec.get("function_name") or derive_movie_names(track)[1])
            levels = track_data.setdefault("levels", [])
            while len(levels) <= level_index:
                levels.append({})
            level_data = levels[level_index] if isinstance(levels[level_index], dict) else {}
            level_spec = spec["levels"][level_index]
            levels[level_index] = sync_level_spec_to_registry_level(level_data, level_spec)
            registry["level_count"] = max(int(registry.get("level_count", 0) or 0), self.project_gag_level_count())
            save_gag_battle_registry(root, registry)
            self._clear_builder_deleted_key_tombstones(level_index)
            if hasattr(self, "registry_text"):
                self.load_registry_tab()
            self.builder_status.set(f"Synced only {track} Level {level_index + 1} gag info, movie timing, transforms, sounds, and FX to gag_battle_registry.json.")
        except Exception as exc:
            self.show_error("Could not sync selected level", exc)

    def update_builder_level_choices(self) -> None:
        count = self.builder_level_count()
        values = [f"Level {index}" for index in range(1, count + 1)]
        self.builder_level_combo.configure(values=values)
        self.builder_level_index = max(0, min(self.builder_level_index, count - 1))
        self.builder_level_var.set(f"Level {self.builder_level_index + 1}")

    def ensure_builder_level_count(self) -> None:
        levels = self.builder_spec.setdefault("levels", [])
        count = self.builder_level_count()
        while len(levels) < count:
            final_level = len(levels)
            root = None
            try:
                root_text = self.root_var.get().strip()
                selected = Path(root_text).resolve() if root_text else None
                root = normalize_project_root_candidate(selected) if selected else None
            except Exception:
                root = None
            track = self.builder_spec.get("track_constant", self.builder_track_var.get() if hasattr(self, "builder_track_var") else "MAGIC")
            level_track, source_level = resolve_source_movie_level(root, str(track).upper(), final_level)
            if root:
                levels.append(infer_final_level_spec(root, str(track).upper(), final_level, level_track, source_level))
            else:
                levels.append(_new_inferred_level(level_track, source_level, root))

    def on_builder_track_changed(self):
        self.save_builder_level_from_vars()
        track = self.builder_track_var.get().strip().upper() or "MAGIC"
        self.builder_track_var.set(track)
        if hasattr(self, "builder_source_track_var") and not self.builder_source_track_var.get():
            self.builder_source_track_var.set(track)
        self.builder_source_preview = None
        module, function = derive_movie_names(track)
        self.builder_spec["track_constant"] = track
        self.builder_spec["function_name"] = function
        self.builder_spec["display_name"] = f"{track.title()} Gag Movie"
        self.update_builder_output_label()
        self.update_builder_preview()
        if hasattr(self, "track_var"):
            self.track_var.set(track)
            self.module_var.set(module)
            self.function_var.set(function)
            self.new_default_spec()

    def update_builder_output_label(self):
        track = self.builder_track_var.get().strip().upper() or "MAGIC"
        module, function = derive_movie_names(track)
        self.builder_output_var.set(f"Will create/update: {module}.py -> {function}()")

    def on_builder_level_changed(self):
        self.save_builder_level_from_vars()
        text_value = self.builder_level_var.get().strip()
        match = re.search(r"(\d+)", text_value)
        self.builder_level_index = max(0, min(self.builder_level_count() - 1, int(match.group(1)) - 1 if match else 0))
        self.load_builder_level_into_vars()
        self.update_builder_preview()

    def _builder_level_fx_events(self) -> List[dict]:
        levels = self.builder_spec.setdefault("levels", [])
        self.ensure_builder_level_count()
        if not levels:
            return []
        level = levels[self.builder_level_index]
        events = level.get("fx") or []
        if isinstance(events, dict):
            events = [events]
        if isinstance(events, str):
            events = [{"effect": events}]
        if not isinstance(events, list):
            events = []
        return [normalize_fx_event(event) for event in events if normalize_fx_event(event).get("effect")]

    def refresh_builder_fx_tree(self) -> None:
        if not hasattr(self, "builder_fx_tree"):
            return
        for item in self.builder_fx_tree.get_children():
            self.builder_fx_tree.delete(item)
        for index, event in enumerate(getattr(self, "builder_fx_events", [])):
            self.builder_fx_tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    event.get("frame", 0),
                    event.get("frame_origin", "movie"),
                    event.get("effect", ""),
                    event.get("burst_count", event.get("repeat_count", 1)),
                    event.get("repeat_spacing_frames", 1),
                    event.get("duration", 0.35),
                    event.get("parent", "animated_prop"),
                    event.get("emitter", ""),
                    "yes" if event.get("detached", 0) else "",
                ),
            )

    def selected_builder_fx_index(self) -> Optional[int]:
        if not hasattr(self, "builder_fx_tree"):
            return None
        selected = self.builder_fx_tree.selection()
        if not selected:
            return None
        try:
            return int(selected[0])
        except Exception:
            return None

    def _commit_builder_fx_events(self) -> None:
        levels = self.builder_spec.setdefault("levels", [])
        self.ensure_builder_level_count()
        level = dict(levels[self.builder_level_index])
        events = [normalize_fx_event(event) for event in getattr(self, "builder_fx_events", [])]
        events = [event for event in events if event.get("effect")]
        if events:
            level["fx"] = events
        else:
            level.pop("fx", None)
        levels[self.builder_level_index] = level
        self.refresh_builder_fx_tree()

    def add_builder_fx_event(self):
        dialog = FxEventDialog(self, {"effect": "SodaCanWaterBurst", "frame": 55, "frame_origin": "animated_prop", "emitter": "joint_attachEmitter", "parent": "animated_prop", "duration": 2.75, "soft_stop": 0.05, "burst_count": 1, "repeat_count": 1, "num_particles": 180, "inherit_hpr": 0, "detached": 1}, self.choice_cache.get("fx", []))
        if dialog.result_event is None:
            return
        self.builder_fx_events.append(dialog.result_event)
        self._commit_builder_fx_events()
        self.update_builder_preview()
        self.builder_status.set("Added FX event to this gag level.")

    def edit_builder_fx_event(self):
        index = self.selected_builder_fx_index()
        if index is None or index >= len(self.builder_fx_events):
            return
        dialog = FxEventDialog(self, self.builder_fx_events[index], self.choice_cache.get("fx", []))
        if dialog.result_event is None:
            return
        self.builder_fx_events[index] = dialog.result_event
        self._commit_builder_fx_events()
        self.update_builder_preview()
        self.builder_status.set("Edited FX event for this gag level.")

    def duplicate_builder_fx_event(self):
        index = self.selected_builder_fx_index()
        if index is None or index >= len(self.builder_fx_events):
            return
        self.builder_fx_events.insert(index + 1, dict(self.builder_fx_events[index]))
        self._commit_builder_fx_events()
        self.update_builder_preview()
        self.builder_status.set("Duplicated FX event for this gag level.")

    def delete_builder_fx_event(self):
        index = self.selected_builder_fx_index()
        if index is None or index >= len(self.builder_fx_events):
            return
        del self.builder_fx_events[index]
        self._commit_builder_fx_events()
        self.update_builder_preview()
        self.builder_status.set("Deleted FX event from this gag level.")

    def _builder_covered_level_keys(self) -> set:
        """Level keys already handled by a dedicated builder widget or managed
        automatically; everything else shows up in the custom-key table."""
        covered = set(self.builder_vars)
        covered.update(key for key in self.builder_spin_vars if key not in ("damage_min", "damage_max"))
        covered.update(self.builder_optional_number_vars)
        covered.update(self.builder_vector_vars)
        covered.update(self.builder_bool_vars)
        covered.update(("damage", "fx", "movie", "toon_anim_paths", "toon_anim_lods"))
        covered.update(MOVIE_ALIAS_KEYS)
        covered.update(EDITOR_INTERNAL_LEVEL_KEYS)
        return covered

    def _builder_current_level(self) -> dict:
        levels = self.builder_spec.setdefault("levels", [])
        self.ensure_builder_level_count()
        return levels[self.builder_level_index]

    def _builder_level_extra_items(self) -> List[Tuple[str, object]]:
        level = self._builder_current_level()
        if not isinstance(level, dict):
            return []
        covered = self._builder_covered_level_keys()
        return sorted(
            ((key, value) for key, value in level.items() if key not in covered),
            key=lambda item: item[0].lower(),
        )

    def refresh_builder_custom_keys_tree(self) -> None:
        if not hasattr(self, "builder_custom_tree"):
            return
        for item in self.builder_custom_tree.get_children():
            self.builder_custom_tree.delete(item)
        type_names = {str: "text", bool: "bool", int: "number", float: "number", list: "list", dict: "object"}
        for key, value in self._builder_level_extra_items():
            self.builder_custom_tree.insert(
                "",
                "end",
                iid=key,
                values=(key, format_custom_key_value(value), type_names.get(type(value), "text")),
            )

    def selected_builder_custom_key(self) -> Optional[str]:
        if not hasattr(self, "builder_custom_tree"):
            return None
        selected = self.builder_custom_tree.selection()
        return selected[0] if selected else None

    def custom_key_choices(self) -> List[str]:
        covered = self._builder_covered_level_keys()
        choices = self.choice_cache.get("spec_keys", list(GAG_REGISTRY_MOVIE_KEYS))
        return [key for key in choices if key not in covered]

    def _set_builder_custom_key(self, key: str, value: object) -> None:
        levels = self.builder_spec.setdefault("levels", [])
        self.ensure_builder_level_count()
        level = dict(levels[self.builder_level_index])
        level[key] = value
        deleted = [name for name in (level.get("_deleted_movie_keys") or []) if name != key]
        if deleted:
            level["_deleted_movie_keys"] = deleted
        else:
            level.pop("_deleted_movie_keys", None)
        levels[self.builder_level_index] = level
        self.refresh_builder_custom_keys_tree()
        self.update_builder_preview()

    def add_builder_custom_key(self):
        dialog = CustomKeyDialog(
            self,
            key_choices=self.custom_key_choices(),
            reserved_keys=self._builder_covered_level_keys(),
        )
        if dialog.result_item is None:
            return
        key, value = dialog.result_item
        self._set_builder_custom_key(key, value)
        self.builder_status.set(f"Set custom movie key '{key}' on this gag level.")

    def edit_builder_custom_key(self):
        key = self.selected_builder_custom_key()
        if not key:
            return
        level = self._builder_current_level()
        dialog = CustomKeyDialog(
            self,
            key=key,
            value=level.get(key, ""),
            key_choices=self.custom_key_choices(),
            reserved_keys=self._builder_covered_level_keys(),
            key_editable=False,
        )
        if dialog.result_item is None:
            return
        _key, value = dialog.result_item
        self._set_builder_custom_key(key, value)
        self.builder_status.set(f"Updated custom movie key '{key}' on this gag level.")

    def delete_builder_custom_key(self):
        key = self.selected_builder_custom_key()
        if not key:
            return
        levels = self.builder_spec.setdefault("levels", [])
        self.ensure_builder_level_count()
        level = dict(levels[self.builder_level_index])
        level.pop(key, None)
        deleted = list(level.get("_deleted_movie_keys") or [])
        if key not in deleted:
            deleted.append(key)
        level["_deleted_movie_keys"] = deleted
        levels[self.builder_level_index] = level
        self.refresh_builder_custom_keys_tree()
        self.update_builder_preview()
        self.builder_status.set(f"Deleted custom movie key '{key}'. It is removed from the registry movie block on the next sync/save.")

    def _clear_builder_deleted_key_tombstones(self, level_index: Optional[int] = None) -> None:
        levels = self.builder_spec.get("levels") or []
        for index, level in enumerate(levels):
            if level_index is not None and index != level_index:
                continue
            if isinstance(level, dict):
                level.pop("_deleted_movie_keys", None)

    def load_builder_level_into_vars(self):
        self.ensure_builder_level_count()
        self.update_builder_level_choices()
        level = self.builder_spec.get("levels", [dict(DEFAULT_LEVEL_SPEC)])[self.builder_level_index]
        for key, var in self.builder_vars.items():
            choice = value_to_choice(str(level.get(key, DEFAULT_LEVEL_SPEC.get(key, ""))))
            var.set(choice)
            combo = self.builder_combos.get(key)
            if combo is not None:
                values = list(combo.cget("values"))
                if choice and choice not in values:
                    combo.configure(values=[choice] + values)
        for key, var in self.builder_spin_vars.items():
            if key == "damage_min":
                var.set(str(level_damage_component(level, 0, 0)))
            elif key == "damage_max":
                var.set(str(level_damage_component(level, 1, level_damage_component(level, 0, 0))))
            else:
                var.set(str(level.get(key, DEFAULT_LEVEL_SPEC.get(key, 0))))
        for key, var in self.builder_optional_number_vars.items():
            value = level.get(key, "")
            var.set("" if value in (None, "") else str(value))
        for key, vars_for_key in self.builder_vector_vars.items():
            value = level.get(key, None)
            if isinstance(value, (list, tuple)) and len(value) >= 3:
                parts = [str(value[0]), str(value[1]), str(value[2])]
            else:
                parts = ["", "", ""]
            for part_var, part_value in zip(vars_for_key, parts):
                part_var.set(part_value)
        for key, var in self.builder_bool_vars.items():
            var.set(bool(level.get(key, DEFAULT_LEVEL_SPEC.get(key, 0))))
        self.builder_fx_events = self._builder_level_fx_events() if hasattr(self, "builder_fx_tree") else []
        self.refresh_builder_fx_tree()
        self.refresh_builder_custom_keys_tree()
        self.update_builder_source_level_choices()

    def save_builder_level_from_vars(self):
        if not hasattr(self, "builder_vars") or not self.builder_vars:
            return
        levels = self.builder_spec.setdefault("levels", [])
        self.ensure_builder_level_count()
        level = dict(levels[self.builder_level_index])
        for key, var in self.builder_vars.items():
            value = choice_to_value(var.get())
            if key == "camera" and not value:
                value = "throw"
            if key == "toon_anim" and not value:
                value = "throw"
            if key == "hit_react_anim" and not value:
                value = "pie-small-react"
            level[key] = value
        pending_damage = [level_damage_component(level, 0, 0), level_damage_component(level, 1, level_damage_component(level, 0, 0))]
        for key, var in self.builder_spin_vars.items():
            raw = var.get().strip()
            try:
                if key == "damage_min":
                    pending_damage[0] = int(float(raw))
                    continue
                if key == "damage_max":
                    pending_damage[1] = int(float(raw))
                    continue
                if key in ("fps", "approach_time", "return_time", "return_delay", "approach_distance"):
                    level[key] = float(raw)
                else:
                    level[key] = int(float(raw))
            except Exception:
                level[key] = DEFAULT_LEVEL_SPEC.get(key, 0)
        level["damage"] = pending_damage
        for key, var in self.builder_optional_number_vars.items():
            parsed = coerce_optional_number(var.get())
            if parsed is None:
                level.pop(key, None)
            else:
                level[key] = parsed
        for key, vars_for_key in self.builder_vector_vars.items():
            try:
                vector = coerce_vector_values([part.get() for part in vars_for_key])
            except Exception:
                vector = None
            if vector is None:
                level.pop(key, None)
            else:
                level[key] = vector
        for key, var in self.builder_bool_vars.items():
            level[key] = 1 if var.get() else 0
        fx_events = [normalize_fx_event(event) for event in getattr(self, "builder_fx_events", [])]
        fx_events = [event for event in fx_events if event.get("effect")]
        if fx_events:
            level["fx"] = fx_events
        else:
            level.pop("fx", None)
        # The generated movie normally plays the animated prop's animation using
        # the prop key as the ActorInterval animation name.  Fill that in for the
        # user when they pick an animated prop but leave prop animation blank.
        if level.get("animated_prop") and not level.get("prop_anim"):
            level["prop_anim"] = level["animated_prop"]

        # If the selected Toon animation came from a long-body/long-leg split
        # BAM set, store the exact model-path-relative part paths in the spec so
        # MovieMagic/MovieHammer/etc. can load the custom body/legs/head files at
        # runtime before playing the interval.
        toon_anim_paths = self.choice_cache.get("toon_anim_paths", {})
        selected_toon_anim = level.get("toon_anim")
        if isinstance(toon_anim_paths, dict) and selected_toon_anim in toon_anim_paths:
            level["toon_anim_paths"] = toon_anim_paths[selected_toon_anim]
            level["toon_anim_lods"] = {"legs": ["1000"], "torso": ["1000"], "head": ["1000"]}
        else:
            level.pop("toon_anim_paths", None)
            level.pop("toon_anim_lods", None)

        # Keep alias keys (appear_sfx, pie_name, anim_name, ...) that custom
        # movie code reads in sync with the fields edited above.
        apply_reverse_movie_aliases(level)

        levels[self.builder_level_index] = level

    def edit_builder_current_level_json(self):
        try:
            self.save_builder_level_from_vars()
            self.ensure_builder_level_count()
            levels = self.builder_spec.setdefault("levels", [])
            current = dict(levels[self.builder_level_index])
            dialog = LevelJsonDialog(self, current)
            if dialog.result_level is None:
                return
            levels[self.builder_level_index] = dialog.result_level
            self.load_builder_level_into_vars()
            self.update_builder_preview()
            self.builder_status.set(f"Applied full JSON edits to Level {self.builder_level_index + 1}.")
        except Exception as exc:
            self.show_error("Could not edit selected level JSON", exc)

    def update_builder_preview(self):
        if not hasattr(self, "builder_preview"):
            return
        self.save_builder_level_from_vars()
        self.builder_preview.set(json_pretty(self.builder_spec))

    def schedule_builder_preview_update(self, *_args):
        if not hasattr(self, "builder_preview"):
            return
        if self._builder_preview_pending:
            return
        self._builder_preview_pending = True
        self.after_idle(self._flush_builder_preview_update)

    def _flush_builder_preview_update(self):
        self._builder_preview_pending = False
        self.update_builder_preview()

    def reset_new_movie_builder(self):
        track = self.builder_track_var.get().strip().upper() or "MAGIC"
        self.builder_spec = clone_default_movie_spec()
        self.builder_source_preview = None
        module, function = derive_movie_names(track)
        self.builder_spec["track_constant"] = track
        self.builder_spec["function_name"] = function
        self.builder_spec["display_name"] = f"{track.title()} Gag Movie"
        self.builder_level_index = 0
        self.builder_level_var.set("Level 1")
        self.ensure_builder_level_count()
        self.update_builder_level_choices()
        self.load_builder_level_into_vars()
        self.update_builder_output_label()
        self.update_builder_preview()
        self.builder_status.set("Reset the movie builder. Choose dropdown values for each level.")

    def copy_builder_level_to_all(self):
        self.save_builder_level_from_vars()
        source = dict(self.builder_spec["levels"][self.builder_level_index])
        self.builder_spec["levels"] = [dict(source) for _ in range(self.builder_level_count())]
        self.load_builder_level_into_vars()
        self.update_builder_preview()
        self.builder_status.set(f"Copied the selected level setup to all {self.builder_level_count()} gag levels.")

    def load_builder_spec_from_module(self):
        try:
            root = self.get_root()
            track = self.builder_track_var.get().strip().upper() or "MAGIC"
            module, function = derive_movie_names(track)
            selected_level_index = self.builder_level_index
            spec, inferred = load_movie_spec_or_infer(root, module, track, function)
            if spec is None:
                raise MovieEditorError(f"Could not load or infer editable fields from {module}.py.")
            self.builder_spec = spec
            self.builder_track_var.set(spec.get("track_constant", self.builder_track_var.get()).upper())
            self.update_builder_level_choices()
            levels = spec.get("levels") or []
            self.builder_level_index = max(0, min(selected_level_index, len(levels) - 1 if levels else 0))
            self.builder_level_var.set(f"Level {self.builder_level_index + 1}")
            self.builder_source_preview = (module, spec.get("function_name", function)) if inferred else None
            self.load_builder_level_into_vars()
            self.update_builder_output_label()
            self.update_builder_preview()
            if inferred:
                self.builder_status.set(f"Loaded inferred editable fields from existing {module}.py. Review timings before generating over it.")
            else:
                self.builder_status.set(f"Loaded the generated spec from {module}.py.")
        except Exception as exc:
            self.show_error("Could not load existing gag", exc)

    def builder_current_spec(self) -> Tuple[str, dict]:
        self.save_builder_level_from_vars()
        track = self.builder_track_var.get().strip().upper() or "MAGIC"
        module, function = derive_movie_names(track)
        spec = dict(self.builder_spec)
        spec["track_constant"] = track
        spec["function_name"] = function
        spec.setdefault("display_name", f"{track.title()} Gag Movie")
        levels = spec.setdefault("levels", [])
        level_count = self.project_gag_level_count()
        while len(levels) < level_count:
            final_level = len(levels)
            level_track, source_level = resolve_source_movie_level(self.get_root(), track, final_level)
            root = self.get_root()
            levels.append(infer_final_level_spec(root, track, final_level, level_track, source_level))
        spec["levels"] = levels[:level_count]
        validate_movie_spec(spec)
        return module, spec

    def preview_options(self) -> dict:
        try:
            damage = int(float(self.preview_damage_var.get().strip()))
        except Exception:
            damage = 24
        return {
            "hit": bool(self.preview_hit_var.get()),
            "damage": max(0, damage),
            "defeat": bool(self.preview_defeat_var.get()),
            "loop": bool(self.preview_loop_var.get()),
            "cog": self.preview_cog_var.get().strip() or "ds",
        }

    def preview_script_path(self) -> Path:
        return Path(__file__).resolve().with_name(PREVIEW_SCRIPT_NAME)

    def add_source_preview_to_payload(self, payload: dict, source_preview: Optional[Tuple[str, str]]) -> dict:
        if source_preview and getattr(self, "preview_source_var", None) and self.preview_source_var.get():
            source_module, source_function = source_preview
            payload["preview_mode"] = "source"
            payload["source_module"] = source_module
            payload["source_function"] = source_function
        return payload

    def launch_preview(self, root: Path, payload: dict, status_var: tk.StringVar) -> None:
        script = self.preview_script_path()
        if not script.exists():
            raise MovieEditorError(f"Could not find preview runner: {script}")

        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as handle:
            json.dump(payload, handle, indent=2)
            payload_path = handle.name

        preview_python = resolve_preview_python(root).resolve()
        env = os.environ.copy()
        env["PYTHONPATH"] = str(root) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        path_dirs = [str(preview_python.parent)]
        panda_bin = preview_python.parent.parent / "bin"
        if panda_bin.exists():
            path_dirs.append(str(panda_bin))
        current_path = env.get("PATH", "")
        for path_dir in reversed(path_dirs):
            if path_dir.lower() not in current_path.lower():
                current_path = path_dir + os.pathsep + current_path
        env["PATH"] = current_path

        subprocess.Popen(
            [str(preview_python), str(script), "--root", str(root), "--payload", payload_path],
            cwd=str(root),
            env=env,
            shell=False,
        )
        status_var.set(f"Opened Panda3D preview with {preview_python.name}. Space replays; R reloads; Esc closes it.")

    def sync_builder_movie_to_registry(self):
        try:
            root = self.get_root()
            _module, spec = self.builder_current_spec()
            path = sync_movie_spec_to_battle_registry(root, spec)
            self._clear_builder_deleted_key_tombstones()
            self.load_registry_tab()
            self.refresh_builder_dropdowns(show_errors=False)
            self.builder_status.set(f"Synced {spec['track_constant']} gag info plus movie timing/transforms/FX into {path.relative_to(root)}.")
        except Exception as exc:
            self.show_error("Could not sync movie timing to registry", exc)


    def preview_builder_level(self):
        try:
            root = self.get_root()
            module, spec = self.builder_current_spec()
            payload = {
                "module": module,
                "function_name": spec["function_name"],
                "spec": spec,
                "level": self.builder_level_index,
                "options": self.preview_options(),
            }
            self.add_source_preview_to_payload(payload, self.builder_source_preview)
            self.launch_preview(root, payload, self.builder_status)
        except Exception as exc:
            self.show_error("Could not launch preview", exc)

    def generate_and_preview_from_builder(self):
        try:
            root = self.get_root()
            module, spec = self.builder_current_spec()
            added_props = ensure_selected_props_registered(root, spec)
            path = generate_movie_module(root, module, spec)
            self.builder_source_preview = None
            self.load_movie_files()
            if added_props:
                self.load_props_tab()
                self.refresh_builder_dropdowns(show_errors=False)
            payload = {
                "module": module,
                "function_name": spec["function_name"],
                "spec": spec,
                "level": self.builder_level_index,
                "options": self.preview_options(),
            }
            self.launch_preview(root, payload, self.builder_status)
            prop_msg = f" Auto-registered props: {', '.join(added_props)}." if added_props else ""
            self.builder_status.set(f"Generated {path.name} and opened the preview.{prop_msg}")
        except Exception as exc:
            self.show_error("Could not generate and preview", exc)

    def preview_advanced_spec(self):
        try:
            root = self.get_root()
            module = self.module_var.get().strip() or derive_movie_names(self.track_var.get())[0]
            spec = self.current_spec()
            payload = {
                "module": module,
                "function_name": spec["function_name"],
                "spec": spec,
                "level": 0,
                "options": self.preview_options() if hasattr(self, "preview_damage_var") else {
                    "hit": True,
                    "damage": 24,
                    "defeat": False,
                    "loop": False,
                    "cog": "ds",
                },
            }
            self.add_source_preview_to_payload(payload, self.advanced_source_preview)
            self.launch_preview(root, payload, self.generator_status)
        except Exception as exc:
            self.show_error("Could not preview JSON spec", exc)

    def generate_from_builder(self, patch_dispatch: bool):
        try:
            root = self.get_root()
            module, spec = self.builder_current_spec()
            self.builder_source_preview = None
            added_props = ensure_selected_props_registered(root, spec)
            path = generate_movie_module(root, module, spec)
            prop_msg = f" Auto-registered props in BattleProps.py: {', '.join(added_props)}." if added_props else ""
            if patch_dispatch:
                patch_movie_dispatch(root, module, spec["function_name"], spec["track_constant"])
                self.builder_status.set(f"Generated {path.name} and patched Movie.py for {spec['track_constant']}.{prop_msg}")
            else:
                self.builder_status.set(f"Generated {path.name}. Use the patch button when you want Movie.py wired to this track.{prop_msg}")
            self.load_movie_files()
            if added_props:
                self.load_props_tab()
                self.refresh_builder_dropdowns(show_errors=False)
            if hasattr(self, "module_var"):
                self.module_var.set(module)
                self.function_var.set(spec["function_name"])
                self.track_var.set(spec["track_constant"])
                self.spec_text.set(json_pretty(spec))
        except Exception as exc:
            self.show_error("Could not generate movie", exc)

    def on_advanced_track_changed(self):
        track = self.track_var.get().strip().upper() or "MAGIC"
        module, function = derive_movie_names(track)
        self.track_var.set(track)
        self.module_var.set(module)
        self.function_var.set(function)
        self.advanced_source_preview = None
        self.new_default_spec()

    def new_default_spec(self):
        self.advanced_source_preview = None
        spec = json.loads(json.dumps(DEFAULT_MOVIE_SPEC))
        spec["track_constant"] = self.track_var.get().strip() or "MAGIC"
        spec["function_name"] = self.function_var.get().strip() or "doMagics"
        self.spec_text.set(json_pretty(spec))

    def load_spec_from_module(self):
        try:
            root = self.get_root()
            module = self.module_var.get().strip()
            spec, inferred = load_movie_spec_or_infer(
                root,
                module,
                self.track_var.get().strip(),
                self.function_var.get().strip(),
            )
            if spec is None:
                raise MovieEditorError(f"Could not load or infer editable fields from {module}.py.")
            self.spec_text.set(json_pretty(spec))
            self.track_var.set(spec.get("track_constant", self.track_var.get()))
            self.function_var.set(spec.get("function_name", self.function_var.get()))
            self.advanced_source_preview = (module, spec.get("function_name", self.function_var.get())) if inferred else None
            if inferred:
                self.generator_status.set(f"Loaded inferred JSON spec from existing {module}.py. Review timings before generating over it.")
            else:
                self.generator_status.set(f"Loaded spec from {module}.py.")
        except Exception as exc:
            self.show_error("Could not load movie spec", exc)

    def current_spec(self) -> dict:
        spec = json.loads(self.spec_text.get())
        spec["track_constant"] = self.track_var.get().strip() or spec.get("track_constant", "MAGIC")
        spec["function_name"] = self.function_var.get().strip() or spec.get("function_name", "doMagics")
        try:
            spec = normalize_movie_spec_for_source(self.get_root(), spec)
        except Exception:
            pass
        validate_movie_spec(spec)
        return spec

    def generate_module(self) -> Optional[Path]:
        try:
            root = self.get_root()
            module = self.module_var.get().strip()
            spec = self.current_spec()
            self.advanced_source_preview = None
            added_props = ensure_selected_props_registered(root, spec)
            path = generate_movie_module(root, module, spec)
            prop_msg = f" Auto-registered props in BattleProps.py: {', '.join(added_props)}." if added_props else ""
            self.generator_status.set(f"Generated {path.name}. Backup created if it already existed.{prop_msg}")
            self.load_movie_files()
            if added_props:
                self.load_props_tab()
                self.refresh_builder_dropdowns(show_errors=False)
            return path
        except Exception as exc:
            self.show_error("Could not generate movie module", exc)
            return None

    def generate_and_patch(self):
        try:
            root = self.get_root()
            module = self.module_var.get().strip()
            spec = self.current_spec()
            self.advanced_source_preview = None
            added_props = ensure_selected_props_registered(root, spec)
            path = generate_movie_module(root, module, spec)
            patch_movie_dispatch(root, module, spec["function_name"], spec["track_constant"])
            prop_msg = f" Auto-registered props in BattleProps.py: {', '.join(added_props)}." if added_props else ""
            self.generator_status.set(f"Generated {path.name} and patched Movie.py dispatch for {spec['track_constant']}.{prop_msg}")
            self.load_movie_files()
            if added_props:
                self.load_props_tab()
                self.refresh_builder_dropdowns(show_errors=False)
        except Exception as exc:
            self.show_error("Could not generate and patch", exc)


if __name__ == "__main__":
    app = MovieEditorApp()
    app.mainloop()
