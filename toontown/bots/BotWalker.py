"""AI-side, input-driven toon walking physics.

Each walker registers its wall and floor colliders with separate traversers
owned by the caller.  The caller steps every walker, traverses walls, and then
traverses floors, matching the ordering used by a real toon.
"""

import math

from panda3d.core import BitMask32
from panda3d.core import CollisionHandlerGravity
from panda3d.core import CollisionHandlerPusher
from panda3d.core import CollisionNode
from panda3d.core import CollisionRay
from panda3d.core import CollisionSphere
from panda3d.core import CollisionTraverser
from panda3d.core import Mat3
from panda3d.core import Point3
from panda3d.core import Vec3

from direct.controls.ControlManager import CollisionHandlerRayStart
from otp.otpbase import OTPGlobals


class BotWalker:
    """Move an AI toon from explicit forward/reverse/left/right inputs."""

    AvatarRadius = 1.4
    FloorReach = 4.0
    Gravity = 64.348

    # Longest translation allowed in a single step, in feet.  The caller
    # traverses once per AI frame, so one step is one collision resolution: a
    # step longer than the wall sphere can carry the sphere clean past a thin
    # DNA wall, and the pusher then resolves the overlap out the far side --
    # the bot walks through the wall.  A district running its normal 0.04s
    # ai-sleep covers 0.8ft per frame at full toon speed, so this cap is
    # inactive at a healthy frame rate and only bites when the district hitches
    # (many bots, a busy battle, a zone loading its DNA).  A hitching bot then
    # walks slower for that frame instead of teleporting through geometry.
    # A healthy 0.04s AI frame moves a full-stamina sprinting Toon about
    # 1.12 feet. Keep that legitimate step intact while still clipping
    # large hitch frames before they can tunnel through thin DNA walls.
    MaxStepDistance = 1.25

    def __init__(self, avatar, wallTraverser, floorTraverser, worldRoot):
        self.avatar = avatar
        self.wallTrav = wallTraverser
        self.floorTrav = floorTraverser
        self.worldRoot = worldRoot
        self.destroyed = False

        self.forward = False
        self.reverse = False
        self.turnLeft = False
        self.turnRight = False
        self.speedScale = 1.0
        self.turnScale = 1.0

        self.speed = 0.0
        self.rotationSpeed = 0.0
        self.velocity = Vec3.zero()
        self.moving = False

        # Jump state.  A jumping Toon is detached from the floor handler for
        # the length of its arc; see beginJump.
        self.jumping = False
        self.jumpVelocity = 0.0
        self.jumpBaseZ = 0.0
        self.jumpElapsed = 0.0
        self.floorRegistered = False

        # Join the collision scene before anything reads a position from it.
        self.previousParent = None
        self.__adoptIntoWorld()

        # These values describe the displacement observed since the preceding
        # step, after the caller's collision traversal, and are useful for
        # detecting a bot that is pushing against a wall.
        self.lastPosition = Point3(self.avatar.getPos(self.worldRoot))
        self.lastDisplacement = Vec3.zero()
        self.actualPlanarSpeed = 0.0
        self.lastStepDt = 0.0

        suffix = getattr(self.avatar, 'doId', id(self.avatar))
        self.__setupWallCollider(suffix)
        self.__setupFloorCollider(suffix)

        self.wallTrav.addCollider(self.wallCollider, self.wallHandler)
        self.floorTrav.addCollider(self.floorCollider, self.floorHandler)
        self.floorRegistered = True

    def __adoptIntoWorld(self):
        """Move the avatar under the collision root, remembering where it was.

        Panda only resolves a collision when the moving collider and the
        geometry it hits share one scene graph.  An avatar left under its own
        ``render-<parent>-<zone>`` while the scene hangs from another root
        collides with nothing at all -- and the failure is silent rather than
        loud, because CollisionHandlerGravity in legacy mode still answers
        isOnGround() truthfully-looking while never reporting contact, so the
        bot walks through walls and floors believing it is stood on them.

        Every zone render is created at the origin, so a plain reparentTo keeps
        the avatar's local coordinates -- and therefore both its world position
        and the position broadcast to clients -- exactly as they were.
        """
        parent = self.avatar.getParent()
        if not parent.isEmpty() and parent == self.worldRoot:
            return
        self.previousParent = None if parent.isEmpty() else parent
        self.avatar.reparentTo(self.worldRoot)

    def __restorePreviousParent(self):
        """Put the avatar back under the render it came from."""
        if self.previousParent is None:
            return
        try:
            if not self.previousParent.isEmpty() and self.avatar is not None:
                self.avatar.reparentTo(self.previousParent)
        except Exception:
            pass
        self.previousParent = None

    def __setupWallCollider(self, suffix):
        solid = CollisionSphere(0.0, 0.0, self.AvatarRadius,
                                self.AvatarRadius)
        node = CollisionNode('botWall-%s' % suffix)
        node.addSolid(solid)
        node.setFromCollideMask(OTPGlobals.WallBitmask)
        node.setIntoCollideMask(BitMask32.allOff())
        self.wallCollider = self.avatar.attachNewNode(node)

        self.wallHandler = CollisionHandlerPusher()
        self.wallHandler.addCollider(self.wallCollider, self.avatar)

    def __setupFloorCollider(self, suffix):
        solid = CollisionRay(0.0, 0.0, CollisionHandlerRayStart,
                             0.0, 0.0, -1.0)
        node = CollisionNode('botFloor-%s' % suffix)
        node.addSolid(solid)
        node.setFromCollideMask(OTPGlobals.FloorBitmask)
        node.setIntoCollideMask(BitMask32.allOff())
        self.floorCollider = self.avatar.attachNewNode(node)

        self.floorHandler = CollisionHandlerGravity()
        self.floorHandler.setLegacyMode(True)
        self.floorHandler.setGravity(self.Gravity)
        self.floorHandler.setOffset(OTPGlobals.FloorOffset)
        self.floorHandler.setReach(self.FloorReach)
        self.floorHandler.addCollider(self.floorCollider, self.avatar)

    # Real Toon jump physics, so a bot's hop covers the same height and hang
    # time a player's does: apex 24^2/(2*64.348) ~ 4.5ft after ~0.37s, back
    # down 0.37s later.
    JumpForce = OTPGlobals.ToonJumpForce
    # Hard stop for an arc that never lands (geometry removed underneath a bot
    # mid-jump).  Roughly three times the real airtime.
    MaxJumpSeconds = 2.25

    @property
    def onGround(self):
        """Whether the most recent collision pass found supporting ground."""
        if self.destroyed or self.jumping:
            return False
        return self.floorHandler.isOnGround()

    @property
    def airborne(self):
        """Whether the most recent collision pass found no supporting ground."""
        return not self.destroyed and not self.onGround

    def beginJump(self, force=None):
        """Leave the ground on a ballistic arc, the way a player's jump does.

        The floor collider is unregistered for the duration.  This handler runs
        in legacy mode, which snaps the avatar down onto the floor on every
        traversal -- so a Toon that stayed registered could not rise at all,
        and the jump would be an animation played by a Toon glued to the
        ground, which reads worse than never jumping.

        Horizontal motion is untouched: ``step`` keeps driving the walk inputs
        and the wall pusher keeps resolving, so a running jump carries forward
        and still cannot cross a wall.
        """
        if self.destroyed or self.jumping or not self.onGround:
            return False
        if self.floorRegistered:
            self.floorTrav.removeCollider(self.floorCollider)
            self.floorRegistered = False
        self.jumping = True
        self.jumpVelocity = float(self.JumpForce if force is None else force)
        self.jumpBaseZ = self.avatar.getZ()
        self.jumpElapsed = 0.0
        return True

    def __stepJump(self, dt):
        """Integrate one frame of the arc; land when it returns to its start."""
        self.jumpElapsed += dt
        self.jumpVelocity -= self.Gravity * dt
        newZ = self.avatar.getZ() + self.jumpVelocity * dt
        landed = (self.jumpVelocity < 0.0 and newZ <= self.jumpBaseZ)
        if landed or self.jumpElapsed >= self.MaxJumpSeconds:
            # Land at the height the jump started from.  Re-registering the
            # floor collider lets the very next traversal settle the Toon onto
            # whatever ground it actually came down on, which is how a jump up
            # or down a gentle slope resolves itself without special cases.
            self.avatar.setZ(self.jumpBaseZ)
            self.endJump()
            return
        self.avatar.setZ(newZ)

    def endJump(self):
        """Return to floor-handler control, wherever the Toon currently is."""
        if not self.jumping:
            return
        self.jumping = False
        self.jumpVelocity = 0.0
        self.jumpElapsed = 0.0
        if not self.destroyed and not self.floorRegistered:
            self.floorTrav.addCollider(self.floorCollider, self.floorHandler)
            self.floorRegistered = True

    @property
    def contactNormal(self):
        """Return the most recently reported floor contact normal."""
        if self.destroyed or not self.floorHandler.hasContact():
            return Vec3.up()
        return Vec3(self.floorHandler.getContactNormal())

    def setInputs(self, forward=False, reverse=False,
                  turnLeft=False, turnRight=False, speedScale=1.0,
                  turnScale=1.0):
        """Set player-style inputs plus an analog-looking speed variation.

        Real Toon controls are digital, but remote players seldom trace every
        route at exactly the same speed and heading.  The scales let BotBrain
        produce strolling, running, and proportional turns while this class
        still owns the same four directional inputs and collision physics.
        """
        self.__requireAlive()
        self.forward = bool(forward)
        self.reverse = bool(reverse)
        self.turnLeft = bool(turnLeft)
        self.turnRight = bool(turnRight)
        sprintLimit = OTPGlobals.ToonSprintSpeedMultiplier * 1.05
        self.speedScale = max(0.0, min(float(speedScale), sprintLimit))
        self.turnScale = max(0.0, min(float(turnScale), 1.1))

    def step(self, dt):
        """Advance input kinematics by ``dt``; the caller traverses afterward."""
        self.__requireAlive()
        dt = float(dt)
        self.__measureLastStep()

        if self.forward:
            self.speed = OTPGlobals.ToonForwardSpeed * self.speedScale
        elif self.reverse:
            self.speed = -OTPGlobals.ToonReverseSpeed * self.speedScale
        else:
            self.speed = 0.0

        if self.turnLeft:
            self.rotationSpeed = OTPGlobals.ToonRotateSpeed * self.turnScale
        elif self.turnRight:
            self.rotationSpeed = -OTPGlobals.ToonRotateSpeed * self.turnScale
        else:
            self.rotationSpeed = 0.0

        self.moving = bool(self.speed or self.rotationSpeed)
        oldHeading = self.avatar.getH()

        if self.speed:
            forward = self.__getFloorForward()
            rotation = Mat3.rotateMatNormaxis(oldHeading, Vec3.up())
            self.velocity = rotation.xform(forward * self.speed)
            displacement = self.velocity * dt
            displacement = self.__capDisplacement(displacement)
            self.avatar.setFluidPos(Point3(self.avatar.getPos() + displacement))
        else:
            self.velocity = Vec3.zero()

        if self.rotationSpeed:
            self.avatar.setH(oldHeading + self.rotationSpeed * dt)
        if self.jumping:
            self.__stepJump(dt)
        self.lastStepDt = dt

    def __capDisplacement(self, displacement):
        """Shorten a step that would outrun this frame's collision pass."""
        lengthSquared = displacement.lengthSquared()
        if lengthSquared <= self.MaxStepDistance * self.MaxStepDistance:
            return displacement
        return displacement * (self.MaxStepDistance / math.sqrt(lengthSquared))

    def __getFloorForward(self):
        if not self.floorHandler.isOnGround():
            return Vec3.forward()

        contact = self.floorHandler.getContactNormal()
        forward = contact.cross(Vec3.right())
        if forward.lengthSquared() == 0.0:
            return Vec3.forward()
        forward.normalize()
        return forward

    def __measureLastStep(self):
        position = Point3(self.avatar.getPos(self.worldRoot))
        self.lastDisplacement = Vec3(position - self.lastPosition)
        self.lastPosition = position
        if self.lastStepDt:
            planarDistance = math.hypot(self.lastDisplacement[0],
                                        self.lastDisplacement[1])
            self.actualPlanarSpeed = planarDistance / abs(self.lastStepDt)
        else:
            self.actualPlanarSpeed = 0.0

    def placeOnFloor(self):
        """Run one isolated collision pass to ground and unstick the avatar."""
        self.__requireAlive()
        # Grounding the Toon and being mid-arc are contradictory; the caller
        # wants it on the floor, so abandon the jump rather than fight it.
        self.endJump()
        wallTrav = CollisionTraverser('botPlaceWall-%s' % id(self))
        wallTrav.setRespectPrevTransform(False)
        wallTrav.addCollider(self.wallCollider, self.wallHandler)
        wallTrav.traverse(self.worldRoot)

        floorTrav = CollisionTraverser('botPlaceFloor-%s' % id(self))
        floorTrav.setRespectPrevTransform(False)
        floorTrav.addCollider(self.floorCollider, self.floorHandler)
        floorTrav.traverse(self.worldRoot)
        hasContact = self.floorHandler.hasContact()
        if hasContact:
            self.avatar.setZ(self.avatar.getZ() -
                             self.floorHandler.getAirborneHeight())
            # Let CollisionHandlerGravity observe the corrected contact once
            # more so the first movement frame can use the real slope normal.
            floorTrav.traverse(self.worldRoot)

        self.lastPosition = Point3(self.avatar.getPos(self.worldRoot))
        self.lastDisplacement = Vec3.zero()
        self.actualPlanarSpeed = 0.0
        self.lastStepDt = 0.0
        return hasContact

    def destroy(self):
        """Unregister collision state and release scene-graph references."""
        if self.destroyed:
            return
        # A bot torn down mid-jump has no floor collider registered; clear the
        # flag before destroying so the unregister below stays balanced.  Drop
        # the avatar back to the height it launched from as well, so a walker
        # rebuilt for a new zone does not start from a point in mid-air.
        if self.jumping:
            self.avatar.setZ(self.jumpBaseZ)
            self.jumping = False
        self.destroyed = True

        self.wallTrav.removeCollider(self.wallCollider)
        if self.floorRegistered:
            self.floorTrav.removeCollider(self.floorCollider)
            self.floorRegistered = False
        self.wallHandler.removeCollider(self.wallCollider)
        self.floorHandler.removeCollider(self.floorCollider)
        self.wallCollider.removeNode()
        self.floorCollider.removeNode()
        self.__restorePreviousParent()

        self.velocity = Vec3.zero()
        self.moving = False
        self.avatar = None
        self.wallTrav = None
        self.floorTrav = None
        self.worldRoot = None

    def __requireAlive(self):
        if self.destroyed:
            raise RuntimeError('BotWalker has been destroyed')
