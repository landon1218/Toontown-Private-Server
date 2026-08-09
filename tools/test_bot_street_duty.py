"""Offline regression checks for bot street duty (playground/street balance).

Run with the game's Panda python; starts no server, socket, or district:

    B:\Panda3D-1.11.0-x64\python\ppython.exe tools\test_bot_street_duty.py

Covers the population director in BotManagerAI (how many bots stay in each
playground and who gets posted out) and the street-tour helpers in BotBrain
(staying out to chain Cog fights instead of walking home after each one).
"""

import math
import os
import random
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

from otp.otpbase import OTPGlobals
from toontown.bots import BotBrain
from toontown.bots import BotQuests
from toontown.bots import BotPersonality
from toontown.bots import BotManagerAI

NOW = globalClock.getFrameTime()


class FakeToon(object):
    def __init__(self, zone=2000):
        self.doId = 100000001
        self.zoneId = zone
        self.parentId = 1234
        self.hp = 50
        self.maxHp = 50
        self.pos = (0.0, 0.0, 0.0)
        self.h = 0.0
        self.relocations = []

    def getName(self):
        return 'Testy Toon'

    def getPos(self):
        return self.pos

    def setPosHpr(self, x, y, z, h, p, r):
        self.pos = (x, y, z)
        self.h = h

    def setPos(self, x, y, z):
        self.pos = (x, y, z)

    def getH(self):
        return self.h

    def setH(self, h):
        self.h = h

    def getHp(self):
        return self.hp

    def getMaxHp(self):
        return self.maxHp

    def b_setLocation(self, parentId, zoneId):
        self.zoneId = zoneId
        self.relocations.append(zoneId)

    def b_setParent(self, *a):
        pass

    def b_clearSmoothing(self):
        pass

    def sendCurrentPosition(self):
        pass


class FakeSuit(object):
    def __init__(self, zoneId, pos=(50.0, 50.0, 0.0)):
        self.doId = 7000 + zoneId
        self.zoneId = zoneId
        self.pos = pos

    def getPos(self):
        return self.pos

    def isDeleted(self):
        return False


class FakeManager(object):
    """Suits keyed by branch; patrol anchors keyed by street zone.

    ``routable`` mirrors a street whose DNA graph can carry the bot to the
    target on foot; when False the manager returns no route, which is how a
    real street with no walkable connection behaves.
    """

    def __init__(self, suits=None, anchors=None, branches=(2100, 2200, 2300),
                 routable=True):
        self.wantBattles = True
        self.huntChance = 0.6
        self.streetTourSeconds = (300.0, 900.0)
        self.suits = suits or {}
        self.anchors = anchors if anchors is not None else {}
        self.branches = list(branches)
        self.routable = routable

    def visitDoorApproach(self, toon, poi, node=None):
        """Every POI in these tests has a reachable door."""
        return (0.0, 0.0, 0.0)

    def streetRoute(self, branch, fromPos, toPos, toZone=None):
        if not self.routable:
            return None
        # Two legs up the block, ending in the target's zone.
        mid = ((fromPos[0] + toPos[0]) / 2.0,
               (fromPos[1] + toPos[1]) / 2.0,
               toPos[2])
        return [(toZone, mid), (toZone, (toPos[0], toPos[1], toPos[2]))]

    def streetApproachRoute(self, branch, toPos, toZone=None, **kwargs):
        if not self.routable:
            return None
        spawn = (toPos[0] - 150.0, toPos[1], toPos[2])
        return (toZone, spawn, self.streetRoute(branch, spawn, toPos,
                                                toZone=toZone))

    def huntBranches(self, hood, location):
        return list(self.branches)

    def findHuntableSuit(self, branch, spec=None):
        entry = self.suits.get(branch)
        if entry is None:
            return None
        if spec is not None and not entry.get('matchesSpec', True):
            return None
        return entry['suit']

    def streetBattlePos(self, suit):
        return (10.0, 20.0, 0.0)

    def streetPatrolAnchor(self, branch, currentZone):
        return self.anchors.get(currentZone)

    def streetPatrolEntry(self, branch, preferredZone=None):
        """A tunnel-side spawn well up the block, plus the run in from it."""
        if not self.routable:
            return None
        cell = self.streetBattlePos(None)
        spawn = (cell[0] - 150.0, cell[1], cell[2])
        zoneId = branch + 1
        return (zoneId, spawn, self.streetRoute(branch, spawn, cell,
                                                toZone=zoneId))

    def streetExitRoute(self, branch, fromPos, preferredZone=None):
        """The reverse trip: a run back to the tunnel end of the block."""
        if not self.routable:
            return None
        exitPos = (fromPos[0] - 150.0, fromPos[1], fromPos[2])
        zoneId = branch + 1
        return (self.streetRoute(branch, fromPos, exitPos, toZone=zoneId),
                zoneId, exitPos)

    def zoneConfigFor(self, zoneId):
        return {}


class FakeWalker(object):
    """Kinematics only, mirroring BotWalker without a collision scene.

    The brain steers by holding player-style inputs and expects the walker to
    turn and translate the avatar; a walker that does not move makes every
    route look like it never finishes.  Speeds match OTPGlobals so arrival
    distances behave the way they do in the district.
    """

    def __init__(self, toon):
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
            heading += OTPGlobals.ToonRotateSpeed * self.turnScale * dt
        elif self.turnRight:
            heading -= OTPGlobals.ToonRotateSpeed * self.turnScale * dt
        self.toon.setH(heading)
        if not self.forward:
            return
        distance = OTPGlobals.ToonForwardSpeed * self.speedScale * dt
        radians = math.radians(heading)
        x, y, z = self.toon.getPos()
        self.toon.setPos(x - math.sin(radians) * distance,
                         y + math.cos(radians) * distance, z)


class FakeLog(object):
    def info(self, *a):
        pass

    def warning(self, *a):
        pass


def makeBrain(manager, zone=2100, homeZone=2000, huntBranch=2100):
    brain = BotBrain.BotBrain.__new__(BotBrain.BotBrain)
    brain.manager = manager
    brain.toon = FakeToon(zone)
    brain.log = FakeLog()
    brain.started = True
    brain.walker = FakeWalker(brain.toon)
    brain.state = 'idle'
    # Away-from-keyboard and movement-texture state (see BotBrain).
    brain.afkUntil = 0.0
    brain.afkAbandoned = False
    brain.nextJumpAt = 0.0
    brain.routePauseUntil = 0.0
    brain.nextRoutePauseAt = 0.0
    brain.homeZone = homeZone
    brain.huntBranch = huntBranch
    brain.huntSpec = None
    brain.huntSuit = None
    brain.huntTarget = None
    brain.huntRoute = None
    brain.huntLeg = 0
    brain.huntZone = None
    brain.huntRetargetAt = 0.0
    brain.huntUntil = 0.0
    brain.huntPending = None
    brain.huntRerouted = False
    brain.huntBuildingSpec = None
    brain.pois = {}
    brain.nodes = []
    brain.taskPoiName = None
    brain.walkerCollisionZone = None
    brain.walkerZoneId = zone
    brain.patrolArrived = False
    brain.patrolEmoteAt = 0.0
    brain.patrolEmoteSent = False
    # Walker construction needs a real collision world; these checks are about
    # where the bot decides to go, so hand back a kinematic walker instead.
    # It must actually be replaced when the brain discards one (entering a
    # street does), or the bot silently stops moving for the rest of the test.
    def rebuildWalker(recoverSpawn=False, _brain=brain):
        if _brain.walker is None or _brain.walker.destroyed:
            _brain.walker = FakeWalker(_brain.toon)
        return True

    brain._BotBrain__rebuildWalkerForZone = rebuildWalker
    brain._BotBrain__resumeLocomotion = lambda: None
    brain._BotBrain__sendEmote = lambda index: None
    brain.runSpeedScale = 1.0
    brain.turnSpeedScale = 1.0
    brain.turnInPlaceAngle = 45.0
    brain.streetLaneSign = 1.0
    brain.strollSpeedScale = 0.55
    brain.turnDeadZone = 5.0
    brain.localNavKey = None
    brain.localNavTarget = None
    brain.localNavBestDistance = float('inf')
    brain.localNavLastProgressAt = 0.0
    brain.localNavRecoveryCount = 0
    brain.recoveryStage = None
    brain.recoveryOwner = None
    brain.recoveryUntil = 0.0
    brain.recoveryTurnLeft = False
    brain.sprintStaminaMax = 6.0
    brain.sprintStamina = 6.0
    brain.sprintActive = False
    brain.sprintExhausted = False
    brain.sprintBurstUntil = 0.0
    brain.sprintDecisionAt = 0.0
    brain.sprintLastUpdate = 0.0
    # The real profile, so a field added to BotPersonality cannot make these
    # checks fail with a KeyError instead of a behavioural assertion.  Sprint
    # is disabled because it only adds noise to arrival-distance checks.
    brain.personality = dict(BotPersonality.profileFor(brain.toon.doId))
    brain.personality['sprintChance'] = 0.0
    brain.streetBattlesThisTour = 0
    brain.streetBattleBreakAt = brain.personality['battleBreakEvery']
    brain.assistingBattle = False
    brain.helpAttempted = False
    brain.helpRolled = False
    brain.helpWanted = False
    brain.helpScanAt = 0.0
    brain.helpStage = None
    brain.helpRequester = None
    brain.tripLegs = []
    brain.tripPoiName = None
    brain.taskPoiName = None
    brain.pois = {}
    brain.onFinalTripLeg = False
    brain.visitReturnZone = None
    brain.streetTourUntil = 0.0
    brain.patrolUntil = 0.0
    brain.healCooldownUntil = 0.0
    return brain


def stay(brain, now=None):
    return brain._BotBrain__tryStayOnStreet(now if now is not None else NOW)


def test_is_at_home():
    mgr = FakeManager()
    brain = makeBrain(mgr, zone=2000)
    assert brain.isAtHome(), 'standing in the playground'
    brain.toon.zoneId = 2100
    assert not brain.isAtHome(), 'out on a street'
    brain.visitReturnZone = 2000
    assert brain.isAtHome(), 'inside a playground shop still counts as home'
    print('isAtHome: OK (playground, street, shop interior)')


def test_ready_gating():
    mgr = FakeManager()
    brain = makeBrain(mgr, zone=2000)
    brain.needsHealing = lambda: False
    assert brain.readyForStreetDuty()

    # An ordinary wandering leg is redirectable: a real player can turn toward
    # a tunnel mid-walk, so the director does not have to wait for the bot to
    # stop before posting it out.
    brain.state = 'move'
    brain.onFinalTripLeg = False
    assert brain.readyForStreetDuty(), 'a plain walking leg can be redirected'

    # The final approach to a door the bot can actually enter is a visible
    # commitment, and is left alone.
    brain.onFinalTripLeg = True
    brain.tripPoiName = 'hq'
    brain.pois = {'hq': {'kind': 'building'}}
    assert not brain.readyForStreetDuty(), 'a door approach is not interrupted'
    brain.pois = {}
    brain.tripPoiName = None
    brain.onFinalTripLeg = False
    brain.state = 'idle'

    brain.huntPending = (2100, None)
    assert not brain.readyForStreetDuty(), 'already queued for a street'
    brain.huntPending = None

    brain.helpStage = 'asking'
    assert not brain.readyForStreetDuty(), 'mid-conversation'
    brain.helpStage = None

    brain.needsHealing = lambda: True
    assert not brain.readyForStreetDuty(), 'low laff heals first'
    brain.needsHealing = lambda: False

    brain.streetTourUntil = NOW + 100
    assert not brain.readyForStreetDuty(), 'already on tour'
    print('readyForStreetDuty: OK (all six gates)')


def test_prefers_current_street():
    """A Cog on the street the bot is already on must not relocate it."""
    mgr = FakeManager(suits={2100: {'suit': FakeSuit(2101)},
                             2200: {'suit': FakeSuit(2201)}})
    brain = makeBrain(mgr, zone=2101, huntBranch=2100)
    brain.needsHealing = lambda: False
    assert stay(brain)
    assert brain.huntBranch == 2100, brain.huntBranch
    assert brain.state == 'hunt'
    assert brain.toon.relocations == [], 'no cross-zone pop when already here'
    print('prefers current street: OK (no relocation)')


def test_patrols_before_switching_streets():
    """No Cog here but a patrol anchor exists -> wait here, do not hop streets."""
    mgr = FakeManager(suits={2200: {'suit': FakeSuit(2201)}},
                      anchors={2101: (5.0, 5.0, 0.0)})
    brain = makeBrain(mgr, zone=2101, huntBranch=2100)
    brain.needsHealing = lambda: False
    assert stay(brain)
    assert brain.huntSuit is None, 'patrolling, no target yet'
    assert brain.patrolUntil > NOW, 'patrol window opened'
    assert brain.huntBranch == 2100, 'stayed on this street'
    assert brain.toon.relocations == [], 'patrol never changes zone'
    print('patrol first: OK (waits on its own street, stays visible)')


def test_never_hops_to_another_street():
    """No Cog and nowhere to patrol here -> go home, never pop to another block.

    A Cog on a different street is not a reason to relocate: a player would
    walk back through this tunnel and pick the other street from the
    playground, so the bot gives up on the street instead and lets the
    population director reassign it once it is home.
    """
    mgr = FakeManager(suits={2200: {'suit': FakeSuit(2201)}}, anchors={})
    brain = makeBrain(mgr, zone=2101, huntBranch=2100)
    brain.needsHealing = lambda: False
    assert not stay(brain), 'gives up the street rather than hopping branches'
    assert brain.huntBranch == 2100, brain.huntBranch
    assert brain.toon.relocations == [], brain.toon.relocations
    print('no street hop: OK (goes home instead of popping to street 2200)')


def test_goes_home_when_hurt():
    mgr = FakeManager(suits={2100: {'suit': FakeSuit(2101)}},
                      anchors={2101: (5.0, 5.0, 0.0)})
    brain = makeBrain(mgr, zone=2101, huntBranch=2100)
    brain.needsHealing = lambda: True
    assert not stay(brain), 'a hurt bot ends the tour and heads home'
    brain.needsHealing = lambda: False
    brain.toon.hp = 0
    assert not stay(brain), 'a defeated bot heads home'
    print('goes home when hurt: OK')


def test_nothing_anywhere_gives_up():
    mgr = FakeManager(suits={}, anchors={})
    brain = makeBrain(mgr, zone=2101, huntBranch=2100)
    brain.needsHealing = lambda: False
    assert not stay(brain), 'no Cogs and no anchor -> go home'
    print('empty hood: OK (falls back to the playground)')


def test_deploy_sets_tour_and_plans():
    mgr = FakeManager(suits={2100: {'suit': FakeSuit(2101)}})
    brain = makeBrain(mgr, zone=2000, huntBranch=None)
    brain.needsHealing = lambda: False
    planned = {}

    def fakePlan(forced=False, preferredBranch=None):
        planned['forced'] = forced
        planned['preferredBranch'] = preferredBranch
        brain.huntPending = (2100, None)
        return True

    brain._BotBrain__tryPlanHunt = fakePlan
    brain._BotBrain__pickNextLeg = lambda *a, **k: None
    assert brain.deployToStreet()
    assert planned['forced'] is True, 'deploy bypasses the huntChance roll'
    assert brain.isOnStreetDuty(), 'tour is live'
    assert brain.streetTourUntil >= NOW + 300.0, 'tour lasts minutes'
    print('deployToStreet: OK (forced plan, multi-minute tour)')


def test_failed_deploy_clears_tour():
    mgr = FakeManager(suits={})
    brain = makeBrain(mgr, zone=2000, huntBranch=None)
    brain.needsHealing = lambda: False
    brain._BotBrain__tryPlanHunt = lambda forced=False, preferredBranch=None: False
    assert not brain.deployToStreet()
    assert not brain.isOnStreetDuty(), 'no phantom tour when nothing was planned'
    print('failed deploy: OK (tour flag cleared)')


def test_recall():
    mgr = FakeManager()
    brain = makeBrain(mgr)
    brain.streetTourUntil = NOW + 500
    assert brain.isOnStreetDuty()
    brain.recallToPlayground()
    assert not brain.isOnStreetDuty()
    print('recall: OK')

# ---------------------------------------------------------------- #
# Population director (BotManagerAI)


class FakeBrain(object):
    def __init__(self, zone, home=True, ready=True, onDuty=False,
                 branch=2100):
        self.homeZone = zone
        self.started = True
        self.state = 'idle'
        self._home = home
        self._ready = ready
        self._duty = onDuty
        # A bot already on duty is assigned to a branch; the director counts
        # per-branch occupancy, so an unassigned street bot is invisible to it.
        self.branch = branch if onDuty else None
        self.deployed = False
        self.recalled = False

    def isAtHome(self):
        return self._home

    def isOnStreetDuty(self):
        return self._duty

    def assignedStreetBranch(self):
        return self.branch if self._duty else None

    def readyForStreetDuty(self):
        return self._ready and self._home

    def deployToStreet(self, preferredBranch=None):
        if not self._ready:
            return False
        self.deployed = True
        self._home = False
        self._duty = True
        self.branch = preferredBranch
        return True

    def recallToPlayground(self):
        self.recalled = True
        self._duty = False
        self.branch = None


def makeManager(targetMin=3, targetMax=5, streetMin=0, streetMax=0):
    mgr = BotManagerAI.BotManagerAI.__new__(BotManagerAI.BotManagerAI)
    mgr.wantBattles = True
    mgr.playgroundTargetMin = targetMin
    mgr.playgroundTargetMax = targetMax
    mgr.playgroundTargets = {}
    mgr.activeBots = {}
    # Street duty skips playground residents in both directions, so the
    # director reads the roster to find out who they are.  These checks are
    # all about the travelling cast, so it stays empty.
    mgr.roster = []
    # Per-branch street targets came after this fixture was first written; the
    # director now fills each branch before it looks at playground surplus.
    mgr.streetTargets = {}
    mgr.streetTargetMin = streetMin
    mgr.streetTargetMax = streetMax
    mgr.streetDirectorReportAt = float('inf')

    class Air(object):
        # huntBranches only offers branches that have a live suit planner, so
        # every playground these checks use needs its three streets present.
        suitPlanners = {hood + street: object()
                        for hood in (1000, 2000, 4000)
                        for street in (100, 200, 300)}

    mgr.air = Air()

    class Log(object):
        def info(self, *a):
            pass

        def warning(self, *a):
            pass

    mgr.log = Log()
    return mgr


def balance(mgr):
    mgr._BotManagerAI__balancePopulation()


def test_surplus_is_sent_out():
    """Playground surplus goes out to the streets, capped per pass."""
    random.seed(1)
    mgr = makeManager(3, 3)
    brains = [FakeBrain(2000) for _ in range(8)]
    mgr.activeBots = {i: b for i, b in enumerate(brains)}
    # Target 3, 8 at home -> surplus 5, and the per-pass cap is 6.
    balance(mgr)
    sent = sum(1 for b in brains if b.deployed)
    assert sent == 5, sent
    balance(mgr)
    assert sum(1 for b in brains if b.deployed) == 5, 'settled at target'
    print('surplus deploy: OK (5 of 8 sent, target 3 held)')


def test_disabled_duty_keeps_free_bots_home():
    """Task-free bots stay in playgrounds when background duty is disabled."""
    mgr = makeManager(3, 3, streetMin=2, streetMax=2)
    mgr.wantStreetDuty = False
    brains = [FakeBrain(2000) for _ in range(8)]
    mgr.activeBots = {i: b for i, b in enumerate(brains)}
    balance(mgr)
    assert not any(b.deployed for b in brains)
    print('disabled duty: OK (free bots remain in the playground)')


def test_surplus_send_is_capped_per_pass():
    """A very crowded playground empties over several passes, not instantly."""
    random.seed(11)
    mgr = makeManager(2, 2)
    brains = [FakeBrain(2000) for _ in range(12)]
    mgr.activeBots = {i: b for i, b in enumerate(brains)}
    balance(mgr)
    first = sum(1 for b in brains if b.deployed)
    assert first == 6, first          # surplus 10, capped at 6 per pass
    balance(mgr)
    assert sum(1 for b in brains if b.deployed) == 10, 'rest follow next pass'
    print('send cap: OK (6 then 4, never all twelve at once)')


def test_never_below_target():
    random.seed(2)
    mgr = makeManager(4, 4)
    brains = [FakeBrain(2000) for _ in range(4)]
    mgr.activeBots = {i: b for i, b in enumerate(brains)}
    balance(mgr)
    assert not any(b.deployed for b in brains), 'at target: nobody leaves'
    print('at target: OK (nobody sent out)')


def test_recall_when_short():
    random.seed(3)
    mgr = makeManager(5, 5)
    home = [FakeBrain(2000) for _ in range(2)]
    away = [FakeBrain(2000, home=False, onDuty=True) for _ in range(4)]
    mgr.activeBots = {i: b for i, b in enumerate(home + away)}
    balance(mgr)
    recalled = sum(1 for b in away if b.recalled)
    assert recalled == 3, recalled   # 2 at home, target 5 -> recall 3
    print('recall when short: OK (3 of 4 street bots recalled)')


def test_unready_bots_are_skipped():
    random.seed(4)
    mgr = makeManager(2, 2)
    brains = ([FakeBrain(2000, ready=False) for _ in range(5)] +
              [FakeBrain(2000, ready=True)])
    mgr.activeBots = {i: b for i, b in enumerate(brains)}
    balance(mgr)
    assert sum(1 for b in brains if b.deployed) == 1, 'only the ready one goes'
    print('unready skipped: OK (busy/low-gag bots stay put)')


def test_zones_are_independent():
    random.seed(5)
    mgr = makeManager(3, 3)
    z2 = [FakeBrain(2000) for _ in range(7)]
    z4 = [FakeBrain(4000) for _ in range(3)]
    mgr.activeBots = {i: b for i, b in enumerate(z2 + z4)}
    balance(mgr)
    # Zone 2000 is 4 over its target of 3; zone 4000 is exactly at target.
    assert sum(1 for b in z2 if b.deployed) == 4, 'crowded zone thins'
    assert not any(b.deployed for b in z4), 'zone at target untouched'
    print('per-zone independence: OK')


def test_steady_state_band():
    """Many passes with a 3..5 band: home count should settle in the band."""
    random.seed(6)
    mgr = makeManager(3, 5)
    brains = [FakeBrain(1000) for _ in range(9)]
    mgr.activeBots = {i: b for i, b in enumerate(brains)}
    for _ in range(12):
        balance(mgr)
    atHome = sum(1 for b in brains if b.isAtHome())
    assert 3 <= atHome <= 5, atHome
    print('steady state: OK (%s of 9 at home, band 3-5, %s on streets)'
          % (atHome, 9 - atHome))

def runToSuit(brain, suit, maxRouteLength=None):
    return brain._BotBrain__runToSuit(suit, maxRouteLength=maxRouteLength)


def followRoute(brain, dt=0.05, steps=1200):
    """Step the route follower until it reports arrival (or gives up).

    ``dt`` is a district frame, not a whole second: the steering holds turn
    inputs for the frame, so a coarse step overshoots the heading by more than
    it can correct and the Toon oscillates on the spot forever.
    """
    for _ in range(steps):
        if brain._BotBrain__followHuntRoute(dt):
            return True
    return False


def test_runs_to_next_cog_without_relocating():
    """Chaining Cogs must walk a route, never pop onto the next battle cell."""
    mgr = FakeManager(suits={2100: {'suit': FakeSuit(2103)}})
    brain = makeBrain(mgr, zone=2101, huntBranch=2100)
    brain.needsHealing = lambda: False
    assert runToSuit(brain, mgr.suits[2100]['suit'])
    assert brain.state == 'hunt'
    assert brain.huntRoute, 'a walking route was planned'
    assert brain.huntLeg == 0, 'starts at the first leg'
    assert brain.toon.relocations == [], 'no teleport when setting off'
    print('runs to next cog: OK (route planned, no relocation)')


def test_route_walk_changes_zone_on_foot():
    """Zone changes happen mid-run, leg by leg, with the bot still moving."""
    mgr = FakeManager(suits={2100: {'suit': FakeSuit(2104)}})
    brain = makeBrain(mgr, zone=2101, huntBranch=2100)
    brain.needsHealing = lambda: False
    assert runToSuit(brain, mgr.suits[2100]['suit'])
    assert brain.toon.zoneId == 2101, 'still on the starting block'
    assert followRoute(brain), 'route completed'
    assert brain.toon.zoneId == 2104, brain.toon.zoneId
    assert brain.toon.relocations == [2104], brain.toon.relocations
    assert brain.huntLeg == len(brain.huntRoute), 'walked every leg'
    print('route walk: OK (crossed into the Cog\'s zone on foot)')


def test_refuses_unwalkable_cog():
    """No route to another zone means no fight -- not a teleport."""
    mgr = FakeManager(suits={2100: {'suit': FakeSuit(2105)}}, routable=False)
    brain = makeBrain(mgr, zone=2101, huntBranch=2100)
    brain.needsHealing = lambda: False
    assert not runToSuit(brain, mgr.suits[2100]['suit'])
    assert brain.toon.relocations == [], 'never falls back to relocating'
    print('unwalkable cog: OK (declined, no teleport fallback)')


def test_refuses_cog_beyond_chase_limit():
    """Straight after a win the bot takes a Cog nearby, not one blocks away."""
    mgr = FakeManager(suits={2100: {'suit': FakeSuit(2106)}})
    brain = makeBrain(mgr, zone=2101, huntBranch=2100)
    brain.needsHealing = lambda: False
    mgr.streetBattlePos = lambda suit: (4000.0, 0.0, 0.0)
    assert not runToSuit(brain, mgr.suits[2100]['suit'],
                         maxRouteLength=BotBrain.MAX_CHASE_DISTANCE)
    assert brain.state != 'hunt', 'left free to do something else'
    print('chase limit: OK (a Cog across the hood is not chased)')


def test_unavailable_building_falls_back_to_cog_task():
    """One blocked task slot must not starve another actionable Cog task."""
    suit = FakeSuit(2101)
    mgr = FakeManager(suits={2100: {'suit': suit}})
    mgr.huntChance = 1.0
    mgr.hasCogBuilding = lambda branch, spec: False
    brain = makeBrain(mgr, zone=2000, huntBranch=None)
    brain.pois = {'tunnel_2100': {'kind': 'tunnel', 'branch': 2100}}
    brain._BotBrain__queueTripToPoi = lambda *args, **kwargs: True

    building = {'complete': False, 'location': 2000}
    ordinary = {'complete': False, 'location': 2000}
    oldBuilding = BotQuests.buildingTaskSpec
    oldCog = BotQuests.cogHuntSpec
    try:
        BotQuests.buildingTaskSpec = lambda toon: building
        BotQuests.cogHuntSpec = lambda toon: ordinary
        planned = brain._BotBrain__tryPlanHunt()
    finally:
        BotQuests.buildingTaskSpec = oldBuilding
        BotQuests.cogHuntSpec = oldCog

    assert planned
    assert brain.huntBuildingSpec is None
    assert brain.huntPending == (2100, ordinary), brain.huntPending
    print('task fallback: OK (unavailable building yields to Cog work)')


def test_enters_street_up_the_block():
    """Stepping out of a tunnel puts the bot back up the block, not on the cell."""
    mgr = FakeManager(suits={2100: {'suit': FakeSuit(2101)}})
    brain = makeBrain(mgr, zone=2000, huntBranch=None)
    brain.needsHealing = lambda: False
    assert brain._BotBrain__enterStreet(2100, None)
    cell = mgr.streetBattlePos(None)
    dist = abs(brain.toon.getPos()[0] - cell[0])
    assert dist > 50.0, 'spawned a run away from the battle cell (%.0f)' % dist
    assert brain.huntRoute, 'runs in along a route'
    assert followRoute(brain), 'route completes at the cell'
    print('street entry: OK (arrives on foot from %.0f units up the block)'
          % dist)


if __name__ == '__main__':
    test_is_at_home()
    test_ready_gating()
    test_runs_to_next_cog_without_relocating()
    test_route_walk_changes_zone_on_foot()
    test_refuses_unwalkable_cog()
    test_refuses_cog_beyond_chase_limit()
    test_unavailable_building_falls_back_to_cog_task()
    test_enters_street_up_the_block()
    test_prefers_current_street()
    test_patrols_before_switching_streets()
    test_never_hops_to_another_street()
    test_goes_home_when_hurt()
    test_nothing_anywhere_gives_up()
    test_deploy_sets_tour_and_plans()
    test_failed_deploy_clears_tour()
    test_recall()
    test_surplus_is_sent_out()
    test_disabled_duty_keeps_free_bots_home()
    test_surplus_send_is_capped_per_pass()
    test_never_below_target()
    test_recall_when_short()
    test_unready_bots_are_skipped()
    test_zones_are_independent()
    test_steady_state_band()
    print('\nAll bot street-duty checks passed.')
