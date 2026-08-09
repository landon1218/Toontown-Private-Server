from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from toontown.catalog import CatalogItem
from toontown.catalog import CatalogItemList
from toontown.estate import MailboxGlobals
from toontown.toonbase import ToontownGlobals


class DistributedMailboxAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedMailboxAI')

    def __init__(self, air, houseId=0, housePos=0, name='', ownerId=0, fullIndicator=0):
        DistributedObjectAI.__init__(self, air)
        self.houseId = houseId
        self.housePos = housePos
        self.name = name
        self.ownerId = ownerId
        self.fullIndicator = fullIndicator
        self.busyAvId = 0

    def getHouseId(self):
        return self.houseId

    def setHouseId(self, houseId):
        self.houseId = houseId
        self.sendUpdate('setHouseId', [houseId])

    def getHousePos(self):
        return self.housePos

    def setHousePos(self, housePos):
        self.housePos = housePos
        self.sendUpdate('setHousePos', [housePos])

    def getName(self):
        return self.name

    def setName(self, name):
        self.name = name
        self.sendUpdate('setName', [name])

    def getFullIndicator(self):
        return self.fullIndicator

    def b_setFullIndicator(self, fullIndicator):
        self.setFullIndicator(fullIndicator)
        self.d_setFullIndicator(fullIndicator)

    def d_setFullIndicator(self, fullIndicator):
        self.sendUpdate('setFullIndicator', [fullIndicator])

    def setFullIndicator(self, fullIndicator):
        self.fullIndicator = int(bool(fullIndicator))

    def avatarEnter(self):
        avId = self.air.getAvatarIdFromSender()
        if self.busyAvId:
            self.sendUpdateToAvatarId(avId, 'freeAvatar', [])
            return

        av = self.air.doId2do.get(avId)
        if not av:
            return
        if self.ownerId and avId != self.ownerId:
            self.__sendMovie(MailboxGlobals.MAILBOX_MOVIE_NOT_OWNER, avId)
            self.sendUpdateToAvatarId(avId, 'freeAvatar', [])
            return

        self.busyAvId = avId
        self.acceptOnce(self.air.getAvatarExitEvent(avId), self.__handleUnexpectedExit, extraArgs=[avId])
        if self.__hasReadyItems(av):
            self.__sendMovie(MailboxGlobals.MAILBOX_MOVIE_READY, avId)
        elif self.__hasWaitingItems(av):
            self.__sendMovie(MailboxGlobals.MAILBOX_MOVIE_WAITING, avId)
            self.__freeAvatar(avId, clearMovie=False)
        else:
            self.__sendMovie(MailboxGlobals.MAILBOX_MOVIE_EMPTY, avId)
            self.__freeAvatar(avId, clearMovie=False)

    def avatarExit(self):
        avId = self.air.getAvatarIdFromSender()
        if avId == self.busyAvId:
            self.__sendMovie(MailboxGlobals.MAILBOX_MOVIE_EXIT, avId)
            self.__freeAvatar(avId)

    def freeAvatar(self):
        avId = self.air.getAvatarIdFromSender()
        if avId == self.busyAvId:
            self.__freeAvatar(avId)

    def acceptItemMessage(self, context, blob, index, optional):
        avId = self.air.getAvatarIdFromSender()
        retcode = ToontownGlobals.P_NotAtMailbox
        if avId == self.busyAvId:
            av = self.air.doId2do.get(avId)
            if av:
                item = CatalogItem.getItem(blob, store=CatalogItem.Customization)
                retcode = self.__acceptItem(av, item, index, optional)
        self.sendUpdateToAvatarId(avId, 'acceptItemResponse', [context, retcode])

    def discardItemMessage(self, context, blob, index, optional):
        avId = self.air.getAvatarIdFromSender()
        retcode = ToontownGlobals.P_NotAtMailbox
        if avId == self.busyAvId:
            av = self.air.doId2do.get(avId)
            if av:
                item = CatalogItem.getItem(blob, store=CatalogItem.Customization)
                retcode = self.__discardItem(av, item, index)
        self.sendUpdateToAvatarId(avId, 'discardItemResponse', [context, retcode])

    def acceptInviteMessage(self, context, inviteKey):
        avId = self.air.getAvatarIdFromSender()
        self.sendUpdateToAvatarId(avId, 'acceptItemResponse', [context, ToontownGlobals.P_InvalidIndex])

    def rejectInviteMessage(self, context, inviteKey):
        avId = self.air.getAvatarIdFromSender()
        self.sendUpdateToAvatarId(avId, 'discardItemResponse', [context, ToontownGlobals.P_InvalidIndex])

    def __acceptItem(self, av, requestedItem, index, optional):
        listName, listIndex, storedItem, itemList = self.__getMailboxItem(av, index)
        if storedItem is None or storedItem != requestedItem:
            return ToontownGlobals.P_InvalidIndex
        retcode = storedItem.recordPurchase(av, optional)
        if retcode >= 0:
            self.__removeMailboxItem(av, listName, listIndex, itemList)
        return retcode

    def __discardItem(self, av, requestedItem, index):
        listName, listIndex, storedItem, itemList = self.__getMailboxItem(av, index)
        if storedItem is None or storedItem != requestedItem:
            return ToontownGlobals.P_InvalidIndex
        self.__removeMailboxItem(av, listName, listIndex, itemList)
        return ToontownGlobals.P_ItemAvailable

    def __getMailboxItem(self, av, index):
        if index < 0:
            return None, -1, None, None
        awardList = getattr(av, 'awardMailboxContents', CatalogItemList.CatalogItemList(store=CatalogItem.Customization))
        if index < len(awardList):
            return 'award', index, awardList[index], awardList
        mailboxList = getattr(av, 'mailboxContents', CatalogItemList.CatalogItemList(store=CatalogItem.Customization))
        mailboxIndex = index - len(awardList)
        if 0 <= mailboxIndex < len(mailboxList):
            return 'mailbox', mailboxIndex, mailboxList[mailboxIndex], mailboxList
        return None, -1, None, None

    def __removeMailboxItem(self, av, listName, listIndex, itemList):
        newList = CatalogItemList.CatalogItemList(itemList, store=CatalogItem.Customization)
        del newList[listIndex]
        if listName == 'award':
            av.b_setAwardMailboxContents(newList)
        else:
            av.b_setMailboxContents(newList)
        self.b_setFullIndicator(self.__hasReadyItems(av))

    def __hasReadyItems(self, av):
        return (len(getattr(av, 'mailboxContents', [])) != 0 or
                len(getattr(av, 'awardMailboxContents', [])) != 0 or
                getattr(av, 'numMailItems', 0) != 0 or
                getattr(av, 'getNumInvitesToShowInMailbox', lambda: 0)() != 0)

    def __hasWaitingItems(self, av):
        return (len(getattr(av, 'onOrder', [])) != 0 or
                len(getattr(av, 'onGiftOrder', [])) != 0 or
                len(getattr(av, 'onAwardOrder', [])) != 0)

    def __sendMovie(self, mode, avId):
        self.sendUpdate('setMovie', [mode, avId])

    def __freeAvatar(self, avId, clearMovie=True):
        self.ignore(self.air.getAvatarExitEvent(avId))
        self.busyAvId = 0
        if clearMovie:
            self.__sendMovie(MailboxGlobals.MAILBOX_MOVIE_CLEAR, 0)
        self.sendUpdateToAvatarId(avId, 'freeAvatar', [])

    def __handleUnexpectedExit(self, avId):
        if avId == self.busyAvId:
            self.__freeAvatar(avId)
