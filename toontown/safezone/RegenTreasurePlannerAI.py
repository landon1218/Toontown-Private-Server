from direct.distributed.ClockDelta import *
from direct.showbase import DirectObject
from direct.directnotify import DirectNotifyGlobal
from direct.task import Task
import math
import random
from . import TreasurePlannerAI


class RegenTreasurePlannerAI(TreasurePlannerAI.TreasurePlannerAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('RegenTreasurePlannerAI')

    def __init__(self, zoneId, treasureConstructor, taskName, spawnInterval,
                 maxTreasures, callback=None):
        TreasurePlannerAI.TreasurePlannerAI.__init__(
            self, zoneId, treasureConstructor, callback)
        self.taskName = '%s-%s' % (taskName, zoneId)
        self.baseSpawnInterval = float(spawnInterval)
        self.baseMaxTreasures = int(maxTreasures)
        self.dynamicPlaygroundPopulation = self.__isPlaygroundPlanner()

        if self.dynamicPlaygroundPopulation:
            # The stock planners were designed for a handful of players and
            # several of them cap out at only two treats.  A district with a
            # large AI population needs a wider pool or every hurt Toon piles
            # onto the same respawn point.  These remain configurable and are
            # bounded by the planner's existing, hand-authored spawn points.
            self.spawnInterval = max(
                1.0,
                simbase.config.GetFloat(
                    'playground-treasure-spawn-interval', 4.0))
            self.playgroundTreasureMin = max(
                self.baseMaxTreasures,
                simbase.config.GetInt('playground-treasure-min', 8))
            self.playgroundTreasureMax = max(
                self.playgroundTreasureMin,
                simbase.config.GetInt('playground-treasure-max', 14))
            self.playgroundTreasurePerHurtToon = max(
                0.25,
                simbase.config.GetFloat(
                    'playground-treasure-per-hurt-toon', 1.0))
            self.playgroundTreasureSpawnBatch = max(
                1,
                simbase.config.GetInt(
                    'playground-treasure-spawn-batch', 4))
            self.maxTreasures = self.__desiredTreasureCount()
        else:
            self.spawnInterval = self.baseSpawnInterval
            self.maxTreasures = self.baseMaxTreasures

    def __isPlaygroundPlanner(self):
        """Whether this is one of the normal neighborhood heal planners.

        RegenTreasurePlannerAI is also reused by the tag minigame.  Checking
        the zone through ZoneUtil would import a large hood dependency here,
        so use the canonical playground-zone shape instead: normal playgrounds
        are exact thousand zones below the estate/Cog-HQ range.
        """
        try:
            zoneId = int(self.zoneId)
        except (TypeError, ValueError):
            return False
        return zoneId in (1000, 2000, 3000, 4000, 5000, 7000, 9000)

    def __hurtToonCount(self):
        count = 0
        for obj in list(simbase.air.doId2do.values()):
            if getattr(obj, 'zoneId', None) != self.zoneId:
                continue
            getHp = getattr(obj, 'getHp', None)
            getMaxHp = getattr(obj, 'getMaxHp', None)
            if getHp is None or getMaxHp is None:
                continue
            try:
                maxHp = getMaxHp()
                hp = getHp()
            except Exception:
                continue
            if maxHp > 0 and hp < maxHp:
                count += 1
        return count

    def __desiredTreasureCount(self):
        if not self.dynamicPlaygroundPopulation:
            return min(self.baseMaxTreasures, len(self.spawnPoints))
        hurtToons = self.__hurtToonCount()
        demand = int(math.ceil(
            hurtToons * self.playgroundTreasurePerHurtToon))
        target = max(self.playgroundTreasureMin, demand)
        target = min(target, self.playgroundTreasureMax,
                     len(self.spawnPoints))
        return max(0, target)

    def start(self):
        self.preSpawnTreasures()
        self.startSpawning()

    def stop(self):
        self.stopSpawning()

    def stopSpawning(self):
        taskMgr.remove(self.taskName)

    def startSpawning(self):
        self.stopSpawning()
        taskMgr.doMethodLater(
            self.spawnInterval, self.upkeepTreasurePopulation, self.taskName)

    def upkeepTreasurePopulation(self, task):
        if self.dynamicPlaygroundPopulation:
            self.maxTreasures = self.__desiredTreasureCount()
            spawnLimit = self.playgroundTreasureSpawnBatch
        else:
            spawnLimit = 1

        deficit = max(0, self.maxTreasures - self.numTreasures())
        for unused in range(min(deficit, spawnLimit)):
            if self.countEmptySpawnPoints() <= 0:
                break
            self.placeRandomTreasure()

        task.delayTime = self.spawnInterval
        return Task.again

    def placeRandomTreasure(self):
        emptyCount = self.countEmptySpawnPoints()
        if emptyCount <= 0:
            return None
        self.notify.debug('Placing a Treasure...')
        spawnPointIndex = self.nthEmptyIndex(random.randrange(emptyCount))
        self.placeTreasure(spawnPointIndex)
        return self.treasures[spawnPointIndex]

    def preSpawnTreasures(self):
        if self.dynamicPlaygroundPopulation:
            self.maxTreasures = self.__desiredTreasureCount()
        for unused in range(min(self.maxTreasures,
                                self.countEmptySpawnPoints())):
            self.placeRandomTreasure()
