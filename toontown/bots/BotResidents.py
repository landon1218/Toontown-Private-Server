"""Playground residents: staple AI Toons that never leave their hood.

The travelling cast (see toontown.bots.BotQuests) begins in Toontown Central
and migrates through the story playgrounds as the real QuestManager advances
its reward tiers, which means any one playground's population is whatever the
story happens to have parked there.  Residents are the opposite idea: a small
permanent crowd that belongs to one playground and stays in it, so a player
who walks into Donald's Dreamland at four in the morning still finds Toons.

A resident is an ordinary roster bot with three rules bolted on:

  * its home playground never changes.  It takes no part in tier migration,
    the DDL story recycle, or roster rebalancing
  * it works one pinned ToonTask forever.  The task is a real task, chosen
    from the hood's real HQ officer on the resident's first ever visit and
    handed back to a real NPC every time it is finished
  * finishing that task pays it nothing.  Laff, gag tracks, experience, gags,
    jellybeans, Cog gallery counters, and quest/reward history all snap back
    to the fixed loadout the resident was built with, and the same task is
    handed straight back to it

The loadout is generated once from the hood's own laff/gag bands, so a
Daisy Gardens resident reads as a Daisy Gardens Toon, and it is stored in the
district's bot roster file -- the same Toon, at the same power level, doing
the same job, across restarts.  Nothing here writes to the .dc file: a
resident is a normal DistributedToonAI whose progression is simply rewound.

BotManagerAI owns the policy (how many live where, when they log in, when a
cycle resets); this module owns the Toon-shaped work.
"""

import random

from toontown.bots import BotQuests
from toontown.quest import Quests

# Bump to rebuild every stored resident loadout on the next login.
RESIDENT_LOADOUT_VERSION = 1

# Residents carry exactly one task.  With the pinned task in the book the
# real QuestManager.needsQuest returns 0, so the bot stops shopping for extra
# work at HQ and simply works the one job it has -- which is the whole point.
RESIDENT_QUEST_CARRY_LIMIT = 1

# Quest classes that must never become a resident's forever-task.  A track
# choice hands out a gag track (immediately wiped by the next reset, so the
# resident would offer the same choice for eternity), and a NewbieQuest only
# counts with a genuinely new player in the battle.
UNPINNABLE_QUEST_CLASSES = frozenset((
    'TrackChoiceQuest',
))


def loadoutSeed(avId, hoodZone):
    """A stable seed string, so one resident is always the same Toon.

    Deliberately a string: random.Random() hashes non-numeric seeds through
    SHA-512, whereas a tuple would go through hash() and change between runs
    under Python's hash randomization.
    """
    return 'toontown-resident-%s-%s' % (avId, hoodZone)


def buildLoadout(avId, hoodZone):
    """Build this resident's permanent laff/gag/money loadout for its hood."""
    loadout = BotQuests.buildHoodLoadout(
        hoodZone, rng=random.Random(loadoutSeed(avId, hoodZone)))
    loadout['residentVersion'] = RESIDENT_LOADOUT_VERSION
    return loadout


def loadoutIsCurrent(loadout, hoodZone):
    """Whether a stored loadout still matches this hood and this code."""
    if not isinstance(loadout, dict):
        return False
    return (loadout.get('residentVersion') == RESIDENT_LOADOUT_VERSION
            and loadout.get('version') == BotQuests.LOADOUT_VERSION
            and loadout.get('hoodZone') == hoodZone)


def _optionalSetter(toon, methodName, *args):
    method = getattr(toon, methodName, None)
    if method is None:
        return False
    try:
        method(*args)
        return True
    except Exception:
        # Optional side-activity state must never prevent the authoritative
        # laff/gag/task reset from completing.
        return False


def resetResident(toon, loadout, hoodZone, log=None):
    """Rewind one resident to its permanent loadout with an empty task book.

    Identity, DNA, clothes, accessories, friends and estate are untouched --
    only the progression a task turn-in would otherwise have advanced.
    """
    BotQuests.applyHoodLoadout(toon, loadout)

    tier = int(loadout.get('tier', BotQuests.HOOD_TIERS.get(
        hoodZone, Quests.TT_TIER)))
    toon.b_setQuestCarryLimit(RESIDENT_QUEST_CARRY_LIMIT)
    toon.b_setQuests([])
    toon.b_setQuestHistory([])
    toon.b_setRewardHistory(tier, [])

    # Counters that would otherwise climb forever across thousands of cycles.
    try:
        gallerySize = max(40, len(toon.getCogStatus()))
    except Exception:
        gallerySize = 40
    toon.b_setCogCount([0] * gallerySize)
    toon.b_setCogRadar([0] * 4)
    toon.b_setBuildingRadar([0] * 4)
    toon.b_setCogParts([0] * 4)
    # Zeroing merits is also what stops a resident from earning a promotion
    # and disappearing into a Cog HQ facility for half an hour.
    toon.b_setCogMerits([0] * 4)
    _optionalSetter(toon, 'b_setCogSummonsEarned', [0] * 120)
    _optionalSetter(toon, 'b_setFishTank', [], [], [])
    _optionalSetter(toon, 'b_setFishCollection', [], [], [])
    _optionalSetter(toon, 'b_setFlowerBasket', [], [])
    _optionalSetter(toon, 'b_setPinkSlips', 0)

    # A resident belongs to exactly one playground, and nowhere else.
    toon.b_setHoodsVisited([hoodZone])
    toon.b_setTeleportAccess([hoodZone])
    _optionalSetter(toon, 'setZonesVisited', [hoodZone])
    toon.sendUpdate('setZonesVisited', [[hoodZone]])
    toon.setLastHood(hoodZone)
    toon.sendUpdate('setLastHood', [hoodZone])
    toon.setDefaultZone(hoodZone)
    toon.sendUpdate('setDefaultZone', [hoodZone])
    _optionalSetter(toon, 'b_setTutorialAck', 1)

    if log:
        log.info('RESIDENT', '%s(%s) reset to its %s loadout: %s Laff, tracks '
                 '%s, task tier %s' %
                 (toon.getName(), toon.doId, hoodZone, loadout.get('maxHp'),
                  loadout.get('trackAccess'), tier))


def questClassName(questId):
    try:
        questClass = Quests.getQuestClass(questId)
        return questClass.__name__ if questClass is not None else '?'
    except Exception:
        return '?'


def isRepeatable(questId, rewardId):
    """Whether a resident can work ``questId`` over and over indefinitely."""
    if not Quests.questExists(questId):
        return False
    if not Quests.isStartingQuest(questId):
        # Mid-chain continuation stages are assigned by the QuestManager, not
        # offered; pinning one would restart the task in the middle.
        return False
    if questClassName(questId) in UNPINNABLE_QUEST_CLASSES:
        return False
    try:
        # A For Fun reward spends a per-playground gag-EXP allowance at the
        # moment it is taken, so repeating one forever is not free the way an
        # ordinary storyline task is.
        if Quests.isQuestJustForFun(questId, rewardId):
            return False
    except Exception:
        return False
    return True


def isPinnable(questDesc):
    """Whether a book entry ``(questId, fromNpc, toNpc, rewardId, ...)`` fits."""
    try:
        return isRepeatable(questDesc[0], questDesc[3])
    except (TypeError, IndexError):
        return False


def isRepeatableOffer(choice):
    """Whether an officer's offer ``[questId, rewardId, toNpcId]`` fits.

    Applied before a resident accepts anything, so it never signs up for work
    it would have to abandon -- which would otherwise loop it through the same
    unacceptable offer every cycle.
    """
    try:
        return isRepeatable(choice[0], choice[1])
    except (TypeError, IndexError):
        return False


def pinnableTask(toon):
    """The task in ``toon``'s book this resident should repeat, or None.

    Returns ``[questId, fromNpcId, toNpcId, rewardId]`` -- the fields
    QuestManagerAI.assignQuest needs to hand the very same task back.
    """
    for questDesc in getattr(toon, 'quests', ()) or ():
        if isPinnable(questDesc):
            return [int(questDesc[0]), int(questDesc[1]),
                    int(questDesc[2]), int(questDesc[3])]
    return None


def assignPinnedTask(air, toon, pinned, log=None):
    """Hand ``pinned`` back to a resident through the real QuestManager.

    ``npc`` is intentionally omitted: there is no officer standing here, and
    passing one would charge a For Fun gag-EXP allowance a second time.
    """
    if not pinned:
        return False
    try:
        questId, fromNpcId, toNpcId, rewardId = (int(pinned[0]),
                                                 int(pinned[1]),
                                                 int(pinned[2]),
                                                 int(pinned[3]))
    except (TypeError, ValueError, IndexError):
        return False
    if not Quests.questExists(questId):
        if log:
            log.warning('RESIDENT', '%s(%s) had pinned task %s, which no '
                        'longer exists' % (toon.getName(), toon.doId, questId))
        return False
    if any(questDesc[0] == questId
           for questDesc in getattr(toon, 'quests', ()) or ()):
        return True
    questManager = getattr(air, 'questManager', None)
    if questManager is None:
        return False
    questManager.assignQuest(toon.doId, fromNpcId, questId, rewardId, toNpcId,
                             startingQuest=1)
    if log:
        log.info('RESIDENT', '%s(%s) picked its %s task %s back up' %
                 (toon.getName(), toon.doId, questClassName(questId), questId))
    return True


def residentCounts(zones, minimum, maximum, districtName=''):
    """How many residents each playground keeps, as {zoneId: count}.

    Stable for a given district and band so a restart does not resize the
    permanent cast, but varied between playgrounds so they do not all hold
    an identical number of Toons.
    """
    minimum = max(0, int(minimum))
    maximum = max(minimum, int(maximum))
    counts = {}
    for zoneId in zones:
        rng = random.Random('toontown-resident-count-%s-%s-%s-%s'
                            % (districtName, zoneId, minimum, maximum))
        counts[zoneId] = rng.randint(minimum, maximum)
    return counts


def defaultResidentZones():
    """The story playgrounds, in story order."""
    return list(BotQuests.HOOD_ORDER)


def describeLoadout(loadout):
    tracks = [index for index, access
              in enumerate(loadout.get('trackAccess') or ()) if access]
    return ('%s Laff, tracks %s, pouch %s, jar %s'
            % (loadout.get('maxHp'), tracks, loadout.get('maxCarry'),
               loadout.get('maxMoney')))
