from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from toontown.estate import GardenGlobals
from toontown.estate import HouseGlobals
from panda3d.core import ConfigVariableString, ConfigVariableInt
import json
import os
import pickle
import time


class DistributedEstateAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedEstateAI')

    def __init__(self, air, estateType=0, houseTypes=None, housePositions=None, ownerId=0):
        DistributedObjectAI.__init__(self, air)
        self.estateType = estateType
        self.houseTypes = houseTypes or []
        self.housePositions = housePositions or []

        # These fields are marked required in toon.dc.  Astron/Panda formats
        # required fields during generate, so the AI object must expose getters
        # for them before generateWithRequired() is called.
        self.dawnTime = int(time.time() % HouseGlobals.DAY_NIGHT_PERIOD)
        self.lastEpochTimeStamp = int(time.time())
        ownerId = int(ownerId or 0)
        self.ownerId = ownerId
        self.idList = [ownerId] if ownerId else []
        self.slotToonIds = [0] * 6
        self.slotItems = [[] for _ in range(6)]
        if ownerId:
            self.slotToonIds[0] = ownerId
        self.clouds = 0
        self.treasureIds = []
        self.decorData = []
        self.gardenPlots = {}
        self.gardenObjects = {}
        self.rentalTimeStamp = 0
        self.rentalType = 0

    def getEstateType(self):
        return self.estateType

    def setEstateType(self, estateType):
        self.estateType = estateType
        self.sendUpdate('setEstateType', [estateType])

    def getHouseInfo(self):
        return pickle.dumps((self.houseTypes, self.housePositions), 1)

    def setHouseInfo(self, houseTypes, housePositions):
        self.houseTypes = houseTypes
        self.housePositions = housePositions
        self.sendUpdate('setHouseInfo', [self.getHouseInfo()])

    def getDawnTime(self):
        return self.dawnTime

    def setDawnTime(self, dawnTime):
        self.dawnTime = int(dawnTime)
        self.sendUpdate('setDawnTime', [self.dawnTime])

    def requestServerTime(self):
        serverTime = int(time.time() % HouseGlobals.DAY_NIGHT_PERIOD)
        self.sendUpdateToAvatarId(self.air.getAvatarIdFromSender(), 'setServerTime', [serverTime])

    def getDecorData(self):
        return self.decorData

    def setDecorData(self, decorData):
        self.decorData = list(decorData)
        self.sendUpdate('setDecorData', [self.decorData])

    def getLastEpochTimeStamp(self):
        return self.lastEpochTimeStamp

    def setLastEpochTimeStamp(self, timestamp):
        self.lastEpochTimeStamp = int(timestamp)
        self.sendUpdate('setLastEpochTimeStamp', [self.lastEpochTimeStamp])

    def getRentalTimeStamp(self):
        return self.rentalTimeStamp

    def setRentalTimeStamp(self, timestamp):
        self.rentalTimeStamp = int(timestamp)
        self.sendUpdate('setRentalTimeStamp', [self.rentalTimeStamp])

    def getRentalType(self):
        return self.rentalType

    def setRentalType(self, rentalType):
        self.rentalType = int(rentalType)
        self.sendUpdate('setRentalType', [self.rentalType])

    def rentItem(self, rentalType, duration):
        self.rentalType = int(rentalType)
        # CatalogRentalItem stores duration in minutes.  Keep the generated
        # field as an absolute epoch timestamp so clients can compare it
        # without needing extra server state.
        self.rentalTimeStamp = int(time.time() + int(duration) * 60)
        self.sendUpdate('setRentalType', [self.rentalType])
        self.sendUpdate('setRentalTimeStamp', [self.rentalTimeStamp])

    def getIdList(self):
        return self.idList

    def setIdList(self, idList):
        self.idList = list(idList)
        self.sendUpdate('setIdList', [self.idList])


    def _getSlotToonId(self, slotIndex):
        return int(self.slotToonIds[slotIndex])

    def _setSlotToonId(self, slotIndex, toonId):
        self.slotToonIds[slotIndex] = int(toonId or 0)
        self.sendUpdate('setSlot%sToonId' % slotIndex, [self.slotToonIds[slotIndex]])

    def _getSlotItems(self, slotIndex):
        return self.slotItems[slotIndex]

    def _setSlotItems(self, slotIndex, items):
        self.slotItems[slotIndex] = list(items or [])
        self.sendUpdate('setSlot%sItems' % slotIndex, [self.slotItems[slotIndex]])

    def getTreasureIds(self):
        return getattr(self, 'treasureIds', [])

    def setTreasureIds(self, treasureIds):
        self.treasureIds = list(treasureIds or [])
        self.sendUpdate('setTreasureIds', [self.treasureIds])

    def getClouds(self):
        return self.clouds

    def setClouds(self, clouds):
        self.clouds = int(clouds)
        self.sendUpdate('setClouds', [self.clouds])

    def __getGardenDataPath(self):
        return ConfigVariableString(
            'estate-garden-data-file',
            os.path.join('astron', 'databases', 'estate-gardens.json')).getValue()

    def __loadGardenData(self):
        path = self.__getGardenDataPath()
        if not os.path.exists(path):
            return {'toons': {}}
        try:
            with open(path, 'r') as dataFile:
                data = json.load(dataFile)
        except Exception as e:
            self.notify.warning('Unable to load garden persistence file %s: %s' % (path, e))
            return {'toons': {}}
        if not isinstance(data, dict):
            return {'toons': {}}
        data.setdefault('toons', {})
        return data

    def __saveGardenData(self, data):
        path = self.__getGardenDataPath()
        directory = os.path.dirname(path)
        if directory and not os.path.exists(directory):
            os.makedirs(directory)
        tempPath = path + '.tmp'
        try:
            with open(tempPath, 'w') as dataFile:
                json.dump(data, dataFile, indent=2, sort_keys=True)
            if os.path.exists(path):
                os.remove(path)
            os.rename(tempPath, path)
        except Exception as e:
            self.notify.warning('Unable to save garden persistence file %s: %s' % (path, e))
            try:
                if os.path.exists(tempPath):
                    os.remove(tempPath)
            except Exception:
                pass

    def __getPersistenceOwnerId(self, ownerIndex):
        if 0 <= ownerIndex < len(self.idList) and self.idList[ownerIndex]:
            return int(self.idList[ownerIndex])
        return int(self.ownerId or 0)

    def __getPlantRecord(self, gardenObject):
        record = {
            'plot': int(gardenObject.plot),
            'typeIndex': int(gardenObject.typeIndex),
            'waterLevel': int(gardenObject.waterLevel),
            'growthLevel': int(gardenObject.growthLevel),
            'savedAt': int(time.time())}
        if gardenObject.__class__.__name__ == 'DistributedFlowerAI':
            record['kind'] = 'flower'
            record['variety'] = int(gardenObject.variety)
        elif gardenObject.__class__.__name__ == 'DistributedGagTreeAI':
            record['kind'] = 'gagTree'
            record['wilted'] = int(getattr(gardenObject, 'wilted', 0))
        else:
            return None
        return record

    def saveGardenObject(self, gardenObject):
        record = self.__getPlantRecord(gardenObject)
        ownerId = self.__getPersistenceOwnerId(gardenObject.ownerIndex)
        if not record or not ownerId:
            return
        data = self.__loadGardenData()
        toonData = data.setdefault('toons', {}).setdefault(str(ownerId), {})
        toonData.setdefault('plots', {})[str(gardenObject.plot)] = record
        self.__saveGardenData(data)

    def forgetGardenObject(self, ownerIndex, plot):
        ownerId = self.__getPersistenceOwnerId(ownerIndex)
        if not ownerId:
            return
        data = self.__loadGardenData()
        toonData = data.setdefault('toons', {}).setdefault(str(ownerId), {})
        plots = toonData.setdefault('plots', {})
        plots.pop(str(plot), None)
        self.__saveGardenData(data)

    def __getGrowthPeriod(self):
        return ConfigVariableInt('estate-plant-growth-period', 24 * 60 * 60).getValue()

    def __applyOfflineGrowth(self, record):
        savedAt = int(record.get('savedAt', int(time.time())) or int(time.time()))
        period = max(1, int(self.__getGrowthPeriod()))
        elapsedTicks = max(0, int((int(time.time()) - savedAt) // period))
        if elapsedTicks <= 0:
            return record
        attrib = GardenGlobals.PlantAttributes.get(int(record.get('typeIndex', 0)), {})
        thresholds = attrib.get('growthThresholds', (1, 1, 1))
        maxGrowth = int(thresholds[-1])
        minWater = int(attrib.get('minWaterLevel', -1))
        waterLevel = int(record.get('waterLevel', attrib.get('maxWaterLevel', 0)))
        growthLevel = int(record.get('growthLevel', 0))
        for unused in range(elapsedTicks):
            if waterLevel > 0 and growthLevel < maxGrowth:
                growthLevel += 1
            waterLevel = max(minWater, waterLevel - 1)
        record['waterLevel'] = waterLevel
        record['growthLevel'] = growthLevel
        record['savedAt'] = int(time.time())
        if record.get('kind') == 'gagTree' and waterLevel < 0:
            record['wilted'] = 1
        return record

    def loadPersistedGardenObjects(self, zoneId, objects):
        data = self.__loadGardenData()
        changed = False
        for ownerIndex, ownerId in enumerate(self.idList):
            if not ownerId:
                continue
            toonData = data.setdefault('toons', {}).setdefault(str(ownerId), {})
            plots = toonData.setdefault('plots', {})
            for plotIdString, record in list(plots.items()):
                try:
                    plotId = int(plotIdString)
                except Exception:
                    plots.pop(plotIdString, None)
                    changed = True
                    continue
                plot = self.gardenPlots.get((ownerIndex, plotId))
                if not plot:
                    continue
                if self.hasGardenObject(ownerIndex, plotId):
                    continue
                record = self.__applyOfflineGrowth(record)
                gardenObject = self.__makeGardenObjectFromRecord(plot, record)
                if not gardenObject:
                    plots.pop(plotIdString, None)
                    changed = True
                    continue
                gardenObject.generateWithRequired(zoneId)
                self.gardenObjects[(ownerIndex, plotId)] = gardenObject
                objects.append(gardenObject)
                changed = True
        if changed:
            self.__saveGardenData(data)

    def __makeGardenObjectFromRecord(self, plot, record):
        kind = record.get('kind')
        typeIndex = int(record.get('typeIndex', 0))
        attrib = GardenGlobals.PlantAttributes.get(typeIndex)
        if not attrib:
            return None
        waterLevel = int(record.get('waterLevel', attrib.get('maxWaterLevel', 0)))
        growthLevel = int(record.get('growthLevel', 0))
        if kind == 'flower' and attrib.get('plantType') == GardenGlobals.FLOWER_TYPE:
            from toontown.estate import DistributedFlowerAI
            return DistributedFlowerAI.DistributedFlowerAI(
                self.air,
                self,
                plot.ownerId,
                plot.ownerIndex,
                plot.plot,
                plot.position[0],
                plot.position[1],
                plot.position[2],
                plot.heading,
                typeIndex,
                int(record.get('variety', 0)),
                waterLevel=waterLevel,
                growthLevel=growthLevel)
        if kind == 'gagTree' and attrib.get('plantType') == GardenGlobals.GAG_TREE_TYPE:
            from toontown.estate import DistributedGagTreeAI
            return DistributedGagTreeAI.DistributedGagTreeAI(
                self.air,
                self,
                plot.ownerId,
                plot.ownerIndex,
                plot.plot,
                plot.position[0],
                plot.position[1],
                plot.position[2],
                plot.heading,
                typeIndex,
                waterLevel=waterLevel,
                growthLevel=growthLevel,
                wilted=int(record.get('wilted', 0)))
        return None

    def registerGardenPlot(self, plot):
        self.gardenPlots[(plot.ownerIndex, plot.plot)] = plot

    def hasGardenObject(self, ownerIndex, plot):
        gardenObject = self.gardenObjects.get((ownerIndex, plot))
        return gardenObject is not None and gardenObject.doId in self.air.doId2do

    def replaceGardenPlotWithFlower(self, plot, species, variety, avId):
        if not self.__canPlant(plot, avId, GardenGlobals.FLOWER_TYPE):
            return
        attrib = GardenGlobals.PlantAttributes.get(species)
        beansRequired = GardenGlobals.getNumBeansRequired(species, variety)
        if not attrib or attrib.get('plantType') != GardenGlobals.FLOWER_TYPE or beansRequired < 0:
            plot.b_setMovie(GardenGlobals.MOVIE_PLANT_REJECTED, avId)
            return
        av = self.air.doId2do.get(avId)
        if av and beansRequired and not av.takeMoney(beansRequired, bUseBank=False):
            plot.b_setMovie(GardenGlobals.MOVIE_PLANT_REJECTED, avId)
            return
        from toontown.estate import DistributedFlowerAI
        flower = DistributedFlowerAI.DistributedFlowerAI(
            self.air,
            self,
            plot.ownerId,
            plot.ownerIndex,
            plot.plot,
            plot.position[0],
            plot.position[1],
            plot.position[2],
            plot.heading,
            species,
            variety,
            waterLevel=0,
            growthLevel=0)
        flower.generateWithRequired(plot.zoneId)
        self.gardenObjects[(plot.ownerIndex, plot.plot)] = flower
        self.saveGardenObject(flower)
        flower.b_setMovie(GardenGlobals.MOVIE_FINISHPLANTING, avId)

    def replaceGardenPlotWithGagTree(self, plot, typeIndex, avId):
        if not self.__canPlant(plot, avId, GardenGlobals.GAG_TREE_TYPE):
            return
        attrib = GardenGlobals.PlantAttributes.get(typeIndex)
        if not attrib or attrib.get('plantType') != GardenGlobals.GAG_TREE_TYPE:
            plot.b_setMovie(GardenGlobals.MOVIE_PLANT_REJECTED, avId)
            return
        from toontown.estate import DistributedGagTreeAI
        tree = DistributedGagTreeAI.DistributedGagTreeAI(
            self.air,
            self,
            plot.ownerId,
            plot.ownerIndex,
            plot.plot,
            plot.position[0],
            plot.position[1],
            plot.position[2],
            plot.heading,
            typeIndex,
            waterLevel=0,
            growthLevel=0)
        tree.generateWithRequired(plot.zoneId)
        self.gardenObjects[(plot.ownerIndex, plot.plot)] = tree
        self.saveGardenObject(tree)
        tree.b_setMovie(GardenGlobals.MOVIE_FINISHPLANTING, avId)

    def removeGardenObject(self, gardenObject, avId=None):
        avId = avId or self.air.getAvatarIdFromSender()
        if avId != gardenObject.ownerId:
            gardenObject.sendUpdateToAvatarId(avId, 'interactionDenied', [avId])
            return
        self.gardenObjects.pop((gardenObject.ownerIndex, gardenObject.plot), None)
        self.forgetGardenObject(gardenObject.ownerIndex, gardenObject.plot)
        av = self.air.doId2do.get(avId)
        if av and gardenObject.__class__.__name__ == 'DistributedFlowerAI':
            attrib = GardenGlobals.PlantAttributes.get(gardenObject.typeIndex, {})
            thresholds = attrib.get('growthThresholds', (1, 1, 1))
            if gardenObject.waterLevel >= 0 and gardenObject.growthLevel >= thresholds[-1]:
                av.addFlowerToBasket(gardenObject.typeIndex, gardenObject.variety)
                av.b_setShovelSkill(av.getShovelSkill() + 1)
        gardenObject.pendingDelete = 1
        gardenObject.b_setMovie(GardenGlobals.MOVIE_REMOVE, avId)

    def completeFlowerSale(self, sell):
        avId = self.air.getAvatarIdFromSender()
        av = self.air.doId2do.get(avId)
        if not sell or not av or not getattr(av, 'flowerBasket', None):
            return
        basketFlowers = list(av.flowerBasket.getFlower())
        if not basketFlowers:
            return
        value = av.flowerBasket.getTotalValue()
        oldTrophies = list(getattr(av, 'gardenTrophies', []))
        collectionChanged = 0
        for flower in basketFlowers:
            if av.flowerCollection.collectFlower(flower) != GardenGlobals.COLLECT_NO_UPDATE:
                collectionChanged = 1
        if collectionChanged:
            av.b_setFlowerCollection(*av.flowerCollection.getNetLists())
        newTrophies = self.__calcGardenTrophies(av)
        awardedTrophy = any(trophy not in oldTrophies for trophy in newTrophies)
        if newTrophies != oldTrophies:
            av.b_setGardenTrophies(newTrophies)
            self.__refreshGardenLaffBoost(av)
        if value > 0:
            av.addMoney(value)
        av.b_setFlowerBasket([], [])
        if awardedTrophy:
            self.sendUpdate('awardedTrophy', [avId])
        if hasattr(self.air, 'writeServerEvent'):
            self.air.writeServerEvent('garden-sell', avId, '%s|%s|%s|%s' % (
                len(basketFlowers), value, len(av.flowerCollection), len(newTrophies)))

    def __canPlant(self, plot, avId, expectedType):
        if avId != plot.ownerId:
            plot.sendUpdateToAvatarId(avId, 'interactionDenied', [avId])
            return 0
        if GardenGlobals.whatCanBePlanted(plot.ownerIndex, plot.plot) != expectedType:
            plot.b_setMovie(GardenGlobals.MOVIE_PLANT_REJECTED, avId)
            return 0
        if self.hasGardenObject(plot.ownerIndex, plot.plot):
            plot.b_setMovie(GardenGlobals.MOVIE_PLANT_REJECTED, avId)
            return 0
        return 1

    def __calcGardenTrophies(self, av):
        numFlowers = len(av.flowerCollection)
        numTrophies = min(numFlowers // GardenGlobals.FLOWERS_PER_BONUS, len(GardenGlobals.TrophyDict))
        return list(range(numTrophies))

    def __refreshGardenLaffBoost(self, av):
        from toontown.quest import QuestRewardCounter
        qrc = QuestRewardCounter.QuestRewardCounter()
        oldMaxHp = av.getMaxHp()
        qrc.fixAvatar(av)
        if av.getMaxHp() > oldMaxHp:
            av.toonUp(av.getMaxHp())

def _makeEstateSlotToonIdGetter(slotIndex):
    def getter(self):
        return self._getSlotToonId(slotIndex)
    getter.__name__ = 'getSlot%sToonId' % slotIndex
    return getter


def _makeEstateSlotToonIdSetter(slotIndex):
    def setter(self, toonId):
        self._setSlotToonId(slotIndex, toonId)
    setter.__name__ = 'setSlot%sToonId' % slotIndex
    return setter


def _makeEstateSlotItemsGetter(slotIndex):
    def getter(self):
        return self._getSlotItems(slotIndex)
    getter.__name__ = 'getSlot%sItems' % slotIndex
    return getter


def _makeEstateSlotItemsSetter(slotIndex):
    def setter(self, items):
        self._setSlotItems(slotIndex, items)
    setter.__name__ = 'setSlot%sItems' % slotIndex
    return setter


for _slotIndex in range(6):
    setattr(DistributedEstateAI, 'getSlot%sToonId' % _slotIndex, _makeEstateSlotToonIdGetter(_slotIndex))
    setattr(DistributedEstateAI, 'setSlot%sToonId' % _slotIndex, _makeEstateSlotToonIdSetter(_slotIndex))
    setattr(DistributedEstateAI, 'getSlot%sItems' % _slotIndex, _makeEstateSlotItemsGetter(_slotIndex))
    setattr(DistributedEstateAI, 'setSlot%sItems' % _slotIndex, _makeEstateSlotItemsSetter(_slotIndex))

del _slotIndex
