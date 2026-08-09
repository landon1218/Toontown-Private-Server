"""Regression tests for Toon spectating.

Covers the rules a modified client must not be able to talk its way past
(friends only, no Toon Bots, no spectating yourself) and the teardown paths
that would otherwise leave a Toon stuck as an invisible ghost.

Pure logic -- no ShowBase needed; the AI, the Toons and the bot manager are
all stood in for.
"""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from toontown.spectate import SpectateGlobals as Globals


class FakeMessenger:
    """Minimal stand-in for the global messenger the manager accepts on."""

    def __init__(self):
        self.hooks = {}

    def accept(self, event, obj, method, extraArgs=[], persistent=1):
        self.hooks.setdefault(event, []).append((method, extraArgs))

    def ignore(self, event, obj):
        self.hooks.pop(event, None)

    def ignoreAll(self, obj):
        self.hooks = {}

    def send(self, event, sentArgs=[]):
        for method, extraArgs in list(self.hooks.get(event, ())):
            method(*(list(extraArgs) + list(sentArgs)))


class FakeBotManager:
    def __init__(self, botIds=()):
        self.botIds = set(botIds)

    def isBot(self, doId):
        return doId in self.botIds


class FakeToon:
    def __init__(self, doId, name, friends=()):
        self.doId = doId
        self.name = name
        self.friendsList = [(f, 0) for f in friends]
        self.zoneId = 2000
        self.updates = []
        self.spectating = False
        self.ghostMode = 0

    def getName(self):
        return self.name

    def sendUpdate(self, field, args=[]):
        self.updates.append((field, list(args)))

    def setSpectating(self, flag):
        self.spectating = bool(flag)
        self.ghostMode = Globals.SPECTATOR_GHOST_MODE if flag else 0

    def getLogicalZoneChangeEvent(self):
        return 'zoneChange-%s' % self.doId

    def fieldsSent(self):
        return [field for field, _args in self.updates]

    def lastArgsFor(self, field):
        for name, args in reversed(self.updates):
            if name == field:
                return args
        return None


class FakeAir:
    def __init__(self, toons=(), botIds=()):
        self.doId2do = {toon.doId: toon for toon in toons}
        self.botManager = FakeBotManager(botIds)
        self.districtId = 40000
        self.events = []

    def getAvatarExitEvent(self, avId):
        return 'avatarExit-%s' % avId

    def writeServerEvent(self, name, avId, detail=''):
        self.events.append((name, avId, detail))


def makeManager(air):
    """Build a SpectateManagerAI wired to a fake messenger.

    SpectateManagerAI is a DirectObject, and DirectObject talks to the global
    messenger; swapping it per-test keeps the suite independent of a running
    ShowBase.
    """
    import builtins
    from direct.showbase import DirectObject as DirectObjectModule

    messenger = FakeMessenger()
    builtins.messenger = messenger
    DirectObjectModule.messenger = messenger
    from toontown.spectate.SpectateManagerAI import SpectateManagerAI
    manager = SpectateManagerAI(air)
    manager._testMessenger = messenger
    return manager


class RequestRuleTests(unittest.TestCase):
    def setUp(self):
        self.alice = FakeToon(100, 'Alice', friends=(200, 300))
        self.bob = FakeToon(200, 'Bob', friends=(100,))
        self.stranger = FakeToon(400, 'Stranger')
        self.bot = FakeToon(300, 'Botty', friends=(100,))
        self.air = FakeAir([self.alice, self.bob, self.stranger, self.bot],
                           botIds=(300,))
        self.manager = makeManager(self.air)

    def __denyReason(self, spectator):
        args = spectator.lastArgsFor('spectateRequestDenied')
        return args[1] if args else None

    def test_a_friend_gets_the_prompt(self):
        self.manager.requestSpectate(100, 200)
        self.assertIn('spectateRequestFrom', self.bob.fieldsSent())
        self.assertEqual(self.bob.lastArgsFor('spectateRequestFrom'),
                         [100, 'Alice'])
        self.assertNotIn('spectateRequestDenied', self.alice.fieldsSent())

    def test_non_friends_are_refused(self):
        self.manager.requestSpectate(100, 400)
        self.assertEqual(self.__denyReason(self.alice), Globals.DENY_NOT_FRIENDS)
        self.assertNotIn('spectateRequestFrom', self.stranger.fieldsSent())

    def test_toon_bots_cannot_be_spectated(self):
        # Botty is on Alice's friends list, so only the bot check can stop it.
        self.assertTrue(Globals.isFriend(self.alice, 300))
        self.manager.requestSpectate(100, 300)
        self.assertEqual(self.__denyReason(self.alice), Globals.DENY_IS_BOT)
        self.assertNotIn('spectateRequestFrom', self.bot.fieldsSent())

    def test_cannot_spectate_yourself(self):
        self.manager.requestSpectate(100, 100)
        self.assertEqual(self.__denyReason(self.alice), Globals.DENY_SELF)

    def test_offline_target_is_refused(self):
        self.manager.requestSpectate(100, 999)
        self.assertEqual(self.__denyReason(self.alice), Globals.DENY_OFFLINE)

    def test_duplicate_request_is_refused(self):
        self.manager.requestSpectate(100, 200)
        self.manager.requestSpectate(100, 200)
        self.assertEqual(self.__denyReason(self.alice), Globals.DENY_BUSY)

    def test_a_spectator_cannot_start_a_second_session(self):
        self.manager.requestSpectate(100, 200)
        self.manager.respondSpectate(200, 100, True)
        self.alice.updates = []
        self.manager.requestSpectate(100, 400)
        self.assertEqual(self.__denyReason(self.alice), Globals.DENY_SPECTATING)

    def test_cannot_spectate_someone_who_is_spectating(self):
        # Bob starts watching Alice, then Alice tries to watch Bob.
        self.manager.requestSpectate(200, 100)
        self.manager.respondSpectate(100, 200, True)
        self.alice.updates = []
        self.manager.requestSpectate(100, 200)
        self.assertEqual(self.__denyReason(self.alice),
                         Globals.DENY_TARGET_SPECTATING)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.alice = FakeToon(100, 'Alice', friends=(200,))
        self.bob = FakeToon(200, 'Bob', friends=(100,))
        self.air = FakeAir([self.alice, self.bob])
        self.manager = makeManager(self.air)

    def __accept(self):
        self.manager.requestSpectate(100, 200)
        self.manager.respondSpectate(200, 100, True)

    def test_accepting_starts_a_session(self):
        self.__accept()
        self.assertTrue(self.manager.isSpectating(100))
        self.assertEqual(self.manager.getSpectatedToon(100), 200)
        self.assertEqual(self.manager.getSpectators(200), [100])
        self.assertIn('spectateBegin', self.alice.fieldsSent())

    def test_accepting_puts_the_spectator_in_ghost_mode(self):
        self.__accept()
        self.assertTrue(self.alice.spectating)
        self.assertEqual(self.alice.ghostMode, Globals.SPECTATOR_GHOST_MODE)

    def test_declining_refuses_and_starts_nothing(self):
        self.manager.requestSpectate(100, 200)
        self.manager.respondSpectate(200, 100, False)
        self.assertFalse(self.manager.isSpectating(100))
        args = self.alice.lastArgsFor('spectateRequestDenied')
        self.assertEqual(args[1], Globals.DENY_REFUSED)

    def test_a_response_with_no_pending_request_does_nothing(self):
        self.manager.respondSpectate(200, 100, True)
        self.assertFalse(self.manager.isSpectating(100))

    def test_the_target_is_told_how_many_are_watching(self):
        self.__accept()
        self.assertEqual(self.bob.lastArgsFor('spectateWatcherCount'), [1])

    def test_stopping_clears_ghost_mode(self):
        self.__accept()
        self.manager.stopSpectating(100, 0)
        self.assertFalse(self.manager.isSpectating(100))
        self.assertFalse(self.alice.spectating)
        self.assertEqual(self.alice.ghostMode, 0)
        self.assertEqual(self.bob.lastArgsFor('spectateWatcherCount'), [0])

    def test_the_target_can_kick_a_spectator(self):
        self.__accept()
        self.alice.updates = []
        self.manager.stopSpectating(200, 100)
        self.assertFalse(self.manager.isSpectating(100))
        self.assertEqual(self.alice.lastArgsFor('spectateEnd'),
                         [Globals.END_KICKED])

    def test_target_leaving_ends_the_session(self):
        self.__accept()
        self.alice.updates = []
        self.manager.handleAvatarExit(200)
        self.assertFalse(self.manager.isSpectating(100))
        self.assertEqual(self.alice.lastArgsFor('spectateEnd'),
                         [Globals.END_TARGET_LEFT])
        self.assertFalse(self.alice.spectating)

    def test_spectator_leaving_ends_the_session_quietly(self):
        self.__accept()
        self.manager.handleAvatarExit(100)
        self.assertFalse(self.manager.isSpectating(100))
        self.assertEqual(self.manager.getSpectators(200), [])

    def test_spectator_limit_is_enforced(self):
        watchers = []
        for index in range(Globals.MAX_SPECTATORS_PER_TOON + 1):
            doId = 500 + index
            toon = FakeToon(doId, 'W%d' % index, friends=(200,))
            self.bob.friendsList.append((doId, 0))
            self.air.doId2do[doId] = toon
            watchers.append(toon)
        for toon in watchers:
            self.manager.requestSpectate(toon.doId, 200)
            self.manager.respondSpectate(200, toon.doId, True)
        self.assertEqual(len(self.manager.getSpectators(200)),
                         Globals.MAX_SPECTATORS_PER_TOON)
        self.assertEqual(watchers[-1].lastArgsFor('spectateRequestDenied')[1],
                         Globals.DENY_BUSY)


class FollowTests(unittest.TestCase):
    def setUp(self):
        self.alice = FakeToon(100, 'Alice', friends=(200,))
        self.bob = FakeToon(200, 'Bob', friends=(100,))
        self.air = FakeAir([self.alice, self.bob])
        self.manager = makeManager(self.air)
        self.manager.requestSpectate(100, 200)
        self.manager.respondSpectate(200, 100, True)

    def test_the_spectator_is_sent_the_starting_location(self):
        self.assertEqual(self.alice.lastArgsFor('spectateFollow'),
                         [self.air.districtId, 2000, 2000])

    def test_a_zone_change_pushes_a_new_location(self):
        self.alice.updates = []
        self.bob.zoneId = 2513
        self.manager._testMessenger.send(self.bob.getLogicalZoneChangeEvent(),
                                         [2513, 2000])
        args = self.alice.lastArgsFor('spectateFollow')
        self.assertIsNotNone(args, 'spectator was not told about the move')
        self.assertEqual(args[2], 2513)

    def test_a_dynamic_zone_still_sends_the_zone(self):
        # Minigame and boss zones have no canonical hood; the zone still has
        # to reach the spectator so the client can work out where to go.
        self.alice.updates = []
        self.bob.zoneId = 61234
        self.manager._testMessenger.send(self.bob.getLogicalZoneChangeEvent(),
                                         [61234, 2000])
        args = self.alice.lastArgsFor('spectateFollow')
        self.assertIsNotNone(args)
        self.assertEqual(args[2], 61234)

    def test_following_stops_after_the_session_ends(self):
        self.manager.stopSpectating(100, 0)
        self.alice.updates = []
        self.bob.zoneId = 2513
        self.manager._testMessenger.send(self.bob.getLogicalZoneChangeEvent(),
                                         [2513, 2000])
        self.assertIsNone(self.alice.lastArgsFor('spectateFollow'))


class HelperTests(unittest.TestCase):
    def test_is_friend_handles_both_row_shapes(self):
        pairs = FakeToon(1, 'A')
        pairs.friendsList = [(7, 0), (8, 1)]
        self.assertTrue(Globals.isFriend(pairs, 7))
        self.assertFalse(Globals.isFriend(pairs, 9))
        bare = FakeToon(2, 'B')
        bare.friendsList = [7, 8]
        self.assertTrue(Globals.isFriend(bare, 8))
        self.assertFalse(Globals.isFriend(bare, 9))

    def test_is_friend_is_safe_on_junk(self):
        self.assertFalse(Globals.isFriend(None, 5))
        empty = FakeToon(3, 'C')
        empty.friendsList = None
        self.assertFalse(Globals.isFriend(empty, 5))
        self.assertFalse(Globals.isFriend(empty, 0))


if __name__ == '__main__':
    unittest.main(verbosity=2)
