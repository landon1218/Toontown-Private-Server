"""Shared rules and constants for Toon spectating.

A spectator rides along with a friend: their own Toon is put into ghost mode
(invisible, non-colliding, no walk controls), teleported to wherever the
spectated Toon is, and the camera is attached to the target.  The AI drives
the following off the target's zone changes so it survives loading screens.

Imported by both the client and the AI -- keep it free of panda/showbase
imports so the AI can read it without a graphics context.
"""

# How the AI answered a spectate request, and why a session ended.  These
# cross the wire as uint8, so only ever append.
DENY_OFFLINE = 0
DENY_NOT_FRIENDS = 1
DENY_IS_BOT = 2
DENY_SELF = 3
DENY_REFUSED = 4          # the target said no, or has requests turned off
DENY_BUSY = 5             # target is already being spectated by this Toon
DENY_SPECTATING = 6       # you cannot spectate while you are being spectated
DENY_TARGET_SPECTATING = 7  # the target is themselves spectating someone

END_STOPPED = 0           # the spectator pressed Stop
END_TARGET_LEFT = 1       # the target logged out or went away
END_KICKED = 2            # the target ended it from their side
END_SPECTATOR_LEFT = 3    # the spectator logged out

# Ghost mode value used for a spectator.  1 is the plain translucent ghost; 2
# additionally lets the Toon see other ghosts, which is what a spectator wants
# so two people watching the same Toon can see each other.
SPECTATOR_GHOST_MODE = 2

# Client setting key for "let friends ask to spectate me".
SETTING_ALLOW_REQUESTS = 'allow-spectate-requests'
SETTING_ALLOW_REQUESTS_DEFAULT = True

# A request expires if the target does not answer in this many seconds.
REQUEST_TIMEOUT = 30.0

# Cap on how many people may watch one Toon at once.  Each spectator is a real
# client following every zone change, so this is a load knob, not a game rule.
MAX_SPECTATORS_PER_TOON = 4


def isFriend(toon, otherId):
    """True when otherId is on this Toon's friends list.

    setFriendsList carries FriendEntry structs, which unpack as
    (friendId, friendCode) pairs; older rows can be bare ids, so handle both.
    """
    if toon is None or not otherId:
        return False
    for entry in getattr(toon, 'friendsList', None) or ():
        friendId = entry[0] if isinstance(entry, (tuple, list)) else entry
        if friendId == otherId:
            return True
    return False


def isSpectatableTarget(air, toon):
    """Whether this Toon may be spectated at all.

    Toon Bots are real database Toons driven by the bot service, so the only
    reliable test is asking the bot manager.  A Toon that is itself
    spectating someone is not a valid target either -- the camera would end
    up chained through a ghost.
    """
    if toon is None:
        return False
    botManager = getattr(air, 'botManager', None)
    if botManager is not None and botManager.isBot(toon.doId):
        return False
    return True


def denyReasonForRequest(air, spectator, target):
    """Validate a spectate request AI-side. Returns a DENY_* code, or None if
    the request is allowed through to the target's client."""
    if spectator is None:
        return DENY_OFFLINE
    if target is None:
        return DENY_OFFLINE
    if spectator.doId == target.doId:
        return DENY_SELF
    if not isSpectatableTarget(air, target):
        return DENY_IS_BOT
    if not isFriend(spectator, target.doId):
        return DENY_NOT_FRIENDS
    return None
