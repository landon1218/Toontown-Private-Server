"""Stable lightweight personality traits for Toon AI avatars.

The profile is derived from the avatar id instead of process-global randomness,
so the same Toon keeps recognizable habits after district restarts without
adding fields to the database roster.  Traits only bias existing systems; they
do not create new gameplay rules or bypass normal movement/battle validation.
"""

import random


def _seed(avId, salt=0):
    try:
        value = int(avId)
    except (TypeError, ValueError):
        value = 0
    # Fixed integer mixing avoids Python's randomized hash seed.
    value = (value ^ 0x5F3759DF ^ int(salt)) & 0xFFFFFFFF
    value = (value * 1664525 + 1013904223) & 0xFFFFFFFF
    value ^= (value >> 16)
    return value & 0xFFFFFFFF


def profileFor(avId):
    """Return a deterministic dict of subtle behavior biases for ``avId``."""
    rng = random.Random(_seed(avId, 0xA17E))
    energy = rng.uniform(0.82, 1.18)
    sociability = rng.uniform(0.20, 0.95)
    patience = rng.uniform(0.72, 1.30)
    bravery = rng.uniform(0.68, 1.18)
    trainingFocus = rng.uniform(0.45, 1.0)
    # A stable spread in story pace prevents a freshly reset cast from
    # arriving at every tier boundary together.  It changes how long a Toon
    # lingers between useful errands and how many battles it chains, never
    # quest rewards or authoritative objective counts.
    taskPace = rng.choice((0.62, 0.74, 0.86, 0.96,
                           1.06, 1.18, 1.32, 1.48))
    battleBreakEvery = int(round(
        rng.choice((2, 3, 3, 4, 4, 5)) * taskPace))
    # How good this Toon is at trolley minigames -- how often it taps the
    # pattern back correctly, swims through the ring, lands near the target.
    # Stable, so the same Toon is reliably the one who keeps missing.
    minigameSkill = rng.uniform(0.35, 1.0)
    return {
        'energy': energy,
        'sociability': sociability,
        'patience': patience,
        'bravery': bravery,
        'trainingFocus': trainingFocus,
        'taskPace': taskPace,
        'runSpeedScale': 0.91 + (energy - 0.82) * 0.27,
        'strollSpeedScale': 0.77 + patience * 0.12,
        'turnSpeedScale': rng.uniform(0.72, 1.0),
        'greetingChance': 0.035 + sociability * 0.10,
        'idleSitChance': 0.025 + patience * 0.07,
        'battleReactionChance': 0.16 + sociability * 0.22,
        'sprintChance': min(0.90, 0.55 + energy * 0.20),
        'battleBreakEvery': max(1, min(7, battleBreakEvery)),
        'socialWeight': 0.45 + sociability,
        'minigameSkill': minigameSkill,
    }


def trackAffinity(avId, track):
    """Stable 0..1 preference used only to break otherwise equivalent gags."""
    return random.Random(_seed(avId, 0xC0A600 + int(track) * 977)).random()
