"""AI Toon navigation and puzzle participation for Cog HQ facilities.

The stock facility objects remain authoritative.  This module moves AI Toons
through the rooms that were actually generated, starts or joins their real
battles, and sends the same puzzle requests as a client.  It never awards
merits, completes a ToonTask, unlocks a room, or synthesizes a victory.
"""

import math

from panda3d.core import Point3
from direct.directnotify import DirectNotifyGlobal
from direct.task import Task

from toontown.bots import BotFactories
from toontown.bots import BotMinigames
from toontown.coghq import CogDisguiseGlobals
from toontown.coghq import MoleFieldBase
from toontown.suit import SuitDNA
from toontown.toonbase import ToontownGlobals


SELLBOT_FACTORY = 'Sellbot Factory'
CASHBOT_MINT = 'Cashbot Mint'
LAWBOT_OFFICE = 'Lawbot Office'
BOSSBOT_COUNTRY_CLUB = 'Bossbot Country Club'

FACILITY_ACTIVITIES = (
    SELLBOT_FACTORY,
    CASHBOT_MINT,
    LAWBOT_OFFICE,
    BOSSBOT_COUNTRY_CLUB,
)

OBJECTIVES_BY_ACTIVITY = {
    CASHBOT_MINT: ('Coin Mint', 'Dollar Mint', 'Bullion Mint'),
    LAWBOT_OFFICE: ('Office A', 'Office B', 'Office C', 'Office D'),
    BOSSBOT_COUNTRY_CLUB: (
        'Front Three', 'Middle Six', 'Back Nine'),
}

OBJECTIVE_IDS = {
    CASHBOT_MINT: {
        'Coin Mint': ToontownGlobals.CashbotMintIntA,
        'Dollar Mint': ToontownGlobals.CashbotMintIntB,
        'Bullion Mint': ToontownGlobals.CashbotMintIntC,
    },
    LAWBOT_OFFICE: {
        'Office A': ToontownGlobals.LawbotStageIntA,
        'Office B': ToontownGlobals.LawbotStageIntB,
        'Office C': ToontownGlobals.LawbotStageIntC,
        'Office D': ToontownGlobals.LawbotStageIntD,
    },
    BOSSBOT_COUNTRY_CLUB: {
        'Front Three': ToontownGlobals.BossbotCountryClubIntA,
        'Middle Six': ToontownGlobals.BossbotCountryClubIntB,
        'Back Nine': ToontownGlobals.BossbotCountryClubIntC,
    },
}

ID_OBJECTIVES = {}
for _activity, _objectiveIds in OBJECTIVE_IDS.items():
    for _objective, _facilityId in _objectiveIds.items():
        ID_OBJECTIVES[_facilityId] = (_activity, _objective)

ACTIVITY_DEPTS = {
    SELLBOT_FACTORY: 's',
    CASHBOT_MINT: 'm',
    LAWBOT_OFFICE: 'l',
    BOSSBOT_COUNTRY_CLUB: 'c',
}

# Exact guaranteed bonus merits from the stock reward battles.  Route choice
# uses these conservative values; Cog merits earned on the way are extra.
OBJECTIVE_MERITS = {
    CASHBOT_MINT: {
        'Coin Mint': ToontownGlobals.MintCogBuckRewards[
            ToontownGlobals.CashbotMintIntA],
        'Dollar Mint': ToontownGlobals.MintCogBuckRewards[
            ToontownGlobals.CashbotMintIntB],
        'Bullion Mint': ToontownGlobals.MintCogBuckRewards[
            ToontownGlobals.CashbotMintIntC],
    },
    LAWBOT_OFFICE: {
        'Office A': ToontownGlobals.StageNoticeRewards[
            ToontownGlobals.LawbotStageIntA],
        'Office B': ToontownGlobals.StageNoticeRewards[
            ToontownGlobals.LawbotStageIntB],
        'Office C': ToontownGlobals.StageNoticeRewards[
            ToontownGlobals.LawbotStageIntC],
        'Office D': ToontownGlobals.StageNoticeRewards[
            ToontownGlobals.LawbotStageIntD],
    },
    BOSSBOT_COUNTRY_CLUB: {
        'Front Three': ToontownGlobals.CountryClubCogBuckRewards[
            ToontownGlobals.BossbotCountryClubIntA],
        'Middle Six': ToontownGlobals.CountryClubCogBuckRewards[
            ToontownGlobals.BossbotCountryClubIntB],
        'Back Nine': ToontownGlobals.CountryClubCogBuckRewards[
            ToontownGlobals.BossbotCountryClubIntC],
    },
}

EXTERIOR_ZONES = {
    SELLBOT_FACTORY: ToontownGlobals.SellbotFactoryExt,
    CASHBOT_MINT: ToontownGlobals.CashbotHQ,
    LAWBOT_OFFICE: ToontownGlobals.LawbotOfficeExt,
    BOSSBOT_COUNTRY_CLUB: ToontownGlobals.BossbotHQ,
}

# The kart transforms are server data in BossbotHQDataAI.  Mint and office
# elevator transforms live only in their client models, so these are stable
# gathering points in the corresponding elevator halls.  Boarding itself
# still goes through the selected live distributed elevator.
EXTERIOR_GATHER = {
    CASHBOT_MINT: {
        'Coin Mint': ((-2.0, -42.0, 0.0), 0.0),
        'Dollar Mint': ((0.0, -42.0, 0.0), 0.0),
        'Bullion Mint': ((2.0, -42.0, 0.0), 0.0),
    },
    LAWBOT_OFFICE: {
        'Office A': ((-18.0, -4.0, 0.0), 0.0),
        'Office B': ((-6.0, -4.0, 0.0), 0.0),
        'Office C': ((6.0, -4.0, 0.0), 0.0),
        'Office D': ((18.0, -4.0, 0.0), 0.0),
    },
    BOSSBOT_COUNTRY_CLUB: {
        'Front Three': ((150.5, 34.9, 0.0), 110.815),
        'Middle Six': ((137.0, -84.2, 0.0), 61.231),
        'Back Nine': ((-44.0, 16.2, 0.0), -105.481),
    },
}


def normalizeObjective(activity, objective):
    if activity == SELLBOT_FACTORY:
        return BotFactories.normalizeRoute(objective)
    choices = OBJECTIVES_BY_ACTIVITY.get(activity, ())
    if objective in choices:
        return objective
    return choices[0] if choices else ''


def facilityIdFor(activity, objective):
    if activity == SELLBOT_FACTORY:
        return ToontownGlobals.SellbotFactoryInt
    return OBJECTIVE_IDS.get(activity, {}).get(
        normalizeObjective(activity, objective), 0)


def exteriorFor(activity, objective):
    if activity == SELLBOT_FACTORY:
        return (ToontownGlobals.SellbotFactoryExt,
                BotFactories.exteriorGatherForRoute(objective))
    objective = normalizeObjective(activity, objective)
    return (EXTERIOR_ZONES.get(activity, 0),
            EXTERIOR_GATHER.get(activity, {}).get(
                objective, ((0.0, 0.0, 0.0), 0.0)))


def objectiveForToon(activity, toon):
    """Pick the shortest real facility whose guaranteed bonus meets the need."""
    if activity == SELLBOT_FACTORY:
        return BotFactories.routeForToon(toon)
    choices = OBJECTIVES_BY_ACTIVITY.get(activity, ())
    if not choices:
        return ''
    remaining = promotionMeritsRemaining(toon, ACTIVITY_DEPTS[activity])
    for objective in choices:
        if remaining <= int(OBJECTIVE_MERITS[activity][objective]):
            return objective
    return choices[-1]


def promotionMeritsRemaining(toon, dept):
    try:
        deptIndex = SuitDNA.suitDepts.index(dept)
        if not CogDisguiseGlobals.isSuitComplete(
                toon.getCogParts(), deptIndex):
            return 0
        total = int(CogDisguiseGlobals.getTotalMerits(
            toon, deptIndex) or 0)
        merits = list(toon.getCogMerits() or ())
        current = int(merits[deptIndex]) if len(merits) > deptIndex else 0
        return max(0, total - current)
    except Exception:
        return 0


def disguiseFacilitySpec(toon):
    """Return the Factory work needed to finish a started Sellbot disguise.

    The first Factory ToonTask gets the Toon into the real Factory and its
    Foreman reward supplies the first part.  From then on, every additional
    part must still come from another real Foreman victory.  A Toon with no
    Sellbot parts is deliberately ignored so bots cannot start the disguise
    chain before reaching that story task.
    """
    try:
        deptIndex = SuitDNA.suitDepts.index('s')
        parts = list(toon.getCogParts() or ())
        if len(parts) <= deptIndex:
            return None
        validParts = int(parts[deptIndex]) & int(
            CogDisguiseGlobals.PartsPerSuitBitmasks[deptIndex])
        if (not validParts or
                CogDisguiseGlobals.isSuitComplete(parts, deptIndex)):
            return None
    except Exception:
        return None
    objective = BotFactories.SHORT_ROUTE
    return {
        'activity': SELLBOT_FACTORY,
        'objective': objective,
        'facilityId': ToontownGlobals.SellbotFactoryInt,
        'needsNewbie': False,
        'newbieLevel': 0,
        'disguise': True,
        'complete': False,
    }


def promotionFacilitySpec(toon):
    """Return promotion work for a fully disguised Toon, if it needs any."""
    candidates = []
    for activity in FACILITY_ACTIVITIES:
        remaining = promotionMeritsRemaining(
            toon, ACTIVITY_DEPTS[activity])
        if remaining <= 0:
            continue
        objective = objectiveForToon(activity, toon)
        candidates.append({
            'activity': activity,
            'objective': objective,
            'facilityId': facilityIdFor(activity, objective),
            'needsNewbie': False,
            'newbieLevel': 0,
            'promotion': True,
            'remainingMerits': remaining,
        })
    if not candidates:
        return None
    # Finish the promotion nearest to completion first.
    candidates.sort(key=lambda spec: (
        int(spec['remainingMerits']),
        FACILITY_ACTIVITIES.index(spec['activity'])))
    return candidates[0]


class FacilityControllerAI:
    """Coordinate AI participants in a generated Mint, Office, or Club."""

    notify = DirectNotifyGlobal.directNotify.newCategory(
        'FacilityControllerAI')
    UPDATE_PERIOD = 0.5
    ROOM_TRAVEL_SECONDS = 1.75
    HUMAN_LOAD_GRACE = 60.0
    RUN_LIMIT = 7200.0
    MAZE_BASE_SECONDS = 7.0
    GOLF_BOARD_BASE_SECONDS = 2.4
    FOLLOW_SPEED = 18.0

    def __init__(self, facility, activity):
        self.facility = facility
        self.air = facility.air
        self.activity = activity
        self.facilityId = self.__facilityId()
        self.objective = ID_OBJECTIVES.get(
            self.facilityId, (activity, ''))[1]
        self.botIds = []
        self.humanIds = []
        self.roomIndex = 0
        self.roomEnteredAt = 0.0
        self.currentMixedRoom = None
        self.humanArrivalDeadline = (
            globalClock.getFrameTime() + self.HUMAN_LOAD_GRACE)
        self.deadline = globalClock.getFrameTime() + self.RUN_LIMIT
        self.victorIds = set()
        self.victoryPending = False
        self.finished = False
        self.floorHandoffPending = False
        self.switchUsers = {}
        self.cratesPushed = set()
        self.mazeStarted = {}
        self.golfDue = {}
        self.moleRuns = {}
        self.taskName = 'toonFacilityBots-%s' % facility.doId

    def __facilityId(self):
        for name in ('mintId', 'stageId', 'countryClubId'):
            if hasattr(self.facility, name):
                return int(getattr(self.facility, name) or 0)
        return 0

    def start(self):
        botManager = getattr(self.air, 'botManager', None)
        if botManager is None:
            return False
        party = list(getattr(
            self.facility, 'avIds',
            getattr(self.facility, 'avIdList', ())) or ())
        self.botIds = [avId for avId in party if botManager.isBot(avId)]
        if not self.botIds:
            return False
        self.humanIds = [avId for avId in party if avId not in self.botIds]
        for avId in self.botIds:
            brain = botManager.activeBots.get(avId)
            if brain is not None:
                brain.facilityEntered(
                    self.facility.doId, self.activity, self.objective)
        taskMgr.remove(self.taskName)
        taskMgr.doMethodLater(
            self.UPDATE_PERIOD, self.__update, self.taskName)
        self.notify.info(
            '%s %s floor %s started with %s AI Toon(s), %s real Toon(s)' %
            (self.activity, self.facility.doId,
             getattr(self.facility, 'floorNum', 0),
             len(self.botIds), len(self.humanIds)))
        return True

    def destroy(self):
        taskMgr.remove(self.taskName)
        self.__releaseSwitches()
        if (not self.finished and not self.floorHandoffPending and
                self.facility is not None):
            self.__notifyBrains(False)
        self.finished = True
        self.facility = None
        self.air = None

    def floorHandoff(self):
        """Suppress failure while the stock elevator replaces this floor."""
        self.floorHandoffPending = True
        taskMgr.remove(self.taskName)
        self.__releaseSwitches()

    def setVictors(self, victorIds):
        self.victorIds = set(int(avId) for avId in victorIds)
        self.victoryPending = True

    def __update(self, task):
        if (self.finished or self.facility is None or
                self.facility.isDeleted()):
            return Task.done
        if self.victoryPending:
            if self.__botsReadyForTravel():
                self.__finish()
                return Task.done
            return Task.again
        if globalClock.getFrameTime() >= self.deadline:
            self.notify.warning('%s %s AI run timed out' %
                                (self.activity, self.facility.doId))
            self.__finish()
            return Task.done

        liveHumans = [avId for avId in self.humanIds
                      if self.__activeToon(avId) is not None]
        humanRoom = self.__roomContainingHumans(liveHumans)
        if humanRoom is not None:
            self.__updateMixed(humanRoom, liveHumans)
        elif (liveHumans and
              globalClock.getFrameTime() < self.humanArrivalDeadline):
            return Task.again
        else:
            self.__updateAllAI()
        return Task.again

    def __updateMixed(self, room, liveHumans):
        if self.currentMixedRoom is not room:
            self.__releaseSwitches()
            self.currentMixedRoom = room
            self.roomEnteredAt = globalClock.getFrameTime()
        humansHere = [avId for avId in liveHumans
                      if self.__toonInRoom(self.air.doId2do[avId], room)]
        if not humansHere:
            return
        self.__followHuman(humansHere[0])
        puzzlesReady = self.__participateInPuzzles(room)
        self.__joinOrStartRoomBattle(
            room, humansHere, allowStart=puzzlesReady)
        self.__boardFloorElevator(mixed=True)

    def __updateAllAI(self):
        rooms = list(getattr(self.facility, 'rooms', ()) or ())
        if not rooms:
            return
        if self.roomIndex >= len(rooms):
            self.__boardFloorElevator(mixed=False)
            return
        room = rooms[self.roomIndex]
        if self.currentMixedRoom is not room:
            self.__releaseSwitches()
            self.currentMixedRoom = room
            self.roomEnteredAt = globalClock.getFrameTime()
            self.__moveBotsToRoom(room)
            return
        if not self.__botsReadyForTravel():
            self.__joinOrStartRoomBattle(room, (), allowStart=False)
            return
        puzzlesReady = self.__participateInPuzzles(room)
        battlesReady = self.__joinOrStartRoomBattle(
            room, (), allowStart=puzzlesReady)
        if (puzzlesReady and battlesReady and
                globalClock.getFrameTime() - self.roomEnteredAt >=
                self.ROOM_TRAVEL_SECONDS):
            self.__releaseSwitches()
            self.roomIndex += 1
            self.currentMixedRoom = None

    def __participateInPuzzles(self, room):
        ready = True
        buttons = self.__entities(room, ('button', 'trigger'))
        if buttons:
            ready = self.__pressSwitches(room, buttons) and ready
        crates = self.__entities(room, ('crate',))
        if crates:
            ready = self.__pushCrates(room, crates) and ready
        moles = self.__entities(room, ('moleField',))
        for mole in moles:
            if not self.__playMoles(room, mole):
                ready = False
        golfGames = self.__entities(room, ('golfGreenGame',))
        for golfGame in golfGames:
            if not self.__playGolf(room, golfGame):
                ready = False
        mazes = self.__entities(room, ('maze',))
        for maze in mazes:
            if not self.__runMaze(room, maze):
                ready = False
        return ready

    def __pressSwitches(self, room, switches):
        allOn = True
        for index, switch in enumerate(switches):
            if getattr(switch, 'getIsOn', lambda: False)():
                continue
            allOn = False
            avId = self.botIds[index % len(self.botIds)]
            toon = self.__activeToon(avId)
            if toon is None:
                continue
            self.__moveToEntity(toon, room, switch, index)
            BotMinigames.asAvatar(
                self.air, avId, switch.requestInteract)
            if getattr(switch, 'avatarId', 0) == avId:
                self.switchUsers[switch] = avId
        return allOn or all(
            getattr(switch, 'getIsOn', lambda: False)()
            for switch in switches)

    def __releaseSwitches(self):
        if self.air is None:
            self.switchUsers = {}
            return
        for switch, avId in list(self.switchUsers.items()):
            try:
                if not switch.isDeleted():
                    BotMinigames.asAvatar(
                        self.air, avId, switch.requestExit)
            except Exception:
                pass
        self.switchUsers = {}

    def __pushCrates(self, room, crates):
        for index, crate in enumerate(crates):
            key = (room.doId, getattr(crate, 'entId', 0))
            if key in self.cratesPushed:
                continue
            avId = self.botIds[index % len(self.botIds)]
            toon = self.__activeToon(avId)
            if toon is None or getattr(crate, 'grid', None) is None:
                return False
            self.__moveToEntity(toon, room, crate, index)
            for side in (1, 3, 0, 2):
                if crate.grid.checkPush(crate.entId, side):
                    BotMinigames.asAvatar(
                        self.air, avId, crate.requestPush, side)
                    self.cratesPushed.add(key)
                    break
            if key not in self.cratesPushed:
                return False
        return True

    def __playMoles(self, room, mole):
        if getattr(mole, 'challengeDefeated', False):
            return True
        key = (room.doId, mole.entId)
        run = self.moleRuns.get(key)
        if run is None or run.get('start') != getattr(
                mole, 'gameStartTime', None):
            avId = self.botIds[0]
            BotMinigames.asAvatar(
                self.air, avId, mole.setClientTriggered)
            run = {
                'start': getattr(mole, 'gameStartTime', None),
                'cursor': 0,
                'popups': {},
                'hits': 0,
            }
            self.moleRuns[key] = run
            return False
        if run['start'] is None:
            return False
        elapsed = globalClock.getRealTime() - run['start']
        schedule = list(getattr(mole, 'schedule', ()) or ())
        while run['cursor'] < len(schedule):
            popup = schedule[run['cursor']]
            if popup[0] + popup[2] > elapsed:
                break
            run['cursor'] += 1
            moleIndex = int(popup[1])
            popupNum = int(run['popups'].get(moleIndex, 0)) + 1
            run['popups'][moleIndex] = popupNum
            if popup[5] != MoleFieldBase.HILL_BOMB:
                continue
            avId = self.botIds[run['hits'] % len(self.botIds)]
            toon = self.__activeToon(avId)
            if toon is not None:
                spec = room.levelSpec.getEntitySpec(mole.entId)
                pos = spec.get('pos', Point3(0, 0, 0))
                col = moleIndex % int(mole.numSquaresX)
                row = moleIndex // int(mole.numSquaresX)
                self.__placeToon(
                    toon, room.getEntityZoneId(mole.entId),
                    (pos[0] + col * mole.spacingX,
                     pos[1] + row * mole.spacingY, pos[2]), 0.0)
                BotMinigames.asAvatar(
                    self.air, avId, mole.whackedMole,
                    moleIndex, popupNum)
                run['hits'] += 1
            break
        return bool(getattr(mole, 'challengeDefeated', False))

    def __playGolf(self, room, golfGame):
        if getattr(golfGame, 'allBoardsClear', False):
            return True
        now = globalClock.getFrameTime()
        for avId in self.botIds:
            if getattr(golfGame, 'allBoardsClear', False):
                break
            toon = self.__activeToon(avId)
            if toon is None:
                continue
            self.__moveToEntity(toon, room, golfGame, avId)
            if avId not in getattr(golfGame, 'joinedToons', ()):
                BotMinigames.asAvatar(
                    self.air, avId, golfGame.requestJoin)
            assigned = golfGame.checkForAssigned(avId)
            if assigned is None:
                BotMinigames.asAvatar(
                    self.air, avId, golfGame.requestBoard, 0)
                assigned = golfGame.checkForAssigned(avId)
                if assigned is not None:
                    cells = len(golfGame.boardData[
                        golfGame.boardList[assigned][1]])
                    self.golfDue[(golfGame.doId, avId)] = (
                        now + self.GOLF_BOARD_BASE_SECONDS +
                        min(4.0, cells * 0.035))
                continue
            dueKey = (golfGame.doId, avId)
            due = self.golfDue.get(dueKey)
            if due is None:
                self.golfDue[dueKey] = (
                    now + self.GOLF_BOARD_BASE_SECONDS)
            elif now >= due:
                BotMinigames.asAvatar(
                    self.air, avId, golfGame.requestBoard, 1)
                self.golfDue[dueKey] = (
                    now + self.GOLF_BOARD_BASE_SECONDS)
        return bool(getattr(golfGame, 'allBoardsClear', False))

    def __runMaze(self, room, maze):
        key = (room.doId, maze.entId)
        now = globalClock.getFrameTime()
        if key not in self.mazeStarted:
            BotMinigames.asAvatar(
                self.air, self.botIds[0], maze.setClientTriggered)
            self.mazeStarted[key] = now
            return False
        finishAt = (self.mazeStarted[key] + self.MAZE_BASE_SECONDS +
                    float(getattr(maze, 'numSections', 1)) * 2.5)
        for index, avId in enumerate(self.botIds):
            if avId in getattr(maze, 'finishedList', ()):
                continue
            if now < finishAt + index * 0.8:
                continue
            toon = self.__activeToon(avId)
            if toon is None:
                continue
            # The battle blocker/exit door sits at the far end of every maze.
            exitEntities = self.__entities(
                room, ('battleBlocker', 'door'))
            if exitEntities:
                self.__moveToEntity(
                    toon, room, exitEntities[0], index)
            BotMinigames.asAvatar(
                self.air, avId, maze.setFinishedMaze)
        return all(avId in getattr(maze, 'finishedList', ())
                   for avId in self.botIds
                   if self.__activeToon(avId) is not None)

    def __joinOrStartRoomBattle(self, room, humanIds, allowStart):
        planner = getattr(room, 'planner', None)
        if planner is None:
            return True
        remaining = False
        for cellId in sorted(planner.battleCellId2suits):
            battle = planner.battleMgr.getBattle(cellId)
            living = self.__livingSuits(planner, cellId)
            if battle is not None:
                remaining = True
                self.__joinBattle(room, planner, cellId, battle, humanIds)
                continue
            if not living:
                continue
            remaining = True
            if allowStart and self.__botsReadyForTravel():
                self.__startBattle(
                    room, planner, cellId, living[0], humanIds)
            break
        return not remaining

    def __startBattle(self, room, planner, cellId, suit, humanIds):
        starters = [avId for avId in self.botIds
                    if self.__activeToon(avId) is not None]
        if not starters:
            starters = list(humanIds)
        if not starters:
            return False
        if not planner.requestBattle(suit, starters[0]):
            return False
        battle = planner.battleMgr.getBattle(cellId)
        if battle is not None:
            self.__joinBattle(
                room, planner, cellId, battle, humanIds)
            return True
        return False

    def __joinBattle(self, room, planner, cellId, battle, humanIds):
        spec = planner.battleCellSpecs[cellId]
        pos = spec['pos']
        zoneId = room.getEntityZoneId(spec['parentEntId'])
        participants = list(self.botIds)
        participants.extend(humanIds)
        for index, avId in enumerate(participants):
            toon = self.__activeToon(avId)
            if toon is None or avId in getattr(battle, 'toons', ()):
                continue
            if avId in self.botIds:
                self.__placeToon(
                    toon, zoneId,
                    (pos[0] + index * 1.5, pos[1], pos[2]), 0.0)
            battle.signupToon(avId, pos[0], pos[1], pos[2])

    def __livingSuits(self, planner, cellId):
        living = []
        for suit in list(planner.battleCellId2suits.get(cellId, ())):
            try:
                if not suit.isDeleted() and suit.getHP() > 0:
                    living.append(suit)
            except Exception:
                pass
        return living

    def __boardFloorElevator(self, mixed):
        elevators = list(getattr(
            self.facility, 'elevatorList', ()) or ())
        if not elevators or self.__isFinalFloor():
            return False
        if (hasattr(self.facility, 'blockedRooms') and
                self.facility.blockedRooms):
            return False
        elevator = elevators[0]
        if elevator.isDeleted() or not getattr(elevator, 'accepting', 0):
            return False
        if mixed and not any(
                elevator.findAvatar(avId) is not None
                for avId in self.humanIds):
            return False
        for avId in self.botIds:
            toon = self.__activeToon(avId)
            if toon is None or elevator.findAvatar(avId) is not None:
                continue
            try:
                elevator.partyAvatarBoard(toon, wantBoardingShow=1)
            except TypeError:
                elevator.partyAvatarBoard(toon)
        return any(elevator.findAvatar(avId) is not None
                   for avId in self.botIds)

    def __isFinalFloor(self):
        floorNum = int(getattr(self.facility, 'floorNum', 0) or 0)
        if self.activity == LAWBOT_OFFICE:
            from toontown.coghq import StageLayout
            return floorNum >= (
                StageLayout.getNumFloors(self.facility.layoutIndex) - 1)
        if self.activity == BOSSBOT_COUNTRY_CLUB:
            from toontown.coghq import CountryClubLayout
            return floorNum >= (
                len(CountryClubLayout.countryClubLayouts[
                    self.facility.layoutIndex]) - 1)
        return True

    def __roomContainingHumans(self, humanIds):
        for room in list(getattr(self.facility, 'rooms', ()) or ()):
            for avId in humanIds:
                toon = self.__activeToon(avId)
                if toon is not None and self.__toonInRoom(toon, room):
                    return room
        return None

    def __toonInRoom(self, toon, room):
        return int(getattr(toon, 'zoneId', 0) or 0) in self.__roomZones(room)

    def __roomZones(self, room):
        zones = set(int(zoneId) for zoneId in
                    (getattr(room, 'zoneIds', ()) or ()))
        for entId in room.levelSpec.getAllEntIds():
            try:
                zones.add(int(room.getEntityZoneId(entId)))
            except Exception:
                pass
        return zones

    def __entities(self, room, types):
        entities = []
        for entityType in types:
            for entId in room.entType2ids.get(entityType, ()):
                entity = room.getEntity(entId)
                if entity is not None:
                    entities.append(entity)
        return entities

    def __moveBotsToRoom(self, room):
        entities = self.__entities(
            room, ('button', 'trigger', 'crate', 'moleField',
                   'golfGreenGame', 'maze', 'door', 'battleBlocker'))
        if entities:
            for index, avId in enumerate(self.botIds):
                toon = self.__activeToon(avId)
                if toon is not None:
                    self.__moveToEntity(
                        toon, room, entities[index % len(entities)], index)
            return
        zoneIds = list(getattr(room, 'zoneIds', ()) or ())
        zoneId = int(zoneIds[0] if zoneIds else self.facility.zoneId)
        for index, avId in enumerate(self.botIds):
            toon = self.__activeToon(avId)
            if toon is not None:
                self.__placeToon(
                    toon, zoneId, (index * 2.0, 0.0, 0.0), 0.0)

    def __moveToEntity(self, toon, room, entity, offset):
        spec = room.levelSpec.getEntitySpec(entity.entId)
        pos = spec.get('pos', Point3(0, 0, 0))
        self.__placeToon(
            toon, room.getEntityZoneId(entity.entId),
            (pos[0] + (offset % 2) * 1.5,
             pos[1] - (offset // 2) * 1.5, pos[2]),
            float(spec.get('hpr', (0.0, 0.0, 0.0))[0]))

    def __followHuman(self, humanId):
        human = self.__activeToon(humanId)
        if human is None:
            return
        pos = human.getPos()
        heading = float(getattr(human, 'getH', lambda: 0.0)())
        angle = math.radians(heading)
        for index, avId in enumerate(self.botIds):
            toon = self.__activeToon(avId)
            if toon is None or toon.getBattleId():
                continue
            lateral = (index - (len(self.botIds) - 1) * 0.5) * 2.5
            target = (
                pos[0] + lateral * math.cos(angle) + 3.5 * math.sin(angle),
                pos[1] + lateral * math.sin(angle) - 3.5 * math.cos(angle),
                pos[2])
            if toon.zoneId != human.zoneId:
                self.__placeToon(
                    toon, human.zoneId, target, heading)
                continue
            toonPos = toon.getPos()
            dx = target[0] - toonPos[0]
            dy = target[1] - toonPos[1]
            distance = math.hypot(dx, dy)
            if distance <= 1.25:
                toon.b_setAnimState('Happy', 1.0)
                continue
            step = min(
                distance, self.FOLLOW_SPEED * self.UPDATE_PERIOD)
            toon.setPos(
                toonPos[0] + dx / distance * step,
                toonPos[1] + dy / distance * step,
                target[2])
            toon.setH(math.degrees(math.atan2(-dx, dy)))
            toon.b_setAnimState('Run', 1.0)

    def __placeToon(self, toon, zoneId, pos, heading):
        if toon.getBattleId():
            return
        toon.setPosHpr(
            pos[0], pos[1], pos[2], heading, 0.0, 0.0)
        if toon.zoneId != zoneId:
            toon.b_setLocation(toon.parentId, zoneId)
        try:
            toon.b_clearSmoothing()
            toon.sendCurrentPosition()
        except Exception:
            pass
        toon.b_setAnimState('Run', 1.0)

    def __activeToon(self, avId):
        toon = self.air.doId2do.get(avId)
        if toon is None:
            return None
        try:
            if toon.isDeleted() or toon.getHp() <= 0:
                return None
        except Exception:
            return None
        return toon

    def __botsReadyForTravel(self):
        botManager = getattr(self.air, 'botManager', None)
        if botManager is None:
            return False
        for avId in self.botIds:
            toon = self.__activeToon(avId)
            if toon is None:
                continue
            brain = botManager.activeBots.get(avId)
            if (toon.getBattleId() or
                    (brain is not None and brain.state == 'battle')):
                return False
        return True

    def __notifyBrains(self, success):
        botManager = getattr(self.air, 'botManager', None)
        for avId in list(self.botIds):
            brain = (botManager.activeBots.get(avId)
                     if botManager is not None else None)
            if brain is not None:
                brain.facilityFinished(
                    self.facility.doId,
                    success and avId in self.victorIds)

    def __finish(self):
        if self.finished:
            return
        self.finished = True
        self.__releaseSwitches()
        self.__notifyBrains(True)
        for room in list(getattr(self.facility, 'rooms', ()) or ()):
            barrier = getattr(room, 'allToonsGoneBarrier', None)
            if barrier is None:
                continue
            for avId in self.botIds:
                try:
                    barrier.clear(avId)
                except Exception:
                    pass
