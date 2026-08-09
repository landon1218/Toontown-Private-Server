"""Offline checks for Toon Bots riding the trolley and playing the minigames.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_minigames.py

The thing worth testing here is not the bots' scores, it is that a bot in a
car never breaks the game for the human sitting next to it.  Several minigames
have no server-side fallback for a silent player: Pattern aborts, Catch, Toon
Blitz and Pairing abort, Target's round barrier times out into an empty
handler, Ring has no timer at all, and Tug of War moves the rope only on
frames where *everyone* has reported.  So the checks are:

  * every message a bot sends is a real clsend field of that game -- parsed
    out of etc/toon.dc, so a renamed or retyped field fails here rather than
    in a live car;
  * the framework handshakes arrive, and 'ready' strictly after 'joined'
    (the other order is silently overwritten and times out into an abort);
  * each game gets the specific answers that keep it moving;
  * the results screen is answered, so the purchase manager can shut down and
    release the minigame zone;
  * the brain queues for a seat only when there is room, and comes back to
    its playground afterwards.

Fixtures come from test_bot_following so they cannot drift from BotBrain:
brains are built with __new__, so a stale fixture fails with AttributeError
rather than a quiet wrong answer.
"""

import os
import random
import re
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

import test_bot_following as F  # noqa: E402  (sets up the Panda/AI stubs)

import builtins  # noqa: E402
from direct.task import Task  # noqa: E402


# --------------------------------------------------------------------- #
# A task manager the test can step deliberately

class FakeTask(object):
    pass


class FakeTaskMgr(object):
    def __init__(self):
        self.tasks = {}

    def doMethodLater(self, delay, fn, name, extraArgs=None, **kw):
        self.tasks[name] = [globalClock.getFrameTime() + delay, delay, fn]

    def add(self, fn, name, **kw):
        self.tasks[name] = [globalClock.getFrameTime(), 0.0, fn]

    def remove(self, name):
        self.tasks.pop(name, None)

    def runDue(self):
        now = globalClock.getFrameTime()
        for name in sorted(self.tasks):
            entry = self.tasks.get(name)
            if entry is None or now < entry[0]:
                continue
            result = entry[2](FakeTask())
            if result == Task.again and name in self.tasks:
                self.tasks[name][0] = now + self.tasks[name][1]
            else:
                self.tasks.pop(name, None)


builtins.taskMgr = FakeTaskMgr()
if not hasattr(builtins.base, 'destroy'):
    # ShowBase's process-exit hook expects this on the lightweight test fake.
    builtins.base.destroy = lambda: None

from toontown.bots import BotBrain        # noqa: E402
from toontown.bots import BotDecisions    # noqa: E402
from toontown.bots import BotManagerAI    # noqa: E402
from toontown.bots import BotMinigames    # noqa: E402
from toontown.minigame import PatternGameGlobals  # noqa: E402
from toontown.minigame import ToonBlitzGlobals  # noqa: E402
from toontown.toonbase import ToontownGlobals  # noqa: E402

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


def tick(seconds=0.25):
    globalClock.setDt(seconds)
    globalClock.tick()
    taskMgr.runDue()
    return globalClock.getFrameTime()


# --------------------------------------------------------------------- #
# What each minigame will actually accept, straight from the .dc file

def clientFields(dclassName):
    """Field names a client may send to ``dclassName``, parsed from toon.dc."""
    source = open(os.path.join(REPO, 'etc', 'toon.dc')).read()
    match = re.search(r'dclass %s\b[^{]*\{(.*?)\n\};' % dclassName,
                      source, re.S)
    if not match:
        return set()
    fields = set()
    for line in match.group(1).splitlines():
        line = line.strip()
        if 'clsend' not in line:
            continue
        name = re.match(r'([A-Za-z_]\w*)\s*\(', line)
        if name:
            fields.add(name.group(1))
    return fields


# The framework's own three handshakes live on DistributedMinigame itself.
FRAMEWORK_FIELDS = clientFields('DistributedMinigame')

GAMES = {
    ToontownGlobals.RaceGameId: 'DistributedRaceGame',
    ToontownGlobals.CannonGameId: 'DistributedCannonGame',
    ToontownGlobals.TagGameId: 'DistributedTagGame',
    ToontownGlobals.PatternGameId: 'DistributedPatternGame',
    ToontownGlobals.RingGameId: 'DistributedRingGame',
    ToontownGlobals.MazeGameId: 'DistributedMazeGame',
    ToontownGlobals.TugOfWarGameId: 'DistributedTugOfWarGame',
    ToontownGlobals.CatchGameId: 'DistributedCatchGame',
    ToontownGlobals.DivingGameId: 'DistributedDivingGame',
    ToontownGlobals.TargetGameId: 'DistributedTargetGame',
    ToontownGlobals.PairingGameId: 'DistributedPairingGame',
    ToontownGlobals.PhotoGameId: 'DistributedPhotoGame',
    ToontownGlobals.VineGameId: 'DistributedVineGame',
    ToontownGlobals.IceGameId: 'DistributedIceGame',
    ToontownGlobals.CogThiefGameId: 'DistributedCogThiefGame',
    ToontownGlobals.TwoDGameId: 'DistributedTwoDGame',
    ToontownGlobals.TravelGameId: 'DistributedTravelGame',
}


# --------------------------------------------------------------------- #
# Fakes

class FakeFSM(object):
    def __init__(self, name):
        self.name = name

    class _State(object):
        def __init__(self, name):
            self.name = name

        def getName(self):
            return self.name

    def getCurrentState(self):
        return self._State(self.name) if self.name else None


class FakeAir(object):
    def __init__(self):
        self.doId2do = {}
        self.botManager = None

    def getAvatarIdFromSender(self):
        return 0

    def writeServerEvent(self, *args):
        pass


class FakeMinigameToon(F.FakeToon):
    def __init__(self, *args, **kwargs):
        F.FakeToon.__init__(self, *args, **kwargs)
        self.positionBroadcasts = 0

    def sendCurrentPosition(self):
        self.positionBroadcasts += 1


class FakeBotManager(object):
    def __init__(self, botIds, brains=None):
        self.botIds = set(botIds)
        self.activeBots = brains or {}

    def isBot(self, avId):
        return avId in self.botIds


class FakeGame(object):
    """A minigame AI seen from the outside: it records what bots send it.

    Anything the playbook sends is checked against the game's real clsend
    fields, so a typo or a renamed field fails here.
    """

    nextDoId = 55000

    def __init__(self, air, minigameId, avIdList, zoneId=61000):
        self.air = air
        # Real doIds are unique, and the bot service names its poll task after
        # them; sharing one here would have two fixtures fighting over it.
        FakeGame.nextDoId += 1
        self.doId = FakeGame.nextDoId
        self.zoneId = zoneId
        self.minigameId = minigameId
        self.avIdList = list(avIdList)
        self.numPlayers = len(avIdList)
        self.frameworkFSM = FakeFSM('frameworkOff')
        self.gameFSM = FakeFSM('')
        self.stateDict = dict((avId, 1) for avId in avIdList)
        self.calls = []          # (fieldName, senderAvId, args)
        self.broadcasts = []
        self.allowed = (clientFields(GAMES.get(minigameId, '')) |
                        FRAMEWORK_FIELDS)
        self.deleted = False

    def isDeleted(self):
        return self.deleted

    def uniqueName(self, key):
        return 'game-%s-%s' % (self.doId, key)

    def getSafezoneId(self):
        return ToontownGlobals.ToontownCentral

    def getDifficulty(self):
        return 0.0

    def getCurrentGameTime(self):
        return 12.0

    def sendUpdate(self, field, args=()):
        if field not in self.allowed:
            raise AttributeError(
                '%s is not a client-broadcast field of %s'
                % (field, GAMES.get(self.minigameId, '?')))
        self.broadcasts.append((field, list(args)))

    def __getattr__(self, name):
        # Everything the playbook reaches for that is not fixture state is a
        # field call; record it with the sender the bot service substituted.
        if name.startswith('_') or name in ('allowed', 'calls'):
            raise AttributeError(name)
        allowed = self.__dict__.get('allowed', set())
        if name not in allowed:
            raise AttributeError(
                '%s is not a client-sendable field of %s'
                % (name, GAMES.get(self.__dict__.get('minigameId'), '?')))

        def record(*args):
            self.calls.append((name, self.air.getAvatarIdFromSender(),
                               list(args)))
            if name == 'claimCatch' and hasattr(self, 'caughtList'):
                objNum = args[0]
                if objNum >= len(self.caughtList):
                    self.caughtList += [0] * (
                        objNum - len(self.caughtList) + 1)
                self.caughtList[objNum] = 1
            elif name == 'claimTreasure' and (
                    self.minigameId == ToontownGlobals.TwoDGameId):
                self.treasureTakenTable[args[0]][args[1]] = 1
            elif name == 'claimEnemyShot':
                self.enemyHealthTable[args[0]][args[1]] = max(
                    0, self.enemyHealthTable[args[0]][args[1]] - 25)
            elif name == 'tag' and hasattr(self, 'itAvId'):
                # The stock AI immediately transfers IT to the tagged Toon.
                self.itAvId = args[0]
        return record

    # -- convenience for the checks
    def sent(self, field, avId=None):
        return [call for call in self.calls
                if call[0] == field and (avId is None or call[1] == avId)]


def makeSession(minigameId, botIds=(100000001, 100000002), humans=(),
                **fixture):
    air = FakeAir()
    air.botManager = FakeBotManager(botIds)
    avIdList = list(botIds) + list(humans)
    game = FakeGame(air, minigameId, avIdList)
    for key, value in fixture.items():
        setattr(game, key, value)
    for avId in botIds:
        air.doId2do[avId] = FakeMinigameToon(avId, 2000)
    BotMinigames.attach(game)
    return game, game._botSession


def run(game, seconds, state=None, step=0.25):
    """Advance the game clock, optionally in a given game state."""
    if state is not None:
        game.gameFSM.name = state
    for _ in range(int(seconds / step)):
        tick(step)


def runTwoDRoute(sectionType, target=None, phaseOffset=0.0,
                 speed=8.5, seconds=150.0):
    """Drive one stock section without client collision assistance."""
    class RouteGame(object):
        def __init__(self):
            self.sectionsSelected = [
                (sectionType, [], [], [], [])]
            self.now = phaseOffset

        def getCurrentGameTime(self):
            return self.now

    class RouteSession(object):
        pass

    class RouteBot(object):
        pass

    game = RouteGame()
    air = FakeAir()
    toon = FakeMinigameToon(
        100000001, 61000, ToonBlitzGlobals.ToonStartingPosition)
    air.doId2do[toon.doId] = toon
    session = RouteSession()
    session.game = game
    session.air = air
    session.stateAge = 0.0
    session.stepTime = 0.1
    bot = RouteBot()
    bot.avId = toon.doId
    bot.data = {}
    bot.rng = random.Random(1)
    if target is None:
        target = BotMinigames._twoDCourseEnd(game)

    supports = BotMinigames._getTwoDSupports(session)
    visited = []
    usedFallback = False
    rodeMovingSupport = False
    maxX = toon.getPos()[0]
    done = False
    for frame in range(int(seconds / session.stepTime) + 1):
        session.stateAge = frame * session.stepTime
        game.now = session.stateAge + phaseOffset
        done = BotMinigames._moveBotPlatformer(
            session, bot, target, speed)
        usedFallback = (
            usedFallback or 'twoDFallbackSegment' in bot.data)
        rodeMovingSupport = (
            rodeMovingSupport or 'twoDMovingCenter' in bot.data)
        maxX = max(maxX, toon.getPos()[0])
        supportId = bot.data.get('twoDSupportId')
        if supportId is not None:
            key = supports[supportId]['key']
            if not visited or visited[-1] != key:
                visited.append(key)
        if done:
            break
    return {
        'done': done,
        'elapsed': session.stateAge,
        'fallback': usedFallback,
        'rodeMoving': rodeMovingSupport,
        'visited': visited,
        'maxX': maxX,
        'position': toon.getPos(),
    }


# --------------------------------------------------------------------- #

def testAsAvatar():
    print('\nSubstituting the message sender')
    air = FakeAir()
    seen = []

    def handler():
        seen.append(air.getAvatarIdFromSender())

    BotMinigames.asAvatar(air, 4242, handler)
    check('the handler sees the bot as the sender', seen == [4242],
          str(seen))
    check('the repository is left exactly as it was',
          'getAvatarIdFromSender' not in air.__dict__
          and air.getAvatarIdFromSender() == 0)

    def explodes():
        raise ValueError('bot fumbled its turn')

    import traceback
    oldPrintExc = traceback.print_exc
    traceback.print_exc = lambda: None
    try:
        BotMinigames.asAvatar(air, 4242, explodes)
    finally:
        traceback.print_exc = oldPrintExc
    check('a failing turn is contained, not raised',
          'getAvatarIdFromSender' not in air.__dict__)


def testFrameworkHandshake():
    print('\nThe framework handshakes')
    game, session = makeSession(ToontownGlobals.MazeGameId,
                                takenTable=[0] * 12)
    toon = game.air.doId2do[100000001]
    check('bots are moved into the minigame zone at once',
          toon.zoneId == game.zoneId,
          'zone %s' % toon.zoneId)

    game.frameworkFSM.name = 'frameworkWaitClientsJoin'
    run(game, 6.0)
    joins = game.sent('setAvatarJoined')
    readies = game.sent('setAvatarReady')
    check('every bot joins', len(joins) == 2, '%s join(s)' % len(joins))
    check('every bot reports ready', len(readies) == 2,
          '%s ready' % len(readies))
    order = [call[0] for call in game.calls
             if call[0] in ('setAvatarJoined', 'setAvatarReady')
             and call[1] == 100000001]
    check("ready lands strictly after joined for each bot",
          order == ['setAvatarJoined', 'setAvatarReady'], str(order))

    game.frameworkFSM.name = 'frameworkWaitClientsExit'
    run(game, 4.0)
    check('every bot reports exited', len(game.sent('setAvatarExited')) == 2,
          '%s exit(s)' % len(game.sent('setAvatarExited')))

    game.deleted = True
    tick()
    check('the poll task stops with the game',
          not any(name.startswith('botMinigame-') for name in taskMgr.tasks),
          str(sorted(taskMgr.tasks)))

    # A real client needs to open the destination interest before the bot
    # leaves the departing car.  Its joined state is the reliable indication
    # that the interest exists.
    mixed, _session = makeSession(ToontownGlobals.MazeGameId,
                                  botIds=(100000003,), humans=(777777,),
                                  takenTable=[0] * 12)
    toon = mixed.air.doId2do[100000003]
    mixed.frameworkFSM.name = 'frameworkWaitClientsJoin'
    run(mixed, 1.0)
    check('a mixed-car bot stays on the trolley until the player joins',
          toon.zoneId == 2000 and not mixed.sent('setAvatarJoined'),
          'zone %s' % toon.zoneId)
    mixed.stateDict[777777] = 2
    run(mixed, 6.0)
    check('the player joining hands the bot into the minigame zone',
          toon.zoneId == mixed.zoneId, 'zone %s' % toon.zoneId)
    check('the bot joins only after that handoff',
          len(mixed.sent('setAvatarJoined')) == 1
          and len(mixed.sent('setAvatarReady')) == 1)
    mixed.deleted = True
    tick()

    # A Toon object can generate a tick after the minigame AI.  Relocation
    # failure must be retried; acknowledging the seat while it is still in the
    # playground makes every watching client fail setGameReady.
    lateIds = (100000004, 100000005)
    lateAir = FakeAir()
    lateAir.botManager = FakeBotManager(lateIds)
    late = FakeGame(
        lateAir, ToontownGlobals.MazeGameId, list(lateIds))
    late.takenTable = [0] * 12
    lateAir.doId2do[lateIds[0]] = FakeMinigameToon(lateIds[0], 2000)
    BotMinigames.attach(late)
    late.frameworkFSM.name = 'frameworkWaitClientsJoin'
    run(late, 4.0)
    check('a bot never joins before its Toon was relocated',
          len(late.sent('setAvatarJoined')) == 1
          and not late.sent('setAvatarJoined', lateIds[1]))
    lateAir.doId2do[lateIds[1]] = FakeMinigameToon(lateIds[1], 2000)
    run(late, 4.0)
    check('late Toon generation is retried and completes the handshake',
          lateAir.doId2do[lateIds[1]].zoneId == late.zoneId
          and len(late.sent('setAvatarJoined', lateIds[1])) == 1
          and len(late.sent('setAvatarReady', lateIds[1])) == 1)
    late.deleted = True
    tick()


def testGamesThatAbortOnSilence():
    """The games with no server-side fallback for a player who says nothing."""
    print('\nGames that break when a seat stays silent')

    # Pattern: the round-ready barrier aborts the whole game on timeout.
    game, session = makeSession(ToontownGlobals.PatternGameId)
    run(game, 3.0, 'waitClientsReady')
    check('Pattern: bots report ready for the round',
          len(game.sent('reportPlayerReady')) == 2)
    game.pattern = [0, 3]
    game.round = 1
    watchTime = PatternGameGlobals.getServerPatternDuration(
        game.round, len(game.pattern))
    run(game, watchTime - 0.25, 'waitForResults')
    check("Pattern: bots wait until Minnie's demonstration is over",
          not game.sent('reportButtonPress'))
    run(game, 6.0)
    check('Pattern: bots tap the pattern back',
          len(game.sent('reportPlayerPattern')) == 2)
    check('Pattern: and their visible buttons are broadcast one at a time',
          2 <= len(game.sent('reportButtonPress')) <= 4,
          '%s press(es)' % len(game.sent('reportButtonPress')))
    answers = [call[2][0] for call in game.sent('reportPlayerPattern')]
    check('Pattern: answers stop at a miss and stay in range',
          all(1 <= len(a) <= 2 and all(0 <= v <= 3 for v in a)
              for a in answers),
          str(answers))

    # Catch: the done barrier aborts on timeout.
    game, session = makeSession(
        ToontownGlobals.CatchGameId, numFruits=30, caughtList=[0] * 100)
    run(game, 60.0, 'play')
    check('Catch: bots report done before the barrier expires',
          len(game.sent('reportDone')) == 2)
    caught = game.sent('claimCatch')
    check('Catch: bots pick fruit at a human pace',
          0 < len(caught) <= sum(
              int(entry[1]) for entry in session.catchSchedule),
          '%s catch(es)' % len(caught))
    check('Catch: and only claim real fruit from the client schedule',
          all(0 <= call[2][0] < len(session.catchSchedule)
              and session.catchSchedule[call[2][0]][1]
              for call in caught))
    check('Catch: movement is actually broadcast before the catch',
          all(game.air.doId2do[avId].positionBroadcasts > 2
              for avId in (100000001, 100000002)))

    # Toon Blitz and Pairing: same barrier shape.
    game, twoDSession = makeSession(
        ToontownGlobals.TwoDGameId,
        sectionsSelected=[(1, [0], [(0, 1)], [0], [])],
        treasureTakenTable=[[0, 0]],
        enemyHealthTable=[[50]])
    supports = BotMinigames._getTwoDSupports(twoDSession)
    check('Toon Blitz: support bounds match the left-authored block models',
          supports[0]['start'][0] - supports[0]['width'] * 0.5 == -48.0
          and supports[1]['start'][0]
          - supports[1]['width'] * 0.5 == -24.0)
    run(game, 150.0, 'play')
    check('Toon Blitz: bots report done',
          (len(game.sent('reportDone'))
           + len(game.sent('toonVictory'))) == 2)
    check('Toon Blitz: bots visibly run through the course',
          all(('run' in game.air.doId2do[avId].animStates
               or 'jump' in game.air.doId2do[avId].animStates)
              and game.air.doId2do[avId].getPos()[0] > 0
              and game.air.doId2do[avId].positionBroadcasts > 10
              for avId in (100000001, 100000002)))
    check('Toon Blitz: bots visibly fire before claiming enemy hits',
          any(field == 'showShootGun'
              for field, _args in game.broadcasts)
          and len(game.sent('claimEnemyShot')) > 0)

    stockRoutes = {}
    movingSections = set()
    for sectionType in ToonBlitzGlobals.SectionsPool:
        blocks = ToonBlitzGlobals.SectionTypes[sectionType][2]
        if any(len(block[1]) == 3 for block in blocks):
            movingSections.add(sectionType)
        offsets = (
            (0.0, 0.03, 0.07)
            if sectionType in movingSections else (0.0,))
        stockRoutes[sectionType] = [
            runTwoDRoute(sectionType, phaseOffset=offset)
            for offset in offsets]
    failedRoutes = [
        (sectionType, index)
        for sectionType, routes in stockRoutes.items()
        for index, result in enumerate(routes)
        if not result['done'] or result['fallback']]
    check('Toon Blitz: every stock section has a support-only exit route',
          not failedRoutes, 'failed=%s' % failedRoutes)
    missedMovingRides = [
        sectionType for sectionType in movingSections
        if not all(result['rodeMoving']
                   for result in stockRoutes[sectionType])]
    check('Toon Blitz: moving courses visibly wait for and ride platforms',
          not missedMovingRides,
          'missed=%s' % missedMovingRides)

    failedObjectives = []
    for sectionType in ToonBlitzGlobals.SectionsPool:
        attribs = ToonBlitzGlobals.SectionTypes[sectionType]
        objectivePoints = [
            ('enemy', index, enemy[1][0])
            for index, enemy in enumerate(attribs[3] or [])]
        objectivePoints += [
            ('treasure', index, treasure[0])
            for index, treasure in enumerate(attribs[4] or [])]
        for kind, index, point in objectivePoints:
            target = (-24.0 + point[0], point[1], point[2])
            result = runTwoDRoute(
                sectionType, target=target, phaseOffset=0.037)
            if not result['done'] or result['fallback']:
                failedObjectives.append(
                    (sectionType, kind, index))
    check('Toon Blitz: every stock objective has a support-only route',
          not failedObjectives, 'failed=%s' % failedObjectives)

    switchbacks = []
    for treasureIndex, liftKey, goalKey in (
            (0, (0, 4), (0, 2)),
            (9, (0, 10), (0, 9))):
        point = ToonBlitzGlobals.TreasureList10[treasureIndex][0]
        target = (-24.0 + point[0], point[1], point[2])
        result = runTwoDRoute(10, target=target)
        liftIndex = (
            result['visited'].index(liftKey)
            if liftKey in result['visited'] else -1)
        goalIndex = (
            result['visited'].index(goalKey)
            if goalKey in result['visited'] else -1)
        switchbacks.append(
            result['done']
            and not result['fallback']
            and 0 <= liftIndex < goalIndex
            and result['maxX'] > target[0] + 5.0)
    check('Toon Blitz: lift rewards route through a real switchback',
          all(switchbacks), str(switchbacks))

    class FakeCard(object):
        def __init__(self, rank):
            self.rank = rank

    botIds = (100000001, 100000002)
    game, _ = makeSession(
        ToontownGlobals.PairingGameId, botIds=botIds, gameDuration=40,
        cards=[FakeCard(index // 2) for index in range(16)],
        inactiveList=[], faceUpDict=dict((avId, []) for avId in botIds))
    run(game, 20.0, 'play')
    flips = game.sent('openCardRequest')
    check('Pairing: bots walk the board and reveal cards',
          len(flips) > 0
          and all(0 <= call[2][0] < len(game.cards) for call in flips),
          '%s flip(s)' % len(flips))
    check('Pairing: their movement is visible to the other players',
          all('run' in game.air.doId2do[avId].animStates
              and game.air.doId2do[avId].positionBroadcasts > 2
              for avId in botIds))
    run(game, 22.0, 'play')
    check('Pairing: bots report done', len(game.sent('reportDone')) == 2)

    # Target: the score barrier times out into an empty handler.
    game, _ = makeSession(ToontownGlobals.TargetGameId,
                          targetsPlaced=[(10.0, 200.0, 0)])
    run(game, 20.0, 'fly')
    check('Target: bots finish the round', len(game.sent('setPlayerDone')) == 2)
    check('Target: after aiming for a target', len(game.sent('setScore')) == 2)
    check('Target: their flight is visible to the other players',
          all('swim' in game.air.doId2do[avId].animStates
              and game.air.doId2do[avId].getPos()[1] > 150
              and game.air.doId2do[avId].positionBroadcasts > 10
              for avId in (100000001, 100000002)))

    # resetRound is shorter than a normal bot/network tick.  The round number,
    # not seeing that transient FSM state, must reset each bot's reports.
    game, _ = makeSession(
        ToontownGlobals.TargetGameId, round=1,
        targetsPlaced=[(10.0, 200.0, 0)])
    run(game, 20.0, 'fly')
    game.round = 2
    run(game, 20.0, 'fly')
    check('Target: a missed resetRound still starts a fresh bot round',
          len(game.sent('setScore')) == 4
          and len(game.sent('setPlayerDone')) == 4)

    faulty, faultySession = makeSession(
        ToontownGlobals.TargetGameId, round=1,
        targetsPlaced=[(10.0, 200.0, 0)])

    def brokenTactics(_session):
        raise RuntimeError('simulated optional playbook failure')

    faultySession.play = brokenTactics
    import traceback
    oldPrintExc = traceback.print_exc
    traceback.print_exc = lambda: None
    try:
        run(faulty, 21.0, 'fly')
        faulty.deleted = True
        tick()
    finally:
        traceback.print_exc = oldPrintExc
    check('a playbook exception retains retries and mandatory protocols',
          faultySession.play is brokenTactics
          and len(faulty.sent('setScore')) == 2
          and len(faulty.sent('setPlayerDone')) == 2)

    # Ring: no server timer at all.
    game, _ = makeSession(ToontownGlobals.RingGameId)
    run(game, 60.0, 'swimming')
    perBot = [len(game.sent('setToonGotRing', avId))
              for avId in (100000001, 100000002)]
    check('Ring: every bot answers for all sixteen ring groups',
          perBot == [16, 16], str(perBot))
    check('Ring: bots visibly steer through the generated ring tracks',
          all('swim' in game.air.doId2do[avId].animStates
              and game.air.doId2do[avId].positionBroadcasts > 10
              for avId in (100000001, 100000002)))

    fallbackGame, fallbackSession = makeSession(
        ToontownGlobals.RingGameId)
    fallbackSession.ringPlans = []
    run(fallbackGame, 60.0, 'swimming')
    check('Ring: failed track reconstruction cannot hang the car',
          all(len(fallbackGame.sent('setToonGotRing', avId)) == 16
              for avId in (100000001, 100000002)))

    # Tug of War: no ready report means the contest is called off, and the
    # rope only moves on frames everybody reported.
    from toontown.minigame import TugOfWarGameGlobals
    game, _ = makeSession(ToontownGlobals.TugOfWarGameId,
                          gameType=TugOfWarGameGlobals.TOON_VS_COG)
    run(game, 3.0, 'waitClientsReady')
    sides = sorted(call[2][0] for call in game.sent('reportPlayerReady'))
    check('Tug of War: against a Cog the whole car pulls the same end',
          sides == [0, 0], str(sides))

    split, _ = makeSession(ToontownGlobals.TugOfWarGameId,
                           gameType=TugOfWarGameGlobals.TOON_VS_TOON)
    run(split, 3.0, 'waitClientsReady')
    sides = sorted(call[2][0] for call in split.sent('reportPlayerReady'))
    check('Tug of War: Toon against Toon they take opposite ends',
          sides == [0, 1], str(sides))

    run(game, 5.0, 'waitForResults')
    rates = game.sent('reportCurrentKeyRate')
    check('Tug of War: and keep pulling so the rope can move',
          len(rates) >= 12, '%s report(s)' % len(rates))
    check('Tug of War: with a force a client could have produced',
          all(0.0 < call[2][1] < 20.0 for call in rates))


def testGamesThatWouldStall():
    """Games that would merely crawl, but still need an answer every round."""
    print('\nGames that crawl when a seat stays silent')

    game, _ = makeSession(ToontownGlobals.RaceGameId)
    run(game, 8.0, 'waitClientsChoices')
    choices = game.sent('setAvatarChoice')
    check('Race: one card per bot per round', len(choices) == 2)
    check('Race: and it is a real card',
          all(1 <= call[2][0] <= 4 for call in choices), str(choices))

    game, _ = makeSession(ToontownGlobals.TravelGameId,
                          currentVotes={100000001: 5, 100000002: 5})
    run(game, 8.0, 'waitClientsChoices')
    votes = game.sent('setAvatarChoice')
    check('Travel: bots spend votes on a direction', len(votes) == 2)
    check('Travel: never more votes than they hold',
          all(0 <= call[2][0] <= 5 and call[2][1] in (0, 1)
              for call in votes), str(votes))

    game, _ = makeSession(ToontownGlobals.IceGameId, humans=(999,),
                          finalEndingPositions=[(10.0, 10.0, 1.5),
                                                (-10.0, -10.0, 1.5)],
                          avatarEndingPositions={})
    run(game, 7.0, 'waitClientsChoices')
    shots = game.sent('setAvatarChoice')
    check('Ice: bots take their shot', len(shots) == 2)
    check('Ice: with a force the game will accept',
          all(0 <= call[2][0] <= 100 for call in shots), str(shots))
    # With a human's simulation already reported, bots second it rather than
    # inventing physics, so the server average stays exact.
    game.avatarEndingPositions = {999: [[1.0, 2.0, 1.5], [3.0, 4.0, 1.5]]}
    run(game, 2.0, 'waitEndingPositions')
    reports = game.sent('endingPositions')
    check('Ice: bots second the real client ending positions',
          len(reports) == 2
          and all(call[2][0] == [[1.0, 2.0, 1.5], [3.0, 4.0, 1.5]]
                  for call in reports), str(reports))

    game, _ = makeSession(
        ToontownGlobals.IceGameId, humans=(998, 999),
        finalEndingPositions=[(10.0, 10.0, 1.5),
                              (-10.0, -10.0, 1.5)],
        avatarEndingPositions={
            998: [[0.0, 2.0, 1.5], [4.0, 6.0, 1.5]],
            999: [[2.0, 4.0, 1.5], [6.0, 8.0, 1.5]],
        })
    run(game, 2.0, 'waitEndingPositions')
    mean = [[1.0, 3.0, 1.5], [5.0, 7.0, 1.5]]
    check('Ice: multiple human simulations are averaged without bias',
          len(game.sent('endingPositions')) == 2
          and all(call[2][0] == mean
                  for call in game.sent('endingPositions')))

    game, _ = makeSession(
        ToontownGlobals.IceGameId, humans=(999,),
        finalEndingPositions=[(10.0, 10.0, 1.5),
                              (-10.0, -10.0, 1.5)],
        avatarEndingPositions={})
    from toontown.minigame import IceGameGlobals
    run(game, IceGameGlobals.InputTimeout, 'waitEndingPositions')
    check('Ice: a missing renderer report still clears the bot seats',
          len(game.sent('endingPositions')) == 2)
    run(game, 3.0, 'scoreMatch')
    check('Ice: and clear the scoring movie',
          len(game.sent('reportScoringMovieDone')) == 2)


def testScoringGames():
    """The rest: nothing to break, but a bot should be playing, not idling."""
    print('\nGames a bot plays for the jellybeans')

    game, _ = makeSession(ToontownGlobals.MazeGameId, takenTable=[0] * 10)
    run(game, 30.0, 'play')
    grabs = game.sent('claimTreasure')
    check('Maze: bots collect treasures', len(grabs) > 0,
          '%s grab(s)' % len(grabs))
    check('Maze: only ever untaken ones',
          all(0 <= call[2][0] < 10 for call in grabs))
    check('Maze: bots visibly run through the maze before claiming them',
          all('run' in game.air.doId2do[avId].animStates
              and game.air.doId2do[avId].positionBroadcasts > 10
              for avId in (100000001, 100000002)))

    class FakeTagTreasure(object):
        def __init__(self, air, pos):
            self.air = air
            self.pos = pos
            self.grabbers = []

        def getPosition(self):
            return self.pos

        def isDeleted(self):
            return False

        def requestGrab(self):
            self.grabbers.append(self.air.getAvatarIdFromSender())

    class FakeTagPlanner(object):
        pass

    game, _ = makeSession(ToontownGlobals.TagGameId,
                          itAvId=100000001)
    planner = FakeTagPlanner()
    treasure = FakeTagTreasure(game.air, (20.0, 0.0, 0.1))
    planner.treasures = [treasure]
    game.tagTreasurePlanner = planner
    run(game, 20.0, 'play')
    check('Tag: the IT bot chases and tags another Toon',
          len(game.sent('tag', 100000001)) > 0)

    safeGame, _ = makeSession(
        ToontownGlobals.TagGameId, botIds=(100000002,),
        humans=(777777,), itAvId=777777)
    humanIt = FakeMinigameToon(777777, safeGame.zoneId)
    humanIt.setPosHpr(-30.0, -30.0, 0.0, 0.0, 0.0, 0.0)
    safeGame.air.doId2do[777777] = humanIt
    safePlanner = FakeTagPlanner()
    safeTreasure = FakeTagTreasure(
        safeGame.air, (14.0, 0.0, 0.1))
    safePlanner.treasures = [safeTreasure]
    safeGame.tagTreasurePlanner = safePlanner
    run(safeGame, 12.0, 'play')
    check('Tag: a safe runner seeks live treasure instead of idling',
          safeTreasure.grabbers == [100000002]
          and 'run' in safeGame.air.doId2do[100000002].animStates
          and safeGame.air.doId2do[100000002].positionBroadcasts > 2,
          'grabbers=%s pos=%s failed=%s' % (
              safeTreasure.grabbers,
              safeGame.air.doId2do[100000002].getPos(),
              safeGame._botSession.playFailed))

    game, _ = makeSession(ToontownGlobals.CannonGameId)
    run(game, 20.0, 'play')
    check('Cannon: bots aim the barrel',
          len(game.sent('setCannonPosition')) > 0)
    check('Cannon: and fire it', len(game.sent('setCannonLit')) > 0)

    game, cannonSession = makeSession(
        ToontownGlobals.CannonGameId, humans=(777777,))
    run(game, 60.0, 'play')
    waterCalls = game.sent('setToonWillLandInWater')
    verifiedSplash = False
    if waterCalls:
        winner = waterCalls[0][1]
        lit = game.sent('setCannonLit', winner)
        if lit:
            aim = lit[-1][2]
            _impact, miss = BotMinigames._cannonShotResult(
                game, game.avIdList.index(winner), aim[0], aim[1])
            from toontown.minigame import CannonGameGlobals
            verifiedSplash = (
                miss <= CannonGameGlobals.TOWER_RADIUS * 0.48)
    forcedSolutions = [
        BotMinigames._cannonAim(cannonSession, bot, forceHit=True)[1]
        for bot in cannonSession.bots]
    check('Cannon: mixed bots solve a visible shot and only claim real hits',
          any(impact is not None for impact in forcedSolutions)
          and (not waterCalls
               or (len(waterCalls) == 1 and verifiedSplash)))

    game, _ = makeSession(ToontownGlobals.CannonGameId)
    game.getCurrentGameTime = lambda: 12.0049
    run(game, 60.0, 'play')
    waterCalls = game.sent('setToonWillLandInWater')
    cannonTimingMatches = False
    if waterCalls:
        winner = waterCalls[0][1]
        aim = game.sent('setCannonLit', winner)[-1][2]
        impact, _miss = BotMinigames._cannonShotResult(
            game, game.avIdList.index(winner), aim[0], aim[1])
        cannonTimingMatches = (
            aim[0] == BotMinigames._dcHundredth(aim[0])
            and aim[1] == BotMinigames._dcHundredth(aim[1])
            and waterCalls[0][2][0]
            == BotMinigames._dcHundredth(
                BotMinigames._dcHundredth(
                    game.getCurrentGameTime()) + impact)
            and BotMinigames._dcHundredth(2.675) == 2.68)
    check('Cannon: an all-bot car does not sit out the whole timer',
          len(waterCalls) == 1)
    check('Cannon: visible aim and landing time use DC precision',
          cannonTimingMatches)

    game, _ = makeSession(ToontownGlobals.DivingGameId)
    run(game, 40.0, 'swimming')
    check('Diving: bots bring treasure back',
          len(game.sent('treasureRecovered')) > 0)
    check('Diving: every recovery follows a real chest pickup',
          all(game.sent('pickupTreasure', avId)
              and game.sent('treasureRecovered', avId)
              and game.calls.index(game.sent('pickupTreasure', avId)[0])
              < game.calls.index(game.sent('treasureRecovered', avId)[0])
              for avId in (100000001, 100000002)))
    check('Diving: the descent and return are visible',
          all('swim' in game.air.doId2do[avId].animStates
              and game.air.doId2do[avId].positionBroadcasts > 10
              for avId in (100000001, 100000002)))

    game, _ = makeSession(ToontownGlobals.PhotoGameId,
                          assignmentData=[[0, 'left', [0] * 4, None]],
                          data={'FILMCOUNT': 32, 'TIME': 120})
    run(game, 40.0, 'play')
    shots = game.sent('newClientPhotoScore')
    check('Photo: bots take pictures', len(shots) > 0)
    check('Photo: from the real assignment board, with a legal score',
          all(call[2][0] == 0 and call[2][1] == 'left'
              and 0.0 <= call[2][2] <= 5.0 for call in shots), str(shots[:2]))

    game, _ = makeSession(ToontownGlobals.VineGameId, takenTable=[0] * 19)
    run(game, 60.0, 'play')
    vineUpdates = [name for name, _args in game.broadcasts]
    check('Vine: bots swing along the vines',
          'setJumpingFromVine' in vineUpdates
          and 'setNewVine' in vineUpdates,
          str(game.broadcasts[:2]))

    game, _ = makeSession(
        ToontownGlobals.CogThiefGameId,
        cogInfo={0: {'goal': 1, 'goalId': 0,
                     'goalStartTime': 12.0,
                     'barrel': -1, 'pos': (10.0, 0.0, 0.0)}},
        barrelInfo={0: {'pos': (10.0, 0.0, 0.0)}})
    run(game, 40.0, 'play')
    check('Cog Thief: bots guard the barrels instead of standing at spawn',
          all('run' in game.air.doId2do[avId].animStates
              and game.air.doId2do[avId].positionBroadcasts > 2
              for avId in (100000001, 100000002)))
    check('Cog Thief: their pie throws are visible',
          any(field == 'throwingPie'
              for field, _args in game.broadcasts))
    check('Cog Thief: accurate throws hit Cogs through the real handler',
          len(game.sent('pieHitSuit')) > 0
          and any(field == 'pieHitSuit'
                  for field, _args in game.broadcasts))
    check('Cog Thief: all-bot cars supply client-only barrel collisions',
          len(game.sent('cogHitBarrel')) > 0)


def testEveryGameIsCovered():
    print('\nCoverage')
    missing = [name for gameId, name in sorted(GAMES.items())
               if gameId not in BotMinigames.PLAYBOOK]
    check('every trolley minigame has a bot playbook entry',
          not missing, str(missing))
    unparsed = [name for name in sorted(GAMES.values())
                if not clientFields(name)]
    check('every game dclass was found in toon.dc', not unparsed,
          str(unparsed))


# --------------------------------------------------------------------- #
# The results screen

class FakeInventory(object):
    def __init__(self, toon):
        self.toon = toon
        self.added = 0

    def makeNetString(self):
        return b'inventory'

    def addItem(self, track, level):
        if self.added >= 6:
            return -1
        self.added += 1
        return self.added


class FakePurchaseManager(object):
    def __init__(self, air, playerIds):
        self.air = air
        self.doId = 66000
        self.playerIds = list(playerIds)
        self.exits = []
        self.reports = []
        self.deleted = False

    def isDeleted(self):
        return self.deleted

    def uniqueName(self, key):
        return 'pm-%s-%s' % (self.doId, key)

    def getInvolvedPlayerIds(self):
        return self.playerIds

    def requestExit(self):
        self.exits.append(self.air.getAvatarIdFromSender())

    def setInventory(self, blob, newMoney, done):
        self.reports.append((self.air.getAvatarIdFromSender(), newMoney, done))


def testPurchaseScreen():
    print('\nThe results screen')
    air = FakeAir()
    brain = _brainForTrolley()
    air.botManager = FakeBotManager([brain.toon.doId],
                                    {brain.toon.doId: brain})
    toon = brain.toon
    toon.money = 40
    toon.getMoney = lambda: toon.money
    toon.inventory = FakeInventory(toon)
    toon.b_setInventory = lambda blob: None
    toon.hasTrackAccess = lambda track: track == 0
    toon.experience = type('E', (), {'getExp': staticmethod(lambda t: 100)})()
    air.doId2do[toon.doId] = toon
    brain.manager.air = air
    brain.enteredMinigame(61000)

    pm = FakePurchaseManager(air, [toon.doId])
    BotMinigames.enterPurchase(pm)
    run(_NullGame(), 16.0)

    check('the bot leaves the results screen', pm.exits == [toon.doId],
          str(pm.exits))
    check('and reports an inventory so the manager can shut down',
          len(pm.reports) == 1 and pm.reports[0][2] == 1, str(pm.reports))
    check('paying one jellybean per gag it bought',
          pm.reports and pm.reports[0][1] == 40 - toon.inventory.added,
          '%s bean(s) left, %s gag(s) bought'
          % (pm.reports[0][1] if pm.reports else '?', toon.inventory.added))
    check('and it is sent home from the minigame zone',
          brain.state == 'idle' and toon.zoneId == 2000,
          '%s in zone %s' % (brain.state, toon.zoneId))


class _NullGame(object):
    """Only used to drive the clock in tests with no game object."""
    gameFSM = FakeFSM('')


# --------------------------------------------------------------------- #
# The brain: queuing for a seat, and coming back afterwards

class FakeTrolley(object):
    def __init__(self, doId=77000, zoneId=2000, seats=None, accepting=1):
        self.doId = doId
        self.zoneId = zoneId
        self.seats = seats if seats is not None else [None] * 4
        self.accepting = accepting
        self.boarded = []
        self.exited = []

    def isDeleted(self):
        return False

    def findAvailableSeat(self):
        for index, avId in enumerate(self.seats):
            if avId is None:
                return index
        return None

    def findAvatar(self, avId):
        for index, seated in enumerate(self.seats):
            if seated == avId:
                return index
        return None

    def requestBoard(self, *args):
        avId = self.air.getAvatarIdFromSender()
        seat = self.findAvailableSeat()
        if seat is None:
            return
        self.seats[seat] = avId
        self.boarded.append(avId)

    def requestExit(self, *args):
        avId = self.air.getAvatarIdFromSender()
        seat = self.findAvatar(avId)
        if seat is not None:
            self.seats[seat] = None
        self.exited.append(avId)


class TrolleyManager(F.FakeManager):
    """The real trolley helpers on top of the shared follow-test manager.

    findTrolley identifies the car by class (picnic baskets and golf karts
    have the same seats-and-countdown shape), so the fixture swaps in its own
    stand-in through the same seam the AI resolves the real one with.
    """

    findTrolley = BotManagerAI.BotManagerAI.findTrolley
    botsAboardTrolley = BotManagerAI.BotManagerAI.botsAboardTrolley
    trolleyHasRoomForBot = BotManagerAI.BotManagerAI.trolleyHasRoomForBot
    boardTrolley = BotManagerAI.BotManagerAI.boardTrolley
    leaveTrolley = BotManagerAI.BotManagerAI.leaveTrolley

    def __init__(self, trolley=None, botIds=()):
        F.FakeManager.__init__(self)
        self.wantBotTrolley = True
        self.trolleyMaxBots = 3
        self.wantFishing = False
        self.wantBattles = False
        self.playgroundOnly = False
        # Settling down after the ride runs the real idle decision point; the
        # social and away-from-keyboard habits are somebody else's test.
        self.wantBotAfk = False
        self.wantBotGroundSit = False
        self.log = F.FakeLog()
        self.air = FakeAir()
        self.air.botManager = FakeBotManager(botIds)
        self.trolley = trolley
        if trolley is not None:
            trolley.air = self.air
            self.air.doId2do[trolley.doId] = trolley

    def isBot(self, avId):
        return self.air.botManager.isBot(avId)

    def zoneConfigFor(self, zoneId):
        return {'nodes': [(0.0, 0.0, 0.0)]}

    def isBotCrowded(self, toon, radius=None):
        return False

    def chooseCrowdEscapePosition(self, toon):
        return None

    def maybeInitiateFriendship(self, brain):
        return False


BotManagerAI._TROLLEY_CLASS = FakeTrolley

TROLLEY_POI = {'trolley': {'pos': [-120.0, -76.0, 0.5], 'kind': 'trolley'}}


def _brainForTrolley(trolley=None, seats=None):
    trolley = trolley or FakeTrolley(seats=seats)
    manager = TrolleyManager(trolley, botIds=[100000001])
    brain = F.makeBrain(manager, zone=2000, pos=(-118.0, -74.0, 0.5))
    brain.pois = dict(TROLLEY_POI)
    brain.poiFailureUntil = {}
    brain.trolleyStage = None
    brain.trolleyId = 0
    brain.trolleyUntil = 0.0
    brain.trolleyReturnZone = 0
    brain.trolleyReturnPos = None
    brain.trolleyIsChore = False
    brain.idleRange = (0.5, 1.0)
    brain.taskPace = 1.0
    brain.idleTurnLeft = False
    brain.crowdEscapeCooldown = 0.0
    brain.recentActivities = []
    brain.mood = BotDecisions.newMood()
    brain.currentIntent = None
    brain.intentUntil = 0.0
    manager.air.doId2do[brain.toon.doId] = brain.toon
    return brain


def testTrolleyBoarding():
    print('\nQueuing for a seat')
    brain = _brainForTrolley()
    trolley = brain.manager.trolley
    started = BotBrain.BotBrain._BotBrain__beginTrolley(brain, 'trolley')
    check('a bot that walked to the platform takes a seat', started)
    check('through the ordinary boarding request',
          trolley.boarded == [brain.toon.doId], str(trolley.boarded))
    check('the brain switches to its trolley state',
          brain.state == 'trolley' and brain.trolleyStage == 'waiting',
          '%s/%s' % (brain.state, brain.trolleyStage))
    check('and stops driving the Toon, which the car now owns',
          brain.walker is None)
    check('a seated bot may not be logged out or redirected',
          not brain.isInterruptible())

    # A car that already has its share of bots is not offered at all.
    full = FakeTrolley(seats=[100000501, 100000502, 100000503, None])
    manager = TrolleyManager(full, botIds=[100000501, 100000502, 100000503,
                                           100000001])
    check('a car with its share of bots leaves the last seat for a player',
          not manager.trolleyHasRoomForBot(full))
    check('and a car that is pulling out is not boardable',
          not manager.trolleyHasRoomForBot(
              FakeTrolley(accepting=0)))


def testTrolleyNeed():
    print('\nChoosing to ride')
    brain = _brainForTrolley()
    brain.toon.quests = []
    needs = BotBrain.BotBrain._BotBrain__collectNeeds(brain, [])
    check('an idle Toon in a playground with a free car may ride',
          needs.get(BotDecisions.TROLLEY) == BotBrain.TROLLEY_NEED,
          str(needs.get(BotDecisions.TROLLEY)))
    check('and riding is a taste, not an emergency',
          needs[BotDecisions.TROLLEY] < BotDecisions.HARD_NEED)

    brain.manager.trolley.seats = [100000501, 100000502, 100000503, None]
    brain.manager.air.botManager = FakeBotManager(
        [100000501, 100000502, 100000503, 100000001])
    needs = BotBrain.BotBrain._BotBrain__collectNeeds(brain, [])
    check('a full car is not offered as an errand at all',
          BotDecisions.TROLLEY not in needs, str(sorted(needs)))


def testMinigameRoundTrip():
    print('\nComing back from the minigame')
    brain = _brainForTrolley()
    BotBrain.BotBrain._BotBrain__beginTrolley(brain, 'trolley')
    brain.enteredMinigame(61000)
    check('the brain knows the Toon is away in a minigame',
          brain.trolleyStage == 'minigame' and not brain.isInterruptible())

    brain.leftMinigame()
    check('the Toon comes back to the playground it left from',
          brain.toon.zoneId == 2000, 'zone %s' % brain.toon.zoneId)
    x, y, _z = brain.toon.getPos()
    distance = ((x + 120.0) ** 2 + (y + 76.0) ** 2) ** 0.5
    check('beside the trolley station, not on top of it',
          1.0 < distance < 9.0, '%.1f units away' % distance)
    check('and goes back to making its own decisions',
          brain.state == 'idle' and brain.trolleyStage is None,
          brain.state)

    # A game torn down without a results screen must not strand the Toon.
    brain = _brainForTrolley()
    BotBrain.BotBrain._BotBrain__beginTrolley(brain, 'trolley')
    brain.enteredMinigame(61000)
    brain.trolleyUntil = globalClock.getFrameTime() - 1.0
    BotBrain.BotBrain._BotBrain__thinkTrolley(brain,
                                              globalClock.getFrameTime())
    check('a Toon left in a dead minigame zone goes home anyway',
          brain.state == 'idle' and brain.toon.zoneId == 2000,
          '%s in zone %s' % (brain.state, brain.toon.zoneId))

    # ...and so does one whose seat disappeared after the car had already
    # taken it away, which is the same problem one step earlier.
    brain = _brainForTrolley()
    BotBrain.BotBrain._BotBrain__beginTrolley(brain, 'trolley')
    brain.toon.b_setLocation(brain.toon.parentId, 61000)
    brain.manager.trolley.seats = [None] * 4
    BotBrain.BotBrain._BotBrain__thinkTrolley(brain,
                                              globalClock.getFrameTime())
    check('losing a seat mid-ride never leaves a Toon off the map',
          brain.state == 'idle' and brain.toon.zoneId == 2000,
          '%s in zone %s' % (brain.state, brain.toon.zoneId))


def main():
    testAsAvatar()
    testFrameworkHandshake()
    testGamesThatAbortOnSilence()
    testGamesThatWouldStall()
    testScoringGames()
    testEveryGameIsCovered()
    testPurchaseScreen()
    testTrolleyBoarding()
    testTrolleyNeed()
    testMinigameRoundTrip()

    print('\n' + '-' * 60)
    if FAILURES:
        print('%s check(s) FAILED:' % len(FAILURES))
        for label in FAILURES:
            print('  * %s' % label)
        return 1
    print('All bot minigame checks passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
