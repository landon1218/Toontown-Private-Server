"""Motivated errand choice for Toon Bots.

The bot brain used to choose what to do next with a priority cascade: sell a
full fish bucket, else restock gags, else collect a toontask, else fish, else
hunt, else walk to the task NPC.  Every branch was correct and every branch was
robotic -- given the same state, every Toon on the shard made the same choice,
in the same order, instantly, forever.  Sprinkling ``random.random() < 0.95``
over the branches did not help: an unmotivated coin flip reads as noise, not as
a person.

This module replaces the cascade with a small scoring model.  Every eligible
errand is scored from four terms, and the winner is *sampled* rather than
maximised, so two Toons in identical circumstances can reasonably differ:

  need        how much the game state actually demands it (low gags, no task)
  preference  what this particular Toon likes doing, stable for its lifetime
  boredom     a penalty for whatever it has just been doing
  mood        confidence won and lost in recent battles

Hard needs bypass the model entirely.  A Toon with no gags at all is not
expressing a preference when it walks to the gag shop -- it has hit a wall, and
pretending otherwise would produce bots that wander off to fish while unable to
fight anything.  ``HARD_NEED`` is that line.

Below that line there is a second distinction: some errands are *chores*.
Fishing for fun and fishing because the toontask in your book says "recover 4
items from the fish in the pond" are the same activity, but only the first one
is a matter of taste.  Boredom and a dislike of fishing should decide whether a
Toon goes fishing for the afternoon; they should not decide whether it ever
finishes the task blocking its storyline.  Callers pass those kinds in
``chores`` (see BotBrain.__collectNeeds), and the model stops treating them as
hobbies without making them unconditional.

No Panda or AI imports, so the whole model is testable from a plain
interpreter (see tools/test_bot_decisions.py).
"""

import math
import random


# --------------------------------------------------------------------- #
# Errand kinds

RESTOCK = 'restock'         # gag shop
QUEST = 'quest'             # collect a new toontask at the HQ
TURN_IN = 'turnIn'          # deliver a finished toontask
FISH = 'fish'               # fish for fun or for a task
SELL_FISH = 'sellFish'      # empty a full bucket at the fisherman
HUNT = 'hunt'               # go fight Cogs on a street
BUILDING = 'building'       # take on a Cog building
TROLLEY = 'trolley'         # ride the trolley and play a minigame
ROAM = 'roam'               # wander the playground with no errand
FACTORY = 'factory'         # complete a Cog HQ facility route

# New kinds go on the END of this tuple, whatever order reads best above:
# preferencesFor draws one jitter value per kind in this order, so inserting
# in the middle silently re-rolls the settled taste of every existing Toon.
ALL_KINDS = (RESTOCK, QUEST, TURN_IN, FISH, SELL_FISH, HUNT, BUILDING, ROAM,
             TROLLEY, FACTORY)

# A need at or above this is not a preference, it is a wall: act on it.
HARD_NEED = 1.5

# Relative pull of each scoring term.
NEED_WEIGHT = 1.00
PREFERENCE_WEIGHT = 0.62
BOREDOM_WEIGHT = 0.55
MOOD_WEIGHT = 0.30

# Softmax temperature.  Lower makes the best-scoring errand more dominant;
# high values dither.  A softmax is used rather than shifting scores by their
# minimum and raising them to a power, because only the softmax is invariant
# to that shift -- with the shift-and-power form, lowering one option's score
# also moved the floor, which quietly cancelled most of the mood term.
TEMPERATURE = 0.42

# Doing the same thing twice running is normal; four times running is a robot.
BOREDOM_WINDOW_SECONDS = 900.0
BOREDOM_PER_REPEAT = 0.42
BOREDOM_MAX = 1.25

# How much of this Toon's taste still applies to an errand its toontask
# requires.  Not zero: a Toon that hates fishing may still put a task fishing
# trip off in favour of something else it could also be doing.  But a fish task
# takes many short trips to finish, so at full weight an unlucky preference plus
# ordinary boredom left bots effectively never completing one.
CHORE_PREFERENCE_SCALE = 0.4


def _seed(avId, salt=0):
    """Stable integer mixing (shared shape with BotPersonality._seed)."""
    try:
        value = int(avId)
    except (TypeError, ValueError):
        value = 0
    value = (value ^ 0x7F4A7C15 ^ int(salt)) & 0xFFFFFFFF
    value = (value * 1664525 + 1013904223) & 0xFFFFFFFF
    value ^= (value >> 16)
    return value & 0xFFFFFFFF


# --------------------------------------------------------------------- #
# Taste

# Recognisable ways to play, in roughly the proportions a real population has.
# The point is not that a bot announces "I am an angler" -- it is that watching
# one Toon for twenty minutes leaves an impression, and that two Toons standing
# in the same playground want different things.
ARCHETYPES = (
    ('allrounder', 0.34, {}),
    ('grinder', 0.22, {HUNT: 1.70, BUILDING: 1.45, FISH: 0.40,
                       ROAM: 0.60, SELL_FISH: 0.70, TROLLEY: 0.70}),
    ('completionist', 0.18, {TURN_IN: 1.65, QUEST: 1.50, HUNT: 1.20,
                             FISH: 0.65, ROAM: 0.55, TROLLEY: 0.95}),
    ('angler', 0.14, {FISH: 2.00, SELL_FISH: 1.55, HUNT: 0.55,
                      BUILDING: 0.40, TROLLEY: 0.85}),
    ('drifter', 0.12, {ROAM: 1.90, FISH: 1.20, HUNT: 0.65,
                       BUILDING: 0.45, QUEST: 0.80, TROLLEY: 1.45}),
)


def archetypeFor(avId):
    """Which way this Toon likes to play.  Stable for the avatar's lifetime."""
    rng = random.Random(_seed(avId, 0xA5C4))
    roll = rng.random()
    cumulative = 0.0
    for name, weight, _bias in ARCHETYPES:
        cumulative += weight
        if roll <= cumulative:
            return name
    return ARCHETYPES[0][0]


def preferencesFor(avId):
    """Per-kind taste multipliers, centred on 1.0.

    Two Toons of the same archetype still differ: the archetype sets the shape
    and a per-avatar jitter keeps them from being copies of one another.
    """
    name = archetypeFor(avId)
    bias = {}
    for candidate, _weight, candidateBias in ARCHETYPES:
        if candidate == name:
            bias = candidateBias
            break
    rng = random.Random(_seed(avId, 0xBEE7))
    return {kind: bias.get(kind, 1.0) * rng.uniform(0.80, 1.20)
            for kind in ALL_KINDS}


# --------------------------------------------------------------------- #
# Mood

def newMood():
    """Fresh mood for a Toon that just logged in."""
    return {'confidence': 0.0, 'updatedAt': 0.0}


def decayMood(mood, now, halfLifeSeconds=420.0):
    """Drift confidence back toward neutral as a bad run recedes."""
    # Explicitly None-checked: a frame time of exactly 0.0 is falsy, and an
    # ``or now`` here silently pinned elapsed to zero so mood never decayed.
    last = mood.get('updatedAt')
    if last is None:
        last = now
    elapsed = max(0.0, now - last)
    if elapsed > 0.0 and halfLifeSeconds > 0.0:
        mood['confidence'] *= 0.5 ** (elapsed / halfLifeSeconds)
    mood['updatedAt'] = now
    return mood


# How much each outcome moves confidence.  Losses bite harder than wins lift,
# which is what makes a bad patch visible in behaviour at all.
_OUTCOMES = {
    'win': 0.22,
    'bigWin': 0.34,
    'loss': -0.55,
    'defeat': -0.75,
    'taskDone': 0.30,
    'frustrated': -0.18,
}


def applyOutcome(mood, outcome, now):
    """Fold a battle result or errand outcome into this Toon's mood."""
    decayMood(mood, now)
    mood['confidence'] = max(-1.0, min(
        1.0, mood['confidence'] + _OUTCOMES.get(outcome, 0.0)))
    mood['updatedAt'] = now
    return mood


def _moodAdjust(kind, confidence):
    """How mood tilts one errand.  Returns an additive score term."""
    if kind in (HUNT, BUILDING, FACTORY):
        # A Toon on a losing run stops volunteering for fights.
        return confidence * 1.0
    if kind in (FISH, ROAM, SELL_FISH, TROLLEY):
        # ...and drifts toward the things that cannot beat it up.
        return -confidence * 0.55
    return 0.0


# --------------------------------------------------------------------- #
# Boredom

def boredomFor(kind, recent, now):
    """Penalty for an errand this Toon keeps repeating.

    ``recent`` is the brain's list of ``(kind, timestamp)`` most-recent-last.
    Only the recent window counts, and the most recent repetitions count most,
    so a Toon that has fished three times running would rather do anything
    else -- without ever being forbidden from fishing a fourth time.
    """
    if not recent:
        return 0.0
    penalty = 0.0
    for index, (pastKind, stamp) in enumerate(reversed(recent)):
        if now - stamp > BOREDOM_WINDOW_SECONDS:
            break
        if pastKind != kind:
            continue
        # index 0 is the most recent errand.
        penalty += BOREDOM_PER_REPEAT * (0.72 ** index)
    return min(penalty, BOREDOM_MAX)


# --------------------------------------------------------------------- #
# The decision

def scoreActivity(kind, need, prefs, recent, mood, now, chores=()):
    """Score one candidate errand.  Higher is more appealing.

    ``chores`` names the kinds the Toon's toontask actually requires right now.
    Those keep their need and mood terms but drop the boredom penalty and most
    of the taste term -- see the module docstring.
    """
    confidence = (mood or {}).get('confidence', 0.0)
    isChore = kind in (chores or ())
    score = float(need) * NEED_WEIGHT
    taste = (prefs.get(kind, 1.0) - 1.0) * PREFERENCE_WEIGHT
    score += taste * CHORE_PREFERENCE_SCALE if isChore else taste
    if not isChore:
        score -= boredomFor(kind, recent, now) * BOREDOM_WEIGHT
    score += _moodAdjust(kind, confidence) * MOOD_WEIGHT
    return score


def chooseActivity(needs, prefs, recent, mood, now, rng=None, chores=()):
    """Pick what to do next.

    ``needs`` maps an errand kind to how much the game state calls for it,
    where 0 means "possible but nothing is pushing for it" and anything at or
    above ``HARD_NEED`` means "this is not optional".  ``chores`` names the
    kinds the Toon's toontask requires (see ``scoreActivity``).  Returns the
    chosen kind, or None when nothing is eligible.

    Sampling rather than maximising is the whole point: the best-scoring errand
    usually wins, but not always, which is what stops a playground of Toons in
    similar circumstances from moving as one.
    """
    rng = rng or random
    eligible = {kind: value for kind, value in (needs or {}).items()
                if value is not None}
    if not eligible:
        return None

    # A wall is a wall.  Several at once resolve by severity, not by taste.
    walls = [kind for kind, value in eligible.items() if value >= HARD_NEED]
    if walls:
        walls.sort(key=lambda kind: (eligible[kind], rng.random()),
                   reverse=True)
        return walls[0]

    scored = []
    for kind, need in eligible.items():
        score = scoreActivity(kind, need, prefs, recent, mood, now,
                              chores=chores)
        scored.append((kind, score))

    # Softmax over the scores.  Subtracting the best score first is the usual
    # overflow guard and changes nothing about the resulting odds.
    best = max(score for _kind, score in scored)
    weights = []
    total = 0.0
    for kind, score in scored:
        weight = math.exp((score - best) / TEMPERATURE)
        weights.append((kind, weight))
        total += weight
    if total <= 0.0:
        return rng.choice([kind for kind, _score in scored])

    roll = rng.random() * total
    cumulative = 0.0
    for kind, weight in weights:
        cumulative += weight
        if roll <= cumulative:
            return kind
    return weights[-1][0]


# --------------------------------------------------------------------- #
# Commitment

# How long a chosen errand stays chosen.  Re-deciding from scratch every idle
# beat is what made bots look like they were dithering: a real player who
# decides to go fishing does not reconsider three seconds later because their
# gag count changed by one.
COMMITMENT_SECONDS = {
    RESTOCK: 45.0,
    QUEST: 45.0,
    TURN_IN: 90.0,
    FISH: 150.0,
    SELL_FISH: 60.0,
    HUNT: 210.0,
    BUILDING: 300.0,
    # A car has to fill, ride, play a game and pay out; a Toon that wanted to
    # go to the trolley waits for it rather than wandering off mid-queue.
    TROLLEY: 240.0,
    ROAM: 40.0,
    FACTORY: 900.0,
}


def commitmentFor(kind, avId, rng=None):
    """How long this Toon sticks with ``kind`` before reconsidering."""
    rng = rng or random
    base = COMMITMENT_SECONDS.get(kind, 60.0)
    # Patient Toons see things through; restless ones flit between errands.
    patience = random.Random(_seed(avId, 0xC0117)).uniform(0.70, 1.35)
    return base * patience * rng.uniform(0.80, 1.25)
