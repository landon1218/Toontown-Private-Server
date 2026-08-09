"""Offline checks for cohort playgrounds and the Sellbot HQ arc.

Covers the three pieces that decide where the travelling cast lives and what
the Daisy Gardens half of it does with its time:

  * the population split (config/bot_waypoints.json "population" weights) adds
    up to the roster exactly and matches the configured shares
  * a bot restarted in a playground lands on that playground's first tier with
    a matching loadout, an empty book, and travel history that reaches it
  * tier progress agrees with the real Quests.avatarHasAllRequiredRewards, so
    "close to the end of the task line" means what it says
  * the Sellbot HQ arc walks Factory -> merits -> VP and stops after the
    configured number of VP runs (and never stops for a grinder)

No server, no district, no database.

    ppython tools/test_bot_cohorts.py
"""

import json
import os
import sys
import types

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
sys.modules.setdefault('otp.ai.AIBaseGlobal',
                       types.ModuleType('otp.ai.AIBaseGlobal'))

from toontown.bots import BotQuests
from toontown.bots import BotSellbotHQ
from toontown.coghq import CogDisguiseGlobals
from toontown.quest import Quests
from toontown.suit import SuitDNA
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals

FAILURES = []

# What Configrc.prc / bot_waypoints.json are meant to produce.
EXPECTED_SHARES = {
    ToontownGlobals.ToontownCentral: 0.20,
    ToontownGlobals.DonaldsDock: 0.20,
    ToontownGlobals.MinniesMelodyland: 0.10,
    ToontownGlobals.DaisyGardens: 0.50,
}


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' %
          (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


def configuredWeights():
    """The population weights BotManagerAI.__spawnZoneWeights would build."""
    merged = {}
    for path in ('config/bot_waypoints_auto.json', 'config/bot_waypoints.json'):
        if not os.path.exists(path):
            continue
        with open(path, 'r', encoding='utf-8') as handle:
            data = json.load(handle)
        for zoneKey, zoneConfig in data.items():
            if isinstance(zoneConfig, dict):
                merged.setdefault(zoneKey, {}).update(zoneConfig)
    weights = []
    for zoneKey, zoneConfig in merged.items():
        try:
            zoneId = int(zoneKey)
        except ValueError:
            continue
        if not zoneConfig.get('nodes'):
            continue
        weight = float(zoneConfig.get('population', 1.0))
        if weight > 0:
            weights.append((zoneId, weight))
    return sorted(weights)


# --------------------------------------------------------------------------
# A Toon just complete enough for the reward/disguise paths under test.

class SimToon(object):
    def __init__(self, doId=100000777):
        self.doId = doId
        self.zoneId = ToontownGlobals.DaisyGardens
        self.rewardTier = BotQuests.STORY_START_TIER
        self.rewardHistory = []
        self.cogParts = [0, 0, 0, 0]
        self.cogMerits = [0, 0, 0, 0]
        self.cogTypes = [0, 0, 0, 0]
        self.cogLevels = [0, 0, 0, 0]
        self.trackArray = [0] * ToontownBattleGlobals.NUM_GAG_TRACKS
        self.trackProgressId = -1
        self.trackProgress = 0

    def getDoId(self):
        return self.doId

    def getName(self):
        return 'Cohort Sim'

    def getRewardTier(self):
        return self.rewardTier

    def getRewardHistory(self):
        return (self.rewardTier, list(self.rewardHistory))

    def b_setRewardHistory(self, tier, history):
        self.rewardTier = tier
        self.rewardHistory = list(history)

    def getCogParts(self):
        return list(self.cogParts)

    def b_setCogParts(self, parts):
        self.cogParts = list(parts)

    def hasCogPart(self, part, dept):
        dept = CogDisguiseGlobals.dept2deptIndex(dept)
        return 1 if self.cogParts[dept] & part else 0

    def getCogMerits(self):
        return list(self.cogMerits)

    def b_setCogMerits(self, merits):
        self.cogMerits = list(merits)

    def getCogTypes(self):
        return list(self.cogTypes)

    def getCogLevels(self):
        return list(self.cogLevels)

    def getTrackAccess(self):
        return list(self.trackArray)

    def getTrackProgress(self):
        return [self.trackProgressId, self.trackProgress]

    def readyForPromotion(self, dept):
        merits = self.getCogMerits()[dept]
        return merits >= CogDisguiseGlobals.getTotalMerits(self, dept)

    def sendUpdate(self, field, args=None):
        pass


def testPopulationSplit():
    print('Population split (config/bot_waypoints.json weights)')
    weights = configuredWeights()
    byZone = dict(weights)
    check('every requested playground carries a weight',
          set(byZone) == set(EXPECTED_SHARES),
          'weighted %s, expected %s'
          % (sorted(byZone), sorted(EXPECTED_SHARES)))
    total = sum(byZone.values()) or 1.0
    for zone, share in sorted(EXPECTED_SHARES.items()):
        actual = byZone.get(zone, 0.0) / total
        check('playground %s share is %.0f%%' % (zone, share * 100),
              abs(actual - share) < 0.005, 'got %.1f%%' % (actual * 100))

    for rosterSize in (1, 7, 72, 105, 210):
        counts = BotQuests.cohortCounts(weights, rosterSize)
        check('roster of %s splits with none lost' % rosterSize,
              sum(counts.values()) == rosterSize,
              'split %s' % sorted(counts.items()))
    counts = BotQuests.cohortCounts(weights, 105)
    check('105 bots split 21/21/10/53 (rounding favours the biggest share)',
          counts == {2000: 21, 1000: 21, 4000: 10, 5000: 53},
          '%s' % sorted(counts.items()))
    check('the split is stable across calls',
          BotQuests.cohortCounts(weights, 105) == counts)


def testHoodRestart():
    print('Restarting a bot in its own playground')
    for hood in (ToontownGlobals.ToontownCentral, ToontownGlobals.DonaldsDock,
                 ToontownGlobals.MinniesMelodyland,
                 ToontownGlobals.DaisyGardens):
        expected = BotQuests.HOOD_TIERS[hood]
        check('playground %s starts at tier %s' % (hood, expected),
              BotQuests.hoodForRewardTier(expected) == hood,
              'tier %s belongs to %s'
              % (expected, BotQuests.hoodForRewardTier(expected)))
        visited = BotQuests.hoodsUpTo(hood)
        check('playground %s travel history ends there' % hood,
              visited and visited[-1] == hood
              and ToontownGlobals.ToontownCentral in visited,
              '%s' % visited)
        loadout = BotQuests.buildHoodLoadout(hood)
        low, high = BotQuests.HOOD_LAFF[hood]
        check('playground %s loadout laff is in its band' % hood,
              low <= loadout['maxHp'] <= high,
              '%s laff (band %s..%s)' % (loadout['maxHp'], low, high))
        check('playground %s loadout carries its tier' % hood,
              loadout['tier'] == expected)


def testLastTierOfHood():
    print('End of a playground storyline')
    for hood in BotQuests.HOOD_ORDER[:5]:
        band = [tier for tier in range(0, BotQuests.STORY_END_TIER + 1)
                if BotQuests.hoodForRewardTier(tier) == hood]
        for tier in band[:-1]:
            check('playground %s tier %s is not the last' % (hood, tier),
                  not BotQuests.isLastTierOfHood(tier))
        check('playground %s ends at tier %s' % (hood, band[-1]),
              BotQuests.isLastTierOfHood(band[-1]))


def testTierRewardProgress():
    """Progress must agree with the real tier-completion test at both ends."""
    print('Task-line progress tracking')
    for tier in (BotQuests.HOOD_TIERS[ToontownGlobals.ToontownCentral],
                 BotQuests.HOOD_TIERS[ToontownGlobals.DonaldsDock],
                 BotQuests.HOOD_TIERS[ToontownGlobals.DaisyGardens],
                 BotQuests.HOOD_TIERS[ToontownGlobals.MinniesMelodyland]):
        toon = SimToon()
        toon.b_setRewardHistory(tier, [])
        done, total = BotQuests.tierRewardProgress(toon)
        check('tier %s starts at 0/%s' % (tier, total), done == 0 and total > 0,
              '%s/%s' % (done, total))

        # Award exactly what the tier asks for, in the form it lands in a real
        # reward history, and the progress must read as finished.
        history = []
        for rewardId in Quests.getRewardsInTier(tier):
            if rewardId == 900:
                history.append(901)
            elif isinstance(rewardId, int) and 800 < rewardId < 900:
                history.append(1000 + ToontownBattleGlobals.THROW_TRACK * 100
                               + (rewardId - 800))
            else:
                history.append(Quests.transformReward(rewardId, toon))
        toon.b_setRewardHistory(tier, history)
        done, total = BotQuests.tierRewardProgress(toon)
        check('tier %s reads finished at %s/%s' % (tier, done, total),
              done == total,
              'real check says %s'
              % Quests.avatarHasAllRequiredRewards(toon, tier))
        check('tier %s agrees with avatarHasAllRequiredRewards' % tier,
              bool(Quests.avatarHasAllRequiredRewards(toon, tier))
              == (done == total))
        check('tier %s fraction is 1.0' % tier,
              abs(BotQuests.tierRewardFraction(toon) - 1.0) < 1e-9)


def testArcStages():
    print('Sellbot HQ arc')
    dept = SuitDNA.suitDepts.index('s')
    toon = SimToon()
    target = 3

    check('a bare Toon starts at the Factory',
          BotSellbotHQ.stageFor(toon, 0, target) == BotSellbotHQ.FACTORY)
    parts = BotSellbotHQ.partsRemaining(toon)
    check('the disguise needs every part to begin with', parts > 0,
          '%s part(s)' % parts)

    # One Foreman victory per part, exactly as CogSuitManagerAI awards them.
    runs = 0
    while not BotSellbotHQ.suitComplete(toon) and runs < 40:
        for partTypeId in range(len(CogDisguiseGlobals.PartsQueryMasks)):
            nextPart = CogDisguiseGlobals.getNextPart(
                toon.getCogParts(), partTypeId, dept)
            if nextPart:
                cogParts = toon.getCogParts()
                cogParts[dept] |= nextPart
                toon.b_setCogParts(cogParts)
                break
        runs += 1
    check('the disguise completes in %s Factory run(s)' % runs,
          BotSellbotHQ.suitComplete(toon) and runs == parts,
          'expected %s, took %s' % (parts, runs))

    check('a complete disguise moves on to merits',
          BotSellbotHQ.stageFor(toon, 0, target) == BotSellbotHQ.MERITS,
          '%s merit(s) owed' % BotSellbotHQ.meritsRemaining(toon))
    spec = BotSellbotHQ.arcSpec(toon, 0, target)
    check('the merit stage is still a Factory run',
          spec and spec.get('facilityId') == ToontownGlobals.SellbotFactoryInt
          and spec.get('sellbotArc'), '%s' % spec)

    merits = toon.getCogMerits()
    merits[dept] = CogDisguiseGlobals.getTotalMerits(toon, dept)
    toon.b_setCogMerits(merits)
    check('full merits move on to the VP',
          BotSellbotHQ.stageFor(toon, 0, target) == BotSellbotHQ.VP)
    spec = BotSellbotHQ.arcSpec(toon, 0, target)
    check('the VP stage is a Cog boss run',
          spec and spec.get('objective') == BotSellbotHQ.SELLBOT_VP
          and spec.get('sellbotArc'), '%s' % spec)

    check('the arc ends after the configured VP runs',
          BotSellbotHQ.stageFor(toon, target, target) == BotSellbotHQ.DONE)
    check('a finished arc offers nothing further',
          BotSellbotHQ.arcSpec(toon, target, target) is None)
    check('a grinder never finishes',
          BotSellbotHQ.stageFor(toon, 999, 0) == BotSellbotHQ.VP)

    # Beating the VP spends the merits, which sends the bot back for more.
    merits = toon.getCogMerits()
    merits[dept] = 0
    toon.b_setCogMerits(merits)
    check('a spent promotion sends the bot back to the Factory',
          BotSellbotHQ.stageFor(toon, 1, target) == BotSellbotHQ.MERITS,
          BotSellbotHQ.describe(toon, 1, target))


def testArcThreshold():
    print('Arc entry point in the Daisy Gardens task line')
    tier = BotQuests.HOOD_TIERS[ToontownGlobals.DaisyGardens]
    required = list(Quests.getRewardsInTier(tier))
    toon = SimToon()

    def historyFor(count):
        history = []
        for rewardId in required[:count]:
            if rewardId == 900:
                history.append(901)
            elif isinstance(rewardId, int) and 800 < rewardId < 900:
                history.append(1000 + ToontownBattleGlobals.THROW_TRACK * 100
                               + (rewardId - 800))
            else:
                history.append(Quests.transformReward(rewardId, toon))
        return history

    toon.b_setRewardHistory(tier, historyFor(0))
    check('a fresh Daisy Gardens Toon is not ready for Sellbot HQ',
          not BotSellbotHQ.taskLineReady(toon))
    half = len(required) // 2
    toon.b_setRewardHistory(tier, historyFor(half))
    check('half way through the line is not ready either',
          not BotSellbotHQ.taskLineReady(toon),
          '%.0f%%' % (BotQuests.tierRewardFraction(toon) * 100))
    toon.b_setRewardHistory(tier, historyFor(len(required)))
    check('a finished line is ready', BotSellbotHQ.taskLineReady(toon),
          '%.0f%%' % (BotQuests.tierRewardFraction(toon) * 100))

    # The threshold has to be reachable: find where it actually trips.
    trip = None
    for count in range(len(required) + 1):
        toon.b_setRewardHistory(tier, historyFor(count))
        if BotSellbotHQ.taskLineReady(toon):
            trip = count
            break
    check('the arc opens before the line is over',
          trip is not None and trip < len(required),
          'opens at %s of %s required reward(s)' % (trip, len(required)))


def main():
    testPopulationSplit()
    testHoodRestart()
    testLastTierOfHood()
    testTierRewardProgress()
    testArcStages()
    testArcThreshold()
    print()
    if FAILURES:
        print('%s check(s) FAILED:' % len(FAILURES))
        for label in FAILURES:
            print('  - %s' % label)
        return 1
    print('All cohort / Sellbot HQ arc checks passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
