"""AI side for the playground glove shop and teleporter services.

Rosie Hopscotch intentionally reuses the glove shop's established distributed
protocol.  The three requestGloveColor bytes carry a 24-bit destination zone
when the NPC id belongs to Rosie; Mitts' behavior remains unchanged.
"""

from otp.ai.AIBaseGlobal import *
from panda3d.core import *
from .DistributedNPCToonBaseAI import *
from . import ToonDNA
from . import GloveShopGlobals
from . import TeleporterGlobals
from direct.task.Task import Task


class DistributedNPCGloveShopAI(DistributedNPCToonBaseAI):

    freeGloves = simbase.config.GetBool('free-gloves', 0)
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

    def b_setSpot(self, x, y, z, h):
        """Update the authoritative spot and move every connected client."""
        self.setSpot(x, y, z, h)
        self.sendUpdate('setSpot', [x, y, z, h])

    def __isTeleporter(self):
        return TeleporterGlobals.isTeleporterNpcId(self.npcId)

    def delete(self):
        taskMgr.remove(self.uniqueName('clearMovie'))
        self.ignoreAll()
        self.customerId = None
        DistributedNPCToonBaseAI.delete(self)
        return

    def getCost(self, zoneId = None):
        if self.__isTeleporter():
            if self.freeTeleports:
                return 0
            return TeleporterGlobals.getCost(zoneId)
        return 0 if self.freeGloves else GloveShopGlobals.GLOVE_COLOR_COST

    def avatarEnter(self):
        avId = self.air.getAvatarIdFromSender()
        if avId not in self.air.doId2do:
            self.notify.warning('Avatar: %s not found' % avId)
            return
        if self.isBusy():
            self.freeAvatar(avId)
            return

        av = self.air.doId2do[avId]
        self.busy = avId
        self.customerId = avId
        self.acceptOnce(self.air.getAvatarExitEvent(avId),
                        self.__handleUnexpectedExit,
                        extraArgs=[avId])

        # Mitts can reject immediately because his price is fixed.  Rosie must
        # wait for a destination because each trip has a different price.
        if not self.__isTeleporter():
            cost = self.getCost()
            if av.getTotalMoney() < cost:
                self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_NO_MONEY,
                                             self.npcId,
                                             avId,
                                             ClockDelta.globalClockDelta.getRealNetworkTime()])
                self.sendClearMovie(None)
                return

        self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_START,
                                     self.npcId,
                                     avId,
                                     ClockDelta.globalClockDelta.getRealNetworkTime()])
        countdown = (TeleporterGlobals.TELEPORTER_COUNTDOWN_TIME
                     if self.__isTeleporter()
                     else GloveShopGlobals.GLOVE_SHOP_COUNTDOWN_TIME)
        taskMgr.doMethodLater(countdown,
                              self.sendTimeoutMovie,
                              self.uniqueName('clearMovie'))
        DistributedNPCToonBaseAI.avatarEnter(self)

    def rejectAvatar(self, avId):
        self.notify.warning('rejectAvatar: should not be called by a playground service NPC!')

    def sendTimeoutMovie(self, task):
        self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_TIMEOUT,
                                     self.npcId,
                                     self.busy,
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
                                     ClockDelta.globalClockDelta.getRealNetworkTime()])
        return Task.done

    def cancelGloveColor(self):
        """Cancel either the glove picker or Rosie's teleport picker."""
        avId = self.air.getAvatarIdFromSender()
        if avId != self.customerId:
            return
        taskMgr.remove(self.uniqueName('clearMovie'))
        self.sendClearMovie(None)

    def requestGloveColor(self, r, g, b):
        """Handle a glove color or a byte-packed teleporter destination."""
        avId = self.air.getAvatarIdFromSender()
        if avId != self.customerId:
            if self.customerId:
                self.air.writeServerEvent(
                    'suspicious',
                    avId,
                    'DistributedNPCGloveShopAI.requestGloveColor customer is %s' % self.customerId)
                self.notify.warning('customerId: %s, but got request from: %s' %
                                    (self.customerId, avId))
            return

        av = self.air.doId2do.get(avId)
        if av is None:
            self.notify.warning('no av for avId: %d' % avId)
            self.__clearAfterFailure()
            return

        if self.__isTeleporter():
            zoneId = TeleporterGlobals.decodeDestination(r, g, b)
            self.__requestDestination(avId, av, zoneId)
            return

        color = ToonDNA.bytesToColor((r, g, b))
        # Gloves accept any color, but run it through the same gate the rest of
        # the DNA uses so this stays correct if that policy ever changes.
        if not ToonDNA.isValidCustomColor(ToonDNA.CUSTOM_GLOVE,
                                          color[0], color[1], color[2]):
            self.air.writeServerEvent(
                'suspicious',
                avId,
                'DistributedNPCGloveShopAI.requestGloveColor illegal color %s' % ((r, g, b),))
            self.__clearAfterFailure()
            return

        cost = self.getCost()
        if not av.takeMoney(cost):
            self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_NO_MONEY,
                                         self.npcId,
                                         avId,
                                         ClockDelta.globalClockDelta.getRealNetworkTime()])
            self.__clearAfterFailure()
            return

        dna = ToonDNA.ToonDNA()
        dna.makeFromNetString(av.getDNAString())
        dna.setCustomColor(ToonDNA.CUSTOM_GLOVE, color)
        av.b_setDNAString(dna.makeNetString())
        self.air.writeServerEvent('boughtGloveColor', avId,
                                  '%s|%s|%s' % (self.doId, cost, (r, g, b)))
        taskMgr.remove(self.uniqueName('clearMovie'))
        self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_COMPLETE,
                                     self.npcId,
                                     avId,
                                     ClockDelta.globalClockDelta.getRealNetworkTime()])
        self.sendClearMovie(None)

    def __requestDestination(self, avId, av, zoneId):
        if not TeleporterGlobals.isDestination(zoneId):
            self.air.writeServerEvent(
                'suspicious',
                avId,
                'teleporter requested unknown zone %s' % zoneId)
            self.__clearAfterFailure()
            return

        if not TeleporterGlobals.hasVisited(zoneId, av.getHoodsVisited()):
            self.air.writeServerEvent(
                'suspicious',
                avId,
                'teleporter requested unvisited zone %s' % zoneId)
            self.sendUpdate('setMovie', [TeleporterGlobals.TELEPORT_MOVIE_NOT_VISITED,
                                         self.npcId,
                                         avId,
                                         ClockDelta.globalClockDelta.getRealNetworkTime()])
            self.__clearAfterFailure()
            return

        cost = self.getCost(zoneId)
        if cost is None:
            self.__clearAfterFailure()
            return
        if not av.takeMoney(cost):
            self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_NO_MONEY,
                                         self.npcId,
                                         avId,
                                         ClockDelta.globalClockDelta.getRealNetworkTime()])
            self.__clearAfterFailure()
            return

        self.air.writeServerEvent('boughtTeleport', avId,
                                  '%s|%s|%s' % (self.doId, cost, zoneId))
        taskMgr.remove(self.uniqueName('clearMovie'))
        # The client remembers the selected zone, so the normal four-field
        # movie is enough to acknowledge approval.
        self.sendUpdate('setMovie', [NPCToons.PURCHASE_MOVIE_COMPLETE,
                                     self.npcId,
                                     avId,
                                     ClockDelta.globalClockDelta.getRealNetworkTime()])
        self.sendClearMovie(None)

    def __clearAfterFailure(self):
        taskMgr.remove(self.uniqueName('clearMovie'))
        self.sendClearMovie(None)

    def __handleUnexpectedExit(self, avId):
        self.notify.warning('avatar:' + str(avId) + ' has exited unexpectedly')
        if self.busy == avId:
            taskMgr.remove(self.uniqueName('clearMovie'))
            self.sendClearMovie(None)
        else:
            self.notify.warning('not busy with avId: %s, busy: %s ' % (avId, self.busy))
