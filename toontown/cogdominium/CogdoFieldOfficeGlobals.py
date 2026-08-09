"""Per-department configuration for Cogdominium Field Offices.

A Field Office runs as: elevator -> Cog wave -> minigame -> elevator (full
heal + boss warning) -> caged Toon intro -> boss wave -> a final level 15
department Cog that walks out with two Support Bots and cannot be fired.
Everything that differs between the Sellbot and Lawbot Field Offices lives in
FieldOffices below, so the interior code stays department agnostic.

Imported by both the client and the AI -- keep it free of panda/showbase
imports so the AI can read it without a graphics context.
"""

import random

# ``DistributedBuildingAI.cogdoTakeOver`` stores the department letter on the
# building; these are the departments that can become a Field Office.
FieldOfficeTracks = ('s', 'l')

# Which Cogdo minigame each department runs.  Keys match
# ``DistributedCogdoInteriorAI.CogdoGames``.
MAZE_GAME = 'maze'
FLYING_GAME = 'flying'

FieldOffices = {
    's': {
        'exteriorModel': 'tt_m_ara_cbe_fieldOfficeMoverShaker',
        'penthouseModel': 'tt_m_ara_crg_penthouse',
        'paintingModel': 'tt_m_ara_crg_paintingMoverShaker',
        'game': MAZE_GAME,
        # Gatherable picked up during the minigame.  CogdoUtil.loadModel name.
        'pickupModel': 'memo',
        'pickupCardModel': 'memo_card',
        # The Cog that walks out at the end of the boss floor.
        'bossSuit': 'ms',
        'waveKey': 'sellbot_field_office',
    },
    'l': {
        'exteriorModel': 'tt_m_ara_cbe_fieldOfficeLegalEagle',
        'penthouseModel': 'tt_m_ara_crg_penthouse_law',
        'paintingModel': 'tt_m_ara_crg_paintingLegalEagle',
        'game': FLYING_GAME,
        'pickupModel': 'joke',
        'pickupCardModel': 'joke_card',
        'bossSuit': 'le',
        'waveKey': 'lawbot_field_office',
    },
}

DefaultTrack = 's'

# The final boss is always the department's tier-7 Cog at the top of the
# extended level band.  SuitBattleGlobals extends those two Cogs' stat tables
# to this level (with a zero spawn frequency, so nothing else rolls them).
FinalBossLevel = 15

# How many Support Bots the final boss brings in with it.
FinalBossSupportBots = 2

# Jellybeans paid out per joke/memo gathered in the minigame.
JellybeansPerJoke = 5

# Fire cost reported to the client for a Cog that cannot be fired.  The Fire
# panel greys a Cog out when its cost exceeds the Toon's pink slips, so a cost
# no Toon can reach is how "this one is immune" reads in the existing UI.
UnfireableCost = 9999


def getTrack(track):
    """Normalise a building department letter to a configured Field Office."""
    if isinstance(track, int):
        track = chr(track)
    if track not in FieldOffices:
        return DefaultTrack
    return track


def getConfig(track):
    return FieldOffices[getTrack(track)]


def getGameName(track):
    return getConfig(track)['game']


def getWaveKey(track):
    return getConfig(track)['waveKey']


def getBossSuitName(track):
    return getConfig(track)['bossSuit']


def getPenthouseModel(track):
    return 'phase_5/models/cogdominium/%s' % getConfig(track)['penthouseModel']


def getPaintingModel(track):
    return 'phase_5/models/cogdominium/%s' % getConfig(track)['paintingModel']


def getPickupModel(track):
    return getConfig(track)['pickupModel']


def getPickupCardModel(track):
    return getConfig(track)['pickupCardModel']


# Which Field Office the local client is currently inside.  A client can only
# be in one at a time, and the minigame's gatherables are built deep enough
# down that threading the department through every constructor would be worse
# than a single piece of client state.  Set by DistributedCogdoInterior.
_activeTrack = DefaultTrack


def setActiveTrack(track):
    global _activeTrack
    _activeTrack = getTrack(track)


def getActiveTrack():
    return _activeTrack


_BOSS_SUIT_NAMES = frozenset(
    spec['bossSuit'] for spec in FieldOffices.values())


def isFinalBoss(suitName, actualLevel):
    """True for the Cog that headlines a Field Office boss floor.

    Derived rather than networked on purpose: no other spawner produces a
    Mover & Shaker or Legal Eagle at FinalBossLevel (getRandomSuitType only
    picks the tier-8 Cog that high, and the extended stat rows carry a zero
    spawn frequency), so the client and the AI can both recognise the boss
    from DNA the client already has.
    """
    try:
        actualLevel = int(actualLevel)
    except (TypeError, ValueError):
        return False
    return suitName in _BOSS_SUIT_NAMES and actualLevel >= FinalBossLevel


# --- End of run reward -----------------------------------------------------
#
# One reward is rolled per Field Office run and handed to every surviving
# Toon, so a group always walks out with the same thing.  Deliberately a step
# leaner than what the matching Cog boss pays out.

REWARD_FIRE = 'fire'
REWARD_SOS = 'sos'
REWARD_UNITE = 'unite'
REWARD_SUMMON = 'summon'

RewardTypes = (REWARD_FIRE, REWARD_SOS, REWARD_UNITE, REWARD_SUMMON)

# Fires granted per run.
FireReward = 1
# Calls on the granted SOS card, and the star band it is drawn from.
SOSRewardCalls = 1
SOSRewardStars = (0, 1)
# Field Offices only ever pay out the single-Cog summon.
SummonRewardType = 'single'


def rollRewardType(rng=random):
    return rng.choice(RewardTypes)
