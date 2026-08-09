"""Bot story progression: fresh TTC starts, ToonTasks, and hood migration.

Every bot begins at the first autonomous TTC task tier with the same 16-Laff
starter loadout as a freshly created Toon.  The normal QuestManager remains
authoritative for task offers, completion, rewards, and tier changes.  Reward
tiers map to playgrounds here so BotManagerAI can move a bot through the story
and recycle it after Donald's Dreamland.
"""

import math
import random

from toontown.bots import BotColors
from toontown.hood import ZoneUtil
from toontown.quest import Quests
from toontown.toon import NPCToons
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals

# Playground zones in story order (progression rank 0..5).
HOOD_ORDER = [2000, 1000, 5000, 4000, 3000, 9000]

HOOD_TIERS = {
    # The first two tutorial tiers force one/two tasks and immediately chain
    # into trolley/friend/phone activities that autonomous bots cannot drive.
    # Tier 2 is the first real TTC storyline tier with three officer choices
    # and a For Fun pool, matching the bot interaction requested here.
    2000: Quests.TT_TIER + 2,
    1000: Quests.DD_TIER,
    5000: Quests.DG_TIER,
    4000: Quests.MM_TIER,
    3000: Quests.BR_TIER,
    9000: Quests.DL_TIER,
}

# Laff a real player would have on arrival at each hood.
HOOD_LAFF = {
    2000: (16, 25),
    1000: (25, 34),
    5000: (34, 43),
    4000: (43, 52),
    3000: (52, 61),
    9000: (61, 71),
}

# Gag tracks unlocked beyond the throw/squirt starters.
HOOD_EXTRA_TRACKS = {
    2000: 0,
    1000: 1,
    5000: 2,
    4000: 2,
    3000: 3,
    9000: 4,
}

# Gag pouch and jellybean jar a Toon living in each hood would carry.  The real
# game hands these out as task rewards, so a Toon that never keeps its rewards
# (see toontown.bots.BotResidents) still needs caps that match where it lives --
# otherwise a Donald's Dreamland Toon walks around with the 20-gag starter pouch.
HOOD_CARRY = {
    2000: 20,
    1000: 25,
    5000: 30,
    4000: 40,
    3000: 50,
    9000: 60,
}

HOOD_MAX_MONEY = {
    2000: 40,
    1000: 50,
    5000: 60,
    4000: 80,
    3000: 100,
    9000: 120,
}

# Bump when the shape of a loadout dict changes, so stored ones are rebuilt.
LOADOUT_VERSION = 1

STORY_START_TIER = Quests.TT_TIER + 2
STORY_END_TIER = Quests.DL_TIER + 3

_hqOfficerCache = {}


def hoodRank(hoodZone):
    return HOOD_ORDER.index(hoodZone) if hoodZone in HOOD_ORDER else 0


def hoodForRewardTier(rewardTier):
    """Return the playground whose required storyline owns ``rewardTier``."""
    try:
        rewardTier = int(rewardTier)
    except (TypeError, ValueError):
        rewardTier = STORY_START_TIER
    if rewardTier < Quests.DD_TIER:
        return HOOD_ORDER[0]
    if rewardTier < Quests.DG_TIER:
        return HOOD_ORDER[1]
    if rewardTier < Quests.MM_TIER:
        return HOOD_ORDER[2]
    if rewardTier < Quests.BR_TIER:
        return HOOD_ORDER[3]
    if rewardTier < Quests.DL_TIER:
        return HOOD_ORDER[4]
    return HOOD_ORDER[5]


def cohortCounts(weights, count):
    """Split ``count`` travelling bots across ``weights`` [(zoneId, weight)].

    Largest remainder rather than rounding, because the result has to add up to
    the roster size exactly: plain rounding silently loses the last few bots,
    and a bot with no playground has nowhere to live.
    """
    weights = [(zone, float(weight)) for zone, weight in weights
               if float(weight) > 0]
    count = max(0, int(count))
    if not weights or not count:
        return {}
    total = sum(weight for _, weight in weights)
    exact = {zone: count * weight / total for zone, weight in weights}
    counts = {zone: int(math.floor(value)) for zone, value in exact.items()}
    short = count - sum(counts.values())
    # Biggest fraction first, and on a tie the playground with the bigger share
    # wins: "the rest live in Daisy Gardens" should not lose a bot to Minnie's
    # Melodyland every time the two happen to round to exactly .5.
    order = sorted(exact, key=lambda zone: (counts[zone] - exact[zone],
                                            -exact[zone], zone))
    for zone in order[:max(0, short)]:
        counts[zone] += 1
    return counts


def isLastTierOfHood(rewardTier):
    """Whether finishing ``rewardTier`` finishes its playground's storyline.

    Playgrounds own runs of tiers of very different lengths -- Toontown Central
    owns four and Daisy Gardens exactly one -- so "the storyline is done" is a
    question about where the next tier lives, never about a tier count.
    """
    try:
        rewardTier = int(rewardTier)
    except (TypeError, ValueError):
        return False
    if rewardTier >= STORY_END_TIER:
        return True
    return hoodForRewardTier(rewardTier + 1) != hoodForRewardTier(rewardTier)


def storyCycleFinished(rewardTier):
    """Whether a bot has crossed beyond the Donald's Dreamland task line."""
    try:
        return int(rewardTier) > STORY_END_TIER
    except (TypeError, ValueError):
        return False


def tierNeedsTrackTraining(rewardTier):
    """Whether ``rewardTier`` requires gag-track animation-frame rewards."""
    try:
        rewards = Quests.getRewardsInTier(int(rewardTier))
    except (TypeError, ValueError):
        return False
    return any(isinstance(rewardId, int) and 800 < rewardId < 900
               for rewardId in rewards)


def chooseTrainingTrack(toon, tier=None, rng=random):
    """The gag track a Toon arriving at ``tier`` would have picked to train.

    Uses the real randomized track-choice table so a bot trains one of the two
    tracks its own HQ officer would have offered, not an arbitrary one.
    """
    if tier is None:
        tier = Quests.TT_TIER + 1
    try:
        questId = Quests.chooseTrackChoiceQuest(tier, toon)
        if questId is not None:
            choices = [track for track in Quests.getQuest(questId).getChoices()
                       if track is not None]
            if choices:
                return rng.choice(choices)
    except Exception:
        pass
    locked = Quests.getLockedTrackChoices(toon)
    return rng.choice(locked) if locked else None


def ensureTrackTraining(toon, log=None, rng=random):
    """Put a Toon into gag-track training when its tier cannot finish without it.

    Every playground storyline hands out a run of animation-frame rewards
    (801-899) that only exist while a track is being trained: the offer builder
    skips them whenever nothing is in training, yet the tier-completion check
    still demands every one of them.  A player never notices because the tier
    before each run is the one that starts the training.  Bots deliberately
    join the story at the first *real* TTC tier and skip that tutorial tier, so
    without this they sit at 16 Laff in Toontown Central forever, unable to
    finish the tier and therefore unable to reach the next playground.

    Returns the track now being trained, or ``None`` when nothing was needed.
    """
    try:
        if toon.getTrackProgress()[0] != -1:
            return None
        rewardTier = toon.getRewardTier()
    except Exception:
        return None
    if not tierNeedsTrackTraining(rewardTier):
        return None
    track = chooseTrainingTrack(toon, rng=rng)
    if track is None:
        if log:
            log.warning('TASK', '%s(%s) needs gag training for tier %s but has '
                        'no locked track left to train' %
                        (toon.getName(), toon.doId, rewardTier))
        return None
    toon.b_setTrackProgress(track, 0)
    if log:
        log.info('TASK', '%s(%s) begins training the %s track for tier %s' %
                 (toon.getName(), toon.doId,
                  ToontownBattleGlobals.Tracks[track], rewardTier))
    return track


def hqOfficerIdForHood(hoodZone):
    """An actual HQ officer NPC id in the hood (for quest fromNpc fields)."""
    if hoodZone in _hqOfficerCache:
        return _hqOfficerCache[hoodZone]
    found = None
    for npcId, desc in NPCToons.NPCToonDict.items():
        zoneId = desc[0]
        if desc[5] != NPCToons.NPC_HQ or zoneId <= 0:
            continue
        if ZoneUtil.getCanonicalHoodId(zoneId) == hoodZone:
            found = npcId
            break
    _hqOfficerCache[hoodZone] = found
    return found


# ------------------------------------------------------------------ #
# Outfitting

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


def resetToFreshTtc(toon, log=None):
    """Reset gameplay progression to a 16-Laff, task-ready TTC Toon.

    Identity, DNA, clothes, accessories, estate, friends, and catalog data are
    intentionally preserved.  Story, battle, currency, fishing, gardening,
    racing, golf, and Cog-HQ progress return to their ordinary creation
    defaults so repeatedly recycled bots cannot accumulate unbounded state.
    """
    numTracks = ToontownBattleGlobals.NUM_GAG_TRACKS
    throwTrack = ToontownBattleGlobals.THROW_TRACK
    squirtTrack = ToontownBattleGlobals.SQUIRT_TRACK
    ttc = ToontownGlobals.ToontownCentral

    toon.b_setMaxHp(16)
    toon.b_setHp(16)
    toon.b_setMaxCarry(20)
    toon.b_setMaxMoney(40)
    toon.b_setMoney(40)
    toon.b_setMaxBankMoney(ToontownGlobals.DefaultMaxBankMoney)
    toon.b_setBankMoney(0)

    toon.experience.zeroOutExp()
    toon.b_setExperience(toon.experience.makeNetString())
    trackAccess = [0] * numTracks
    trackAccess[throwTrack] = 1
    trackAccess[squirtTrack] = 1
    toon.b_setTrackAccess(trackAccess)
    toon.b_setTrackProgress(-1, 0)
    toon.b_setTrackBonusLevel([-1] * numTracks)

    toon.inventory.zeroInv(killUber=1)
    toon.inventory.setItem(throwTrack, 0, 10)
    toon.inventory.setItem(squirtTrack, 0, 10)
    toon.b_setInventory(toon.inventory.makeNetString())

    toon.b_setQuestCarryLimit(ToontownGlobals.DefaultQuestCarryLimit)
    toon.b_setQuests([])
    toon.b_setQuestHistory([])
    toon.b_setRewardHistory(STORY_START_TIER, [])
    # The story starts one tier after the tutorial tier that would have put a
    # player into gag training, and the first TTC tier cannot be completed
    # without it (see ensureTrackTraining).  Do this after the reward tier is
    # written so the tier drives the decision.
    ensureTrackTraining(toon, log)

    try:
        gallerySize = max(40, len(toon.getCogStatus()))
    except Exception:
        gallerySize = 40
    toon.b_setCogStatus([1] * gallerySize)
    toon.b_setCogCount([0] * gallerySize)
    toon.b_setCogRadar([0] * 4)
    toon.b_setBuildingRadar([0] * 4)
    toon.b_setCogTypes([0] * 4)
    toon.b_setCogLevels([0] * 4)
    toon.b_setCogParts([0] * 4)
    toon.b_setCogMerits([0] * 4)
    _optionalSetter(toon, 'b_setCogSummonsEarned', [0] * 120)

    # Bots use live fishing, so clearing the bucket as well as the collection
    # is important when a long-running story cycle starts over.
    _optionalSetter(toon, 'b_setFishCollection', [], [], [])
    _optionalSetter(toon, 'b_setMaxFishTank', 10)
    _optionalSetter(toon, 'b_setFishTank', [], [], [])
    _optionalSetter(toon, 'b_setFishingRod', 0)
    _optionalSetter(toon, 'b_setFishingTrophies', [])
    _optionalSetter(toon, 'b_setFlowerCollection', [], [])
    _optionalSetter(toon, 'b_setFlowerBasket', [], [])
    _optionalSetter(toon, 'b_setMaxFlowerBasket', 20)
    _optionalSetter(toon, 'b_setGardenTrophies', [])
    _optionalSetter(toon, 'b_setShovel', 0)
    _optionalSetter(toon, 'b_setShovelSkill', 0)
    _optionalSetter(toon, 'b_setWateringCan', 0)
    _optionalSetter(toon, 'b_setWateringCanSkill', 0)
    _optionalSetter(toon, 'b_setTickets', 200)
    _optionalSetter(toon, 'b_setKartingHistory', [0] * 16)
    _optionalSetter(toon, 'b_setKartingTrophies', [0] * 33)
    _optionalSetter(toon, 'b_setKartingPersonalBest', [0.0] * 18)
    _optionalSetter(toon, 'b_setGolfHistory', [0] * 18)
    _optionalSetter(toon, 'b_setGolfHoleBest', [0] * 18)
    _optionalSetter(toon, 'b_setGolfCourseBest', [0] * 3)
    _optionalSetter(toon, 'b_setPinkSlips', 0)
    _optionalSetter(toon, 'b_setGardenStarted', 0)

    toon.b_setTeleportAccess([])
    toon.b_setHoodsVisited([ttc])
    toon.setZonesVisited([ttc])
    toon.sendUpdate('setZonesVisited', [[ttc]])
    toon.setLastHood(ttc)
    toon.sendUpdate('setLastHood', [ttc])
    toon.setDefaultZone(ttc)
    toon.sendUpdate('setDefaultZone', [ttc])
    _optionalSetter(toon, 'b_setTutorialAck', 1)

    if log:
        log.info('RESET', '%s(%s) reset to 16 Laff with starter gags at TTC '
                 'task tier %s' % (toon.getName(), toon.doId,
                                   STORY_START_TIER))


def hoodsUpTo(hoodZone):
    """Every story playground a Toon living in ``hoodZone`` has been through."""
    return HOOD_ORDER[:hoodRank(hoodZone) + 1]


def resetToFreshHood(toon, hoodZone, log=None):
    """Reset progression to a Toon that has just arrived in ``hoodZone``.

    Toontown Central delegates straight to ``resetToFreshTtc``: the start of
    the story is a fixed 16-Laff Toon, not a sampled one.  Any later hood wipes
    to that same known baseline first and then layers the hood's own laff, gag
    tracks, experience, pouch, jar, task tier and travel history on top, so a
    Toon that lives in Daisy Gardens reads as one -- and, crucially, arrives
    with an *empty* task book at the first tier of that hood's storyline
    instead of somewhere in the middle of another playground's.
    """
    resetToFreshTtc(toon, log if hoodZone == ToontownGlobals.ToontownCentral
                    else None)
    if hoodZone == ToontownGlobals.ToontownCentral:
        return

    loadout = buildHoodLoadout(hoodZone)
    applyHoodLoadout(toon, loadout)

    tier = int(loadout['tier'])
    toon.b_setQuestCarryLimit(ToontownGlobals.DefaultQuestCarryLimit)
    toon.b_setQuests([])
    toon.b_setQuestHistory([])
    toon.b_setRewardHistory(tier, [])
    # Written after the tier, exactly as resetToFreshTtc does: the tier is what
    # decides whether animation-frame rewards are required (see the note on
    # ensureTrackTraining -- without this the Toon can never finish the tier).
    ensureTrackTraining(toon, log)

    visited = hoodsUpTo(hoodZone)
    toon.b_setHoodsVisited(visited)
    toon.b_setTeleportAccess(visited)
    toon.setZonesVisited(visited)
    toon.sendUpdate('setZonesVisited', [visited])
    toon.setLastHood(hoodZone)
    toon.sendUpdate('setLastHood', [hoodZone])
    toon.setDefaultZone(hoodZone)
    toon.sendUpdate('setDefaultZone', [hoodZone])

    if log:
        log.info('RESET', '%s(%s) reset to a fresh playground %s Toon: %s Laff, '
                 'tracks %s, task tier %s' %
                 (toon.getName(), toon.doId, hoodZone, loadout['maxHp'],
                  loadout['trackAccess'], tier))


def _consumeRequiredReward(toon, rewardId, history):
    """Whether ``rewardId`` is already satisfied, removing what satisfied it.

    Deliberately a transcription of the matching in
    ``Quests.avatarHasAllRequiredRewards``: a required id is frequently *not*
    the id that lands in the reward history.  Id 900 stands for "finished any
    gag track", 801-899 stand for one animation frame of whichever track is
    being trained, and the rest go through ``transformReward``.  Comparing the
    raw ids instead would read a nearly finished storyline as barely started.
    """
    if rewardId == 900:
        for actualId in range(901, 911):
            if actualId in history:
                history.remove(actualId)
                return True
        return False
    if isinstance(rewardId, int) and 800 < rewardId < 900:
        index = rewardId - 800
        for trackId in range(ToontownBattleGlobals.NUM_GAG_TRACKS):
            actualId = 1000 + trackId * 100 + index
            if actualId in history:
                history.remove(actualId)
                return True
        return False
    actualId = Quests.transformReward(rewardId, toon)
    if actualId in history:
        history.remove(actualId)
        return True
    if Quests.getRewardClass(rewardId) == Quests.CogSuitPartReward:
        spec = Quests.RewardDict.get(rewardId)
        dept = ToontownGlobals.cogDept2index[spec[1]]
        return bool(toon.hasCogPart(spec[2], dept))
    return False


def tierRewardProgress(toon):
    """How far through the current reward tier this Toon is, as (done, total).

    ``total`` is the tier's required reward list and ``done`` is how many of
    those the Toon has already earned, by the same rules the tier-completion
    check uses -- so a ratio of 1.0 means the playground's storyline is done.
    Returns (0, 0) when the tier is unknown, which callers must read as "no
    idea", not "just started".
    """
    try:
        tier = int(toon.getRewardTier())
        required = list(Quests.getRewardsInTier(tier))
        history = list(toon.getRewardHistory()[1])
    except Exception:
        return 0, 0
    if not required:
        return 0, 0
    done = 0
    for rewardId in required:
        try:
            if _consumeRequiredReward(toon, rewardId, history):
                done += 1
        except Exception:
            continue
    return done, len(required)


def tierRewardFraction(toon):
    """``tierRewardProgress`` as a 0.0..1.0 ratio (0.0 when unknown)."""
    done, total = tierRewardProgress(toon)
    return (done / float(total)) if total else 0.0


def _expLevelFor(track, exp):
    """Experience.getExpLevel for a bare experience number (no Toon needed)."""
    levels = ToontownBattleGlobals.Levels[track]
    level = 0
    for index, amount in enumerate(levels):
        if exp >= amount:
            level = index
    return level


def buildHoodLoadout(hoodZone, rng=None):
    """Return a JSON-serializable laff/gag/money loadout that fits ``hoodZone``.

    Keeping the numbers separate from the Toon is what lets a caller store one
    and put the *same* Toon back together later, which is how playground
    residents stay recognisable forever (see toontown.bots.BotResidents).
    Pass a seeded ``rng`` for a stable result.
    """
    if rng is None:
        rng = random.Random()
    rank = hoodRank(hoodZone)
    numTracks = ToontownBattleGlobals.NUM_GAG_TRACKS
    throwTrack = ToontownBattleGlobals.THROW_TRACK
    squirtTrack = ToontownBattleGlobals.SQUIRT_TRACK

    low, high = HOOD_LAFF.get(hoodZone, HOOD_LAFF[2000])
    maxHp = rng.randint(low, high)

    trackAccess = [0] * numTracks
    trackAccess[throwTrack] = 1
    trackAccess[squirtTrack] = 1
    extraTracks = [t for t in range(numTracks)
                   if t not in (throwTrack, squirtTrack)]
    rng.shuffle(extraTracks)
    for t in extraTracks[:HOOD_EXTRA_TRACKS.get(hoodZone, 0)]:
        trackAccess[t] = 1

    experience = [0] * numTracks
    for track in range(numTracks):
        if not trackAccess[track]:
            continue
        levels = ToontownBattleGlobals.Levels[track]
        maxIdx = len(levels) - 1
        # Rank 0 toons carry level 1-2 gags; rank 5 toons approach (but rarely
        # hold) the top level, scaled to however many levels the track has.
        target = 1 + int(round(rank * (maxIdx - 2) / 5.0))
        gagLevel = max(0, min(target + rng.randint(-1, 1), maxIdx - 1))
        exp = levels[gagLevel]
        if gagLevel + 1 <= maxIdx:
            exp += rng.randint(0, max(levels[gagLevel + 1] - exp - 1, 0))
        experience[track] = exp

    maxCarry = HOOD_CARRY.get(hoodZone, HOOD_CARRY[2000])
    maxMoney = HOOD_MAX_MONEY.get(hoodZone, HOOD_MAX_MONEY[2000])
    # Build the pouch against the same limits InventoryBase enforces, so what
    # is stored here is exactly what the Toon ends up holding.
    inventory = []
    carried = 0
    for track in range(numTracks):
        if not trackAccess[track]:
            continue
        expLevel = _expLevelFor(track, experience[track])
        maxIdx = len(ToontownBattleGlobals.Levels[track]) - 1
        for level in range(min(expLevel, maxIdx) + 1):
            try:
                slotMax = ToontownBattleGlobals.CarryLimits[track][expLevel][level]
            except (IndexError, KeyError):
                slotMax = 0
            amount = min(rng.randint(1, 5), slotMax, maxCarry - carried)
            if amount <= 0:
                continue
            inventory.append([track, level, amount])
            carried += amount

    return {
        'version': LOADOUT_VERSION,
        'hoodZone': hoodZone,
        'maxHp': maxHp,
        'maxCarry': maxCarry,
        'maxMoney': maxMoney,
        'money': rng.randint(rank * 5, maxMoney),
        'trackAccess': trackAccess,
        'experience': experience,
        'inventory': inventory,
        'tier': HOOD_TIERS.get(hoodZone, Quests.TT_TIER),
        # A SpeedChat colour gives each bot its own nametag name colour and
        # chat-balloon colour (both derive from speedChatStyleIndex).
        'speedChatStyle': BotColors.randomSpeedChatStyleIndex(rng),
    }


def applyHoodLoadout(toon, loadout):
    """Put a loadout from ``buildHoodLoadout`` on ``toon``.  Body stats only.

    Quest book, tier, and reward history are deliberately not touched here:
    the travelling cast and the resident cast want different task policies on
    top of the same physical Toon.
    """
    numTracks = ToontownBattleGlobals.NUM_GAG_TRACKS

    def pad(values):
        values = list(values or [])
        return (values + [0] * numTracks)[:numTracks]

    maxHp = max(1, int(loadout.get('maxHp', 16)))
    toon.b_setMaxHp(maxHp)
    toon.b_setHp(maxHp)
    # Capacity first: InventoryBase refuses gags that do not fit the pouch.
    toon.b_setMaxCarry(int(loadout.get('maxCarry', 20)))
    toon.b_setMaxMoney(int(loadout.get('maxMoney', 40)))

    trackAccess = pad(loadout.get('trackAccess'))
    toon.b_setTrackAccess(trackAccess)
    toon.b_setTrackProgress(-1, 0)
    toon.b_setTrackBonusLevel([-1] * numTracks)

    experience = pad(loadout.get('experience'))
    for track in range(numTracks):
        toon.experience.setExp(track,
                               experience[track] if trackAccess[track] else 0)
    toon.b_setExperience(toon.experience.makeNetString())

    toon.inventory.zeroInv(killUber=1)
    for item in loadout.get('inventory') or ():
        try:
            track, level, amount = int(item[0]), int(item[1]), int(item[2])
        except (TypeError, ValueError, IndexError):
            continue
        if 0 <= track < numTracks and trackAccess[track] and amount > 0:
            toon.inventory.addItems(track, level, amount)
    toon.b_setInventory(toon.inventory.makeNetString())

    toon.b_setMoney(max(0, min(int(loadout.get('money', 0)),
                               toon.getMaxMoney())))
    style = loadout.get('speedChatStyle')
    if style is not None:
        toon.b_setSpeedChatStyleIndex(int(style))


def outfitToonForHood(toon, hoodZone, log=None):
    """Set laff, gag tracks, experience, inventory, and money for the hood."""
    loadout = buildHoodLoadout(hoodZone)
    applyHoodLoadout(toon, loadout)

    # Do not manufacture a task here.  An empty list is intentional: BotBrain
    # sees the open task slot, walks to a real HQ officer, receives the normal
    # server-generated choices, and accepts one through QuestManagerAI.
    toon.b_setQuestCarryLimit(ToontownGlobals.DefaultQuestCarryLimit)
    toon.b_setQuests([])
    toon.b_setQuestHistory([])
    toon.b_setRewardHistory(loadout['tier'], [])
    questId = None
    if log:
        log.info('OUTFIT', 'Bot "%s" outfitted for hood %s: laff=%s tracks=%s '
                           'task=%s' % (toon.getName(), hoodZone,
                                        loadout['maxHp'],
                                        loadout['trackAccess'], questId))
    return questId


# ------------------------------------------------------------------ #
# Cog HQ crews (the permanent per-HQ cast; see toontown.bots.BotCogHQ)

# Laff, pouch, and top gag level for a Toon that lives at a Cog HQ.  These are
# not story numbers -- the story ladder ends at 71 Laff in Donald's Dreamland,
# which would not clear a Lawbot Office D elevator (96) let alone a Back Nine
# one (106).  Each band is set above both the elevator's own minimum
# (ToontownGlobals.FactoryLaffMinimums) and the AI helper floor Group Finder
# applies to that department's hardest facility, so a crew Toon is eligible for
# every objective its HQ offers rather than only the easy one.
COG_HQ_LAFF = {
    's': (55, 70),
    'm': (80, 95),
    'l': (100, 112),
    'c': (112, 125),
}

COG_HQ_CARRY = {'s': 65, 'm': 70, 'l': 75, 'c': 80}

# Highest experience level (zero-based) the crew's best tracks reach.  Bossbot
# Back Nine asks for level 6, which really is a maxed track, so Bossbot crews
# get one; the rest stop short of the uber.
COG_HQ_GAG_LEVEL = {'s': 4, 'm': 5, 'l': 5, 'c': 6}

# A maxed Toon in this game carries nine of the ten tracks (see the track
# training arcs), so crews are built the same way rather than with all ten.
COG_HQ_TRACKS_MISSING = 1

COG_HQ_MAX_MONEY = 200


def buildCogHqLoadout(dept, rng=None):
    """Return a laff/gag/money loadout for a Toon that lives at ``dept``'s HQ.

    Same shape as :func:`buildHoodLoadout` so :func:`applyHoodLoadout` can put
    it on a Toon unchanged; only the numbers are endgame rather than story.
    """
    if rng is None:
        rng = random.Random()
    dept = str(dept or 's')[:1]
    if dept not in COG_HQ_LAFF:
        dept = 's'
    numTracks = ToontownBattleGlobals.NUM_GAG_TRACKS
    throwTrack = ToontownBattleGlobals.THROW_TRACK
    squirtTrack = ToontownBattleGlobals.SQUIRT_TRACK

    low, high = COG_HQ_LAFF[dept]
    maxHp = rng.randint(low, high)
    topLevel = COG_HQ_GAG_LEVEL[dept]

    # Throw and squirt are always in; one random track is left out so the crew
    # reads as a cast of nearly-maxed Toons rather than ten identical ones.
    trackAccess = [1] * numTracks
    optional = [t for t in range(numTracks)
                if t not in (throwTrack, squirtTrack)]
    rng.shuffle(optional)
    for track in optional[:max(0, min(COG_HQ_TRACKS_MISSING, len(optional)))]:
        trackAccess[track] = 0

    experience = [0] * numTracks
    for track in range(numTracks):
        if not trackAccess[track]:
            continue
        levels = ToontownBattleGlobals.Levels[track]
        maxIdx = len(levels) - 1
        gagLevel = max(0, min(topLevel - rng.randint(0, 1), maxIdx))
        exp = levels[gagLevel]
        if gagLevel + 1 <= maxIdx:
            exp += rng.randint(0, max(levels[gagLevel + 1] - exp - 1, 0))
        experience[track] = exp
    # At least one track must actually reach the department's top level, or a
    # run of unlucky rolls could leave a whole crew under its own facility's
    # gag-level floor.
    best = max(range(numTracks),
               key=lambda track: (trackAccess[track], experience[track]))
    experience[best] = max(
        experience[best],
        ToontownBattleGlobals.Levels[best][
            min(topLevel, len(ToontownBattleGlobals.Levels[best]) - 1)])

    maxCarry = COG_HQ_CARRY[dept]
    inventory = []
    carried = 0
    for track in range(numTracks):
        if not trackAccess[track]:
            continue
        expLevel = _expLevelFor(track, experience[track])
        maxIdx = len(ToontownBattleGlobals.Levels[track]) - 1
        for level in range(min(expLevel, maxIdx) + 1):
            try:
                slotMax = ToontownBattleGlobals.CarryLimits[track][expLevel][level]
            except (IndexError, KeyError):
                slotMax = 0
            amount = min(slotMax, max(0, maxCarry - carried))
            if amount <= 0:
                continue
            inventory.append([track, level, amount])
            carried += amount

    return {
        'version': LOADOUT_VERSION,
        'hoodZone': None,
        'cogHqDept': dept,
        'maxHp': maxHp,
        'maxCarry': maxCarry,
        'maxMoney': COG_HQ_MAX_MONEY,
        'money': COG_HQ_MAX_MONEY,
        'trackAccess': trackAccess,
        'experience': experience,
        'inventory': inventory,
        'tier': HOOD_TIERS[HOOD_ORDER[-1]],
        'speedChatStyle': BotColors.randomSpeedChatStyleIndex(rng),
    }


def outfitCogHqCrew(toon, dept, homeZone, log=None):
    """Build a Toon that lives at a Cog HQ and works its facilities forever.

    Deliberately *not* a per-login rebuild the way a playground resident is
    (see :func:`toontown.bots.BotResidents.resetResident`): a crew Toon's Cog
    suit parts and merits are the whole arc, and wiping them every login would
    leave it stuck on its first facility run for good.  Only the body, the
    empty task book, and the travel history are set here.
    """
    loadout = buildCogHqLoadout(dept)
    applyHoodLoadout(toon, loadout)

    # A zero carry limit is the same lever residents use from the other side:
    # QuestManager.needsQuest returns 0, so the Toon never walks to an HQ
    # officer and never accepts work it has no intention of doing.
    toon.b_setQuests([])
    toon.b_setQuestCarryLimit(0)
    toon.b_setQuestHistory([])
    toon.b_setRewardHistory(int(loadout['tier']), [])

    visited = hoodsUpTo(homeZone)
    toon.b_setHoodsVisited(visited)
    toon.b_setTeleportAccess(visited)
    toon.setZonesVisited(visited)
    toon.sendUpdate('setZonesVisited', [visited])
    toon.setLastHood(homeZone)
    toon.sendUpdate('setLastHood', [homeZone])
    toon.setDefaultZone(homeZone)
    toon.sendUpdate('setDefaultZone', [homeZone])

    if log:
        log.info('COGHQ', '%s(%s) outfitted as %s crew: %s Laff, tracks %s'
                 % (toon.getName(), toon.doId, dept, loadout['maxHp'],
                    loadout['trackAccess']))
    return loadout


# ------------------------------------------------------------------ #
# Gag shop restocking

def needsGagRestock(toon):
    """Whether a visit to the gag shop would meaningfully refill this toon."""
    inventory = getattr(toon, 'inventory', None)
    if inventory is None:
        return False
    # At 55% the cast spent more time commuting to the gag shop than using its
    # gags, and one obstructed doorway could monopolize a bot for the rest of a
    # session.  Real players normally restock when genuinely low, not after a
    # handful of fights.
    return inventory.totalProps < max(1, int(toon.getMaxCarry() * 0.30))


def restockGagsStrongestFirst(toon, budget=None):
    """Refill the toon's gags, buying the strongest available gags first.

    Walks gag levels from the highest regular level down to level 1
    cupcakes, filling every unlocked track (highest-experience tracks get
    first pick) until the per-item caps or the toon's carry limit stop it.
    InventoryBase.addItem already enforces track access, experience level,
    per-item maximums, and max carry, so the loops simply add until refused.

    ``budget`` caps how many gags are added.  The results screen after a
    trolley minigame charges one jellybean per gag, so the caller there passes
    what the Toon can actually afford and pays for what came back.
    """
    inventory = getattr(toon, 'inventory', None)
    if inventory is None:
        return 0
    if budget is not None and budget <= 0:
        return 0
    numTracks = ToontownBattleGlobals.NUM_GAG_TRACKS
    added = 0
    for level in range(ToontownBattleGlobals.LAST_REGULAR_GAG_LEVEL, -1, -1):
        tracks = [t for t in range(numTracks) if toon.hasTrackAccess(t)]
        tracks.sort(key=lambda t: toon.experience.getExp(t), reverse=True)
        for track in tracks:
            if budget is not None and added >= budget:
                break
            # A full jar holds well under 100 gags; this bound is only a
            # guard against an addItem implementation change ever looping.
            for _ in range(100):
                if budget is not None and added >= budget:
                    break
                # addItem returns the new count on success but NEGATIVE
                # sentinels (not just falsy values) when an item cap, the
                # carry limit, or the access check refuses the gag.
                if inventory.addItem(track, level) <= 0:
                    break
                added += 1
        if budget is not None and added >= budget:
            break
    if added:
        toon.b_setInventory(inventory.makeNetString())
    return added


# ------------------------------------------------------------------ #
# Task selection / task NPC -> playground POI

def _questPairs(toon):
    """Return valid ``(questDesc, quest)`` pairs in Shticker Book order."""
    pairs = []
    for questDesc in getattr(toon, 'quests', ()) or ():
        try:
            quest = Quests.getQuest(questDesc[0])
        except Exception:
            quest = None
        if quest is not None:
            pairs.append((questDesc, quest))
    return pairs


def _taskIsComplete(questDesc, quest):
    """Whether a task class supported by bot activities reached its goal."""
    if questDesc is None or quest is None:
        return False
    if _sellbotFactoryQuest(quest):
        if quest.__class__.__name__ in ('FactoryQuest',
                                        'FactoryNewbieQuest'):
            return questDesc[4] >= quest.getNumFactories()
        return questDesc[4] >= quest.getNumCogs()
    if questIsSilentlySkipped(questDesc[0]):
        return questDesc[4] >= 1000
    if isinstance(quest, getattr(Quests, 'RecoverItemQuest', ())):
        return _recoverProgress(questDesc) >= quest.getNumItems()
    fishClass = getattr(Quests, 'FishQuest', None)
    if fishClass is not None and quest.__class__ is fishClass:
        return questDesc[4] >= quest.getNumFish()
    buildingClass = getattr(Quests, 'BuildingQuest', None)
    if buildingClass is not None and quest.__class__ is buildingClass:
        return questDesc[4] >= quest.getNumBuildings()
    trolleyClass = getattr(Quests, 'TrolleyQuest', None)
    if trolleyClass is not None and quest.__class__ is trolleyClass:
        # One ride is the whole objective (QuestManagerAI marks progress from
        # the results screen); see BotMinigames.
        return questDesc[4] >= 1
    if quest.__class__ in _ordinaryCogQuestClasses():
        return questDesc[4] >= quest.getNumCogs()
    # Visit/delivery and special task classes remain authoritative at their
    # destination NPC; their progress fields are not consistent enough to
    # guess here.
    return False


# These NPC classes all use DistributedNPCToonAI's authoritative
# QuestManager interaction.  Service NPCs (tailors, clerks, fishermen, and so
# on) have their own interaction protocols and must not be treated as task
# hand-in destinations just because they happen to occupy a Toon interior.
_QUEST_NPC_TYPES = frozenset((
    NPCToons.NPC_REGULAR,
    NPCToons.NPC_SPECIALQUESTGIVER,
    NPCToons.NPC_FLIPPYTOONHALL,
))


def npcBuildingSpec(npcId, hoodZone=None):
    """Describe the canonical Toon building occupied by a task NPC.

    This is deliberately a pure lookup.  BotManagerAI resolves the canonical
    building to its live district object and current Toon/Cog ownership state.
    Keeping those two jobs separate also makes quest offer scoring possible
    before the bot has entered the target street's AI-interest zone.
    """
    if npcId in (Quests.Any, Quests.Same, Quests.ToonHQ,
                 Quests.ToonTailor):
        return None
    desc = NPCToons.NPCToonDict.get(npcId)
    if (desc is None or desc[0] <= 0 or desc[5] not in _QUEST_NPC_TYPES
            or not ZoneUtil.isInterior(desc[0])):
        return None
    interiorZone = int(desc[0])
    hood = ZoneUtil.getCanonicalHoodId(interiorZone)
    if (hoodZone is not None and
            ZoneUtil.getCanonicalHoodId(hoodZone) != hood):
        return None
    branch = ZoneUtil.getBranchZone(interiorZone)
    return {
        'npcId': int(npcId),
        'interiorZone': interiorZone,
        'branch': branch,
        'hood': hood,
        'block': interiorZone % 100,
        'street': not ZoneUtil.isPlayground(branch),
    }


def _npcTaskObjectiveComplete(toon, questDesc, quest):
    """Whether this task is ready for its named NPC interaction now."""
    immediateClasses = tuple(
        cls for cls in (
            getattr(Quests, 'VisitQuest', None),
            getattr(Quests, 'DeliverItemQuest', None),
            getattr(Quests, 'TrackChoiceQuest', None),
        ) if cls is not None)
    if isinstance(quest, immediateClasses):
        return True

    deliverGagClass = getattr(Quests, 'DeliverGagQuest', None)
    if deliverGagClass is not None and isinstance(quest, deliverGagClass):
        inventory = getattr(toon, 'inventory', None)
        if inventory is None:
            return False
        try:
            track, level = quest.getGagType()
            return inventory.numItem(track, level) >= quest.getNumGags()
        except Exception:
            return False
    return _taskIsComplete(questDesc, quest)


def taskNpcSpec(toon, hoodZone=None):
    """Return the best named-NPC destination in the Toon's task book.

    Ready-to-talk tasks win over unfinished objectives, then Shticker Book
    order breaks ties.  ``complete`` means the objective is ready for the real
    NPC interaction; it never means that the task was advanced synthetically.
    The interaction itself remains QuestManagerAI's responsibility.
    """
    candidates = []
    for slot, (questDesc, quest) in enumerate(_questPairs(toon)):
        try:
            spec = npcBuildingSpec(questDesc[2], hoodZone)
        except Exception:
            spec = None
        if spec is None:
            continue
        complete = _npcTaskObjectiveComplete(toon, questDesc, quest)
        candidate = dict(spec)
        candidate.update({
            'complete': bool(complete),
            'objectiveComplete': bool(complete),
            'slot': slot,
            'questId': int(questDesc[0]),
            'questDesc': questDesc,
            'questClass': quest.__class__.__name__,
        })
        candidates.append((0 if complete else 1, slot, candidate))
    candidates.sort(key=lambda item: (item[0], item[1]))
    return candidates[0][2] if candidates else None


def _taskDestinationCandidates(toon, hoodZone, pois):
    """Sorted ``(completePriority, slot, poiName, toNpcId)`` task targets."""
    if not pois:
        return []
    candidates = []
    for index, (questDesc, quest) in enumerate(_questPairs(toon)):
        poiName = poiNameForNpc(questDesc[2], hoodZone, pois)
        if poiName:
            # A completed second task should not wait behind an unfinished
            # first task.  Otherwise preserve the Shticker Book order.
            candidates.append((0 if _taskIsComplete(questDesc, quest) else 1,
                               index, poiName, questDesc[2]))
    candidates.sort()
    return candidates


def poiNameForToonTask(toon, hoodZone, pois):
    """Return the best reachable task destination across every occupied slot."""
    candidates = _taskDestinationCandidates(toon, hoodZone, pois)
    return candidates[0][2] if candidates else None


def npcIdForToonTask(toon, hoodZone, pois, poiName=None):
    """Return the NPC id associated with the best reachable task target."""
    for _complete, _slot, candidatePoi, toNpcId in (
            _taskDestinationCandidates(toon, hoodZone, pois)):
        if poiName is None or candidatePoi == poiName:
            return toNpcId
    return None


def poiNameForNpc(toNpcId, hoodZone, pois):
    """Return a configured playground-service POI for an NPC.

    Named task NPC shops are resolved dynamically by ``npcBuildingSpec`` and
    BotManagerAI.npcVisitPoi; they intentionally do not masquerade as entries
    in the static playground POI table returned by this function.
    """
    if not pois:
        return None

    if toNpcId == Quests.ToonHQ:
        return 'hq' if 'hq' in pois else None
    if toNpcId == Quests.ToonTailor:
        return None

    desc = NPCToons.NPCToonDict.get(toNpcId)
    if desc is None or desc[0] <= 0:
        return None
    npcZone = desc[0]
    if ZoneUtil.getCanonicalHoodId(npcZone) != hoodZone:
        return None

    # A named HQ officer can be reached through the existing HQ interior.  The
    # brain gives that exact NPC priority instead of choosing a random clerk.
    if desc[5] == NPCToons.NPC_HQ and 'hq' in pois:
        return 'hq'

    inner = npcZone % 1000
    if 500 <= inner < 600:
        for name, poi in pois.items():
            if (poi.get('interiorZone') == npcZone
                    and poi.get('kind') in ('hq', 'gag_shop')):
                return name
    return None


def npcDestinationSupported(toNpcId, hoodZone, pois):
    """Whether bots have a real interaction path to this quest NPC."""
    return bool(poiNameForNpc(toNpcId, hoodZone, pois)
                or npcBuildingSpec(toNpcId, hoodZone))


# ------------------------------------------------------------------ #
# Choosing which offered toontask to take
#
# When an HQ officer offers a choice, a real player reads the offers and picks
# one they can actually get done.  A bot that picks at random regularly took a
# task with no route to progress -- a boss fight, a facility run, a minigame,
# or a newbie task that needs a real low-laff player along -- and then sat on
# it until something else cleared it, which also blocked every reward behind
# it.  Score by what this bot can genuinely finish on its own.

# Higher is more completable by a bot working alone.
_QUEST_CAPABILITY = {
    # Street Cog work: what bots are best at, and what their hunt/battle
    # activities are actually built around.
    'CogQuest': 5,
    'CogTrackQuest': 5,
    'CogLevelQuest': 5,
    'SkelecogQuest': 4,
    'SkelecogTrackQuest': 4,
    'SkelecogLevelQuest': 4,
    'SkeleReviveQuest': 4,
    'V2CogQuest': 4,
    'V2CogTrackQuest': 4,
    'V2CogLevelQuest': 4,
    # Cog-held or fish-held recoveries; both have real bot activities.
    'RecoverItemQuest': 4,
    'BuildingQuest': 3,
    'FishQuest': 3,
    # Riding the trolley is a real bot activity now (see BotMinigames).
    'TrolleyQuest': 4,
    # Pure "go speak to someone" work, only as good as the destination.
    'VisitQuest': 3,
    'TrackChoiceQuest': 3,
    'DeliverItemQuest': 2,
    'DeliverGagQuest': 2,
}

# Unsupported boss fights and special objectives still use the deferred path.
_QUEST_UNSUPPORTED = 0

# This is the broad class set that can contain deferred objectives.  The
# location-aware checks below remove implemented facilities and the Sellbot VP
# from it before any counter is completed off-screen.
_SILENT_SKIP_QUEST_CLASSES = frozenset((
    'FactoryQuest',
    'FactoryNewbieQuest',
    'ForemanQuest',
    'ForemanNewbieQuest',
    'VPQuest',
    'VPNewbieQuest',
    'RescueQuest',
    'RescueNewbieQuest',
    'MintQuest',
    'MintNewbieQuest',
    'SupervisorQuest',
    'SupervisorNewbieQuest',
    'CFOQuest',
    'CFONewbieQuest',
    'CogPartQuest',
    'CogPartNewbieQuest',
))


def _questClassIsSilentlySkipped(questClass):
    return (questClass is not None
            and questClass.__name__ in _SILENT_SKIP_QUEST_CLASSES)


def _sellbotFactoryQuest(quest):
    """Whether ``quest`` can advance in the implemented Sellbot Factory."""
    if quest is None or quest.__class__.__name__ not in (
            'FactoryQuest', 'FactoryNewbieQuest',
            'ForemanQuest', 'ForemanNewbieQuest'):
        return False
    try:
        location = quest.getLocation()
    except Exception:
        return False
    return location in (
        Quests.Anywhere, ToontownGlobals.SellbotHQ,
        ToontownGlobals.SellbotFactoryInt)


def _cashbotFacilityQuest(quest):
    """Whether ``quest`` advances through the implemented Cashbot Mints."""
    if quest is None or quest.__class__.__name__ not in (
            'MintQuest', 'MintNewbieQuest',
            'SupervisorQuest', 'SupervisorNewbieQuest'):
        return False
    try:
        location = quest.getLocation()
    except Exception:
        return False
    return location in (
        Quests.Anywhere, ToontownGlobals.CashbotHQ,
        ToontownGlobals.CashbotMintIntA,
        ToontownGlobals.CashbotMintIntB,
        ToontownGlobals.CashbotMintIntC)


def _sellbotBossQuest(quest):
    """Whether ``quest`` advances through the implemented Sellbot VP."""
    if quest is None or quest.__class__.__name__ not in (
            'VPQuest', 'VPNewbieQuest',
            'RescueQuest', 'RescueNewbieQuest'):
        return False
    try:
        location = quest.getLocation()
    except Exception:
        return False
    # VP reward credit is assigned with the department HQ as the task zone.
    return location in (
        Quests.Anywhere, ToontownGlobals.SellbotHQ)


def _supportedInstancedQuest(quest):
    return (_sellbotFactoryQuest(quest) or
            _cashbotFacilityQuest(quest) or
            _sellbotBossQuest(quest))


def _cogHqFacilityActivities():
    """Cog HQ objective locations a bot can reach, and the run that serves them.

    A facility's battles report their task zone as the facility id rather than
    the dynamic instance zone -- DistributedBattleFactoryAI and
    DistributedMintBattleAI both hand ``getTaskZoneId()`` to the reward path --
    and ``ZoneUtil.getCanonicalHoodId`` folds that id back onto the owning HQ.
    So an objective located in Sellbot HQ genuinely ticks up inside a Sellbot
    Factory run, and a Cashbot HQ one inside a Mint run.  Bots already know how
    to travel to and clear both (see toontown.bots.BotFacilities).
    """
    from toontown.bots import BotFacilities
    return {
        ToontownGlobals.SellbotHQ: BotFacilities.SELLBOT_FACTORY,
        ToontownGlobals.CashbotHQ: BotFacilities.CASHBOT_MINT,
    }


def _isOrdinaryCogObjective(quest):
    """Whether ``quest``'s counter is moved by ordinary Cog battles.

    Exact class membership for the defeat quests, because BuildingQuest inherits
    CogQuest and a Cog building is not something a facility run can credit.
    """
    if quest is None:
        return False
    if quest.__class__ in _ordinaryCogQuestClasses():
        return True
    recoverClass = getattr(Quests, 'RecoverItemQuest', None)
    if recoverClass is not None and isinstance(quest, recoverClass):
        try:
            return quest.getHolder() != Quests.AnyFish
        except Exception:
            return False
    return False


def cogHqObjectiveActivity(quest):
    """The facility activity that can credit this Cog HQ objective, or None.

    Some playground storylines route a required reward through a stage whose
    Cogs live in a Cog HQ (Daisy Gardens sends Toons to Sellbot HQ, Donald's
    Dreamland to Cashbot HQ).  Those stages are ordinary defeat/recovery
    objectives, not facility-class quests, so they need their own recognition.
    """
    if not _isOrdinaryCogObjective(quest):
        return None
    try:
        location = quest.getLocation()
    except Exception:
        return None
    return _cogHqFacilityActivities().get(location)


def _cogHqObjectiveLocationOk(questId):
    """Whether ``questId``'s out-of-hood location is a reachable Cog HQ."""
    try:
        return cogHqObjectiveActivity(Quests.getQuest(questId)) is not None
    except Exception:
        return False


def questIsSilentlySkipped(questId):
    """Whether ``questId`` is an explicitly deferred facility/boss task."""
    try:
        quest = Quests.getQuest(questId)
        return (_questClassIsSilentlySkipped(quest.__class__)
                and not _supportedInstancedQuest(quest))
    except Exception:
        return False


def completeSilentlySkippedTasks(toon, log=None):
    """Finish unsupported facility/boss counters without running an instance.

    Returns the number of counters changed.  The task itself stays in the
    Shticker Book and must be handed to its real destination NPC, preserving
    continuations, rewards, quest history, and tier advancement.
    """
    quests = [list(questDesc)
              for questDesc in (getattr(toon, 'quests', ()) or ())]
    changed = []
    for questDesc in quests:
        if (len(questDesc) >= 5
                and questIsSilentlySkipped(questDesc[0])
                and questDesc[4] < 1000):
            questDesc[4] = 1000
            changed.append(questDesc[0])
    if not changed:
        return 0
    toon.b_setQuests(quests)
    if log:
        for questId in changed:
            try:
                className = Quests.getQuestClass(questId).__name__
            except Exception:
                className = 'facility/boss'
            log.info('TASK', '%s(%s) silently completed deferred %s '
                     'objective %s' % (toon.getName(), toon.doId,
                                       className, questId))
    return len(changed)


def _questCapability(questId):
    """How completable ``questId`` is for a bot working on its own."""
    try:
        questClass = Quests.getQuestClass(questId)
    except Exception:
        return _QUEST_UNSUPPORTED
    if questClass is None:
        return _QUEST_UNSUPPORTED
    try:
        if _supportedInstancedQuest(Quests.getQuest(questId)):
            return 4
    except Exception:
        pass
    if _questClassIsSilentlySkipped(questClass):
        return 2
    # A NewbieQuest only counts when a genuinely new player is in the battle,
    # so a bot can grind one forever without the counter ever moving.
    newbieClass = getattr(Quests, 'NewbieQuest', None)
    if newbieClass is not None and issubclass(questClass, newbieClass):
        return _QUEST_UNSUPPORTED
    return _QUEST_CAPABILITY.get(questClass.__name__, _QUEST_UNSUPPORTED)


def _questStageCompletable(toon, questId, hoodZone, pois, previousToNpcId,
                           seen):
    """Whether one forced continuation and everything after it is actionable."""
    if questId in seen or not Quests.questExists(questId):
        return False
    seen = set(seen)
    seen.add(questId)

    # Core getNextQuest skips a filtered continuation and follows that stage's
    # own next link. Mirror that before applying activity capability checks.
    try:
        if not Quests.getQuestClass(questId).filterFunc(toon):
            return _questContinuationsCompletable(
                toon, questId, hoodZone, pois, previousToNpcId, seen)
    except Exception:
        return False

    if not _questCapability(questId):
        return False

    toNpcId = Quests.getQuestToNpcId(questId)
    if toNpcId == Quests.Any:
        # This is the same concrete fallback used by Quests.getNextQuest.
        toNpcId = 2004
    elif toNpcId == Quests.Same:
        toNpcId = previousToNpcId
    if not npcDestinationSupported(toNpcId, hoodZone, pois):
        return False

    try:
        sellbotFactoryQuest = _sellbotFactoryQuest(Quests.getQuest(questId))
    except Exception:
        sellbotFactoryQuest = False
    if (not questIsSilentlySkipped(questId) and not sellbotFactoryQuest
            and not _cogHqObjectiveLocationOk(questId)):
        try:
            quest = Quests.getQuest(questId)
            location = quest.getLocation()
            if (location != Quests.Anywhere
                    and ZoneUtil.getCanonicalHoodId(location) != hoodZone):
                return False
        except AttributeError:
            pass
        except Exception:
            return False

    return _questContinuationsCompletable(
        toon, questId, hoodZone, pois, toNpcId, seen)


def _questContinuationsCompletable(toon, questId, hoodZone, pois,
                                    previousToNpcId, seen=()):
    """Conservatively validate every branch the core may force-assign next."""
    try:
        nextQuest = Quests.QuestDict[questId][Quests.QuestDictNextQuestIndex]
    except Exception:
        return False
    if nextQuest == Quests.NA:
        return True
    nextIds = nextQuest if isinstance(nextQuest, tuple) else (nextQuest,)
    return bool(nextIds) and all(
        _questStageCompletable(toon, nextId, hoodZone, pois,
                               previousToNpcId, seen)
        for nextId in nextIds)


# Spare filler-pool tasks kept in hand for the storyline.  Absorbs the churn
# from offers a bot declines for an unreachable destination and from quests
# temporarily filtered out because a held task already involves their NPC.
FILLER_POOL_RESERVE = 8


def _requiredRewardsNeedingFiller(toon):
    """How many still-owed required rewards must come from the filler pool.

    A tier's animation-frame rewards have no ordinary quest of their own: the
    offer builder remaps them onto the tier's shared ``Any`` pool (the only
    exception being the themed fishing task, which exists solely for the custom
    animated tracks).  Some tiers also list plain rewards with no dedicated
    quest at all.  Both kinds compete with For Fun work for the same pool.
    """
    try:
        tier = toon.getRewardTier()
        rewardHistory = list(toon.getRewardHistory()[1])
        questHistory = set(toon.getQuestHistory() or ())
        trackId = toon.getTrackProgress()[0]
    except Exception:
        return 0
    byReward = Quests.Tier2Reward2QuestsDict.get(tier, {})
    fishTracks = getattr(Quests, 'TrainingFishTracks', ())
    needed = 0
    for rewardId in Quests.getRewardsInTier(tier):
        if isinstance(rewardId, int) and 800 < rewardId < 900:
            actual = (1000 + trackId * 100 + (rewardId - 800)
                      if trackId >= 0 else None)
            if actual is not None and actual in rewardHistory:
                rewardHistory.remove(actual)
                continue
            # The dedicated fishing task only ever stands in for a custom
            # animated track's frame, so on any other track the frame can only
            # be satisfied out of the filler pool.
            if trackId in fishTracks and any(
                    questId not in questHistory
                    for questId in byReward.get(rewardId, ())):
                continue
            needed += 1
            continue
        try:
            actual = Quests.transformReward(rewardId, toon)
        except Exception:
            continue
        if actual in rewardHistory:
            rewardHistory.remove(actual)
            continue
        if not any(questId not in questHistory
                   for questId in byReward.get(rewardId, ())):
            needed += 1
    return needed


def fillerPoolHeadroom(toon):
    """Filler-pool tasks left over once the storyline's share is set aside.

    Every quest a Toon accepts is struck off its tier's pool for the rest of
    the tier (``Quests.filterQuests`` drops anything in the quest history), so
    a bot that fills its spare task slot with For Fun work on every single visit
    can empty the pool before the tier's last training frames are handed out --
    which strands it on that tier, and therefore in that playground, forever.

    Returns ``None`` when the Toon cannot report the progress this depends on;
    callers treat that as "no reason to hold back" rather than as a dry pool.
    """
    try:
        tier = toon.getRewardTier()
        questHistory = set(toon.getQuestHistory() or ())
    except Exception:
        return None
    pool = Quests.Tier2Reward2QuestsDict.get(tier, {}).get(Quests.Any, ())
    available = sum(1 for questId in pool if questId not in questHistory)
    return available - _requiredRewardsNeedingFiller(toon)


def scoreQuestChoice(toon, choice, hoodZone, pois):
    """Score one offered ``[questId, rewardId, toNpcId]``.  Higher is better."""
    try:
        questId, _rewardId, toNpcId = choice[0], choice[1], choice[2]
    except Exception:
        return -1
    capability = _questCapability(questId)
    if not capability:
        return 0

    # A clothing ticket is redeemed at a tailor, and bots have no tailor
    # interaction at all (npcDestinationSupported rejects them on purpose).
    # Worse, QuestManagerAI.completeQuest refuses a rogue ClothingTicketReward
    # and returns *without removing the task*, so accepting one costs a bot a
    # task slot permanently.  This reward rides the optional pool in nearly
    # every tier, so it comes up often.
    try:
        if Quests.getRewardClass(choice[1]) == Quests.ClothingTicketReward:
            return 0
    except Exception:
        pass

    score = capability * 10

    # Keep a useful mix when the Toon can carry more than one task.  With no
    # active main task, storyline progression wins; once one is already in the
    # book, a completable For Fun offer gets the same strong preference.  This
    # priority never rescues an unsupported task (those returned above).
    activeMain = False
    activeForFun = False
    for questDesc in getattr(toon, 'quests', ()) or ():
        try:
            if Quests.isQuestJustForFun(questDesc[0], questDesc[3]):
                activeForFun = True
            else:
                activeMain = True
        except Exception:
            activeMain = True
    try:
        choiceForFun = Quests.isQuestJustForFun(questId, choice[1])
    except Exception:
        choiceForFun = False
    # For Fun work is drawn from the same finite per-tier pool the storyline's
    # training frames come out of, so once that pool is down to what the tier
    # still owes, taking any more of it would strand this bot on the tier.
    headroom = fillerPoolHeadroom(toon) if choiceForFun else None
    fillerTight = headroom is not None and headroom <= FILLER_POOL_RESERVE
    if choiceForFun and activeMain and not activeForFun and not fillerTight:
        score += 40
    elif not choiceForFun and not activeMain:
        score += 40

    # Do not accept work the current navigator can never hand in.  The normal
    # offer builder resolves Same/Any before the choice reaches us, but retain
    # Same as a defensive exception for a custom quest giver.
    if (toNpcId != Quests.Same and
            not npcDestinationSupported(toNpcId, hoodZone, pois)):
        return 0
    score += 5

    # Bots deliberately do not resume open-world exploration.  A task in a
    # different hood or Cog HQ would therefore never advance, even if its
    # final NPC happened to be reachable.
    try:
        sellbotFactoryQuest = _sellbotFactoryQuest(Quests.getQuest(questId))
    except Exception:
        sellbotFactoryQuest = False
    if (questIsSilentlySkipped(questId) or sellbotFactoryQuest
            or _cogHqObjectiveLocationOk(questId)):
        score += 3
    else:
        try:
            quest = Quests.getQuest(questId)
            location = quest.getLocation()
            if location != Quests.Anywhere:
                if ZoneUtil.getCanonicalHoodId(location) != hoodZone:
                    return 0
            score += 3
        except Exception:
            pass
    # The QuestManager assigns continuation stages automatically, without a
    # second offer screen.  Reject an attractive first Cog task if its forced
    # delivery/trolley/friend stage would strand the bot immediately afterward.
    if not _questContinuationsCompletable(
            toon, questId, hoodZone, pois, toNpcId):
        return 0
    if fillerTight:
        # Still acceptable, so a bot is never left with nothing to do, but it
        # loses to every storyline offer on the same screen.
        return 1
    return score


def chooseQuest(toon, choices, hoodZone, pois, rng=random):
    """Pick which offered toontask to accept, the way a player would.

    Ties are broken randomly so a whole district of bots does not converge on
    one task, but a task the bot cannot progress is never chosen over one it
    can.  Returns the chosen ``[questId, rewardId, toNpcId]``.
    """
    if not choices:
        return None
    scored = []
    for choice in choices:
        try:
            scored.append((scoreQuestChoice(toon, choice, hoodZone, pois),
                           rng.random(), choice))
        except Exception:
            scored.append((0, rng.random(), choice))
    scored.sort(key=lambda item: (-item[0], item[1]))
    # Returning None lets BotBrain visibly ask the officer for a different
    # set instead of knowingly accepting a task it can never complete.
    return scored[0][2] if scored[0][0] > 0 else None


def taskSpeedChatPayload(toon, hoodZone=None, rng=random):
    """Return a real ToonTask SpeedChat payload for this bot, or ``None``.

    The wire format is ``(taskId, toNpcId, progress, msgIndex)``.  Clients use
    those fields to call the quest's own ``getSCStrings`` implementation, so
    the reply automatically includes the correct objective and live progress
    just like a player selecting their task from the SpeedChat menu.
    """
    quests = list(getattr(toon, 'quests', ()) or ())
    if not quests:
        return None

    # When several slots are occupied, report the main storyline task first.
    # Stable sorting preserves the Shticker Book order within each category.
    def taskKind(questDesc):
        try:
            return 1 if Quests.isQuestJustForFun(
                questDesc[0], questDesc[3]) else 0
        except Exception:
            return 0

    quests.sort(key=taskKind)
    for questDesc in quests:
        try:
            taskId, fromNpcId, toNpcId, _rewardId, progress = questDesc
            quest = Quests.getQuest(taskId)
            if quest is None:
                continue

            # TTSCToontaskTerminal requires a nameable NPC.  Stock assignment
            # normally resolves Any/Same already, but custom tasks and old
            # snapshots may still contain those sentinels.
            responseNpcId = toNpcId
            if toNpcId == Quests.Any:
                responseNpcId = Quests.ToonHQ
            elif toNpcId == Quests.Same:
                responseNpcId = (fromNpcId if NPCToons.getNPCName(fromNpcId)
                                 is not None else Quests.ToonHQ)
            if NPCToons.getNPCName(responseNpcId) is None:
                if hoodZone is None:
                    try:
                        hoodZone = ZoneUtil.getCanonicalHoodId(toon.zoneId)
                    except Exception:
                        hoodZone = HOOD_ORDER[0]
                responseNpcId = hqOfficerIdForHood(hoodZone)
            if (responseNpcId is None
                    or NPCToons.getNPCName(responseNpcId) is None):
                continue

            # Do not render getSCStrings on the AI.  Visit/delivery tasks ask
            # base.cr for neighborhood information, which only exists on a
            # client.  The structured SpeedChat field deliberately sends an
            # index so each receiving client can render the text itself.  The
            # first entry is the canonical objective shown in "My Tasks".
            return (int(taskId), int(responseNpcId), int(progress), 0)
        except Exception:
            continue
    return None


# ------------------------------------------------------------------ #
# Cog-defeat toontasks -> street cog hunts
# ------------------------------------------------------------------ #
# Task objectives -> concrete bot activities


def _recoverProgress(questDesc):
    # RecoverItemQuest stores successful finds in the low 16 bits and its
    # consecutive misses in the high 16 bits.
    return questDesc[4] & (pow(2, 16) - 1)


def trolleyTaskUnfinished(toon):
    """Whether this toon still owes a trolley ride to a toontask.

    QuestManagerAI marks the progress from the minigame results screen, so a
    bot finishes this the same way a player does: by taking a seat and
    playing whatever the trolley picks (see toontown.bots.BotMinigames).
    """
    trolleyClass = getattr(Quests, 'TrolleyQuest', None)
    if trolleyClass is None:
        return False
    for questDesc, quest in _questPairs(toon):
        if quest.__class__ is trolleyClass and questDesc[4] < 1:
            return True
    return False


def fishingTaskSpec(toon):
    """Describe an unfinished fishing task, or None.

    Both the original recover-an-item-from-fishing objective and the custom
    catch-a-specific-fish objective use the live fishing pond.  The server
    remains authoritative for which catch advances the task; this helper only
    tells the bot to keep fishing in the required playground.
    """
    completed = None
    fishClass = getattr(Quests, 'FishQuest', None)
    recoverClass = getattr(Quests, 'RecoverItemQuest', None)
    for questDesc, quest in _questPairs(toon):
        spec = None
        if fishClass is not None and quest.__class__ is fishClass:
            progress = questDesc[4]
            spec = {
                'complete': progress >= quest.getNumFish(),
                'progress': progress,
                'count': quest.getNumFish(),
                'location': quest.getLocation(),
                'fishType': quest.getFishType(),
            }
        elif (recoverClass is not None and isinstance(quest, recoverClass)
              and quest.getHolder() == Quests.AnyFish):
            progress = _recoverProgress(questDesc)
            spec = {
                'complete': progress >= quest.getNumItems(),
                'progress': progress,
                'count': quest.getNumItems(),
                'location': quest.getLocation(),
                'fishType': Quests.AnyFish,
            }
        if spec is None:
            continue
        if not spec['complete']:
            return spec
        if completed is None:
            completed = spec
    return completed


def buildingTaskSpec(toon):
    """Describe an unfinished Cog-building task, or None."""
    buildingClass = getattr(Quests, 'BuildingQuest', None)
    if buildingClass is None:
        return None
    completed = None
    for questDesc, quest in _questPairs(toon):
        if quest.__class__ is not buildingClass:
            # BuildingNewbieQuest needs a qualifying real/newbie participant;
            # a solo autonomous run would not advance its real counter.
            continue
        spec = {
            'complete': questDesc[4] >= quest.getNumBuildings(),
            'progress': questDesc[4],
            'count': quest.getNumBuildings(),
            'location': quest.getLocation(),
            'buildingTrack': (None if quest.getBuildingTrack() == Quests.Any
                              else quest.getBuildingTrack()),
            'minFloors': quest.getNumFloors(),
        }
        if not spec['complete']:
            return spec
        if completed is None:
            completed = spec
    return completed


def factoryTaskSpec(toon):
    """Describe a Sellbot Factory/Foreman task the bot can really run."""
    completed = None
    for questDesc, quest in _questPairs(toon):
        if not _sellbotFactoryQuest(quest):
            continue
        className = quest.__class__.__name__
        if className in ('FactoryQuest', 'FactoryNewbieQuest'):
            count = quest.getNumFactories()
            kind = 'factory'
        else:
            count = quest.getNumCogs()
            kind = 'foreman'
        spec = {
            'questId': questDesc[0],
            'complete': questDesc[4] >= count,
            'progress': questDesc[4],
            'count': count,
            'location': quest.getLocation(),
            'kind': kind,
            'needsNewbie': className in (
                'FactoryNewbieQuest', 'ForemanNewbieQuest'),
            'newbieLevel': (quest.getNewbieLevel()
                            if className in (
                                'FactoryNewbieQuest',
                                'ForemanNewbieQuest') else 0),
        }
        if not spec['complete']:
            return spec
        if completed is None:
            completed = spec
    return completed


def cogHqObjectiveSpec(toon):
    """Describe an unfinished Cog-HQ Cog/recovery objective as a facility run.

    These are ordinary defeat/recovery stages that a playground storyline points
    at a Cog HQ.  A bot cannot street-hunt them from its own playground, but the
    facility run it already performs there credits them, so hand them to the same
    activity the facility specs use.
    """
    from toontown.bots import BotFacilities
    completed = None
    for questDesc, quest in _questPairs(toon):
        activity = cogHqObjectiveActivity(quest)
        if activity is None:
            continue
        recoverClass = getattr(Quests, 'RecoverItemQuest', None)
        if recoverClass is not None and isinstance(quest, recoverClass):
            count = quest.getNumItems()
            progress = _recoverProgress(questDesc)
            kind = 'cogHqRecovery'
        else:
            count = quest.getNumCogs()
            progress = questDesc[4]
            kind = 'cogHqCogs'
        objective = BotFacilities.normalizeObjective(
            activity, BotFacilities.objectiveForToon(activity, toon))
        spec = {
            'questId': questDesc[0],
            'complete': progress >= count,
            'progress': progress,
            'count': count,
            'location': quest.getLocation(),
            'kind': kind,
            'activity': activity,
            'objective': objective,
            'facilityId': BotFacilities.facilityIdFor(activity, objective),
            'needsNewbie': False,
            'newbieLevel': 0,
        }
        if not spec['complete']:
            return spec
        if completed is None:
            completed = spec
    return completed


def facilityTaskSpec(toon):
    """Describe an unfinished supported Cog-facility ToonTask.

    Sellbot keeps its logical merit routes.  A Mint task naming one exact Mint
    uses that Mint; generic Cashbot HQ tasks choose the shortest Mint expected
    to finish this Toon's promotion merits.
    """
    factory = factoryTaskSpec(toon)
    if factory and not factory.get('complete'):
        from toontown.bots import BotFacilities
        factory = dict(factory)
        factory['activity'] = BotFacilities.SELLBOT_FACTORY
        factory['objective'] = BotFacilities.objectiveForToon(
            BotFacilities.SELLBOT_FACTORY, toon)
        factory['facilityId'] = ToontownGlobals.SellbotFactoryInt
        return factory

    from toontown.bots import BotFacilities
    completed = None
    for questDesc, quest in _questPairs(toon):
        if not _cashbotFacilityQuest(quest):
            continue
        className = quest.__class__.__name__
        if className in ('MintQuest', 'MintNewbieQuest'):
            count = quest.getNumMints()
            kind = 'mint'
        else:
            count = quest.getNumCogs()
            kind = 'supervisor'
        location = quest.getLocation()
        objective = ''
        if location in BotFacilities.ID_OBJECTIVES:
            activity, objective = BotFacilities.ID_OBJECTIVES[location]
            if activity != BotFacilities.CASHBOT_MINT:
                objective = ''
        if not objective:
            objective = BotFacilities.objectiveForToon(
                BotFacilities.CASHBOT_MINT, toon)
        spec = {
            'questId': questDesc[0],
            'complete': questDesc[4] >= count,
            'progress': questDesc[4],
            'count': count,
            'location': location,
            'kind': kind,
            'activity': BotFacilities.CASHBOT_MINT,
            'objective': objective,
            'facilityId': BotFacilities.facilityIdFor(
                BotFacilities.CASHBOT_MINT, objective),
            'needsNewbie': className in (
                'MintNewbieQuest', 'SupervisorNewbieQuest'),
            'newbieLevel': (quest.getNewbieLevel()
                            if className in (
                                'MintNewbieQuest',
                                'SupervisorNewbieQuest') else 0),
        }
        if not spec['complete']:
            return spec
        if completed is None:
            completed = spec
    if completed is None or completed.get('complete'):
        # A storyline stage whose Cogs live in a Cog HQ runs through the same
        # facility, so it belongs in the same activity decision.
        cogHq = cogHqObjectiveSpec(toon)
        if cogHq is not None and not cogHq.get('complete'):
            return cogHq
        if completed is None:
            completed = cogHq
    return completed


def bossTaskSpec(toon):
    """Describe an unfinished Sellbot VP or rescue ToonTask."""
    from toontown.bots import BotBosses
    completed = None
    for questDesc, quest in _questPairs(toon):
        if not _sellbotBossQuest(quest):
            continue
        className = quest.__class__.__name__
        count = quest.getNumCogs()
        spec = {
            'questId': questDesc[0],
            'complete': questDesc[4] >= count,
            'progress': questDesc[4],
            'count': count,
            'location': quest.getLocation(),
            'kind': ('rescue' if className.startswith('Rescue')
                     else 'vp'),
            'activity': BotBosses.COG_BOSS,
            'objective': BotBosses.SELLBOT_VP,
            'facilityId': 0,
            'eligible': BotBosses.toonCanEnterVP(toon),
            'needsNewbie': className in (
                'VPNewbieQuest', 'RescueNewbieQuest'),
            'newbieLevel': (quest.getNewbieLevel()
                            if className in (
                                'VPNewbieQuest',
                                'RescueNewbieQuest') else 0),
        }
        if not spec['complete']:
            return spec
        if completed is None:
            completed = spec
    return completed


def taskReadyToTurnIn(toon):
    """Whether any task's supported objective counter is complete.

    This deliberately ignores the destination NPC.  It is used only to avoid
    redirecting a bot that is already walking to turn in completed work.
    """
    return any(_taskIsComplete(questDesc, quest)
               for questDesc, quest in _questPairs(toon))


# Cog-defeat quest classes a bot can satisfy in ordinary street battles.
# Exact class membership is intentional.  BuildingQuest inherits CogQuest, so
# an isinstance(CogQuest) test mistakenly turned a "defeat a Cog building"
# objective into endless random street-Cog fights.
def _ordinaryCogQuestClasses():
    classes = []
    for name in ('CogQuest', 'CogNewbieQuest', 'CogTrackQuest',
                 'CogLevelQuest', 'SkelecogQuest', 'SkelecogTrackQuest',
                 'SkelecogLevelQuest', 'SkeleReviveQuest', 'V2CogQuest',
                 'V2CogTrackQuest', 'V2CogLevelQuest'):
        cls = getattr(Quests, name, None)
        if cls is not None:
            classes.append(cls)
    return tuple(classes)


def cogHuntSpec(toon):
    """Describe unfinished real street-Cog work in any task slot, or None.

    Ordinary defeat quests and recover-item quests held by Cogs are supported.
    The returned matchers let BotManagerAI prefer a Cog that can actually move
    the task counter.  Fish recovery and Cog buildings have their own activity
    specs above; visits/facilities/bosses remain separate capabilities.
    """
    ordinary = _ordinaryCogQuestClasses()
    recoverClass = getattr(Quests, 'RecoverItemQuest', None)
    completed = None
    for questDesc, quest in _questPairs(toon):
        isOrdinary = quest.__class__ in ordinary
        isRecovery = (recoverClass is not None
                      and isinstance(quest, recoverClass))
        if not isOrdinary and not isRecovery:
            continue
        # An objective whose Cogs live in a Cog HQ is served by the facility
        # run (see cogHqObjectiveSpec).  Claiming it here would send the bot
        # hunting its own playground streets for a counter that can never move.
        if cogHqObjectiveActivity(quest) is not None:
            continue
        spec = {
            'complete': False,
            'location': quest.getLocation(),
            'cogType': None,
            'cogTrack': None,
            'minLevel': None,
            'requireSkelecog': False,
            'requireV2Cog': False,
        }

        if isOrdinary:
            spec['complete'] = questDesc[4] >= quest.getNumCogs()
            className = quest.__class__.__name__
            if (className.startswith('V2Cog')
                    or className == 'SkeleReviveQuest'):
                spec['requireV2Cog'] = True
            elif className.startswith('Skelecog'):
                spec['requireSkelecog'] = True

            if className in ('CogTrackQuest', 'SkelecogTrackQuest',
                             'V2CogTrackQuest'):
                spec['cogTrack'] = quest.getCogTrack()
            elif className in ('CogLevelQuest', 'SkelecogLevelQuest',
                               'V2CogLevelQuest'):
                spec['minLevel'] = quest.getCogLevel()
            else:
                cogType = quest.getCogType()
                if cogType != Quests.Any:
                    spec['cogType'] = cogType
        elif isRecovery:
            holder = quest.getHolder()
            if holder == Quests.AnyFish:
                continue
            spec['complete'] = (
                _recoverProgress(questDesc) >= quest.getNumItems())
            holderType = quest.getHolderType()
            if holder != Quests.Any:
                if holderType == 'type':
                    spec['cogType'] = holder
                elif holderType == 'track':
                    spec['cogTrack'] = holder
                elif holderType == 'level':
                    spec['minLevel'] = holder
        if not spec['complete']:
            return spec
        if completed is None:
            completed = spec
    return completed
