"""AI-side Sellbot Factory route selection and instance coordination.

The factory level, suits, battles, rewards, and ToonTask counters remain owned
by their existing distributed objects.  This module only supplies the client
actions an AI Toon cannot send for itself: choosing a route, moving between
the level's real battle-cell zones, and joining/starting those real battles.
"""

import math

from panda3d.core import Point3, Vec3
from direct.directnotify import DirectNotifyGlobal
from direct.task import Task

from toontown.coghq import CogDisguiseGlobals
from toontown.coghq import SellbotLegFactoryCogs
from toontown.suit import SuitDNA


SHORT_ROUTE = 'Short Route'
MEDIUM_ROUTE = 'Medium Route'
LONG_ROUTE = 'Long Route'
ROUTE_NAMES = (SHORT_ROUTE, MEDIUM_ROUTE, LONG_ROUTE)

# The stock factory has a front and a side entrance.  Medium is a logical
# merit route through the front entrance; it does not pretend a third elevator
# or distributed entrance exists.
ROUTE_ENTRANCES = {
    SHORT_ROUTE: 1,
    MEDIUM_ROUTE: 0,
    LONG_ROUTE: 0,
}

# Exterior model transforms come from DistributedFactoryElevatorExt.  These
# anchors are ten feet in front of the door, with a heading toward it.
EXTERIOR_GATHER = {
    0: ((62.74, -96.0, 0.0), 2.0),
    1: ((-174.0, 26.43, 0.0), 269.0),
}

# Battle cells are the authoritative rooms from SellbotLegFactoryCogs.  The
# short route begins at the side entrance, medium takes the central front
# branch, and long clears every optional Cog room before the Foreman.
ROUTE_CELLS = {
    SHORT_ROUTE: (
        SellbotLegFactoryCogs.DuctCell,
        SellbotLegFactoryCogs.PipeRightCell,
        SellbotLegFactoryCogs.ControlCell,
        SellbotLegFactoryCogs.CenterSiloCell,
    ),
    MEDIUM_ROUTE: (
        SellbotLegFactoryCogs.LobbyCell,
        SellbotLegFactoryCogs.BoilerCell,
        SellbotLegFactoryCogs.OilCell,
        SellbotLegFactoryCogs.ControlCell,
        SellbotLegFactoryCogs.SigRoomCell,
        SellbotLegFactoryCogs.CenterSiloCell,
    ),
    LONG_ROUTE: (
        SellbotLegFactoryCogs.LobbyCell,
        SellbotLegFactoryCogs.BoilerCell,
        SellbotLegFactoryCogs.OilCell,
        SellbotLegFactoryCogs.PipeLeftCell,
        SellbotLegFactoryCogs.PipeRightCell,
        SellbotLegFactoryCogs.DuctCell,
        SellbotLegFactoryCogs.ControlCell,
        SellbotLegFactoryCogs.SigRoomCell,
        SellbotLegFactoryCogs.WestSiloCell,
        SellbotLegFactoryCogs.EastSiloCell,
        SellbotLegFactoryCogs.CenterSiloCell,
    ),
}


def normalizeRoute(routeName):
    return routeName if routeName in ROUTE_NAMES else SHORT_ROUTE


def entranceIdForRoute(routeName):
    return ROUTE_ENTRANCES[normalizeRoute(routeName)]


def exteriorGatherForRoute(routeName):
    return EXTERIOR_GATHER[entranceIdForRoute(routeName)]


def routeMeritEstimate(routeName):
    """Estimate the real PromotionManager merits in one configured route."""
    cells = frozenset(ROUTE_CELLS[normalizeRoute(routeName)])
    merits = 0
    for cog in SellbotLegFactoryCogs.CogData:
        if cog.get('battleCell') not in cells:
            continue
        # PromotionManagerAI awards round(level * .5) with the factory's x4
        # multiplier.  The current factory levels are integral, so 2*level is
        # the exact non-invasion value.
        cogMerits = int(cog.get('level', 0) or 0) * 2
        if cog.get('revives'):
            cogMerits *= 2
        merits += cogMerits
    return merits


def routeForToon(toon):
    """Choose the shortest route expected to finish Sellbot merit progress."""
    try:
        dept = SuitDNA.suitDepts.index('s')
        if not CogDisguiseGlobals.isSuitComplete(toon.getCogParts(), dept):
            return SHORT_ROUTE
        total = int(CogDisguiseGlobals.getTotalMerits(toon, dept) or 0)
        merits = list(toon.getCogMerits() or ())
        current = int(merits[dept]) if len(merits) > dept else 0
        remaining = max(0, total - current)
    except Exception:
        return SHORT_ROUTE
    if remaining <= routeMeritEstimate(SHORT_ROUTE):
        return SHORT_ROUTE
    if remaining <= routeMeritEstimate(MEDIUM_ROUTE):
        return MEDIUM_ROUTE
    return LONG_ROUTE


class SellbotFactoryControllerAI:
    """Drive the real factory battle cells for the AI members of one party."""

    notify = DirectNotifyGlobal.directNotify.newCategory(
        'SellbotFactoryControllerAI')
    UPDATE_PERIOD = 0.5
    ROOM_TRAVEL_SECONDS = 1.75
    RUN_LIMIT = 3600.0
    FOLLOW_SPEED = 18.0
    HUMAN_LOAD_GRACE = 60.0

    def __init__(self, factory):
        self.factory = factory
        self.air = factory.air
        self.botIds = []
        self.humanIds = []
        self.routeName = SHORT_ROUTE
        self.routeCells = ()
        self.routeIndex = 0
        self.pendingCell = None
        self.pendingUntil = 0.0
        self.victoryPending = False
        self.victorIds = set()
        self.finished = False
        now = globalClock.getFrameTime()
        self.deadline = now + self.RUN_LIMIT
        self.humanArrivalDeadline = now + self.HUMAN_LOAD_GRACE
        self.humanSeenInside = False
        self.taskName = 'sellbotFactoryBots-%s' % factory.doId

    def start(self):
        botManager = getattr(self.air, 'botManager', None)
        if botManager is None:
            return False
        self.botIds = [avId for avId in self.factory.avIdList
                       if botManager.isBot(avId)]
        if not self.botIds:
            return False
        self.humanIds = [avId for avId in self.factory.avIdList
                         if avId not in self.botIds]
        self.routeName = self.__partyRoute(botManager)
        self.routeCells = ROUTE_CELLS[self.routeName]
        self.__placeBotsAtEntrance(botManager)
        taskMgr.remove(self.taskName)
        taskMgr.doMethodLater(
            self.UPDATE_PERIOD, self.__update, self.taskName)
        self.notify.info(
            'Factory %s started %s for %s AI Toon(s) and %s real Toon(s)' %
            (self.factory.doId, self.routeName, len(self.botIds),
             len(self.humanIds)))
        return True

    def destroy(self):
        taskMgr.remove(self.taskName)
        if not self.finished and self.factory is not None:
            botManager = getattr(self.air, 'botManager', None)
            for avId in list(self.botIds):
                brain = (botManager.activeBots.get(avId)
                         if botManager is not None else None)
                if brain is not None:
                    brain.factoryFinished(self.factory.doId, False)
        self.finished = True
        self.factory = None
        self.air = None

    def setVictors(self, victorIds):
        self.victorIds = set(int(avId) for avId in victorIds)
        self.victoryPending = True

    def __partyRoute(self, botManager):
        for avId in self.factory.avIdList:
            brain = botManager.activeBots.get(avId)
            if brain is None:
                continue
            routeName = getattr(brain, 'factoryRoute', '')
            if routeName not in ROUTE_NAMES:
                routeName = getattr(brain, 'groupFinderObjective', '')
            if routeName in ROUTE_NAMES:
                return routeName
        return (SHORT_ROUTE if int(self.factory.entranceId or 0) == 1
                else MEDIUM_ROUTE)

    def __entranceSpec(self):
        for entId in self.factory.levelSpec.getAllEntIds():
            spec = self.factory.levelSpec.getEntitySpec(entId)
            if (spec.get('type') == 'entrancePoint' and
                    int(spec.get('entranceId', -1)) ==
                    int(self.factory.entranceId)):
                return entId, spec
        return None, None

    def __placeBotsAtEntrance(self, botManager):
        entId, spec = self.__entranceSpec()
        if spec is None:
            return
        zoneId = self.factory.getEntityZoneId(entId)
        pos = spec.get('pos', Point3(0, 0, 0))
        for index, avId in enumerate(self.botIds):
            toon = self.air.doId2do.get(avId)
            if toon is None:
                continue
            angle = math.radians(index * (360.0 / max(len(self.botIds), 1)))
            toon.setPosHpr(pos[0] + math.sin(angle) * 2.0,
                           pos[1] + math.cos(angle) * 2.0,
                           pos[2], 0.0, 0.0, 0.0)
            toon.b_setLocation(toon.parentId, zoneId)
            try:
                toon.b_clearSmoothing()
                toon.sendCurrentPosition()
            except Exception:
                pass
            brain = botManager.activeBots.get(avId)
            if brain is not None:
                brain.factoryEntered(self.factory.doId, self.routeName)

    def __update(self, task):
        if self.finished or self.factory is None or self.factory.isDeleted():
            return Task.done
        if self.victoryPending:
            if (self.__botsStillInBattle() or
                    not self.__botsReadyForTravel()):
                return Task.again
            self.__finish()
            return Task.done
        if globalClock.getFrameTime() >= self.deadline:
            self.notify.warning('Factory %s AI route timed out' %
                                self.factory.doId)
            self.__finish()
            return Task.done

        # A real Toon may have touched a Cog between controller ticks.  Joining
        # that live battle takes precedence over starting another room.
        for cellId in SellbotLegFactoryCogs.BattleCells:
            battle = self.factory.planner.battleMgr.getBattle(cellId)
            if battle is not None:
                self.__joinBattle(cellId, battle)
                return Task.again

        liveHumans = [avId for avId in self.humanIds
                      if self.__activeToon(avId) is not None]
        levelZones = frozenset(getattr(self.factory, 'zoneIds', ()))
        insideHumans = [
            avId for avId in liveHumans
            if self.air.doId2do[avId].zoneId in levelZones]
        if insideHumans:
            self.humanSeenInside = True
            self.__updateMixed(insideHumans)
        elif (liveHumans and not self.humanSeenInside and
              globalClock.getFrameTime() < self.humanArrivalDeadline):
            # Factory generation precedes the real client's loader transition.
            # Do not drag the bots back to the exterior while that client is
            # still loading the instance.
            return Task.again
        else:
            if not any(self.__activeToon(avId) is not None
                       for avId in self.botIds):
                self.__finish()
                return Task.done
            self.__updateAllAI()
        return Task.again

    def __updateAllAI(self):
        while self.routeIndex < len(self.routeCells):
            cellId = self.routeCells[self.routeIndex]
            if self.__livingSuits(cellId):
                break
            self.routeIndex += 1
        if self.routeIndex >= len(self.routeCells):
            # The boss battle is the only authoritative completion path.  If
            # every configured cell vanished without setVictors, leave without
            # manufacturing quest credit.
            self.__finish()
            return
        self.__prepareOrStartCell(self.routeCells[self.routeIndex], ())

    def __updateMixed(self, liveHumans):
        # Humans navigate the ordinary client geometry and therefore set the
        # pace between rooms.  Once one reaches a real battle-cell zone, the AI
        # team gathers there and fights with them.
        orderedCells = list(self.routeCells)
        for cellId in SellbotLegFactoryCogs.BattleCells:
            if cellId not in orderedCells:
                orderedCells.append(cellId)
        for cellId in orderedCells:
            if not self.__livingSuits(cellId):
                continue
            zoneId, unusedPos = self.__cellLocation(cellId)
            present = [avId for avId in liveHumans
                       if self.air.doId2do[avId].zoneId == zoneId]
            if present:
                self.__prepareOrStartCell(cellId, present)
                return
        self.pendingCell = None
        self.pendingUntil = 0.0
        self.__followHumanBetweenRooms(liveHumans[0])

    def __followHumanBetweenRooms(self, humanId):
        """Follow a real party member's actual route through halls and doors."""
        human = self.__activeToon(humanId)
        if human is None:
            return
        humanPos = human.getPos()
        humanH = float(getattr(human, 'getH', lambda: 0.0)())
        angle = math.radians(humanH)
        for index, avId in enumerate(self.botIds):
            toon = self.__activeToon(avId)
            if toon is None or toon.getBattleId():
                continue
            # A compact row behind the player keeps the party visible without
            # stacking all helpers on the same collision point.
            lateral = (index - (len(self.botIds) - 1) * 0.5) * 2.6
            behind = -3.5 - index * 0.8
            targetX = (humanPos[0] + lateral * math.cos(angle) -
                       behind * math.sin(angle))
            targetY = (humanPos[1] + lateral * math.sin(angle) +
                       behind * math.cos(angle))
            targetZ = humanPos[2]
            if toon.zoneId != human.zoneId:
                toon.setPosHpr(targetX, targetY, targetZ,
                               humanH, 0.0, 0.0)
                toon.b_setLocation(toon.parentId, human.zoneId)
                try:
                    toon.b_clearSmoothing()
                    toon.sendCurrentPosition()
                except Exception:
                    pass
                continue
            toonPos = toon.getPos()
            dx = targetX - toonPos[0]
            dy = targetY - toonPos[1]
            distance = math.hypot(dx, dy)
            if distance <= 1.25:
                toon.b_setAnimState('Happy', 1.0)
                continue
            step = min(distance, self.FOLLOW_SPEED * self.UPDATE_PERIOD)
            toon.setPos(toonPos[0] + dx / distance * step,
                        toonPos[1] + dy / distance * step,
                        targetZ)
            toon.setH(math.degrees(math.atan2(-dx, dy)))
            toon.b_setAnimState('Run', 1.0)

    def __prepareOrStartCell(self, cellId, humanIds):
        if not self.__botsReadyForTravel():
            return
        now = globalClock.getFrameTime()
        if self.pendingCell != cellId:
            self.pendingCell = cellId
            self.pendingUntil = now + self.ROOM_TRAVEL_SECONDS
            self.__moveBotsToCell(cellId)
            return
        if now < self.pendingUntil:
            return
        self.pendingCell = None
        self.pendingUntil = 0.0
        if self.__startCell(cellId, humanIds):
            if cellId in self.routeCells:
                self.routeIndex = max(
                    self.routeIndex, self.routeCells.index(cellId))

    def __cellLocation(self, cellId):
        spec = SellbotLegFactoryCogs.BattleCells[cellId]
        zoneId = self.factory.getZoneId(
            self.factory.getEntityZoneEntId(spec['parentEntId']))
        return zoneId, spec['pos']

    def __moveBotsToCell(self, cellId):
        zoneId, pos = self.__cellLocation(cellId)
        for index, avId in enumerate(self.botIds):
            toon = self.__activeToon(avId)
            if toon is None or toon.getBattleId():
                continue
            angle = math.radians(index * (360.0 / max(len(self.botIds), 1)))
            toon.b_setAnimState('Run', 1.0)
            toon.setPosHpr(pos[0] + math.sin(angle) * 3.0,
                           pos[1] + math.cos(angle) * 3.0,
                           pos[2], 0.0, 0.0, 0.0)
            toon.b_setLocation(toon.parentId, zoneId)
            try:
                toon.b_clearSmoothing()
                toon.sendCurrentPosition()
            except Exception:
                pass

    def __startCell(self, cellId, humanIds):
        suits = self.__livingSuits(cellId)
        if not suits:
            return False
        zoneId, pos = self.__cellLocation(cellId)
        starters = [avId for avId in self.botIds
                    if self.__activeToon(avId) is not None]
        if not starters:
            starters = list(humanIds)
        if not starters:
            return False
        starterId = starters[0]
        suit = suits[0]
        suit.confrontPos = Point3(pos[0], pos[1], pos[2])
        suit.confrontHpr = Vec3(0, 0, 0)
        if not self.factory.planner.requestBattle(suit, starterId):
            return False
        battle = self.factory.planner.battleMgr.getBattle(cellId)
        if battle is None:
            return False
        self.__joinBattle(cellId, battle, humanIds)
        self.notify.info('Factory %s started battle cell %s on %s' %
                         (self.factory.doId, cellId, self.routeName))
        return True

    def __joinBattle(self, cellId, battle, humanIds=None):
        zoneId, pos = self.__cellLocation(cellId)
        self.__moveBotsToCell(cellId)
        participants = list(self.botIds)
        if humanIds is None:
            participants.extend(
                avId for avId in self.humanIds
                if (self.__activeToon(avId) is not None and
                    self.air.doId2do[avId].zoneId == zoneId))
        else:
            participants.extend(humanIds)
        for avId in participants:
            toon = self.__activeToon(avId)
            if toon is None or avId in getattr(battle, 'toons', ()):
                continue
            battle.signupToon(avId, pos[0], pos[1], pos[2])

    def __livingSuits(self, cellId):
        suits = self.factory.planner.battleCellId2suits.get(cellId, ())
        living = []
        for suit in list(suits):
            try:
                if not suit.isDeleted() and suit.getHP() > 0:
                    living.append(suit)
            except Exception:
                continue
        return living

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

    def __botsStillInBattle(self):
        for avId in self.botIds:
            toon = self.air.doId2do.get(avId)
            if toon is not None:
                try:
                    if toon.getBattleId():
                        return True
                except Exception:
                    pass
        return False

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

    def __finish(self):
        if self.finished:
            return
        self.finished = True
        botManager = getattr(self.air, 'botManager', None)
        factoryId = self.factory.doId
        for avId in list(self.botIds):
            brain = (botManager.activeBots.get(avId)
                     if botManager is not None else None)
            if brain is not None:
                brain.factoryFinished(
                    factoryId, avId in self.victorIds)
        barrier = getattr(self.factory, 'allToonsGoneBarrier', None)
        if barrier is not None:
            for avId in list(self.botIds):
                try:
                    barrier.clear(avId)
                except Exception:
                    pass
