"""Offline checks for bots pitching in on street battles they pass.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_battle_join.py

Covers two halves of the feature:

  * BotManagerAI.findJoinableStreetBattle -- which fight on the bot's own
    street branch is worth joining, and whether anyone in it actually needs
    the help (a real player is in it, the Cogs outnumber the Toons, or a Toon
    is low on laff) versus a bot only wandering over to be friendly.
  * The BotBrain side -- a bot out running the street spots such a fight and
    switches into the existing 'helpRun' state to go sign in as a late
    arrival, and the battle it is running to join is exempt from the street
    avoidance that would otherwise steer it away from the thing it wants.

Fixtures come from test_bot_following so they cannot drift from BotBrain:
brains are built with __new__, so a stale fixture fails with AttributeError
rather than a quiet wrong answer.
"""

import math
import os
import random
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

import test_bot_following as F  # noqa: E402  (sets up the Panda/AI stubs)

from toontown.bots import BotBrain      # noqa: E402
from toontown.bots import BotManagerAI  # noqa: E402
from toontown.hood import ZoneUtil      # noqa: E402

STREET = F.STREET_A1        # 2101
BRANCH = 2100

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


class FakeBattle(object):
    def __init__(self, doId, pos, toonIds, suitCount, zoneId=STREET,
                 joinable=True, deleted=False):
        self.doId = doId
        self.pos = tuple(pos)
        self.zoneId = zoneId
        self.toons = list(toonIds)
        self.suits = list(range(suitCount))   # only the count is read
        self._joinable = joinable
        self._deleted = deleted

    def toonCanJoin(self):
        return len(self.toons) < 4 and self._joinable

    def isDeleted(self):
        return self._deleted


class FakeBattleMgr(object):
    def __init__(self, battles):
        self.cellId2battle = {i: b for i, b in enumerate(battles)}


class FakePlanner(object):
    def __init__(self, battles, suits=()):
        self.battleMgr = FakeBattleMgr(battles)
        self.suitList = list(suits)


class JoinManager(F.FakeManager):
    """FakeManager plus the real join-finding methods under test."""

    findJoinableStreetBattle = (
        BotManagerAI.BotManagerAI.findJoinableStreetBattle)
    _BotManagerAI__battleWantsHelp = (
        BotManagerAI.BotManagerAI._BotManagerAI__battleWantsHelp)

    def __init__(self, botIds=(), joinChance=1.0):
        F.FakeManager.__init__(self)
        self.wantBotBattleJoins = True
        self.botBattleJoinFriendlyChance = joinChance
        self._botIds = set(botIds)
        self.joined = []

    def isBot(self, avId):
        return avId in self._botIds

    def joinPlayerBattle(self, brain, battle):
        self.joined.append((getattr(brain.toon, 'doId', None), battle.doId))
        return True


def _toon(manager, doId, hp=50, maxHp=50):
    toon = F.FakeToon(doId, STREET, (0.0, 0.0, 0.0))
    toon.hp = hp
    toon.maxHp = maxHp
    manager.air.doId2do[doId] = toon
    return toon


# --------------------------------------------------------------------- #
# findJoinableStreetBattle / __battleWantsHelp

def test_real_player_fight_always_wants_help():
    manager = JoinManager(botIds={100000001})   # the seeker is a bot
    _toon(manager, 500001)                       # a real player (not a bot)
    battle = FakeBattle(6001, (30.0, 0.0, 0.0), [500001], suitCount=1)
    manager.air.suitPlanners = {BRANCH: FakePlanner([battle])}
    seeker = F.makeBrain(manager, zone=STREET, pos=(0.0, 0.0, 0.0),
                         botId=100000001)
    found, needsHelp = manager.findJoinableStreetBattle(seeker)
    check('a battle with a real player is found', found is battle)
    check('and it is flagged as needing help', needsHelp)


def test_outnumbered_all_bot_fight_wants_help():
    manager = JoinManager(botIds={100000001, 700001})
    _toon(manager, 700001)                       # one bot Toon...
    battle = FakeBattle(6002, (30.0, 0.0, 0.0), [700001], suitCount=3)  # ...vs 3
    manager.air.suitPlanners = {BRANCH: FakePlanner([battle])}
    seeker = F.makeBrain(manager, zone=STREET, pos=(0.0, 0.0, 0.0),
                         botId=100000001)
    _found, needsHelp = manager.findJoinableStreetBattle(seeker)
    check('Cogs outnumbering Toons needs help', needsHelp)


def test_low_laff_bot_fight_wants_help():
    manager = JoinManager(botIds={100000001, 700002})
    _toon(manager, 700002, hp=10, maxHp=50)      # a bot on a sliver of laff
    battle = FakeBattle(6003, (30.0, 0.0, 0.0), [700002], suitCount=1)
    manager.air.suitPlanners = {BRANCH: FakePlanner([battle])}
    seeker = F.makeBrain(manager, zone=STREET, pos=(0.0, 0.0, 0.0),
                         botId=100000001)
    _found, needsHelp = manager.findJoinableStreetBattle(seeker)
    check('a low-laff Toon needs help', needsHelp)


def test_healthy_even_all_bot_fight_is_only_friendly():
    manager = JoinManager(botIds={100000001, 700003})
    _toon(manager, 700003, hp=50, maxHp=50)      # healthy bot, 1 v 1
    battle = FakeBattle(6004, (30.0, 0.0, 0.0), [700003], suitCount=1)
    manager.air.suitPlanners = {BRANCH: FakePlanner([battle])}
    seeker = F.makeBrain(manager, zone=STREET, pos=(0.0, 0.0, 0.0),
                         botId=100000001)
    found, needsHelp = manager.findJoinableStreetBattle(seeker)
    check('the fight is still offered as a friendly join', found is battle)
    check('but it is not flagged as needing help', not needsHelp)


def test_full_battle_is_not_offered():
    manager = JoinManager(botIds={100000001})
    for doId in (500011, 500012, 500013, 500014):
        _toon(manager, doId)
    battle = FakeBattle(6005, (30.0, 0.0, 0.0),
                        [500011, 500012, 500013, 500014], suitCount=2)
    manager.air.suitPlanners = {BRANCH: FakePlanner([battle])}
    seeker = F.makeBrain(manager, zone=STREET, pos=(0.0, 0.0, 0.0),
                         botId=100000001)
    found, _needsHelp = manager.findJoinableStreetBattle(seeker)
    check('a battle with four Toons is not joinable', found is None)


def test_a_bot_already_fighting_is_not_sent_off():
    manager = JoinManager(botIds={100000001})
    _toon(manager, 500021)
    battle = FakeBattle(6006, (30.0, 0.0, 0.0), [500021], suitCount=1)
    manager.air.suitPlanners = {BRANCH: FakePlanner([battle])}
    seeker = F.makeBrain(manager, zone=STREET, pos=(0.0, 0.0, 0.0),
                         botId=100000001)
    seeker.toon.battleId = 4242            # already in a fight of its own
    found, _needsHelp = manager.findJoinableStreetBattle(seeker)
    check('a bot already in a battle is offered nothing', found is None)


def test_needy_fight_outranks_a_nearer_friendly_one():
    manager = JoinManager(botIds={100000001, 700004})
    _toon(manager, 700004)                        # healthy bot: friendly only
    _toon(manager, 500031)                        # real player: needs help
    near_friendly = FakeBattle(6007, (20.0, 0.0, 0.0), [700004], suitCount=1)
    far_needy = FakeBattle(6008, (120.0, 0.0, 0.0), [500031], suitCount=1)
    manager.air.suitPlanners = {
        BRANCH: FakePlanner([near_friendly, far_needy])}
    seeker = F.makeBrain(manager, zone=STREET, pos=(0.0, 0.0, 0.0),
                         botId=100000001)
    found, needsHelp = manager.findJoinableStreetBattle(seeker)
    check('the fight that needs help wins over the nearer idle one',
          found is far_needy and needsHelp,
          'chose %s' % getattr(found, 'doId', None))


# --------------------------------------------------------------------- #
# BotBrain integration

def _streetBrain(manager, pos=(0.0, 0.0, 0.0)):
    brain = F.makeBrain(manager, zone=STREET, pos=pos, botId=100000001)
    brain.state = 'hunt'
    brain.huntBranch = BRANCH
    brain.huntSuit = None
    brain.huntRoute = None
    brain.huntTarget = None
    brain.patrolUntil = 0.0
    brain.battleJoinScanAt = 0.0
    # __thinkHunt asks for the walker and the task POI up front.
    brain._BotBrain__rebuildWalkerForZone = lambda recoverSpawn=False: True
    return brain


def test_roaming_bot_runs_over_to_join_a_needy_fight():
    random.seed(4242)
    manager = JoinManager(botIds={100000001})
    _toon(manager, 500041)                        # real player: needs help
    battle = FakeBattle(6100, (60.0, 0.0, 0.0), [500041], suitCount=2)
    manager.air.suitPlanners = {BRANCH: FakePlanner([battle])}
    brain = _streetBrain(manager)
    brain._BotBrain__thinkHunt(globalClock.getFrameTime())
    check('the bot switches into a help run', brain.state == 'helpRun',
          'state=%s' % brain.state)
    check('aimed at the battle it spotted', brain.helpRunBattleId == 6100,
          'battle=%s' % brain.helpRunBattleId)
    check('with a street route to follow', bool(brain.helpRunRoute),
          'route=%r' % brain.helpRunRoute)


def test_friendly_join_respects_the_chance():
    manager = JoinManager(botIds={100000001, 700005}, joinChance=0.0)
    _toon(manager, 700005)                        # healthy bot: friendly only
    battle = FakeBattle(6101, (60.0, 0.0, 0.0), [700005], suitCount=1)
    manager.air.suitPlanners = {BRANCH: FakePlanner([battle])}
    brain = _streetBrain(manager)
    brain._BotBrain__thinkHunt(globalClock.getFrameTime())
    check('a zero friendly chance leaves an untroubled fight alone',
          brain.state == 'hunt' and not brain.helpRunBattleId,
          'state=%s battle=%s' % (brain.state, brain.helpRunBattleId))


def test_bot_closing_on_its_own_cog_does_not_divert():
    random.seed(99)
    manager = JoinManager(botIds={100000001})
    _toon(manager, 500051)
    battle = FakeBattle(6102, (60.0, 0.0, 0.0), [500051], suitCount=2)
    manager.air.suitPlanners = {
        BRANCH: FakePlanner([battle], suits=[F.FakeSuit(STREET, (8.0, 0.0, 0.0))])}
    brain = _streetBrain(manager)
    # Its own Cog is right next to it: it must keep that fight, not run off.
    own = F.FakeSuit(STREET, (8.0, 0.0, 0.0))
    brain.huntSuit = own
    brain.huntTarget = (8.0, 0.0, 0.0)
    brain.huntZone = STREET
    brain.huntRoute = [(STREET, (8.0, 0.0, 0.0))]
    started = manager.__dict__.setdefault('_started', [])
    manager.startSuitBattle = lambda *a, **kw: (started.append(a) or True)
    brain._BotBrain__maybeJoinStreetBattle(globalClock.getFrameTime())
    check('a bot with a Cog in reach does not abandon it for a join',
          brain.helpRunBattleId == 0 and brain.state == 'hunt',
          'state=%s battle=%s' % (brain.state, brain.helpRunBattleId))


def test_task_hunter_ignores_a_friendly_fight_but_answers_a_needy_one():
    """A bot running to its own far Cog keeps its errand for a merely-friendly
    fight, but a fight that needs help still pulls it in."""
    random.seed(7)
    # Friendly-only fight (healthy bot, even sides); seeker is mid-hunt to a
    # Cog 200 units off (well past the imminent-target guard).
    friendly_mgr = JoinManager(botIds={100000001, 700006}, joinChance=1.0)
    _toon(friendly_mgr, 700006)
    friendly = FakeBattle(6300, (60.0, 0.0, 0.0), [700006], suitCount=1)
    friendly_mgr.air.suitPlanners = {BRANCH: FakePlanner([friendly])}
    brain = _streetBrain(friendly_mgr)
    brain.huntSuit = F.FakeSuit(STREET, (200.0, 0.0, 0.0))
    brain.huntTarget = (200.0, 0.0, 0.0)
    brain._BotBrain__maybeJoinStreetBattle(globalClock.getFrameTime())
    check('a task hunter does not drop its errand for a friendly fight',
          brain.helpRunBattleId == 0 and brain.state == 'hunt',
          'state=%s battle=%s' % (brain.state, brain.helpRunBattleId))

    # Same hunter, but now the nearby fight has a real player who needs help.
    needy_mgr = JoinManager(botIds={100000001}, joinChance=0.0)
    _toon(needy_mgr, 500071)
    needy = FakeBattle(6301, (60.0, 0.0, 0.0), [500071], suitCount=2)
    needy_mgr.air.suitPlanners = {BRANCH: FakePlanner([needy])}
    brain2 = _streetBrain(needy_mgr)
    brain2.huntSuit = F.FakeSuit(STREET, (200.0, 0.0, 0.0))
    brain2.huntTarget = (200.0, 0.0, 0.0)
    brain2._BotBrain__maybeJoinStreetBattle(globalClock.getFrameTime())
    check('but it does answer a fight that needs the help',
          brain2.state == 'helpRun' and brain2.helpRunBattleId == 6301,
          'state=%s battle=%s' % (brain2.state, brain2.helpRunBattleId))


def test_join_target_battle_is_exempt_from_avoidance():
    """A bot running to join must not be steered away from its target."""
    manager = JoinManager(botIds={100000001})
    target = FakeBattle(6200, (40.0, 0.0, 0.0), [500061], suitCount=1)
    other = FakeBattle(6201, (40.0, 10.0, 0.0), [500062], suitCount=1)
    planner = FakePlanner([target, other])
    brain = _streetBrain(manager)
    brain.helpRunBattleId = 6200          # running to join the target
    obstacles = brain._BotBrain__streetObstacles(planner)
    xs = [round(o[0], 1) for o in obstacles]
    ys = [round(o[1], 1) for o in obstacles]
    joined = any(abs(o[0] - 40.0) < 0.01 and abs(o[1]) < 0.01
                 for o in obstacles)
    other_there = any(abs(o[0] - 40.0) < 0.01 and abs(o[1] - 10.0) < 0.01
                      for o in obstacles)
    check('the battle being joined is not an obstacle', not joined,
          'obstacle xs=%s ys=%s' % (xs, ys))
    check('but other battles are still avoided', other_there)


if __name__ == '__main__':
    print('findJoinableStreetBattle / __battleWantsHelp')
    test_real_player_fight_always_wants_help()
    test_outnumbered_all_bot_fight_wants_help()
    test_low_laff_bot_fight_wants_help()
    test_healthy_even_all_bot_fight_is_only_friendly()
    test_full_battle_is_not_offered()
    test_a_bot_already_fighting_is_not_sent_off()
    test_needy_fight_outranks_a_nearer_friendly_one()

    print('\nBotBrain integration')
    test_roaming_bot_runs_over_to_join_a_needy_fight()
    test_friendly_join_respects_the_chance()
    test_bot_closing_on_its_own_cog_does_not_divert()
    test_task_hunter_ignores_a_friendly_fight_but_answers_a_needy_one()
    test_join_target_battle_is_exempt_from_avoidance()

    print('\n' + '-' * 60)
    if FAILURES:
        print('%d check(s) FAILED: %s' % (len(FAILURES), ', '.join(FAILURES)))
        sys.exit(1)
    print('All bot battle-join checks passed.')
