"""Play-session and daily-rhythm modelling for Toon Bots.

Real players do not blink in and out of a shard at random.  They log on, play
for anywhere between ten minutes and a few hours, log off, and stay off for the
rest of the evening.  They also do not all play at 4am.  Without both of those
shapes a district reads as artificial no matter how well an individual Toon
behaves: the population sits on one number around the clock, and the same faces
cycle every couple of minutes.

This module supplies the two missing shapes:

  * ``sessionSecondsFor``/``restSecondsFor`` draw one bot's next play session
    and the break that follows it, biased by a stable per-avatar "devotion"
    so the roster naturally splits into regulars and occasional visitors.
  * ``activityCurve``/``targetPopulation`` describe how busy the shard should
    be at a given wall-clock hour, so evenings are crowded and small hours are
    quiet.

Both are advisory.  BotManagerAI treats a due session end and a finished rest
as *priorities*, never as hard gates, so a roster barely larger than the online
population still balances hoods correctly -- it simply degrades into "log out
whoever is most overdue, log in whoever has rested longest".

There are no Panda or AI imports here on purpose: the whole model is testable
from a plain interpreter.
"""

import math
import random
import time


def _seed(avId, salt=0):
    """Stable integer mixing (shared shape with BotPersonality._seed)."""
    try:
        value = int(avId)
    except (TypeError, ValueError):
        value = 0
    value = (value ^ 0x2545F491 ^ int(salt)) & 0xFFFFFFFF
    value = (value * 1664525 + 1013904223) & 0xFFFFFFFF
    value ^= (value >> 16)
    return value & 0xFFFFFFFF


# --------------------------------------------------------------------- #
# Per-bot habits

def profileFor(avId):
    """Return this Toon's stable play habits.

    ``devotion`` is the one dial everything else hangs off: a devoted Toon
    plays longer sessions with shorter breaks (and so is seen most evenings),
    while a casual one appears for twenty minutes every few hours.  Deriving it
    from the avatar id keeps a bot recognisable across district restarts
    without storing anything in the roster file.
    """
    rng = random.Random(_seed(avId, 0x5E5510))
    devotion = rng.random()
    return {
        'devotion': devotion,
        # Longer sessions and shorter breaks as devotion rises.
        'sessionScale': 0.55 + devotion * 1.10,
        'restScale': 1.65 - devotion * 1.15,
        # The hour this Toon most likes to be online.  Most players cluster in
        # the evening, so the spread is deliberately narrow and late.
        'peakHour': 15.5 + rng.random() * 7.0,      # 15:30 .. 22:30
        'peakWidth': 3.0 + rng.random() * 3.5,
    }


# Session length classes in minutes, with the weight of each.  The long tail is
# what makes a shard feel inhabited: most Toons pass through, but a few are
# still there two hours later.
_SESSION_CLASSES = (
    (0.28, (8.0, 25.0)),        # popped on to do one task
    (0.44, (25.0, 70.0)),       # an ordinary evening's play
    (0.22, (70.0, 165.0)),      # a long session
    (0.06, (165.0, 320.0)),     # all afternoon
)

_REST_CLASSES = (
    (0.30, (12.0, 45.0)),       # a break, back shortly
    (0.34, (45.0, 180.0)),      # away for a while
    (0.26, (180.0, 480.0)),     # gone for the evening
    (0.10, (480.0, 1080.0)),    # not on again until tomorrow
)


def _drawClass(classes, rng):
    roll = rng.random()
    cumulative = 0.0
    for weight, (low, high) in classes:
        cumulative += weight
        if roll <= cumulative:
            return rng.uniform(low, high)
    return rng.uniform(*classes[-1][1])


def sessionSecondsFor(avId, rng=None):
    """Seconds this bot intends to stay online for its next session."""
    rng = rng or random
    minutes = _drawClass(_SESSION_CLASSES, rng)
    minutes *= profileFor(avId)['sessionScale']
    return max(300.0, minutes * 60.0)


def restSecondsFor(avId, rng=None):
    """Seconds this bot stays offline before it wants to play again."""
    rng = rng or random
    minutes = _drawClass(_REST_CLASSES, rng)
    minutes *= profileFor(avId)['restScale']
    return max(180.0, minutes * 60.0)


def loginAffinity(avId, hour=None):
    """0..1 eagerness for this bot to be online at ``hour``.

    Used only to break ties between rested bots, so the same Toons tend to show
    up at the same time of day the way a real friends list does.
    """
    if hour is None:
        hour = currentHour()
    profile = profileFor(avId)
    delta = abs(float(hour) - profile['peakHour'])
    delta = min(delta, 24.0 - delta)             # hours wrap at midnight
    return math.exp(-(delta * delta) / (2.0 * profile['peakWidth'] ** 2))


# --------------------------------------------------------------------- #
# Shard-wide daily rhythm

# Relative activity for each hour of the local day.  Shaped like a kids' MMO:
# a slow climb through the school day, a hard peak between 7pm and 9pm, and a
# long quiet stretch after midnight.  Values are relative, not absolute -- the
# configured population band still decides how many Toons a full house is.
_HOURLY_ACTIVITY = (
    0.40, 0.28, 0.20, 0.15, 0.13, 0.14,     # 00:00 - 05:00
    0.18, 0.24, 0.30, 0.36, 0.44, 0.52,     # 06:00 - 11:00
    0.58, 0.62, 0.66, 0.74, 0.84, 0.90,     # 12:00 - 17:00
    0.95, 1.00, 1.00, 0.92, 0.75, 0.56,     # 18:00 - 23:00
)


def currentHour(when=None):
    """Local wall-clock hour as a float (13.5 == 13:30)."""
    stamp = time.localtime(when) if when is not None else time.localtime()
    return stamp.tm_hour + stamp.tm_min / 60.0


def isWeekend(when=None):
    stamp = time.localtime(when) if when is not None else time.localtime()
    return stamp.tm_wday >= 5


def activityCurve(hour=None, weekend=None):
    """Relative shard activity (roughly 0.13 .. 1.08) for a wall-clock hour."""
    if hour is None:
        hour = currentHour()
    hour = float(hour) % 24.0
    low = int(math.floor(hour)) % 24
    high = (low + 1) % 24
    blend = hour - math.floor(hour)
    value = (_HOURLY_ACTIVITY[low] * (1.0 - blend) +
             _HOURLY_ACTIVITY[high] * blend)
    if weekend is None:
        weekend = isWeekend()
    if weekend:
        # Weekends start earlier and run a little fuller all day.
        value = min(1.08, value * 1.12 + (0.10 if 9.0 <= hour < 17.0 else 0.0))
    return value


def targetPopulation(popMin, popMax, offPeakScale=0.45, hour=None,
                     weekend=None, floor=8, rng=None):
    """How many bots should be online right now.

    ``popMin``/``popMax`` describe a *full house* -- the band the shard sits in
    at peak hours.  Off-peak the whole band scales down toward ``offPeakScale``
    so the small hours are genuinely quieter.  ``floor`` keeps a late-night
    player from finding a completely dead world.
    """
    rng = rng or random
    popMin = max(0, int(popMin))
    popMax = max(popMin, int(popMax))
    offPeakScale = min(max(float(offPeakScale), 0.05), 1.0)

    curve = activityCurve(hour=hour, weekend=weekend)
    scale = offPeakScale + (1.0 - offPeakScale) * min(curve, 1.0)
    # Drift inside the configured band so the target is never a fixed number
    # even at a fixed hour.
    band = popMin + (popMax - popMin) * rng.random()
    target = int(round(band * scale))
    return max(min(floor, popMax), min(target, popMax))
