"""Offline regression checks for a hunt route leg that a Cog is standing on.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_blocked_hunt_leg.py

The reported bug: on a street, AI Toons visibly ran at a Cog and then circled
it, reversing and turning on the spot, without ever starting a battle.

The live bot log named the mechanism.  Street routes are derived from the Cog
suit graph, so every route leg is a point Cogs walk over, and Cogs are solid in
the AI collision world (BotSuitObstacles).  A Toon can never get closer than
BotWalker.AvatarRadius + SUIT_COLLIDER_RADIUS (3.2 units) to one -- but a route
leg completed at STREET_LEG_ARRIVE_DISTANCE (1.5).  So the walker pushed into
the Cog, made no progress for 3 seconds, spent both navigation recoveries
(which reverse and turn -- the circling players saw), abandoned the leg...  and
then __followHuntRoute threw the WALK_FAILED away, leaving huntLeg unchanged so
the same impossible leg started over.  The log showed the same bot failing the
same leg number every ~15 seconds, 3-7 units out, for its whole hunt:

    Jacques(100000105) abandoned local walk "hunt-1" ... (4.2 units away)
    Jacques(100000105) abandoned local walk "hunt-1" ... (4.0 units away)
    Jacques(100000105) abandoned local walk "hunt-1" ... (3.2 units away)

827 of these in one 20-minute window, against 38 battles actually started.

Fixtures come from test_bot_following so they cannot drift from BotBrain:
brains are built with __new__, so a stale fixture fails with AttributeError
rather than a quiet wrong answer.
"""

import math
import os
import random
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

import test_bot_following as F  # noqa: E402  (sets up the Panda/AI stubs)

from panda3d.core import ClockObject  # noqa: E402

from toontown.bots import BotBrain  # noqa: E402

# Frame times are driven explicitly below; without this Panda logs a warning
# for every one of them.
globalClock.setMode(ClockObject.MNonRealTime)

BRANCH = 2100
STREET = F.STREET_A1        # 2101
NEXT_ZONE = F.STREET_A2     # 2104, the same street block, next visgroup

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


class PositionedSuit(F.FakeSuit):
    """A Cog whose live world position resolves, as a walking Cog's does."""

    def __init__(self, zoneId, pos, doId=None):
        F.FakeSuit.__init__(self, zoneId, pos)
        if doId is not None:
            self.doId = doId
        self.worldPos = tuple(pos)

    def getHP(self):
        return 10


class FakePlanner(object):
    def __init__(self, suits):
        self.suitList = list(suits)
        self.battleMgr = None


class BlockingWalker(F.FakeWalker):
    """A walker that a Cog is solid to, the way the real wall pusher is.

    Without this the test cannot reproduce anything: the plain fixture walker
    moves through Cogs, so every leg is reachable and the stall never happens.
    """

    def __init__(self, toon, blockers, standoff):
        F.FakeWalker.__init__(self, toon)
        self.blockers = blockers
        self.standoff = standoff

    def step(self, dt):
        before = tuple(self.toon.getPos())
        F.FakeWalker.step(self, dt)
        after = self.toon.getPos()
        for blocker in self.blockers:
            pos = blocker.worldPos
            if math.hypot(after[0] - pos[0], after[1] - pos[1]) < self.standoff:
                # Pushed back out, exactly as CollisionHandlerPusher would.
                self.toon.setPos(before[0], before[1], before[2])
                return


def _patchSuitWorldPos():
    original = BotBrain.suitWorldPos
    BotBrain.suitWorldPos = lambda suit: getattr(suit, 'worldPos', None)
    return original


def _huntBrain(manager, botPos, route, suit, blockers):
    # Route pauses, recovery turn directions, and the personality jitter are all
    # random.  Seed per case so a failure is reproducible rather than a coin
    # flip about which navigation branch that run happened to take.
    random.seed(20260723)
    brain = F.makeBrain(manager, zone=STREET, pos=botPos)
    brain.walker = BlockingWalker(brain.toon, blockers,
                                  BotBrain.SUIT_STANDOFF_DISTANCE)
    brain._BotBrain__rebuildWalkerForZone = lambda recoverSpawn=False: True
    brain.avoidSince = 0.0
    brain.huntSuit = suit
    brain.huntBranch = BRANCH
    brain.huntZone = suit.zoneId
    brain.huntRoute = list(route)
    brain.huntLeg = 0
    brain.huntLegSkips = 0
    brain.huntTarget = route[-1][1]
    brain.huntRetargetAt = F.NOW + 600.0
    brain.huntUntil = F.NOW + 600.0
    brain.huntCloseExtended = False
    brain.state = 'hunt'
    return brain


def _drive(brain, seconds=45.0, dt=0.1):
    """Run __thinkHunt on a fixed clock.  Returns True if a battle started."""
    started = []
    brain.manager.startSuitBattle = lambda *a, **kw: (started.append(a) or True)
    now = globalClock.getFrameTime()
    steps = int(seconds / dt)
    for _ in range(steps):
        now += dt
        globalClock.setFrameTime(now)
        globalClock.setDt(dt)
        if started or brain.state != 'hunt':
            break
        brain._BotBrain__thinkHunt(now)
    return bool(started)


# --------------------------------------------------------------------- #

def test_target_cog_blocking_its_own_waypoint_gets_fought():
    """The exact reported symptom, end to end.

    The Cog the bot is hunting is standing on the route's own last leg.  The
    walker can only reach 3.2 units, the leg wanted 1.5, and the leg was
    retried forever.  Contact range is 4.5, so the battle must open.
    """
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        suit = PositionedSuit(STREET, (40.0, 0.0, 0.0))
        manager.air.suitPlanners = {BRANCH: FakePlanner([suit])}
        brain = _huntBrain(manager, (0.0, 0.0, 0.0),
                           [(STREET, (40.0, 0.0, 0.0))], suit, [suit])
        started = _drive(brain)
        gap = math.hypot(brain.toon.getPos()[0] - 40.0,
                         brain.toon.getPos()[1])
        check('the bot fights the Cog parked on its waypoint', started,
              '%.1f units from the Cog' % gap)
        check('no navigation abandons were logged',
              not [line for line in brain.log.lines if line[0] == 'NAV'],
              '%s NAV line(s)' % len([l for l in brain.log.lines
                                      if l[0] == 'NAV']))
    finally:
        BotBrain.suitWorldPos = original


def test_unrelated_cog_on_a_waypoint_does_not_stall_the_route():
    """A Cog parked on an intermediate leg must be walked around, not into."""
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        blocker = PositionedSuit(STREET, (30.0, 0.0, 0.0), doId=7001)
        target = PositionedSuit(STREET, (120.0, 0.0, 0.0), doId=7002)
        manager.air.suitPlanners = {BRANCH: FakePlanner([blocker, target])}
        # Leg 0 has the blocker sitting on it; leg 1 is the Cog being hunted.
        brain = _huntBrain(manager, (0.0, 0.0, 0.0),
                           [(STREET, (30.0, 0.0, 0.0)),
                            (STREET, (120.0, 0.0, 0.0))],
                           target, [blocker])
        started = _drive(brain, seconds=60.0)
        check('the blocked leg is left behind', brain.huntLeg > 0 or started,
              'huntLeg=%s started=%s' % (brain.huntLeg, started))
        check('the bot ends up past the blocker',
              brain.toon.getPos()[0] > 30.0,
              'x=%.1f' % brain.toon.getPos()[0])
    finally:
        BotBrain.suitWorldPos = original


def test_cog_short_of_a_waypoint_no_longer_grinds_the_leg():
    """The live shape the first fix missed: a Cog between the bot and a leg.

    The earlier fix only widened the arrival band when a Cog sat within the
    3.2u standoff of the leg *itself*.  In the live log the blocker was a step
    short of the waypoint, so the bot was stopped ~6 units out -- past even the
    widened band -- and ground the full 15-18s reverse/detour recovery on the
    leg, logging a NAV abandon, before moving on.  831 of those against 38
    battles in one window.  Pass-through legs must corner past it fast with no
    recovery grind and no NAV abandon, and still reach the Cog.
    """
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        # Blocker three units short of leg 0, directly on the approach line.
        blocker = PositionedSuit(STREET, (37.0, 0.0, 0.0), doId=7301)
        target = PositionedSuit(STREET, (120.0, 0.0, 0.0), doId=7302)
        manager.air.suitPlanners = {BRANCH: FakePlanner([blocker, target])}
        brain = _huntBrain(manager, (0.0, 0.0, 0.0),
                           [(STREET, (40.0, 0.0, 0.0)),
                            (STREET, (120.0, 0.0, 0.0))],
                           target, [blocker])
        started = _drive(brain, seconds=60.0)
        navLines = [line for line in brain.log.lines if line[0] == 'NAV']
        check('the leg is not ground on (no NAV abandon logged)',
              not navLines, '%s NAV line(s)' % len(navLines))
        check('the bot gets past the blocking Cog',
              started or brain.toon.getPos()[0] > 40.0,
              'x=%.1f started=%s' % (brain.toon.getPos()[0], started))
        check('and it reaches and fights the target Cog', started,
              'x=%.1f' % brain.toon.getPos()[0])
    finally:
        BotBrain.suitWorldPos = original


def test_a_wholly_blocked_route_falls_back_to_a_direct_close():
    """Skipping is bounded: past the limit the route is dropped, not looped."""
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        blockers = [PositionedSuit(STREET, (10.0 * i, 0.0, 0.0), doId=7100 + i)
                    for i in range(1, 6)]
        target = PositionedSuit(STREET, (200.0, 0.0, 0.0), doId=7200)
        manager.air.suitPlanners = {
            BRANCH: FakePlanner(blockers + [target])}
        route = [(STREET, (10.0 * i, 0.0, 0.0)) for i in range(1, 6)]
        route.append((STREET, (200.0, 0.0, 0.0)))
        brain = _huntBrain(manager, (0.0, 0.0, 0.0), route, target, blockers)
        _drive(brain, seconds=90.0)
        check('the route is abandoned rather than retried leg by leg',
              brain.huntLeg == 0 and brain.huntRoute is None,
              'huntLeg=%s route=%r' % (brain.huntLeg, brain.huntRoute))
    finally:
        BotBrain.suitWorldPos = original


def test_contact_across_a_visgroup_boundary_still_engages():
    """A visibility boundary between two touching actors is not a wall.

    __closeOnSuit and __startHuntBattle both required an exact zoneId match,
    which also made __startHuntBattle's own cross-zone handover dead code: a
    bot standing on a Cog whose visgroup differed was refused the battle and
    went back to plodding toward a stale battle cell.
    """
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        # The Cog has stepped over the boundary into the next visgroup while
        # the bot's route still runs to a cell back in the zone it is standing
        # in.  The two are touching; only the visgroup ids differ.
        suit = PositionedSuit(NEXT_ZONE, (3.2, 0.0, 0.0))
        manager.air.suitPlanners = {BRANCH: FakePlanner([suit])}
        brain = _huntBrain(manager, (0.0, 0.0, 0.0),
                           [(STREET, (60.0, 0.0, 0.0))], suit, [suit])
        started = _drive(brain, seconds=5.0)
        check('touching across a visgroup boundary starts the battle', started,
              'bot at x=%.1f' % brain.toon.getPos()[0])
        check('the Toon is moved into the Cog\'s zone for the fight',
              brain.toon.zoneId == NEXT_ZONE, 'zone=%s' % brain.toon.zoneId)
    finally:
        BotBrain.suitWorldPos = original


def test_geometry_constants_agree_with_the_colliders():
    from toontown.bots import BotSuitObstacles
    from toontown.bots.BotWalker import BotWalker

    stop = BotWalker.AvatarRadius + BotSuitObstacles.SUIT_COLLIDER_RADIUS
    check('the standoff constant matches the real colliders',
          abs(BotBrain.SUIT_STANDOFF_DISTANCE - stop) < 1e-6,
          '%.2f vs %.2f' % (BotBrain.SUIT_STANDOFF_DISTANCE, stop))
    check('a blocked leg can actually be completed',
          BotBrain.STREET_LEG_BLOCKED_ARRIVE_DISTANCE > stop,
          '%.2f > %.2f' % (BotBrain.STREET_LEG_BLOCKED_ARRIVE_DISTANCE, stop))
    check('an unblocked leg keeps its tight band',
          BotBrain.STREET_LEG_ARRIVE_DISTANCE < stop,
          '%.2f' % BotBrain.STREET_LEG_ARRIVE_DISTANCE)


if __name__ == '__main__':
    print('Collider geometry')
    test_geometry_constants_agree_with_the_colliders()
    print('\nThe reported symptom')
    test_target_cog_blocking_its_own_waypoint_gets_fought()
    print('\nBlocked route legs')
    test_unrelated_cog_on_a_waypoint_does_not_stall_the_route()
    test_cog_short_of_a_waypoint_no_longer_grinds_the_leg()
    test_a_wholly_blocked_route_falls_back_to_a_direct_close()
    print('\nVisgroup boundaries')
    test_contact_across_a_visgroup_boundary_still_engages()

    print('\n' + '-' * 60)
    if FAILURES:
        print('%d check(s) FAILED: %s' % (len(FAILURES), ', '.join(FAILURES)))
        sys.exit(1)
    print('All blocked-hunt-leg checks passed.')
