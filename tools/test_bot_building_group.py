"""Offline regression checks for bot-led Cog-building Group Finder listings.

Run from the repository with Python.  This starts no district and uses small
fake Toon/BotBrain objects, so the ten-minute fallback can be checked without
actually waiting ten minutes.

The policy under test is intentionally narrower than ordinary Group Finder:

* a bot leader creates a public Cog-building listing;
* two AI helpers join immediately;
* the fourth seat stays reserved for a real player for 600 seconds;
* only after that deadline may a third AI helper fill it;
* if a player joins in time, that player occupies the fourth seat instead.
"""

import os
import sys
import time
import types


REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(REPO)
sys.path.insert(0, REPO)

# GroupFinderManagerAI only needs these two BotQuests progression helpers.  A
# lightweight module avoids importing NPCToons, whose globals normally require
# a running AI repository and ShowBase.
botQuests = types.ModuleType('toontown.bots.BotQuests')
botQuests.HOOD_LAFF = {2000: (15, 25)}
botQuests.hoodRank = lambda unusedHood: 0
sys.modules['toontown.bots.BotQuests'] = botQuests

from toontown.groupfinder import GroupFinderProtocol
from toontown.groupfinder.GroupFinderManagerAI import GroupFinderManagerAI


class FakeToon(object):
    def __init__(self, doId, name, zoneId=2000, maxHp=20):
        self.doId = doId
        self.name = name
        self.zoneId = zoneId
        self.parentId = 1
        self.maxHp = maxHp
        self.hp = maxHp
        self.battleId = 0
        self.updates = []

    def getHp(self):
        return self.hp

    def getMaxHp(self):
        return self.maxHp

    def getBattleId(self):
        return self.battleId

    def getPos(self):
        return (10.0, 20.0, 0.0)

    def getH(self):
        return 90.0

    def getName(self):
        return self.name

    def isDeleted(self):
        return False

    def sendUpdate(self, fieldName, args):
        self.updates.append((fieldName, args))


class FakeBrain(object):
    def __init__(self, toon):
        self.toon = toon
        self.homeZone = 2000
        self.groupFinderLeaderId = 0
        self.joinCalls = []
        self.gatherCalls = []
        self.buildingBoardedCalls = []
        self.detachCalls = []
        self.leaveCalls = []

    def readyForGroupFinder(self, leaderId, requiredLaff, requiredGagLevel):
        return (not self.groupFinderLeaderId and self.toon.getHp() > 0 and
                self.toon.getBattleId() == 0)

    def joinGroupFinder(self, leaderId, requiredLaff, requiredGagLevel,
                        **kwargs):
        if not self.readyForGroupFinder(
                leaderId, requiredLaff, requiredGagLevel):
            return False
        self.groupFinderLeaderId = leaderId
        self.joinCalls.append((leaderId, kwargs))
        return True

    def gatherForGroupFinder(self, leaderId, **kwargs):
        self.gatherCalls.append((leaderId, kwargs))
        return True

    def groupFinderBuildingBoarded(self, leaderId, elevator):
        self.buildingBoardedCalls.append((leaderId, elevator.doId))
        return True

    def detachGroupFinderForActivity(self, leaderId=0):
        self.detachCalls.append(leaderId)
        self.groupFinderLeaderId = 0
        return True

    def leaveGroupFinder(self, leaderId, zoneId, force=False):
        self.leaveCalls.append((leaderId, zoneId, force))
        self.groupFinderLeaderId = 0
        return True


class FakeBotManager(object):
    def __init__(self, brains):
        self.activeBots = {brain.toon.doId: brain for brain in brains}
        self.boardCalls = []

    def isBot(self, avId):
        return avId in self.activeBots

    def boardCogBuilding(self, brain, elevator, wantBoardingShow=0):
        self.boardCalls.append((brain.toon.doId, elevator.doId))
        elevator.partyAvatarBoard(
            brain.toon, wantBoardingShow=wantBoardingShow)
        return elevator.findAvatar(brain.toon.doId) is not None


class FakeElevator(object):
    def __init__(self, doId, leaderId):
        self.doId = doId
        self.accepting = 1
        self.seats = [leaderId, None, None, None]
        self.boardingShows = []

    def isDeleted(self):
        return False

    def findAvatar(self, avId):
        try:
            return self.seats.index(avId)
        except ValueError:
            return None

    def countOpenSeats(self):
        return self.seats.count(None)

    def avIsOKToBoard(self, toon):
        return (self.accepting and self.findAvatar(toon.doId) is None and
                self.countOpenSeats() > 0)

    def board(self, avId):
        if self.findAvatar(avId) is not None:
            return True
        try:
            seatIndex = self.seats.index(None)
        except ValueError:
            return False
        self.seats[seatIndex] = avId
        return True

    def partyAvatarBoard(self, toon, wantBoardingShow=0):
        self.boardingShows.append((toon.doId, wantBoardingShow))
        self.board(toon.doId)

    def acceptExiter(self, avId):
        seatIndex = self.findAvatar(avId)
        if seatIndex is not None:
            self.seats[seatIndex] = None


class FakeTaskManager(object):
    """Record the deferred listing cleanup without running a Panda task."""

    def __init__(self):
        self.removed = []
        self.scheduled = []

    def remove(self, taskName):
        self.removed.append(taskName)

    def doMethodLater(self, delay, callback, taskName, **kwargs):
        self.scheduled.append((delay, callback, taskName, kwargs))
        return taskName


class FakeAir(object):
    def __init__(self, includeHuman=False):
        toons = [FakeToon(index, 'AI Toon %s' % index)
                 for index in range(1, 5)]
        self.brains = [FakeBrain(toon) for toon in toons]
        self.botManager = FakeBotManager(self.brains)
        self.doId2do = {toon.doId: toon for toon in toons}
        if includeHuman:
            self.doId2do[99] = FakeToon(99, 'Real Player')
        self.districtId = 400000000
        self.districtName = 'Sillyville'


def createManager(includeHuman=False):
    air = FakeAir(includeHuman=includeHuman)
    return air, GroupFinderManagerAI(air)


def checkFallbackPolicy():
    air, manager = createManager()
    groupId = manager.createBotBuildingGroup(
        1, numFloors=3, buildingDoId=12345)
    assert groupId, 'bot leader could not create a building listing'
    group = manager.groups[groupId]
    assert group['objective'] == '3 Stories'
    assert group['buildingDoId'] == 12345
    assert group['members'][0] == 1
    assert len(group['members']) == 3, group['members']

    state = manager.botBuildingGroupState(1)
    assert state['exists']
    assert state['memberCount'] == 3
    assert state['aiHelpers'] == 2
    assert state['humanHelpers'] == 0
    assert state['initialHelpersReady']
    assert not state['ready']
    assert state['fallbackAt'] - state['playerWaitStartedAt'] == 600.0

    recruit = manager._GroupFinderManagerAI__tryRecruitAI
    assert recruit(group, state['fallbackAt'] - 0.001, force=True) == 0
    assert len(group['members']) == 3, 'fourth AI joined before the deadline'
    assert recruit(group, state['fallbackAt'], force=True) == 1
    assert len(group['members']) == 4

    state = manager.botBuildingGroupState(1)
    assert state['ready']
    assert state['aiHelpers'] == 3
    assert not manager.startBotBuildingGroup(1)
    assert manager.botBuildingGroupState(1)['readyCheckActive']
    group['readyCheckUntil'] = time.time() - 0.01
    assert manager.startBotBuildingGroup(1)
    assert manager.botBuildingGroupState(1)['started']
    for botId in group['members'][1:]:
        assert air.botManager.activeBots[botId].gatherCalls
    assert manager.cancelBotBuildingGroup(1)
    assert not manager.botBuildingGroupState(1)['exists']


def checkHumanReservedSeat():
    air, manager = createManager(includeHuman=True)
    groupId = manager.createBotBuildingGroup(1, numFloors=1)
    group = manager.groups[groupId]
    initialBots = set(group['members'][1:])
    assert len(initialBots) == 2

    request = GroupFinderProtocol.encodeClientRequest({
        'action': 'join',
        'groupId': groupId,
    })
    assert manager.handleClientMessage(99, request)
    assert group['members'][-1] == 99
    assert len(group['members']) == 4

    state = manager.botBuildingGroupState(1)
    assert state['ready']
    assert state['aiHelpers'] == 2
    assert state['humanHelpers'] == 1
    unusedBot = ({2, 3, 4} - initialBots).pop()
    assert unusedBot not in manager.avatarGroups
    # Every waiting AI greets a real Toon that joins the crew.
    for botId in initialBots | {1}:
        assert any(fieldName == 'setSC' and args[0] in (100, 101, 102, 103, 104)
                   for fieldName, args in air.doId2do[botId].updates)

    assert not manager.startBotBuildingGroup(1)
    assert manager.handleSpeedChat(99, 2)
    assert not manager.botBuildingGroupState(1)['started']
    group['readyCheckRetryAt'] = time.time() - 0.01
    group['lastStartAt'] = time.time() - manager.START_COOLDOWN - 0.01
    assert not manager.startBotBuildingGroup(1)
    group['readyCheckUntil'] = time.time() - 0.01
    assert manager.startBotBuildingGroup(1)
    assert air.doId2do[99].updates, 'real player did not receive gather event'


def checkOrdinaryGroupUnaffected():
    unusedAir, manager = createManager(includeHuman=True)
    request = GroupFinderProtocol.encodeClientRequest({
        'action': 'create',
        'activity': 'Cog Building',
        'objective': '1 Story',
        'purpose': 'Questing',
        'gagTrack': 'Any Gag Track',
        'minLaff': 0,
        'allowAI': True,
    })
    assert manager.handleClientMessage(99, request)
    group = manager.groups[manager.avatarGroups[99]]
    assert group['members'] == [99]
    assert not group.get('botBuildingGroup')
    assert not manager.botBuildingGroupState(99)['exists']
    assert not manager.startBotBuildingGroup(99)
    assert not manager.cancelBotBuildingGroup(99)


def checkElevatorActivityHandoff():
    air, manager = createManager()
    groupId = manager.createBotBuildingGroup(1, numFloors=2)
    group = manager.groups[groupId]

    # Advance the clock logically rather than making this offline test wait ten
    # real minutes.  The resulting party is the all-AI fallback case.
    state = manager.botBuildingGroupState(1)
    recruit = manager._GroupFinderManagerAI__tryRecruitAI
    assert recruit(group, state['fallbackAt'], force=True) == 1
    assert len(group['members']) == 4
    helperIds = tuple(group['members'][1:])

    elevator = FakeElevator(7001, leaderId=1)
    air.doId2do[elevator.doId] = elevator

    # handleElevatorBoarded normally schedules a short delayed cleanup.  Keep
    # that observable, then invoke the cleanup directly so the preservation
    # behavior is deterministic in this no-task-loop regression test.
    module = sys.modules[GroupFinderManagerAI.__module__]
    fakeTaskMgr = FakeTaskManager()
    module.taskMgr = fakeTaskMgr
    boarded = manager.handleElevatorBoarded(elevator, 1)

    assert boarded == 3
    assert elevator.seats == list(group['members'])
    assert [botId for botId, unusedElevatorId
            in air.botManager.boardCalls] == list(helperIds)
    assert elevator.boardingShows == [
        (helperId, 1) for helperId in helperIds]
    for helperId in helperIds:
        brain = air.botManager.activeBots[helperId]
        assert brain.buildingBoardedCalls == [(1, elevator.doId)]
    assert len(fakeTaskMgr.scheduled) == 1

    disband = manager._GroupFinderManagerAI__disbandForActivity
    assert disband(groupId)
    assert groupId not in manager.groups
    for memberId in (1,) + helperIds:
        brain = air.botManager.activeBots[memberId]
        assert brain.detachCalls == [1]
        assert not brain.leaveCalls, (
            'boarded AI %s was force-released during activity handoff' %
            memberId)
        assert memberId not in manager.avatarGroups


def checkHumanElevatorActivityHandoff():
    air, manager = createManager(includeHuman=True)
    groupId = manager.createBotBuildingGroup(1, numFloors=2)
    group = manager.groups[groupId]
    request = GroupFinderProtocol.encodeClientRequest({
        'action': 'join',
        'groupId': groupId,
    })
    assert manager.handleClientMessage(99, request)

    assert not manager.startBotBuildingGroup(1)
    group['readyCheckUntil'] = time.time() - 0.01
    assert manager.startBotBuildingGroup(1)

    elevator = FakeElevator(7002, leaderId=1)
    air.doId2do[elevator.doId] = elevator
    module = sys.modules[GroupFinderManagerAI.__module__]
    module.taskMgr = FakeTaskManager()

    assert manager.handleElevatorBoarded(elevator, 1) == 3
    assert elevator.seats == list(group['members'])
    assert (99, 1) in elevator.boardingShows


def checkFactoryGroupPolicyAndHandoff():
    air, manager = createManager()
    for toon in air.doId2do.values():
        toon.maxHp = 60
        toon.hp = 60
    groupId = manager.createBotFactoryGroup(
        1, objective='Medium Route', gatherZone=11200,
        gatherPos=(62.74, -96.0, 0.0), gatherHeading=2.0)
    assert groupId
    group = manager.groups[groupId]
    assert group.get('botFactoryGroup')
    assert group['activity'] == 'Sellbot Factory'
    assert group['objective'] == 'Medium Route'
    assert len(group['members']) == 3
    state = manager.botFactoryGroupState(1)
    # The Cog HQ window is a tunable (bot-group-cog-hq-player-wait); what must
    # hold is that the listing reserves its player seat for a period a browsing
    # player could plausibly act on, not the old thirty seconds.
    playerWait = state['fallbackAt'] - state['playerWaitStartedAt']
    assert playerWait == manager.BOT_FACTORY_PLAYER_WAIT
    assert playerWait >= 120.0
    for helperId in group['members'][1:]:
        joinCall = air.botManager.activeBots[helperId].joinCalls[0]
        assert joinCall[1]['objective'] == 'Medium Route'

    recruit = manager._GroupFinderManagerAI__tryRecruitAI
    assert recruit(group, state['fallbackAt'], force=True) == 1
    assert not manager.startBotFactoryGroup(1)
    group['readyCheckUntil'] = time.time() - 0.01
    assert manager.startBotFactoryGroup(1)

    elevator = FakeElevator(7003, leaderId=1)
    air.doId2do[elevator.doId] = elevator
    module = sys.modules[GroupFinderManagerAI.__module__]
    module.taskMgr = FakeTaskManager()
    assert manager.handleElevatorBoarded(elevator, 1) == 3
    assert elevator.seats == list(group['members'])
    assert not air.botManager.boardCalls
    for helperId in group['members'][1:]:
        assert not air.botManager.activeBots[helperId].buildingBoardedCalls


def checkFactoryNewbieRequirement():
    air, manager = createManager()
    for toon in air.doId2do.values():
        toon.maxHp = 60
        toon.hp = 60
    air.doId2do[2].maxHp = 50
    air.doId2do[2].hp = 50

    groupId = manager.createBotFactoryGroup(
        1, objective='Long Route', newbieLaff=50)
    group = manager.groups[groupId]
    assert 2 in group['members'], (
        'newbie factory task did not recruit a qualifying teammate')
    state = manager.botFactoryGroupState(1)
    recruit = manager._GroupFinderManagerAI__tryRecruitAI
    assert recruit(group, state['fallbackAt'], force=True) == 1
    assert manager.botFactoryGroupState(1)['ready']


if __name__ == '__main__':
    checkFallbackPolicy()
    checkHumanReservedSeat()
    checkOrdinaryGroupUnaffected()
    checkElevatorActivityHandoff()
    checkHumanElevatorActivityHandoff()
    checkFactoryGroupPolicyAndHandoff()
    checkFactoryNewbieRequirement()
    print('All bot-led activity Group Finder checks passed.')
