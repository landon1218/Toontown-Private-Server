"""Shared constants/helpers for admin multiplier events.

These events are encoded into the existing NewsManager holiday id list so the
client can receive the active state without adding new distributed methods.
"""

EVENT_TYPE_JELLYBEAN = 'jellybean'
EVENT_TYPE_GAG = 'gag'
EVENT_TYPES = (EVENT_TYPE_JELLYBEAN, EVENT_TYPE_GAG)

# Keep these well outside the normal ToontownGlobals holiday id range.
# Small multipliers keep the original one-id encoding. Very large multipliers
# are split into base-100 chunks so the client can show the exact value without
# needing a new distributed field.
HOLIDAY_ID_BASE = 15000
HOLIDAY_ID_STRIDE = 100
MAX_ENCODED_MULTIPLIER = HOLIDAY_ID_STRIDE - 1
LARGE_HOLIDAY_ID_BASE = 20000
LARGE_EVENT_STRIDE = 2500
LARGE_CHUNK_STRIDE = 100
LARGE_CHUNK_BASE = 100
MAX_LARGE_CHUNKS = LARGE_EVENT_STRIDE // LARGE_CHUNK_STRIDE

_EVENT_TYPE_TO_INDEX = {
    EVENT_TYPE_JELLYBEAN: 0,
    EVENT_TYPE_GAG: 1,
}
_INDEX_TO_EVENT_TYPE = dict((v, k) for k, v in _EVENT_TYPE_TO_INDEX.items())

_EVENT_ALIASES = {
    'bean': EVENT_TYPE_JELLYBEAN,
    'beans': EVENT_TYPE_JELLYBEAN,
    'jellybean': EVENT_TYPE_JELLYBEAN,
    'jellybeans': EVENT_TYPE_JELLYBEAN,
    'jb': EVENT_TYPE_JELLYBEAN,
    'jbs': EVENT_TYPE_JELLYBEAN,
    'money': EVENT_TYPE_JELLYBEAN,
    'gag': EVENT_TYPE_GAG,
    'gags': EVENT_TYPE_GAG,
    'gagxp': EVENT_TYPE_GAG,
    'gag-xp': EVENT_TYPE_GAG,
    'gag_exp': EVENT_TYPE_GAG,
    'gag-exp': EVENT_TYPE_GAG,
    'xp': EVENT_TYPE_GAG,
    'experience': EVENT_TYPE_GAG,
}


def normalizeEventType(value):
    value = str(value or '').strip().lower().replace(' ', '').replace('-', '').replace('_', '')
    return _EVENT_ALIASES.get(value)


def encodeHolidayId(eventType, multiplier):
    ids = encodeHolidayIds(eventType, multiplier)
    if ids:
        return ids[0]
    return None


def encodeHolidayIds(eventType, multiplier):
    eventType = normalizeEventType(eventType)
    if eventType not in EVENT_TYPES:
        return []
    multiplier = int(multiplier)
    if multiplier < 1:
        multiplier = 1
    eventIndex = _EVENT_TYPE_TO_INDEX[eventType]
    if multiplier <= MAX_ENCODED_MULTIPLIER:
        return [HOLIDAY_ID_BASE + (eventIndex * HOLIDAY_ID_STRIDE) + multiplier]

    ids = []
    chunkIndex = 0
    while multiplier > 0 and chunkIndex < MAX_LARGE_CHUNKS:
        chunk = multiplier % LARGE_CHUNK_BASE
        ids.append(LARGE_HOLIDAY_ID_BASE + (eventIndex * LARGE_EVENT_STRIDE) + (chunkIndex * LARGE_CHUNK_STRIDE) + chunk)
        multiplier //= LARGE_CHUNK_BASE
        chunkIndex += 1
    return ids


def decodeHolidayId(holidayId):
    try:
        holidayId = int(holidayId)
    except Exception:
        return (None, 1)
    offset = holidayId - HOLIDAY_ID_BASE
    if offset < 0 or offset >= HOLIDAY_ID_STRIDE * len(EVENT_TYPES):
        return (None, 1)
    eventIndex = offset // HOLIDAY_ID_STRIDE
    multiplier = offset % HOLIDAY_ID_STRIDE
    eventType = _INDEX_TO_EVENT_TYPE.get(eventIndex)
    if eventType is None or multiplier < 1 or multiplier > MAX_ENCODED_MULTIPLIER:
        return (None, 1)
    return (eventType, multiplier)


def decodeLargeHolidayId(holidayId):
    try:
        holidayId = int(holidayId)
    except Exception:
        return (None, None, None)
    offset = holidayId - LARGE_HOLIDAY_ID_BASE
    if offset < 0 or offset >= LARGE_EVENT_STRIDE * len(EVENT_TYPES):
        return (None, None, None)
    eventIndex = offset // LARGE_EVENT_STRIDE
    chunkOffset = offset % LARGE_EVENT_STRIDE
    chunkIndex = chunkOffset // LARGE_CHUNK_STRIDE
    chunk = chunkOffset % LARGE_CHUNK_STRIDE
    if chunkIndex >= MAX_LARGE_CHUNKS or chunk >= LARGE_CHUNK_BASE:
        return (None, None, None)
    return (_INDEX_TO_EVENT_TYPE.get(eventIndex), chunkIndex, chunk)


def decodeHolidayIds(holidayIdList):
    events = []
    largeChunks = {}
    for holidayId in holidayIdList:
        eventType, multiplier = decodeHolidayId(holidayId)
        if eventType is not None:
            events.append((eventType, multiplier))
            continue
        eventType, chunkIndex, chunk = decodeLargeHolidayId(holidayId)
        if eventType is not None:
            largeChunks.setdefault(eventType, {})[chunkIndex] = chunk

    for eventType, chunks in largeChunks.items():
        multiplier = 0
        for chunkIndex, chunk in chunks.items():
            multiplier += chunk * (LARGE_CHUNK_BASE ** chunkIndex)
        if multiplier > 0:
            events.append((eventType, multiplier))
    return events


def isMultiplierHolidayId(holidayId):
    return decodeHolidayId(holidayId)[0] is not None or decodeLargeHolidayId(holidayId)[0] is not None


def getEventDisplayName(eventType):
    eventType = normalizeEventType(eventType)
    if eventType == EVENT_TYPE_JELLYBEAN:
        return 'Jellybean Multiplier Event'
    if eventType == EVENT_TYPE_GAG:
        return 'Gag Experience Event'
    return 'Multiplier Event'


def getEventAnnouncement(eventType, multiplier):
    return '%sx %s is active!' % (int(multiplier), getEventDisplayName(eventType))


def getEventEndedAnnouncement(eventType):
    return '%s has ended.' % getEventDisplayName(eventType)


def applyAmountMultiplier(amount, multiplier):
    try:
        amount = int(round(amount))
    except Exception:
        amount = int(amount)
    if amount <= 0:
        return amount
    try:
        multiplier = int(multiplier)
    except Exception:
        multiplier = 1
    if multiplier > 1:
        return max(amount + 1, int(round(amount * multiplier)))
    return amount


def applyGagExperienceEventMultiplier(air, multiplier):
    try:
        manager = getattr(air, 'multiplierEventManager', None)
        if manager:
            return multiplier * manager.getGagExperienceMultiplier()
    except Exception:
        pass
    return multiplier


def applyJellybeanEventMultiplier(air, amount):
    try:
        manager = getattr(air, 'multiplierEventManager', None)
        if manager:
            return applyAmountMultiplier(amount, manager.getJellybeanMultiplier())
    except Exception:
        pass
    return applyAmountMultiplier(amount, 1)


def getClientMultiplier(eventType):
    eventType = normalizeEventType(eventType)
    if eventType is None:
        return 1
    try:
        newsManager = getattr(base.cr, 'newsManager', None)
        if newsManager:
            for activeType, multiplier in newsManager.getMultiplierEventStatus():
                if normalizeEventType(activeType) == eventType:
                    return max(1, int(multiplier))
    except Exception:
        pass
    return 1


def getClientJellybeanMultiplier():
    return getClientMultiplier(EVENT_TYPE_JELLYBEAN)


def getClientGagExperienceMultiplier():
    return getClientMultiplier(EVENT_TYPE_GAG)


def applyClientJellybeanEventMultiplier(amount):
    return applyAmountMultiplier(amount, getClientJellybeanMultiplier())


def getMultiplierLabel(multiplier):
    try:
        multiplier = int(multiplier)
    except Exception:
        multiplier = 1
    if multiplier > 1:
        return '%sx Jellybeans!' % multiplier
    return ''
