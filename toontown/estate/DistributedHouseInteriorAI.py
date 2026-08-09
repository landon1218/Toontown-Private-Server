from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI


class DistributedHouseInteriorAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedHouseInteriorAI')

    def __init__(self, air, houseId=0, houseIndex=0, wallpaper=None, windows=None):
        DistributedObjectAI.__init__(self, air)
        self.houseId = houseId
        self.houseIndex = houseIndex
        self.wallpaper = wallpaper or []
        self.windows = windows or []

    def getHouseId(self):
        return self.houseId

    def setHouseId(self, houseId):
        self.houseId = houseId
        self.sendUpdate('setHouseId', [houseId])

    def getHouseIndex(self):
        return self.houseIndex

    def setHouseIndex(self, houseIndex):
        self.houseIndex = houseIndex
        self.sendUpdate('setHouseIndex', [houseIndex])

    def getWallpaper(self):
        return self.wallpaper

    def setWallpaper(self, wallpaper):
        self.wallpaper = wallpaper
        self.sendUpdate('setWallpaper', [wallpaper])

    def getWindows(self):
        return self.windows

    def setWindows(self, windows):
        self.windows = windows
        self.sendUpdate('setWindows', [windows])
