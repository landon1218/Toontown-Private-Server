from direct.directnotify import DirectNotifyGlobal
from toontown.estate import DistributedLawnDecorAI
from toontown.estate import GardenGlobals


class DistributedGardenPlotAI(DistributedLawnDecorAI.DistributedLawnDecorAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedGardenPlotAI')

    def plantFlower(self, species, variety):
        avId = self.air.getAvatarIdFromSender()
        if not self.__canPlant(avId, GardenGlobals.FLOWER_TYPE):
            return
        self.b_setMovie(GardenGlobals.MOVIE_PLANT, avId)
        if self.estate:
            self.estate.replaceGardenPlotWithFlower(self, int(species), int(variety), avId)

    def plantGagTree(self, track, level):
        avId = self.air.getAvatarIdFromSender()
        if not self.__canPlant(avId, GardenGlobals.GAG_TREE_TYPE):
            return
        self.b_setMovie(GardenGlobals.MOVIE_PLANT, avId)
        if self.estate:
            typeIndex = GardenGlobals.getTreeTypeIndex(int(track), int(level))
            self.estate.replaceGardenPlotWithGagTree(self, typeIndex, avId)

    def plantStatuary(self, species):
        self.__rejectPlant()

    def plantToonStatuary(self, species, dnaCode):
        self.__rejectPlant()

    def plantNothing(self, burntBeans):
        avId = self.air.getAvatarIdFromSender()
        av = self.air.doId2do.get(avId)
        if av and burntBeans:
            av.takeMoney(int(burntBeans), bUseBank=False)
        self.b_setMovie(GardenGlobals.MOVIE_PLANT_REJECTED, avId)

    def __canPlant(self, avId, expectedType):
        if avId != self.ownerId:
            self.sendUpdateToAvatarId(avId, 'interactionDenied', [avId])
            return 0
        if GardenGlobals.whatCanBePlanted(self.ownerIndex, self.plot) != expectedType:
            self.__rejectPlant()
            return 0
        if self.estate and self.estate.hasGardenObject(self.ownerIndex, self.plot):
            self.__rejectPlant()
            return 0
        return 1

    def __rejectPlant(self):
        avId = self.air.getAvatarIdFromSender()
        self.b_setMovie(GardenGlobals.MOVIE_PLANT_REJECTED, avId)
