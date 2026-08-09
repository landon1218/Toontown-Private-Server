"""Offline regression checks for ToonTask street-shop building behavior.

Run with the game's Panda Python; this starts no district, opens no sockets,
and does not wait through the real ten-minute Group Finder window::

    ppython tools/test_bot_task_buildings.py

These checks exercise BotBrain's hand-off points.  The Group Finder service's
own timing and roster policy are covered by ``test_bot_building_group.py``.
"""

import os
import sys
import builtins


REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, 'tools')
os.chdir(REPO)
sys.path.insert(0, REPO)
sys.path.insert(0, TOOLS)

# This supplies the normal headless Panda globals plus small fake Toon,
# walker, logger, and manager implementations used by the other BotBrain
# regression suites.
import test_bot_following as F  # noqa: E402

# ShowBase registers an exit hook even in windowless mode.  The shared fixture
# intentionally implements only gameplay-facing configuration, so give its
# tiny stand-in the no-op teardown expected by that hook.
builtins.base.destroy = lambda: None


STREET_BRANCH = 2100
STREET_ZONE = 2101
BUILDING_ID = 88001
GROUP_ID = 77123


class FakeElevator(object):
    doId = 81001

    def isDeleted(self):
        return False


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
    def __init__(self, state='suit', numFloors=3, track='s'):
        self.doId = BUILDING_ID
        self.numFloors = numFloors
        # DistributedBuildingAI.track; the listing advertises its Cog type.
        self.track = track
        self.fsm = FakeFSM(state)


class TaskBuildingManager(F.FakeManager):
    """Records the public and legacy recruitment calls BotBrain makes."""

    def __init__(self):
        F.FakeManager.__init__(self)
        self.groupCreates = []
        self.groupStarts = []
        self.groupCancels = []
        self.directRecruits = []
        self.groupState = {
            'exists': True,
            'ready': False,
            'humanHelpers': 0,
        }
        self.npcBuildingState = None
        self.claimedElevators = {}

    def claimBuildingElevator(self, brain, elevator):
        owner = self.claimedElevators.get(elevator.doId)
        if owner not in (None, brain.toon.doId):
            return False
        self.claimedElevators[elevator.doId] = brain.toon.doId
        return True

    def releaseBuildingElevator(self, brain):
        for elevatorId, ownerId in list(self.claimedElevators.items()):
            if ownerId == brain.toon.doId:
                del self.claimedElevators[elevatorId]

    def createBotBuildingGroup(self, brain, numFloors=1, buildingDoId=0,
                               cogTrack='', gatherZone=0, gatherPos=None,
                               gatherHeading=None):
        self.groupCreates.append((brain, numFloors, buildingDoId, cogTrack))
        return GROUP_ID

    def botBuildingGroupState(self, brain):
        return dict(self.groupState)

    def startBotBuildingGroup(self, brain):
        self.groupStarts.append(brain)
        return True

    def cancelBotBuildingGroup(self, brain):
        self.groupCancels.append(brain)
        return True

    def recruitBuildingHelpers(self, brain, elevator):
        self.directRecruits.append((brain, elevator))

    def npcVisitPoi(self, npcId, referenceZone=None):
        return {
            'kind': 'toon_shop',
            'npcId': npcId,
            'branch': STREET_BRANCH,
            'exteriorZone': STREET_ZONE,
            'pos': [41.0, 22.0, 0.5],
            'doorHpr': [90.0, 0.0, 0.0],
        }

    def resolveNpcBuilding(self, poi):
        return dict(self.npcBuildingState)


def makeTaskBrain(manager):
    """Add only the task/building fields absent from the shared fixture."""
    brain = F.makeBrain(manager, zone=STREET_ZONE)
    brain.pendingNpcVisitPoi = None
    brain.dynamicTaskPoiName = None

    brain.buildingStage = None
    brain.buildingUntil = 0.0
    brain.buildingDeadline = 0.0
    brain.buildingElevator = None
    brain.buildingDoId = 0
    brain.buildingInteriorId = 0
    brain.buildingTarget = None
    brain.buildingDoorZone = 0
    brain.buildingGatherHeading = 0.0
    brain.buildingSkipRecruit = False
    brain.buildingRecruitStarted = 0.0
    brain.buildingRecruitChatAt = 0.0
    brain.buildingTaskRun = False
    brain.buildingGroupId = 0
    brain.buildingGroupHasHuman = False
    brain.buildingTransitUntil = 0.0
    # Walking back out of a won building; see test_bot_building_exit.py.
    brain.buildingTeammates = ()
    brain.buildingExitStage = None
    brain.buildingExitUntil = 0.0
    brain.buildingExitDeadline = 0.0
    brain.buildingExitBuildingId = 0
    brain.buildingExitFacePos = None
    brain.buildingExitPartners = ()
    brain.buildingExitCompanionId = 0
    brain.buildingExitWasCompanion = False

    brain.groupFinderOriginZone = 0
    brain.groupFinderActivity = ''
    brain.groupFinderGatherZone = 0
    brain.groupFinderGatherPos = None
    brain.groupFinderGatherHeading = 0.0
    brain.groupFinderDetached = False
    brain.groupFinderActivityUntil = 0.0
    brain.activityBattle = False
    return brain


def test_task_visit_waits_for_completed_objective():
    manager = TaskBuildingManager()
    brain = makeTaskBrain(manager)
    brain.taskPoiName = 'task_npc_2001'
    brain.pois = {
        'tunnel_to_street': {
            'kind': 'tunnel',
            'branch': STREET_BRANCH,
        },
        brain.taskPoiName: {
            'kind': 'toon_shop',
            'branch': STREET_BRANCH,
            'npcId': 2001,
            'taskObjectiveComplete': False,
        },
    }
    queued = []

    def queueTrip(poiName, *args, **kwargs):
        queued.append((poiName, args, kwargs))
        return True

    brain._BotBrain__queueTripToPoi = queueTrip

    assert not brain._BotBrain__tryPlanTaskVisit()
    assert queued == [], 'an unfinished counter task queued an NPC trip'
    assert brain.huntPending is None

    brain.pois[brain.taskPoiName]['taskObjectiveComplete'] = True
    assert brain._BotBrain__tryPlanTaskVisit()
    assert queued == [('tunnel_to_street', (), {'finalApproach': False})]
    assert brain.huntPending == (
        STREET_BRANCH, {'_taskVisitPoi': brain.taskPoiName})
    assert brain.huntBuildingSpec is None
    print('task visit: OK (street marker appears only after objective completion)')


def test_task_recruit_uses_public_group_finder():
    manager = TaskBuildingManager()
    building = FakeBuilding(numFloors=4)
    manager.air.doId2do[building.doId] = building
    brain = makeTaskBrain(manager)
    brain.state = 'building'
    brain.buildingTaskRun = True
    brain.buildingDoId = building.doId
    brain.buildingElevator = FakeElevator()

    now = builtins.globalClock.getFrameTime()
    brain._BotBrain__beginBuildingRecruit(now)

    assert manager.groupCreates == [(brain, 4, building.doId, 's')], (
        'the listing must carry the building floors and its Cog department')
    assert manager.directRecruits == [], (
        'task building fell back to private direct AI recruitment')
    assert brain.buildingGroupId == GROUP_ID
    assert brain.buildingStage == 'recruit'
    assert brain.buildingDeadline >= now + 600.0
    print('task recruit: OK (public listing, no direct helper injection)')


def test_sidewalk_gap_gets_final_collision_walk():
    manager = TaskBuildingManager()
    brain = makeTaskBrain(manager)
    brain.state = 'building'
    brain.buildingElevator = FakeElevator()
    brain.buildingTarget = (12.0, 0.0, 0.0)
    brain.buildingGatherHeading = 90.0
    brain.buildingApproachReplans = 0
    brain.buildingSkipRecruit = False
    brain._BotBrain__followHuntRoute = lambda dt: True
    finalWalks = []
    recruits = []

    def streetStep(dt, target, **kwargs):
        finalWalks.append((target, kwargs))
        return F.BotBrain.WALK_ARRIVED

    brain._BotBrain__streetStep = streetStep
    brain._BotBrain__beginBuildingRecruit = lambda now: recruits.append(now)
    brain._BotBrain__building_approach(
        builtins.globalClock.getFrameTime())

    assert finalWalks, (
        'a normal 12-unit facade-apron gap was abandoned before final walk')
    assert finalWalks[0][1]['arriveDistance'] == (
        F.BotBrain.BUILDING_ENTRANCE_DISTANCE)
    assert recruits, 'reaching the real apron did not create a public group'
    print('building approach: OK (final collision walk closes sidewalk gap)')


def test_task_recruit_starts_only_when_group_is_ready():
    manager = TaskBuildingManager()
    building = FakeBuilding()
    manager.air.doId2do[building.doId] = building
    brain = makeTaskBrain(manager)
    brain.state = 'building'
    brain.buildingTaskRun = True
    brain.buildingDoId = building.doId
    brain.buildingElevator = FakeElevator()

    now = builtins.globalClock.getFrameTime()
    brain._BotBrain__beginBuildingRecruit(now)
    brain._BotBrain__building_recruit(now + 1.0)
    assert manager.groupStarts == [], 'started before Group Finder was ready'
    assert brain.buildingStage == 'recruit'

    manager.groupState.update({
        'ready': True,
        'humanHelpers': 0,
    })
    brain._BotBrain__building_recruit(now + 2.0)
    assert manager.groupStarts == [brain]
    assert brain.buildingStage == 'groupGather'
    assert not brain.buildingGroupHasHuman
    print('task start: OK (waits for ready, then enters gather stage)')


def test_npc_building_victory_returns_to_shop_apron():
    manager = TaskBuildingManager()
    building = FakeBuilding(state='waitForVictors')
    manager.air.doId2do[building.doId] = building
    brain = makeTaskBrain(manager)
    brain.state = 'building'
    brain.buildingTaskRun = True
    brain.buildingDoId = building.doId
    brain.buildingInteriorId = 99001
    brain.buildingDoorZone = STREET_ZONE
    brain.pendingNpcVisitPoi = 'task_npc_2001'
    brain.pois[brain.pendingNpcVisitPoi] = {
        'kind': 'toon_shop',
        'npcId': 2001,
        'exteriorZone': 2104,
        'pos': [41.0, 22.0, 0.5],
        'doorHpr': [90.0, 0.0, 0.0],
    }
    returnedHome = []
    brain._BotBrain__returnToPlayground = (
        lambda restoreLaff=False: returnedHome.append(restoreLaff))

    brain._BotBrain__leaveBuilding()

    assert returnedHome == [], 'victor teleported home instead of waiting'
    assert brain.state == 'streetTaskWait'
    assert brain.streetTaskWaitingForRestore
    assert brain.pendingNpcVisitPoi == 'task_npc_2001'
    assert brain.toon.zoneId == 2104
    assert brain.toon.getPos() == (41.0, 22.0, 0.5)
    assert brain.toon.relocations[-1] == 2104
    assert brain.walker is not None and not brain.walker.destroyed
    print('post-victory: OK (relocates outside and waits for Toon interior)')


def test_shop_restore_waits_then_visits_same_npc():
    manager = TaskBuildingManager()
    brain = makeTaskBrain(manager)
    poiName = 'task_npc_2001'
    brain.pendingNpcVisitPoi = poiName
    brain.pois[poiName] = {
        'kind': 'toon_shop',
        'npcId': 2001,
        'branch': STREET_BRANCH,
        'taskObjectiveComplete': True,
    }
    brain.state = 'streetTaskWait'
    brain.streetTaskWaitingForRestore = True
    now = builtins.globalClock.getFrameTime()
    brain.streetTaskRetryAt = now
    brain.streetTaskWaitUntil = now + 100.0
    visited = []

    def beginVisit(name):
        visited.append(name)
        brain.state = 'visit'
        return True

    brain._BotBrain__beginVisit = beginVisit
    manager.npcBuildingState = {
        'transitioning': True,
        'toonOwned': False,
        'cogOwned': False,
    }

    brain._BotBrain__thinkStreetTaskWait(now)
    assert brain.state == 'streetTaskWait'
    assert visited == [], 'entered a shop while its building was becomingToon'
    assert brain.pendingNpcVisitPoi == poiName

    manager.npcBuildingState = {
        'transitioning': False,
        'toonOwned': True,
        'cogOwned': False,
    }
    brain._BotBrain__thinkStreetTaskWait(now + 10.0)
    assert visited == [poiName], (
        'did not resume the exact pending NPC visit after Toon restoration')
    assert brain.state == 'visit'
    assert brain.pendingNpcVisitPoi == poiName
    print('shop restore: OK (waits through becomingToon, then visits same NPC)')


if __name__ == '__main__':
    test_task_visit_waits_for_completed_objective()
    test_task_recruit_uses_public_group_finder()
    test_sidewalk_gap_gets_final_collision_walk()
    test_task_recruit_starts_only_when_group_is_ready()
    test_npc_building_victory_returns_to_shop_apron()
    test_shop_restore_waits_then_visits_same_npc()
    print('All ToonTask Cog-building BotBrain checks passed.')
