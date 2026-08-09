"""Offline regression checks for how an AI Toon closes on a street Cog.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_engage_distance.py

The bug these pin: the bot used to treat "within 30 units of the Cog" as
having arrived, and its route ended on the zone's fixed battle cell rather
than on the Cog, which patrols away from it.  Between the two, a bot regularly
stopped most of a block short and the battle assembled around it -- read by
players as the Toon teleporting in to meet the Cog it had been running at.

Fixtures are imported from test_bot_following so the two files cannot drift
apart: BotBrain instances are built with __new__, so a brain built from a stale
fixture fails with AttributeError rather than a real assertion.
"""

import math
import os
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

import test_bot_following as F  # noqa: E402  (sets up the Panda/AI stubs)

from toontown.bots import BotBrain  # noqa: E402


PLAYGROUND = F.PLAYGROUND
STREET = F.STREET_A1


class PositionedSuit(F.FakeSuit):
    """A Cog whose live world position resolves, as a walking Cog's does.

    BotBrain reads Cog positions through BotSuitObstacles.suitWorldPos (the AI
    leaves the NodePath at the origin), so the test patches that rather than
    getPos.
    """

    def __init__(self, zoneId, pos):
        F.FakeSuit.__init__(self, zoneId, pos)
        self.worldPos = tuple(pos)


def _patchSuitWorldPos():
    """Route suitWorldPos at PositionedSuit.worldPos for the duration."""
    original = BotBrain.suitWorldPos

    def fake(suit):
        return getattr(suit, 'worldPos', None)

    BotBrain.suitWorldPos = fake
    return original


def _huntBrain(manager, botPos, suitPos, huntUntil=None):
    """A brain mid-hunt, standing at botPos, chasing a Cog at suitPos."""
    brain = F.makeBrain(manager, zone=STREET, pos=botPos)
    suit = PositionedSuit(STREET, suitPos)
    brain.huntSuit = suit
    brain.huntBranch = manager.canonicalStreetBranch(STREET)
    brain.huntZone = STREET
    brain.state = 'hunt'
    # A route that ends on the battle cell, the way streetRoute builds one.
    brain.huntRoute = [(STREET, tuple(suitPos))]
    brain.huntLeg = 0
    brain.huntTarget = tuple(suitPos)
    brain.huntRetargetAt = F.NOW + 600.0
    brain.huntUntil = F.NOW + 600.0 if huntUntil is None else huntUntil
    brain.huntCloseExtended = False
    return brain, suit


def _runHunt(brain, ticks=1):
    """Drive __thinkHunt, recording whether it opened a battle."""
    started = []
    brain.manager.startSuitBattle = lambda *a, **kw: (started.append(a) or True)
    for _ in range(ticks):
        if started:
            break
        brain._BotBrain__thinkHunt(globalClock.getFrameTime())
    return bool(started)


def test_far_cog_does_not_start_a_battle():
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        # 200 units away: well outside even the final-approach range.
        brain, _suit = _huntBrain(manager, (0.0, 0.0, 0.0), (200.0, 0.0, 0.0))
        assert not _runHunt(brain), 'started a battle from 200 units away'
        print('far cog: OK (no battle from 200 units out)')
    finally:
        BotBrain.suitWorldPos = original


def test_old_engage_radius_no_longer_fires():
    """The specific regression: 25 units used to count as 'arrived'."""
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        brain, _suit = _huntBrain(manager, (0.0, 0.0, 0.0), (25.0, 0.0, 0.0))
        started = _runHunt(brain)
        assert not started, (
            'engaged from 25 units -- the old HUNT_ENGAGE_DISTANCE of 30 is back')
        print('old radius: OK (25 units no longer counts as arrived)')
    finally:
        BotBrain.suitWorldPos = original


def test_final_approach_walks_at_the_cog_not_the_cell():
    """Inside the approach range the graph route is dropped for a direct chase."""
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        suitPos = (20.0, 0.0, 0.0)
        brain, _suit = _huntBrain(manager, (0.0, 0.0, 0.0), suitPos)
        # A stale route aimed somewhere the Cog no longer is.
        brain.huntRoute = [(STREET, (0.0, 90.0, 0.0))]
        brain.huntTarget = (0.0, 90.0, 0.0)
        started = _runHunt(brain)
        assert not started, 'engaged from 20 units instead of closing in'
        assert brain.huntRoute is None, (
            'kept following the sidewalk route instead of chasing the Cog')
        assert brain.huntTarget == suitPos, (
            'aimed at %r, not at the Cog at %r' % (brain.huntTarget, suitPos))
        print('final approach: OK (route dropped, running at the Cog itself)')
    finally:
        BotBrain.suitWorldPos = original


def test_stale_cell_completion_continues_to_live_cog():
    """The sidewalk endpoint is not contact when the Cog has walked away."""
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        suitPos = (100.0, 0.0, 0.0)
        brain, _suit = _huntBrain(manager, (0.0, 0.0, 0.0), suitPos)
        # The Toon is already standing on the fixed battle cell, while the Cog
        # has continued a long way down its patrol.  This was the uncovered
        # remote-engagement path: route completion became `arrived=True`.
        brain.huntRoute = [(STREET, (0.0, 0.0, 0.0))]
        brain.huntTarget = (0.0, 0.0, 0.0)
        assert not _runHunt(brain), (
            'started a battle from the stale cell with the Cog 100 units away')
        assert brain.huntRoute is None, (
            'did not leave the completed sidewalk route for the live Cog')
        assert brain.huntTarget == suitPos, (
            'direct close aimed at %r instead of live Cog %r'
            % (brain.huntTarget, suitPos))
        print('stale cell: OK (continues directly to the live Cog)')
    finally:
        BotBrain.suitWorldPos = original


def test_battle_start_has_a_final_distance_guard():
    """No caller may bypass physical contact by passing an arrived flag."""
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        brain, _suit = _huntBrain(
            manager, (0.0, 0.0, 0.0), (100.0, 0.0, 0.0))
        called = []
        manager.startSuitBattle = lambda *a, **kw: (called.append(a) or True)
        assert not brain._BotBrain__startHuntBattle()
        assert not called, 'manager received a remote battle request'
        print('start guard: OK (remote callers cannot open a battle)')
    finally:
        BotBrain.suitWorldPos = original


def test_help_leader_continues_past_stale_cell():
    """Leading a real player uses the same live-Cog final approach."""
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        suitPos = (100.0, 0.0, 0.0)
        brain, suit = _huntBrain(manager, (0.0, 0.0, 0.0), suitPos)
        player = F.addPlayer(
            manager, zone=STREET, pos=(0.0, 0.0, 0.0))
        brain.state = 'askHelp'
        brain.helpStage = 'lead'
        brain.helpPlayerId = player.doId
        brain.helpLeadUntil = F.NOW + 60.0
        brain.huntRoute = [(STREET, (0.0, 0.0, 0.0))]
        brain.huntTarget = (0.0, 0.0, 0.0)
        brain._BotBrain__thinkLeadPlayer(F.NOW, suit)
        assert brain.helpStage == 'lead', (
            'finished leading at the stale cell instead of the Cog')
        assert brain.helpPlayerId == player.doId
        assert brain.huntRoute is None
        assert brain.huntTarget == suitPos
        print('help lead: OK (player is led all the way to the live Cog)')
    finally:
        BotBrain.suitWorldPos = original


def test_touching_the_cog_starts_the_battle():
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        # Inside HUNT_ENGAGE_DISTANCE: the walker cannot close further anyway,
        # because the Cog's collision proxy is solid.
        brain, _suit = _huntBrain(manager, (0.0, 0.0, 0.0), (3.2, 0.0, 0.0))
        assert _runHunt(brain), 'stood on top of the Cog without engaging'
        print('contact: OK (battle starts at collision-touch range)')
    finally:
        BotBrain.suitWorldPos = original


def test_engage_distance_matches_collider_geometry():
    """The engage radius has to sit outside where the pusher actually stops."""
    from toontown.bots import BotSuitObstacles
    from toontown.bots.BotWalker import BotWalker

    stop = BotWalker.AvatarRadius + BotSuitObstacles.SUIT_COLLIDER_RADIUS
    assert BotBrain.HUNT_ENGAGE_DISTANCE > stop, (
        'engage radius %.2f is inside the %.2f the colliders stop at, so the '
        'bot can never register arrival'
        % (BotBrain.HUNT_ENGAGE_DISTANCE, stop))
    assert BotBrain.HUNT_ENGAGE_DISTANCE < 8.0, (
        'engage radius %.2f is loose enough to look like a teleport again'
        % BotBrain.HUNT_ENGAGE_DISTANCE)
    print('geometry: OK (engage %.1f sits just outside the %.1f contact stop)'
          % (BotBrain.HUNT_ENGAGE_DISTANCE, stop))


def test_deadline_far_away_gives_up_instead_of_snapping_in():
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        # Deadline already expired, and the Cog is far off.
        brain, _suit = _huntBrain(manager, (0.0, 0.0, 0.0), (200.0, 0.0, 0.0),
                                  huntUntil=F.NOW - 1.0)
        started = _runHunt(brain)
        assert not started, (
            'snapped into a battle 200 units away when the approach timed out')
        print('deadline far: OK (gives up rather than snapping into the fight)')
    finally:
        BotBrain.suitWorldPos = original


def test_deadline_close_gets_one_direct_extension():
    """Expiring nearby grants walking time, never a remote battle start."""
    original = _patchSuitWorldPos()
    try:
        manager = F.FakeManager()
        brain, _suit = _huntBrain(manager, (0.0, 0.0, 0.0), (10.0, 0.0, 0.0),
                                  huntUntil=F.NOW - 1.0)
        assert not _runHunt(brain), (
            'opened a battle from 10 units away when the timer expired')
        assert brain.huntCloseExtended, 'did not grant the direct-close extension'
        assert brain.huntUntil > F.NOW, 'extension did not move the deadline'

        # The extension is one-shot.  If contact is still impossible when it
        # expires, the brain must give up/reacquire rather than extending for
        # ever or opening remotely.
        reacquired = []
        brain._BotBrain__reacquireOrLeave = lambda now: reacquired.append(now)
        brain.huntUntil = F.NOW - 1.0
        assert not _runHunt(brain)
        assert reacquired, 'nearby deadline was extended more than once'
        print('deadline close: OK (one walking extension, no remote start)')
    finally:
        BotBrain.suitWorldPos = original


if __name__ == '__main__':
    test_engage_distance_matches_collider_geometry()
    test_far_cog_does_not_start_a_battle()
    test_old_engage_radius_no_longer_fires()
    test_final_approach_walks_at_the_cog_not_the_cell()
    test_stale_cell_completion_continues_to_live_cog()
    test_battle_start_has_a_final_distance_guard()
    test_help_leader_continues_past_stale_cell()
    test_touching_the_cog_starts_the_battle()
    test_deadline_far_away_gives_up_instead_of_snapping_in()
    test_deadline_close_gets_one_direct_extension()
    print('\nAll bot engage-distance checks passed.')
