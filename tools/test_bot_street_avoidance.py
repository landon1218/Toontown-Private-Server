"""Offline regression checks for street obstacle avoidance.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_street_avoidance.py

Two reported bugs are pinned here:

  * Bots ran in circles on the streets.  Avoidance could push a Toon up to 9
    units sideways while a street leg completes at 1.5, so a Cog standing near
    a bot's destination held it in a permanent orbit: it never closed the last
    few units, burned both navigation recoveries, and abandoned the leg.  The
    live bot log showed exactly this, with abandons at 2.5-10.4 units out.
  * Bots walked straight through Cogs and through other Toons' battles.
    Avoidance only ever considered Cogs from the suit planner; active battles
    were not obstacles at all.

The fix must satisfy both without reintroducing the orbit: steering is capped
by the room left before the target, and it releases entirely after a few
seconds of fruitless shoving.
"""

import math
import os
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import loadPrcFileData
loadPrcFileData('', 'window-type none')

import builtins
from panda3d.core import Point3
from panda3d.toontown import SuitLeg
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

    def destroy(self):
        pass


builtins.simbase = _SimBase()
builtins.base = _SimBase()
builtins.globalClock = ClockObject.getGlobalClock()
# Explicit frame times below; without this Panda logs a warning per adjustment.
globalClock.setMode(ClockObject.MNonRealTime)

from toontown.bots import BotBrain

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


# --------------------------------------------------------------------- #
# Fixtures.  A street zone, a suit planner holding Cogs, and a battle manager
# holding battles -- the two collections __streetObstacles reads.

STREET_ZONE = 3100


class _FakeLeg(object):
    """A Cog standing still, expressed the only way the AI can express one.

    Cog positions are never stored on the AI -- suit.getPos() is the origin for
    every Cog alive -- so BotBrain reads them out of the leg list through
    BotSuitObstacles.suitWorldPos.  These fakes have to speak that language or
    they would test avoidance against no obstacles at all.
    """

    def __init__(self, x, y):
        self.pos = Point3(x, y, 0.0)

    def getStartTime(self):
        return 0.0

    def getType(self):
        return SuitLeg.TWalk

    def getPosAtTime(self, t):
        return self.pos


class _FakeLegList(object):
    def __init__(self, leg):
        self.leg = leg

    def getLeg(self, index):
        return self.leg

    def getLegIndexAtTime(self, elapsed, startIndex):
        return 0


class FakeSuit(object):
    def __init__(self, x, y, hp=10):
        self.x, self.y, self.hp = x, y, hp
        self.legList = _FakeLegList(_FakeLeg(x, y))
        self.pathStartTime = 0.0
        self.pathState = 1
        self.currentLeg = 0

    def isDeleted(self):
        return False

    def getHP(self):
        return self.hp


class FakeBattle(object):
    def __init__(self, x, y, doId=555):
        self.pos = (x, y, 0.0)
        self.doId = doId

    def isDeleted(self):
        return False


class FakeBattleMgr(object):
    def __init__(self, battles):
        self.cellId2battle = {i: b for i, b in enumerate(battles)}


class FakePlanner(object):
    def __init__(self, suits=(), battles=()):
        self.suitList = list(suits)
        self.battleMgr = FakeBattleMgr(battles)


class FakeAir(object):
    def __init__(self, planner):
        self.suitPlanners = {STREET_ZONE: planner}


class FakeManager(object):
    def __init__(self, planner):
        self.air = FakeAir(planner)


class FakeToon(object):
    def __init__(self, x=0.0, y=0.0, battleId=0):
        self.doId = 100000001
        self.zoneId = STREET_ZONE
        self.x, self.y = x, y
        self._battleId = battleId

    def getName(self):
        return 'Dodgey Toon'

    def getPos(self):
        return (self.x, self.y, 0.0)

    def setPos(self, x, y, z):
        self.x, self.y = x, y

    def getH(self):
        return 0.0

    def getBattleId(self):
        return self._battleId


def makeBrain(suits=(), battles=(), toonPos=(0.0, 0.0), battleId=0):
    brain = BotBrain.BotBrain.__new__(BotBrain.BotBrain)
    brain.toon = FakeToon(toonPos[0], toonPos[1], battleId=battleId)
    brain.manager = FakeManager(FakePlanner(suits, battles))
    brain.huntSuit = None
    brain.streetLaneSign = 1.0
    brain.avoidSince = 0.0
    return brain


def avoid(brain, target):
    return brain._BotBrain__avoidStreetCogs(target)


def offset(brain, target):
    """How far avoidance displaced the steering target."""
    steered = avoid(brain, target)
    if steered is target:
        return 0.0
    return math.hypot(steered[0] - target[0], steered[1] - target[1])


# --------------------------------------------------------------------- #

def testNothingToAvoid():
    print('\nNothing in the way')
    brain = makeBrain()
    target = (60.0, 0.0, 0.0)
    check('an empty street returns the target unchanged (identity)',
          avoid(brain, target) is target)
    # __streetStep relies on identity to decide there is no steer target.
    brain = makeBrain(suits=[FakeSuit(500.0, 500.0)])
    check('a distant Cog is not an obstacle',
          avoid(brain, target) is target)


def testCogAvoidance():
    print('\nCogs')
    # Well inside STREET_COG_AVOID_RADIUS (14), with plenty of road left
    # before the target so the arrival cap is not what is being measured.
    brain = makeBrain(suits=[FakeSuit(10.0, 0.0)])
    pushed = offset(brain, (80.0, 0.0, 0.0))
    check('a Cog in the path pushes the Toon aside',
          pushed > 1.0, '%.1f units' % pushed)

    brain = makeBrain(suits=[FakeSuit(10.0, 0.0)])
    brain.huntSuit = brain.manager.air.suitPlanners[STREET_ZONE].suitList[0]
    check('the Cog it is hunting is not avoided',
          offset(brain, (80.0, 0.0, 0.0)) == 0.0)

    brain = makeBrain(suits=[FakeSuit(10.0, 0.0, hp=0)])
    check('a defeated Cog is not avoided',
          offset(brain, (80.0, 0.0, 0.0)) == 0.0)

    brain = makeBrain(suits=[FakeSuit(16.0, 0.0)])
    check('a Cog beyond the Cog radius is ignored',
          offset(brain, (80.0, 0.0, 0.0)) == 0.0)


def testBattleAvoidance():
    print('\nBattles (previously not avoided at all)')
    brain = makeBrain(battles=[FakeBattle(20.0, 0.0)])
    pushed = offset(brain, (80.0, 0.0, 0.0))
    check('an active battle in the path pushes the Toon aside',
          pushed > 1.0, '%.1f units' % pushed)

    # Battles are bigger than Cogs and must be given a wider berth.  Measured
    # at a range where both are in play, so this compares strength and not
    # merely one of them being out of range.
    cogPush = offset(makeBrain(suits=[FakeSuit(10.0, 0.0)]), (80.0, 0.0, 0.0))
    battlePush = offset(makeBrain(battles=[FakeBattle(10.0, 0.0)]),
                        (80.0, 0.0, 0.0))
    check('a battle is given a wider berth than a lone Cog',
          battlePush > cogPush > 0.0,
          '%.1f vs %.1f units' % (battlePush, cogPush))

    # At 18 units a Cog is already out of range, but a battle is not.
    far = offset(makeBrain(suits=[FakeSuit(18.0, 0.0)]), (80.0, 0.0, 0.0))
    farBattle = offset(makeBrain(battles=[FakeBattle(18.0, 0.0)]),
                       (80.0, 0.0, 0.0))
    check('battles are noticed from further away than Cogs',
          farBattle > 0.0 and far == 0.0,
          'battle %.1f, cog %.1f' % (farBattle, far))

    # A bot in that battle must not be shoved out of its own fight.
    brain = makeBrain(battles=[FakeBattle(12.0, 0.0, doId=777)], battleId=777)
    check('the battle this Toon is fighting in is not avoided',
          offset(brain, (80.0, 0.0, 0.0)) == 0.0)


def testAvoidanceNeverBlocksArrival():
    print('\nThe orbit bug: steering must never prevent arrival')
    arrive = BotBrain.STREET_LEG_ARRIVE_DISTANCE

    # A Cog sitting right beside the destination.  This is the reported case.
    for distance in (3.0, 5.0, 8.0, 12.0):
        target = (distance, 0.0, 0.0)
        brain = makeBrain(suits=[FakeSuit(distance, 2.0)])
        pushed = offset(brain, target)
        # Steering may not exceed the room left, or the Toon can never close.
        headroom = max(0.0, distance - arrive * 2.0)
        check('at %.0f units out, steering stays within the room left'
              % distance, pushed <= headroom * 0.55 + 0.01,
              'pushed %.2f, room %.2f' % (pushed, headroom * 0.55))

    brain = makeBrain(suits=[FakeSuit(2.0, 0.5)])
    check('inside the arrival band steering is switched off entirely',
          offset(brain, (2.0, 0.0, 0.0)) == 0.0)

    # Simulate the actual orbit: a Cog parked exactly on the destination.
    # Before the fix the Toon never closed; now it must.
    brain = makeBrain(suits=[FakeSuit(40.0, 0.0)], toonPos=(0.0, 0.0))
    target = (40.0, 0.0, 0.0)
    closest = 1e9
    for step in range(400):
        steered = avoid(brain, target)
        aim = steered if steered is not target else target
        dx, dy = aim[0] - brain.toon.x, aim[1] - brain.toon.y
        length = math.hypot(dx, dy)
        if length > 0.001:
            brain.toon.x += (dx / length) * 0.45
            brain.toon.y += (dy / length) * 0.45
        closest = min(closest, math.hypot(target[0] - brain.toon.x,
                                          target[1] - brain.toon.y))
        globalClock.setFrameTime(globalClock.getFrameTime() + 0.05)
        if closest <= arrive:
            break
    check('a Toon reaches a destination a Cog is standing on',
          closest <= arrive,
          'closest approach %.2f (arrival %.2f) after %d steps'
          % (closest, arrive, step + 1))


def testPatienceRelease():
    print('\nSteering gives up rather than shoving forever')
    start = globalClock.getFrameTime()
    brain = makeBrain(suits=[FakeSuit(10.0, 0.0)])
    target = (90.0, 0.0, 0.0)

    globalClock.setFrameTime(start)
    fresh = offset(brain, target)
    check('steering is at full strength to begin with', fresh > 1.0,
          '%.1f units' % fresh)

    globalClock.setFrameTime(
        start + BotBrain.STREET_AVOID_PATIENCE +
        BotBrain.STREET_AVOID_RELEASE + 0.5)
    released = offset(brain, target)
    check('after the patience window steering releases completely',
          released == 0.0, '%.2f units' % released)

    # And it re-arms once the obstacle is gone and a new one turns up.
    brain.avoidSince = 0.0
    rearmed = offset(brain, target)
    check('steering re-arms for the next obstacle', rearmed > 1.0,
          '%.1f units' % rearmed)


def testAvoidSinceBookkeeping():
    print('\nBookkeeping')
    brain = makeBrain(suits=[FakeSuit(10.0, 0.0)])
    globalClock.setFrameTime(1000.0)
    avoid(brain, (80.0, 0.0, 0.0))
    check('the shove clock starts when steering starts',
          brain.avoidSince == 1000.0, '%.1f' % brain.avoidSince)

    # Walking clear of everything must reset it, or the next obstacle would
    # inherit a stale, already-expired patience window and be ignored.
    clear = makeBrain()
    clear.avoidSince = 500.0
    avoid(clear, (80.0, 0.0, 0.0))
    check('the shove clock resets once the road is clear',
          clear.avoidSince == 0.0, '%.1f' % clear.avoidSince)


def main():
    print('Bot street avoidance checks')
    testNothingToAvoid()
    testCogAvoidance()
    testBattleAvoidance()
    testAvoidanceNeverBlocksArrival()
    testPatienceRelease()
    testAvoidSinceBookkeeping()

    print('\n' + '-' * 60)
    if FAILURES:
        print('%d check(s) FAILED:' % len(FAILURES))
        for label in FAILURES:
            print('  * %s' % label)
        return 1
    print('All checks passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
