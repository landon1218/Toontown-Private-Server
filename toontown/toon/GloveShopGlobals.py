"""Shared constants for Mitts Malone's glove shop.

Mitts stands in every playground and will recolor a Toon's gloves to any RGB
value for a flat fee.  Gloves are deliberately *not* subject to the black/white
restriction that applies to body colors (see ToonDNA.isValidCustomColor) --
they're a small enough part of the model that any color reads fine, and white
is their stock color anyway.
"""

from toontown.toonbase import ToontownGlobals
from toontown.toon import PlaygroundServiceNpcPositions

# Flat fee, in jellybeans, to have your gloves recolored.  Charged against the
# wallet first and then the bank, so this is a late-game sink: a Toon needs at
# least the 12000 bank upgrade to be able to hold enough (see
# CatalogFurnitureItem.BankToMoney).
GLOVE_COLOR_COST = 10000

# How long the shop GUI stays open before Mitts gives up on the customer.
GLOVE_SHOP_COUNTDOWN_TIME = 300

# NPC ids for the glove shop.  NPCToons.NPCToonDict tops out at 20001, so the
# 21000 block is free.
GLOVE_SHOP_NPC_IDS = {
    ToontownGlobals.DonaldsDock: 21000,
    ToontownGlobals.ToontownCentral: 21001,
    ToontownGlobals.TheBrrrgh: 21002,
    ToontownGlobals.MinniesMelodyland: 21003,
    ToontownGlobals.DaisyGardens: 21004,
    ToontownGlobals.OutdoorZone: 21005,
    ToontownGlobals.GoofySpeedway: 21006,
    ToontownGlobals.DonaldsDreamland: 21007,
    ToontownGlobals.GolfZone: 21008,
}

# Where Mitts stands in each playground, as (x, y, z, h).
#
# These are seeded from HoodMgr.dropPoints, so every one of them is on walkable
# ground at the right height, and each heading points him roughly back toward
# the middle of the playground.  They have *not* been eyeballed in-game though
# -- if he ends up clipping scenery or standing on top of an arrival spot, nudge
# the numbers here and nowhere else.  The AI ships these to the client in
# setSpot, so this table is the single source of truth for both sides.
GLOVE_SHOP_POSITIONS = {
    ToontownGlobals.DonaldsDock: (62.0, 19.0, 5.7, 107.0),
    ToontownGlobals.ToontownCentral: (48.0, 39.0, 4.0, 129.1),
    ToontownGlobals.TheBrrrgh: (35.0, -32.0, 6.2, 47.6),
    ToontownGlobals.MinniesMelodyland: (56.0, 72.0, 6.5, 142.1),
    ToontownGlobals.DaisyGardens: (-13.0, 39.0, 0.0, -161.6),
    ToontownGlobals.OutdoorZone: (79.0, -1.6, 0.8, 88.8),
    ToontownGlobals.GoofySpeedway: (-0.7, 62.0, 0.1, -179.4),
    ToontownGlobals.DonaldsDreamland: (29.0, 92.0, 0.0, 162.5),
    ToontownGlobals.GolfZone: (40.0, 51.0, 0.0, 141.9),
}

# Mitts himself: a purple monkey in a sharp shirt.  The tuple is in
# ToonDNA.newToonFromProperties order (head, torso, legs, gender, armColor,
# gloveColor, legColor, headColor, topTex, topTexColor, sleeveTex,
# sleeveTexColor, botTex, botTexColor).
#
# His palette gloveColor stays 0 (white); NPCToons.createNPC layers
# GLOVE_SHOP_NPC_GLOVE_COLOR on top as a custom color so he's wearing a pair of
# his own wares.
GLOVE_SHOP_NPC_DNA = ('pls',
                      'ls',
                      'l',
                      'm',
                      21,
                      0,
                      21,
                      21,
                      9,
                      13,
                      9,
                      13,
                      5,
                      13)

# The vivid gold gloves Mitts wears as his own advertisement.
GLOVE_SHOP_NPC_GLOVE_COLOR = (1.0, 0.82, 0.15)


def getGloveShopHoods():
    """Every hood that gets a glove shop NPC."""
    return list(GLOVE_SHOP_NPC_IDS.keys())


def getNpcId(hoodId):
    return GLOVE_SHOP_NPC_IDS.get(hoodId)


def getSpot(hoodId):
    return PlaygroundServiceNpcPositions.getSpot(
        PlaygroundServiceNpcPositions.SERVICE_MITTS,
        hoodId,
        GLOVE_SHOP_POSITIONS.get(hoodId))
