"""Offline regression checks for a player gathering more than one AI Toon.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_companion_party.py

Recruiting an AI Toon is spelled "become its friend", so the friend-request
answer *is* the recruitment answer.  A player who already had one companion
used to get "no" from every other bot forever, which made a solo Cog-building
run impossible.  A player may now gather ``bot-companion-max`` Toons -- three
by default, filling an elevator alongside them -- while each bot still follows
exactly one player.

These call the real BotManagerAI roster/decision methods against a minimal
stand-in for the district, so the guards themselves are what is under test.
"""

import os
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


builtins.simbase = _SimBase()
builtins.base = _SimBase()
builtins.globalClock = ClockObject.getGlobalClock()

from toontown.bots.BotManagerAI import BotManagerAI
from toontown.bots import BotChat


class _Log(object):
    def info(self, *args):
        pass

    def warning(self, *args):
        pass

    debug = info


class _Brain(object):
    """Just enough companion surface for the manager's bookkeeping."""

    def __init__(self, botId, afk=False):
        self.toon = _Toon(botId)
        self.afk = afk
        self.calls = []

    def isAfk(self):
        return self.afk

    def resumeCompanion(self, playerId, recall=False):
        self.calls.append(('resume', playerId))
        return True

    def pauseCompanion(self, playerId):
        self.calls.append(('pause', playerId))
        return True

    def endCompanion(self, playerId=0, reason='ended', say=False):
        self.calls.append(('end', playerId))
        return True


class _Toon(object):
    def __init__(self, doId):
        self.doId = doId

    def getName(self):
        return 'Bot%s' % self.doId


def _manager(companionMax=3):
    """A BotManagerAI carrying only the state the companion code touches."""
    mgr = BotManagerAI.__new__(BotManagerAI)
    mgr.log = _Log()
    mgr.wantCompanions = True
    mgr.companionMax = companionMax
    mgr.friendAcceptChance = 1.0
    mgr.companionByPlayer = {}
    mgr.companionByBot = {}
    mgr.activeBots = {}
    mgr.roster = {}
    return mgr


def _addBots(mgr, *botIds):
    brains = {}
    for botId in botIds:
        brain = _Brain(botId)
        mgr.activeBots[botId] = brain
        brains[botId] = brain
    return brains


PLAYER = 100


def testPartyFillsAndCaps():
    mgr = _manager(companionMax=3)
    brains = _addBots(mgr, 1, 2, 3, 4)
    for botId in (1, 2, 3):
        assert mgr.claimCompanion(brains[botId], PLAYER), (
            'bot %s should have joined the party' % botId)
    assert mgr.companionRoomForPlayer(PLAYER) == 0
    assert not mgr.claimCompanion(brains[4], PLAYER), (
        'a fourth companion must not fit a four-seat elevator')
    assert [b.toon.doId for b in mgr.companionBrainsForPlayer(PLAYER)] == [1, 2, 3]
    # The single-companion accessor still names the longest-serving Toon.
    assert mgr.companionBrainForPlayer(PLAYER).toon.doId == 1
    print('party size: OK (fills to the cap, then stops)')


def testBotFollowsOnlyOnePlayer():
    mgr = _manager()
    brains = _addBots(mgr, 1)
    assert mgr.claimCompanion(brains[1], PLAYER)
    assert not mgr.claimCompanion(brains[1], PLAYER + 1), (
        'one Toon must not trail two players')
    print('exclusivity: OK (a bot follows a single player)')


def testFriendRequestAcceptsUntilPartyIsFull():
    mgr = _manager(companionMax=3)
    brains = _addBots(mgr, 1, 2, 3, 4)
    # This was the reported bug: after the first recruit every other bot said
    # no, so a second helper could never be found.
    for botId in (1, 2, 3):
        _consider, _respond, accept = mgr.decideFriendRequest(PLAYER, botId)
        assert accept, 'bot %s should accept while the party has room' % botId
        assert mgr.claimCompanion(brains[botId], PLAYER)
    _consider, _respond, accept = mgr.decideFriendRequest(PLAYER, 4)
    assert not accept, 'a full party should stop accepting recruits'
    print('friend requests: OK (accepted until the party is full)')


def testFriendRequestStillRefusesTakenAndAfkBots():
    mgr = _manager()
    brains = _addBots(mgr, 1, 2)
    assert mgr.claimCompanion(brains[1], PLAYER + 1)
    _c, _r, accept = mgr.decideFriendRequest(PLAYER, 1)
    assert not accept, 'another player\'s companion must not be poached'
    brains[2].afk = True
    _c, _r, accept = mgr.decideFriendRequest(PLAYER, 2)
    assert not accept, 'an AFK bot must keep saying no'
    print('refusals: OK (taken and AFK bots still decline)')


def testOwnCompanionAlwaysAccepted():
    mgr = _manager()
    brains = _addBots(mgr, 1)
    assert mgr.claimCompanion(brains[1], PLAYER)
    _c, _r, accept = mgr.decideFriendRequest(PLAYER, 1)
    assert accept, 'a player must always be able to friend their own companion'
    print('own companion: OK (friend request never bounces)')


def testCommandsReachTheWholeParty():
    mgr = _manager()
    brains = _addBots(mgr, 1, 2, 3)
    for botId in (1, 2, 3):
        mgr.claimCompanion(brains[botId], PLAYER)
    assert mgr.handleCompanionCommand(PLAYER, BotChat.Intent.COMPANION_WAIT)
    for botId in (1, 2, 3):
        assert ('pause', PLAYER) in brains[botId].calls, (
            'bot %s missed the wait order' % botId)
    # Naming one Toon in a whisper still speaks to that Toon alone.
    assert mgr.handleCompanionCommand(
        PLAYER, BotChat.Intent.COMPANION_LEAVE, preferredBotId=2)
    assert ('end', PLAYER) in brains[2].calls
    assert ('end', PLAYER) not in brains[1].calls
    print('party commands: OK (all together, or one by name)')


def testDepartedBotsFreeTheirSlot():
    mgr = _manager(companionMax=3)
    brains = _addBots(mgr, 1, 2, 3, 4)
    for botId in (1, 2, 3):
        mgr.claimCompanion(brains[botId], PLAYER)
    # Bots log off on their own schedule; the slot must come back with them.
    del mgr.activeBots[2]
    assert mgr.companionRoomForPlayer(PLAYER) == 1
    assert 2 not in mgr.companionByBot, 'the departed bot stayed reserved'
    assert mgr.claimCompanion(brains[4], PLAYER)
    assert [b.toon.doId for b in mgr.companionBrainsForPlayer(PLAYER)] == [1, 3, 4]
    print('logoff: OK (a departed companion frees its slot)')


def testReleaseDropsOneOrAll():
    mgr = _manager()
    brains = _addBots(mgr, 1, 2, 3)
    for botId in (1, 2, 3):
        mgr.claimCompanion(brains[botId], PLAYER)
    mgr.releaseCompanion(brains[2])
    assert [b.toon.doId for b in mgr.companionBrainsForPlayer(PLAYER)] == [1, 3]
    assert 2 not in mgr.companionByBot
    mgr.releaseCompanion(playerId=PLAYER)
    assert mgr.companionBrainsForPlayer(PLAYER) == []
    assert mgr.companionByBot == {}, 'cleanup left a bot reserved'
    print('release: OK (one dismissal, or the whole party)')


def main():
    testPartyFillsAndCaps()
    testBotFollowsOnlyOnePlayer()
    testFriendRequestAcceptsUntilPartyIsFull()
    testFriendRequestStillRefusesTakenAndAfkBots()
    testOwnCompanionAlwaysAccepted()
    testCommandsReachTheWholeParty()
    testDepartedBotsFreeTheirSlot()
    testReleaseDropsOneOrAll()
    print('\nAll bot companion party checks passed.')


if __name__ == '__main__':
    main()
