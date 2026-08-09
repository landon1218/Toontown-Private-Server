#!/usr/bin/env python3
"""
Toontown Battle Camera Studio (4v4 view picker + custom angle editor)

Standalone Panda3D helper that places four Toons and four Cogs on the real
BattleBase 4v4 slots, then lets you:

* Cycle every stock MovieCamera view used by gag movies, with plain-English
  names and notes on which gags use each one.
* Fly the camera freely (WASD/QE move, arrow keys look) to compose new angles.
* Save the current camera as a named custom view, edit or delete existing
  custom views, and pick which space the view lives in:
      battle - fixed battle-space angle (same spot every time)
      toon   - follows the attacking Toon
      cog    - follows the target Cog
* Custom views are stored in toontown/toonbase/battle_camera_views.json and
  are immediately usable as a gag level's Camera value in the movie builder
  (works on stock tracks and generated Movie*.py tracks).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import traceback
from pathlib import Path


VIEW_REGISTRY_RELATIVE_PATH = Path("toontown") / "toonbase" / "battle_camera_views.json"

# Names that stock camera logic already owns; custom views may not shadow them.
RESERVED_VIEW_NAMES = {
    "throw", "sound", "squirt", "drop", "hammer", "lure-side",
    "boom-wide", "battle-wide", "wide", "menu", "default",
}

SPACE_ORDER = ("battle", "toon", "suit")
SPACE_LABELS = {
    "battle": "battle (fixed world angle)",
    "toon": "toon (follows attacking Toon)",
    "suit": "cog (follows target Cog)",
}


def parse_args() -> argparse.Namespace:
    default_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Preview and author Toontown battle camera views.")
    parser.add_argument("--root", default=str(default_root), help="Project root containing toontown/ and resources/.")
    return parser.parse_args()


def add_repo_panda_paths(root: Path) -> None:
    ppython_file = root / "PPYTHON_PATH"
    if not ppython_file.exists():
        return
    try:
        raw_path = ppython_file.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except Exception:
        return
    if not raw_path:
        return

    ppython_path = Path(raw_path)
    panda_root = ppython_path.parent.parent
    panda_package = panda_root / "panda3d"
    if panda_root.exists() and str(panda_root) not in sys.path:
        sys.path.insert(0, str(panda_root))
    if not panda_package.exists():
        return

    try:
        import panda3d
    except Exception:
        return

    package_path = str(panda_package)
    if package_path not in getattr(panda3d, "__path__", []):
        panda3d.__path__.append(package_path)


def configure_panda(root: Path) -> None:
    os.chdir(str(root))
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    add_repo_panda_paths(root)

    from panda3d.core import Filename, loadPrcFile, loadPrcFileData

    config_path = root / "etc" / "Configrc.prc"
    if config_path.exists():
        loadPrcFile(Filename.fromOsSpecific(str(config_path)))

    resources = Filename.fromOsSpecific(str(root / "resources")).getFullpath()
    loadPrcFileData(
        "battle-view-picker",
        "\n".join(
            [
                "window-title Toontown Battle Camera Studio",
                "win-size 1280 720",
                "sync-video #f",
                "show-frame-rate-meter #t",
                "audio-music-active #f",
                f"model-path {resources}",
            ]
        ),
    )


def views_json_path(root: Path) -> Path:
    return root / VIEW_REGISTRY_RELATIVE_PATH


def load_custom_views(root: Path) -> dict:
    path = views_json_path(root)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    views = data.get("views", {}) if isinstance(data, dict) else {}
    if not isinstance(views, dict):
        return {}
    return {str(name): view for name, view in views.items() if isinstance(view, dict)}


def save_custom_views(root: Path, views: dict) -> Path:
    path = views_json_path(root)
    payload = {
        "description": (
            "Custom battle camera views for gag movies. Create and edit these with "
            "tools/movie_editor/tt_battle_view_picker.py, then use a view's name as a gag "
            "level's 'camera' value in the movie builder / gag battle registry."
        ),
        "schema": 1,
        "views": views,
    }
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data["views"] = views
                data.setdefault("schema", 1)
                payload = data
        except Exception:
            pass
        shutil.copy2(path, path.with_suffix(path.suffix + ".view_picker_backup"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return path


def valid_view_name(name: str) -> bool:
    return bool(re.match(r"^[A-Za-z0-9][A-Za-z0-9_\-]*$", name or ""))


# Stock views. "kind" selects how the shot is applied:
#   battle_cam   - the battle's own resting camera (menu / default)
#   movie_camera - a MovieCamera.<function>(actor, duration) shot
#   held         - a raw MovieCamera.heldShot with fixed battle-space coords
# "actor" picks which focused avatar the shot follows ("toon" or "suit").
STOCK_VIEW_SPECS = [
    {"name": "Gag menu camera", "detail": "The camera Toons see while picking gags.",
     "kind": "battle_cam", "camera": "menu"},
    {"name": "Battle resting camera", "detail": "Default battle camera between movies.",
     "kind": "battle_cam", "camera": "default"},

    {"name": "Wide: whole battle, Toon side", "detail": "Used by: generic wide gag overview.",
     "kind": "movie_camera", "function": "allGroupShot"},
    {"name": "Wide: whole battle, low + level", "detail": "Used by: Trap, Lure, Drop impact, Hammer impact, lure-side style.",
     "kind": "movie_camera", "function": "allGroupLowShot"},
    {"name": "Wide: whole battle, low diagonal", "detail": "Used by: wide alternates and custom props.",
     "kind": "movie_camera", "function": "allGroupLowDiagonalShot"},
    {"name": "Wide: far pullback (boom-wide style)", "detail": "Used by: BOOM gags via the boom-wide camera style.",
     "kind": "held", "pos": (24, 0, 5.2), "hpr": (89, -8, 0)},
    {"name": "Wide: sprinkler battle", "detail": "Used by: Squirt sprinkler level.",
     "kind": "movie_camera", "function": "sprinklerWideBattleShot"},
    {"name": "Wide: rainbow Toon-Up", "detail": "Used by: Heal rainbow level.",
     "kind": "movie_camera", "function": "rainbowToonupWideShot"},

    {"name": "Toon row: group shot", "detail": "Used by: Toon-Up group heals.",
     "kind": "movie_camera", "function": "toonGroupShot"},
    {"name": "Toon row: low looking up", "detail": "Used by: tall Toon-Up / big prop setups.",
     "kind": "movie_camera", "function": "toonGroupHighShot"},

    {"name": "Cog row: group shot", "detail": "Used by: Cog reaction groups.",
     "kind": "movie_camera", "function": "suitGroupShot"},
    {"name": "Cog row: low left", "detail": "Used by: Cog-side close groups.",
     "kind": "movie_camera", "function": "suitGroupLowLeftShot"},
    {"name": "Cog row: 3/4 from behind (random side)", "detail": "Used by: Sound close, Throw/Squirt/Drop group close. Picks left/right at random.",
     "kind": "movie_camera", "function": "suitGroupThreeQuarterLeftBehindShot"},
    {"name": "Cog row: wake-up", "detail": "Used by: lured Cogs waking up.",
     "kind": "movie_camera", "function": "suitWakeUpShot"},

    {"name": "Focused Toon: close-up", "detail": "Generic close-up on the focused Toon.",
     "kind": "movie_camera", "function": "avatarCloseUpShot", "actor": "toon"},
    {"name": "Focused Toon: throw close-up", "detail": "Used by: Throw/Squirt/Drop/Fire opens, Hammer pullout.",
     "kind": "movie_camera", "function": "avatarCloseUpThrowShot", "actor": "toon"},
    {"name": "Focused Toon: 3/4 right", "detail": "Used by: Throw/Squirt/Drop open alternates.",
     "kind": "movie_camera", "function": "avatarCloseUpThreeQuarterRightShot", "actor": "toon"},
    {"name": "Focused Toon: 3/4 right, wide", "detail": "Used by: Sound level 7 open / larger props.",
     "kind": "movie_camera", "function": "avatarCloseUpThreeQuarterRightShotWide", "actor": "toon"},
    {"name": "Focused Toon: zoom in", "detail": "Moving shot that pushes toward the Toon.",
     "kind": "movie_camera", "function": "avatarCloseUpZoomShot", "actor": "toon"},
    {"name": "Focused Toon: from behind", "detail": "Used by: Throw/Squirt/Drop open alternates.",
     "kind": "movie_camera", "function": "avatarBehindShot", "actor": "toon"},
    {"name": "Focused Toon: behind + high", "detail": "High crane angle from behind the Toon.",
     "kind": "movie_camera", "function": "avatarBehindHighShot", "actor": "toon"},
    {"name": "Focused Toon: behind high-right", "detail": "Used by: Lure with train / dramatic setups.",
     "kind": "movie_camera", "function": "avatarBehindHighRightShot", "actor": "toon"},
    {"name": "Focused Toon: behind 3/4 right", "detail": "Over-the-shoulder from the Toon's right.",
     "kind": "movie_camera", "function": "avatarBehindThreeQuarterRightShot", "actor": "toon"},
    {"name": "Focused Toon: Fire aiming", "detail": "Used by: Fire opens.",
     "kind": "movie_camera", "function": "avatarCloseUpFireShot", "actor": "toon"},

    {"name": "Focused Cog: hit close-up", "detail": "Used by: Throw/Squirt/Drop closes on the target.",
     "kind": "movie_camera", "function": "avatarCloseUpThrowShot", "actor": "suit"},
    {"name": "Focused Cog: 3/4 left", "detail": "Used by: hit reaction closes.",
     "kind": "movie_camera", "function": "avatarCloseUpThreeQuarterLeftShot", "actor": "suit"},
    {"name": "Focused Cog: 3/4 right", "detail": "Used by: hit reaction alternates.",
     "kind": "movie_camera", "function": "avatarCloseUpThreeQuarterRightShot", "actor": "suit"},
    {"name": "Focused Cog: Fire target", "detail": "Used by: Fire target closes.",
     "kind": "movie_camera", "function": "avatarCloseUpThreeQuarterLeftFireShot", "actor": "suit"},
]

TOON_DNA_CHOICES = [
    ("dls", "ls", "l", "m", 8),
    ("cls", "ls", "l", "f", 10),
    ("hls", "ls", "l", "m", 14),
    ("rls", "ls", "l", "f", 4),
]

COG_CHOICES = ["f", "ds", "bc", "ms"]

FLY_SPEEDS = (4.0, 9.0, 18.0)
FLY_TURN_SPEED = 70.0


class PreviewMovieBookkeeping:
    def __init__(self):
        self.render_props = []
        self.particle_effects = []
        self.suitAttackDicts = []

    def needRestoreRenderProp(self, prop):
        if prop not in self.render_props:
            self.render_props.append(prop)

    def clearRenderProp(self, prop):
        if prop in self.render_props:
            self.render_props.remove(prop)

    def needRestoreParticleEffect(self, effect):
        if effect not in self.particle_effects:
            self.particle_effects.append(effect)

    def clearRestoreParticleEffect(self, effect):
        if effect in self.particle_effects:
            self.particle_effects.remove(effect)

    def needRestoreColor(self):
        pass

    def clearRestoreColor(self):
        pass

    def needRestoreHips(self):
        pass

    def clearRestoreHips(self):
        pass

    def needRestoreHeadScale(self):
        pass

    def clearRestoreHeadScale(self):
        pass

    def needRestoreToonScale(self):
        pass

    def clearRestoreToonScale(self):
        pass


class PreviewRepository:
    def __init__(self, do_id_to_obj):
        self.doId2do = do_id_to_obj
        self.newsManager = self

    def isHolidayRunning(self, _holiday_id):
        return False


class PreviewBattle:
    def __init__(self, node_path, toon_points, suit_points):
        self.node_path = node_path
        self.toonPoints = toon_points
        self.suitPoints = suit_points
        self.toons = []
        self.suits = []
        self.activeToons = self.toons
        self.activeSuits = self.suits
        self.luredSuits = []
        self.movie = PreviewMovieBookkeeping()
        self.interactivePropTrackBonus = -1

    def __getattr__(self, name):
        return getattr(self.node_path, name)

    def getActorPosHpr(self, actor, actorList=None):
        from panda3d.core import Point3, VBase3

        if actorList is None or actorList == []:
            actorList = self.activeSuits if actor in self.activeSuits else self.activeToons
        if actor in self.activeSuits:
            index = self.activeSuits.index(actor)
            point = self.suitPoints[len(self.activeSuits) - 1][index]
            return Point3(point[0]), VBase3(point[1], 0.0, 0.0)
        if actor in self.activeToons:
            index = self.activeToons.index(actor)
            point = self.toonPoints[len(self.activeToons) - 1][index]
            return Point3(point[0]), VBase3(point[1], 0.0, 0.0)
        return actor.getPos(self.node_path), VBase3(0.0, 0.0, 0.0)

    def isSuitLured(self, suit):
        return suit in self.luredSuits

    def uniqueBattleName(self, name):
        return "view-picker-%s" % name


class BattleViewPickerApp:
    def __init__(self, root: Path):
        from direct.showbase.ShowBase import ShowBase

        self.root = root
        self.base = ShowBase()
        self.base.disableMouse()
        self.base.setBackgroundColor(0.025, 0.025, 0.032, 1)
        self.base.enableParticles()

        self.view_index = 0
        self.toon_index = 0
        self.suit_index = 0
        self.current_interval = None
        self.labels_visible = True
        self.overlay_visible = True
        self.actor_labels = []
        self.buttons = []

        self.custom_views = load_custom_views(root)
        self.fly_mode = False
        self.fly_speed_index = 1
        self.save_space_index = 0
        self.prompt_open = False
        self.pending_delete_name = None
        self.status_message = ""

        self._build_scene()
        self._build_actors()
        self._build_overlay()
        self._build_name_prompt()
        self._bind_controls()
        self.base.taskMgr.add(self._fly_task, "battleViewPickerFly")
        self.apply_view()

    # ------------------------------------------------------------------ scene

    def _build_scene(self):
        from panda3d.core import AmbientLight, CardMaker, DirectionalLight, LineSegs, Vec4

        render = self.base.render
        self.stage = render.attachNewNode("battleViewPickerStage")
        self.battle_np = self.stage.attachNewNode("battleViewPickerBattle")

        ambient = AmbientLight("battleViewAmbient")
        ambient.setColor(Vec4(0.45, 0.45, 0.45, 1))
        self.stage.setLight(self.stage.attachNewNode(ambient))

        key = DirectionalLight("battleViewKey")
        key.setColor(Vec4(0.95, 0.92, 0.84, 1))
        key_np = self.stage.attachNewNode(key)
        key_np.setHpr(-35, -48, 0)
        self.stage.setLight(key_np)

        fill = DirectionalLight("battleViewFill")
        fill.setColor(Vec4(0.28, 0.38, 0.55, 1))
        fill_np = self.stage.attachNewNode(fill)
        fill_np.setHpr(145, -22, 0)
        self.stage.setLight(fill_np)

        floor_maker = CardMaker("battleViewFloor")
        floor_maker.setFrame(-11, 11, -11, 11)
        floor = self.battle_np.attachNewNode(floor_maker.generate())
        floor.setP(-90)
        floor.setZ(-0.03)
        floor.setColor(0.018, 0.019, 0.024, 1)

        lines = LineSegs("battleViewGrid")
        lines.setColor(0.17, 0.17, 0.19, 1)
        lines.setThickness(1.0)
        for value in range(-10, 11, 2):
            lines.moveTo(value, -10, 0.005)
            lines.drawTo(value, 10, 0.005)
            lines.moveTo(-10, value, 0.005)
            lines.drawTo(10, value, 0.005)
        self.battle_np.attachNewNode(lines.create())

    def _build_actors(self):
        from toontown.battle.BattleBase import BattleBase

        self.battle = PreviewBattle(self.battle_np, BattleBase.toonPoints, BattleBase.suitPoints)
        self.toons = [self._make_toon(index, dna) for index, dna in enumerate(TOON_DNA_CHOICES)]
        self.suits = [self._make_suit(index, cog_name) for index, cog_name in enumerate(COG_CHOICES)]
        self.battle.toons = self.toons
        self.battle.suits = self.suits
        self.battle.activeToons = self.toons
        self.battle.activeSuits = self.suits

        do_id_to_obj = {}
        for actor in self.toons + self.suits:
            do_id_to_obj[actor.doId] = actor
        self.base.localAvatar = self.toons[0]
        self.base.cr = PreviewRepository(do_id_to_obj)

        self._place_actors()

    def _make_toon(self, index, dna_tuple):
        from toontown.toon import Toon, ToonDNA

        head, torso, legs, gender, color = dna_tuple
        Toon.compileGlobalAnimList()
        toon = Toon.Toon()
        dna = ToonDNA.ToonDNA()
        dna.newToon((head, torso, legs, gender), color=color)
        toon.setDNA(dna)
        toon.doId = 1000 + index
        toon.setName("Toon %d" % (index + 1))
        toon.reparentTo(self.battle_np)
        toon.loop("neutral")
        toon.nametag3d.hide()
        self._make_actor_label(toon, "Toon %d" % (index + 1), (0.35, 0.9, 1.0, 1.0))
        return toon

    def _make_suit(self, index, cog_name):
        from toontown.suit import Suit, SuitDNA

        dna = SuitDNA.SuitDNA()
        dna.newSuit(cog_name)
        suit = Suit.Suit()
        suit.doId = 2000 + index
        suit.setDNA(dna)
        suit.setName("Cog %d (%s)" % (index + 1, cog_name))
        suit.maxHP = 100
        suit.currHP = 100
        suit.uniqueName = lambda name, do_id=suit.doId: "view-picker-suit-%s-%s" % (do_id, name)
        suit.getVirtual = lambda: False
        suit.updateDisplayNameWithHP = lambda *args, **kwargs: None
        suit.notifyHPChange = lambda *args, **kwargs: None
        suit.reparentTo(self.battle_np)
        suit.loop("neutral")
        suit.nametag3d.hide()
        if suit.healthBar:
            suit.healthBar.show()
        self._make_actor_label(suit, "Cog %d" % (index + 1), (1.0, 0.45, 0.35, 1.0))
        return suit

    def _make_actor_label(self, actor, text, color):
        from panda3d.core import TextNode

        text_node = TextNode(text)
        text_node.setAlign(TextNode.ACenter)
        text_node.setText(text)
        text_node.setTextColor(*color)
        text_node.setShadow(0.05, 0.05)
        text_node.setShadowColor(0, 0, 0, 1)
        label = actor.attachNewNode(text_node)
        label.setBillboardPointEye()
        label.setScale(0.34)
        label.setPos(0, 0, actor.getHeight() + 0.45)
        self.actor_labels.append((label, text_node, text, color))

    def _place_actors(self):
        from toontown.battle.BattleBase import BattleBase

        for marker in getattr(self, "slot_markers", []):
            marker.removeNode()
        self.slot_markers = []

        for index, toon in enumerate(self.toons):
            point, heading = BattleBase.toonPoints[3][index]
            toon.setPosHpr(point[0], point[1], point[2], heading, 0, 0)
            self.slot_markers.append(self._make_slot_marker(point, (0.0, 0.45, 0.75, 0.22)))

        for index, suit in enumerate(self.suits):
            point, heading = BattleBase.suitPoints[3][index]
            suit.setPosHpr(point[0], point[1], point[2], heading, 0, 0)
            self.slot_markers.append(self._make_slot_marker(point, (0.75, 0.15, 0.08, 0.24)))

    def _make_slot_marker(self, point, color):
        from panda3d.core import CardMaker

        card = CardMaker("battleSlotMarker")
        card.setFrame(-0.48, 0.48, -0.48, 0.48)
        marker = self.battle_np.attachNewNode(card.generate())
        marker.setP(-90)
        marker.setPos(point[0], point[1], 0.012)
        marker.setColor(*color)
        marker.setTransparency(1)
        return marker

    # ---------------------------------------------------------------- overlay

    def _build_overlay(self):
        from direct.gui.DirectGui import DirectButton
        from direct.gui.OnscreenText import OnscreenText
        from panda3d.core import TextNode

        self.status_text = OnscreenText(
            text="",
            pos=(-1.31, 0.93),
            align=TextNode.ALeft,
            scale=0.041,
            fg=(0.9, 0.94, 1, 1),
            mayChange=True,
        )
        self.pose_text = OnscreenText(
            text="",
            pos=(-1.31, 0.70),
            align=TextNode.ALeft,
            scale=0.034,
            fg=(0.72, 0.78, 0.88, 1),
            mayChange=True,
        )
        self.message_text = OnscreenText(
            text="",
            pos=(-1.31, 0.62),
            align=TextNode.ALeft,
            scale=0.036,
            fg=(1.0, 0.85, 0.4, 1),
            mayChange=True,
        )
        self.help_text = OnscreenText(
            text=(
                "Left/Right views    F fly (WASD/QE move, arrows look, 1/2/3 speed)    T/C focus    B save space\n"
                "N save new view    O overwrite view    X delete view    G reload file    +/- FOV    P print    V labels    H hide UI    Esc quit"
            ),
            pos=(0, -0.90),
            align=TextNode.ACenter,
            scale=0.034,
            fg=(0.68, 0.72, 0.82, 1),
        )

        button_specs = [
            ("<", (-1.24, 0, -0.80), self.previous_view),
            (">", (-1.13, 0, -0.80), self.next_view),
            ("Fly", (-0.98, 0, -0.80), self.toggle_fly_mode),
            ("Save new", (-0.76, 0, -0.80), self.begin_save_new_view),
            ("Overwrite", (-0.48, 0, -0.80), self.overwrite_current_view),
            ("Delete", (-0.20, 0, -0.80), self.delete_current_view),
            ("Space", (0.02, 0, -0.80), self.cycle_save_space),
            ("Toon", (0.78, 0, -0.80), self.next_toon),
            ("Cog", (0.98, 0, -0.80), self.next_suit),
            ("Labels", (1.18, 0, -0.80), self.toggle_labels),
        ]
        for text, pos, command in button_specs:
            button = DirectButton(text=text, scale=0.05, pos=pos, command=command)
            self.buttons.append(button)

    def _build_name_prompt(self):
        from direct.gui.DirectGui import DirectEntry, DirectFrame, DirectLabel

        self.prompt_frame = DirectFrame(
            frameColor=(0.05, 0.06, 0.09, 0.92),
            frameSize=(-0.85, 0.85, -0.22, 0.22),
            pos=(0, 0, 0.1),
        )
        self.prompt_label = DirectLabel(
            parent=self.prompt_frame,
            text="Name the new camera view (letters, numbers, - and _).\nEnter saves, Esc cancels.",
            scale=0.05,
            pos=(0, 0, 0.10),
            frameColor=(0, 0, 0, 0),
            text_fg=(0.92, 0.95, 1, 1),
        )
        self.prompt_entry = DirectEntry(
            parent=self.prompt_frame,
            scale=0.06,
            pos=(-0.62, 0, -0.06),
            width=21,
            numLines=1,
            focus=0,
            command=self._commit_name_prompt,
            frameColor=(0.9, 0.92, 0.96, 1),
            text_fg=(0.05, 0.05, 0.08, 1),
        )
        self.prompt_frame.hide()

    # --------------------------------------------------------------- controls

    def _bind_controls(self):
        self.base.accept("escape", self.on_escape)
        self.base.accept("arrow_left", self.previous_view)
        self.base.accept("arrow_right", self.next_view)
        self.base.accept("page_up", self.previous_view)
        self.base.accept("page_down", self.next_view)
        self.base.accept("t", self.next_toon)
        self.base.accept("shift-t", self.previous_toon)
        self.base.accept("c", self.next_suit)
        self.base.accept("shift-c", self.previous_suit)
        self.base.accept("v", self.toggle_labels)
        self.base.accept("h", self.toggle_overlay)
        self.base.accept("p", self.print_camera)
        self.base.accept("f", self.toggle_fly_mode)
        self.base.accept("n", self.begin_save_new_view)
        self.base.accept("o", self.overwrite_current_view)
        self.base.accept("x", self.delete_current_view)
        self.base.accept("g", self.reload_views)
        self.base.accept("b", self.cycle_save_space)
        self.base.accept("1", self.set_fly_speed, [0])
        self.base.accept("2", self.set_fly_speed, [1])
        self.base.accept("3", self.set_fly_speed, [2])
        self.base.accept("=", self.adjust_fov, [-5.0])
        self.base.accept("+", self.adjust_fov, [-5.0])
        self.base.accept("-", self.adjust_fov, [5.0])
        self.base.accept("wheel_up", self.adjust_fov, [-2.5])
        self.base.accept("wheel_down", self.adjust_fov, [2.5])

    def on_escape(self):
        if self.prompt_open:
            self.close_name_prompt()
            return
        sys.exit(0)

    # ------------------------------------------------------------- view lists

    def combined_views(self):
        entries = [("stock", spec) for spec in STOCK_VIEW_SPECS]
        entries.extend(("custom", name) for name in sorted(self.custom_views, key=str.lower))
        return entries

    def current_view_entry(self):
        entries = self.combined_views()
        if not entries:
            return ("stock", STOCK_VIEW_SPECS[0])
        self.view_index = self.view_index % len(entries)
        return entries[self.view_index]

    def current_custom_view_name(self):
        kind, value = self.current_view_entry()
        return value if kind == "custom" else None

    def select_custom_view(self, name):
        for index, (kind, value) in enumerate(self.combined_views()):
            if kind == "custom" and value == name:
                self.view_index = index
                return

    # ------------------------------------------------------------- navigation

    def previous_view(self):
        if self.prompt_open:
            return
        if self.fly_mode:
            return
        self.pending_delete_name = None
        self.view_index = (self.view_index - 1) % len(self.combined_views())
        self.apply_view()

    def next_view(self):
        if self.prompt_open:
            return
        if self.fly_mode:
            return
        self.pending_delete_name = None
        self.view_index = (self.view_index + 1) % len(self.combined_views())
        self.apply_view()

    def previous_toon(self):
        if self.prompt_open:
            return
        self.toon_index = (self.toon_index - 1) % len(self.toons)
        self.apply_view(keep_camera=self.fly_mode)

    def next_toon(self):
        if self.prompt_open:
            return
        self.toon_index = (self.toon_index + 1) % len(self.toons)
        self.apply_view(keep_camera=self.fly_mode)

    def previous_suit(self):
        if self.prompt_open:
            return
        self.suit_index = (self.suit_index - 1) % len(self.suits)
        self.apply_view(keep_camera=self.fly_mode)

    def next_suit(self):
        if self.prompt_open:
            return
        self.suit_index = (self.suit_index + 1) % len(self.suits)
        self.apply_view(keep_camera=self.fly_mode)

    def toggle_labels(self):
        if self.prompt_open:
            return
        self.labels_visible = not self.labels_visible
        for label, _text_node, _text, _color in self.actor_labels:
            if self.labels_visible:
                label.show()
            else:
                label.hide()

    def toggle_overlay(self):
        if self.prompt_open:
            return
        self.overlay_visible = not self.overlay_visible
        widgets = [self.status_text, self.pose_text, self.message_text, self.help_text] + self.buttons
        for widget in widgets:
            if self.overlay_visible:
                widget.show()
            else:
                widget.hide()

    def selected_actor(self, kind):
        if kind == "suit":
            return self.suits[self.suit_index]
        return self.toons[self.toon_index]

    def stop_current_interval(self):
        if self.current_interval:
            try:
                self.current_interval.finish()
            except Exception:
                pass
            self.current_interval = None

    # -------------------------------------------------------------- fly mode

    def toggle_fly_mode(self):
        if self.prompt_open:
            return
        self.fly_mode = not self.fly_mode
        self.stop_current_interval()
        if self.fly_mode:
            self.set_message("Fly mode ON: WASD move, Q/E down/up, arrow keys look, 1/2/3 speed. F to stop.")
        else:
            self.set_message("Fly mode OFF. Camera stays where you left it; N saves it as a new view.")
        self.update_status()

    def set_fly_speed(self, index):
        if self.prompt_open:
            return
        self.fly_speed_index = max(0, min(len(FLY_SPEEDS) - 1, index))
        if self.fly_mode:
            self.set_message("Fly speed %d/%d." % (self.fly_speed_index + 1, len(FLY_SPEEDS)))
            self.update_status()

    def _fly_task(self, task):
        if not self.fly_mode or self.prompt_open:
            return task.cont
        from panda3d.core import KeyboardButton

        watcher = self.base.mouseWatcherNode
        if watcher is None:
            return task.cont
        dt = globalClock.getDt()
        camera = self.base.camera
        if camera is None:
            return task.cont

        speed = FLY_SPEEDS[self.fly_speed_index]
        if watcher.isButtonDown(KeyboardButton.shift()):
            speed *= 2.0

        def down(char):
            return watcher.isButtonDown(KeyboardButton.asciiKey(char))

        forward = (1.0 if down("w") else 0.0) - (1.0 if down("s") else 0.0)
        strafe = (1.0 if down("d") else 0.0) - (1.0 if down("a") else 0.0)
        lift = (1.0 if down("e") else 0.0) - (1.0 if down("q") else 0.0)
        if forward or strafe or lift:
            quat = camera.getQuat(self.base.render)
            move = (quat.getForward() * forward + quat.getRight() * strafe + quat.getUp() * lift)
            camera.setPos(camera.getPos(self.base.render) + move * speed * dt)

        turn_h = (1.0 if watcher.isButtonDown(KeyboardButton.left()) else 0.0) - (
            1.0 if watcher.isButtonDown(KeyboardButton.right()) else 0.0)
        turn_p = (1.0 if watcher.isButtonDown(KeyboardButton.up()) else 0.0) - (
            1.0 if watcher.isButtonDown(KeyboardButton.down()) else 0.0)
        if turn_h or turn_p:
            hpr = camera.getHpr(self.base.render)
            new_p = max(-89.0, min(89.0, hpr[1] + turn_p * FLY_TURN_SPEED * dt))
            camera.setHpr(self.base.render, hpr[0] + turn_h * FLY_TURN_SPEED * dt, new_p, 0.0)

        if int(task.frame) % 6 == 0:
            self.pose_text.setText(self.camera_pose_string())
        return task.cont

    # ------------------------------------------------------------ apply views

    def apply_view(self, keep_camera=False):
        from toontown.battle import MovieCamera
        from toontown.toonbase import ToontownBattleGlobals

        self.stop_current_interval()
        if self.base.camera is None:
            self._update_actor_label_focus()
            self.update_status()
            return
        if keep_camera:
            self._update_actor_label_focus()
            self.update_status()
            return

        self.fly_mode = False
        kind, value = self.current_view_entry()
        if kind == "custom":
            self._apply_custom_view(value)
        else:
            self._apply_stock_view(value, MovieCamera, ToontownBattleGlobals)

        self._update_actor_label_focus()
        self.update_status()

    def _apply_stock_view(self, spec, MovieCamera, ToontownBattleGlobals):
        if spec["kind"] == "battle_cam":
            self.base.camera.setPosHpr(ToontownBattleGlobals.BattleCamDefaultPos, ToontownBattleGlobals.BattleCamDefaultHpr)
            if spec["camera"] == "menu":
                self.base.camLens.setFov(ToontownBattleGlobals.BattleCamMenuFov)
            else:
                self.base.camLens.setFov(ToontownBattleGlobals.BattleCamDefaultFov)
        elif spec["kind"] == "held":
            self.base.camLens.setFov(ToontownBattleGlobals.BattleCamDefaultFov)
            x, y, z = spec["pos"]
            h, p, r = spec["hpr"]
            self.base.camera.setPosHpr(self.battle_np, x, y, z, h, p, r)
        else:
            self.base.camLens.setFov(ToontownBattleGlobals.BattleCamDefaultFov)
            actor = self.selected_actor(spec.get("actor", "toon"))
            shot = getattr(MovieCamera, spec["function"])
            self.current_interval = shot(actor, 0.08)
            self.current_interval.start()

    def _apply_custom_view(self, name):
        from toontown.toonbase import ToontownBattleGlobals

        view = self.custom_views.get(name) or {}
        space = str(view.get("space") or "battle").lower()
        pos = view.get("pos") or [10.0, 0.0, 10.0]
        hpr = view.get("hpr") or [89.0, -30.0, 0.0]
        anchor = self.battle_np
        if space == "toon":
            anchor = self.toons[self.toon_index]
        elif space == "suit":
            anchor = self.suits[self.suit_index]
        try:
            fov = float(view.get("fov") or 0.0)
        except Exception:
            fov = 0.0
        self.base.camLens.setFov(fov if fov > 0.0 else ToontownBattleGlobals.BattleCamDefaultFov)
        self.base.camera.setPosHpr(
            anchor,
            float(pos[0]), float(pos[1]), float(pos[2]),
            float(hpr[0]), float(hpr[1]), float(hpr[2]),
        )

    # ------------------------------------------------------------ save/delete

    def save_space(self):
        return SPACE_ORDER[self.save_space_index % len(SPACE_ORDER)]

    def cycle_save_space(self):
        if self.prompt_open:
            return
        self.save_space_index = (self.save_space_index + 1) % len(SPACE_ORDER)
        self.set_message("New views save in %s space." % SPACE_LABELS[self.save_space()])
        self.update_status()

    def _space_anchor(self, space):
        if space == "toon":
            return self.toons[self.toon_index]
        if space == "suit":
            return self.suits[self.suit_index]
        return self.battle_np

    def capture_view(self, space):
        camera = self.base.camera
        anchor = self._space_anchor(space)
        pos = camera.getPos(anchor)
        hpr = camera.getHpr(anchor)
        return {
            "space": space,
            "pos": [round(pos[0], 3), round(pos[1], 3), round(pos[2], 3)],
            "hpr": [round(hpr[0], 3), round(hpr[1], 3), round(hpr[2], 3)],
            "fov": round(float(self.base.camLens.getFov()[0]), 1),
        }

    def begin_save_new_view(self):
        if self.prompt_open or self.base.camera is None:
            return
        self.stop_current_interval()
        self.prompt_open = True
        self.pending_delete_name = None
        self.prompt_label["text"] = (
            "Name the new camera view (saved in %s space).\n"
            "Letters, numbers, - and _ only. Enter saves, Esc cancels." % SPACE_LABELS[self.save_space()]
        )
        self.prompt_entry.enterText("")
        self.prompt_frame.show()
        self.prompt_entry["focus"] = 1

    def close_name_prompt(self):
        self.prompt_open = False
        self.prompt_entry["focus"] = 0
        self.prompt_frame.hide()

    def _commit_name_prompt(self, text):
        name = (text or "").strip()
        self.close_name_prompt()
        if not name:
            self.set_message("Save cancelled: no name given.")
            return
        if not valid_view_name(name):
            self.set_message("Save cancelled: names use letters, numbers, - and _ only.")
            return
        if name.lower() in RESERVED_VIEW_NAMES:
            self.set_message("Save cancelled: '%s' is a stock camera style name." % name)
            return
        existed = name in self.custom_views
        view = self.capture_view(self.save_space())
        if existed:
            old = self.custom_views.get(name) or {}
            if old.get("notes"):
                view["notes"] = old["notes"]
        self.custom_views[name] = view
        self._write_views()
        self.select_custom_view(name)
        self.apply_view()
        self.set_message(
            "%s custom view '%s' (%s space, fov %.1f). Use it as the gag's Camera value."
            % ("Updated" if existed else "Saved", name, view["space"], view["fov"])
        )

    def overwrite_current_view(self):
        if self.prompt_open:
            return
        name = self.current_custom_view_name()
        if not name:
            self.set_message("Select a custom view first (or press N to save a new one).")
            return
        old = self.custom_views.get(name) or {}
        space = str(old.get("space") or self.save_space()).lower()
        if space not in SPACE_ORDER:
            space = "battle"
        view = self.capture_view(space)
        if old.get("notes"):
            view["notes"] = old["notes"]
        self.custom_views[name] = view
        self._write_views()
        self.fly_mode = False
        self.apply_view()
        self.set_message("Overwrote custom view '%s' with the current camera (%s space)." % (name, space))

    def delete_current_view(self):
        if self.prompt_open:
            return
        name = self.current_custom_view_name()
        if not name:
            self.set_message("Only custom views can be deleted. Select one first.")
            return
        if self.pending_delete_name != name:
            self.pending_delete_name = name
            self.set_message("Press X/Delete again to permanently delete custom view '%s'." % name)
            return
        self.pending_delete_name = None
        self.custom_views.pop(name, None)
        self._write_views()
        self.view_index = max(0, self.view_index - 1)
        self.apply_view()
        self.set_message("Deleted custom view '%s'. Gags still naming it fall back to their stock camera." % name)

    def reload_views(self):
        if self.prompt_open:
            return
        self.custom_views = load_custom_views(self.root)
        self.view_index = min(self.view_index, len(self.combined_views()) - 1)
        self.apply_view()
        self.set_message("Reloaded %d custom view(s) from %s." % (len(self.custom_views), VIEW_REGISTRY_RELATIVE_PATH))

    def _write_views(self):
        try:
            save_custom_views(self.root, self.custom_views)
        except Exception as exc:
            self.set_message("Could not save views file: %s" % exc)

    # ----------------------------------------------------------------- status

    def set_message(self, text):
        self.status_message = text
        if hasattr(self, "message_text"):
            self.message_text.setText(text)

    def update_status(self):
        entries = self.combined_views()
        kind, value = self.current_view_entry()
        if kind == "custom":
            view = self.custom_views.get(value) or {}
            space = str(view.get("space") or "battle").lower()
            title = "%s  [custom view]" % value
            detail = "Space: %s   fov %s" % (
                SPACE_LABELS.get(space, space),
                view.get("fov", "default"),
            )
            if view.get("notes"):
                detail += "   %s" % view["notes"]
            usable = "Usable now: set a gag level's Camera value to '%s' in the movie builder." % value
        else:
            title = "%s  [stock]" % value["name"]
            if value["kind"] == "movie_camera":
                follows = "focused %s" % ("Cog" if value.get("actor") == "suit" else "Toon") if value.get("actor") else "battle"
                detail = "%s   (MovieCamera.%s, anchored to %s)" % (value["detail"], value["function"], follows)
            elif value["kind"] == "held":
                detail = "%s   (fixed battle-space shot)" % value["detail"]
            else:
                detail = value["detail"]
            usable = "Stock view: fly from here (F) and save your own variant with N."

        self.status_text.setText(
            "View %d/%d: %s\n%s\n%s\nFocus: Toon %d / Cog %d      Save space: %s      Fly: %s (speed %d/%d)"
            % (
                self.view_index + 1,
                len(entries),
                title,
                detail,
                usable,
                self.toon_index + 1,
                self.suit_index + 1,
                SPACE_LABELS[self.save_space()],
                "ON" if self.fly_mode else "off",
                self.fly_speed_index + 1,
                len(FLY_SPEEDS),
            )
        )
        self.pose_text.setText(self.camera_pose_string())
        self.message_text.setText(self.status_message)

    def camera_pose_string(self):
        if self.base.camera is None:
            return "Camera unavailable in headless mode."
        pos = self.base.camera.getPos(self.battle_np)
        hpr = self.base.camera.getHpr(self.battle_np)
        fov = self.base.camLens.getFov()
        return "Camera (battle space): pos(%.2f, %.2f, %.2f)  hpr(%.2f, %.2f, %.2f)  fov %.1f" % (
            pos.getX(), pos.getY(), pos.getZ(),
            hpr.getX(), hpr.getY(), hpr.getZ(),
            fov.getX(),
        )

    def _update_actor_label_focus(self):
        for label, text_node, text, color in self.actor_labels:
            text_node.setText(text)
            text_node.setTextColor(*color)

        toon_entry = self.actor_labels[self.toon_index]
        toon_entry[1].setText("> %s <" % toon_entry[2])
        toon_entry[1].setTextColor(0.8, 1.0, 1.0, 1.0)

        suit_entry = self.actor_labels[len(self.toons) + self.suit_index]
        suit_entry[1].setText("> %s <" % suit_entry[2])
        suit_entry[1].setTextColor(1.0, 0.78, 0.55, 1.0)

    def adjust_fov(self, delta):
        if self.prompt_open or self.base.camera is None:
            return
        fov = self.base.camLens.getFov()
        new_fov = max(20.0, min(115.0, fov.getX() + delta))
        self.base.camLens.setFov(new_fov)
        self.update_status()

    def print_camera(self):
        if self.prompt_open:
            return
        kind, value = self.current_view_entry()
        label = value if kind == "custom" else value["name"]
        snippet = json.dumps(self.capture_view(self.save_space())) if self.base.camera is not None else "{}"
        print("[BattleCameraStudio] %s | %s" % (label, self.camera_pose_string()))
        print("[BattleCameraStudio] view JSON (%s space): %s" % (self.save_space(), snippet))
        self.set_message("Printed camera pose + view JSON to the console.")

    def run(self):
        self.base.run()


def main() -> int:
    args = parse_args()
    root = Path(args.root).resolve()
    try:
        configure_panda(root)
        app = BattleViewPickerApp(root)
        app.run()
        return 0
    except Exception:
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
