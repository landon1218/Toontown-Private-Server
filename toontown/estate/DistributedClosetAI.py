from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta
from toontown.estate import ClosetGlobals
from toontown.estate import DistributedFurnitureItemAI
from toontown.toon import ToonDNA


class DistributedClosetAI(DistributedFurnitureItemAI.DistributedFurnitureItemAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedClosetAI')

    def __init__(self, air, furnitureMgr=None, item=None, posHpr=None, ownerId=0):
        DistributedFurnitureItemAI.DistributedFurnitureItemAI.__init__(self, air, furnitureMgr, item, posHpr)
        self.ownerId = ownerId
        self.busyAvId = 0

    def getOwnerId(self):
        return self.ownerId

    def setOwnerId(self, ownerId):
        self.ownerId = ownerId
        self.sendUpdate('setOwnerId', [ownerId])

    def enterAvatar(self):
        avId = self.air.getAvatarIdFromSender()
        if self.busyAvId:
            self.sendUpdateToAvatarId(avId, 'freeAvatar', [])
            return
        if avId != self.ownerId:
            self.__sendState(ClosetGlobals.CLOSED, avId)
            return
        av = self.air.doId2do.get(avId)
        if not av:
            return
        self.busyAvId = avId
        self.acceptOnce(self.air.getAvatarExitEvent(avId), self.__handleUnexpectedExit, extraArgs=[avId])
        self.__sendState(ClosetGlobals.OPEN, avId)

    def freeAvatar(self):
        avId = self.air.getAvatarIdFromSender()
        if avId == self.busyAvId:
            self.__freeAvatar(avId)

    def removeItem(self, dnaString, itemType):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.busyAvId:
            return
        av = self.air.doId2do.get(avId)
        if not av:
            return
        dna = ToonDNA.ToonDNA()
        dna.makeFromNetString(dnaString)
        if itemType == ClosetGlobals.SHIRT:
            if av.removeItemInClothesTopsList(dna.topTex, dna.topTexColor, dna.sleeveTex, dna.sleeveTexColor):
                av.d_setClothesTopsList(av.getClothesTopsList())
        elif itemType == ClosetGlobals.SHORTS:
            if av.removeItemInClothesBottomsList(dna.botTex, dna.botTexColor):
                av.d_setClothesBottomsList(av.getClothesBottomsList())

    def setDNA(self, dnaString, finished, whichItems):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.busyAvId:
            return
        av = self.air.doId2do.get(avId)
        if not av:
            return
        # A closet swaps clothes and nothing else, so the custom colors are
        # taken from the Toon's authoritative DNA rather than from whatever the
        # client sent back.  Otherwise a modified client could hand itself a
        # free recolor through a clothing change.
        try:
            newDNA = ToonDNA.ToonDNA()
            newDNA.makeFromNetString(dnaString)
            newDNA.adoptCustomColors(av.getStyle())
            dnaString = newDNA.makeNetString()
        except Exception:
            self.air.writeServerEvent('suspicious', avId, 'DistributedClosetAI.setDNA: unparseable dna')
            self.notify.warning('setDNA: could not parse dna from avId %s' % avId)
            return
        av.b_setDNAString(dnaString)
        self.sendUpdate('setCustomerDNA', [avId, dnaString])
        if finished:
            self.__sendMovie(ClosetGlobals.CLOSET_MOVIE_COMPLETE, avId)
            self.__freeAvatar(avId, clearMovie=False)

    def resetItemLists(self):
        pass

    def __freeAvatar(self, avId, clearMovie=True):
        self.ignore(self.air.getAvatarExitEvent(avId))
        self.busyAvId = 0
        self.__sendState(ClosetGlobals.CLOSED, avId)
        if clearMovie:
            self.__sendMovie(ClosetGlobals.CLOSET_MOVIE_CLEAR, 0)

    def __handleUnexpectedExit(self, avId):
        if avId == self.busyAvId:
            self.__freeAvatar(avId)

    def __sendState(self, mode, avId):
        av = self.air.doId2do.get(avId)
        gender = ''
        topList = []
        botList = []
        if av:
            gender = getattr(av.dna, 'gender', '')
            topList = av.getClothesTopsList()
            botList = av.getClothesBottomsList()
        self.sendUpdate('setState', [mode, avId, self.ownerId, gender, topList, botList])

    def __sendMovie(self, mode, avId):
        self.sendUpdate('setMovie', [mode, avId, globalClockDelta.getRealNetworkTime()])
