from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta
from direct.distributed.DistributedNodeAI import DistributedNodeAI
from direct.task import Task
from toontown.fishing import FishingTargetGlobals
import math
import random


class DistributedFishingTargetAI(DistributedNodeAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFishingTargetAI')

    WAIT_AFTER_MOVE_MIN = 6.0
    WAIT_AFTER_MOVE_MAX = 8.0
    MIN_MOVE_TIME = 2.0
    MAX_MOVE_TIME = 5.0
    MOVE_TIME_RANDOM_FACTOR_MIN = 0.85
    MOVE_TIME_RANDOM_FACTOR_MAX = 1.15

    def __init__(self, air, pond=None, index=0):
        DistributedNodeAI.__init__(self, air)
        self.pond = pond
        self.index = index
        self.stateIndex = FishingTargetGlobals.OFF
        self.angle = random.random() * math.pi * 2.0
        self.radius = 0.0
        self.moveTime = 0.1
        self.timeStamp = 0.0

    def delete(self):
        taskMgr.remove(self.taskName('moveTarget'))
        DistributedNodeAI.delete(self)

    def getPondDoId(self):
        if self.pond:
            return self.pond.doId
        return 0

    def getState(self):
        return [self.stateIndex, self.angle, self.radius, self.moveTime, self.timeStamp]

    def setState(self, stateIndex, angle, radius, moveTime, timeStamp):
        self.stateIndex = stateIndex
        self.angle = angle
        self.radius = radius
        self.moveTime = moveTime
        self.timeStamp = timeStamp
        self.sendUpdate('setState', [stateIndex, angle, radius, moveTime, timeStamp])

    def start(self):
        # Start each target somewhere near the center, then give players a full
        # six seconds to read the pond before the first move.
        self.stateIndex = FishingTargetGlobals.MOVING
        self.angle, self.radius = self.__pickDestination()
        self.moveTime = 0.1
        self.timeStamp = globalClockDelta.getRealNetworkTime()
        self.sendUpdate('setState', [self.stateIndex, self.angle, self.radius, self.moveTime, self.timeStamp])
        taskMgr.doMethodLater(self.__getWaitAfterMove(), self.__moveTarget, self.taskName('moveTarget'))

    def __pickDestination(self):
        angle = random.random() * math.pi * 2.0
        maxRadius = FishingTargetGlobals.getTargetRadius(self.pond.getArea())
        # Bias toward the center but still allow the full pond radius.  Raising a
        # random value above 1.0 piles more destinations near 0.
        radius = maxRadius * (random.random() ** 1.7)
        return angle, radius

    def __moveTarget(self, task):
        nextAngle, nextRadius = self.__pickDestination()
        dist = self.__polarDistance(self.angle, self.radius, nextAngle, nextRadius)
        maxRadius = max(FishingTargetGlobals.getTargetRadius(self.pond.getArea()), 1.0)
        normalizedDist = min(dist / (maxRadius * 2.0), 1.0)
        baseMoveTime = self.MIN_MOVE_TIME + (self.MAX_MOVE_TIME - self.MIN_MOVE_TIME) * normalizedDist
        speedFactor = random.uniform(self.MOVE_TIME_RANDOM_FACTOR_MIN, self.MOVE_TIME_RANDOM_FACTOR_MAX)
        moveTime = baseMoveTime / speedFactor
        moveTime = max(self.MIN_MOVE_TIME, min(moveTime, self.MAX_MOVE_TIME))
        self.setState(FishingTargetGlobals.MOVING, nextAngle, nextRadius, moveTime, globalClockDelta.getRealNetworkTime())
        taskMgr.doMethodLater(moveTime + self.__getWaitAfterMove(), self.__moveTarget, self.taskName('moveTarget'))
        return Task.done

    def __getWaitAfterMove(self):
        waitAfterMove = random.uniform(self.WAIT_AFTER_MOVE_MIN, self.WAIT_AFTER_MOVE_MAX)
        eventManager = getattr(self.air, 'fishingEventManager', None)
        if eventManager and self.pond:
            return waitAfterMove * eventManager.getTargetWaitScale(self.pond.getArea())
        return waitAfterMove

    def __polarDistance(self, angleA, radiusA, angleB, radiusB):
        ax = radiusA * math.cos(angleA)
        ay = radiusA * math.sin(angleA)
        bx = radiusB * math.cos(angleB)
        by = radiusB * math.sin(angleB)
        return math.sqrt((bx - ax) * (bx - ax) + (by - ay) * (by - ay))
