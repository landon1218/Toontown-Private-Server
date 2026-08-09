from direct.directnotify import DirectNotifyGlobal
from direct.task.TaskManagerGlobal import taskMgr
from panda3d.core import ConfigVariableInt
from toontown.estate import DistributedLawnDecorAI
from toontown.estate import GardenGlobals


class DistributedPlantBaseAI(DistributedLawnDecorAI.DistributedLawnDecorAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedPlantBaseAI')

    def __init__(self, air, estate=None, ownerId=0, ownerIndex=0, plot=0, x=0, y=0, z=0, h=0,
                 typeIndex=0, waterLevel=None, growthLevel=None):
        DistributedLawnDecorAI.DistributedLawnDecorAI.__init__(
            self, air, estate, ownerId, ownerIndex, plot, x, y, z, h)
        self.typeIndex = typeIndex
        attrib = GardenGlobals.PlantAttributes.get(typeIndex, {})
        self.waterLevel = attrib.get('maxWaterLevel', 0) if waterLevel is None else waterLevel
        if growthLevel is None:
            thresholds = attrib.get('growthThresholds', (1, 1, 1))
            growthLevel = thresholds[-1]
        self.growthLevel = growthLevel

    def announceGenerate(self):
        DistributedLawnDecorAI.DistributedLawnDecorAI.announceGenerate(self)
        self.__startGrowthTask()

    def delete(self):
        self.__stopGrowthTask()
        DistributedLawnDecorAI.DistributedLawnDecorAI.delete(self)

    def getGrowthPeriod(self):
        # Vanilla behavior: plants advance one growth level per real day
        # (as long as they are watered).  Configurable for testing, e.g.
        # "estate-plant-growth-period 60" in the AI prc file.
        return ConfigVariableInt('estate-plant-growth-period', 24 * 60 * 60).getValue()

    def getMaxGrowthLevel(self):
        attrib = GardenGlobals.PlantAttributes.get(self.typeIndex, {})
        return attrib.get('growthThresholds', (1, 1, 1))[-1]

    def getMinWaterLevel(self):
        attrib = GardenGlobals.PlantAttributes.get(self.typeIndex, {})
        return attrib.get('minWaterLevel', -1)

    def __startGrowthTask(self):
        self.__stopGrowthTask()
        taskMgr.doMethodLater(self.getGrowthPeriod(), self.__growthTick,
                              self.uniqueName('plantGrowthTick'))

    def __stopGrowthTask(self):
        taskMgr.remove(self.uniqueName('plantGrowthTick'))

    def __growthTick(self, task):
        if self.waterLevel > 0 and self.growthLevel < self.getMaxGrowthLevel():
            self.setGrowthLevel(self.growthLevel + 1)
        self.setWaterLevel(max(self.getMinWaterLevel(), self.waterLevel - 1))
        self.handleGrowthTick()
        task.delayTime = self.getGrowthPeriod()
        return task.again

    def handleGrowthTick(self):
        # Subclasses (e.g. gag trees) can react to the daily tick, for
        # example to wilt when the plant has been left unwatered.
        pass

    def getTypeIndex(self):
        return self.typeIndex

    def setTypeIndex(self, typeIndex):
        self.typeIndex = typeIndex
        self.sendUpdate('setTypeIndex', [typeIndex])

    def getWaterLevel(self):
        return self.waterLevel

    def setWaterLevel(self, waterLevel):
        self.waterLevel = waterLevel
        self.sendUpdate('setWaterLevel', [waterLevel])
        if self.estate and hasattr(self.estate, 'saveGardenObject'):
            self.estate.saveGardenObject(self)

    def getGrowthLevel(self):
        return self.growthLevel

    def setGrowthLevel(self, growthLevel):
        self.growthLevel = growthLevel
        self.sendUpdate('setGrowthLevel', [growthLevel])
        if self.estate and hasattr(self.estate, 'saveGardenObject'):
            self.estate.saveGardenObject(self)

    def waterPlant(self):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.ownerId:
            self.sendUpdateToAvatarId(avId, 'interactionDenied', [avId])
            return
        av = self.air.doId2do.get(avId)
        attrib = GardenGlobals.PlantAttributes.get(self.typeIndex, {})
        maxWater = attrib.get('maxWaterLevel', self.waterLevel)
        power = 1
        if av:
            power = GardenGlobals.getWateringCanPower(av.getWateringCan(), av.getWateringCanSkill())
        self.setWaterLevel(min(maxWater, max(0, self.waterLevel) + power))
        self.handleWatered()
        if av:
            av.b_setWateringCanSkill(av.getWateringCanSkill() + 1)
        self.b_setMovie(GardenGlobals.MOVIE_WATER, avId)

    def handleWatered(self):
        # Subclasses can react to being watered (e.g. trees recover from
        # being wilted).
        pass

    def waterPlantDone(self):
        self.movieDone()

    def removeItem(self):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.ownerId:
            self.sendUpdateToAvatarId(avId, 'interactionDenied', [avId])
            return
        if self.estate:
            self.estate.removeGardenObject(self, avId)
