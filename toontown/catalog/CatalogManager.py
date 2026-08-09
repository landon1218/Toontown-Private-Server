from direct.distributed import DistributedObject
from direct.directnotify import DirectNotifyGlobal
from direct.showbase.MessengerGlobal import messenger
import time

class CatalogManager(DistributedObject.DistributedObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('CatalogManager')
    neverDisable = 1

    def __init__(self, cr):
        DistributedObject.DistributedObject.__init__(self, cr)

    def generate(self):
        if base.cr.catalogManager != None:
            base.cr.catalogManager.delete()
        base.cr.catalogManager = self
        DistributedObject.DistributedObject.generate(self)
        self.requestCatalogIfNeeded()
        return

    def disable(self):
        base.cr.catalogManager = None
        DistributedObject.DistributedObject.disable(self)
        return

    def delete(self):
        base.cr.catalogManager = None
        DistributedObject.DistributedObject.delete(self)
        return

    def d_startCatalog(self):
        self.sendUpdate('startCatalog', [])

    def requestCatalogIfNeeded(self):
        avatar = getattr(base, 'localAvatar', None)
        if not avatar or not hasattr(avatar, 'catalogScheduleNextTime'):
            return
        currentWeek = int(getattr(avatar, 'catalogScheduleCurrentWeek', 0) or 0)
        nextTime = int(getattr(avatar, 'catalogScheduleNextTime', 0) or 0)
        progressVersion = int(getattr(avatar, 'catalogProgressVersion', 0) or 0)
        weeklyCatalog = getattr(avatar, 'weeklyCatalog', [])
        serverTime = time.time()
        if hasattr(self.cr, 'getServerDelta'):
            serverTime += self.cr.getServerDelta()
        if progressVersion <= 0 or currentWeek <= 0 or len(weeklyCatalog) == 0 or (
                nextTime > 0 and nextTime * 60 <= serverTime):
            self.d_startCatalog()

    def d_equipHouse(self, houseType):
        self.sendUpdate('equipHouse', [houseType])

    def equipHouseResponse(self, success, houseType):
        messenger.send('houseEquipResponse', [success, houseType])
