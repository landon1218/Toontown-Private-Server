from direct.directnotify import DirectNotifyGlobal
from toontown.estate import DistributedPlantBaseAI


class DistributedFlowerAI(DistributedPlantBaseAI.DistributedPlantBaseAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFlowerAI')

    def __init__(self, air, estate=None, ownerId=0, ownerIndex=0, plot=0, x=0, y=0, z=0, h=0,
                 typeIndex=49, variety=0, waterLevel=None, growthLevel=None):
        DistributedPlantBaseAI.DistributedPlantBaseAI.__init__(
            self, air, estate, ownerId, ownerIndex, plot, x, y, z, h, typeIndex, waterLevel, growthLevel)
        self.variety = variety

    def getVariety(self):
        return self.variety

    def setVariety(self, variety):
        self.variety = variety
        self.sendUpdate('setVariety', [variety])
