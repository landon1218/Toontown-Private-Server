"""Offline regression checks for bot play sessions, daily rhythm, and jumping.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_sessions.py

Covers:
  * BotSessions -- session/rest length distributions, the time-of-day
    population curve, and the per-Toon habits that drive both.
  * BotWalker   -- the ballistic jump arc (apex height, hang time, landing,
    and that the floor collider is handed back to the traverser afterwards).
  * The AFK slot cap in BotManagerAI, which is what stops a quiet hour from
    parking the whole cast where nobody can answer a player.
"""

import math
import os
import statistics
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import loadPrcFileData
loadPrcFileData('', 'window-type none')

import builtins
from panda3d.core import (ClockObject, ConfigVariableBool, ConfigVariableInt,
                          ConfigVariableDouble, ConfigVariableString)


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
        # ShowBase registers an atexit hook that calls base.destroy().
        pass


builtins.simbase = _SimBase()
builtins.base = _SimBase()
builtins.globalClock = ClockObject.getGlobalClock()

from toontown.bots import BotSessions


FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


# --------------------------------------------------------------------- #

def testSessionLengths():
    print('\nSession and rest lengths')
    avIds = [100000000 + i for i in range(60)]

    allSessions = []
    for avId in avIds:
        allSessions.extend(BotSessions.sessionSecondsFor(avId) / 60.0
                           for _ in range(200))
    median = statistics.median(allSessions)
    check('median session is a plausible sitting (20-90 min)',
          20.0 <= median <= 90.0, '%.0f min' % median)
    check('no session shorter than 5 minutes',
          min(allSessions) >= 5.0, 'min %.1f min' % min(allSessions))
    check('a long tail exists (some sessions over 3 hours)',
          max(allSessions) > 180.0, 'max %.0f min' % max(allSessions))

    allRests = []
    for avId in avIds:
        allRests.extend(BotSessions.restSecondsFor(avId) / 60.0
                        for _ in range(200))
    check('median rest is a real break (30 min - 4 h)',
          30.0 <= statistics.median(allRests) <= 240.0,
          '%.0f min' % statistics.median(allRests))

    # Devotion has to actually separate regulars from occasional visitors,
    # otherwise every Toon is online the same share of the day and the roster
    # has no recognisable faces in it.
    duty = {}
    for avId in avIds:
        sess = statistics.mean([BotSessions.sessionSecondsFor(avId)
                                for _ in range(400)])
        rest = statistics.mean([BotSessions.restSecondsFor(avId)
                                for _ in range(400)])
        duty[avId] = sess / (sess + rest)
    spread = max(duty.values()) - min(duty.values())
    check('regulars and casuals are meaningfully different',
          spread > 0.20, 'duty cycle spans %.0f%%-%.0f%%'
          % (min(duty.values()) * 100, max(duty.values()) * 100))


def testProfileStability():
    print('\nPer-Toon habits are stable')
    first = BotSessions.profileFor(100000042)
    second = BotSessions.profileFor(100000042)
    check('same avId gives the same profile every call',
          first == second)
    check('different avIds give different profiles',
          BotSessions.profileFor(100000042) !=
          BotSessions.profileFor(100000043))
    peaks = [BotSessions.profileFor(100000000 + i)['peakHour']
             for i in range(200)]
    check('preferred play hours cluster in the afternoon/evening',
          all(15.0 <= p <= 23.0 for p in peaks),
          '%.1f - %.1f' % (min(peaks), max(peaks)))


def testDailyRhythm():
    print('\nDaily population rhythm')
    curves = {h: BotSessions.activityCurve(h, weekend=False) for h in range(24)}
    quietest = min(curves, key=curves.get)
    busiest = max(curves, key=curves.get)
    check('quietest hour is in the small hours',
          3 <= quietest <= 6, '%02d:00' % quietest)
    check('busiest hour is in the evening',
          18 <= busiest <= 21, '%02d:00' % busiest)
    check('the curve is a real swing, not a wobble',
          curves[busiest] / curves[quietest] > 4.0,
          '%.2f vs %.2f' % (curves[busiest], curves[quietest]))

    peak = [BotSessions.targetPopulation(60, 66, hour=20, weekend=False)
            for _ in range(500)]
    night = [BotSessions.targetPopulation(60, 66, hour=4, weekend=False)
             for _ in range(500)]
    check('peak population fills the configured band',
          58 <= statistics.mean(peak) <= 66,
          'mean %.0f' % statistics.mean(peak))
    check('night population is visibly thinner',
          statistics.mean(night) < statistics.mean(peak) * 0.65,
          'mean %.0f vs %.0f' % (statistics.mean(night),
                                 statistics.mean(peak)))
    check('population never exceeds the configured maximum',
          max(peak + night) <= 66, 'max %d' % max(peak + night))
    check('the world is never dead',
          min(peak + night) >= 8, 'min %d' % min(peak + night))

    weekday = statistics.mean([BotSessions.targetPopulation(
        60, 66, hour=14, weekend=False) for _ in range(500)])
    weekend = statistics.mean([BotSessions.targetPopulation(
        60, 66, hour=14, weekend=True) for _ in range(500)])
    check('weekend afternoons are busier than weekday afternoons',
          weekend > weekday, '%.0f vs %.0f' % (weekend, weekday))

    # A tiny shard must still behave.
    tiny = [BotSessions.targetPopulation(4, 6, hour=4, weekend=False)
            for _ in range(200)]
    check('a small configured band never inflates itself',
          max(tiny) <= 6, 'max %d' % max(tiny))


def testLoginAffinity():
    print('\nLogin affinity')
    avId = 100000017
    peak = BotSessions.profileFor(avId)['peakHour']
    atPeak = BotSessions.loginAffinity(avId, peak)
    opposite = BotSessions.loginAffinity(avId, (peak + 12.0) % 24.0)
    check('a Toon is most eager at its own preferred hour',
          atPeak > opposite, '%.2f vs %.2f' % (atPeak, opposite))
    check('affinity stays a weight, never negative or over 1',
          all(0.0 <= BotSessions.loginAffinity(avId, h) <= 1.0
              for h in range(24)))
    # Hours wrap: a Toon peaking at 22:00 should still be keen at 01:00.
    lateBot = None
    for candidate in range(100000000, 100000400):
        if BotSessions.profileFor(candidate)['peakHour'] > 21.5:
            lateBot = candidate
            break
    if lateBot is not None:
        check('midnight is close to 22:00, not 22 hours away',
              BotSessions.loginAffinity(lateBot, 1.0) >
              BotSessions.loginAffinity(lateBot, 12.0),
              'peak %.1fh' % BotSessions.profileFor(lateBot)['peakHour'])


# --------------------------------------------------------------------- #

class _FakeAvatar(object):
    """Just enough NodePath surface for the walker's jump integration."""

    def __init__(self, z=0.0):
        self._z = z

    def getZ(self):
        return self._z

    def setZ(self, z):
        self._z = z


class _FakeFloorHandler(object):
    """Legacy CollisionHandlerGravity answers isOnGround; that is all we need."""

    def __init__(self, grounded=True):
        self.grounded = grounded

    def isOnGround(self):
        return self.grounded


class _FakeTraverser(object):
    def __init__(self):
        self.colliders = set()

    def addCollider(self, collider, handler):
        self.colliders.add(collider)

    def removeCollider(self, collider):
        self.colliders.discard(collider)


class _JumpHarness(object):
    """Drives BotWalker's jump maths without building a collision scene.

    The arc lives entirely in __stepJump/beginJump/endJump and touches only
    the avatar's Z plus the floor traverser registration, so it can be
    exercised directly.  Everything else about the walker (wall pushing, the
    floor ray, the fluid move) is left out on purpose -- those are covered by
    the live district, not by arithmetic.
    """

    def __init__(self, walkerClass):
        self.walker = walkerClass.__new__(walkerClass)
        self.walker.destroyed = False
        self.walker.avatar = _FakeAvatar(z=12.5)
        self.walker.floorTrav = _FakeTraverser()
        self.walker.floorCollider = object()
        self.walker.floorHandler = _FakeFloorHandler(grounded=True)
        self.walker.floorTrav.addCollider(self.walker.floorCollider,
                                          self.walker.floorHandler)
        self.walker.floorRegistered = True
        self.walker.jumping = False
        self.walker.jumpVelocity = 0.0
        self.walker.jumpBaseZ = 0.0
        self.walker.jumpElapsed = 0.0


def testJumpArc():
    print('\nJump arc')
    from toontown.bots.BotWalker import BotWalker

    harness = _JumpHarness(BotWalker)
    walker = harness.walker
    baseZ = walker.avatar.getZ()

    check('a grounded Toon can start a jump', walker.beginJump() is True)
    check('the floor collider is released for the arc',
          walker.floorCollider not in walker.floorTrav.colliders)
    check('a jumping Toon reports itself airborne', walker.jumping is True)
    check('a second jump mid-air is refused', walker.beginJump() is False)

    dt = 1.0 / 60.0
    heights = []
    frames = 0
    step = walker._BotWalker__stepJump
    while walker.jumping and frames < 600:
        step(dt)
        heights.append(walker.avatar.getZ() - baseZ)
        frames += 1

    airtime = frames * dt
    apex = max(heights)
    # Real Toon values: v0 = ToonJumpForce = 24, g = 64.348.
    expectedApex = (BotWalker.JumpForce ** 2) / (2.0 * BotWalker.Gravity)
    expectedAirtime = 2.0 * BotWalker.JumpForce / BotWalker.Gravity

    check('apex matches a real Toon jump height',
          abs(apex - expectedApex) < 0.35,
          '%.2f ft (expected %.2f)' % (apex, expectedApex))
    check('hang time matches a real Toon jump',
          abs(airtime - expectedAirtime) < 0.08,
          '%.2f s (expected %.2f)' % (airtime, expectedAirtime))
    check('the Toon lands back at the height it left',
          abs(walker.avatar.getZ() - baseZ) < 0.001,
          'landed at %+.4f' % (walker.avatar.getZ() - baseZ))
    check('the jump ends by itself', walker.jumping is False)
    check('the floor collider is handed back on landing',
          walker.floorCollider in walker.floorTrav.colliders)
    check('the arc rises before it falls',
          heights[0] > 0 and heights[len(heights) // 2] > heights[-1])

    # A jump whose ground vanished must still terminate.
    harness = _JumpHarness(BotWalker)
    walker = harness.walker
    walker.beginJump()
    walker.jumpBaseZ = -100000.0        # nothing to land on
    step = walker._BotWalker__stepJump
    frames = 0
    while walker.jumping and frames < 100000:
        step(dt)
        frames += 1
    check('a jump with no floor beneath it still ends',
          walker.jumping is False and frames * dt <= BotWalker.MaxJumpSeconds + 0.05,
          'gave up after %.2f s' % (frames * dt))

    # placeOnFloor is the "put this Toon on the ground" call; it must win.
    harness = _JumpHarness(BotWalker)
    walker = harness.walker
    walker.beginJump()
    walker.endJump()
    check('endJump restores floor registration exactly once',
          walker.floorCollider in walker.floorTrav.colliders
          and len(walker.floorTrav.colliders) == 1)
    walker.endJump()
    check('endJump is safe to call twice',
          len(walker.floorTrav.colliders) == 1)


# --------------------------------------------------------------------- #

class _FakeManager(object):
    """The three attributes claimAfkSlot/releaseAfkSlot actually read."""

    def __init__(self, activeCount, share=0.10, want=True):
        self.wantBotAfk = want
        self.afkShare = share
        self.afkBots = set()
        self.activeBots = {1000 + i: object() for i in range(activeCount)}


def testAfkCap():
    print('\nAFK population cap')
    from toontown.bots.BotManagerAI import BotManagerAI

    claim = BotManagerAI.claimAfkSlot
    release = BotManagerAI.releaseAfkSlot

    mgr = _FakeManager(activeCount=60, share=0.10)
    granted = [avId for avId in mgr.activeBots if claim(mgr, avId)]
    check('the cap holds AFK bots to the configured share',
          len(granted) == 6, '%d of 60 online' % len(granted))
    check('an already-AFK bot keeps its slot',
          claim(mgr, granted[0]) is True)

    release(mgr, granted[0])
    check('releasing frees a slot for somebody else',
          len(mgr.afkBots) == 5)
    remaining = [avId for avId in mgr.activeBots if avId not in mgr.afkBots]
    check('the freed slot can be taken', claim(mgr, remaining[0]) is True)

    tiny = _FakeManager(activeCount=3, share=0.10)
    grantedTiny = [avId for avId in tiny.activeBots if claim(tiny, avId)]
    check('a tiny shard still allows one Toon to step away',
          len(grantedTiny) == 1, '%d of 3 online' % len(grantedTiny))

    off = _FakeManager(activeCount=60, want=False)
    check('want-bot-afk 0 disables it entirely',
          not any(claim(off, avId) for avId in off.activeBots))

    # Stale ids (a brain torn down without releasing) must not leak the cap.
    stale = _FakeManager(activeCount=60, share=0.10)
    stale.afkBots = {999000 + i for i in range(6)}
    check('slots held by departed bots are reclaimed',
          claim(stale, 1000) is True)


# --------------------------------------------------------------------- #

def main():
    print('Bot session / rhythm / jump checks')
    testSessionLengths()
    testProfileStability()
    testDailyRhythm()
    testLoginAffinity()
    testJumpArc()
    testAfkCap()

    print('\n' + '-' * 60)
    if FAILURES:
        print('%d check(s) FAILED:' % len(FAILURES))
        for label in FAILURES:
            print('  * %s' % label)
        return 1
    print('All checks passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
