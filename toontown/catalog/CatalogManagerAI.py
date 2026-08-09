from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from toontown.catalog import CatalogGenerator
from toontown.catalog import CatalogItem
from toontown.catalog import CatalogItemList
from toontown.toonbase import ToontownGlobals
from toontown.estate import HouseGlobals
import time

CATALOG_ADVANCE_MINUTES = 24 * 60


class CatalogManagerAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('CatalogManagerAI')

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        self.generator = CatalogGenerator.CatalogGenerator()

    def startCatalog(self):
        avId = self.air.getAvatarIdFromSender()
        av = self.air.doId2do.get(avId)
        if not av:
            self.notify.warning('startCatalog from unknown avatar %s' % avId)
            return
        self.deliverCatalogFor(av)

    def deliverCatalogFor(self, av):
        if not av:
            return

        self.__ensureHouseInventory(av)
        previousWeek = int(getattr(av, 'catalogScheduleCurrentWeek', 0) or 0)
        progressVersion = int(getattr(av, 'catalogProgressVersion', 0) or 0)
        forceRegenerate = 0
        if progressVersion < CatalogGenerator.CatalogProgressionVersion:
            av.b_setHouseInventory(av.getHouseInventory())
            previousWeek = CatalogGenerator.getProgressStageForLegacyWeek(previousWeek)
            av.b_setCatalogSchedule(previousWeek, 0)
            av.b_setCatalogProgress(0, CatalogGenerator.CatalogProgressionVersion)
            forceRegenerate = 1

        maxCatalog = CatalogGenerator.getCatalogProgressionCount()
        if previousWeek > maxCatalog:
            previousWeek = maxCatalog
            av.b_setCatalogSchedule(previousWeek, 0)
            forceRegenerate = 1
        if previousWeek <= 0:
            currentWeek = 1
        elif forceRegenerate or len(getattr(av, 'weeklyCatalog', [])) == 0:
            currentWeek = previousWeek
        else:
            if previousWeek >= maxCatalog:
                return
            if not self.__catalogRequirementsComplete(av):
                return
            nextTime = int(getattr(av, 'catalogScheduleNextTime', 0) or 0)
            if nextTime <= 0:
                self.__armNextCatalog(av)
                return
            if nextTime * 60 > time.time():
                return
            currentWeek = previousWeek + 1

        weekStart = int(time.time() / 60)
        monthlyCatalog = self.generator.generateMonthlyCatalog(av, weekStart)
        weeklyCatalog = self.generator.generateWeeklyCatalog(av, currentWeek, monthlyCatalog)
        backCatalog = self.generator.generateBackCatalog(av, currentWeek, previousWeek, weeklyCatalog)

        av.b_setCatalogSchedule(currentWeek, 0)
        av.b_setCatalogProgress(0, CatalogGenerator.CatalogProgressionVersion)
        av.b_setCatalog(monthlyCatalog, weeklyCatalog, backCatalog)
        notify = ToontownGlobals.NewItems
        if len(monthlyCatalog) == 0 and len(weeklyCatalog) == 0 and len(backCatalog) == 0:
            notify = ToontownGlobals.NoItems
        av.b_setCatalogNotify(notify, getattr(av, 'mailboxNotify', ToontownGlobals.NoItems))

    def requestPurchase(self, av, item, optional=-1):
        if not av or not item:
            return ToontownGlobals.P_NotShopping

        catalogType = self.__getCatalogType(av, item)
        if catalogType is None:
            self.notify.warning('%s tried to buy %s, but it is not in their catalog.' % (av.doId, item))
            return ToontownGlobals.P_NotInCatalog

        if item.reachedPurchaseLimit(av):
            return ToontownGlobals.P_ReachedPurchaseLimit

        price = item.getPrice(catalogType)
        emblemPrices = item.getEmblemPrices()
        if not self.__canPay(av, price, emblemPrices):
            return ToontownGlobals.P_NotEnoughMoney

        deliveryTime = item.getDeliveryTime()
        if deliveryTime > 0:
            retcode = self.__queuePurchase(av, item, deliveryTime)
            if retcode < 0:
                return retcode
            if not self.__chargeAvatar(av, price, emblemPrices):
                return ToontownGlobals.P_NotEnoughMoney
            self.__recordProgressPurchase(av, item)
            return retcode

        retcode = item.recordPurchase(av, optional)
        if retcode >= 0:
            if not self.__chargeAvatar(av, price, emblemPrices):
                return ToontownGlobals.P_NotEnoughMoney
            self.__recordProgressPurchase(av, item)
        return retcode

    def equipHouse(self, houseType):
        avId = self.air.getAvatarIdFromSender()
        av = self.air.doId2do.get(avId)
        success = 0
        equippedType = 0
        if av:
            self.__ensureHouseInventory(av)
            av.b_setHouseInventory(av.getHouseInventory())
            equippedType = av.getHouseType()
            if (houseType >= 0 and houseType < HouseGlobals.NUM_HOUSE_TYPES and
                    houseType in av.getHouseInventory()):
                self.__equipHouseFor(av, houseType)
                equippedType = houseType
                success = 1
            else:
                self.notify.warning('%s tried to equip unowned house type %s.' % (avId, houseType))
        self.sendUpdateToAvatarId(avId, 'equipHouseResponse', [success, equippedType])

    def requestGiftPurchase(self, av, targetId, item, optional=-1):
        if not av or not item:
            return ToontownGlobals.P_NotShopping

        if not item.isGift():
            return ToontownGlobals.P_NotAGift

        if not targetId or targetId == av.doId:
            return ToontownGlobals.P_NotAGift

        catalogType = self.__getCatalogType(av, item)
        if catalogType is None:
            self.notify.warning('%s tried to gift %s, but it is not in their catalog.' % (av.doId, item))
            return ToontownGlobals.P_NotInCatalog

        if item.reachedPurchaseLimit(av):
            return ToontownGlobals.P_ReachedPurchaseLimit

        price = item.getPrice(catalogType)
        if price > av.getTotalMoney():
            return ToontownGlobals.P_NotEnoughMoney

        now = int(time.time() / 60 + 0.5)
        item.giftTag = av.getName()
        item.deliveryDate = now + max(item.getDeliveryTime(), 1)

        recipient = self.air.doId2do.get(targetId)
        if recipient is not None:
            retcode = self.__giftToOnline(recipient, item)
            if retcode < 0:
                return retcode
            if not self.__chargeAvatar(av, price, ()):
                return ToontownGlobals.P_NotEnoughMoney
            self.air.writeServerEvent('gift-purchase', av.doId, 'to %s item %s' % (targetId, item.getName()))
            return retcode

        # Recipient is offline (or on another district): charge first, then
        # append the gift to their stored gift schedule in the database.  If the
        # database write fails the buyer is refunded.
        if not self.__chargeAvatar(av, price, ()):
            return ToontownGlobals.P_NotEnoughMoney
        self.__giftToOffline(av.doId, targetId, item, price)
        self.air.writeServerEvent('gift-purchase-offline', av.doId, 'to %s item %s' % (targetId, item.getName()))
        return ToontownGlobals.P_ItemOnOrder

    def __giftToOnline(self, recipient, item):
        maxMailboxContents = getattr(ToontownGlobals, 'MaxMailboxContents', 20)
        mailboxContents = getattr(recipient, 'mailboxContents', [])
        onGiftOrder = getattr(recipient, 'onGiftOrder', [])
        if len(mailboxContents) >= maxMailboxContents:
            return ToontownGlobals.P_MailboxFull
        if len(mailboxContents) + len(onGiftOrder) >= maxMailboxContents:
            return ToontownGlobals.P_OnOrderListFull
        newGiftOrder = CatalogItemList.CatalogItemList(onGiftOrder, store=CatalogItem.Customization | CatalogItem.DeliveryDate)
        newGiftOrder.append(item)
        recipient.b_setGiftSchedule(newGiftOrder)
        return ToontownGlobals.P_ItemOnOrder

    def __giftToOffline(self, buyerId, targetId, item, price):
        dbInterface = getattr(self.air, 'dbInterface', None)
        toonDclass = self.air.dclassesByName.get('DistributedToonUD') or self.air.dclassesByName.get('DistributedToonAI')
        if dbInterface is None or toonDclass is None:
            self.__refundGift(buyerId, price, targetId, 'no database interface')
            return

        def handleQuery(dclass, fields):
            try:
                if dclass != toonDclass:
                    self.__refundGift(buyerId, price, targetId, 'recipient is not a toon')
                    return
                currentBlob = fields.get('setGiftSchedule')
                if isinstance(currentBlob, (list, tuple)):
                    currentBlob = currentBlob[0] if currentBlob else b''
                newGiftOrder = CatalogItemList.CatalogItemList(currentBlob or b'', store=CatalogItem.Customization | CatalogItem.DeliveryDate)
                newGiftOrder.append(item)
                newBlob = newGiftOrder.getBlob(store=CatalogItem.Customization | CatalogItem.DeliveryDate)
                dbInterface.updateObject(self.air.dbId, targetId, toonDclass, {'setGiftSchedule': (newBlob,)})
            except Exception as e:
                self.__refundGift(buyerId, price, targetId, 'db update failed: %s' % e)

        try:
            dbInterface.queryObject(self.air.dbId, targetId, handleQuery, toonDclass, ('setGiftSchedule',))
        except Exception as e:
            self.__refundGift(buyerId, price, targetId, 'db query failed: %s' % e)

    def __refundGift(self, buyerId, price, targetId, reason):
        self.notify.warning('Refunding gift from %s to %s (%s)' % (buyerId, targetId, reason))
        buyer = self.air.doId2do.get(buyerId)
        if buyer is not None and price > 0:
            buyer.addMoney(price)
        self.air.writeServerEvent('gift-refund', buyerId, 'to %s reason %s' % (targetId, reason))

    def isItemReleased(self, item):
        if not item:
            return 0
        weekStart = int(time.time() / 60)
        try:
            releasedCatalogs = self.generator.getReleasedCatalogList(weekStart)
        except Exception:
            self.notify.warning('Unable to build released catalog list for %s.' % item)
            return 1
        for catalog in releasedCatalogs:
            try:
                if item in catalog:
                    return 1
            except Exception:
                pass
        return 0

    def __ensureHouseInventory(self, av):
        inventory = list(getattr(av, 'houseInventory', [HouseGlobals.HOUSE_DEFAULT]))
        currentHouse = av.getHouseType()
        if currentHouse < 0 or currentHouse >= HouseGlobals.NUM_HOUSE_TYPES:
            currentHouse = HouseGlobals.HOUSE_DEFAULT
            av.b_setHouseType(currentHouse)
        if HouseGlobals.HOUSE_DEFAULT not in inventory:
            inventory.insert(0, HouseGlobals.HOUSE_DEFAULT)
        if currentHouse not in inventory:
            inventory.append(currentHouse)
        if inventory != getattr(av, 'houseInventory', []):
            av.b_setHouseInventory(inventory)

    def __equipHouseFor(self, av, houseType):
        av.b_setHouseType(houseType)
        house = self.air.doId2do.get(av.getHouseId())
        if house:
            if hasattr(house, 'b_setHouseType'):
                house.b_setHouseType(houseType)
            else:
                house.setHouseType(houseType)

    def __catalogRequirementsComplete(self, av):
        requiredFlags = CatalogGenerator.getCatalogKeyFlags(
            getattr(av, 'weeklyCatalog', []))
        progressFlags = int(getattr(av, 'catalogProgressFlags', 0) or 0)
        return progressFlags & requiredFlags == requiredFlags

    def __armNextCatalog(self, av):
        currentWeek = int(getattr(av, 'catalogScheduleCurrentWeek', 0) or 0)
        if currentWeek >= CatalogGenerator.getCatalogProgressionCount():
            return
        nextTime = int(time.time() / 60 + 0.5) + CATALOG_ADVANCE_MINUTES
        av.b_setCatalogSchedule(currentWeek, nextTime)

    def __recordProgressPurchase(self, av, item):
        currentWeek = int(getattr(av, 'catalogScheduleCurrentWeek', 0) or 0)
        if currentWeek <= 0:
            return
        weeklyCatalog = getattr(av, 'weeklyCatalog', [])
        if item not in weeklyCatalog:
            return
        itemFlag = CatalogGenerator.getCatalogItemKeyFlag(item)
        requiredFlags = CatalogGenerator.getCatalogKeyFlags(
            weeklyCatalog)
        if not itemFlag or not itemFlag & requiredFlags:
            return
        progressFlags = int(getattr(av, 'catalogProgressFlags', 0) or 0)
        newFlags = progressFlags | itemFlag
        if newFlags != progressFlags:
            av.b_setCatalogProgress(
                newFlags, CatalogGenerator.CatalogProgressionVersion)
        if (currentWeek < CatalogGenerator.getCatalogProgressionCount() and
                newFlags & requiredFlags == requiredFlags and
                not getattr(av, 'catalogScheduleNextTime', 0)):
            self.__armNextCatalog(av)

    def __getCatalogType(self, av, item):
        if item in getattr(av, 'monthlyCatalog', []) or item in getattr(av, 'weeklyCatalog', []):
            return CatalogItem.CatalogTypeWeekly
        if item in getattr(av, 'backCatalog', []):
            return CatalogItem.CatalogTypeBackorder
        return None

    def __canPay(self, av, price, emblemPrices):
        if price > getattr(av, 'getTotalMoney', lambda: 0)():
            return 0
        if emblemPrices:
            canBuyEmblems = getattr(av, 'isEnoughEmblemsToBuy', None)
            if canBuyEmblems and not canBuyEmblems(emblemPrices):
                return 0
        return 1

    def __chargeAvatar(self, av, price, emblemPrices):
        if price > 0 and not av.takeMoney(price):
            return 0
        if emblemPrices:
            subtractEmblems = getattr(av, 'subtractEmblems', None)
            if subtractEmblems:
                subtractEmblems(emblemPrices)
        return 1

    def __queuePurchase(self, av, item, deliveryTime):
        if item in getattr(av, 'mailboxContents', []):
            return ToontownGlobals.P_ItemAvailable
        if item in getattr(av, 'onOrder', []):
            return ToontownGlobals.P_ItemOnOrder
        maxMailboxContents = getattr(ToontownGlobals, 'MaxMailboxContents', 20)
        mailboxContents = getattr(av, 'mailboxContents', [])
        onOrder = getattr(av, 'onOrder', [])
        if len(mailboxContents) >= maxMailboxContents:
            return ToontownGlobals.P_MailboxFull
        if len(mailboxContents) + len(onOrder) >= maxMailboxContents:
            return ToontownGlobals.P_OnOrderListFull

        item.giftTag = None
        item.deliveryDate = int(time.time() / 60 + 0.5) + deliveryTime
        newOrder = CatalogItemList.CatalogItemList(onOrder, store=CatalogItem.Customization | CatalogItem.DeliveryDate)
        newOrder.append(item)
        av.b_setDeliverySchedule(newOrder)
        return ToontownGlobals.P_ItemOnOrder
