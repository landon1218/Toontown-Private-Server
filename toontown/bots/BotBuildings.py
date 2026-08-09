"""Cog building support for the Toon Bot service.

A Cog building is a chain of server FSMs that advance only when *every* toon
inside answers:

    exterior elevator  -> fills, closes, creates the interior
    WaitForAllToonsInside -> each toon sends setAvatarJoined   (NO timeout!)
    Elevator              -> each toon sends elevatorDone      (has a timeout)
    Battle                -> the floor battle
    ReservesJoining       -> each toon sends reserveJoinDone   (has a timeout)
    BattleDone -> Resting -> each toon boards the interior elevator
                             (whoever is not seated is dropped from the run)
             ... or Reward -> each victor sends setVictorReady (NO timeout!)

Bots have no client to send any of those.  Left alone they would not merely
fail to participate -- they would **stall the building for the real players
inside it**, because the two states marked above have no server-side timer to
fall back on.  So these acknowledgements are not a nicety; they are required
for correctness the moment a bot can board an elevator at all.

This module owns the bot-side half: finding which toons in a building are
bots, scheduling their answers on a short human-looking delay, moving them
into the interior zone (a real client relocates itself; a bot cannot), and
seating them on the between-floors elevator.  The response bookkeeping itself
lives on DistributedSuitInteriorAI.ackBotResponses, which owns that state.
"""

import random

from direct.task import Task

from otp.otpbase import OTPGlobals

# ElevatorConstants reads the `bboard` builtin at import time, which only
# exists once AIBase is up.  Importing it lazily keeps this module loadable
# (and testable) on its own.
_ELEVATOR_POINTS = None


def _elevatorPoints():
    global _ELEVATOR_POINTS
    if _ELEVATOR_POINTS is None:
        from toontown.building.ElevatorConstants import ElevatorPoints
        _ELEVATOR_POINTS = ElevatorPoints
    return _ELEVATOR_POINTS

# Bots answer a beat after a real client would, so a human in the same
# building is never beaten to the transition by four instant replies.
ACK_DELAY = (0.4, 1.1)
# Boarding the between-floors elevator reads better with a little stagger.
BOARD_DELAY = (0.6, 1.8)


def warn(message):
    """Record a building acknowledgement problem in the captured bot log.

    An AI district's own notify output only reaches its console window, which
    is not kept.  A bot that silently fails to answer a building would leave
    no trace anywhere, so route these through the bot log instead -- that file
    survives the session and is the first place to look afterwards.
    """
    try:
        from toontown.bots import BotLog
        BotLog.getBotLog().warning('BLDG', message)
    except Exception:
        pass


def botIdsAmong(air, toonIds):
    """Return the subset of ``toonIds`` that are service bots."""
    botMgr = getattr(air, 'botManager', None)
    if botMgr is None:
        return []
    return [avId for avId in toonIds if avId and botMgr.isBot(avId)]


def aiToonIdsAmong(air, toonIds):
    """Return the subset of ``toonIds`` that are AI-controlled toons.

    This includes service bots as well as any DistributedToonAI instances
    that do not have a real account DISL id.  These toons have no client to
    send building acknowledgements, so the server must answer for them.
    """
    toonIds = toonIds or []
    result = []
    for avId in toonIds:
        if not avId:
            continue
        toon = air.doId2do.get(avId)
        if toon is None:
            continue
        if getattr(toon, 'DISLid', 0) == 0:
            result.append(avId)
    return result


def brainsFor(air, botIds):
    botMgr = getattr(air, 'botManager', None)
    if botMgr is None:
        return []
    return [brain for brain in
            (botMgr.activeBots.get(avId) for avId in botIds)
            if brain is not None]


def schedule(obj, key, callback, delay=None):
    """Run ``callback`` on ``obj`` shortly, replacing any pending call.

    The callback is skipped if the object was deleted while waiting, which is
    routine: a building can be emptied by the last real toon leaving.
    """
    if delay is None:
        delay = random.uniform(*ACK_DELAY)
    name = obj.uniqueName(key)
    taskMgr.remove(name)

    def run(task):
        try:
            if not obj.isDeleted():
                callback()
        except Exception:
            # A bot failing to answer must never take the building down with
            # it; the stock server timeouts still apply where they exist.
            import traceback
            traceback.print_exc()
            warn('acknowledgement %r raised on %s: %s' %
                 (key, getattr(obj, 'doId', '?'),
                  traceback.format_exc().strip().replace('\n', ' | ')))
        return Task.done

    taskMgr.doMethodLater(delay, run, name)


def cancel(obj, key):
    taskMgr.remove(obj.uniqueName(key))


def placeInInterior(air, botIds, zoneId, parentId=None):
    """Move bots into a building interior the way a client relocates itself.

    Real clients change their own location when their Place loads the
    interior.  Bots have no client, so without this they would stay standing
    on the street while the building believes they are inside -- their battle
    would generate in a zone they are not in.
    """
    points = _elevatorPoints()
    for index, avId in enumerate(botIds):
        toon = air.doId2do.get(avId)
        if toon is None:
            continue
        point = points[index % len(points)]
        try:
            toon.setPosHpr(point[0], point[1], point[2], 180.0, 0.0, 0.0)
            toon.b_setLocation(parentId if parentId is not None
                               else toon.parentId, zoneId)
            toon.b_setParent(OTPGlobals.SPRender)
            toon.b_clearSmoothing()
            toon.sendCurrentPosition()
        except Exception:
            pass


def notifyBrains(air, botIds, method, *args):
    """Call ``method`` on each bot's brain, ignoring individual failures."""
    for brain in brainsFor(air, botIds):
        handler = getattr(brain, method, None)
        if handler is None:
            continue
        try:
            handler(*args)
        except Exception:
            pass


def boardInteriorElevator(air, elevator, toonIds):
    """Seat every AI-controlled toon on the between-floors elevator.

    DistributedSuitInteriorAI.handleAllAboard drops any toon missing from the
    seat list, so a toon that does not board is silently ejected from the
    building part-way up.
    """
    botIds = aiToonIdsAmong(air, toonIds)
    if not botIds:
        return
    for avId in botIds:
        toon = air.doId2do.get(avId)
        if toon is None or toon.isDeleted():
            continue
        if elevator.findAvatar(avId) is not None:
            continue
        try:
            elevator.partyAvatarBoard(toon)
        except Exception:
            pass
