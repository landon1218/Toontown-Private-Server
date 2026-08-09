"""Server half of Rosie Hopscotch's teleport service.

The client picks a destination and sends the zone id; this object is what
decides whether the Toon has actually been there and whether they can pay.  On
success it charges the fee and echoes the zone back in setMovie, and the client
runs the ordinary teleport-out movie into Place.requestTeleport.  The AI never
moves the Toon itself -- the zone change goes through the same interest/loader
path the Shticker Book map uses, so nothing here needs to know about loaders.
"""

from otp.ai.AIBaseGlobal import *
from panda3d.core import *
from .DistributedNPCToonBaseAI import *
from . import TeleporterGlobals
from direct.task.Task import Task


class DistributedNPCTeleporterAI(DistributedNPCToonBaseAI):

    freeTeleports = simbase.config.GetBool('free-teleports', 0)

    def __init__(self, air, npcId):
        DistributedNPCToonBaseAI.__init__(self, air, npcId)
        self.givesQuests = 0
        self.customerId = None
        self.spot = (0.0, 0.0, 0.0, 0.0)
        return

    def getSpot(self):
        return self.spot

    def setSpot(self, x, y, z, h):
        self.spot = (x, y, z, h)

    def delete(self):
        taskMgr.remove(self.uniqueName('clearMovie'))
        self.ignoreAll()
        self.customerId = None
        DistributedNPCToonBaseAI.delete(self)
        return

    def getCost(self, zoneId):
        if self.freeTeleports:
            return 0
        return TeleporterGlobals.getCost(zoneId)

    def avatarEnter(self):
        avId = self.air.getAvatarIdFromSender()
        if avId not in self.air.doId2do:
            self.notify.warning('Avatar: %s not found' % avId)
            return
        if self.isBusy():
            self.freeAvatar(avId)
            return
        self.busy = avId
        self.customerId = avId
        self.acceptOnce(self.air.getAvatarExitEvent(avId), self.__handleUnexpectedExit, extraArgs=[avId])
        self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_START,
                                     self.npcId,
                                     avId,
                                     0,
                                     ClockDelta.globalClockDelta.getRealNetworkTime()])
        taskMgr.doMethodLater(TeleporterGlobals.TELEPORTER_COUNTDOWN_TIME,
                              self.sendTimeoutMovie,
                              self.uniqueName('clearMovie'))
        DistributedNPCToonBaseAI.avatarEnter(self)

    def rejectAvatar(self, avId):
        self.notify.warning('rejectAvatar: should not be called by the teleporter!')

    def sendTimeoutMovie(self, task):
        self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_TIMEOUT,
                                     self.npcId,
                                     self.busy,
                                     0,
                                     ClockDelta.globalClockDelta.getRealNetworkTime()])
        self.sendClearMovie(None)
        return Task.done

    def sendClearMovie(self, task):
        if self.busy:
            self.ignore(self.air.getAvatarExitEvent(self.busy))
        self.customerId = None
        self.busy = 0
        self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_CLEAR,
                                     self.npcId,
                                     0,
                                     0,
                                     ClockDelta.globalClockDelta.getRealNetworkTime()])
        return Task.done

    def cancelTeleport(self):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.customerId:
            return
        taskMgr.remove(self.uniqueName('clearMovie'))
        self.sendClearMovie(None)

    def requestDestination(self, zoneId):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.customerId:
            if self.customerId:
                self.air.writeServerEvent('suspicious', avId, 'DistributedNPCTeleporterAI.requestDestination customer is %s' % self.customerId)
                self.notify.warning('customerId: %s, but got requestDestination from: %s' % (self.customerId, avId))
            return
        av = self.air.doId2do.get(avId)
        if av is None:
            self.notify.warning('no av for avId: %d' % avId)
            return
        if not TeleporterGlobals.isDestination(zoneId):
            # The picker only ever offers zones from the table, so a zone that
            # isn't in it came from a hand-built field update.
            self.air.writeServerEvent('suspicious', avId, 'DistributedNPCTeleporterAI.requestDestination unknown zone %s' % zoneId)
            self.sendClearMovie(None)
            return
        if not TeleporterGlobals.hasVisited(zoneId, av.getHoodsVisited()):
            # The client greys these out, so reaching here means the picker was
            # bypassed.  Tell them why nothing happened rather than dropping it.
            self.air.writeServerEvent('suspicious', avId, 'DistributedNPCTeleporterAI.requestDestination unvisited zone %s' % zoneId)
            self.sendUpdate('setMovie', [TeleporterGlobals.TELEPORT_MOVIE_NOT_VISITED,
                                         self.npcId,
                                         avId,
                                         zoneId,
                                         ClockDelta.globalClockDelta.getRealNetworkTime()])
            taskMgr.remove(self.uniqueName('clearMovie'))
            self.sendClearMovie(None)
            return
        cost = self.getCost(zoneId)
        if not av.takeMoney(cost):
            # They could afford it when the picker opened but not any more.
            self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_NO_MONEY,
                                         self.npcId,
                                         avId,
                                         zoneId,
                                         ClockDelta.globalClockDelta.getRealNetworkTime()])
            taskMgr.remove(self.uniqueName('clearMovie'))
            self.sendClearMovie(None)
            return
        self.air.writeServerEvent('boughtTeleport', avId, '%s|%s|%s' % (self.doId, cost, zoneId))
        taskMgr.remove(self.uniqueName('clearMovie'))
        self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_COMPLETE,
                                     self.npcId,
                                     avId,
                                     zoneId,
                                     ClockDelta.globalClockDelta.getRealNetworkTime()])
        self.sendClearMovie(None)

    def __handleUnexpectedExit(self, avId):
        self.notify.warning('avatar:' + str(avId) + ' has exited unexpectedly')
        # Nothing to roll back: the fee is only taken once the teleport has
        # already been approved.
        if self.busy == avId:
            taskMgr.remove(self.uniqueName('clearMovie'))
            self.sendClearMovie(None)
        else:
            self.notify.warning('not busy with avId: %s, busy: %s ' % (avId, self.busy))
