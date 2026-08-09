"""AI-side use of Toontown's ordinary friends-list teleport handshake.

A bot has no client, so it cannot run the client half of a teleport.  What it
*can* do is speak the same protocol on the wire, which is what this module
does -- players see exactly what they would see from a real friend.

The handshake, from the bot's side:

1. Bot sends ``teleportQuery(botId)`` to the player's object.  ``teleportQuery``
   is an ownrecv field, so this lands on the player's client, which runs the
   real ``DistributedPlayer.teleportQuery`` logic: friend lookup, ignore list,
   party privacy, ghost mode, and ``__teleportAvailable``.
2. That client answers ``teleportResponse(playerId, available, shardId, hoodId,
   zoneId)`` addressed to the bot.  ``etc/toon.dc`` gives that field ``airecv``
   so the district AI receives the copy on the bot's object.
3. ``available == 1`` carries the player's real hood/zone and the bot travels
   there.  ``available == 0`` is an authoritative refusal -- notably what a
   Toon inside a Cog building, a Cog HQ, or a boss battle answers, because
   those Places call ``setTeleportAvailable(0)`` and ignore the query event.
   ``available == 2`` means the bot is on that player's ignore list.

This is why the bot does not try to infer reachability from zone ids: the
client is the authority on whether it can be teleported to, and it already
tells us.  A missing reply is handled as a timeout by the caller.

The travel itself is the animation pair a real toon plays (``TeleportOut`` /
``TeleportIn`` anim states) around a ``b_setLocation`` change.
"""

import random

from otp.otpbase import OTPGlobals

# Response codes carried by teleportResponse's ``available`` field.
UNAVAILABLE = 0
AVAILABLE = 1
IGNORED = 2

# The client's teleport tracks (Toon.getTeleportOutTrack / getTeleportInTrack).
# Out is an explicit 3.4s track; in is a ~0.6s hole plus a jump.  The bot holds
# each anim state for its real length so observers never see it slide away
# mid-teleport or pop in before the hole opens.
TELEPORT_OUT_SECONDS = 3.4
TELEPORT_IN_SECONDS = 2.0

# How long to wait for a client to answer teleportQuery before giving up.
QUERY_TIMEOUT_SECONDS = 8.0


def sendTeleportQuery(botToon, playerId):
    """Ask ``playerId``'s client whether this bot may teleport to it."""
    player = botToon.air.doId2do.get(playerId)
    if player is None or player.isDeleted():
        return False
    try:
        # Mirrors FriendHandle.d_teleportQuery: a field update addressed to the
        # target avatar, carrying the requester's id.
        player.sendUpdate('teleportQuery', [botToon.doId])
    except Exception:
        return False
    return True


def sendTeleportGreeting(botToon, playerId):
    """Broadcast the "<name> is here!" greeting a real teleport ends with."""
    try:
        botToon.sendUpdate('teleportGreeting', [playerId])
    except Exception:
        pass


def beginTeleportOut(toon):
    """Play the outbound teleport animation in the bot's current zone."""
    try:
        toon.b_setAnimState('TeleportOut', 1.0)
    except Exception:
        pass


def finishTeleportIn(toon):
    """Play the arrival animation once the bot is in the destination zone."""
    try:
        toon.b_setAnimState('TeleportIn', 1.0)
    except Exception:
        pass


def arriveAt(toon, zoneId, pos, heading=None):
    """Move ``toon`` into ``zoneId`` at ``pos`` the way a teleport arrival does.

    Location changes before the arrival animation so the clients that will
    watch the animation are the ones already subscribed to the new zone.
    """
    if heading is None:
        heading = random.uniform(-180.0, 180.0)
    toon.setPosHpr(pos[0], pos[1], pos[2], heading, 0.0, 0.0)
    toon.b_setLocation(toon.parentId, zoneId)
    toon.b_setParent(OTPGlobals.SPRender)
    try:
        toon.b_clearSmoothing()
        toon.sendCurrentPosition()
    except Exception:
        pass
    finishTeleportIn(toon)


def describeRefusal(available):
    """Short reason string for a non-AVAILABLE response, for logging."""
    if available == IGNORED:
        return 'bot is on that player\'s ignore list'
    if available == UNAVAILABLE:
        return 'player is somewhere teleport is disabled (building/boss/party)'
    return 'unknown response code %s' % (available,)
