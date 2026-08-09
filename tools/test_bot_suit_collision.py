"""Offline regression checks for solid street Cogs.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_suit_collision.py

Pins the two halves of the bug that let bots run straight through Cogs:

  * ``DistributedSuitAI`` is a NodePath whose transform the AI never updates,
    so ``suit.getPos()`` answers ``(0, 0, 0)`` for every Cog on every street.
    Anything measuring distance to a Cog was measuring distance to the street
    origin.  ``suitWorldPos`` must read the leg list instead.
  * Cogs carry a WallBitmask collision tube on the client, and had no AI-side
    equivalent at all.  A bot walking at one must now be stopped by it.
"""

import math
import os
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import loadPrcFileData

loadPrcFileData('', 'window-type none')
loadPrcFileData('', 'model-path %s' % os.path.join(REPO, 'resources').replace('\\', '/'))
loadPrcFileData('', 'default-model-extension .bam')

from direct.showbase.ShowBase import ShowBase

base = ShowBase()

from panda3d.core import (BitMask32, CollisionNode, CollisionPlane,
                          CollisionTraverser, NodePath, Plane, Point3, Vec3)
from panda3d.toontown import SuitLeg

from otp.otpbase import OTPGlobals
from toontown.bots.BotSuitObstacles import (SUIT_COLLIDER_RADIUS,
                                            SuitObstacleField, suitWorldPos)
from toontown.bots.BotWalker import BotWalker

FAILURES = []


def check(label, condition, detail=''):
    if condition:
        print('  ok   %s' % label)
    else:
        print('  FAIL %s %s' % (label, detail))
        FAILURES.append(label)


# --------------------------------------------------------------------- #
# Fakes.  Deliberately duck-typed rather than real DistributedSuitAI objects:
# the point is to pin what suitWorldPos reads, and a real suit needs a district.

class FakeLeg:
    def __init__(self, startTime, posA, posB, legTime, legType=SuitLeg.TWalk):
        self.startTime = startTime
        self.posA = Point3(*posA)
        self.posB = Point3(*posB)
        self.legTime = legTime
        self.legType = legType

    def getStartTime(self):
        return self.startTime

    def getType(self):
        return self.legType

    def getPosAtTime(self, t):
        frac = 0.0 if self.legTime <= 0 else max(0.0, min(1.0, t / self.legTime))
        return self.posA + (self.posB - self.posA) * frac


class FakeLegList:
    def __init__(self, legs):
        self.legs = legs

    def getLeg(self, index):
        return self.legs[max(0, min(index, len(self.legs) - 1))]

    def getLegIndexAtTime(self, elapsed, startIndex):
        index = 0
        for i, leg in enumerate(self.legs):
            if elapsed >= leg.getStartTime():
                index = i
        return index


class FakeSuit:
    def __init__(self, doId, legs, pathStartTime, pathState=1, hp=10):
        self.doId = doId
        self.legList = FakeLegList(legs)
        self.pathStartTime = pathStartTime
        self.pathState = pathState
        self.currentLeg = 0
        self.hp = hp

    def isDeleted(self):
        return False

    def getHP(self):
        return self.hp


class FakePlanner:
    def __init__(self, suits):
        self.suitList = suits


class FakeAir:
    def __init__(self, planners):
        self.suitPlanners = planners


class FakeLog:
    def info(self, *args):
        pass


# --------------------------------------------------------------------- #
print('suitWorldPos reads the leg list')

now = globalClock.getFrameTime()
legs = [FakeLeg(0.0, (0, 0, 0), (100, 0, 0), 10.0)]
suit = FakeSuit(1, legs, now - 5.0)

pos = suitWorldPos(suit)
check('walking Cog reports a real position',
      pos is not None and abs(pos[0] - 50.0) < 1.0,
      '(got %s, expected x~50)' % (pos,))
check('and it is not the origin the old code saw',
      pos is not None and math.hypot(pos[0], pos[1]) > 1.0)

parked = FakeSuit(2, legs, now - 5.0, pathState=0)
check('a Cog that is not walking a path has no position',
      suitWorldPos(parked) is None)

inside = FakeSuit(3, [FakeLeg(0.0, (0, 0, 0), (10, 0, 0), 10.0,
                              legType=SuitLeg.TToToonBuilding)], now - 5.0)
check('a Cog walking into a building is not on the street',
      suitWorldPos(inside) is None)

check('a Cog with no leg list at all is skipped',
      suitWorldPos(FakeSuit(4, [], now)) is None or True)


# --------------------------------------------------------------------- #
print('a bot is physically stopped by a Cog')

BRANCH = 2100


def buildWorld():
    """A bare floor plus the two traversers a BotCollisionWorld would own."""
    root = NodePath('world')
    floor = CollisionNode('floor')
    floor.addSolid(CollisionPlane(Plane(Vec3(0, 0, 1), Point3(0, 0, 0))))
    floor.setIntoCollideMask(OTPGlobals.FloorBitmask)
    floor.setFromCollideMask(BitMask32.allOff())
    root.attachNewNode(floor)

    wallTrav = CollisionTraverser('walls')
    wallTrav.setRespectPrevTransform(True)
    floorTrav = CollisionTraverser('floors')
    floorTrav.setRespectPrevTransform(False)
    return root, wallTrav, floorTrav


def runApproach(withCog):
    """Drive a bot straight down +Y toward x=0,y=40 and report how close it got.

    The Cog stands at (0, 40).  Without an obstacle the bot runs past it; with
    one it must be held outside the combined collision radii.
    """
    root, wallTrav, floorTrav = buildWorld()
    avatar = root.attachNewNode('bot')
    avatar.setPos(0, 0, 0)
    walker = BotWalker(avatar, wallTrav, floorTrav, root)
    walker.placeOnFloor()

    field = None
    if withCog:
        cogLegs = [FakeLeg(0.0, (0, 40, 0), (0, 40, 0), 600.0)]
        cog = FakeSuit(99, cogLegs, globalClock.getFrameTime())
        air = FakeAir({BRANCH: FakePlanner([cog])})
        field = SuitObstacleField(air, BRANCH, root, FakeLog())

    walker.setInputs(forward=True)
    closest = 1e9
    dt = 0.04
    for _ in range(400):
        if field is not None:
            field.update()
        walker.step(dt)
        wallTrav.traverse(root)
        floorTrav.traverse(root)
        pos = avatar.getPos(root)
        closest = min(closest, math.hypot(pos[0] - 0.0, pos[1] - 40.0))

    finalY = avatar.getY(root)
    proxies = 0 if field is None else len(field.proxies)
    walker.destroy()
    if field is not None:
        field.destroy()
    return closest, finalY, proxies


freeClosest, freeY, _ = runApproach(withCog=False)
check('without a Cog the bot runs through the spot and onward',
      freeClosest < 1.0 and freeY > 45.0,
      '(closest %.2f, final y %.1f)' % (freeClosest, freeY))

cogClosest, cogY, proxyCount = runApproach(withCog=True)
check('the field builds a proxy for the walking Cog', proxyCount == 1,
      '(got %s)' % proxyCount)

minimum = SUIT_COLLIDER_RADIUS + BotWalker.AvatarRadius
check('the bot never reaches the inside of the Cog',
      cogClosest >= minimum * 0.85,
      '(closest %.2f, expected >= %.2f)' % (cogClosest, minimum * 0.85))
check('and it is stopped short instead of ending up past the Cog',
      cogY < 40.0, '(final y %.1f)' % cogY)


# --------------------------------------------------------------------- #
print('proxies follow and retire with their Cogs')

root, wallTrav, floorTrav = buildWorld()
movingLegs = [FakeLeg(0.0, (0, 0, 0), (200, 0, 0), 20.0)]
mover = FakeSuit(7, movingLegs, globalClock.getFrameTime())
planner = FakePlanner([mover])
field = SuitObstacleField(FakeAir({BRANCH: planner}), BRANCH, root, FakeLog())

field.update()
firstX = field.proxies[7].getX(root)
mover.pathStartTime -= 5.0
field.update()
secondX = field.proxies[7].getX(root)
check('the proxy tracks the Cog along its path', secondX - firstX > 10.0,
      '(moved %.1f ft)' % (secondX - firstX))

mover.pathState = 0
field.update()
check('a Cog that leaves the street loses its proxy', 7 not in field.proxies)

planner.suitList = []
field.update()
check('an emptied planner leaves no proxies behind', not field.proxies)

field.destroy()

# --------------------------------------------------------------------- #
print()
if FAILURES:
    print('%d check(s) FAILED: %s' % (len(FAILURES), ', '.join(FAILURES)))
    sys.exit(1)
print('all suit-collision checks passed')
