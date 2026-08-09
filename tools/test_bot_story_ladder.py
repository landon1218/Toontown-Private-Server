"""Offline simulation of a travelling bot's whole TTC-to-DDL story ladder.

This drives the *real* QuestManagerAI offer/turn-in path with the bot's own
``BotQuests.chooseQuest`` policy and the real per-playground POI sets, so a
required reward the bots can never accept shows up as a hard stall instead of
looking like slow progress in a live district.  No server or district starts.

    ppython tools/test_bot_story_ladder.py [--trace]
"""

import json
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

import types

# QuestManagerAI opens with `from otp.ai.AIBaseGlobal import *`, which builds a
# whole AIBase.  Everything it actually uses from that import is the `simbase`
# stub above, so stand the module in rather than starting an AI.
sys.modules.setdefault('otp.ai.AIBaseGlobal',
                       types.ModuleType('otp.ai.AIBaseGlobal'))

from otp.otpbase import OTPGlobals
from toontown.bots import BotQuests
from toontown.quest import Quests
from toontown.quest import QuestManagerAI
from toontown.toon import NPCToons
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals

TRACE = '--trace' in sys.argv

# How many distinct offer sets a bot asks an officer for before walking away.
# Mirrors BotBrain.QUEST_OFFER_REROLLS.
QUEST_OFFER_REROLLS = 2

# A generous ceiling on turn-ins per tier; a real tier needs ~30.
MAX_TURNINS_PER_TIER = 400

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' %
          (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


def loadPoiSets():
    """Real POI dictionaries per playground, as BotManagerAI loads them."""
    zoneConfigs = {}
    for name in ('config/bot_waypoints.json', 'config/bot_waypoints_auto.json'):
        if not os.path.exists(name):
            continue
        with open(name, 'r') as handle:
            data = json.load(handle)
        zones = data.get('zones', data)
        for zoneKey, config in zones.items():
            try:
                zoneId = int(zoneKey)
            except (TypeError, ValueError):
                continue
            existing = zoneConfigs.setdefault(zoneId, {})
            pois = dict(existing.get('pois', {}))
            pois.update(config.get('pois', {}) or {})
            existing['pois'] = pois
    return {zoneId: config.get('pois', {})
            for zoneId, config in zoneConfigs.items()}


class FakeInventory(object):
    def __init__(self):
        self.stock = {}

    def useItem(self, track, level):
        self.stock[(track, level)] = self.stock.get((track, level), 1) - 1

    def addItem(self, track, level):
        self.stock[(track, level)] = self.stock.get((track, level), 0) + 1
        return 1

    def addItemWithList(self, track, levelList):
        for level in levelList:
            self.addItem(track, level)
        return 1

    def makeNetString(self):
        return 'inventory'


class FakeExperience(object):
    def __init__(self):
        self.exp = [0] * ToontownBattleGlobals.NUM_GAG_TRACKS

    def getExp(self, track):
        return self.exp[track]

    def addExp(self, track, amount=1):
        self.exp[track] += amount

    def getNewGagIndexList(self, track, amount):
        return []

    def makeNetString(self):
        return 'experience'


class SimToon(object):
    """The subset of DistributedToonAI the quest path actually touches."""

    def __init__(self, doId=100000999):
        self.doId = doId
        self.zoneId = 2000
        self.quests = []
        self.questHistory = []
        self.rewardTier = BotQuests.STORY_START_TIER
        self.rewardHistory = []
        self.questCarryLimit = 2
        self.maxHp = 16
        self.hp = 16
        self.money = 40
        self.maxMoney = 40
        self.bankMoney = 0
        self.maxCarry = 20
        self.trackArray = [0] * ToontownBattleGlobals.NUM_GAG_TRACKS
        self.trackArray[ToontownBattleGlobals.THROW_TRACK] = 1
        self.trackArray[ToontownBattleGlobals.SQUIRT_TRACK] = 1
        self.trackProgressId = -1
        self.trackProgress = 0
        self.trackBonusLevel = [-1] * ToontownBattleGlobals.NUM_GAG_TRACKS
        self.cogParts = [0, 0, 0, 0]
        self.teleportZoneArray = []
        self.hoodsVisited = [2000]
        self.inventory = FakeInventory()
        self.experience = FakeExperience()
        self.cheesyEffect = (0, 0, 0)
        self.resistanceMessages = []
        self.fishCollection = ([], [], [])
        self.air = None

    # -- identity ---------------------------------------------------------
    def getDoId(self):
        return self.doId

    def getName(self):
        return 'Ladder Sim'

    def getGameAccess(self):
        return OTPGlobals.AccessFull

    def getFriendsList(self):
        # Bots make real friends, so the tutorial FriendQuest never applies.
        return [(100000001, 1)]

    def sendUpdate(self, field, args=None):
        pass

    def d_setInventory(self, netString):
        pass

    def b_setExperience(self, netString):
        pass

    # -- quests -----------------------------------------------------------
    def getQuests(self):
        flat = []
        for questDesc in self.quests:
            flat.extend(questDesc)
        return flat

    def b_setQuests(self, quests):
        self.quests = [list(questDesc) for questDesc in quests]

    def addQuest(self, quest, finalReward, recordHistory=1):
        self.quests.append(list(quest))
        self.b_setQuests(self.quests)
        if recordHistory and quest[0] != Quests.VISIT_QUEST_ID:
            history = [questId for questId in self.questHistory
                       if questId != Quests.VISIT_QUEST_ID]
            self.b_setQuestHistory(history + [quest[0]])
            if finalReward:
                self.b_setRewardHistory(self.rewardTier,
                                        self.rewardHistory + [finalReward])

    def removeQuest(self, questId, visitNpcId=None):
        for index, questDesc in enumerate(self.quests):
            if questDesc[0] == questId:
                del self.quests[index]
                self.b_setQuests(self.quests)
                return 1
        return 0

    def getQuest(self, questId):
        for questDesc in self.quests:
            if questDesc[0] == questId:
                return list(questDesc)
        return None

    def getQuestHistory(self):
        return list(self.questHistory)

    def b_setQuestHistory(self, history):
        self.questHistory = list(history)

    def getRewardHistory(self):
        return (self.rewardTier, list(self.rewardHistory))

    def b_setRewardHistory(self, tier, history):
        self.rewardTier = tier
        self.rewardHistory = list(history)

    def getRewardTier(self):
        return self.rewardTier

    def getQuestCarryLimit(self):
        return self.questCarryLimit

    def b_setQuestCarryLimit(self, limit):
        self.questCarryLimit = limit

    # -- rewards ----------------------------------------------------------
    def getMaxHp(self):
        return self.maxHp

    def b_setMaxHp(self, maxHp):
        self.maxHp = maxHp

    def getHp(self):
        return self.hp

    def toonUp(self, amount):
        self.hp = min(self.maxHp, self.hp + max(amount, 0))

    def getMoney(self):
        return self.money

    def addMoney(self, amount, applyMultiplier=True, applyJellybeanEvent=True):
        # DistributedToonAI.addMoney returns the delta actually granted; the
        # jellybean task bonus feeds that return value straight into a
        # comparison, so returning None here would only be a fixture bug.
        amount = int(round(amount))
        total = self.money + amount
        self.money = min(total, self.maxMoney)
        if total > self.maxMoney:
            self.bankMoney += total - self.maxMoney
        return amount

    def getMaxMoney(self):
        return self.maxMoney

    def getBankMoney(self):
        return self.bankMoney

    def b_setBankMoney(self, amount):
        self.bankMoney = amount

    def b_setMaxMoney(self, amount):
        self.maxMoney = amount

    def b_setMaxCarry(self, amount):
        self.maxCarry = amount

    def addTeleportAccess(self, zone):
        if zone not in self.teleportZoneArray:
            self.teleportZoneArray.append(zone)

    def getTeleportAccess(self):
        return list(self.teleportZoneArray)

    def getTrackAccess(self):
        return list(self.trackArray)

    def b_setTrackAccess(self, tracks):
        self.trackArray = list(tracks)

    def addTrackAccess(self, track):
        self.trackArray[track] = 1
        self.b_setTrackAccess(self.trackArray)

    def hasTrackAccess(self, track):
        return self.trackArray[track]

    def getTrackProgress(self):
        return [self.trackProgressId, self.trackProgress]

    def b_setTrackProgress(self, trackId, progress):
        self.trackProgressId = trackId
        self.trackProgress = progress

    def addTrackProgress(self, trackId, progressIndex):
        self.b_setTrackProgress(self.trackProgressId,
                                self.trackProgress | 1 << progressIndex - 1)

    def clearTrackProgress(self):
        self.b_setTrackProgress(-1, 0)

    def getTrackBonusLevel(self, track=None):
        if track is None:
            return list(self.trackBonusLevel)
        return self.trackBonusLevel[track]

    def b_setTrackBonusLevel(self, levels):
        self.trackBonusLevel = list(levels)

    def getCogParts(self):
        return list(self.cogParts)

    def b_setCogParts(self, parts):
        self.cogParts = list(parts)

    def hasCogPart(self, part, dept):
        from toontown.coghq import CogDisguiseGlobals
        dept = CogDisguiseGlobals.dept2deptIndex(dept)
        return 1 if self.cogParts[dept] & part else 0

    def giveCogPart(self, part, dept):
        from toontown.coghq import CogDisguiseGlobals
        dept = CogDisguiseGlobals.dept2deptIndex(dept)
        parts = self.getCogParts()
        parts[dept] = parts[dept] | part
        self.b_setCogParts(parts)

    def b_setCheesyEffect(self, effect, hoodId, expire):
        self.cheesyEffect = (effect, hoodId, expire)

    def getResistanceMessages(self):
        return list(self.resistanceMessages)

    def setResistanceMessages(self, messages):
        self.resistanceMessages = list(messages)

    def b_setResistanceMessages(self, messages):
        self.resistanceMessages = list(messages)

    def getHoodsVisited(self):
        return list(self.hoodsVisited)

    def b_setHoodsVisited(self, hoods):
        self.hoodsVisited = list(hoods)


class SimNpc(object):
    """A quest-giving/receiving NPC with the AI-side movie calls stubbed."""

    def __init__(self, npcId, hq=False, zoneId=0):
        self.npcId = npcId
        self.hq = hq
        self.zoneId = zoneId
        self.trackChoice = None

    def getNpcId(self):
        return self.npcId

    def getHq(self):
        return self.hq

    def getTailor(self):
        return False

    def getZoneId(self):
        return self.zoneId

    def getPositiveHp(self):
        return 15

    # Movie / GUI side effects the AI would push at a client.
    def assignQuest(self, avId, questId, rewardId, toNpcId):
        pass

    def completeQuest(self, avId, questId, rewardId, payload=None):
        pass

    def incompleteQuest(self, avId, questId, status, toNpcId):
        pass

    def presentQuestChoice(self, avId, quests):
        pass

    def cancelChoseQuest(self, avId):
        pass

    def presentTrackChoice(self, avId, questId, tracks):
        self.trackChoice = (avId, questId, list(tracks))

    def cancelChoseTrack(self, avId):
        self.trackChoice = None

    def rejectAvatar(self, avId):
        pass

    def freeAvatar(self, avId):
        pass


class SimAir(object):
    def __init__(self, toon):
        self.doId2do = {toon.doId: toon}
        self.questManager = None
        self.botManager = None
        self.dataFolder = 'data/'

    def writeServerEvent(self, *args):
        pass


def describeFillerPool(toon):
    """Why a stalled tier ran out of offers, in filler-pool terms."""
    tier = toon.getRewardTier()
    questHistory = set(toon.getQuestHistory() or ())
    pool = Quests.Tier2Reward2QuestsDict.get(tier, {}).get(Quests.Any, ())
    available = [questId for questId in pool if questId not in questHistory]
    tierQuests = Quests.Tier2QuestsDict.get(tier, [])
    unusedInTier = [questId for questId in tierQuests
                    if questId not in questHistory]
    return ('filler pool %s/%s unused, %s required reward(s) still need it, '
            'headroom %s; %s/%s of the whole tier unused, %s accepted so far'
            % (len(available), len(pool),
               BotQuests._requiredRewardsNeedingFiller(toon),
               BotQuests.fillerPoolHeadroom(toon),
               len(unusedInTier), len(tierQuests), len(questHistory)))


def npcForTurnIn(toNpcId, hoodZone, npcCache):
    """The NPC object a bot would actually hand this task to."""
    if toNpcId in (Quests.ToonHQ, Quests.Any, Quests.Same):
        toNpcId = BotQuests.hqOfficerIdForHood(hoodZone)
        return npcCache.setdefault(toNpcId, SimNpc(toNpcId, hq=True))
    return npcCache.setdefault(toNpcId, SimNpc(toNpcId, hq=False))


def runHood(hoodZone, poiSets, toon, air, trace=False):
    """Play a bot through every tier owned by ``hoodZone``.

    Returns ``(graduated, report)`` where report describes the stall if any.
    """
    questManager = air.questManager
    pois = poiSets.get(hoodZone, {})
    hqNpcId = BotQuests.hqOfficerIdForHood(hoodZone)
    if hqNpcId is None:
        return False, 'no HQ officer NPC found for playground %s' % hoodZone
    npcCache = {hqNpcId: SimNpc(hqNpcId, hq=True)}
    officer = npcCache[hqNpcId]
    turnIns = 0

    while (BotQuests.hoodForRewardTier(toon.getRewardTier()) == hoodZone
           and not BotQuests.storyCycleFinished(toon.getRewardTier())):
        tier = toon.getRewardTier()
        if turnIns > MAX_TURNINS_PER_TIER:
            return False, ('playground %s tier %s exceeded %s turn-ins'
                           % (hoodZone, tier, MAX_TURNINS_PER_TIER))

        # 1. Ask the officer for work, the way BotBrain does: reroll a whole
        #    offer set the policy rejects, then give up on this visit.
        if questManager.needsQuest(toon):
            excludes = []
            accepted = False
            for _attempt in range(QUEST_OFFER_REROLLS + 1):
                offers = questManager.getNextQuestIds(
                    officer, toon, excludeQuestIds=tuple(excludes))
                if not offers:
                    break
                choice = BotQuests.chooseQuest(toon, offers, hoodZone, pois)
                if choice is None:
                    excludes.extend(offer[0] for offer in offers)
                    continue
                questManager.avatarChoseQuest(toon.doId, officer, *choice)
                BotQuests.completeSilentlySkippedTasks(toon, None)
                accepted = True
                if trace:
                    print('      + tier %s took %s quest %s (%s) reward %s '
                          '-> npc %s [headroom %s, offers %s]'
                          % (tier,
                             'FORFUN' if Quests.isQuestJustForFun(
                                 choice[0], choice[1]) else 'story ',
                             choice[0],
                             Quests.getQuestClass(choice[0]).__name__,
                             choice[1], choice[2],
                             BotQuests.fillerPoolHeadroom(toon),
                             [(offer[0], offer[1]) for offer in offers]))
                break
            if not accepted and not toon.quests:
                remaining = Quests.getNextRewards(
                    Quests.getNumChoices(tier), tier, toon)
                return False, (
                    'playground %s tier %s: every offer set was rejected with '
                    'an empty task book (next required rewards %s, %s reward(s) '
                    'still owed; %s)' % (hoodZone, tier, remaining[:4],
                                         len(remaining),
                                         describeFillerPool(toon)))

        if not toon.quests:
            return False, ('playground %s tier %s: no task in the book and no '
                           'acceptable offer' % (hoodZone, tier))

        # 2. Bots do the objective out in the world; the sim grants it.
        questManager.completeAllQuestsMagically(toon)

        # 3. Hand the finished task to its own destination NPC.
        questDesc = toon.quests[0]
        questId, _fromNpc, toNpcId, _rewardId, _progress = questDesc
        destination = npcForTurnIn(toNpcId, hoodZone, npcCache)
        beforeTier = toon.getRewardTier()
        questManager.completeQuest(toon, destination, questId)
        turnIns += 1

        # A track-choice turn-in waits for the player's pick; make one.
        if destination.trackChoice:
            _avId, choiceQuestId, tracks = destination.trackChoice
            destination.trackChoice = None
            questManager.avatarChoseTrack(
                toon.doId, destination, choiceQuestId, tracks[0])

        if toon.getRewardTier() != beforeTier and trace:
            print('    -> tier %s complete, now tier %s (playground %s)'
                  % (beforeTier, toon.getRewardTier(),
                     BotQuests.hoodForRewardTier(toon.getRewardTier())))

    return True, 'graduated after %s turn-in(s)' % turnIns


def testPoiConfigPresent(poiSets):
    print('\nPlayground POI configuration')
    for hoodZone in BotQuests.HOOD_ORDER:
        pois = poiSets.get(hoodZone, {})
        check('playground %s has a POI set with an HQ' % hoodZone,
              bool(pois) and any(poi.get('kind') == 'hq'
                                 for poi in pois.values()),
              '%s poi(s): %s' % (len(pois), sorted(pois)[:8]))


def makeStartingBot(seedTraining=True):
    """A travelling bot exactly as BotQuests.resetToFreshTtc leaves it."""
    toon = SimToon()
    air = SimAir(toon)
    toon.air = air
    air.questManager = QuestManagerAI.QuestManagerAI(air)
    if seedTraining:
        BotQuests.ensureTrackTraining(toon)
    return toon, air


def testUnseededTierStall(poiSets):
    """The failure mode this whole check exists for: a bot that joins the
    storyline without a gag track in training can never finish a tier whose
    required rewards include animation frames."""
    print('\nUnseeded gag training (regression)')
    toon, air = makeStartingBot(seedTraining=False)
    check('the first bot story tier does require gag training frames',
          BotQuests.tierNeedsTrackTraining(BotQuests.STORY_START_TIER),
          'tier %s' % BotQuests.STORY_START_TIER)
    graduated, report = runHood(2000, poiSets, toon, air)
    check('a bot with no track in training stalls in Toontown Central',
          not graduated, report)


def testStoryLadder(poiSets):
    print('\nFull TTC-to-DDL story ladder')
    toon, air = makeStartingBot()
    check('a fresh bot starts the story already training a gag track',
          toon.getTrackProgress()[0] != -1,
          'track %s' % toon.getTrackProgress())

    for hoodZone in BotQuests.HOOD_ORDER:
        startTier = toon.getRewardTier()
        graduated, report = runHood(hoodZone, poiSets, toon, air, TRACE)
        check('a bot completes playground %s (tier %s) and moves on'
              % (hoodZone, startTier), graduated, report)
        if not graduated:
            print('      stalled holding %s task(s): %s'
                  % (len(toon.quests), toon.quests))
            print('      reward history: %s' % (toon.getRewardHistory(),))
            return
        print('      %s' % report)

    check('the ladder ends by recycling at the DDL story end tier',
          BotQuests.storyCycleFinished(toon.getRewardTier())
          or toon.getRewardTier() >= BotQuests.STORY_END_TIER,
          'final tier %s' % toon.getRewardTier())


def testRequiredRewardReachability(poiSets):
    """Per-tier check: can any offerable task carrying each required reward
    actually be accepted by the bot policy in that playground?"""
    print('\nRequired reward acceptability per playground')
    blocked = []
    for hoodZone in BotQuests.HOOD_ORDER:
        pois = poiSets.get(hoodZone, {})
        hqNpcId = BotQuests.hqOfficerIdForHood(hoodZone)
        officer = SimNpc(hqNpcId, hq=True)
        tier = BotQuests.HOOD_TIERS[hoodZone]
        nextHoodTier = (BotQuests.HOOD_TIERS.get(
            BotQuests.HOOD_ORDER[BotQuests.HOOD_ORDER.index(hoodZone) + 1])
            if hoodZone != BotQuests.HOOD_ORDER[-1]
            else BotQuests.STORY_END_TIER + 1)
        for tier in range(tier, nextHoodTier):
            if not Quests.rewardTierExists(tier):
                continue
            for rewardId in sorted(set(Quests.getRewardsInTier(tier)),
                                   key=repr):
                byReward = Quests.Tier2Reward2QuestsDict.get(tier, {})
                # Only fall back to the shared filler pool when the reward has
                # no dedicated quests of its own.  Quests.chooseMatchingQuest
                # never reaches the Any bucket while the dedicated list has a
                # single valid entry, so counting Any here would hide a reward
                # whose own quests a bot can never accept.
                candidates = list(byReward.get(rewardId, ()))
                if isinstance(rewardId, int) and 800 < rewardId < 900:
                    # Frame rewards are deliberately remapped onto the filler
                    # pool unless the themed fishing task applies.
                    candidates.extend(byReward.get(Quests.Any, ()))
                elif not candidates:
                    candidates.extend(byReward.get(Quests.Any, ()))
                if not candidates:
                    blocked.append((hoodZone, tier, rewardId, 'no quests'))
                    continue
                ok = False
                for questId in candidates:
                    toNpcId = Quests.getQuestToNpcId(questId)
                    if toNpcId == Quests.Any:
                        toNpcId = 2003
                    elif toNpcId == Quests.Same:
                        toNpcId = Quests.ToonHQ
                    probe = SimToon()
                    probe.rewardTier = tier
                    BotQuests.ensureTrackTraining(probe)
                    if BotQuests.scoreQuestChoice(
                            probe, [questId, rewardId, toNpcId],
                            hoodZone, pois) > 0:
                        ok = True
                        break
                if not ok:
                    blocked.append((hoodZone, tier, rewardId, 'all rejected'))
    for entry in blocked:
        print('      blocked: playground %s tier %s reward %s (%s)' % entry)
    check('every required reward in every story tier has at least one '
          'acceptable task', not blocked, '%s blocked' % len(blocked))


def main():
    poiSets = loadPoiSets()
    print('Bot story-ladder simulation (POI sets for %s zone(s))'
          % len(poiSets))
    testPoiConfigPresent(poiSets)
    testRequiredRewardReachability(poiSets)
    testUnseededTierStall(poiSets)
    testStoryLadder(poiSets)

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
