from toontown.suit import SuitDNA

# cogSummonsEarned (see toon.dc) is stored as a flat, variable-length uint8[]
# holding one independent charge count per (Cog, summon type).  For each Cog
# there are NUM_SUMMON_TYPES consecutive bytes, ordered by SUMMON_TYPES.
#
# Historically the field was a single packed byte per Cog: bit 0 = single flag,
# bit 1 = building flag, bit 2 = invasion flag, bits 3+ = invasion count.  Only
# invasion carried a count; single and building were one-shot on/off flags.
# normalizeSummons() migrates that legacy layout to the new one losslessly, so
# existing avatars keep their earned summons without any .dc change.

SUMMON_TYPES = ('single', 'building', 'invasion')
NUM_SUMMON_TYPES = len(SUMMON_TYPES)
SUMMON_TYPE_INDEX = {name: index for index, name in enumerate(SUMMON_TYPES)}
MAX_SUMMON_COUNT = 255


def getNumSuits():
    return len(SuitDNA.cogGalleryHeadTypes)


def summonSlot(suitIndex, summonType):
    return suitIndex * NUM_SUMMON_TYPES + SUMMON_TYPE_INDEX[summonType]


def normalizeSummons(summons, numSuits=None):
    if numSuits is None:
        numSuits = getNumSuits()
    summons = list(summons)
    expected = numSuits * NUM_SUMMON_TYPES
    if len(summons) == expected:
        return summons
    if len(summons) > expected:
        return summons[:expected]
    # The immediately previous format already had three independent bytes for
    # each of the 32 stock Cogs.  Preserve those 96 values and append empty
    # Support Bot slots instead of mistaking them for packed legacy flags.
    stockExpanded = len(SuitDNA.suitHeadTypes) * NUM_SUMMON_TYPES
    if stockExpanded <= len(summons) < expected and \
            len(summons) % NUM_SUMMON_TYPES == 0:
        return summons + [0] * (expected - len(summons))
    # Legacy layout: one packed byte per Cog.  Anything shorter (e.g. a brand
    # new [] or the old [0 * 32]) is treated the same way and padded with zeros.
    normalized = []
    for suitIndex in range(numSuits):
        legacy = summons[suitIndex] if suitIndex < len(summons) else 0
        single = 1 if legacy & 1 else 0
        building = 1 if legacy & 2 else 0
        invasion = ((legacy >> 3) or 1) if legacy & 4 else 0
        normalized.extend([single, building, invasion])
    return normalized


def getSummonCount(summons, suitIndex, summonType):
    summons = normalizeSummons(summons)
    return summons[summonSlot(suitIndex, summonType)]


def getSuitTotal(summons, suitIndex):
    summons = normalizeSummons(summons)
    base = suitIndex * NUM_SUMMON_TYPES
    return sum(summons[base:base + NUM_SUMMON_TYPES])
