"""Offline regression checks for playground residents (the permanent cast).

Run with the game's Panda Python; this starts no server, socket, or district::

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_residents.py

Covers:
  * BotQuests.buildHoodLoadout / applyHoodLoadout -- that a resident's laff,
    gag tracks, gag levels, pouch, and jar actually fit the playground it
    lives in, and that a stored loadout puts back exactly the same Toon
  * BotResidents -- deterministic per-Toon loadouts, the per-playground cast
    sizes, which ToonTasks may be repeated forever, and the rewind itself
  * BotManagerAI -- that residents are excluded from the travelling cast's
    population maths, that a task is pinned exactly once, that a finished
    cycle schedules exactly one rewind, and that the rewind hands the same
    task straight back
"""

import os
import random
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


class _FakeTaskMgr(object):
    """Just enough of the task manager to watch what gets scheduled."""

    def __init__(self):
        self.scheduled = []     # (name, delay, method, extraArgs)
        self.removed = []

    def doMethodLater(self, delay, method, name, extraArgs=None):
        self.scheduled.append((name, delay, method, list(extraArgs or ())))

    def remove(self, name):
        self.removed.append(name)

    def add(self, *args, **kwargs):
        pass

    def fire(self, name):
        for entry in list(self.scheduled):
            if entry[0] == name:
                self.scheduled.remove(entry)
                return entry[2](*entry[3])
        raise AssertionError('nothing scheduled under %r' % name)


builtins.simbase = _SimBase()
builtins.base = _SimBase()
builtins.globalClock = ClockObject.getGlobalClock()
builtins.taskMgr = _FakeTaskMgr()

from toontown.bots import BotQuests
from toontown.bots import BotResidents
from toontown.bots.BotManagerAI import BotManagerAI
from toontown.quest import Quests
from toontown.toon import Experience
from toontown.toon import InventoryBase
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals

NUM_TRACKS = ToontownBattleGlobals.NUM_GAG_TRACKS

failures = []


def check(label, condition, detail=''):
    ok = bool(condition)
    print('%s %s%s' % ('  ok  ' if ok else 'FAIL  ', label,
                       (' -- %s' % detail) if detail else ''))
    if not ok:
        failures.append(label)


# ---------------------------------------------------------------------- #
# Fakes


class _FakeToon(object):
    """A DistributedToonAI stand-in with real Experience/InventoryBase."""

    def __init__(self, doId=100000001, name='Resident Bot'):
        self.doId = doId
        self.name = name
        self.parentId = 40000
        self.zoneId = 2000
        self.maxHp = 16
        self.hp = 16
        self.maxCarry = 20
        self.maxMoney = 40
        self.money = 0
        self.trackAccess = [0] * NUM_TRACKS
        self.trackProgress = (-1, 0)
        self.trackBonusLevel = [-1] * NUM_TRACKS
        self.experience = Experience.Experience(owner=self)
        self.inventory = InventoryBase.InventoryBase(self)
        self.quests = []
        self.questHistory = []
        self.rewardHistory = (0, [])
        self.questCarryLimit = ToontownGlobals.DefaultQuestCarryLimit
        self.cogStatus = [1] * 40
        self.cogCount = [0] * 40
        self.cogRadar = [0] * 4
        self.buildingRadar = [0] * 4
        self.cogParts = [0] * 4
        self.cogMerits = [0] * 4
        self.hoodsVisited = []
        self.teleportAccess = []
        self.lastHood = 0
        self.defaultZone = 0
        self.speedChatStyleIndex = 0
        self.fishTank = None
        self.updates = []

    # -- identity ------------------------------------------------------ #
    def getName(self):
        return self.name

    def getDoId(self):
        return self.doId

    def isDeleted(self):
        return False

    def sendUpdate(self, field, args=None):
        self.updates.append((field, args))

    # -- fields InventoryBase/Experience read -------------------------- #
    def getGameAccess(self):
        return ToontownGlobals.AccessFull

    def getMaxCarry(self):
        return self.maxCarry

    def getMaxMoney(self):
        return self.maxMoney

    def hasTrackAccess(self, track):
        return bool(self.trackAccess[track])

    def getCogStatus(self):
        return self.cogStatus

    def getRewardTier(self):
        return self.rewardHistory[0]

    def getQuestCarryLimit(self):
        return self.questCarryLimit

    # -- setters ------------------------------------------------------- #
    def b_setMaxHp(self, value):
        self.maxHp = value

    def b_setHp(self, value):
        self.hp = value

    def b_setMaxCarry(self, value):
        self.maxCarry = value

    def b_setMaxMoney(self, value):
        self.maxMoney = value

    def b_setMoney(self, value):
        self.money = value

    def b_setTrackAccess(self, value):
        self.trackAccess = list(value)

    def b_setTrackProgress(self, trackId, progress):
        self.trackProgress = (trackId, progress)

    def b_setTrackBonusLevel(self, value):
        self.trackBonusLevel = list(value)

    def b_setExperience(self, netString):
        self.experienceNetString = netString

    def b_setInventory(self, netString):
        self.inventoryNetString = netString

    def b_setQuests(self, quests):
        self.quests = [list(q) for q in quests]

    def b_setQuestHistory(self, history):
        self.questHistory = list(history)

    def b_setRewardHistory(self, tier, history):
        self.rewardHistory = (tier, list(history))

    def b_setQuestCarryLimit(self, limit):
        self.questCarryLimit = limit

    def b_setCogCount(self, value):
        self.cogCount = list(value)

    def b_setCogRadar(self, value):
        self.cogRadar = list(value)

    def b_setBuildingRadar(self, value):
        self.buildingRadar = list(value)

    def b_setCogParts(self, value):
        self.cogParts = list(value)

    def b_setCogMerits(self, value):
        self.cogMerits = list(value)

    def b_setHoodsVisited(self, value):
        self.hoodsVisited = list(value)

    def b_setTeleportAccess(self, value):
        self.teleportAccess = list(value)

    def b_setSpeedChatStyleIndex(self, value):
        self.speedChatStyleIndex = value

    def setLastHood(self, value):
        self.lastHood = value

    def setDefaultZone(self, value):
        self.defaultZone = value


class _FakeLog(object):
    def __init__(self):
        self.lines = []

    def _record(self, level, tag, message):
        self.lines.append((level, tag, message))

    def info(self, tag, message):
        self._record('info', tag, message)

    def debug(self, tag, message):
        self._record('debug', tag, message)

    def warning(self, tag, message):
        self._record('warning', tag, message)


class _FakeQuestManager(object):
    def __init__(self):
        self.assigned = []

    def assignQuest(self, avId, npcId, questId, rewardId, toNpcId,
                    startingQuest=1, npc=None):
        self.assigned.append((avId, npcId, questId, rewardId, toNpcId,
                              startingQuest, npc))


class _FakeAir(object):
    def __init__(self):
        self.doId2do = {}
        self.questManager = _FakeQuestManager()
        self.districtName = 'Testing Torrent'


class _FakeBrain(object):
    def __init__(self, homeZone=2000):
        self.homeZone = homeZone
        self.started = True
        self.refreshed = 0

    def refreshTaskPoi(self):
        self.refreshed += 1


class _FakeManager(object):
    """A BotManagerAI stand-in that real, unbound manager methods can run on."""

    def __init__(self, roster=None):
        self.air = _FakeAir()
        self.log = _FakeLog()
        self.roster = roster if roster is not None else []
        self.activeBots = {}
        self.pendingLogins = set()
        self.validatingLogins = set()
        self.residentResetPending = set()
        self.residentTargets = {}
        self.pendingResidentZones = {}
        self.wantResidents = True
        self.residentRepeatTask = True
        self.residentResetDelay = 9.0
        self.residentsMin = 5
        self.residentsMax = 8
        self.zoneId = 2000
        self.saves = 0
        self.logins = []
        # The travelling cast's cohort playgrounds are read off these weights.
        self.zoneConfigs = {
            '2000': {'nodes': [1], 'population': 0.2},
            '1000': {'nodes': [1], 'population': 0.2},
            '4000': {'nodes': [1], 'population': 0.1},
            '5000': {'nodes': [1], 'population': 0.5},
        }
        self.wantSellbotArc = False
        self.wantFactories = False
        self.wantBosses = False
        self.sellbotVpRuns = 3
        self.sellbotArcThreshold = 0.7

    # Name-mangled privates the real methods reach for.
    def _BotManagerAI__rosterEntry(self, avId):
        for entry in self.roster:
            if entry['avId'] == avId:
                return entry
        return None

    def _BotManagerAI__saveRoster(self):
        self.saves += 1

    def isBot(self, avId):
        return self._BotManagerAI__rosterEntry(avId) is not None

    def isResidentBot(self, avId):
        return BotManagerAI.isResidentBot(self, avId)

    def cohortZoneFor(self, entry):
        return BotManagerAI.cohortZoneFor(self, entry)

    def _BotManagerAI__spawnZoneWeights(self):
        return BotManagerAI._BotManagerAI__spawnZoneWeights(self)

    def residentIds(self):
        return BotManagerAI.residentIds(self)

    def cogHqIds(self):
        return BotManagerAI.cogHqIds(self)

    def permanentIds(self):
        return BotManagerAI.permanentIds(self)

    def resetResident(self, avId, countCycle=False):
        return BotManagerAI.resetResident(self, avId, countCycle=countCycle)

    def _BotManagerAI__residentLoadout(self, entry):
        return BotManagerAI._BotManagerAI__residentLoadout(self, entry)

    def _BotManagerAI__residentCycleTask(self, avId):
        return BotManagerAI._BotManagerAI__residentCycleTask(self, avId)

    def _BotManagerAI__residentEntries(self):
        return BotManagerAI._BotManagerAI__residentEntries(self)

    def _BotManagerAI__residentDuty(self):
        return BotManagerAI._BotManagerAI__residentDuty(self)

    def _BotManagerAI__beginLogin(self, entry):
        self.logins.append(entry['avId'])

    def residentTargetCounts(self):
        return BotManagerAI.residentTargetCounts(self)


# Real manager methods, run against the fake above.
isResidentBot = BotManagerAI.isResidentBot
residentIds = BotManagerAI.residentIds
travellingEntries = BotManagerAI._BotManagerAI__travellingEntries
residentEntries = BotManagerAI._BotManagerAI__residentEntries
activeCount = BotManagerAI._BotManagerAI__activeCount
captureResidentTask = BotManagerAI.captureResidentTask
filterResidentQuestChoices = BotManagerAI.filterResidentQuestChoices
handleResidentTaskComplete = BotManagerAI.handleResidentTaskComplete
residentCycleTask = BotManagerAI._BotManagerAI__residentCycleTask
resetResidentMethod = BotManagerAI.resetResident
residentLoadout = BotManagerAI._BotManagerAI__residentLoadout
handleBotRewardTierChanged = BotManagerAI.handleBotRewardTierChanged
residentDuty = BotManagerAI._BotManagerAI__residentDuty
loginResidents = BotManagerAI._BotManagerAI__loginResidents
residentReport = BotManagerAI.residentReport
buildingListingCandidates = \
    BotManagerAI._BotManagerAI__buildingListingCandidates
maintainBuildingListingCoverage = \
    BotManagerAI._BotManagerAI__maintainBuildingListingCoverage
_FakeManager._BotManagerAI__buildingListingCandidates = \
    buildingListingCandidates


# ---------------------------------------------------------------------- #
# Real quest ids to test the "may this be repeated forever" rules with


def findQuest(predicate, limit=1):
    found = []
    for questId in sorted(Quests.QuestDict):
        try:
            if predicate(questId):
                found.append(questId)
        except Exception:
            continue
        if len(found) >= limit:
            break
    return found


def _isPlainCogQuest(questId):
    questClass = Quests.getQuestClass(questId)
    if questClass is None or questClass.__name__ != 'CogQuest':
        return False
    if not Quests.isStartingQuest(questId):
        return False
    rewardId = Quests.QuestDict[questId][Quests.QuestDictRewardIndex]
    if not isinstance(rewardId, int):
        return False
    return not Quests.isQuestJustForFun(questId, rewardId)


def _isTrackChoiceQuest(questId):
    questClass = Quests.getQuestClass(questId)
    return questClass is not None and questClass.__name__ == 'TrackChoiceQuest'


# ---------------------------------------------------------------------- #
# 1. Loadouts fit the playground


def testHoodLoadouts():
    print('\n-- hood loadouts --')
    for zone in BotQuests.HOOD_ORDER:
        loadout = BotQuests.buildHoodLoadout(zone, rng=random.Random(zone))
        low, high = BotQuests.HOOD_LAFF[zone]
        check('%s laff is in the hood band (%s-%s)' % (zone, low, high),
              low <= loadout['maxHp'] <= high, 'got %s' % loadout['maxHp'])

        tracks = sum(loadout['trackAccess'])
        expected = 2 + BotQuests.HOOD_EXTRA_TRACKS[zone]
        check('%s has %s gag track(s)' % (zone, expected), tracks == expected,
              'got %s' % tracks)
        check('%s always keeps throw and squirt' % zone,
              loadout['trackAccess'][ToontownBattleGlobals.THROW_TRACK]
              and loadout['trackAccess'][ToontownBattleGlobals.SQUIRT_TRACK])

        check('%s task tier matches the playground' % zone,
              loadout['tier'] == BotQuests.HOOD_TIERS[zone])
        check('%s pouch and jar match the playground' % zone,
              loadout['maxCarry'] == BotQuests.HOOD_CARRY[zone]
              and loadout['maxMoney'] == BotQuests.HOOD_MAX_MONEY[zone])

        carried = sum(item[2] for item in loadout['inventory'])
        check('%s gags fit the pouch' % zone, carried <= loadout['maxCarry'],
              '%s of %s' % (carried, loadout['maxCarry']))
        badTrack = [item for item in loadout['inventory']
                    if not loadout['trackAccess'][item[0]]]
        check('%s carries no gags from locked tracks' % zone, not badTrack,
              str(badTrack))
        overLevel = [
            item for item in loadout['inventory']
            if item[1] > BotQuests._expLevelFor(item[0],
                                                loadout['experience'][item[0]])]
        check('%s carries no gags above its trained level' % zone,
              not overLevel, str(overLevel))
        check('%s starting money fits the jar' % zone,
              0 <= loadout['money'] <= loadout['maxMoney'])

    # Power really does climb from Toontown Central to Donald's Dreamland.
    ttc = BotQuests.buildHoodLoadout(2000, rng=random.Random(7))
    ddl = BotQuests.buildHoodLoadout(9000, rng=random.Random(7))
    check('a Dreamland resident outranks a Toontown Central one',
          ddl['maxHp'] > ttc['maxHp']
          and sum(ddl['trackAccess']) > sum(ttc['trackAccess'])
          and ddl['maxCarry'] > ttc['maxCarry'])


def testResidentLoadoutsAreStable():
    print('\n-- per-Toon loadouts --')
    first = BotResidents.buildLoadout(100000005, 5000)
    again = BotResidents.buildLoadout(100000005, 5000)
    check('the same resident is always the same Toon', first == again)

    others = [BotResidents.buildLoadout(100000005 + i, 5000)
              for i in range(1, 12)]
    check('different residents are different Toons',
          any(other != first for other in others))
    check('every resident of a hood is built for that hood',
          all(other['hoodZone'] == 5000 for other in others))
    check('a stored loadout is recognised as current',
          BotResidents.loadoutIsCurrent(first, 5000))
    check('a loadout built for another hood is rejected',
          not BotResidents.loadoutIsCurrent(first, 9000))
    check('a loadout from an older scheme is rejected',
          not BotResidents.loadoutIsCurrent(
              dict(first, residentVersion=0), 5000))


def testResidentCounts():
    print('\n-- per-playground cast sizes --')
    zones = BotResidents.defaultResidentZones()
    counts = BotResidents.residentCounts(zones, 5, 8, districtName='Torrent')
    check('every story playground gets a cast',
          sorted(counts) == sorted(zones), str(sorted(counts)))
    check('every cast size is inside the configured band',
          all(5 <= value <= 8 for value in counts.values()), str(counts))
    check('cast sizes do not change on restart',
          counts == BotResidents.residentCounts(zones, 5, 8,
                                                districtName='Torrent'))
    single = BotResidents.residentCounts(zones, 6, 6, districtName='Torrent')
    check('a zero-width band is honoured exactly',
          all(value == 6 for value in single.values()), str(single))


# ---------------------------------------------------------------------- #
# 2. The rewind


def playWith(toon):
    """Simulate a task cycle's worth of progress on a resident."""
    toon.b_setMaxHp(toon.maxHp + 9)
    toon.b_setHp(3)
    access = list(toon.trackAccess)
    for track in range(NUM_TRACKS):
        if not access[track]:
            access[track] = 1
            break
    toon.b_setTrackAccess(access)
    for track in range(NUM_TRACKS):
        toon.experience.setExp(track, toon.experience.getExp(track) + 400)
    toon.inventory.zeroInv(killUber=1)
    toon.b_setMoney(toon.maxMoney)
    toon.b_setQuests([[1000, 1000, 2000, 100, 4]])
    toon.b_setQuestHistory([1000, 1001])
    toon.b_setRewardHistory(toon.rewardHistory[0] + 3, [100, 101])
    toon.b_setCogCount([4] * 40)
    toon.b_setCogMerits([80] * 4)


def testRewind():
    print('\n-- the rewind --')
    toon = _FakeToon(doId=100000042)
    loadout = BotResidents.buildLoadout(toon.doId, 5000)
    BotQuests.applyHoodLoadout(toon, loadout)

    check('laff matches the stored loadout', toon.maxHp == loadout['maxHp'])
    check('the resident starts at full laff', toon.hp == toon.maxHp)
    check('gag tracks match the stored loadout',
          toon.trackAccess == loadout['trackAccess'])
    check('gag experience matches the stored loadout',
          [toon.experience.getExp(t) for t in range(NUM_TRACKS)]
          == loadout['experience'])
    carried = sum(item[2] for item in loadout['inventory'])
    check('the pouch was filled from the stored loadout',
          toon.inventory.totalProps == carried,
          '%s vs %s' % (toon.inventory.totalProps, carried))

    before = {
        'maxHp': toon.maxHp,
        'trackAccess': list(toon.trackAccess),
        'experience': [toon.experience.getExp(t) for t in range(NUM_TRACKS)],
        'totalProps': toon.inventory.totalProps,
        'money': toon.money,
    }

    playWith(toon)
    check('the simulated cycle really did change the Toon',
          toon.maxHp != before['maxHp']
          and toon.trackAccess != before['trackAccess'])

    BotResidents.resetResident(toon, loadout, 5000)

    check('laff is rewound', toon.maxHp == before['maxHp'])
    check('the Toon is healed to full', toon.hp == toon.maxHp)
    check('the extra gag track is taken back',
          toon.trackAccess == before['trackAccess'])
    check('gag experience is rewound',
          [toon.experience.getExp(t) for t in range(NUM_TRACKS)]
          == before['experience'])
    check('the gag pouch is restocked to its original contents',
          toon.inventory.totalProps == before['totalProps'],
          '%s vs %s' % (toon.inventory.totalProps, before['totalProps']))
    check('jellybeans are rewound', toon.money == before['money'])
    check('the task book is emptied', toon.quests == [])
    check('task history is cleared', toon.questHistory == [])
    check('the reward tier is pinned to the playground',
          toon.rewardHistory == (loadout['tier'], []),
          str(toon.rewardHistory))
    check('a resident carries exactly one task',
          toon.questCarryLimit == BotResidents.RESIDENT_QUEST_CARRY_LIMIT)
    check('Cog gallery counters are rewound',
          toon.cogCount == [0] * 40 and toon.cogMerits == [0] * 4)
    check('the resident belongs to one playground only',
          toon.hoodsVisited == [5000] and toon.lastHood == 5000
          and toon.defaultZone == 5000)

    # A second cycle must land on exactly the same Toon as the first.
    playWith(toon)
    BotResidents.resetResident(toon, loadout, 5000)
    check('a hundredth cycle is identical to the first',
          toon.maxHp == before['maxHp']
          and toon.trackAccess == before['trackAccess']
          and toon.inventory.totalProps == before['totalProps'])


# ---------------------------------------------------------------------- #
# 3. Which tasks a resident may repeat


def testRepeatableTasks():
    print('\n-- repeatable tasks --')
    cogQuests = findQuest(_isPlainCogQuest)
    trackQuests = findQuest(_isTrackChoiceQuest)
    check('the quest tables contain a plain Cog task to test with',
          bool(cogQuests))
    check('the quest tables contain a track-choice task to test with',
          bool(trackQuests))
    if not (cogQuests and trackQuests):
        return

    cogQuestId = cogQuests[0]
    cogRewardId = Quests.QuestDict[cogQuestId][Quests.QuestDictRewardIndex]
    trackQuestId = trackQuests[0]

    check('an ordinary Cog task may be repeated forever',
          BotResidents.isRepeatable(cogQuestId, cogRewardId))
    check('a track choice may not be repeated',
          not BotResidents.isRepeatable(trackQuestId, 400))
    check('a task that no longer exists may not be repeated',
          not BotResidents.isRepeatable(999999, cogRewardId))

    forFun = [rewardId for rewardId in (1000, 4000, 5000, 6000)
              if Quests.isForFunRewardId(rewardId)]
    if forFun:
        check('a For Fun reward may not be repeated',
              not BotResidents.isRepeatable(cogQuestId, forFun[0]),
              'reward %s' % forFun[0])

    offers = [[cogQuestId, cogRewardId, 2001],
              [trackQuestId, 400, Quests.ToonHQ]]
    manager = _FakeManager(roster=[
        {'avId': 100000042, 'name': 'Res', 'homeZone': 2000,
         'resident': True},
        {'avId': 100000043, 'name': 'Trav', 'homeZone': 2000},
    ])
    kept = filterResidentQuestChoices(manager, _FakeToon(doId=100000042),
                                      offers)
    check('a resident is only offered work it can repeat',
          kept == [offers[0]], str(kept))
    kept = filterResidentQuestChoices(manager, _FakeToon(doId=100000043),
                                      offers)
    check('the travelling cast still sees every offer', kept == offers)


def testPinning():
    print('\n-- pinning one task --')
    cogQuests = findQuest(_isPlainCogQuest, limit=2)
    if len(cogQuests) < 2:
        check('two plain Cog tasks are available to test with', False)
        return
    questId, otherQuestId = cogQuests[0], cogQuests[1]
    rewardId = Quests.QuestDict[questId][Quests.QuestDictRewardIndex]

    entry = {'avId': 100000042, 'name': 'Res', 'homeZone': 2000,
             'resident': True}
    manager = _FakeManager(roster=[entry])
    toon = _FakeToon(doId=100000042)

    check('nothing is pinned from an empty task book',
          not captureResidentTask(manager, toon))

    toon.quests = [[questId, Quests.ToonHQ, 2001, rewardId, 0]]
    check('the first accepted task becomes the forever-task',
          captureResidentTask(manager, toon))
    check('the pinned task records what assignQuest needs',
          entry['residentTask'] == [questId, Quests.ToonHQ, 2001, rewardId],
          str(entry.get('residentTask')))

    toon.quests = [[otherQuestId, Quests.ToonHQ, 2001, rewardId, 0]]
    check('a pinned resident never re-pins',
          not captureResidentTask(manager, toon))
    check('the original pin survives', entry['residentTask'][0] == questId)

    traveller = {'avId': 100000043, 'name': 'Trav', 'homeZone': 2000}
    manager = _FakeManager(roster=[traveller])
    travellingToon = _FakeToon(doId=100000043)
    travellingToon.quests = [[questId, Quests.ToonHQ, 2001, rewardId, 0]]
    check('the travelling cast is never pinned',
          not captureResidentTask(manager, travellingToon)
          and 'residentTask' not in traveller)

    # A continuation stage must not be mistaken for the start of the task.
    continuation = findQuest(
        lambda qid: (Quests.getQuestClass(qid) is not None
                     and not Quests.isStartingQuest(qid)))
    if continuation:
        entry = {'avId': 100000044, 'name': 'Res2', 'homeZone': 2000,
                 'resident': True}
        manager = _FakeManager(roster=[entry])
        toon = _FakeToon(doId=100000044)
        toon.quests = [[continuation[0], Quests.ToonHQ, 2001, rewardId, 0]]
        check('a mid-chain stage is never pinned',
              not captureResidentTask(manager, toon))


# ---------------------------------------------------------------------- #
# 4. Manager policy


def testPopulationAccounting():
    print('\n-- population accounting --')
    roster = []
    for index in range(10):
        roster.append({'avId': 200 + index, 'name': 'Trav%s' % index,
                       'homeZone': 2000})
    for index in range(6):
        roster.append({'avId': 300 + index, 'name': 'Res%s' % index,
                       'homeZone': 2000, 'resident': True})
    manager = _FakeManager(roster=roster)
    manager.activeBots = {avId: _FakeBrain()
                          for avId in [200, 201, 202, 300, 301, 302, 303]}
    manager.pendingLogins = {203, 304}
    manager.validatingLogins = {204}

    check('residents are identified from the roster',
          isResidentBot(manager, 300) and not isResidentBot(manager, 200))
    check('an unknown avatar is not a resident',
          not isResidentBot(manager, 999))
    check('the resident id set is complete',
          residentIds(manager) == {300, 301, 302, 303, 304, 305})
    check('the travelling roster excludes residents',
          len(travellingEntries(manager)) == 10
          and len(residentEntries(manager)) == 6)
    check('the churn population counts only travelling bots',
          activeCount(manager) == 5,
          'got %s (3 online + 1 pending + 1 validating)' % activeCount(manager))


def testDutyRoster():
    print('\n-- who is on duty --')
    roster = [{'avId': 400 + index, 'name': 'Res%s' % index,
               'homeZone': 2000, 'resident': True} for index in range(9)]
    roster += [{'avId': 500 + index, 'name': 'Dg%s' % index,
                'homeZone': 5000, 'resident': True} for index in range(2)]
    manager = _FakeManager(roster=roster)
    manager.residentTargets = {2000: 6, 5000: 5}

    onDuty, surplus = residentDuty(manager)
    check('a full playground puts its target on duty',
          len([e for e in onDuty if e['homeZone'] == 2000]) == 6)
    check('the extras go off duty rather than being deleted',
          [entry['avId'] for entry in surplus] == [406, 407, 408],
          str([entry['avId'] for entry in surplus]))
    check('an under-filled playground has no surplus',
          len([e for e in onDuty if e['homeZone'] == 5000]) == 2)
    check('the same Toons stay on duty between restarts',
          [entry['avId'] for entry in residentDuty(manager)[0]]
          == [entry['avId'] for entry in onDuty])

    # A surplus resident that is still online is sent home on the next pass.
    manager.activeBots = {avId: _FakeBrain() for avId in (400, 407)}
    logouts = []
    manager.logout = logouts.append
    manager.air.districtName = 'Testing Torrent'
    loginResidents(manager)
    check('a surplus resident that is online is logged out',
          logouts == [407], str(logouts))

    lines = residentReport(manager)
    check('the report covers every playground with a cast',
          len(lines) == 2, str(lines))
    check('the report shows online out of target',
          '1/6' in lines[0], lines[0])


def testBuildingListingCoverage():
    print('\n-- building listing coverage --')

    class Elevator(object):
        def isDeleted(self):
            return False

        def countOpenSeats(self):
            return 4

    class Building(object):
        def __init__(self, track):
            self.track = track
            self.elevator = Elevator()

    class BuildingManager(object):
        def __init__(self, track):
            self.building = Building(track)

        def getSuitBlocks(self):
            return [1]

        def getBuilding(self, unusedBlock):
            return self.building

    class GroupFinder(object):
        def buildingCoverageCounts(self):
            return {}

        def buildingCoverageLeaderIds(self):
            return set()

    class CoverageToon(object):
        def __init__(self, zoneId):
            self.zoneId = zoneId

    class CoverageBrain(object):
        def __init__(self, homeZone):
            self.homeZone = homeZone
            self.toon = CoverageToon(homeZone)
            self.coverage = None
            self.dispatches = []

        def activeBuildingCoverage(self):
            return self.coverage

        def readyForStreetDuty(self):
            return not self.coverage

        def readyForBuilding(self):
            return True

        def deployToBuildingCoverage(self, branch, track, key):
            self.coverage = tuple(key)
            self.dispatches.append((branch, track, tuple(key)))
            return True

    roster = [
        {'avId': 600, 'name': 'Sell Resident', 'homeZone': 2000,
         'resident': True},
        {'avId': 601, 'name': 'Law Resident', 'homeZone': 2000,
         'resident': True},
    ]
    manager = _FakeManager(roster=roster)
    manager.wantBuildings = True
    manager.buildingListingTarget = 1
    manager.residentTargets = {2000: 2}
    manager.air.groupFinderManager = GroupFinder()
    manager.air.buildingManagers = {
        2100: BuildingManager('s'),
        2200: BuildingManager('l'),
    }
    manager.buildingElevatorLeader = lambda unusedElevator: 0
    manager.activeBots = {
        600: CoverageBrain(2000),
        601: CoverageBrain(2000),
    }

    maintainBuildingListingCoverage(manager)
    covered = set(brain.coverage for brain in manager.activeBots.values())
    check('one resident is sent for every live building department',
          covered == {(2000, 'Sellbot'), (2000, 'Lawbot')}, str(covered))
    check('coverage uses the real branches and Cog tracks',
          set(call[:2] for brain in manager.activeBots.values()
              for call in brain.dispatches) == {(2100, 's'), (2200, 'l')})

    # Assigned trips count before their public listing exists, so a second
    # upkeep pass must not dispatch duplicates while they walk to the street.
    maintainBuildingListingCoverage(manager)
    check('in-flight listing trips are not duplicated',
          sum(len(brain.dispatches)
              for brain in manager.activeBots.values()) == 2)


def testCycleSchedulingAndReset():
    print('\n-- the task cycle --')
    cogQuests = findQuest(_isPlainCogQuest)
    if not cogQuests:
        check('a plain Cog task is available to test with', False)
        return
    questId = cogQuests[0]
    rewardId = Quests.QuestDict[questId][Quests.QuestDictRewardIndex]

    entry = {'avId': 100000050, 'name': 'Res', 'homeZone': 5000,
             'resident': True,
             'residentTask': [questId, Quests.ToonHQ, 2001, rewardId]}
    manager = _FakeManager(roster=[entry])
    toon = _FakeToon(doId=100000050)
    toon.zoneId = 5000
    manager.air.doId2do[toon.doId] = toon
    brain = _FakeBrain(homeZone=5000)
    manager.activeBots[toon.doId] = brain

    loadout = residentLoadout(manager, entry)
    BotQuests.applyHoodLoadout(toon, loadout)
    check('the loadout is stored on the roster entry',
          entry.get('residentLoadout') == loadout)

    playWith(toon)
    taskMgr.scheduled = []

    check('handing the task in schedules a rewind',
          handleResidentTaskComplete(manager, toon))
    check('exactly one rewind is scheduled', len(taskMgr.scheduled) == 1,
          str([entry[0] for entry in taskMgr.scheduled]))
    check('the rewind waits for the officer movie',
          taskMgr.scheduled[0][1] == manager.residentResetDelay)
    check('a second turn-in does not double-schedule',
          handleResidentTaskComplete(manager, toon)
          and len(taskMgr.scheduled) == 1)

    taskMgr.fire('botResidentCycle-%s' % toon.doId)

    check('the rewind ran', toon.maxHp == loadout['maxHp'])
    check('the cycle counter advanced', entry.get('residentCycles') == 1)
    check('the resident is no longer marked pending',
          toon.doId not in manager.residentResetPending)
    assigned = manager.air.questManager.assigned
    check('the same task was handed straight back', len(assigned) == 1,
          str(assigned))
    if assigned:
        avId, npcId, gotQuest, gotReward, toNpcId, starting, npc = assigned[0]
        check('the task handed back is the pinned one',
              (avId, gotQuest, gotReward, toNpcId) ==
              (toon.doId, questId, rewardId, 2001))
        check('it is handed back as a starting task', starting == 1)
        check('no officer is credited, so no For Fun allowance is spent',
              npc is None)
    check('the brain was told to re-aim at its task',
          brain.refreshed >= 1)

    # With repeat mode off the resident simply goes back to HQ for a new task.
    manager.residentRepeatTask = False
    manager.air.questManager.assigned = []
    playWith(toon)
    resetResidentMethod(manager, toon.doId, countCycle=True)
    check('repeat mode off leaves the book empty for a fresh task',
          toon.quests == [] and not manager.air.questManager.assigned)
    check('the rewind still happened', toon.maxHp == loadout['maxHp'])


def testResidentsNeverGraduate():
    print('\n-- residents never graduate --')
    entry = {'avId': 100000060, 'name': 'Res', 'homeZone': 3000,
             'resident': True}
    manager = _FakeManager(roster=[entry])
    toon = _FakeToon(doId=100000060)
    toon.zoneId = 3000
    manager.air.doId2do[toon.doId] = toon

    check('a reward tier change cannot move a resident',
          not handleBotRewardTierChanged(manager, toon, 99))
    check('its home playground is untouched', entry['homeZone'] == 3000)

    # A traveller does advance through its own playground's tiers, and stays
    # in the playground it was assigned to while it does.
    traveller = {'avId': 100000061, 'name': 'Trav',
                 'homeZone': ToontownGlobals.DonaldsDock,
                 'cohortZone': ToontownGlobals.DonaldsDock}
    manager = _FakeManager(roster=[traveller])
    travellingToon = _FakeToon(doId=100000061)
    manager.air.doId2do[travellingToon.doId] = travellingToon
    advanced = handleBotRewardTierChanged(manager, travellingToon,
                                          Quests.DD_TIER + 1)
    check('the travelling cast advances tiers inside its own playground',
          advanced
          and traveller['homeZone'] == ToontownGlobals.DonaldsDock,
          'home is now %s' % traveller['homeZone'])


def main():
    testHoodLoadouts()
    testResidentLoadoutsAreStable()
    testResidentCounts()
    testRewind()
    testRepeatableTasks()
    testPinning()
    testPopulationAccounting()
    testDutyRoster()
    testBuildingListingCoverage()
    testCycleSchedulingAndReset()
    testResidentsNeverGraduate()

    print('')
    if failures:
        print('%s check(s) FAILED:' % len(failures))
        for label in failures:
            print('  - %s' % label)
        return 1
    print('All playground-resident checks passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
