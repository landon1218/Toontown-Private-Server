"""Solid, correctly-placed street Cogs for the AI-side collision worlds.

Two separate problems are solved here, and the first is the reason the second
was never noticed.

**Cogs had no AI-side position at all.**  ``DistributedSuitAI`` inherits from
``DistributedNodeAI``, so it *is* a NodePath and ``suit.getPos()`` answers
without raising -- but nothing on the AI ever moves that node.  A walking Cog's
real position lives only in its ``legList``; ``moveToNextLeg`` updates
``currentLeg`` and ``zoneId`` and never touches the transform.  Every Cog on
every street therefore reported ``(0, 0, 0)``, which silently defeated every
consumer: the bots' Cog avoidance, their push-out backstop, and the
"walked into a Cog" battle trigger all measured distance to the street origin.
``suitWorldPos`` evaluates the leg list the same way the client does in
``DistributedSuit.setPathPosition``.

**Cogs were not solid.**  On the client a Cog carries a ``CollisionTube`` on
``WallBitmask`` (``DistributedSuitBase.enableBattleDetect``); that is what stops
a player running through one.  The AI had no equivalent, so bots passed clean
through Cogs no matter how good the steering was.  ``SuitObstacleField`` mirrors
the client: one proxy CollisionNode per walking Cog, in the branch collision
scene, on the same bitmask the bots' wall pusher already collides against.

The proxy is deliberately *not* the Cog's own NodePath.  Reparenting a live
DistributedObject into a bot collision render would drag in
``DistributedNodeAI.setLocation``/gridParent behaviour and put a networked
object's transform under this module's control for no benefit.
"""

from panda3d.core import BitMask32, CollisionNode, CollisionTube, NodePath
from panda3d.toontown import SuitLeg

from otp.otpbase import OTPGlobals


# Leg types during which a Cog is visible and solid to a Toon.  This mirrors the
# client exactly: DistributedSuit enables battle detect (which is what carries
# WallBitmask) in fromSky, walkToStreet, walkFromStreet, bellicose, and toSky,
# and disables it while the Cog is inside a building or off.
SOLID_LEG_TYPES = frozenset((
    SuitLeg.TWalk,
    SuitLeg.TWalkToStreet,
    SuitLeg.TWalkFromStreet,
    SuitLeg.TFromSky,
    SuitLeg.TToSky,
))

# Matches the Cog collision tube built by Avatar.setupCollisions: a capsule of
# the avatar's radius standing on the ground.  Suit radius is 1.8 on the client
# for every body type; height varies but only the radius affects a Toon walking
# into one, because both colliders are vertical capsules/spheres.
SUIT_COLLIDER_RADIUS = 1.8
SUIT_COLLIDER_HEIGHT = 5.0


def suitWorldPos(suit):
    """Where ``suit`` actually is this instant, or None if it is not walking.

    The AI never stores this.  It is recomputed from the leg list, which is the
    same authoritative source the client interpolates against, so the answer
    agrees with what players see to within the usual clock skew.
    """
    legList = getattr(suit, 'legList', None)
    if legList is None:
        return None
    # pathState 1 means "walking a path".  Anything else (in a building, in a
    # battle, being removed) has no meaningful position along the legs.
    if getattr(suit, 'pathState', 0) != 1:
        return None
    try:
        elapsed = globalClock.getFrameTime() - suit.pathStartTime
        # currentLeg only advances when moveToNextLeg fires, which can be many
        # frames apart; resolving the index by time keeps the proxy smooth
        # across a leg boundary instead of freezing on the old leg's end point.
        index = legList.getLegIndexAtTime(elapsed, suit.currentLeg)
        leg = legList.getLeg(index)
        if leg.getType() not in SOLID_LEG_TYPES:
            return None
        pos = leg.getPosAtTime(elapsed - leg.getStartTime())
    except Exception:
        return None
    return (pos[0], pos[1], pos[2])


class SuitObstacleField:
    """Keeps a solid collision proxy on every walking Cog of one street branch.

    One field belongs to one BotCollisionWorld and shares its scene graph, so
    every bot walking the street collides with the same proxies.  Updates are
    driven from the world's traversal task rather than a task of their own:
    the proxies must be at this frame's positions *before* the wall traversal
    runs, or bots resolve against where the Cogs were last frame.
    """

    def __init__(self, air, branchZone, worldRoot, log):
        self.air = air
        self.branchZone = branchZone
        self.worldRoot = worldRoot
        self.log = log
        # doId -> NodePath of the proxy collision node.
        self.proxies = {}

    def __planner(self):
        return self.air.suitPlanners.get(self.branchZone)

    def __makeProxy(self, suit):
        solid = CollisionTube(0.0, 0.0, SUIT_COLLIDER_RADIUS,
                              0.0, 0.0, SUIT_COLLIDER_HEIGHT,
                              SUIT_COLLIDER_RADIUS)
        node = CollisionNode('botSuitObstacle-%s' % suit.doId)
        node.addSolid(solid)
        # Into-only, exactly like the Cog's client-side tube.  A Cog must stop a
        # Toon; it must never itself be pushed by one, and it never traverses.
        node.setFromCollideMask(BitMask32.allOff())
        node.setIntoCollideMask(OTPGlobals.WallBitmask)
        return self.worldRoot.attachNewNode(node)

    def update(self):
        """Move every proxy onto its Cog; create and retire proxies as needed."""
        planner = self.__planner()
        if planner is None:
            if self.proxies:
                self.clear()
            return

        live = set()
        for suit in list(getattr(planner, 'suitList', ())):
            if suit is None:
                continue
            try:
                if suit.isDeleted() or suit.getHP() <= 0:
                    continue
                doId = suit.doId
            except Exception:
                continue
            pos = suitWorldPos(suit)
            if pos is None:
                # Inside a building, in a battle, or otherwise not on the
                # street.  A Cog fighting at a battle cell must not leave a
                # solid ghost standing in the road.
                continue
            proxy = self.proxies.get(doId)
            if proxy is None:
                proxy = self.__makeProxy(suit)
                self.proxies[doId] = proxy
            proxy.setPos(pos[0], pos[1], pos[2])
            live.add(doId)

        if len(live) != len(self.proxies):
            for doId in [k for k in self.proxies if k not in live]:
                self.proxies.pop(doId).removeNode()

    def clear(self):
        for proxy in self.proxies.values():
            proxy.removeNode()
        self.proxies = {}

    def destroy(self):
        self.clear()
        self.air = None
        self.worldRoot = None
        self.log = None
