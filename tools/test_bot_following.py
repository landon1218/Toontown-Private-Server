"""Offline regression checks for AI Toons following players on foot.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_following.py

Covers the three things players notice about an AI companion:

* it answers when you ask for help, including on a street (where the block is
  split into several DNA visibility zones and equal ``zoneId`` is the wrong
  test for "standing right there");
* it runs to you and keeps running when you pull ahead, instead of blinking
  into place through a teleport hole;
* when it asks *you* for help it invites you along and walks you to the Cog,
  waiting when you fall behind.

The friends-list teleport survives only as the last resort for a player who
cannot be reached on foot at all.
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

# The follow/lead paths read globalClock.getDt() themselves rather than taking
# a step size, so the clock has to actually advance or every bot stands still
# and every "did it run?" check trivially passes for the wrong reason.
globalClock.setMode(ClockObject.MNonRealTime)
globalClock.setDt(0.05)

from toontown.bots import BotBrain
from toontown.bots import BotChat
from toontown.bots import BotManagerAI

NOW = globalClock.getFrameTime()


def tick(seconds=0.05):
    """Advance the shared clock the way a district frame would."""
    globalClock.setDt(seconds)
    globalClock.tick()
    return globalClock.getFrameTime()

PLAYGROUND = 2000
STREET_A1 = 2101        # two visibility zones of one street block
STREET_A2 = 2104
STREET_B1 = 2201        # a different block in the same hood
OTHER_HOOD = 1000


class FakeToon(object):
    def __init__(self, doId, zone, pos=(0.0, 0.0, 0.0)):
        self.doId = doId
        self.zoneId = zone
        self.parentId = 1234
        self.pos = tuple(pos)
        self.h = 0.0
        self.hp = 50
        self.maxHp = 50
        self.battleId = 0
        self.deleted = False
        self.animStates = []
        self.relocations = []
        self.spoken = []

    def getName(self):
        return 'Toon %s' % self.doId

    def getPos(self):
        return self.pos

    def setPos(self, x, y, z):
        self.pos = (x, y, z)

    def setPosHpr(self, x, y, z, h, p, r):
        self.pos = (x, y, z)
        self.h = h

    def getH(self):
        return self.h

    def setH(self, h):
        self.h = h

    def getHp(self):
        return self.hp

    def getMaxHp(self):
        return self.maxHp

    def getBattleId(self):
        return self.battleId

    def isDeleted(self):
        return self.deleted

    def b_setAnimState(self, state, rate=1.0):
        self.animStates.append(state)

    def b_setLocation(self, parentId, zoneId):
        self.zoneId = zoneId
        self.relocations.append(zoneId)

    def b_setParent(self, *a):
        pass

    def b_clearSmoothing(self):
        pass

    def sendCurrentPosition(self):
        pass

    def sendUpdate(self, field, args=()):
        if field == 'setSC':
            self.spoken.append(int(args[0]))


class FakeSuit(object):
    def __init__(self, zoneId, pos=(120.0, 0.0, 0.0)):
        self.doId = 9000 + zoneId
        self.zoneId = zoneId
        self.pos = tuple(pos)

    def getPos(self):
        return self.pos

    def isDeleted(self):
        return False


class FakeLog(object):
    def __init__(self):
        self.lines = []

    def info(self, tag, message):
        self.lines.append((tag, message))

    def debug(self, tag, message):
        self.lines.append((tag, message))

    def warning(self, tag, message):
        self.lines.append((tag, message))


class FakeManager(object):
    """Just enough manager for the follow/lead paths, with real zone logic.

    ``sameLocalArea`` is deliberately the real BotManagerAI implementation:
    it is the thing under test for "does the bot notice you are right there".
    """

    sameLocalArea = BotManagerAI.BotManagerAI.sameLocalArea
    _BotManagerAI__sameStreetBranch = (
        BotManagerAI.BotManagerAI._BotManagerAI__sameStreetBranch)
    _BotManagerAI__canonicalStreetBranch = staticmethod(
        BotManagerAI.BotManagerAI._BotManagerAI__canonicalStreetBranch)
    canonicalStreetBranch = BotManagerAI.BotManagerAI.canonicalStreetBranch
    isStreetZone = staticmethod(BotManagerAI.BotManagerAI.isStreetZone)

    def __init__(self, routable=True, friends=True):
        self.routable = routable
        self.friends = friends
        self.wantHelpRequests = True
        self.helpRequestChance = 1.0
        self.helpResponseTimeout = 10.0
        self.wantBotHealing = False
        self.companionSessionSeconds = 900.0
        self.companionFollowDistance = 8.0
        self.companionCatchupDistance = 70.0
        self.whispers = []

        class Air(object):
            doId2do = {}
            suitPlanners = {}

        self.air = Air()

    # -- routing ---------------------------------------------------------
    def streetRoute(self, branch, fromPos, toPos, toZone=None):
        if not self.routable:
            return None
        return [(toZone, (toPos[0], toPos[1], toPos[2]))]

    def streetExitRoute(self, branch, fromPos, preferredZone=None):
        if not self.routable:
            return None
        exitPos = (fromPos[0] - 100.0, fromPos[1], fromPos[2])
        return ([(branch + 1, exitPos)], branch + 1, exitPos)

    def streetPatrolEntry(self, branch, preferredZone=None):
        if not self.routable:
            return None
        spawn = (-100.0, 0.0, 0.0)
        return (branch + 1, spawn, [(branch + 1, spawn)])

    def streetBattlePos(self, suit):
        return suit.getPos()

    def zoneConfigFor(self, zoneId):
        return {}

    def isPublicZone(self, zoneId):
        return True

    # -- social ----------------------------------------------------------
    def areFriends(self, botId, playerId):
        return self.friends

    def claimCompanion(self, brain, playerId):
        return True

    def befriendCompanionPlayer(self, brain, playerId):
        # Agreeing to follow makes them friends -- unless friendship is
        # impossible in this fixture (``friends=False`` stands in for a full
        # list / no FriendManager), which is exactly the "stranger" case that
        # must still fall back to the cannot-reach reply.
        if not self.friends:
            return False
        self.friends = True
        return True

    def releaseCompanion(self, brain=None, playerId=0):
        pass

    def sendSpeedChatWhisper(self, toon, playerId, msgId):
        self.whispers.append((playerId, msgId))
        return True

    def findCompanionBuildingElevator(self, playerId, botToon):
        return None

    def cancelPlayerHelpRequest(self, brain, playerId=None, cooldown=True):
        return 0

    def releaseBotHelper(self, brain):
        return None

    def registerPlayerHelpRequest(self, brain, playerId, timeout=None):
        return True

    def findNearbyRealPlayer(self, brain, excludeIds=None):
        return self.air.doId2do.get(self.nearbyPlayerId)

    nearbyPlayerId = 0


class FakeWalker(object):
    """Kinematics only: turn and translate, exactly as BotWalker would."""

    def __init__(self, toon):
        from otp.otpbase import OTPGlobals
        self.globals = OTPGlobals
        self.toon = toon
        self.destroyed = False
        self.forward = False
        self.turnLeft = False
        self.turnRight = False
        self.speedScale = 1.0
        self.turnScale = 1.0
        # BotBrain checks this before offering a running jump.
        self.jumping = False

    def beginJump(self, force=None):
        return False

    def destroy(self):
        self.destroyed = True

    def setInputs(self, forward=False, reverse=False, turnLeft=False,
                  turnRight=False, speedScale=1.0, turnScale=1.0):
        self.forward = bool(forward)
        self.turnLeft = bool(turnLeft)
        self.turnRight = bool(turnRight)
        self.speedScale = float(speedScale)
        self.turnScale = float(turnScale)

    def step(self, dt):
        heading = self.toon.getH()
        if self.turnLeft:
            heading += self.globals.ToonRotateSpeed * self.turnScale * dt
        elif self.turnRight:
            heading -= self.globals.ToonRotateSpeed * self.turnScale * dt
        self.toon.setH(heading)
        if not self.forward:
            return
        distance = self.globals.ToonForwardSpeed * self.speedScale * dt
        radians = math.radians(heading)
        x, y, z = self.toon.getPos()
        self.toon.setPos(x - math.sin(radians) * distance,
                         y + math.cos(radians) * distance, z)


def makeBrain(manager, zone=STREET_A1, pos=(0.0, 0.0, 0.0), botId=100000001):
    from toontown.bots import BotPersonality
    brain = BotBrain.BotBrain.__new__(BotBrain.BotBrain)
    brain.manager = manager
    brain.toon = FakeToon(botId, zone, pos)
    brain.log = FakeLog()
    brain.started = True
    brain.state = 'idle'
    # Away-from-keyboard and movement-texture state (see BotBrain).
    brain.afkUntil = 0.0
    brain.afkAbandoned = False
    brain.nextJumpAt = 0.0
    brain.routePauseUntil = 0.0
    brain.nextRoutePauseAt = 0.0
    brain.homeZone = PLAYGROUND
    brain.walker = FakeWalker(brain.toon)

    brain.personality = dict(BotPersonality.profileFor(botId))
    brain.personality['sprintChance'] = 0.0
    brain.runSpeedScale = 1.0
    brain.strollSpeedScale = 0.6
    brain.turnSpeedScale = 1.0
    brain.turnDeadZone = 5.0
    brain.turnInPlaceAngle = 90.0
    brain.streetLaneSign = 1.0
    brain.sprintStaminaMax = 6.0
    brain.sprintStamina = 6.0
    brain.sprintActive = False
    brain.sprintExhausted = False
    brain.sprintBurstUntil = 0.0
    brain.sprintDecisionAt = 0.0
    brain.sprintLastUpdate = 0.0

    brain.localNavKey = None
    brain.localNavTarget = None
    brain.localNavBestDistance = float('inf')
    brain.localNavLastProgressAt = 0.0
    brain.localNavRecoveryCount = 0
    brain.recoveryStage = None
    brain.recoveryOwner = None
    brain.recoveryUntil = 0.0
    brain.recoveryTurnLeft = False

    brain.huntBranch = None
    brain.huntSpec = None
    brain.huntSuit = None
    brain.huntTarget = None
    brain.huntRoute = None
    brain.huntLeg = 0
    brain.huntLegSkips = 0
    brain.huntZone = None
    brain.huntRetargetAt = 0.0
    brain.huntUntil = NOW + 600.0
    brain.huntPending = None
    brain.huntRerouted = False
    brain.huntBuildingSpec = None
    brain.assistingBattle = False
    brain.pois = {}
    brain.nodes = []
    brain.tripLegs = []
    brain.tripPoiName = None
    brain.taskPoiName = None
    brain.onFinalTripLeg = False
    brain.walkerCollisionZone = None
    brain.walkerZoneId = zone
    brain.patrolUntil = 0.0
    brain.patrolArrived = False
    brain.patrolEmoteAt = 0.0
    brain.patrolEmoteSent = False
    brain.streetTourUntil = 0.0
    brain.healCooldownUntil = 0.0
    brain.visitReturnZone = None
    brain.idleEmoteAt = 0.0
    brain.idleEmoteUntil = 0.0
    brain.idleSitStage = None
    brain.idleSitStageUntil = 0.0

    brain.helpAttempted = False
    brain.helpRolled = False
    brain.helpWanted = False
    brain.helpScanAt = 0.0
    brain.helpStage = None
    brain.helpUntil = 0.0
    brain.helpPlayerId = None
    brain.helpSuit = None
    brain.helpRequester = None
    brain.helpReturnH = None
    brain.helpLeadUntil = 0.0
    brain.helpLeadNudgeAt = 0.0
    brain.helpLeadWaiting = False
    brain.helpRunRoute = None
    brain.helpRunLeg = 0
    brain.helpRunBattleId = 0
    brain.helpRunDeadline = 0.0
    brain.battleJoinScanAt = 0.0

    brain.companionPlayerId = 0
    brain.companionStage = None
    brain.companionUntil = 0.0
    brain.companionStageUntil = 0.0
    brain.companionMissingSince = 0.0
    brain.companionRecallAt = 0.0
    brain.companionPaused = False
    brain.companionBattle = False
    brain.companionBuilding = False
    brain.companionWaitingZone = 0
    brain.companionRoute = None
    brain.companionRouteLeg = 0
    brain.companionRouteTarget = None
    brain.companionRepathAt = 0.0
    brain.companionCrossStage = None
    brain.companionCrossBranch = None
    brain.companionCrossRoute = None
    brain.companionCrossLeg = 0
    brain.companionCrossDeadline = 0.0
    brain.companionFarSince = 0.0
    brain.companionStuckSince = 0.0

    brain.needsHealing = lambda: False

    def rebuildWalker(recoverSpawn=False, _brain=brain):
        if _brain.walker is None or _brain.walker.destroyed:
            _brain.walker = FakeWalker(_brain.toon)
        return True

    brain._BotBrain__rebuildWalkerForZone = rebuildWalker
    brain._BotBrain__resumeLocomotion = lambda: None
    brain._BotBrain__sendEmote = lambda index: None
    brain._BotBrain__returnToPlayground = lambda restoreLaff=False: None
    brain._BotBrain__reacquireOrLeave = lambda now: None
    return brain


def addPlayer(manager, doId=100000900, zone=STREET_A1, pos=(0.0, 0.0, 0.0)):
    player = FakeToon(doId, zone, pos)
    manager.air.doId2do[doId] = player
    return player


def teleported(brain):
    return 'TeleportOut' in brain.toon.animStates


# ------------------------------------------------------------------ #
# "Standing right there" across street visibility zones


def test_same_local_area_spans_visgroups():
    mgr = FakeManager()
    bot = FakeToon(1, STREET_A1)
    player = FakeToon(2, STREET_A2)
    assert mgr.sameLocalArea(bot, player), 'one block, two visibility zones'

    player.zoneId = STREET_B1
    assert not mgr.sameLocalArea(bot, player), 'a different block is not here'

    bot.zoneId = player.zoneId = PLAYGROUND
    assert mgr.sameLocalArea(bot, player), 'same playground zone'

    player.parentId = 999
    assert not mgr.sameLocalArea(bot, player), 'a different district is not here'
    print('sameLocalArea: OK (spans visgroups, stops at the block)')


# ------------------------------------------------------------------ #
# Answering a player's call for help


def test_companion_starts_without_teleporting():
    """A bot in the next visibility zone runs over; it does not blink."""
    mgr = FakeManager()
    brain = makeBrain(mgr, zone=STREET_A1, pos=(0.0, 0.0, 0.0))
    player = addPlayer(mgr, zone=STREET_A2, pos=(40.0, 0.0, 0.0))

    assert brain.beginCompanion(player.doId, source='summon')
    assert brain.state == 'companion'
    assert brain.companionStage == 'following', brain.companionStage
    assert not teleported(brain), 'no teleport to reach the same block'
    print('companion start: OK (follows on foot from the next visgroup)')


def test_companion_runs_to_catch_up():
    """Falling behind makes the bot run, not teleport."""
    mgr = FakeManager()
    brain = makeBrain(mgr, zone=STREET_A1, pos=(0.0, 0.0, 0.0))
    player = addPlayer(mgr, zone=STREET_A1, pos=(120.0, 0.0, 0.0))
    assert brain.beginCompanion(player.doId, source='summon')

    start = brain.toon.getPos()
    for _ in range(400):
        brain._BotBrain__thinkCompanion(tick())
    moved = math.hypot(brain.toon.getPos()[0] - start[0],
                       brain.toon.getPos()[1] - start[1])

    assert not teleported(brain), 'a 120-unit gap is a run, not a teleport'
    assert moved > 20.0, 'actually covered ground (%.1f)' % moved
    gap = math.hypot(player.getPos()[0] - brain.toon.getPos()[0],
                     player.getPos()[1] - brain.toon.getPos()[1])
    assert gap <= mgr.companionFollowDistance + 4.0, 'caught up (%.1f)' % gap
    print('companion catch-up: OK (ran %.0f units, no teleport)' % moved)


def test_companion_can_last_until_dismissed():
    """A zero duration means friendship recruitment has no timer."""
    mgr = FakeManager()
    mgr.companionSessionSeconds = 0.0
    player = addPlayer(mgr, pos=(0.0, 0.0, 0.0))
    brain = makeBrain(mgr, pos=(4.0, 0.0, 0.0))
    assert brain.beginCompanion(player.doId, source='friend')
    assert brain.companionUntil == 0.0
    brain._BotBrain__thinkCompanion(NOW + 1000000.0)
    assert brain.companionPlayerId == player.doId
    print('companion lifetime: OK (zero means until dismissed)')


def test_companion_crosses_on_foot_not_by_teleport():
    """A player on another block is followed through the tunnel, on foot."""
    mgr = FakeManager()
    brain = makeBrain(mgr, zone=STREET_A1, pos=(0.0, 0.0, 0.0))
    brain.huntBranch = 2100
    player = addPlayer(mgr, zone=STREET_B1, pos=(0.0, 0.0, 0.0))
    assert brain.beginCompanion(player.doId, source='summon')

    assert brain._BotBrain__catchUpToCompanion(globalClock.getFrameTime(),
                                               player)
    assert brain.companionStage == 'crossing', brain.companionStage
    assert brain.companionCrossStage == 'toExit', brain.companionCrossStage
    assert not teleported(brain), 'runs to the tunnel instead of teleporting'
    print('companion crossing: OK (runs to the tunnel for another block)')


def test_unreachable_player_uses_friend_teleport():
    """Another hood has nothing to run along; friends may still teleport."""
    mgr = FakeManager(friends=True)
    brain = makeBrain(mgr, zone=STREET_A1)
    player = addPlayer(mgr, zone=OTHER_HOOD)
    assert brain.beginCompanion(player.doId, source='chat')

    assert brain._BotBrain__catchUpToCompanion(globalClock.getFrameTime(),
                                               player)
    assert teleported(brain), 'the last resort is still available to friends'
    print('unreachable player: OK (friends-list teleport as last resort)')


def test_unreachable_stranger_is_not_teleported():
    """A bot that is not your friend has no player-legal way to reach you."""
    mgr = FakeManager(friends=False)
    brain = makeBrain(mgr, zone=STREET_A1)
    player = addPlayer(mgr, zone=OTHER_HOOD)
    assert brain.beginCompanion(player.doId, source='chat')

    brain._BotBrain__catchUpToCompanion(globalClock.getFrameTime(), player)
    assert not teleported(brain), 'no teleport without a friendship'
    assert brain.companionPlayerId == 0, 'the session ended instead'
    said = [msgId for _playerId, msgId in mgr.whispers]
    assert any(msgId in BotChat._HELP_REPLY_IDS['cannotReach']
               for msgId in said), said
    print('unreachable stranger: OK (says it cannot make it, stays put)')


# ------------------------------------------------------------------ #
# The bot asking a player, then walking them to the Cog


def test_help_request_waits_for_a_player():
    """An empty street must not burn the one request the bot gets per Cog."""
    mgr = FakeManager()
    mgr.nearbyPlayerId = 0
    brain = makeBrain(mgr, zone=STREET_A1)
    brain.huntSuit = FakeSuit(STREET_A1)

    assert not brain._BotBrain__tryBeginHelpRequest(), 'nobody to ask'
    assert not brain.helpAttempted, 'the attempt stays open for later'

    player = addPlayer(mgr, zone=STREET_A1, pos=(10.0, 0.0, 0.0))
    mgr.nearbyPlayerId = player.doId
    brain.helpScanAt = 0.0
    assert brain._BotBrain__tryBeginHelpRequest(), 'asks once someone is here'
    assert brain.state == 'askHelp'
    assert brain.helpAttempted, 'and only asks once'
    print('help request: OK (waits for a player instead of wasting the ask)')


def test_yes_from_far_away_leads_the_player():
    """A Cog up the block means "follow me", not a solo fight."""
    mgr = FakeManager()
    brain = makeBrain(mgr, zone=STREET_A1, pos=(0.0, 0.0, 0.0))
    player = addPlayer(mgr, zone=STREET_A1, pos=(10.0, 0.0, 0.0))
    mgr.nearbyPlayerId = player.doId
    brain.huntBranch = 2100
    brain.huntSuit = FakeSuit(STREET_A1, pos=(150.0, 0.0, 0.0))
    brain.huntTarget = (150.0, 0.0, 0.0)
    assert brain._BotBrain__tryBeginHelpRequest()

    brain.handlePlayerHelpResponse(player.doId, True, 'speedchat')
    assert brain.helpStage == 'lead', brain.helpStage
    assert brain.helpPlayerId == player.doId, 'still tracking who is coming'
    assert any(msgId in BotChat._HELP_REPLY_IDS['followMe']
               for msgId in brain.toon.spoken), brain.toon.spoken
    assert brain.toon.relocations == [], 'no pop toward the Cog'
    print('lead on yes: OK (says follow me, walks instead of popping)')


def test_yes_at_the_cog_fights_immediately():
    """Standing on the Cog already: there is nothing to lead."""
    mgr = FakeManager()
    brain = makeBrain(mgr, zone=STREET_A1, pos=(0.0, 0.0, 0.0))
    player = addPlayer(mgr, zone=STREET_A1, pos=(5.0, 0.0, 0.0))
    mgr.nearbyPlayerId = player.doId
    brain.huntBranch = 2100
    brain.huntSuit = FakeSuit(STREET_A1, pos=(8.0, 0.0, 0.0))
    brain.huntTarget = (8.0, 0.0, 0.0)
    assert brain._BotBrain__tryBeginHelpRequest()

    brain.handlePlayerHelpResponse(player.doId, True, 'speedchat')
    assert brain.helpStage == 'playerAccepted', brain.helpStage
    print('yes at the cog: OK (fights here, no pointless walk)')


def test_leader_waits_when_the_player_lags():
    """The bot stops and waits rather than leaving its helper behind."""
    mgr = FakeManager()
    brain = makeBrain(mgr, zone=STREET_A1, pos=(0.0, 0.0, 0.0))
    player = addPlayer(mgr, zone=STREET_A1, pos=(10.0, 0.0, 0.0))
    mgr.nearbyPlayerId = player.doId
    suit = FakeSuit(STREET_A1, pos=(150.0, 0.0, 0.0))
    brain.huntBranch = 2100
    brain.huntSuit = suit
    brain.huntTarget = (150.0, 0.0, 0.0)
    assert brain._BotBrain__tryBeginHelpRequest()
    brain.handlePlayerHelpResponse(player.doId, True, 'speedchat')
    assert brain.helpStage == 'lead'

    # The player stays put; the bot must notice the gap and hold.
    player.pos = (-60.0, 0.0, 0.0)
    brain._BotBrain__thinkLeadPlayer(globalClock.getFrameTime(), suit)
    assert brain.helpLeadWaiting, 'stopped for the Toon it invited'

    held = brain.toon.getPos()
    brain._BotBrain__thinkLeadPlayer(globalClock.getFrameTime(), suit)
    assert brain.toon.getPos() == held, 'stayed put while waiting'

    # Once they catch up the bot sets off again.
    player.pos = (brain.toon.getPos()[0] + 4.0, brain.toon.getPos()[1], 0.0)
    brain._BotBrain__thinkLeadPlayer(globalClock.getFrameTime(), suit)
    assert not brain.helpLeadWaiting, 'resumed once they closed the gap'
    print('leading: OK (waits for a lagging player, then carries on)')


def test_lead_ends_if_the_player_leaves():
    mgr = FakeManager()
    brain = makeBrain(mgr, zone=STREET_A1, pos=(0.0, 0.0, 0.0))
    player = addPlayer(mgr, zone=STREET_A1, pos=(10.0, 0.0, 0.0))
    mgr.nearbyPlayerId = player.doId
    suit = FakeSuit(STREET_A1, pos=(150.0, 0.0, 0.0))
    brain.huntBranch = 2100
    brain.huntSuit = suit
    brain.huntTarget = (150.0, 0.0, 0.0)
    assert brain._BotBrain__tryBeginHelpRequest()
    brain.handlePlayerHelpResponse(player.doId, True, 'speedchat')

    player.zoneId = STREET_B1        # walked off to another block
    brain._BotBrain__thinkLeadPlayer(globalClock.getFrameTime(), suit)
    assert brain.helpStage != 'lead', 'stopped leading nobody'
    assert brain.state == 'hunt', brain.state
    print('lead abandoned: OK (player left, bot gets on with the Cog)')


# ------------------------------------------------------------------ #
# Bot helpers run to the battle


def test_helper_runs_instead_of_appearing():
    """A reserved helper routes to the battle; it is not placed in it."""
    mgr = FakeManager()
    requester = makeBrain(mgr, zone=STREET_A1, pos=(150.0, 0.0, 0.0),
                          botId=100000001)
    requester.huntBranch = 2100
    requester.huntTarget = (150.0, 0.0, 0.0)
    helper = makeBrain(mgr, zone=STREET_A1, pos=(0.0, 0.0, 0.0),
                       botId=100000002)
    helper.state = 'helpReserved'
    helper.helpRequester = requester

    suit = FakeSuit(STREET_A1, pos=(150.0, 0.0, 0.0))

    class FakeBattle(object):
        doId = 4242
        zoneId = STREET_A1
        toons = []

        def toonCanJoin(self):
            return True

    assert helper.runToHelpBattle(requester, suit, FakeBattle())
    assert helper.state == 'helpRun', helper.state
    assert helper.helpRunRoute, 'has a walking route to the battle'
    assert helper.toon.relocations == [], 'no relocation on setting off'
    assert not teleported(helper), 'no teleport hole'
    print('bot helper: OK (runs the street to the battle)')


def test_helper_needs_a_walkable_route():
    """No route means no helper -- never a teleport onto the battle cell."""
    mgr = FakeManager(routable=False)
    requester = makeBrain(mgr, zone=STREET_A1, pos=(150.0, 0.0, 0.0),
                          botId=100000001)
    requester.huntBranch = 2100
    requester.huntTarget = (150.0, 0.0, 0.0)
    helper = makeBrain(mgr, zone=STREET_A1, pos=(0.0, 0.0, 0.0),
                       botId=100000002)
    helper.state = 'helpReserved'
    helper.helpRequester = requester

    class FakeBattle(object):
        doId = 4242
        zoneId = STREET_A1
        toons = []

        def toonCanJoin(self):
            return True

    assert not helper.runToHelpBattle(requester, FakeSuit(STREET_A1),
                                      FakeBattle())
    assert helper.toon.relocations == [], 'declined, did not relocate'
    print('unwalkable helper: OK (declines instead of teleporting)')


# ------------------------------------------------------------------ #
# Chat


def test_help_intent_has_a_real_answer():
    """A call for help must never fall through to the "Huh?" shrug."""
    reply = BotChat.responseSpeedChat(BotChat.Intent.HELP, {})
    assert reply not in BotChat._STOCK_REPLY_IDS[BotChat.Intent.UNKNOWN], reply
    assert reply in BotChat._STOCK_REPLY_IDS[BotChat.Intent.HELP], reply
    print('help reply: OK (answers instead of shrugging)')


if __name__ == '__main__':
    test_same_local_area_spans_visgroups()
    test_companion_starts_without_teleporting()
    test_companion_runs_to_catch_up()
    test_companion_can_last_until_dismissed()
    test_companion_crosses_on_foot_not_by_teleport()
    test_unreachable_player_uses_friend_teleport()
    test_unreachable_stranger_is_not_teleported()
    test_help_request_waits_for_a_player()
    test_yes_from_far_away_leads_the_player()
    test_yes_at_the_cog_fights_immediately()
    test_leader_waits_when_the_player_lags()
    test_lead_ends_if_the_player_leaves()
    test_helper_runs_instead_of_appearing()
    test_helper_needs_a_walkable_route()
    test_help_intent_has_a_real_answer()
    print('\nAll bot following checks passed.')
