"""Shared constants for Rosie Hopscotch's teleport service.

Rosie stands in every playground and will teleport a Toon to any major
destination in the game for a jellybean fee that scales with how late-game the
destination is.  She only offers a destination the Toon has already been to
under their own power -- the same rule friend teleportation uses (see
ToonTeleportPanel.enterTeleport), which reads DistributedToon.hoodsVisited.

Destinations are whole *zones*.  Mints, factories, DA offices and the country
club courses are deliberately absent: those are instanced, spun up on demand
behind an elevator, so there is no fixed zone to teleport into.  Their
entrances are the Cog HQ exteriors and factory courtyards, which are here.
"""

from toontown.hood import ZoneUtil
from toontown.toon import PlaygroundServiceNpcPositions
from toontown.toonbase import ToontownGlobals
from toontown.toonbase import TTLocalizer

# How long the destination picker stays open before Rosie gives up.
TELEPORTER_COUNTDOWN_TIME = 300

# setMovie mode for "you've never been there".  NPCToons.PURCHASE_MOVIE_* uses
# 0-3 and 8-11, so the 20 block is free and won't collide if those grow.
TELEPORT_MOVIE_NOT_VISITED = 20

# NPC ids.  NPCToons.NPCToonDict tops out at 20001 and the glove shop owns the
# 21000 block (GloveShopGlobals.GLOVE_SHOP_NPC_IDS), so 22000 is free.
TELEPORTER_NPC_IDS = {
    ToontownGlobals.DonaldsDock: 22000,
    ToontownGlobals.ToontownCentral: 22001,
    ToontownGlobals.TheBrrrgh: 22002,
    ToontownGlobals.MinniesMelodyland: 22003,
    ToontownGlobals.DaisyGardens: 22004,
    ToontownGlobals.OutdoorZone: 22005,
    ToontownGlobals.GoofySpeedway: 22006,
    ToontownGlobals.DonaldsDreamland: 22007,
    ToontownGlobals.GolfZone: 22008,
}

TELEPORTER_NPC_ID_SET = frozenset(TELEPORTER_NPC_IDS.values())

# Where Rosie stands in each playground, as (x, y, z, h).
#
# Every one of these was collision-tested against the playground's real DNA
# scene: the floor is solid and not water, there is clearance for her 3.25-unit
# collision tube, and she is 7 units clear of the nearest HoodMgr drop point so
# arriving Toons don't materialise inside her and trip the picker immediately.
# The heading faces the playground origin, matching GloveShopGlobals.
#
# Nudge the numbers here and nowhere else -- the AI ships them to the client in
# setSpot, so this table is the single source of truth for both sides.
TELEPORTER_POSITIONS = {
    ToontownGlobals.DonaldsDock: (-17.5, 7.7, 4.81, -113.7),
    ToontownGlobals.ToontownCentral: (24.0, -28.0, 4.0, 40.6),
    ToontownGlobals.TheBrrrgh: (0.0, 75.0, 6.17, 180.0),
    ToontownGlobals.MinniesMelodyland: (-34.0, 47.0, 6.5, -144.1),
    ToontownGlobals.DaisyGardens: (-57.0, 65.0, 0.0, -138.8),
    ToontownGlobals.OutdoorZone: (-14.0, -65.0, 0.19, -12.2),
    ToontownGlobals.GoofySpeedway: (6.0, -30.0, -0.13, 11.3),
    ToontownGlobals.DonaldsDreamland: (27.0, -88.0, 0.0, 17.1),
    ToontownGlobals.GolfZone: (-15.8, 36.6, 0.0, -156.7),
}

# Rosie Hopscotch herself: a pink rabbit girl, tall body and tall legs, in a
# white top and a pink skirt.  The tuple is in ToonDNA.newToonFromProperties
# order (head, torso, legs, gender, armColor, gloveColor, legColor, headColor,
# topTex, topTexColor, sleeveTex, sleeveTexColor, botTex, botTexColor).
#
# Body colors index ToonDNA.allColorsList (24 == Pink); clothing colors index
# ToonDNA.ClothesColors, which is a different list (27 == white, 26 == pink).
# topTex/sleeveTex must be one of the ToonDNA.GirlShirts pairs and botTex must
# be a SKIRT in ToonDNA.GirlBottoms, because the 'ld' torso is a dress.
TELEPORTER_NPC_DNA = ('rll',   # rabbit, long head, long ears
                      'ld',    # tall body, dress
                      'l',     # tall legs
                      'f',
                      24,      # arm color: Pink
                      0,       # glove color: white
                      24,      # leg color: Pink
                      24,      # head color: Pink
                      13,      # top: girl shirt with the matching sleeve below
                      27,      # top color: white
                      11,      # sleeve for GirlShirts pair (13, 11)
                      27,      # sleeve color: white
                      10,      # bottom: female_skirt1 (a SKIRT, required by 'ld')
                      26)      # skirt color: pink

# Every destination Rosie will send a Toon to, as zoneId -> jellybean cost.
#
# Cost rises with how late-game the destination is.  These are charged against
# the wallet first and then the bank, so the Cog HQ prices assume a Toon who has
# been there already has some bank capacity.  Purely tuning numbers: change them
# freely, nothing else reads the values.
DESTINATION_COSTS = (
    (ToontownGlobals.ToontownCentral, 25),
    (ToontownGlobals.DonaldsDock, 50),
    (ToontownGlobals.GoofySpeedway, 50),
    (ToontownGlobals.DaisyGardens, 75),
    (ToontownGlobals.OutdoorZone, 75),
    (ToontownGlobals.GolfZone, 75),
    (ToontownGlobals.MinniesMelodyland, 100),
    (ToontownGlobals.TheBrrrgh, 150),
    (ToontownGlobals.DonaldsDreamland, 200),
    (ToontownGlobals.SellbotHQ, 300),
    (ToontownGlobals.SellbotFactoryExt, 350),
    (ToontownGlobals.CashbotHQ, 450),
    (ToontownGlobals.LawbotHQ, 600),
    (ToontownGlobals.LawbotOfficeExt, 650),
    (ToontownGlobals.BossbotHQ, 800),
)

# Where each destination's pin sits on the phase_3.5 toontown_map image, in the
# map frame's own coordinates.  The twelve hoods reuse MapPage.labelPosList
# verbatim so the pins land on the same artwork the Shticker Book page uses.
# The three extras have no label of their own on the map, so they sit just off
# their parent HQ; pins are small enough that the offset reads cleanly.
DESTINATION_MAP_POS = {
    ToontownGlobals.DonaldsDock: (0.594, 0.0, -0.075),
    ToontownGlobals.ToontownCentral: (0.0, 0.0, -0.1),
    ToontownGlobals.TheBrrrgh: (0.475, 0.0, 0.25),
    ToontownGlobals.MinniesMelodyland: (0.1, 0.0, 0.15),
    ToontownGlobals.DaisyGardens: (-0.3, 0.0, -0.375),
    ToontownGlobals.OutdoorZone: (0.2, 0.0, -0.45),
    ToontownGlobals.GoofySpeedway: (-0.55, 0.0, 0.0),
    ToontownGlobals.DonaldsDreamland: (-0.088, 0.0, 0.47),
    ToontownGlobals.BossbotHQ: (0.7, 0.0, -0.5),
    ToontownGlobals.SellbotHQ: (-0.7, 0.0, -0.5),
    ToontownGlobals.CashbotHQ: (-0.7, 0.0, 0.5),
    ToontownGlobals.LawbotHQ: (0.7, 0.0, 0.5),
    ToontownGlobals.GolfZone: (0.45, 0.0, -0.45),
    ToontownGlobals.SellbotFactoryExt: (-0.58, 0.0, -0.34),
    ToontownGlobals.LawbotOfficeExt: (0.58, 0.0, 0.34),
}

# Colors for a destination's name and map pin.
DESTINATION_OPEN_COLOR = (0.0, 0.55, 0.1, 1.0)
DESTINATION_LOCKED_COLOR = (0.75, 0.1, 0.1, 1.0)


def getTeleporterHoods():
    """Every hood that gets a teleporter NPC."""
    return list(TELEPORTER_NPC_IDS.keys())


def getNpcId(hoodId):
    return TELEPORTER_NPC_IDS.get(hoodId)


def isTeleporterNpcId(npcId):
    return npcId in TELEPORTER_NPC_ID_SET


def encodeDestination(zoneId):
    """Pack a zone id into the glove shop protocol's three uint8 fields."""
    zoneId = int(zoneId)
    if zoneId < 0 or zoneId > 0xFFFFFF:
        raise ValueError('zone id is outside the 24-bit service protocol: %s' % zoneId)
    return ((zoneId >> 16) & 0xFF,
            (zoneId >> 8) & 0xFF,
            zoneId & 0xFF)


def decodeDestination(byte0, byte1, byte2):
    """Unpack a zone id sent through the shared three-byte request field."""
    return ((int(byte0) & 0xFF) << 16) | ((int(byte1) & 0xFF) << 8) | (int(byte2) & 0xFF)


def getSpot(hoodId):
    return PlaygroundServiceNpcPositions.getSpot(
        PlaygroundServiceNpcPositions.SERVICE_TELEPORTER,
        hoodId,
        TELEPORTER_POSITIONS.get(hoodId))


def getDestinations():
    """Destination zone ids, cheapest first."""
    return [zoneId for zoneId, cost in DESTINATION_COSTS]


def isDestination(zoneId):
    return zoneId in dict(DESTINATION_COSTS)


def getCost(zoneId):
    """Jellybean fee for a destination, or None if it isn't one."""
    return dict(DESTINATION_COSTS).get(zoneId)


def getDestinationName(zoneId):
    return TTLocalizer.TeleporterDestinationNames.get(zoneId, '')


def getMapPos(zoneId):
    return DESTINATION_MAP_POS.get(zoneId)


def hasVisited(zoneId, hoodsVisited):
    """Has this Toon been to the hood a destination lives in?

    Gating is per hood rather than per zone because hoodsVisited is all the
    server records (DistributedToonAI.setLocation appends the canonical hood
    id), and it is the same list friend teleportation checks.  So walking into
    Sellbot HQ also opens the factory courtyard, which shares its hood.
    """
    hoodId = ZoneUtil.getCanonicalHoodId(zoneId)
    if hoodId in ToontownGlobals.HoodsAlwaysVisited:
        return True
    return hoodId in hoodsVisited


def getTeleportTarget(zoneId):
    """(hoodId, zoneId) to hand to Place.requestTeleport."""
    return (ZoneUtil.getHoodId(zoneId), zoneId)
