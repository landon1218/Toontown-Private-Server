"""Offline regression checks for bots fishing to finish a toontask.

Run with the game's Panda Python; this starts no district and opens no
sockets::

    ppython tools/test_bot_fishing_task.py

Bots have always been able to fish for fun.  These checks cover the extra
behaviour that makes fishing actually clear a *toontask* item -- the kind of
quest that says "recover 4 items from the fish in the pond":

  * a fishing trip taken for a task stays at the dock long enough to matter
    (those items drop on as little as a 20% chance per cast), where a leisure
    trip packs up after a cast or two;
  * the trip ends the moment the task's own counter fills, rather than the bot
    fishing on out of habit;
  * the "am I still fishing for a task" test keys off the pond the bot is
    standing beside, not merely the hood it lives in.

The decision-model half (a fishing task becoming a real, taste-and-boredom-
proof need) lives in test_bot_decisions.py.
"""

import os
import sys
import builtins


REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, 'tools')
os.chdir(REPO)
sys.path.insert(0, REPO)
sys.path.insert(0, TOOLS)

# Headless Panda globals (globalClock/simbase/base) plus the shared fakes.
import test_bot_following as F  # noqa: E402

builtins.base.destroy = lambda: None

from toontown.bots import BotBrain  # noqa: E402
from toontown.bots import BotQuests  # noqa: E402

POND_ZONE = 2000
BRRRGH_ZONE = 3000


class FishTank(list):
    """A fish bucket: len() is what the brain checks against the cap."""


class FishingToon(F.FakeToon):
    def __init__(self, doId=100000001, zone=POND_ZONE, money=100,
                 tank=0, maxTank=20):
        F.FakeToon.__init__(self, doId, zone, (0.0, 0.0, 0.0))
        self.fishTank = FishTank([None] * tank)
        self._maxTank = maxTank
        self._money = money
        self.fishingRod = 0

    def getMoney(self):
        return self._money

    def getMaxFishTank(self):
        return self._maxTank

    def getFishingRod(self):
        return self.fishingRod


class FakeSpot(object):
    """Just enough DistributedFishingSpotAI for the brain's cast loop.

    Each successful catch appends a fish to the toon's tank and, when a task is
    active, advances the fake quest counter, so the brain's own
    ``__fishingTaskUnfinished`` re-check drives the early exit for real.
    """

    def __init__(self, avId, onCatch=None):
        self.doId = 7001
        self.avId = avId
        self.occupied = 0
        self.deleted = False
        self.casts = 0
        self.catches = 0
        self.onCatch = onCatch

    def isDeleted(self):
        return self.deleted

    def getOccupied(self):
        return self.occupied

    def getPosHpr(self):
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    def requestEnterForAvatar(self, avId):
        self.occupied = avId
        return True

    def requestExitForAvatar(self, avId):
        self.occupied = 0
        return True

    def castForAvatar(self, avId, power, heading):
        self.casts += 1
        return True

    def catchForAvatar(self, avId):
        self.catches += 1
        toon = self.toon
        if len(toon.fishTank) < toon.getMaxFishTank():
            toon.fishTank.append(None)
        if self.onCatch:
            self.onCatch()
        return True


class FishingManager(F.FakeManager):
    def __init__(self, spot=None):
        F.FakeManager.__init__(self)
        self._spot = spot

        class Air(object):
            doId2do = {}
            fishManager = None

        self.air = Air()

    wantFishing = True

    def findAvailableFishingSpot(self, toon, nearPos=None):
        return self._spot

    def findPlaygroundFisherman(self, toon):
        return None


def makeFishingBrain(manager, toon):
    brain = F.makeBrain(manager, zone=toon.zoneId, botId=toon.doId)
    brain.toon = toon
    brain.homeZone = toon.zoneId
    brain.pois = {'pond': {'kind': 'fishing'}}
    brain.tripFishingSpot = None
    brain.fishingSpot = None
    brain.fishingStage = None
    brain.fishingUntil = 0.0
    brain.fishingDeadline = 0.0
    brain.fishingCastsLeft = 0
    brain.fishingFisherman = None
    brain.fishingFishermanSpot = None
    brain.fishingFishermanFaceH = 0.0
    brain.fishingBusyRetries = 0
    brain.fishingIsChore = False
    brain.fishingForTask = False
    brain.walker = None

    # The trip's tail (release activity, rebuild a walker, re-enter idle) needs
    # a live zone/walker stack this harness deliberately does not build.  What
    # these checks care about is what happened at the dock -- cast count and the
    # task flag -- so snapshot that and drop out of the 'fishing' state instead.
    brain.ended = []

    def endFishing(_brain=brain):
        _brain.ended.append('end')
        _brain.state = 'idle'

    def abortFishing(_brain=brain):
        _brain.ended.append('abort')
        _brain.state = 'idle'

    brain._BotBrain__endFishing = endFishing
    brain._BotBrain__abortFishing = abortFishing
    brain._BotBrain__releaseFishingActivity = lambda: None
    brain._BotBrain__resumeLocomotion = lambda: None
    return brain


def setFishSpec(spec):
    BotQuests.fishingTaskSpec = lambda toon: spec


def driveFishing(brain, spot, maxSteps=400):
    """Run the fishing state machine to completion; return casts made."""
    manager = brain.manager
    manager._spot = spot
    if spot is not None:
        spot.toon = brain.toon
        manager.air.doId2do[spot.doId] = spot
    brain._BotBrain__beginFishing('pond')
    steps = 0
    while brain.state == 'fishing' and steps < maxSteps:
        # Jump the clock straight to whatever the current stage is waiting for,
        # so a real bite/reel delay does not cost hundreds of tiny ticks.
        target = brain.fishingUntil + 0.01
        while builtins.globalClock.getFrameTime() < target:
            F.tick(0.25)
        brain._BotBrain__thinkFishing(builtins.globalClock.getFrameTime())
        steps += 1
    return spot.casts if spot is not None else 0


# ------------------------------------------------------------------ #

def test_leisure_trip_is_short():
    setFishSpec(None)       # no task at all: pure leisure
    toon = FishingToon(money=100, tank=0)
    manager = FishingManager()
    brain = makeFishingBrain(manager, toon)
    spot = FakeSpot(toon.doId)
    casts = driveFishing(brain, spot)
    assert not brain.fishingForTask, 'leisure trip was flagged as a task'
    # FISHING_CASTS_PER_VISIT is (2, 5).
    assert 1 <= casts <= 5, 'leisure trip made %d casts' % casts
    print('leisure trip: OK (%d casts, not a task)' % casts)


def test_task_trip_is_long():
    # A task that never completes on its own (huge count) so the trip runs to
    # its cast budget rather than ending early -- isolates the length change.
    setFishSpec({'complete': False, 'progress': 0, 'count': 99,
                 'location': 1, 'fishType': 4})
    toon = FishingToon(money=500, tank=0, maxTank=40)
    manager = FishingManager()
    brain = makeFishingBrain(manager, toon)
    spot = FakeSpot(toon.doId)
    casts = driveFishing(brain, spot)
    assert brain.fishingForTask, 'task trip was not flagged as a task'
    # FISHING_TASK_CASTS_PER_VISIT is (7, 13); comfortably more than leisure.
    assert casts >= 7, 'task trip made only %d casts' % casts
    print('task trip: OK (%d casts, flagged as task)' % casts)


def test_trip_ends_when_task_counter_fills():
    # Four items needed; each catch advances the counter, so the bot should
    # pack up right after the fourth even though its cast budget is larger.
    state = {'progress': 0}

    def spec(_toon):
        return {'complete': state['progress'] >= 4, 'progress': state['progress'],
                'count': 4, 'location': 1, 'fishType': 4}
    BotQuests.fishingTaskSpec = spec

    toon = FishingToon(money=500, tank=0, maxTank=40)
    manager = FishingManager()
    brain = makeFishingBrain(manager, toon)
    spot = FakeSpot(toon.doId, onCatch=lambda: state.__setitem__(
        'progress', state['progress'] + 1))
    casts = driveFishing(brain, spot)
    assert state['progress'] >= 4, 'counter did not fill: %s' % state
    # Stopped promptly once satisfied rather than draining the 7-13 budget.
    assert casts <= 6, 'kept fishing %d casts after finishing the task' % casts
    assert not brain.fishingForTask, 'still flagged as fishing for a task'
    print('counter fill: OK (packed up after %d casts)' % casts)


def test_unfinished_helper_reads_the_pond_not_the_home_hood():
    # Task wants Brrrgh (3000) fish.  A bot standing at the Brrrgh pond counts;
    # the same bot at the TTC pond does not, even if Brrrgh is its home hood.
    setFishSpec({'complete': False, 'progress': 0, 'count': 3,
                 'location': BRRRGH_ZONE, 'fishType': 4})

    atBrrrgh = makeFishingBrain(FishingManager(),
                                FishingToon(zone=BRRRGH_ZONE))
    atBrrrgh.homeZone = BRRRGH_ZONE
    assert atBrrrgh._BotBrain__fishingTaskUnfinished(), (
        'a Brrrgh fish task should be active at the Brrrgh pond')

    atTTC = makeFishingBrain(FishingManager(), FishingToon(zone=POND_ZONE))
    atTTC.homeZone = BRRRGH_ZONE        # lives in Brrrgh, visiting TTC
    assert not atTTC._BotBrain__fishingTaskUnfinished(), (
        'a Brrrgh fish task must not count while standing at the TTC pond')

    setFishSpec({'complete': False, 'progress': 0, 'count': 4,
                 'location': 1, 'fishType': 4})
    anywhere = makeFishingBrain(FishingManager(), FishingToon(zone=POND_ZONE))
    assert anywhere._BotBrain__fishingTaskUnfinished(), (
        'an Anywhere fish task should count at any pond')
    print('pond gate: OK (keys off the pond, Anywhere works everywhere)')


def main():
    saved = BotQuests.fishingTaskSpec
    try:
        test_leisure_trip_is_short()
        test_task_trip_is_long()
        test_trip_ends_when_task_counter_fills()
        test_unfinished_helper_reads_the_pond_not_the_home_hood()
    finally:
        BotQuests.fishingTaskSpec = saved
    print('\nAll fishing-task checks passed.')


if __name__ == '__main__':
    main()
