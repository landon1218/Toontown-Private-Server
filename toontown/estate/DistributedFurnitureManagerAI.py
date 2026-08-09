from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from toontown.catalog import CatalogFurnitureItem
from toontown.catalog import CatalogItem
from toontown.catalog import CatalogItemList
from toontown.toonbase import ToontownGlobals


class DistributedFurnitureManagerAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFurnitureManagerAI')

    def __init__(self, air, ownerId=0, ownerName='', interior=None, house=None):
        DistributedObjectAI.__init__(self, air)
        self.ownerId = ownerId
        self.ownerName = ownerName
        self.interior = interior
        self.house = house
        self.atticItems = CatalogItemList.CatalogItemList([], store=CatalogItem.Customization)
        self.atticWallpaper = CatalogItemList.CatalogItemList([], store=CatalogItem.Customization)
        self.atticWindows = CatalogItemList.CatalogItemList([], store=CatalogItem.Customization)
        self.deletedItems = CatalogItemList.CatalogItemList([], store=CatalogItem.Customization)
        self.director = 0
        self.interiorItems = []

    def getOwnerId(self):
        return self.ownerId

    def getOwnerName(self):
        return self.ownerName

    def getInteriorId(self):
        return self.interior.doId if self.interior else 0

    def getAtticItems(self):
        return self.atticItems.getBlob(CatalogItem.Customization)

    def setAtticItems(self, blob):
        self.atticItems = CatalogItemList.CatalogItemList(blob, store=CatalogItem.Customization)
        self.sendUpdate('setAtticItems', [blob])

    def getAtticWallpaper(self):
        return self.atticWallpaper.getBlob(CatalogItem.Customization)

    def setAtticWallpaper(self, blob):
        self.atticWallpaper = CatalogItemList.CatalogItemList(blob, store=CatalogItem.Customization)
        self.sendUpdate('setAtticWallpaper', [blob])

    def getAtticWindows(self):
        return self.atticWindows.getBlob(CatalogItem.Customization)

    def setAtticWindows(self, blob):
        self.atticWindows = CatalogItemList.CatalogItemList(blob, store=CatalogItem.Customization)
        self.sendUpdate('setAtticWindows', [blob])

    def getDeletedItems(self):
        return self.deletedItems.getBlob(CatalogItem.Customization)

    def setDeletedItems(self, blob):
        self.deletedItems = CatalogItemList.CatalogItemList(blob, store=CatalogItem.Customization)
        self.sendUpdate('setDeletedItems', [blob])

    def getDirector(self):
        return self.director

    def setDirector(self, avId):
        if self.director == avId:
            return
        self.director = avId
        self.sendUpdate('setDirector', [avId])

    def suggestDirector(self, avId):
        sender = self.air.getAvatarIdFromSender()
        if sender != self.ownerId:
            return
        self.setDirector(avId)

    def avatarEnter(self):
        avId = self.air.getAvatarIdFromSender()
        if avId == self.ownerId:
            self.setDirector(avId)

    def avatarExit(self):
        avId = self.air.getAvatarIdFromSender()
        if avId == self.director:
            self.setDirector(0)

    def canDirect(self, avId):
        return avId == self.ownerId and self.director in (0, avId)

    def addAtticItem(self, item):
        # Called when a catalog purchase is delivered (e.g. a new piggy
        # bank); the item lands in the attic for the owner to place.
        self.atticItems.append(item)
        self.sendUpdate('setAtticItems', [self.getAtticItems()])
        if self.house:
            self.house.atticItems = list(self.atticItems)

    def addInteriorItem(self, item):
        if item not in self.interiorItems:
            self.interiorItems.append(item)
            self.noteInteriorChanged()

    def removeInteriorItem(self, item):
        if item in self.interiorItems:
            self.interiorItems.remove(item)
            self.noteInteriorChanged()

    def noteInteriorChanged(self):
        if self.house:
            self.house.setInteriorItems(self._getInteriorItemBlobs())

    def moveItemToAtticMessage(self, itemDoId, context):
        avId = self.air.getAvatarIdFromSender()
        if not self.canDirect(avId):
            self.sendUpdateToAvatarId(avId, 'moveItemToAtticResponse', [ToontownGlobals.FM_NotOwner, context])
            return
        item = self.air.doId2do.get(itemDoId)
        if not item or item not in self.interiorItems:
            self.sendUpdateToAvatarId(avId, 'moveItemToAtticResponse', [ToontownGlobals.FM_InvalidItem, context])
            return
        self.removeInteriorItem(item)
        self.atticItems.append(item.item)
        self.sendUpdate('setAtticItems', [self.getAtticItems()])
        item.requestDelete()
        self.sendUpdateToAvatarId(avId, 'moveItemToAtticResponse', [ToontownGlobals.FM_MovedItem, context])

    def moveItemFromAtticMessage(self, index, x, y, z, h, p, r, context):
        avId = self.air.getAvatarIdFromSender()
        if not self.canDirect(avId):
            self.sendUpdateToAvatarId(avId, 'moveItemFromAtticResponse', [ToontownGlobals.FM_NotOwner, 0, context])
            return
        if index >= len(self.atticItems):
            self.sendUpdateToAvatarId(avId, 'moveItemFromAtticResponse', [ToontownGlobals.FM_InvalidIndex, 0, context])
            return
        item = self.atticItems.pop(index)
        # Unique items (banks, closets, trunks) replace the one already in
        # the room: the old one is automatically moved to the attic.
        if isinstance(item, CatalogFurnitureItem.CatalogFurnitureItem) and item.replacesExisting():
            replacedFlags = item.getFlags() & (
                CatalogFurnitureItem.FLBank | CatalogFurnitureItem.FLCloset | CatalogFurnitureItem.FLTrunk)
            for existing in list(self.interiorItems):
                existingItem = getattr(existing, 'item', None)
                if (isinstance(existingItem, CatalogFurnitureItem.CatalogFurnitureItem) and
                        existingItem.getFlags() & replacedFlags):
                    self.removeInteriorItem(existing)
                    self.atticItems.append(existingItem)
                    existing.requestDelete()
                    break
        self.sendUpdate('setAtticItems', [self.getAtticItems()])
        dfitem = self._makeDistributedFurnitureItem(item, (x, y, z, h, p, r))
        dfitem.generateWithRequired(self.zoneId)
        self.addInteriorItem(dfitem)
        self.sendUpdateToAvatarId(avId, 'moveItemFromAtticResponse', [ToontownGlobals.FM_MovedItem, dfitem.doId, context])

    def deleteItemFromAtticMessage(self, blob, index, context):
        avId = self.air.getAvatarIdFromSender()
        retcode = self.__deleteFromList(self.atticItems, index)
        self.sendUpdate('setAtticItems', [self.getAtticItems()])
        self.sendUpdateToAvatarId(avId, 'deleteItemFromAtticResponse', [retcode, context])

    def deleteItemFromRoomMessage(self, blob, itemDoId, context):
        avId = self.air.getAvatarIdFromSender()
        item = self.air.doId2do.get(itemDoId)
        if item and item in self.interiorItems:
            self.removeInteriorItem(item)
            self.deletedItems.append(item.item)
            self.sendUpdate('setDeletedItems', [self.getDeletedItems()])
            item.requestDelete()
            retcode = ToontownGlobals.FM_DeletedItem
        else:
            retcode = ToontownGlobals.FM_InvalidItem
        self.sendUpdateToAvatarId(avId, 'deleteItemFromRoomResponse', [retcode, context])

    def moveWallpaperFromAtticMessage(self, index, room, context):
        avId = self.air.getAvatarIdFromSender()
        if self.interior and index < len(self.atticWallpaper):
            wallpaper = CatalogItemList.CatalogItemList(self.interior.wallpaper, store=CatalogItem.Customization)
            item = self.atticWallpaper.pop(index)
            firstSlot = int(room) * 4
            for offset in range(4):
                slot = firstSlot + offset
                if slot < len(wallpaper):
                    wallpaper[slot] = item if offset == item.getSurfaceType() else wallpaper[slot]
            self.interior.setWallpaper(wallpaper.getBlob(CatalogItem.Customization))
            self.sendUpdate('setAtticWallpaper', [self.getAtticWallpaper()])
            retcode = ToontownGlobals.FM_MovedItem
        else:
            retcode = ToontownGlobals.FM_InvalidIndex
        self.sendUpdateToAvatarId(avId, 'moveWallpaperFromAtticResponse', [retcode, context])

    def deleteWallpaperFromAtticMessage(self, blob, index, context):
        avId = self.air.getAvatarIdFromSender()
        retcode = self.__deleteFromList(self.atticWallpaper, index)
        self.sendUpdate('setAtticWallpaper', [self.getAtticWallpaper()])
        self.sendUpdateToAvatarId(avId, 'deleteWallpaperFromAtticResponse', [retcode, context])

    def moveWindowToAtticMessage(self, slot, context):
        self.sendUpdateToAvatarId(self.air.getAvatarIdFromSender(), 'moveWindowToAtticResponse', [ToontownGlobals.FM_InvalidIndex, context])

    def moveWindowFromAtticMessage(self, index, slot, context):
        self.sendUpdateToAvatarId(self.air.getAvatarIdFromSender(), 'moveWindowFromAtticResponse', [ToontownGlobals.FM_InvalidIndex, context])

    def moveWindowMessage(self, fromSlot, toSlot, context):
        self.sendUpdateToAvatarId(self.air.getAvatarIdFromSender(), 'moveWindowResponse', [ToontownGlobals.FM_InvalidIndex, context])

    def deleteWindowFromAtticMessage(self, blob, index, context):
        avId = self.air.getAvatarIdFromSender()
        retcode = self.__deleteFromList(self.atticWindows, index)
        self.sendUpdate('setAtticWindows', [self.getAtticWindows()])
        self.sendUpdateToAvatarId(avId, 'deleteWindowFromAtticResponse', [retcode, context])

    def recoverDeletedItemMessage(self, blob, index, context):
        avId = self.air.getAvatarIdFromSender()
        if index >= len(self.deletedItems):
            retcode = ToontownGlobals.FM_InvalidIndex
        else:
            item = self.deletedItems.pop(index)
            self.atticItems.append(item)
            self.sendUpdate('setDeletedItems', [self.getDeletedItems()])
            self.sendUpdate('setAtticItems', [self.getAtticItems()])
            retcode = ToontownGlobals.FM_RecoveredItem
        self.sendUpdateToAvatarId(avId, 'recoverDeletedItemResponse', [retcode, context])

    def _getInteriorItemBlobs(self):
        return [item.item.getBlob(store=CatalogItem.Customization) for item in self.interiorItems]

    def _makeDistributedFurnitureItem(self, item, posHpr):
        if isinstance(item, CatalogFurnitureItem.CatalogFurnitureItem):
            flags = item.getFlags()
            if flags & CatalogFurnitureItem.FLBank:
                from toontown.estate.DistributedBankAI import DistributedBankAI
                return DistributedBankAI(self.air, self, item, posHpr)
            if flags & CatalogFurnitureItem.FLPhone:
                from toontown.estate.DistributedPhoneAI import DistributedPhoneAI
                return DistributedPhoneAI(self.air, self, item, posHpr)
            if flags & CatalogFurnitureItem.FLCloset:
                from toontown.estate.DistributedClosetAI import DistributedClosetAI
                return DistributedClosetAI(self.air, self, item, posHpr, self.ownerId)
        from toontown.estate.DistributedFurnitureItemAI import DistributedFurnitureItemAI
        return DistributedFurnitureItemAI(self.air, self, item, posHpr)

    def __deleteFromList(self, itemList, index):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.ownerId:
            return ToontownGlobals.FM_NotOwner
        if index >= len(itemList):
            return ToontownGlobals.FM_InvalidIndex
        del itemList[index]
        return ToontownGlobals.FM_DeletedItem
