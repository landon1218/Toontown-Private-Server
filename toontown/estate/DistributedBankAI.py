from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta
from toontown.estate import BankGlobals
from toontown.estate import DistributedFurnitureItemAI


class DistributedBankAI(DistributedFurnitureItemAI.DistributedFurnitureItemAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedBankAI')

    def __init__(self, air, furnitureMgr=None, item=None, posHpr=None):
        DistributedFurnitureItemAI.DistributedFurnitureItemAI.__init__(self, air, furnitureMgr, item, posHpr)
        self.busyAvId = 0

    def avatarEnter(self):
        avId = self.air.getAvatarIdFromSender()
        if self.busyAvId:
            self.sendUpdateToAvatarId(avId, 'freeAvatar', [])
            return
        if not self.__isOwner(avId):
            self.__sendMovie(BankGlobals.BANK_MOVIE_NOT_OWNER, avId)
            return
        self.busyAvId = avId
        self.acceptOnce(self.air.getAvatarExitEvent(avId), self.__handleUnexpectedExit, extraArgs=[avId])
        self.__sendMovie(BankGlobals.BANK_MOVIE_GUI, avId)

    def transferMoney(self, amount):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.busyAvId:
            return
        av = self.air.doId2do.get(avId)
        if av:
            amount = int(amount)
            if amount > 0:
                amount = min(amount, av.getMoney(), av.getMaxBankMoney() - av.getBankMoney())
            elif amount < 0:
                amount = -min(-amount, av.getBankMoney(), av.getMaxMoney() - av.getMoney())
            if amount > 0:
                av.b_setMoney(av.getMoney() - amount)
                av.b_setBankMoney(av.getBankMoney() + amount)
                self.__sendMovie(BankGlobals.BANK_MOVIE_DEPOSIT, avId)
            elif amount < 0:
                av.b_setBankMoney(av.getBankMoney() + amount)
                av.b_setMoney(av.getMoney() - amount)
                self.__sendMovie(BankGlobals.BANK_MOVIE_WITHDRAW, avId)
            else:
                self.__sendMovie(BankGlobals.BANK_MOVIE_NO_OP, avId)
        self.__freeAvatar(avId)

    def freeAvatar(self):
        avId = self.air.getAvatarIdFromSender()
        if avId == self.busyAvId:
            self.__freeAvatar(avId)

    def __freeAvatar(self, avId):
        self.ignore(self.air.getAvatarExitEvent(avId))
        self.busyAvId = 0
        self.__sendMovie(BankGlobals.BANK_MOVIE_CLEAR, 0)

    def __handleUnexpectedExit(self, avId):
        if avId == self.busyAvId:
            self.__freeAvatar(avId)

    def __sendMovie(self, mode, avId):
        self.sendUpdate('setMovie', [mode, avId, globalClockDelta.getRealNetworkTime()])

    def __isOwner(self, avId):
        return self.furnitureMgr and avId == self.furnitureMgr.ownerId
