"""Offline checks for AI Toon Sellbot VP participation."""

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

from toontown.bots import BotBosses
from toontown.bots import BotBrain
from toontown.groupfinder import GroupFinderGlobals
from toontown.groupfinder import GroupFinderManagerAI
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
    def __init__(self, avId, air):
        self.doId = avId
        self.air = air
        self.zoneId = 11100
        self.parentId = 1
        self.numPies = 0
        self.updates = []
        self.pos = (0.0, 0.0, 0.0)
        self.anim = ''

    def isDeleted(self):
        return False

    def getHp(self):
        return 100

    def getBattleId(self):
        return 0

    def setPosHpr(self, x, y, z, unusedH, unusedP, unusedR):
        self.pos = (x, y, z)

    def b_setLocation(self, parentId, zoneId):
        self.parentId = parentId
        self.zoneId = zoneId

    def b_clearSmoothing(self):
        pass

    def sendCurrentPosition(self):
        pass

    def b_setAnimState(self, anim, unusedRate):
        self.anim = anim

    def sendUpdate(self, field, args):
        self.updates.append((field, list(args)))


class FakeLog(object):
    def info(self, *unusedArgs):
        pass


class FakeBarrierObject(object):
    def __init__(self, air):
        self.air = air
        self.pending = [101, 999]
        self.ready = []

    def getBarrierData(self):
        return [(7, 'VP movie', list(self.pending))]

    def setBarrierReady(self, context):
        avId = self.air.getAvatarIdFromSender()
        self.ready.append((avId, context))
        if avId in self.pending:
            self.pending.remove(avId)


class FakeBoss(object):
    def __init__(self, air):
        self.air = air
        self.doId = 7000
        self.zoneId = 9000
        self.involvedToons = [101, 102, 999]
        self.looseToons = []
        self.attackCode = ToontownGlobals.BossCogNoAttack
        self.bossMaxDamage = 100
        self.damage = 0
        self.insideHits = []
        self.bodyHits = []
        self.finalHits = []
        self.cageTouches = []

    def getBossDamage(self):
        return self.damage

    def touchCage(self):
        avId = self.air.getAvatarIdFromSender()
        self.cageTouches.append(avId)
        self.air.doId2do[avId].numPies = ToontownGlobals.FullPies

    def hitBossInsides(self):
        avId = self.air.getAvatarIdFromSender()
        self.insideHits.append(avId)
        self.attackCode = ToontownGlobals.BossCogDizzyNow

    def hitBoss(self, damage):
        avId = self.air.getAvatarIdFromSender()
        self.bodyHits.append((avId, damage))
        self.damage += damage

    def finalPieSplat(self):
        self.finalHits.append(self.air.getAvatarIdFromSender())


def makeController():
    air = FakeAir()
    for avId in (101, 102):
        air.doId2do[avId] = FakeToon(avId, air)
    boss = FakeBoss(air)
    controller = BotBosses.SellbotVPControllerAI(boss)
    controller.botIds = [101, 102]
    controller.humanIds = [999]
    return controller, boss, air


def land(controller):
    controller.pendingPie['due'] = 0.0
    controller._SellbotVPControllerAI__landPendingPie()
    controller.nextPieAt = 0.0


def testMetadata():
    print('Sellbot VP activity metadata')
    zoneId, unusedGather = BotBosses.exteriorFor('VP')
    check('VP groups gather in the real Sellbot lobby',
          zoneId == ToontownGlobals.SellbotLobby, repr(zoneId))
    check('Group Finder advertises the canonical VP objective',
          BotBosses.SELLBOT_VP in
          GroupFinderGlobals.objectivesFor(BotBosses.COG_BOSS))

    class PromotionToon(object):
        def getCogParts(self):
            parts = [0] * len(SuitDNA.suitDepts)
            parts[SuitDNA.suitDepts.index('s')] = (
                BotBosses.CogDisguiseGlobals.PartsPerSuitBitmasks[
                    SuitDNA.suitDepts.index('s')])
            return parts

        def readyForPromotion(self, deptIndex):
            return deptIndex == SuitDNA.suitDepts.index('s')

    spec = BotBosses.promotionBossSpec(PromotionToon())
    check('a Toon ready for a Sellbot promotion selects a VP run',
          spec is not None
          and spec['activity'] == BotBosses.COG_BOSS
          and spec['objective'] == BotBosses.SELLBOT_VP,
          repr(spec))
    eligible = (
        GroupFinderManagerAI.GroupFinderManagerAI.
        _GroupFinderManagerAI__toonCanEnterBoss(
            {'activity': 'Cog Boss', 'objective': 'VP'},
            PromotionToon()))
    check('full-AI VP groups recruit only elevator-eligible helpers',
          eligible)

    class IneligibleToon(object):
        def getCogParts(self):
            return [0] * len(SuitDNA.suitDepts)

        def readyForPromotion(self, unusedDeptIndex):
            return False

    ineligible = (
        GroupFinderManagerAI.GroupFinderManagerAI.
        _GroupFinderManagerAI__toonCanEnterBoss(
            {'activity': 'Cog Boss', 'objective': 'VP'},
            IneligibleToon()))
    check('a helper that the VP elevator would reject is not recruited',
          not ineligible)

    class MeritsWithoutSuitToon(object):
        def getCogParts(self):
            return [0] * len(SuitDNA.suitDepts)

        def readyForPromotion(self, unusedDeptIndex):
            return True

    missingSuit = MeritsWithoutSuitToon()
    check('promotion merits cannot bypass the Sellbot disguise gate',
          not BotBosses.toonCanEnterVP(missingSuit)
          and BotBosses.promotionBossSpec(missingSuit) is None
          and not (
              GroupFinderManagerAI.GroupFinderManagerAI.
              _GroupFinderManagerAI__toonCanEnterBoss(
                  {'activity': 'Cog Boss', 'objective': 'VP'},
                  missingSuit)))

    oldMax = BotBosses.CogDisguiseGlobals.isMaxCogSuit
    oldV2Eligible = (
        BotBosses.CogDisguiseGlobals.isEligibleForV2Promotion)
    oldCanAdvance = (
        BotBosses.CogDisguiseGlobals.canAdvanceCosmeticCogSuitLevel)
    try:
        BotBosses.CogDisguiseGlobals.isMaxCogSuit = (
            lambda unusedToon, unusedDept: True)
        BotBosses.CogDisguiseGlobals.isEligibleForV2Promotion = (
            lambda unusedToon, unusedDept: False)
        BotBosses.CogDisguiseGlobals.canAdvanceCosmeticCogSuitLevel = (
            lambda unusedToon, unusedDept: False)
        maxedSpec = BotBosses.promotionBossSpec(PromotionToon())
    finally:
        BotBosses.CogDisguiseGlobals.isMaxCogSuit = oldMax
        BotBosses.CogDisguiseGlobals.isEligibleForV2Promotion = (
            oldV2Eligible)
        BotBosses.CogDisguiseGlobals.canAdvanceCosmeticCogSuitLevel = (
            oldCanAdvance)
    check('a fully maxed Sellbot suit does not grind empty VP promotions',
          maxedSpec is None)


def testPlanning():
    print('\nVP group and elevator planning')

    class PlanningToon(FakeToon):
        def __init__(self, avId, air):
            FakeToon.__init__(self, avId, air)
            self.quests = []

        def getName(self):
            return 'VP Planner'

        def getMaxHp(self):
            return 100

        def b_setHp(self, unusedHp):
            pass

        def getCogParts(self):
            parts = [0] * len(SuitDNA.suitDepts)
            deptIndex = SuitDNA.suitDepts.index('s')
            parts[deptIndex] = (
                BotBosses.CogDisguiseGlobals.PartsPerSuitBitmasks[
                    deptIndex])
            return parts

        def readyForPromotion(self, deptIndex):
            return deptIndex == SuitDNA.suitDepts.index('s')

    class Elevator(object):
        pass

    class Manager(object):
        wantBosses = True
        wantFactories = False

        def __init__(self):
            self.request = None
            self.elevator = Elevator()

        def findCogFacilityElevator(
                self, activity, objective, facilityId):
            self.request = (activity, objective, facilityId)
            return self.elevator

    air = FakeAir()
    manager = Manager()
    brain = BotBrain.BotBrain.__new__(BotBrain.BotBrain)
    brain.manager = manager
    brain.toon = PlanningToon(501, air)
    brain.state = 'idle'
    brain.walker = None
    brain.log = FakeLog()
    brain._BotBrain__clearHelpConversation = lambda: None
    brain._BotBrain__clearRoute = lambda: None
    planned = brain._BotBrain__tryPlanFactory()
    check('an eligible AI Toon plans the live VP elevator',
          planned and manager.request == (
              BotBosses.COG_BOSS, BotBosses.SELLBOT_VP, 0),
          repr(manager.request))
    check('VP planning enters the shared public group assembly state',
          brain.state == 'factory'
          and brain.factoryActivity == BotBosses.COG_BOSS
          and brain.factoryRoute == BotBosses.SELLBOT_VP)


def testBattleMovieBarrier():
    print('\nBoss battle phase participation')
    controller, unusedBoss, air = makeController()
    barrier = FakeBarrierObject(air)
    controller._SellbotVPControllerAI__acknowledgeBarriers(barrier)
    check('AI Toons acknowledge the stock VP movie barrier',
          barrier.ready == [(101, 7)], repr(barrier.ready))
    check('a real player remains authoritative for their own barrier response',
          barrier.pending == [999], repr(barrier.pending))


def testPieRound():
    print('\nVP pie phase participation')
    controller, boss, air = makeController()

    controller._SellbotVPControllerAI__runPieRound()
    check('each AI Toon touches the real cage to receive pies',
          boss.cageTouches == [101, 102]
          and all(air.doId2do[avId].numPies ==
                  ToontownGlobals.FullPies for avId in (101, 102)),
          repr(boss.cageTouches))
    land(controller)
    check('the first AI pie hits the VP undercarriage and stuns him',
          boss.insideHits == [101]
          and boss.attackCode == ToontownGlobals.BossCogDizzyNow,
          repr(boss.insideHits))

    controller._SellbotVPControllerAI__runPieRound()
    land(controller)
    check('the next AI pie hits the stunned VP upper body for knockback',
          boss.bodyHits == [(102, 1)] and boss.damage == 1,
          repr(boss.bodyHits))

    visible = []
    for avId in (101, 102):
        visible.extend(field for field, unusedArgs
                       in air.doId2do[avId].updates)
    check('mixed groups see both the AI pie toss and splat broadcasts',
          'tossPie' in visible and 'pieSplat' in visible,
          repr(visible))

    controller.nearVictoryAt = (
        globalClock.getFrameTime() -
        controller.FINAL_PIE_DELAY - 1.0)
    controller._SellbotVPControllerAI__runFinalPie()
    land(controller)
    check('an AI Toon throws the authoritative final upper-body pie',
          len(boss.finalHits) == 1
          and boss.finalHits[0] in (101, 102),
          repr(boss.finalHits))


def main():
    testMetadata()
    testPlanning()
    testBattleMovieBarrier()
    testPieRound()
    print('\n%s' % ('All checks passed.' if not failures
                    else '%s check(s) failed.' % len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
