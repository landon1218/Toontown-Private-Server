from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from toontown.estate import HouseGlobals


class DistributedHouseAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedHouseAI')

    def __init__(self, air, avatarId=0, name='', housePos=0, houseType=None, color=None, favoriteNum=0, gardenPos=None):
        DistributedObjectAI.__init__(self, air)
        self.avatarId = avatarId
        self.avId = avatarId
        self.name = name
        self.housePos = housePos
        self.houseType = HouseGlobals.HOUSE_DEFAULT if houseType is None else houseType
        self.color = housePos if color is None else color
        self.favoriteNum = favoriteNum
        # toon.dc marks setGardenPos as a required field.  The generated
        # estate currently builds one house, so keep the garden index aligned
        # with the house slot unless a caller explicitly overrides it.
        self.gardenPos = housePos if gardenPos is None else gardenPos
        self.atticItems = []
        self.interiorItems = []
        self.atticWallpaper = []
        self.interiorWallpaper = []
        self.atticWindows = []
        self.interiorWindows = []
        self.deletedItems = []
        self.cannonEnabled = 0
        self.mailbox = None
        self.furnitureManager = None

    def addAtticItem(self, item):
        # Catalog deliveries (banks, closets, furniture) arrive here via
        # CatalogItem.recordPurchase -> getHouseInfo.
        if self.furnitureManager:
            self.furnitureManager.addAtticItem(item)
        else:
            self.atticItems.append(item)

    def getHousePos(self):
        return self.housePos

    def setHousePos(self, housePos):
        self.housePos = housePos
        self.sendUpdate('setHousePos', [housePos])

    def getGardenPos(self):
        return self.gardenPos

    def setGardenPos(self, gardenPos):
        self.gardenPos = gardenPos
        self.sendUpdate('setGardenPos', [gardenPos])

    def getHouseType(self):
        return self.houseType

    def b_setHouseType(self, houseType):
        self.setHouseType(houseType)
        self.d_setHouseType(houseType)

    def d_setHouseType(self, houseType):
        self.sendUpdate('setHouseType', [houseType])

    def setHouseType(self, houseType):
        self.houseType = houseType

    def getFavoriteNum(self):
        return self.favoriteNum

    def setFavoriteNum(self, favoriteNum):
        self.favoriteNum = favoriteNum
        self.sendUpdate('setFavoriteNum', [favoriteNum])

    def getAvId(self):
        return self.avId

    def setAvId(self, avId):
        self.avId = avId
        self.sendUpdate('setAvId', [avId])

    def getAvatarId(self):
        return self.avatarId

    def setAvatarId(self, avatarId):
        self.avatarId = avatarId
        self.sendUpdate('setAvatarId', [avatarId])

    def getName(self):
        return self.name

    def setName(self, name):
        self.name = name
        self.sendUpdate('setName', [name])

    def getColor(self):
        return self.color

    def setColor(self, color):
        self.color = color
        self.sendUpdate('setColor', [color])

    def getAtticItems(self):
        return self.atticItems

    def setAtticItems(self, atticItems):
        self.atticItems = atticItems

    def getInteriorItems(self):
        return self.interiorItems

    def setInteriorItems(self, interiorItems):
        self.interiorItems = interiorItems

    def getAtticWallpaper(self):
        return self.atticWallpaper

    def setAtticWallpaper(self, atticWallpaper):
        self.atticWallpaper = atticWallpaper

    def getInteriorWallpaper(self):
        return self.interiorWallpaper

    def setInteriorWallpaper(self, interiorWallpaper):
        self.interiorWallpaper = interiorWallpaper

    def getAtticWindows(self):
        return self.atticWindows

    def setAtticWindows(self, atticWindows):
        self.atticWindows = atticWindows

    def getInteriorWindows(self):
        return self.interiorWindows

    def setInteriorWindows(self, interiorWindows):
        self.interiorWindows = interiorWindows

    def getDeletedItems(self):
        return self.deletedItems

    def setDeletedItems(self, deletedItems):
        self.deletedItems = deletedItems

    def getCannonEnabled(self):
        return self.cannonEnabled

    def setCannonEnabled(self, cannonEnabled):
        self.cannonEnabled = cannonEnabled
        self.sendUpdate('setCannonEnabled', [cannonEnabled])

    def setHouseReady(self):
        self.sendUpdate('setHouseReady', [])
