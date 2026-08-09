"""The Sellbot HQ arc: what a Daisy Gardens Toon does once its tasks run out.

Daisy Gardens is the last playground of the supported story ladder that hangs
a Cog HQ off its streets.  A real player reaching the end of the Daisy Gardens
task line does not simply walk to the next hood: they start running the Factory
to build a Sellbot disguise, keep running it for merits once the disguise is
complete, and cash those merits in on the Cog Vice President.

The mechanics of that -- parts, then merits, then the boss -- turned out to be
the same in all four departments, so they now live in
:mod:`toontown.bots.BotCogHQ` and this module is the Sellbot specialisation of
them.  What is genuinely Sellbot-only, and therefore still lives here, is the
*travelling* half of the story: which playground diverts into an HQ, and how
far through its task line a Toon has to be before it does.

  * a travelling Daisy Gardens bot enters the arc near the end of its task line
    (``ARC_TASK_THRESHOLD``), runs ``vpRunTarget`` VPs, and then goes back to
    the start of the Daisy Gardens storyline
  * a permanent Sellbot HQ crew member never leaves.  It has no storyline at
    all: Factory for parts, Factory for merits, VP, repeat, forever.  That cast
    is sized and maintained by ``BotManagerAI``; see ``BotCogHQ``.

Every name this module exported before ``BotCogHQ`` existed is still exported,
so nothing that imports it has to change.
"""

from toontown.bots import BotBosses
from toontown.bots import BotCogHQ
from toontown.bots import BotFacilities
from toontown.bots import BotQuests
from toontown.toonbase import ToontownGlobals


DEPT = 's'

FACTORY = BotCogHQ.FACTORY
MERITS = BotCogHQ.MERITS
VP = BotCogHQ.BOSS
DONE = BotCogHQ.DONE

# Re-exported so a caller reading an arc spec never has to reach past this
# module into BotBosses for the two values the specs are built from.
COG_BOSS = BotBosses.COG_BOSS
SELLBOT_VP = BotBosses.SELLBOT_VP
SELLBOT_FACTORY = BotFacilities.SELLBOT_FACTORY

# The playground the arc belongs to.  Sellbot HQ is reached from its streets,
# which is exactly why the arc is Daisy Gardens' and not another hood's.
ARC_HOOD = ToontownGlobals.DaisyGardens

# How much of the Daisy Gardens task line must be finished before a travelling
# bot turns its attention to the Factory.  "Getting close to the end" -- the
# storyline is still what it goes back to, so this is a late-line diversion,
# not a replacement for the tasks.
ARC_TASK_THRESHOLD = 0.70


def sellbotDeptIndex():
    return BotCogHQ.deptIndex(DEPT)


def suitComplete(toon):
    """Whether this Toon owns every part of the Sellbot disguise."""
    return BotCogHQ.suitComplete(toon, DEPT)


def partsRemaining(toon):
    """How many more Foreman victories the disguise still needs."""
    return BotCogHQ.partsRemaining(toon, DEPT)


def meritsRemaining(toon):
    """Merits still owed on the current Sellbot promotion (0 when paid)."""
    return BotCogHQ.meritsRemaining(toon, DEPT)


def stageFor(toon, vpRuns=0, vpRunTarget=0):
    """Which stage of the arc this Toon is in right now.

    ``vpRunTarget`` of 0 means "never finish", which is what a Sellbot HQ crew
    member wants.  A travelling bot passes its configured number of VP runs and
    gets ``DONE`` back once it has done them.
    """
    return BotCogHQ.stageFor(toon, DEPT, bossRuns=vpRuns,
                             bossRunTarget=vpRunTarget)


def factorySpec(toon, objective=None):
    """A Factory run for a Toon at any point in the disguise/merit grind."""
    return BotCogHQ.facilitySpec(toon, DEPT, objective=objective)


def vpSpec(toon):
    """A VP run, or None when this Toon would be turned away at the door."""
    return BotCogHQ.bossSpec(toon, DEPT)


def arcSpec(toon, vpRuns=0, vpRunTarget=0, objective=None):
    """The next Sellbot HQ run for this Toon, or None when the arc is over."""
    return BotCogHQ.arcSpec(toon, DEPT, bossRuns=vpRuns,
                            bossRunTarget=vpRunTarget, objective=objective)


def taskLineReady(toon, threshold=ARC_TASK_THRESHOLD):
    """Whether a travelling Daisy Gardens bot is far enough through its tasks.

    Reads the *real* tier reward progress, so this tracks the storyline the
    player would see rather than a wall-clock timer.  An unknown tier reports
    no progress and therefore never triggers the arc by accident.
    """
    done, total = BotQuests.tierRewardProgress(toon)
    if not total:
        return False
    return (done / float(total)) >= threshold


def describe(toon, vpRuns=0, vpRunTarget=0):
    """Short human-readable arc position, for the bot log."""
    return BotCogHQ.describe(toon, DEPT, bossRuns=vpRuns,
                             bossRunTarget=vpRunTarget)
