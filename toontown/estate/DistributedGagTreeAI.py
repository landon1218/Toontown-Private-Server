from direct.directnotify import DirectNotifyGlobal
from toontown.estate import DistributedPlantBaseAI
from toontown.estate import GardenGlobals


class DistributedGagTreeAI(DistributedPlantBaseAI.DistributedPlantBaseAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedGagTreeAI')

    def __init__(self, air, estate=None, ownerId=0, ownerIndex=0, plot=0, x=0, y=0, z=0, h=0,
                 typeIndex=0, waterLevel=None, growthLevel=None, wilted=0):
        DistributedPlantBaseAI.DistributedPlantBaseAI.__init__(
            self, air, estate, ownerId, ownerIndex, plot, x, y, z, h, typeIndex, waterLevel, growthLevel)
        self.wilted = wilted

    def getWilted(self):
        return self.wilted

    def setWilted(self, wilted):
        self.wilted = wilted
        self.sendUpdate('setWilted', [wilted])
        if self.estate and hasattr(self.estate, 'saveGardenObject'):
            self.estate.saveGardenObject(self)

    def isFruiting(self):
        attrib = GardenGlobals.PlantAttributes.get(self.typeIndex, {})
        thresholds = attrib.get('growthThresholds', (1, 1, 1))
        return self.growthLevel >= thresholds[-1]

    def handleGrowthTick(self):
        # Trees wilt if they run completely out of water.
        if self.waterLevel < 0 and not self.wilted:
            self.setWilted(1)

    def handleWatered(self):
        if self.wilted and self.waterLevel >= 0:
            self.setWilted(0)

    def requestHarvest(self):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.ownerId:
            self.sendUpdateToAvatarId(avId, 'interactionDenied', [avId])
            return
        if self.wilted or not self.isFruiting():
            self.sendUpdateToAvatarId(avId, 'interactionDenied', [avId])
            return
        av = self.air.doId2do.get(avId)
        if av:
            attrib = GardenGlobals.PlantAttributes.get(self.typeIndex, {})
            maxFruit = attrib.get('maxFruit', 9)
            track, level = GardenGlobals.getTreeTrackAndLevel(self.typeIndex)
            inventory = getattr(av, 'inventory', None)
            if inventory:
                harvested = 0
                for unused in range(maxFruit):
                    if not inventory.addItem(track, level):
                        break
                    harvested += 1
                if harvested:
                    av.d_setInventory(inventory.makeNetString())
        # Drop just below the fruiting threshold so the fruit regrows on the
        # next growth tick (vanilla trees regrow their gags the next day).
        attrib = GardenGlobals.PlantAttributes.get(self.typeIndex, {})
        thresholds = attrib.get('growthThresholds', (1, 1, 1))
        self.setGrowthLevel(max(0, thresholds[-1] - 1))
        self.b_setMovie(GardenGlobals.MOVIE_HARVEST, avId)
