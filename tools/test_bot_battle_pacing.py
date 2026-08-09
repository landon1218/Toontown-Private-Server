"""Offline regression checks for Toon Bot battle pacing.

Run with the game's Panda python; starts no server, socket, or district:

    B:\Panda3D-1.11.0-x64\python\ppython.exe tools	est_bot_battle_pacing.py

Covers the parts of DistributedBattleBaseAI that decide *when* a bot answers
each battle phase:

  * __estimateBotMovieTime -- TOON_ATTACK_TIME/SUIT_ATTACK_TIME are 12s-per-
    actor watchdog bounds, so a bot pacing itself off them stood frozen for
    tens of seconds after the last gag landed.  The estimate models what the
    clients' movie actually plays: one beat per gag track, one per attacking
    Cog, plus deaths.
  * _scheduleBotRewardDone -- the victory dance has to last about as long as
    the reward movie, not a flat number of seconds.
  * _nudgeBots -- once every human in the battle has answered, the bots'
    remaining timer is dead air (and the server would add TIMEOUT_PER_USER on
    top), so their answer is brought forward.  A second human still watching
    must never be cut short.
"""
import os
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import loadPrcFileData
loadPrcFileData('', 'window-type none')
# Importing the battle AI pulls in otp.ai.AIBaseGlobal, which constructs an
# AIBase.  That is local setup only -- task manager, clock, config -- it opens
# no socket and connects to no Astron, so it cannot disturb a running server.
loadPrcFileData('', 'want-pets 0')

import builtins
from panda3d.core import (ClockObject, ConfigVariableBool, ConfigVariableInt,
                          ConfigVariableDouble, ConfigVariableString)


class _Config(object):
    def GetBool(self, name, default=False):
        return bool(ConfigVariableBool(name, default).getValue())

    def GetInt(self, name, default=0):
        return int(ConfigVariableInt(name, default).getValue())

    def GetFloat(self, name, default=0.0):
        return float(ConfigVariableDouble(name, default).getValue())

    def GetString(self, name, default=''):
        return str(ConfigVariableString(name, default).getValue())


class _SimBase(object):
    config = _Config()
    air = None


class _Game(object):
    name = 'toontown'
    process = 'ai'


builtins.simbase = _SimBase()
builtins.base = _SimBase()
builtins.game = _Game()
builtins.globalClock = ClockObject.getGlobalClock()
# Injected by AIBase on a real server (want-exec-warnings).
builtins.__execWarnings__ = 0

# DistributedBattleBaseAI <-> BattleCalculatorAI <-> DistributedBattleAI form
# an import cycle; entering through the calculator is the order that resolves.
from toontown.battle import BattleCalculatorAI  # noqa: F401
from toontown.battle import DistributedBattleBaseAI as B
from toontown.battle.BattleBase import (
    getToonAttack, NO_ATTACK, PASS, SUIT_ID_COL, SUIT_ATK_COL, NO_ID,
    TOON_ATTACK_TIME, SUIT_ATTACK_TIME, SERVER_BUFFER_TIME)
from toontown.toonbase.ToontownBattleGlobals import (
    THROW_TRACK, SQUIRT_TRACK, DROP_TRACK, LURE_TRACK)

Battle = B.DistributedBattleBaseAI


class FakeSuit(object):
    def __init__(self, doId, hp=100):
        self.doId = doId
        self.hp = hp

    def getHP(self):
        return self.hp


class FakeToon(object):
    def __init__(self, doId, hp=50):
        self.doId = doId
        self.hp = hp

    def getHp(self):
        return self.hp


class FakeFsm(object):
    def __init__(self, name):
        self.name = name

    def getCurrentState(self):
        return self

    def getName(self):
        return self.name


def makeBattle(state='PlayMovie'):
    """A battle object with only the fields the pacing code reads."""
    battle = Battle.__new__(Battle)
    battle.fsm = FakeFsm(state)
    battle.ignoreResponses = 0
    battle.botToons = set()
    battle.activeToons = []
    battle.pendingToons = []
    battle.toons = []
    battle.activeSuits = []
    battle.toonAttacks = {}
    battle.suitAttacks = []
    battle.responses = {}
    battle.numNPCAttacks = 0
    battle.toonDict = {}
    battle.scheduled = []
    battle.getToon = lambda toonId: battle.toonDict.get(toonId)
    battle._DistributedBattleBaseAI__addBotTask = (
        lambda suffix, delay, fn: battle.scheduled.append((suffix, delay)))
    return battle


def estimate(battle):
    upper = (TOON_ATTACK_TIME * (len(battle.activeToons) +
                                 battle.numNPCAttacks) +
             SUIT_ATTACK_TIME * len(battle.activeSuits) + SERVER_BUFFER_TIME)
    got = battle._DistributedBattleBaseAI__estimateBotMovieTime(upper)
    return got, upper


def addToonAttack(battle, toonId, track, target=0):
    battle.toonAttacks[toonId] = getToonAttack(toonId, track=track, level=0,
                                               target=target)


def addSuitAttack(battle, suitId, attack=1):
    battle.suitAttacks.append([suitId, attack, 0, [], 0, 0, 0])


def test_solo_round_is_not_a_stare():
    """1 toon vs 1 cog: the old bound was 26s for a ~13s movie."""
    battle = makeBattle()
    battle.activeToons = [1]
    battle.toonDict = {1: FakeToon(1)}
    battle.activeSuits = [FakeSuit(10)]
    addToonAttack(battle, 1, THROW_TRACK)
    addSuitAttack(battle, 10)
    got, upper = estimate(battle)
    assert upper == 26.0, upper
    assert 10.0 <= got <= 16.0, got
    print('solo round: OK (%.1fs estimated vs %.0fs upper bound)' % (got, upper))


def test_full_party_round():
    """4 toons (2 tracks) vs 4 cogs: bound is 98s, real movie is ~40s."""
    battle = makeBattle()
    battle.activeToons = [1, 2, 3, 4]
    battle.toonDict = {i: FakeToon(i) for i in (1, 2, 3, 4)}
    battle.activeSuits = [FakeSuit(10 + i) for i in range(4)]
    addToonAttack(battle, 1, THROW_TRACK)
    addToonAttack(battle, 2, THROW_TRACK)
    addToonAttack(battle, 3, SQUIRT_TRACK)
    addToonAttack(battle, 4, SQUIRT_TRACK)
    for i in range(4):
        addSuitAttack(battle, 10 + i)
    got, upper = estimate(battle)
    assert upper == 98.0, upper
    assert 30.0 <= got <= 50.0, got
    print('full party: OK (%.1fs estimated vs %.0fs upper bound)' % (got, upper))


def test_passing_toons_cost_nothing():
    """A Toon that passes has no beat in the movie."""
    battle = makeBattle()
    battle.activeToons = [1, 2]
    battle.toonDict = {1: FakeToon(1), 2: FakeToon(2)}
    battle.activeSuits = [FakeSuit(10)]
    addToonAttack(battle, 1, THROW_TRACK)
    addToonAttack(battle, 2, PASS)
    addSuitAttack(battle, 10)
    withPass, _ = estimate(battle)
    addToonAttack(battle, 2, DROP_TRACK)
    withDrop, _ = estimate(battle)
    assert withDrop > withPass, (withPass, withDrop)
    print('passing toons: OK (pass %.1fs < second track %.1fs)'
          % (withPass, withDrop))


def test_shared_track_is_one_beat():
    """Four Toons throwing act together, so it is not four separate beats."""
    battle = makeBattle()
    battle.activeToons = [1, 2, 3, 4]
    battle.toonDict = {i: FakeToon(i) for i in (1, 2, 3, 4)}
    battle.activeSuits = [FakeSuit(10)]
    for i in (1, 2, 3, 4):
        addToonAttack(battle, i, THROW_TRACK)
    addSuitAttack(battle, 10)
    shared, _ = estimate(battle)
    for i, track in ((1, THROW_TRACK), (2, SQUIRT_TRACK), (3, DROP_TRACK),
                     (4, LURE_TRACK)):
        addToonAttack(battle, i, track)
    split, _ = estimate(battle)
    assert split > shared + 8.0, (shared, split)
    print('shared track: OK (one track %.1fs vs four tracks %.1fs)'
          % (shared, split))


def test_idle_cogs_cost_nothing():
    battle = makeBattle()
    battle.activeToons = [1]
    battle.toonDict = {1: FakeToon(1)}
    battle.activeSuits = [FakeSuit(10), FakeSuit(11)]
    addToonAttack(battle, 1, THROW_TRACK)
    addSuitAttack(battle, 10, attack=1)
    addSuitAttack(battle, NO_ID, attack=NO_ATTACK)
    oneAttacker, _ = estimate(battle)
    battle.suitAttacks = []
    addSuitAttack(battle, 10, attack=1)
    addSuitAttack(battle, 11, attack=1)
    twoAttackers, _ = estimate(battle)
    assert twoAttackers > oneAttacker, (oneAttacker, twoAttackers)
    print('idle cogs: OK (%.1fs with one attacker, %.1fs with two)'
          % (oneAttacker, twoAttackers))


def test_never_exceeds_server_bound():
    """Answering after the server's own watchdog would be pointless."""
    battle = makeBattle()
    battle.activeToons = [1]
    battle.toonDict = {1: FakeToon(1)}
    battle.activeSuits = []
    addToonAttack(battle, 1, THROW_TRACK)
    for i in range(8):
        addSuitAttack(battle, 20 + i)
    got, upper = estimate(battle)
    assert got <= upper, (got, upper)
    print('bound respected: OK (%.1fs <= %.1fs)' % (got, upper))


def test_reward_scales_with_party():
    solo = makeBattle('Reward')
    solo.botToons = {1}
    solo.activeToons = [1]
    solo._DistributedBattleBaseAI__hasRealToons = lambda: False
    solo._scheduleBotRewardDone()

    party = makeBattle('Reward')
    party.botToons = {1, 2, 3, 4}
    party.activeToons = [1, 2, 3, 4]
    party._DistributedBattleBaseAI__hasRealToons = lambda: False
    party._scheduleBotRewardDone()

    soloDelay = solo.scheduled[0][1]
    partyDelay = party.scheduled[0][1]
    assert partyDelay > soloDelay, (soloDelay, partyDelay)
    assert soloDelay >= 4.0, soloDelay
    assert partyDelay <= B.BOT_REWARD_MAX_TIME, partyDelay
    print('reward length: OK (solo %.1fs, four-toon %.1fs)'
          % (soloDelay, partyDelay))


def test_nudge_fires_when_only_bots_remain():
    battle = makeBattle('PlayMovie')
    battle.botToons = {2, 3}
    battle.activeToons = [1, 2, 3]
    battle.toons = [1, 2, 3]
    battle.responses = {1: 1, 2: 0, 3: 0}   # the human has answered
    battle._nudgeBots()
    assert battle.scheduled, 'bots were brought forward'
    suffix, delay = battle.scheduled[-1]
    assert suffix == 'movieDone', suffix
    assert delay <= 1.0, delay
    print('nudge: OK (bots answer %.2fs after the player, not on the timer)'
          % delay)


def test_nudge_waits_for_other_humans():
    battle = makeBattle('PlayMovie')
    battle.botToons = {3}
    battle.activeToons = [1, 2, 3]
    battle.toons = [1, 2, 3]
    battle.responses = {1: 1, 2: 0, 3: 0}   # human 2 is still watching
    battle._nudgeBots()
    assert not battle.scheduled, 'must not cut a second player short'
    print('nudge holds: OK (a second player is still watching)')


def test_nudge_ignores_other_phases():
    battle = makeBattle('MakeMovie')
    battle.botToons = {2}
    battle.activeToons = [1, 2]
    battle.responses = {1: 1, 2: 0}
    battle._nudgeBots()
    assert not battle.scheduled, 'no bot response is owed in MakeMovie'
    print('nudge scope: OK (only the phases bots answer)')


# --------------------------------------------------------------------- #
# Attack think time.  In a building the helper fast path used to fire on every
# floor, so bots locked their gags in ~0.2s -- before the player had opened the
# gag menu.  With a human present the bots must take the normal readable beat
# and let _nudgeBots collapse it once the player has chosen.

class _Brain(object):
    def __init__(self, state='building', leader=0, detached=False):
        self.state = state
        self.groupFinderLeaderId = leader
        self.groupFinderDetached = detached


class _BotManager(object):
    def __init__(self, brains):
        self.activeBots = brains


def _armAttackScheduler(battle, brains):
    battle.air = _SimBase()
    battle.air.botManager = _BotManager(brains)
    battle._DistributedBattleBaseAI__scheduleBotAttacks()


def test_building_bots_take_a_beat_with_a_player_present():
    battle = makeBattle('WaitForInput')
    battle.botToons = {2, 3}
    battle.toons = [1, 2, 3]          # toon 1 is the human
    battle.activeToons = [1, 2, 3]
    _armAttackScheduler(battle, {2: _Brain('building'), 3: _Brain('building')})
    assert battle.scheduled, 'no attack task was scheduled'
    suffix, delay = battle.scheduled[-1]
    assert suffix == 'attacks', suffix
    assert delay >= B.BOT_ATTACK_THINK_MIN, (
        'building helper bots rushed their gags in %.2fs with a player in the '
        'battle -- they should take the readable %.1f-%.1fs beat'
        % (delay, B.BOT_ATTACK_THINK_MIN, B.BOT_ATTACK_THINK_MAX))
    print('building beat: OK (bots deliberate %.1fs beside the player)' % delay)


def test_all_bot_helper_battle_still_answers_briskly():
    battle = makeBattle('WaitForInput')
    battle.botToons = {1, 2}
    battle.toons = [1, 2]            # no human
    battle.activeToons = [1, 2]
    _armAttackScheduler(battle, {1: _Brain('building'), 2: _Brain('building')})
    suffix, delay = battle.scheduled[-1]
    assert delay <= B.BOT_HELPER_ATTACK_THINK_MAX, (
        'an all-bot helper floor should still answer briskly, not hold the '
        'round for a beat nobody is watching (%.2fs)' % delay)
    print('all-bot brisk: OK (helper floor answers in %.2fs)' % delay)


def test_ordinary_bots_deliberate_without_a_player():
    battle = makeBattle('WaitForInput')
    battle.botToons = {1, 2}
    battle.toons = [1, 2]
    battle.activeToons = [1, 2]
    # Not helpers: ordinary street bots wandered into a fight together.
    _armAttackScheduler(battle, {1: _Brain('hunt'), 2: _Brain('battle')})
    suffix, delay = battle.scheduled[-1]
    assert delay >= B.BOT_ATTACK_THINK_MIN, delay
    print('street beat: OK (ordinary bots deliberate %.1fs)' % delay)


# --------------------------------------------------------------------- #
# Building faceoff.  A floor gates on allToonsResponded(); bots cannot send
# faceOffDone, so unless they are marked responded the player sits out the full
# 5s TIMEOUT_PER_USER after their own faceoff before gags open.

def _faceoffBattle(human_present):
    battle = makeBattle('FaceOff')
    battle.ignoreFaceOffDone = 0
    battle.completed = []
    battle.handleFaceOffDone = lambda: battle.completed.append(True)
    # The real allToonsResponded, so the gate logic itself is under test.
    battle.allToonsResponded = (
        lambda: Battle.allToonsResponded(battle))
    if human_present:
        battle.botToons = {2, 3}
        battle.toons = [1, 2, 3]
        battle.responses = {1: 0, 2: 0, 3: 0}
    else:
        battle.botToons = {1, 2}
        battle.toons = [1, 2]
        battle.responses = {1: 0, 2: 0}
    return battle


def test_faceoff_bots_mark_responded_with_a_player():
    battle = _faceoffBattle(human_present=True)
    battle._DistributedBattleBaseAI__botsFaceOffDone()
    assert battle.responses[2] == 1 and battle.responses[3] == 1, (
        'bots did not record their faceoff response: %r' % battle.responses)
    assert not battle.completed, (
        'bots forced the faceoff done and clipped the player\'s taunt')
    print('faceoff mark: OK (bots ready, player not yet -> no early finish)')


def test_faceoff_completes_the_instant_the_player_answers():
    battle = _faceoffBattle(human_present=True)
    battle._DistributedBattleBaseAI__botsFaceOffDone()   # bots ready first
    # Now the player's faceOffDone lands: the building handler increments and
    # checks the same gate.  Model that increment + check.
    battle.responses[1] += 1
    completed_now = battle.allToonsResponded()
    assert completed_now, (
        'player answered with the bots already marked, yet the gate did not '
        'open -- the 5s TIMEOUT_PER_USER stall is still there')
    print('faceoff close: OK (player answer opens the gate immediately)')


def test_faceoff_bot_task_closes_a_player_who_answered_first():
    battle = _faceoffBattle(human_present=True)
    battle.responses[1] = 1          # fast player answered before the bots
    battle._DistributedBattleBaseAI__botsFaceOffDone()
    assert battle.completed, (
        'player answered first but the faceoff never closed until the timeout')
    print('faceoff race: OK (bot task closes out a fast player)')


def test_faceoff_all_bots_still_self_drive():
    battle = _faceoffBattle(human_present=False)
    battle._DistributedBattleBaseAI__botsFaceOffDone()
    assert battle.completed, 'an all-bot faceoff no longer advances itself'
    print('faceoff all-bot: OK (self-drives with no player)')


if __name__ == '__main__':
    test_solo_round_is_not_a_stare()
    test_full_party_round()
    test_passing_toons_cost_nothing()
    test_shared_track_is_one_beat()
    test_idle_cogs_cost_nothing()
    test_never_exceeds_server_bound()
    test_reward_scales_with_party()
    test_nudge_fires_when_only_bots_remain()
    test_nudge_waits_for_other_humans()
    test_nudge_ignores_other_phases()
    test_building_bots_take_a_beat_with_a_player_present()
    test_all_bot_helper_battle_still_answers_briskly()
    test_ordinary_bots_deliberate_without_a_player()
    test_faceoff_bots_mark_responded_with_a_player()
    test_faceoff_completes_the_instant_the_player_answers()
    test_faceoff_bot_task_closes_a_player_who_answered_first()
    test_faceoff_all_bots_still_self_drive()
    print('\nAll bot battle-pacing checks passed.')
