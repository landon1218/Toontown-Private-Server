"""Offline checks for AI Mint, D.A. Office, and Country Club support."""

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import ClockObject, ConfigVariableBool
import builtins


class _Config(object):
    def GetBool(self, name, default=False):
        return bool(ConfigVariableBool(name, default).getValue())


class _SimBase(object):
    config = _Config()

    def destroy(self):
        pass


builtins.simbase = _SimBase()
builtins.base = _SimBase()
builtins.globalClock = ClockObject.getGlobalClock()
builtins.__dev__ = False
builtins.__execWarnings__ = False

from toontown.bots import BotFacilities
from toontown.coghq import MoleFieldBase
from toontown.groupfinder import GroupFinderGlobals
from toontown.suit import SuitDNA
from toontown.toonbase import ToontownGlobals


failures = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' %
          (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        failures.append(label)


class FakeAir(object):
    def __init__(self):
        self.sender = 0
        self.doId2do = {}

    def getAvatarIdFromSender(self):
        return self.sender


class FakeToon(object):
    def __init__(self, avId):
        self.doId = avId
        self.zoneId = 1

    def isDeleted(self):
        return False

    def getHp(self):
        return 100

    def getBattleId(self):
        return 0


class FakeLevelSpec(object):
    def getEntitySpec(self, unusedEntId):
        return {'pos': (0.0, 0.0, 0.0),
                'hpr': (0.0, 0.0, 0.0)}


class FakeRoom(object):
    def __init__(self, doId=7001):
        self.doId = doId
        self.levelSpec = FakeLevelSpec()
        self.entType2ids = {}

    def getEntityZoneId(self, unusedEntId):
        return 9001

    def getEntity(self, unusedEntId):
        return None


class FakeSwitch(object):
    def __init__(self, air, entId):
        self.air = air
        self.entId = entId
        self.avatarId = 0
        self.on = False
        self.exitedBy = 0

    def requestInteract(self):
        self.avatarId = self.air.getAvatarIdFromSender()
        self.on = True

    def requestExit(self):
        self.exitedBy = self.air.getAvatarIdFromSender()
        self.avatarId = 0

    def getIsOn(self):
        return self.on

    def isDeleted(self):
        return False


class FakeGrid(object):
    def checkPush(self, unusedEntId, side):
        return side == 1


class FakeCrate(object):
    def __init__(self, air):
        self.air = air
        self.entId = 22
        self.grid = FakeGrid()
        self.pushed = None

    def requestPush(self, side):
        self.pushed = (self.air.getAvatarIdFromSender(), side)


class FakeGolf(object):
    def __init__(self, air):
        self.air = air
        self.doId = 801
        self.entId = 31
        self.joinedToons = []
        self.assignments = {}
        self.boardData = [[(0, 0, 0)]]
        self.boardList = [[[], 0, 0, None]]
        self.allBoardsClear = False

    def requestJoin(self):
        avId = self.air.getAvatarIdFromSender()
        if avId not in self.joinedToons:
            self.joinedToons.append(avId)

    def checkForAssigned(self, avId):
        return self.assignments.get(avId)

    def requestBoard(self, solved):
        avId = self.air.getAvatarIdFromSender()
        if solved:
            self.assignments.pop(avId, None)
            self.allBoardsClear = True
        else:
            self.assignments[avId] = 0


class FakeMaze(object):
    def __init__(self, air):
        self.air = air
        self.entId = 41
        self.numSections = 1
        self.finishedList = []
        self.triggeredBy = 0

    def setClientTriggered(self):
        self.triggeredBy = self.air.getAvatarIdFromSender()

    def setFinishedMaze(self):
        self.finishedList.append(self.air.getAvatarIdFromSender())


class FakeMole(object):
    def __init__(self, air):
        self.air = air
        self.entId = 51
        self.gameStartTime = globalClock.getRealTime() - 20.0
        self.schedule = [(
            0.0, 0, 0.5, 3.0, 0.5, MoleFieldBase.HILL_BOMB)]
        self.numSquaresX = 1
        self.spacingX = 10.0
        self.spacingY = 10.0
        self.challengeDefeated = False
        self.hit = None

    def whackedMole(self, moleIndex, popupNum):
        self.hit = (
            self.air.getAvatarIdFromSender(), moleIndex, popupNum)
        self.challengeDefeated = True


def makeController():
    air = FakeAir()
    for avId in (101, 102):
        air.doId2do[avId] = FakeToon(avId)
    controller = BotFacilities.FacilityControllerAI.__new__(
        BotFacilities.FacilityControllerAI)
    controller.air = air
    controller.botIds = [101, 102]
    controller.switchUsers = {}
    controller.cratesPushed = set()
    controller.golfDue = {}
    controller.mazeStarted = {}
    controller.moleRuns = {}
    controller._FacilityControllerAI__moveToEntity = (
        lambda toon, room, entity, offset: None)
    controller._FacilityControllerAI__placeToon = (
        lambda toon, zoneId, pos, heading: None)
    return controller


def testMetadata():
    print('Facility route metadata')
    expected = {
        BotFacilities.CASHBOT_MINT: (
            ToontownGlobals.CashbotMintIntA,
            ToontownGlobals.CashbotMintIntB,
            ToontownGlobals.CashbotMintIntC),
        BotFacilities.LAWBOT_OFFICE: (
            ToontownGlobals.LawbotStageIntA,
            ToontownGlobals.LawbotStageIntB,
            ToontownGlobals.LawbotStageIntC,
            ToontownGlobals.LawbotStageIntD),
        BotFacilities.BOSSBOT_COUNTRY_CLUB: (
            ToontownGlobals.BossbotCountryClubIntA,
            ToontownGlobals.BossbotCountryClubIntB,
            ToontownGlobals.BossbotCountryClubIntC),
    }
    for activity, ids in expected.items():
        objectives = GroupFinderGlobals.objectivesFor(activity)
        mapped = tuple(BotFacilities.facilityIdFor(
            activity, objective) for objective in objectives)
        check('%s objectives select the real facility ids' % activity,
              mapped == ids, repr(mapped))

    class PromotionToon(object):
        def __init__(self, remaining):
            self.remaining = remaining

        def getCogParts(self):
            return []

        def getCogMerits(self):
            merits = [0] * len(SuitDNA.suitDepts)
            merits[SuitDNA.suitDepts.index('m')] = 1000 - self.remaining
            return merits

    oldComplete = BotFacilities.CogDisguiseGlobals.isSuitComplete
    oldTotal = BotFacilities.CogDisguiseGlobals.getTotalMerits
    try:
        BotFacilities.CogDisguiseGlobals.isSuitComplete = (
            lambda unusedParts, unusedDept: True)
        BotFacilities.CogDisguiseGlobals.getTotalMerits = (
            lambda unusedToon, unusedDept: 1000)
        choices = [BotFacilities.objectiveForToon(
            BotFacilities.CASHBOT_MINT, PromotionToon(remaining))
            for remaining in (
                ToontownGlobals.MintCogBuckRewards[
                    ToontownGlobals.CashbotMintIntA],
                ToontownGlobals.MintCogBuckRewards[
                    ToontownGlobals.CashbotMintIntA] + 1,
                ToontownGlobals.MintCogBuckRewards[
                    ToontownGlobals.CashbotMintIntB] + 1)]
    finally:
        BotFacilities.CogDisguiseGlobals.isSuitComplete = oldComplete
        BotFacilities.CogDisguiseGlobals.getTotalMerits = oldTotal
    check('Cashbot promotion need chooses Coin, Dollar, then Bullion',
          choices == ['Coin Mint', 'Dollar Mint', 'Bullion Mint'],
          repr(choices))

    sellbotDept = SuitDNA.suitDepts.index('s')

    class DisguiseToon(object):
        def __init__(self, sellbotParts):
            self.parts = [0] * len(SuitDNA.suitDepts)
            self.parts[sellbotDept] = sellbotParts

        def getCogParts(self):
            return self.parts

    noParts = BotFacilities.disguiseFacilitySpec(DisguiseToon(0))
    partial = BotFacilities.disguiseFacilitySpec(DisguiseToon(1))
    complete = BotFacilities.disguiseFacilitySpec(DisguiseToon(
        BotFacilities.CogDisguiseGlobals.PartsPerSuitBitmasks[
            sellbotDept]))
    check('Sellbot disguise collection starts only after its first part',
          noParts is None and partial is not None, repr(partial))
    check('partial Sellbot disguises require another real short Factory',
          partial is not None
          and partial['activity'] == BotFacilities.SELLBOT_FACTORY
          and partial['objective'] == 'Short Route'
          and partial['disguise'])
    check('Factory disguise work stops when the Sellbot suit is complete',
          complete is None)


def testPuzzleRequests():
    print('\nPuzzle participation protocols')
    controller = makeController()
    room = FakeRoom()

    switches = [
        FakeSwitch(controller.air, 11),
        FakeSwitch(controller.air, 12)]
    ready = controller._FacilityControllerAI__pressSwitches(
        room, switches)
    check('different AI Toons own simultaneous D.A. Office buttons',
          ready and [switch.avatarId for switch in switches] ==
          controller.botIds,
          repr([switch.avatarId for switch in switches]))
    controller._FacilityControllerAI__releaseSwitches()
    check('button owners send the matching requestExit',
          [switch.exitedBy for switch in switches] ==
          controller.botIds)

    crate = FakeCrate(controller.air)
    ready = controller._FacilityControllerAI__pushCrates(
        room, [crate])
    check('a Mint crate uses a validated requestPush from an AI Toon',
          ready and crate.pushed == (101, 1), repr(crate.pushed))

    golf = FakeGolf(controller.air)
    controller._FacilityControllerAI__playGolf(room, golf)
    controller.golfDue[(golf.doId, 101)] = 0.0
    controller.golfDue[(golf.doId, 102)] = 0.0
    ready = controller._FacilityControllerAI__playGolf(room, golf)
    check('Country Club AI joins and solves a real golf board request',
          ready and golf.joinedToons == [101, 102],
          repr(golf.joinedToons))

    maze = FakeMaze(controller.air)
    controller._FacilityControllerAI__runMaze(room, maze)
    controller.mazeStarted[(room.doId, maze.entId)] = (
        globalClock.getFrameTime() - 100.0)
    ready = controller._FacilityControllerAI__runMaze(room, maze)
    check('each AI Toon reports its own real maze completion',
          ready and maze.finishedList == [101, 102],
          repr(maze.finishedList))

    mole = FakeMole(controller.air)
    controller.moleRuns[(room.doId, mole.entId)] = {
        'start': mole.gameStartTime,
        'cursor': 0,
        'popups': {},
        'hits': 0,
    }
    ready = controller._FacilityControllerAI__playMoles(room, mole)
    check('an AI Toon whacks a scheduled Country Club Cog mole',
          ready and mole.hit == (101, 0, 1), repr(mole.hit))


def main():
    testMetadata()
    testPuzzleRequests()
    print('\n%s' % ('All checks passed.' if not failures
                    else '%s check(s) failed.' % len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
