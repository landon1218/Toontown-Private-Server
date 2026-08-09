"""Offline regression checks for bot decision making.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_decisions.py

Covers BotDecisions (taste, boredom, mood, and the sampler that replaced the
old fixed priority ladder) and BotBrain.__collectNeeds, which is where game
state is turned into the numbers the sampler reads.

The safety property worth caring about most is the last one: a Toon that
cannot fight must still always go and restock.  Preference is allowed to make
a Toon interesting; it is not allowed to make it useless.
"""

import collections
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

from toontown.bots import BotDecisions as D


FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


def draws(needs, prefs, recent, mood, count=3000, now=1000.0, chores=()):
    picks = collections.Counter()
    for _ in range(count):
        picks[D.chooseActivity(needs, prefs, recent, mood, now,
                               chores=chores)] += 1
    return {kind: value / float(count) for kind, value in picks.items()}


# A middling situation: nothing is urgent and most things are possible.
NEUTRAL = {D.RESTOCK: 0.15, D.FISH: 0.0, D.HUNT: 0.30,
           D.TURN_IN: 0.0, D.ROAM: 0.0, D.BUILDING: 0.0}


def sampleOfEachArchetype():
    found = {}
    for i in range(6000):
        avId = 100000000 + i
        name = D.archetypeFor(avId)
        found.setdefault(name, avId)
        if len(found) == len(D.ARCHETYPES):
            break
    return found


# --------------------------------------------------------------------- #

def testArchetypes():
    print('\nTaste')
    counts = collections.Counter(D.archetypeFor(100000000 + i)
                                 for i in range(4000))
    for name, weight, _bias in D.ARCHETYPES:
        share = counts[name] / 4000.0
        check('%s appears at roughly its configured share' % name,
              abs(share - weight) < 0.04,
              '%.0f%% (configured %.0f%%)' % (share * 100, weight * 100))

    check('archetype is stable for an avatar',
          D.archetypeFor(100000042) == D.archetypeFor(100000042))
    check('preferences are stable for an avatar',
          D.preferencesFor(100000042) == D.preferencesFor(100000042))

    # Two Toons of one archetype must not be identical copies.
    sameKind = [avId for avId in range(100000000, 100000400)
                if D.archetypeFor(avId) == 'grinder'][:2]
    check('two Toons of the same archetype still differ',
          D.preferencesFor(sameKind[0]) != D.preferencesFor(sameKind[1]))


def testArchetypesChooseDifferently():
    print('\nDifferent Toons want different things')
    found = sampleOfEachArchetype()
    results = {}
    for name, avId in found.items():
        results[name] = draws(NEUTRAL, D.preferencesFor(avId), [],
                              D.newMood())

    check('a grinder mostly goes fighting',
          results['grinder'].get(D.HUNT, 0) > 0.45,
          'hunt %.0f%%' % (results['grinder'].get(D.HUNT, 0) * 100))
    check('an angler mostly goes fishing',
          results['angler'].get(D.FISH, 0) > 0.45,
          'fish %.0f%%' % (results['angler'].get(D.FISH, 0) * 100))
    check('a drifter mostly just wanders',
          results['drifter'].get(D.ROAM, 0) > 0.30,
          'roam %.0f%%' % (results['drifter'].get(D.ROAM, 0) * 100))
    check('a completionist leans on its task',
          results['completionist'].get(D.TURN_IN, 0) >
          results['angler'].get(D.TURN_IN, 0),
          '%.0f%% vs %.0f%%'
          % (results['completionist'].get(D.TURN_IN, 0) * 100,
             results['angler'].get(D.TURN_IN, 0) * 100))
    check('an angler fishes far more than a grinder does',
          results['angler'].get(D.FISH, 0) >
          results['grinder'].get(D.FISH, 0) * 4,
          '%.0f%% vs %.0f%%' % (results['angler'].get(D.FISH, 0) * 100,
                                results['grinder'].get(D.FISH, 0) * 100))

    # The whole point of sampling rather than maximising.
    check('even a decided Toon is not perfectly predictable',
          results['grinder'].get(D.HUNT, 0) < 0.90,
          'hunt %.0f%%' % (results['grinder'].get(D.HUNT, 0) * 100))


def testBoredom():
    print('\nBoredom')
    found = sampleOfEachArchetype()
    avId = found['angler']
    prefs = D.preferencesFor(avId)

    fresh = draws(NEUTRAL, prefs, [], D.newMood())
    repeated = [(D.FISH, 700.0), (D.FISH, 820.0), (D.FISH, 940.0)]
    bored = draws(NEUTRAL, prefs, repeated, D.newMood())
    check('doing the same thing repeatedly makes it less appealing',
          bored.get(D.FISH, 0) < fresh.get(D.FISH, 0) * 0.75,
          '%.0f%% after three, from %.0f%%'
          % (bored.get(D.FISH, 0) * 100, fresh.get(D.FISH, 0) * 100))
    check('a bored Toon is still allowed to do it again',
          bored.get(D.FISH, 0) > 0.05,
          '%.0f%%' % (bored.get(D.FISH, 0) * 100))

    stale = [(D.FISH, 10.0), (D.FISH, 20.0), (D.FISH, 30.0)]
    aged = draws(NEUTRAL, prefs, stale, D.newMood())
    check('errands outside the window stop counting',
          abs(aged.get(D.FISH, 0) - fresh.get(D.FISH, 0)) < 0.06,
          '%.0f%% vs fresh %.0f%%' % (aged.get(D.FISH, 0) * 100,
                                      fresh.get(D.FISH, 0) * 100))
    check('boredom is bounded',
          D.boredomFor(D.FISH, [(D.FISH, 999.0)] * 40, 1000.0) <= D.BOREDOM_MAX)


def testMood():
    print('\nMood')
    found = sampleOfEachArchetype()
    avId = found['grinder']
    prefs = D.preferencesFor(avId)

    confident = D.newMood()
    confident['confidence'] = 0.85
    beaten = D.newMood()
    beaten['confidence'] = -0.90

    good = draws(NEUTRAL, prefs, [], confident)
    bad = draws(NEUTRAL, prefs, [], beaten)
    check('a beaten Toon picks fewer fights',
          bad.get(D.HUNT, 0) < good.get(D.HUNT, 0) * 0.85,
          'hunt %.0f%% vs %.0f%%' % (bad.get(D.HUNT, 0) * 100,
                                     good.get(D.HUNT, 0) * 100))
    check('a beaten Toon drifts to safer things',
          (bad.get(D.ROAM, 0) + bad.get(D.FISH, 0)) >
          (good.get(D.ROAM, 0) + good.get(D.FISH, 0)),
          'safe %.0f%% vs %.0f%%'
          % ((bad.get(D.ROAM, 0) + bad.get(D.FISH, 0)) * 100,
             (good.get(D.ROAM, 0) + good.get(D.FISH, 0)) * 100))

    print('\nMood accounting')
    mood = D.newMood()
    D.applyOutcome(mood, 'win', 0.0)
    check('a win lifts confidence', mood['confidence'] > 0.0,
          '%+.2f' % mood['confidence'])
    mood = D.newMood()
    D.applyOutcome(mood, 'defeat', 0.0)
    check('a defeat drops it further than a win lifts it',
          mood['confidence'] < -0.5, '%+.2f' % mood['confidence'])
    check('confidence is clamped',
          all(-1.0 <= D.applyOutcome(D.newMood(), 'defeat', 0.0)['confidence']
              for _ in range(1)))
    piled = D.newMood()
    for _ in range(20):
        D.applyOutcome(piled, 'defeat', 0.0)
    check('confidence cannot run away downward',
          piled['confidence'] >= -1.0, '%+.2f' % piled['confidence'])

    # Regression: updatedAt of exactly 0.0 is falsy.  An `or now` here pinned
    # elapsed to zero and mood never decayed at all.
    decayed = D.newMood()
    D.applyOutcome(decayed, 'defeat', 0.0)
    start = decayed['confidence']
    probe = dict(decayed)
    D.decayMood(probe, 420.0)
    check('mood decays from a frame time of exactly zero',
          abs(probe['confidence']) < abs(start) * 0.75,
          '%+.2f -> %+.2f over one half-life' % (start, probe['confidence']))
    probe = dict(decayed)
    D.decayMood(probe, 4000.0)
    check('mood returns to neutral eventually',
          abs(probe['confidence']) < 0.05, '%+.2f' % probe['confidence'])


def testHardNeeds():
    print('\nHard needs override taste')
    found = sampleOfEachArchetype()
    for name, avId in found.items():
        prefs = D.preferencesFor(avId)
        needs = dict(NEUTRAL)
        needs[D.RESTOCK] = 1.8      # empty pouch
        picks = draws(needs, prefs, [], D.newMood(), count=400)
        check('%s with no gags always restocks' % name,
              picks.get(D.RESTOCK, 0) == 1.0,
              '%.0f%%' % (picks.get(D.RESTOCK, 0) * 100))

    # Even a Toon that hates the errand and is thoroughly bored of it.
    avId = found['angler']
    needs = dict(NEUTRAL)
    needs[D.RESTOCK] = 1.8
    spam = [(D.RESTOCK, 990.0)] * 8
    picks = draws(needs, D.preferencesFor(avId), spam, D.newMood(), count=400)
    check('boredom cannot talk a Toon out of a hard need',
          picks.get(D.RESTOCK, 0) == 1.0)

    # Competing walls resolve by severity.
    needs = {D.RESTOCK: 1.6, D.QUEST: 1.9}
    picks = draws(needs, D.preferencesFor(avId), [], D.newMood(), count=400)
    check('the more severe wall wins', picks.get(D.QUEST, 0) == 1.0)


def testSamplerSafety():
    print('\nSampler safety')
    prefs = D.preferencesFor(100000001)
    check('no eligible errands returns None',
          D.chooseActivity({}, prefs, [], D.newMood(), 1000.0) is None)
    check('None values are not eligible',
          D.chooseActivity({D.HUNT: None}, prefs, [], D.newMood(), 1000.0)
          is None)

    only = draws({D.ROAM: 0.0}, prefs, [], D.newMood(), count=200)
    check('a single option is always chosen', only.get(D.ROAM, 0) == 1.0)

    picks = draws(NEUTRAL, prefs, [], D.newMood(), count=2000)
    check('the sampler never invents an ineligible errand',
          set(picks) <= set(NEUTRAL), sorted(picks))
    check('every eligible errand stays reachable',
          len(picks) >= 4, '%d of %d seen' % (len(picks), len(NEUTRAL)))

    # Wildly negative scores must not produce a zero-weight blow-up.
    hated = {kind: -5.0 for kind in NEUTRAL}
    picks = draws(hated, prefs, [], D.newMood(), count=200)
    check('uniformly awful options still yield a choice',
          sum(picks.values()) > 0.99)


def testCommitment():
    print('\nCommitment')
    for kind in (D.HUNT, D.FISH, D.ROAM, D.BUILDING):
        values = [D.commitmentFor(kind, 100000005) for _ in range(500)]
        check('%s commitment stays positive and bounded' % kind,
              min(values) > 0.0 and max(values) < 900.0,
              '%.0f-%.0fs' % (min(values), max(values)))
    check('a building is committed to for longer than a stroll',
          D.COMMITMENT_SECONDS[D.BUILDING] > D.COMMITMENT_SECONDS[D.ROAM])

    patient = [D.commitmentFor(D.HUNT, avId) for avId in
               range(100000000, 100000200)]
    check('Toons differ in how long they stick with things',
          max(patient) > min(patient) * 1.5,
          '%.0fs to %.0fs' % (min(patient), max(patient)))


# --------------------------------------------------------------------- #
# BotBrain.__collectNeeds -- game state to numbers.

class FakeInventory(object):
    def __init__(self, totalProps):
        self.totalProps = totalProps


class FakeToon(object):
    def __init__(self, gagFill=1.0, quests=None, money=100, fishTank=0):
        self.doId = 100000123
        self.zoneId = 2000
        self.quests = quests if quests is not None else [(1, 0, 0, 0, 0)]
        self.inventory = FakeInventory(int(80 * gagFill))
        self.fishTank = [None] * fishTank
        self._money = money

    def getName(self):
        return 'Decidey Toon'

    def getMaxCarry(self):
        return 80

    def getMoney(self):
        return self._money

    def getMaxFishTank(self):
        return 20

    def getQuestCarryLimit(self):
        return 2


class FakeQuestManager(object):
    def needsQuest(self, toon):
        return len(toon.quests) < toon.getQuestCarryLimit()


class FakeManager(object):
    wantFishing = True
    wantBattles = True
    air = type('Air', (), {'questManager': FakeQuestManager()})()


def makeBrain(**toonKwargs):
    from toontown.bots import BotBrain
    brain = BotBrain.BotBrain.__new__(BotBrain.BotBrain)
    brain.toon = FakeToon(**toonKwargs)
    brain.manager = FakeManager()
    brain.homeZone = 2000
    brain.taskPoiName = 'hq'
    brain.poiFailureUntil = {}
    brain.pois = {'gag_shop': {'kind': 'shop'}, 'hq': {'kind': 'hq'},
                  'pond': {'kind': 'fishing'}}
    brain.mood = D.newMood()
    brain.activityPrefs = D.preferencesFor(brain.toon.doId)
    brain.recentActivities = []
    brain.currentIntent = None
    brain.intentUntil = 0.0
    brain.questOfferRetryAt = 0.0
    return brain


def collect(brain):
    fishing = [name for name, poi in brain.pois.items()
               if poi.get('kind') == 'fishing']
    return brain._BotBrain__collectNeeds(fishing)


def testCollectNeeds():
    print('\nGame state becomes needs')

    empty = collect(makeBrain(gagFill=0.0))
    check('an empty gag pouch is a hard need',
          empty[D.RESTOCK] >= D.HARD_NEED, '%.2f' % empty[D.RESTOCK])

    low = collect(makeBrain(gagFill=0.20))
    check('being low on gags is a soft need',
          0.0 < low[D.RESTOCK] < D.HARD_NEED, '%.2f' % low[D.RESTOCK])

    full = collect(makeBrain(gagFill=1.0))
    check('a full pouch creates no restock need',
          full[D.RESTOCK] == 0.0, '%.2f' % full[D.RESTOCK])

    check('gag need rises as the pouch empties',
          collect(makeBrain(gagFill=0.10))[D.RESTOCK] >
          collect(makeBrain(gagFill=0.25))[D.RESTOCK])

    questless = collect(makeBrain(quests=[]))
    check('having no toontask pulls hard toward the HQ',
          questless[D.QUEST] > 1.0, '%.2f' % questless[D.QUEST])
    oneTask = collect(makeBrain())
    check('one task still pulls toward a complementary second task',
          oneTask[D.QUEST] > 0.0, '%.2f' % oneTask[D.QUEST])
    check('a full two-slot task book creates no quest need',
          D.QUEST not in collect(makeBrain(
              quests=[(1, 0, 0, 0, 0), (2, 0, 0, 0, 0)])))

    fullTank = collect(makeBrain(fishTank=20))
    check('a full fish bucket wants selling',
          fullTank.get(D.SELL_FISH, 0) > 1.0,
          '%.2f' % fullTank.get(D.SELL_FISH, 0))
    check('a full bucket suppresses ordinary fishing',
          D.FISH not in fullTank)

    broke = collect(makeBrain(money=0))
    check('a Toon with no jellybeans cannot fish',
          D.FISH not in broke)

    check('roaming is always an option', D.ROAM in collect(makeBrain()))
    check('free bots do not leave the playground for leisure fights',
          D.HUNT not in collect(makeBrain()))

    from toontown.bots import BotQuests
    oldCogSpec = BotQuests.cogHuntSpec
    oldBuildingSpec = BotQuests.buildingTaskSpec
    try:
        BotQuests.cogHuntSpec = lambda toon: None
        BotQuests.buildingTaskSpec = lambda toon: {
            'complete': False, 'location': 2000,
        }
        buildingNeeds = collect(makeBrain())
    finally:
        BotQuests.cogHuntSpec = oldCogSpec
        BotQuests.buildingTaskSpec = oldBuildingSpec
    check('an unfinished Cog-building task creates a hunt need',
          buildingNeeds.get(D.HUNT, 0) > 0.0)


def testChoreErrandsIgnoreTasteAndBoredom():
    print('\nA required errand is not governed by hobby taste or boredom')

    # A Toon that dislikes fishing, has fished all afternoon, and lost its last
    # few fights: the worst possible frame of mind for going fishing.  As pure
    # leisure it would almost never fish; as a toontask chore it still must.
    recent = [(D.FISH, 850.0), (D.FISH, 910.0), (D.FISH, 970.0)]
    mood = D.newMood()
    mood['confidence'] = -1.0

    fishHater = None
    for avId in range(100000000, 100000600):
        prefs = D.preferencesFor(avId)
        if prefs.get(D.FISH, 1.0) < 0.85:
            fishHater = (avId, prefs)
            break
    check('found a Toon that dislikes fishing to test with',
          fishHater is not None)
    _avId, prefs = fishHater

    needs = {D.FISH: 1.15, D.QUEST: 1.05, D.ROAM: 0.0}
    leisure = draws(needs, prefs, recent, mood, chores=())
    chore = draws(needs, prefs, recent, mood, chores=(D.FISH,))
    check('as a chore the disliked, over-fished task is chosen far more often',
          chore.get(D.FISH, 0) > leisure.get(D.FISH, 0) * 1.5,
          'leisure %.0f%% vs chore %.0f%%'
          % (leisure.get(D.FISH, 0) * 100, chore.get(D.FISH, 0) * 100))

    # Boredom must not touch a chore at all: fishing three vs zero times
    # running changes nothing when it is the task.
    fresh = draws(needs, prefs, [], mood, chores=(D.FISH,))
    check('a chore ignores boredom entirely',
          abs(chore.get(D.FISH, 0) - fresh.get(D.FISH, 0)) < 0.05,
          'over-fished %.0f%% vs fresh %.0f%%'
          % (chore.get(D.FISH, 0) * 100, fresh.get(D.FISH, 0) * 100))

    # But a chore is still not a wall: a genuinely more urgent errand wins.
    urgent = {D.FISH: 1.15, D.RESTOCK: D.HARD_NEED, D.ROAM: 0.0}
    walled = draws(urgent, prefs, recent, mood, chores=(D.FISH,))
    check('an empty gag pouch still beats a fishing chore',
          walled.get(D.RESTOCK, 0) == 1.0,
          'restock %.0f%%' % (walled.get(D.RESTOCK, 0) * 100))


def testFishingTaskBecomesNeed():
    print('\nAn unfinished fishing task is a real need, and a chore')
    from toontown.bots import BotQuests

    # A recover-from-fish task in progress: BotBrain must report a FISH need
    # and flag the errand as a chore so the model above stops treating it as a
    # hobby.  cogHuntSpec is stubbed away so nothing else is competing.
    oldFishSpec = BotQuests.fishingTaskSpec
    oldCogSpec = BotQuests.cogHuntSpec
    oldBuildingSpec = BotQuests.buildingTaskSpec
    try:
        BotQuests.cogHuntSpec = lambda toon: None
        BotQuests.buildingTaskSpec = lambda toon: None
        BotQuests.fishingTaskSpec = lambda toon: {
            'complete': False, 'progress': 1, 'count': 4, 'location': 1,
            'fishType': 4,
        }
        brain = makeBrain()
        needs = collect(brain)
        check('an unfinished fishing task creates a fishing need',
              needs.get(D.FISH, 0) > 0.0, '%.2f' % needs.get(D.FISH, 0))
        check('BotBrain flags the fishing task as a chore',
              getattr(brain, 'fishingIsChore', False))
        check('with no other progress the fishing task is promoted to a wall',
              needs.get(D.FISH, 0) >= D.HARD_NEED, '%.2f' % needs.get(D.FISH, 0))

        # The need ramps up as the counter fills.
        BotQuests.fishingTaskSpec = lambda toon: {
            'complete': False, 'progress': 3, 'count': 4, 'location': 1,
            'fishType': 4,
        }
        nearlyDone = collect(makeBrain())

        # Add competing Cog work so the wall promotion does not flatten both to
        # HARD_NEED, letting the underlying ramp show through.
        BotQuests.cogHuntSpec = lambda toon: {'complete': False}
        BotQuests.fishingTaskSpec = lambda toon: {
            'complete': False, 'progress': 0, 'count': 4, 'location': 1,
            'fishType': 4,
        }
        justStarted = collect(makeBrain())
        BotQuests.fishingTaskSpec = lambda toon: {
            'complete': False, 'progress': 3, 'count': 4, 'location': 1,
            'fishType': 4,
        }
        almost = collect(makeBrain())
        check('the fishing need rises as the task nears completion',
              almost.get(D.FISH, 0) > justStarted.get(D.FISH, 0),
              '%.2f -> %.2f' % (justStarted.get(D.FISH, 0),
                                almost.get(D.FISH, 0)))

        # A completed counter is no longer a need or a chore.
        BotQuests.cogHuntSpec = lambda toon: None
        BotQuests.fishingTaskSpec = lambda toon: {
            'complete': True, 'progress': 4, 'count': 4, 'location': 1,
            'fishType': 4,
        }
        brainDone = makeBrain()
        doneNeeds = collect(brainDone)
        check('a completed fishing task creates no fishing need',
              doneNeeds.get(D.FISH, 0) == 0.0,
              '%.2f' % doneNeeds.get(D.FISH, 0))
        check('a completed fishing task is not a chore',
              not getattr(brainDone, 'fishingIsChore', False))
    finally:
        BotQuests.fishingTaskSpec = oldFishSpec
        BotQuests.cogHuntSpec = oldCogSpec
        BotQuests.buildingTaskSpec = oldBuildingSpec


def testFishingTaskLocationGate():
    print('\nA hood-locked fishing task only counts in its own hood')
    from toontown.bots import BotQuests
    oldFishSpec = BotQuests.fishingTaskSpec
    oldCogSpec = BotQuests.cogHuntSpec
    oldBuildingSpec = BotQuests.buildingTaskSpec
    try:
        BotQuests.cogHuntSpec = lambda toon: None
        BotQuests.buildingTaskSpec = lambda toon: None
        # Task wants fish from The Brrrgh (3000); this Toon lives in TTC (2000).
        BotQuests.fishingTaskSpec = lambda toon: {
            'complete': False, 'progress': 0, 'count': 3, 'location': 3000,
            'fishType': 4,
        }
        away = makeBrain()          # homeZone 2000
        awayNeeds = collect(away)
        check('a fishing task for another hood raises no need here',
              awayNeeds.get(D.FISH, 0) == 0.0,
              '%.2f' % awayNeeds.get(D.FISH, 0))
        check('and is not treated as a chore here',
              not getattr(away, 'fishingIsChore', False))

        home = makeBrain()
        home.homeZone = 3000
        home.toon.zoneId = 3000
        homeNeeds = collect(home)
        check('the same task raises a need once the Toon is in that hood',
              homeNeeds.get(D.FISH, 0) > 0.0,
              '%.2f' % homeNeeds.get(D.FISH, 0))
    finally:
        BotQuests.fishingTaskSpec = oldFishSpec
        BotQuests.cogHuntSpec = oldCogSpec
        BotQuests.buildingTaskSpec = oldBuildingSpec


def testEmptyPouchAlwaysRestocks():
    print('\nEnd to end: a Toon that cannot fight always restocks')
    # Across every archetype, every mood, and heavy boredom of the gag shop.
    worst = 1.0
    for avId in range(100000000, 100000120):
        brain = makeBrain(gagFill=0.0)
        brain.toon.doId = avId
        brain.activityPrefs = D.preferencesFor(avId)
        brain.mood = D.newMood()
        brain.mood['confidence'] = -1.0
        brain.recentActivities = [(D.RESTOCK, 995.0)] * 6
        needs = collect(brain)
        picks = draws(needs, brain.activityPrefs, brain.recentActivities,
                      brain.mood, count=60)
        worst = min(worst, picks.get(D.RESTOCK, 0.0))
    check('every Toon with an empty pouch restocks, every time',
          worst == 1.0, 'worst case %.0f%%' % (worst * 100))


# --------------------------------------------------------------------- #

def main():
    print('Bot decision-making checks')
    testArchetypes()
    testArchetypesChooseDifferently()
    testBoredom()
    testMood()
    testHardNeeds()
    testSamplerSafety()
    testCommitment()
    testCollectNeeds()
    testChoreErrandsIgnoreTasteAndBoredom()
    testFishingTaskBecomesNeed()
    testFishingTaskLocationGate()
    testEmptyPouchAlwaysRestocks()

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
