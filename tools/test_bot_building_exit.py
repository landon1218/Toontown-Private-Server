"""Offline regression checks for leaving a defeated Cog building.

Run with the game's Panda Python; this starts no district and opens no
sockets::

    ppython tools/test_bot_building_exit.py

A suit interior is a dynamic zone that is deleted the moment the building
starts turning back into a Toon building, and a real client relocates its own
Toon out onto the street as part of the victory run.  A bot has no client to do
that, so it used to be left standing in the deleted interior zone -- alive on
the AI, but nowhere the player it had just fought beside could see it.  These
checks cover the replacement: the bot walks out with everyone else, waits out
the takeover facing the building, says goodbye, and only then goes back to
whatever it was doing.

``BotManagerAI.buildingExitSpot`` is exercised for real here rather than
stubbed -- a sign error in the door normal would put the whole party inside
the building, which is exactly the class of bug this file exists to catch.
"""

import math
import os
import sys
import builtins


REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, 'tools')
os.chdir(REPO)
sys.path.insert(0, REPO)
sys.path.insert(0, TOOLS)

# Supplies the headless Panda globals plus the shared fake Toon, walker,
# logger, and manager used by the other BotBrain regression suites.
import test_bot_following as F  # noqa: E402

builtins.base.destroy = lambda: None

from toontown.bots import BotManagerAI  # noqa: E402

STREET_BRANCH = 2100
STREET_ZONE = 2101
INTERIOR_ZONE = 2605        # the dynamic zone deleted under the victors
BUILDING_ID = 88001
BLOCK = 7
PLAYER_ID = 100000900

# The door faces +X, so the street (and the apron) is at +X of the door.
DOOR_POS = (100.0, 200.0, 0.0)
DOOR_H = 90.0
FRONT_DOOR_POINT = (103.0, 200.0, 0.5)   # in the doorway; must be pushed out


class FakeState(object):
    def __init__(self, name):
        self.name = name

    def getName(self):
        return self.name


class FakeFSM(object):
    def __init__(self, name):
        self.name = name

    def getCurrentState(self):
        return FakeState(self.name)


class FakeBuilding(object):
    def __init__(self, state='becomingToon'):
        self.doId = BUILDING_ID
        self.fsm = FakeFSM(state)
        self.deleted = False

    def setState(self, name):
        self.fsm = FakeFSM(name)

    def isDeleted(self):
        return self.deleted

    def getBlock(self):
        return (BLOCK, STREET_ZONE)

    def getExteriorAndInteriorZoneId(self):
        return (STREET_ZONE, INTERIOR_ZONE)


class FakePosHpr(object):
    def __init__(self, pos, h):
        self.pos = pos
        self.h = h

    def getPos(self):
        return self.pos

    def getHpr(self):
        return (self.h, 0.0, 0.0)


class FakeDnaStore(object):
    def getDoorPosHprFromBlockNumber(self, block):
        assert block == BLOCK, 'asked for the wrong building block'
        return FakePosHpr(DOOR_POS, DOOR_H)


class FakeBuildingMgr(object):
    def __init__(self):
        self.dnaStore = FakeDnaStore()

    def getFrontDoorPoint(self, block):
        # DistributedBuildingAI.frontDoorPoint is not populated in this source
        # tree; buildingExitSpot is expected to fall through to the planner.
        return None


class FakeDoorPoint(object):
    def __init__(self, pos):
        self.pos = pos

    def getPos(self):
        return self.pos


class FakeSuitPlanner(object):
    def __init__(self):
        self.buildingFrontDoors = {BLOCK: FakeDoorPoint(FRONT_DOOR_POINT)}


class ExitManager(F.FakeManager):
    """Runs the real exit-spot geometry over fake DNA."""

    buildingExitSpot = BotManagerAI.BotManagerAI.buildingExitSpot
    buildingFrontDoorPoint = BotManagerAI.BotManagerAI.buildingFrontDoorPoint
    _BotManagerAI__vec3 = staticmethod(
        BotManagerAI.BotManagerAI._BotManagerAI__vec3)

    def __init__(self):
        F.FakeManager.__init__(self)

        class Air(object):
            pass

        self.air = Air()
        # Instance-level, so state cannot leak between checks.
        self.air.doId2do = {}
        self.air.suitPlanners = {STREET_BRANCH: FakeSuitPlanner()}
        self.air.buildingManagers = {STREET_BRANCH: FakeBuildingMgr()}

    def releaseBuildingElevator(self, unusedBrain):
        pass


def makeExitBrain(manager, botId=100000001):
    """A bot standing inside a building interior, mid-run."""
    brain = F.makeBrain(manager, zone=INTERIOR_ZONE, botId=botId)
    brain.state = 'building'
    brain.buildingStage = 'inside'
    brain.buildingUntil = 0.0
    brain.buildingDeadline = builtins.globalClock.getFrameTime() + 600.0
    brain.buildingElevator = None
    brain.buildingDoId = BUILDING_ID
    brain.buildingInteriorId = 55555
    brain.buildingTarget = None
    brain.buildingDoorZone = 0
    brain.buildingSkipRecruit = False
    brain.buildingRecruitStarted = 0.0
    brain.buildingRecruitChatAt = 0.0
    brain.buildingTaskRun = False
    brain.buildingGroupId = 0
    brain.buildingGroupHasHuman = False
    brain.buildingTransitUntil = 0.0
    brain.buildingTeammates = ()
    brain.buildingExitStage = None
    brain.buildingExitUntil = 0.0
    brain.buildingExitDeadline = 0.0
    brain.buildingExitBuildingId = 0
    brain.buildingExitFacePos = None
    brain.buildingExitPartners = ()
    brain.buildingExitCompanionId = 0
    brain.buildingExitWasCompanion = False

    brain.pendingNpcVisitPoi = None
    brain.huntBuildingSpec = None
    brain.huntBranch = None
    brain.assistingBattle = False
    brain.groupFinderLeaderId = 0
    brain.groupFinderOriginZone = 0
    brain.groupFinderStage = None
    brain.groupFinderBattle = False
    brain.groupFinderMissingSince = 0.0
    brain.groupFinderActivity = ''
    brain.groupFinderGatherZone = 0
    brain.groupFinderGatherPos = None
    brain.groupFinderGatherHeading = 0.0
    brain.groupFinderDetached = False
    brain.groupFinderActivityUntil = 0.0
    brain.activityBattle = False

    brain.companionPlayerId = 0
    brain.companionBuilding = False
    brain.companionPaused = False
    brain.companionStage = None
    brain.companionStageUntil = 0.0
    brain.companionUntil = 0.0

    # Peripheral to the exit sequence; the other suites cover them.
    brain._BotBrain__clearRoute = lambda: None
    brain._BotBrain__refreshTaskPoi = lambda: None
    brain.wentHome = []

    def goHome(restoreLaff=False, _brain=brain):
        # The real one always leaves the 'building' state behind, either
        # walking the street out to a tunnel or teleporting home.
        _brain.wentHome.append(restoreLaff)
        _brain.state = 'streetReturn'

    brain._BotBrain__returnToPlayground = goHome
    return brain


def runExit(brain, seconds, step=0.25):
    """Drive the building state machine for a stretch of wall clock."""
    end = builtins.globalClock.getFrameTime() + seconds
    while builtins.globalClock.getFrameTime() < end:
        F.tick(step)
        if brain.state != 'building':
            break
        brain._BotBrain__thinkBuilding(builtins.globalClock.getFrameTime())


# ------------------------------------------------------------------ #

def test_victors_step_out_onto_the_street():
    """The reported bug: helpers were not outside when the player got out."""
    manager = ExitManager()
    building = FakeBuilding()
    manager.air.doId2do[BUILDING_ID] = building
    brain = makeExitBrain(manager)

    brain.leftBuilding(brain.buildingInteriorId, [brain.toon.doId, PLAYER_ID])

    assert brain.toon.zoneId == STREET_ZONE, (
        'bot stayed in the deleted interior zone %s' % brain.toon.zoneId)
    assert STREET_ZONE in brain.toon.relocations
    x, y, _z = brain.toon.pos
    # +X of the door, i.e. out on the street rather than inside the building.
    assert x > DOOR_POS[0], 'bot was placed on the wrong side of the door'
    # Depth along the door's outward normal.  Victors are spread sideways from
    # the apron, so this -- not the raw distance -- is what is guaranteed.
    outward = (math.sin(math.radians(DOOR_H)), -math.cos(math.radians(DOOR_H)))
    depth = (x - DOOR_POS[0]) * outward[0] + (y - DOOR_POS[1]) * outward[1]
    assert 8.9 < depth < 9.1, 'bot is %.2f out from the door, not on the apron' % depth
    # Facing the building it just cleared: forward points back at the door.
    forward = (-math.sin(math.radians(brain.toon.h)),
               math.cos(math.radians(brain.toon.h)))
    span = math.hypot(DOOR_POS[0] - x, DOOR_POS[1] - y)
    toDoor = ((DOOR_POS[0] - x) / span, (DOOR_POS[1] - y) / span)
    aim = forward[0] * toDoor[0] + forward[1] * toDoor[1]
    assert aim > 0.999, 'bot is not looking back at the building (aim %.3f)' % aim
    assert brain.state == 'building' and brain.buildingStage == 'exit'
    assert brain.wentHome == [], 'bot left before the takeover finished'
    print('exit placement: OK (out the door, on the apron, facing the building)')


def test_exit_waits_for_the_building_to_revert():
    manager = ExitManager()
    building = FakeBuilding('becomingToon')
    manager.air.doId2do[BUILDING_ID] = building
    brain = makeExitBrain(manager)
    brain.leftBuilding(brain.buildingInteriorId, [brain.toon.doId, PLAYER_ID])

    runExit(brain, 8.0)
    assert brain.buildingExitStage == 'watch', (
        'bot stopped watching while the facade was still shrinking')
    assert brain.toon.spoken == [], 'bot said goodbye during the victory movie'
    assert brain.state == 'building'

    building.setState('toon')
    runExit(brain, 10.0)
    assert brain.toon.spoken, 'bot never said goodbye once the building reverted'
    print('revert wait: OK (silent through becomingToon, speaks once it is Toon)')


def test_goodbye_then_back_to_the_player():
    manager = ExitManager()
    building = FakeBuilding('toon')
    manager.air.doId2do[BUILDING_ID] = building
    player = F.addPlayer(manager, doId=PLAYER_ID, zone=STREET_ZONE,
                         pos=(112.0, 203.0, 0.0))
    brain = makeExitBrain(manager)
    brain.companionPlayerId = PLAYER_ID
    brain.companionBuilding = True

    brain.leftBuilding(brain.buildingInteriorId, [brain.toon.doId, PLAYER_ID])
    runExit(brain, 20.0)

    assert len(brain.toon.spoken) == 2, (
        'expected a teamwork line then a farewell, got %s' % (brain.toon.spoken,))
    cheer, bye = brain.toon.spoken
    assert cheer in (500, 505, 506, 509), 'first line was not a teamwork line'
    assert bye in (200, 201, 202, 203, 204), 'second line was not a farewell'
    # Handed back to the companion session rather than dumped in a playground.
    assert brain.state == 'companion', 'companion session was dropped: %s' % brain.state
    assert brain.wentHome == []
    assert player.doId == PLAYER_ID
    print('goodbye: OK (teamwork line, farewell, then back to following)')


def test_party_does_not_stack_on_one_spot():
    manager = ExitManager()
    building = FakeBuilding('toon')
    manager.air.doId2do[BUILDING_ID] = building
    roster = [100000001, 100000002, PLAYER_ID]

    spots = []
    for botId in (100000001, 100000002):
        brain = makeExitBrain(manager, botId=botId)
        brain.leftBuilding(brain.buildingInteriorId, list(roster))
        spots.append(brain.toon.pos)

    apart = math.hypot(spots[0][0] - spots[1][0], spots[0][1] - spots[1][1])
    assert apart > 4.0, 'two victors landed %.2f apart (stacked)' % apart
    for pos in spots:
        assert pos[0] > DOOR_POS[0], 'a victor landed inside the building'
    print('party spread: OK (%.1f ft apart, both on the street)' % apart)


def test_a_stalled_takeover_still_releases_the_bot():
    """A building stuck mid-takeover must not park a bot on the kerb forever."""
    manager = ExitManager()
    building = FakeBuilding('becomingToon')     # never advances
    manager.air.doId2do[BUILDING_ID] = building
    brain = makeExitBrain(manager)
    brain.leftBuilding(brain.buildingInteriorId, [brain.toon.doId, PLAYER_ID])

    runExit(brain, 40.0)
    assert brain.buildingStage is None, (
        'bot is still stuck in the exit sequence: %s' % brain.buildingExitStage)
    assert brain.toon.spoken, 'bot left without saying goodbye'
    assert brain.wentHome == [False], (
        'bot did not go back to normal life: %s' % (brain.wentHome,))
    print('stalled takeover: OK (capped watch, still says goodbye, still leaves)')


def main():
    test_victors_step_out_onto_the_street()
    test_exit_waits_for_the_building_to_revert()
    test_goodbye_then_back_to_the_player()
    test_party_does_not_stack_on_one_spot()
    test_a_stalled_takeover_still_releases_the_bot()
    print('\nAll Cog-building exit checks passed.')


if __name__ == '__main__':
    main()
