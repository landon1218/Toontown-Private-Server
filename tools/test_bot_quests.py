"""Offline regression checks for real AI-Toon questing and task SpeedChat.

Run with the game's Panda Python; this starts no server or district::

    python tools/test_bot_quests.py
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
builtins.globalClock = ClockObject.getGlobalClock()

from toontown.bots import BotBrain
from toontown.bots import BotBosses
from toontown.bots import BotFacilities
from toontown.bots import BotManagerAI
from toontown.bots import BotPersonality
from toontown.bots import BotQuests
from toontown.quest import ForFunTaskRewards
from toontown.quest import Quests
from toontown.toon import NPCToons
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals


FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' %
          (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


class FixedRandom(object):
    def random(self):
        return 0.5

    def choice(self, values):
        return values[0]


class FakeToon(object):
    def __init__(self, quests=None, doId=100000321,
                 rewardTier=None, questHistory=None, rewardHistory=None,
                 trackProgress=None):
        self.doId = doId
        self.zoneId = 2000
        self.quests = list(quests or [])
        self.updates = []
        self.rewardTier = (BotQuests.STORY_START_TIER if rewardTier is None
                           else rewardTier)
        self.questHistory = list(questHistory or [])
        self.rewardHistory = list(rewardHistory or [])
        self.trackProgress = list(
            trackProgress if trackProgress is not None else [3, 0])

    def getName(self):
        return 'Questy Toon'

    def getRewardTier(self):
        return self.rewardTier

    def getQuestHistory(self):
        return list(self.questHistory)

    def getRewardHistory(self):
        return (self.rewardTier, list(self.rewardHistory))

    def getTrackProgress(self):
        return list(self.trackProgress)

    def getTrackAccess(self):
        access = [0] * ToontownBattleGlobals.NUM_GAG_TRACKS
        access[ToontownBattleGlobals.THROW_TRACK] = 1
        access[ToontownBattleGlobals.SQUIRT_TRACK] = 1
        return access

    def sendUpdate(self, field, args):
        self.updates.append((field, list(args)))

    def b_setQuests(self, quests):
        self.quests = [list(questDesc) for questDesc in quests]


class NullLog(object):
    def debug(self, *args):
        pass

    def info(self, *args):
        pass

    def warning(self, *args):
        pass


class FakeExperience(object):
    def __init__(self):
        self.zeroed = False

    def zeroOutExp(self):
        self.zeroed = True

    def makeNetString(self):
        return 'zero-experience'


class FakeInventory(object):
    def __init__(self):
        self.items = {}
        self.zeroed = False

    def zeroInv(self, killUber=0):
        self.items = {}
        self.zeroed = bool(killUber)

    def setItem(self, track, level, count):
        self.items[(track, level)] = count

    def makeNetString(self):
        return 'starter-inventory'


class FreshResetToon(object):
    def __init__(self):
        self.doId = 123456
        self.experience = FakeExperience()
        self.inventory = FakeInventory()
        self.fields = {}
        self.updates = []
        self.zonesVisited = []
        self.lastHood = 0
        self.defaultZone = 0

    def __getattr__(self, name):
        if name.startswith('b_set'):
            def setter(*args):
                self.fields[name] = args
            return setter
        raise AttributeError(name)

    def getName(self):
        return 'Fresh Reset Toon'

    def getCogStatus(self):
        return [1] * 40

    def setZonesVisited(self, zones):
        self.zonesVisited = list(zones)

    def setLastHood(self, hood):
        self.lastHood = hood

    def setDefaultZone(self, zone):
        self.defaultZone = zone

    def sendUpdate(self, field, args):
        self.updates.append((field, list(args)))


def findQuest(classNames, requireLocal=True, requireSpeedChat=True,
              requireActionable=False):
    for questId in sorted(Quests.QuestDict):
        try:
            quest = Quests.getQuest(questId)
            if quest is None or quest.__class__.__name__ not in classNames:
                continue
            if requireLocal:
                location = quest.getLocation()
                if location not in (
                        Quests.Anywhere, 2000, 2100, 2200, 2300):
                    continue
            if (requireSpeedChat
                    and not quest.getSCStrings(Quests.ToonHQ, 0)):
                continue
            if (requireActionable
                    and BotQuests.scoreQuestChoice(
                        FakeToon(), [questId, 100, Quests.ToonHQ],
                        2000, {'hq': {'kind': 'hq'}}) <= 0):
                continue
            return questId, quest
        except Exception:
            continue
    raise AssertionError('No suitable quest in %r' % (classNames,))


COG_ID, COG_QUEST = findQuest({
    'CogQuest', 'CogTrackQuest', 'CogLevelQuest',
}, requireActionable=True)
VISIT_ID, VISIT_QUEST = findQuest(
    {'VisitQuest'}, requireLocal=False, requireSpeedChat=False)
DEFERRED_ID, DEFERRED_QUEST = findQuest(
    {'CFOQuest', 'CogPartQuest'},
    requireLocal=False, requireSpeedChat=False)
BUILDING_ID, BUILDING_QUEST = findQuest(
    {'BuildingQuest'}, requireLocal=False, requireSpeedChat=False)
SELLBOT_FACTORY_ID, SELLBOT_FACTORY_QUEST = next(
    (questId, Quests.getQuest(questId))
    for questId in sorted(Quests.QuestDict)
    if Quests.getQuest(questId) is not None
    and Quests.getQuest(questId).__class__.__name__ == 'FactoryQuest'
    and Quests.getQuest(questId).getLocation() ==
    ToontownGlobals.SellbotHQ)
SELLBOT_FACTORY_NEWBIE_ID, SELLBOT_FACTORY_NEWBIE_QUEST = next(
    (questId, Quests.getQuest(questId))
    for questId in sorted(Quests.QuestDict)
    if Quests.getQuest(questId) is not None
    and Quests.getQuest(questId).__class__.__name__ ==
    'FactoryNewbieQuest'
    and Quests.getQuest(questId).getLocation() ==
    ToontownGlobals.SellbotHQ)
SELLBOT_FOREMAN_ID, SELLBOT_FOREMAN_QUEST = next(
    (questId, Quests.getQuest(questId))
    for questId in sorted(Quests.QuestDict)
    if Quests.getQuest(questId) is not None
    and Quests.getQuest(questId).__class__.__name__ == 'ForemanQuest'
    and Quests.getQuest(questId).getLocation() ==
    ToontownGlobals.SellbotHQ)
CASHBOT_MINT_ID, CASHBOT_MINT_QUEST = next(
    (questId, Quests.getQuest(questId))
    for questId in sorted(Quests.QuestDict)
    if Quests.getQuest(questId) is not None
    and Quests.getQuest(questId).__class__.__name__ == 'MintQuest'
    and Quests.getQuest(questId).getLocation() in (
        ToontownGlobals.CashbotHQ,
        ToontownGlobals.CashbotMintIntA,
        ToontownGlobals.CashbotMintIntB,
        ToontownGlobals.CashbotMintIntC))
SELLBOT_VP_ID, SELLBOT_VP_QUEST = next(
    (questId, Quests.getQuest(questId))
    for questId in sorted(Quests.QuestDict)
    if Quests.getQuest(questId) is not None
    and Quests.getQuest(questId).__class__.__name__ == 'VPQuest'
    and Quests.getQuest(questId).getLocation() ==
    ToontownGlobals.SellbotHQ)
NAMED_NPC_ID = next(
    npcId for npcId, npcDesc in sorted(NPCToons.NPCToonDict.items())
    if npcDesc[0] > 0 and npcDesc[5] != NPCToons.NPC_HQ
    and NPCToons.getNPCName(npcId) is not None)
TTC_TASK_NPC_ID = next(
    npcId for npcId, npcDesc in sorted(NPCToons.NPCToonDict.items())
    if npcDesc[0] > 0
    and npcDesc[5] in (NPCToons.NPC_REGULAR,
                       NPCToons.NPC_SPECIALQUESTGIVER,
                       NPCToons.NPC_FLIPPYTOONHALL)
    and BotQuests.npcBuildingSpec(npcId, 2000) is not None
    and BotQuests.npcBuildingSpec(npcId, 2000)['street'])


def descriptor(questId, rewardId=100, progress=0, toNpcId=Quests.ToonHQ):
    return [questId, Quests.ToonHQ, toNpcId, rewardId, progress]


def decodePayload(payload):
    """Headless equivalent of TTSCToontaskTerminal's four-line decoder."""
    taskId, toNpcId, progress, msgIndex = payload
    quest = Quests.getQuest(taskId)
    if quest is None or NPCToons.getNPCName(toNpcId) is None:
        return None
    messages = quest.getSCStrings(toNpcId, progress)
    if not isinstance(messages, list):
        messages = [messages]
    return messages[msgIndex] if 0 <= msgIndex < len(messages) else None


def testChoicePolicy():
    print('\nOfficer choice policy')
    pois = {'hq': {'kind': 'hq'}}
    check('TTC bots start at a real three-choice quest tier',
          Quests.getNumChoices(BotQuests.HOOD_TIERS[2000]) == 3,
          'tier %s' % BotQuests.HOOD_TIERS[2000])
    main = [COG_ID, 100, Quests.ToonHQ]
    forFun = [COG_ID, ForFunTaskRewards.RESTOCK_ALL_REWARD_ID,
              Quests.ToonHQ]

    chosen = BotQuests.chooseQuest(
        FakeToon(), [forFun, main], 2000, pois, FixedRandom())
    check('an empty task book prefers a real storyline offer', chosen == main)

    toon = FakeToon([descriptor(COG_ID)])
    chosen = BotQuests.chooseQuest(
        toon, [main, forFun], 2000, pois, FixedRandom())
    check('a bot with a storyline task prefers a For Fun offer',
          chosen == forFun)

    # For Fun work is drawn from the same finite per-tier pool the storyline's
    # gag-training frames come from.  Once the pool is down to what the tier
    # still owes, another For Fun task would strand the bot on that tier.
    drained = FakeToon(
        [descriptor(COG_ID)],
        questHistory=list(Quests.Tier2Reward2QuestsDict.get(
            BotQuests.STORY_START_TIER, {}).get(Quests.Any, ())))
    check('a drained tier filler pool has no headroom left',
          BotQuests.fillerPoolHeadroom(drained) <= 0,
          repr(BotQuests.fillerPoolHeadroom(drained)))
    check('a bot with a storyline task declines For Fun on a drained pool',
          BotQuests.chooseQuest(
              drained, [main, forFun], 2000, pois, FixedRandom()) == main)
    check('an unknown Toon is not held back by the filler-pool rule',
          BotQuests.fillerPoolHeadroom(object()) is None)

    ticket = [COG_ID, 1000, Quests.ToonHQ]
    check('a clothing-ticket reward is never accepted',
          BotQuests.scoreQuestChoice(FakeToon(), ticket, 2000, pois) == 0,
          'QuestManagerAI.completeQuest cannot clear one at an HQ officer')

    unreachable = [COG_ID, 100, Quests.ToonTailor]
    check('an unreachable turn-in is rejected',
          BotQuests.scoreQuestChoice(
              FakeToon(), unreachable, 2000, pois) == 0)
    check('all-unreachable offers are declined for an officer reroll',
          BotQuests.chooseQuest(
              FakeToon(), [unreachable], 2000, pois,
              FixedRandom()) is None)
    check('a Cog task with an unreachable forced delivery is rejected',
          BotQuests.scoreQuestChoice(
              FakeToon(), [2020, 100, Quests.ToonHQ], 1000, pois) == 0)


def testStoryLifecycle():
    print('\nTTC-to-DDL story lifecycle')
    expected = (
        (BotQuests.STORY_START_TIER, 2000),
        (Quests.DD_TIER, 1000),
        (Quests.DG_TIER, 5000),
        (Quests.MM_TIER, 4000),
        (Quests.BR_TIER, 3000),
        (Quests.DL_TIER, 9000),
        (BotQuests.STORY_END_TIER, 9000),
    )
    check('reward tiers map to their story playgrounds',
          all(BotQuests.hoodForRewardTier(tier) == hood
              for tier, hood in expected), repr(expected))
    check('DDL final tier has not recycled before it is completed',
          not BotQuests.storyCycleFinished(BotQuests.STORY_END_TIER))
    check('the next tier starts a new story cycle',
          BotQuests.storyCycleFinished(BotQuests.STORY_END_TIER + 1))
    paces = [BotPersonality.profileFor(100000000 + avId)['taskPace']
             for avId in range(128)]
    check('the cast contains deliberately slow and fast task workers',
          min(paces) <= 0.74 and max(paces) >= 1.32,
          'range %.2f..%.2f' % (min(paces), max(paces)))
    check('task pace is stable across district restarts',
          BotPersonality.profileFor(100000042)['taskPace']
          == BotPersonality.profileFor(100000042)['taskPace'])


def testFreshTtcReset():
    print('\nFresh TTC gameplay reset')
    toon = FreshResetToon()
    BotQuests.resetToFreshTtc(toon)
    check('fresh reset restores exactly 16 laff',
          toon.fields['b_setMaxHp'] == (16,)
          and toon.fields['b_setHp'] == (16,))
    check('fresh reset starts with an empty tier-2 task book',
          toon.fields['b_setQuests'] == ([],)
          and toon.fields['b_setRewardHistory']
          == (BotQuests.STORY_START_TIER, []))
    trackAccess = toon.fields['b_setTrackAccess'][0]
    check('only starter Throw and Squirt tracks are available',
          sum(trackAccess) == 2 and trackAccess[4] == 1
          and trackAccess[5] == 1, repr(trackAccess))
    check('starter pouch contains ten cupcakes and ten flowers',
          toon.inventory.items == {(4, 0): 10, (5, 0): 10},
          repr(toon.inventory.items))
    check('fresh reset removes old hood and teleport progression',
          toon.fields['b_setHoodsVisited'] == ([2000],)
          and toon.fields['b_setTeleportAccess'] == ([],)
          and toon.zonesVisited == [2000]
          and toon.lastHood == 2000 and toon.defaultZone == 2000)
    check('identity and cosmetic fields are not touched',
          not any(name in toon.fields for name in (
              'b_setName', 'b_setDNAString', 'b_setHat',
              'b_setGlasses', 'b_setBackpack', 'b_setShoes')))


def _cohortManager(toon, brain, cohortZone):
    """A BotManagerAI with just enough state for the progression path."""
    manager = BotManagerAI.BotManagerAI.__new__(BotManagerAI.BotManagerAI)
    manager.air = type('Air', (), {'doId2do': {toon.doId: toon}})()
    manager.log = NullLog()
    manager.zoneId = 2000
    # The population weights cohortZoneFor validates a stored cohort against.
    manager.zoneConfigs = {
        '2000': {'nodes': [1], 'population': 0.2},
        '1000': {'nodes': [1], 'population': 0.2},
        '4000': {'nodes': [1], 'population': 0.1},
        '5000': {'nodes': [1], 'population': 0.5},
    }
    manager.wantSellbotArc = False
    manager.wantFactories = False
    manager.wantBosses = False
    manager.sellbotVpRuns = 3
    manager.sellbotArcThreshold = 0.7
    manager.roster = [{
        'avId': toon.doId,
        'name': toon.getName(),
        'homeZone': cohortZone,
        'cohortZone': cohortZone,
        'storyCycleVersion': BotManagerAI.STORY_CYCLE_VERSION,
    }]
    manager.activeBots = {toon.doId: brain}
    manager._BotManagerAI__saveRoster = lambda: None
    return manager


def testManagerCohortPlayground():
    print('\nCohort playground progression')
    toon = FakeToon([descriptor(COG_ID)], doId=7654321)
    brain = type('Brain', (), {})()
    brain.destinations = []
    brain.homeZone = 1000
    brain.requestProgressHomeZone = brain.destinations.append
    brain.refreshTaskPoi = lambda: None
    manager = _cohortManager(toon, brain, 1000)

    # A tier inside the bot's own playground is bookkeeping, not a move.
    kept = manager.handleBotRewardTierChanged(toon, Quests.DD_TIER + 1)
    check('a mid-playground tier keeps the bot where it lives',
          kept and manager.roster[0]['homeZone'] == 1000)
    check('a mid-playground tier does not teleport the bot',
          brain.destinations == [], repr(brain.destinations))

    check('the last Donald\'s Dock tier ends that storyline',
          manager.shouldRecycleBotAfterRewardTier(Quests.DG_TIER - 1, toon))
    check('an earlier Donald\'s Dock tier does not',
          not manager.shouldRecycleBotAfterRewardTier(Quests.DD_TIER, toon))
    check('another playground\'s last tier does not end this bot\'s story',
          not manager.shouldRecycleBotAfterRewardTier(Quests.MM_TIER - 1, toon))

    oldReset = BotQuests.resetToFreshHood
    resets = []
    try:
        BotQuests.resetToFreshHood = (
            lambda target, hood, log=None: resets.append((target.doId, hood)))
        recycled = manager.completeBotStoryCycle(toon)
    finally:
        BotQuests.resetToFreshHood = oldReset
    check('finishing the line restarts the same playground, not TTC',
          recycled and resets == [(toon.doId, 1000)]
          and manager.roster[0]['homeZone'] == 1000, repr(resets))
    check('a restart in place needs no teleport',
          brain.destinations == [], repr(brain.destinations))
    check('the storyline cycle counter advances',
          manager.roster[0].get('storyCycles') == 1)


def testManagerSellbotArcHold():
    print('\nSellbot HQ arc holds the Daisy Gardens task tier')
    toon = FakeToon([descriptor(COG_ID)], doId=7654322)
    brain = type('Brain', (), {})()
    brain.homeZone = 5000
    brain.destinations = []
    brain.requestProgressHomeZone = brain.destinations.append
    brain.refreshTaskPoi = lambda: None
    manager = _cohortManager(toon, brain, 5000)

    lastTier = Quests.MM_TIER - 1
    check('with the arc off, a finished Daisy Gardens line recycles at once',
          manager.shouldRecycleBotAfterRewardTier(lastTier, toon)
          and not manager.shouldHoldBotRewardTier(toon, lastTier))

    manager.wantSellbotArc = True
    manager.wantFactories = True
    manager.wantBosses = True
    manager.shouldHoldStorylineForArc = lambda target: True
    check('unfinished Sellbot HQ work freezes the task tier',
          manager.shouldHoldBotRewardTier(toon, lastTier))

    manager.shouldHoldStorylineForArc = lambda target: False
    check('a finished arc releases the tier again',
          not manager.shouldHoldBotRewardTier(toon, lastTier)
          and manager.shouldRecycleBotAfterRewardTier(lastTier, toon))

    manager.roster[0]['sbhqGrinder'] = True
    check('a Sellbot HQ grinder never finishes its arc',
          manager.sellbotArcVpTarget(manager.roster[0]) == 0)
    manager.roster[0]['sbhqGrinder'] = False
    check('an ordinary Daisy Gardens bot owes the configured VP runs',
          manager.sellbotArcVpTarget(manager.roster[0]) == 3)


def testDeferredFacilityTasks():
    print('\nDeferred facility and boss objectives')
    toon = FakeToon([descriptor(DEFERRED_ID)])
    check('an exact facility/boss class is accepted for silent completion',
          BotQuests.questIsSilentlySkipped(DEFERRED_ID),
          DEFERRED_QUEST.__class__.__name__)
    check('ordinary Cog-building tasks are never silently skipped',
          not BotQuests.questIsSilentlySkipped(BUILDING_ID),
          BUILDING_QUEST.__class__.__name__)
    changed = BotQuests.completeSilentlySkippedTasks(toon)
    check('the deferred objective counter is completed once',
          changed == 1 and toon.quests[0][4] == 1000,
          repr(toon.quests))
    check('the completed task remains ready for its real NPC turn-in',
          BotQuests.taskReadyToTurnIn(toon))
    check('rechecking a completed deferred task is idempotent',
          BotQuests.completeSilentlySkippedTasks(toon) == 0)

    sellbotToon = FakeToon([descriptor(SELLBOT_FACTORY_ID)])
    check('Sellbot Factory tasks are no longer silently skipped',
          not BotQuests.questIsSilentlySkipped(SELLBOT_FACTORY_ID))
    check('a Sellbot Factory task produces a real facility activity spec',
          BotQuests.factoryTaskSpec(sellbotToon) == {
              'questId': SELLBOT_FACTORY_ID,
              'complete': False,
              'progress': 0,
              'count': SELLBOT_FACTORY_QUEST.getNumFactories(),
              'location': ToontownGlobals.SellbotHQ,
              'kind': 'factory',
              'needsNewbie': False,
              'newbieLevel': 0,
          })
    check('silent completion leaves the Sellbot counter untouched',
          BotQuests.completeSilentlySkippedTasks(sellbotToon) == 0
          and sellbotToon.quests[0][4] == 0)
    newbieSpec = BotQuests.factoryTaskSpec(FakeToon([
        descriptor(SELLBOT_FACTORY_NEWBIE_ID)]))
    check('newbie Factory tasks preserve their real teammate requirement',
          newbieSpec['needsNewbie'] and
          newbieSpec['newbieLevel'] ==
          SELLBOT_FACTORY_NEWBIE_QUEST.getNewbieLevel())
    foremanSpec = BotQuests.factoryTaskSpec(
        FakeToon([descriptor(SELLBOT_FOREMAN_ID)]))
    check('Sellbot Foreman tasks use the same real factory activity',
          foremanSpec is not None
          and foremanSpec['kind'] == 'foreman'
          and foremanSpec['count'] ==
          SELLBOT_FOREMAN_QUEST.getNumCogs())

    mintToon = FakeToon([descriptor(CASHBOT_MINT_ID)])
    check('Cashbot Mint tasks are no longer silently skipped',
          not BotQuests.questIsSilentlySkipped(CASHBOT_MINT_ID))
    mintSpec = BotQuests.facilityTaskSpec(mintToon)
    check('a Cashbot Mint task produces a real facility activity spec',
          mintSpec is not None
          and mintSpec['activity'] == BotFacilities.CASHBOT_MINT
          and mintSpec['facilityId'] in (
              ToontownGlobals.CashbotMintIntA,
              ToontownGlobals.CashbotMintIntB,
              ToontownGlobals.CashbotMintIntC),
          repr(mintSpec))
    check('silent completion leaves the Mint counter untouched',
          BotQuests.completeSilentlySkippedTasks(mintToon) == 0
          and mintToon.quests[0][4] == 0)

    vpToon = FakeToon([descriptor(SELLBOT_VP_ID)])
    check('Sellbot VP tasks are no longer silently skipped',
          not BotQuests.questIsSilentlySkipped(SELLBOT_VP_ID))
    vpSpec = BotQuests.bossTaskSpec(vpToon)
    check('a Sellbot VP task produces a real Cog Boss activity spec',
          vpSpec is not None
          and vpSpec['activity'] == BotBosses.COG_BOSS
          and vpSpec['objective'] == BotBosses.SELLBOT_VP
          and vpSpec['count'] == SELLBOT_VP_QUEST.getNumCogs(),
          repr(vpSpec))
    check('silent completion leaves the VP counter untouched',
          BotQuests.completeSilentlySkippedTasks(vpToon) == 0
          and vpToon.quests[0][4] == 0)


def _structurallyCompletableQuestChain(questId, seen=()):
    if questId in seen or not BotQuests._questCapability(questId):
        return False
    try:
        nextQuest = Quests.QuestDict[
            questId][Quests.QuestDictNextQuestIndex]
    except Exception:
        return False
    if nextQuest == Quests.NA:
        return True
    nextIds = nextQuest if isinstance(nextQuest, tuple) else (nextQuest,)
    return bool(nextIds) and all(
        _structurallyCompletableQuestChain(
            nextId, tuple(seen) + (questId,))
        for nextId in nextIds)


def testRequiredStoryTaskCoverage():
    print('\nRequired story-task capability coverage')
    uncovered = []
    for tier in range(BotQuests.STORY_START_TIER,
                      BotQuests.STORY_END_TIER + 1):
        for rewardId in set(Quests.getRewardsInTier(tier)):
            candidates = list(
                Quests.Tier2Reward2QuestsDict.get(
                    tier, {}).get(rewardId, ()))
            candidates.extend(
                Quests.Tier2Reward2QuestsDict.get(
                    tier, {}).get(Quests.Any, ()))
            if not any(_structurallyCompletableQuestChain(questId)
                       for questId in candidates):
                uncovered.append((tier, rewardId))
    check('every required TTC-through-DDL reward has a supported or '
          'explicitly deferred task chain',
          not uncovered, repr(uncovered))


def testMultipleTaskPursuit():
    print('\nMultiple task slots')
    toon = FakeToon([
        descriptor(VISIT_ID),
        descriptor(COG_ID),
    ])
    spec = BotQuests.cogHuntSpec(toon)
    check('Cog hunting scans past a non-Cog first task',
          spec is not None and not spec['complete'])

    finished = FakeToon([
        descriptor(VISIT_ID),
        descriptor(COG_ID, progress=COG_QUEST.getNumCogs()),
    ])
    check('a completed second task is ready to turn in',
          BotQuests.taskReadyToTurnIn(finished))
    check('a reachable completed task points back to HQ',
          BotQuests.poiNameForToonTask(
              finished, 2000, {'hq': {'kind': 'hq'}}) == 'hq')


def testNamedNpcDestinations():
    print('\nNamed task-NPC buildings')
    spec = BotQuests.npcBuildingSpec(TTC_TASK_NPC_ID, 2000)
    check('a QuestManager-capable named NPC resolves to its real interior',
          spec is not None and spec['npcId'] == TTC_TASK_NPC_ID
          and spec['hood'] == 2000 and spec['street']
          and spec['interiorZone'] >= 2500,
          repr(spec))
    check('the same NPC is rejected for a bot confined to another hood',
          BotQuests.npcBuildingSpec(TTC_TASK_NPC_ID, 1000) is None)
    check('tailors are not mistaken for QuestManager task NPCs',
          BotQuests.npcBuildingSpec(Quests.ToonTailor, 2000) is None)
    check('quest choice validation accepts a real named-NPC destination',
          BotQuests.npcDestinationSupported(
              TTC_TASK_NPC_ID, 2000, {'hq': {'kind': 'hq'}}))

    visitToon = FakeToon([
        descriptor(VISIT_ID, toNpcId=TTC_TASK_NPC_ID),
    ])
    taskSpec = BotQuests.taskNpcSpec(visitToon, 2000)
    check('a VisitQuest immediately routes to the exact named NPC',
          taskSpec is not None and taskSpec['npcId'] == TTC_TASK_NPC_ID
          and taskSpec['complete'] and taskSpec['slot'] == 0,
          repr(taskSpec))

    cogToon = FakeToon([
        descriptor(COG_ID, toNpcId=TTC_TASK_NPC_ID),
    ])
    taskSpec = BotQuests.taskNpcSpec(cogToon, 2000)
    check('an unfinished Cog objective exposes its eventual NPC but waits',
          taskSpec is not None and not taskSpec['complete'], repr(taskSpec))


def testTaskSpeedChat():
    print('\nStructured ToonTask SpeedChat')
    toon = FakeToon([
        descriptor(COG_ID, toNpcId=Quests.Any),
    ])
    payload = BotQuests.taskSpeedChatPayload(
        toon, 2000, FixedRandom())
    check('a live quest produces a structured payload', payload is not None)
    check('an Any-NPC sentinel is normalized to a nameable target',
          payload is not None and payload[1] == Quests.ToonHQ,
          repr(payload))
    decoded = decodePayload(payload) if payload else None
    check('the stock client decoder produces the actual objective',
          isinstance(decoded, str) and bool(decoded.strip()), repr(decoded))

    # Visit/Delivery getSCStrings implementations consult base.cr, which does
    # not exist in this AI-only harness. Payload creation must leave rendering
    # to the recipient client and still produce the canonical index-zero wire.
    visitToon = FakeToon([
        descriptor(VISIT_ID, toNpcId=NAMED_NPC_ID),
    ])
    visitPayload = BotQuests.taskSpeedChatPayload(visitToon, 2000)
    check('named-NPC tasks do not require client state on the AI',
          visitPayload == (VISIT_ID, NAMED_NPC_ID, 0, 0),
          repr(visitPayload))

    toon.updates = []
    manager = type('Manager', (), {})()
    manager.log = NullLog()
    manager.taskWhispers = []

    def captureTaskWhisper(bot, playerId, data):
        manager.taskWhispers.append((bot.doId, playerId, tuple(data)))
        return True

    manager.sendToonTaskWhisper = captureTaskWhisper
    brain = BotBrain.BotBrain.__new__(BotBrain.BotBrain)
    brain.toon = toon
    brain.manager = manager
    brain.log = manager.log
    brain.homeZone = 2000
    check('public task answers use setSCToontask',
          brain.sayToonTaskSpeedChat())
    check('public task answer carries the structured payload',
          toon.updates == [('setSCToontask', list(payload))],
          repr(toon.updates))
    brain.handleWhisperSpeedChat(222, 1200)
    check('SpeedChat question 1200 whispers the bot\'s real objective',
          manager.taskWhispers == [(toon.doId, 222, tuple(payload))],
          repr(manager.taskWhispers))


class FakePlayer(object):
    def __init__(self):
        self.updates = []

    def isDeleted(self):
        return False

    def sendUpdate(self, field, args):
        self.updates.append((field, list(args)))


def testWhisperTransport():
    print('\nWhisper transport')
    player = FakePlayer()
    manager = BotManagerAI.BotManagerAI.__new__(BotManagerAI.BotManagerAI)
    manager.air = type('Air', (), {'doId2do': {222: player}})()
    manager.log = NullLog()
    bot = FakeToon(doId=111)
    payload = (COG_ID, Quests.ToonHQ, 2, 0)
    sent = manager.sendToonTaskWhisper(bot, 222, payload)
    expected = [('setWhisperSCToontaskFrom',
                 [111, COG_ID, Quests.ToonHQ, 2, 0])]
    check('structured task whisper is sent on the recipient object', sent)
    check('task whisper uses the client-expected argument order',
          player.updates == expected, repr(player.updates))


def main():
    print('AI Toon quest checks (Cog quest %s, Visit quest %s)' %
          (COG_ID, VISIT_ID))
    testChoicePolicy()
    testStoryLifecycle()
    testFreshTtcReset()
    testManagerCohortPlayground()
    testManagerSellbotArcHold()
    testDeferredFacilityTasks()
    testRequiredStoryTaskCoverage()
    testMultipleTaskPursuit()
    testNamedNpcDestinations()
    testTaskSpeedChat()
    testWhisperTransport()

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
