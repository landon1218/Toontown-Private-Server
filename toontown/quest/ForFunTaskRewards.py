"""Useful rewards for optional/For Fun ToonTasks.

This module owns optional For Fun reward ids, hidden counters, server-side
reward application, and small client helpers used by the quest-choice UI.
Gag-EXP tasks may also receive the normal task-effort jellybean bonus.
"""

import random
import time

from toontown.hood import ZoneUtil
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals
from toontown.toonbase import MultiplierEventGlobals


REROLL_CHOICE_ID = 32000

# Reward id ranges.  Generic ids are placed in the optional reward pool, then
# transformed into concrete track-specific ids when the task is offered.
GAG_EXP_RANDOM_BASE = 30000
GAG_EXP_TRACK_BASE = 30100
RESTOCK_ALL_REWARD_ID = 30200
# This id used to mean "restock one random track", and 30210+track were the
# concrete per-track ids it was transformed into.  The reward now restocks
# every track, but both spellings stay valid so tasks a Toon is already
# carrying still resolve and pay out.
RESTOCK_RANDOM_REWARD_ID = RESTOCK_ALL_REWARD_ID
RESTOCK_TRACK_BASE = 30210
GAG_EXP_BOOST_REWARD_ID = 30300
JELLYBEAN_BOOST_REWARD_ID = 30301
REROLL_TICKET_REWARD_ID = 30302
GAG_EXP_ALL_BASE = 30500

# Nice, round amounts that scale with the Toon's current gag progression.
# The selected amount is encoded in the reward id so the task poster and the
# server always agree about the payout.
GAG_EXP_AMOUNTS = (10, 20, 30, 40, 60, 80, 100, 150)
GAG_EXP_OFFER_CHANCE = 0.35
ALL_GAG_EXP_CHANCE_WITHIN_EXP_OFFERS = 0.25
ALL_GAG_EXP_MIN_OPTIONAL_REWARD_ID = 603
GAG_EXP_BOOST_PERCENT = 10
GAG_EXP_BOOST_BATTLES = 3
JELLYBEAN_BOOST_PERCENT = 25
JELLYBEAN_BOOST_MINUTES = 15
JELLYBEAN_BOOST_MULTIPLIER = 1.25

# A playground only hands out this many gag-EXP tasks per gag track, so a Toon
# cannot park on one NPC and repeat the same task until the track is maxed.
# Donald's Dreamland is the end-game playground and is deliberately exempt.
GAG_EXP_TASKS_PER_TRACK_PER_HOOD = 2
UNLIMITED_GAG_EXP_HOODS = (ToontownGlobals.DonaldsDreamland,)

# Stored in the existing resistance-message list as hidden counters.  The
# Resistance menu ignores unknown text ids, but the values still persist and
# sync to the client without needing new DC fields.
_STORAGE_REROLL_TICKETS = 30000
_STORAGE_GAG_EXP_BOOST_BATTLES = 30001
_STORAGE_JELLYBEAN_BOOST_EXPIRE_MINUTE = 30002

# One counter per (playground, gag track).  The text id is
# 31000 + hoodIndex * 16 + track, which stays inside the int16 the
# setResistanceMessages DC field stores for every hood the game has.
_STORAGE_GAG_EXP_HOOD_BASE = 31000
_STORAGE_GAG_EXP_HOOD_STRIDE = 16
_MAX_STORAGE_HOOD_INDEX = 40

# setResistanceMessages is `pair16` -- int16[2] -- so every value written here
# has to fit in a signed 16-bit int.  Anything larger is not truncated: the DC
# pack raises "Value out of range", and because QuestManagerAI.completeQuest
# removes the quest *before* it grants the reward, that exception used to eat
# the quest, the reward and the reward-tier bump all at once.
_STORAGE_VALUE_MIN = -32768
_STORAGE_VALUE_MAX = 32767

# Absolute epoch minutes (~29.7 million and climbing) are far outside that
# range, so a boost expiry is stored as a position inside a rolling window
# instead.  The window is long enough that a live boost is never ambiguous and
# short enough to stay int16-safe; a stored value more than
# _STORAGE_MINUTE_HORIZON minutes "ahead" of now is a stale entry from a
# previous lap of the window and reads as expired.
# Keep the horizon just above the longest boost that can actually be written
# (addJellybeanBoost never sets an expiry further out than JELLYBEAN_BOOST_MINUTES).
# The tighter it is, the smaller the odds that an entry left by a Toon who last
# played a whole window ago lands "ahead" of now and reads as live again.
_STORAGE_MINUTE_WINDOW = 30000      # ~20.8 days
_STORAGE_MINUTE_HORIZON = max(JELLYBEAN_BOOST_MINUTES * 4, 60)


def _nowMinute():
    return int(time.time() / 60.0)


def _encodeMinute(minute):
    """An absolute epoch minute as an int16-safe window position (1.._WINDOW)."""
    minute = int(minute)
    if minute <= 0:
        return 0
    return (minute % _STORAGE_MINUTE_WINDOW) + 1


def _decodeMinute(stored):
    """Window position back to an absolute epoch minute; 0 if expired/stale."""
    stored = int(stored)
    if stored <= 0:
        return 0
    target = (stored - 1) % _STORAGE_MINUTE_WINDOW
    now = _nowMinute()
    delta = (target - (now % _STORAGE_MINUTE_WINDOW)) % _STORAGE_MINUTE_WINDOW
    if delta > _STORAGE_MINUTE_HORIZON:
        # Behind us on this lap of the window: the boost has already run out.
        return 0
    return now + delta


def _getStorageList(av):
    if hasattr(av, 'getResistanceMessages'):
        return av.getResistanceMessages()
    return getattr(av, 'resistanceMessages', [])


def _setStorageList(av, messages):
    if hasattr(av, 'b_setResistanceMessages'):
        av.b_setResistanceMessages(messages)
    elif hasattr(av, 'setResistanceMessages'):
        av.setResistanceMessages(messages)
    else:
        av.resistanceMessages = messages


def _getCounter(av, textId):
    for entry in _getStorageList(av):
        try:
            if entry[0] == textId:
                return int(entry[1])
        except (TypeError, IndexError, ValueError):
            continue
    return 0


def _clampStorageValue(value):
    """Keep a counter inside the int16 the DC field packs.

    Clamping loses precision on a counter that has run away; raising would
    lose the caller's whole quest turn-in.  Every counter here is a small
    tally or a windowed minute, so hitting the clamp means something upstream
    is wrong rather than that the player legitimately owns 32768 of anything.
    """
    value = int(value)
    if value > _STORAGE_VALUE_MAX:
        return _STORAGE_VALUE_MAX
    if value < _STORAGE_VALUE_MIN:
        return _STORAGE_VALUE_MIN
    return value


def _setCounter(av, textId, value):
    value = _clampStorageValue(value)
    messages = list(_getStorageList(av))
    for i in range(len(messages)):
        entry = messages[i]
        try:
            if entry[0] == textId:
                if value <= 0:
                    del messages[i]
                else:
                    messages[i] = [textId, value]
                _setStorageList(av, messages)
                return
        except (TypeError, IndexError):
            continue
    if value > 0:
        messages.append([textId, value])
        _setStorageList(av, messages)


def _addCounter(av, textId, amount):
    _setCounter(av, textId, max(0, _getCounter(av, textId) + int(amount)))


def _bumpStorage(messages, textId, amount):
    """Add to one hidden counter in an in-memory copy of the storage list.

    Lets a caller touch several counters and write the list back once instead
    of sending a DC update per counter.
    """
    for i in range(len(messages)):
        entry = messages[i]
        try:
            if entry[0] == textId:
                messages[i] = [textId, _clampStorageValue(
                    max(0, int(entry[1]) + int(amount)))]
                return messages
        except (TypeError, IndexError, ValueError):
            continue
    if amount > 0:
        messages.append([textId, _clampStorageValue(amount)])
    return messages


def getRerollTicketCount(av):
    return _getCounter(av, _STORAGE_REROLL_TICKETS)


def addRerollTickets(av, amount=1):
    _addCounter(av, _STORAGE_REROLL_TICKETS, amount)


def spendRerollTicket(av):
    count = getRerollTicketCount(av)
    if count <= 0:
        return False
    _setCounter(av, _STORAGE_REROLL_TICKETS, count - 1)
    return True


def getGagExpBoostBattles(av):
    return _getCounter(av, _STORAGE_GAG_EXP_BOOST_BATTLES)


def addGagExpBoost(av, battles=GAG_EXP_BOOST_BATTLES):
    _addCounter(av, _STORAGE_GAG_EXP_BOOST_BATTLES, battles)


def consumeGagExpBoostBattle(av):
    battles = getGagExpBoostBattles(av)
    if battles <= 0:
        return 0
    _setCounter(av, _STORAGE_GAG_EXP_BOOST_BATTLES, battles - 1)
    return battles - 1


def getGagExpMultiplier(av):
    if getGagExpBoostBattles(av) > 0:
        return 1.0 + (GAG_EXP_BOOST_PERCENT / 100.0)
    return 1.0


def applyGagExpBoost(av, amount):
    amount = int(amount)
    if amount <= 0:
        return 0
    multiplier = getGagExpMultiplier(av)
    if multiplier <= 1.0:
        return amount
    return max(amount + 1, int(round(amount * multiplier)))


def addJellybeanBoost(av, minutes=JELLYBEAN_BOOST_MINUTES):
    expireMinute = _nowMinute() + int(minutes)
    currentExpire = getJellybeanBoostExpireMinute(av)
    _setCounter(av, _STORAGE_JELLYBEAN_BOOST_EXPIRE_MINUTE,
                _encodeMinute(max(expireMinute, currentExpire)))


def getJellybeanBoostExpireMinute(av):
    return _decodeMinute(_getCounter(av, _STORAGE_JELLYBEAN_BOOST_EXPIRE_MINUTE))


def hasJellybeanBoost(av):
    expireMinute = getJellybeanBoostExpireMinute(av)
    if expireMinute <= 0:
        return False
    if expireMinute <= _nowMinute():
        _setCounter(av, _STORAGE_JELLYBEAN_BOOST_EXPIRE_MINUTE, 0)
        return False
    return True


def applyJellybeanBoost(av, amount):
    amount = int(amount)
    if amount <= 0:
        return amount
    if not hasJellybeanBoost(av):
        return amount
    boosted = int(round(amount * JELLYBEAN_BOOST_MULTIPLIER))
    return max(amount + 1, boosted)


def isForFunRewardId(rewardId):
    return (isGagExpRewardId(rewardId) or
            rewardId == RESTOCK_ALL_REWARD_ID or
            isRestockTrackRewardId(rewardId) or
            rewardId in (GAG_EXP_BOOST_REWARD_ID,
                         JELLYBEAN_BOOST_REWARD_ID,
                         REROLL_TICKET_REWARD_ID))


def isGagExpRewardId(rewardId):
    return (isRandomGagExpRewardId(rewardId) or
            isTrackGagExpRewardId(rewardId) or
            isAllGagExpRewardId(rewardId))


def isRandomGagExpRewardId(rewardId):
    return GAG_EXP_RANDOM_BASE <= rewardId < GAG_EXP_RANDOM_BASE + len(GAG_EXP_AMOUNTS)


def isTrackGagExpRewardId(rewardId):
    amountIndex = getGagExpAmountIndex(rewardId)
    track = getGagExpTrack(rewardId)
    return amountIndex is not None and track is not None


def getGagExpAmountIndex(rewardId):
    rel = rewardId - GAG_EXP_TRACK_BASE
    if rel < 0:
        return None
    amountIndex = int(rel / 10)
    if 0 <= amountIndex < len(GAG_EXP_AMOUNTS):
        return amountIndex
    return None


def getGagExpTrack(rewardId):
    rel = rewardId - GAG_EXP_TRACK_BASE
    if rel < 0:
        return None
    track = rel % 10
    if 0 <= track < ToontownBattleGlobals.NUM_GAG_TRACKS:
        return track
    return None


def isAllGagExpRewardId(rewardId):
    return GAG_EXP_ALL_BASE <= rewardId < GAG_EXP_ALL_BASE + len(GAG_EXP_AMOUNTS)


def getAllGagExpAmountIndex(rewardId):
    if not isAllGagExpRewardId(rewardId):
        return None
    return rewardId - GAG_EXP_ALL_BASE


def getGagExpAmountFromRewardId(rewardId):
    if isRandomGagExpRewardId(rewardId):
        return GAG_EXP_AMOUNTS[rewardId - GAG_EXP_RANDOM_BASE]
    allAmountIndex = getAllGagExpAmountIndex(rewardId)
    if allAmountIndex is not None:
        return GAG_EXP_AMOUNTS[allAmountIndex]
    amountIndex = getGagExpAmountIndex(rewardId)
    if amountIndex is None:
        return 0
    return GAG_EXP_AMOUNTS[amountIndex]


def makeTrackGagExpRewardId(amountIndex, track):
    amountIndex = max(0, min(len(GAG_EXP_AMOUNTS) - 1, int(amountIndex)))
    track = max(0, min(ToontownBattleGlobals.NUM_GAG_TRACKS - 1, int(track)))
    return GAG_EXP_TRACK_BASE + amountIndex * 10 + track


def makeAllGagExpRewardId(amountIndex):
    amountIndex = max(0, min(len(GAG_EXP_AMOUNTS) - 1, int(amountIndex)))
    return GAG_EXP_ALL_BASE + amountIndex


# Legacy per-track restock ids.  No new task is ever offered one, but they are
# still registered and granted so a Toon carrying an older task is paid out.
def makeRestockTrackRewardId(track):
    track = max(0, min(ToontownBattleGlobals.NUM_GAG_TRACKS - 1, int(track)))
    return RESTOCK_TRACK_BASE + track


def isRestockTrackRewardId(rewardId):
    return RESTOCK_TRACK_BASE <= rewardId < RESTOCK_TRACK_BASE + ToontownBattleGlobals.NUM_GAG_TRACKS


def isRestockRewardId(rewardId):
    return rewardId == RESTOCK_ALL_REWARD_ID or isRestockTrackRewardId(rewardId)


def getRestockTrack(rewardId):
    if not isRestockTrackRewardId(rewardId):
        return None
    return rewardId - RESTOCK_TRACK_BASE


def _getTrackAccess(av):
    try:
        access = list(av.getTrackAccess())
    except Exception:
        access = list(getattr(av, 'trackArray', []))
    while len(access) < ToontownBattleGlobals.NUM_GAG_TRACKS:
        access.append(0)
    return access[:ToontownBattleGlobals.NUM_GAG_TRACKS]


def getOwnedGagTracks(av, includeMaxed=True):
    tracks = []
    access = _getTrackAccess(av)
    for track in range(ToontownBattleGlobals.NUM_GAG_TRACKS):
        if not access[track]:
            continue
        if not includeMaxed:
            try:
                if av.experience.getExp(track) >= ToontownBattleGlobals.MaxSkill:
                    continue
            except Exception:
                pass
        tracks.append(track)
    return tracks


def getHoodId(zoneId):
    """Canonical hood id for a zone, or None if the zone makes no sense.

    Deliberately avoids ZoneUtil.getHoodId(): that consults the client-only
    tutorial dict, which would collapse every playground into one bucket.
    """
    try:
        zoneId = ZoneUtil.getCanonicalZoneId(int(zoneId))
    except (TypeError, ValueError):
        return None
    if zoneId <= 0:
        return None
    return zoneId - zoneId % 1000


def getNpcHoodId(npc):
    """Playground the quest-giving NPC stands in, or None if unresolvable."""
    if npc is None:
        return None
    hoodId = getHoodId(getattr(npc, 'zoneId', -1))
    if hoodId is not None:
        return hoodId
    # The NPC has not been generated into a zone yet; fall back to the zone it
    # is defined in.
    try:
        from toontown.toon import NPCToons
        desc = NPCToons.NPCToonDict.get(npc.getNpcId())
    except Exception:
        return None
    if not desc:
        return None
    return getHoodId(desc[0])


def isHoodGagExpUnlimited(hoodId):
    return hoodId is None or hoodId in UNLIMITED_GAG_EXP_HOODS


def _gagExpHoodCounterId(hoodId, track):
    if hoodId is None:
        return None
    hoodIndex = int(hoodId) // 1000
    if not 0 <= hoodIndex <= _MAX_STORAGE_HOOD_INDEX:
        return None
    if not 0 <= int(track) < _STORAGE_GAG_EXP_HOOD_STRIDE:
        return None
    return (_STORAGE_GAG_EXP_HOOD_BASE +
            hoodIndex * _STORAGE_GAG_EXP_HOOD_STRIDE + int(track))


def getGagExpTasksTaken(av, hoodId, track):
    textId = _gagExpHoodCounterId(hoodId, track)
    if textId is None:
        return 0
    return _getCounter(av, textId)


def isGagExpTrackAvailable(av, hoodId, track):
    if isHoodGagExpUnlimited(hoodId):
        return True
    if _gagExpHoodCounterId(hoodId, track) is None:
        return True
    return getGagExpTasksTaken(av, hoodId, track) < GAG_EXP_TASKS_PER_TRACK_PER_HOOD


def getEligibleGagExpTracks(av, hoodId):
    """Trainable tracks this playground may still offer a gag-EXP task for."""
    tracks = getOwnedGagTracks(av, includeMaxed=False)
    if isHoodGagExpUnlimited(hoodId):
        return tracks
    return [track for track in tracks if isGagExpTrackAvailable(av, hoodId, track)]


def recordGagExpTaskTaken(av, hoodId, rewardId):
    """Spend this playground's per-track allowance for a gag-EXP task.

    Charged when the Toon accepts the task rather than when they turn it in:
    the offering NPC is the only place the playground is known for certain, and
    a rerolled or declined offer is never assigned, so it never costs anything.
    """
    if isHoodGagExpUnlimited(hoodId):
        return []
    if isTrackGagExpRewardId(rewardId):
        tracks = [getGagExpTrack(rewardId)]
    elif isAllGagExpRewardId(rewardId):
        # The all-track reward trains every trainable track, so it costs one
        # allowance on each of them.
        tracks = getOwnedGagTracks(av, includeMaxed=False)
    else:
        return []
    charged = []
    messages = list(_getStorageList(av))
    for track in tracks:
        textId = _gagExpHoodCounterId(hoodId, track)
        if textId is None:
            continue
        messages = _bumpStorage(messages, textId, 1)
        charged.append(track)
    if charged:
        _setStorageList(av, messages)
    return charged


def _getTrackExp(av, track):
    try:
        return int(av.experience.getExp(track))
    except Exception:
        return 0


def chooseRandomOwnedGagTrack(av, includeMaxed=True, rng=None):
    rng = rng or random
    tracks = getOwnedGagTracks(av, includeMaxed=includeMaxed)
    if not tracks and not includeMaxed:
        tracks = getOwnedGagTracks(av, includeMaxed=True)
    if not tracks:
        return ToontownBattleGlobals.THROW_TRACK
    return rng.choice(tracks)


def choosePreferredOwnedGagTrack(av, rng=None, hoodId=None):
    """Pick an owned, trainable track with a 50/50 lowest-EXP bias."""
    rng = rng or random
    tracks = getEligibleGagExpTracks(av, hoodId)
    if not tracks:
        return None
    lowestExp = min(_getTrackExp(av, track) for track in tracks)
    lowestTracks = [track for track in tracks if _getTrackExp(av, track) == lowestExp]
    otherTracks = [track for track in tracks if track not in lowestTracks]
    if not otherTracks or rng.random() < 0.5:
        return rng.choice(lowestTracks)
    return rng.choice(otherTracks)


def _getProgressAmountIndex(track, exp):
    try:
        thresholds = [int(value) for value in ToontownBattleGlobals.Levels[track]]
    except Exception:
        thresholds = [0]
    thresholds.extend((int(ToontownBattleGlobals.regMaxSkill),
                       int(ToontownBattleGlobals.MaxSkill)))
    thresholds = sorted(set(value for value in thresholds if value >= 0))
    progressLevel = 0
    for threshold in thresholds[1:]:
        if exp < threshold:
            break
        progressLevel += 1
    return min(progressLevel, len(GAG_EXP_AMOUNTS) - 1)


def getScaledGagExpAmountIndex(av, track):
    return _getProgressAmountIndex(track, _getTrackExp(av, track))


def getScaledAllGagExpAmountIndex(av):
    tracks = getOwnedGagTracks(av, includeMaxed=False)
    if not tracks:
        return 0
    indexes = [getScaledGagExpAmountIndex(av, track) for track in tracks]
    averageIndex = int(round(sum(indexes) / float(len(indexes))))
    # The all-track reward pays every trainable track, so use one payout band
    # below a comparable single-track task to keep the total reward sensible.
    return max(0, averageIndex - 1)


def transformReward(rewardId, av, rng=None, hoodId=None):
    rng = rng or random
    if isRandomGagExpRewardId(rewardId):
        track = choosePreferredOwnedGagTrack(av, rng=rng, hoodId=hoodId)
        if track is None:
            return REROLL_TICKET_REWARD_ID
        return makeTrackGagExpRewardId(getScaledGagExpAmountIndex(av, track), track)
    # The restock reward needs no transform: it refills every track, so there
    # is no per-Toon detail to bake into the id.
    return rewardId


def _makeOptionalGagExpReward(rewardId, av, rng=None, hoodId=None):
    rng = rng or random
    trainableTracks = getOwnedGagTracks(av, includeMaxed=False)
    if not trainableTracks:
        return None
    eligibleTracks = getEligibleGagExpTracks(av, hoodId)
    if not eligibleTracks:
        return None
    canOfferAll = (isinstance(rewardId, int) and
                   rewardId >= ALL_GAG_EXP_MIN_OPTIONAL_REWARD_ID and
                   rewardId < 700 and
                   len(trainableTracks) > 1 and
                   # It trains every trainable track, so this playground has to
                   # still owe an allowance on all of them.
                   len(eligibleTracks) == len(trainableTracks))
    if canOfferAll and rng.random() < ALL_GAG_EXP_CHANCE_WITHIN_EXP_OFFERS:
        return makeAllGagExpRewardId(getScaledAllGagExpAmountIndex(av))
    track = choosePreferredOwnedGagTrack(av, rng=rng, hoodId=hoodId)
    if track is None:
        return None
    return makeTrackGagExpRewardId(getScaledGagExpAmountIndex(av, track), track)


def transformOptionalReward(rewardId, av, rng=None, hoodId=None):
    """Transform one optional task reward with a true 35% gag-EXP roll."""
    rng = rng or random
    if rng.random() < GAG_EXP_OFFER_CHANCE:
        gagExpReward = _makeOptionalGagExpReward(rewardId, av, rng=rng, hoodId=hoodId)
        if gagExpReward is not None:
            return gagExpReward

    if isinstance(rewardId, int) and 600 <= rewardId < 700:
        # Old optional jellybean rewards become one of the other useful For Fun
        # rewards when the EXP branch does not win.
        nonExpRewards = (RESTOCK_ALL_REWARD_ID,
                         GAG_EXP_BOOST_REWARD_ID,
                         JELLYBEAN_BOOST_REWARD_ID,
                         REROLL_TICKET_REWARD_ID)
        return transformReward(rng.choice(nonExpRewards), av, rng=rng, hoodId=hoodId)

    # Clothing tickets, cheesy effects, and other existing optional rewards
    # remain unchanged on the non-EXP branch.
    return transformReward(rewardId, av, rng=rng, hoodId=hoodId)


def transformOptionalMoneyReward(rewardId, av, rng=None, hoodId=None):
    if not (isinstance(rewardId, int) and 600 <= rewardId < 700):
        return rewardId
    return transformOptionalReward(rewardId, av, rng=rng, hoodId=hoodId)


def _grantGagExp(av, track, amount, sync=True):
    amount = int(amount)
    oldExp = av.experience.getExp(track)
    if oldExp >= ToontownBattleGlobals.MaxSkill:
        return {'type': 'gagExp', 'track': track, 'amount': 0, 'origExp': oldExp}
    try:
        amount = MultiplierEventGlobals.applyGagExperienceEventMultiplier(av.air, amount)
    except Exception:
        pass
    amount = min(int(round(amount)), ToontownBattleGlobals.MaxSkill - oldExp)
    newGagList = av.experience.getNewGagIndexList(track, amount)
    av.experience.addExp(track, amount=amount)
    av.inventory.addItemWithList(track, newGagList)
    if sync:
        av.b_setExperience(av.experience.makeNetString())
        av.d_setInventory(av.inventory.makeNetString())
    return {'type': 'gagExp', 'track': track, 'amount': amount, 'origExp': oldExp}


def _grantAllGagExp(av, amount):
    results = []
    for track in getOwnedGagTracks(av, includeMaxed=False):
        result = _grantGagExp(av, track, amount, sync=False)
        if result.get('amount', 0) > 0:
            results.append(result)
    if results:
        av.b_setExperience(av.experience.makeNetString())
        av.d_setInventory(av.inventory.makeNetString())
    return {'type': 'gagExpAll', 'tracks': results, 'amount': int(amount)}


def _restockAll(av):
    """Refill every unlocked gag track, strongest gags first.

    Order matters because the carry limit is shared across all tracks: walking
    levels downwards lets the strongest gags claim the space before the weak
    ones fill it up.  Within a level the Toon's best-trained tracks get first
    pick.  The final level 9 gags are deliberately left out -- those are the
    one-shot uber gags, not something a For Fun task should hand over.

    addItem already enforces track access, experience level, per-item maximums
    and max carry, so each slot is simply filled until it refuses.
    """
    inventory = getattr(av, 'inventory', None)
    if inventory is None:
        return {'type': 'restockAll', 'tracks': [], 'amount': 0}
    tracks = getOwnedGagTracks(av, includeMaxed=True)
    # Best-trained tracks win the last few slots when carry runs out mid-level.
    tracks.sort(key=lambda track: _getTrackExp(av, track), reverse=True)
    added = 0
    perTrack = {}
    for level in range(ToontownBattleGlobals.LAST_REGULAR_GAG_LEVEL, -1, -1):
        for track in tracks:
            # Unconfigured slots in the expanded gag table are not real gags.
            if ToontownBattleGlobals.isPlaceholderGag(track, level):
                continue
            # A full jar holds well under 100 gags; this bound only guards
            # against an addItem change ever failing to refuse.
            for _ in range(100):
                # addItem returns the new count on success, but NEGATIVE
                # sentinels (not just falsy values) when an item cap, the carry
                # limit or an access check refuses the gag.
                if inventory.addItem(track, level) <= 0:
                    break
                added += 1
                perTrack[track] = perTrack.get(track, 0) + 1
    if added:
        av.d_setInventory(inventory.makeNetString())
    return {'type': 'restockAll', 'tracks': sorted(perTrack), 'amount': added}


def grantReward(av, rewardId):
    if isTrackGagExpRewardId(rewardId):
        return _grantGagExp(av, getGagExpTrack(rewardId), getGagExpAmountFromRewardId(rewardId))
    if isAllGagExpRewardId(rewardId):
        return _grantAllGagExp(av, getGagExpAmountFromRewardId(rewardId))
    if isRestockRewardId(rewardId):
        return _restockAll(av)
    if rewardId == GAG_EXP_BOOST_REWARD_ID:
        addGagExpBoost(av)
        return {'type': 'gagExpBoost', 'amount': GAG_EXP_BOOST_BATTLES}
    if rewardId == JELLYBEAN_BOOST_REWARD_ID:
        addJellybeanBoost(av)
        return {'type': 'jellybeanBoost', 'amount': JELLYBEAN_BOOST_MINUTES}
    if rewardId == REROLL_TICKET_REWARD_ID:
        addRerollTickets(av, 1)
        return {'type': 'rerollTicket', 'amount': 1}
    return None


def getMoviePayload(result):
    if not result:
        return []
    if result.get('type') == 'gagExp':
        return [1, int(result.get('track', 0)), int(result.get('origExp', 0)), int(result.get('amount', 0))]
    if result.get('type') == 'gagExpAll':
        entries = [entry for entry in result.get('tracks', []) if entry.get('amount', 0) > 0]
        if not entries:
            return []
        payload = [2, len(entries)]
        for entry in entries:
            payload.extend((int(entry.get('track', 0)),
                            int(entry.get('origExp', 0)),
                            int(entry.get('amount', 0))))
        return payload
    return []


def getTrackName(track):
    try:
        return ToontownBattleGlobals.Tracks[track].capitalize()
    except Exception:
        return 'Gag'


def getRewardPoolReplacement(oldRewards):
    """Replace old optional jellybean rewards with useful For Fun rewards."""
    pool = (GAG_EXP_RANDOM_BASE,
            RESTOCK_ALL_REWARD_ID,
            GAG_EXP_BOOST_REWARD_ID,
            JELLYBEAN_BOOST_REWARD_ID,
            REROLL_TICKET_REWARD_ID)
    replaced = []
    moneySlot = 0
    for rewardId in oldRewards:
        # 600-699 are jellybean money rewards in this quest file.
        if isinstance(rewardId, int) and 600 <= rewardId < 700:
            newReward = pool[moneySlot % len(pool)]
            if newReward == GAG_EXP_RANDOM_BASE:
                # Scale the EXP amount up as the old bean reward amount goes up.
                amountIndex = 0
                if rewardId >= 607:
                    amountIndex = 3
                elif rewardId >= 604:
                    amountIndex = 2
                elif rewardId >= 602:
                    amountIndex = 1
                newReward = GAG_EXP_RANDOM_BASE + amountIndex
            replaced.append(newReward)
            moneySlot += 1
        else:
            replaced.append(rewardId)
    return tuple(replaced)


def getRerollButtonText():
    try:
        from toontown.toonbase import TTLocalizer
        return TTLocalizer.QuestChoiceGuiReroll
    except Exception:
        return 'Reroll'


def getRerollButtonDisabledText():
    try:
        from toontown.toonbase import TTLocalizer
        return TTLocalizer.QuestChoiceGuiRerollDisabled
    except Exception:
        return 'Reroll'
