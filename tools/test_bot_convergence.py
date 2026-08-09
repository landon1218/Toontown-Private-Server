"""Offline regression checks for the bot steering law.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_convergence.py

Pins the bug that made bots look like bots: they turned in slow circles, for
minutes, and abandoned walks a couple of feet short of the destination.

The cause was the turn rate, not the pathing.  BotBrain scaled every turn by
``min(1.0, max(0.28, abs(deltaH) / 45.0))``, damping the turn *hardest* when
the heading error was smallest -- the opposite of what closing on a target
needs.  The 0.28 floor left a running Toon turning at 20-28 deg/s.  At the
Toon's real 20 ft/s that is a turning circle 40-60 units across, and over 90
while sprinting, so any target nearer than that circle could not be reached
at all: the Toon orbited it until the leg deadline expired.  The live bot log
showed the signature plainly, the same line thousands of times over --

    [NAV] Jinxmush(...) abandoned local walk "visitNpc" after 2 recovery
          attempts (1.5 units away)

-- a Toon that had walked all the way to the gag shop and then could not cross
the last five feet to the counter.

Two things fix it and both are pinned below: the turn now runs at the Toon's
own rate, and forward speed gives way to it (__convergenceSpeedLimit) so the
turning circle always fits inside the distance left to run.

The counter walk's arrival distance is pinned too.  It used to inherit
__walkerStep's 0.7 default, which is inside the walker's own 1.4-unit wall
sphere -- an arrival test no Toon could ever pass, whatever its steering.
"""

import math
import os
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import loadPrcFileData
loadPrcFileData('', 'window-type none')

import builtins
from panda3d.core import (BitMask32, ClockObject, CollisionNode,
                          CollisionPolygon, CollisionTraverser,
                          ConfigVariableBool, ConfigVariableInt,
                          ConfigVariableDouble, ConfigVariableString,
                          NodePath, PandaNode, Point3)


class _Config(object):
    def GetBool(self, name, default=False):
        return bool(ConfigVariableBool(name, default).getValue())

    def GetInt(self, name, default=0):
        return int(ConfigVariableInt(name, default).getValue())

    def GetFloat(self, name, default=0.0):
        return float(ConfigVariableDouble(name, default).getValue())

    def GetString(self, name, default=''):
        return str(ConfigVariableString(name, default).getValue())


class _SimBase(object):
    config = _Config()

    def destroy(self):
        pass


builtins.simbase = _SimBase()
builtins.base = _SimBase()
builtins.globalClock = ClockObject.getGlobalClock()
globalClock.setMode(ClockObject.MNonRealTime)

from otp.otpbase import OTPGlobals
from toontown.bots import BotBrain
from toontown.bots.BotWalker import BotWalker

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


# --------------------------------------------------------------------- #
# A flat floor and a Toon-shaped thing to walk on it.  Open ground on
# purpose: this is about whether the steering law can converge at all, so
# there must be nothing in the way to blame instead.

DT = 0.04           # the district's ai-sleep frame
GROUND = 400.0


class _TrialToon(NodePath):
    def __init__(self):
        NodePath.__init__(self, 'trialToon')
        self.doId = 'trial'


def makeWorld():
    render = NodePath('trialRender')
    node = CollisionNode('trialFloor')
    node.addSolid(CollisionPolygon(Point3(-GROUND, -GROUND, 0),
                                   Point3(GROUND, -GROUND, 0),
                                   Point3(GROUND, GROUND, 0),
                                   Point3(-GROUND, GROUND, 0)))
    node.setIntoCollideMask(OTPGlobals.FloorBitmask)
    node.setFromCollideMask(BitMask32.allOff())
    render.attachNewNode(node)
    return render


def makeBrain():
    """A brain with only the fields the steering law reads.

    Built through __new__ deliberately: BotBrain.__init__ wants a district, a
    manager, and a distributed Toon.  See the harness note in
    bot-offline-test-harness -- new __init__ attributes have to be added here
    too, and the failure mode is an AttributeError, not a wrong answer.
    """
    brain = BotBrain.BotBrain.__new__(BotBrain.BotBrain)
    brain.turnSpeedScale = 0.85
    brain.turnDeadZone = 5.0
    brain.turnInPlaceAngle = 40.0
    return brain


def legacySteering(brain, dt, deltaH, distance, speedScale):
    """The pre-fix law, kept so the pin can show it really did fail."""
    turnScale = brain.turnSpeedScale * min(1.0, max(0.28, abs(deltaH) / 45.0))
    return (abs(deltaH) <= 108.0,
            deltaH > brain.turnDeadZone,
            deltaH < -brain.turnDeadZone,
            speedScale, turnScale)


def runApproach(steering, startPos, startH, goal, arrive, seconds=25.0,
                speedScale=0.9):
    """Walk a real BotWalker at a goal; return (arrived, closest, elapsed)."""
    render = makeWorld()
    wallTrav = CollisionTraverser('trialWalls')
    wallTrav.setRespectPrevTransform(1)
    floorTrav = CollisionTraverser('trialFloors')
    floorTrav.setRespectPrevTransform(0)

    toon = _TrialToon()
    toon.reparentTo(render)
    toon.setPosHpr(startPos[0], startPos[1], 0.0, startH, 0, 0)
    walker = BotWalker(toon, wallTrav, floorTrav, render)
    brain = makeBrain()
    closest = float('inf')
    elapsed = 0.0
    try:
        walker.placeOnFloor()
        while elapsed < seconds:
            pos = toon.getPos()
            dx, dy = goal[0] - pos[0], goal[1] - pos[1]
            distance = math.hypot(dx, dy)
            closest = min(closest, distance)
            if distance <= arrive:
                return True, closest, elapsed
            desiredH = math.degrees(math.atan2(-dx, dy))
            currentH = toon.getH()
            # fitDestAngle2Src, without dragging in the client-side module.
            while desiredH - currentH > 180.0:
                desiredH -= 360.0
            while desiredH - currentH < -180.0:
                desiredH += 360.0
            deltaH = desiredH - currentH
            forward, left, right, speed, turn = steering(
                brain, DT, deltaH, distance, speedScale)
            walker.setInputs(forward=forward, turnLeft=left, turnRight=right,
                             speedScale=speed, turnScale=turn)
            walker.step(DT)
            PandaNode.resetAllPrevTransform()
            wallTrav.traverse(render)
            floorTrav.traverse(render)
            elapsed += DT
        return False, closest, elapsed
    finally:
        walker.destroy()
        toon.removeNode()
        render.removeNode()


# --------------------------------------------------------------------- #

def turningCircle(speedScale, turnScale):
    """Diameter of the circle a Toon holding these inputs would trace."""
    omega = math.radians(OTPGlobals.ToonRotateSpeed * turnScale)
    if omega <= 0.0:
        return float('inf')
    return 2.0 * (OTPGlobals.ToonForwardSpeed * speedScale) / omega


def testTurningCircle():
    print('\nThe turning circle has to fit inside the distance left')
    brain = makeBrain()
    steer = brain._BotBrain__steeringInputs

    # The exact shape of the old bug: a small heading error at close range.
    _f, _l, _r, speed, turn = legacySteering(brain, DT, 10.0, 6.0, 0.9)
    legacyCircle = turningCircle(speed, turn)
    check('the old law could not turn inside 6 units',
          legacyCircle > 6.0, 'circle %.0f units across' % legacyCircle)

    # A pursuer holding heading error theta at range d converges only while its
    # turn radius stays under d / (2 sin theta) -- so the circle it traces must
    # fit inside d / sin theta.  That, not "inside d", is the real bound: a
    # Toon eight degrees off its line has almost the whole approach in which
    # to straighten up, and should not be crawling.
    for distance in (2.0, 4.0, 6.0, 12.0, 30.0):
        for deltaH in (8.0, 20.0, 35.0):
            _f, _l, _r, speed, turn = steer(DT, deltaH, distance, 0.9)
            circle = turningCircle(speed, turn)
            allowed = distance / math.sin(math.radians(deltaH))
            check('at %.0f units and %.0f degrees off, the circle converges'
                  % (distance, deltaH), circle <= allowed + 0.001,
                  'circle %.1f, may be %.1f' % (circle, allowed))

    # And the close-range case the bug lived in is now a different animal.
    _f, _l, _r, speed, turn = steer(DT, 10.0, 6.0, 0.9)
    fixedCircle = turningCircle(speed, turn)
    check('the same approach the old law orbited now converges',
          fixedCircle <= 6.0 / math.sin(math.radians(10.0)) + 0.001,
          '%.0f units across, was %.0f' % (fixedCircle, legacyCircle))


def testSpeedGivesWayNotTheTurn():
    print('\nSpeed gives way to the turn, not the other way round')
    brain = makeBrain()
    steer = brain._BotBrain__steeringInputs

    # Long range: nothing to converge on yet, so the Toon runs.
    _f, _l, _r, speed, turn = steer(DT, 6.0, 120.0, 0.9)
    check('a distant target does not slow the Toon down', speed > 0.85,
          'speedScale %.2f' % speed)

    # The turn is never damped by a *small* error any more, which is the
    # inversion that caused the orbit.
    _f, _l, _r, _s, turnSmall = steer(0.0, 6.0, 120.0, 0.9)
    _f, _l, _r, _s, turnLarge = steer(0.0, 39.0, 120.0, 0.9)
    check('turn authority no longer collapses at small heading errors',
          abs(turnSmall - turnLarge) < 1e-6,
          '%.2f at 6 degrees, %.2f at 39' % (turnSmall, turnLarge))
    check('and it is the Toon\'s own rate', abs(turnSmall - 0.85) < 1e-6,
          'turnScale %.2f' % turnSmall)

    # Beyond the pivot band the Toon turns on the spot instead of arcing.
    forward, _l, _r, speed, _t = steer(DT, 75.0, 20.0, 0.9)
    check('a large heading error pivots instead of sweeping an arc',
          not forward and speed == 0.0, 'forward=%s speed=%.2f'
          % (forward, speed))


def testNoOvershoot():
    print('\nA correction stops on the heading instead of wobbling past it')
    brain = makeBrain()
    steer = brain._BotBrain__steeringInputs
    for dt, deltaH in ((0.04, 3.0), (0.25, 12.0), (0.5, 30.0)):
        _f, _l, _r, _s, turn = steer(dt, deltaH, 40.0, 0.9)
        swing = OTPGlobals.ToonRotateSpeed * turn * dt
        check('a %.2fs frame turns at most the %.0f degrees it owes'
              % (dt, deltaH), swing <= deltaH + 1e-6,
              'would turn %.1f degrees' % swing)


def testApproachesConverge():
    print('\nReal walker: the Toon closes on its target')
    brain = makeBrain()
    steer = brain._BotBrain__steeringInputs
    # Offsets chosen to sit inside the old turning circle -- these are the
    # approaches that used to orbit forever.
    cases = [
        ('straight in from 40 units', (0.0, -40.0), 0.0),
        ('a 30 degree entry from 12 units', (-6.0, -10.4), 0.0),
        ('a right-angle entry from 8 units', (-8.0, 0.0), 0.0),
        ('facing away, 5 units out', (0.0, -5.0), 180.0),
        ('facing away, 2.5 units out', (0.0, -2.5), 180.0),
        ('a hard turn onto a 3 unit target', (-3.0, 0.0), 90.0),
    ]
    for label, start, startH in cases:
        arrived, closest, elapsed = runApproach(
            lambda b, *a: steer(*a), start, startH, (0.0, 0.0),
            BotBrain.ARRIVE_DISTANCE)
        check(label, arrived, 'closest %.2f after %.1fs' % (closest, elapsed))


def testTheOldLawReallyOrbited():
    print('\nThe same approaches under the old law (the bug being pinned)')
    orbited = 0
    cases = [((-6.0, -10.4), 0.0), ((-8.0, 0.0), 0.0), ((0.0, -2.5), 180.0)]
    for start, startH in cases:
        arrived, closest, _e = runApproach(
            legacySteering, start, startH, (0.0, 0.0),
            BotBrain.ARRIVE_DISTANCE)
        if not arrived:
            orbited += 1
        print('     old law from %s: %s (closest %.2f)'
              % (start, 'arrived' if arrived else 'never arrived', closest))
    check('the old law failed approaches the new one completes',
          orbited > 0, '%s of %s never arrived' % (orbited, len(cases)))


def testCounterArrivalClearsTheBody():
    print('\nThe shop counter walk asks for a reachable distance')
    check('the NPC stand-off clears the walker\'s own wall sphere',
          BotBrain.NPC_ARRIVE_DISTANCE > BotWalker.AvatarRadius,
          '%.1f arrival vs %.1f body radius'
          % (BotBrain.NPC_ARRIVE_DISTANCE, BotWalker.AvatarRadius))
    # The counter spot sits 5.5 units out from the NPC, so the stand-off has
    # to leave the Toon in front of the counter rather than short of it.
    check('and still puts the Toon at the counter',
          BotBrain.NPC_ARRIVE_DISTANCE < 5.5,
          'stand-off %.1f of a 5.5 unit approach'
          % BotBrain.NPC_ARRIVE_DISTANCE)


def main():
    print('=' * 60)
    print('Bot steering convergence')
    print('=' * 60)
    testTurningCircle()
    testSpeedGivesWayNotTheTurn()
    testNoOvershoot()
    testApproachesConverge()
    testTheOldLawReallyOrbited()
    testCounterArrivalClearsTheBody()
    print('\n' + '-' * 60)
    if FAILURES:
        print('%s check(s) FAILED:' % len(FAILURES))
        for label in FAILURES:
            print('  - %s' % label)
        return 1
    print('All convergence checks passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
