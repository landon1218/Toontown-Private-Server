"""Offline regression checks for Toon Bot team gag planning.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_gag_planning.py

Pins the two behaviours the server owner asked BotBattleAI.planTeamAttacks for:

  * Focus fire: the team piles onto one Cog, reusing a shared track, so the
    server's same-track combo bonus (BattleCalculatorAI.DamageBonuses, +20%)
    applies -- instead of spraying one kill per Cog across the wave.
  * Highest gag: a Toon reaches for its heaviest owned gag rather than the
    weakest one that still earns training EXP.

Both are gated behind bot-battle-focus-fire / bot-battle-max-damage (default
on).  The checks toggle the mode functions directly so they do not depend on a
.prc file.
"""

import os
import random
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import loadPrcFileData  # noqa: E402
loadPrcFileData('', 'window-type none')

from toontown.bots import BotBattleAI  # noqa: E402
from toontown.toonbase import ToontownBattleGlobals as TTBG  # noqa: E402

THROW = TTBG.THROW_TRACK
SQUIRT = TTBG.SQUIRT_TRACK
DROP = TTBG.DROP_TRACK

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


# --------------------------------------------------------------------- #
# Fixtures: just enough of a Toon and a Cog for the planner's reads.

class FakeInventory(object):
    def __init__(self, items):
        # items: {(track, level): count}
        self.items = dict(items)

    def numItem(self, track, level):
        return self.items.get((track, level), 0)


class FakeExperience(object):
    def __init__(self, exp=None):
        self.exp = exp or {}

    def getExp(self, track):
        return self.exp.get(track, 0)

    def getExpLevel(self, track):
        return 0


class FakeToon(object):
    def __init__(self, doId, gags, hp=100, maxHp=100):
        # gags: {(track, level): count}
        self.doId = doId
        self.hp = hp
        self.maxHp = maxHp
        self.inventory = FakeInventory(gags)
        self.experience = FakeExperience()
        self._tracks = {track for (track, _level) in gags}

    def hasTrackAccess(self, track):
        return track in self._tracks


class FakeSuit(object):
    def __init__(self, doId, hp, level=5):
        self.doId = doId
        self.hp = hp
        self.level = level

    def getHP(self):
        return self.hp

    def getActualLevel(self):
        return self.level


class FakeBattle(object):
    def __init__(self, toons, suits, lured=()):
        self._toons = {t.doId: t for t in toons}
        self.activeToons = [t.doId for t in toons]
        self.activeSuits = list(suits)
        self.luredSuits = list(lured)

    def getToon(self, toonId):
        return self._toons.get(toonId)


def plan(toons, suits, lured=(), focus=True, maxDamage=True):
    random.seed(1234)
    savedFocus = BotBattleAI._focusFireMode
    savedMax = BotBattleAI._maxDamageMode
    BotBattleAI._focusFireMode = lambda: focus
    BotBattleAI._maxDamageMode = lambda: maxDamage
    try:
        battle = FakeBattle(toons, suits, lured=lured)
        return BotBattleAI.planTeamAttacks(battle, [t.doId for t in toons])
    finally:
        BotBattleAI._focusFireMode = savedFocus
        BotBattleAI._maxDamageMode = savedMax


# --------------------------------------------------------------------- #

def test_highest_gag_is_chosen():
    """A Toon owning a weak and a strong Throw uses the strong one."""
    toon = FakeToon(1, {(THROW, 2): 5, (THROW, 6): 5})
    suits = [FakeSuit(9001, hp=500)]
    result = plan([toon], suits)
    pick = result[1]
    check('the heaviest owned gag is chosen', pick is not None and pick[1] == 6,
          'picked %r (want Throw level 6)' % (pick,))
    check('it is a Throw at the surviving Cog',
          pick is not None and pick[0] == THROW and pick[2] == 9001,
          '%r' % (pick,))


def test_team_stacks_same_track_on_one_cog():
    """Two Throwers hit the SAME Cog with Throw -> the combo bonus applies."""
    a = FakeToon(1, {(THROW, 6): 5})
    b = FakeToon(2, {(THROW, 6): 5})
    # Two tanky Cogs: a single 79-damage Throw kills neither, so nothing forces
    # the team apart.  Focus fire must still keep them on one Cog.
    suits = [FakeSuit(9001, hp=500), FakeSuit(9002, hp=500)]
    result = plan([a, b], suits)
    pa, pb = result[1], result[2]
    check('both bots throw', pa and pb and pa[0] == THROW and pb[0] == THROW,
          '%r / %r' % (pa, pb))
    check('both target the same Cog (stacked, not split)',
          pa and pb and pa[2] == pb[2],
          'targets %s and %s' % (pa[2] if pa else None, pb[2] if pb else None))


def test_focus_moves_on_after_a_kill():
    """Overkill is not blind: once a Cog dies the focus shifts to the next."""
    a = FakeToon(1, {(THROW, 6): 5})   # 79 damage
    b = FakeToon(2, {(THROW, 6): 5})
    # One Cog dies to a single Throw, one does not.  The lowest-HP Cog is the
    # first focus; after it falls, the second bot must move to the survivor
    # rather than pile a wasted second Throw on a corpse.
    suits = [FakeSuit(9001, hp=40), FakeSuit(9002, hp=500)]
    result = plan([a, b], suits)
    targets = {result[1][2], result[2][2]}
    check('the two bots split across the kill and the survivor',
          targets == {9001, 9002},
          'targets %r' % (targets,))


def test_combo_track_is_reused_when_close_enough():
    """A second bot joins the combo track when its gag there is competitive."""
    a = FakeToon(1, {(THROW, 6): 5})               # best: Throw 79
    b = FakeToon(2, {(THROW, 6): 5, (SQUIRT, 6): 5})  # Throw 79 vs Squirt 79
    suits = [FakeSuit(9001, hp=500)]
    result = plan([a, b], suits)
    pa, pb = result[1], result[2]
    check('both use Throw on the same Cog (same-track combo)',
          pa and pb and pa[0] == THROW and pb[0] == THROW and pa[2] == pb[2],
          '%r / %r' % (pa, pb))


def test_big_gag_is_not_downgraded_for_a_weak_combo():
    """A Toon keeps a much bigger off-combo gag rather than a token combo."""
    a = FakeToon(1, {(THROW, 6): 5})                 # combo track = Throw (79)
    b = FakeToon(2, {(THROW, 1): 5, (SQUIRT, 6): 5})  # Throw 9 vs Squirt 79
    suits = [FakeSuit(9001, hp=500)]
    result = plan([a, b], suits)
    pa, pb = result[1], result[2]
    check('the first bot sets the Throw combo', pa and pa[0] == THROW)
    check('the second keeps its far bigger Squirt, not a 9-damage Throw',
          pb and pb[0] == SQUIRT,
          '%r' % (pb,))
    check('but it still concentrates on the same Cog',
          pa and pb and pa[2] == pb[2],
          '%r / %r' % (pa, pb))


def test_legacy_mode_still_plans():
    """With both flags off the old EXP-aware planner still returns valid plans."""
    a = FakeToon(1, {(THROW, 2): 5, (THROW, 5): 5})
    b = FakeToon(2, {(SQUIRT, 2): 5, (SQUIRT, 5): 5})
    suits = [FakeSuit(9001, hp=50), FakeSuit(9002, hp=50)]
    result = plan([a, b], suits, focus=False, maxDamage=False)
    check('every bot gets a concrete action',
          all(result.get(t) is not None for t in (1, 2)),
          '%r' % (result,))


if __name__ == '__main__':
    print('Highest gag')
    test_highest_gag_is_chosen()
    print('\nFocus fire and stacking')
    test_team_stacks_same_track_on_one_cog()
    test_focus_moves_on_after_a_kill()
    print('\nCombo track selection')
    test_combo_track_is_reused_when_close_enough()
    test_big_gag_is_not_downgraded_for_a_weak_combo()
    print('\nLegacy fallback')
    test_legacy_mode_still_plans()

    print('\n' + '-' * 60)
    if FAILURES:
        print('%d check(s) FAILED: %s' % (len(FAILURES), ', '.join(FAILURES)))
        sys.exit(1)
    print('All bot gag-planning checks passed.')
