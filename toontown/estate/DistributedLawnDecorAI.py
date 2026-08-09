from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedNodeAI import DistributedNodeAI
from toontown.estate import GardenGlobals


class DistributedLawnDecorAI(DistributedNodeAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedLawnDecorAI')

    def __init__(self, air, estate=None, ownerId=0, ownerIndex=0, plot=0, x=0, y=0, z=0, h=0):
        DistributedNodeAI.__init__(self, air)
        self.estate = estate
        self.ownerId = ownerId
        self.ownerIndex = ownerIndex
        self.plot = plot
        self.heading = h
        self.position = [x, y, z]
        self.movie = [GardenGlobals.MOVIE_CLEAR, 0]
        self.busyAvId = 0
        self.pendingDelete = 0

    def getPlot(self):
        return self.plot

    def setPlot(self, plot):
        self.plot = plot
        self.sendUpdate('setPlot', [plot])

    def getHeading(self):
        return self.heading

    def setHeading(self, heading):
        self.heading = heading
        self.sendUpdate('setHeading', [heading])

    def getPosition(self):
        return self.position

    def setPosition(self, x, y, z):
        self.position = [x, y, z]
        self.sendUpdate('setPosition', self.position)

    def getOwnerIndex(self):
        return self.ownerIndex

    def setOwnerIndex(self, ownerIndex):
        self.ownerIndex = ownerIndex
        self.sendUpdate('setOwnerIndex', [ownerIndex])

    def getMovie(self):
        return self.movie

    def b_setMovie(self, mode, avId):
        self.movie = [mode, avId]
        self.sendUpdate('setMovie', self.movie)

    def plotEntered(self):
        pass

    def removeItem(self):
        avId = self.air.getAvatarIdFromSender()
        if not self.__ownsPlot(avId):
            self.sendUpdateToAvatarId(avId, 'interactionDenied', [avId])
            return
        if self.estate:
            self.estate.removeGardenObject(self)

    def movieDone(self):
        if self.pendingDelete:
            self.requestDelete()
            return
        self.busyAvId = 0
        self.b_setMovie(GardenGlobals.MOVIE_CLEAR, 0)

    def interactionDenied(self, avId):
        self.sendUpdate('interactionDenied', [avId])

    def __ownsPlot(self, avId):
        return avId == self.ownerId
