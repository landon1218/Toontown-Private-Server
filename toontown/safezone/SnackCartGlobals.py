"""Shared constants and coordinate helpers for street snack carts.

Snack carts deliberately reuse the existing playground treasure classes so the
healing behavior stays server-authoritative and matches each playground.  The
cart itself is represented by one invisible treasure anchor.  Its heading and
small ground-height offset are packed into a *valid* DistributedTreasure Z
value; normal treats use their real world positions.
"""

import math

from toontown.toonbase import ToontownGlobals


CONFIG_VERSION = 1
CONFIG_FILE = 'config/snack_carts.json'
CONFIG_POLL_SECONDS = 2.0

CART_MODEL = 'phase_5.5/models/estate/popcornCart'
DISPENSE_SOUND = 'phase_3/audio/sfx/GUI_balloon_popup.ogg'
CART_SCALE = 1.0

RESPAWN_SECONDS = 75.0
MAX_TREATS = 3
INITIAL_SPAWN_DELAY = 0.8
INITIAL_SPAWN_SPACING = 1.45

# Local cart-space coordinates.  +X is the cart's right side and +Y is its
# forward direction.  The three treats form an evenly spaced fan beside the
# dispenser instead of overlapping each other.
DISPENSE_OFFSET = (1.75, 0.0, 2.55)
TREAT_OFFSETS = (
    (2.75, 1.55, 0.08),
    (3.25, 0.0, 0.08),
    (2.75, -1.55, 0.08),
)

# DistributedTreasure.setPosition uses int16/10 fields, so every coordinate
# must stay between -3276.8 and 3276.7 and only one decimal place survives.
# The original implementation used Z values above 10000, which crashed every
# AI district as soon as a Toon entered a district containing a saved cart.
#
# This packing stays safely within the field range while preserving 5-degree
# rotation and street-height values from -10.0 through 9.9 Panda units:
#
#   encodedZ = 1800 + headingBucket * 20 + (groundZ + 10)
#
# Normal street geometry never approaches this reserved range.
ANCHOR_Z_BASE = 1800.0
ANCHOR_HEADING_STRIDE = 20.0
MIN_GROUND_Z = -10.0
MAX_GROUND_Z = 9.9
GROUND_Z_BIAS = 10.0
HEADING_STEP = 5.0
HEADING_BUCKETS = int(360.0 / HEADING_STEP)
ANCHOR_Z_LIMIT = ANCHOR_Z_BASE + HEADING_BUCKETS * ANCHOR_HEADING_STRIDE

# Network rounding can shift a treat by a few tenths.  This radius only matches
# treasures sitting at one of the cart's three configured landing spots.
ITEM_MATCH_RADIUS = 0.8

SUPPORTED_HOODS = (
    ToontownGlobals.ToontownCentral,
    ToontownGlobals.DonaldsDock,
    ToontownGlobals.DaisyGardens,
    ToontownGlobals.MinniesMelodyland,
    ToontownGlobals.TheBrrrgh,
    ToontownGlobals.DonaldsDreamland,
)

HEAL_AMOUNTS = {
    ToontownGlobals.ToontownCentral: 3,
    ToontownGlobals.DonaldsDock: 10,
    ToontownGlobals.DaisyGardens: 10,
    ToontownGlobals.MinniesMelodyland: 10,
    ToontownGlobals.TheBrrrgh: 12,
    ToontownGlobals.DonaldsDreamland: 12,
}


def normalizeHeading(heading):
    return float(heading) % 360.0


def quantizeHeading(heading):
    bucket = int(round(normalizeHeading(heading) / HEADING_STEP)) % HEADING_BUCKETS
    return bucket * HEADING_STEP


def groundZIsSupported(z):
    try:
        value = float(z)
    except (TypeError, ValueError):
        return False
    return MIN_GROUND_Z <= value <= MAX_GROUND_Z


def encodeAnchorZ(z, heading):
    """Pack cart height and heading into a legal int16/10 coordinate."""
    groundZ = round(max(MIN_GROUND_Z, min(MAX_GROUND_Z, float(z))), 1)
    headingIndex = int(round(quantizeHeading(heading) / HEADING_STEP)) % HEADING_BUCKETS
    encoded = ANCHOR_Z_BASE + headingIndex * ANCHOR_HEADING_STRIDE + (groundZ + GROUND_Z_BIAS)
    return round(encoded, 1)


def decodeAnchorZ(encodedZ):
    payload = round(float(encodedZ) - ANCHOR_Z_BASE, 1)
    headingIndex = int(math.floor((payload + 0.0001) / ANCHOR_HEADING_STRIDE))
    headingIndex = max(0, min(HEADING_BUCKETS - 1, headingIndex))
    groundPayload = payload - headingIndex * ANCHOR_HEADING_STRIDE
    groundZ = round(groundPayload - GROUND_Z_BIAS, 1)
    return groundZ, headingIndex * HEADING_STEP


def decodeSpecialPosition(x, y, z):
    z = float(z)
    if ANCHOR_Z_BASE <= z < ANCHOR_Z_LIMIT:
        groundZ, heading = decodeAnchorZ(z)
        return {
            'role': 'anchor',
            'center': (float(x), float(y), groundZ),
            'heading': heading,
            'slot': None,
        }
    return None


def rotateLocalOffset(center, heading, offset):
    """Convert a cart-local offset to zone coordinates using Panda heading."""
    radians = math.radians(normalizeHeading(heading))
    cosine = math.cos(radians)
    sine = math.sin(radians)
    localX, localY, localZ = offset
    worldX = center[0] + localX * cosine - localY * sine
    worldY = center[1] + localX * sine + localY * cosine
    worldZ = center[2] + localZ
    return worldX, worldY, worldZ


def getTreatPosition(center, heading, slot):
    return rotateLocalOffset(center, heading, TREAT_OFFSETS[int(slot)])


def getDispensePosition(center, heading):
    return rotateLocalOffset(center, heading, DISPENSE_OFFSET)


def findTreatSlot(center, heading, position):
    """Return the nearest configured slot when a treasure belongs to a cart."""
    bestSlot = None
    bestDistanceSquared = None
    px, py, pz = (float(position[0]), float(position[1]), float(position[2]))
    maximumDistanceSquared = ITEM_MATCH_RADIUS * ITEM_MATCH_RADIUS
    for slot in range(MAX_TREATS):
        tx, ty, tz = getTreatPosition(center, heading, slot)
        dx = px - tx
        dy = py - ty
        dz = pz - tz
        distanceSquared = dx * dx + dy * dy + dz * dz
        if distanceSquared <= maximumDistanceSquared and (
                bestDistanceSquared is None or distanceSquared < bestDistanceSquared):
            bestSlot = slot
            bestDistanceSquared = distanceSquared
    return bestSlot, bestDistanceSquared


def getCartKey(zoneId, center):
    # DistributedTreasure position fields only preserve one decimal place.
    return int(zoneId), round(center[0], 1), round(center[1], 1), round(center[2], 1)
