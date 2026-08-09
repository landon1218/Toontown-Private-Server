"""Offline regression checks for entering a Cog building interior.

Run with the game's Panda Python; this starts no district and opens no
sockets::

    ppython tools/test_cog_building_handshake.py

``DistributedSuitInteriorAI`` opens in ``WaitForAllToonsInside`` and leaves it
only when *every* toon in the elevator has sent ``setAvatarJoined``.  Bots have
no client to send it, so ``BotBuildings`` fakes their answer on a short delay.
That works right up until the fake answer does not arrive -- and because this
state had no server-side timer, the building then waited forever: a real player
who boarded with an AI Toon was left sitting in a black interior with no way
out but closing the game.  Solo runs and all-bot runs both looked fine, which
is exactly why it went unnoticed.

These checks drive the real ``DistributedSuitInteriorAI`` (a hand-copied
version of the bookkeeping would drift away from the shipped one) against fake
repository, elevator, and Toon objects, and cover:

  * the ordinary mixed party, in both acknowledgement orders
  * a bot whose acknowledgement never runs -- the reported freeze
  * a client whose ``setAvatarJoined`` never arrives
  * solo and all-bot parties, which must keep working unchanged
"""

import builtins
import os
import sys
import types

from panda3d.core import ClockObject, ConfigVariableBool, ConfigVariableInt
from panda3d.core import ConfigVariableDouble, ConfigVariableString
from direct.directnotify import DirectNotifyGlobal
from direct.task.TaskManagerGlobal import taskMgr

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(REPO)
sys.path.insert(0, REPO)


# --------------------------------------------------------------------- #
# Headless globals the AI modules expect a district to have installed.

class _Config(object):
    def GetBool(self, name, default=0):
        return bool(ConfigVariableBool(name, bool(default)).getValue())

    def GetInt(self, name, default=0):
        return int(ConfigVariableInt(name, default).getValue())

    def GetFloat(self, name, default=0.0):
        return float(ConfigVariableDouble(name, default).getValue())

    def GetString(self, name, default=''):
        return str(ConfigVariableString(name, default).getValue())


class _SimBase(object):
    config = _Config()

    def __getattr__(self, name):
        # Import-time feature flags only (simbase.wantPets and friends).
        return False


class _BBoard(object):
    """ElevatorConstants reads the blackboard as it imports."""

    def __init__(self):
        self._data = {}

    def has(self, key):
        return key in self._data

    def get(self, key, default=None):
        return self._data.get(key, default)

    def post(self, key, value):
        self._data[key] = value


builtins.__dev__ = False
builtins.__astron__ = True
builtins.simbase = _SimBase()
builtins.base = builtins.simbase
# ShowBase registers an atexit hook that calls base.destroy().
builtins.base.destroy = lambda: None
builtins.bboard = _BBoard()
builtins.directNotify = DirectNotifyGlobal.directNotify
builtins.globalClock = ClockObject.getGlobalClock()
# BotBuildings and the elevator AI schedule through the bare global the way a
# district does; this is the real task manager, driven a frame at a time below.
builtins.taskMgr = taskMgr
globalClock.setMode(ClockObject.MNonRealTime)
globalClock.setDt(0.1)

# AIBaseGlobal builds a real AIBase on import, which a test has no business
# doing.  Nothing this file touches comes from it.
sys.modules.setdefault('otp.ai.AIBaseGlobal',
                       types.ModuleType('otp.ai.AIBaseGlobal'))

from toontown.bots import BotBuildings                       # noqa: E402
from toontown.building import DistributedSuitInteriorAI      # noqa: E402

INTERIOR_ZONE = 2717
EXT_ZONE = 2717
DISTRICT_ID = 401000001
INTERIOR_DO_ID = 401004901
BUILDING_ID = 401000817
PLAYER_ID = 100000489
BOT_ID = 100000066
OTHER_BOT_ID = 100000067

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


def tick(seconds=0.5):
    """Advance the clock and run due tasks the way a district frame would."""
    globalClock.setDt(seconds)
    globalClock.tick()
    taskMgr.step()
    return globalClock.getFrameTime()


# --------------------------------------------------------------------- #
# Fakes

class FakeDNA(object):
    def asTuple(self):
        return ('dls', 'ms', 'm', 'm', 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)


class FakeToon(object):
    def __init__(self, doId, name):
        self.doId = doId
        self.name = name
        self.dna = FakeDNA()
        self.parentId = DISTRICT_ID
        self.zoneId = 2700
        self.pos = None
        self.parent = None
        self.deleted = False

    def getName(self):
        return self.name

    def isDeleted(self):
        return self.deleted

    def setPosHpr(self, x, y, z, h, p, r):
        self.pos = (x, y, z, h, p, r)

    def b_setLocation(self, parentId, zoneId):
        self.parentId = parentId
        self.zoneId = zoneId

    def b_setParent(self, parent):
        self.parent = parent

    def b_clearSmoothing(self):
        pass

    def sendCurrentPosition(self):
        pass


class FakeBrain(object):
    def __init__(self):
        self.entered = []
        self.left = []

    def enteredBuilding(self, interiorDoId, zoneId, numFloors):
        self.entered.append((interiorDoId, zoneId, numFloors))

    def leftBuilding(self, interiorDoId, teammates=()):
        self.left.append((interiorDoId, tuple(teammates)))


class FakeBotManager(object):
    def __init__(self, air, botIds):
        self.air = air
        self.activeBots = {}
        for avId in botIds:
            self.activeBots[avId] = FakeBrain()

    def isBot(self, avId):
        return avId in self.activeBots


class FakeDClasses(object):
    """air.dclassesByName -- only the name is ever used off the AI path."""

    def __getitem__(self, key):
        return key


class FakePlanner(object):
    def __init__(self, numFloors):
        self.numFloors = numFloors

    def genFloorSuits(self, floor):
        return {'activeSuits': [], 'reserveSuits': []}


class FakeBuilding(object):
    def __init__(self, numFloors):
        self.planner = FakePlanner(numFloors)
        self.deleted = 0

    def getExteriorAndInteriorZoneId(self):
        return (EXT_ZONE, INTERIOR_ZONE)

    def getDoId(self):
        return BUILDING_ID

    def deleteSuitInterior(self):
        self.deleted += 1


class FakeElevator(object):
    def __init__(self, seats, numFloors):
        self.seats = list(seats)
        self.bldg = FakeBuilding(numFloors)
        self.floors = []

    def d_setFloor(self, floor):
        self.floors.append(floor)


class FakeAir(object):
    def __init__(self, toons, botIds):
        self.districtId = DISTRICT_ID
        self.dclassesByName = FakeDClasses()
        self.doId2do = dict((toon.doId, toon) for toon in toons)
        self.botManager = FakeBotManager(self, botIds)
        self.updates = []
        self.serverEvents = []
        self.sender = 0
        self.__nextDoId = INTERIOR_DO_ID

    def getAvatarExitEvent(self, avId):
        return 'avatarExit-%d' % avId

    def getAvatarIdFromSender(self):
        return self.sender

    def writeServerEvent(self, eventType, *args):
        self.serverEvents.append((eventType, args))

    def generateWithRequired(self, do, parentId, zoneId, optionalFields=[]):
        do.doId = self.__nextDoId
        self.__nextDoId += 1
        do.parentId = parentId
        do.zoneId = zoneId
        self.doId2do[do.doId] = do

    def sendUpdate(self, do, fieldName, args):
        self.updates.append((fieldName, args))

    def sendUpdateToChannel(self, do, channelId, fieldName, args):
        self.updates.append((fieldName, args))


def buildInterior(seatIds, botIds, numFloors=1):
    """Create an interior exactly the way DistributedBuildingAI does."""
    toons = [FakeToon(avId, 'Toon-%d' % avId) for avId in seatIds if avId]
    air = FakeAir(toons, botIds)
    elevator = FakeElevator(seatIds, numFloors)
    interior = DistributedSuitInteriorAI.DistributedSuitInteriorAI(air, elevator)
    # createSuitInterior enters the state *before* generating, so that
    # getState() is already correct in the generate datagram.
    interior.fsm.request('WaitForAllToonsInside')
    interior.generateWithRequired(INTERIOR_ZONE)
    return interior, air, elevator


def stateOf(interior):
    return interior.fsm.getCurrentState().getName()


def sentStates(air):
    return [args[0] for name, args in air.updates if name == 'setState']


def joinAs(interior, air, avId):
    """Deliver a setAvatarJoined the way a real client's update arrives."""
    air.sender = avId
    interior.setAvatarJoined()


def cleanup(interior):
    """Drop the interior's tasks and event hooks between checks."""
    for key in ('botAck-WaitForAllToonsInside', 'botAck-Elevator',
                'botAck-ReservesJoining', 'botBoardInt'):
        BotBuildings.cancel(interior, key)
    interior.timer.stop()
    interior.ignoreAll()


# --------------------------------------------------------------------- #

def testMixedPartyBotAnswersFirst():
    print('\nMixed party, bot acknowledges before the player')
    interior, air, elevator = buildInterior([PLAYER_ID, BOT_ID, None, None],
                                            [BOT_ID])
    bot = air.doId2do[BOT_ID]
    brain = air.botManager.activeBots[BOT_ID]

    check('bot was relocated into the interior zone',
          bot.zoneId == INTERIOR_ZONE,
          'zoneId=%s' % bot.zoneId)
    check('bot brain was told it is inside',
          brain.entered == [(interior.doId, INTERIOR_ZONE, 1)],
          str(brain.entered))

    # The fake acknowledgement lands within BotBuildings.ACK_DELAY.
    for _ in range(6):
        tick(0.3)
    check('bot answered without a client',
          interior.responses.get(BOT_ID) == 1,
          str(interior.responses))
    check('building still waits on the player',
          stateOf(interior) == 'WaitForAllToonsInside', stateOf(interior))

    joinAs(interior, air, PLAYER_ID)
    check('player joining starts the floor',
          stateOf(interior) == 'Elevator', stateOf(interior))
    check('clients were told exactly once',
          sentStates(air).count('Elevator') == 1, str(sentStates(air)))
    cleanup(interior)


def testMixedPartyPlayerAnswersFirst():
    print('\nMixed party, player acknowledges before the bot')
    interior, air, elevator = buildInterior([PLAYER_ID, BOT_ID, None, None],
                                            [BOT_ID])
    joinAs(interior, air, PLAYER_ID)
    check('one answer is not enough',
          stateOf(interior) == 'WaitForAllToonsInside', stateOf(interior))

    for _ in range(6):
        tick(0.3)
    check('the bot answering starts the floor',
          stateOf(interior) == 'Elevator', stateOf(interior))
    cleanup(interior)


def testBotAcknowledgementNeverRuns():
    print('\nMixed party, the bot never answers (the reported freeze)')
    interior, air, elevator = buildInterior([PLAYER_ID, BOT_ID, None, None],
                                            [BOT_ID])
    # Exactly the observed failure: the interior is up, the bot is inside, and
    # its acknowledgement simply never happens.
    BotBuildings.cancel(interior, 'botAck-WaitForAllToonsInside')
    joinAs(interior, air, PLAYER_ID)

    for _ in range(6):
        tick(0.5)
    check('still waiting a few seconds in (no premature start)',
          stateOf(interior) == 'WaitForAllToonsInside', stateOf(interior))

    elapsed = 3.0
    while (stateOf(interior) == 'WaitForAllToonsInside'
           and elapsed < DistributedSuitInteriorAI.WAIT_FOR_ALL_TOONS_INSIDE_TIMEOUT + 10.0):
        tick(0.5)
        elapsed += 0.5

    check('the floor starts anyway instead of hanging forever',
          stateOf(interior) == 'Elevator', stateOf(interior))
    check('it waited out the timeout first',
          elapsed >= DistributedSuitInteriorAI.WAIT_FOR_ALL_TOONS_INSIDE_TIMEOUT,
          'elapsed=%.1fs' % elapsed)
    check('the player was told to ride up',
          'Elevator' in sentStates(air), str(sentStates(air)))
    cleanup(interior)


def testClientNeverJoins():
    print('\nMixed party, the player client never reports inside')
    interior, air, elevator = buildInterior([PLAYER_ID, BOT_ID, None, None],
                                            [BOT_ID])
    elapsed = 0.0
    while (stateOf(interior) == 'WaitForAllToonsInside'
           and elapsed < DistributedSuitInteriorAI.WAIT_FOR_ALL_TOONS_INSIDE_TIMEOUT + 10.0):
        tick(0.5)
        elapsed += 0.5
    check('a silent client cannot strand the bot either',
          stateOf(interior) == 'Elevator', stateOf(interior))
    cleanup(interior)


def testTimeoutDoesNotDisturbANormalRun():
    print('\nThe timeout is stood down once the floor starts')
    interior, air, elevator = buildInterior([PLAYER_ID, BOT_ID, None, None],
                                            [BOT_ID])
    for _ in range(6):
        tick(0.3)
    joinAs(interior, air, PLAYER_ID)
    check('floor started normally', stateOf(interior) == 'Elevator',
          stateOf(interior))

    # The interior owns a single Timer that each waiting state borrows, so the
    # thing to prove is that Elevator took it over rather than inheriting a
    # live WaitForAllToonsInside deadline.
    stale = interior._DistributedSuitInteriorAI__serverAllToonsInsideDone
    check('the entry timeout no longer owns the timer',
          interior.timer.callback != stale,
          repr(getattr(interior.timer.callback, '__name__', '?')))

    # Run on well past where the entry timeout would have fired, but stop short
    # of the stock Elevator timer so only that one deadline is under test.
    elevatorTimeout = (DistributedSuitInteriorAI.BattleBase.ELEVATOR_T
                       + DistributedSuitInteriorAI.ElevatorData[
                           DistributedSuitInteriorAI.ELEVATOR_NORMAL]['openTime']
                       + DistributedSuitInteriorAI.BattleBase.SERVER_BUFFER_TIME)
    elapsed = 0.0
    while elapsed < elevatorTimeout - 1.0:
        tick(0.5)
        elapsed += 0.5
    check('nothing re-broadcast a second start',
          sentStates(air).count('Elevator') == 1, str(sentStates(air)))
    check('the floor is still riding up', stateOf(interior) == 'Elevator',
          stateOf(interior))
    cleanup(interior)


def testSoloPlayerUnchanged():
    print('\nSolo player (no bots) behaves exactly as before')
    interior, air, elevator = buildInterior([PLAYER_ID, None, None, None], [])
    check('no bot bookkeeping was scheduled', interior._botToonIds() == [],
          str(interior._botToonIds()))
    joinAs(interior, air, PLAYER_ID)
    check('floor starts the instant the only toon reports in',
          stateOf(interior) == 'Elevator', stateOf(interior))
    cleanup(interior)


def testAllBotPartyUnchanged():
    print('\nAll-bot party still starts on the faked answers alone')
    interior, air, elevator = buildInterior(
        [BOT_ID, OTHER_BOT_ID, None, None], [BOT_ID, OTHER_BOT_ID])
    for _ in range(6):
        tick(0.3)
    check('floor starts with no client involved at all',
          stateOf(interior) == 'Elevator', stateOf(interior))
    check('both bots were moved into the interior',
          (air.doId2do[BOT_ID].zoneId == INTERIOR_ZONE
           and air.doId2do[OTHER_BOT_ID].zoneId == INTERIOR_ZONE),
          '%s / %s' % (air.doId2do[BOT_ID].zoneId,
                       air.doId2do[OTHER_BOT_ID].zoneId))
    cleanup(interior)


def main():
    print('Cog building interior handshake checks')
    testMixedPartyBotAnswersFirst()
    testMixedPartyPlayerAnswersFirst()
    testBotAcknowledgementNeverRuns()
    testClientNeverJoins()
    testTimeoutDoesNotDisturbANormalRun()
    testSoloPlayerUnchanged()
    testAllBotPartyUnchanged()

    print('')
    if FAILURES:
        print('%d check(s) FAILED:' % len(FAILURES))
        for label in FAILURES:
            print('  - %s' % label)
        return 1
    print('All checks passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
