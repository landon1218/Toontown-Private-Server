from direct.directnotify import DirectNotifyGlobal
from direct.distributed import DistributedSmoothNodeAI
from toontown.catalog import CatalogItem
from toontown.estate import HouseGlobals


class DistributedFurnitureItemAI(DistributedSmoothNodeAI.DistributedSmoothNodeAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFurnitureItemAI')

    def __init__(self, air, furnitureMgr=None, item=None, posHpr=None):
        DistributedSmoothNodeAI.DistributedSmoothNodeAI.__init__(self, air)
        self.furnitureMgr = furnitureMgr
        self.item = item
        self.posHpr = list(posHpr or (0, 0, 0, 0, 0, 0))
        self.mode = [HouseGlobals.FURNITURE_MODE_OFF, 0]

    def generateWithRequired(self, zoneId):
        DistributedSmoothNodeAI.DistributedSmoothNodeAI.generateWithRequired(self, zoneId)
        self.sendUpdate('setPosHpr', self.posHpr)

    def getItem(self):
        mgrId = self.furnitureMgr.doId if self.furnitureMgr else 0
        blob = self.item.getBlob(store=CatalogItem.Customization) if self.item else bytes()
        return [mgrId, blob]

    def setItem(self, furnitureMgrId, blob):
        self.sendUpdate('setItem', [furnitureMgrId, blob])

    def getMode(self):
        return self.mode

    def setMode(self, mode, avId):
        self.mode = [mode, avId]
        self.sendUpdate('setMode', self.mode)

    def requestPosHpr(self, final, x, y, z, h, p, r, timestamp):
        avId = self.air.getAvatarIdFromSender()
        if self.furnitureMgr and not self.furnitureMgr.canDirect(avId):
            return
        self.posHpr = [x, y, z, h, p, r]
        self.sendUpdate('setSmPosHpr', [x, y, z, h, p, r, timestamp])
        if final:
            self.setMode(HouseGlobals.FURNITURE_MODE_STOP, avId)
            if self.furnitureMgr:
                self.furnitureMgr.noteInteriorChanged()

    def startMoving(self, avId):
        self.setMode(HouseGlobals.FURNITURE_MODE_START, avId)

    def stopMoving(self, avId):
        self.setMode(HouseGlobals.FURNITURE_MODE_STOP, avId)

    def getPosHpr(self):
        return list(self.posHpr)
