"""Real tunnel transitions for AI-driven Toons.

A player never blinks between a playground and a street: they run into the
tunnel mouth, the client plays a scripted walk-in, and a moment later they walk
back out of the matching tunnel on the far side.  Both halves of that are
ordinary distributed fields -- ``setTunnelOut`` and ``setTunnelIn`` -- which
every client in the zone already knows how to play for a *remote* Toon
(``DistributedToon.handleTunnelOut`` / ``handleTunnelIn``).  Bots used to skip
all of it and simply change location, which is why they appeared to vanish from
the playground and pop into existence on the street.

Nothing here is bot-specific choreography: the AI sends the same two fields a
player's client sends, with the same arguments, computed in the same
``tunnel_origin`` frame.  The movie itself runs on the watching clients.

Geometry note: in tunnel_origin space +Y points *out* of the tunnel.  The
client's emergence movie finishes at y=+5 and its entry movie runs inward to a
pivot at y=-6, which is where the durations below come from.
"""

import math

from direct.distributed.ClockDelta import globalClockDelta

from otp.otpbase import OTPGlobals


# Mirrors DistributedToon: tunnelPivotPos = [-14, -6, 0], pivotAngle = 135,
# and the emergence movie's endY.  Durations must match what the clients
# actually play, because the AI holds the Toon still for exactly this long.
PIVOT_Y = -6.0
PIVOT_DURATION = 2.0
TUNNEL_IN_LEAD = 0.8
TUNNEL_IN_END_Y = 5.0

# The client scales the entry X by 0.95 and the exit X by 0.8 so a Toon drifts
# toward the middle of the tunnel rather than scraping a wall.
TUNNEL_OUT_X_SCALE = 0.95
TUNNEL_IN_X_SCALE = 0.8

# A little slack so the AI never repossesses the Toon a frame before a client
# finishes its interval.
MOVIE_MARGIN = 0.25


def worldToTunnel(origin, x, y):
    """(x, y) expressed in the tunnel's own frame."""
    ox, oy, _oz, oh = origin
    dx = x - ox
    dy = y - oy
    angle = math.radians(oh)
    cos = math.cos(angle)
    sin = math.sin(angle)
    return (dx * cos + dy * sin, -dx * sin + dy * cos)


def tunnelToWorld(origin, localX, localY):
    """A point in the tunnel's frame, back in world coordinates."""
    ox, oy, oz, oh = origin
    angle = math.radians(oh)
    cos = math.cos(angle)
    sin = math.sin(angle)
    return (ox + localX * cos - localY * sin,
            oy + localX * sin + localY * cos,
            oz)


def tunnelOutDuration(startY):
    """How long the run-into-the-tunnel movie takes on a client."""
    straight = abs(startY - PIVOT_Y) / OTPGlobals.ToonForwardSpeed
    return straight + PIVOT_DURATION


def tunnelInDuration():
    """How long the emerge-from-the-tunnel movie takes on a client."""
    straight = abs(TUNNEL_IN_END_Y - PIVOT_Y) / OTPGlobals.ToonForwardSpeed
    return TUNNEL_IN_LEAD + PIVOT_DURATION + straight


def sendTunnelOut(toon, origin):
    """Play this Toon's walk into ``origin``; returns (duration, entryX).

    ``entryX`` is the lane the Toon went in on, which the far side reuses so a
    Toon that entered on the left comes out on the left.
    """
    pos = toon.getPos()
    localX, localY = worldToTunnel(origin, pos[0], pos[1])
    startX = localX * TUNNEL_OUT_X_SCALE
    timestamp = globalClockDelta.getFrameNetworkTime()
    toon.sendUpdate('setTunnelOut', [timestamp, startX, localY,
                                     origin[0], origin[1], origin[2],
                                     origin[3]])
    return tunnelOutDuration(localY), localX


def sendTunnelIn(toon, origin, entryX=0.0):
    """Play this Toon's emergence from ``origin``; returns (duration, endPos).

    The caller must leave the Toon standing at ``endPos`` for the duration: the
    watching clients stop smoothing and drive the transform themselves, so any
    AI-side movement during the movie is thrown away and then snapped back.
    """
    endX = entryX * TUNNEL_IN_X_SCALE
    timestamp = globalClockDelta.getFrameNetworkTime()
    toon.sendUpdate('setTunnelIn', [timestamp, endX,
                                    origin[0], origin[1], origin[2],
                                    origin[3]])
    endPos = tunnelToWorld(origin, endX, TUNNEL_IN_END_Y)
    return tunnelInDuration(), endPos


def facingInto(origin):
    """Heading that points a Toon at the tunnel mouth."""
    # +Y is out of the tunnel, so a Toon walking in faces the reverse.
    return origin[3] + 180.0


def facingOutOf(origin):
    """Heading a Toon has when it walks out of the tunnel."""
    return origin[3]


def approachPos(origin, distance=9.0):
    """A standing spot just outside the mouth, in world coordinates."""
    return tunnelToWorld(origin, 0.0, distance)
