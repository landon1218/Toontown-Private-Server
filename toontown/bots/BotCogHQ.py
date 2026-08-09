"""The Cog HQ arc, for all four departments.

This is the generalisation of what :mod:`toontown.bots.BotSellbotHQ` used to do
for Sellbot HQ alone.  A Toon working a Cog HQ does the same three things in
every department, only the names change:

  ``FACTORY``  the disguise is incomplete.  Every facility boss victory awards
               one part through ``CogSuitManagerAI.recoverPart``, so the stage
               ends after as many runs as the suit still has parts missing.
  ``MERITS``   the disguise is complete but the promotion is not paid for.  The
               same facility run is worth its full merit reward, so this is
               simply "go again" until ``readyForPromotion`` is true.
  ``BOSS``     merits are full: the department's boss *is* the promotion.

There is a fourth stage no player ever sees, ``GRIND``.  Only the Sellbot VP
has an AI Toon implementation right now (see
:data:`toontown.bots.BotBosses.SUPPORTED_BOSSES`), so a Cashbot, Lawbot, or
Bossbot Toon that has filled its merits has nowhere to spend them.  Rather than
declare that arc finished -- which would empty the HQ of the crew that gives it
its groups -- such a Toon keeps running facilities.  The merits simply cap.
When the CFO, CJ, and CEO arrive, they become ``BOSS`` stages and nothing else
here has to change.

Nothing in this module talks to the network.  It reads the Toon's own
authoritative Cog-suit fields and returns the same plain ``spec`` dicts
``BotBrain.__tryPlanFactory`` already consumes, which is what keeps it testable
without a district (see ``tools/test_bot_cog_hq.py``).
"""

from toontown.bots import BotBosses
from toontown.bots import BotFacilities
from toontown.bots import BotFactories
from toontown.coghq import CogDisguiseGlobals
from toontown.suit import SuitDNA
from toontown.toonbase import ToontownGlobals


FACTORY = 'factory'
MERITS = 'merits'
BOSS = 'boss'
GRIND = 'grind'
DONE = 'done'

# Departments in storyline order.  These are SuitDNA department letters, which
# is what every Cog-suit field on the Toon is indexed by.
DEPTS = ('s', 'm', 'l', 'c')

DEPT_NAMES = {
    's': 'Sellbot HQ',
    'm': 'Cashbot HQ',
    'l': 'Lawbot HQ',
    'c': 'Bossbot HQ',
}

ACTIVITY_BY_DEPT = {
    's': BotFacilities.SELLBOT_FACTORY,
    'm': BotFacilities.CASHBOT_MINT,
    'l': BotFacilities.LAWBOT_OFFICE,
    'c': BotFacilities.BOSSBOT_COUNTRY_CLUB,
}

DEPT_BY_ACTIVITY = dict(
    (activity, dept) for dept, activity in ACTIVITY_BY_DEPT.items())

# The Group Finder objective name of each department's boss.  Only the ones in
# BotBosses.SUPPORTED_BOSSES can actually be run by an AI Toon today.
BOSS_BY_DEPT = {
    's': 'VP',
    'm': 'CFO',
    'l': 'CJ',
    'c': 'CEO',
}

DEPT_BY_BOSS = dict((boss, dept) for dept, boss in BOSS_BY_DEPT.items())

# The playground a crew Toon counts as being from.  It decides `hoodsVisited`
# and teleport access (via BotQuests.hoodsUpTo) and is where the Toon idles
# between runs, so it must be a real story playground with a waypoint graph --
# never the Cog HQ zone itself, which has none.
HOME_HOOD_BY_DEPT = {
    's': ToontownGlobals.DaisyGardens,
    'm': ToontownGlobals.DonaldsDreamland,
    'l': ToontownGlobals.TheBrrrgh,
    'c': ToontownGlobals.DonaldsDreamland,
}

# The zone a listing for this department's facility is advertised in.  Used by
# the listing director to tell one HQ's open groups from another's.
EXTERIOR_ZONE_BY_DEPT = {
    's': ToontownGlobals.SellbotFactoryExt,
    'm': ToontownGlobals.CashbotHQ,
    'l': ToontownGlobals.LawbotOfficeExt,
    'c': ToontownGlobals.BossbotHQ,
}


# Laff a Toon needs before it is worth sending to one facility.  Each value is
# at or above two independent floors that would otherwise turn it away at the
# door: the exterior elevator's own minimum (ToontownGlobals.FactoryLaffMinimums)
# and the AI helper floor GroupFinderManagerAI applies to that objective.  Keep
# them in step if either of those changes.
OBJECTIVE_MIN_LAFF = {
    BotFacilities.SELLBOT_FACTORY: {
        'Short Route': 38, 'Medium Route': 43, 'Long Route': 48,
    },
    BotFacilities.CASHBOT_MINT: {
        'Coin Mint': 50, 'Dollar Mint': 66, 'Bullion Mint': 75,
    },
    BotFacilities.LAWBOT_OFFICE: {
        'Office A': 60, 'Office B': 81, 'Office C': 86, 'Office D': 96,
    },
    BotFacilities.BOSSBOT_COUNTRY_CLUB: {
        'Front Three': 75, 'Middle Six': 101, 'Back Nine': 106,
    },
}


def minLaffFor(dept, objective):
    """The Laff floor for one facility, or 0 when it is unknown."""
    activity = activityFor(dept)
    return int(OBJECTIVE_MIN_LAFF.get(activity, {}).get(objective, 0))


def toonMeetsObjective(toon, dept, objective):
    """Whether this Toon would be let into that facility at all."""
    try:
        return int(toon.getMaxHp()) >= minLaffFor(dept, objective)
    except Exception:
        return False


def normalizeDept(dept):
    dept = str(dept or '')[:1]
    return dept if dept in DEPTS else 's'


def deptIndex(dept):
    return SuitDNA.suitDepts.index(normalizeDept(dept))


def activityFor(dept):
    return ACTIVITY_BY_DEPT[normalizeDept(dept)]


def deptForActivity(activity):
    """The department one facility activity belongs to, or ''."""
    return DEPT_BY_ACTIVITY.get(activity, '')


def objectivesFor(dept):
    """Every facility this department offers, easiest first."""
    activity = activityFor(dept)
    if activity == BotFacilities.SELLBOT_FACTORY:
        return tuple(BotFactories.ROUTE_NAMES)
    return tuple(BotFacilities.OBJECTIVES_BY_ACTIVITY.get(activity, ()))


def bossFor(dept):
    return BOSS_BY_DEPT[normalizeDept(dept)]


def bossSupported(dept):
    """Whether an AI Toon can actually run this department's boss yet."""
    return bossFor(dept) in BotBosses.SUPPORTED_BOSSES


def homeHoodFor(dept):
    return HOME_HOOD_BY_DEPT[normalizeDept(dept)]


def exteriorZoneFor(dept):
    return EXTERIOR_ZONE_BY_DEPT[normalizeDept(dept)]


# ------------------------------------------------------------------ #
# Reading the Toon


def suitComplete(toon, dept):
    """Whether this Toon owns every part of ``dept``'s disguise."""
    try:
        return bool(CogDisguiseGlobals.isSuitComplete(
            toon.getCogParts(), deptIndex(dept)))
    except Exception:
        return False


def partsRemaining(toon, dept):
    """How many more facility boss victories the disguise still needs."""
    try:
        index = deptIndex(dept)
        needed = int(CogDisguiseGlobals.PartsPerSuitBitmasks[index])
        have = int(list(toon.getCogParts())[index]) & needed
    except Exception:
        return 0
    return bin(needed & ~have).count('1')


def meritsRemaining(toon, dept):
    """Merits still owed on the current promotion (0 when paid, or no suit)."""
    return BotFacilities.promotionMeritsRemaining(toon, normalizeDept(dept))


def toonCanEnterBoss(toon, dept):
    """The same gate the department's boss elevator applies."""
    dept = normalizeDept(dept)
    if not bossSupported(dept):
        return False
    try:
        index = deptIndex(dept)
        if not CogDisguiseGlobals.isSuitComplete(toon.getCogParts(), index):
            return False
        return bool(toon.readyForPromotion(index))
    except Exception:
        return False


def bossWouldBeWasted(toon, dept):
    """Whether a boss run would advance nothing (a maxed, capped suit).

    Mirrors ``BotBosses.promotionBossSpec``: a Toon whose suit is already at
    the ceiling with no cosmetic level left to gain gets no promotion out of
    the boss, so its arc is genuinely finished rather than merely unsupported.
    """
    try:
        index = deptIndex(dept)
        return bool(
            CogDisguiseGlobals.isMaxCogSuit(toon, index)
            and not CogDisguiseGlobals.isEligibleForV2Promotion(toon, index)
            and not CogDisguiseGlobals.canAdvanceCosmeticCogSuitLevel(
                toon, index))
    except Exception:
        return False


# ------------------------------------------------------------------ #
# The arc


def stageFor(toon, dept, bossRuns=0, bossRunTarget=0):
    """Which stage of ``dept``'s arc this Toon is in right now.

    ``bossRunTarget`` of 0 means "never finish", which is what a permanent Cog
    HQ crew member wants.  A travelling bot passes its configured number of
    runs and gets ``DONE`` back once it has done them.
    """
    dept = normalizeDept(dept)
    if bossRunTarget and bossRuns >= bossRunTarget:
        return DONE
    if not suitComplete(toon, dept):
        return FACTORY
    if meritsRemaining(toon, dept) > 0:
        return MERITS
    if toonCanEnterBoss(toon, dept):
        return BOSS
    if bossWouldBeWasted(toon, dept):
        # A maxed suit with nothing left to advance.  Running the boss again
        # would gain this Toon nothing, so the arc really is over.
        return DONE
    if not bossSupported(dept):
        # Merits are full but there is no AI implementation of this boss yet.
        # Keep working the facilities: it is what holds the HQ's group supply
        # up, and it costs the Toon nothing it was going to spend anyway.
        return GRIND
    return DONE


def facilitySpec(toon, dept, objective=None):
    """One facility run for a Toon at any point in the parts/merits grind.

    Deliberately not ``BotFacilities.disguiseFacilitySpec``: that one refuses a
    Toon with no parts at all, because in ordinary play the first part arrives
    with a story task.  A crew Toon has no such task -- the arc *is* its reason
    to be there -- so the first run has to be allowed.
    """
    dept = normalizeDept(dept)
    activity = activityFor(dept)
    if objective is None:
        objective = BotFacilities.objectiveForToon(activity, toon)
    objective = BotFacilities.normalizeObjective(activity, objective)
    return {
        'activity': activity,
        'objective': objective,
        'facilityId': BotFacilities.facilityIdFor(activity, objective),
        'needsNewbie': False,
        'newbieLevel': 0,
        'cogHqDept': dept,
        'cogHqArc': True,
        # Kept for the Sellbot callers that predate this module.
        'sellbotArc': dept == 's',
        'complete': False,
    }


def bossSpec(toon, dept):
    """A boss run, or None when this Toon would be turned away at the door."""
    dept = normalizeDept(dept)
    if not toonCanEnterBoss(toon, dept):
        return None
    return {
        'activity': BotBosses.COG_BOSS,
        'objective': bossFor(dept),
        'facilityId': 0,
        'needsNewbie': False,
        'newbieLevel': 0,
        'promotion': True,
        'cogHqDept': dept,
        'cogHqArc': True,
        'sellbotArc': dept == 's',
        'complete': False,
    }


def arcSpec(toon, dept, bossRuns=0, bossRunTarget=0, objective=None):
    """The next Cog HQ run for this Toon, or None when the arc is over."""
    dept = normalizeDept(dept)
    stage = stageFor(toon, dept, bossRuns=bossRuns, bossRunTarget=bossRunTarget)
    if stage in (FACTORY, MERITS, GRIND):
        return facilitySpec(toon, dept, objective=objective)
    if stage == BOSS:
        return bossSpec(toon, dept)
    return None


def describe(toon, dept, bossRuns=0, bossRunTarget=0):
    """Short human-readable arc position, for the bot log."""
    dept = normalizeDept(dept)
    stage = stageFor(toon, dept, bossRuns=bossRuns, bossRunTarget=bossRunTarget)
    activity = activityFor(dept)
    if stage == FACTORY:
        return '%s for %s more disguise part(s)' % (
            activity, partsRemaining(toon, dept))
    if stage == MERITS:
        return '%s for %s more merit(s)' % (
            activity, meritsRemaining(toon, dept))
    if stage == GRIND:
        return '%s (merits full; no AI %s yet)' % (activity, bossFor(dept))
    if stage == BOSS:
        return '%s run %s%s' % (
            bossFor(dept), bossRuns + 1,
            ' of %s' % bossRunTarget if bossRunTarget else '')
    return '%s arc finished (%s boss run(s))' % (DEPT_NAMES[dept], bossRuns)
