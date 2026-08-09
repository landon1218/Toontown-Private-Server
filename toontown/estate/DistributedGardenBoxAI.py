from direct.directnotify import DirectNotifyGlobal
from toontown.estate import DistributedLawnDecorAI


class DistributedGardenBoxAI(DistributedLawnDecorAI.DistributedLawnDecorAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedGardenBoxAI')

    def __init__(self, air, estate=None, ownerId=0, ownerIndex=0, plot=0, x=0, y=0, z=0, h=0, typeIndex=0):
        DistributedLawnDecorAI.DistributedLawnDecorAI.__init__(
            self, air, estate, ownerId, ownerIndex, plot, x, y, z, h)
        self.typeIndex = typeIndex

    def getTypeIndex(self):
        return self.typeIndex

    def setTypeIndex(self, typeIndex):
        self.typeIndex = typeIndex
        self.sendUpdate('setTypeIndex', [typeIndex])
