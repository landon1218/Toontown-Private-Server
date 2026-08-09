"""Trolley rides and minigames for the Toon Bot service.

A trolley car is a shared activity: whoever walked up to the platform gets a
seat, bots and players alike, and the minigame that follows is a server FSM
that only advances when *every* seat answers.  The framework wants three
handshakes from each client (joined, ready, exited) and individual games want
more.  Several of those are not optional:

  * Pattern aborts the whole game if a client does not report ready for the
    next round.
  * Catch, Toon Blitz and the Pairing game abort when a client never reports
    done.
  * Ring has no server timer at all -- it ends only once every Toon has
    answered for all sixteen ring groups, and hangs forever otherwise.
  * Target's per-round score barrier times out into an empty handler, so the
    round never ends.
  * Tug of War moves the rope only on the frame every player has reported a
    key rate, and gives up on the whole contest if nobody reports ready.

So this module is not decoration.  The moment a bot can board a trolley,
answering these protocols is required for correctness: a silent bot would not
merely score nothing, it would abort or hang the game *for the human sitting
next to it*.

The bot side is deliberately thin.  Rather than re-implementing eighteen
games' scoring rules AI-side (which would then quietly drift from the real
ones), `asAvatar` substitutes the message sender for one synchronous call so
the stock, already-authoritative handler runs unchanged -- its range checks
included, so a bot cannot ask a game for anything a player could not.  What
each game then needs is a handful of lines in PLAYBOOK: when to press a
button, claim a treasure, fire a cannon or report a round.

Bots use the same distributed movement and gameplay events that clients use.
That matters in free-movement games: claiming a treasure or reporting a score
while the Toon still stands at the entrance is protocol-correct but does not
look or play like a real opponent.

Cost is one polling task per *running minigame*, not per bot, and minigames
only exist while a trolley car is out.
"""

import math
import random

from direct.distributed.ClockDelta import globalClockDelta
from direct.showbase.RandomNumGen import RandomNumGen
from direct.task import Task

from otp.otpbase import OTPGlobals

from toontown.bots import BotBuildings
from toontown.bots import BotPersonality
from toontown.bots import BotQuests
from toontown.minigame import CannonGameGlobals
from toontown.minigame import CatchGameGlobals
from toontown.minigame import CogThiefGameGlobals
from toontown.minigame import DivingGameGlobals
from toontown.minigame import DropPlacer
from toontown.minigame import DropScheduler
from toontown.minigame import IceGameGlobals
from toontown.minigame import MazeData
from toontown.minigame import MazeGameGlobals
from toontown.minigame import PairingGameGlobals
from toontown.minigame import PatternGameGlobals
from toontown.minigame import PhotoGameGlobals
from toontown.minigame import RaceGameGlobals
from toontown.minigame import RingGameGlobals
from toontown.minigame import RingTrackGroups
from toontown.minigame import TargetGameGlobals
from toontown.minigame import ToonBlitzGlobals
from toontown.minigame import TravelGameGlobals
from toontown.minigame import TugOfWarGameGlobals
from toontown.minigame import VineGameGlobals
from toontown.toonbase import ToontownGlobals

# How often a running minigame is inspected.  This is one task per game (not
# per Toon), and ten updates a second is close to the stock movement/key input
# tasks.  The old quarter-second step made remote bots visibly hop between
# transforms and could miss Target's 0.1 second resetRound state entirely.
POLL_PERIOD = 0.1

# Bots answer the framework handshakes a beat after a real client would, so a
# human sharing the car is never beaten to every transition.  Ready must land
# strictly after joined: setAvatarReady arriving first is overwritten by the
# join it was waiting on, and the game then times out into an abort.
JOIN_DELAY = (0.6, 1.8)
READY_GAP = (0.7, 1.7)
EXIT_DELAY = (0.5, 1.4)

# In a mixed car, keep a bot in the departing trolley until every real client
# has opened the minigame interest and sent its joined handshake.  This both
# preserves the departure movie and guarantees the remote Toon is generated
# before setGameReady asks the client to find it.  The timeout only covers a
# client which disconnects between the trolley and the game.
MIXED_HANDOFF_TIMEOUT = 8.0

# How long a bot browses the gag shop before leaving the results screen.
PURCHASE_DELAY = (5.0, 14.0)

# Any good (edible) drop stands in for the zone's fruit when a bot claims a
# catch.  Only the AI reads this id, and only to decide whether the catch
# scores; the watching clients use the object that actually fell.
_GOOD_DROP_TYPE = 0
for _index, _name in enumerate(CatchGameGlobals.DOTypeId2Name):
    if CatchGameGlobals.Name2DropObjectType[_name].good:
        _GOOD_DROP_TYPE = _index
        break


def asAvatar(air, avId, method, *args):
    """Call a client-callable AI method as though ``avId`` had sent it.

    Every minigame handler identifies its caller through
    ``air.getAvatarIdFromSender()``, which reads the datagram the message
    arrived in.  A bot has no client and so sends no datagram.  Substituting
    the sender for the duration of one synchronous call lets the stock handler
    run untouched -- the same validation, the same scoring, the same
    broadcasts a player would cause -- instead of a second, drifting copy of
    each game's rules living in the bot service.

    Failures are contained: a bot fumbling its turn must never take down the
    game a human is sitting in.
    """
    hadOwn = 'getAvatarIdFromSender' in air.__dict__
    original = air.__dict__.get('getAvatarIdFromSender')
    air.getAvatarIdFromSender = lambda: avId
    try:
        return method(*args)
    except Exception:
        import traceback
        traceback.print_exc()
        return None
    finally:
        if hadOwn:
            air.getAvatarIdFromSender = original
        else:
            del air.getAvatarIdFromSender


# --------------------------------------------------------------------- #
# Framework participation


def attach(game):
    """Start driving the bots and AI-controlled toons in ``game``.

    Called from the minigame AI.
    """
    air = game.air
    botIds = BotBuildings.aiToonIdsAmong(air, game.avIdList)
    if not botIds:
        return
    session = _Session(game, botIds)
    game._botSession = session
    session.start()


def detach(game):
    """Stop driving ``game``; called when the minigame AI is deleted."""
    session = getattr(game, '_botSession', None)
    if session is not None:
        game._botSession = None
        session.stop()


def enterPurchase(purchaseManager):
    """Shop and leave the results screen, the way a player clicks through it.

    Not optional either: the purchase manager only shuts down (and only then
    releases the minigame zone) once every involved player has reported an
    inventory, and the newbie variant runs with no countdown at all.
    """
    air = purchaseManager.air
    for avId in BotBuildings.aiToonIdsAmong(
            air, purchaseManager.getInvolvedPlayerIds()):
        BotBuildings.schedule(
            purchaseManager, 'botPurchase-%s' % avId,
            lambda a=avId: _finishPurchase(purchaseManager, a),
            delay=random.uniform(*PURCHASE_DELAY))


def _finishPurchase(purchaseManager, avId):
    air = purchaseManager.air
    toon = air.doId2do.get(avId)
    if toon is not None and not toon.isDeleted():
        # Gags cost one jellybean each here, so the winnings go straight back
        # into the pouch and the bot needs the gag shop less often.
        spent = 0
        try:
            spent = BotQuests.restockGagsStrongestFirst(
                toon, budget=max(0, int(toon.getMoney())))
        except Exception:
            spent = 0
        asAvatar(air, avId, purchaseManager.requestExit)
        try:
            asAvatar(air, avId, purchaseManager.setInventory,
                     toon.inventory.makeNetString(),
                     max(0, int(toon.getMoney()) - spent), 1)
        except Exception:
            pass
    BotBuildings.notifyBrains(air, [avId], 'leftMinigame')


def _minigameStart(game, avId, fallbackIndex):
    """Return the authoritative starting transform for a bot minigame Toon."""
    index = fallbackIndex
    try:
        index = game.avIdList.index(avId)
    except ValueError:
        pass
    if game.minigameId == ToontownGlobals.PairingGameId:
        try:
            return PairingGameGlobals.StartingPositions[index]
        except IndexError:
            pass
    elif game.minigameId == ToontownGlobals.MazeGameId:
        starts = ((0.0, 3.0, 0.0, 0.0),
                  (0.0, -3.0, 0.0, 180.0),
                  (3.0, 0.0, 0.0, 270.0),
                  (-3.0, 0.0, 0.0, 90.0))
        if index < len(starts):
            return starts[index]
    elif game.minigameId == ToontownGlobals.TagGameId:
        starts = ((0.0, 10.0, 0.0, 180.0),
                  (10.0, 0.0, 0.0, 90.0),
                  (0.0, -10.0, 0.0, 0.0),
                  (-10.0, 0.0, 0.0, -90.0))
        if index < len(starts):
            return starts[index]
    elif game.minigameId == ToontownGlobals.CatchGameId:
        x = index * 4.0 - 4.0 * (game.numPlayers - 1) / 2.0
        return (x, 0.0, 0.0, 180.0)
    elif game.minigameId == ToontownGlobals.RingGameId:
        x = index * 4.0 - 4.0 * (game.numPlayers - 1) / 2.0
        return (x, 0.0, 0.0, 0.0)
    elif game.minigameId == ToontownGlobals.DivingGameId:
        return (-10.0 + index * 5.0, -1.0, 36.0, 180.0)
    elif game.minigameId == ToontownGlobals.CogThiefGameId:
        try:
            pos = CogThiefGameGlobals.ToonStartingPositions[index]
            return (pos[0], pos[1], pos[2], 0.0)
        except IndexError:
            pass
    elif game.minigameId == ToontownGlobals.TwoDGameId:
        pos = ToonBlitzGlobals.ToonStartingPosition
        return (pos[0] + index, pos[1], pos[2], -90.0)
    return (fallbackIndex * 3.0 - 4.5, 0.0, 0.0, 0.0)


def _relocate(air, botIds, game):
    """Move bots into the minigame zone the way a client relocates itself.

    Required, not cosmetic: DistributedMinigame.setGameReady on every *other*
    client returns early when a remote Toon is missing from its doId2do and
    then waits for an abort that a healthy game never sends.  A bot left
    standing in the playground would hang the human's game before it started.
    """
    relocated = set()
    for index, avId in enumerate(botIds):
        toon = air.doId2do.get(avId)
        if toon is None or toon.isDeleted():
            continue
        try:
            # Most minigames place every Toon on the client once they load.
            # Pairing also broadcasts ordinary avatar movement, so its AI
            # transform must begin at the same shared starting point.
            posHpr = _minigameStart(game, avId, index)
            toon.setPosHpr(posHpr[0], posHpr[1], posHpr[2],
                           posHpr[3], 0.0, 0.0)
            toon.b_setLocation(toon.parentId, game.zoneId)
            toon.b_setParent(OTPGlobals.SPRender)
            toon.b_clearSmoothing()
            toon.sendCurrentPosition()
            toon.b_setAnimState('neutral', 1.0)
            relocated.add(avId)
        except Exception:
            pass
    return relocated


class _Player(object):
    """One bot's seat in a running minigame."""

    def __init__(self, session, avId):
        self.session = session
        self.avId = avId
        # Mixed with the game's id: a Toon keeps its aptitude for good, but
        # does not play out the identical round every time it rides.
        self.rng = random.Random(
            (avId * 2654435761 ^ session.game.doId) & 0xFFFFFFFF)
        # Stable per-Toon aptitude, so the same bot is reliably the one who
        # keeps missing rings.  Roughly 0.35 (hopeless) .. 1.0 (sharp).
        self.profile = BotPersonality.profileFor(avId)
        self.skill = self.profile['minigameSkill']
        # Skill is only one part of how a child plays.  These stable biases
        # keep two equally capable bots from moving and deciding in lockstep.
        self.reactionScale = self.rng.uniform(0.88, 1.16)
        self.moveScale = max(
            0.88, min(1.08, self.profile['runSpeedScale'] *
                      self.rng.uniform(0.96, 1.04)))
        self.memoryScale = self.rng.uniform(0.88, 1.12)
        self.risk = self.rng.uniform(0.25, 0.85)
        self.data = {}      # survives game-state changes
        self.done = set()   # cleared on every game-state change
        self.next = {}

    def newState(self):
        self.done = set()
        self.next = {}

    def once(self, key, delay=0.0):
        """True exactly once, ``delay`` seconds into the current game state."""
        if key in self.done or self.session.stateAge < delay:
            return False
        self.done.add(key)
        return True

    def onceBetween(self, key, low, high):
        """True once at one sampled time in ``[low, high]``.

        Passing ``rng.uniform(...)`` to once() redraws the threshold on every
        poll before once() is even called.  Apart from skewing reaction times,
        that made the rest of a bot's random choices depend on frame rate.
        """
        marker = 'onceAt-%s' % key
        if marker not in self.next:
            self.next[marker] = self.rng.uniform(low, high)
        return self.once(key, self.next[marker])

    def every(self, key, interval, start=0.0):
        """True about once per ``interval`` seconds within this game state."""
        age = self.session.stateAge
        if age < self.next.get(key, start):
            return False
        self.next[key] = age + interval
        return True

    def everyBetween(self, key, low, high, start=0.0):
        """True repeatedly, sampling the next interval only after each event."""
        age = self.session.stateAge
        if key not in self.next:
            self.next[key] = start
        if age < self.next[key]:
            return False
        self.next[key] = age + self.rng.uniform(low, high)
        return True


class _Session(object):
    """Drives every bot in one running minigame."""

    def __init__(self, game, botIds):
        self.game = game
        self.air = game.air
        self.botIds = list(botIds)
        self.bots = [_Player(self, avId) for avId in botIds]
        # With nobody watching, a few games may be hurried along; with a human
        # in the car, bots never take a decision out of their hands.
        self.hasHuman = len(game.avIdList) > len(botIds)
        self.humanIds = [avId for avId in game.avIdList
                         if avId not in self.botIds]
        self.rng = random.Random(game.doId)
        self.play = PLAYBOOK.get(game.minigameId)
        self.state = None
        self.stateAt = 0.0
        self.stateAge = 0.0
        self.frameworkState = None
        self.frameworkAt = 0.0
        self.relocated = set()
        self.joinScheduled = set()
        self.lastPollAt = None
        self.stepTime = POLL_PERIOD
        self.playRetryAt = 0.0
        self.lastPlayErrorAt = -60.0
        self.playFailed = False

    # -- lifecycle ---------------------------------------------------- #

    def start(self):
        if not self.hasHuman:
            self.__relocateBots()
        BotBuildings.notifyBrains(self.air, self.botIds, 'enteredMinigame',
                                  self.game.zoneId)
        taskMgr.doMethodLater(POLL_PERIOD, self.__poll, self.__name('poll'))

    def stop(self):
        taskMgr.remove(self.__name('poll'))
        for bot in self.bots:
            _setBotMotion(self, bot, 'neutral')
        for avId in self.botIds:
            BotBuildings.cancel(self.game, 'botJoin-%s' % avId)
            BotBuildings.cancel(self.game, 'botReady-%s' % avId)
            BotBuildings.cancel(self.game, 'botExit-%s' % avId)

    def __name(self, key):
        return 'botMinigame-%s-%s' % (self.game.doId, key)

    def __relocateBots(self):
        pending = [avId for avId in self.botIds
                   if avId not in self.relocated]
        if pending:
            self.relocated.update(_relocate(self.air, pending, self.game))
        return len(self.relocated) == len(self.botIds)

    # -- helpers used by the playbook --------------------------------- #

    def send(self, bot, fieldName, *args):
        """Send one client message on ``bot``'s behalf."""
        method = getattr(self.game, fieldName, None)
        if method is None:
            return
        asAvatar(self.air, bot.avId, method, *args)

    def index(self, bot):
        try:
            return self.game.avIdList.index(bot.avId)
        except ValueError:
            return 0

    def indexById(self, avId):
        try:
            return self.game.avIdList.index(avId)
        except ValueError:
            return 0

    # -- the loop ----------------------------------------------------- #

    def __poll(self, task):
        game = self.game
        if game is None or game.isDeleted():
            return Task.done
        now = globalClock.getFrameTime()
        if self.lastPollAt is not None:
            self.stepTime = max(0.01, min(0.25, now - self.lastPollAt))
        self.lastPollAt = now

        frameworkState = _stateName(getattr(game, 'frameworkFSM', None))
        if frameworkState != self.frameworkState:
            self.frameworkState = frameworkState
            self.frameworkAt = now
            self.__frameworkChanged(frameworkState)
        self.__maybeBeginMixedJoin(now)

        state = _stateName(getattr(game, 'gameFSM', None))
        if state != self.state:
            self.state = state
            self.stateAt = now
            for bot in self.bots:
                bot.newState()
        self.stateAge = now - self.stateAt

        if (self.play is not None and state
                and now >= self.playRetryAt):
            try:
                self.play(self)
                self.playFailed = False
            except Exception:
                # Optional tactics can fail without silencing the required
                # game protocol for the rest of the match.  Retry at a modest
                # cadence and let _driveProtocolSafety answer any hard
                # barriers while the playbook recovers.
                self.playFailed = True
                self.playRetryAt = now + 1.0
                if now - self.lastPlayErrorAt >= 5.0:
                    self.lastPlayErrorAt = now
                    import traceback
                    traceback.print_exc()
        try:
            _driveProtocolSafety(self)
        except Exception:
            # A belt-and-suspenders guard: the safety path must never be able
            # to take down the single polling task for this minigame.
            pass
        return Task.again

    def __frameworkChanged(self, state):
        if state == 'frameworkWaitClientsJoin':
            if not self.hasHuman:
                self.__relocateBots()
                self.__scheduleJoins()
        elif state == 'frameworkWaitClientsExit':
            for bot in self.bots:
                self.__later(bot, 'botExit', self.rng.uniform(*EXIT_DELAY),
                             lambda b=bot: self.send(b, 'setAvatarExited'))

    def __maybeBeginMixedJoin(self, now):
        if (not self.hasHuman
                or len(self.joinScheduled) == len(self.botIds)
                or self.frameworkState != 'frameworkWaitClientsJoin'):
            if (not self.hasHuman
                    and self.frameworkState == 'frameworkWaitClientsJoin'
                    and len(self.joinScheduled) != len(self.botIds)):
                self.__relocateBots()
                self.__scheduleJoins()
            return
        states = getattr(self.game, 'stateDict', {})
        humansJoined = self.humanIds and all(
            states.get(avId, 0) > 1 for avId in self.humanIds)
        if (not humansJoined
                and now - self.frameworkAt < MIXED_HANDOFF_TIMEOUT):
            return
        self.__relocateBots()
        self.__scheduleJoins()

    def __scheduleJoins(self):
        for bot in self.bots:
            if (bot.avId not in self.relocated
                    or bot.avId in self.joinScheduled):
                continue
            self.joinScheduled.add(bot.avId)
            joinDelay = self.rng.uniform(*JOIN_DELAY)
            self.__later(bot, 'botJoin', joinDelay,
                         lambda b=bot: self.send(b, 'setAvatarJoined'))
            self.__later(bot, 'botReady',
                         joinDelay + self.rng.uniform(*READY_GAP),
                         lambda b=bot: self.send(b, 'setAvatarReady'))

    def __later(self, bot, key, delay, callback):
        BotBuildings.schedule(self.game, '%s-%s' % (key, bot.avId),
                              callback, delay=delay)


def _stateName(fsm):
    if fsm is None:
        return ''
    state = fsm.getCurrentState()
    return state.getName() if state else ''


def _targetRoundAge(session, bot):
    """Return a round-local Target age even when resetRound was not polled."""
    token = getattr(session.game, 'round', None)
    if ('targetSafetyRound' not in bot.data
            or bot.data.get('targetSafetyRound') != token):
        bot.data['targetSafetyRound'] = token
        bot.data['targetSafetyAt'] = session.stateAge
        bot.done.discard('targetSafetyScore')
        bot.done.discard('targetSafetyDone')
    return max(0.0, session.stateAge
               - bot.data.get('targetSafetyAt', session.stateAge))


def _driveProtocolSafety(session):
    """Last-resort answers for minigame barriers that may not time out safely.

    These use the same once-keys as the normal playbooks where possible, so
    they are silent during healthy play.  Their purpose is not to score; it is
    to ensure an optional pathfinding/visual error cannot strand a real
    player in the activity.
    """
    gameId = session.game.minigameId
    state = session.state

    if gameId == ToontownGlobals.RingGameId and state == 'swimming':
        for bot in session.bots:
            group = bot.data.get('ringGroup', 0)
            if (group < RingGameGlobals.NUM_RING_GROUPS
                    and session.stateAge >= 7.5 + 3.0 * group):
                bot.data['ringGroup'] = group + 1
                session.send(bot, 'setToonGotRing', 0)
        return

    if gameId == ToontownGlobals.TargetGameId and state == 'fly':
        for bot in session.bots:
            roundAge = _targetRoundAge(session, bot)
            if (not bot.data.get('targetScored')
                    and roundAge >= 18.0
                    and bot.once('targetSafetyScore', 18.0)):
                # Deliberately far from any ordinary target: this is a safe
                # miss, used only when normal flight/scoring failed.
                session.send(
                    bot, 'setScore', 0.0,
                    TargetGameGlobals.ENVIRON_LENGTH * 2.0)
                bot.data['targetScored'] = True
            if (bot.data.get('targetScored')
                    and not bot.data.get('targetDoneSent')
                    and roundAge >= 19.0
                    and bot.once('targetSafetyDone')):
                session.send(bot, 'setPlayerDone')
                bot.data['targetDoneSent'] = True
        return

    if state == 'play':
        duration = None
        if gameId == ToontownGlobals.CatchGameId:
            duration = CatchGameGlobals.GameDuration
        elif gameId == ToontownGlobals.PairingGameId:
            duration = getattr(session.game, 'gameDuration', 90.0)
        elif gameId == ToontownGlobals.TwoDGameId:
            duration = ToonBlitzGlobals.GameDuration[
                session.game.getSafezoneId()]
        if duration is not None:
            for bot in session.bots:
                if bot.once('done', max(1.0, duration - 1.0)):
                    session.send(bot, 'reportDone')
            return

    if gameId == ToontownGlobals.PatternGameId:
        if state == 'waitClientsReady':
            for bot in session.bots:
                if bot.once('ready', 2.5):
                    session.send(bot, 'reportPlayerReady')
        elif state == 'waitForResults':
            deadline = (PatternGameGlobals.InputTimeout
                        + max(1, int(getattr(session.game, 'round', 1)))
                        - 0.5)
            for bot in session.bots:
                if bot.once('reportPattern', deadline):
                    session.send(bot, 'reportPlayerPattern', [], 0.0)
        return

    if gameId == ToontownGlobals.TugOfWarGameId:
        if state == 'waitClientsReady':
            for bot in session.bots:
                if bot.once('ready', 2.5):
                    session.send(
                        bot, 'reportPlayerReady', _tugSide(session, bot))
        elif state == 'waitForResults' and session.playFailed:
            playAge = session.stateAge - 3.0
            if playAge >= 0.0:
                idealRate, allOut = _tugIdealRate(playAge)
                for bot in session.bots:
                    if bot.every('protocolPull',
                                 TugOfWarGameGlobals.SEND_UPDATE):
                        force = TugOfWarGameGlobals.computeForce(
                            idealRate, idealRate, 1.0, 0.0,
                            1 if allOut else 0)
                        session.send(bot, 'reportCurrentKeyRate',
                                     idealRate, force)


# --------------------------------------------------------------------- #
# The playbook: what a bot does in each game
#
# Every handler runs on the session poll and talks to the game through its
# real client messages.  Anything a handler must do for the *game's* sake
# (rather than the bot's score) is called out in its docstring.


def _playRace(session):
    """Trolley Race: make a useful, but not omniscient, card choice."""
    if session.state != 'waitClientsChoices':
        return
    game = session.game
    for bot in session.bots:
        if not bot.onceBetween('choice', 1.2, 4.2):
            continue
        choice = None
        try:
            position = int(game.avatarPositions.get(bot.avId, 0))
            chance = int(game.chancePositions.get(bot.avId, -1))
            finishGap = RaceGameGlobals.NumberToWin - position
            chanceGap = chance - position
            # The finish and the Toon's own visible chance square are obvious
            # goals to a child.  They still overlook them sometimes.
            if (1 <= finishGap <= 4
                    and bot.rng.random() < 0.65 + 0.30 * bot.skill):
                choice = finishGap
            elif (1 <= chanceGap <= 4
                  and bot.rng.random() < 0.45 + 0.40 * bot.skill):
                choice = chanceGap
        except Exception:
            choice = None
        if choice is None:
            # Bigger cards feel exciting, but keep enough variation that two
            # bots do not continually collide on the same hidden choice.
            choice = bot.rng.choice((1, 2, 2, 3, 3, 4, 4))
        session.send(bot, 'setAvatarChoice', choice)


def _cannonTowerPosition(game):
    """Rebuild the client-seeded water-tower position without loading models."""
    rng = RandomNumGen(game.doId)
    yRange = CannonGameGlobals.TowerYRange
    yMin = int(yRange * 0.3)
    y = rng.randint(yMin, yRange)
    xRange = int(yRange / 2.0)
    x = rng.randint(0, xRange) - int(xRange / 2.0)
    try:
        useDifficulty = config.GetBool('want-minigame-difficulty', 0)
    except Exception:
        useDifficulty = False
    if useDifficulty:
        scale = 0.5 + 0.5 * game.getDifficulty()
        x *= scale
        yCenter = (yMin + yRange) / 2.0
        y = (y - yCenter) * scale + yCenter
    x = float(x) * (float(y) / float(yRange))
    return (x, y - int(yRange / 2.0))


def _cannonShotResult(game, botIndex, rotation, angle):
    """Return ``(impactDuration, missDistance)`` for the stock cannon arc.

    The client obtains the exact launch point from the barrel model.  Its head
    is six units along that barrel, so this model-free calculation uses the
    same transform and deliberately requires a wide safety margin before a
    bot reports a water hit.
    """
    cannonX = (
        botIndex * CannonGameGlobals.CANNON_X_SPACING
        - (game.numPlayers - 1)
        * CannonGameGlobals.CANNON_X_SPACING / 2.0)
    towerX, towerY = _cannonTowerPosition(game)
    rotationRad = math.radians(rotation)
    angleRad = math.radians(angle)
    horizontal = math.cos(angleRad)
    direction = (-math.sin(rotationRad) * horizontal,
                 math.cos(rotationRad) * horizontal,
                 math.sin(angleRad))
    start = (
        cannonX + direction[0] * CannonGameGlobals.HEAD_LAUNCH_OFFSET,
        CannonGameGlobals.CANNON_Y
        + direction[1] * CannonGameGlobals.HEAD_LAUNCH_OFFSET,
        CannonGameGlobals.CANNON_Z + CannonGameGlobals.BARREL_NODE_Z
        + direction[2] * CannonGameGlobals.HEAD_LAUNCH_OFFSET)
    velocity = (
        direction[0] * CannonGameGlobals.INITIAL_VELOCITY,
        direction[1] * CannonGameGlobals.INITIAL_VELOCITY,
        direction[2] * CannonGameGlobals.INITIAL_VELOCITY)

    # Descending intersection with the water disc at the tower top.
    a = -16.0
    b = velocity[2]
    c = start[2] - CannonGameGlobals.TOWER_HEIGHT
    discriminant = b * b - 4.0 * a * c
    if discriminant < 0.0:
        return (None, 1000000.0)
    root = math.sqrt(discriminant)
    roots = [(-b + root) / (2.0 * a),
             (-b - root) / (2.0 * a)]
    positive = [value for value in roots if value > 0.0]
    if not positive:
        return (None, 1000000.0)
    impact = max(positive)
    impactX = start[0] + velocity[0] * impact
    impactY = start[1] + velocity[1] * impact
    miss = _distance2D((impactX, impactY), (towerX, towerY))
    return (impact, miss)


def _dcHundredth(value):
    """Match DCPacker's hundredth quantization, including tie values."""
    return math.floor(value * 100.0 + 0.5) / 100.0


def _cannonAim(session, bot, forceHit=False):
    """Aim from visible geometry, then add skill-dependent motor error."""
    game = session.game
    index = session.index(bot)
    cannonX = (
        index * CannonGameGlobals.CANNON_X_SPACING
        - (game.numPlayers - 1)
        * CannonGameGlobals.CANNON_X_SPACING / 2.0)
    towerX, towerY = _cannonTowerPosition(game)
    rotation = math.degrees(math.atan2(
        -(towerX - cannonX), towerY - CannonGameGlobals.CANNON_Y))
    rotation = max(CannonGameGlobals.CANNON_ROTATION_MIN + 0.25,
                   min(CannonGameGlobals.CANNON_ROTATION_MAX - 0.25,
                       rotation))

    bestAngle = 45.0
    bestMiss = 1000000.0
    bestImpact = None
    angle = CannonGameGlobals.CANNON_ANGLE_MIN
    while angle <= CannonGameGlobals.CANNON_ANGLE_MAX:
        impact, miss = _cannonShotResult(game, index, rotation, angle)
        if miss < bestMiss:
            bestAngle, bestMiss, bestImpact = angle, miss, impact
        angle += 0.5

    if not forceHit:
        rotation += bot.rng.uniform(-1.0, 1.0) * (
            0.35 + 2.8 * (1.0 - bot.skill))
        bestAngle += bot.rng.uniform(-1.0, 1.0) * (
            0.55 + 4.0 * (1.0 - bot.skill))
    rotation = max(CannonGameGlobals.CANNON_ROTATION_MIN + 0.1,
                   min(CannonGameGlobals.CANNON_ROTATION_MAX - 0.1,
                       rotation))
    bestAngle = max(CannonGameGlobals.CANNON_ANGLE_MIN + 0.1,
                    min(CannonGameGlobals.CANNON_ANGLE_MAX - 0.1,
                        bestAngle))
    # These fields travel over the DC as hundredths of a degree.  Use the
    # same visible values for the authoritative landing decision; otherwise
    # a shot just above the tower's apex can be rounded into a miss while the
    # headless bot still reports a win.
    rotation = _dcHundredth(rotation)
    bestAngle = _dcHundredth(bestAngle)
    impact, miss = _cannonShotResult(game, index, rotation, bestAngle)
    # The visible client's model transform may differ by a fraction of a unit.
    # Only the inner half of the water disc is authoritative enough
    # for a headless participant to call.
    safetyRadius = CannonGameGlobals.TOWER_RADIUS * 0.48
    waterImpact = (
        impact if impact is not None and miss <= safetyRadius else None)
    return ((rotation, bestAngle), waterImpact)


def _playCannon(session):
    """Cannon game: swing the barrel and fire; clients fly the Toon from this.

    Only a Toon that lands in the water ends the game.  Remote clients simulate
    a bot's visible shot but will never report its result because the stock
    client only reports its *local* Toon.  The server therefore reports a bot
    hit only when the matching deterministic trajectory lands well inside the
    water disc; otherwise the bot simply lines up another shot.
    """
    if session.state != 'play':
        return
    # The AI remains in play until the winning Toon actually splashes down.
    # Human clients lock their cannon controls as soon as that landing is
    # announced, so headless participants must stop firing during the same
    # interval.
    if getattr(session, 'cannonWinner', False):
        return
    age = session.stateAge
    for bot in session.bots:
        if 'aim' not in bot.data:
            aim, impact = _cannonAim(session, bot)
            bot.data['aim'] = aim
            bot.data['aimImpact'] = impact
            bot.data['prevAim'] = (0.0, 45.0)
            bot.data['fireAt'] = bot.rng.uniform(4.0, 9.0)
        aim = bot.data['aim']
        fireAt = bot.data['fireAt']
        # Swing the barrel over the two seconds before firing, so watching
        # clients see a Toon lining the shot up rather than a snap and a bang.
        if age >= fireAt - 2.0 and bot.every('aim', 0.4):
            t = max(0.0, min(1.0, (age - (fireAt - 2.0)) / 2.0))
            prev = bot.data['prevAim']
            session.send(bot, 'setCannonPosition',
                         prev[0] + (aim[0] - prev[0]) * t,
                         prev[1] + (aim[1] - prev[1]) * t)
        if age >= fireAt:
            # setCannonWillFire carries this time over the DC at centisecond
            # precision.  Base the reported impact on that same visible
            # launch instant so the flight and its score cannot differ by a
            # hundredth at a rounding boundary.
            launchTime = _dcHundredth(
                session.game.getCurrentGameTime())
            session.send(bot, 'setCannonLit', aim[0], aim[1])
            impact = bot.data.get('aimImpact')
            if (impact is not None
                    and not getattr(session, 'cannonWinner', False)):
                session.cannonWinner = True
                session.send(
                    bot, 'setToonWillLandInWater',
                    _dcHundredth(launchTime + impact))
                return
            bot.data['prevAim'] = aim
            forceHit = not session.hasHuman and age >= 12.0
            nextAim, nextImpact = _cannonAim(
                session, bot, forceHit=forceHit)
            bot.data['aim'] = nextAim
            bot.data['aimImpact'] = nextImpact
            bot.data['fireAt'] = age + bot.rng.uniform(8.0, 15.0)


def _playCatch(session):
    """Catch game: run under real scheduled fruit, then report done.

    Reporting done is required -- the done barrier aborts the game on timeout.
    The drop schedule is deterministic from the game doId.  Rebuilding that
    exact schedule is important: estimating an object number from elapsed time
    can award server score for an anvil that the watching client drew.
    """
    if session.state != 'play':
        return
    game = session.game
    schedule = _getCatchSchedule(session)
    if not schedule:
        # Schedule reconstruction is optional behavior; reportDone is not.
        # A malformed/custom schedule must not abort the human's game.
        for bot in session.bots:
            if bot.once('done', CatchGameGlobals.GameDuration - 2.0):
                session.send(bot, 'reportDone')
        return
    duration = CatchGameGlobals.GameDuration
    for bot in session.bots:
        budget = bot.data.setdefault(
            'catches', int(len(schedule) * (0.08 + 0.16 * bot.skill)
                           / game.numPlayers))
        targetNum = bot.data.get('catchTarget')
        if targetNum is not None:
            entry = schedule[targetNum]
            catchAt, target = entry[3], entry[2]
            arrived = _moveBotTo(
                session, bot, target,
                (16.0 + 9.0 * game.getDifficulty()) * bot.moveScale)
            if session.stateAge >= catchAt:
                if arrived and not _catchAlreadyTaken(game, targetNum):
                    session.send(bot, 'claimCatch',
                                 targetNum, _GOOD_DROP_TYPE)
                    bot.data['catches'] = budget - 1
                bot.data.pop('catchTarget', None)
        elif budget > 0 and session.stateAge < duration - 3.0:
            reserved = set(other.data.get('catchTarget')
                           for other in session.bots)
            skipped = bot.data.setdefault('catchSkipped', set())
            toon = session.air.doId2do.get(bot.avId)
            if toon is not None and not toon.isDeleted():
                candidates = []
                for objNum, entry in enumerate(schedule):
                    dropTime, good, target, catchAt = entry
                    if (not good or objNum in reserved or objNum in skipped
                            or _catchAlreadyTaken(game, objNum)
                            or catchAt <= session.stateAge + 0.25):
                        continue
                    travel = _distance2D(toon.getPos(), target)
                    maxTravel = ((16.0 + 9.0 * game.getDifficulty())
                                 * (catchAt - session.stateAge))
                    if travel <= maxTravel:
                        candidates.append((catchAt, objNum))
                if candidates:
                    candidates.sort()
                    catchAt, objNum = candidates[0]
                    # Less capable Toons visibly chase fewer drops and make
                    # more late decisions, rather than scoring invisibly.
                    if bot.rng.random() <= 0.25 + 0.72 * bot.skill:
                        bot.data['catchTarget'] = objNum
                    else:
                        skipped.add(objNum)
        if bot.once('done', duration - 2.0):
            session.send(bot, 'reportDone')


class _CatchScheduleInfo(object):
    """The small client interface RegionDropPlacer needs to make a schedule."""

    class _Notify(object):
        def debug(self, message):
            pass

    notify = _Notify()


def _getCatchSchedule(session):
    schedule = getattr(session, 'catchSchedule', None)
    if schedule is not None:
        return schedule
    game = session.game
    numPlayers = game.numPlayers
    difficulty = game.getDifficulty()
    toonSpeed = 16.0 + (25.0 - 16.0) * difficulty
    areaScale = [1.0, 1.0, 1.5, 2.0][numPlayers - 1]
    linearScale = math.sqrt(areaScale)
    stageWidth = math.sqrt(areaScale * 20.0 * 20.0)
    stageHeight = math.sqrt(areaScale * 15.0 * 15.0)
    runDuration = (math.sqrt(stageWidth * stageWidth
                             + stageHeight * stageHeight)
                   / linearScale / toonSpeed)
    baseline = runDuration / ((1.0 / 3.0 * 0.85) * 2.0)
    dropPeriod = baseline / 2.0
    dropPeriod /= (numPlayers - 1.0) * 0.75 + 1.0

    info = _CatchScheduleInfo()
    info.FirstDropDelay = 0.5
    info.DropPeriod = dropPeriod
    info.MaxDropDuration = baseline
    info.FasterDropDelay = int(2.0 / 3.0
                               * CatchGameGlobals.GameDuration)
    info.FasterDropPeriodMult = 0.5
    info.BaselineDropDuration = baseline
    info.DropRows, info.DropColumns = (
        ((5, 5), (5, 5), (6, 6), (7, 7))[numPlayers - 1])
    info.randomNumGen = RandomNumGen(game.doId)

    scheduler = DropScheduler.DropScheduler(
        CatchGameGlobals.GameDuration, info.FirstDropDelay,
        info.DropPeriod, info.MaxDropDuration, info.FasterDropDelay,
        info.FasterDropPeriodMult)
    totalDrops = 0
    while not scheduler.doneDropping():
        scheduler.stepT()
        totalDrops += 1
    # This is the client's source of truth.  DistributedCatchGameAI's
    # NumFruits table is used for the shared perfect bonus, but the rendered
    # object order is built from this exact 3:1 split.
    numFruits = int(totalDrops * 3.0 / 4.0)
    dropTypes = ['fruit'] * numFruits + ['anvil'] * (
        totalDrops - numFruits)
    info.randomNumGen.shuffle(dropTypes)
    placer = DropPlacer.RegionDropPlacer(info, numPlayers, dropTypes)
    schedule = []
    while not placer.doneDropping():
        dropTime, objName, coords = placer.getNextDrop()
        column, row = coords
        x = (column / float(info.DropColumns - 1) * 2.0 - 1.0)
        y = (row / float(info.DropRows - 1) * 2.0 - 1.0)
        target = (x * stageWidth / 2.0, y * stageHeight / 2.0, 0.0)
        schedule.append((dropTime, objName != 'anvil', target,
                         dropTime + baseline - 0.2))
    session.catchSchedule = schedule
    return schedule


def _catchAlreadyTaken(game, objNum):
    taken = getattr(game, 'caughtList', ())
    return objNum < len(taken) and bool(taken[objNum])


def _playMaze(session):
    """Maze game: follow open tiles to collect treasures.

    Everyone shares the bonus for clearing the maze, so a bot pitching in is
    worth real jellybeans to the player as well.
    """
    if session.state != 'play':
        return
    game = session.game
    mazeData = _getMazeData(game)
    if mazeData is None:
        return
    for bot in session.bots:
        treasureNum = bot.data.get('mazeTreasure')
        if (treasureNum is not None
                and (treasureNum >= len(game.takenTable)
                     or game.takenTable[treasureNum])):
            bot.data.pop('mazeTreasure', None)
            bot.data.pop('mazePath', None)
            bot.data['mazeThinkAt'] = (
                session.stateAge
                + bot.rng.uniform(0.25, 0.75) * bot.reactionScale)
            treasureNum = None
        if treasureNum is None:
            if session.stateAge < bot.data.get('mazeThinkAt', 0.0):
                _setBotMotion(session, bot, 'neutral')
                continue
            reserved = set(
                other.data.get('mazeTreasure') for other in session.bots
                if other is not bot)
            free = [i for i, taken in enumerate(game.takenTable)
                    if (not taken and i not in reserved
                        and i < len(mazeData['treasurePosList']))]
            if not free:
                _setBotMotion(session, bot, 'neutral')
                continue
            toon = session.air.doId2do.get(bot.avId)
            if toon is None or toon.isDeleted():
                continue
            # Children generally run to something nearby, but do not calculate
            # a globally perfect collection route.  Pick among the nearest few
            # visible goals, with sharper bots more likely to take the closest.
            ranked = sorted(
                free, key=lambda index: _distance2D(
                    toon.getPos(), mazeData['treasurePosList'][index]))
            choiceCount = min(len(ranked), 1 if (
                bot.rng.random() < 0.45 + 0.45 * bot.skill) else 3)
            candidates = list(ranked[:choiceCount])
            treasureNum = None
            path = []
            while candidates and not path:
                candidate = bot.rng.choice(candidates)
                candidates.remove(candidate)
                path = _mazePath(
                    mazeData, toon.getPos(),
                    mazeData['treasurePosList'][candidate])
                if path:
                    treasureNum = candidate
            if treasureNum is None:
                bot.data['mazeThinkAt'] = session.stateAge + 0.5
                continue
            bot.data['mazeTreasure'] = treasureNum
            bot.data['mazePath'] = path
        path = bot.data.get('mazePath', [])
        if path and not _moveBotTo(
                session, bot, path[0],
                (7.5 + 1.5 * bot.skill) * bot.moveScale):
            continue
        if path:
            path.pop(0)
            if path:
                continue
        if bot.every('mazeGrab', 1.0, start=0.0):
            session.send(bot, 'claimTreasure', treasureNum)
            bot.data.pop('mazeTreasure', None)
            bot.data.pop('mazePath', None)


def _playTag(session):
    """Tag: commit to a chase while IT; evade and scavenge otherwise."""
    if session.state != 'play':
        return
    game = session.game
    for bot in session.bots:
        toon = session.air.doId2do.get(bot.avId)
        if toon is None or toon.isDeleted():
            continue
        if getattr(game, 'itAvId', None) == bot.avId:
            targets = [avId for avId in game.avIdList if avId != bot.avId
                       and session.air.doId2do.get(avId) is not None]
            if not targets:
                _setBotMotion(session, bot, 'neutral')
                continue
            targetId = bot.data.get('tagTarget')
            if (targetId not in targets
                    or session.stateAge >=
                    bot.data.get('tagRetargetAt', 0.0)):
                # Do not twitch to a different nearest Toon every frame.
                targetId = min(
                    targets, key=lambda avId: _distance2D(
                        toon.getPos(),
                        session.air.doId2do[avId].getPos()))
                bot.data['tagTarget'] = targetId
                bot.data['tagRetargetAt'] = (
                    session.stateAge
                    + bot.rng.uniform(1.0, 2.4) * bot.reactionScale)
            target = session.air.doId2do.get(targetId)
            if target is None:
                continue
            if (_distance2D(toon.getPos(), target.getPos()) <= 1.6
                    and session.stateAge >=
                    bot.data.get('tagCooldownUntil', 0.0)):
                session.send(bot, 'tag', targetId)
                bot.data['tagCooldownUntil'] = session.stateAge + 0.8
                bot.data['tagRetargetAt'] = session.stateAge + 0.6
                continue
            targetPos = target.getPos()
            observed = bot.data.get('tagObserved')
            if observed is not None:
                oldAt, oldPos = observed
                elapsed = max(0.05, session.stateAge - oldAt)
                lead = 0.18 + 0.35 * bot.skill
                targetPos = (
                    targetPos[0] + (targetPos[0] - oldPos[0]) / elapsed * lead,
                    targetPos[1] + (targetPos[1] - oldPos[1]) / elapsed * lead,
                    targetPos[2])
            bot.data['tagObserved'] = (
                session.stateAge, target.getPos())
            speed = OTPGlobals.ToonForwardSpeed * 1.3 * bot.moveScale
            if _moveBotTo(session, bot, targetPos, speed):
                session.send(bot, 'tag', targetId)
                bot.data['tagCooldownUntil'] = session.stateAge + 0.8
                bot.data['tagRetargetAt'] = session.stateAge + 0.6
            continue

        it = session.air.doId2do.get(getattr(game, 'itAvId', None))
        if it is not None and not it.isDeleted():
            threatDistance = _distance2D(toon.getPos(), it.getPos())
        else:
            threatDistance = 1000000.0
        if threatDistance < 8.0 + 3.0 * bot.skill:
            # A little sideways feint keeps runners from forming a perfectly
            # straight line away from IT.
            pos = toon.getPos()
            itPos = it.getPos()
            dx, dy = pos[0] - itPos[0], pos[1] - itPos[1]
            length = max(0.01, math.sqrt(dx * dx + dy * dy))
            side = -1.0 if bot.risk < 0.55 else 1.0
            flee = (pos[0] + dx / length * 7.0 - dy / length * 2.5 * side,
                    pos[1] + dy / length * 7.0 + dx / length * 2.5 * side,
                    pos[2])
            flee = _clampArenaPoint(flee, 18.0)
            _moveBotTo(
                session, bot, flee,
                OTPGlobals.ToonForwardSpeed * bot.moveScale)
            bot.data.pop('tagTreasure', None)
            continue

        planner = getattr(game, 'tagTreasurePlanner', None)
        allLive = [t for t in getattr(planner, 'treasures', ())
                   if t is not None and not t.isDeleted()]
        claimed = bot.data.setdefault('tagClaimedTreasures', set())
        claimed.intersection_update(allLive)
        live = [treasure for treasure in allLive
                if treasure not in claimed]
        if not live:
            _setBotMotion(session, bot, 'neutral')
            continue
        treasure = bot.data.get('tagTreasure')
        if treasure not in live:
            # Prefer a nearby pickup that does not run directly under IT.
            def treasureCost(candidate):
                position = candidate.getPosition()
                cost = _distance2D(toon.getPos(), position)
                if it is not None and not it.isDeleted():
                    cost += max(
                        0.0, 10.0 - _distance2D(it.getPos(), position))
                return cost
            nearby = sorted(live, key=treasureCost)[:min(3, len(live))]
            treasure = bot.rng.choice(nearby)
            bot.data['tagTreasure'] = treasure
        if _moveBotTo(session, bot, treasure.getPosition(),
                      OTPGlobals.ToonForwardSpeed * bot.moveScale):
            asAvatar(session.air, bot.avId, treasure.requestGrab)
            claimed.add(treasure)
            bot.data.pop('tagTreasure', None)


def _playPattern(session):
    """Pattern game: watch the pattern, then tap it back.

    Reporting ready is required -- the round barrier aborts the game outright
    when a client stays silent.  The button presses are broadcast, so a human
    watches the bot's buttons light up one at a time like anyone else's.
    """
    game = session.game
    if session.state == 'waitClientsReady':
        for bot in session.bots:
            if bot.onceBetween('ready', 0.4, 1.2):
                session.send(bot, 'reportPlayerReady')
        return
    if session.state != 'waitForResults':
        return
    pattern = list(getattr(game, 'pattern', ()))
    if not pattern:
        return
    for bot in session.bots:
        answer = bot.data.get('answer')
        if answer is None or bot.data.get('answerRound') != len(pattern):
            # A longer pattern is harder to hold on to.  Every Toon has its own
            # stable aptitude, so a sharp bot is faster and more accurate while
            # an easily-confused bot visibly misses more often.
            answer = list(pattern)
            confidence = (0.20 + 0.78 * bot.skill
                          - 0.045 * max(0, len(pattern) - 2))
            confidence = max(0.08, min(0.98, confidence))
            if bot.rng.random() > confidence:
                index = bot.rng.randrange(len(answer))
                answer[index] = (answer[index] + bot.rng.randint(1, 3)) % 4
            roundNumber = max(1, int(getattr(game, 'round', 1)))
            stepDuration = PatternGameGlobals.getDanceStepDuration(roundNumber)
            presentation = PatternGameGlobals.getServerPatternDuration(
                roundNumber, len(pattern))
            # The base pause is also a small network/frame-sync cushion: a
            # remote client must enter getUserInput before it receives the
            # first broadcast button press.
            reaction = (bot.rng.uniform(0.35, 0.60)
                        + (1.0 - bot.skill) * bot.rng.uniform(0.45, 1.0))
            paceLow = 0.58 + 0.30 * (1.0 - bot.skill)
            paceHigh = 0.78 + 0.34 * (1.0 - bot.skill)
            bot.data['answer'] = answer
            bot.data['answerRound'] = len(pattern)
            bot.data['pressed'] = 0
            bot.data['patternStepDuration'] = stepDuration
            bot.data['patternInputStart'] = presentation + reaction
            bot.data['patternInputTime'] = reaction
            bot.data['patternStepInterval'] = (
                stepDuration * bot.rng.uniform(paceLow, paceHigh))
            bot.data.pop('patternReportAt', None)
            bot.data.pop('patternSubmitted', None)
        pressed = bot.data.get('pressed', 0)
        reportAt = bot.data.get('patternReportAt')
        if reportAt is not None:
            if (session.stateAge >= reportAt
                    and bot.once('reportPattern', reportAt)):
                submitted = bot.data.get('patternSubmitted', [])
                session.send(bot, 'reportPlayerPattern', submitted,
                             bot.data.get('patternInputTime', 0.0))
            continue
        interval = bot.data['patternStepInterval']
        inputStart = bot.data['patternInputStart']
        if pressed < len(answer) and bot.every('press', interval,
                                               start=inputStart):
            wrong = 0 if answer[pressed] == pattern[pressed] else 1
            session.send(bot, 'reportButtonPress', answer[pressed], wrong)
            pressed += 1
            bot.data['pressed'] = pressed
            bot.data['patternInputTime'] += (
                0.0 if pressed == 1 else interval)
            # A real client stops accepting input on its first mistake.  Wait
            # for this final dance/fall animation before sending the result.
            if wrong or pressed >= len(answer):
                bot.data['patternSubmitted'] = answer[:pressed]
                bot.data['patternReportAt'] = (
                    session.stateAge + bot.data['patternStepDuration'])


def _playRing(session):
    """Ring game: steer to this Toon's real moving ring, then report it.

    Required: the ring game has no server timer whatsoever.  It ends when
    every Toon has answered for all sixteen groups, and a silent bot would
    leave a real player treading water indefinitely.  Ring tracks are rebuilt
    from the same doId-seeded RNG as the client, so the position a bot swims
    toward is the position the watching player actually sees.
    """
    if session.state != 'swimming':
        return
    plans = _getRingPlans(session)
    if not plans:
        return
    for bot in session.bots:
        group = bot.data.get('ringGroup', 0)
        if group >= RingGameGlobals.NUM_RING_GROUPS:
            continue
        arrival = 6.0 + 3.0 * group
        botIndex = session.index(bot)
        targetAge = min(
            arrival,
            session.stateAge + 0.35 + 1.35 * bot.skill)
        target = _ringPositionAt(session, group, botIndex, targetAge)
        if target is None:
            continue
        decisionKey = 'ringDecision-%s' % group
        if decisionKey not in bot.data:
            willHit = bot.rng.random() < 0.38 + 0.54 * bot.skill
            if willHit:
                error = (RingGameGlobals.RING_RADIUS
                         * (1.0 - bot.skill) * 0.55)
                offset = (bot.rng.uniform(-error, error),
                          bot.rng.uniform(-error, error))
            else:
                miss = (RingGameGlobals.RING_RADIUS
                        * bot.rng.uniform(1.2, 1.8))
                offset = (bot.rng.choice((-miss, miss)),
                          bot.rng.uniform(-miss * 0.35, miss * 0.35))
            bot.data[decisionKey] = offset
        offset = bot.data[decisionKey]
        target = (
            max(-RingGameGlobals.MAX_TOONXZ,
                min(RingGameGlobals.MAX_TOONXZ, target[0] + offset[0])),
            target[1],
            max(-RingGameGlobals.MAX_TOONXZ,
                min(RingGameGlobals.MAX_TOONXZ, target[2] + offset[1])))
        _moveBotInXZ(
            session, bot, target, 8.5 + 2.5 * bot.skill,
            'swim', 0.0)
        if session.stateAge < arrival:
            continue
        toon = session.air.doId2do.get(bot.avId)
        success = 0
        if toon is not None and not toon.isDeleted():
            realTarget = _ringPositionAt(
                session, group, botIndex, arrival)
            if realTarget is not None:
                success = int(
                    _distanceXZ(toon.getPos(), realTarget)
                    <= RingGameGlobals.RING_RADIUS * 1.025)
        bot.data['ringGroup'] = group + 1
        session.send(bot, 'setToonGotRing', success)


def _ringPositionAt(session, groupIndex, toonIndex, age):
    """Evaluate one client-generated ring track at a game-relative age."""
    groups = getattr(session, 'ringTrackGroups', ())
    try:
        trackGroup = groups[groupIndex]
        normT = (age / trackGroup.period + trackGroup.tOffset) % 1.0
        if trackGroup.reverseFlag:
            normT = 1.0 - normT
        ringT = (
            normT + trackGroup.trackTOffsets[toonIndex]) % 1.0
        pos = trackGroup.tracks[toonIndex].eval(ringT)
        return (pos[0] * RingGameGlobals.MAX_TOONXZ, 0.0,
                pos[1] * RingGameGlobals.MAX_TOONXZ)
    except (AttributeError, IndexError, TypeError, ZeroDivisionError):
        return None


def _getRingPlans(session):
    plans = getattr(session, 'ringPlans', None)
    if plans is not None:
        return plans
    game = session.game
    try:
        rng = RandomNumGen(game.doId)
        pattern = RingGameGlobals.getRingDifficultyPattern(
            game.getSafezoneId(), rng)
        groups = [RingTrackGroups.getRandomRingTrackGroup(
            pattern[index], game.numPlayers, rng)
                  for index in range(RingGameGlobals.NUM_RING_GROUPS)]
    except Exception:
        session.ringPlans = []
        return []
    session.ringTrackGroups = groups
    plans = []
    for groupIndex, _trackGroup in enumerate(groups):
        arrival = 6.0 + 3.0 * groupIndex
        positions = []
        for index in range(game.numPlayers):
            pos = _ringPositionAt(
                session, groupIndex, index, arrival)
            if pos is None:
                session.ringPlans = []
                return []
            positions.append(pos)
        plans.append(positions)
    session.ringPlans = plans
    return plans


def _tugSide(session, bot):
    """Which end of the rope this bot pulls from.

    Against a Cog the whole car is on one side; Toon versus Toon the clients
    split the (reshuffled) player order down the middle, first half on the
    left.  Guessing wrong is not cosmetic -- the server sums forces by side,
    so a bot on the wrong end would be pulling for the other team.
    """
    game = session.game
    gameType = getattr(game, 'gameType', TugOfWarGameGlobals.TOON_VS_COG)
    if gameType != TugOfWarGameGlobals.TOON_VS_TOON:
        return 0
    return 0 if session.index(bot) < (game.numPlayers + 1) // 2 else 1


def _tugIdealRate(playAge):
    elapsed = 0.0
    schedule = TugOfWarGameGlobals.TARGET_RATE_SCHEDULE
    for index, (duration, rate) in enumerate(schedule):
        elapsed += duration
        if playAge < elapsed:
            return (rate, index == len(schedule) - 1)
    return (schedule[-1][1], True)


def _playTugOfWar(session):
    """Tug of War: take a side and pull.

    Both halves are required.  Without a ready report the contest is called
    off before it starts; without key-rate reports the rope only advances on
    frames every player has reported, so the human's pulling would do nothing.
    """
    game = session.game
    if session.state == 'waitClientsReady':
        for bot in session.bots:
            if bot.onceBetween('ready', 0.5, 1.5):
                session.send(bot, 'reportPlayerReady', _tugSide(session, bot))
        return
    if session.state != 'waitForResults':
        return
    # The client spends about three seconds on READY/GO before accepting keys.
    playAge = session.stateAge - 3.0
    if playAge < 0.0:
        return
    idealRate, allOut = _tugIdealRate(playAge)
    for bot in session.bots:
        if not bot.every('pull', TugOfWarGameGlobals.SEND_UPDATE,
                         start=3.0):
            continue
        if bot.data.get('tugIdealRate') != idealRate:
            bot.data['tugIdealRate'] = idealRate
            bot.data['tugReactAt'] = (
                session.stateAge
                + bot.rng.uniform(0.20, 0.75) * bot.reactionScale)
        keyRate = bot.data.get('tugKeyRate', max(1, idealRate - 2))
        if session.stateAge >= bot.data.get('tugReactAt', 0.0):
            errorChance = 0.30 - 0.22 * bot.skill
            if bot.rng.random() < errorChance:
                keyRate = idealRate + bot.rng.choice((-2, -1, 1, 2))
            else:
                keyRate = idealRate + (
                    1 if bot.rng.random() < 0.18 * (1.0 - bot.skill)
                    else 0)
            keyRate = max(1, int(keyRate))
            bot.data['tugKeyRate'] = keyRate

        if keyRate in (idealRate, idealRate + 1):
            rateMatchAward = bot.data.get('tugMatchAward', 0.0) + 0.6
        else:
            rateMatchAward = 0.0
        bot.data['tugMatchAward'] = rateMatchAward
        side = _tugSide(session, bot)
        sameSide = [other for other in session.bots
                    if _tugSide(session, other) == side]
        humanSameSide = [avId for avId in session.humanIds
                         if (0 if session.indexById(avId) <
                             (game.numPlayers + 1) // 2 else 1) == side]
        advantage = 1.0
        if (getattr(game, 'gameType',
                    TugOfWarGameGlobals.TOON_VS_COG)
                == TugOfWarGameGlobals.TOON_VS_TOON
                and len(sameSide) + len(humanSameSide) == 1):
            advantage = 2.0
        force = TugOfWarGameGlobals.computeForce(
            keyRate, idealRate, advantage, rateMatchAward,
            1 if allOut else 0)
        session.send(bot, 'reportCurrentKeyRate', keyRate, force)


def _travelPreferredDirection(game, avId):
    """Return the visible branch toward this Toon's bonus, if one exists."""
    try:
        layout = TravelGameGlobals.BoardLayouts[game.boardIndex]
        current = game.currentSwitch
        target = game.avIdBonuses[avId][0]
        links = layout[current]['links']
    except (AttributeError, IndexError, KeyError, TypeError):
        return None

    def reaches(node, seen):
        if node == target:
            return True
        if node in seen or node not in layout:
            return False
        seen.add(node)
        return any(reaches(child, seen) for child in layout[node]['links'])

    for direction, child in enumerate(links):
        if reaches(child, set()):
            return direction
    return None


def _playTravel(session):
    """Travel game: spend some votes on a direction."""
    if session.state != 'waitClientsChoices':
        return
    game = session.game
    for bot in session.bots:
        if not bot.onceBetween('vote', 1.2, 4.5):
            continue
        available = int(game.currentVotes.get(bot.avId, 0))
        votes = 0
        if available > 0:
            low = max(1, int(round(available * (0.25 + 0.20 * bot.risk))))
            high = max(low, int(round(
                available * (0.55 + 0.35 * bot.risk))))
            votes = bot.rng.randint(low, min(available, high))
        direction = _travelPreferredDirection(game, bot.avId)
        if (direction is None
                or bot.rng.random() > 0.50 + 0.40 * bot.skill):
            direction = bot.rng.randrange(TravelGameGlobals.MaxDirections)
        session.send(bot, 'setAvatarChoice', votes, direction)


def _meanEndingPositions(reports):
    """Elementwise mean of valid Ice physics reports."""
    if not reports:
        return None
    size = min(len(report) for report in reports)
    if size <= 0:
        return None
    mean = []
    for index in range(size):
        try:
            coords = [report[index] for report in reports]
            mean.append([
                sum(float(coord[0]) for coord in coords) / len(coords),
                sum(float(coord[1]) for coord in coords) / len(coords),
                sum(float(coord[2]) for coord in coords) / len(coords)])
        except (IndexError, TypeError, ValueError):
            return None
    return mean


def _playIce(session):
    """Ice game: aim the tire at the middle of the target.

    The ending-position report is the important one: the round only advances
    once every client has sent its own physics result, and waiting out that
    fifteen second timeout every round would make the game a slideshow.  A bot
    has no physics of its own, so it seconds whatever a real client reported
    (which keeps the server's average exact) and only falls back to the last
    known positions when there is no client to agree with.
    """
    game = session.game
    if session.state == 'waitClientsChoices':
        for bot in session.bots:
            if not bot.onceBetween('shot', 1.2, 4.2):
                continue
            index = session.index(bot)
            try:
                pos = game.finalEndingPositions[index]
                heading = math.degrees(math.atan2(pos[0], -pos[1]))
            except Exception:
                heading = bot.rng.uniform(0.0, 360.0)
            heading += bot.rng.uniform(-1.0, 1.0) * 45.0 * (1.0 - bot.skill)
            session.send(bot, 'setAvatarChoice',
                         int(bot.rng.uniform(45.0, 100.0) * bot.skill),
                         heading)
        return
    if session.state == 'waitEndingPositions':
        reported = None
        reports = getattr(game, 'avatarEndingPositions', {})
        if session.hasHuman:
            activeHumans = [avId for avId in session.humanIds
                            if getattr(game, 'stateDict', {}).get(avId, 1) != 0]
            humanReports = [reports[avId] for avId in activeHumans
                            if avId in reports]
            if (humanReports
                    and (len(humanReports) == len(activeHumans)
                         or session.stateAge >=
                         IceGameGlobals.InputTimeout - 4.0)):
                reported = _meanEndingPositions(humanReports)
            elif session.stateAge >= IceGameGlobals.InputTimeout - 4.0:
                # If every rendering client dropped its physics report, use
                # the AI's last authoritative positions rather than making
                # the remaining human sit through the full barrier timeout.
                reported = [[p[0], p[1], p[2]]
                            for p in game.finalEndingPositions]
        for bot in session.bots:
            if reported is not None:
                if bot.once('positions', 0.4):
                    session.send(bot, 'endingPositions', reported)
            elif (not session.hasHuman and bot.once('positions', 2.0)):
                session.send(bot, 'endingPositions',
                             [[p[0], p[1], p[2]]
                              for p in game.finalEndingPositions])
        return
    if session.state == 'scoreMatch':
        for bot in session.bots:
            if bot.onceBetween('movieDone', 0.5, 1.5):
                session.send(bot, 'reportScoringMovieDone')


def _playDiving(session):
    """Diving game: swim down, pick up a chest, and return it to the boat."""
    if session.state != 'swimming':
        return
    game = session.game
    for bot in session.bots:
        budget = bot.data.setdefault('dives', int(2 + 6 * bot.skill))
        if budget <= 0:
            _setBotMotion(session, bot, 'neutral')
            continue
        chestId = bot.data.setdefault(
            'diveChest', session.index(bot) % max(1, game.numPlayers))
        carriers = getattr(game, 'treasureCarriers', None)
        if carriers is not None:
            carried = set(carriers.values())
            if (chestId in carried
                    and carriers.get(bot.avId) != chestId):
                free = [index for index in range(game.numPlayers)
                        if index not in carried]
                if not free:
                    continue
                chestId = min(free)
                bot.data['diveChest'] = chestId
        phase = bot.data.setdefault('divePhase', 'down')
        treasureX = -15.0 + 10.0 * chestId
        positions = getattr(game, 'treasurePositions', None)
        if positions is not None and chestId < len(positions):
            treasureX = positions[chestId]
        if phase == 'down':
            if session.stateAge < bot.data.get('diveWaitUntil', 0.0):
                _setBotMotion(session, bot, 'neutral')
                continue
            if not _moveBotInXZ(session, bot, (treasureX, -1.0, -36.0),
                                10.0, 'swim'):
                continue
            session.send(bot, 'pickupTreasure', chestId)
            if (carriers is not None
                    and carriers.get(bot.avId) != chestId):
                bot.data.pop('diveChest', None)
                continue
            bot.data['divePhase'] = 'up'
            bot.data['diveWaitUntil'] = session.stateAge + 0.8
        elif phase == 'up':
            if session.stateAge < bot.data.get('diveWaitUntil', 0.0):
                continue
            if not _moveBotInXZ(session, bot, (treasureX, -1.0, 35.0),
                                10.0, 'swim'):
                continue
            session.send(bot, 'treasureRecovered')
            if carriers is None or bot.avId not in carriers:
                bot.data['dives'] = budget - 1
            bot.data['divePhase'] = 'down'
            bot.data['diveWaitUntil'] = session.stateAge + 1.8


def _playTarget(session):
    """Target game (Ride the Wind): steer for a target, then report done.

    Reporting done is required: the round's score barrier times out into an
    empty handler, so a silent bot leaves the round -- and the player in it --
    stuck until the trolley zone is torn down.
    """
    if session.state != 'fly':
        return
    game = session.game
    targets = list(getattr(game, 'targetsPlaced', ()))
    for bot in session.bots:
        roundToken = getattr(game, 'round', None)
        if ('targetRound' not in bot.data
                or bot.data.get('targetRound') != roundToken):
            for key in ('targetLanding', 'targetLandAt', 'targetStart',
                        'targetScored', 'targetDoneSent'):
                bot.data.pop(key, None)
            bot.data['targetRound'] = roundToken
            bot.data['targetRoundAt'] = session.stateAge
            # resetRound is only 0.1s and can occur between polls.  State-local
            # once() bookkeeping therefore cannot be the round token.
            bot.done.discard('targetScored')
            bot.done.discard('done')
        roundAge = max(
            0.0, session.stateAge - bot.data.get(
                'targetRoundAt', session.stateAge))
        landing = bot.data.get('targetLanding')
        if landing is None:
            if targets:
                x, y, _kind = bot.rng.choice(targets)
                spread = 22.0 * (1.0 - bot.skill)
                landing = (x + bot.rng.uniform(-spread, spread),
                           y + bot.rng.uniform(-spread, spread), 1.0)
            else:
                # A custom/broken target layout still needs every participant
                # to score a miss and clear the server's no-op timeout barrier.
                landing = (
                    bot.rng.uniform(-TargetGameGlobals.ENVIRON_WIDTH * 0.2,
                                    TargetGameGlobals.ENVIRON_WIDTH * 0.2),
                    TargetGameGlobals.ENVIRON_LENGTH * 1.8, 1.0)
            bot.data['targetLanding'] = landing
            bot.data['targetLandAt'] = bot.rng.uniform(8.0, 13.0)
        if landing is not None and not bot.data.get('targetScored'):
            landAt = bot.data['targetLandAt']
            if _moveBotFlight(
                    session, bot, landing, landAt, elapsed=roundAge):
                session.send(bot, 'setScore', landing[0], landing[1])
                bot.data['targetScored'] = True
        if (bot.data.get('targetScored')
                and not bot.data.get('targetDoneSent')
                and roundAge >= bot.data.get('targetLandAt', 8.0) + 1.0):
            session.send(bot, 'setPlayerDone')
            bot.data['targetDoneSent'] = True


def _setBotMotion(session, bot, anim):
    """Broadcast a bot's locomotion state without repeating the same field."""
    if bot.data.get('motionAnim') == anim:
        return
    toon = session.air.doId2do.get(bot.avId)
    if toon is None or toon.isDeleted():
        return
    bot.data['motionAnim'] = anim
    try:
        toon.b_setAnimState(anim, 1.0)
    except Exception:
        pass


def _distance2D(a, b):
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    return math.sqrt(dx * dx + dy * dy)


def _clampArenaPoint(point, radius):
    """Clamp an X/Y point to a circular arena without changing its Z."""
    distance = math.sqrt(point[0] * point[0] + point[1] * point[1])
    if distance <= radius or distance <= 0.0001:
        return point
    scale = radius / distance
    return (point[0] * scale, point[1] * scale, point[2])


def _angleDelta(current, desired):
    """Smallest signed heading change from current to desired."""
    return (desired - current + 180.0) % 360.0 - 180.0


def _moveBotTo(session, bot, target, speed=None, movingAnim='run'):
    """Walk toward a flat target with a visible, human-rate turn."""
    toon = session.air.doId2do.get(bot.avId)
    if toon is None or toon.isDeleted():
        return False
    try:
        pos = toon.getPos()
        dx = target[0] - pos[0]
        dy = target[1] - pos[1]
        distance = math.sqrt(dx * dx + dy * dy)
        if distance <= 0.8:
            toon.setPosHpr(target[0], target[1], target[2], toon.getH(),
                           0.0, 0.0)
            toon.sendCurrentPosition()
            _setBotMotion(session, bot, 'neutral')
            return True
        heading = math.degrees(math.atan2(-dx, dy))
        if speed is None:
            speed = PairingGameGlobals.ToonSpeed * bot.moveScale
        currentH = toon.getH()
        deltaH = _angleDelta(currentH, heading)
        maxTurn = (OTPGlobals.ToonRotateSpeed
                   * bot.profile['turnSpeedScale']
                   * session.stepTime)
        newH = currentH + max(-maxTurn, min(maxTurn, deltaH))
        # Children turn, then accelerate into the line instead of translating
        # sideways at full speed while their avatar faces somewhere else.
        turnScale = max(0.18, math.cos(
            math.radians(min(85.0, abs(deltaH)))))
        step = min(distance, speed * turnScale * session.stepTime)
        toon.setPosHpr(pos[0] + dx / distance * step,
                       pos[1] + dy / distance * step,
                       target[2], newH, 0.0, 0.0)
        _setBotMotion(session, bot, movingAnim)
        toon.sendCurrentPosition()
    except Exception:
        return False
    return False


def _distanceXZ(a, b):
    dx = b[0] - a[0]
    dz = b[2] - a[2]
    return math.sqrt(dx * dx + dz * dz)


def _moveBotInXZ(session, bot, target, speed, movingAnim, pitch=180.0):
    """Move in Diving's X/Z plane while preserving its fixed Y coordinate."""
    toon = session.air.doId2do.get(bot.avId)
    if toon is None or toon.isDeleted():
        return False
    try:
        pos = toon.getPos()
        dx = target[0] - pos[0]
        dz = target[2] - pos[2]
        distance = math.sqrt(dx * dx + dz * dz)
        if distance <= 0.8:
            toon.setPosHpr(target[0], target[1], target[2], toon.getH(),
                           pitch, 0.0)
            toon.sendCurrentPosition()
            _setBotMotion(session, bot, 'neutral')
            return True
        step = min(distance, speed * session.stepTime)
        toon.setPosHpr(pos[0] + dx / distance * step, target[1],
                       pos[2] + dz / distance * step, toon.getH(),
                       pitch, 0.0)
        _setBotMotion(session, bot, movingAnim)
        toon.sendCurrentPosition()
    except Exception:
        return False
    return False


def _moveBotFlight(session, bot, landing, landAt, elapsed=None):
    """Move a Ride the Wind bot along a visible airborne landing arc."""
    toon = session.air.doId2do.get(bot.avId)
    if toon is None or toon.isDeleted():
        return False
    try:
        start = bot.data.get('targetStart')
        if start is None:
            start = toon.getPos()
            bot.data['targetStart'] = start
        if elapsed is None:
            elapsed = session.stateAge
        progress = max(0.0, min(1.0, elapsed / landAt))
        x = start[0] + (landing[0] - start[0]) * progress
        y = start[1] + (landing[1] - start[1]) * progress
        groundZ = start[2] + (landing[2] - start[2]) * progress
        z = groundZ + math.sin(math.pi * progress) * 24.0
        toon.setPosHpr(x, y, z, 0.0, 0.0, 0.0)
        _setBotMotion(session, bot, 'swim')
        toon.sendCurrentPosition()
        return progress >= 1.0
    except Exception:
        return False


def _getMazeData(game):
    try:
        mazeName = MazeGameGlobals.getMazeName(
            game.doId, game.numPlayers, MazeData.mazeNames)
        return MazeData.mazeData[mazeName]
    except Exception:
        return None


def _mazePath(mazeData, start, goal):
    """Return world-space waypoints along the maze's walkable tile graph."""
    width = mazeData['width']
    height = mazeData['height']
    originX = mazeData['originX']
    originY = mazeData['originY']
    collision = mazeData['collisionTable']
    cell = MazeData.CELL_WIDTH

    def worldToTile(pos):
        return (int(pos[0] / cell + originX),
                int(pos[1] / cell + originY))

    def walkable(tile):
        x, y = tile
        if x <= 0 or y <= 0 or x >= width or y >= height:
            return False
        return not (collision[y][x] or collision[y - 1][x]
                    or collision[y][x - 1] or collision[y - 1][x - 1])

    startTile = worldToTile(start)
    goalTile = worldToTile(goal)
    if not walkable(startTile) or not walkable(goalTile):
        return []
    queue = [startTile]
    previous = {startTile: None}
    for tile in queue:
        if tile == goalTile:
            break
        x, y = tile
        for neighbor in ((x + 1, y), (x - 1, y),
                         (x, y + 1), (x, y - 1)):
            if neighbor not in previous and walkable(neighbor):
                previous[neighbor] = tile
                queue.append(neighbor)
    if goalTile not in previous:
        return []
    tiles = []
    tile = goalTile
    while tile != startTile:
        tiles.append(tile)
        tile = previous[tile]
    tiles.reverse()
    path = [((tile[0] - originX) * cell,
             (tile[1] - originY) * cell, goal[2]) for tile in tiles]
    if not path or _distance2D(path[-1], goal) > 0.1:
        path.append((goal[0], goal[1], goal[2]))
    return path


def _pairingFaceUp(game, excludeAvId=None):
    faceUp = []
    for avId, cardList in getattr(game, 'faceUpDict', {}).items():
        if avId != excludeAvId:
            faceUp += list(cardList)
    return faceUp


def _observePairingCards(session, bot):
    """Update one bot's fallible memory from cards currently face up."""
    game = session.game
    cards = list(getattr(game, 'cards', ()))
    inactive = set(getattr(game, 'inactiveList', ()))
    memory = bot.data.setdefault('pairingMemory', {})
    order = bot.data.setdefault('pairingMemoryOrder', [])
    for index in list(memory):
        if index in inactive or index >= len(cards):
            memory.pop(index, None)
            if index in order:
                order.remove(index)

    visible = set(_pairingFaceUp(game))
    previous = bot.data.get('pairingVisible', set())
    ownVisible = set(getattr(game, 'faceUpDict', {}).get(bot.avId, ()))
    for index in visible - previous:
        chance = (0.78 if index in ownVisible else 0.58) + 0.35 * bot.skill
        if bot.rng.random() > min(0.98, chance):
            continue
        try:
            memory[index] = cards[index].rank
        except (AttributeError, IndexError):
            continue
        if index in order:
            order.remove(index)
        order.append(index)
    bot.data['pairingVisible'] = visible

    capacity = max(
        4, int(round((5.0 + 9.0 * bot.skill) * bot.memoryScale)))
    while len(order) > capacity:
        forgotten = order.pop(0)
        memory.pop(forgotten, None)
    if (memory and bot.everyBetween('pairingForget', 7.0, 12.0,
                                    start=8.0)
            and bot.rng.random() > 0.50 + 0.45 * bot.skill):
        forgotten = bot.rng.choice(list(memory.keys()))
        memory.pop(forgotten, None)
        if forgotten in order:
            order.remove(forgotten)


def _choosePairingCard(session, bot):
    """Choose a cooperative card from what the bot has already seen."""
    game = session.game
    cards = list(getattr(game, 'cards', ()))
    if not cards:
        return None
    inactive = set(getattr(game, 'inactiveList', ()))
    faceUp = set(_pairingFaceUp(game))
    reserved = set(other.data.get('pairingTarget')
                   for other in session.bots
                   if other is not bot
                   and other.data.get('pairingTarget') is not None)
    available = [index for index in range(len(cards))
                 if index not in inactive and index not in faceUp
                 and index not in reserved]
    if not available:
        return None
    memory = bot.data.setdefault('pairingMemory', {})

    # A face shown by a player or another bot is an invitation to complete a
    # remembered pair.  The visible rank is perception; only the hidden match
    # has to survive this bot's own memory.
    for faceIndex in _pairingFaceUp(game, excludeAvId=bot.avId):
        try:
            rank = cards[faceIndex].rank
        except (AttributeError, IndexError):
            continue
        matches = [index for index in available
                   if memory.get(index) == rank]
        if matches:
            return bot.rng.choice(matches)

    # If two remembered cards form a pair, start it; on the following turn the
    # face-up invitation path above can finish it.
    byRank = {}
    for index in available:
        if index in memory:
            byRank.setdefault(memory[index], []).append(index)
    rememberedPairs = [indices for indices in byRank.values()
                       if len(indices) >= 2]
    if rememberedPairs and bot.rng.random() < 0.45 + 0.45 * bot.skill:
        return bot.rng.choice(bot.rng.choice(rememberedPairs))

    unseen = [index for index in available if index not in memory]
    return bot.rng.choice(unseen if unseen else available)


def _playPairing(session):
    """Pairing game: walk the board, reveal cards, and report done.

    Only one card per Toon may be face up in multiplayer, so the bot plays as
    a partner: it reveals cards at a human pace and preferentially completes a
    pair that another Toon has exposed.  The ordinary avatar position fields
    make that participation visible, while openCardRequest keeps the stock AI
    authoritative for flips, matches, and points.
    """
    if session.state != 'play':
        return
    game = session.game
    cards = list(getattr(game, 'cards', ()))
    duration = getattr(game, 'gameDuration', 90)
    complete = bool(cards) and len(getattr(game, 'inactiveList', ())) == len(cards)
    for bot in session.bots:
        _observePairingCards(session, bot)
        if complete:
            if bot.once('doneComplete', 0.5):
                session.send(bot, 'reportDone')
            continue
        if bot.once('done', max(1.0, duration - 2.0)):
            session.send(bot, 'reportDone')
            continue
        if not cards:
            continue

        targetIndex = bot.data.get('pairingTarget')
        unavailable = (set(getattr(game, 'inactiveList', ()))
                       | set(_pairingFaceUp(game)))
        if targetIndex in unavailable:
            bot.data.pop('pairingTarget', None)
            targetIndex = None
        if targetIndex is None:
            nextAt = bot.data.setdefault(
                'pairingNextAt', bot.rng.uniform(1.0, 3.0))
            if session.stateAge < nextAt:
                continue
            targetIndex = _choosePairingCard(session, bot)
            if targetIndex is None:
                bot.data['pairingNextAt'] = session.stateAge + 1.0
                continue
            bot.data['pairingTarget'] = targetIndex

        col = targetIndex % PairingGameGlobals.CardsPerRow
        row = targetIndex // PairingGameGlobals.CardsPerRow
        target = (col * PairingGameGlobals.CardSpacing,
                  row * PairingGameGlobals.CardSpacing, 0.0)
        if not _moveBotTo(session, bot, target):
            continue

        # Use the client's real traversal rather than treating the glow index
        # as a direct card index.
        traversal = PairingGameGlobals.getBonusTraversal(len(cards))
        traversalIndex = int(
            session.game.getCurrentGameTime() / 0.5) % len(traversal)
        glow = traversal[traversalIndex]
        session.send(bot, 'openCardRequest', targetIndex, glow)
        bot.data.pop('pairingTarget', None)
        bot.data['pairingNextAt'] = (
            session.stateAge + bot.rng.uniform(1.5, 3.5))


def _playPhoto(session):
    """Photo game: take pictures from the assignment board."""
    if session.state != 'play':
        return
    game = session.game
    assignments = list(getattr(game, 'assignmentData', ()))
    if not assignments:
        return
    film = game.data['FILMCOUNT']
    for bot in session.bots:
        budget = bot.data.setdefault('film', int(film * 0.25 * bot.skill) + 2)
        if (budget <= 0
                or not bot.everyBetween(
                    'photo', 2.5 / bot.skill, 6.0 / bot.skill,
                    start=3.0)):
            continue
        bot.data['film'] = budget - 1
        assignment = None
        if bot.rng.random() < 0.45 + 0.45 * bot.skill:
            # Read the assignment board and work on a weak team photo instead
            # of firing the shutter at a random subject every time.
            try:
                assignment = min(
                    assignments,
                    key=lambda entry: max(entry[2][:session.game.numPlayers]))
            except (IndexError, TypeError, ValueError):
                assignment = None
        if assignment is None:
            assignment = assignments[bot.rng.randrange(len(assignments))]
        subject, pose = assignment[:2]
        quality = bot.rng.gauss(
            1.0 + 3.5 * bot.skill, 0.55 + 0.55 * (1.0 - bot.skill))
        quality = max(0.0, min(PhotoGameGlobals.NUMSTARS, quality))
        session.send(bot, 'newClientPhotoScore', subject, pose,
                     round(quality, 1))


def _playVine(session):
    """Vine game: visibly release, fly, catch, and claim crossed treasure."""
    if session.state != 'play':
        return
    game = session.game
    for bot in session.bots:
        vine = bot.data.setdefault('vine', 0)
        if vine >= VineGameGlobals.NumVines - 1:
            continue
        phase = bot.data.setdefault('vinePhase', 'hold')
        if phase == 'flight':
            if session.stateAge < bot.data.get('vineAttachAt', 0.0):
                continue
            nextVine = vine + 1
            try:
                game.setNewVine(bot.avId, nextVine,
                                VineGameGlobals.VineStartingT, 1)
                game.sendUpdate('setNewVine', [bot.avId, nextVine,
                                               VineGameGlobals.VineStartingT,
                                               1])
            except Exception:
                pass
            # Treasure i hangs in the gap between vine i and i+1.  A claim is
            # therefore tied to the jump the player actually watched.
            taken = getattr(game, 'takenTable', ())
            if (vine < len(taken) and not taken[vine]
                    and bot.rng.random() < 0.42 + 0.43 * bot.skill):
                session.send(bot, 'claimTreasure', vine)
            bot.data['vine'] = nextVine
            bot.data['vinePhase'] = 'hold'
            bot.data['vineHoldUntil'] = (
                session.stateAge
                + bot.rng.uniform(1.5, 2.2)
                + (1.0 - bot.skill) * 0.9)
            continue

        holdUntil = bot.data.setdefault(
            'vineHoldUntil', bot.rng.uniform(1.0, 2.0))
        if session.stateAge < holdUntil:
            continue
        # An occasional mistimed release looks like hesitation and costs a
        # retry, without inventing a collision/fall result the AI cannot see.
        failChance = 0.06 + 0.18 * (1.0 - bot.skill)
        if bot.rng.random() < failChance:
            vineT = bot.rng.uniform(0.18, 0.42)
            try:
                updateInfo = getattr(game, 'updateToonInfo', None)
                if updateInfo is not None:
                    updateInfo(bot.avId, vineT=vineT, climbDir=0)
                game.sendUpdate('setNewVineT', [bot.avId, vineT, 0])
            except Exception:
                pass
            bot.data['vineHoldUntil'] = (
                session.stateAge + bot.rng.uniform(0.8, 1.5))
            continue

        flightTime = bot.rng.uniform(0.82, 0.98)
        startX = vine * VineGameGlobals.VineXIncrement + 8.0
        startZ = 25.0
        velocityX = (
            (vine + 1) * VineGameGlobals.VineXIncrement - startX
        ) / flightTime
        velocityZ = bot.rng.uniform(12.0, 16.0)
        try:
            updateInfo = getattr(game, 'updateToonInfo', None)
            if updateInfo is not None:
                updateInfo(
                    bot.avId, vineIndex=-1, posX=startX, posZ=startZ,
                    facingRight=1, velX=velocityX, velZ=velocityZ)
            game.sendUpdate('setJumpingFromVine', [
                bot.avId, vine, 1, startX, startZ,
                velocityX, velocityZ])
        except Exception:
            pass
        bot.data['vinePhase'] = 'flight'
        bot.data['vineAttachAt'] = session.stateAge + flightTime


def _playTwoD(session):
    """Toon Blitz: run the course, shoot enemies, and collect treasures.

    The done report is required -- its barrier aborts the game on timeout.
    """
    if session.state != 'play':
        return
    game = session.game
    duration = ToonBlitzGlobals.GameDuration[game.getSafezoneId()]
    for bot in session.bots:
        objectives = _getTwoDObjectives(game)
        target = bot.data.get('twoDTarget')
        if target not in objectives:
            reserved = set(other.data.get('twoDTarget')
                           for other in session.bots if other is not bot)
            available = [objective for objective in objectives
                         if objective not in reserved]
            toon = session.air.doId2do.get(bot.avId)
            if toon is not None and available:
                ahead = [objective for objective in available
                         if objective[3][0] >= toon.getPos()[0] - 4.0]
                choices = ahead if ahead else available
                target = min(
                    choices, key=lambda objective: _distanceXZ(
                        toon.getPos(), objective[3]))
            else:
                target = available[0] if available else (
                    objectives[0] if objectives else None)
            if target is None:
                _advanceTwoDBot(session, bot)
            else:
                bot.data['twoDTarget'] = target
        if target is not None:
            kind, sectionIndex, itemIndex, pos = target
            if _moveBotPlatformer(
                    session, bot, pos, 7.0 + 6.0 * bot.skill):
                if kind == 'treasure':
                    session.send(bot, 'claimTreasure',
                                 sectionIndex, itemIndex)
                    bot.data.pop('twoDTarget', None)
                elif bot.everyBetween(
                        'shoot', 1.0 / bot.skill, 2.5 / bot.skill):
                    timestamp = globalClockDelta.localToNetworkTime(
                        globalClock.getFrameTime(), bits=16)
                    game.sendUpdate('showShootGun',
                                    [bot.avId, timestamp])
                    session.send(bot, 'claimEnemyShot',
                                 sectionIndex, itemIndex)
                    if not _twoDEnemyAlive(
                            game, sectionIndex, itemIndex):
                        bot.data.pop('twoDTarget', None)
        if bot.once('done', duration - 2.0):
            session.send(bot, 'reportDone')


_TWO_D_SUPPORT_WIDTHS = {
    ToonBlitzGlobals.BLOCK_H24: 24.0,
    ToonBlitzGlobals.BLOCK_H12: 12.0,
    ToonBlitzGlobals.BLOCK_H6: 6.0,
    ToonBlitzGlobals.BLOCK_H3: 3.0,
}
_TWO_D_FOOT_OFFSET = (
    ToonBlitzGlobals.ToonStartingPosition[2]
    - ToonBlitzGlobals.BlockListStart[0][1][0][2])
_TWO_D_MAX_EDGE_GAP = 18.0
_TWO_D_MAX_RISE = 7.5
_TWO_D_MAX_DROP = 28.0


def _getTwoDSupports(session):
    """Cache the walkable top surfaces in the selected stock course."""
    cached = getattr(session, 'twoDSupports', None)
    if cached is not None:
        return cached

    supports = []

    def addBlocks(sectionKey, sectionX, blocks):
        for blockIndex, block in enumerate(blocks):
            width = _TWO_D_SUPPORT_WIDTHS.get(block[0])
            if width is None:
                continue
            placements = block[1]
            if not placements:
                continue
            start = placements[0]
            end = None
            duration = 0.0
            if len(placements) >= 3:
                end = placements[1]
                duration = float(placements[2])
            support = {
                'id': len(supports),
                'key': (sectionKey, blockIndex),
                'width': width,
                'start': (
                    sectionX + start[0] + width * 0.5, start[1],
                    start[2] + _TWO_D_FOOT_OFFSET),
                'end': None,
                'duration': duration,
            }
            if end is not None and duration > 0.0:
                support['end'] = (
                    sectionX + end[0] + width * 0.5, end[1],
                    end[2] + _TWO_D_FOOT_OFFSET)
            supports.append(support)

    try:
        addBlocks('start', -48.0, ToonBlitzGlobals.BlockListStart)
        sectionX = -24.0
        for sectionIndex, section in enumerate(session.game.sectionsSelected):
            attribs = ToonBlitzGlobals.SectionTypes[section[0]]
            addBlocks(sectionIndex, sectionX, attribs[2])
            sectionX += attribs[1]
        addBlocks('end', sectionX, ToonBlitzGlobals.BlockListEnd)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        supports = []

    session.twoDSupports = supports
    return supports


def _twoDSupportState(support, gameTime):
    """Return a support's current top, using TwoDBlock's triangle phase."""
    start = support['start']
    end = support['end']
    x, y, z = start
    if end is not None:
        duration = support['duration']
        phase = gameTime % (duration * 2.0)
        if phase <= duration:
            progress = phase / duration
        else:
            progress = 2.0 - phase / duration
        x += (end[0] - start[0]) * progress
        y += (end[1] - start[1]) * progress
        z += (end[2] - start[2]) * progress
    halfWidth = support['width'] * 0.5
    return {
        'id': support['id'],
        'x': x,
        'y': y,
        'z': z,
        'left': x - halfWidth,
        'right': x + halfWidth,
        'moving': end is not None,
    }


def _twoDSupportSamples(support):
    """Positions at which a moving support may meet its neighbours."""
    if support['end'] is None:
        return [_twoDSupportState(support, 0.0)]
    duration = support['duration']
    return [
        _twoDSupportState(support, duration * fraction)
        for fraction in (0.0, 0.25, 0.5, 0.75, 1.0)
    ]


def _twoDCanTransition(source, destination, direction):
    """Whether one child-sized jump can land on destination."""
    if direction > 0:
        progress = destination['x'] - source['x']
        gap = max(0.0, destination['left'] - source['right'])
    else:
        progress = source['x'] - destination['x']
        gap = max(0.0, source['left'] - destination['right'])
    rise = destination['z'] - source['z']
    return (
        progress >= -3.0
        and gap <= _TWO_D_MAX_EDGE_GAP
        and rise <= _TWO_D_MAX_RISE
        and rise >= -_TWO_D_MAX_DROP)


def _getTwoDSupportGraph(session, supports, direction):
    """Cache potential course links; moving links are checked live later."""
    cache = getattr(session, 'twoDSupportGraphs', None)
    if cache is None:
        cache = {}
        session.twoDSupportGraphs = cache
    if direction in cache:
        return cache[direction]

    samples = {}
    for support in supports:
        samples[support['id']] = _twoDSupportSamples(support)
    graph = {}
    for source in supports:
        sourceId = source['id']
        neighbours = []
        for destination in supports:
            destinationId = destination['id']
            if sourceId == destinationId:
                continue
            # A moving block transports the Toon between its endpoints, but
            # two independently sampled moving blocks are not a valid bridge.
            # Pairing source-at-end with destination-at-start invented links
            # that the synchronized client intervals never actually make.
            if (source['end'] is not None
                    and destination['end'] is not None):
                continue
            linked = False
            for sourceState in samples[sourceId]:
                for destinationState in samples[destinationId]:
                    if _twoDCanTransition(
                            sourceState, destinationState, direction):
                        linked = True
                        break
                if linked:
                    break
            if linked:
                neighbours.append(destinationId)
        graph[sourceId] = neighbours
    cache[direction] = graph
    return graph


def _twoDRoute(session, supports, startId, goalId, direction):
    """Find a short support route with an explicit predecessor table."""
    if startId == goalId:
        return [startId]

    def findRoute(graph):
        predecessors = {startId: None}
        pending = [startId]
        while pending:
            supportId = pending.pop(0)
            for neighbourId in graph.get(supportId, ()):
                if neighbourId in predecessors:
                    continue
                predecessors[neighbourId] = supportId
                if neighbourId == goalId:
                    pending = []
                    break
                pending.append(neighbourId)
        if goalId not in predecessors:
            return None
        route = []
        supportId = goalId
        while supportId is not None:
            route.append(supportId)
            supportId = predecessors[supportId]
        route.reverse()
        return route

    graph = _getTwoDSupportGraph(session, supports, direction)
    route = findRoute(graph)
    if route is not None:
        return route

    # A few stock rewards sit just behind a vertical lift.  Prefer monotonic
    # paths, but if one does not exist, combine both directed graphs so the
    # bot can overshoot on the lift and step back like a human player.
    reverseGraph = _getTwoDSupportGraph(session, supports, -direction)
    combined = {}
    for support in supports:
        supportId = support['id']
        neighbours = list(graph.get(supportId, ()))
        for neighbourId in reverseGraph.get(supportId, ()):
            if neighbourId not in neighbours:
                neighbours.append(neighbourId)
        combined[supportId] = neighbours
    return findRoute(combined)


def _twoDNearestSupport(states, point):
    """Project a world point onto the most plausible walkable top."""
    best = None
    bestScore = None
    for state in states:
        if point[0] < state['left']:
            xDistance = state['left'] - point[0]
        elif point[0] > state['right']:
            xDistance = point[0] - state['right']
        else:
            xDistance = 0.0
        score = xDistance * 4.0 + abs(point[2] - state['z'])
        if bestScore is None or score < bestScore:
            best = state
            bestScore = score
    return best


def _twoDSupportPoint(state, x):
    margin = min(1.0, (state['right'] - state['left']) * 0.2)
    left = state['left'] + margin
    right = state['right'] - margin
    if left > right:
        left = right = state['x']
    return (
        max(left, min(right, x)),
        state['y'],
        state['z'])


def _twoDMovingLanding(
        support, sourceState, sourceX, direction, gameTime, speed):
    """Find a short jump that intercepts a moving support at landing."""
    speed = max(1.0, speed)
    minimum = 0.35
    maximum = max(
        minimum, (_TWO_D_MAX_EDGE_GAP + 2.0) / speed) + 0.35
    best = None
    steps = int((maximum - minimum) / 0.05) + 1
    for step in range(steps + 1):
        duration = min(maximum, minimum + step * 0.05)
        state = _twoDSupportState(support, gameTime + duration)
        if not _twoDCanTransition(sourceState, state, direction):
            continue
        landingX = (
            state['left'] + 1.0 if direction > 0
            else state['right'] - 1.0)
        required = max(
            minimum, abs(landingX - sourceX) / speed)
        error = abs(required - duration)
        if best is None or error < best[0]:
            best = (error, state, landingX, duration)
    # At the ordinary poll cadence this is at most about one unit of support
    # travel, which _continueTwoDJump reconciles without a visible teleport.
    if best is None or best[0] > 0.1:
        return None
    return (best[1], best[2], best[3])


def _moveBotOnTwoDSupport(session, bot, state, x, speed):
    """Run along one support, including relative motion while it moves."""
    toon = session.air.doId2do.get(bot.avId)
    if toon is None or toon.isDeleted():
        return False
    destination = _twoDSupportPoint(state, x)
    pos = toon.getPos()
    distance = destination[0] - pos[0]
    if abs(distance) <= 0.45:
        toon.setPosHpr(
            destination[0], destination[1], destination[2],
            -90.0 if distance >= 0.0 else 90.0, 0.0, 0.0)
        toon.sendCurrentPosition()
        return True
    step = min(abs(distance), max(1.0, speed) * session.stepTime)
    x = pos[0] + (step if distance > 0.0 else -step)
    toon.setPosHpr(
        x, destination[1], destination[2],
        -90.0 if distance > 0.0 else 90.0, 0.0, 0.0)
    _setBotMotion(session, bot, 'run')
    toon.sendCurrentPosition()
    return False


def _updateTwoDMovingRide(session, bot, state):
    """Carry a remote bot with the same moving block seen by clients."""
    if not state['moving']:
        bot.data.pop('twoDMovingCenter', None)
        return
    toon = session.air.doId2do.get(bot.avId)
    if toon is None or toon.isDeleted():
        return
    lastCenter = bot.data.get('twoDMovingCenter')
    pos = toon.getPos()
    if lastCenter is None:
        x = max(state['left'], min(state['right'], pos[0]))
    else:
        x = pos[0] + state['x'] - lastCenter[0]
        x = max(state['left'], min(state['right'], x))
    toon.setPos(x, state['y'], state['z'])
    toon.sendCurrentPosition()
    bot.data['twoDMovingCenter'] = (state['x'], state['z'])


def _continueTwoDJump(session, bot, states):
    segment = bot.data.get('twoDSegment')
    if segment is None:
        return False
    toon = session.air.doId2do.get(bot.avId)
    if toon is None or toon.isDeleted():
        return False
    progress = max(0.0, min(
        1.0, (session.stateAge - segment['startAt'])
        / segment['duration']))
    start = segment['start']
    end = segment['end']
    x = start[0] + (end[0] - start[0]) * progress
    z = (start[2] + (end[2] - start[2]) * progress
         + math.sin(math.pi * progress) * segment['height'])
    toon.setPosHpr(
        x, end[1], z, segment['heading'], 0.0, 0.0)
    _setBotMotion(session, bot, 'jump')
    toon.sendCurrentPosition()
    if progress < 1.0:
        return True

    bot.data.pop('twoDSegment', None)
    supportId = segment['destinationSupport']
    bot.data['twoDSupportId'] = supportId
    stateById = dict((state['id'], state) for state in states)
    destination = stateById.get(supportId)
    if destination is not None and destination['moving']:
        center = segment.get('destinationCenter')
        offset = 0.0 if center is None else end[0] - center[0]
        landing = _twoDSupportPoint(
            destination, destination['x'] + offset)
        toon.setPos(landing[0], landing[1], landing[2])
        toon.sendCurrentPosition()
        bot.data['twoDMovingCenter'] = (
            destination['x'], destination['z'])
    else:
        bot.data.pop('twoDMovingCenter', None)
    return True


def _moveBotPlatformerDirect(session, bot, target, speed):
    """Safe single-hop fallback for an unknown or disconnected layout."""
    toon = session.air.doId2do.get(bot.avId)
    if toon is None or toon.isDeleted():
        return False
    targetKey = (target[0], target[1], target[2])
    segment = bot.data.get('twoDFallbackSegment')
    if segment is None or segment.get('target') != targetKey:
        start = toon.getPos()
        distance = _distanceXZ(start, targetKey)
        segment = {
            'target': targetKey,
            'start': (start[0], start[1], start[2]),
            'startAt': session.stateAge,
            'duration': max(0.35, distance / max(1.0, speed)),
            'height': min(
                8.0, 2.2 + abs(target[2] - start[2]) * 0.35),
        }
        bot.data['twoDFallbackSegment'] = segment
    progress = max(0.0, min(
        1.0, (session.stateAge - segment['startAt'])
        / segment['duration']))
    start = segment['start']
    x = start[0] + (target[0] - start[0]) * progress
    z = (start[2] + (target[2] - start[2]) * progress
         + math.sin(math.pi * progress) * segment['height'])
    heading = -90.0 if target[0] >= start[0] else 90.0
    toon.setPosHpr(x, target[1], z, heading, 0.0, 0.0)
    _setBotMotion(session, bot, 'jump')
    toon.sendCurrentPosition()
    if progress < 1.0:
        return False
    bot.data.pop('twoDFallbackSegment', None)
    bot.data.pop('twoDMovement', None)
    _setBotMotion(session, bot, 'neutral')
    return True


def _moveBotPlatformer(session, bot, target, speed):
    """Route a Toon Blitz bot over real supports to its next objective."""
    toon = session.air.doId2do.get(bot.avId)
    if toon is None or toon.isDeleted():
        return False
    targetKey = (target[0], target[1], target[2])
    movement = bot.data.get('twoDMovement')
    if movement is None or movement.get('target') != targetKey:
        movement = {'target': targetKey}
        bot.data['twoDMovement'] = movement
        bot.data.pop('twoDFallbackSegment', None)

    supports = _getTwoDSupports(session)
    if not supports:
        return _moveBotPlatformerDirect(
            session, bot, targetKey, speed)
    try:
        gameTime = session.game.getCurrentGameTime()
    except (AttributeError, TypeError):
        gameTime = session.stateAge
    states = [
        _twoDSupportState(support, gameTime)
        for support in supports
    ]
    stateById = dict((state['id'], state) for state in states)

    if _continueTwoDJump(session, bot, states):
        return False

    supportId = bot.data.get('twoDSupportId')
    current = stateById.get(supportId)
    if current is None:
        current = _twoDNearestSupport(states, toon.getPos())
        if current is None:
            return _moveBotPlatformerDirect(
                session, bot, targetKey, speed)
        supportId = current['id']
        bot.data['twoDSupportId'] = supportId
    _updateTwoDMovingRide(session, bot, current)

    goal = _twoDNearestSupport(states, targetKey)
    if goal is None:
        return _moveBotPlatformerDirect(
            session, bot, targetKey, speed)
    if supportId == goal['id']:
        if not _moveBotOnTwoDSupport(
                session, bot, current, target[0], speed):
            return False
        bot.data.pop('twoDMovement', None)
        bot.data.pop('twoDFallbackSegment', None)
        _setBotMotion(session, bot, 'neutral')
        return True

    targetDirection = 1 if target[0] >= toon.getPos()[0] else -1
    route = _twoDRoute(
        session, supports, supportId, goal['id'], targetDirection)
    if not route or len(route) < 2:
        return _moveBotPlatformerDirect(
            session, bot, targetKey, speed)
    nextState = stateById[route[1]]
    edgeDelta = nextState['x'] - current['x']
    if abs(edgeDelta) <= 3.0:
        direction = targetDirection
    else:
        direction = 1 if edgeDelta > 0.0 else -1

    departureX = (
        current['right'] - 1.0 if direction > 0
        else current['left'] + 1.0)
    if not _moveBotOnTwoDSupport(
            session, bot, current, departureX, speed):
        return False

    pos = toon.getPos()
    if nextState['moving']:
        landing = _twoDMovingLanding(
            supports[nextState['id']], current, pos[0],
            direction, gameTime, speed)
        if landing is None:
            _setBotMotion(session, bot, 'neutral')
            return False
        nextState, landingX, duration = landing
    else:
        if not _twoDCanTransition(current, nextState, direction):
            _setBotMotion(session, bot, 'neutral')
            return False
        overlap = (
            nextState['left'] <= current['right']
            if direction > 0
            else current['left'] <= nextState['right'])
        if (overlap and not current['moving']
                and abs(nextState['z'] - current['z']) < 0.75):
            # Once the Toon reaches a shared edge, hand ownership to the next
            # support before taking the first step onto it.  Leaving the old
            # id active makes the following poll pull it back to the old edge.
            bot.data['twoDSupportId'] = nextState['id']
            if direction > 0:
                runX = max(
                    nextState['left'] + 1.0, current['right'])
            else:
                runX = min(
                    nextState['right'] - 1.0, current['left'])
            _moveBotOnTwoDSupport(
                session, bot, nextState, runX, speed)
            return False
        landingX = (
            nextState['left'] + 1.0 if direction > 0
            else nextState['right'] - 1.0)
        distance = abs(landingX - pos[0])
        duration = max(
            0.35, distance / max(1.0, speed))
    gap = (
        max(0.0, nextState['left'] - current['right'])
        if direction > 0
        else max(0.0, current['left'] - nextState['right']))
    rise = max(0.0, nextState['z'] - current['z'])
    bot.data['twoDSegment'] = {
        'start': (pos[0], pos[1], pos[2]),
        'end': (landingX, nextState['y'], nextState['z']),
        'startAt': session.stateAge,
        'duration': duration,
        'height': min(
            8.5, 2.8 + gap * 0.18 + rise * 0.25
            + bot.rng.uniform(0.0, 0.7)),
        'heading': -90.0 if direction > 0 else 90.0,
        'destinationSupport': nextState['id'],
        'destinationCenter': (nextState['x'], nextState['z']),
    }
    return False


def _twoDCourseEnd(game):
    """World position of the stock exit elevator trigger."""
    x = -24.0
    try:
        for section in game.sectionsSelected:
            x += ToonBlitzGlobals.SectionTypes[section[0]][1]
    except (AttributeError, IndexError, KeyError, TypeError):
        x += 100.0
    return (x + 45.0, 0.0, 16.0)


def _advanceTwoDBot(session, bot):
    if not _moveBotPlatformer(
            session, bot, _twoDCourseEnd(session.game),
            6.5 + 5.5 * bot.skill):
        return
    if bot.once('victory'):
        timestamp = globalClockDelta.localToNetworkTime(
            globalClock.getFrameTime(), bits=16)
        session.send(bot, 'toonVictory', bot.avId, timestamp)
        session.game.sendUpdate(
            'toonVictory', [bot.avId, timestamp])
        # toonVictory clears the same done barrier as reportDone.
        bot.done.add('done')


def _twoDEnemyAlive(game, sectionIndex, enemyIndex):
    try:
        return game.enemyHealthTable[sectionIndex][enemyIndex] > 0
    except (AttributeError, IndexError):
        return False


def _getTwoDObjectives(game):
    selected = list(getattr(game, 'sectionsSelected', ()))
    objectives = []
    sectionX = -24.0
    for sectionIndex, section in enumerate(selected):
        sectionType = section[0]
        attribs = ToonBlitzGlobals.SectionTypes[sectionType]
        enemiesPool = attribs[3] or []
        treasuresPool = attribs[4] or []
        treasureSelections = section[2]
        for treasureIndex, treasure in enumerate(treasureSelections):
            try:
                if game.treasureTakenTable[sectionIndex][treasureIndex]:
                    continue
                poolIndex = treasure[0]
                pos = treasuresPool[poolIndex][0]
                objectives.append((
                    'treasure', sectionIndex, treasureIndex,
                    (sectionX + pos[0], pos[1], pos[2])))
            except (IndexError, TypeError):
                continue
        for enemyIndex, poolIndex in enumerate(section[1]):
            if not _twoDEnemyAlive(game, sectionIndex, enemyIndex):
                continue
            try:
                pos = enemiesPool[poolIndex][1][0]
                objectives.append((
                    'enemy', sectionIndex, enemyIndex,
                    (sectionX + pos[0], pos[1], pos[2])))
            except (IndexError, TypeError):
                continue
        sectionX += attribs[1]
    objectives.sort(key=lambda objective: objective[3][0])
    return objectives


def _cogGoalPosition(session, info):
    """Resolve a Cog Thief goal to the same world target clients follow."""
    goal = info.get('goal', CogThiefGameGlobals.NoGoal)
    goalId = info.get('goalId', CogThiefGameGlobals.InvalidGoalId)
    if goal == CogThiefGameGlobals.BarrelGoal:
        try:
            return session.game.barrelInfo[goalId]['pos']
        except (AttributeError, IndexError, KeyError):
            return None
    if goal == CogThiefGameGlobals.ToonGoal:
        toon = session.air.doId2do.get(goalId)
        if toon is not None and not toon.isDeleted():
            return toon.getPos()
        return None
    if goal == CogThiefGameGlobals.RunAwayGoal:
        try:
            return CogThiefGameGlobals.CogReturnPositions[goalId]
        except IndexError:
            return None
    return None


def _predictedCogPosition(session, info, secondsAhead=0.0):
    """Estimate the client-simulated Cog position from its latest AI goal."""
    start = info.get('pos', (0.0, 0.0, 0.0))
    target = _cogGoalPosition(session, info)
    if target is None:
        return (start[0], start[1], start[2])
    try:
        elapsed = (session.game.getCurrentGameTime()
                   - float(info.get('goalStartTime',
                                    session.game.getCurrentGameTime()))
                   + secondsAhead)
        speed = CogThiefGameGlobals.calculateCogSpeed(
            session.game.numPlayers, session.game.getSafezoneId())
    except Exception:
        elapsed = secondsAhead
        speed = 6.0
    dx = target[0] - start[0]
    dy = target[1] - start[1]
    dz = target[2] - start[2]
    distance = math.sqrt(dx * dx + dy * dy + dz * dz)
    if distance <= 0.0001:
        return (target[0], target[1], target[2])
    travel = min(distance, max(0.0, elapsed) * speed)
    scale = travel / distance
    return (start[0] + dx * scale,
            start[1] + dy * scale,
            start[2] + dz * scale)


def _advanceAllBotCogWorld(session, cogInfo):
    """Supply collision events that only a local human client normally sees."""
    if session.hasHuman:
        return
    timestamp = globalClockDelta.localToNetworkTime(
        globalClock.getFrameTime(), bits=32)
    for suitNum, info in list(cogInfo.items()):
        goal = info.get('goal', CogThiefGameGlobals.NoGoal)
        if goal not in (CogThiefGameGlobals.BarrelGoal,
                        CogThiefGameGlobals.RunAwayGoal):
            continue
        target = _cogGoalPosition(session, info)
        pos = _predictedCogPosition(session, info)
        if target is None or _distance2D(pos, target) > 1.25:
            continue
        if goal == CogThiefGameGlobals.BarrelGoal:
            barrelIndex = info.get(
                'goalId', CogThiefGameGlobals.InvalidGoalId)
            session.game.cogHitBarrel(
                timestamp, suitNum, barrelIndex,
                pos[0], pos[1], pos[2])
        else:
            barrelIndex = info.get(
                'barrel', CogThiefGameGlobals.NoBarrelCarried)
            if barrelIndex >= 0:
                session.game.cogAtReturnPos(
                    timestamp, suitNum, barrelIndex)


def _playCogThief(session):
    """Cog Thief: guard the barrels and throw pies at approaching Cogs."""
    if session.state != 'play':
        return
    game = session.game
    cogInfo = getattr(game, 'cogInfo', {})
    _advanceAllBotCogWorld(session, cogInfo)
    for bot in session.bots:
        barrel = CogThiefGameGlobals.BarrelStartingPositions[
            session.index(bot) % CogThiefGameGlobals.NumBarrels]
        _moveBotTo(session, bot, (barrel[0], barrel[1], barrel[2]),
                   CogThiefGameGlobals.ToonSpeed)
        pending = bot.data.get('pendingCogHit')
        if pending is not None and session.stateAge >= pending[0]:
            suitNum = pending[1]
            info = cogInfo.get(suitNum)
            if (info is not None
                    and info.get('goal', CogThiefGameGlobals.NoGoal)
                    != CogThiefGameGlobals.NoGoal):
                cogPos = _predictedCogPosition(session, info)
                timestamp = globalClockDelta.localToNetworkTime(
                    globalClock.getFrameTime(), bits=32)
                args = [bot.avId, timestamp, suitNum,
                        cogPos[0], cogPos[1], cogPos[2]]
                session.send(bot, 'pieHitSuit', *args)
                game.sendUpdate('pieHitSuit', args)
            bot.data.pop('pendingCogHit', None)
        active = [(index, info, _predictedCogPosition(
            session, info, secondsAhead=0.9))
                  for index, info in cogInfo.items()
                  if info.get('goal', CogThiefGameGlobals.NoGoal)
                  != CogThiefGameGlobals.NoGoal]
        if not active or not bot.everyBetween(
                'pie', 2.0 / bot.skill, 5.0 / bot.skill, start=1.5):
            continue
        toon = session.air.doId2do.get(bot.avId)
        if toon is None or toon.isDeleted():
            continue
        suitNum, info, cogPos = min(
            active, key=lambda item: _distance2D(
                toon.getPos(), item[2]))
        pos = toon.getPos()
        heading = math.degrees(math.atan2(-(cogPos[0] - pos[0]),
                                          cogPos[1] - pos[1]))
        timestamp = globalClockDelta.localToNetworkTime(
            globalClock.getFrameTime(), bits=32)
        game.sendUpdate('throwingPie', [bot.avId, timestamp, heading,
                                        pos[0], pos[1], pos[2]])
        # Difficulty controls accuracy.  A miss is still a visible throw.
        if bot.rng.random() > 0.15 + 0.75 * bot.skill:
            continue
        bot.data['pendingCogHit'] = (
            session.stateAge + bot.rng.uniform(0.8, 1.3), suitNum)


PLAYBOOK = {
    ToontownGlobals.RaceGameId: _playRace,
    ToontownGlobals.CannonGameId: _playCannon,
    ToontownGlobals.TagGameId: _playTag,
    ToontownGlobals.PatternGameId: _playPattern,
    ToontownGlobals.RingGameId: _playRing,
    ToontownGlobals.MazeGameId: _playMaze,
    ToontownGlobals.TugOfWarGameId: _playTugOfWar,
    ToontownGlobals.CatchGameId: _playCatch,
    ToontownGlobals.DivingGameId: _playDiving,
    ToontownGlobals.TargetGameId: _playTarget,
    ToontownGlobals.PairingGameId: _playPairing,
    ToontownGlobals.PhotoGameId: _playPhoto,
    ToontownGlobals.VineGameId: _playVine,
    ToontownGlobals.IceGameId: _playIce,
    ToontownGlobals.CogThiefGameId: _playCogThief,
    ToontownGlobals.TwoDGameId: _playTwoD,
    ToontownGlobals.TravelGameId: _playTravel,
}
