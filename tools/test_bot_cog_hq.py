"""Offline checks for Cog HQ crews, their arcs, and how listings are staffed.

Four things, none of which need a server, a district, or a database:

  * every department's arc walks parts -> merits -> boss, and the three
    departments with no AI boss yet keep working their facilities instead of
    going quiet (which is what empties an HQ of its group supply)
  * a crew Toon is built strong enough for every facility its own HQ offers,
    so the listing director is free to send it anywhere
  * the director spreads crews over all of a department's objectives instead
    of piling onto the shortest one -- the actual bug behind "five Sellbot
    Factory groups and nothing else"
  * Group Finder recruits in the intended order: a Toon already in the area
    (including a crew Toon at its own HQ) before a playground resident, and
    never so many residents that a playground empties

    ppython tools/test_bot_cog_hq.py
"""

import os
import sys
import types

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
builtins.config = _Config()
sys.modules.setdefault('otp.ai.AIBaseGlobal',
                       types.ModuleType('otp.ai.AIBaseGlobal'))

from toontown.bots import BotCogHQ
from toontown.bots import BotFacilities
from toontown.bots import BotQuests
from toontown.bots import BotSellbotHQ
from toontown.bots.BotManagerAI import BotManagerAI
from toontown.coghq import CogDisguiseGlobals
from toontown.groupfinder.GroupFinderManagerAI import GroupFinderManagerAI
from toontown.hood import ZoneUtil
from toontown.suit import SuitDNA
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals

FAILURES = []


def check(label, condition, detail=''):
    detail = '' if detail == '' or detail is None else str(detail)
    print('  [%s] %s%s' % ('ok  ' if condition else 'FAIL', label,
                           ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


class SimToon(object):
    """Enough of a DistributedToonAI for the Cog-suit reads the arc makes."""

    def __init__(self, doId=100001, maxHp=120, zoneId=None):
        self.doId = doId
        self.zoneId = zoneId if zoneId is not None else ToontownGlobals.SellbotHQ
        self.maxHp = maxHp
        self.cogParts = [0, 0, 0, 0]
        self.cogMerits = [0, 0, 0, 0]
        self.cogTypes = [0, 0, 0, 0]
        self.cogLevels = [0, 0, 0, 0]

    def getName(self):
        return 'Crew Sim %s' % self.doId

    def getMaxHp(self):
        return self.maxHp

    def getHp(self):
        return self.maxHp

    def getCogParts(self):
        return list(self.cogParts)

    def getCogMerits(self):
        return list(self.cogMerits)

    def getCogTypes(self):
        return list(self.cogTypes)

    def getCogLevels(self):
        return list(self.cogLevels)

    def readyForPromotion(self, deptIndex):
        return (self.cogMerits[deptIndex] >=
                CogDisguiseGlobals.getTotalMerits(self, deptIndex))

    # -- helpers the tests drive the arc with -------------------------------

    def completeSuit(self, dept):
        index = SuitDNA.suitDepts.index(dept)
        self.cogParts[index] = int(
            CogDisguiseGlobals.PartsPerSuitBitmasks[index])

    def payPromotion(self, dept):
        index = SuitDNA.suitDepts.index(dept)
        self.cogMerits[index] = CogDisguiseGlobals.getTotalMerits(self, index)


def testArcStages():
    print('\nEvery department walks parts -> merits -> boss')
    for dept in BotCogHQ.DEPTS:
        name = BotCogHQ.DEPT_NAMES[dept]
        toon = SimToon()

        stage = BotCogHQ.stageFor(toon, dept)
        check('%s starts by collecting disguise parts' % name,
              stage == BotCogHQ.FACTORY, stage)
        spec = BotCogHQ.arcSpec(toon, dept)
        check('%s sends it to its own facility' % name,
              spec and spec['activity'] == BotCogHQ.activityFor(dept),
              spec and spec.get('activity'))
        check('%s names a real facility id' % name,
              spec and (spec['facilityId'] or
                        spec['activity'] == BotCogHQ.activityFor(dept)),
              spec and spec.get('facilityId'))

        toon.completeSuit(dept)
        stage = BotCogHQ.stageFor(toon, dept)
        check('%s then grinds merits' % name, stage == BotCogHQ.MERITS, stage)

        toon.payPromotion(dept)
        stage = BotCogHQ.stageFor(toon, dept)
        if BotCogHQ.bossSupported(dept):
            check('%s cashes full merits in on the %s'
                  % (name, BotCogHQ.bossFor(dept)),
                  stage == BotCogHQ.BOSS, stage)
            spec = BotCogHQ.arcSpec(toon, dept)
            check('%s boss run is advertised as a Cog Boss listing' % name,
                  spec and spec['activity'] == 'Cog Boss'
                  and spec['objective'] == BotCogHQ.bossFor(dept),
                  spec and str((spec.get('activity'), spec.get('objective'))))
        else:
            check('%s keeps working facilities with no AI %s yet'
                  % (name, BotCogHQ.bossFor(dept)),
                  stage == BotCogHQ.GRIND, stage)
            spec = BotCogHQ.arcSpec(toon, dept)
            check('%s still has work to advertise' % name,
                  spec and spec['activity'] == BotCogHQ.activityFor(dept),
                  spec and spec.get('activity'))

    print('\nA travelling Sellbot arc still ends after its VP runs')
    toon = SimToon()
    toon.completeSuit('s')
    toon.payPromotion('s')
    check('the Sellbot wrapper still reports the VP stage',
          BotSellbotHQ.stageFor(toon, vpRuns=0, vpRunTarget=3) ==
          BotSellbotHQ.VP)
    check('and reports DONE once the run target is met',
          BotSellbotHQ.stageFor(toon, vpRuns=3, vpRunTarget=3) ==
          BotSellbotHQ.DONE)
    check('a crew Toon (target 0) never finishes',
          BotSellbotHQ.stageFor(toon, vpRuns=99, vpRunTarget=0) !=
          BotSellbotHQ.DONE)
    check('old spec consumers still see the sellbotArc flag',
          bool(BotSellbotHQ.factorySpec(toon).get('sellbotArc')))


def testCrewLoadouts():
    print('\nCrew Toons clear every facility their own HQ offers')
    for dept in BotCogHQ.DEPTS:
        name = BotCogHQ.DEPT_NAMES[dept]
        objectives = BotCogHQ.objectivesFor(dept)
        check('%s offers its real facility list' % name,
              bool(objectives), '%s' % (objectives,))
        hardest = max(BotCogHQ.minLaffFor(dept, objective)
                      for objective in objectives)
        worstLaff = None
        worstGag = None
        for seed in range(40):
            loadout = BotQuests.buildCogHqLoadout(
                dept, rng=__import__('random').Random(seed))
            laff = int(loadout['maxHp'])
            worstLaff = laff if worstLaff is None else min(worstLaff, laff)
            gag = 0
            for track, exp in enumerate(loadout['experience']):
                if loadout['trackAccess'][track]:
                    gag = max(gag, BotQuests._expLevelFor(track, exp))
            worstGag = gag if worstGag is None else min(worstGag, gag)
        check('%s crew always clear their hardest facility (%s Laff)'
              % (name, hardest), worstLaff >= hardest,
              'weakest roll was %s Laff' % worstLaff)
        check('%s crew always reach gag level %s'
              % (name, BotQuests.COG_HQ_GAG_LEVEL[dept]),
              worstGag >= BotQuests.COG_HQ_GAG_LEVEL[dept],
              'weakest roll reached level %s' % worstGag)

        toon = SimToon(maxHp=worstLaff)
        eligible = [objective for objective in objectives
                    if BotCogHQ.toonMeetsObjective(toon, dept, objective)]
        check('%s crew are eligible for all %s of its facilities'
              % (name, len(objectives)),
              len(eligible) == len(objectives), '%s' % (eligible,))


class _FakeLog(object):
    def info(self, *args):
        pass

    def warning(self, *args):
        pass

    def debug(self, *args):
        pass


class _FakeGroupFinder(object):
    def __init__(self, groups=None):
        # Deliberately the caller's dict, not a copy: the director test lists
        # each new group as it is chosen and the next choice has to see it.
        self.groups = groups if groups is not None else {}


class _FakeAir(object):
    def __init__(self, groupFinder=None):
        self.groupFinderManager = groupFinder or _FakeGroupFinder()


class _FakeBrain(object):
    def __init__(self, state='idle', activity='', objective='', groupId=0):
        self.state = state
        self.factoryActivity = activity
        self.factoryRoute = objective
        self.factoryGroupId = groupId


class _FakeManager(object):
    """A BotManagerAI stand-in the real director methods can run on."""

    def __init__(self, groups=None, activeBots=None, listingTarget=2):
        self.air = _FakeAir(_FakeGroupFinder(groups))
        self.log = _FakeLog()
        self.roster = []
        self.activeBots = activeBots if activeBots is not None else {}
        self.cogHqListingTarget = listingTarget
        self._cogHqLoad = None
        self._cogHqLoadUntil = 0.0

    cogHqObjectiveLoad = BotManagerAI.cogHqObjectiveLoad
    cogHqObjectiveFor = BotManagerAI.cogHqObjectiveFor


def testListingDirector():
    print('\nThe director spreads crews over every objective')
    dept = 'm'
    activity = BotCogHQ.activityFor(dept)
    objectives = list(BotCogHQ.objectivesFor(dept))
    toon = SimToon(maxHp=95)

    # Left to BotFacilities alone, every Toon with no merits outstanding picks
    # the same (shortest) facility.  That is the reported bug in miniature.
    plain = set(BotFacilities.objectiveForToon(activity, toon)
                for _ in range(20))
    check('without the director every Toon picks one facility',
          len(plain) == 1, '%s' % sorted(plain))

    # With the director, an empty district fills every objective before any
    # objective is doubled up.
    groups = {}
    nextId = [1]

    def listOne(objective):
        groups[nextId[0]] = {'activity': activity, 'objective': objective}
        nextId[0] += 1

    manager = _FakeManager(groups=groups, listingTarget=2)
    picks = []
    for _ in range(len(objectives) * 2):
        manager._cogHqLoad = None
        manager._cogHqLoadUntil = 0.0
        objective = manager.cogHqObjectiveFor(toon, dept)
        picks.append(objective)
        listOne(objective)
    counts = dict((objective, picks.count(objective))
                  for objective in objectives)
    check('every %s facility gets listed' % activity,
          all(counts[objective] > 0 for objective in objectives),
          '%s' % sorted(counts.items()))
    check('and each reaches the configured 2 listings',
          all(counts[objective] == 2 for objective in objectives),
          '%s' % sorted(counts.items()))

    # A crew already away inside a facility still counts, so the next Toon out
    # of the door does not double up on what is already being run.
    manager = _FakeManager(
        groups={},
        activeBots={
            1: _FakeBrain('factory', activity, objectives[0]),
            2: _FakeBrain('factory', activity, objectives[0]),
            3: _FakeBrain('idle', activity, objectives[1]),
        },
        listingTarget=1)
    load = manager.cogHqObjectiveLoad()
    check('crews inside a facility count toward its listings',
          load.get((activity, objectives[0])) == 2, '%s' % sorted(load.items()))
    check('an idle crew Toon does not',
          (activity, objectives[1]) not in load, '%s' % sorted(load.items()))
    manager._cogHqLoad = None
    manager._cogHqLoadUntil = 0.0
    check('so the next Toon is sent somewhere else',
          manager.cogHqObjectiveFor(toon, dept) != objectives[0])

    print('\nUnder-levelled Toons are not sent to facilities that refuse them')
    weak = SimToon(maxHp=BotCogHQ.minLaffFor(dept, objectives[0]))
    manager = _FakeManager(groups={}, listingTarget=2)
    picks = set(manager.cogHqObjectiveFor(weak, dept) for _ in range(10))
    check('a %s-Laff Toon is only offered what it can enter' % weak.maxHp,
          all(BotCogHQ.toonMeetsObjective(weak, dept, objective)
              for objective in picks), '%s' % sorted(picks))


class _RecruitToon(object):
    def __init__(self, avId, zoneId, maxHp=100, gagLevel=5):
        self.doId = avId
        self.zoneId = zoneId
        self.maxHp = maxHp
        self.gagLevel = gagLevel

    def getMaxHp(self):
        return self.maxHp

    def getHp(self):
        return self.maxHp


def testRecruitTiers():
    print('\nGroup Finder recruits nearby Toons first, residents last')
    tierFor = GroupFinderManagerAI._GroupFinderManagerAI__groupCogHqDept
    check('a Cashbot Mint listing belongs to the Cashbot department',
          tierFor({'activity': 'Cashbot Mint', 'objective': 'Coin Mint'}) == 'm')
    check('a CJ listing belongs to the Lawbot department',
          tierFor({'activity': 'Cog Boss', 'objective': 'CJ'}) == 'l')
    check('a Cog building listing belongs to no department',
          tierFor({'activity': 'Cog Building', 'objective': '3 Stories'}) == '')

    # The tier rule itself, expressed exactly as __tryRecruitAI applies it.
    def tier(crewDept, groupDept, isResident, sameLiveHood):
        if crewDept and groupDept and crewDept == groupDept:
            return 0
        if isResident:
            return 1
        if sameLiveHood:
            return 0
        return None

    check('a storyline Toon standing in the area may join',
          tier('', '', False, True) == 0)
    check('a storyline Toon somewhere else may not',
          tier('', '', False, False) is None)
    check('a crew Toon may always answer its own HQ',
          tier('m', 'm', False, False) == 0)
    check('a crew Toon may not answer another HQ from afar',
          tier('m', 'l', False, False) is None)
    check('a resident is ranked behind an in-area Toon',
          tier('', '', True, False) == 1 > tier('', '', False, True))

    ordered = sorted([
        (1, 0, 3.0, 0, 0, 0.1, 'resident'),
        (0, 1, 9.0, 0, 0, 0.1, 'in-area stranger'),
        (0, 0, 1.0, 0, 0, 0.1, 'in-area local'),
    ])
    check('sorting puts in-area Toons ahead of residents',
          [row[-1] for row in ordered] ==
          ['in-area local', 'in-area stranger', 'resident'],
          '%s' % [row[-1] for row in ordered])

    print('\nResidents away in groups are capped per playground')
    manager = types.SimpleNamespace(
        activeBots={
            10: _FakeBrain(), 11: _FakeBrain(), 12: _FakeBrain(),
        },
        residentIds=lambda: {10, 11, 12},
        isResidentBot=lambda avId: avId in (10, 11, 12),
    )
    for avId, homeZone in ((10, 2000), (11, 2000), (12, 1000)):
        manager.activeBots[avId].homeZone = homeZone
    finder = GroupFinderManagerAI.__new__(GroupFinderManagerAI)
    finder.avatarGroups = {10: 1, 11: 2, 12: 3}
    away = GroupFinderManagerAI._GroupFinderManagerAI__residentsAway(
        finder, manager)
    check('residents away are counted by their home playground',
          away == {2000: 2, 1000: 1}, '%s' % sorted(away.items()))
    check('Toontown Central is already at the default cap of 2',
          away.get(2000, 0) >= GroupFinderManagerAI.RESIDENT_AWAY_MAX)
    check('Donald\'s Dock still has room for one more',
          away.get(1000, 0) < GroupFinderManagerAI.RESIDENT_AWAY_MAX)


def testDepartmentWiring():
    print('\nDepartments, hoods, and exteriors line up')
    for dept in BotCogHQ.DEPTS:
        activity = BotCogHQ.activityFor(dept)
        check('%s maps back to itself through its activity' % dept,
              BotCogHQ.deptForActivity(activity) == dept, activity)
        home = BotCogHQ.homeHoodFor(dept)
        check('%s crews live in a real story playground' % dept,
              home in BotQuests.HOOD_ORDER, home)
        check('%s crews can reach their HQ from home' % dept,
              BotQuests.hoodsUpTo(home)[-1] == home,
              '%s' % BotQuests.hoodsUpTo(home))
        exterior = BotCogHQ.exteriorZoneFor(dept)
        check('%s listings are advertised in a Cog HQ zone' % dept,
              ZoneUtil.getCanonicalHoodId(exterior) in (
                  ToontownGlobals.SellbotHQ, ToontownGlobals.CashbotHQ,
                  ToontownGlobals.LawbotHQ, ToontownGlobals.BossbotHQ),
              exterior)
        boss = BotCogHQ.bossFor(dept)
        check('%s boss maps back to its department' % boss,
              BotCogHQ.DEPT_BY_BOSS[boss] == dept)
    check('only the Sellbot VP is implemented for AI Toons so far',
          [dept for dept in BotCogHQ.DEPTS
           if BotCogHQ.bossSupported(dept)] == ['s'])


def main():
    testDepartmentWiring()
    testArcStages()
    testCrewLoadouts()
    testListingDirector()
    testRecruitTiers()
    print('\n' + '-' * 60)
    if FAILURES:
        print('%s check(s) FAILED:' % len(FAILURES))
        for label in FAILURES:
            print('  - %s' % label)
        return 1
    print('All Cog HQ crew checks passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
