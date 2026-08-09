"""Offline regression check for Cog HQ runs surviving the errand planner.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_coghq_planning.py

The bug this pins: no AI Toon ever ran the Sellbot Factory or the VP, in any
district, for the whole life of the feature.  ``logs/bots/bots.log`` showed
hundreds of "is forming a public Sellbot Factory: Short Route group" lines and
not one boarding, abort, or completion to go with them -- the run was thrown
away in the same frame it was planned, so nothing downstream ever ran.

``__pickNextLeg`` plans an errand and then recurses to walk the first leg of
it::

    if self.__planTrip():
        self.__pickNextLeg()
        return

Every other errand only queues walking legs and leaves ``state`` alone, so the
recursion picks one up.  A Cog HQ run is different: ``__tryPlanFactory`` takes
the brain over outright -- state ``'factory'``, no queued legs, teleporting out
to the facility rather than walking.  The recursion found nothing queued, fell
through to the idle-wander fallback, and ``__startLegTo`` put the Toon straight
back into ``'move'``.

So the two cases below are the whole contract:

  * an errand that takes the brain over keeps it (state must survive);
  * an errand that queues legs still gets its first leg walked.
"""

import os
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import loadPrcFileData
loadPrcFileData('', 'window-type none')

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

    def destroy(self):
        pass


builtins.simbase = _SimBase()
builtins.base = _SimBase()
builtins.config = _Config()
builtins.globalClock = ClockObject.getGlobalClock()
globalClock.setMode(ClockObject.MNonRealTime)

from toontown.bots import BotBrain

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


# --------------------------------------------------------------------- #
# Fixtures: the smallest brain __pickNextLeg can actually run against -- a
# waypoint graph to stroll on, a POI so trip planning is even considered, and
# a Toon that reports a position.

PLAYGROUND_ZONE = 5000
NODES = [(0.0, 0.0, 0.0), (20.0, 0.0, 0.0), (20.0, 20.0, 0.0)]


class FakeToon(object):
    def __init__(self):
        self.doId = 100000128
        self.zoneId = PLAYGROUND_ZONE
        self.animName = 'Happy'
        self.pos = (0.0, 0.0, 0.0)

    def getName(self):
        return 'Comet Wonderzap'

    def getPos(self):
        return self.pos

    def getHp(self):
        return 40

    def b_setAnimState(self, name, unusedRate=1.0):
        self.animName = name


class FakeManager(object):
    """Only the two hooks __pickNextLeg's fallback stroll reaches."""

    def __init__(self):
        self.air = None

    def chooseSpreadPosition(self, unusedToon, candidates):
        return candidates[0]

    def visitDoorApproach(self, unusedToon, unusedPoi):
        return None


def makeBrain():
    brain = BotBrain.BotBrain.__new__(BotBrain.BotBrain)
    brain.toon = FakeToon()
    brain.manager = FakeManager()
    brain.nodes = list(NODES)
    brain.neighbors = {'0': [1, 2], '1': [0, 2], '2': [0, 1]}
    brain.currentNode = 0
    brain.pois = {'hq': {'pos': (30.0, 30.0, 0.0), 'kind': 'toon_hq'}}
    brain.tripLegs = []
    brain.tripPoiName = None
    brain.onFinalTripLeg = False
    brain.nextTripAt = 0.0
    brain.tripSeconds = (20.0, 50.0)
    brain.microChance = 0.0
    brain.wanderRadius = 8.0
    brain.runSpeedScale = 1.0
    brain.strollSpeedScale = 0.6
    brain.turnSpeedScale = 1.0
    brain.crowdEscapeCooldown = 0.0
    brain.idleSitStage = None
    brain.targetPos = None
    brain.targetNode = None
    brain.legArriveDistance = 1.0
    brain.legBrakeForArrival = False
    brain.recoveryStage = None
    brain.recoveryOwner = None
    brain.walker = None
    brain.state = 'idle'
    return brain


def pickNextLeg(brain):
    brain._BotBrain__pickNextLeg()


def planTakesOverBrain(brain):
    """Stand in for __tryPlanFactory: claim the brain, queue no legs."""
    brain.state = 'factory'
    return True


def planQueuesLegs(brain):
    """Stand in for an ordinary errand: queue legs, leave state alone."""
    brain.tripPoiName = 'hq'
    brain.tripLegs = [((30.0, 30.0, 0.0), None, True)]
    return True


# --------------------------------------------------------------------- #

print('Cog HQ run survives the errand planner')

brain = makeBrain()
brain._BotBrain__planTrip = lambda: planTakesOverBrain(brain)
pickNextLeg(brain)
check('a planned Cog HQ run is still the brain\'s state afterwards',
      brain.state == 'factory', 'state=%r' % brain.state)
check('no stroll leg was queued over the Cog HQ run',
      brain.targetPos is None, 'targetPos=%r' % (brain.targetPos,))

brain = makeBrain()
brain._BotBrain__planTrip = lambda: planQueuesLegs(brain)
pickNextLeg(brain)
check('an ordinary errand still gets its first leg walked',
      brain.state == 'move' and brain.targetPos == (30.0, 30.0, 0.0),
      'state=%r target=%r' % (brain.state, brain.targetPos))

brain = makeBrain()
brain._BotBrain__planTrip = lambda: False
pickNextLeg(brain)
check('a bot with nothing to do still strolls',
      brain.state == 'move' and brain.targetPos is not None,
      'state=%r target=%r' % (brain.state, brain.targetPos))

# The leader's own assembly deadline must outlast the listing's player window,
# or every Cog HQ group would be abandoned before anybody could join it.
print('Cog HQ assembly deadline outlasts the reserved player seat')


class FakeGroupFinder(object):
    def __init__(self, wait):
        self.BOT_FACTORY_PLAYER_WAIT = wait


class FakeAir(object):
    def __init__(self, wait):
        self.groupFinderManager = FakeGroupFinder(wait)


for wait in (30.0, 300.0, 600.0):
    brain = makeBrain()
    brain.manager.air = FakeAir(wait)
    limit = brain._BotBrain__factoryGroupLimit()
    check('a %.0fs player window gets a longer assembly limit' % wait,
          limit > wait, 'limit=%.0fs' % limit)

brain = makeBrain()
brain.manager.air = None
check('a missing Group Finder falls back to the static limit',
      brain._BotBrain__factoryGroupLimit() == BotBrain.FACTORY_GROUP_LIMIT)

print('')
if FAILURES:
    print('%s check(s) FAILED: %s' % (len(FAILURES), ', '.join(FAILURES)))
    sys.exit(1)
print('All checks passed.')
