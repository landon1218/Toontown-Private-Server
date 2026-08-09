from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta
from toontown.catalog import CatalogItem
from toontown.estate import DistributedFurnitureItemAI
from toontown.estate import PhoneGlobals
from toontown.toonbase import ToontownGlobals


class DistributedPhoneAI(DistributedFurnitureItemAI.DistributedFurnitureItemAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedPhoneAI')

    def __init__(self, air, furnitureMgr=None, item=None, posHpr=None):
        DistributedFurnitureItemAI.DistributedFurnitureItemAI.__init__(self, air, furnitureMgr, item, posHpr)
        # Scale of a medium toon; the phone rescales itself (setNewScale) to
        # whichever toon uses it.  1.0 is large-toon size and sits too high.
        self.initialScale = (0.8, 0.8, 0.8)
        self.busyAvId = 0

    def getInitialScale(self):
        return self.initialScale

    def setInitialScale(self, sx, sy, sz):
        self.initialScale = (sx, sy, sz)
        self.sendUpdate('setInitialScale', [sx, sy, sz])

    def setNewScale(self, sx, sy, sz):
        self.initialScale = (sx, sy, sz)

    def avatarEnter(self):
        avId = self.air.getAvatarIdFromSender()
        if self.busyAvId:
            self.sendUpdateToAvatarId(avId, 'freeAvatar', [])
            return
        self.busyAvId = avId
        self.acceptOnce(self.air.getAvatarExitEvent(avId), self.__handleUnexpectedExit, extraArgs=[avId])
        av = self.air.doId2do.get(avId)
        numItems = self.__getNumCatalogItems(av)
        self.sendUpdateToAvatarId(avId, 'setLimits', [numItems])
        if numItems:
            self.__sendMovie(PhoneGlobals.PHONE_MOVIE_PICKUP, avId)
        else:
            self.__sendMovie(PhoneGlobals.PHONE_MOVIE_EMPTY, avId)
            self.__freeAvatar(avId, clearMovie=False)

    def avatarExit(self):
        avId = self.air.getAvatarIdFromSender()
        if avId == self.busyAvId:
            self.__sendMovie(PhoneGlobals.PHONE_MOVIE_HANGUP, avId)
            self.__freeAvatar(avId)

    def requestPurchaseMessage(self, context, blob, optional):
        avId = self.air.getAvatarIdFromSender()
        retcode = ToontownGlobals.P_NotShopping
        av = self.air.doId2do.get(avId)
        if av and avId == self.busyAvId:
            item = CatalogItem.getItem(blob, store=CatalogItem.Customization)
            catalogManager = getattr(self.air, 'catalogManager', None)
            if catalogManager:
                retcode = catalogManager.requestPurchase(av, item, optional)
            else:
                retcode = item.recordPurchase(av, optional)
        self.sendUpdateToAvatarId(avId, 'requestPurchaseResponse', [context, retcode])

    def requestGiftPurchaseMessage(self, context, targetDoId, blob, optional):
        avId = self.air.getAvatarIdFromSender()
        retcode = ToontownGlobals.P_NotShopping
        av = self.air.doId2do.get(avId)
        if av and avId == self.busyAvId:
            item = CatalogItem.getItem(blob, store=CatalogItem.Customization)
            catalogManager = getattr(self.air, 'catalogManager', None)
            if catalogManager:
                retcode = catalogManager.requestGiftPurchase(av, targetDoId, item, optional)
            else:
                retcode = ToontownGlobals.P_NotAGift
        self.sendUpdateToAvatarId(avId, 'requestGiftPurchaseResponse', [context, retcode])

    def freeAvatar(self):
        avId = self.air.getAvatarIdFromSender()
        if avId == self.busyAvId:
            self.__freeAvatar(avId)

    def __freeAvatar(self, avId, clearMovie=True):
        self.ignore(self.air.getAvatarExitEvent(avId))
        self.busyAvId = 0
        if clearMovie:
            self.__sendMovie(PhoneGlobals.PHONE_MOVIE_CLEAR, 0)

    def __handleUnexpectedExit(self, avId):
        if avId == self.busyAvId:
            self.__freeAvatar(avId)

    def __sendMovie(self, mode, avId):
        self.sendUpdate('setMovie', [mode, avId, globalClockDelta.getRealNetworkTime()])

    def __getNumCatalogItems(self, av):
        if not av:
            return 0
        return (len(getattr(av, 'monthlyCatalog', [])) +
                len(getattr(av, 'weeklyCatalog', [])) +
                len(getattr(av, 'backCatalog', [])))
